"""Fieldwise three-way reconciliation. Conflict means no remote or local overwrite."""
import json, base64, threading
from urllib.error import HTTPError
from urllib.parse import urlsplit
import store as S

gate=threading.Lock()
MISSING=object()
def join(base,left,right,trail='项目'):
    if left==right:return left
    if trail.endswith('.modified') and isinstance(left,str) and isinstance(right,str):return max(left,right)
    if base==left:return right
    if base==right:return left
    if all(isinstance(x,dict) for x in (base,left,right)):
        if trail.startswith('项目.nodes[') and (left.get('deleted')!=base.get('deleted') or right.get('deleted')!=base.get('deleted')):
            raise ValueError('删除与编辑冲突 · '+trail)
        out={}
        for key in dict.fromkeys([*left,*right,*base]):
            val=join(base.get(key,MISSING),left.get(key,MISSING),right.get(key,MISSING),trail+'.'+key)
            if val is not MISSING:out[key]=val
        return out
    if all(isinstance(x,list) for x in (base,left,right)):
        if all(isinstance(a,dict) and a.get('id') for a in base+left+right):
            def index(arr):
                m={item['id']:item for item in arr}
                if len(m)!=len(arr):raise ValueError('同步中存在重复编号')
                return m
            b,l,r=map(index,(base,left,right));out=[]
            for i in dict.fromkeys([*l,*r,*b]):
                row=join(b.get(i,MISSING),l.get(i,MISSING),r.get(i,MISSING),trail+'['+i[:8]+']')
                if row is not MISSING:out.append(row)
            return out
        # History and relation lists are append-only when merging without IDs.
        def superset(a,b):
            for v in b:
                if a.count(v)<b.count(v):return False
            return True
        if superset(left,base) and superset(right,base):
            out=left.copy()
            for item in right:
                if out.count(item)<right.count(item):out.append(item)
            return out
    raise ValueError('同一字段冲突 · '+trail+'。双方原件均保留，请先导出本地版本，再手动核对。')

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
import os,hashlib,time
AD=b'AlgorithmAce-v1'
def encrypt(d,pw):
    salt=os.urandom(16);iv=os.urandom(12)
    k=Scrypt(salt=salt,length=32,n=32768,r=8,p=1).derive(pw.encode())
    return AD+salt+iv+AESGCM(k).encrypt(iv,S.encode(d),AD)
def decrypt(v,pw):
    if not v.startswith(AD):raise ValueError('同步文件格式不匹配')
    v=v[len(AD):];k=Scrypt(salt=v[:16],length=32,n=32768,r=8,p=1).derive(pw.encode())
    try:d=S.unpack(AESGCM(k).decrypt(v[16:28],v[28:],AD))
    except Exception:raise ValueError('同步密码不匹配或文件损坏')
    S.validate(d)
    return d
def sync(mode='merge',expected=None):
    with gate:
        with S.settings():
            cfg=S.getpref('dav',{})
            pw=S.secret('davkey')
            password=S.secret('davpass')
        base=cfg.get('url','').rstrip('/')
        if not base:raise ValueError('请先配置 WebDAV')
        if len(pw)<12:raise ValueError('需要至少 12 位独立同步口令')
        u=base+'/AlgorithmAce-v1.bin'
        key='sync-base:'+hashlib.sha256((u+cfg.get('user','')).encode()).hexdigest()
        prev=S.getpref(key,{}).get('doc')
        h={'Authorization':'Basic '+base64.b64encode((cfg['user']+':'+password).encode()).decode()}
        a=S.load();local=a['doc'];remote=None;tag=None
        try:
            v,tag=S.remote(u,headers=h,limit=52000000)
            if not tag or tag.startswith('W/'):raise ValueError('远端需提供强 ETag，未修改数据')
            remote=decrypt(v,pw)
        except HTTPError as e:
            if e.code!=404:raise
        if mode=='diff':
            return dict(remote=S.count_diff(local,remote) if remote else None,etag=tag,base=bool(prev),rev=a['rev'],same=local==remote)
        if mode in ('pull','push') and (not expected or expected.get('etag')!=tag or expected.get('rev')!=a['rev']):raise ValueError('版本已变化，请重新检查差异')
        if mode=='pull':
            if remote is None:raise ValueError('无远端数据')
            new=remote
        elif mode=='push':new=local
        elif mode=='merge':
            if remote is None and prev:raise ValueError('远端被移除，暂停同步')
            if remote is None or remote==local:new=local
            elif prev is not None:new=join(prev,local,remote)
            elif not local['topics'] and not local['nodes']:new=remote
            else:raise ValueError('没有共同基线，请先检查差异，选择拉取或上传')
        else:raise ValueError('请选择操作')
        S.validate(new)
        if new!=local:S.backup()
        if S.load()['rev']!=a['rev']:raise ValueError('同步期间本地数据发生变化，请重试')
        if new!=remote:
            h.update({'If-Match':tag} if tag else {'If-None-Match':'*'})
            h['Content-Type']='application/octet-stream'
            if remote is not None and mode=='push':
                (S.HOME/'Backups'/('remote-'+S.uid()+'.bin')).write_bytes(v)
            S.remote(u,'PUT',encrypt(new,pw),h)
        if new!=local:S.commit(new,a['rev'],'WebDAV 同步',dict(type='同步'))
        S.putpref(key,{'doc':new})
        S.putpref('syncAt',S.now())
        return dict(reload=local!=new,at=S.now())
def auto():
    while True:
        time.sleep(120)
        if S.getpref('dav',{}).get('auto'):
            try:
                if sync()['reload']:S.notify('WebDAV 有新版本，请重载')
            except Exception:
                with S.settings():
                    cfg=S.getpref('dav',{});cfg['auto']=False;S.putpref('dav',cfg)
                S.notify('WebDAV 已暂停，请到同步设置核对差异或连接状态')

