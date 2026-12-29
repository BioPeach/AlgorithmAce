'use strict';
(function(){
const {q,esc:e,icon:I,api,toast,b,dialog,go,confirm,uid}=A
const check=(v)=>v?' checked':''
const input=(k,t,v='',type='text',place='')=>`<label class="lab">${e(t)}<input autocomplete="off" type="${type}" name="${k}" value="${e(v)}" placeholder="${e(place)}"></label>`
const opt=(k,t,data,v)=>`<label class="lab">${e(t)}<select name="${k}">${data.map(([a,x])=>`<option value="${e(a)}"${a===v?' selected':''}>${e(x)}</option>`).join('')}</select></label>`
const checkbox=(k,t,v)=>`<label><input name="${k}" type="checkbox"${check(v)}> ${e(t)}</label>`
const main=()=>A.main
const table=(heads,body)=>`<div class="s-table"><table><thead><tr>${heads.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${body}</tbody></table></div>`
const scopes=(current=[])=>`<div class="flex wrap">${A.doc.topics.map(t=>`<label class="inpill"><input data-scope type="checkbox" value="${t.id}"${check(current.includes(t.id))}>${e(t.name)}</label>`).join('')}</div>`
const ids=root=>[...root.querySelectorAll('[data-scope]:checked')].map(i=>i.value)
const from=(r,n)=>q(`[name="${n}"]`,r)
const field=(r,n)=>from(r,n).value.trim()
const on=(r,n)=>from(r,n).checked
const make=(cls,html)=>{const el=document.createElement('div');el.className=cls;el.innerHTML=html;main().replaceChildren(el);return el}
const dateStr=s=>s?new Date(s).toLocaleString('zh-CN',{hour12:false}):''
function jump(id){const n=A.node(id);if(!n)return toast('节点已移除');A.topics=n.topics;A.graphFocus=id;go('graph')}
const cat={...A.labels,comments:'评论',notes:'笔记',refs:'文献',repos:'仓库',files:'资料',issues:'缺陷与补救',updates:'变更',custom:'自定义',created:'创建',modified:'修改',topics:'研究目标',edges:'关系',comparisons:'比较表及总结',history:'入库来源',id:'编号'}
function flatten(v,k,r){
 if(v&&typeof v==='object')for(let [x,item] of Object.entries(v))flatten(item,k+'/'+(Array.isArray(v)?(+x+1):(cat[x]||x)),r)
 else if(v!=null&&v!=='')r.push({name:k,text:String(v)})
}
A.search=(optIn={})=>{
 const selected=new Set(),available=new Set([...Object.keys(cat),...A.doc.nodes.flatMap(n=>Object.keys(n))])
 const el=make('page stack',`<div class="between"><h1>全部字段搜索</h1><div class="flex">${b('常用搜索','saved','Bookmark')}${b('保存当前条件','save','Save')}</div></div>
 <div class="flex lookup">${I('Search')}<input name="query" class="grow" placeholder="输入内容，多个词用空格分隔" value="${e(optIn.query)}">${b('搜索','find','Search','primary')}</div>
 <div class="acecols" style="grid-template-columns:245px minmax(0,1fr)"><div class="panel stack"><div class="between"><b>范围</b>${b('清除','clear','','bare')}</div><small>不勾选即搜索全库</small><div class="popsel">${scopes(optIn.topics)}</div>
 ${opt('mode','匹配方式',[['any','包含任一词'],['all','包含全部词'],['eq','精确相等'],['blank','字段留空'],['range','数字或日期范围']],optIn.mode)}
 <div class="flex">${input('lo','从',optIn.lo)}${input('hi','到',optIn.hi)}</div>
 <div class="between"><b>字段</b>${b('全选 / 清空','keys','','bare')}</div><div class="popsel" style="max-height:280px">${[...available].map(k=>`<div style="padding:2px 0"><label><input type="checkbox" data-field value="${e(k)}"${check(!optIn.keys||optIn.keys.includes(k))}>${e(cat[k]||k)}</label></div>`).join('')}</div>
 ${checkbox('allfields','所选字段全部满足',optIn.allfields)}
 ${input('team','限定团队',optIn.team)}${input('part','限定版本或分支',optIn.part)}${b('应用筛选','find','','primary')}</div><div class="stack"><div class="between"><h3 id="sum"></h3>${b('比较所选','compare','Columns3','soft')}</div><div id="results"></div><small>只搜索已录入字段、关联信息和已主动索引的 PPT 文字。全文阅读请从文献大王跳转。</small></div></div>`)
 const args=()=>({query:field(el,'query'),mode:field(el,'mode'),lo:field(el,'lo'),hi:field(el,'hi'),team:field(el,'team'),part:field(el,'part'),allfields:on(el,'allfields'),topics:ids(el),keys:[...el.querySelectorAll('[data-field]:checked')].map(i=>i.value)})
 let histories=[]
 const run=()=>{
 const v=args(),term=v.query.toLowerCase(),words=term.split(/\s+/),hits=[]
 function test(val){
 const x=val.toLowerCase()
 if(v.mode==='eq')return x===term
 if(v.mode==='range'){let n=Number(x),number=Number.isFinite(n)&&!isNaN(v.lo)&&!isNaN(v.hi);return (!v.lo||(number?n>=+v.lo:x>=v.lo))&&(!v.hi||(number?n<=+v.hi:x<=v.hi))}
 return v.mode==='all'?words.every(w=>x.includes(w)):words.some(w=>x.includes(w))
 }
 for(const n of A.doc.nodes){
 if(v.topics.length&&!v.topics.some(t=>n.topics.includes(t)))continue
 if(v.team&&!(n.team||'').includes(v.team)||v.part&&![(n.version||''),...(n.repos||[]).map(t=>t.branch||'')].some(t=>t.includes(v.part)))continue
 let got=[],cnt=0
 for(const k of v.keys){
 let vals=[],t=n[k]
 if(k==='topics')t=n.topics.filter(id=>!v.topics.length||v.topics.includes(id)).map(id=>A.topic(id))
 if(k==='edges')t=A.doc.edges.filter(r=>[r.from,r.to].includes(n.id)&&(!v.topics.length||[r.from,r.to].every(id=>A.node(id)?.topics.some(x=>v.topics.includes(x)))))
 if(k==='comparisons')t=A.doc.comparisons.filter(r=>r.nodes?.includes(n.id)&&(!v.topics.length||r.topics?.every(id=>v.topics.includes(id))))
 if(k==='history')t=histories.filter(h=>h.meta.affected?.includes(n.id)&&(!v.topics.length||h.meta.targetIds?.every(id=>v.topics.includes(id))))
 if(v.topics.length&&Array.isArray(t))t=t.filter(r=>!r?.topic||v.topics.includes(r.topic))
 flatten(t,cat[k]||k,vals)
 let m=v.mode==='blank'?vals.length?[]:[{name:cat[k]||k,text:'留空'}]:vals.filter(r=>test(r.text))
 if(m.length){cnt++;got.push(...m)}
 }
 if(cnt&&(!v.allfields||cnt===v.keys.length))hits.push({n,got})
 }
 selected.clear();q('#sum',el).textContent='命中 '+hits.length+' 个独立节点'
 q('#results',el).innerHTML=table(['选择','团队','节点','匹配字段','命中内容','定位'],hits.map(({n,got},i)=>`<tr><td><input type="checkbox" data-choose="${n.id}"></td><td>${e(n.team)}</td><td><b>${e(n.name)}</b></td><td>${e(got[0].name)}</td><td><span title="${e(got[0].text)}">${e(got[0].text.slice(0,140))}</span></td><td>${b('全部 '+got.length,'all:'+i,'List','bare')}${b('图中定位','locate:'+n.id,'LocateFixed','bare accent')}</td></tr>`).join(''))
 el.matchesList=hits
 }
 el.onchange=ev=>{let k=ev.target.dataset.choose;if(k)ev.target.checked?selected.add(k):selected.delete(k)}
 from(el,'query').onkeydown=ev=>{if(ev.key==='Enter')run()}
 A.bind(el,async cmd=>{
 let [k,id]=cmd.split(':')
 if(k==='locate')jump(id)
 if(k==='find')run()
 if(k==='compare'){if(!selected.size)return toast('请先勾选节点');go('compare',[...selected])}
 if(k==='all'){let {n,got}=el.matchesList[+id];dialog(n.name+' · 命中字段',got.map(t=>`<div class="sblock"><b>${e(t.name)}</b><p class="txt">${e(t.text)}</p></div>`).join(''),[['回到演进图',()=>jump(n.id)]])}
 if(k==='clear')el.querySelectorAll('[data-scope]').forEach(input=>input.checked=false)
 if(k==='keys'){let x=el.querySelectorAll('[data-field]');let all=[...x].every(i=>i.checked);x.forEach(i=>i.checked=!all)}
 if(k==='save'||k==='saved'){
 let a=await api('viewGet',{key:'searches'})||[]
 if(k==='save'){let name=await A.ask('常用搜索名称',args().query);if(!name)return;a.push({name,data:args()});await api('viewPut',{key:'searches',value:a});toast('已保存')}
 else{let d=dialog('常用搜索',a.map((v,i)=>`<div class="between">${b(v.name,''+i)}${b('删除','del'+i,'Trash','bare')}</div>`).join('')||'暂无常用搜索')
 A.bind(d,async action=>{if(action.startsWith('del')){a.splice(+action.slice(3),1);await api('viewPut',{key:'searches',value:a})}else go('search',a[+action].data);d.close()})}
 }
 })
 run();api('history').then(h=>{histories=h;if(el.isConnected&&args().query&&!selected.size)run()})
}
A.stats=()=>A.history({stats:true})
A.history=async(arg={})=>{
 const stats=!!arg.stats
 const r=make('page stack',`<div class="between"><h1>${stats?'入库统计':'历史与撤销'}</h1><div class="flex">${b('PDF 导出记录','reports','FileText','soft')}${b('导出明细','export','Download')}${b('备份与恢复','recover','Archive')}</div></div>
 <div class="flex wrap"><input name="filter" placeholder="搜索来源、批次或会话"><select name="topic"><option value="">全部研究目标</option>${A.doc.topics.map(t=>`<option value="${t.id}">${e(t.name)}</option>`).join('')}</select><select name="source"></select><input type="date" name="start">至<input type="date" name="end">${b('近 30 天','month')}${b('全部时间','all')}</div>
 <div id="kpis" class="kpis"></div><div class="small" id="range"></div><div id="trend"></div><div id="records"></div>`)
 const hist=await api('history')
 from(r,'source').innerHTML='<option value="">全部来源</option>'+[...new Set(hist.map(t=>t.meta.source).filter(Boolean))].map(v=>`<option>${e(v)}</option>`).join('')
 let filtered
 function render(){
 const t=field(r,'topic'),s=field(r,'source'),start=field(r,'start'),end=field(r,'end'),term=field(r,'filter').toLowerCase()
 filtered=hist.filter(h=>h.rev&&(!arg.node||h.meta.affected?.includes(arg.node))&&(!t||h.meta.targetIds?.includes(t))&&(!s||s===h.meta.source)&&(!start||h.at.slice(0,10)>=start)&&(!end||h.at.slice(0,10)<=end)&&(!term||JSON.stringify(h).toLowerCase().includes(term)))
 const sum={},days={}
 function metrics(m){const d=m.changes||{},k=d.nodes||[0,0,0];return {'新增':k[0],'补充':k[1],'移除':k[2],'关联':d.linked||0,'比较':(d.comparisons?.[0]||0)+(d.comparisons?.[1]||0),'笔记':d.notes||0,'评论':d.comments||0,'资料':d.files||0,'跳过':m.skipped||0,'待核':m.pending||0}}
 const lines=filtered.map(h=>{
 let m=metrics(h.meta);for(const [k,v] of Object.entries(m))sum[k]=(sum[k]||0)+Number(v)
 days[h.at.slice(0,10)]=(days[h.at.slice(0,10)]||0)+m['新增']-m['移除']
 return `<tr><td>#${h.rev}</td><td>${e(dateStr(h.at))}</td><td>${e(h.meta.source)}</td><td>${e(h.reason)}</td>${Object.values(m).map(v=>`<td>${e(v)}</td>`).join('')}<td>${b('详情','detail:'+h.rev,'List','bare')}${b('撤销','undo:'+h.rev,'Undo2','bare')}</td></tr>`
 }).join('')
 q('#kpis',r).innerHTML=stats?Object.entries({'净增节点':(sum.新增||0)-(sum.移除||0),...sum,撤销:filtered.filter(h=>h.meta.undo).length}).map(([k,v])=>`<div class="panel"><small>${k}</small><div><b class="accent">${v}</b></div></div>`).join(''):''
 q('#range',r).textContent=`${filtered.length} 个批次 · 按命中批次统计操作次数，同一批中跨目标共用的节点只计算一次。移除含撤销导致的移除。`
 q('#trend',r).innerHTML=stats?'<div class="flex wrap">每日净增 '+Object.entries(days).slice(0,15).map(([k,v])=>`<span class="badge">${k.slice(5)}　${v>0?'+':''}${v}</span>`).join('')+'</div>':''
 q('#records',r).innerHTML=table(['批次','时间','来源','变更',...Object.keys(metrics({})),'操作'],lines)
 }
 r.onchange=render;from(r,'filter').oninput=render
 A.bind(r,async cmd=>{
 let [k,id]=cmd.split(':')
 if(k==='reports')return A.reports()
 if(k==='recover')go('settings','backup')
 if(k==='export')A.download('批次明细.json',JSON.stringify(filtered,null,2))
 if(k==='month'||k==='all'){from(r,'start').value=k==='month'?new Date(Date.now()-29*86400000).toISOString().slice(0,10):'';from(r,'end').value='';render()}
 if(k==='undo'&&await confirm('撤销批次 #'+id+'？后续同字段修改冲突时将停止，可在历史里再次撤销。')){await api('undo',{target:id,rev:A.rev});await A.reload();A.render()}
 if(k==='detail'){
 const h=hist.find(x=>x.rev===+id),data=(await api('load',{rev:+id})).doc,before=(await api('load',{rev:+id-1})).doc
 const diff={}
 for(let table of ['topics','nodes','edges','comparisons'])for(const itemid of new Set([...data[table],...before[table]].map(u=>u.id))){
 let old=before[table].find(z=>z.id===itemid),n=data[table].find(z=>z.id===itemid);if(JSON.stringify(old)!==JSON.stringify(n))diff[(n||old).name+' · '+itemid]={修改前:old,修改后:n}
 }
 dialog('批次 #'+id+' · '+h.reason,`<pre>${e(JSON.stringify({回执:h.meta,变动:diff},null,2))}</pre>`,[['导出此版',()=>A.download('历史版本.json',JSON.stringify(data))],['恢复到此版',async()=>{if(!await confirm('将整库研究记录恢复到当时版本？自动备份当前记录。'))return false;await api('backup');A.doc=data;await A.save('恢复版本 #'+id,{type:'恢复'});A.render()}]],860)
 }
 })
 render()
}


A.config=async (section='appearance')=>{
 await A.appearance()
 const cfg=A.settings,P=A.prefs
 const menus=[['appearance','外观与布局','Palette'],['ai','模型 API','Sparkles'],['assistant','AI 助手接入','MessagesSquare'],['plugins','插件中心','Puzzle'],['literature','文献大王','BookOpen'],['monitor','仓库监测','Activity'],['phone','手机配对','Smartphone'],['sync','多电脑同步','Cloud'],['paths','资料位置','Folder'],['backup','备份、导入与导出','Archive'],['update','软件更新','Download'],['privacy','隐私与关于','ShieldCheck']]
 const r=make('page acecols',`<div class="panel menulist stack"><h2>设置</h2>${menus.map(([k,t,i])=>b(t,'nav:'+k,i,k===section?'soft':'bare')).join('')}</div><div class="stack pbox" style="max-width:960px"><div class="between"><h2>${menus.find(x=>x[0]===section)?.[1]||'设置'}</h2>${b('返回索引','nav:home','ArrowLeft','bare')}</div><div id="content" class="panel stack"></div><div class="txt small" id="feedback" role="status"></div></div>`)
 const c=q('#content',r),feedback=t=>q('#feedback',r).textContent=t
 const btn=(n,t)=>b(t,n,'Save','primary')
 let html='',phone,plan,backups,lit
 if(section==='appearance'){
 const teams=[...new Set(A.doc.nodes.map(n=>n.team).filter(Boolean))]
 html=`<div class="fields">${opt('theme','外观',[['auto','跟随系统'],['light','浅色'],['dark','深色']],cfg.theme)}
 ${opt('density','列表和表格间距',[['compact','紧凑'],['standard','标准']],cfg.density)}
 ${input('color','自定义主题色',cfg.color,'color')}${opt('font','界面字号',['13','14','15','16','18'].map(n=>[n,n+' px']),String(cfg.font||14))}</div><div class="flex wrap">${['#6642c2','#2662cd','#0a7a78','#527a48','#a94d20','#b24a82','#515a71'].map(v=>`<button data-do="color:${v}" style="min-width:26px;height:26px;background:${v}" aria-label="主题色 ${v}"></button>`).join('')}</div>
 <h3>团队配色</h3><div class="flex wrap">${teams.map((t,i)=>`<label class="inpill"><input type="color" style="width:40px" value="${e(cfg.teamColors?.[t]||['#6642c2','#097968','#9c6112','#315ec0','#596591'][i%5])}" data-team="${e(t)}">${e(t)}</label>`).join('')||'<small>添加团队后可在此指定配色。</small>'}</div>
 <div class="between"><div>${b('恢复默认','reset')}</div>${btn('appearance','应用设置')}</div>`
 }
 if(section==='ai')html=`<p>可选用自己的兼容 Chat Completions 接口。只有主动请求解读、整理、填写或测试时才调用，服务商可能计费。不要提交含密钥或受限数据的内容。</p>${input('url','服务地址（含版本前缀）',P.ai.url,'url','https://example.org/v1')}${input('model','模型名',P.ai.model)}${input('key','API 密钥','','password',P.hasAI?'已保存，地址不变时留空保留':'仅存于当前 Windows 账户')}
 ${checkbox('clear','清除已存密钥',false)}<div class="flex">${btn('ai','保存')}${b('测试已保存的接口','aiTest','Zap')}</div><small>允许 HTTPS 或仅限本机的 HTTP。修改服务地址将移除旧密钥。测试仅发送固定短句。</small>`
 if(section==='literature'){
 lit=await api('readerState')
 html=`<div class="between"><b>只读题录与阅读器定位</b><span class="badge">${lit.active?'已启用':'未配对'}</span></div>
 <p>在文献大王的插件中心导入本程序 Docs 目录下的 LiteratureKing.json，按项目授权。题录检索与阅读器双向跳转独立，可只启用一项。每台设备需核对自己的条目号、题名或 DOI。</p>
 <div class="flex"><button data-do="manifest">导出插件清单</button></div>${input('root','文献大王安装目录',lit.root)}
 ${input('key','题录插件授权值','','password',lit.key?'已保存，留空不变':'可选')}
 ${checkbox('clear','清除本机授权值',false)}<div class="flex">${btn('reader','保存题录配置')}${b('选择目录','chooseDir','Folder')}</div><hr>
 <p>可选配对兼容的 2.5.x 阅读器。切换目录会清除旧授权。先关闭文献大王，确认后备份其界面文件并安装独立的本机跳转脚本，不写入文献数据库。两端重启后生效。配对时阅读器能显示关联节点标题和用途。取消配对可移除本程序的脚本。</p><div class="flex">${b(lit.active?'解除配对':'启用双向跳转','pair','Link2','soft')}${b('打开文献大王','king','BookOpen')}</div>`
 }
 if(section==='phone'){
 phone=await api('mobile.status')
 html=`<p>仅限可信局域网。指定设备地址后临时开启 HTTPS，选择允许查看的目标。此页二维码相当于本次授权，勿截图分享。停止配对或退出程序即关闭服务。</p>`+
 (phone.url?`<div class="flex wrap"><div id="qr" style="background:white"></div><div class="grow txt"><b>${phone.write?'允许追加评论与笔记':'仅查看'}</b><p>请在手机浏览器中核对本机地址和自签证书指纹。无法核验请勿继续。</p><code>${e(phone.fingerprint)}</code><p>连接后可在手机按目标查阅、查看变更、请求电脑打开文献。离线编辑需保留页面并在本次配对期间恢复网络。</p></div></div><div class="flex">${b('复制本次配对链接','copyurl','Copy')}${b('停止配对','stop','Power','danger')}</div>`:
 `${opt('ip','本机局域网地址',phone.ips.map(ip=>[ip,ip]))}${!phone.ips.length?'<span class="warn">未检测到局域网地址，请检查网络。</span>':''}<h3>共享范围</h3>${scopes(A.topics)}${checkbox('write','允许手机追加评论和笔记',false)}<div>${b('生成一次配对二维码','mobile','QrCode','primary')}</div>`)+`<small>手机只收到所选主题的展示字段和资料标签。离线待传文字在手机浏览器本地保存，退出前请完成同步。</small>`
 }
 if(section==='sync')html=`<p>使用私有 HTTPS WebDAV 专用目录，每台电脑单独安装。切换地址或账号时需重填密码和口令。研究记录以独立口令加密同步，包含资料路径和手动提取的文字，不含原件、账户、密钥或本机布局草稿。请妥善保管同步口令。</p>
 ${input('url','已存在的 WebDAV 目录',P.dav.url)}${input('user','用户名',P.dav.user)}<div class="fields">${input('pass','应用密码','','password',P.hasDav?'留空保留':'')}${input('pw','独立同步口令（至少 12 位）','','password',P.hasDav?'留空保留':'')}</div>
 ${checkbox('auto','每两分钟检查并合并变更，冲突时暂停',P.dav.auto)}${checkbox('clear','清除已存密码',false)}
 <div class="flex wrap">${btn('dav','保存连接')}${b('检查差异','diff','Scan')}${b('双向合并','merge','RefreshCw')}${b('从远端拉取','pull','Download')}${b('上传本机版本','push','Upload')}</div>
 <p class="small">上次同步 ${e(dateStr(P.syncAt)||'尚未同步')}。手动覆盖前必须检查差异，自动合并要求强 ETag。远端与本机都非空且无共同历史时，请先导出双方副本。</p>`
 if(section==='paths')html=`<p>每行一个路径映射，格式为「原根目录 | 本机根目录」。不改原条目，也不移动或删除文件。</p><textarea name="mapping" rows="7">${e(Object.entries(P.maps).map(([k,v])=>k+' | '+v).join('\n'))}</textarea><div>${btn('paths','保存目录映射')} ${b('检查失效路径','checkPaths','FolderSearch')}</div>`
 if(section==='backup'){
 backups=await api('backups')
 html=`<h3>备份与恢复</h3><p>启动时按日保留数据库快照。恢复只还原研究记录，并在历史中创建新版本。不要分享活动安装目录或备份。文件快照、手机与助手配置不包含在 JSON 中。</p><div class="flex wrap">${b('立即备份','backup','Archive','primary')}${opt('snapshot','本机备份',backups.map(s=>[s,s]))}${b('恢复所选','restore','History')}</div>
 <hr><h3>交换研究记录</h3><p>完整 JSON 是私人迁移备份，含本地资料路径和已提取的幻灯片文字。对外分享推荐在演进图选择节点后导出 PDF 并复核。</p><div class="flex wrap">${b('私人备份 · 完整 JSON','json','Download')}${b('Markdown','md','FileText')}${b('节点表 CSV','csv','Table')}${b('AI 结构化导入','assistant','Import')}</div>
 <input type="file" accept=".json" id="jsonIn"><div>${b('预览并还原 JSON','loadjson','Upload')}</div>`
 }
 if(section==='update')html=`<p>算法能手 v1.0.0 · Windows x64。仅检查 BioPeach/AlgorithmAce 正式发行版。检查会连接 GitHub，发送通用请求和版本信息，不发送研究记录。</p>${checkbox('auto','启动时检查最新正式版本',P.upgrade.auto)}${checkbox('install','发现新版自动校验、备份、退出安装并重启',P.upgrade.install)}<p class="small">程序更新与仓库动态相互独立。请先关闭正在使用的外部工具。安装包来源依赖 GitHub 正式发布账号，采用平台文件摘要校验。</p>
 <div class="flex">${btn('upgrade','保存设置')}${b('立即检查','release','RefreshCw')}</div>`
 if(section==='privacy')html=`<h2>算法能手 v1.0.0</h2><p>本地方法学演进库 · AGPL-3.0-only。部分组件来自科研八爪鱼，其他组件和许可见 NOTICE.txt 与 Docs。所有示例均虚构。</p><p>默认本机使用，无遥测。联网功能按需开启。第三方客户端收到的内容可能交给其模型服务商。请按目标授权，定期检查插件、待审批次和共享范围。</p><p>本地数据与备份为私人资料。密钥使用当前 Windows 用户保护，不会写入导出记录。WebDAV、助手、手机和阅读器配对分别控制，可随时停止。公开分享只用空白发行包或源码。</p>`
 c.innerHTML=html
 if(phone?.url){const qr=qrcode(0,'M');qr.addData(phone.url);qr.make();q('#qr',c).innerHTML=qr.createSvgTag(5,14)}
 A.bind(r,async cmd=>{
 const [k,id]=cmd.split(':'),v=name=>field(c,name),yn=name=>on(c,name)
 async function configure(section,value,extra={}){await api('configure',{section,value,...extra});await A.appearance();toast('已保存');go('settings',section==='dav'?'sync':section==='upgrade'?'update':section==='maps'?'paths':section)}
 if(k==='nav'){
 if(id==='home'||id==='assistant')go(id)
 else if(id==='plugins')go('assistant','plugins')
 else if(id==='monitor')go('watch','settings')
 else go('settings',id)
 }
 if(k==='color')from(c,'color').value=id
 if(k==='appearance')await configure(k,{theme:v('theme'),color:v('color'),font:+v('font'),density:v('density'),teamColors:Object.fromEntries([...c.querySelectorAll('[data-team]')].map(n=>[n.dataset.team,n.value]))})
 if(k==='reset')await configure('appearance',{})
 if(k==='ai')await configure('ai',{url:v('url'),model:v('model'),clear:yn('clear')},{ai:v('key')})
 if(k==='aiTest'){feedback('测试中…');feedback(await A.ai('仅返回 OK','连接测试'))}
 if(k==='chooseDir'){let p=await api('choose',{folder:true});if(p)from(c,'root').value=p}
 if(k==='reader')await configure('literature',{root:v('root'),clear:yn('clear')},{literature:v('key')})
 if(k==='manifest')A.download('LiteratureKing.json',JSON.stringify({api:1,id:'algorithm.ace',name:'算法能手（关联现有条目）',permissions:['library.search','paper.metadata']},null,2)+'\n','application/json')
 if(k==='king')await api('king')
 if(k==='pair'&&await confirm('请确认已关闭文献大王。'+(lit.active?'移除本机联动脚本？':'允许备份阅读界面并安装跳转脚本？'))){await api('pair',{root:v('root'),on:!lit.active});go('settings',section)}
 if(k==='mobile'){await api('mobile.start',{ip:v('ip'),topics:ids(r),write:yn('write')});go('settings','phone')}
 if(k==='copyurl')await A.copy(phone.url)
 if(k==='stop'){await api('mobile.stop');go('settings','phone')}
 if(k==='dav'){if(v('pw')&&v('pw').length<12)throw Error('同步口令过短');await configure('dav',{url:v('url'),user:v('user'),auto:yn('auto'),clear:yn('clear')},{davpass:v('pass'),davkey:v('pw')})}
 if(['diff','merge','pull','push'].includes(k)){
 if(['pull','push'].includes(k)&&(!plan||!await confirm('将以'+(k==='pull'?'远端':'本机')+'记录为准覆盖另一端。已核对差异并继续？')))return feedback('请先检查差异')
 feedback('正在连接已保存的服务…')
 try{let t=await api('sync',{mode:k,expected:plan})
 if(k==='diff'){plan=t;feedback(t.same?'本机与远端一致':t.remote?`从本机到远端 · 新增 ${t.remote.nodes[0]}，变化 ${t.remote.nodes[1]}，移除 ${t.remote.nodes[2]} 个节点。共享基线 ${t.base?'存在':'缺失'}`:'远端当前尚无同步记录')}
 else{await A.reload();plan=null;feedback('同步完成 '+dateStr(t.at))}}catch(err){feedback(err.message)}
 }
 if(k==='paths'){let m={};for(let l of v('mapping').split('\n').filter(Boolean)){let [src,dst]=l.split('|').map(t=>t.trim());if(!src||!dst)throw Error('每行使用 | 分隔两个目录');m[src]=dst}await configure('maps',m)}
 if(k==='checkPaths'){
 let paths=A.doc.nodes.flatMap(n=>(n.files||[]).map(f=>f.path||'')).map(p=>{let k=Object.keys(P.maps).sort((a,b)=>b.length-a.length).find(t=>p===t||p.toLowerCase().startsWith(t.toLowerCase()+'\\'));return k?P.maps[k]+p.slice(k.length):p})
 let ok=[];for(let i=0;i<paths.length;i+=500)ok.push(...await api('fileStatus',{paths:paths.slice(i,i+500)}));let lost=paths.filter((p,i)=>!ok[i]);feedback(`${paths.length} 份资料中有 ${lost.length} 份需重新定位\n`+lost.join('\n'))
 }
 if(k==='backup'){await api('backup');toast('已保存快照');go('settings','backup')}
 if(k==='restore'&&v('snapshot')&&await confirm('备份当前数据并恢复所选版本？')){await api('restore',{name:v('snapshot'),rev:A.rev});await A.reload();go('home')}
 if(k==='json'&&await confirm('完整备份可能含私人路径和已索引的资料正文，仅用于个人迁移。确认继续？'))A.download('AlgorithmAce.json',JSON.stringify(A.doc,null,2))
 if(k==='md')A.download('方法资料.md',A.exportText(),'text/markdown')
 if(k==='csv'){const ks=Object.keys(A.labels).filter(k=>!['path','paperId','url','branch','source','label'].includes(k));const quote=s=>{let t=A.safeText(s);return '"'+(/^[\s]*[=+\-@]/.test(t)?"'":"")+t.replaceAll('"','""')+'"'};A.download('节点表.csv','\ufeff'+[ks.map(k=>cat[k]),...A.doc.nodes.map(n=>ks.map(k=>n[k]))].map(row=>row.map(quote).join(',')).join('\r\n'))}
 if(k==='assistant')go('assistant')
 if(k==='loadjson'){const f=q('#jsonIn',r).files[0];if(!f)throw Error('请选择完整导出文件');const d=JSON.parse(await f.text());if(await confirm(`使用 ${d.topics.length} 个目标、${d.nodes.length} 个节点、${d.comparisons.length} 份比较替换研究记录？将自动备份。`)){await api('backup');await api('save',{doc:d,rev:A.rev,reason:'导入完整库'});await A.reload();go('home')}}
 if(k==='upgrade')await configure(k,{auto:yn('auto'),install:yn('auto')&&yn('install')})
 if(k==='release'){feedback('正在检查…');try{const u=await api('release');feedback(u.newer?'发现新版本 '+u.tag:'当前已是最新正式版');if(u.newer&&await confirm('下载并安装 '+u.tag+'？将退出程序。')){await api('installUpdate',{tag:u.tag});window.close()}}catch(err){feedback(err.message)}}
 })
}
} )();
