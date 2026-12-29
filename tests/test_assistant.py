import os,sys,tempfile,subprocess,json,unittest
from pathlib import Path
from unittest.mock import patch
APP=Path(__file__).resolve().parents[1]/'app'
sys.path.insert(0,str(APP))
import store as S
import assistant as X

class AssistantCase(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        home=Path(self.tmp.name)
        self.patcher=patch.multiple(S, HOME=home,DATA=home/'Data',DB=home/'Data'/'library.sqlite3')
        self.patcher.start()
        S.init()
        doc=S.empty()
        doc['topics']=[dict(id=t,name=t.upper(),desc='HIDDEN_SCOPE',aliases='HIDDEN_ALIASES') for t in 'abc']
        S.commit(doc,0,'隔离测试')
        self.doc=doc
    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()
    def call(self,op,**args):
        return X.dispatch(dict(op='assistant.'+op,**args))
    def save(self,draft,topics=['a']):
        data=dict(draft=draft,topics=topics)
        view=self.call('preview',**data)
        return self.call('commit',rev=view['rev'],fingerprint=view['fingerprint'],confirmed=True,**data)
    def test_complete(self):
        a=self.save(X.DRAFT,['a','b'])
        self.assertEqual(a['meta']['added'],2)
        self.assertEqual(a['meta']['comparisons'],1)
        self.assertEqual(a['meta']['edges'],1)
        b=self.save(X.DRAFT,['a','b'])
        self.assertFalse(b['changed'])
        self.assertEqual(S.load()['rev'],2)
    def test_md(self):
        md='# [N1] 一\n> 版本：v1\n> 预印本：2024\n# [N2] 二\n> 关系：N1｜迭代｜N2\n> 短评：验证不足\n'
        res=self.save(md)
        self.assertEqual(res['meta']['added'],2)
        self.assertEqual(res['meta']['edges'],1)
        self.assertEqual(res['meta']['comments'],1)
        self.assertEqual(res['meta']['comparisons'],1)
        self.assertEqual(S.load()['doc']['nodes'][0]['preprint'],'2024')
    def test_contradiction(self):
        self.save([dict(name='t',metrics='10%',published='2025-2-3')])
        res=self.save([dict(name='t',metrics='30%',published='2025-02-31',logic='text')])
        self.assertEqual(res['meta']['pending'],2)
        self.assertEqual(S.load()['doc']['nodes'][0]['metrics'],'10%')
        self.assertEqual(S.load()['doc']['nodes'][0]['published'],'2025-02-03')
    def test_stale(self):
        a=self.call('preview',draft=X.DRAFT,topics=['a'])
        with self.assertRaises(ValueError):self.call('commit',rev=a['rev'],draft=X.DRAFT,topics=['a'],fingerprint=a['fingerprint'])
        self.save([dict(name='u')])
        with self.assertRaises(ValueError):self.call('commit',rev=a['rev'],draft=X.DRAFT,topics=['a'],fingerprint=a['fingerprint'],confirmed=True)
    def grant(self):
        return self.call('grant',kind='mcp',name='外部助手',topics=['a'],details=True,propose=True)
    def test_review(self):
        g=self.grant()
        a=dict(instruction='进算法',request_id='1',draft=X.DRAFT)
        r=X.bridge('propose',a,g['key'])
        self.assertEqual(r['status'],'pending')
        self.assertEqual(S.load()['rev'],1)
        self.assertEqual(self.call('count'),1)
        rid=self.call('config')['pending'][0]['id']
        view=self.call('preview',id=rid)
        self.call('commit',id=rid,rev=view['rev'],confirmed=True,fingerprint=view['fingerprint'])
        self.assertTrue(X.bridge('propose',a,g['key'])['duplicate'])
        self.assertEqual(X.bridge('receipt',{'request_id':'1'},g['key'])['status'],'approved')
        self.assertEqual(S.load()['rev'],2)
        self.call('revoke',id=g['id'])
        with self.assertRaises(ValueError):X.bridge('search',{},g['key'])
    def test_onetime(self):
        g=self.grant()
        a=dict(instruction='进算法',request_id='1',draft=X.DRAFT,code=self.call('oneTime',id=g['id']))
        res=X.bridge('propose',a,g['key'])
        self.assertTrue(res['receipt']['changed'])
        a['request_id']='2'
        with self.assertRaises(ValueError):X.bridge('propose',a,g['key'])
        self.assertEqual(S.load()['rev'],2)
    def test_trigger(self):
        g=self.grant()
        a=dict(instruction='只预览，不入库',request_id='1',draft=X.DRAFT,code=self.call('oneTime',id=g['id']))
        with self.assertRaises(ValueError):X.bridge('propose',a,g['key'])
        with self.assertRaises(ValueError):X.bridge('propose',dict(a,instruction='总结一下两种方案'),g['key'])
        a['instruction']='总结这个进算法，授权 '+a['code']
        made=X.bridge('propose',a,g['key'])
        self.assertNotIn(a['code'], X.dump(S.history()))
        self.assertTrue(made['receipt']['changed'])
        self.assertTrue(X.bridge('propose',a,g['key'])['duplicate'])
    def test_multiple_targets(self):
        g=self.call('grant',kind='mcp',name='多目标',topics=['a','b'],propose=True)
        a=dict(instruction='总结这个进算法',request_id='1',draft=X.DRAFT)
        with self.assertRaises(ValueError):X.bridge('propose',a,g['key'])
        a['topics']=['a']
        self.assertEqual(X.bridge('propose',a,g['key'])['status'],'pending')
        self.call('revoke',id=g['id'])
        self.assertEqual(self.call('count'),0)
    def test_restricted_import(self):
        g=self.grant()
        self.call('preset',trigger='请收起来',preset='口令：总结这个进算法')
        self.assertIn('请收起来',X.bridge('instructions',{},g['key'])['rules'])
        a=dict(instruction='请收起来，不收附件',request_id='1',draft={'nodes':[dict(name='甲',
                files=[{'path':'C:/sample.csv'}])]},code=self.call('oneTime',id=g['id']))
        made=X.bridge('propose',a,g['key'])
        self.assertEqual(made['receipt']['meta']['files'],0)
        self.assertTrue(made['receipt']['changed'])
    def test_compare_only_and_bad_item(self):
        self.save([{'name':'甲'},{'name':'乙','custom':'x'}])
        self.save([{'name':'乙'}])
        p=dict(draft=dict(nodes=[{'name':'甲','change':'不应写入'},{'name':'乙'}],
                    comparisons=[dict(name='限定比较',nodes=['N1','N2'],summary='这份比较')]),
               onlyCompare=True,session='本地标题',coverage='第 1 段',topics=['a'])
        view=self.call('preview',**p)
        self.assertEqual(view['meta']['session'],'本地标题')
        p.update(rev=view['rev'],fingerprint=view['fingerprint'],confirmed=True)
        with self.assertRaises(ValueError):self.call('commit',**dict(p,coverage='第 2 段'))
        res=self.call('commit',**p)
        self.assertEqual(res['meta']['comparisons'],1)
        self.assertFalse(S.load()['doc']['nodes'][0]['change'])
    def test_scope(self):
        self.save([dict(name='s',notes=[dict(topic='b',text='PRIVATE1')],files=[dict(path='D:/PRIVATE2')])],['a','b'])
        self.save([dict(name='PRIVATE3')],['b'])
        g=self.grant()
        s=X.bridge('search',{},g['key'])
        self.assertNotIn('PRIVATE',X.dump(s))
        ident=s['nodes'][0]['id']
        r=X.bridge('node',{'id':ident},g['key'])
        self.assertNotIn('PRIVATE',X.dump(r))
        self.assertEqual(r['nodes'][0]['topics'],['a'])
        with self.assertRaises(ValueError):X.bridge('search',dict(topics=['b']),g['key'])
        a=dict(instruction='进算法',request_id='1',draft={'nodes':[dict(id=ident,logic='override',notes=['new note'])]},code=self.call('oneTime',id=g['id']))
        r=X.bridge('propose',a,g['key'])
        self.assertEqual(r['receipt']['meta']['pending'],1)
        node=S.load()['doc']['nodes'][0]
        self.assertEqual(node['logic'],'')
        self.assertEqual(node['notes'][-1]['topic'],'a')
    def test_plugin(self):
        g=self.call('grant',kind='plugin',topics=['a'],manifest={'id':'test.reader','api':1,'permissions':['topics.read'],'name':'Test'})
        self.assertEqual(X.bridge('topics',{},g['key'],'plugin','test.reader')['topics'],[{'id':'a','name':'A'}])
        with self.assertRaises(PermissionError):X.bridge('search',{},g['key'],'plugin','test.reader')
        with self.assertRaises(ValueError):X.bridge('topics',{},g['key'],'plugin','wrong')
    def test_plugin_nodes_only(self):
        self.save([dict(name='example',evidence='HIDDEN_EVIDENCE')])
        g=self.call('grant',kind='plugin',topics=['a'],manifest={'id':'test.nodes','api':1,'permissions':['nodes.read'],'name':'Test'})
        args=g['key'],'plugin','test.nodes'
        view=X.bridge('search',{},*args)
        self.assertNotIn('topics',view)
        self.assertEqual(view['nodes'][0]['name'],'example')
        self.assertNotIn('HIDDEN',X.dump(view))
        with self.assertRaises(PermissionError):X.bridge('topics',{},*args)
        with self.assertRaises(PermissionError):X.bridge('node',dict(id=view['nodes'][0]['id']),*args)
    def test_plugin_details_without_topics(self):
        self.save([dict(name='example',evidence='explicit evidence',repos=[dict(url='https://github.com/example/repo',path='subdir')])])
        node=S.load()['doc']['nodes'][0]['id']
        g=self.call('grant',kind='plugin',topics=['a'],manifest={'id':'test.details','api':1,'permissions':['details.read'],'name':'Test'})
        view=X.bridge('node',dict(id=node),g['key'],'plugin','test.details')
        self.assertNotIn('topics',view)
        self.assertNotIn('HIDDEN',X.dump(view))
        self.assertEqual(view['nodes'][0]['evidence'],'explicit evidence')
        self.assertEqual(view['nodes'][0]['repos'][0]['path'],'subdir')
    def test_mcp_topic_fields(self):
        self.save([dict(name='method',evidence='example')])
        minimal=self.call('grant',kind='mcp',name='MCP',topics=['a'])
        full=self.grant()
        expected=[{'id':'a','name':'A'}]
        for client in (minimal,full):
            self.assertEqual(X.bridge('topics',{},client['key'])['topics'],expected)
            view=X.bridge('search',{},client['key'])
            self.assertEqual(view['topics'],expected)
            self.assertNotIn('HIDDEN',X.dump(view))
        args=dict(id=view['nodes'][0]['id'])
        with self.assertRaises(PermissionError):X.bridge('node',args,minimal['key'])
        detailed=X.bridge('node',args,full['key'])
        self.assertEqual(detailed['topics'],expected)
        self.assertNotIn('HIDDEN',X.dump(detailed))
    def test_comparison(self):
        self.save(X.DRAFT)
        d=S.load()['doc']
        t=d['comparisons'][0]
        t['rows'][0]['cells'][1]['locked']=True
        original=t['rows'][0]['cells'][1]['value']
        S.commit(d,2,'锁定')
        a=self.save({'comparisons':[dict(id=t['id'],rows=[dict(name='适用范围',cells=['','override']),dict(name='新增',cells=['a','b'])],summary='补充说明')]})
        self.assertEqual(a['meta']['comparisons'],1)
        t=S.load()['doc']['comparisons'][0]
        self.assertEqual(len(t['rows']),2)
        self.assertEqual(t['rows'][0]['cells'][1]['value'],original)
        self.assertEqual(len(t['revisions']),1)
    def test_stdio(self):
        g=self.grant()
        reqs=[{'jsonrpc':'2.0','method':'initialize','id':1},{'method':'tools/list','id':2},{'method':'tools/call','id':3,'params':{'name':'topics'}}]
        r=subprocess.run([sys.executable,'-c','import assistant;assistant.stdio()'],env=dict(os.environ,ALGORITHM_ACE_KEY=g['key'],AN_HOME=self.tmp.name),cwd=APP,input='\n'.join(map(X.dump,reqs)).encode(),capture_output=True,timeout=20,check=True)
        results=[json.loads(l)['result'] for l in r.stdout.splitlines()]
        self.assertTrue(len(results[1]['tools'])>3)
        self.assertEqual(json.loads(results[2]['content'][0]['text'])['topics'][0]['id'],'a')
if __name__=='__main__':unittest.main()

