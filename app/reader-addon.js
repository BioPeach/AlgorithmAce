
// AlgorithmAce integration 1.0. Local paired navigation only.
(()=>{
 let busy=false,session,seq=0;
 const paired=async data=>{
  const res=await fetch('http://127.0.0.1:'+session.acePort+'/reader',{method:'POST',referrerPolicy:'no-referrer',headers:{'X-AA-Link':session.key},body:JSON.stringify(data)});
  if(!res.ok)throw Error('联动未连接');return res.json()
 };
 async function refresh(){
  if(busy)return;busy=true;
  try{
   session=await (await fetch('assets243/aaSession.js',{cache:'no-store'})).json();
   if(!Number.isInteger(session.acePort)||!session.key)return;
   if(!document.querySelector('dialog[open]')&&!document.activeElement?.matches('input,textarea,[contenteditable=true]')&&typeof listing==='function'){
    const pendingJump=await paired({op:'poll'});
    if(pendingJump.paper){
     const data=await api('get',{id:pendingJump.paper});
     if(!data||data.trash){alert('关联的文献不存在或已放入回收站');return}
     if(pendingJump.doi&&data.doi&&pendingJump.doi.toLowerCase()!==data.doi.toLowerCase()){alert('DOI 与关联记录不符，请重新绑定');return}
     if((!pendingJump.doi||!data.doi)&&pendingJump.title!==data.title&&pendingJump.title!==data.zh_title){alert('文献题名不匹配，请核对条目');return};
     await listing(pendingJump.paper);await selectPaper(pendingJump.paper);window.focus();if(Number(pendingJump.page)>0&&current?.id===pendingJump.paper&&current.pages&&typeof read==="function")await read(Number(pendingJump.page))
    }
   }
   if(typeof current==='undefined'||!current?.id||typeof side==='undefined'||!side||reading)return;
   const id=current.id,prior=side.querySelector('[data-aa]');
   if(prior&&prior.dataset.aa===String(id)&&++seq%8)return;
   const links=await paired({op:'links',paper:id,title:current.title,zh_title:current.zh_title,doi:current.doi||''});
   if(current?.id!==id||reading||!Array.isArray(links))return;
   prior?.remove();
   const box=document.createElement('div');box.dataset.aa=id;box.style.cssText='margin:10px 0;display:flex;gap:5px;flex-wrap:wrap';
   for(const row of links){
    const b=document.createElement('button');b.type='button';b.textContent='算法能手 · '+row.name+' · '+row.role;
    b.onclick=async()=>{try{await paired({op:'back',paper:id,title:current.title,zh_title:current.zh_title,doi:current.doi||'',id:row.id,node:row.node});b.textContent='已定位 · 请切换到算法能手'}catch{alert('请先打开已配对的算法能手')}};box.append(b)
   }
   if(!links.length)box.hidden=true;
   side.prepend(box)
  }catch{}finally{busy=false}
 }
 setTimeout(refresh,1200);setInterval(refresh,2400)
})();
