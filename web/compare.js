"use strict";

(() => {
  const {runs, studies, study_order, tasks, thesis} = window.runCatalogue;
  const $ = id => document.getElementById(id);
  const esc = s => String(s).replaceAll("&", "&amp;").replaceAll('"', "&quot;")
    .replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  const unique = values => [...new Set(values)];
  const fmt = n => n.toLocaleString("en-US");
  const steps = n => n >= 1e6 ? fmt(n / 1e6) + "M" : fmt(n);
  const isolationField = "units_without_connections_reward_weight";
  const penalty = r => r.scenario_overrides[isolationField];
  const model = r => r.model_scale.split(" ")[0];
  const shortMethods = {mat_ind: "MAT-IND separate", mat_ind__shared: "MAT-IND shared"};
  function revision(r) {
    const [base, patch] = r.source_revision.replace(/^snapshot\./, "").split("+worktree.");
    return base.slice(0,8) + (patch ? "+" + patch.slice(0,6) : "");
  }
  const options = pairs => pairs.map(([v, s]) => `<option value="${esc(v)}">${esc(s)}</option>`).join("");
  const swatch = color => `<i style="background:${color}" aria-hidden="true"></i>`;
  const palette = ["#007b73","#bd5d13","#6851be","#2268ae","#b73d67","#5a771c","#9745a2","#96672a","#304959","#0099ab"];
  const colors = new Map();
  function colorFor(id) {
    if (!colors.has(id)) {
      const used = new Set(colors.values());
      colors.set(id, palette.find(c => !used.has(c)) || `hsl(${(colors.size * 137.5) % 360} 62% 40%)`);
    }
    return colors.get(id);
  }

  // Script files also load from a local file URL, where fetch is often blocked.
  const data = new Map(), pending = new Map();
  window.receiveRunData = (id, value) => data.set(id, value);
  function load(id, file) {
    if (data.has(id)) return Promise.resolve();
    if (pending.has(id)) return pending.get(id);
    const script = document.createElement("script");
    const promise = new Promise((resolve, reject) => {
      script.onload = () => data.has(id) ? resolve() : reject(new Error("Missing series"));
      script.onerror = () => reject(new Error("Unavailable data"));
      script.src = file;
      document.head.append(script);
    }).finally(() => {
      pending.delete(id);
      script.remove();
    });
    pending.set(id, promise);
    return promise;
  }

  const groups = new Map();
  const search = new Map();
  const pilotStudies = new Set(runs.filter(r => r.pilot).flatMap(r => r.studies));
  for (const run of runs) {
    if (!groups.has(run.config)) groups.set(run.config, []);
    groups.get(run.config).push(run);
    search.set(run.fingerprint, [run.method, run.variant, shortMethods[run.variant], run.seed, run.gamma, run.model_scale,
      ...run.studies.map(id => studies[id]), run.pilot ? "pilot" : "", revision(run), run.source_revision,
      run.base_commit, run.source_version, run.source_sha256,
      run.fingerprint, run.checkpoint_sha256, run.first_training_date_utc, run.completion_date_utc,
      JSON.stringify(run.scenario_overrides), run.runtime.gpu].join(" ").toLowerCase());
  }
  for (const group of groups.values()) group.sort((a,b) => a.seed - b.seed);
  const byStudy = ([a],[b]) => study_order.indexOf(a.studies[0]) - study_order.indexOf(b.studies[0])
    || a.method.localeCompare(b.method) || a.model_scale.localeCompare(b.model_scale)
    || a.gamma - b.gamma || (penalty(b) ?? 0) - (penalty(a) ?? 0);
  const selected = new Set(), references = new Set();
  const primary = "SwarmBots-POWallMedium-v0";
  let task, available, historical, matching, metric, testCase, generation = 0;
  let loaded = [], series = [];
  const selectedRows = () => available.flat().filter(r => selected.has(r.fingerprint));
  const shortId = run => run.fingerprint.slice(0,16);
  const studyLabel = (r,id = r.studies[0]) => studies[id] + (penalty(r) === undefined ? "" : " " + penalty(r))
    + (r.pilot ? " · Pilot" : "");
  const description = r => `${r.method} · ${model(r)} · γ ${r.gamma} · ${studyLabel(r)}`;
  const studyNames = study_order.map(key => studies[key]);
  const facets = [
    ["Study", r => r.studies.map(k => studies[k]), (a,b) => studyNames.indexOf(a) - studyNames.indexOf(b)],
    ["Method", r => [r.method]],
    ["Model", r => [r.model_scale]], ["Discount γ", r => [String(r.gamma)]],
    ["Seed", r => [String(r.seed)]], ["Revision", r => [revision(r)]],
    ["Isolation penalty", r => penalty(r) === undefined ? [] : [String(penalty(r))], (a,b) => b-a]
  ];

  function setTask(id) {
    task = id;
    $("scenario").value = id;
    available = [...groups.values()].filter(g => g[0].benchmark_id === id).sort(byStudy);
    historical = thesis.filter(r => r.benchmark_id === id);
    selected.clear();
    references.clear();
    colors.clear();
    testCase = "";
    $("query").value = "";
    $("filters").innerHTML = facets.map(([label, values, order], i) => {
      const choices = unique(available.flatMap(group => group.flatMap(values))).sort(order);
      if (!choices.length) return "";
      return `<label>${label}<select data-facet="${i}"><option value="">All</option>${options(choices.map(k => [k,k]))}</select></label>`;
    }).join("");
    $("references").hidden = !historical.length;
    $("references").innerHTML = `<details><summary>Thesis reference curves</summary>
      <p>The thesis data include the mean and standard deviation across runs. Individual training curves are unavailable.</p>${historical.map(r =>
        `<div class="method-row"><label><input type="checkbox" value="${esc(r.method)}"> ${esc(r.method)}</label>
          ${thesisMethodLink(r.method, true)}<small>n = ${r.n}</small></div>`
      ).join("")}</details>`;
  }

  function example() {
    const defaults = available.filter(g => g[0].studies.includes("discount"));
    const pairs = defaults.length ? defaults : available.slice(0,2);
    for (const r of pairs.flat()) selected.add(r.fingerprint);
  }

  function notify(message) {
    $("notice").textContent = message;
    $("notice").hidden = !message;
  }

  function readLink() {
    const params = new URLSearchParams(location.hash.slice(1));
    const requested = params.get("task");
    const fallback = Object.hasOwn(tasks, primary) ? primary : Object.keys(tasks)[0];
    const valid = requested && Object.hasOwn(tasks, requested);
    setTask(valid ? requested : fallback);
    metric = params.get("metric") === "return" ? 0 : 1;
    testCase = params.get("case") || "";
    $("smooth").value = ["3","5","10"].includes(params.get("smooth")) ? params.get("smooth") : "1";
    $("individual").checked = params.has("seeds");
    $("band").checked = !params.has("noBand");
    let missing = Boolean(requested && !valid);
    if (params.has("runs")) {
      const candidates = available.flat();
      for (const id of params.get("runs").split(",").filter(Boolean)) {
        const match = candidates.filter(r => shortId(r) === id || r.fingerprint === id);
        if (match.length === 1) selected.add(match[0].fingerprint);
        else missing = true;
      }
    } else if (params.has("study")) {
      const study = params.get("study");
      for (const run of available.flat()) if (run.studies.includes(study)) selected.add(run.fingerprint);
      if (!selected.size) missing = true;
      if (study === "transfer" && !testCase) testCase = "size-10";
    } else if (!params.has("ref") && !missing) example();
    for (const method of params.getAll("ref")) {
      if (historical.some(r => r.method === method)) references.add(method);
      else missing = true;
    }
    if (references.size) $("references").querySelector("details").open = true;
    notify(missing ? "Some requested runs or references are unavailable for this task." : "");
    refresh();
  }

  function writeLink() {
    const params = new URLSearchParams({task, runs:selectedRows().map(shortId).join(",")});
    for (const ref of references) params.append("ref",ref);
    if (!metric) params.set("metric","return");
    if (testCase) params.set("case",testCase);
    if ($("individual").checked) params.set("seeds","1");
    if (!$("band").checked) params.set("noBand","1");
    if ($("smooth").value !== "1") params.set("smooth",$("smooth").value);
    history.replaceState(null, "", "#" + params);
    $("url").hidden = true;
  }

  function renderList() {
    const terms = $("query").value.trim().toLowerCase().replaceAll("−","-")
      .replace(/(?:\bseed|\bgamma|γ|\bpenalty)\s*[=:]?\s*(?=-?\d)/g,"").split(/\s+/);
    function matchTerm(r,term) {
      if (/^(?:-0?\.\d+|0(?:\.0+)?)$/.test(term)) return penalty(r) === Number(term);
      if (/^\d{1,3}$/.test(term)) return String(r.seed) === term;
      if (/^0?\.\d+$/.test(term)) return r.gamma === Number(term);
      return search.get(r.fingerprint).includes(term);
    }
    const filters = [...$("filters").querySelectorAll("select")].filter(s => s.value);
    const filtered = filters.length || !!terms[0];
    const matches = r => terms.every(t => matchTerm(r,t)) &&
      filters.every(s => facets[s.dataset.facet][1](r).includes(s.value));
    const shown = available.map(g => g.filter(matches)).filter(g => g.length);
    matching = shown.flat();
    $("counts").textContent = `${selected.size} of ${available.flat().length} selected`;
    $("matches").textContent = filtered ? `${matching.length} matching runs` : `${shown.length} configurations`;
    $("all").disabled = matching.every(r => selected.has(r.fingerprint));
    $("all").textContent = filtered ? "Select matches" : "Select all";
    $("reset").hidden = !filtered;
    $("clear").disabled = !selected.size && !references.size;
    $("filter").textContent = filters.length ? "Filters · " + filters.length : "Filters";
    const focus = document.activeElement?.id;
    const top = $("list").scrollTop;
    $("list").innerHTML = shown.map(group => {
      const r = group[0];
      const count = group.filter(v => selected.has(v.fingerprint)).length;
      const title = description(r);
      const info = penalty(r) === undefined ? `${esc(studyLabel(r))} · ${esc(model(r))}` :
        `<strong>${esc(studyLabel(r))}</strong>${esc(model(r))} · ${steps(r.total_timesteps)} steps`;
      const seeds = group.map(run => `<button type="button" id="s-${shortId(run)}" data-run="${run.fingerprint}"
        aria-pressed="${selected.has(run.fingerprint)}" aria-label="${esc(title)}, seed ${run.seed}">${run.seed}</button>`).join("");
      return `<div class="group" style="--mark:${colors.get(r.config) || 'transparent'}">
        <div class="method-row"><label title="${esc(r.variant + ' · ' + r.model_scale)}">
          <input type="checkbox" id="g-${r.config}" data-config="${r.config}" ${count === group.length ? "checked" : ""}
            aria-label="Select ${esc(title)}">
          <span>${esc(r.method)}</span>
        </label>${methodLink(r.variant, r.method, true)}<small>γ ${r.gamma}</small></div>
        <div class="group-info"><span>${info}</span>
        <div class="seeds" aria-label="Training seeds">${seeds}</div></div></div>`;
    }).join("") || '<p class="note">No runs match these filters.</p>';
    for (const group of shown) {
      const n = group.filter(v => selected.has(v.fingerprint)).length;
      $("g-" + group[0].config).indeterminate = n > 0 && n < group.length;
    }
    $("list").scrollTop = top;
    if (focus) $(focus)?.focus({preventScroll:true});
    for (const box of $("references").querySelectorAll("input")) box.checked = references.has(box.value);
  }


  function stats(values) {
    if (!values.every(Number.isFinite)) return {mean:null, sd:null};
    const mean = values.reduce((a,b) => a+b,0) / values.length;
    const sd = Math.sqrt(values.reduce((sum,v) => sum + (v - mean)**2,0) / values.length);
    return {mean,sd};
  }

  const detail = r => data.get(r.config)[r.fingerprint];
  const metricName = () => metric ? "Success rate" : "Mean return";
  function trainingGroup(group) {
    const first = group[0], size = Number($("smooth").value);
    const curves = group.map(run => detail(run).curve);
    const points = curves[0].map((_,i) => {
      const seeds = curves.map(curve => {
        const window = curve.slice(Math.max(0,i+1-size), i+1);
        return stats(window.map(p => p?.[metric])).mean;
      });
      return {x:Math.min((i+1)*first.window_steps,first.total_timesteps), seeds,...stats(seeds)};
    });
    const label = description(first);
    const preset = `${shortMethods[first.variant] || first.method} · ${model(first)}`;
    let name = label;
    if (pilotStudies.has(first.studies[0])) name = preset + (first.pilot ? " · Pilot" : "");
    if (penalty(first) !== undefined) name = `${preset} · penalty ${penalty(first)}`;
    return {id:first.config, name, label, color:colorFor(first.config), points,
      group, seedLabels:group.map(r => String(r.seed))};
  }

  function referenceGroup(ref) {
    const label = ref.method + " · Thesis";
    const points = data.get("thesis")[task][ref.method].map((p,i) =>
      ({x:(i+1)*1e6,mean:p[2*metric],sd:p[2*metric+1],seeds:[]}));
    return {id:ref.method, name:label, label, color:colorFor(ref.method), points, seedLabels:[], n:ref.n};
  }

  function draw() {
    if ($("plot-panel").hidden || !series.length) return;
    const bins = unique(loaded.map(g => steps(g[0].window_steps))).join(" / ");
    const caption = [];
    if (loaded.length) {
      caption.push(bins + "-step training bins" + ($("smooth").value === "1" ?
        "." : `. Each point uses a trailing mean of up to ${$("smooth").value} bins per seed.`));
    }
    if (!metric && loaded.some(([r]) => penalty(r) !== undefined)) {
      caption.push("Training returns include the isolation penalty at the weight shown for each run.");
    }
    if (references.size) caption.push("Thesis curves show the published moving averages at 1M-step intervals.");
    if ($("band").checked) caption.push("Shading shows ±1 population SD across training seeds or thesis runs.");
    $("caption").textContent = caption.join(" ");
    const ok = window.comparisonPlot.draw($("plot"), {
      series,percent:Boolean(metric),showSeeds:$("individual").checked,showBand:$("band").checked,
      title:tasks[task] + " · Training " + metricName().toLowerCase(), subtitle:$("caption").textContent
    });
    $("svg").disabled = $("png").disabled = !ok;
  }

  function score(r,mode) {
    const d = detail(r);
    const pair = testCase.startsWith("size-") ? d.transfer?.[testCase.slice(5)]?.[mode] :
      d.scores[mode]?.[testCase];
    return pair?.[metric] ?? null;
  }

  const colorLabel = line => `${swatch(line.color)}${esc(line.name)}`;
  function showScores() {
    $("evaluation").hidden = !loaded.length;
    if (!loaded.length) return;
    const current = loaded.flat();
    const cases = unique(current.flatMap(r => Object.keys(detail(r).scores.deterministic)));
    const sizes = unique(current.flatMap(r => r.transfer_sizes || [])).sort((a,b) => a-b);
    const names = {pooled:"Both heights", "wall-30cm":"Wall 30 cm", "wall-40cm":"Wall 40 cm", default:"Standard evaluation"};
    const items = cases.map(k => [k,names[k] || k]).concat(sizes.map(n => ["size-"+n,`Transfer · ${n} robots`]));
    $("test-case").innerHTML = options(items);
    $("test-case").hidden = items.length < 2;
    if (!items.some(([k]) => k === testCase)) {
      if (testCase) notify("The requested evaluation is unavailable for these runs. The table shows the default evaluation.");
      testCase = cases.includes("pooled") ? "pooled" : cases[0];
    }
    $("test-case").value = testCase;
    const show = value => value.toFixed(2) + (metric ? "%" : "");
    const modes = ["deterministic","stochastic"];
    const row = (label,group,cls) => {
      const cells = modes.map(mode => {
        const {mean,sd} = stats(group.map(r => score(r,mode)));
        if (mean === null) return '<td title="No matching evaluation">—</td>';
        return `<td>${show(mean)}${group.length > 1 ? ` <small>± ${sd.toFixed(2)}</small>` : ""}</td>`;
      });
      return `<tr class="${cls}"><th scope="row">${label}</th>${cells.join("")}</tr>`;
    };
    $("final").innerHTML = `<thead><tr><th>${metricName()}</th><th>Deterministic</th><th>Stochastic</th></tr></thead>` +
      series.filter(s => s.group).map(line => {
        const button = line.group.length > 1 ?
          `<button class="reveal" aria-expanded="false">${colorLabel(line)}</button>` :
          colorLabel(line) + " · Seed " + line.group[0].seed;
        return `<tbody>${row(button,line.group,"summary")}${line.group.length === 1 ? "" :
          line.group.map(run => row("Seed " + run.seed,[run],"individual")).join("")}</tbody>`;
      }).join("");
    const episodes = testCase.startsWith("size-") ? 512 : testCase === "pooled" ?
      Object.keys(current[0].cases).length * 1280 : 1280;
    const pilotSeeds = unique(current.filter(r => r.pilot).map(r => r.seed));
    $("score-note").textContent = `Each evaluation covers ${fmt(episodes)} episodes per policy and action mode. Scores are means across selected training seeds, with population SD for two or more seeds` +
      (metric ? " (SD in percentage points)." : ".") +
      (pilotSeeds.length === 1 ? ` Pilot scores use only training seed ${pilotSeeds[0]}.` : "") +
      (testCase === "default" && current.some(r => r.cases.default?.[isolationField] === 0) ?
        " The isolation study sets the penalty to 0 for both action modes." : "") +
      (testCase.startsWith("size-") ? " A dash indicates a policy without a transfer evaluation." : "");
  }

  function configurations() {
    $("settings").hidden = !loaded.length;
    if (!loaded.length) return;
    const show = v => typeof v === "object" ? JSON.stringify(v) : String(v);
    const fields = {
      "Study":r => studies[r.studies[0]], "Variant":r => r.variant, "Model":r => r.model_scale,
      "Policy parameters":r => r.policy_num_params === undefined ? undefined : fmt(r.policy_num_params),
      "Discount γ":r => r.gamma, "Next observation prediction":r => r.use_nop,
      "Training seeds":(_,g) => g.map(r => r.seed).join(", "), "Training budget":r => fmt(r.total_timesteps),
      "Episode limit":r => r.episode_length, "Parallel environments":r => fmt(r.num_envs),
      "Wall climb indicator (critic)":r => r.wall_climb_flag, "Evaluation cases":r => r.cases,
      "Protocol":r => r.protocol, "Version":r => r.source_version, "Revision":revision,
      "Source digest":r => r.source_sha256.slice(0,12), "Compiled modules":r => r.compile_modules,
      "Compile mode":r => r.compile_mode, "MPS":r => r.mps, "GPU":r => r.runtime.gpu,
      "CUDA":r => r.runtime.cuda_runtime, "Driver":r => r.driver, "Python":r => r.runtime.python
    };
    for (const k of unique(loaded.flatMap(g => Object.keys(g[0].scenario_overrides)))) {
      const label = k === isolationField ? "Training · Isolation penalty" : "Task · " + k;
      fields[label] = r => Object.hasOwn(r.scenario_overrides,k) ? show(r.scenario_overrides[k]) : "Default";
    }
    for (const k of unique(loaded.flatMap(g => Object.keys(g[0].runtime.packages)))) {
      fields["Package · " + k] = r => r.runtime.packages[k];
    }
    const rows = Object.entries(fields).map(([field,value]) => {
      const cells = loaded.map(g => value(g[0],g));
      if (cells.every(v => v === undefined)) return "";
      const differs = unique(cells.map(show)).length > 1;
      if (!differs && !$("show-all").checked && loaded.length > 1) return "";
      return `<tr><th scope="row">${esc(field)}</th>` + cells.map(v =>
        `<td>${esc(v === undefined ? "—" : v === true ? "Yes" : v === false ? "No" : show(v))}</td>`).join("") + "</tr>";
    }).join("");
    $("settings").querySelector("h2").textContent = loaded.length > 1 && !$("show-all").checked ?
      "Configuration differences" : "Training settings";
    $("show-all").parentElement.hidden = loaded.length < 2;
    $("same").hidden = Boolean(rows);
    $("differences-table").hidden = !rows;
    $("differences-table").innerHTML = "<thead><tr><th>Setting</th>" +
      series.filter(s => s.group).map(s => `<th>${colorLabel(s)}</th>`).join("") + "</tr></thead><tbody>" + rows + "</tbody>";
    $("records").innerHTML = loaded.flat().map(r => `<article>
      <h3>${methodLink(r.variant, r.method)} · ${esc(model(r))} · γ ${r.gamma} · Seed ${r.seed}</h3>
      <p>${r.studies.map(id => `<a href="index.html#${encodeURIComponent(id)}${r.pilot ? "/pilot" : ""}">${esc(studyLabel(r,id))}</a>`).join(" · ")}
      · ${esc(r.first_training_date_utc)} – ${esc(r.completion_date_utc)}
      · ${fmt(r.training_steps)} steps · ${fmt(r.updates)} updates</p>
      <p>Revision <code>${esc(r.source_revision)}</code>${r.base_commit ?
        ` · Based on <a href="https://github.com/brn-dev/swarmbots/commit/${encodeURIComponent(r.base_commit)}">${esc(r.base_commit.slice(0,8))}</a>` : ""}</p>
      <p>Run <code>${r.fingerprint}</code></p><p>Checkpoint <code>${r.checkpoint_sha256}</code></p>
      <p>Source <code>${r.source_sha256}</code></p></article>`).join("");
  }

  function warnings() {
    const reasons = [];
    const diff = field => unique(loaded.map(g => JSON.stringify(g[0][field]))).length > 1;
    if (references.size) reasons.push('The <a href="index.html#thesis/protocol">thesis</a> used different physics, reward terms and training statistics. Its curves provide historical context only.');
    if (diff("wall_climb_flag")) reasons.push("Only some critics received the wall climb indicator, so this comparison cannot isolate the effect of γ.");
    else if (diff("source_sha256")) reasons.push("The selected runs used different source snapshots. The configuration table lists the recorded differences.");
    if (diff("total_timesteps")) reasons.push("The runs had different training budgets. Final scores refer to each run’s last checkpoint.");
    if (diff("episode_length") || (diff("scenario_overrides") && !loaded.every(([r]) => penalty(r) !== undefined))) {
      reasons.push("Differences in task settings may affect the scale of training returns.");
    }
    $("warning").hidden = !reasons.length;
    $("warning").innerHTML = reasons.join(" ");
  }


  function render() {
    series = loaded.map(trainingGroup).concat(historical.filter(r => references.has(r.method)).map(referenceGroup));
    for (const s of series) {
      if (!s.group || !series.some(t => t !== s && t.name === s.name)) continue;
      if (series.some(t => t !== s && t.label === s.label)) s.label += " · " + s.id.slice(0,6);
      s.name = s.label;
    }
    $("key").innerHTML = series.map(s => {
      const note = s.group ? "Seed" + (s.group.length > 1 ? "s " : " ") + s.seedLabels.join(", ") : "n = " + s.n;
      return `<button data-remove="${esc(s.id)}" aria-label="Remove ${esc(s.label)}">${colorLabel(s)}
        <small>${note}</small><span aria-hidden="true">×</span></button>`;
    }).join("");
    $("individual").disabled = !loaded.some(group => group.length > 1);
    $("smooth").disabled = !loaded.length;
    $("plot-panel").hidden = !series.length;
    $("empty").hidden = Boolean(series.length);
    $("csv-out").disabled = !series.length;
    warnings();
    draw();
    showScores();
    configurations();
    writeLink();
  }

  async function refresh() {
    const current = ++generation;
    const active = available.map(g => g.filter(r => selected.has(r.fingerprint))).filter(g => g.length);
    const ids = new Set([...active.map(g => g[0].config), ...references]);
    for (const k of colors.keys()) if (!ids.has(k)) colors.delete(k);
    ids.forEach(colorFor);
    renderList();
    for (const button of $("metric").children) button.setAttribute("aria-pressed", Number(button.value) === metric);
    const files = active.map(g => [g[0].config,g[0].detail]);
    if (references.size) files.push(["thesis",historical[0].detail]);
    if (files.some(([k]) => !data.has(k))) {
      $("status").textContent = "Loading selected curves…";
      $("csv-out").disabled = true;
      $("plot-panel").hidden = $("settings").hidden = $("evaluation").hidden = $("empty").hidden = $("warning").hidden = true;
    }
    writeLink();
    try {
      await Promise.all(files.map(([k,file]) => load(k,file)));
    } catch {
      if (current === generation) {
        $("status").innerHTML = 'Could not load the selected data. <button class="link">Retry</button>';
        $("status").querySelector("button").onclick = refresh;
      }
      return;
    }
    if (current !== generation) return;
    $("status").textContent = "";
    loaded = active;
    render();
  }

  function downloadCsv() {
    const rows = [["task","series","metric","phase","environment_steps","bin_steps","smoothing_bins",
      "action_mode","case","n","mean","population_sd","seed","value","fingerprint","checkpoint_steps"]];
    for (const line of series) {
      const group = line.group;
      const prefix = [task,line.label,metric ? "success_percent" : "return"];
      for (const p of line.points) {
        const base = [...prefix,group ? "training" : "thesis_ema",p.x,
          group ? group[0].window_steps : 1e6,group ? $("smooth").value : "","",""];
        rows.push([...base,group?.length ?? line.n,p.mean,p.sd,"","","",""]);
        group?.forEach((r,i) => rows.push([...base,"","","",r.seed,p.seeds[i],r.fingerprint,""]));
      }
      if (!group) continue;
      for (const mode of ["deterministic","stochastic"]) {
        const values = group.map(r => score(r,mode));
        if (values.every(v => v === null)) continue;
        const {mean,sd} = stats(values);
        const base = [...prefix,"evaluation","","","",mode,testCase];
        const checkpoints = unique(group.map(r => r.training_steps));
        rows.push([...base,values.filter(Number.isFinite).length,mean,sd,"","","",checkpoints.length === 1 ? checkpoints[0] : ""]);
        group.forEach((r,i) => rows.push([...base,"","","",r.seed,values[i],r.fingerprint,r.training_steps]));
      }
    }
    const csv = rows.map(row => row.map(v => '"' + String(v ?? "").replaceAll('"','""') + '"').join(",")).join("\r\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"}));
    a.download = task + "-comparison.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href),30000);
  }

  function choose(matches,include) {
    for (const r of matches) {
      if (include) selected.add(r.fingerprint);
      else selected.delete(r.fingerprint);
    }
    refresh();
  }

  function toggleList(open) {
    $("picker").hidden = !open;
    $("collapse").setAttribute("aria-expanded",open);
    $("collapse").textContent = open ? "Hide list" : "Select runs";
  }

  $("intro").textContent = `The catalogue covers ${fmt(runs.length)} training runs across ${Object.keys(tasks).length} tasks. Each comparison groups runs by configuration within a single task.`;
  $("scenario").innerHTML = options(Object.entries(tasks));
  $("scenario").onchange = e => {
    setTask(e.target.value);
    notify("");
    toggleList(true);
    $("list").scrollTop = 0;
    refresh();
  };
  $("collapse").onclick = () => toggleList($("picker").hidden);
  $("filter").onclick = () => {
    $("filters").hidden = !$("filters").hidden;
    $("filter").setAttribute("aria-expanded",!$("filters").hidden);
  };
  $("query").oninput = $("filters").onchange = () => {
    $("list").scrollTop = 0;
    renderList();
  };
  $("reset").onclick = () => {
    $("query").value = "";
    for (const s of $("filters").querySelectorAll("select")) s.value = "";
    renderList();
  };
  $("all").onclick = () => choose(matching,true);
  $("clear").onclick = () => {
    references.clear();
    selected.clear();
    toggleList(true);
    refresh();
  };
  $("suggest").onclick = () => { $("reset").click(); example(); refresh(); };
  $("list").onchange = e => {
    const id = e.target.dataset.config;
    if (id) choose(matching.filter(r => r.config === id),e.target.checked);
  };
  $("list").onclick = e => {
    const id = e.target.dataset.run;
    if (id) choose(matching.filter(r => r.fingerprint === id),!selected.has(id));
  };
  $("references").onchange = e => {
    if (e.target.checked) references.add(e.target.value);
    else references.delete(e.target.value);
    refresh();
  };
  $("key").onclick = e => {
    const id = e.target.closest("button")?.dataset.remove;
    if (!id) return;
    if (references.delete(id)) refresh();
    else choose(groups.get(id),false);
  };
  $("metric").onclick = e => {
    if (e.target.tagName !== "BUTTON") return;
    metric = Number(e.target.value);
    refresh();
  };
  for (const id of ["individual","band","smooth"]) $(id).onchange = refresh;
  $("test-case").onchange = e => { testCase = e.target.value; showScores(); writeLink(); };
  $("final").onclick = e => {
    const b = e.target.closest(".reveal");
    if (b) b.setAttribute("aria-expanded",b.closest("tbody").classList.toggle("expanded"));
  };
  $("show-all").onchange = configurations;
  $("csv-out").onclick = downloadCsv;
  $("copy").onclick = async () => {
    try {
      await navigator.clipboard.writeText(location.href);
      $("copy").querySelector("span").textContent = "Copied";
      setTimeout(() => { $("copy").querySelector("span").textContent = "Copy link"; },1800);
    } catch {
      $("url").hidden = false;
      $("url").value = location.href;
      $("url").select();
    }
  };
  for (const type of ["svg","png"]) $(type).onclick = async () => {
    try {
      await window.comparisonPlot.download($("plot"),type,task + "-training");
    } catch {
      notify("The chart could not be exported. Try downloading the CSV.");
    }
  };
  let plotWidth;
  new ResizeObserver(([entry]) => {
    if (plotWidth !== entry.contentRect.width) {
      plotWidth = entry.contentRect.width;
      draw();
    }
  }).observe($("plot"));
  const mobile = matchMedia("(max-width: 900px)");
  mobile.addEventListener("change", () => toggleList(!mobile.matches || !series.length));
  window.addEventListener("hashchange",readLink);
  readLink();
  toggleList(!mobile.matches || !selected.size);
})();
