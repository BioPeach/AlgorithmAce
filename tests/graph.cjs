
'use strict';
/** Run against a fresh --headless instance with AN_HOME pointing to a temporary directory. */
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const url=process.env.AN_TEST_URL;
async function test(){
 assert(/^http:\/\/127\.0\.0\.1:\d+\/#[-_a-zA-Z0-9]+$/.test(url||''),'AN_TEST_URL must point to a fresh local throwaway server.');
 const browser=await chromium.launch({channel:'msedge',headless:true});
 let step='启动';
 const page=await browser.newPage({viewport:{width:1320,height:850}});
 try{
  const errors=[];page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(5000);
  await page.goto(url);
  await page.waitForFunction(()=>window.A&&A.page==='home');
  const btn=name=>page.locator('[data-ag="'+name+'"]:visible').first();
  const modal=page.locator('dialog[open]').last();
  const choose=name=>modal.getByRole('button',{name,exact:true}).click();
  const node=id=>page.locator('[data-node="'+id+'"]');
  const cell=(r,c)=>page.locator(`td[data-r="${r}"][data-c="${c}"] textarea`);
  const shot=async name=>{if(process.env.GRAPH_PREVIEW)await page.screenshot({path:process.env.GRAPH_PREVIEW+name+'.png'})};
  assert.equal(await page.evaluate(()=>A.doc.topics.length),0,'需要空白测试库');
  await page.evaluate(async()=>{
   const at=A.now();
   A.doc.topics=[{id:'t1',name:'目标甲'},{id:'t2',name:'目标乙'}];
   for(let i=0;i<6;i++){
    const id='n'+i,topics=i<4?['t1']:['t2'];
    if(i===1)topics.push('t2');
    A.doc.nodes.push({id,name:'例子 '+i,team:i<3?'甲团队':'乙团队',topics,logic:'逻辑 '+i,change:'变化 '+i,
     comments:i===1?[{id:'com',pinned:true,severity:'严重',text:'<img src=x>重点'}]:[],
     notes:i===1?[{id:'note',text:'私有笔记'}]:[],preprint:i%2?'2025':'',published:'',gitDate:'2024',created:at,modified:at})
   }
   A.doc.edges=[{id:'a',type:'迭代',from:'n0',to:'n1'},{id:'b',type:'迭代',from:'n1',to:'n2'}];
   await A.save('测试数据');A.topics=['t1'];A.go('graph')
  });
  step='多目标与详情';
  await node('n1').waitFor();
  assert.equal(await page.locator('.ag-card').count(),5);
  assert.equal(await page.locator('.ag-card img').count(),0);
  assert(!/私有笔记/.test(await page.locator('.ag-world').innerText()));
  await page.locator('[data-combine="t2"]').check();
  await node('@t2').waitFor();
  assert.equal(await page.locator('.ag-card').count(),8);
  await shot('graph');
  await btn('common').click();assert.equal(await page.locator('.ag-card').count(),3);
  await btn('all').click();
  await node('n1').click();
  assert.match(await page.locator('.ag-lens').innerText(),/私有笔记/);
  await page.locator('.ag-lens [data-do="close"]').click();
  await btn('rail').click();assert.equal(await page.locator('.ag-side').isVisible(),false);
  await btn('fit').click();
  step='画布缩放、折叠、拖拽与持久化';
  const zoom=await btn('reset').innerText();await btn('plus').click();await page.waitForFunction(z=>document.querySelector('[data-ag="reset"]').innerText!==z,zoom);await btn('fit').click();
  await node('n1').click({button:'right'});await btn('fold:n1').click();assert.equal(await node('n2').count(),0);
  await btn('more').click();await btn('unfold').click();
  await node('n2').waitFor();
  await node('n0').click({button:'right'});await btn('fold:n0').click();
  assert.equal(await node('n1').count(),1,'共用节点还有另一个独立起点');
  await btn('more').click();await btn('unfold').click();
  const p=await node('n2').boundingBox();
  await page.mouse.move(p.x+10,p.y+10);await page.mouse.down();await page.mouse.move(p.x+60,p.y+30,{steps:4});await page.mouse.up();
  assert((await node('n2').boundingBox()).x>p.x+40);
  await btn('arrange').click();await btn('cancel').click();
  assert((await node('n2').boundingBox()).x>p.x+40);
  await page.evaluate(()=>{A.go('home');A.go('graph')});
  await node('n2').waitFor();assert((await node('n2').boundingBox()).x>p.x+40);
  step='PDF 选取单节点、任意节点、团队、主线、路径与调整次序';
  // Verify the picker boundary independently of the printer or PDF editor.
  await page.evaluate(()=>{window.oldExportPDF=A.exportPDF;A.exportPDF=(...args)=>window.pdfArgs=args});
  const pdf=k=>modal.locator('[data-pdf-'+k+']');
  const pick=async mode=>pdf('mode').selectOption(mode);
  const sequence=()=>pdf('id').evaluateAll(els=>els.map(e=>e.dataset.pdfId));
  await btn('pdf').click();assert.deepEqual(await sequence(),['n1']);
  await choose('继续编辑 PDF');
  assert.deepEqual(await page.evaluate(()=>window.pdfArgs[0]),['n1']);
  for(const id of ['n1','n2'])await node(id).click({modifiers:['Control']});
  await btn('pdf').click();assert.deepEqual(await sequence(),['n1','n2']);
  await pick('team');await pdf('team').selectOption('乙团队');assert.deepEqual(await sequence(),['n3','n4','n5']);
  await pick('all');assert.equal((await sequence()).length,6);
  await pick('line');await pdf('from').selectOption('n1');assert.deepEqual(await sequence(),['n0','n1','n2']);
  await pick('path');await pdf('from').selectOption('n2');await pdf('to').selectOption('n0');assert.deepEqual(await sequence(),[]);
  await pdf('from').selectOption('n0');await pdf('to').selectOption('n2');
  assert.deepEqual(await sequence(),['n0','n1','n2']);
  await modal.locator('[data-pdf-node="n3"]').check();
  await modal.locator('[data-pdf-up="3"]').click();
  await modal.locator('[data-pdf-remove="1"]').click();
  await pdf('title').fill('人工选定路径');
  assert.deepEqual(await sequence(),['n0','n3','n2']);
  await shot('pdf-picker');
  await choose('继续编辑 PDF');
  assert.deepEqual(await page.evaluate(()=>window.pdfArgs),[['n0','n3','n2'],['t1','t2'],'人工选定路径']);
  await page.evaluate(()=>{A.exportPDF=window.oldExportPDF});
  step='多选比较、粘贴、锁定、撤销';
  await btn('compare').click();await cell(0,0).waitFor();
  assert.equal(await cell(2,0).inputValue(),'逻辑 1');
  await shot('compare');
  await cell(2,0).fill('手写');await btn('lock').click();
  assert(await cell(2,0).getAttribute('readonly')!==null);
  await btn('paste').click();await modal.locator('textarea').fill('不会覆盖\t粘贴\n第二行\t后格');await choose('粘贴');
  assert.equal(await cell(2,0).inputValue(),'手写');assert.equal(await cell(2,1).inputValue(),'粘贴');
  await btn('undo').click();assert.equal(await cell(2,1).inputValue(),'逻辑 2');
  await btn('redo').click();assert.equal(await cell(2,1).inputValue(),'粘贴');
  await btn('addrow').click();await modal.locator('input').fill('自由行');await choose('确认');
  await btn('addcol').click();await modal.locator('input').fill('备注');await choose('确认');
  step='AI 预览与确认';
  await page.evaluate(()=>{A.ai=async()=>JSON.stringify({cells:[{r:2,c:0,value:'不应覆盖'},{r:13,c:0,value:'候选'}],summary:'补充总结'})});
  await page.locator('[data-summary]').fill('初稿');
  await btn('ai').click();await choose('发送并生成');
  await choose('应用到草稿');assert.equal(await page.locator('[data-summary]').inputValue(),'初稿\n补充总结');assert.equal(await cell(2,0).inputValue(),'手写');
  assert.equal(await page.evaluate(()=>A.doc.comparisons.length),0);
  step='持久化、修订、草稿与汇合';
  await btn('save').click();await page.getByText('版本 1',{exact:true}).first().waitFor();
  await page.locator('[data-summary]').fill('新总结');
  await btn('save').click();await page.getByText('版本 2',{exact:true}).first().waitFor();
  await btn('versions').click();await modal.locator('select').selectOption('0');
  assert.match(await modal.innerText(),/补充总结/);await choose('恢复为草稿');
  await btn('list').click();await page.locator('[data-ag^="draft:"]').first().click();
  assert.equal(await page.locator('[data-summary]').inputValue(),'初稿\n补充总结');
  await btn('as').click();await choose('确认');await page.waitForFunction(()=>A.doc.comparisons.length===2);
  await btn('merge').click();await choose('确认');await page.locator('.ag-lens').waitFor();
  const {doc}=await page.evaluate(()=>A.api('load'));
  assert.equal(doc.nodes.length,7);assert.equal(doc.edges.length,4);
  assert.equal(doc.comparisons[0].revisions.length,1);
  assert.equal(doc.comparisons[0].summary,'新总结');
  assert.equal(doc.comparisons[1].summary,'初稿\n补充总结');
  assert.equal(doc.nodes[1].logic,'逻辑 1');
  const example=require('../Docs/Example.json');
  await page.evaluate(d=>{A.doc=d;A.topics=d.views.demo.topics;A.go('graph')},example);
  await node('@demo-main').waitFor();
  assert.equal(await page.locator('.ag-card').count(),20);
  await shot('example');
  await page.evaluate(()=>A.go('compare',A.doc.comparisons[0].id));
  await cell(0,0).waitFor();
  assert.equal(await page.locator('.ag-compare .badge.warn').count(),1);
  await shot('example-compare');
  assert.deepEqual(errors,[]);
  console.log('PASS graph: combined topics, private notes, escaped comments, panels, zoom, collapse, dragging, layout persistence; PDF selection: single, multiple, team, ancestry, path, reorder, submit; compare: select, lock, paste, undo/redo, rows, columns, mock AI review, versions, drafts, save as, merge, comparability alert');
 }catch(err){
  console.error(step,err.message.replaceAll(url,'[local]'),await page.locator('#toast').innerText(),await page.locator('.dlgerr').allTextContents());process.exitCode=1
 }finally{await browser.close()}
}
test().catch(e=>{console.error(url?e.message.replaceAll(url,'[local]'):e.message);process.exitCode=1});

