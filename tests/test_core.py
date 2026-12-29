"""Offline integration tests. Only temporary libraries and a loopback DAV stub."""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import links
import merge
import mobile
import store as S


def fixture():
    doc = S.empty()
    doc['topics'] = [dict(id='public', name='Shared'), dict(id='other', name='Hidden topic')]
    doc['nodes'] = [
        dict(id='one', name='Shared node', topics=['public', 'other'], summary='v1', logic='alpha', modified='2026-01-01',
             comments=[dict(id='c0', text='global'), dict(id='c1', text='Hidden comment', topic='other')],
             notes=[dict(id='n0', text='visible', topic='public', source='Hidden private source'),
                    dict(id='n1', text='Hidden note', topic='other')],
             refs=[dict(id='r0', topic='public', title='Fixture', page='3', doi='fixture/a', paperId='42'),
                   dict(id='r1', topic='other', title='Hidden reference')],
             files=[dict(id='f0', label='figure', path='Hidden path'),
                    dict(id='f1', label='Hidden file', topic='other')],
             repos=[dict(url='https://github.com/example/Hidden')]),
        dict(id='two', name='Second node', topics=['public']),
        dict(id='three', name='Hidden node', topics=['other'])
    ]
    doc['edges'] = [
        {'id':'e1', 'from':'one', 'to':'two', 'type':'visible'},
        {'id':'e2', 'from':'one', 'to':'three', 'type':'Hidden edge'},
        {'id':'e3', 'from':'two', 'to':'one', 'type':'Hidden context', 'topic':'other'}
    ]
    return doc


class IsolatedLibrary(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        data = self.home / 'Data'
        self.enterContext(patch.multiple(S, HOME=self.home, DATA=data, DB=data/'library.sqlite3'))
        S.init()
        S.commit(fixture(), 0, 'fixture')

    def update(self, **fields):
        a = S.load()
        a['doc']['nodes'][0].update(fields)
        return S.commit(a['doc'], a['rev'], 'change')['rev']


class Revisions(IsolatedLibrary):
    def test_undo_preserves_later_edits(self):
        batch = self.update(summary='temporary', modified='2026-02-01')
        notes = S.load()['doc']['nodes'][0]['notes']
        notes.append(dict(id='later', text='keep'))
        current = self.update(notes=notes, modified='2026-02-02')
        S.undo(dict(target=batch, rev=current))
        state = S.load()
        n = state['doc']['nodes'][0]
        self.assertEqual(n['summary'], 'v1')
        self.assertEqual(n['modified'], '2026-02-02')
        self.assertEqual(n['notes'][-1]['text'], 'keep')
        self.assertEqual(state['rev'], current + 1)
        self.assertEqual(S.history()[0]['meta']['undo'], batch)
        self.assertEqual(S.load(batch)['doc']['nodes'][0]['summary'], 'temporary')

    def test_undo_conflicting_edit_and_stale_save(self):
        batch = self.update(summary='temp')
        current = self.update(summary='keep')
        before = S.load()
        with self.assertRaises(ValueError):
            S.undo(dict(target=batch, rev=current))
        with self.assertRaises(ValueError):
            S.commit(fixture(), batch, 'stale')
        self.assertEqual(S.load(), before)

    def test_snapshot_restore_is_new_revision(self):
        snap = Path(S.backup()).name
        rev = self.update(logic='improved')
        S.restore(dict(name=snap, rev=rev))
        self.assertEqual(S.load(), dict(doc=fixture(), rev=rev + 1))
        self.assertEqual(S.load(rev)['doc']['nodes'][0]['logic'], 'improved')

    def test_merge_independent_fields_notes_and_delete_conflict(self):
        base = fixture()
        left, right = deepcopy(base), deepcopy(base)
        left['nodes'][0]['notes'].append(dict(id='left', text='keep left'))
        right['nodes'][0]['notes'].append(dict(id='right', text='keep right'))
        right['nodes'][0]['logic'] = 'beta'
        new = merge.join(base, left, right)
        self.assertEqual([n['id'] for n in new['nodes'][0]['notes']], ['n0','n1','left','right'])
        self.assertEqual(new['nodes'][0]['logic'], 'beta')
        left['nodes'][0]['deleted'] = True
        with self.assertRaises(ValueError):
            merge.join(base, left, right)
        del left['nodes'][0]
        with self.assertRaises(ValueError):
            merge.join(base, left, right)


class Phone(IsolatedLibrary):
    def setUp(self):
        super().setUp()
        self.device = SimpleNamespace(topics=['public'], write=False, session_id='a'*32)
        self.req = dict(op='append', topic='public', node='one', field='notes', text='mobile',
                        id='unique', session=self.device.session_id)

    def test_read_scope(self):
        view = mobile.handle(self.device, {'op':'read'})
        self.assertEqual(view['session'], self.device.session_id)
        self.assertFalse(view['write'])
        self.assertEqual([v['id'] for v in view['topics']], ['public'])
        self.assertEqual([n['id'] for n in view['nodes']], ['one', 'two'])
        n = view['nodes'][0]
        self.assertEqual(n['topics'], ['public'])
        self.assertEqual([r['text'] for r in n['comments']], ['global'])
        self.assertEqual([r['text'] for r in n['notes']], ['visible'])
        self.assertEqual(n['files'], ['figure'])
        self.assertEqual([e['type'] for e in view['edges']], ['visible'])
        self.assertNotIn('Hidden', S.dump(view))
        self.assertNotIn('paperId', S.dump(view))
        self.assertEqual(S.load()['rev'], 1)

    def test_reference_open_request_is_scoped(self):
        req = {**self.req, 'op':'open', 'ref':'r0'}
        self.assertTrue(mobile.handle(self.device, req))
        self.assertEqual(S.getpref('openRequest'), dict(node='one', ref='r0'))
        with self.assertRaises(ValueError):
            mobile.handle(self.device, {**req, 'ref':'r1'})
        self.assertEqual(S.load()['rev'], 1)

    def test_repair_does_not_replay_older_offline_queue(self):
        self.device.write = True
        old = mobile.handle(self.device, {'op':'read'})
        self.assertTrue(old['write'])
        self.device.session_id = 'b'*32
        view = mobile.handle(self.device, {'op':'read'})
        self.assertNotEqual(old['session'], view['session'])
        for req in (self.req, {**self.req, 'op':'open', 'ref':'r0'},
                    {k:v for k,v in self.req.items() if k!='session'}):
            with self.assertRaises(ValueError):
                mobile.handle(self.device, req)
        self.assertEqual(S.load()['rev'], 1)
        self.assertIsNone(S.getpref('openRequest'))
        current = {**self.req, 'session':view['session'], 'text':'current'}
        self.assertTrue(mobile.handle(self.device, current))
        self.assertTrue(mobile.handle(self.device, current))
        self.assertEqual(S.load()['rev'], 2)
        self.assertEqual(S.load()['doc']['nodes'][0]['notes'][-1]['text'], 'current')

    def test_write_scope_and_retry(self):
        with self.assertRaises(ValueError):
            mobile.handle(self.device, self.req)
        self.device.write = True
        for change in (dict(field='logic'), dict(topic='other'), dict(node='three'),
                       dict(text=' '), dict(text='x'*10001), dict(op='unknown'), dict(id='')):
            with self.subTest(change=list(change)):
                with self.assertRaises((ValueError, StopIteration)):
                    mobile.handle(self.device, {**self.req, **change})
        self.assertEqual(S.load()['rev'], 1)
        for _ in range(2):
            self.assertTrue(mobile.handle(self.device, self.req))
        self.assertEqual(S.load()['rev'], 2)
        self.assertTrue(mobile.handle(self.device, {**self.req, 'field':'comments', 'id':'another'}))
        a = S.load()
        self.assertEqual(a['rev'], 3)
        self.assertEqual(a['doc']['nodes'][0]['notes'][-1]['text'], 'mobile')
        self.assertEqual(a['doc']['nodes'][0]['comments'][-1]['topic'], 'public')


class Reader(IsolatedLibrary):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.multiple(links, ticket={}, queue=None, back=None))
        self.reader = self.home / 'reader'
        self.web = self.reader / '_runtime'
        self.assets = self.web / 'assets243'
        self.assets.mkdir(parents=True)
        (self.reader / '我是文献大王.exe').touch()
        self.ui = self.web / 'ui.html'
        self.old = '<html>function selectPaper(){}function renderDetails251(){}</html>'
        self.ui.write_text(self.old, encoding='utf8')
        self.server = SimpleNamespace(server_port=12345)
        self.run_app = self.enterContext(patch.object(links.os, 'startfile', create=True))

    def pair(self):
        links.dispatch(dict(op='pair', on=True, root=str(self.reader)), self.server)

    def test_pair_check_and_restore(self):
        self.pair()
        self.pair()
        self.assertEqual(self.ui.read_text('utf8').count(links.mark), 1)
        session = json.loads((self.assets/'aaSession.js').read_text('utf8'))
        self.assertEqual(session['acePort'], self.server.server_port)
        h = SimpleNamespace(command='POST', headers={'Origin':'http://127.0.0.1:12346'})
        self.assertFalse(links.check(h))
        h.headers['X-AA-Link'] = session['key']
        self.assertTrue(links.check(h))
        h.headers['Origin'] = 'https://outside.invalid'
        self.assertFalse(links.check(h))
        links.dispatch(dict(op='pair', on=False), self.server)
        self.assertEqual(self.ui.read_text('utf8'), self.old)
        self.assertFalse((self.assets/'aaLink.js').exists())
        self.assertFalse(links.ticket)

    def test_two_way_jump_and_mismatch(self):
        jump = dict(op='jump', node='one', index=0)
        with self.assertRaises(ValueError):
            links.dispatch(jump, self.server)
        self.pair()
        links.dispatch(jump, self.server)
        msg = links.callback(dict(op='poll'))
        self.assertEqual(msg, dict(paper=42, title='Fixture', doi='fixture/a', page='3'))
        self.assertFalse(links.callback(dict(op='poll')))
        self.run_app.assert_not_called()
        self.assertFalse(links.callback(dict(op='links', **{**msg, 'doi':'fixture/b'})))
        self.assertFalse(links.callback(dict(op='links', **{**msg, 'paper':99})))
        self.assertEqual(links.callback(dict(op='links', **msg))[0]['node'], 'one')
        self.assertFalse(links.callback(dict(op='back', node='three', **msg)))
        self.assertTrue(links.callback(dict(op='back', node='one', **msg)))
        self.assertEqual(links.dispatch(dict(op='readerCheck'), self.server)['node'], 'one')
        self.assertFalse(links.dispatch(dict(op='readerCheck'), self.server))
        self.assertEqual(S.load()['rev'], 1)
        links.retire()
        self.assertFalse(links.ticket)


class DavStub(BaseHTTPRequestHandler):
    """A loopback file endpoint enforcing strong conditional writes."""
    def log_message(self, *args):
        pass

    def reply(self, code, payload=b''):
        self.send_response(code)
        if self.server.tag is not None:
            self.send_header('ETag', self.server.tag)
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path != '/dav/AlgorithmAce-v1.bin':
            return self.reply(400)
        if self.server.payload is None:
            return self.reply(404)
        self.reply(200, self.server.payload)

    def do_PUT(self):
        data = self.rfile.read(int(self.headers['Content-Length']))
        srv = self.server
        match, none = self.headers.get('If-Match'), self.headers.get('If-None-Match')
        srv.requests.append((match, none))
        # Simulate a second computer writing after GET and before PUT.
        if srv.race is not None:
            srv.payload, srv.tag = srv.race, '"other"'
            srv.race = None
        if srv.payload is None:
            if none != '*' or match is not None:
                return self.reply(412)
        elif match != srv.tag or none is not None:
            return self.reply(412)
        srv.payload = data
        srv.tag = '"v%d"' % len(srv.requests)
        self.reply(204)


class Dav(IsolatedLibrary):
    def setUp(self):
        super().setUp()
        self.pw = 'temporary fixture only'
        self.enterContext(patch.object(S, 'secret', side_effect=lambda k: {'davkey':self.pw, 'davpass':'fixture'}[k]))
        self.stub = ThreadingHTTPServer(('127.0.0.1', 0), DavStub)
        self.addCleanup(self.stub.server_close)
        self.stub.race = self.stub.payload = self.stub.tag = None
        self.stub.requests = []
        self.srv = threading.Thread(target=self.stub.serve_forever, args=(0.02,), daemon=True)
        self.srv.start()
        self.addCleanup(self.srv.join, 2)
        self.addCleanup(self.stub.shutdown)
        url = 'http://127.0.0.1:%d/dav/' % self.stub.server_port
        S.putpref('dav', dict(url=url, user='fixture'))

    def test_encrypted_roundtrip(self):
        doc = fixture()
        blob = merge.encrypt(doc, self.pw)
        self.assertEqual(merge.decrypt(blob, self.pw), doc)
        with self.assertRaises(ValueError):
            merge.decrypt(blob, 'another test fixture')
        with self.assertRaises(ValueError):
            merge.decrypt(blob[:-1], self.pw)

    def test_create_update_merge_and_diff(self):
        self.assertFalse(merge.sync()['reload'])
        self.assertEqual(self.stub.requests, [(None, '*')])
        self.assertEqual(merge.decrypt(self.stub.payload, self.pw), fixture())
        remote = fixture()
        remote['nodes'][0]['logic'] = 'remote'
        self.stub.payload = merge.encrypt(remote, self.pw)
        self.stub.tag = '"remote"'
        self.update(summary='local')
        diff = merge.sync('diff')
        self.assertTrue(diff['base'])
        self.assertEqual(diff['etag'], '"remote"')
        self.assertEqual(len(self.stub.requests), 1)
        self.assertTrue(merge.sync()['reload'])
        self.assertEqual(self.stub.requests[-1], ('"remote"', None))
        local = S.load()['doc']
        self.assertEqual(local['nodes'][0]['logic'], 'remote')
        self.assertEqual(local['nodes'][0]['summary'], 'local')
        self.assertEqual(merge.decrypt(self.stub.payload, self.pw), local)
        self.assertTrue(merge.sync('diff')['same'])
        self.assertFalse(merge.sync()['reload'])
        self.assertEqual(len(self.stub.requests), 2)

    def test_concurrent_update_rejected_then_retry(self):
        merge.sync()
        self.update(summary='local')
        other = fixture()
        other['nodes'][0]['logic'] = 'remote'
        second_write = merge.encrypt(other, self.pw)
        self.stub.race = second_write
        before = S.load()
        with self.assertRaises(HTTPError) as error:
            merge.sync()
        self.assertEqual(error.exception.code, 412)
        self.assertEqual(self.stub.requests[-1], ('"v1"', None))
        self.assertEqual(self.stub.payload, second_write)
        self.assertEqual(S.load(), before)
        self.assertTrue(merge.sync()['reload'])
        self.assertEqual(self.stub.requests[-1], ('"other"', None))
        self.assertEqual(S.load()['doc']['nodes'][0]['summary'], 'local')
        self.assertEqual(S.load()['doc']['nodes'][0]['logic'], 'remote')

    def test_concurrent_create_and_missing_remote(self):
        self.stub.race = merge.encrypt(fixture(), self.pw)
        with self.assertRaises(HTTPError) as error:
            merge.sync()
        self.assertEqual(error.exception.code, 412)
        self.assertEqual(self.stub.requests, [(None, '*')])
        self.assertFalse(merge.sync()['reload'])
        self.stub.payload = self.stub.tag = None
        with self.assertRaises(ValueError):
            merge.sync()
        self.assertEqual(len(self.stub.requests), 1)

    def test_stale_version_or_weak_tag_fails_closed(self):
        merge.sync()
        original = self.stub.payload
        diff = merge.sync('diff')
        self.update(summary='new')
        with self.assertRaises(ValueError):
            merge.sync('push', diff)
        diff = merge.sync('diff')
        self.stub.tag = '"different"'
        with self.assertRaises(ValueError):
            merge.sync('pull', diff)
        for invalid in (None, 'W/"weak"'):
            self.stub.tag = invalid
            with self.assertRaises(ValueError):
                merge.sync()
        self.assertEqual(self.stub.payload, original)
        self.assertEqual(len(self.stub.requests), 1)
        self.assertEqual(S.load()['doc']['nodes'][0]['summary'], 'new')


if __name__ == '__main__':
    unittest.main()
