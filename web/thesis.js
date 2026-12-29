"use strict";

// The thesis has no interchangeable training seeds or action modes with the alpha studies.
function showThesis(archive, section) {
  const sectionButtons = $("thesis-sections");
  const active = [...sectionButtons.children].find(b => b.dataset.section === section) ?? sectionButtons.firstElementChild;
  if (sectionButtons.onclick) {
    active.click();
    return;
  }
  const tables = archive.tables;
  const content = $("thesis-content");
  const metricButtons = $("thesis-metric");
  const tasks = {"PO-wall": "PO Wall Medium", "Find-opening": "FindOpening"};
  const doc = thesisPdf;
  const source = (id, page) => '<a href="' + doc + page + '">Table ' + id + ' ↗</a>';
  const pair = ([mean, sd], pct = false, digits = 2) =>
    mean.toFixed(digits) + (pct ? "%" : "") + ' <span>± ' + sd.toFixed(digits) + '</span>';
  let selected = 0, index = 2;
  const key = () => index ? "success_percent" : "return";
  const label = () => index ? "Success rate" : "Mean return";
  const chartObserver = new ResizeObserver(draw);

  function panel(title, reference, body, note = "") {
    return '<section class="panel"><div class="section-title"><h2>' + title + '</h2><span>' +
      reference + '</span></div>' + body + (note ? '<p class="size-note">' + note + '</p>' : '') + '</section>';
  }

  function table(name, headings, rows) {
    return '<div class="scroll"><table class="archive-table" aria-label="' + name + '"><thead><tr>' +
      headings.map(h => '<th scope="col">' + h + '</th>').join("") + '</tr></thead><tbody>' +
      rows.map(([first, ...values]) => '<tr><th scope="row">' + first + '</th>' +
        values.map(v => '<td>' + v + '</td>').join("") + '</tr>').join("") + '</tbody></table></div>';
  }

  function trainingTable(label, items, first = "method", heading = "Method") {
    return table(label, [heading, "Runs", "Return", "Success"], items.map(r => {
      const digits = r.method === "R-MAT-IND" ? 3 : 2;
      const name = first === "method" ? thesisMethodLink(r.method) : esc(r[first]).replace("x", " × ");
      return [name, r.n, pair(r.return), pair(r.success_percent, true, digits)];
    }));
  }

  function training() {
    const methods = [...new Set(tables.main_100m.map(r => r.method))];
    const headings = Object.values(tasks).map(t => '<th scope="col">' + t + '</th>');
    const columns = Object.keys(tasks).map(t => tables.main_100m.filter(r => r.task === t));
    const cells = methods.map(method => {
      const buttons = columns.map(col => {
        const item = col.find(r => r.method === method);
        const i = tables.main_100m.indexOf(item);
        const [mean, spread] = item[key()];
        const values = col.map(r => r[key()][0]);
        const min = Math.min(...values), max = Math.max(...values);
        const intensity = index ? mean / 100 : (mean - min) / (max - min || 1);
        const description = method + ", " + tasks[item.task] + ", " + label() + ", " + mean.toFixed(2) +
          (index ? "%" : "") + ", SD " + spread.toFixed(2) + (index ? " percentage points" : "");
        return '<td><button class="tile" data-cell="' + i + '" aria-pressed="' + (selected === i) +
          '" aria-label="' + esc(description) + '" style="' + shade(intensity) + '">' +
          pair(item[key()], Boolean(index)) + '</button></td>';
      });
      return '<tr><th scope="row">' + thesisMethodLink(method) + '</th>' + buttons.join("") + '</tr>';
    });
    const grid = '<table id="thesis-matrix" aria-label="Thesis training performance"><thead><tr>' +
      '<th scope="col">Method</th>' + headings.join("") + '</tr></thead><tbody>' + cells.join("") +
      '</tbody></table><div class="legend"><span>' + (index ? "0%" : "Low") +
      ' <i class="ramp"></i> ' + (index ? "100%" : "High within task") + '</span>Mean ± SD across runs</div>';
    content.innerHTML = '<div class="panels">' + panel("Training at 100M transitions", source("5.1", 59), grid,
      "Each score averages five runs, except for TMASAC+sLSTM on FindOpening, which averages ten. Selecting a score displays its training curve. Method names link to the corresponding sections of the thesis (PDF).") +
      '<section class="panel" id="thesis-detail"><div id="thesis-selected" aria-live="polite"></div>' +
      '<div class="chart-head"><h3 id="thesis-chart-label"></h3><span>1M intervals</span></div>' +
      '<div id="thesis-plot"></div><p class="chart-note">The horizontal axis counts environment transitions. Shading shows one population standard deviation on either side of the mean across runs. Success bands are clipped to 0–100%.</p></section></div>' +
      '<p class="thesis-method">Each run recorded exponential moving averages (EMAs) of success and episode return with a smoothing factor of 0.01. ' +
      'At each plotted step, each run contributes the mean of its last ten finite EMA values up to that step. The curves show the mean across runs. Standard deviations for success rates are in percentage points. ' +
      'The table retains the published rounding. Two standard deviations for return round to 0.09 in the logs and appear as 0.10 in the thesis.</p>';
    chartObserver.observe($("thesis-plot"));
    selectCell();
  }

  function selectCell() {
    const item = tables.main_100m[selected];
    const task = item.task === "PO-wall" ? "SwarmBots-POWallMedium-v0" : "SwarmBots-FindOpening-v0";
    const params = new URLSearchParams({task, ref:item.method});
    if (!index) params.set("metric","return");
    $("thesis-detail").querySelector(".compare-selected")?.remove();
    $("thesis-detail").insertAdjacentHTML("beforeend",
      '<a class="compare-selected" href="compare.html#' + esc(params) + '">Compare this reference →</a>');
    const values = item[key()];
    $("thesis-selected").innerHTML = '<p class="eyebrow">' + tasks[item.task] + ' · ' + item.n +
      ' runs</p><h2>' + esc(item.method) + '</h2><p class="big">' + values[0].toFixed(2) +
      (index ? "%" : "") + ' <small>± ' + values[1].toFixed(2) + (index ? " pp" : "") + '</small></p>';
    $("thesis-chart-label").textContent = label() + " during training";
    draw();
  }

  function draw() {
    if (!$("thesis-plot")) return;
    const item = tables.main_100m[selected];
    const {points} = archive.curves.find(r => r.method === item.method && r.task === item.task);
    const curve = points.map(p => [p[0], p[2]]);
    const spread = points.map(p => p[index + 1]);
    const band = points.map((p, i) => {
      const low = p[index] - spread[i], high = p[index] + spread[i];
      return index ? [Math.max(0, low), Math.min(100, high)] : [low, high];
    });
    drawTrainingPlot($("thesis-plot"), $("thesis-chart-label").textContent,
      [{curve, spread, seed: "Mean"}], index / 2, 1e6, 100e6, band);
  }

  function transfer() {
    const rows = Array.from({length: 9}, (_, i) => [i+2, ...Object.keys(tasks).map(task => {
      const r = tables.transfer.find(row => row.robots === i+2 && row.task === task);
      return pair(r.success_percent, true);
    })]);
    content.innerHTML = '<div class="thesis-columns">' + panel("Success on unseen robot configurations",
      source("5.2", 64), table("Frozen policies by robot count", ["Robots", ...Object.values(tasks)], rows),
      "The table reports mean success rates ± population SD across checkpoints. Training used four or five robots. Evaluation used new configurations at every swarm size.") +
      panel("Deterministic evaluation", "69,120 episodes",
        '<div class="thesis-text"><h3>PO Wall Medium</h3><p>Five feedforward ' + thesisMethodLink("TMASAC") + ' policies each ran for 512 episodes at each swarm size.</p>' +
        '<h3>FindOpening</h3><p>Ten ' + thesisMethodLink("TMASAC+sLSTM") + ' policies each ran for 512 episodes at each swarm size.</p>' +
        '<h3>Checkpoint selection</h3><p>The policies remained fixed during evaluation. The thesis describes the checkpoints as final, although the archive lists one FindOpening file as <code>model_best.pt</code>.</p>' +
        '<h3>Scope</h3><p>The <a href="#transfer">alpha transfer study</a> used different policies and initial conditions. It also evaluated sampled actions.</p></div>') + '</div>';
  }

  function connectors() {
    const rows = tables.disconnected_eval.map(r => [
      r.height + '<small>' + esc(r.control) + '</small>', pair(r.success_percent_4, true), pair(r.success_percent_5, true),
      r.success_percent.toFixed(2) + '%<small>' + fmt(r.successes) + ' / ' + fmt(r.episodes) + '</small>',
      r.connections_per_robot.toFixed(2)
    ]);
    content.innerHTML = panel("Disconnected starts · Deterministic evaluation", source("C.4", 90),
      table("Success and connection events", ["Wall", "4 robots", "5 robots", "Pooled", "Conn. per robot"], rows),
      "Each condition used five feedforward " + thesisMethodLink("TMASAC") + " checkpoints and 512 episodes per checkpoint and swarm size. The ± values give the population SD across checkpoints in percentage points. The last column reports the mean number of successful connections per robot per episode across both sizes.") +
      '<div class="thesis-columns">' + panel("Hard wall · Training at 150M", '<a href="' + doc + '89">§ C.3 ↗</a>',
        trainingTable("Hard wall after fine-tuning", tables.disconnected_hard_train_150m, "control", "Control"),
        "Each run contributes the mean of its last ten smoothed training values. The table reports the mean and population SD across runs.") +
      panel("Fine-tuning protocol", "20,480 evaluation episodes",
        '<div class="thesis-text"><p>Each policy trained for 100M transitions on PO Wall Medium and a further 50M with all connections removed at reset. The medium wall was 30 cm high and the hard wall was 40 cm high.</p>' +
        '<p>With connector control, robots could form connections during an episode. With actuator control alone, robots could move their legs but could not connect. Evaluation used a separate set of initial configurations.</p></div>') + '</div>';
  }

  function ablations() {
    function returns(type, name, columns, reference) {
      const rows = tables.ablations.filter(a => a.ablation === type).map(r =>
        [tasks[r.task] + '<small>' + thesisMethodLink(r.method) + '</small>', pair(r.standard_return), pair(r.control_return),
          (r.relative_change_percent > 0 ? "+" : "") + r.relative_change_percent.toFixed(1) + "%"]);
      return panel(name, reference, table(name, ["Task", ...columns, "Change"], rows));
    }
    content.innerHTML = '<p class="thesis-intro">Each run contributes the mean of its final ten smoothed training values. The tables report the mean and population SD across runs. ' +
      'The percentage change in return uses the control in the right-hand score column as the reference. Each condition used five runs unless otherwise indicated. The full TMASAC+sLSTM model used ten. ' +
      'The Gaussian control used state-dependent exploration for MAT-QCX and a squashed Gaussian for TMASAC.</p>' +
      '<div class="thesis-columns">' +
      returns("nop", "Next-observation prediction · Return", ["With NOP", "Without NOP"], source("5.3", 64)) +
      returns("smb", "Action distribution · Return", ["Signed-magnitude Beta", "Gaussian"], source("5.4", 66)) +
      panel("PO Wall Medium · MAT-QCX", source("C.6", 94),
        trainingTable("Rollout length", tables.parallel, "batch", "Envs × steps"),
        "Each rollout contained 4,096 transitions. The number of parallel environments varied with rollout length.") +
      '<div>' + panel("PO Wall Medium · 250M transitions", source("C.3", 87),
        trainingTable("Longer training", tables.extended_250m)) +
      panel("FindOpening · Recurrence", source("C.5", 92),
        trainingTable("Recurrence", tables.recurrence)) + '</div></div>' +
      '<p class="thesis-method">All experiments used 100M transitions unless indicated. The 250M results summarize four runs per method.</p>';
  }

  function protocol() {
    const params = tables.params_millions.map(r => [thesisMethodLink(r.method), ...[r.actor, r.critic, r.nop, r.total].map(v => v.toFixed(3))]);
    content.innerHTML = '<div class="thesis-columns">' +
      panel("Thesis model sizes", source("C.2", 86),
        table("Trainable parameters in millions", ["Method", "Policy", "Critic", "NOP", "Total"], params),
        "Each entry gives the larger of the two task-specific counts of trainable parameters, in millions. Shared layers count once. NOP denotes next-observation prediction.") +
      panel("Changes in the alpha benchmark", '<a href="#mini">Mini eval ↗</a>',
        '<div class="thesis-text"><h3>Policy and critic</h3><p>The MAPPO baseline in the thesis used a factorized MAT policy with attention disabled. Its actor and critic shared an encoder. In the mini evaluation, MAPPO used a separate Deep Sets critic and had about 6.00M parameters including NOP. The prediction loss updated the critic encoder and prediction network without sending gradients directly to the actor.</p>' +
        '<h3>Exploration</h3><p>The archived PPO implementation regulated action sign and magnitude separately. The alpha implementation estimates their joint entropy from sampled actions. This change can affect exploration even when the action distribution stays the same.</p>' +
        '<h3>Simulator and reward</h3><p>The alpha simulator changed the reset procedure and increased the distance from a robot’s centre to its connector from 30 to 32.5 cm. On PO Wall, continuous reward shaping replaced a temporary increase in the forward reward. The task retained the separate climb reward and removed the penalty for isolated robots.</p>' +
        '<h3>Training and evaluation</h3><p>The thesis used γ = 0.99 and a 512-step episode limit. The mini evaluation used γ = 0.995, a 500-step limit on PO Wall and training seeds 42–44. The archived thesis code specifies an environment seed but does not establish whether the policy seeds matched those in the mini evaluation.</p></div>') + '</div>' +
      panel("Evidence from the alpha studies", '<a href="#discount">Discount study ↗</a>',
        '<div class="thesis-text"><p>In the mini evaluation, none of the nine MAPPO, MAT-IND and MAT-QCX runs on PO Wall Medium recorded a success in any training window. On FindOpening, MAT-IND had a mean success rate of 84.43% across three seeds in the final training window. Relative to the thesis, MAT-IND had lower training success on PO Wall Medium and higher training success on FindOpening.</p>' +
        '<p>In two PO Wall runs, the training success rate for feedforward TMASAC exceeded 89% before declining. The separate discount study tested only feedforward TMASAC. In the final evaluation with deterministic actions, mean success rates were 88.46% at γ = 0.99 and 3.05% at γ = 0.995. Both conditions supplied the critic with a climb indicator absent from the mini evaluation.</p>' +
        '<p>These comparisons cannot separate the effects of model size, encoder sharing, exploration and changes to the simulator. The thesis curves use smoothed training values, while the mini evaluation groups completed episodes into 2M-step windows.</p>' +
        '<p>Implementation details refer to the <a href="https://github.com/brn-dev/msc-thesis-swarmbots-qcx-tmasac-nop-smb/tree/1449014512134d2198e68c5ffa9a511d72219297">research archive</a> and the <a href="https://github.com/brn-dev/swarmbots/tree/ff55338a2167e712e5d997c195e0e6e549044b2d">source snapshot for the mini evaluation</a>. The archive does not document every run-specific setting.</p></div>');
  }

  function press(group, button) {
    for (const b of group.children) b.setAttribute("aria-pressed", b === button);
  }
  sectionButtons.onclick = event => {
    const button = event.target.closest("button");
    if (!button) return;
    press(sectionButtons, button);
    const hash = button.dataset.section === "training" ? "#thesis" : "#thesis/" + button.dataset.section;
    if (location.hash !== hash) history.replaceState(null, "", hash);
    chartObserver.disconnect();
    metricButtons.hidden = button.dataset.section !== "training";
    ({training, transfer, connectors, ablations, protocol})[button.dataset.section]();
  };
  metricButtons.onclick = event => {
    const button = event.target.closest("button");
    if (!button) return;
    press(metricButtons, button);
    index = Number(button.dataset.index);
    chartObserver.disconnect();
    training();
  };
  content.onclick = event => {
    const button = event.target.closest("[data-cell]");
    if (!button) return;
    selected = Number(button.dataset.cell);
    $("thesis-matrix").querySelector('[aria-pressed="true"]').setAttribute("aria-pressed", false);
    button.setAttribute("aria-pressed", true);
    selectCell();
    if (matchMedia("(max-width: 860px)").matches) $("thesis-detail").scrollIntoView({block:"nearest"});
  };
  active.click();
}
