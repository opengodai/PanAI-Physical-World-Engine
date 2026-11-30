import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';

const [origin, playwright, executablePath] = process.argv.slice(2);
const {chromium} = await import(pathToFileURL(playwright));
const browser = await chromium.launch({executablePath, chromiumSandbox: true});
try {
  const page = await browser.newPage({viewport: {width: 1440, height: 900}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(origin);
  await page.locator('.project[data-id="native"]').click();
  await page.getByRole('button', {name: '有限变形与材料塑性'}).click();
  assert.equal(await page.locator('#pCmd').inputValue(), 'solver/nonlinear');
  await page.locator('#pArgs').fill('solid.case\nartifacts/browser-stretch');
  await page.locator('#saveNode').click();
  await page.getByRole('button', {name: '世界资产场量查询'}).click();
  await page.locator('#pScene').fill(JSON.stringify({
    fromNode: 'task-1', field: 'displacement', meshOrigin: 'rod-test', assetIds: ['tip'],
  }));
  await page.locator('#saveNode').click();
  await page.locator('#workflowName').fill('browser-stretch');
  const [submitted] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith('/jobs') && response.request().method()==='POST'),
    page.locator('#run').click(),
  ]);
  assert.equal(submitted.status(), 202, await submitted.text());
  const {id} = await submitted.json();
  assert.equal(typeof submitted.request().postDataJSON().worldRevision, 'string');
  await page.locator('[data-tab="queue"]').click();
  await page.locator('.job').filter({hasText: 'browser-stretch'}).locator('header .state-succeeded').waitFor();
  const response = await page.request.get(origin+'/api/v1/projects/native/artifacts/browser-stretch/result.json');
  assert.equal(response.status(), 200);
  const result = await response.json();
  assert.ok(Math.abs(result.maxAbsDisplacementM-.025)<1e-9);
  await page.locator('[data-tab="compare"]').click();
  await page.locator('#leftResult').selectOption(id);
  await page.locator('#rightResult').selectOption(id);
  const link = page.getByRole('link', {name: /下载场量查询 CSV/});
  const csv = await page.request.get(origin + await link.getAttribute('href'));
  assert.equal(csv.status(), 200);
  const row = (await csv.text()).split('\n')[1].split(',');
  assert.equal(row[0], 'tip');
  assert.equal(row[4], 'sampled');
  assert.ok(Math.abs(Number(row[6])-.025)<1e-9);
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({browser:browser.version(), job:id, solver:result.solver,
    displacementM:result.maxAbsDisplacementM, tipAssetSampleM:Number(row[6])}));
} finally {
  await browser.close();
}
