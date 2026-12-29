'use strict';
(function(){
const {esc:e,icon:I,b,q,dialog,uid,now,toast,api}=A
const labels=A.labels={name:'名称',team:'团队',family:'算法家族',version:'版本',kind:'记录类型',aliases:'别名与关键词',baseline:'基线版本',input:'输入',logic:'关键判断与步骤',output:'输出与单位',summary:'一句话概述',change:'相对上代的改进',effects:'效果与代价',conditions:'适用条件',limitations:'局限与失败情形',metrics:'指标及原始数值',dataset:'数据集与参照标准',preprint:'预印本首次公开',gitDate:'该代 Git 首次公开',published:'正式在线发表',evidence:'证据与时间来源',color:'自定义节点色',desc:'研究范围',source:'出处',text:'正文',author:'作者',url:'仓库地址',path:'文件或目录',branch:'分支',paperId:'文献大王条目号',title:'题名',doi:'DOI',place:'章节 / 图表',page:'页码',role:'用途或角色',label:'用途标签',fix:'补救及责任团队',scope:'影响范围',upstream:'上游处理状态',validation:'验证结果',status:'跟进状态',severity:'提醒级别'}
const types={comments:'图上短评',notes:'节点笔记',issues:'缺陷与补救',refs:'关联文献',files:'本地资料',repos:'Git 仓库',updates:'版本变更'}
const fields={comments:['text','author','severity','status','source'],notes:['text','author','source'],issues:['name','scope','fix','upstream','validation','evidence','status'],refs:['title','paperId','doi','place','page','role'],files:['path','label','page','version','source'],repos:['url','branch','path'],updates:['text','source','author']}
const values=(d,ks)=>Object.fromEntries(ks.map(k=>[k,q(`[name="${k}"]`,d)?.value.trim()||'']))
function form(ks,obj={},special={}){
return ks.map(k=>{
 let v=obj[k]??'',wide=['evidence','summary','logic','desc','text','title','url','path','effects','limitations'].includes(k),options=special[k]
 return `<label class="${wide?'full':''}">${e(k==='path'&&ks.includes('url')?'跟踪子目录（可选）':labels[k]||k)}${Array.isArray(options)?`<select name="${k}">${[...new Set([...options,...(v?[v]:[])])].map(t=>`<option ${t===v?'selected':''}>${e(t)}</option>`).join('')}</select>`:wide&&k!=='path'&&k!=='url'?`<textarea rows="${k==='text' ?ks.includes('severity')?3:7:2}" name="${k}">${e(v)}</textarea>`:`<input name="${k}" value="${e(v)}" placeholder="${['gitDate','published','preprint'].includes(k)?'YYYY-MM-DD / YYYY-MM / YYYY':''}">`}</label>`
}).join('')
}
function ok(value,msg){if(!value)throw Error(msg)}
function modal(title,html,actions,width){
 return new Promise(resolve=>{let result=null;let d=dialog(title,html,actions.map(([s,fn,c])=>[s,async d=>{let v=await fn(d);if(v===false)return false;result=v},c]),width);d.addEventListener('close',()=>resolve(result))})
}
A.editTopic=async id=>{
 const old=A.topic(id)||{id:uid(),created:now()},ks=['name','aliases','desc']
 return modal(id?'编辑研究目标':'新建研究目标',`<div class="fields">${form(ks,old)}<label><span><input type="checkbox" id="pinned" ${old.pinned?'checked':''}> 置顶到首页</span></label></div>`,[
 ...(id?[['删除目标',async()=>{
 const used=A.doc.nodes.filter(n=>n.topics.includes(id))
 if(used.length||A.doc.comparisons.some(c=>c.topics?.includes(id)))throw Error('该目标仍有关联节点或比较，请先移除相应关联。')
 if(!await A.confirm('删除空目标？可从历史撤销。'))return false
 A.doc.topics=A.doc.topics.filter(t=>t.id!==id);await A.save('删除目标 '+old.name);return null
 },'danger']]:[]),
 ['保存目标',async d=>{const v=values(d,ks);ok(v.name,'请填写目标名称');ok(!A.doc.topics.some(t=>t.name===v.name&&t.id!==id),'已有同名目标');Object.assign(old,v,{modified:now(),pinned:q('#pinned',d).checked});if(!id)A.doc.topics.push(old);await A.save((id?'更新':'新建')+'研究目标 '+old.name);return old}]
 ],540)
}
A.editNode=async(id,options={})=>{
 if(!A.doc.topics.length&&!await A.editTopic())return null
 const parent=typeof options.parent==='object'?options.parent:A.node(options.parent)
 const old=A.node(id)||{id:uid(),topics:options.topics||parent?.topics||A.topics,team:parent?.team||'',family:parent?.family||'',baseline:parent?.name||'',created:now(),...Object.fromEntries(Object.keys(fields).map(k=>[k,[]]))}
 const ks=['name','team','family','version','kind','aliases','baseline','color','summary','input','output','logic','change','conditions','limitations','effects','metrics','dataset','preprint','gitDate','published','evidence']
 return modal(id?'编辑节点 · '+old.name:parent?'新增分支 · '+parent.name:'新建方法节点',`<div class="stack"><div class="flex wrap"><b>关联目标</b>${A.doc.topics.map(t=>`<label class="inpill"><input type="checkbox" name="topic" value="${t.id}" ${old.topics.includes(t.id)?'checked':''}>${e(t.name)}</label>`).join('')}</div>
 ${id?'<small>这里编辑共享字段，所有关联目标都会看到改动。只想记录本目标的评价，请添加目标专属短评或笔记。</small>':''}
 <div class="fields">${form(ks,old,{kind:['算法版本','仓库变更','应用内补救','报告缺陷','独立验证','反例','比较结论','其他']})}
 <label class="full">自定义字段 · 每行一项，字段名=内容<textarea name="custom" rows="2">${e(Object.entries(old.custom||{}).map(([k,v])=>k+'='+v).join('\n'))}</textarea></label>
 ${parent?'<label>上游关系<select name="edge">'+['迭代','分叉','补救','报告问题','对照','验证','引用'].map(k=>`<option>${k}</option>`).join('')+'</select></label>':''}
 </div></div>`,[['保存节点',async d=>{
 let v=values(d,ks),topics=[...d.querySelectorAll('[name=topic]:checked')].map(i=>i.value)
 ok(v.name&&topics.length,'需填写名称并至少关联一个研究目标')
 ok(!v.color||/^#[0-9a-f]{6}$/i.test(v.color),'颜色请填写 # 加六位色值，或留空')
 for(let k of ['preprint','gitDate','published'])if(v[k]){ok(/^\d{4}(-\d\d(-\d\d)?)?$/.test(v[k]),'日期未知请留空');let s=(v[k]+'-01-01').slice(0,10);ok(isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s,'日期无效')}
 let custom={}
 for(const l of q('[name="custom"]',d).value.split('\n').filter(v=>v.trim())){const j=l.indexOf('=');ok(j>0,'自定义字段请用等号隔开');const k=l.slice(0,j).trim();ok(k&&!['constructor','__proto__','prototype'].includes(k),'字段名不支持');custom[k]=l.slice(j+1)}
 const removed=old.topics.filter(t=>!topics.includes(t))
 if(removed.length&&Object.keys(fields).some(k=>old[k]?.some(r=>removed.includes(r.topic))))throw Error('先处理该目标专属的评论、笔记或资料，再解除关联。')
 if(removed.length&&!await A.confirm('仅解除目标关联，保留节点和其他目标的内容？'))return false
 Object.assign(old,v,{custom,topics,modified:now()})
 if(!id)A.doc.nodes.push(old)
 if(parent)A.doc.edges.push({id:uid(),from:parent.id,to:old.id,type:q('[name=edge]',d).value,label:'',topic:''})
 await A.save((id?'更新':'新建')+'节点 '+old.name);return old
 }]],780)
}
function remap(p){
 for(const [k,v] of Object.entries(A.prefs.maps||{}).sort((a,b)=>b[0].length-a[0].length)){
  if(p===k||p.toLowerCase().startsWith(k.toLowerCase()+'\\'))return v+p.slice(k.length)
 }
 return p
}
function subEdit(n,k,index,refresh,initial={}){
 const old=n[k]?.[index]||{id:uid(),author:'我',at:now(),...initial}
 const ks=fields[k],scope=n.topics.filter(t=>A.topics.includes(t))
 const lit=k==='refs',file=k==='files'
 const d=dialog(types[k]+' · '+n.name,`<div class="stack">${lit?`<div class="flex"><input class="grow" id="query" placeholder="文献大王中英文题名检索">${b('查已授权题录','query','Search')}${b('配置','configure')}</div><div class="popsel"></div><small>可手填编号与题名或 DOI。只关联原文，不复制文件。</small>`:''}
 ${file?`<div class="flex">${b('选择文件','file','File')}${b('选择文件夹','folder','Folder')}<small>只关联原位置，PPT 可记页码。脚本只定位。</small></div>`:''}
 <div class="fields">${form(ks,old,{severity:['普通','提醒','严重'],status:['跟进中','待核实','已解决','重新打开']})}
 ${k==='comments'?`<label><span><input name="pinned" type="checkbox" ${old.pinned?'checked':''}> 置顶在图上</span></label>`:''}
 ${['comments','notes','files','refs'].includes(k)?`<label>可见范围<select name="scopeId"><option value="">随共用节点</option>${n.topics.map(t=>`<option value="${t}" ${t===(old.topic??(scope.length===1&&n.topics.length>1?scope[0]:''))?'selected':''}>仅 ${e(A.topic(t)?.name)}</option>`).join('')}</select></label>`:''}
 </div></div>`,[
 ...(index!=null?[['移除',async()=>{if(!await A.confirm('移除此条记录？只解除关联，不删除原件。'))return false;n[k].splice(index,1);n.modified=now();await A.save('移除'+types[k]);refresh()},'danger']]:[]),
 ['保存',async d=>{
 const v=values(d,ks)
 if(lit)ok(v.title||v.doi,'请至少填写题名或 DOI')
 else ok(v[ks[0]],'请填写主要内容')
 if(k==='repos'){let u=new URL(v.url);ok(u.protocol==='https:'&&!u.username&&!u.password&&!u.search&&!u.hash,'使用不含账号密钥的 HTTPS 仓库地址')}
 if(file){ok(/^[A-Za-z]:[\\/]/.test(v.path),'请填写本地磁盘绝对路径');if(v.path!==old.path){delete old.slides;delete old.snapshots}}
 if(lit&&v.paperId)ok(/^[1-9]\d*$/.test(v.paperId),'条目号请用数字')
 if(v.text&&v.text===old.text&&index==null&&n[k]?.some(r=>r.text===v.text))throw Error('已有相同内容')
 if(old.text&&v.text!==old.text&&index!=null){old.previousAuthor=old.author;old.editedBy='我'}
 Object.assign(old,v,{topic:q('[name=scopeId]',d)?.value||'',modified:now()})
 if(k==='comments'){
 old.pinned=q('[name=pinned]',d).checked
 if(old.pinned)for(const t of n.comments||[])if(t.id!==old.id&&(t.topic||'')===old.topic)t.pinned=false
 }
 if(index==null)(n[k]??=[]).push(old)
 n.modified=now();await A.save(`${types[k]} · ${n.name}`);refresh()
 }]],640)
 let results=[]
 A.bind(d,async cmd=>{
 try{
 if(cmd==='query'){results=await api('literature',{query:q('#query',d).value.trim()});q('.popsel',d).innerHTML=results.map((r,i)=>`<div class="between"><span>${e(r.id+' · '+(r.zh_title||r.title))}</span>${b('选择','choose:'+i)}</div>`).join('')||'未找到匹配的授权题录'}
 if(cmd.startsWith('choose:')){let t=results[+cmd.split(':')[1]];for(let k of ['title','paperId','doi'])q(`[name=${k}]`,d).value=(k==='paperId'?t.id:t[k])||''}
 if(cmd==='configure'){d.close();A.go('settings','literature')}
 if(['file','folder'].includes(cmd)){let path=await api('choose',{folder:cmd==='folder'});if(path)q('[name=path]',d).value=path}
 }catch(err){q('.dlgerr',d).textContent=err.message}
 })
}
A.details=(id,element,refresh)=>{
 const n=A.node(id);if(!n)return
 const active=([k,r])=>!r.topic||A.topics.includes(r.topic)
 const html=(k,r,i)=>{
 let body=''
 if(k==='comments'||k==='notes'||k==='updates')body=`<div class="small">${r.pinned?I('Pin',13):''} ${e(r.author)} · ${e(r.at?.slice(0,10))} ${e([r.severity,r.status].filter(Boolean).join(' '))}</div><div class="txt ${r.severity==='严重'?'danger':''}">${e(r.text)}</div>${r.source?`<small>${e(r.source)}</small>`:''}`
 if(k==='refs')body=`<b>${e(r.title||r.doi)}</b> <small>${e([r.role,r.place,r.page&&'第 '+r.page+' 页'].filter(Boolean).join(' · '))}</small><div>${b('文献大王','jump:'+i,'ExternalLink','bare accent')}</div>`
 if(k==='repos')body=`${e(r.url)} <small>${e([r.branch,r.path].filter(Boolean).join(' / '))}</small><div>${b('检查仓库','watch','Activity','bare accent')}</div>`
 if(k==='issues')body=fields[k].filter(x=>r[x]).map(x=>`<div class="txt"><small>${labels[x]}　</small>${e(r[x])}</div>`).join('')
 if(k==='files')body=`<b>${e(r.label||r.path?.split(/[\\/]/).pop())}</b> <small>${e([r.page&&'第 '+r.page+' 页',r.version,r.source].filter(Boolean).join(' · '))}</small><div class="small">${e(remap(r.path||''))}</div><div class="flex wrap">${b('打开','open:'+i,'FolderOpen','bare')}${b('定位','reveal:'+i,'LocateFixed','bare')}${b('版本','snap:'+i,'History','bare')}${/\.pptx$/i.test(r.path)?b('逐页索引','index:'+i,'Search','bare'):''}</div>${r.slides?.length?`<small>已索引 ${r.slides.length} 页</small>`:''}`
 return `<div class="between rec"><div class="grow">${r.topic?`<span class="badge">仅 ${e(A.topic(r.topic)?.name)}</span>`:''}${body}</div>${b('','sub:'+k+':'+i,'Pencil','bare')}</div>`
 }
 const blocks=k=>`<section><div class="between"><b>${types[k]}</b>${b('添加','sub:'+k,'Plus','bare accent')}</div>${(n[k]||[]).map((r,i)=>active([k,r])?html(k,r,i):'').join('')}</section>`
 const pinned=(n.comments||[]).filter(r=>active(['',r])).sort((a,b)=>+!!b.pinned-+!!a.pinned)[0]
 const pair=(k,v)=>`<div class="pair"><span class="muted">${e(k)}</span><span class="txt">${e(v)}</span></div>`
 element.innerHTML=`<div class="acedetail"><div class="between"><span class="badge">${e([n.team,n.version,n.kind].filter(Boolean).join(' · ')||'节点')}</span>${b('收起','close','PanelRightClose','bare')}</div><h2>${e(n.name)}</h2><small>${e(n.topics.map(t=>A.topic(t)?.name).join(' / '))}</small>
 <div class="flex wrap">${b('编辑','edit','Pencil','bare accent')}${b('分支','branch','GitBranch','bare accent')}${b('比较','compare','Columns3','bare accent')}${b('历史','history','History','bare')}</div>
 ${pinned?`<div class="hot txt">${I('Pin',14)} ${e(pinned.text)}</div>`:''}<button class="add" data-do="sub:comments">写一条醒目评论…</button>
 ${n.summary?`<p class="txt">${e(n.summary)}</p>`:''}
 <section><b>算法逻辑</b>${['input','logic','output','baseline','change'].map(k=>pair(labels[k],n[k])).join('')}</section>
 <section>${pair('预印本',n.preprint)+pair('Git 上线',n.gitDate)+pair('正式发表',n.published)}</section>
 <details open><summary>证据与适用范围</summary>${['family','aliases','conditions','limitations','effects','metrics','dataset','evidence'].filter(k=>n[k]).map(k=>pair(labels[k],n[k])).join('')}${Object.entries(n.custom||{}).map(([k,v])=>pair(k,v)).join('')}</details>
 ${['comments','notes','refs','files','repos','issues','updates'].map(blocks).join('')}<section><b>关联路线</b>${A.doc.edges.filter(r=>r.from===id||r.to===id).map(r=>`<div class="rec"><small>${e(r.type)}</small> ${e(A.node(r.from)?.name)} → ${e(A.node(r.to)?.name)}<p class="txt">${e(r.label||r.evidence)}</p></div>`).join('')}</section>${b('删除节点','delete','Trash2','bare danger')}</div>`
 const box=q('.acedetail',element)
 A.bind(box,async cmd=>{
 const [op,k,s]=cmd.split(':'),f=n.files?.[+k]
 if(op==='close')return refresh('close')
 if(op==='sub')return subEdit(n,k,s===undefined?null:+s,()=>refresh())
 if(op==='edit'||op==='branch'){const result=await A.editNode(op==='edit'?id:null,{parent:op==='branch'?id:null});if(result){A.graphFocus=result.id;refresh()}return}
 if(op==='compare')return A.go('compare',[id])
 if(op==='history')return A.go('history',{node:id})
 if(op==='watch')return A.go('watch',n.topics)
 if(op==='jump'){
 try{await api('jump',{node:id,index:+k});toast('已请求阅读器定位，若正在编辑请先回到文献列表')}catch(err){const r=n.refs[+k];dialog('定位文献',`<p>${e(err.message)}</p><p>${e([r.title,r.doi,r.place,r.page].filter(Boolean).join(' · '))}</p>`,[['复制题名或 DOI',()=>A.copy(r.doi||r.title)],['打开文献大王',()=>api('king')],['联动设置',()=>A.go('settings','literature')]])}
 }
 if(op==='open'||op==='reveal'){
 if(op==='open'&&!await A.confirm('仅打开可信文件。\\n'+remap(f.path)))return
 await api('open',{path:remap(f.path),reveal:op==='reveal'})
 }
 if(op==='snap'){
 const d=dialog('资料版本 · '+(f.label||f.path),`<p>仅手动保存小文件快照，原件保留原位。快照不随同步传输。</p>${(f.snapshots||[]).map((t,i)=>`<div class="between rec">${e(t.at)} · ${e(t.hash.slice(0,10))}${b('定位副本','show:'+i)}</div>`).join('')}`,[['保存当前版本',async()=>{let t=await api('snapshot',{path:remap(f.path)});if(f.snapshots?.at(-1)?.hash===t.hash)throw Error('内容没有变化');(f.snapshots??=[]).push(t);await A.save('保存资料快照');refresh()}]])
 A.bind(d,cmd=>api('keyframe',{id:f.snapshots[+cmd.split(':')[1]].id}))
 }
 if(op==='index'&&await A.confirm('提取 PPT 各页文字放入研究记录，可能包含敏感内容，启用同步时也会同步。继续？')){f.slides=await api('indexPpt',{path:remap(f.path)});await A.save('索引 PPT');refresh()}
 if(op==='delete'&&await A.confirm('彻底移除节点及相关连线？涉及 '+n.topics.map(t=>A.topic(t).name).join('、')+'。已保存的比较保留历史快照，可在历史中撤销。')){
 A.doc.nodes=A.doc.nodes.filter(v=>v.id!==id);A.doc.edges=A.doc.edges.filter(v=>v.from!==id&&v.to!==id);await A.save('删除节点 '+n.name);refresh('close')
 }
 })
}
})();
