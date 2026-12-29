"""Editable local export revisions. Only a plain-text whitelist reaches the print engine."""
import os, re, html, tempfile, subprocess, threading, urllib.parse, time
from pathlib import Path
import store as S

lock=threading.Lock()
MASK='〔已隐藏本地引用〕'
PATH=re.compile(r"""(?ix)
    file\s*:\s*[/\\]|(?!(?:http|https)://)[a-z]\s*:\s*[/\\](?!/)|\\\\|(?:^|[\s"'(（=：:，、])(?:/(?!/)|~[/\\]|\.\.?[/\\])(?=[\w.]|[\u4e00-\u9fff])
    |%(?:userprofile|appdata|localappdata|temp)%|\$env:|\$HOME[/\\]
    |(?:^|[：:，、（(=])(?:users?|home|var|mnt|private|tmp|volumes|opt|downloads|desktop|documents)[/\\]
    |\b(?:localhost|127\.0\.0\.1)(?::\d+)?/
    |\.(?:ppt[xm]?|potx|ppsx|ps1|pyw?|ipynb|sh|bat|cmd|exe|jar|cxx|cpp|cs|js|mjs|ts|rb|sql|R|Rmd|html?|vbs|java)(?![\w])
    |(?:^|[\s：])(attachments|snapshots)[/\\]
    |[\w.-]+\\[\w.-]+
""")
def clean(s):
    if not isinstance(s,str):raise ValueError('报告仅接受纯文本')
    s=re.sub(r'(?s)(?:' + chr(96)*3 + r'|~~~).*?(?:' + chr(96)*3 + r'|~~~|$)','〔已隐藏代码块〕',s)
    lines=[]
    for line in s.splitlines():
        probe=urllib.parse.unquote(urllib.parse.unquote(line)).replace('／','/').replace('＼','\\').replace('：',':')
        match=PATH.search(probe)
        if match:
            # Suppress the rest of the line too, since paths may contain spaces.
            line=(line[:match.start()].rstrip()+' ' if line==probe and match.start() else '')+MASK
        line=re.sub(r'(?i)\bhttps?://\S*?@\S+|\b(?:github_pat_|gh[pousr]_|sk-)[\w-]{8,}|\b(?:Bearer|token|password|api[_-]?key)\s*[=: ]\s*\S+', '〔凭据已省略〕',line)
        lines.append(line.replace('\x00',''))
    return '\n'.join(lines).strip()
def sanitize(r):
    if not isinstance(r,dict) or len(S.dump(r).encode())>6*1024**2:raise ValueError('报告不能超过 6 MiB')
    out={k:clean(r.get(k,'')) for k in ('title','subtitle','summary')}
    if not 0<len(out['title'])<=160:raise ValueError('标题需在 1 到 160 个字符之间')
    items=out['sections']=[]
    if not isinstance(r.get('sections'),list) or not 1<=len(r['sections'])<=1000:raise ValueError('请保留 1 至 1000 节')
    for sec in r['sections']:
        kind=sec.get('kind')
        item=dict(kind=kind if kind in ('node','compare','relations') else 'other',title=clean(sec.get('title','')),subtitle=clean(sec.get('subtitle','')),rows=[])
        rows=sec.get('rows',[])
        if not isinstance(rows,list) or len(rows)>3000:raise ValueError('单节最多 3000 行')
        for row in rows:
            item['rows'].append({k:clean(row.get(k,'')) for k in ('label','value')})
        items.append(item)
    return out

def comparison_table(rows):
    """Keep edited / irregular rows intact whenever a table would be ambiguous."""
    if not rows:return ''
    columns=None;values=[];sources=None
    for row in rows:
        lines=[]
        for value in row['value'].splitlines():
            if lines and ('　' not in value or value.startswith('　') or '　（' in value and value.count('　')==1):
                lines[-1]+='\n'+value
            else:lines.append(value)
        items=[v.split('　') for v in lines]
        if not 2<=len(items)<=5 or any(len(v) not in (2,3) for v in items):return ''
        labels=[v[0] for v in items]
        if not columns:
            columns=labels
            sources=[v[2] if len(v)==3 else '' for v in items]
        if labels!=columns:return ''
        if any((v[2] if len(v)==3 else '')!=sources[i] for i,v in enumerate(items)):return ''
        values.append([row['label']]+[v[1] for v in items])
    if any(sources) and not any(['（'+v+'）' for v in row[1:]]==sources for row in values):values.append(['证据']+sources)
    def line(tag,cells):
        return '<tr>'+''.join('<'+tag+'>'+html.escape(v)+'</'+tag+'>' for v in cells)+'</tr>'
    return '<table><thead>'+line('th',['比较项']+columns)+'</thead><tbody>'+''.join(line('td',v) for v in values)+'</tbody></table>'

def markup(r,version,at):
    esc=html.escape
    head="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><title>算法能手</title>
<style>
@page { size:A4; margin:18mm 17mm 19mm; @bottom-left { content:"算法能手    /    方法学研究";font:9pt "Microsoft YaHei";color:#565971; }
@bottom-right { content:counter(page) "    /    " counter(pages);font:9pt Segoe UI;color:#565971; } }
*{box-sizing:border-box}body{margin:0;color:#20233a;font:9.8pt/1.44 "Microsoft YaHei","Microsoft JhengHei",sans-serif;print-color-adjust:exact;overflow-wrap:anywhere}
header{border-top:4pt solid #6444bd;padding:8pt 0 6pt;break-after:avoid}
.line{display:flex;align-items:center;justify-content:space-between}
.brand{font-weight:bold;color:#6444bd;letter-spacing:1pt}
small{font-size:9pt;color:#555d70}h1,h2,p{white-space:pre-wrap;margin:0}h1{font-size:21pt;line-height:1.4;margin:8pt 0 4pt}
.intro{padding:6pt 10pt;background:#f3f0fb;border-left:2pt solid #724bd0;margin-top:7pt}
section{margin-bottom:12pt}section+section.node{break-before:page}section.relations{break-inside:avoid}
h2{font-size:16pt;line-height:1.4;margin:4pt 0}
.tag{font-size:9pt;font-weight:bold;color:#6444bd}.tag.compare{color:#007063}.tag.relations{color:#91520d}
.top{padding:5pt 0 7pt;border-bottom:1.3pt solid #8d85b3;break-after:avoid}
.row{display:grid;grid-template-columns:110pt auto;border-bottom:.6pt solid #e2e4f0}
.row.short{break-inside:avoid}.row p{min-width:0;padding:3pt 7pt}.row p:first-child{color:#424366;font-weight:bold;background:#f5f6fb}.row p:last-child{white-space:pre-wrap}
.row.alert p:first-child{background:#fff2e7;color:#9a410d}
table{border-collapse:collapse;table-layout:fixed;width:100%;margin-top:9pt;font-size:9.1pt}
th,td{border:.6pt solid #d9ddee;text-align:left;vertical-align:top;padding:4pt;white-space:pre-wrap}th{color:#125c57;background:#def2ed}th:first-child,td:first-child{width:63pt;font-weight:bold}td:first-child{background:#f3f4fa}tr{break-inside:avoid}
</style><body>"""
    buf=[head,f'<header><div class="line"><div class="brand">算法能手　 /　方法学研究</div><small>{esc(at[:10])}　 ·　 第 {version} 版</small></div><h1>{esc(r["title"])}</h1><p>{esc(r["subtitle"])}</p>']
    if r['summary']:buf.append('<p class="intro">'+esc(r['summary'])+'</p>')
    buf.append('</header>')
    for idx,sec in enumerate(r['sections'],1):
        kind=sec['kind']
        label={'node':'算法节点','compare':'横向比较','relations':'演进关系','other':'研究记录'}[kind]
        buf.append(f'<section class="{kind}"><div class="top"><div class="tag {kind}">{idx:02}　{label}</div><h2>{esc(sec["title"])}</h2><p>{esc(sec["subtitle"])}</p></div>')
        rows=sec['rows']
        leading=1 if rows and rows[0]['label']=='比较总结' else 0
        table=comparison_table(rows[leading:]) if kind=='compare' else ''
        for row in (rows[:leading] if table else rows):
            k,v=row['label'],row['value']
            cls='row'+(' short' if len(k)+len(v)<380 and v.count('\n')+k.count('\n')<8 else '')
            if re.search(r'缺陷|评论|局限|警告|短评',k):cls+=' alert'
            buf.append(f'<div class="{cls}"><p>{esc(k)}</p><p>{esc(v)}</p></div>')
        if table:buf.append(table)
        buf.append('</section>')
    return ''.join(buf)+'</body></html>'

def print_pdf(r,version,at,dest):
    edge=next((p for k in ('ProgramFiles(x86)','ProgramFiles','LocalAppData') if (p:=Path(os.getenv(k,''))/'Microsoft/Edge/Application/msedge.exe').is_file()),None)
    if not edge:raise ValueError('导出需要 Microsoft Edge')
    dest.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ace-print-',ignore_cleanup_errors=True) as tmp:
        root=Path(tmp)
        source=root/'report.html'
        try:
            source.write_text(markup(r,version,at),encoding='utf8')
            args=[str(edge),'--headless=new','--disable-background-networking','--disable-component-update','--disable-background-mode','--disable-sync','--disable-extensions','--no-first-run','--no-default-browser-check','--proxy-server=http://127.0.0.1:1','--user-data-dir='+str(root/'browser'),'--no-pdf-header-footer','--print-to-pdf='+str(dest),source.as_uri()]
            proc=subprocess.run(args,cwd=root,timeout=130,creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            # Edge may hand the print job to a second process before returning.
            deadline=time.monotonic()+65
            while proc.returncode==0 and time.monotonic()<deadline:
                try:
                    with dest.open('rb') as f:
                        if f.read(5)==b'%PDF-' and f.seek(0,2)>800:
                            f.seek(-256,2)
                            if f.read().rstrip().endswith(b'%%EOF'):return
                except OSError:pass
                time.sleep(.18)
            raise ValueError('PDF 未完整生成，请检查文件夹权限与 Edge 版本')
        finally:source.unlink(missing_ok=True)

def filename(row):
    return S.HOME/'Exports'/('AlgorithmAce-'+row['at'][:10]+'-v'+str(row['version'])+'-'+row['id'][:10]+'.pdf')
def summary(row,detail=False):
    out={k:row[k] for k in ('id','version','title','at','count')}
    out.update(group=row['series'],pdf=bool(row['pdf']),exists=bool(row['pdf'] and filename(row).is_file()))
    if detail:out['report']=S.unpack(row['content'])
    return out
def dispatch(x):
    with lock:
        op=x['op']
        with S.db(True) as c:
            c.execute('CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY,series TEXT,version INTEGER,at TEXT,title TEXT,count INTEGER,pdf INTEGER,content BLOB,UNIQUE(series,version))')
            if op=='reports':return [summary(z) for z in c.execute('SELECT id,series,version,at,title,count,pdf FROM reports ORDER BY rowid DESC')]
            if op=='reportSave':
                group=x.get('group') or S.uid()
                v=c.execute('SELECT max(version) FROM reports WHERE series=?',(group,)).fetchone()[0]
                if x.get('group') and not v:raise ValueError('记录已移除，请作为新报告保存')
            else:
                found=c.execute('SELECT * FROM reports WHERE id=?',(x.get('id'),)).fetchone()
                if not found:raise ValueError('记录不存在')
                if op=='reportRemove':
                    c.execute('delete from reports where id=?',(found['id'],));return True
                if op=='reportGet':return summary(found,True)
                if op=='reportOpen':
                    dest=filename(found)
                    if not dest.is_file():raise ValueError('原文件已移动，请重新导出')
                    if x.get('folder'):subprocess.Popen(['explorer.exe','/select,',str(dest)])
                    else:os.startfile(dest)
                    return True
                raise ValueError('未知报告操作')
        r=sanitize(x['report']);pdf=x.get('pdf') is True
        item=dict(id=S.uid(),series=group,version=(v or 0)+1,at=S.now(),title=r['title'],count=sum(q['kind']=='node' for q in r['sections']),pdf=int(pdf),content=S.encode(r))
        if pdf:print_pdf(r,item['version'],item['at'],filename(item))
        with S.db(True) as c:
            c.execute('INSERT INTO reports VALUES (:id,:series,:version,:at,:title,:count,:pdf,:content)',item)
        return summary(item,True)
