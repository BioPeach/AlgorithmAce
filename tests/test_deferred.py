"""Per-batch MCP targeting with an empty, temporary research library."""
import copy
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import assistant as X
import store as S


class DeferredTargets(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name)
        data = home / 'Data'
        self.enterContext(patch.multiple(S, HOME=home, DATA=data, DB=data/'library.sqlite3'))
        self.model = self.enterContext(patch.object(S, 'ai', side_effect=AssertionError('unexpected model call')))
        self.remote = self.enterContext(patch.object(S, 'remote', side_effect=AssertionError('unexpected network call')))
        S.init()

    def tearDown(self):
        self.model.assert_not_called()
        self.remote.assert_not_called()

    def local(self, op, **kw):
        return X.dispatch(dict(op='assistant.'+op, **kw))

    def add_existing(self):
        doc = S.empty()
        doc['topics'] = [dict(id='a', name='目标 A'), dict(id='b', name='目标 B'),
                         dict(id='c', name='未选目标', desc='HIDDEN_DESCRIPTION')]
        doc['nodes'] = [dict(id='original', name='未授权节点', topics=['c'], notes=[dict(text='HIDDEN_NOTE')])]
        S.commit(doc, 0, 'fixture')
        return doc

    def message(self, rid='first', **extra):
        payload = dict(request_id=rid, instruction='总结这个进算法', draft=copy.deepcopy(X.DRAFT))
        return dict(payload, **extra)

    def pending(self):
        rows = self.local('config')['pending']
        self.assertEqual(len(rows), 1)
        return rows[0]['id']

    def stdio(self, key, methods, codex=False):
        requests = [dict(jsonrpc='2.0', method='initialize', id=1),
                    dict(jsonrpc='2.0', method='tools/list', id=2)]
        for name, args in methods:
            requests.append(dict(jsonrpc='2.0', method='tools/call', id=len(requests)+1,
                                 params=dict(name=name, arguments=args)))
        # Run the same JSON-lines transport as the packaged MCP without starting
        # any other process or reading the machine's client configuration.
        incoming = BytesIO(('\n'.join(map(X.dump, requests))+'\n').encode())
        outgoing = BytesIO()
        streams = SimpleNamespace(stdin=SimpleNamespace(buffer=incoming),
                                  stdout=SimpleNamespace(buffer=outgoing))
        with patch.object(X, 'sys', streams), patch.object(X, 'os', SimpleNamespace(environ={'ALGORITHM_ACE_KEY':key})):
            X.stdio(codex=codex)
        replies = [json.loads(line) for line in outgoing.getvalue().splitlines()]
        self.assertEqual([r['id'] for r in replies], [r['id'] for r in requests])
        self.assertNotIn(key, X.dump(replies))
        return [row['result'] for row in replies]

    def test_dedicated_codex_setup_is_idempotent_and_revocation_is_final(self):
        # A fake device credential vault. No OS or real client configuration is used.
        vault = {}

        def protect(raw, decrypt=False):
            if decrypt:
                return vault[raw]
            key = ('fixture-%d' % len(vault)).encode()
            vault[key] = raw
            return key

        with patch.object(S, 'protect', side_effect=protect):
            X.link_codex()
            X.link_codex()
            cfg = self.local('config')
            self.assertEqual(len(cfg['grants']), 1)
            self.assertTrue(cfg['grants'][0]['deferred'])
            self.assertEqual(len(vault), 1)
            raw_key = next(iter(vault.values())).decode()
            self.assertNotIn(raw_key, X.dump(cfg))
            results = self.stdio('unrelated-environment-credential', [
                ('propose', self.message()), ('search', {})], codex=True)
            self.assertNotIn(raw_key, X.dump(results))
            tools = {v['name']:v for v in results[1]['tools']}
            self.assertTrue({'propose','receipt','instructions'} <= tools.keys())
            self.assertFalse({'search','node','comparisons'} & tools.keys())
            self.assertFalse({'topics','code','newTopic'} & tools['propose']['inputSchema']['properties'].keys())
            self.assertEqual(json.loads(results[2]['content'][0]['text'])['status'], 'pending')
            self.assertTrue(results[3]['isError'])
            self.local('revoke', id=cfg['grants'][0]['id'])
            with self.assertRaises(ValueError):
                self.stdio('unrelated-environment-credential', [], codex=True)
            self.assertEqual(self.local('count'), 0)
            self.assertFalse(self.local('config')['grants'])
            self.assertEqual(S.load(), dict(rev=0, doc=S.empty()))

    def test_deferred_grant_cannot_double_as_a_read_grant(self):
        self.add_existing()
        args = dict(kind='mcp', name='fixture', deferred=True, topics=[], propose=True)
        for change in [dict(details=True), dict(topics=['a']), dict(topic='a'), dict(newTopic='B'), dict(propose=False)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.local('grant', **dict(args, **change))
        self.assertFalse(self.local('config')['grants'])

    def grant(self):
        reply = self.local('grant', kind='mcp', name='Codex fixture',
                           deferred=True, topics=[], propose=True)
        self.assertTrue(reply['deferred'])
        self.assertIn('import.propose', reply['permissions'])
        self.assertNotIn('details.read', reply['permissions'])
        return reply

    def propose(self, g, **kw):
        result = X.bridge('propose', self.message(**kw), g['key'])
        self.assertEqual(result['status'], 'pending')
        return self.pending()

    def prepare(self, request_id, topics=(), name=''):
        target = dict(id=request_id, topics=list(topics), newTopic=name)
        view = self.local('preview', **target)
        params = dict(target, rev=view['rev'], fingerprint=view.get('fingerprint'), confirmed=True)
        return view, params

    def test_empty_grant_and_json_lines_transport(self):
        g = self.grant()
        cfg = self.local('config')
        self.assertEqual(len(cfg['grants']), 1)
        self.assertTrue(cfg['grants'][0]['deferred'])
        self.assertFalse(cfg['grants'][0]['topics'])
        results = self.stdio(g['key'], [
            ('topics', {}), ('instructions', {}), ('search', {}),
            ('propose', self.message()), ('receipt', dict(request_id='first'))])
        self.assertIn('propose', [t['name'] for t in results[1]['tools']])
        decoded = lambda i: json.loads(results[i]['content'][0]['text'])
        self.assertTrue(decoded(2)['deferred'])
        self.assertEqual(decoded(2)['topics'], [])
        self.assertTrue(decoded(3)['rules'])
        self.assertTrue(results[4]['isError'])
        self.assertEqual(decoded(5)['status'], 'pending')
        self.assertEqual(decoded(6)['status'], 'pending')
        self.assertTrue(self.local('config')['pending'][0]['deferred'])
        self.assertEqual(S.load(), dict(rev=0, doc=S.empty()))

    def test_no_catalog_access_even_after_topics_appear(self):
        g = self.grant()
        before = self.add_existing()
        for method,args in [('search', {}), ('node', dict(id='original')),
                            ('comparisons', {}), ('topics', dict(topics=['a']))]:
            with self.subTest(method=method):
                with self.assertRaises((ValueError, PermissionError)):
                    X.bridge(method, args, g['key'])
        scope = X.bridge('topics', {}, g['key'])
        self.assertTrue(scope['deferred'])
        self.assertEqual(scope['topics'], [])
        self.assertNotIn('未选目标', X.dump(scope))
        self.assertNotIn('HIDDEN', X.dump(X.bridge('instructions', {}, g['key'])))
        self.assertEqual(S.load(), dict(rev=1, doc=before))

    def test_review_only_and_plugin_instructions_are_public(self):
        self.local('preset', trigger='PRIVATE_TRIGGER', preset='PRIVATE_PROMPT 总结这个进算法')
        g = self.grant()
        reply = self.stdio(g['key'], [('instructions', {})])[2]
        public = json.loads(reply['content'][0]['text'])
        self.assertTrue(public['deferred'])
        self.assertNotIn('PRIVATE_', X.dump(public))
        self.assertEqual(public['trigger'], X.DEFAULT_CALL)
        self.assertIn(X.base_text(public=True), public['rules'])
        with self.assertRaises(ValueError):
            X.bridge('propose', self.message(instruction='PRIVATE_TRIGGER'), g['key'])
        self.propose(g)
        self.add_existing()
        plugin = self.local('grant', kind='plugin', topics=['a'],
                            manifest=dict(id='test.review', api=1, name='test', permissions=['import.propose']))
        reply = X.bridge('instructions', {}, plugin['key'], 'plugin', 'test.review')
        self.assertNotIn('PRIVATE_', X.dump(reply))
        self.assertEqual(reply['trigger'], X.DEFAULT_CALL)
        fixed = self.local('grant', kind='mcp', topics=['a'], propose=True)
        reply = X.bridge('instructions', {}, fixed['key'])
        self.assertEqual(reply['rules'], 'PRIVATE_PROMPT PRIVATE_TRIGGER')

    def test_only_the_distributed_prompt_is_shared(self):
        shipped = (Path(S.ROOT) / 'Docs' / 'prompt.txt').read_text('utf-8-sig').strip()
        self.assertEqual(X.base_text(public=True), shipped)
        with tempfile.TemporaryDirectory() as folder, patch.object(S, 'ROOT', Path(folder)):
            path = S.ROOT / 'Docs' / 'prompt.txt'
            path.parent.mkdir()
            path.write_text('PRIVATE_EDIT', encoding='utf8')
            self.assertEqual(X.base_text(), 'PRIVATE_EDIT')
            self.assertNotIn('PRIVATE_EDIT', X.base_text(public=True))

    def test_legacy_pending_drafts_cannot_preselect_a_target(self):
        g = self.grant()
        rid = self.propose(g)
        with X.local() as c:
            body = json.loads(X.queued(c, rid)['payload'])
            body['draft']['nodes'][0]['notes'] = [dict(topic='a', text='fixture')]
            c.execute('UPDATE requests SET payload=? WHERE id=?', (X.dump(body), rid))
        self.assertTrue(self.local('preview', id=rid)['needsTarget'])
        with self.assertRaisesRegex(ValueError, '预选目标'):
            self.prepare(rid, name='test')
        self.local('reject', id=rid)
        self.assertEqual(S.load(), dict(rev=0, doc=S.empty()))

    def test_trigger_and_target_must_not_be_supplied_by_client(self):
        self.add_existing()
        g = self.grant()
        for changes in [dict(instruction='帮我读这段对话'), dict(instruction='只预览，不入库'),
                        dict(instruction='举例说明总结这个进算法'), dict(topics=['a']),
                        dict(topic='a'), dict(newTopic='new'), dict(topics=[]), dict(code='not-an-authorization')]:
            with self.subTest(changes=changes):
                with self.assertRaises((ValueError, PermissionError)):
                    X.bridge('propose', self.message(**changes), g['key'])
        with self.assertRaises((ValueError, PermissionError)):
            self.local('oneTime', id=g['id'])
        self.assertEqual(self.local('count'), 0)
        self.assertEqual(S.load()['rev'], 1)

    def test_empty_review_cannot_commit_without_local_target(self):
        g = self.grant()
        rid = self.propose(g)
        view = self.local('preview', id=rid)
        self.assertTrue(view['deferred'])
        self.assertTrue(view['needsTarget'])
        self.assertFalse(view['changed'])
        self.assertFalse(view.get('fingerprint'))
        self.assertFalse(view['details'])
        self.assertEqual(view['payload']['topics'], [])
        self.assertEqual(view['payload']['instruction'], self.message()['instruction'])
        self.assertEqual(view['payload']['draft'], X.DRAFT)
        with self.assertRaises(ValueError):
            self.local('commit', id=rid, rev=view['rev'], topics=[], newTopic='  ', confirmed=True)
        self.assertEqual(self.local('count'), 1)
        self.assertEqual(S.load(), dict(rev=0, doc=S.empty()))

    def test_new_topic_is_created_with_content_in_one_revision(self):
        g = self.grant()
        rid = self.propose(g)
        view, args = self.prepare(rid, name='本机新目标')
        self.assertTrue(view['changed'])
        self.assertTrue(args['fingerprint'])
        self.assertEqual(view['meta']['added'], 2)
        self.assertEqual(S.load(), dict(rev=0, doc=S.empty()))
        # Previewing again must not invalidate the first preview by minting a different ID.
        self.assertEqual(self.prepare(rid, name='本机新目标')[1]['fingerprint'], args['fingerprint'])
        with self.assertRaises(ValueError):
            self.local('commit', **dict(args, confirmed=False))
        with self.assertRaises(ValueError):
            self.local('commit', **dict(args, newTopic='被调换的目标'))
        self.assertEqual(S.load()['rev'], 0)
        res = self.local('commit', **args)
        self.assertTrue(res['changed'])
        self.assertEqual(res['rev'], 1)
        doc = S.load()['doc']
        self.assertEqual([t['name'] for t in doc['topics']], ['本机新目标'])
        target = doc['topics'][0]['id']
        self.assertEqual(len(doc['nodes']), 2)
        self.assertEqual(len(doc['edges']), 1)
        self.assertEqual(len(doc['comparisons']), 1)
        for row in doc['nodes']+doc['comparisons']:
            self.assertEqual(row['topics'], [target])
        self.assertEqual(self.local('count'), 0)
        receipt = X.bridge('receipt', dict(request_id='first'), g['key'])
        self.assertEqual(receipt['status'], 'approved')
        self.assertTrue(receipt['receipt']['changed'])
        self.assertNotIn('本机新目标', X.dump(receipt))
        self.assertNotIn(target, X.dump(receipt))
        self.assertFalse(X.bridge('topics', {}, g['key'])['topics'])
        self.assertTrue(X.bridge('propose', self.message(), g['key'])['duplicate'])
        with self.assertRaises(ValueError):
            self.local('commit', **args)
        self.assertEqual(S.load()['rev'], 1)
        S.undo(dict(target=1, rev=1))
        self.assertEqual(S.load()['doc'], S.empty())

    def test_each_batch_requires_its_own_selection(self):
        self.add_existing()
        g = self.grant()
        rid = self.propose(g)
        view, args = self.prepare(rid, ['a'])
        self.assertTrue(view['changed'])
        with self.assertRaises(ValueError):
            self.local('commit', **dict(args, topics=['b']))
        with self.assertRaises(ValueError):
            self.local('commit', **dict(args, topics=['a'], newTopic='额外目标'))
        self.local('commit', **args)
        rid2 = self.propose(g, rid='second', draft={'nodes':[dict(name='另一批')]})
        self.assertTrue(self.local('preview', id=rid2)['needsTarget'])
        _, next_args = self.prepare(rid2, ['b'])
        self.local('commit', **next_args)
        doc = S.load()['doc']
        self.assertEqual(len(doc['topics']), 3)
        self.assertEqual([n['topics'] for n in doc['nodes']], [['c'], ['a'], ['a'], ['b']])
        self.assertFalse(X.bridge('topics', {}, g['key'])['topics'])

    def test_existing_and_new_target_can_share_the_same_nodes(self):
        original = self.add_existing()
        g = self.grant()
        rid = self.propose(g)
        view, args = self.prepare(rid, ['a','b'], '第三个适用目标')
        self.assertEqual(view['meta']['comparisons'], 1)
        self.assertEqual(S.load()['doc'], original)
        self.local('commit', **args)
        doc = S.load()['doc']
        self.assertEqual(doc['nodes'][0], original['nodes'][0])
        self.assertEqual(len(doc['nodes']), 3)
        self.assertEqual(len(doc['topics']), 4)
        extra = next(t['id'] for t in doc['topics'] if t['name']=='第三个适用目标')
        for row in doc['nodes'][1:]+doc['comparisons']:
            self.assertEqual(set(row['topics']), {'a','b',extra})
        self.assertEqual(S.load()['rev'], 2)

    def test_duplicate_or_missing_target_and_stale_preview(self):
        original = self.add_existing()
        g = self.grant()
        rid = self.propose(g)
        with self.assertRaises(ValueError):
            self.prepare(rid, name='  目标 A  ')
        with self.assertRaises(ValueError):
            self.prepare(rid, ['missing'])
        _, args = self.prepare(rid, ['a'], '待选')
        original['topics'][0]['name'] = '后来改名'
        S.commit(original, 1, 'changed after preview')
        with self.assertRaises(ValueError):
            self.local('commit', **args)
        self.assertEqual(S.load(), dict(rev=2, doc=original))
        self.assertEqual(self.local('count'), 1)

    def test_draft_references_cannot_expand_the_locally_selected_scope(self):
        original = self.add_existing()
        g = self.grant()
        # The client must remove all preselected targets before submission.
        for table, field in [('nodes','topics'), ('edges','topic'), ('comparisons','topics')]:
            candidate = copy.deepcopy(X.DRAFT)
            candidate[table][0][field] = ['c'] if field=='topics' else 'c'
            with self.subTest(table=table), self.assertRaisesRegex(ValueError, '预选目标'):
                X.bridge('propose', self.message(draft=candidate), g['key'])
        self.assertEqual(self.local('count'), 0)
        # A reference to an existing node still needs to be inside the user's actual choice.
        draft = {'nodes':[
            dict(id='original', notes=['不能补入其他目标']),
            dict(key='N3', name='允许的记录', notes=['本次选取'])
        ]}
        rid = self.propose(g, draft=draft)
        view, args = self.prepare(rid, ['a'])
        self.assertTrue(view['changed'])
        self.assertGreaterEqual(view['meta']['pending'], 1)
        self.local('commit', **args)
        doc = S.load()['doc']
        self.assertEqual(doc['nodes'][0], original['nodes'][0])
        self.assertEqual(len(doc['nodes']), 2)
        self.assertEqual(doc['nodes'][1]['topics'], ['a'])
        self.assertEqual(doc['nodes'][1]['name'], '允许的记录')
        receipt = X.bridge('receipt', dict(request_id='first'), g['key'])
        self.assertNotIn('未授权节点', X.dump(receipt))

    def test_nested_preselection_rejected_before_queueing(self):
        g = self.grant()
        for key, value in [('topic', 'a'), ('newTopic', 'B'), ('topics', ['a']), ('topic', '')]:
            for sub in ('notes','comments','refs','files'):
                with self.subTest(key=key, sub=sub), self.assertRaisesRegex(ValueError, '预选目标'):
                    draft = {'nodes':[{'name':'fixture', sub:[{key:value}]}]}
                    X.bridge('propose', self.message(draft=draft), g['key'])
        self.assertEqual(self.local('count'), 0)
        self.assertEqual(S.load(), dict(rev=0, doc=S.empty()))

    def test_unresolved_draft_cannot_create_empty_target(self):
        g = self.grant()
        rid = self.propose(g, draft={'nodes':[dict(key='N1', name='')]})
        with self.assertRaisesRegex(ValueError, '未创建空目标'):
            self.prepare(rid, name='不能留下空目标')
        with self.assertRaises(ValueError):
            self.local('commit', id=rid, topics=[], newTopic='不能留下空目标', rev=0, confirmed=True)
        self.assertEqual(self.local('count'), 1)
        self.assertEqual(S.load(), dict(rev=0, doc=S.empty()))

    def test_request_ownership_retry_rejection_and_revocation(self):
        g = self.grant()
        other = self.grant()
        rid = self.propose(g)
        with self.assertRaises(ValueError):
            X.bridge('receipt', dict(request_id='first'), other['key'])
        self.assertTrue(X.bridge('propose', self.message(), g['key'])['duplicate'])
        with self.assertRaises(ValueError):
            X.bridge('propose', self.message(draft={'nodes':[dict(name='修改过的内容')]}), g['key'])
        self.assertEqual(self.local('count'), 1)
        self.local('reject', id=rid)
        self.assertEqual(X.bridge('receipt', dict(request_id='first'), g['key'])['status'], 'rejected')
        rid = self.propose(g, rid='second')
        _, args = self.prepare(rid, name='临时选择')
        self.local('revoke', id=g['id'])
        self.assertEqual(self.local('count'), 0)
        with self.assertRaises(ValueError):
            self.local('commit', **args)
        with self.assertRaises(ValueError):
            X.bridge('propose', self.message(rid='third'), g['key'])
        self.assertEqual(S.load(), dict(rev=0, doc=S.empty()))

    def test_local_link_only_registers_on_explicit_setup(self):
        with patch.object(S,'protect',side_effect=lambda value,decrypt=False:value[::-1]):
            X.link_codex()
            X.link_codex()
            cfg=self.local('config')
            self.assertEqual(len(cfg['grants']),1)
            grant=cfg['grants'][0]
            self.assertEqual(grant['topics'],[])
            self.assertEqual(grant['perms'],['import.propose'])
            with X.local() as c:
                key=X.codex_key(c)
                self.assertTrue(key)
                self.assertNotIn(key, X.dump(cfg))
            self.assertTrue(X.bridge('instructions',{},key)['deferred'])
            self.local('revoke',id=grant['id'])
            with X.local() as c:self.assertFalse(X.codex_key(c))
            self.assertEqual(S.load()['rev'],0)

    def test_discussing_a_trigger_does_not_submit(self):
        g=self.grant()
        for phrase in ('等我主动说入库的时候再选目标','以后要说「总结这个进算法」','只是引用“进算法”','不要把这批材料写入算法能手',
                       '能否送审','这个怎么入库','你已经写入算法能手了吗','要入库吗？','请勿送审','取消入库',
                       '先别把这一次比较的全部方法和改进记录存入算法能手','请回顾上次的入库记录',
                       '上次我让你总结这个进算法','刚才已经送审了','查看之前保存的比较表',
                       'Did you save this?', "Don't submit this", 'How do I import these notes'):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                X.bridge('propose',self.message(instruction=phrase),g['key'])
        self.assertEqual(self.local('count'),0)

    def test_explicit_requests_still_reach_review(self):
        g = self.grant()
        for i, phrase in enumerate(('总结这个进算法','请把之前已经分析过的不同团队的方法入库',
                                    '把它们的区别保存到比较表','请保存这份比较，不收附件','把本次结果送审',
                                    'Please save these methods')):
            with self.subTest(phrase=phrase):
                reply = X.bridge('propose', self.message(rid=str(i), instruction=phrase), g['key'])
                self.assertEqual(reply['status'], 'pending')
        self.assertEqual(S.load(), dict(rev=0, doc=S.empty()))

    def test_fixed_target_grants_still_require_explicit_scope(self):
        with self.assertRaises(ValueError):
            self.local('grant', kind='mcp', name='fixed', topics=[], propose=True)
        with self.assertRaises(ValueError):
            self.local('grant', kind='plugin', topics=[], deferred=True,
                       manifest=dict(id='fixture.app', api=1, name='test', permissions=['import.propose']))
        self.add_existing()
        fixed = self.local('grant', kind='mcp', name='fixed', topics=['a'], propose=True)
        topics = X.bridge('topics', {}, fixed['key'])['topics']
        self.assertEqual(topics, [dict(id='a', name='目标 A')])
        with self.assertRaises(ValueError):
            X.bridge('propose', self.message(topics=['b']), fixed['key'])
        rid = self.propose(fixed)
        view = self.local('preview', id=rid)
        self.assertFalse(view.get('needsTarget'))
        self.local('commit', id=rid, rev=view['rev'], fingerprint=view['fingerprint'], confirmed=True)
        doc = S.load()['doc']
        self.assertEqual(len(doc['topics']), 3)
        self.assertEqual([row['topics'] for row in doc['nodes'][1:]], [['a'],['a']])


if __name__ == '__main__':
    unittest.main()
