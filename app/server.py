"""Loopback-only desktop transport, optional integrations and local files."""
import base64, json, os, re, secrets, shutil, subprocess, sys, threading, time, traceback
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from urllib.request import Request,build_opener,HTTPRedirectHandler,ProxyHandler
from urllib.parse import urlsplit,unquote
from urllib.error import HTTPError
import store as S
import links, merge, upgrade, mobile, watch, assistant, reports
import shutil,hashlib,zipfile,xml.etree.ElementTree as ET

WEB=S.ROOT/'app'/'web'
 
MIME={'.md':'text/markdown','.css':'text/css','.js':'text/javascript','.html':'text/html','.ico':'image/x-icon','.png':'image/png'}
def fileop(x):
    op=x['op']
    if op=='keyframe':
        f=(S.HOME/'Snapshots'/x['id']).resolve()
        if not f.is_relative_to(S.HOME/'Snapshots') or not f.is_file():raise ValueError('未找到快照')
        subprocess.Popen(['explorer.exe','/select,',str(f)]);return True
    if x['op']=='king':
        os.startfile(links.path()/'我是文献大王.exe');return True
    if x['op']=='choose':
        r=subprocess.run([str(S.ROOT/'算法能手.exe'),'--folder' if x.get('folder') else '--file'],capture_output=True,timeout=200)
        return r.stdout.decode('utf-8-sig').strip()
    p=x['path'].strip()
    if p.startswith('Attachments/'):
        f=(S.HOME/p).resolve()
        if not f.is_relative_to(S.HOME/'Attachments'):raise ValueError('无效附件')
    else:
        if not re.match(r'^[a-zA-Z]:[\\/]',p):raise ValueError('需填写本地磁盘上的完整路径')
        f=Path(p).resolve()
    if not f.exists():raise ValueError('位置已失效，请检查路径')
    if op=='snapshot':
        if not f.is_file() or f.stat().st_size>64*1024**2:raise ValueError('快照仅限 64 MiB 内的文件')
        if f.suffix.lower() in ('.pdf','.nxml'):raise ValueError('论文原件请直接关联文献大王')
        key=hashlib.sha256(f.read_bytes()).hexdigest()
        dest=S.HOME/'Snapshots'/(key+f.suffix.lower()+'.snapshot')
        if not dest.exists():shutil.copyfile(f,dest)
        return dict(id=dest.name,hash=key,at=S.now())
    if op=='indexPpt':
        if f.suffix.lower()!='.pptx':raise ValueError('只接受 PPTX')
        slides=[]
        with zipfile.ZipFile(f) as z:
            paths=[k for k in z.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml',k)]
            if sum(z.getinfo(n).file_size for n in paths)>32000000:raise ValueError('PPT 内容过大')
            for k in sorted(paths,key=lambda n:int(re.search(r'\d+',n).group())):
                data=z.read(k)
                if b'<!DOCTYPE' in data:raise ValueError('无效 PPT')
                slides.append(dict(page=int(re.search(r'\d+',k).group()),text=' '.join(v.text or '' for v in ET.fromstring(data).iter() if v.tag.endswith('}t'))[:6000]))
        return slides
    if f.is_file() and (x.get('reveal') or f.suffix.lower() not in {'.png','.jpg','.jpeg','.pptx','.pdf','.docx','.xlsx','.md','.txt','.csv','.tiff','.webp'}):
        subprocess.Popen(['explorer.exe','/select,',str(f)])
    else:os.startfile(f)
    return True
def prefs():
    return {k:S.getpref(k,{}) for k in ('appearance','ai','dav','upgrade','maps')}|dict(hasAI=bool(S.secret('ai')),hasDav=bool(S.secret('davkey')),syncAt=S.getpref('syncAt',''))
def api(x):
    op=x['op']
    if op.startswith('report'):return reports.dispatch(x)
    if op.startswith('assistant.'):return assistant.dispatch(x)
    if op.startswith('watch.'):return watch.dispatch(x)
    if op.startswith('mobile.'):return mobile.dispatch(x)
    if op=='load':return S.load(x.get('rev'))
    if op=='save':return S.commit(x['doc'],x['rev'],x['reason'],x.get('meta'))
    if op=='undo':return S.undo(x)
    if op=='history':return S.history()
    if op=='backup':return S.backup()
    if op=='restore':return S.restore(x)
    if op=='backups':return sorted([p.name for p in (S.HOME/'Backups').glob('*.sqlite3')],reverse=True)
    if op=='viewPut':S.putpref('localView:'+x['key'],x['value']);return True
    if op=='viewGet':return S.getpref('localView:'+x['key'])
    if op=='prefs':return prefs()
    if op=='configure':
        with S.settings():
            k=x['section'];v=x.get('value',{})
            if k not in ('appearance','ai','dav','upgrade','maps','literature'):raise ValueError('未知设置')
            if k in ('ai','dav'):
                old=S.getpref(k,{})
                url=urlsplit(v.get('url',''))
                if v.get('url') and (not url.hostname or url.username or url.password or url.query or url.fragment or (url.scheme!='https' and not (url.scheme=='http' and url.hostname in ('localhost','127.0.0.1')))):raise ValueError('地址仅限 HTTPS 或本机 HTTP')
                if old.get('url')!=v.get('url') or k=='dav' and old.get('user')!=v.get('user') or v.get('clear'):
                    for name in (['ai'] if k=='ai' else ['davkey','davpass']):S.setsecret(name,'')
            if k=='literature':
                root=links.local_root(v.get('root',''))
                if S.getpref('reader') and root!=links.path():raise ValueError('请先解除旧目录的配对')
                if x.get('literature') and not (root/'我是文献大王.exe').is_file():raise ValueError('请确认文献大王安装目录')
                if S.getpref('kingKeyDir')!=str(root):S.setsecret('literature','')
                S.putpref('kingKeyDir',str(root))
                v['root']=str(root)
            for name in {'ai':['ai'],'dav':['davkey','davpass'],'literature':['literature']}.get(k,[]):
                if x.get(name) or v.get('clear'):S.setsecret(name,x.get(name,''))
            if k=='literature':
                if v.get('root'):S.putpref('kingDir',v['root'])
            else:S.putpref(k,v)
        return prefs()
    if op=='sync':return merge.sync(x['mode'],x.get('expected'))
    if op in ('open','choose','king','snapshot','indexPpt','keyframe'):return fileop(x)
    if op=='fileStatus':
        return [bool(re.match(r'^[a-zA-Z]:[\\/]',p)) and Path(p).exists() for p in x['paths'][:500]]
    if op=='literature':return S.literature(x['query'])
    if op in ('release','downloadUpdate','installUpdate'):return upgrade.handle(x)
    if op=='ai':return S.ai(x['system'],x['user'])
    if op=='demo':return json.loads((S.ROOT/'Docs'/'Example.json').read_text('utf8'))
    if op=='poll':
        with S.db() as c:
            rev=c.execute('select max(rev) from revisions').fetchone()[0]
            news=[dict(i) for i in c.execute('select * from alerts where id>? order by id',(x.get('last',0),))]
        req=S.getpref('openRequest')
        if req:S.putpref('openRequest',None)
        return dict(rev=rev,news=news,req=req)
    raise ValueError('未知操作')
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,b,typ='application/json',code=200):
        self.send_response(code)
        if self.path=='/reader':
            self.send_header('Access-Control-Allow-Origin',self.headers['Origin'])
            self.send_header('Access-Control-Allow-Headers','X-AA-Link, Content-Type')
            self.send_header('Access-Control-Allow-Methods','POST')
        self.send_header('Content-Type',typ+'; charset=utf-8')
        self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'; object-src 'none'")
        try:self.end_headers();self.wfile.write(b)
        except ConnectionError:pass
    def do_GET(self):
        if self.headers.get('Host')!=self.server.addr:return self.send_error(403)
        path=self.path.split('?')[0]
        f=(WEB/('index.html' if path=='/' else path[1:])).resolve()
        if f.name in ('phone.html','phone.js') or not f.is_relative_to(WEB) or not f.is_file() or f.suffix not in MIME:return self.send_error(404)
        self.send(f.read_bytes(),MIME[f.suffix])
    def do_OPTIONS(self):
        if self.path=='/reader' and links.check(self):return self.send(b'')
        self.send_error(403)
    def do_POST(self):
        if self.path=='/reader' and self.headers.get('Host')==self.server.addr and links.check(self):
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<4096:raise ValueError()
                return self.send(S.dump(links.callback(json.loads(self.rfile.read(length)))).encode())
            except Exception:return self.send_error(400)
        srv=self.server
        if self.headers.get('Host')!=srv.addr or self.headers.get('Origin')!='http://'+srv.addr or not secrets.compare_digest(self.headers.get('X-Ace',''),srv.key):return self.send_error(403)
        if srv.touched:srv.touched=time.monotonic()
        try:
            size=int(self.headers.get('Content-Length','0'))
            if self.path=='/api' and 0<size<=54000000:
                x=json.loads(self.rfile.read(size))
                if x['op'] in ('pair','readerState','readerCheck','jump'):result=links.dispatch(x,srv)
                elif x['op']=='closing':srv.closing=time.monotonic();result=True
                elif x['op']=='ping':srv.closing=None;result=True
                elif x['op']=='exit':srv.touched=0;result=True
                else:
                    if x['op']=='load':srv.closing=None
                    result=api(x)
                    if x['op']=='installUpdate':srv.touched=0
                    if x['op']=='load' and '--headless' not in sys.argv:
                        (S.HOME/'Data'/'last-launch.txt').write_text(S.now()+' '+S.VERSION,'utf8')
            else:raise ValueError('请求大小或接口异常')
            data={'value':result}
        except HTTPError as e:data={'error':'远端请求失败 HTTP '+str(e.code)}
        except Exception as e:
            data={'error':str(e)[:400] or '操作失败，请检查输入'}
        self.send(S.dump(data).encode())
def main():
    if '--verify' in sys.argv:
        import ssl
        ssl.create_default_context()
        for f in ['index.html','core.js','graph.js','assistant.js','watch.js','styles.css','nodes.js','graph.css','manage.js','report.js','report.css','icons.js','ace.ico']:
            if not (WEB/f).is_file():raise ValueError(f+' 缺失')
        S.validate(json.loads((S.ROOT/'Docs'/'Example.json').read_text('utf8')))
        return
    S.init()
    if '--link-codex' in sys.argv:return assistant.link_codex()
    if '--codex-mcp' in sys.argv:return assistant.stdio(codex=True)
    if '--mcp' in sys.argv or '--plugin' in sys.argv:return assistant.stdio('--plugin' in sys.argv)
    S.backup(True)
    srv=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    srv.timeout=1;srv.addr='127.0.0.1:'+str(srv.server_port);srv.key=secrets.token_urlsafe(32)
    srv.touched=time.monotonic();srv.closing=None
    url='http://'+srv.addr+'/#'+srv.key
    if S.HOME==S.ROOT:
        try:links.activate(srv)
        except Exception:S.notify('请在设置中重新配对阅读器')
    watch.start()
    threading.Thread(target=merge.auto,daemon=True).start()
    if '--headless' in sys.argv:print(url,flush=True)
    else:
        edge=next((p for k in ['ProgramFiles(x86)','ProgramFiles','LocalAppData'] if (p:=Path(os.getenv(k,''))/'Microsoft/Edge/Application/msedge.exe').exists()),None)
        if not edge:raise RuntimeError('请先安装 Microsoft Edge')
        subprocess.Popen([str(edge),'--app='+url,'--user-data-dir='+str(S.HOME/'Profile'),'--no-first-run','--no-default-browser-check','--disable-background-mode','--disable-sync','--disable-features=msEdgeFirstRunExperience'])
    try:
        while srv.touched and (not srv.closing or time.monotonic()-srv.closing<12):
            if '--headless' not in sys.argv and time.monotonic()-srv.touched>600:break
            srv.handle_request()
    finally:srv.server_close();links.retire();mobile.stop()
if __name__=='__main__':
    try:main()
    except Exception:
        (S.HOME/'Build').mkdir(exist_ok=True,parents=True)
        (S.HOME/'Build'/'startup.log').write_text(traceback.format_exc(),'utf8')
        raise

