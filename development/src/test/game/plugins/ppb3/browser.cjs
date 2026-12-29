"use strict";
// Work against the temporary localhost application and an empty browser profile.
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path");
const {chromium} = require("playwright");
const test = JSON.parse(fs.readFileSync(0, "utf8"));

async function check(page) {
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(15000);
  const panel = page.locator(".ppb-workbench");
  const button = key => panel.locator('[data-ppb="' + key + '"]');
  const overlay = page.locator('#editor-overlay path[data-ppb-layer=game]');
  const plan = async () => {
    await page.waitForFunction(() => window.mb?.editorPanel?.ppb3?.plan || document.querySelector(".ppb-error"));
    if (await panel.locator(".ppb-error").count()) throw Error(await panel.locator(".ppb-status").innerText());
    return page.evaluate(() => mb.editorPanel.ppb3.plan);
  };
  const visit = async url => {
    assert.equal((await page.goto(url)).status(), 200);
    await panel.waitFor({state: "visible"});
  };
  const select = async (slot, index) => {
    const bone = test.nodes[slot];
    const id = await page.evaluate(({bone, index}) => mb.bench.collider_edit_state().capsules
      .findIndex(c => c.bone === bone && c.index === index), {bone, index});
    assert.ok(id >= 0, bone);
    await page.locator(".editor-section[data-mode=colliders] > select").first().selectOption(String(id));
    if (!await panel.evaluate(p => p.open)) await panel.locator("summary").first().click();
    const state = await plan();
    assert.equal(state.target.index, index);
    assert.equal(state.target.bone, bone);
    return state;
  };

  await visit(test.url);
  let personal = false;
  const edits = [];
  for (const [slot, index, a, b, r] of test.edits) {
    const before = await select(slot, index);
    const global = test.case === "sculpt" && !edits.length;
    if (!global && !personal && test.case !== "nif") {
      await button("npc").fill(test.npc);
      await plan();
      personal = true;
    }
    const c = before.target.original;
    const add = (v, delta) => v.map((x, i) => x + delta[i]);
    const values = [...add(c.p1, a), ...add(c.p2, b), c.radius + r].map(Math.fround);
    const fields = page.locator(".editor-section[data-mode=colliders] input.short");
    for (const [i, value] of values.entries()) await fields.nth(i).fill(String(value));
    await button("preview").press("Enter");
    const {target: {edited}} = await plan();
    assert.deepEqual([...edited.p1, ...edited.p2, edited.radius].map(Math.fround), values);
    if (global) {
      assert.ok(await button("global").isDisabled());
      await button("activate").check();
      await button("global").press("Enter");
      assert.equal((await plan()).target.source, "global");
    } else if (personal) {
      await button("personal").press("Enter");
      assert.equal((await plan()).target.source, "npc");
    }
    edits.push({slot, index, values});
  }
  const paths = [];
  for (const relative of test.exports) {
    const name = path.basename(relative);
    const link = test.case === "nif" ? button("nif") : panel.locator('[data-ppb-file="' + name + '"]');
    const [download] = await Promise.all([page.waitForEvent("download"), link.press("Enter")]);
    assert.equal(download.suggestedFilename(), name);
    paths.push(path.join(test.output, relative));
    await download.saveAs(paths.at(-1));
  }

  // Refresh to evict the in-memory recipe, then read the actual downloads.
  const url = new URL(test.url);
  if (test.case === "nif") url.searchParams.set("skeleton", paths.pop());
  await visit(url.href);
  await select(edits[0].slot, edits[0].index);
  if (paths.length) {
    await button("files").setInputFiles(paths);
    const state = await plan();
    if (test.case === "sculpt") assert.equal(state.target.source, "global");
  }
  if (personal) {
    await button("npc").fill(test.npc);
    await plan();
  }
  if (test.inputs.length) {
    await button("files").setInputFiles(test.inputs);
    const result = await plan();
    if (test.measurements && result.samples.status === "select_actor") {
      await button("actors").selectOption(String(result.samples.actors.find(a => a.npc === test.npc).form));
      await plan();
    }
  }
  for (const {slot, index, values} of edits.slice(test.case === "sculpt" ? 1 : 0)) {
    const {target, samples} = await select(slot, index);
    assert.equal(target.source, personal ? "npc" : "nif");
    const shape = target.configured;
    assert.ok([...shape.p1, ...shape.p2, shape.radius].every((x, i) => Math.abs(x - values[i]) < 1e-5));
    if (!test.measurements) continue;
    assert.equal(samples.status, "within_tolerance");
    assert.ok(samples.frames.length >= 5);
    await panel.locator(".ppb-samples input[type=range]").fill("4");
    const count = target.paired ? 2 : 1;
    assert.equal(await overlay.count(), count);
    const trace = panel.locator(".ppb-world-plot path[data-ppb-layer=game]:not(.ppb-trace)");
    assert.equal(await trace.count(), count);
    const details = panel.locator(".ppb-motion details");
    await details.locator("summary").click();
    const row = details.locator("p[data-ppb-layer=game]").first();
    const measured = samples.frames[4].sides[0].measuredWorld;
    const displayed = await row.textContent();
    assert.ok(displayed.includes(measured.radius.toFixed(6)));
    for (const v of [...measured.p1, ...measured.p2]) assert.ok(displayed.includes(v.toFixed(4)));
    const before = await trace.first().getAttribute("d");
    await panel.locator(".ppb-motion select").selectOption("YZ");
    assert.notEqual(await trace.first().getAttribute("d"), before);
    const layer = panel.locator("label[data-ppb-layer=game] input");
    await layer.uncheck();
    assert.equal(await overlay.count(), 0);
    assert.equal(await trace.count(), 0);
    await layer.check();
    assert.equal(await overlay.count(), count);
    await details.locator("summary").click();
  }
  assert.deepEqual(errors, []);
}

(async () => {
  const browser = await chromium.launchPersistentContext(path.join(test.output, "profile"), {
    ...(test.browser ? {executablePath: test.browser} : {}),
    headless: true, viewport: {width: 1320, height: 950}, acceptDownloads: true,
    args: ["--disable-background-networking", "--disable-sync", "--disable-extensions",
           "--disable-component-update", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
           "--proxy-server=http://127.0.0.1:1", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"]
  });
  try { await check(await browser.newPage()); }
  finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
