'use strict';
// Start an independent, empty, packaged instance for each UI suite.
const {spawn,spawnSync}=require('node:child_process'),fs=require('node:fs'),os=require('node:os'),path=require('node:path')
const {once}=require('node:events'),readline=require('node:readline')
// Only this runner can start the fixture MCP, using its own executable and fresh AN_HOME.
function queueFixture(exe,env,{key,draft}){
 const calls=[
  {method:'initialize'},
  {method:'tools/call',params:{name:'instructions',arguments:{}}},
  {method:'tools/call',params:{name:'propose',arguments:{instruction:'总结这个进算法',request_id:'fixture-review',draft}}}
 ]
 const input=calls.map((rpc,i)=>JSON.stringify({jsonrpc:'2.0',id:i+1,...rpc})).join('\n')+'\n'
 const result=spawnSync(exe,['--mcp'],{env:{...env,ALGORITHM_ACE_KEY:key},input,encoding:'utf8',windowsHide:true,timeout:20000})
 if(result.status!==0)return false
 try{
  const replies=result.stdout.trim().split(/\r?\n/).map(line=>JSON.parse(line))
  const payload=i=>JSON.parse(replies[i].result.content[0].text)
  return replies.length===3&&!!replies[0].result&&payload(1).deferred===true&&payload(2).status==='pending'
 }catch{return false}
}
async function run(file){
 const home=fs.mkdtempSync(path.join(os.tmpdir(),'ace-desktop-'))
 const env={...process.env,AN_HOME:home}
 const exe=env.AN_CORE||path.resolve(__dirname,'../Runtime/AlgorithmCore.exe')
 const service=spawn(exe,['--headless'],{env,windowsHide:true,stdio:['ignore','pipe','inherit']})
 try{
 const io=readline.createInterface({input:service.stdout})
 const [url]=await Promise.race([once(io,'line'),once(service,'exit').then(()=>{throw Error('Service stopped')})])
 if(!/^http:\/\/127\.0\.0\.1:\d+\/#[A-Za-z0-9_-]+$/.test(url))throw Error('Local startup failed')
 const review=file==='assist-ui'
 const test=spawn(process.execPath,[path.join(__dirname,file+'.cjs'),...(review?['--desktop-fixture']:[])],
  {env:{...env,AN_TEST_URL:url},stdio:review?['inherit','inherit','inherit','ipc']:'inherit',windowsHide:true})
 if(review)test.once('message',fixture=>test.send(queueFixture(exe,env,fixture)))
 if((await once(test,'exit'))[0]!==0)throw Error(file+' failed')
 console.log(file+' passed')
 }finally{
 if(service.exitCode===null&&service.signalCode===null){const ended=once(service,'exit');service.kill();await ended}
 if(path.dirname(home)===path.resolve(os.tmpdir())&&path.basename(home).startsWith('ace-desktop-'))fs.rmSync(home,{force:true,recursive:true,maxRetries:3})
 }
}
;(async()=>{for(const test of process.argv.length>2?process.argv.slice(2):['smoke','graph','assist-ui','pdf']){
 if(!['smoke','graph','assist-ui','pdf'].includes(test))throw Error('Unknown suite')
 await run(test)
}})().catch(e=>{console.error(e);process.exitCode=1})
