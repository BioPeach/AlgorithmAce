"""Algorithm Ace local store. Revision and backup primitives adapted from ResearchOctopus."""
import os, sys, json, zlib, sqlite3, uuid, re, base64, threading, shutil, datetime as dt, ctypes, subprocess, copy, hashlib
from pathlib import Path
from contextlib import contextmanager
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.parse import urlsplit
from urllib.error import HTTPError

VERSION='1.0.0'
ROOT=Path(sys.executable).resolve().parents[1] if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]
HOME=Path(os.environ.get('AN_HOME') or ROOT).resolve()
DATA=HOME/'Data'
DB=DATA/'library.sqlite3'
def uid():return uuid.uuid4().hex
def now():return dt.datetime.now().astimezone().isoformat(timespec='seconds')
def dump(x):return json.dumps(x,ensure_ascii=False,allow_nan=False,separators=(',',':'))
def encode(x):return zlib.compress(dump(x).encode(),4)
def unpack(b):return json.loads(zlib.decompress(b))
def empty():return dict(topics=[],nodes=[],edges=[],comparisons=[],views={})
_transaction=threading.local()
@contextmanager
def settings():
    """Bind all preference reads/writes in this block to one SQLite transaction."""
    if getattr(_transaction,'connection',None) is not None:
        yield
        return
    with db(True) as c:
        _transaction.connection=c
        try:yield
        finally:del _transaction.connection
@contextmanager
def db(write=False):
    if getattr(_transaction,'connection',None) is not None:
        yield _transaction.connection
        return
    c=sqlite3.connect(DB,timeout=18)
    c.row_factory=sqlite3.Row
    try:
        if write:c.execute('BEGIN IMMEDIATE')
        yield c
        c.commit()
    finally:c.close()
def init():
    for p in (DATA,HOME/'Backups',HOME/'Exports',HOME/'Snapshots'):p.mkdir(exist_ok=True,parents=True)
    with db() as c:
        c.execute('pragma journal_mode=WAL')
        c.executescript("""
        create table if not exists revisions(rev integer primary key, at text,reason text,meta text,doc blob);
        create table if not exists pref(k text primary key,v text);
        create table if not exists alerts(id integer primary key, at text,msg text);""")
        c.execute("insert or ignore into revisions values(0,?,'空白库','{}',?)",(now(),encode(empty())))
def getpref(key,default=None):
    with db() as c:
        r=c.execute('select v from pref where k=?',(key,)).fetchone()
        return json.loads(r[0]) if r else default
def putpref(key,value):
    with db(True) as c:c.execute('insert or replace into pref values(?,?)',(key,dump(value)))
def protect(b,decrypt=False):
    if sys.platform!='win32':raise ValueError('保存凭据需要 Windows 当前用户保护')
    class Blob(ctypes.Structure):
        _fields_=[('n',ctypes.c_ulong),('p',ctypes.c_void_p)]
    raw=ctypes.create_string_buffer(b); inp=Blob(len(b),ctypes.addressof(raw));out=Blob()
    func=getattr(ctypes.windll.crypt32,'CryptUnprotectData' if decrypt else 'CryptProtectData')
    if not func(ctypes.byref(inp),None,None,None,None,1,ctypes.byref(out)):raise ValueError('无法访问当前账户的本机凭据，请重新配置')
    try:return ctypes.string_at(out.p,out.n)
    finally:ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.p))
def setsecret(key,value):
    putpref('sealed:'+key,base64.b64encode(protect(value.encode())).decode() if value else '')
def secret(key,default=''):
    val=getpref('sealed:'+key)
    return protect(base64.b64decode(val),True).decode() if val else default
def notify(message):
    with db(True) as c:
        c.execute('insert into alerts(at,msg) values(?,?)',(now(),str(message)[:400]))
        c.execute('delete from alerts where id < (select max(id)-100 from alerts)')
def validate(doc):
    if not isinstance(doc,dict) or not isinstance(doc.get('views',{}),dict):raise ValueError('不是有效的算法能手数据')
    def safe(x):
        if isinstance(x,dict):
            for k,v in x.items():
                if k in ('__proto__','constructor','prototype'):raise ValueError('不支持该字段名')
                safe(v)
        elif isinstance(x,list):
            for i in x:safe(i)
    safe(doc); ids={}
    for table in ('topics','nodes','edges','comparisons'):
        rows=doc.get(table)
        if not isinstance(rows,list):raise ValueError('缺少记录表 '+table)
        known=ids[table]=set()
        for r in rows:
            if not isinstance(r,dict) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}',str(r.get('id',''))) or not isinstance(r.get('id'),str) or r['id'] in known:raise ValueError('条目编号无效或重复 '+table)
            known.add(r['id'])
            if table in ('topics','nodes') and (not isinstance(r.get('name'),str) or not r['name'].strip()):raise ValueError('请填写目标或算法名')
            if table=='nodes':
                if not isinstance(r.get('topics'),list) or not r['topics'] or not set(r['topics'])<=ids['topics']:raise ValueError('请关联有效研究目标')
                for k in ('refs','files','repos','comments','notes','issues','updates'):
                    if not isinstance(r.get(k,[]),list) or any(not isinstance(v,dict) for v in r.get(k,[])):raise ValueError('节点数组有误 '+k)
                for k in ('preprint','gitDate','published'):
                    if r.get(k):
                        v=r[k]
                        if not re.fullmatch(r'\d{4}(-\d{2}(-\d{2})?)?',v):raise ValueError('时间请按年、年-月、年-月-日填写，缺失可留空')
                        try:dt.date.fromisoformat((v+'-01-01')[:10])
                        except ValueError:raise ValueError('无效日期 '+v)
            if table=='edges' and (r.get('from') not in ids['nodes'] or r.get('to') not in ids['nodes']):raise ValueError('连线指向未知节点')
            if table=='comparisons':
                for k in ('columns','rows','nodes'):
                    if not isinstance(r.get(k,[]),list):raise ValueError('比较表格式无效')
                for row in r.get('rows',[]):
                    if not isinstance(row,dict) or not isinstance(row.get('cells',[]),list):raise ValueError('比较行格式无效')
    if len(dump(doc).encode())>48*1024**2:raise ValueError('当前库超过 48 MiB，请将大段原始资料改为路径关联')
def read(c,rev=None):
    r=c.execute('select * from revisions order by rev desc limit 1' if rev is None else 'select * from revisions where rev=?',() if rev is None else (rev,)).fetchone()
    if not r:raise ValueError('未找到请求的版本')
    return dict(doc=unpack(r['doc']),rev=r['rev'])
def load(rev=None):
    with db() as c:return read(c,rev)
def count_diff(old,new):
    result={}
    def index(d,k):return {i['id']:i for i in d.get(k,[])}
    for k in ('nodes','topics','comparisons','edges'):
        l=index(old,k);r=index(new,k)
        result[k]=[len(r.keys()-l.keys()),sum(1 for i in r.keys()&l.keys() if r[i]!=l[i]),len(l.keys()-r.keys())]
    l=index(old,'nodes')
    result['linked']=sum(len(set(n['topics'])-set(l[n['id']]['topics'])) for n in new['nodes'] if n['id'] in l)
    for k in ('comments','notes','files','refs'):
        result[k]=sum(max(0,len(n.get(k,[]))-len(l.get(n['id'],{}).get(k,[]))) for n in new['nodes'])
    return result
def commit(doc,rev,reason,meta=None):
    validate(doc)
    with db(True) as c:
        prev=read(c)
        if prev['rev']!=rev:raise ValueError('本机已有新版本，请先重载后再操作。未覆盖其他修改。')
        if prev['doc']==doc:return dict(rev=rev,unchanged=True)
        info=dict(source='手动',type='编辑');info.update(meta or {})
        info['changes']=count_diff(prev['doc'],doc)
        before={r['id']:r for r in prev['doc']['nodes']}
        info['affected']=list(set([n['id'] for n in doc['nodes'] if before.get(n['id'])!=n]+list(before.keys()-{n['id'] for n in doc['nodes']})))
        ids=set(info['affected'])
        info['targetIds']=sorted({t for n in doc['nodes']+prev['doc']['nodes'] if n['id'] in ids for t in n['topics']} | {t for q in doc['comparisons'] if q not in prev['doc']['comparisons'] for t in q.get('topics',[])})
        c.execute('insert into revisions values(?,?,?,?,?)',(rev+1,now(),str(reason)[:250],dump(info),encode(doc)))
        return dict(rev=rev+1,meta=info)
def history():
    with db() as c:
        return [dict(rev=r[0],at=r[1],reason=r[2],meta=json.loads(r[3])) for r in c.execute('select rev,at,reason,meta from revisions order by rev desc')]
def undo(x):
    import merge
    rev=int(x['target']);top=load()
    if rev<1:raise ValueError('不能撤销初始版本')
    before=load(rev-1)['doc']; after=load(rev)['doc']
    # Reverting a batch is a three-way merge with the pre-batch state.
    doc=merge.join(after,top['doc'],before)
    return commit(doc,x['rev'],'撤销批次 #'+str(rev),dict(type='撤销',undo=rev))
def backup(auto=False):
    name=('daily-'+now()[:10] if auto else 'backup-'+dt.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uid()[:6])+'.sqlite3'
    dest=HOME/'Backups'/name
    if not dest.exists():
        tmp=dest.with_suffix('.'+uid()+'.tmp')
        with db() as c:
            b=sqlite3.connect(tmp)
            try:c.backup(b)
            finally:b.close()
        os.replace(tmp,dest)
    return str(dest)
def restore(x):
    name=x['name']
    if not re.fullmatch(r'[a-z0-9-]+\.sqlite3',name):raise ValueError('备份名不正确')
    path=HOME/'Backups'/name
    if not path.is_file():raise ValueError('找不到备份')
    c=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
    try:data=read(c)
    finally:c.close()
    backup();return commit(data['doc'],x['rev'],'从快照恢复研究记录',{'type':'恢复'})
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):return None
def remote(url,method='GET',data=None,headers=None,limit=16000000):
    u=urlsplit(url)
    if not u.hostname or u.username or u.password or u.query or u.fragment or (u.scheme!='https' and not (u.scheme=='http' and u.hostname in ('localhost','127.0.0.1'))):raise ValueError('地址仅支持 HTTPS 或本机 HTTP，不要在地址中放入密码或参数')
    h={'User-Agent':'AlgorithmAce/'+VERSION,**(headers or {})}
    op=build_opener(NoRedirect(),ProxyHandler({})) if u.hostname in ('localhost','127.0.0.1') else build_opener(NoRedirect())
    with op.open(Request(url,data,headers=h,method=method),timeout=65) as r:
        v=r.read(limit+1)
        if len(v)>limit:raise ValueError('响应过大')
        return v,r.headers.get('ETag')
def ai(system,user):
    with settings():cfg=getpref('ai',{});key=secret('ai')
    if not cfg.get('url') or not cfg.get('model'):raise ValueError('请先在设置中配置模型接口')
    hdr={'Content-Type':'application/json'}
    if key:hdr['Authorization']='Bearer '+key
    if len(user)>250000:raise ValueError('模型输入过长，请缩小所选范围')
    body=dump(dict(model=cfg['model'],messages=[dict(role='system',content=system),dict(role='user',content=user)],stream=False))
    endpoint=cfg['url'].rstrip('/')
    if not endpoint.endswith('/chat/completions'):endpoint+='/chat/completions'
    try:
        data=json.loads(remote(endpoint,'POST',body.encode(),hdr)[0])
        result=data['choices'][0]['message']['content']
        if not isinstance(result,str) or not result.strip():raise ValueError()
        return result
    except HTTPError as e:raise ValueError('模型请求未完成 HTTP '+str(e.code))
    except Exception:raise ValueError('模型服务无响应或格式有误，请检查接口地址、网络和模型名')
def literature(query):
    import links
    with settings():
        king=links.path().resolve()
        key=secret('literature') if getpref('kingKeyDir')==str(king) else ''
    if not key:raise ValueError('未绑定文献大王的题录只读插件，请在设置中授权')
    req=dict(api=1,id='algorithm.ace',method='library.search',params={'query':query},key=key)
    cmd=[king/'KingTools.exe','--plugin'] if (king/'KingTools.exe').exists() else [king/'.venv/Scripts/python.exe','-B',king/'app/plugins250.py']
    if not Path(cmd[0]).is_file():raise ValueError('请先配置正确的文献大王安装位置')
    r=subprocess.run(cmd,input=dump(req).encode(),cwd=king,capture_output=True,timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:out=json.loads(r.stdout);return out['result']
    except Exception:raise ValueError('请检查文献大王插件授权和项目范围')

