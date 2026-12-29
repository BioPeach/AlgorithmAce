'use strict';
(function(){
const q=(s,d=document)=>d.querySelector(s),esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;')
const key=location.hash.slice(1)||sessionStorage.aceToken
if(key)sessionStorage.aceToken=key
history.replaceState(null,'','/')
const uid=()=>crypto.randomUUID().replaceAll('-',''),now=()=>new Date().toISOString()
function icon(n,size=16){
 const v=window.lucide?.icons?.[n]||window.lucide?.[n]
 if(!Array.isArray(v))return ''
 return `<svg width="${Number(size)}" height="${Number(size)}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${v.map(([t,a])=>`<${t} ${Object.entries(a).filter(([k])=>k!=='key').map(([k,val])=>`${k}="${esc(val)}"`).join(' ')}/>`).join('')}</svg>`
}
async function api(op,args={}){
 const res=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Ace':key},body:JSON.stringify({...args,op})})
 if(!res.ok)throw Error('无法连接本机服务，请重新启动算法能手')
 const data=await res.json()
 if(data.error)throw Error(data.error)
 return data.value
}
let timer
function toast(t){let el=q('#toast');el.textContent=String(t??'');clearTimeout(timer);timer=setTimeout(()=>el.textContent='',4400)}
function dialog(title,html,actions=[],width=640){
 const d=document.createElement('dialog')
 d.className='ace-dlg';d.style.width=Number(width)+'px'
 d.innerHTML=`<div class="bar between"><h2>${esc(title)}</h2><button class="bare" data-x title="关闭">${icon('X')}</button></div><div class="dlgbody">${html}</div><div class="dlgfoot"><span class="dlgerr" role="status"></span>${actions.map(([label,fn,css],i)=>`<button data-dlg="${i}" class="${css||(i===actions.length-1?'primary':'')}">${esc(label)}</button>`).join('')}</div>`
 document.body.append(d);q('[data-x]',d).onclick=()=>d.close()
 d.querySelectorAll('[data-dlg]').forEach(b=>b.onclick=async()=>{
  if(d.busy)return;d.busy=true;b.disabled=true;q('.dlgerr',d).textContent=''
  try{let action=actions[+b.dataset.dlg][1];if(!action||await action(d)!==false)d.close()}catch(e){q('.dlgerr',d).textContent=e.message||String(e)}finally{d.busy=false;b.disabled=false}
 })
 d.addEventListener('close',()=>d.remove());d.showModal();return d
}
const confirm=text=>new Promise(resolve=>{const d=dialog('请确认',`<p class="txt">${esc(text)}</p>`,[['取消'],['确认',()=>resolve(true)]],430);d.addEventListener('close',()=>resolve(false))})
const ask=(title,v='')=>new Promise(resolve=>{const d=dialog(title,`<input style="width:100%" value="${esc(v)}">`,[['取消'],['确认',d=>resolve(q('input',d).value)]],460);d.addEventListener('close',()=>resolve(null));q('input',d).focus();q('input',d).onkeydown=e=>{if(e.key==='Enter')q('.primary',d).click()}})
const download=(name,txt,mime='text/plain')=>{const a=document.createElement('a');a.href=URL.createObjectURL(txt instanceof Blob?txt:new Blob([txt],{type:mime+';charset=utf-8'}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000)}
const A=window.A={esc,icon,uid,now,api,toast,dialog,confirm,ask,download,q,copy:async text=>{await navigator.clipboard.writeText(text);toast('已复制')},doc:{},rev:0,settings:{},main:q('#main'),topics:[],graphFocus:'',node:id=>A.doc.nodes.find(n=>n.id===id),topic:id=>A.doc.topics.find(n=>n.id===id),go,render:()=>go(A.page,A.arg),reload,save,ai:(system,user)=>api('ai',{system,user}),appearance}
A.b=(label,id,ic='',cls='')=>`<button class="${cls}" data-do="${esc(id)}">${ic?icon(ic):''}${esc(label)}</button>`
A.bind=(root,func)=>root.addEventListener('click',ev=>{let b=ev.target.closest('[data-do]');if(b&&root.contains(b))Promise.resolve(func(b.dataset.do,b,ev)).catch(e=>toast(e.message))})
const {b}=A
const menu=[['home','目标','LayoutGrid'],['graph','演进图','Network'],['compare','比较','Columns3'],['search','搜索','Search'],['watch','仓库动态','Activity'],['assistant','对话导入','MessagesSquare'],['stats','统计','ChartNoAxesColumn'],['history','历史','History'],['settings','设置','Settings2']]
function nav(){
 q('#top').innerHTML=`<button class="bare brand" data-do="home"><img src="/ace.ico" alt="">算法能手</button>`+menu.map(([p,t,i],j)=>(j===4?'<i class="grow"></i>':'')+b(t+(p==='watch'&&A.unread?' '+A.unread:p==='assistant'&&A.pending?' '+A.pending:''),p,i,p===A.page?'soft':'bare')).join('')+`<span class="badge">v1.0.0</span><button class="bare" data-do="exit" title="退出应用">${icon('Power')}</button>`
}
A.bind(q('#top'),async p=>{
 if(p==='exit'){if(await confirm('退出应用并停止本次监测与手机配对？')){await api('exit');window.close();A.main.textContent='已退出，可关闭窗口。'}return}
 go(p)
})
function go(p,arg){
 if(A.page==='graph'||A.page==='compare')window.disposeGraph?.()
 A.page=p;A.arg=arg;A.topics=A.topics.filter(id=>A.topic(id));if(!A.topics.length&&A.doc.topics.length)A.topics=[A.doc.topics[0].id]
 nav()
 A.main.replaceChildren();A.main.className='';A.main.removeAttribute('style');A.main.scrollTop=0;A.main.onclick=A.main.onchange=A.main.oninput=null
 const fn={home,graph:window.drawGraph,compare:window.drawCompare,watch:window.drawWatch,assistant:window.drawAssistant,search:A.search,settings:A.config,history:A.history,stats:A.stats}[p]
 if(!fn)throw Error('功能组件未加载，请检查程序文件')
 Promise.resolve(fn(arg)).catch(e=>toast(e.message))
}
async function reload(){
 const v=await api('load');A.doc=v.doc;A.rev=v.rev;q('#changed').hidden=true
}
let write=Promise.resolve()
function save(reason,meta={}){
 const snapshot=structuredClone(A.doc)
 const run=async()=>{
  let r
  try{r=await api('save',{doc:snapshot,rev:A.rev,reason,meta})}
  catch(e){q('#changed').hidden=false;throw e}
  A.rev=r.rev;return r
 }
 write=write.then(run,run);return write
}
async function appearance(){
 const pref=A.prefs=await api('prefs'),cfg=A.settings={theme:'auto',color:'#6341bf',teamColors:{},density:'compact',...pref.appearance}
 const r=document.documentElement,dark=cfg.theme==='dark'||cfg.theme==='auto'&&matchMedia('(prefers-color-scheme: dark)').matches
 r.dataset.theme=dark?'dark':'light';r.dataset.density=cfg.density
 if(/^#[a-fA-F0-9]{6}$/.test(cfg.color)){
  let [a,g,b]=cfg.color.match(/[0-9a-f]{2}/ig).map(x=>parseInt(x,16)),l=(a*299+g*587+b*114)/1000
  r.style.setProperty('--p',dark&&l<155?'color-mix(in srgb,'+cfg.color+' 55%,white)':!dark&&l>170?'color-mix(in srgb,'+cfg.color+' 60%,black)':cfg.color);r.style.setProperty('--on',dark||l>190?'#15172a':'#fff')
 }
 r.style.setProperty('--fs',(Number(cfg.font)||14)+'px')
}
let filter='',sort='modified',onlyPin=false,selection=new Set()
function home(){
 let root=document.createElement('div');A.main.append(root);root.className='page homegrid'
 const selected=()=>A.doc.topics.filter(t=>selection.has(t.id))
 const available=()=>A.doc.topics.filter(t=>!onlyPin||t.pinned).filter(t=>!filter||[t.name,t.aliases,t.desc].join(' ').toLowerCase().includes(filter.toLowerCase())).sort((a,b)=>(+!!b.pinned)-(+!!a.pinned)||(sort==='name'?a.name.localeCompare(b.name,'zh'):String(b[sort]||'').localeCompare(String(a[sort]||''))))
 root.innerHTML=`<div class="between"><div class="flex"><h1>研究目标索引</h1><small>${A.doc.topics.length} 个目标</small></div><div class="flex">${b('导出记录','reports','FileText','bare')}${b('示例项目','demo','FlaskConical','bare')}${b('导入 / 导出','files','FileInput')}${b('新建研究目标','add','Plus','primary')}</div></div>
 <div class="flex lookup">${icon('Search',18)}<input class="grow" id="quick" value="${esc(filter)}" placeholder="筛选研究目标，按 Enter 检索算法、笔记、文件和全部字段"><select id="qs"><option>全库</option><option>已选目标</option></select>${b('全部字段 · 高级筛选','search','ListFilter','bare accent')}</div>
 <div class="between"><div class="flex">${b('全部目标','all','',onlyPin?'bare':'soft')}${b('已置顶','pin','Pin',onlyPin?'soft':'bare')}${b('最近查看','recent','Clock','bare')}</div><div class="flex">${b('主题发现','discover','Compass','bare')}<select id="sort"><option value="modified">最近更新</option><option value="name">按名称</option></select></div></div>
 <div id="table" class="s-table"></div><div class="between under" id="under"></div>`
 const grid=q('#table',root)
 function status(){
  const ids=selected().map(t=>t.id),ns=A.doc.nodes.filter(n=>n.topics.some(id=>ids.includes(id)))
  q('#under',root).innerHTML=`<div class="flex"><b class="accent">已选 ${ids.length} 个目标</b>　<small>${ns.filter(n=>n.topics.filter(i=>ids.includes(i)).length>1).length} 个共用节点，合并后 ${ns.length} 个独立节点</small></div><div class="flex">${b('清空选择','clear','','bare')}${b('合并查看网络图','merge','Network','primary')}</div>`
  root.querySelectorAll('tr[data-id]').forEach(tr=>{tr.classList.toggle('pick',selection.has(tr.dataset.id));tr.querySelector('input').checked=selection.has(tr.dataset.id)})
 }
 function table(){
 let rows=available()
 if(!A.doc.topics.length){
 grid.classList.remove('s-table')
 grid.innerHTML=`<div class="panel intro"><h1>从一个检测目标展开方法演进图</h1><p class="muted">每个团队一条路线，按版本记录改进，跨团队补救连接到原始问题。先从自己的目标开始，或载入虚构的注释对照案例。</p><div class="ghostmap"><svg viewBox="0 0 800 240" preserveAspectRatio="none"><path d="M166 120C250 120 218 65 294 65M166 120C250 120 218 175 294 175M415 65H594 M415 175H594" fill="none" stroke="var(--p)" stroke-width="2"/><path d="M430 175 Q510 175 535 123 T626 68" fill="none" stroke="#ca8c42" stroke-dasharray="5 4"/></svg>${[['注释记录核对','研究目标',4,50],['甲组 · A1','识别候选记录',37,27],['甲组 · A2','增加合并选项',70,27],['丙组 · 应用观察','提示同名冲突',37,73],['局部补救','未合入上游',70,73]].map(([t,sub,x,y],i)=>`<div class="leaf ${i?'':'root'}" style="--x:${x}%;--y:${y}%"><b>${t}</b><small>${sub}</small></div>`).join('')}</div><div class="flex">${b('建立第一个目标','add','Plus','primary')}${b('载入 18 节点示例','demo','Network')}${b('从对话导入','import','MessagesSquare')}</div></div>`
 q('#under',root).hidden=true;return
 }
 const tr=rows.map((t,j)=>{
 let ns=A.doc.nodes.filter(n=>n.topics.includes(t.id)),repos=new Set(ns.flatMap(n=>(n.repos||[]).map(r=>r.url))),teams=new Set(ns.map(n=>n.team).filter(Boolean)),unread=A.badge?.topics?.[t.id]||0
 return `<tr data-id="${t.id}"><td><input type="checkbox" data-pick="${t.id}" aria-label="选择 ${esc(t.name)}"></td><td title="${esc(t.name)}"><span class="tag">${icon(['Dna','CopyCheck','Layers','ScanLine','Orbit'][j%5],15)}</span><b>${esc(t.name)}</b>${t.pinned?' '+icon('Pin',13):''}</td><td class="muted" title="${esc(t.desc)}">${esc(t.desc)}</td><td>${teams.size}</td><td>${ns.length}</td><td>${repos.size}</td><td>${unread?`<span class="badge">${unread} 条动态</span>`:ns.some(n=>n.issues?.length)?'<span class="warn">有问题记录</span>':'<small>暂无新动态</small>'}</td><td class="muted">${esc([t.modified,...ns.map(n=>n.modified)].filter(Boolean).sort().at(-1)?.slice(0,10))}</td><td>${b('','edit:'+t.id,'Pencil','bare')}${b('','open:'+t.id,'ChevronRight','bare')}</td></tr>`
 }).join('')
 grid.innerHTML=`<table><thead><tr><th><input type="checkbox" aria-label="全选" id="selectall"></th><th>研究目标</th><th>研究范围</th><th>团队</th><th>节点</th><th>仓库</th><th>最近动向</th><th>最近更新</th><th></th></tr></thead><tbody>${tr}</tbody></table>${tr?'':'<p class="empty">没有符合条件的研究目标</p>'}`
 status()
 }
 q('#quick',root).oninput=e=>{filter=e.target.value;table()};q('#quick',root).onkeydown=e=>{if(e.key==='Enter')q('[data-do="search"]',root).click()}
 q('#sort',root).value=sort;q('#sort',root).onchange=e=>{sort=e.target.value;table()}
 grid.onchange=e=>{const k=e.target.dataset.pick;for(const t of available())if(!k||k===t.id)e.target.checked?selection.add(t.id):selection.delete(t.id);status()}
 grid.onclick=e=>{if(e.target.closest('button,input'))return;const id=e.target.closest('tr')?.dataset.id;if(id)open([id])}
 function open(ids){if(!ids.length)return toast('请先选择目标');A.topics=ids;A.graphFocus='';api('viewPut',{key:'recent',value:ids}).catch(()=>{});go('graph')}
 A.bind(root,async act=>{
 const [cmd,id]=act.split(':')
 if(cmd==='all'||cmd==='pin'){onlyPin=cmd==='pin';go('home')}
 if(cmd==='open')open([id])
 if(cmd==='recent'){let ids=(await api('viewGet',{key:'recent'})||[]).filter(k=>A.topic(k));if(!ids.length)return toast('暂无浏览记录');open(ids)}
 if(cmd==='add'||cmd==='edit'){let t=await A.editTopic(id);if(t&&!id)open([t.id]);else go('home')}
 if(cmd==='demo'){
 if(A.topic('demo-main'))return open(['demo-main','demo-dedup'])
 if(!await confirm('载入虚构数据示例，含两个目标、18 个节点和一份横向比较？可以整批撤销。'))return
 const demo=await api('demo')
 A.doc.views??={};A.doc.views.demo=demo.views.demo
 for(let k of ['topics','nodes','edges','comparisons'])A.doc[k].push(...demo[k])
 await save('载入虚构示例',{type:'示例',source:'示例'});selection=new Set(demo.topics.map(t=>t.id));open([...selection])
 }
 if(cmd==='merge')open(selected().map(t=>t.id))
 if(cmd==='clear'){selection.clear();table()}
 if(cmd==='search'){let scope=q('#qs',root).selectedIndex;if(scope&&!selected().length)throw Error('请先勾选目标');go('search',{query:filter,topics:scope?selected().map(t=>t.id):[]})}
 if(cmd==='reports')return A.reports()
 if(cmd==='files')go('settings','backup')
 if(cmd==='import')go('assistant')
 if(cmd==='discover')go('watch','discover')
 })
 table()
}
let last=0,busy=false
async function poll(){
 if(busy)return;busy=true
 try{const res=await api('poll',{last})
 if(A.rev!==res.rev)q('#changed').hidden=false
 if(res.news.length){const info=res.news.at(-1);last=info.id;toast(info.msg)}
 const back=await api('readerCheck')
 if(back&&A.node(back.node)){A.topics=A.node(back.node).topics.slice();A.graphFocus=back.node;go('graph')}
 if(res.req){const {node,ref}=res.req;const index=A.node(node)?.refs?.findIndex(r=>r.id===ref);if(index>=0&&await confirm('手机请求在电脑定位关联文献，是否打开？'))await api('jump',{node,index})}
 let prior=A.unread,prior2=A.pending
 A.badge=await api('watch.badge');A.unread=A.badge?.unread;A.pending=await api('assistant.count')
 if(prior!==A.unread||prior2!==A.pending)nav()
 if(prior!=null&&A.unread>prior&&A.badge.notify&&!A.badge.quiet&&window.Notification?.permission==='granted')new Notification('算法能手',{body:'关联仓库有更新，请打开仓库动态查看。'})
 }catch{}finally{busy=false}
}
document.addEventListener('keydown',e=>{if(e.ctrlKey&&e.key==='k'&&!q('dialog[open]')){e.preventDefault();go('search')}})
window.onunhandledrejection=e=>toast(e.reason?.message||String(e.reason))
window.addEventListener('pagehide',()=>fetch('/api',{method:'POST',headers:{'X-Ace':key},body:'{"op":"closing"}',keepalive:true}).catch(()=>{}))
document.addEventListener('DOMContentLoaded',async()=>{
 try{
 q('#changed').innerHTML='记录已变化或上次未保存。请先保留未提交的输入。　<button>重载本机版本</button>';q('#changed button').onclick=async()=>{await reload();go(A.page,A.arg)}
 await Promise.all([reload(),appearance()]);go('home');poll();setInterval(poll,8000);matchMedia('(prefers-color-scheme: dark)').addEventListener('change',()=>appearance())
 if(A.prefs.upgrade.auto)api('release').then(async r=>{if(r.newer){if(A.prefs.upgrade.install){await api('installUpdate',{tag:r.tag});window.close()}else toast('有可用更新 '+r.tag+'，请打开设置')}}).catch(e=>toast(e.message))
 }catch(e){A.main.textContent=e.message}
})
})();
