"""Desktop API regression tests with isolated data and synthetic credentials only.

The model fixture listens on loopback. No installed reader, external repository,
real model, or user's credential store is contacted.
"""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import server
import store as S


class Desktop(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        data = self.home / 'Data'
        self.enterContext(patch.multiple(S, HOME=self.home, DATA=data, DB=data/'library.sqlite3'))
        # Stub only the OS boundary. Preference writes still use the real SQLite transaction.
        self.enterContext(patch.object(S, 'protect', side_effect=self.fixture_secret))
        self.child = self.enterContext(patch.object(S.subprocess, 'run', side_effect=AssertionError('unexpected child process')))
        self.allowed = None
        self.connections = []
        connect = socket.create_connection

        def local_only(address, *args, **kwargs):
            self.connections.append(address)
            if address != self.allowed:
                raise AssertionError('unexpected network destination')
            return connect(address, *args, **kwargs)

        self.enterContext(patch.object(socket, 'create_connection', side_effect=local_only))
        S.init()

    @staticmethod
    def fixture_secret(raw, decrypt=False):
        if decrypt:
            if not raw.startswith(b'fixture:'):
                raise AssertionError('unexpected stored value')
            return raw[8:]
        return b'fixture:' + raw

    def call(self, op, **kw):
        return server.api(dict(op=op, **kw))

    def configure(self, section, value, **kw):
        return self.call('configure', section=section, value=value, **kw)


class OfflineStart(Desktop):
    def test_default_read_paths_do_not_call_network_or_models(self):
        with patch.object(S, 'remote') as remote, patch.object(server.watch, '_fetch') as git, \
                patch.object(server.upgrade, 'receive') as upgrade:
            self.assertEqual(self.call('load'), dict(doc=S.empty(), rev=0))
            p = self.call('prefs')
            self.assertFalse(p['upgrade'].get('auto'))
            self.assertFalse(p['dav'].get('auto'))
            self.assertFalse(p['hasAI'] or p['hasDav'])
            self.assertFalse(self.call('watch.state')['settings']['enabled'])
            self.assertEqual(self.call('watch.badge')['unread'], 0)
            self.assertEqual(self.call('assistant.count'), 0)
            self.assertEqual(self.call('poll')['rev'], 0)
            server.watch._poll(2_100_000_000)
            with self.assertRaises(ValueError):
                self.call('ai', system='fixture', user='test')
            with self.assertRaises(ValueError):
                self.call('sync', mode='diff')
            with self.assertRaises(ValueError):
                self.call('literature', query='fixture')
            remote.assert_not_called()
            git.assert_not_called()
            upgrade.assert_not_called()
            self.child.assert_not_called()
            self.assertEqual(self.connections, [])

    def test_desktop_bundle_preflight(self):
        with patch.object(sys, 'argv', ['ace', '--verify']), patch.object(server, 'ThreadingHTTPServer') as svc:
            server.main()
            svc.assert_not_called()
            # Verification must fail closed when the UI bundle is incomplete.
            with patch.object(server, 'WEB', self.home / 'missing'), self.assertRaises(ValueError):
                server.main()

    def test_reversible_demo_load(self):
        demo = self.call('demo')
        S.validate(demo)
        self.assertEqual(self.call('load')['rev'], 0)
        self.assertEqual({t['id'] for t in demo['topics']}, {'demo-main', 'demo-dedup'})
        self.assertEqual(len(demo['nodes']), 18)
        self.assertTrue(demo['edges'])
        self.assertTrue(any(len(n['topics']) > 1 for n in demo['nodes']))
        self.assertEqual(len(demo['comparisons']), 1)
        self.assertIn('demo', demo['views'])
        self.assertFalse(any(n.get('files') or n.get('repos') for n in demo['nodes']))
        self.assertFalse(self.connections)
        r = self.call('save', doc=demo, rev=0, reason='synthetic fixture')
        self.assertEqual(r['rev'], 1)
        self.call('undo', target=1, rev=1)
        self.assertEqual(self.call('load')['doc'], S.empty())


class Credentials(Desktop):
    def test_model_replacement_and_clear(self):
        cfg = dict(url='https://test.invalid/v1', model='one')
        p = self.configure('ai', cfg, ai='model_fixture')
        self.assertTrue(p['hasAI'])
        self.assertNotIn('model_fixture', json.dumps(p))
        self.configure('ai', dict(cfg, model='two'))
        self.assertEqual(S.secret('ai'), 'model_fixture')
        p = self.configure('ai', dict(cfg, url='https://other.invalid/v1'))
        self.assertFalse(p['hasAI'])
        self.assertFalse(S.secret('ai'))
        self.configure('ai', cfg, ai='second_fixture')
        self.configure('ai', dict(cfg, clear=True))
        self.assertFalse(S.secret('ai'))
        self.assertFalse(self.connections)

    def test_dav_credentials_are_bound_to_both_address_and_user(self):
        cfg = dict(url='https://test.invalid/dav', user='fixture', auto=False)
        original = dict(davpass='fixture-pass', davkey='fixture-secondary')
        for changed in (dict(user='other'), dict(url='https://other.invalid/dav'), dict(clear=True)):
            with self.subTest(changed=changed):
                self.configure('dav', cfg, **original)
                p = self.configure('dav', dict(cfg, auto=True))
                self.assertTrue(p['hasDav'])
                for k,v in original.items():
                    self.assertEqual(S.secret(k), v)
                    self.assertNotIn(v, json.dumps(p))
                p = self.configure('dav', dict(cfg, **changed))
                self.assertFalse(p['hasDav'])
                self.assertFalse(S.secret('davkey') or S.secret('davpass'))
                with self.assertRaises(ValueError):
                    self.call('sync', mode='diff')
        self.assertEqual(self.connections, [])

    def test_invalid_address_does_not_discard_previous_credentials(self):
        for section,key in [('ai','ai'), ('dav','davpass')]:
            cfg = dict(url='https://test.invalid/v1')
            self.configure(section, cfg, **{key:'unchanged'})
            for url in ('http://test.invalid', 'https://test.invalid/path?arg=1',
                        'https://test.invalid/#fragment', 'https://name@test.invalid', 'file:///fixture'):
                with self.subTest(section=section, url=url):
                    with self.assertRaises(ValueError):
                        self.configure(section, dict(url=url), **{key:'discard'})
                    self.assertEqual(S.secret(key), 'unchanged')
                    self.assertEqual(S.getpref(section), cfg)
        self.assertFalse(self.connections)

    def test_failed_configuration_rolls_back_secrets_and_destination(self):
        old = dict(url='https://test.invalid/dav', user='fixture')
        self.configure('dav', old, davpass='stored', davkey='stored-secondary')
        save = S.putpref

        def fail_on_last_write(k, v):
            if k == 'dav':
                raise OSError('synthetic failure')
            save(k, v)

        with patch.object(S, 'putpref', side_effect=fail_on_last_write):
            with self.assertRaises(OSError):
                self.configure('dav', dict(old, user='new'), davpass='discard', davkey='discard-secondary')
        self.assertEqual(S.getpref('dav'), old)
        self.assertEqual(S.secret('davpass'), 'stored')
        self.assertEqual(S.secret('davkey'), 'stored-secondary')

    def test_concurrent_model_call_never_mixes_destination_and_key(self):
        before = dict(url='https://before.invalid/v1', model='before')
        after = dict(url='https://after.invalid/v1', model='after')
        self.configure('ai', before, ai='first')
        # Pause the writer between the credential and preference changes.
        ready, finish, started = threading.Event(), threading.Event(), threading.Event()
        save = S.putpref
        results, errors = [], []

        def mid_change(k, v):
            if k=='ai':
                ready.set()
                if not finish.wait(4):
                    raise TimeoutError('fixture timeout')
            save(k, v)

        def write():
            try:
                self.configure('ai', after, ai='second')
            except Exception as exc:
                errors.append(exc)

        def read():
            started.set()
            try:
                results.append(self.call('ai', system='role', user='text'))
            except Exception as exc:
                errors.append(exc)

        with patch.object(S, 'putpref', side_effect=mid_change), patch.object(S, 'remote') as request:
            request.return_value = (b'{"choices":[{"message":{"content":"ok"}}]}', None)
            writer, reader = threading.Thread(target=write), threading.Thread(target=read)
            writer.start()
            self.assertTrue(ready.wait(3))
            reader.start()
            try:
                self.assertTrue(started.wait(3))
            finally:
                finish.set()
                writer.join(5)
                reader.join(5)
            self.assertFalse(writer.is_alive() or reader.is_alive())
            self.assertFalse(errors)
            self.assertEqual(results, ['ok'])
            url, method, body, headers = request.call_args.args
            self.assertEqual((url, method), (after['url']+'/chat/completions', 'POST'))
            self.assertEqual(json.loads(body)['model'], 'after')
            self.assertEqual(headers['Authorization'], 'Bearer second')
        self.assertFalse(self.connections)

    def test_reader_only_receives_secret_in_selected_local_directory(self):
        first, second = self.home / 'first', self.home / 'second'
        for path in (first, second):
            path.mkdir()
            for file in ('我是文献大王.exe','KingTools.exe'):
                (path / file).touch()
        self.configure('literature', dict(root=str(first)), literature='reader_fixture')
        self.configure('literature', dict(root=str(first)))
        self.child.side_effect = None
        self.child.return_value = SimpleNamespace(stdout=b'{"result":[{"title":"fake","id":123}]}')
        rows = self.call('literature', query='fixture')
        self.assertEqual(rows, [dict(title='fake', id=123)])
        args = self.child.call_args
        self.assertEqual(args.kwargs['cwd'], first)
        self.assertEqual(args.args[0][0], first / 'KingTools.exe')
        req = json.loads(args.kwargs['input'])
        self.assertEqual(req['key'], 'reader_fixture')
        self.assertEqual(req['method'], 'library.search')
        with self.assertRaises(ValueError):
            self.configure('literature', dict(root=str(self.home / 'absent')), literature='discard')
        self.assertEqual(S.secret('literature'), 'reader_fixture')
        S.putpref('reader', str(first))
        with self.assertRaises(ValueError):
            self.configure('literature', dict(root=str(second)))
        S.putpref('reader', None)
        self.configure('literature', dict(root=str(second)))
        self.assertFalse(S.secret('literature'))
        with self.assertRaises(ValueError):
            self.call('literature', query='fixture')
        self.configure('literature', dict(root=str(second)), literature='second_fixture')
        S.putpref('kingDir', str(first))  # Independent path drift must also fail closed.
        with self.assertRaises(ValueError):
            self.call('literature', query='fixture')
        self.assertEqual(self.child.call_count, 1)
        self.assertFalse(self.connections)


class Attachments(Desktop):
    def setUp(self):
        super().setUp()
        self.files = self.home / 'Attachments'
        self.files.mkdir()
        self.slide = self.files / 'fixture.pptx'
        self.path = self.slide.relative_to(self.home).as_posix()

    def test_ppt_text_order_and_deduplicated_snapshots(self):
        with ZipFile(self.slide, 'w') as z:
            z.writestr('ppt/slides/slide10.xml', '<s xmlns="urn:fixture"><t>第十页</t></s>')
            z.writestr('ppt/slides/slide2.xml', '<s xmlns="urn:fixture"><t>A &amp; B</t><t>二</t></s>')
            z.writestr('ppt/notesSlides/notesSlide2.xml', '<s xmlns="urn:fixture"><t>not requested</t></s>')
        original = self.slide.read_bytes()
        self.assertEqual(self.call('indexPpt', path=self.path),
                         [dict(page=2, text='A & B 二'), dict(page=10, text='第十页')])
        self.assertEqual(list((self.home / 'Snapshots').iterdir()), [])
        first = self.call('snapshot', path=self.path)
        self.assertEqual(first['hash'], hashlib.sha256(original).hexdigest())
        self.assertEqual(self.call('snapshot', path=self.path)['id'], first['id'])
        self.assertEqual(self.slide.read_bytes(), original)
        self.assertEqual(len(list((self.home / 'Snapshots').iterdir())), 1)
        with ZipFile(self.slide, 'a') as z:
            z.writestr('ppt/slides/slide11.xml', '<s xmlns="urn:fixture"><t>addition</t></s>')
        second = self.call('snapshot', path=self.path)
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual((self.home / 'Snapshots' / first['id']).read_bytes(), original)
        self.assertEqual(self.call('load')['rev'], 0)
        self.child.assert_not_called()

    def test_source_documents_and_invalid_presentations_are_not_copied(self):
        for name in ('fixture.PDF', 'fixture.nxml'):
            (self.files / name).write_bytes(b'fixture')
            with self.assertRaises(ValueError):
                self.call('snapshot', path='Attachments/'+name)
        with ZipFile(self.slide, 'w') as z:
            z.writestr('ppt/slides/slide1.xml', '<!DOCTYPE s><s/>')
        with self.assertRaises(ValueError):
            self.call('indexPpt', path=self.path)
        self.assertEqual(list((self.home / 'Snapshots').iterdir()), [])
        self.assertFalse(self.connections)


class LocalModel(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self):
        size = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(size)
        self.server.received.append((self.command, self.path, self.headers.get('Authorization'), body))
        if self.path.startswith('/redirect/'):
            self.send_response(302)
            self.send_header('Location', '/no-follow')
            payload = b''
        else:
            self.send_response(200)
            payload = S.dump(dict(choices=[dict(message=dict(content='本机响应'))])).encode()
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_POST = do_GET = reply


class ModelTransport(Desktop):
    def setUp(self):
        super().setUp()
        self.http = ThreadingHTTPServer(('127.0.0.1',0), LocalModel)
        self.addCleanup(self.http.server_close)
        self.http.received = []
        self.allowed = self.http.server_address
        self.url = 'http://127.0.0.1:%d' % self.http.server_port
        thread = threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.http.shutdown)

    def test_model_payload_and_explicit_call(self):
        self.configure('ai', dict(url=self.url+'/v1', model='test'), ai='model_fixture')
        self.assertEqual(self.http.received, [])
        self.assertEqual(self.call('ai', system='role', user='测试内容'), '本机响应')
        self.assertEqual(len(self.http.received), 1)
        method, path, auth, payload = self.http.received[0]
        self.assertEqual((method, path, auth), ('POST', '/v1/chat/completions', 'Bearer model_fixture'))
        self.assertEqual(json.loads(payload), dict(model='test', stream=False, messages=[
            dict(role='system', content='role'), dict(role='user', content='测试内容')]))
        self.configure('ai', dict(url=self.url+'/v1/chat/completions', model='changed'))
        self.call('ai', system='role', user='other')
        self.assertEqual(self.http.received[-1][1:3], ('/v1/chat/completions', None))
        with self.assertRaises(ValueError):
            self.call('ai', system='', user='x'*250001)
        self.assertEqual(len(self.http.received), 2)

    def test_redirect_never_receives_content_or_authorization(self):
        self.configure('ai', dict(url=self.url+'/redirect', model='test'), ai='model_fixture')
        with self.assertRaisesRegex(ValueError, '302'):
            self.call('ai', system='role', user='synthetic')
        self.assertEqual([r[1] for r in self.http.received], ['/redirect/chat/completions'])
        self.assertEqual(self.connections, [self.allowed])


if __name__ == '__main__':
    unittest.main()
