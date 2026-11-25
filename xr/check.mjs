import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { createServer } from 'node:http';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
const [root, playwright, chromiumPath, convert, source] = process.argv.slice(2);
const dir = await mkdtemp(path.join(process.cwd(), 'xr-check-'));
const sample = path.join(dir, 'floor.glb');
const server = createServer(async (req,res) => {
  try {
    const pathname = decodeURIComponent(new URL(req.url, 'http://localhost').pathname);
    const file = path.resolve(root, '.' + (pathname === '/' ? '/index.html' : pathname));
    if (!file.startsWith(root + path.sep)) throw new Error();
    const types = {'.js':'text/javascript','.html':'text/html; charset=utf-8','.css':'text/css'};
    res.writeHead(200, {'Content-Type': types[path.extname(file)] || 'application/octet-stream'});
    res.end(await readFile(file));
  } catch { if (!res.headersSent) res.writeHead(404); res.end(); }
});
let browser;
try {
  assert.equal(spawnSync(convert, [source, sample]).status, 0);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const { chromium } = await import(pathToFileURL(playwright));
  browser = await chromium.launch({executablePath: chromiumPath, args: ['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
  const page = await browser.newPage();
  const origin = 'http://127.0.0.1:' + server.address().port;
  await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(origin);
  await page.locator('#file').setInputFiles(sample);
  await page.waitForFunction(() => document.querySelector('#status').value === 'floor.glb');
  const state = await page.evaluate(() => {
    const c = document.querySelector('canvas');
    return { width:c.width, height:c.height, gl:Boolean(c.getContext('webgl2')) };
  });
  assert.ok(state.gl && state.width > 0 && state.height > 0);
  await page.locator('#file').setInputFiles({name:'broken.glb', mimeType:'model/gltf-binary', buffer:Buffer.from('bad')});
  await page.waitForFunction(() => !['floor.glb', '正在读取模型'].includes(document.querySelector('#status').value));
  assert.deepEqual(errors, []);
} finally {
  await browser?.close();
  if (server.listening) await new Promise(resolve => server.close(resolve));
  await rm(dir, {recursive:true, force:true});
}
