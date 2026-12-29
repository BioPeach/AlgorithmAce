"""On-demand HTTPS companion. Paired sessions are in memory, scoped by topic."""
import ipaddress,secrets,ssl,threading,time,socket,json,datetime as dt,hashlib,os
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from cryptography import x509
from cryptography.hazmat.primitives import serialization,hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
import store as S

server=None
lock=threading.RLock()
def addresses():
    return sorted({ip for ip in socket.gethostbyname_ex(socket.gethostname())[2] if ipaddress.ip_address(ip).is_private and not ip.startswith(('127.','169.254.'))})
def certificate(ip):
    f=S.DATA/('mobile-'+ip+'.pem')
    if not f.exists():
        key=ec.generate_private_key(ec.SECP256R1())
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'AlgorithmAce LAN')])
        now=dt.datetime.now(dt.timezone.utc)
        cert=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-dt.timedelta(days=1)).not_valid_after(now+dt.timedelta(days=365)).add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(ip))]),critical=False).sign(key,hashes.SHA256())
        f.write_bytes(cert.public_bytes(serialization.Encoding.PEM)+key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    return f
def subset(d,ids):
    allowed=set(ids)
    def items(n,k):
        return [v for v in n.get(k,[]) if not v.get('topic') or v['topic'] in allowed]
    nodes=[]
    for n in d['nodes']:
        t=allowed.intersection(n['topics'])
        if not t:continue
        a={k:n.get(k,'') for k in ('id','name','team','version','change','logic','summary','preprint','gitDate','published','limitations','input','output')}
        def texts(k):
            return [{field:v[field] for field in ('id','text','topic','at','author','pinned','severity') if field in v} for v in items(n,k)]
        a.update(topics=sorted(t),notes=texts('notes'),comments=texts('comments'))
        a['refs']=[dict(id=r.get('id'),title=r.get('title'),page=r.get('page')) for r in items(n,'refs')]
        a['files']=[r.get('label','资料') for r in items(n,'files')]
        nodes.append(a)
    ni={n['id'] for n in nodes}
    return dict(topics=[dict(id=t['id'],name=t['name']) for t in d['topics'] if t['id'] in allowed],nodes=nodes,edges=[{k:e.get(k,'') for k in ('from','to','type')} for e in d['edges'] if e.get('topic','') in ('',*ids) and e['from'] in ni and e['to'] in ni])
def handle(s,x):
    import watch
    if x.get('op')!='read' and x.get('session')!=s.session_id:
        raise ValueError('配对会话已变化，请重新扫码。')
    a=S.load();d=a['doc'];scope=subset(d,s.topics)
    if x.get('op')=='read':
        scope.update(session=s.session_id,write=s.write)
        try:scope['updates']=watch.dispatch(dict(op='watch.mobile',topics=s.topics))
        except Exception:scope['updates']=[]
        return scope
    node=next((n for n in scope['nodes'] if n['id']==x['node'] and x['topic'] in n['topics']),None)
    if not node:raise ValueError('目标或节点不在当前共享范围内。')
    if x.get('op')=='open':
        if not any(r.get('id') and r['id']==x['ref'] for r in node['refs']):raise ValueError()
        S.putpref('openRequest',dict(node=x['node'],ref=x['ref']))
        return True
    if not s.write:raise ValueError('设备为只读')
    if x.get('op')!='append' or not isinstance(x.get('id'),str) or not x['id'].strip():raise ValueError('请求无效')
    field=x.get('field')
    if field not in ('notes','comments') or not isinstance(x['text'],str) or not 0<len(x['text'].strip())<=10000:raise ValueError()
    n=next(n for n in d['nodes'] if n['id']==node['id'])
    item='m'+hashlib.sha256((s.session_id+':'+x['id']).encode()).hexdigest()[:30]
    if not any(i.get('id')==item for i in n.get(field,[])):
        n.setdefault(field,[]).append(dict(id=item,text=x['text'].strip(),at=S.now(),topic=x['topic'],author='我 · 手机',pinned=False,severity='普通'))
        n['modified']=S.now()
        S.commit(d,a['rev'],'手机追加'+('笔记' if field=='notes' else '评论'),{'source':'手机'})
    return True
class Phone(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def sendval(self,payload,mime='application/json',code=200):
        self.send_response(code);self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'")
        self.send_header('Content-Length',str(len(payload)));self.end_headers();self.wfile.write(payload)
    def do_GET(self):
        if self.path not in ('/','/phone.js') or self.server is not server:return self.send_error(404)
        file='phone.js' if self.path!='/' else 'phone.html'
        self.sendval((S.ROOT/'app'/'web'/file).read_bytes(),'text/javascript' if file.endswith('js') else 'text/html')
    def do_POST(self):
        s=self.server
        try:
            if server is not s or self.path!='/mobile' or self.headers.get('Origin')!=s.url or not secrets.compare_digest(self.headers.get('X-Ace',''),s.token):raise ValueError()
            size=int(self.headers.get('Content-Length','0'))
            if not 1<=size<=60000:raise ValueError()
            x=json.loads(self.rfile.read(size))
            with lock:
                if s is not server:raise ValueError()
                r=handle(s,x)
            self.sendval(S.dump(r).encode())
        except Exception:self.sendval(b'{}',code=403)
def dispatch(x):
    global server
    if x['op']=='mobile.stop':
        stop()
    if x['op']=='mobile.start':
        ip=x['ip']
        if ip not in addresses() or not x['topics']:raise ValueError('请选择本机局域网地址和要共享的目标')
        stop()
        f=certificate(ip)
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(f)
        s=ThreadingHTTPServer((ip,0),Phone);s.socket=ctx.wrap_socket(s.socket,server_side=True)
        s.session_id=secrets.token_hex(16)
        s.token=secrets.token_urlsafe(32);s.url='https://'+ip+':'+str(s.server_port)
        s.topics=x['topics'];s.write=bool(x.get('write'));s.fingerprint=x509.load_pem_x509_certificate(f.read_bytes()).fingerprint(hashes.SHA256()).hex(':')
        server=s;threading.Thread(target=s.serve_forever,daemon=True).start()
    s=server
    return dict(ips=addresses(),url=s.url+'/#'+s.token if s else '',fingerprint=s.fingerprint if s else '',write=s.write if s else False,topics=s.topics if s else [])
def stop():
    global server
    s=server
    if s:
        server=None
        s.shutdown();s.server_close()

