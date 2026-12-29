/**
 * Run against a throwaway Algorithm Ace --headless instance.
 * Set AN_TEST_URL to the full localhost URL printed by the server, including the fragment.
 * No credentials, research data, or browser profiles are read from the host.
 */
'use strict';
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { once } = require('node:events');
const { readFile } = require('node:fs/promises');
const { chromium } = require('playwright');
const testURL = process.env.AN_TEST_URL;
const stamp = randomUUID().slice(0,8);
const topicName = '助手测试 ' + stamp;
const fixture = {
  nodes: [
    {key:'N1',name:'虚构原型 '+stamp,team:'示例团队',version:'v1',logic:'按输入排序',
     preprint:'2025',gitDate:'2024-12',notes:['单独展开'],comments:[{text:'待复核',severity:'提醒'}]},
    {key:'N2',name:'虚构改版 '+stamp,team:'示例团队',version:'v2',change:'新增并列项',
     logic:'并列时保序',gitDate:'2025-01-03',published:''}
  ],
  edges:[{from:'N1',to:'N2',type:'迭代',label:'保序'}],
  comparisons:[{name:'比较 '+stamp,nodes:['N1','N2'],baseline:'N1',
      rows:[{name:'顺序',cells:['排序','并列时保序']}],summary:'仅描述变化'}]
};
async function test() {
  assert(testURL && /^http:\/\/127\.0\.0\.1:\d+\/#[-_a-zA-Z0-9]+$/.test(testURL),'请提供本机测试 URL');
  const browser = await chromium.launch({channel:'msedge',headless:true});
  let step = '启动';
  try {
    const page = await browser.newPage({viewport:{width:1340,height:820}});
    page.setDefaultTimeout(9000);
    const errors = [];
    page.on('pageerror',e=>errors.push(e.name));
    const ax = key => page.locator('[data-ax="'+key+'"]');
    const aa = (key,id) => page.locator('[data-aa="'+key+'"]'+(id==null?'':'[data-val="'+id+'"]'));
    const modal = page.locator('dialog[open]').last();
    const dismiss = () => modal.locator('[data-x]').click();
    const modalButton = name => modal.getByRole('button',{name,exact:true}).click();
    const nav = page.locator('#top [data-do="assistant"]');
    const preview = page.locator('[data-area="preview"]');
    const checked = () => page.locator('input[data-topic]:checked');
    const sizes = () => page.evaluate(() => ['topics','nodes','edges','comparisons'].map(k=>A.doc[k].length));
    await page.goto(testURL);
    step='文献大王清单下载';
    await page.locator('#top [data-do="settings"]').click();
    await page.locator('[data-do="nav:literature"]').click();
    const [download]=await Promise.all([
      page.waitForEvent('download'),page.locator('[data-do="manifest"]').click()
    ]);
    assert.equal(download.suggestedFilename(),'LiteratureKing.json');
    const exported=JSON.parse(await readFile(await download.path(),'utf8'));
    assert.deepEqual(exported,require('../Docs/LiteratureKing.json'));
    assert.match(exported.name,/^[\p{L}\p{N}_ .（）()-]{1,48}$/u);
    assert.equal(exported.api,1);
    assert.equal(exported.id,'algorithm.ace');
    assert.deepEqual(exported.permissions,['library.search','paper.metadata']);
    await nav.click();
    await aa('edit').click();
    step='通用预设';
    const trigger = await ax('call').inputValue();
    const original = await ax('text').inputValue();
    assert(trigger && original && original.includes('比较'));
    await ax('call').fill('本次测试口令');
    await aa('reset').click();
    assert.equal(await ax('call').inputValue(),'总结这个进算法');
    await dismiss();
    await aa('help').click();
    assert.match(await ax('view').inputValue(),/gitDate/);
    await dismiss();
    const base = await sizes();
    if(process.argv.includes('--desktop-fixture')){
      step='空库逐批送审';
      assert(process.send && process.connected);
      assert.deepEqual(base,[0,0,0,0]);
      const clientName='逐批测试 '+stamp;
      await aa('tab','connect').click();
      assert.equal(await ax('grantMode').inputValue(),'deferred');
      await ax('agent').fill(clientName);
      await aa('grant').click();
      await modalButton('确认授权');
      await ax('fmt').selectOption('json');
      const spec=JSON.parse(await ax('secret').inputValue()).mcpServers.algorithm_ace;
      await dismiss();
      const card=page.locator('.aa-card').filter({hasText:clientName});
      await card.waitFor();
      assert.equal(await card.locator('[data-aa="code"]').count(),0);
      const queued=once(process,'message');
      process.send({key:spec.env.ALGORITHM_ACE_KEY,draft:fixture});
      assert.equal((await queued)[0],true,'打包 MCP 未返回待审状态');
      await aa('tab','pending').click();
      await aa('review').click();
      assert.equal(await ax('newTopic').inputValue(),'');
      assert.equal(await aa('commit').count(),0);
      step='改名后须重新预览';
      await ax('newTopic').fill('原目标 '+stamp);
      await aa('reviewPreview').click();
      await aa('commit').waitFor();
      assert.match(await preview.innerText(),/确认新建目标并导入/);
      await ax('newTopic').fill('新目标 '+stamp);
      assert.equal(await aa('commit').count(),0);
      await aa('reviewPreview').click();
      await aa('commit').waitFor();
      assert((await preview.innerText()).includes('新目标 '+stamp));
      assert.equal(await page.evaluate(async()=> (await A.api('load')).rev),0);
      await aa('reject').click();
      await modalButton('确认');
      await aa('review').waitFor({state:'detached'});
      await aa('tab','connect').click();
      await card.locator('[data-aa="revoke"]').click();
      await modalButton('确认');
      await card.waitFor({state:'detached'});
      await aa('tab','import').click();
      assert.deepEqual(await sizes(),base);
      console.log('PASS packaged MCP: empty library, review, rename, preview invalidation, rejection');
    }
    step='目标';
    await aa('topic').click();
    await modal.locator('input[name="name"]').fill(topicName);
    await modalButton('保存目标');
    await page.locator('.aa-topicbox').getByText(topicName,{exact:true}).waitFor();
    while (await checked().count()) await checked().first().uncheck();
    await page.locator('.aa-topicbox label').filter({hasText:topicName}).locator('input').check();
    assert.equal(await checked().count(),1);
    const targetRev = await page.evaluate(()=>A.rev);
    step='会话选段';
    const history = JSON.stringify([{title:'对话选段',messages:[{role:'user',content:'不应选中'},{role:'assistant',content:'只选这一条'}]}]);
    await ax('file').setInputFiles({name:'example.json',mimeType:'application/json',buffer:Buffer.from(history)});
    await ax('first').fill('2');
    await aa('use').click();
    assert.match(await ax('raw').inputValue(),/只选这一条/);
    assert.doesNotMatch(await ax('raw').inputValue(),/不应选中/);
    assert.match(await ax('coverage').inputValue(),/2–2/);
    await aa('ai').click();
    await modalButton('取消');
    step='预览和提交';
    await ax('draft').fill(JSON.stringify(fixture));
    await aa('preset',5).click();
    await aa('preview').click();
    await preview.getByText('新增 2',{exact:true}).waitFor();
    assert.equal(await aa('commit').count(),0);
    await aa('preset',0).click();
    await ax('source').selectOption('其他助手');
    await aa('preview').click();
    await aa('commit').waitFor();
    assert.equal(await page.evaluate(async()=> (await A.api('load')).rev),targetRev);
    await ax('session').fill('测试批次 '+stamp);
    assert.equal(await aa('commit').count(),0);
    await aa('preview').click();
    await aa('commit').click();
    await modal.getByText('批次已保存').waitFor();
    assert.match(await modal.innerText(),/2–2/);
    assert.match(await modal.innerText(),/其他助手/);
    await dismiss();
    assert.deepEqual(await sizes(),base.map((i,k)=>i+[1,2,1,1][k]));
    const batchRev=await page.evaluate(()=>A.rev);
    const node=await page.evaluate(name=>A.doc.nodes.find(n=>n.name===name),fixture.nodes[0].name);
    assert.equal(node.published,'');
    assert.equal(node.comments[0].pinned,true);
    assert.equal(node.notes[0].text,'单独展开');
    step='去重';
    await aa('preview').click();
    await preview.getByText('没有需要提交的变更').waitFor();
    assert.equal(await aa('commit').count(),0);
    step='助手连接';
    await aa('tab','connect').click();
    await ax('agent').fill('示例助手 '+stamp);
    await aa('grant').click();
    await modalButton('确认授权');
    await ax('fmt').selectOption('toml');
    assert((await ax('secret').inputValue()).includes('[mcp_servers.algorithm_ace]'));
    await ax('fmt').selectOption('json');
    const spec=JSON.parse(await ax('secret').inputValue()).mcpServers.algorithm_ace;
    assert(spec.args.includes('--mcp') && spec.env.ALGORITHM_ACE_KEY);
    await dismiss();
    const client = page.locator('.aa-card').filter({hasText:'示例助手 '+stamp});
    await client.locator('[data-aa="revoke"]').click();
    await modalButton('确认');
    await client.waitFor({state:'detached'});
    step='插件';
    await aa('tab','plugins').click();
    await aa('demo').click();
    const manifest=JSON.parse(await ax('manifest').inputValue());
    manifest.id='example.test-'+stamp;
    await ax('manifest').fill(JSON.stringify(manifest));
    await aa('grant').click();
    await modalButton('确认授权');
    const example=JSON.parse(await ax('secret').inputValue());
    assert(example.id===manifest.id && example.method==='topics' && example.key);
    await dismiss();
    const plugin=page.locator('.aa-card').filter({hasText:manifest.id});
    await plugin.locator('[data-aa="revoke"]').click();
    await modalButton('确认');
    await plugin.waitFor({state:'detached'});
    step='撤销';
    await aa('history').click();
    const undo = rev => page.locator('#records tbody button[data-do="undo:'+rev+'"]');
    await undo(batchRev).click();
    await modalButton('确认');
    await page.waitForFunction(n=>A.rev>n,batchRev);
    assert.deepEqual(await sizes(),base.map((i,k)=>i+(k===0?1:0)));
    await undo(targetRev).click();
    await modalButton('确认');
    await page.waitForFunction(n=>A.rev>n,batchRev+1);
    assert.deepEqual(await sizes(),base);
    assert.deepEqual(errors,[]);
    console.log('PASS assistant UI: LiteratureKing manifest, presets, selected chat, review, save, dedupe, MCP, plugins, batch undo');
  } catch (err) {
    const clean = String(err?.message||'').replaceAll(testURL,'[本机测试地址]').split('\n').slice(0,5).join('\n');
    throw Error(step+' · '+clean);
  } finally {
    await browser.close();
  }
}
test().catch(err=>{console.error(err.message);process.exitCode=1});
