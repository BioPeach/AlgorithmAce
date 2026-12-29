"""Opt-in local LiteratureKing view adapter, no database writes."""
import os, secrets, subprocess, re, json, time, threading, shutil
from pathlib import Path
import store as S

lock=threading.Lock()
ticket={}
def path():
    root=S.getpref('reader',None)
    return Path(root or S.getpref('kingDir') or S.ROOT.parent/'我是文献大王')
def local_root(root):
    f=Path(root)
    if not f.is_absolute() or f.drive.startswith('\\'):raise ValueError('需选择本机文献大王安装目录')
    f=f.resolve()
    if f.drive.startswith('\\'):raise ValueError('不支持网络目录')
    return f
def folder(root):
    for sub in ['_runtime','app']:
        f=root/sub/'ui.html'
        if f.is_file() and (f.parent/'assets243').is_dir():
            ui=f.read_text('utf8')
            if all(v in ui for v in ['function selectPaper(','function renderDetails251(','</html>']):return f
    raise ValueError('未找到兼容的文献大王 2.5.x 界面')
mark='<script src="assets243/aaLink.js"></script>'
def write(f,data):
    p=f.with_suffix('.'+S.uid()+'.tmp');p.write_text(data,encoding='utf8',newline='');os.replace(p,f)
def install(root,enable=True):
    global ticket
    root=local_root(root)
    if not (root/'我是文献大王.exe').is_file():raise ValueError('请选择含有我是文献大王.exe 的安装目录')
    f=folder(root);ui=f.read_bytes().decode('utf8');assets=f.parent/'assets243'
    dest=assets/'aaLink.js';session=assets/'aaSession.js'
    if enable:
        if dest.exists() and 'AlgorithmAce integration' not in dest.read_text('utf8'):raise ValueError('联动文件同名冲突')
        if mark not in ui:
            destbak=S.HOME/'Backups'/('LiteratureKing-view-'+S.uid()+'.html')
            shutil.copyfile(f,destbak)
        write(dest,(S.ROOT/'app/reader-addon.js').read_text('utf8'))
        if mark not in ui:write(f,ui.replace('</html>',mark+'</html>',1))
        if S.getpref('kingKeyDir')!=str(root):S.setsecret('literature','')
        S.putpref('kingDir',str(root))
        S.putpref('reader',str(root))
    else:
        if mark in ui:write(f,ui.replace(mark,''))
        if dest.is_file() and 'AlgorithmAce integration' in dest.read_text('utf8'):dest.unlink()
        if session.exists() and 'acePort' in session.read_text('utf8'):session.unlink()
        S.putpref('reader',None);ticket.clear()
def activate(srv):
    global ticket
    if not S.getpref('reader'):return
    f=folder(path())
    if mark not in f.read_text('utf8'):return
    ticket={'acePort':srv.server_port,'key':secrets.token_urlsafe(32)}
    write(f.parent/'assets243'/'aaSession.js',S.dump(ticket))
def retire():
    if not ticket:return
    try:
        f=folder(path()).parent/'assets243'/'aaSession.js'
        if json.loads(f.read_text('utf8'))==ticket:write(f,'{}')
    except (OSError,ValueError):pass
    ticket.clear()
def check(handler):
    origin=handler.headers.get('Origin','')
    if not re.fullmatch(r'http://127\.0\.0\.1:\d{1,5}',origin):return False
    if handler.command!='OPTIONS' and (not ticket or not secrets.compare_digest(handler.headers.get('X-AA-Link',''),ticket.get('key','-'))):return False
    return True
def code(r):
    m=re.fullmatch(r'\s*(?:文献大王\s*)?#?(\d+)(?:\s+.*)?',str(r.get('paperId','')))
    return int(m[1]) if m else None
queue=None
back=None
def callback(x):
    global queue,back
    with lock:
        if x.get('op')=='poll':
            if queue and queue['expires']>time.time():
                r=queue;queue=None;return {k:r[k] for k in ('paper','title','doi','page')}
            return {}
        pid=int(x['paper'])
        found=[]
        d=S.load()['doc']
        for n in d['nodes']:
            for r in n.get('refs',[]):
                if code(r)!=pid:continue
                a,b=str(x.get('doi','')).strip().lower(),r.get('doi','').strip().lower()
                if a and b and a!=b:continue
                if not (a and b) and r.get('title','') not in (x.get('title'),x.get('zh_title')):continue
                found.append(dict(node=n['id'],name=n['name'],role=r.get('role','相关文献')))
        if x['op']=='back':
            back=next((v for v in found if v['node']==x.get('node')),None)
            return bool(back)
        return found
def dispatch(x,srv):
    global queue,back
    op=x['op']
    if op=='pair':
        with S.settings():
            if x['on']:
                if S.getpref('reader') and path()!=local_root(x['root']):raise ValueError('请先解除旧目录的配对')
                install(x['root']);activate(srv)
            else:install(path(),False)
    if op=='readerState':return dict(root=str(path()),active=bool(ticket),key=bool(S.secret('literature')))
    if op=='jump':
        if not ticket:raise ValueError('请在设置中启用文献大王双向联动')
        d=S.load()['doc'];n=next(n for n in d['nodes'] if n['id']==x['node'])
        r=n['refs'][int(x['index'])];paper=code(r)
        if not paper or not (r.get('title') or r.get('doi')):raise ValueError('请先关联文献大王条目编号和题名或 DOI')
        with lock:queue=dict(paper=paper,title=r.get('title',''),doi=r.get('doi',''),page=r.get('page',''),expires=time.time()+75)
        if S.HOME==S.ROOT:os.startfile(path()/'我是文献大王.exe')
    if op=='readerCheck':
        with lock:r=back;back=None;return r
    return True
