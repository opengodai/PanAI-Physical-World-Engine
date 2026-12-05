import assert from "node:assert/strict";
import { once } from "node:events";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { simulate } from "./web/gladiator.mjs";

const [playwrightPath, executablePath, webRoot, screenshot] = process.argv.slice(2);
const empty = simulate(0, 0);
const uphill = simulate(400, 12);
const downhill = simulate(400, -12);
assert.equal(uphill.frames.length, 361);
assert.ok(Math.abs(uphill.frames.at(-1).distanceM-252)<1e-8);
assert.ok(uphill.frames.at(-1).driveKwh > empty.frames.at(-1).driveKwh);
assert.ok(downhill.frames.at(-1).brakeKwh > uphill.frames.at(-1).brakeKwh);
for (const frame of uphill.frames) {
  const total = frame.wheelLoadsN.reduce((sum, load) => sum+load, 0);
  assert.ok(Math.abs(total - 2514*9.80665*Math.cos(Math.atan(.12))) < 1e-8);
  assert.ok(frame.wheelLoadsN.every(load => load > 0));
}
assert.throws(() => simulate(401, 12), RangeError);
assert.throws(() => simulate(0, Number.NaN), RangeError);

const fileTypes = new Map([
  ["vehicle-bump.json", "application/json"], ["gladiator.html", "text/html"], ["gladiator.mjs", "text/javascript"], ["gladiator.css", "text/css"],
]);
const server = createServer(async (request, response) => {
  const filename = request.url.slice(1);
  if (!fileTypes.has(filename)) { response.writeHead(404).end(); return; }
  try {
    const bytes = await readFile(join(webRoot,filename));
    response.writeHead(200, { "Content-Type": fileTypes.get(filename) }).end(bytes);
  } catch { response.writeHead(404).end(); }
});
server.listen(0,"127.0.0.1");
await once(server,"listening");
let browser;
try {
  const { chromium } = await import(pathToFileURL(resolve(playwrightPath)));
  browser = await chromium.launch({ executablePath, args:["--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"] });
  const page = await browser.newPage({ viewport:{width:1440,height:850} });
  const errors=[];
  page.on("pageerror",error=>errors.push(error.message));
  await page.goto(`http://127.0.0.1:${server.address().port}/gladiator.html`);
  await page.locator("#speed").filter({hasText:"0.0"}).waitFor();
  assert.ok(await page.locator("#renderMessage").isHidden());
  const initial = await page.locator("#vehicle").screenshot();
  await page.locator("#rotateRight").click();
  assert.notDeepEqual(await page.locator("#vehicle").screenshot(), initial);
  await page.getByRole("button",{name:"座舱剖视"}).click();
  assert.equal(await page.locator("#interior").getAttribute("aria-pressed"),"true");
  await page.getByRole("button",{name:"陶红"}).click();
  assert.equal(await page.getByRole("button",{name:"陶红"}).getAttribute("aria-pressed"),"true");
  await page.getByRole("button",{name:"车身",exact:true}).click();
  await page.locator("#payload").evaluate(node=>{node.value="400";node.dispatchEvent(new Event("input",{bubbles:true}));});
  await page.locator("#grade").evaluate(node=>{node.value="12";node.dispatchEvent(new Event("input",{bubbles:true}));});
  await page.getByRole("button",{name:"运行工况"}).click();
  await page.locator("#timeline").evaluate(node=>{node.value="36";node.dispatchEvent(new Event("input",{bubbles:true}));});
  assert.equal(await page.locator("#energy").textContent(),uphill.frames.at(-1).driveKwh.toFixed(3));
  const downloaded = page.waitForEvent("download");
  await page.getByRole("button",{name:"下载工况与结果"}).click();
  const download = await downloaded;
  const file = await download.createReadStream();
  const chunks=[];
  for await (const chunk of file) chunks.push(chunk);
  assert.deepEqual(JSON.parse(Buffer.concat(chunks).toString()),uphill);
  await page.locator("#bump summary").click();
  await page.locator("#bumpRows tr").last().waitFor();
  assert.equal(await page.locator("#bumpRows tr").count(), 4);
  const singleWheel = await page.locator("#bumpRows").innerText();
  await page.locator("#bumpMode").selectOption("flat");
  assert.notEqual(await page.locator("#bumpRows").innerText(), singleWheel);
  if(screenshot) await page.screenshot({path:screenshot});
  await page.setViewportSize({width:390,height:844});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth===390));
  assert.deepEqual(errors,[]);
} finally {
  if (browser) await browser.close();
  server.close();
}
console.log("vehicle physics, WebGL views, responsive controls and JSON export passed");
