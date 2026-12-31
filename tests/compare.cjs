"use strict";

// Optional browser regression test. Run after scripts/build.py with Playwright available.
const assert = require("node:assert/strict");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");

async function checkMethods(page) {
  const docs = variant => "https://docs.swarmbots.dev/methods/?variant=" + variant + "#architecture";
  const links = selector => page.locator(selector + " a.method-link").evaluateAll(items => items.map(a => a.href));
  const open = async hash => {
    await page.goto(new URL("index.html#" + hash, page.url()).href);
    await page.locator('#study-list a[aria-current][href="#' + hash + '"]').waitFor();
  };
  await open("mini");
  const mini = ["mappo__deepset_critic", "mat_ind", "mat_qcx", "matd3__deepset_critic",
    "masac__deepset_critic", "tmasac", "tmasac_dec", "tmasac__slstm"].map(docs);
  assert.deepEqual(await links("#scores"), mini);
  assert.match(await page.locator("#hint").innerText(), /one decoder block/);
  await page.locator("#scores .tile").first().click();
  assert.equal(await page.locator("#selection h2").innerText(), "MAPPO");
  await open("isolation");
  assert.deepEqual(await links("#scores"),
    ["mat_ind__shared", "mat_ind", "mat_ind__shared", "mat_ind",
     "tmasac__shared", "tmasac", "tmasac__shared", "tmasac"].map(docs));
  await open("discount");
  assert.deepEqual(await links("#subtitle"), [docs("tmasac")]);
  assert.deepEqual(await links("#scores"), []);
  await open("transfer");
  assert.deepEqual(await links("#subtitle"), [docs("tmasac__slstm")]);
  await open("thesis");
  const thesis = await links("#thesis-matrix");
  assert.equal(thesis.length, 6);
  for (const url of thesis) assert.match(url, /MSc%20Thesis\.pdf#page=4[4-9]$/);
  await page.locator("#research-link").click();
  await page.locator("#kl-means").waitFor();
  assert.deepEqual(await links("#kl-means"), ["mappo__shared", "mat_ind__shared", "mat_qcx__shared"].map(docs));
}

async function checkWallStudies(page) {
  const open = async key => {
    await page.goto(new URL("index.html#" + key, page.url()).href);
    await page.locator('#study-list a[aria-current][href="#' + key + '"]').waitFor();
  };
  await open("isolation");
  const {completed, planned, groups} = await page.evaluate(() => ({
    completed:study.completed, planned:study.planned,
    groups:study.rows.flatMap(row => study.sweep.values.map(v => row.cells[v].length))
  }));
  assert.equal(planned, 96);
  assert.equal(groups.length, 32);
  const commits = await page.locator("#provenance a").evaluateAll(links => links.map(link => link.href));
  assert.deepEqual(commits, [
    "https://github.com/brn-dev/swarmbots/commit/385be528eccd77bbb8cd075ab8979bc4bc1f12e5",
    "https://github.com/brn-dev/swarmbots/commit/77c5478cb3093a609fd5a3c269153064785875dd",
    "https://github.com/brn-dev/swarmbots/commit/3b99d237d880354a8e114c48ccc3409cc1fb4050",
  ]);
  assert.match(await page.locator("#provenance").innerText(), /Wall implementation 3b99d237/);
  assert.match(await page.locator("#provenance").innerText(), /TMASAC \(shared\) learner 77c5478/);
  const sources = page.locator("#notes > div");
  assert.match(await sources.filter({hasText:"MAT · Independent"}).textContent(), /snapshot\.deb488100035/);
  assert.match(await sources.filter({hasText:"TMASAC (shared)"}).textContent(), /snapshot\.552075e58783/);
  assert.equal(await page.locator("#progress").isVisible(), completed < planned);
  if (completed < planned) {
    assert.equal(await page.locator("#progress-count").innerText(), completed + " of " + planned + " runs complete");
    assert(await page.locator("#study-list a[aria-current] .ongoing").isVisible());
  }
  assert.equal(await page.locator("#scores .pending").count(), groups.filter(n => n === 0).length);
  assert.deepEqual(await page.locator("#scores .partial").allTextContents(),
    groups.filter(n => n > 0 && n < 3).map(n => n + "/3 seeds"));
  const cell = page.locator('#scores .tile[data-row="0"][data-task="-0.003"]');
  await cell.click();
  assert.match(await cell.textContent(), /^35\.26%/);
  assert.equal(await page.locator("#seeds tbody tr").count(), 3);
  const params = new URLSearchParams((await page.locator("#compare-selected").getAttribute("href")).split("#")[1]);
  assert.equal(params.get("task"), "SwarmBots-POWallMedium-v0");
  assert.equal(params.get("runs").split(",").length, 3);
  await page.locator('#training-metric [data-value="connectivity"]').click();
  assert.match(await page.locator("#chart-note").innerText(), /active connection/);
  await page.locator('#mode [data-value="stochastic"]').click();
  assert.match(await cell.textContent(), /^27\.14%/);
  await page.locator('#mode [data-value="deterministic"]').click();
  assert.equal(await page.locator('#study-list a[href="#wall-shared"]').count(), 0);
  await page.locator('header a[href="index.html#timeline"]').click();
  const archived = page.locator("#events article").filter({
    has:page.getByRole("heading", {name:"Shared encoders", exact:true})
  });
  assert.match(await archived.innerText(), /Archived study · 12 runs/);
  await archived.locator('a[href="#wall-shared"]').click();
  await page.locator('#cohorts a[aria-current][href="#wall-shared"]').waitFor();
  assert.equal(await page.locator("#study-status").textContent(), "Archived study");
  assert.equal(await page.locator("#csv").getAttribute("href"), "wall-shared.csv");
  assert.equal(await page.locator("#raw").getAttribute("href"), "wall-shared.zip");
  assert(await page.locator("#training-metric").isHidden());
  assert.match(await page.locator("#runs").innerText(), /^9 runs/);
  assert.match(await page.locator("#provenance").innerText(), /24.*26 Dec 2026/);
  assert.equal(await page.locator("#scores .seed-value").count(), 9);
  await page.locator('#cohorts a[href="#wall-shared/pilot"]').click();
  await page.locator('#cohorts a[aria-current][href="#wall-shared/pilot"]').waitFor();
  assert.match(await page.locator("#cohorts [aria-current]").innerText(), /2\.5M pilot · 1 seed/);
  assert.match(await page.locator("#provenance").innerText(), /26.*27 Dec 2026/);
  assert.equal(await page.locator("#scores .tile").count(), 3);
  assert.equal(await page.locator("#scores .seed-value").count(), 0);
  assert.doesNotMatch(await page.locator("#training").innerText(), /±|NaN|undefined/);
  assert.match(await page.locator("#hint").innerText(), /seed 42/);
  await page.locator("#follow-up").click();
  await page.locator('#study-list a[aria-current][href="#isolation"]').waitFor();
  assert(await page.locator("#follow-up").isHidden());
  assert.equal(await page.locator("#study-status").textContent(), "Preliminary results");
  await page.goBack();
  await page.locator('#cohorts a[aria-current][href="#wall-shared/pilot"]').waitFor();
  await page.locator("#compare-selected").click();
  const record = page.locator("#records p a").first();
  await record.waitFor({state:"attached"});
  assert.equal(await record.getAttribute("href"), "index.html#wall-shared/pilot");
  await open("wall-methods");
  assert(await page.locator("#cohorts").isHidden());
  assert.equal(await page.locator("#scores .tile").count(), 8);
  assert.match(await page.locator("#scores .tile").last().innerText(), /^85\.78%/);
  assert.match(await page.locator("#runs").innerText(), /21 new \+ 3 reused/);
  const regular = page.locator("#scores tbody tr").filter({has:page.getByRole("link", {name:"TMASAC", exact:true})});
  assert.equal(await regular.locator("sup").count(), 1);
  assert.match(await regular.locator(".tile").innerText(), /^88\.46%/);
  await regular.locator(".tile").click();
  assert.equal(await page.locator("#selection h2").innerText(), "TMASAC");
  assert.equal(await page.locator("#compare-legend span").count(), 8);
  const link = await page.locator("#compare-selected").getAttribute("href");
  await page.locator('#mode [data-value="stochastic"]').click();
  assert.match(await regular.locator(".tile").innerText(), /^86\.17%/);
  await page.locator("#reuse-note a").click();
  await page.locator('#study-list a[aria-current][href="#discount"]').waitFor();
  assert(await page.locator("#reuse-note").isHidden());
  assert.equal(await page.locator("#compare-selected").getAttribute("href"), link);
}

async function checkNavigation(page) {
  const nav = page.locator("header nav").first();
  const links = ["Timeline", "Findings", "Experiments", "Compare runs"];
  const list = page.locator("#study-list");
  async function checkSection(section) {
    await nav.locator("a[aria-current]").filter({hasText:section}).waitFor();
    assert.deepEqual(await nav.getByRole("link").allInnerTexts(), links);
    assert.equal(await nav.locator("a[aria-current]").count(), 1);
    assert.equal(await list.isVisible(), section === "Experiments");
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }

  await checkSection("Compare runs");
  await nav.getByText("Timeline", {exact:true}).click();
  await checkSection("Timeline");
  await nav.getByText("Findings", {exact:true}).click();
  await checkSection("Findings");
  const dates = await page.locator("main section").evaluateAll(items =>
    items.map(section => section.querySelector("time").dateTime));
  assert.deepEqual(dates, [...dates].sort().reverse());
  const targets = await page.locator("main .sources a").evaluateAll(items => items.map(a => a.hash.split("/")[0]));
  for (const study of ["mini", "thesis", "discount", "transfer", "wall-methods", "wall-shared", "isolation"]) {
    assert(targets.includes("#" + study));
  }
  assert.deepEqual(await page.locator("#discount .rate").allTextContents(), ["3.05%", "88.46%"]);
  const encoders = page.locator("#isolation tbody");
  assert.deepEqual(await encoders.nth(0).locator("tr").filter({hasText:"−0.003"}).locator("td").allTextContents(),
    ["35.26%", "31.07%"]);
  assert.deepEqual(await encoders.nth(1).locator("tr").filter({hasText:"−0.003"}).locator("td").allTextContents(),
    ["21.17%", "20.29%"]);
  assert.deepEqual(await encoders.nth(1).locator("tr").filter({hasText:"−0.005"}).locator("td").allTextContents(),
    ["15.44%", "28.57%"]);
  const tmasac = encoders.filter({hasText:"TMASAC · separate encoders"});
  assert.deepEqual(await tmasac.locator("tr").filter({hasText:"−0.003"}).locator("td").allTextContents(),
    ["42.50% (1 of 3 seeds)", "94.57% (2 of 3 seeds)"]);
  assert.deepEqual(await page.locator("#transfer .rate").allTextContents(),
    ["97.01%", "99.28%", "86.72%", "89.39%", "86.85%", "92.71%"]);
  const pilot = page.locator('#encoders a[href="index.html#wall-shared/pilot"]');
  assert(await pilot.isHidden());
  await page.locator("#isolation summary").click();
  await pilot.click();
  await page.locator('#cohorts a[aria-current][href="#wall-shared/pilot"]').waitFor();
  await checkSection("Experiments");
  await nav.getByText("Findings", {exact:true}).click();
  await checkSection("Findings");
  await nav.getByText("Experiments", {exact:true}).click();
  await checkSection("Experiments");
  assert.equal(await list.locator("a[aria-current]").count(), 1);
  await page.goto(new URL("index.html#thesis/protocol", page.url()).href);
  await page.locator('#thesis-sections [data-section="protocol"][aria-pressed=true]').waitFor();
  await checkSection("Experiments");
  const thesis = list.locator('a[href="#thesis"][aria-current]');
  assert(await thesis.isVisible());
  await page.locator("#research-link").click();
  await page.locator("#research-page").waitFor();
  assert.deepEqual(await nav.getByRole("link").allInnerTexts(), links);
  assert(await list.isHidden());
  await page.setViewportSize({width:1280, height:800});
  await nav.getByText("Compare runs", {exact:true}).click();
  await checkSection("Compare runs");
}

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
  const wall = await page.evaluate(() => window.runCatalogue.runs.filter(r => r.benchmark_id === "SwarmBots-POWallMedium-v0"));
  assert.equal(await page.locator("#list .method-link").count(), new Set(wall.map(r => r.config)).size);
  assert.equal(await page.locator("#list label .method-link").count(), 0);
  for (const [term, count] of [["seed 42", wall.filter(r => r.seed === 42).length],
    ["0.99", wall.filter(r => r.gamma === 0.99).length], ["tmasac γ=0.99 43 discount", 1], ["pilot", 3]]) {
    await page.locator("#query").fill(term);
    assert.equal(await page.locator("#list [data-run]").count(), count);
  }
  await page.locator("#query").clear();
  await click("filter");
  await study.selectOption("Isolation penalty");
  const penalty = page.getByLabel(/^Isolation penalty/);
  await penalty.selectOption("-0.003");
  assert.equal(await page.locator("#list [data-run]").count(),
    wall.filter(r => r.scenario_overrides.units_without_connections_reward_weight === -0.003).length);
  await penalty.selectOption("");
  await study.selectOption("PO Wall methods");
  assert.equal(await page.locator("#list [data-run]").count(), 24);
  await study.selectOption("Discount study");
  assert.equal(await page.locator("#list [data-run]").count(), 6);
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
  await checkNavigation(page);
  await checkMethods(page);
  await checkWallStudies(page);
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
