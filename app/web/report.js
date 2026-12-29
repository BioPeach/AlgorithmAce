/* Local PDF snapshots. Only the printable, filtered text object goes to the renderer. */
'use strict';
(()=>{
const {dialog,api,esc,icon}=A;
const list=x=>Array.isArray(x)?x:[];
const txt=x=>typeof x==='string'||typeof x==='number'?String(x):'';
const join=(items,sep=' · ')=>items.map(txt).map(x=>x.trim()).filter(Boolean).join(sep);
const date=x=>txt(x).slice(0,16).replace('T',' ');
const kinds={node:'节点',relations:'演进关系',compare:'横向比较',other:'补充'};
const labels={
 basic:'基本信息',dates:'公开日期',logic:'算法逻辑',evolution:'迭代变化',evaluation:'评测与局限',
 issues:'缺陷与补救',comments:'图上短评',notes:'笔记',evidence:'证据与题录',
 updates:'版本变更',custom:'自定义字段',relations:'演进关系',compare:'比较与总结',other:'补充内容'
};
const fields=[
 ['basic','summary','概述'],['basic','family','方法家族'],['basic','aliases','别名与关键词'],
 ['dates','preprint','预印本首次公开'],['dates','gitDate','Git 首次公开'],['dates','published','正式在线发表'],
 ['logic','input','输入'],['logic','logic','关键判断与步骤'],['logic','output','输出与单位'],
 ['evolution','baseline','基线版本'],['evolution','change','相对上代的改进'],['evolution','effects','效果与代价'],
 ['evaluation','conditions','适用条件'],['evaluation','limitations','局限与失败情形'],
 ['evaluation','dataset','数据集与参照标准'],['evaluation','metrics','指标与原值'],['evidence','evidence','证据与时间来源']
];
const reserved=/(?:^|[\s._:-])(?:file|files|path|repos?|script|account|auth|token|key|pass(?:word)?|secret|paperid|slides|code)(?:$|[\s._:-])|(?:api|access|private)[-_ ]?key|(?:directory|token|password|secret|filepath|filename|repo(?:sitory|url)|attachment)|附件|仓库地址|本机|本地|脚本|路径|代码|文件夹|用户名|账号|帐号|密码|密钥|令牌|授权|条目号|幻灯片|ppt(?:x)?/i;
// Never read the underlying sources. Exclude local references that were pasted into ordinary prose.
function clean(v) {
 return txt(v).replace(/\r\n?/g,'\n')
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g,'')
    .replace(/(?:\x60{3}[\s\S]*?(?:\x60{3}|$)|~~~[\s\S]*?(?:~~~|$))/g,'〔代码已省略〕')
    .replace(/\x60[^~\x60\n]*\x60/g,'〔行内代码已省略〕')
    .replace(/(?:file:\/+|(?:\b[A-Z]:[\\/]|\\\\|\/(?:Users|mnt|home|tmp|var|opt|Volumes|root)\/|~\/))[^，。；、\n<>"|]+/gi,'〔本地引用已省略〕')
    .replace(/(?:https?:\/\/|git@|ssh:\/\/)(?:[^\s<>，。；、]+@|(?:www\.)?(?:git(?:hub|lab)(?:\.com)?|gitee\.com|bitbucket\.org|localhost|127\.0\.0\.1))[^\s<>，。；、]*/gi,'〔链接已省略〕')
    .replace(/(?:https?:\/\/[^\s<>，。；、?#]+)[?#][^\s<>，。；、]*/gi,'〔链接已省略〕')
    .replace(/[^\s，。；、：<>/\\]*\.(?:pptx?|pptm|pdf|docx?|xlsx?|tsv|csv|ipynb|py|rmd|sh|bat|exe|js|ps1|cxx|cpp|java|zip|7z|rar|nxml|txt|md|json|ya?ml)\b/gi,'〔文件已省略〕')
    .replace(/(?:账号|帐号|授权(?:码|值)?|密钥|密码|令牌|条目号|文献大王\s*#|(?:api[-_ ]?key|bearer|password|secret|token|paperid)\b)\s*[#：:=]?\s*[^，。；、\n]*/gi,'〔私有信息已省略〕')
    .replace(/\b(?:sk-|ghp_|github_pat_)[\w-]{8,}|[\w.+-]+@[\w.-]+\.[a-z]{2,}/gi,'〔私有信息已省略〕')
    .replace(/^\s*(?:(?:import|from|def|function|const|let|var|class|return|print|git|pip|npm|python|powershell|curl)\s+[a-z_$./-]|(?:print|console\.log)\(|#!\/|<script\b)[^\n]*/gim,'〔代码已省略〕')
    .replace(/(?:〔代码已省略〕[ \t]*\n){2,}/g,'〔代码已省略〕\n').trim();
}
const row=(category,label,value)=>({category,label:clean(label),value:clean(value)});
const section=(kind,title,subtitle='',rows=[])=>({kind,title:clean(title),subtitle:clean(subtitle),rows});
function categoryFor(sectionKind,label) {
 if(sectionKind!=='node')return sectionKind;
 return fields.find(x=>x[2]===label)?.[0]||({'所选目标':'basic','短评':'comments','笔记':'notes','缺陷与补救':'issues','文献':'evidence','版本变更':'updates'})[txt(label).split(' · ')[0]]||'custom'
}
function restore(r) {
 return {title:clean(r.title),subtitle:clean(r.subtitle),summary:clean(r.summary),
   sections:list(r.sections).map(s=>section(s.kind,s.title,s.subtitle,list(s.rows).map(v=>row(categoryFor(s.kind,v.label),v.label,v.value))))};
}
function prepare(nodeIds,topicIds,title) {
 const d=A.doc;
 const index=new Map(d.nodes.filter(n=>!n.deleted).map(n=>[n.id,n]));
 const scopes=new Map(d.topics.filter(t=>!t.deleted).map(t=>[t.id,t.name]));
 const requested=[...new Set(nodeIds||[])].map(id=>index.get(id)).filter(Boolean);
 const ids=[...new Set(topicIds||[])];
 const active=new Set((ids.length?ids:requested.flatMap(n=>list(n.topics))).filter(k=>scopes.has(k)));
 const nodes=requested.filter(n=>list(n.topics).some(t=>active.has(t)));
 if(!nodes.length)throw Error('请先在当前研究目标中勾选需要导出的节点。');
 const selected=new Set(nodes.map(n=>n.id));
 const topics=ks=>list(ks).filter(k=>active.has(k)).map(k=>scopes.get(k)).join('、');
 const scope=r=>r&&!r.deleted&&(!r.topic||active.has(r.topic));
 const name=n=>join([n.name,n.version&&!txt(n.name).includes(n.version)?n.version:'']);
 const sections=nodes.map(n=>{
   const s=section('node',name(n),join([n.team,n.kind,topics(n.topics)]));
   function add(tag,label,text,allowBlank=false){
     const r=row(tag,label,text);
     if(r.value||allowBlank)s.rows.push(r)
   }
   for(const [tag,k,label] of fields)add(tag,label,n[k],tag==='dates');
   for(const i of list(n.issues).filter(scope)){
     const value=[['问题',i.name],['影响范围',i.scope],['补救及责任团队',i.fix],['上游状态',i.upstream],
          ['验证结果',i.validation],['依据',i.evidence]].filter(([k,v])=>txt(v).trim()).map(x=>join(x,'　')).join('\n');
     add('issues',join(['缺陷与补救',i.status]),value)
   }
   for(const [tag,label] of [['comments','短评'],['notes','笔记'],['updates','版本变更']]){
     for(const r of list(n[tag]).filter(scope)){
       const head=join([label,r.pinned?'置顶':'',tag==='comments'&&r.severity!=='普通'?r.severity:'',r.status,r.topic?scopes.get(r.topic):'']);
       add(tag,head,join([r.text,join([date(r.at).slice(0,10),r.source])],'\n'))
     }
   }
   for(const r of list(n.refs).filter(scope)){
     add('evidence',join(['文献',r.role]),join([r.title,r.doi?'DOI '+r.doi:'',r.place,r.page?'第 '+r.page+' 页':'']))
   }
   for(const [k,v] of Object.entries(n.custom||{})){
     if(!reserved.test(k))add('custom',k,v)
   }
   return s
 });
 const edges=d.edges.filter(e=>scope(e)&&selected.has(e.from)&&selected.has(e.to));
 if(edges.length)sections.push(section('relations','节点之间的联系','仅列出所选节点之间的连线',edges.map(e=>row('relations',e.type||'关联',
    join([name(index.get(e.from))+' → '+name(index.get(e.to)),e.label,e.evidence],'\n')))));
 for(const t of d.comparisons){
   if(t.deleted||list(t.topics).length&&!t.topics.some(k=>active.has(k)))continue;
   const cols=list(t.columns);
   const linked=new Set([...list(t.nodes),...cols.map(c=>c.node).filter(Boolean)]);
   const unselected=[...linked].filter(k=>!selected.has(k));
   const partial=unselected.length>0;
   const keep=cols.map((col,i)=>({i,col})).filter(({col})=>col.node?selected.has(col.node):!partial);
   if(!keep.some(x=>x.col.node))continue;
   const masks=new Set(unselected.flatMap(k=>[index.get(k)?.name,...cols.filter(c=>c.node===k).map(c=>c.name)]).filter(Boolean));
   for(const {col} of keep){masks.delete(col.name);masks.delete(index.get(col.node)?.name)}
   const omit=[...masks].sort((a,b)=>b.length-a.length);
   const elsewhere=list(t.topics).filter(i=>!active.has(i)).map(i=>scopes.get(i)).filter(Boolean);
   function excerpt(v){
     let x=txt(v).split('\n').filter(line=>!elsewhere.some(other=>line.includes('〔'+other+'〕'))).join('\n');
     for(const key of omit)x=x.replaceAll(key,'〔未选列〕');
     return x
   }
   const sectionTitle=excerpt(t.name)||'横向比较';
   const s=section('compare',sectionTitle,join([partial?'节选 · 仅所选节点列':'完整比较',topics(t.topics),
         t.baseline&&selected.has(t.baseline)?'基线 '+name(index.get(t.baseline)):'']));
   if(t.summary)s.rows.push(row('compare','比较总结',excerpt(t.summary)));
   for(const line of list(t.rows)){
     const key=txt(line.key);
     if(['files','repos','slides','paperId','path'].includes(key)||reserved.test(key.replace(/^custom:/,''))||
        reserved.test(line.name)||/^(?:资料|仓库|程序|文件)(?:$|与|及|说明|名称|列表)/.test(txt(line.name)))continue;
     const cells=keep.map(({i,col})=>{
       const cell=list(line.cells)[i];
       const raw=key==='topics'&&col.node?topics(index.get(col.node)?.topics):txt(cell?.value??cell);
       const value=clean(excerpt(raw));
       const title=col.name||index.get(col.node)?.name||'自定义列';
       const source=clean(excerpt(cell?.source));
       return join([title,value||'—',source&&source!==join([title,line.name])?'（'+source+'）':''],'　')
     });
     s.rows.push(row('compare',excerpt(line.name),cells.join('\n')))
   }
   sections.push(s)
 }
 const used=new Set(nodes.flatMap(n=>n.topics));
 return {
   title:(clean(title)||'方法演进报告').slice(0,160),
   subtitle:clean(topics([...active].filter(t=>used.has(t)))),
   summary:'',
   sections
 }
}

const Q=(el,s)=>el.querySelector(s);
const button=(key,label,i='',cls='',n=null)=>'<button type="button" data-report="'+key+'" class="'+cls+'"'+(n==null?'':' data-number="'+n+'"')+' title="'+esc(label)+'" aria-label="'+esc(label)+'">'+(i?icon(i,15):'')+(cls.includes('ar-mini')?'':esc(label))+'</button>';
const area=(label,key,v,lines=1,ph='')=>'<textarea rows="'+lines+'" data-field="'+key+'" aria-label="'+esc(label)+'" placeholder="'+esc(ph)+'">'+esc(v)+'</textarea>';
const kind=s=>kinds[s.kind]||kinds.other;
const security='自动排除附件、仓库路径和身份字段。请在导出前核对自由文本中的个人信息、本地引用和代码。';
const validate=report=>{
 if(!report.title.trim())throw Error('请填写报告标题。');
 if(!report.sections.length)throw Error('请至少保留一节内容。');
 if(report.sections.length>1000||report.sections.some(s=>s.rows.length>3000))throw Error('每份最多 1000 节，每节最多 3000 行。请分批导出。');
 if(new TextEncoder().encode(JSON.stringify(report)).length>6*1024*1024)throw Error('内容超过 6 MiB，请减少所选节点或内容类别。');
};
function saveVersion(report,group,pdf) {
 validate(report);
 return api('reportSave',{group:group||'',pdf,report})
}
function status(d,msg,ok=false) {
 const line=Q(d,'.dlgerr');
 line.textContent=msg;line.classList.toggle('ar-ok',ok)
}
function editor(model,previous=null,after=null) {
 let dirty=false,selected=0,preview=false;
 const off=new Set();
 let group=previous?.group||'';
 const body='<div class="ar-shell">'+
  '<div class="ar-meta"><label>报告标题<input data-report="title" data-field="title" maxlength="160" value="'+esc(model.title)+'"></label>'+
  '<label>副标题<input data-field="subtitle" placeholder="研究目标或报告范围" value="'+esc(model.subtitle)+'"></label>'+
  '<label class="ar-summary">导语'+area('导语','summary',model.summary,1,'可选，概括本报告的结论或待核问题')+'</label></div>'+
  '<div class="ar-layout"><aside class="ar-side"><div class="between"><b>导出内容</b>'+button('all','全选','','bare accent')+'</div><div class="ar-options"></div>'+
  '<div class="between ar-dir"><b>章节</b><small data-ar-count></small></div><nav class="ar-toc"></nav>'+button('addsection','添加章节','Plus','bare accent')+'</aside>'+
  '<main class="ar-page"></main></div><div class="ar-info">'+icon('ShieldCheck',15)+'<span>'+esc(security)+'</span></div></div>';
 const d=dialog(previous?'编辑报告 · 来自第 '+Number(previous.version)+' 版':'导出 PDF 报告',body,
   [['保存草稿',()=>save(false)],['导出 PDF',()=>save(true)]],1130);
 d.classList.add('ar-editor');
 Q(d,'[data-dlg="0"]').dataset.report='draft';
 Q(d,'[data-dlg="1"]').dataset.report='pdf';
 Q(d,'.dlgfoot .dlgerr').insertAdjacentHTML('beforebegin',button('preview','预览全文','BookOpen','bare')+button('history','导出记录','History','bare'));
 const main=Q(d,'.ar-page');
 const options=Q(d,'.ar-options');
 const toc=Q(d,'.ar-toc');
 const visibleRows=s=>s.rows.filter(r=>!off.has(r.category));
 const visibleSection=s=>s.rows.length?visibleRows(s).length>0:!off.has(s.kind==='node'?'basic':s.kind);
 const included=()=>model.sections.filter(visibleSection);
 function collect(){
   return {title:clean(model.title).slice(0,160),subtitle:clean(model.subtitle),summary:clean(model.summary),
     sections:included().map(s=>({kind:s.kind,title:clean(s.title)||kind(s),subtitle:clean(s.subtitle),
       rows:visibleRows(s).map(r=>({label:clean(r.label),value:clean(r.value)})).filter(r=>r.label||r.value)}))}
 }
 function mark(){
   dirty=true;status(d,'尚未保存 · 仅编辑报告副本',true)
 }
 function categories(){
   const tags=new Set();
   for(const s of model.sections){
     if(!s.rows.length)tags.add(s.kind==='node'?'basic':s.kind);
   for(const r of s.rows)tags.add(r.category)
   }
   options.innerHTML=Object.entries(labels).filter(([k])=>tags.has(k)).map(([k,v])=>
     '<label><input type="checkbox" data-ar-tag="'+k+'" '+(off.has(k)?'':'checked')+'>'+v+'</label>').join('')
 }
 function directory(){
   const preserve=toc.scrollTop;
   const count=included().length;
   Q(d,'[data-ar-count]').textContent=count+' / '+model.sections.length;
   toc.innerHTML=model.sections.map((s,i)=>visibleSection(s)?'<button type="button" class="ar-chapter '+(!preview&&selected===i?'soft':'bare')+'" data-report="section" data-number="'+i+'"><small>'+esc(kind(s))+'</small><span class="one">'+esc(s.title||'未命名')+'</span></button>':'').join('')||'<small>勾选内容类别以恢复章节。</small>';
   toc.scrollTop=preserve
 }
 function draw(){
   categories();
   if(!visibleSectionAt(selected))selected=model.sections.findIndex(visibleSection);
   directory();
   main.scrollTop=0;
   Q(d,'[data-report="preview"]').innerHTML=preview?icon('Pencil',15)+' 返回编辑':icon('BookOpen',15)+' 预览全文';
   if(preview){
     const r=collect(), shown=included();
     main.innerHTML='<div class="ar-proof"><small>正文预览 · 分页和版式以导出的 PDF 为准</small><h2>'+esc(r.title)+'</h2><p>'+esc(r.subtitle)+'</p><div class="txt">'+esc(r.summary)+'</div>'+
       r.sections.map((s,i)=>'<section><div class="between"><h3>'+esc(s.title)+'</h3>'+button('section','编辑此节','Pencil','bare',model.sections.indexOf(shown[i]))+'</div><small>'+esc(s.subtitle)+'</small>'+
       s.rows.map(r=>'<div class="ar-line"><b>'+esc(r.label)+'</b><div>'+esc(r.value)+'</div></div>').join('')+'</section>').join('')+'</div>';
     return
   }
   const s=model.sections[selected];
   if(!s){main.innerHTML='<div class="empty">请在左侧选择导出内容，或添加自定义章节。</div>';return}
   main.innerHTML='<div class="ar-controls between"><span class="badge">'+esc(kind(s))+'</span><div class="flex">'+
       button('earlier','上移','ArrowUp','bare')+button('later','下移','ArrowDown','bare')+button('drop','移除此节','Trash2','bare danger')+'</div></div>'+
     '<div class="ar-sec-title">'+area('章节标题','sectionTitle',s.title,1,'章节标题')+area('章节副标题','sectionSubtitle',s.subtitle,1,'可选，说明团队、版本或范围')+'</div>'+
     '<div class="ar-grid">'+s.rows.map((r,i)=>off.has(r.category)?'':'<div class="ar-row" data-ar-row="'+i+'">'+area('项目名称','label',r.label,1,'项目')+
       area('内容','value',r.value,Math.min(7,Math.max(1,r.value.split('\n').length)),'留空')+
       button('remove','移除此行','X','bare ar-mini',i)+'</div>').join('')+'</div>'+
     '<div class="between ar-bottom">'+button('addrow','添加一行','Plus','bare accent')+'<small>可直接修改每一项，原节点保持原样。</small></div>';
   Q(main,'[data-report="earlier"]').disabled=selected<=0;
   Q(main,'[data-report="later"]').disabled=selected>=model.sections.length-1;
   const current=Q(toc,'.soft');
   if(current)current.scrollIntoView({block:'nearest'})
 }
 function visibleSectionAt(i){return model.sections[i]&&visibleSection(model.sections[i])}
 function rejectClose(){
   if(d.busy)return;
   if(!dirty){d.close();return}
   A.confirm('放弃尚未保存的报告编辑？源节点和已保存版本会保留。').then(ok=>{if(ok)d.close()})
 }
 Q(d,'[data-x]').onclick=rejectClose;
 d.addEventListener('cancel',e=>{e.preventDefault();rejectClose()});
 d.addEventListener('input',e=>{
   const input=e.target,key=input.dataset.field;
   if(!key)return;
   const sec=model.sections[selected];
   if(key==='value'||key==='label')sec.rows[Number(input.closest('[data-ar-row]').dataset.arRow)][key]=input.value;
   else if(key==='sectionTitle'){sec.title=input.value;directory()}
   else if(key==='sectionSubtitle')sec.subtitle=input.value;
   else if(['title','subtitle','summary'].includes(key))model[key]=input.value;
   mark();if(preview)draw()
 });
 d.addEventListener('change',ev=>{
   const key=ev.target.dataset.arTag;
   if(key){ev.target.checked?off.delete(key):off.add(key);mark();draw()}
 });
 d.addEventListener('click',e=>{
   const el=e.target.closest('[data-report]');
   if(!el||d.busy||el.disabled)return;
   const key=el.dataset.report;
   if(!key||['pdf','draft','title'].includes(key))return;
   act(key,Number(el.dataset.number)).catch(err=>status(d,err.message))
 });
 async function act(key,n){
   const s=model.sections[selected];
   if(key==='history'){A.reports();return}
   if(key==='preview'){preview=!preview;draw();return}
   if(key==='section'){selected=n;preview=false;draw();return}
   if(key==='all'){off.clear()}
   else if(key==='addrow'){
     off.delete('other');s.rows.push(row('other','',''))
   }
   else if(key==='remove'){
     if(s.rows[n].value&&!await A.confirm('从这份报告中移除这一行？'))return;
     s.rows.splice(n,1)
   }
   else if(key==='addsection'){
     preview=false;off.delete('other');
     selected=model.sections.push(section('other','补充说明','',[row('other','补充','')]))-1
   }
   else if(key==='drop'){
     if(!await A.confirm('从本报告移除当前章节？不会删除原始记录。'))return;
     model.sections.splice(selected,1);selected=Math.min(selected,model.sections.length-1)
   }
   else if(key==='earlier'||key==='later'){
     const next=selected+(key==='earlier'?-1:1);
     if(!model.sections[next])return;
     [model.sections[next],model.sections[selected]]=[s,model.sections[next]];
     selected=next
   }else return;
   mark();draw();
   if(key==='addrow')Q(main,'.ar-row:last-child textarea')?.focus();
   if(key==='addsection')Q(main,'[data-field="sectionTitle"]')?.select()
 }
 async function save(pdf){
   const payload=collect();
   validate(payload);
   Q(d,'.dlgbody').inert=true;
   status(d,pdf?'正在生成 PDF…':'正在保存本机草稿…',true);
   try{
     const result=await saveVersion(payload,group,pdf);
     dirty=false;
     if(!d.open)return;
     d.close();after?.();
     receipt(result,after)
   }catch(e){status(d,e.message);return false}
   finally{Q(d,'.dlgbody').inert=false}
 }
 draw();
 status(d,previous?'继续编辑将保存为新版本':'编辑只影响本报告',true);
 return d
}

const file=(id,folder=false)=>api('reportOpen',{id,folder});
async function editVersion(meta,after){
 const data=meta.report?meta:await api('reportGet',{id:meta.id});
 if(!data?.report)throw Error('此版本缺少报告正文，请从图谱重新选择。');
 return editor(restore(data.report),data,after)
}
function receipt(meta,after) {
 const pdf=meta.pdf,actions=[];
 if(pdf)actions.push(['打开 PDF',async()=>{await file(meta.id);return false},'primary'],
                     ['定位文件',async()=>{await file(meta.id,true);return false}]);
 actions.push(['重新编辑',async d=>{await editVersion(meta,after);d.close()}],
              ['导出记录',d=>{d.close();if(!after)A.reports()},'soft']);
 const d=dialog(pdf?'PDF 已导出':'草稿已保存',
    '<div class="ar-result">'+icon(pdf?'FileCheck2':'NotebookText',28)+'<div><b>'+esc(meta.title)+'</b><p>第 '+Number(meta.version)+' 版 · '+esc(date(meta.at))+
    '</p><small>'+(pdf?'文件保存在本机 Exports 目录。':'可从导出记录继续编辑或生成 PDF。')+' 原始记录不变。</small></div></div>',actions,590);
 ['open','folder','edit','history'].slice(pdf?0:2).forEach((key,i)=>{Q(d,'[data-dlg="'+i+'"]').dataset.report=key});
 return d
}
A.safeText=clean;
A.exportText=()=> {
 const payload=prepare(A.doc.nodes.map(n=>n.id),A.doc.topics.map(t=>t.id),'方法研究记录');
 const md=v=>esc(clean(v)).replaceAll('[','\\[').replaceAll(']','\\]');
 return '# '+md(payload.title)+'\n\n'+md(payload.subtitle)+'\n\n'+payload.sections.map(s=>'## '+md(s.title)+'\n\n'+md(s.subtitle)+'\n\n'+s.rows.map(r=>'**'+md(r.label)+'**　'+md(r.value).replaceAll('\n','  \n')).join('\n\n')).join('\n\n')
};
A.exportPDF=(nodeIds,activeTopicIds,titleString)=>{
 try{return editor(prepare(nodeIds,activeTopicIds,titleString))}
 catch(err){A.toast(err.message);return null}
};
A.reports=()=>{
 const d=dialog('导出记录',
   '<div class="ar-filters"><input type="search" placeholder="搜索标题或日期" aria-label="搜索导出记录">'+
   '<select aria-label="记录类型"><option value="">全部类型</option><option value="pdf">PDF</option><option value="draft">草稿</option></select>'+
   '<label><input type="checkbox"> 仅看每份报告的最新版</label>'+button('reload','刷新','RefreshCw','bare')+'</div>'+
   '<div class="ar-history"></div><div class="ar-info">'+icon('Info',15)+
   '<span>每行保留一个版本的报告正文。可在任意版本上修改或重新导出，源节点和原 PDF 都会保留。</span></div>',[],995);
 d.classList.add('ar-library');
 let rows=[],waiting=false,seq=0;
 const root=Q(d,'.ar-history');
 const query=Q(d,'input[type="search"]'),type=Q(d,'select'),latest=Q(d,'input[type="checkbox"]');
 function render(){
   const q=query.value.trim().toLowerCase();
   const seen=new Set();
   const result=[];
   for(let n=0;n<rows.length;n++){
     const item=rows[n];
     const id=item.group||item.id;
     const newest=!seen.has(id);seen.add(id);
     if(latest.checked&&!newest)continue;
     if(type.value&&type.value!==(item.pdf?'pdf':'draft'))continue;
     if(q&&!join([item.title,date(item.at)]).toLowerCase().includes(q))continue;
     const ready=item.pdf&&item.exists;
     result.push('<article class="ar-record">'+icon(item.pdf?'FileText':'NotebookPen',20)+'<div class="grow">'+
       '<div class="flex"><b class="one" title="'+esc(item.title)+'">'+esc(item.title)+'</b>'+
       '<span class="badge'+(item.pdf&&!item.exists?' warn':'')+'">'+(ready?'PDF':item.pdf?'文件已移走':'草稿')+'</span></div>'+
       '<small>'+esc(date(item.at))+'　·　第 '+Number(item.version)+' 版'+(newest?'　·　最新':'')+'</small></div><div class="ar-links">'+
       (ready?button('open','打开 PDF','ExternalLink','soft',n)+button('folder','定位文件','FolderOpen','bare ar-mini',n):'')+
       button('edit','编辑','Pencil','bare',n)+button('again',item.pdf?'重新导出':'导出 PDF','FileDown','bare',n)+
       button('delete','移除记录','Trash2','danger bare ar-mini',n)+'</div></article>')
   }
   root.innerHTML=result.join('')||'<div class="empty">'+(rows.length?'没有匹配的记录。':'暂无记录。请在演进图中选择节点，导出 PDF 或保存报告草稿。')+'</div>';
   status(d,'当前显示 '+result.length+' / '+rows.length+' 个版本',true)
 }
 async function load(){
   const current=++seq;
   try{
     const data=await api('reports');
     if(d.open&&current===seq){rows=list(data);render()}
   }catch(err){if(d.open)status(d,err.message)}
 }
 async function act(key,idx){
   if(key==='reload')return load();
   const item=rows[idx];if(!item)return;
   if(key==='open'||key==='folder')return file(item.id,key==='folder');
   if(key==='edit')return editVersion(item,load);
   if(key==='again'){
     status(d,'正在重新生成 PDF…',true);
     const old=await api('reportGet',{id:item.id});
     const next=await saveVersion(old.report,item.group,true);
     await load();if(d.open)receipt(next,load);
     return
   }
   if(key==='delete'&&await A.confirm('仅移除「'+item.title+'」第 '+Number(item.version)+' 版的导出记录？移除后无法恢复此版正文。已保存的 PDF 文件会保留。')){
     await api('reportRemove',{id:item.id});await load()
   }
 }
 query.oninput=type.onchange=latest.onchange=render;
 d.addEventListener('click',async ev=>{
   const b=ev.target.closest('button[data-report]');
   if(waiting||!b)return;
   waiting=true;b.disabled=true;
   try{await act(b.dataset.report,Number(b.dataset.number))}
   catch(e){status(d,e.message)}
   finally{waiting=false;b.disabled=false}
 });
 status(d,'正在读取本机记录…',true);
 load();return d
};
})();
