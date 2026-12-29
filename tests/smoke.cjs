'use strict'
const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path')
const url=process.env.AN_TEST_URL
async function run(){
 assert(/^http:\/\/127\.0\.0\.1:\d+\/#[A-Za-z0-9_-]+$/.test(url))
 const browser=await chromium.launch({channel:'msedge',headless:true})
 const page=await browser.newPage({viewport:{width:1590,height:954},colorScheme:'light'})
 const errors=[],external=[]
 page.setDefaultTimeout(5500)
 page.on('pageerror',e=>errors.push(e.message))
 page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,180))})
 await page.route('**/*',route=>{
  if(new URL(route.request().url()).origin===new URL(url).origin)return route.continue()
  external.push(new URL(route.request().url()).origin);return route.abort()
 })
 const shot=async name=>{
  await page.waitForTimeout(250)
  if(process.env.DOC_SHOTS)await page.screenshot({path:path.join(process.env.DOC_SHOTS,name+'.png')})
 }
 const top=s=>page.locator('#top [data-do="'+s+'"]').last().click()
 let step='start'
 try{
 await page.goto(url)
 await page.locator('.intro').waitFor()
 assert.equal(await page.evaluate(()=>A.rev),0)
 assert.ok(await page.locator('#top svg').count()>=8)
 await page.locator('.intro [data-do="demo"]').click()
 await page.locator('dialog button.primary').click()
 await page.locator('.ag-card[data-node="demo-A2"]').waitFor()
 assert.deepEqual(await page.evaluate(()=>[A.doc.nodes.length,...A.topics.map(t=>A.doc.nodes.filter(n=>n.topics.includes(t)).length),A.doc.nodes.filter(n=>n.topics.length>1).length]),[18,11,11,4])
 step='graph'
 await shot('network')
 await top('home')
 await page.getByText(/4 个共用节点/).waitFor()
 await page.locator('[data-do="merge"]').click()
 await page.locator('[data-node="demo-A2"]').click()
 await page.locator('.acedetail').waitFor()
 assert.match(await page.locator('.acedetail').innerText(),/同名异源会误合并/)
 await shot('detail')
 step='comparison'
 await top('compare')
 await page.locator('[data-ag="load:demo-table"]').click()
 await page.locator('.ag-compare [data-summary]').waitFor()
 await page.setViewportSize({width:1320,height:850})
 await shot('comparison')
 assert.equal(await page.locator('td[data-c="0"]').count(),14)
 step='search'
 await top('search')
 await page.locator('[name="query"]').fill('演示-09')
 await page.locator('[data-scope]').first().check()
 await page.locator('[data-do="find"]').first().click()
 await page.locator('#sum').getByText(/11/).waitFor()
 await page.locator('[name="query"]').fill('Lumen')
 await page.locator('[data-do="find"]').first().click()
 assert.match(await page.locator('#sum').innerText(),/命中 1 /)
 for(const tab of ['history','stats','watch','assistant']){
   step=tab;await top(tab);await page.waitForTimeout(330)
   assert.ok((await page.locator('#main').innerText()).length>30,tab)
 }
 for(const section of ['appearance','ai','assistant','plugins','literature','monitor','phone','sync','paths','backup','update','privacy']){
  step=section;await page.evaluate(s=>A.go('settings',s),section)
  await page.waitForTimeout(320)
  assert.ok((await page.locator('#main').innerText()).length>70,section)
 }
 step='persistence'
 await page.reload()
 await page.locator('#selectall').waitFor()
 assert.equal(await page.evaluate(()=>A.doc.nodes.length),18)
 assert.equal(await page.evaluate(()=>A.rev),1)
 await page.evaluate(async()=>{for(let i=0;i<15;i++)A.doc.topics.push({id:'sim'+i,name:'范围样例 '+i});await A.save('本机测试');A.go('home')})
 const rect=await page.locator('#table tbody tr').nth(14).boundingBox()
 assert.ok(rect&&rect.y+rect.height<=850,'15 rows at compact density')
 assert.deepEqual(errors,[])
 assert.deepEqual(external,[])
 console.log('Packaged demo, linking, details, search, settings, history, density and default network audit OK')
 }catch(e){console.error('step',step,'page errors',errors,'alerts',await page.locator('#toast').textContent());throw e}
 finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
