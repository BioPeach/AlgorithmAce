'use strict';
const {chromium}=require('playwright'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const url=process.env.AN_TEST_URL
async function run(){
 assert(/^http:\/\/127\.0\.0\.1:\d+\/#[A-Za-z0-9_-]+$/.test(url))
 const browser=await chromium.launch({channel:'msedge',headless:true})
 const p=await browser.newPage({viewport:{width:1410,height:900},colorScheme:'light'})
 const errors=[]
 p.on('pageerror',e=>errors.push(e.message))
 p.setDefaultTimeout(8000)
 try{
 await p.goto(url)
 await p.locator('.intro [data-do="demo"]').click()
 await p.locator('dialog button.primary').click()
 const card=id=>p.locator('[data-node="demo-'+id+'"]')
 await card('A1').waitFor()
 await p.evaluate(()=>{
    const f=A.node('demo-A1')
    f.files=[{label:'PRIVATE_SLIDES',path:'X:/PRIVATE/file.pptx',slides:[{text:'PRIVATE_SLIDE_TEXT'}]}]
    f.repos=[{url:'https://github.com/example/PRIVATE',path:'PRIVATE'}]
    f.notes[0].text+='\nX:/PRIVATE/research.docx'
    A.doc.comparisons[0].rows[0].cells[0].value+='\nY:/PRIVATE/research.xlsx'
 })
 const chosen=['A1','A2','B2','C2']
 for(const id of chosen)await card(id).click({modifiers:['Control']})
 await p.locator('button[data-ag="pdf"]').click()
 assert.equal(await p.locator('[data-pdf-id]').count(),4)
 await p.getByRole('button',{name:'继续编辑 PDF'}).click()
 const report=k=>p.locator('dialog[open] [data-report="'+k+'"]').last()
 await report('title').fill('别名冲突与应用补救')
 if(process.env.PDF_TEST_DIR)await p.screenshot({path:path.join(process.env.PDF_TEST_DIR,'editor.png')})
 async function print(){
     await report('pdf').click()
     await p.getByText('PDF 已导出',{exact:true}).waitFor({timeout:140000})
 }
 await print()
 await report('history').click()
 await p.locator('.ar-history [data-report="edit"]').first().click()
 await report('title').fill('复查后的比较报告')
 await p.locator('[data-field="summary"]').last().fill('这是手动修改的新版本。\nZ:/PRIVATE/forbidden.py')
 await print()
 const versions=await p.evaluate(async()=>{const rows=await A.api('reports');return Promise.all(rows.map(r=>A.api('reportGet',{id:r.id})))})
 assert.deepEqual(versions.map(r=>[r.version,r.count,r.pdf,r.exists]),[[2,4,true,true],[1,4,true,true]])
 assert.equal(versions[1].title,'别名冲突与应用补救')
 assert.equal(versions[0].title,'复查后的比较报告')
 assert.match(versions[0].report.summary,/手动修改/)
 assert.doesNotMatch(JSON.stringify(versions),/PRIVATE|forbidden|X:\/|Z:\/|research\.xlsx/)
 for(const v of versions){
    assert.ok(v.report.sections.some(s=>s.kind==='compare'))
    assert.ok(v.report.sections.some(s=>s.kind==='relations'))
    assert.match(JSON.stringify(v.report),/Lumen/)
    const pdf=fs.readdirSync(path.join(process.env.AN_HOME,'Exports')).find(n=>n.includes('-v'+v.version+'-'))
    const file=path.join(process.env.AN_HOME,'Exports',pdf)
    const raw=fs.readFileSync(file)
    assert.equal(raw.subarray(0,5).toString(),'%PDF-')
    assert.ok(raw.length>20000)
    assert.ok(!raw.includes(Buffer.from('PRIVATE')))
    if(process.env.PDF_TEST_DIR)fs.copyFileSync(file,path.join(process.env.PDF_TEST_DIR,'report'+v.version+'.pdf'))
 }
 assert.equal(await p.evaluate(()=>A.rev),1)
 assert.deepEqual(errors,[])
 console.log('Printed two PDF revisions from four real UI selections with no attachments or local path canaries')
 }catch(err){console.error('PDF UI',errors,await p.locator('dialog[open] .dlgerr').allInnerTexts(),await p.locator('#toast').innerText());throw err}
 finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
