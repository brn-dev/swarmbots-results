"use strict";

// Optional browser regression test. Run after scripts/build.py with Playwright available.
const assert = require("node:assert/strict");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");

async function check(page) {
  const file = pathToFileURL(path.resolve(__dirname, "../_site/compare.html")).href;
  const issues = [], shards = [];
  page.on("pageerror", error => issues.push(error.message));
  page.on("requestfailed", request => issues.push(request.url()));
  page.on("request", request => {
    const url = new URL(request.url());
    if (/^https?:$/.test(url.protocol)) issues.push(url.href);
    if (url.pathname.includes("/runs/")) shards.push(url.pathname);
  });
  const scores = page.locator("#final .summary td");
  const plot = page.locator("#plot [role=slider]");
  const study = page.getByLabel(/^Study/);
  const click = id => page.locator("#" + id).click();
  page.setDefaultTimeout(5000);
  await page.goto(file + "#task=SwarmBots-POWallMedium-v0&runs=");
  await page.locator("#empty").waitFor();
  for (const [term, count] of [["seed 42", 10], ["0.99", 3], ["tmasac γ=0.99 43", 1]]) {
    await page.locator("#query").fill(term);
    assert.equal(await page.locator("#list [data-run]").count(), count);
  }
  await page.locator("#query").clear();
  await click("filter");
  await study.selectOption("Discount study");
  await page.getByLabel(/^Discount/).selectOption("0.99");
  assert.equal(await page.locator("#list [data-run]").count(), 3);
  assert.deepEqual(shards, []);

  await click("all");
  await plot.waitFor();
  assert.equal(shards.length, 1);
  assert.match(await scores.first().textContent(), /^88\.46%/);
  await plot.press("Home");
  assert.equal(await plot.getAttribute("aria-valuenow"), "2000000");
  await plot.press("ArrowRight");
  assert.equal(await plot.getAttribute("aria-valuenow"), "4000000");
  await click("clear");
  await page.locator("#list [data-run]").filter({hasText:"43"}).click();
  await plot.waitFor();
  assert.deepEqual(await scores.allTextContents(), ["89.45%", "87.03%"]);
  await page.getByRole("button", {name:"Mean return", exact:true}).click();
  assert.deepEqual(await scores.allTextContents(), ["17.93", "17.57"]);
  await page.locator("#smooth").selectOption("3");
  const link = page.url();
  assert.equal(new URLSearchParams(new URL(link).hash.slice(1)).get("runs"), "146d868643f4d0ac");
  assert.equal(shards.length, 1);

  await page.reload();
  await plot.waitFor();
  assert.equal(page.url(), link);
  assert.equal(await page.locator("#smooth").inputValue(), "3");
  assert.deepEqual(await scores.allTextContents(), ["17.93", "17.57"]);
  await click("filter");
  await study.selectOption("Zero-shot transfer");
  assert.equal(await page.locator("#list [data-run]").count(), 3);
  await click("all");
  await page.locator("#warning").waitFor();
  assert.match(await page.locator("#warning").textContent(), /critic/);
  await page.locator("#test-case").selectOption("size-7");
  await page.getByRole("button", {name:"Success rate", exact:true}).click();
  const transfer = await scores.allTextContents();
  assert.equal(transfer.filter(s => s === "—").length, 2);
  assert(transfer.some(s => s.startsWith("93.03%")));
  assert(transfer.some(s => s.startsWith("92.51%")));

  await page.setViewportSize({width:360, height:760});
  await page.reload();
  await plot.waitFor();
  await page.waitForFunction(() => document.querySelector("#plot svg")?.clientWidth < 360);
  assert.deepEqual(await scores.allTextContents(), transfer);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  for (const id of ["csv-out","svg","png"]) {
    const [download] = await Promise.all([page.waitForEvent("download"), click(id)]);
    assert.equal(await download.failure(), null);
    assert.equal(path.extname(download.suggestedFilename()), "." + id.split("-")[0]);
  }
  await page.goto(file + "#task=SwarmBots-POWallMedium-v0&runs=unknown");
  await page.locator("#notice").waitFor();
  assert(await page.locator("#empty").isVisible());
  assert(await page.locator("#csv-out").isDisabled());
  assert.deepEqual(issues, []);
}

(async () => {
  const browser = await chromium.launch({channel:process.env.PLAYWRIGHT_BROWSER_CHANNEL});
  try {
    await check(await browser.newPage({offline:true}));
    console.log("Offline run comparison passed.");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
