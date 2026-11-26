// Capture the released workbench after a real browser-submitted solve.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {copyFile, readFile, writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const [engine, root, playwright, executablePath] = process.argv.slice(2);
const {chromium} = await import(pathToFileURL(playwright));
const server = spawn(engine, ['serve', '--host', '127.0.0.1', '--port', '0', '--data', join(root, 'store')],
  {env:{...process.env,PYTHONUNBUFFERED:'1'},stdio:['ignore','pipe','inherit']});
let browser;
try {
  const [banner] = await once(server.stdout,'data');
  const origin = String(banner).match(/http:\/\/127\.0\.0\.1:\d+/)[0];
  const created = await fetch(origin+'/api/v1/projects',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({id:'benchmark',name:'CAE 基准验收'})});
  assert.ok(created.ok);
  const project = join(root,'store/projects/benchmark');
  await copyFile('cae/bar.mesh',join(project,'bar.mesh'));
  const deck=(await readFile('cae/advanced/tension.case','utf8')).replace('../bar.mesh','bar.mesh');
  await writeFile(join(project,'tension.case'),deck);
  browser=await chromium.launch({executablePath});
  const page=await browser.newPage({viewport:{width:1360,height:720},deviceScaleFactor:1.25});
  await page.goto(origin);
  await page.locator('.project[data-id="benchmark"]').click();
  await page.getByRole('button',{name:'有限变形与材料塑性'}).click();
  await page.locator('#pArgs').fill('tension.case\nartifacts/tension');
  await page.locator('#saveNode').click();
  await page.locator('#workflowName').fill('Neo-Hookean · 轴向拉伸');
  await page.locator('#run').click();
  await page.locator('[data-tab="queue"]').click();
  await page.locator('.job').filter({hasText:'Neo-Hookean'}).locator('.state-succeeded').first().waitFor();
  await page.reload();
  await page.locator('[data-tab="queue"]').click();
  await page.locator('.job').filter({hasText:'Neo-Hookean'}).locator('.state-succeeded').first().waitFor();
  await page.locator('.project[data-id="benchmark"]').click();
  await page.getByText('displacement.gf',{exact:false}).waitFor();
  const res=await page.request.get(origin+'/api/v1/projects/benchmark/artifacts/tension/result.json');
  assert.equal(res.status(),200);
  assert.ok(Math.abs((await res.json()).maxAbsDisplacementM-.025)<1e-9);
  await page.screenshot({path:join(root,'v030-cae-workbench.png')});
} finally {
  await browser?.close();
  server.kill('SIGTERM');
}
