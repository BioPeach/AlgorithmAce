'use strict';
const $=id=>document.getElementById(id),e=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const token=location.hash.slice(1)||sessionStorage.getItem('token');
if(token)sessionStorage.setItem('token',token);
history.replaceState(null,'','/');
let d,active='',busy=false,closed=false;
// Queue names contain a public session ID, never the pairing token. Read the
// current server scope before accessing storage, even on a reused HTTPS port.
const prefix='ace.pending.';
const key=row=>prefix+row.session+'.'+row.id;
function pending(){
 if(!d)return [];
 return Object.keys(localStorage).filter(k=>k.startsWith(prefix+d.session+'.'));
}
function count(s){
 let n='';try{n=d?' · '+pending().length+' 条待传':''}catch{n=' · 本地暂存不可用'}
 $('info').textContent=s+n
}
async function call(x){
 if(!token||closed)throw Error();
 const r=await fetch('/mobile',{method:'POST',headers:{'X-Ace':token},body:JSON.stringify(x),redirect:'error'});
 if(!r.ok||closed)throw Error();return r.json()
}
async function read(){
 const view=await call({op:'read'});
 if(!/^[0-9a-f]{32}$/.test(view.session)||(d&&d.session!==view.session))throw Error();
 d=view
}
async function sync(quiet=false){
 if(busy||closed)return;busy=true;
 try{
 await read();
 let sent=0,blocked=false;
 if(d.write===true)for(const k of pending()){
  const row=JSON.parse(localStorage.getItem(k));
  if(!row)continue;
  if(row.session!==d.session||key(row)!==k||row.op!=='append'||
     !['notes','comments'].includes(row.field)||!d.topics.some(t=>t.id===row.topic)||
     !d.nodes.some(n=>n.id===row.node&&n.topics.includes(row.topic))){blocked=true;continue}
  if(await call(row)!==true)throw Error();
  localStorage.removeItem(k);sent++
 }
 if(sent)await read();
 count(blocked?'存在不属于当前共享范围的待传内容，已保留':(d.write?'已连接 ':'已连接 · 只读 ')+new Date().toLocaleTimeString());
 if(!active||!d.topics.some(t=>t.id===active)){active=d.topics[0]?.id;quiet=false}
 $('topic').innerHTML=d.topics.map(t=>'<option value="'+e(t.id)+'">'+e(t.name)+'</option>').join('');$('topic').value=active;
 if(!quiet||!$('data').childElementCount)draw();
 }catch{count('离线或配对已失效。暂存内容仅在原配对恢复联网后同步。')}finally{busy=false}
}
function draw(){
 if(!d)return;let ns=d.nodes.filter(n=>n.topics.includes(active)).sort((a,b)=>a.team.localeCompare(b.team));let out='';
 if($('view').selectedIndex===2){out=d.updates.map(a=>'<article><b>'+e(a.repo)+'</b> · '+e(a.kind)+'<p>'+e(a.detail)+'</p><small>'+e(a.at)+'</small></article>').join('')}
 else if($('view').selectedIndex===1){
 let teams=[...new Set(ns.map(x=>x.team))],cols=teams.map(t=>ns.filter(n=>n.team===t)),pos=new Map(),w=cols.length*200,h=80+Math.max(1,...cols.map(g=>g.length))*95;
 cols.forEach((g,i)=>g.forEach((n,j)=>pos.set(n.id,[10+i*200,46+j*95])));
 out='<div id="map"><svg width="'+w+'" height="'+h+'"><defs><marker id="a" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0L6 3L0 6Z" fill="#6642bf"/></marker></defs>'+teams.map((t,i)=>'<text x="'+(i*200+12)+'" y="23">'+e(t||'未标团队')+'</text>').join('');
 for(let edge of d.edges){let a=pos.get(edge.from),b=pos.get(edge.to);if(a&&b)out+='<path d="M'+(a[0]+86)+' '+(a[1]+61)+' L'+(b[0]+86)+' '+b[1]+'" marker-end="url(#a)" stroke="#7356c7" fill="none"/>'}
 for(let n of ns){let [x,y]=pos.get(n.id);out+='<g data-id="'+e(n.id)+'" transform="translate('+x+','+y+')"><rect width="176" height="61" rx="8" fill="#efeaff" stroke="#b7a8dd"/><text x="8" y="22" fill="#472990">'+e(n.name.slice(0,11))+'</text><text x="8" y="44" font-size="12">'+e((n.comments[0]?.text||n.change).slice(0,13))+'</text></g>'}
 out+='</svg></div>'
 }else out=ns.map(n=>'<details id="n'+e(n.id)+'"><summary>'+e(n.team)+'　'+e(n.name)+'</summary><small>预印 '+e(n.preprint)+'　Git '+e(n.gitDate)+'　发表 '+e(n.published)+'</small><p>'+e([n.summary,n.input,n.logic,n.output,n.change,n.limitations].filter(Boolean).join(' · '))+'</p>'+n.comments.map(x=>'<p class="msg">'+e(x.text)+'</p>').join('')+n.notes.map(x=>'<p class="note">'+e(x.author)+'　'+e(x.text)+'</p>').join('')+n.refs.map(r=>'<button data-ref="'+e(r.id)+'">电脑打开 · '+e(r.title)+'</button>').join('')+'<p>'+e(n.files.join('、'))+'</p><textarea placeholder="离线时暂存，电脑重新可达时同步"></textarea><button data-field="comments">添加评论</button> <button data-field="notes">添加笔记</button></details>').join('');
 $('data').innerHTML=out||'暂无记录';
 if(!d.write)for(const el of $('data').querySelectorAll('textarea,[data-field]'))el.remove()
}
$('data').onclick=async ev=>{
 let g=ev.target.closest('[data-id]');if(g){$('view').selectedIndex=0;draw();let n=$('n'+g.dataset.id);n.open=true;n.scrollIntoView({block:'center'});return}
 let a=ev.target.closest('button');if(!a)return;let el=a.closest('details'),node=el.id.slice(1),topic=active;
 if(a.dataset.ref){try{await call({op:'open',session:d.session,topic,node,ref:a.dataset.ref});count('已请求电脑打开')}catch{count('请求失败')}return}
 if(!d.write||closed)return;
 let t=el.querySelector('textarea');if(!t.value.trim())return;
 if(t.value.trim().length>10000){count('请将单条文字限制在 10000 字以内');return}
 const row={op:'append',session:d.session,field:a.dataset.field,node,topic,text:t.value.trim(),id:crypto.randomUUID()};
 try{localStorage.setItem(key(row),JSON.stringify(row))}catch{count('无法暂存，请复制保留文字后再试');return}
 t.value='';count('已暂存');await sync()
};
$('refresh').onclick=()=>sync();$('view').onchange=draw;$('topic').onchange=()=>{active=$('topic').value;draw()};
$('clear').onclick=()=>{if(confirm('清除本地址保留的所有配对待传记录和本页配对？')){
 closed=true;
 for(const k of Object.keys(localStorage))if(k==='queue'||k.startsWith(prefix))localStorage.removeItem(k);
 sessionStorage.removeItem('token');location.reload()
}};
sync();setInterval(()=>sync(true),45000);window.addEventListener('online',()=>sync(true));
