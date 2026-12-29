"""Self-contained watch module regression suite. No repository or model network use."""
import json
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

APP=Path(__file__).resolve().parents[1]/'app'
sys.path.insert(0,str(APP))
import store as S
import watch as W


class GithubMock:
    def __init__(self):
        self.next='a'*40
        self.tags=[]
        self.releases=[]
        self.files=['src/x.py']
        self.private=False
        self.etag='123'
        self.raw_status='ahead'
        self.n=1
        self.fail=None
        self.requests=[]
        self.unchanged=False
        self.repo_id=1
        self.branch='main'

    def __call__(self,path,**kwargs):
        self.requests.append((path,kwargs))
        headers={'ETag':self.etag}
        if self.fail and self.fail[0] in path:
            raise self.fail[1]
        if kwargs.get('etag') and self.unchanged:
            return None,headers
        if path=='/repos/test/proj':
            return {'id':self.repo_id,'full_name':'test/proj','private':self.private,'default_branch':self.branch},headers
        if '/branches/' in path:
            return {'commit':dict(sha=self.next,commit={'message':'fixture'})},headers
        if '/compare/' in path:
            return dict(files=[dict(filename=f,patch='mock patch') for f in self.files],commits=[dict(commit={'message':'update'})],
                        total_commits=self.n,status=self.raw_status), headers
        if '/tags?' in path:
            return self.tags,headers
        if '/releases?' in path:
            return self.releases,headers
        if '/commits?' in path:
            return [{'sha':'f'*40}],headers
        if '/search/repositories?' in path or '/forks?' in path:
            item=dict(full_name='other/widget',description='demo')
            return ({'items':[item]} if '/search/' in path else [item]),headers
        raise AssertionError(path)


class TestWatch(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        home=Path(self.tmp.name)
        self.db=patch.multiple(S,HOME=home,DATA=home/'Data',DB=home/'Data'/'library.sqlite3')
        self.db.start()
        S.init()
        doc=S.empty()
        doc['topics']=[dict(id=i,name=i) for i in ('x','y')]
        doc['nodes']=[dict(id='a',name='A',topics=['x'],repos=[dict(url='https://github.com/test/Proj',branch='',path='src')]),
                      dict(id='b',name='B',topics=['y'],repos=[dict(url='test/proj.git',branch='main',path='lib')])]
        S.commit(doc,0,'fixture')
        self.mock=GithubMock()
        self.api=patch.object(W,'_api',self.mock)
        self.api.start()
        self.model=patch.object(S,'ai',side_effect=AssertionError('must not call model')).start()

    def tearDown(self):
        self.await_done()
        self.assertFalse(self.model.called)
        patch.stopall()
        self.tmp.cleanup()

    def await_done(self):
        self.assertTrue(W.RUN.acquire(timeout=3)); W.RUN.release()

    def call(self,op,**kwargs):
        return W.dispatch(dict(op='watch.'+op,**kwargs))

    def check(self,**kwargs):
        self.call('start',repos=['test/proj','Test/Proj'],**kwargs)
        self.await_done()
        self.assertFalse(W._TASK.get('error'))
        return self.call('state')['repos'][0]['last']

    def events(self):
        return self.call('events',repos=['test/proj'])

    def test_slug(self):
        self.assertEqual(W.slug('git@github.com:Test/X.git'),'test/x')
        self.assertEqual(W.slug('https://github.com/test/proj/tree/main'),'test/proj')
        for link in ['https://user:token@github.com/test/proj','other.com/test/x','https://bad/test/proj','test/..']:
            self.assertFalse(W.slug(link))
        self.assertRaises(W.MonitorError,W._fetch,'https://github.com.evil.invalid')
        self.assertRaises(ValueError,self.call,'start',repos=['other/repo'])
        self.assertFalse(W.slug('https://[broken'))
        self.assertNotIn('example123',W._redact('Authorization: Bearer example123'))

    def test_changed_default_branch(self):
        self.check()
        self.mock.branch='stable'
        self.assertEqual(self.check()['new'],1)
        e=self.events()[0]
        self.assertEqual(e['kind'],'默认分支')
        self.assertEqual(e['nodes'],['a'])
        self.assertEqual(e['ref'],'stable')
        self.assertEqual(self.check()['status'],'无变化')

    def test_unreleased_updates_and_matching(self):
        self.assertEqual(self.check()['status'],'已建基线')
        self.assertFalse(self.events())
        self.assertEqual(len(self.mock.requests),4)
        self.mock.next='b'*40
        self.assertEqual(self.check()['new'],1)
        e=self.events()[0]
        self.assertEqual(e['nodes'],['a'])
        self.assertTrue(e['impact'])
        self.assertEqual(e['base'],'a'*40)
        self.assertEqual(e['head'],'b'*40)
        self.assertEqual(self.call('badge')['topics'],{'x':1})
        self.assertEqual(self.call('badge')['repos'],{'x':1,'y':1})
        self.assertFalse(self.call('mobile',topics=['y']))
        self.assertEqual(self.call('mobile',topics=['x'])[0]['id'],e['id'])
        self.assertNotIn('commits',self.call('mobile',topics=['x'])[0])
        self.assertEqual(self.check()['status'],'无变化')
        self.assertEqual(len(self.events()),1)
        self.assertEqual(self.call('badge')['unread'],1)
        self.call('mark',ids=[e['id']])
        self.assertEqual(self.call('badge')['unread'],0)
        self.assertFalse(self.events()[0]['adopted'])
        self.call('mark',ids=[e['id']],adopt=True)
        self.assertTrue(self.events()[0]['adopted'])
        self.assertEqual(S.load()['rev'],1)

    def test_conditional_and_filtered_path(self):
        self.check()
        self.mock.unchanged=True
        self.assertEqual(self.check()['status'],'无变化')
        self.assertTrue(all(kw.get('etag') for _,kw in self.mock.requests[-4:]))
        self.mock.unchanged=False;self.mock.next='b'*40
        self.mock.files=['README.md']
        self.assertFalse(self.check()['new'])
        self.assertFalse(self.events())
        self.mock.next='c'*40
        self.mock.files=['lib/index.py']
        self.assertEqual(self.check()['new'],1)
        self.assertEqual(self.events()[0]['nodes'],['b'])
        self.assertEqual(self.events()[0]['base'],'b'*40)

    def test_tags_releases_and_deletions(self):
        self.check()
        self.mock.tags=[dict(name='v1',commit=dict(sha='c'*40))]
        self.assertEqual(self.check()['new'],1)
        self.assertEqual(self.events()[0]['kind'],'标签')
        self.mock.releases=[dict(id=1,tag_name='v1',body='Changed',published_at='2026-02-01',updated_at='2026-02-02')]
        self.assertEqual(self.check()['new'],1)
        self.assertEqual(self.events()[0]['kind'],'发布')
        self.mock.tags[0]['commit']['sha']='d'*40
        self.mock.releases[0]['updated_at']='2026-02-03'
        self.assertEqual(self.check()['new'],2)
        self.mock.tags=[]
        self.assertEqual(self.check()['new'],1)
        self.assertIn('移除',self.events()[0]['detail'])

    def test_incomplete_retry_and_skip(self):
        self.check()
        self.mock.next='b'*40
        self.mock.n=500
        info=self.check()
        self.assertEqual(info['status'],'不完整')
        self.assertTrue(self.call('state')['repos'][0]['pending'])
        self.check()
        self.assertEqual(len(self.events()),1)
        self.assertTrue(self.events()[0]['partial'])
        self.call('skip',repo='test/proj',confirm='test/proj')
        self.assertFalse(self.call('state')['repos'][0]['pending'])
        self.assertEqual(self.check()['status'],'无变化')
        self.mock.raw_status='diverged';self.mock.n=1;self.mock.next='c'*40
        self.assertEqual(self.check()['status'],'历史改写')
        self.assertTrue(self.events()[0]['diverged'])
        self.mock.repo_id=9
        self.assertEqual(self.check()['status'],'身份变化')
        self.call('reset',repo='test/proj',confirm='test/proj')
        self.assertEqual(self.check()['status'],'已建基线')

    def test_network_failure_independent_cursors(self):
        self.check()
        self.mock.next='c'*40
        self.mock.tags=[dict(name='v2',commit=dict(sha='c'*40))]
        self.mock.fail=('/compare/',W.MonitorError('access','权限或地址'))
        self.assertEqual(self.check()['status'],'权限或地址')
        self.assertEqual(self.events()[0]['kind'],'标签')
        self.mock.fail=None
        self.assertEqual(self.check()['new'],1)
        self.assertEqual(self.events()[0]['base'],'a'*40)
        self.mock.fail=('repos/',W.MonitorError('rate','限流',int(time.time())+3600))
        self.assertEqual(self.check()['status'],'限流')
        total=len(self.mock.requests)
        self.assertEqual(self.check()['status'],'限流')
        self.assertEqual(len(self.mock.requests),total)

    def test_lookback_and_private(self):
        self.mock.private=True
        self.mock.files=['src/x.py','src/.env','src/pass.key']
        self.assertEqual(self.check(days=7)['new'],1)
        e=self.events()[0]
        self.assertTrue(e['private'])
        self.assertFalse(self.call('mobile',topics=['x','y']))
        self.assertRaises(ValueError,self.call,'preview',ids=[e['id']])
        preview=self.call('preview',ids=[e['id']],allow=True,patch=True)
        self.assertEqual(preview[0]['files'],['src/x.py'])
        self.assertEqual(len(preview[0]['diff摘要']),1)
        self.assertEqual(self.check()['status'],'权限或地址')
        self.assertEqual(S.load()['rev'],1)

    def test_timezones_schedule_merge(self):
        self.assertRaises(ValueError,W._settings,{'enabled':True,'scope':'topics','topics':[]})
        t=int(datetime(2026,12,28,15,0,tzinfo=timezone.utc).timestamp())
        cfg=W._settings(dict(tz=480,frequency='weekly',day=1,hour='09:00'))
        self.assertEqual(W._next(cfg,t),t+36000)
        self.assertTrue(W._quiet(cfg,t))
        self.assertFalse(W._quiet(cfg,t+36000))
        self.call('settings',settings=dict(frequency='interval',interval=2,enabled=True,scope='topics',topics=['x']))
        due=self.call('state')['next']
        W._poll(due+36000);self.await_done()
        self.assertEqual(len(self.call('logs')),1)
        W._poll(due+36005);self.await_done()
        self.assertEqual(len(self.call('logs')),1)
        self.call('settings',settings=dict(frequency='interval',interval=2,enabled=True,scope='all',primary=False))
        W._poll(due+999999);self.await_done()
        self.assertEqual(len(self.call('logs')),1)
        self.assertEqual(S.load()['rev'],1)

    def test_discovery_is_read_only(self):
        self.assertRaises(ValueError,self.call,'preset',topic='unknown')
        preset=dict(q='demo',omit='archive',external=False,methods=True)
        self.call('preset',topic='x',**preset)
        self.assertEqual(self.call('state')['presets'],{'x':preset})
        with patch.object(S,'literature',return_value=[dict(id=3,title='sample',doi='')]):
            local=self.call('discover',kind='local',q='sample')
            self.assertEqual(local[0]['paperId'],'3')
            self.assertFalse(self.mock.requests)
        self.assertEqual(self.call('discover',kind='github',q='word')[0]['repo'],'https://github.com/other/widget')
        self.assertFalse(self.call('discover',kind='github',q='word',exclude='demo'))
        with patch.object(W,'_fetch',return_value=({'resultList':dict(result=[dict(title='Mock',source='PPR',id='100')])},{})):
            self.assertEqual(self.call('discover',kind='preprint',q='word')[0]['kind'],'预印本')
        self.assertEqual(S.load()['rev'],1)


if __name__=='__main__':
    unittest.main()

