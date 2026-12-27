"use strict";

const $ = id => document.getElementById(id);
const fmt = value => value.toLocaleString("en-US");
const esc = value => String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;").replaceAll('"', "&quot;");
const average = values => values.reduce((a, b) => a + b, 0) / values.length;
const sd = values => Math.sqrt(average(values.map(v => (v - average(values)) ** 2)));
const millions = n => fmt(n / 1e6) + "M";
const color = i => "var(--seed" + i + ")";
const wallId = "SwarmBots-WallMixed-v0";
const shortLabels = {
  [wallId]: "Wall",
  "SwarmBots-FindOpening-v0": "Opening",
  "SwarmBots-PayloadGoalSequence-v0": "Payload",
  "SwarmBots-POWallMedium-v0": "PO wall"
};
let study, task, row, metric = 1, mode = "deterministic";

const utcDate = new Intl.DateTimeFormat("en-GB", {
  day:"numeric", month:"short", year:"numeric", timeZone:"UTC"
});
const dateRange = s => utcDate.formatRange(new Date(s.first_date), new Date(s.last_date));

function renderHistory() {
  const {reference, reviewed_on, changes} = study.history;
  const [revision, patch] = study.source_revision.split("+");
  const link = "https://github.com/brn-dev/swarmbots/commit/" + encodeURIComponent(revision);
  $("provenance").innerHTML =
    '<span title="' + (study.transfer ? 'Evaluation dates, UTC' : 'First recorded training window through final evaluation, UTC') + '">' + dateRange(study) +
    '</span><span>SwarmBots ' + esc(study.source_version) + ' snapshot</span><span>' +
    (patch ? "Based on " : "") + '<a href="' + link + '">' + esc(revision.slice(0, 8)) +
    '</a>' + (patch ? ' + local changes' : '') + '</span>';
  $("highlights").textContent = changes.map(change => change.title).join("  ·  ") ||
    "No differences recorded for these tasks";
  const sections = changes.map(change => {
    const tasks = change.tasks.map(id => study.tasks[id][0]).join(" and ");
    return [change.title + (tasks ? " · " + tasks : ""), change.detail];
  });
  sections.push(["Scope of comparison", study.comparison]);
  $("differences").innerHTML = sections.map(([title, detail]) =>
    "<section><h3>" + esc(title) + "</h3><p>" + esc(detail) + "</p></section>").join("");
  $("reference").textContent = reference;
  $("reviewed").textContent = "Reviewed " + utcDate.format(new Date(reviewed_on));
}

const newestFirstStudies = [...studies].sort((a, b) =>
  b.first_date.localeCompare(a.first_date) || b.last_date.localeCompare(a.last_date));

function initStudyNavigation() {
  const strip = $("study-strip"), list = $("study-list");
  const newer = $("newer-study"), older = $("older-study");
  list.innerHTML = newestFirstStudies.map(s => {
    const date = s.archive_date ? "Sep 2026 · Pre-alpha" : dateRange(s);
    return '<a href="#' + s.key + '" title="' + esc(s.name + " · " + date) + '"><span>' +
      esc(s.name) + '</span><small>' + esc(date) + '</small></a>';
  }).join("");

  function updateButtons() {
    newer.disabled = list.scrollLeft <= 1;
    older.disabled = list.scrollLeft + list.clientWidth >= list.scrollWidth - 1;
  }
  function move(direction) {
    list.scrollBy({
      left: direction * list.firstElementChild.getBoundingClientRect().width,
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth"
    });
  }
  newer.addEventListener("click", () => move(-1));
  older.addEventListener("click", () => move(1));
  list.addEventListener("scroll", updateButtons);
  list.addEventListener("focusin", event => revealStudy(event.target.closest("a")));
  new ResizeObserver(() => {
    if (!strip.clientWidth) return;
    const minWidth = matchMedia("(max-width:560px)").matches ? 110 : 150;
    const count = newestFirstStudies.length;
    const fits = count <= 4 && strip.clientWidth >= count * minWidth + 1;
    newer.hidden = older.hidden = fits;
    const visible = fits ? count : Math.max(1, Math.min(4, Math.floor(list.clientWidth / minWidth)));
    list.style.setProperty("--visible", visible);
    revealStudy(list.querySelector("[aria-current]"));
    updateButtons();
  }).observe(strip);
}

function revealStudy(tab) {
  if (!tab) return;
  const list = $("study-list");
  const end = tab.offsetLeft + tab.offsetWidth;
  if (tab.offsetLeft < list.scrollLeft) list.scrollLeft = tab.offsetLeft;
  else if (end > list.scrollLeft + list.clientWidth) list.scrollLeft = end - list.clientWidth;
}

function showPage() {
  const timeline = location.hash === "#timeline";
  const [route, section] = location.hash.split("/");
  const research = route === "#research";
  const selected = studies.find(item => "#" + item.key === route) ?? newestFirstStudies[0];
  const active = timeline || research ? route : "#" + selected.key;
  const experiments = !timeline && !research;
  $("studies").hidden = !experiments;
  for (const tab of document.querySelectorAll("header nav a, #study-list a, #research-link")) {
    const current = tab === $("experiments-link") ? experiments : tab.hash === active;
    if (current) {
      tab.setAttribute("aria-current", "page");
      if (tab.parentElement === $("study-list")) revealStudy(tab);
    } else tab.removeAttribute("aria-current");
  }
  $("experiment").hidden = !experiments || active === "#thesis";
  $("thesis").hidden = active !== "#thesis";
  $("research-page").hidden = !research;
  $("chronology").hidden = !timeline;
  window.scrollTo(0, 0);
  if (research) {
    showResearchNote(section);
    if (document.activeElement === $("research-link")) $("research-title").focus({preventScroll:true});
    return;
  }
  document.title = (timeline ? "Benchmark timeline" : selected.title) + " · SwarmBots";
  if (timeline) {
    showTimeline();
    return;
  }
  if (active === "#thesis") {
    showThesis(selected, section);
    return;
  }
  if (study === selected) {
    if (study.transfer) drawTransferPlot();
    return;
  }
  study = selected;
  const transfer = Boolean(study.transfer);
  row = study.rows?.at(study.key === "mini" ? -1 : 0);
  task = Object.keys(study.tasks)[0];
  $("title").textContent = study.title;
  $("subtitle").textContent = study.description;
  if (study.variant) {
    $("subtitle").insertAdjacentHTML("beforeend", " " + methodLink(study.variant, "Model architecture ↗"));
  }
  $("csv").href = study.key + ".csv";
  $("raw").href = study.key + ".zip";
  $("height").hidden = !study.tasks[wallId];
  $("training").hidden = $("mode").hidden = transfer;
  $("size-study").hidden = $("size-tasks").hidden = !transfer;
  renderHistory();
  if (transfer) {
    showTransfer();
    return;
  }
  const count = study.seeds.length * study.rows.length * Object.keys(study.tasks).length;
  $("runs").textContent = count + " runs · " + millions(study.total_timesteps) + " steps per run (target)";
  $("hint").textContent = "Select a score to view training curves and results by seed." +
    (study.variant ? "" : " Method names link to current architectures.") +
    (study.architecture_note ? " " + study.architecture_note : "");
  renderNotes();
  renderMatrix();
}

function score(run, key) {
  return run.scores[mode][key === wallId ? $("wall").value : "default"];
}

function valueLabel(value) {
  return value.toFixed(2) + (metric ? "%" : "");
}

const scoreColors = [[241,247,247], [146,220,215], [0,105,99]];
document.documentElement.style.setProperty("--score-colors", scoreColors.map(rgb => "rgb(" + rgb.join(",") + ")").join(","));

function shade(fraction) {
  const start = fraction < 0.5 ? 0 : 1;
  const rgb = scoreColors[start].map((c, i) => Math.round(c + (scoreColors[start+1][i] - c) * (fraction*2 - start)));
  // Choose the higher contrast text color from the rendered sRGB background.
  const [r, g, b] = rgb.map(channel => {
    const c = channel / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  const luminance = 0.2126*r + 0.7152*g + 0.0722*b;
  return "background:rgb(" + rgb.join(",") + ");color:" + (luminance < 0.179 ? "white" : "black");
}

function renderMatrix() {
  const tasks = Object.keys(study.tasks);
  const single = tasks.length === 1;
  const columns = tasks.map(key => {
    const values = study.rows.map(r => r.cells[key].map(run => score(run, key)[metric]));
    const means = values.map(average);
    const min = Math.min(...means), max = Math.max(...means);
    return means.map((mean, i) => {
      const t = metric ? mean / 100 : (mean - min) / (max - min || 1);
      return {mean, spread: sd(values[i]), t};
    });
  });
  const headers = tasks.map(key => {
    const [label, subtitle, note] = study.tasks[key];
    const context = key === wallId ? $("wall").selectedOptions[0].textContent : subtitle;
    return '<th scope="col" title="' + esc(note) + '"><span>' + esc(label) + '<small>' + esc(context) +
      '</small></span><b>' + esc(shortLabels[key] ?? label) + '</b></th>';
  });
  if (single) headers.unshift(...study.seeds.map(s => '<th scope="col">Seed ' + s + '</th>'));
  $("scores").innerHTML = '<thead><tr><th scope="col">' + (study.variant ? "Setting" : "Method") + '</th>' + headers.join("") +
    '</tr></thead><tbody>' + study.rows.map((r, i) => {
      const cells = tasks.map((key, j) => {
        const {mean, spread, t} = columns[j][i];
        const description = r.label + ", " + study.tasks[key][0] + ", " + valueLabel(mean) +
          ", standard deviation " + spread.toFixed(2) + (metric ? " percentage points" : "");
        return '<td><button class="tile" data-row="' + i + '" data-task="' + esc(key) +
          '" aria-pressed="' + (row === r && task === key) + '" aria-label="' + esc(description) +
          '" style="' + shade(t) + '">' + valueLabel(mean) + '<span>± ' +
          spread.toFixed(2) + '</span></button></td>';
      });
      if (single) cells.unshift(...r.cells[task].map(run =>
        '<td class="seed-value">' + valueLabel(score(run, task)[metric]) + '</td>'));
      const label = study.variant ? esc(r.label) : methodLink(r.variant, r.label);
      return '<tr><th scope="row" title="' + esc(r.variant) + '">' + label +
        '</th>' + cells.join("") + '</tr>';
    }).join("") + '</tbody>';
  $("scale").innerHTML = (metric ? "0%" : "Low") + '<span class="ramp"></span>' +
    (metric ? "100%" : "High within task");
  $("comparison").hidden = !single;
  if (single) {
    $("compare-label").textContent = "Mean training " + (metric ? "success" : "return") + " across seeds";
    $("compare-legend").innerHTML = study.rows.map((r,i) =>
      '<span><i class="dot" style="background:' + color(i) + '"></i>' + esc(r.label) + '</span>').join("");
    renderChart(true);
  }
  renderDetail();
}

function renderDetail() {
  const runs = row.cells[task];
  const params = new URLSearchParams({task, runs:runs.map(r => r.fingerprint.slice(0,16)).join(",")});
  if (!metric) params.set("metric", "return");
  if (task === wallId) params.set("case", $("wall").value);
  $("compare-selected").href = "compare.html#" + params;
  const values = runs.map(run => score(run, task)[metric]);
  const wall = task === wallId;
  const label = study.tasks[task][0] + (wall ? " · " + $("wall").selectedOptions[0].textContent : "");
  const episodes = wall && $("wall").value === "pooled" ? 2560 : 1280;
  $("selection").innerHTML = '<p class="eyebrow">' + esc(label) + '</p><h2>' + esc(row.label) +
    '</h2><p class="big">' + valueLabel(average(values)) + '<small> ± ' + sd(values).toFixed(2) +
    (metric ? ' pp' : '') + '</small></p><p class="chart-note">' +
    fmt(episodes) + ' ' + mode + ' episodes per policy</p>';
  $("chart-label").textContent = metric ? "Training success" : "Training return";
  $("step").textContent = millions(study.window_steps) + "-step bins";
  $("chart-note").textContent = "The curves summarize training episodes" + (wall ? " at both wall heights" : "") +
    ". The evaluation settings apply only to the final scores.";
  $("seeds").innerHTML =
    '<table aria-label="Final evaluation by training seed"><thead><tr><th>Training seed</th>' +
    '<th>Success</th><th>Return</th></tr></thead><tbody>' + runs.map((run, i) => {
      const [ret, success] = score(run, task);
      return '<tr><td><span class="dot" style="background:' + color(i) + '"></span>' + run.seed +
        '</td><td>' + success.toFixed(2) + '%</td><td>' + ret.toFixed(2) + '</td></tr>';
    }).join("") + '</tbody></table>';
  renderChart();
}

function renderChart(compare = false) {
  const target = $(compare ? "compare-plot" : "chart");
  if (!target.clientWidth) return;
  const runs = compare ? study.rows.map(r => {
    const seeds = r.cells[task];
    const curve = seeds[0].curve.map((_, k) => seeds.every(s => s.curve[k]) ?
      [0,1].map(m => average(seeds.map(s => s.curve[k][m]))) : null);
    return {curve, seed:r.label};
  }) : row.cells[task];
  drawTrainingPlot(target, $(compare ? "compare-label" : "chart-label").textContent, runs, metric,
    study.window_steps, study.total_timesteps);
}

function drawTrainingPlot(target, label, runs, metric, stepSize, total, band = null) {
  const width = target.clientWidth;
  if (!width) return;
  const height = band ? 225 : 172, left = 39, right = width - 18, bottom = height - 23;
  const points = runs.flatMap(r => r.curve.filter(Boolean).map(pair => pair[metric]));
  if (band) points.push(...band.flat());
  if (!points.length) {
    target.textContent = "No recorded training windows.";
    return;
  }
  const low = metric ? 0 : Math.floor(Math.min(0, ...points));
  const high = metric ? 100 : Math.ceil(Math.max(1, ...points));
  const count = runs[0].curve.length;
  const x = t => left + (right-left)*t;
  const y = v => bottom - (bottom-10) * (v-low)/(high-low);
  const grid = [0,.25,.5,.75,1].map(t => {
    const val = low + (high-low)*t;
    const label = metric ? val + "%" : String(+val.toFixed(2));
    return '<line x1="' + left + '" x2="' + right + '" y1="' + y(val) + '" y2="' + y(val) +
      '" stroke="#e0e7e5"/><text text-anchor="end" x="' + (left-6) + '" y="' + (y(val)+4) +
      '">' + label + '</text><text x="' + x(t) + '" y="' + (height-3) + '" text-anchor="middle">' +
      (t === 0 ? 0 : millions(total * t)) + '</text>';
  });
  if (band) {
    const edge = i => band.map((p,k) => x((k+1)/count) + "," + y(p[i]));
    const polygon = [...edge(0), ...edge(1).reverse()].join(" ");
    grid.push('<polygon points="' + polygon + '" fill="var(--seed0)" opacity=".15"/>');
  }
  const paths = runs.map((run, i) => {
    const d = run.curve.map((point, k) => point ?
      (run.curve[k-1] ? "L" : "M") + x((k+1)/count) + " " + y(point[metric]) : "").join("");
    return '<path d="' + d + '" fill="none" stroke="' + color(i) +
      '" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>';
  });
  target.innerHTML = '<svg width="' + width + '" height="' + height + '" aria-hidden="true">' +
    grid.join("") + paths.join("") +
    '<line class="guide" stroke="#51646a" stroke-dasharray="3,3" y1="8" y2="' + bottom +
    '" visibility="hidden"/></svg><div class="tip" hidden></div>';
  target.tabIndex = 0;
  target.setAttribute("role", "slider");
  target.setAttribute("aria-label", label + " by training step");
  target.setAttribute("aria-valuemin", "1");
  target.setAttribute("aria-valuemax", count);
  const tip = target.querySelector(".tip");
  const guide = target.querySelector(".guide");
  let k = count - 1;
  function show(index) {
    k = Math.min(count-1, Math.max(0, index));
    const text = [millions((k+1)*stepSize) + " steps", ...runs.map(run =>
      run.seed + " · " + (run.curve[k] ? run.curve[k][metric].toFixed(2) + (metric ? "%" : "") : "—") +
      (run.spread ? " ± " + run.spread[k].toFixed(2) : ""))];
    target.setAttribute("aria-valuenow", k+1);
    target.setAttribute("aria-valuetext", text.join(", "));
    const pixel = x((k+1)/count);
    guide.setAttribute("x1", pixel);
    guide.setAttribute("x2", pixel);
    guide.setAttribute("visibility", "visible");
    tip.innerHTML = text.map(esc).join("<br>");
    tip.hidden = false;
    tip.style.left = (pixel > width * .55 ? pixel - tip.offsetWidth - 8 : pixel + 8) + "px";
  }
  function hide() {
    tip.hidden = true;
    guide.setAttribute("visibility", "hidden");
  }
  target.onpointermove = target.onpointerdown = event =>
    show(Math.round((event.clientX-target.getBoundingClientRect().left-left)/(right-left)*count)-1);
  target.onfocus = () => show(k);
  target.onpointerleave = target.onblur = hide;
  target.onkeydown = event => {
    const options = {ArrowLeft:k-1, ArrowDown:k-1, ArrowUp:k+1, ArrowRight:k+1, Home:0, End:count-1};
    if (event.key === "Escape") hide();
    if (event.key in options) {
      event.preventDefault();
      show(options[event.key]);
    }
  };
  show(k);
  hide();
}

function renderNotes() {
  const models = [...new Set(study.rows.map(r => r.model))].join(", ");
  const gammas = [...new Set(study.rows.map(r => r.gamma))].join(", ");
  const setup = [
    ["Training", "Training used the " + models + " configuration with γ = " + gammas + ", seeds " + study.seeds.join(", ") +
      ", " + fmt(study.num_envs) + " parallel environments and a " + millions(study.total_timesteps) +
      "-step target per run. The final batch may exceed the target. Training curves group windows by their final step and weight them by episode count. Windows ending after the target are excluded."],
    ["Evaluation", "Evaluation used seeds 1000–1004. For each combination of final checkpoint, action mode, test case and seed, the sample included the first episode from each of 256 parallel environments. Scores are means and population standard deviations across training seeds. Standard deviations of success rates are expressed in percentage points. Return scales differ by task."],
    ...Object.entries(study.tasks).map(([id, [label, _, note]]) =>
      [label + " · " + study.settings[id].maturity, note + " The episode limit was " +
      fmt(study.settings[id].episode_length) + " steps."]),
    ["Source snapshot", (study.version_note ?? ("The source declares version " + study.source_version + ".")) + " " +
      (study.source_version !== study.runtime.packages.swarmbots ?
        "The installed distribution reported " + study.runtime.packages.swarmbots +
        ". " : "") +
      "Source revision " + study.source_revision + ". Source SHA-256 " + study.source_sha256 +
      ". The ZIP includes checkpoint hashes and scenario settings."],
    ["Computing environment", study.runtime.gpu + " · CUDA " + study.runtime.cuda_runtime +
      " · driver " + study.driver + " · PyTorch " + study.runtime.packages.torch +
      " · MuJoCo " + study.runtime.packages.mujoco + (study.mps ? " · NVIDIA MPS" : "")]
  ];
  $("notes").innerHTML = setup.map(([title, note]) => '<div><h3>' + esc(title) + '</h3><p>' +
    esc(note) + '</p></div>').join("");
}

$("scores").addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button) return;
  row = study.rows[button.dataset.row];
  task = button.dataset.task;
  $("scores").querySelector('[aria-pressed="true"]').setAttribute("aria-pressed", false);
  button.setAttribute("aria-pressed", true);
  renderDetail();
  if (matchMedia("(max-width: 1040px)").matches) $("selection").scrollIntoView({block:"center"});
});
for (const name of ["mode", "metric"]) {
  $(name).addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    if (name === "metric") metric = Number(button.dataset.value);
    else mode = button.dataset.value;
    for (const b of $(name).children) b.setAttribute("aria-pressed", b === button);
    if (study.transfer) renderTransfer();
    else renderMatrix();
  });
}
$("wall").addEventListener("change", renderMatrix);
window.addEventListener("hashchange", showPage);
initStudyNavigation();
showPage();
new ResizeObserver(() => renderChart()).observe($("chart"));
new ResizeObserver(() => renderChart(true)).observe($("compare-plot"));
new ResizeObserver(drawTransferPlot).observe($("size-plot"));
