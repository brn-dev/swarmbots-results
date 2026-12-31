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
let study, task, row, metric = 1, mode = "deterministic", connectivity = false;

const utcDate = new Intl.DateTimeFormat("en-GB", {
  day:"numeric", month:"short", year:"numeric", timeZone:"UTC"
});
const dateRange = s => s.ongoing ? utcDate.format(new Date(s.first_date)) + " – present" :
  utcDate.formatRange(new Date(s.first_date), new Date(s.last_date));
const weightLabel = key => String(key).replace("-", "−");
const columnKeys = s => s.sweep ? s.sweep.values.map(String) : Object.keys(s.tasks);
const benchmarkId = key => study.sweep ? Object.keys(study.tasks)[0] : key;

function modelGroup(source, pilot) {
  const rows = source.rows.filter(r => (r.model === source.pilot.model) === pilot);
  const seeds = pilot ? source.pilot.seeds : source.seeds;
  const runs = rows.flatMap(r => Object.values(r.cells).flat());
  const completed = runs.length;
  const planned = rows.length * seeds.length * columnKeys(source).length;
  return {...source, rows, seeds, completed, planned, pilotSelected:pilot,
    first_date:runs.map(r => r.first_date).sort()[0] ?? source.first_date,
    last_date:runs.map(r => r.last_date).sort().at(-1) ?? source.last_date};
}

function showCohorts(source, section) {
  const nav = $("cohorts");
  nav.hidden = !source.pilot;
  if (!source.pilot) return source;
  const groups = [modelGroup(source, false), modelGroup(source, true)];
  const active = section === "pilot" ? 1 : 0;
  nav.innerHTML = groups.map((group, i) => {
    const size = group.rows[0].model.split(" ")[0].replace("-2L", "");
    const count = group.seeds.length;
    return '<a href="#' + source.key + (i ? '/pilot' : '') + '"' +
      (active === i ? ' aria-current="page"' : '') + '>' + esc(size) + (i ? ' pilot' : '') +
      ' · ' + count + (count === 1 ? ' seed' : ' seeds') + '</a>';
  }).join("");
  return groups[active];
}

function renderHistory() {
  const {reference, reviewed_on, changes} = study.history;
  const [revision, patch] = study.source_revision.split("+");
  const commit = study.base_commit || revision;
  const learners = Object.entries(study.learner_commits ?? {}).map(([variant, id]) =>
    '<span>' + esc(study.method_labels[variant]) + ' learner ' + commitLink(id) + '</span>').join("");
  const updated = study.ongoing ? '<span>Updated ' + utcDate.format(new Date(study.last_date)) + '</span>' : "";
  const period = study.reuse ? "Dates of the new runs, UTC" : study.ongoing ? "Training began, UTC" : study.transfer ? "Evaluation dates, UTC" :
    "First recorded training window through final evaluation, UTC";
  $("history-label").textContent = study.modification ? "Study modifications" : "Changes since this snapshot";
  $("provenance").innerHTML =
    '<span title="' + period + '">' + dateRange(study) + '</span>' + updated +
    '<span>SwarmBots ' + esc(study.source_version) + (study.base_commit ? ' experimental' : ' snapshot') + '</span><span>' +
    (patch || study.base_commit ? "Based on " : "") + commitLink(commit) +
    (patch || study.base_commit ? ' + local changes' : '') + '</span>' + learners +
    (study.environment_commit ? '<span>Wall implementation ' + commitLink(study.environment_commit) + '</span>' : '');
  $("highlights").textContent = [study.modification, ...changes.map(change => change.title)].filter(Boolean).join("  ·  ") ||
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

const newestFirstStudies = studies.filter(s => !s.archived).sort((a, b) =>
  b.first_date.localeCompare(a.first_date) || b.last_date.localeCompare(a.last_date));

function initStudyNavigation() {
  const strip = $("study-strip"), list = $("study-list");
  const newer = $("newer-study"), older = $("older-study");
  list.innerHTML = newestFirstStudies.map(s => {
    const date = s.archive_date ? "Sep 2026 · Pre-alpha" : dateRange(s);
    const note = s.ongoing ? '<span class="ongoing">Ongoing</span>' : '';
    return '<a href="#' + s.key + '" title="' + esc(s.name + " · " + date) + '"><span>' +
      esc(s.name) + '</span><small>' + (s.ongoing ? note + ' ' + esc(utcDate.format(new Date(s.first_date))) : esc(date)) + '</small></a>';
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
  study = showCohorts(selected, section);
  const transfer = Boolean(study.transfer);
  connectivity = false;
  row = study.rows?.find(r => Object.values(r.cells).some(runs => runs.length));
  if (study.key === "mini" || study.key === "wall-methods") row = study.rows.at(-1);
  task = row ? columnKeys(study).find(key => row.cells[key].length) : Object.keys(study.tasks)[0];
  if (study.sweep && row.cells[study.sweep.focus]?.length) task = String(study.sweep.focus);
  $("progress").hidden = !study.ongoing;
  if (study.ongoing) {
    const progress = $("progress").querySelector("progress");
    progress.max = study.planned;
    progress.value = study.completed;
    $("progress-count").textContent = study.completed + " of " + study.planned + " runs complete";
  }
  $("study-status").textContent = study.archived ? "Archived study" : "Preliminary results";
  const followUp = studies.find(s => s.key === study.follow_up);
  $("follow-up").hidden = !followUp;
  if (followUp) {
    $("follow-up").href = "#" + followUp.key;
    $("follow-up").textContent = "Follow-up · " + followUp.name + " →";
  }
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
  $("matrix-heading").textContent = study.pilotSelected ? "Pilot evaluation" :
    study.sweep ? study.sweep.label + " weight" : "Final evaluation";
  const reuse = study.reuse;
  const count = reuse ? (study.completed - reuse.count) + " new + " + reuse.count + " reused" : study.completed + " runs";
  $("runs").textContent = (study.ongoing ? "" : count + " · ") + millions(study.total_timesteps) + " steps per run";
  $("reuse-note").hidden = !reuse;
  if (reuse) {
    const origin = studies.find(s => s.key === reuse.study);
    const method = study.rows.find(r => r.variant === reuse.variant && r.gamma === reuse.gamma);
    $("reuse-note").innerHTML = '* ' + esc(method.label) + ' scores and curves are from the ' +
      '<a href="#' + esc(origin.key) + '">' + esc(origin.name) + '</a> (γ = ' + reuse.gamma + ', ' +
      esc(dateRange(reuse)) + ').';
  }
  $("statistic").textContent = study.seeds.length === 1 ? "Single training seed" :
    "Mean ± SD across " + (study.ongoing ? "available" : study.seeds.length) + " training seeds";
  $("finding").hidden = !study.observation;
  if (study.observation) {
    $("finding").querySelector("p").textContent = study.observation;
    $("compare-study").href = "compare.html#" + new URLSearchParams({task:benchmarkId(task), study:study.key});
  }
  $("hint").textContent = "Selecting a score displays the training curves and results by seed." +
    (study.variant ? "" : " Method names link to descriptions of the current architectures.") +
    (study.architecture_note ? " " + study.architecture_note : "");
  if (study.ongoing) $("hint").textContent = "The study includes " + study.seeds.length +
    " planned training seeds per configuration. Selecting a score shows the completed runs. Pending configurations have no final scores yet.";
  if (study.pilotSelected) $("hint").textContent = "The pilot used seed " + study.seeds.join(", ") +
    ". One run per method cannot establish how model size affects performance.";
  if (study.pilot) $("hint").textContent += " The CSV and ZIP include both model sizes.";
  renderNotes();
  renderMatrix();
}

function score(run, key) {
  return run.scores[mode][benchmarkId(key) === wallId ? $("wall").value : "default"];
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
  const tasks = columnKeys(study);
  const single = !study.sweep && tasks.length === 1;
  const showSeeds = single && study.seeds.length > 1;
  const columns = tasks.map(key => study.rows.map(r => {
    const values = r.cells[key].map(run => score(run, key)[metric]);
    return values.length ? {mean:average(values), spread:sd(values), n:values.length} : null;
  }));
  for (const column of columns) {
    const means = (study.sweep ? columns.flat() : column).filter(Boolean).map(cell => cell.mean);
    if (!means.length) continue;
    const min = Math.min(...means), max = Math.max(...means);
    for (const cell of column) {
      if (cell) cell.t = metric ? cell.mean / 100 : (cell.mean - min) / (max - min || 1);
    }
  }
  $("scores").classList.toggle("sweep", Boolean(study.sweep));
  const headers = tasks.map(key => {
    if (study.sweep) return '<th scope="col">' + esc(weightLabel(key)) + '</th>';
    const [label, subtitle, note] = study.tasks[key];
    const context = key === wallId ? $("wall").selectedOptions[0].textContent : subtitle;
    return '<th scope="col" title="' + esc(note) + '"><span>' + esc(label) + '<small>' + esc(context) +
      '</small></span><b>' + esc(shortLabels[key] ?? label) + '</b></th>';
  });
  if (showSeeds) headers.unshift(...study.seeds.map(s => '<th scope="col">Seed ' + s + '</th>'));
  const rowHeader = study.row_heading || (study.variant ? "Setting" : "Method");
  $("scores").setAttribute("aria-label", $("matrix-heading").textContent + " · " + study.title);
  $("scores").innerHTML = '<thead><tr><th scope="col">' + esc(rowHeader) + '</th>' + headers.join("") +
    '</tr></thead><tbody>' + study.rows.map((r, i) => {
      const cells = tasks.map((key, j) => {
        if (!columns[j][i]) return '<td class="pending">Pending</td>';
        const {mean, spread, t, n} = columns[j][i];
        const condition = study.sweep ? study.sweep.label + " " + weightLabel(key) : study.tasks[key][0];
        const description = r.label + ", " + condition + ", " + valueLabel(mean) +
          (n > 1 ? ", standard deviation " + spread.toFixed(2) + (metric ? " percentage points" : "") : "") +
          ", " + n + " of " + study.seeds.length + " seeds";
        const count = n < study.seeds.length ? '<span class="partial">' + n + '/' + study.seeds.length + ' seeds</span>' : "";
        return '<td><button class="tile" data-row="' + i + '" data-task="' + esc(key) +
          '" aria-pressed="' + (row === r && task === key) + '" aria-label="' + esc(description) +
          '" style="' + shade(t) + '">' + valueLabel(mean) +
          (n > 1 ? '<span>± ' + spread.toFixed(2) + '</span>' : '') + count + '</button></td>';
      });
      if (showSeeds) cells.unshift(...study.seeds.map(seed => {
        const run = r.cells[task].find(item => item.seed === seed);
        return run ? '<td class="seed-value">' + valueLabel(score(run, task)[metric]) + '</td>' : '<td class="pending">Pending</td>';
      }));
      const reused = study.reuse?.variant === r.variant && study.reuse.gamma === r.gamma;
      const label = study.variant ? esc(r.label) : methodLink(r.variant, r.label);
      return '<tr><th scope="row" title="' + esc(r.variant) + '">' + label +
        (reused ? '<sup aria-describedby="reuse-note">*</sup>' : '') + '</th>' + cells.join("") + '</tr>';
    }).join("") + '</tbody>';
  $("scale").innerHTML = (metric ? "0%" : "Low") + '<span class="ramp"></span>' +
    (metric ? "100%" : "High within task");
  const available = study.rows.filter(r => r.cells[task].length);
  $("comparison").hidden = !single || available.length < 2;
  if (!$("comparison").hidden) {
    $("compare-label").textContent = (showSeeds ? "Mean training " : "Training ") + (metric ? "success" : "return") +
      (showSeeds ? " across seeds" : " · seed " + study.seeds[0]);
    $("compare-legend").innerHTML = available.map((r,i) =>
      '<span><i class="dot" style="background:' + color(i) + '"></i>' + esc(r.label) + '</span>').join("");
    renderChart(true);
  }
  renderDetail();
}

function renderDetail() {
  const runs = row.cells[task];
  const params = new URLSearchParams({task:benchmarkId(task), runs:runs.map(r => r.fingerprint.slice(0,16)).join(",")});
  if (!metric) params.set("metric", "return");
  if (task === wallId) params.set("case", $("wall").value);
  $("compare-selected").href = "compare.html#" + params;
  const values = runs.map(run => score(run, task)[metric]);
  const wall = task === wallId;
  const label = study.sweep ? study.sweep.label + " " + weightLabel(task) :
    study.tasks[task][0] + (wall ? " · " + $("wall").selectedOptions[0].textContent : "");
  const episodes = wall && $("wall").value === "pooled" ? 2560 : 1280;
  $("selection").innerHTML = '<p class="eyebrow">' + esc(label) + '</p><h2>' + esc(row.label) +
    '</h2><p class="big">' + valueLabel(average(values)) + (values.length > 1 ?
      '<small> ± ' + sd(values).toFixed(2) + (metric ? ' pp' : '') + '</small>' : '') + '</p><p class="chart-note">' +
    fmt(episodes) + ' ' + mode + ' episodes per policy</p>';
  const picker = $("training-metric");
  picker.hidden = !runs.every(run => run.connected_fraction);
  if (picker.hidden) connectivity = false;
  $("chart-label").hidden = !picker.hidden;
  $("chart-label").textContent = connectivity ? "Training connectivity" : metric ? "Training success" : "Training return";
  picker.firstElementChild.textContent = metric ? "Training success" : "Training return";
  for (const b of picker.children) b.setAttribute("aria-pressed", (b.dataset.value === "connectivity") === connectivity);
  $("step").textContent = millions(study.window_steps) + "-step bins";
  $("chart-note").textContent = connectivity ? "Connectivity is the mean percentage of robots with at least one active connection during training." :
    study.sweep ? (metric ? "Training episodes include exploratory actions. The selected action mode applies only to the final evaluation." :
      "Training returns include the isolation penalty. The final evaluation excludes it.") :
    "The curves summarize training episodes" + (wall ? " at both wall heights" : "") + ". The evaluation settings apply only to the final scores.";
  $("seeds").innerHTML =
    '<table aria-label="Final evaluation by training seed"><thead><tr><th>Training seed</th>' +
    '<th>Success</th><th>Return</th></tr></thead><tbody>' + study.seeds.map((seed, i) => {
      const run = runs.find(r => r.seed === seed);
      if (!run) return '<tr class="missing"><td>' + seed + '</td><td colspan="2">Pending</td></tr>';
      const [ret, success] = score(run, task);
      return '<tr><td><span class="dot" style="background:' + color(i) + '"></span>' + run.seed +
        '</td><td>' + success.toFixed(2) + '%</td><td>' + ret.toFixed(2) + '</td></tr>';
    }).join("") + '</tbody></table>';
  renderChart();
}

function renderChart(compare = false) {
  const target = $(compare ? "compare-plot" : "chart");
  if (!target.clientWidth) return;
  const runs = compare ? study.rows.filter(r => r.cells[task].length).map(r => {
    const seeds = r.cells[task];
    const curve = seeds[0].curve.map((_, k) => seeds.every(s => s.curve[k]) ?
      [0,1].map(m => average(seeds.map(s => s.curve[k][m]))) : null);
    return {curve, seed:r.label};
  }) : row.cells[task].map(r => ({
    seed:r.seed, colorIndex:study.seeds.indexOf(r.seed),
    curve:connectivity ? r.connected_fraction.map(v => v === null ? null : [null, 100*v]) : r.curve
  }));
  drawTrainingPlot(target, $(compare ? "compare-label" : "chart-label").textContent, runs, connectivity && !compare ? 1 : metric,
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
    return '<path d="' + d + '" fill="none" stroke="' + color(run.colorIndex ?? i) +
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
    const offset = pixel > width * .55 ? pixel - tip.offsetWidth - 8 : pixel + 8;
    tip.style.left = Math.max(0, Math.min(offset, width - tip.offsetWidth)) + "px";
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

function sourceNotes() {
  const version = study.version_note ?? ("The source declares version " + study.source_version + ".");
  const installed = study.runtime.packages.swarmbots;
  const note = version + (installed && installed !== study.source_version ?
    " The installed distribution reported " + installed + "." : "");
  if (!study.variant_revisions) {
    return [["Source snapshot", note + " Source revision " + study.source_revision + ". Source SHA-256 " +
      study.source_sha256 + ". The ZIP includes checkpoint hashes and scenario settings."]];
  }
  const notes = [["Source snapshots", note + " The ZIP includes checkpoint hashes and scenario settings."]];
  for (const revision of new Set(Object.values(study.variant_revisions))) {
    const methods = Object.keys(study.variant_revisions)
      .filter(id => study.variant_revisions[id] === revision)
      .map(id => study.method_labels[id]);
    const digest = study.source_hashes[revision];
    notes.push([methods.join(", "), "Source revision " + revision +
      (digest ? ". Source SHA-256 " + digest + "." : ". No completed runs yet.")]);
  }
  return notes;
}

function renderNotes() {
  const models = [...new Set(study.rows.map(r => r.model))].join(", ");
  const gammas = [...new Set(study.rows.map(r => r.gamma))].join(", ");
  const setup = [
    ["Training", "Training used " + models + " with γ = " + gammas + ", " +
      (study.seeds.length === 1 ? "seed " : "seeds ") + study.seeds.join(", ") +
      ", " + fmt(study.num_envs) + " parallel environments and a " + millions(study.total_timesteps) +
      "-step target per run. The final batch may exceed this target. The curves group training windows by their final step, weight each window by its episode count and exclude windows that end after the target."],
    ["Evaluation", "The evaluation used seeds 1000–1004. For each final checkpoint, action mode, test case and evaluation seed, the sample included only the first episode from each of 256 parallel environments. " +
      (study.seeds.length > 1 ? "Scores are means across training seeds with completed runs. For two or more seeds, the table also reports the population standard deviation, expressed in percentage points for success rates." : "The pilot used one training seed per method, so the table reports individual checkpoint scores without a standard deviation across seeds.")],
    ...Object.entries(study.tasks).filter(([id]) => study.settings[id]).map(([id, [label, _, note]]) =>
      [label + " · " + study.settings[id].maturity, note + " The episode limit was " +
      fmt(study.settings[id].episode_length) + " steps."]),
    ...(study.protocol ? [[study.sweep?.label ?? "Study design", study.protocol]] : []),
    ...sourceNotes(),
    ...(study.reuse ? [["Reused runs", "The earlier runs used source revision " + study.reuse.source_revision +
      ". Source SHA-256 " + study.reuse.source_sha256 + ". Both downloads include these runs."]] : []),
    ["Computing environment", study.runtime.gpu + " · CUDA " + study.runtime.cuda_runtime +
      " · driver " + study.driver + " · PyTorch " + study.runtime.packages.torch +
      " · MuJoCo " + study.runtime.packages.mujoco + (study.mps ? " · NVIDIA MPS" : "")]
  ];
  $("notes").innerHTML = setup.map(([title, note]) => '<div><h3>' + esc(title) + '</h3><p>' +
    esc(note) + '</p></div>').join("");
}

$("training-metric").addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button) return;
  connectivity = button.dataset.value === "connectivity";
  renderDetail();
});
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
