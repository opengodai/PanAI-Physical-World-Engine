import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';

const [origin, playwright, executablePath] = process.argv.slice(2);
const {chromium} = await import(pathToFileURL(playwright));
const browser = await chromium.launch({executablePath});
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
  await page.locator('#workflowName').fill('browser-stretch');
  await page.locator('#run').click();
  await page.locator('[data-tab="queue"]').click();
  await page.locator('.job').filter({hasText: 'browser-stretch'}).locator('.state-succeeded').first().waitFor();
  const response = await page.request.get(origin+'/api/v1/projects/native/artifacts/browser-stretch/result.json');
  assert.equal(response.status(), 200);
  const result = await response.json();
  assert.ok(Math.abs(result.maxAbsDisplacementM-.025)<1e-9);
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({browser:browser.version(), solver:result.solver, displacementM:result.maxAbsDisplacementM}));
} finally {
  await browser.close();
}
