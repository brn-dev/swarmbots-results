"use strict";

let selectedSize = 10;
const modes = ["deterministic", "stochastic"];
const transferValue = score => metric ? score.success_rate * 100 : score.mean_return;
const transferSd = score => metric ? score.success_sd * 100 : score.return_sd;
const transferMetric = () => metric ? "Success rate" : "Mean return";

function difference(point) {
  const change = transferValue(point.stochastic) - transferValue(point.deterministic);
  const signed = change.toFixed(2).replace(/^-0\.00$/, "0.00");
  return (Number(signed) > 0 ? "+" : "") + signed + (metric ? " pp" : "");
}

function showTransfer() {
  $("size-tasks").innerHTML = Object.entries(study.tasks).map(([id, [label]]) =>
    '<button data-task="' + esc(id) + '">' + esc(label) + '</button>').join("");
  const notes = [
    ["Checkpoints", "The three policies for each task used the " +
      study.model_scale + " preset, γ = " + study.gamma + " and training seeds " + study.seeds.join(", ") +
      ". Training stopped at " + fmt(study.training_steps) + " environment steps. The weights and observation normalization stayed fixed during testing."],
    ["Starting configurations", "Training used 50 starting configurations with four or five robots. Six starts had a missing connection. For each test size, 50 new seeds (" +
      study.population_seeds.map(fmt).join("–") + ") generated connected groups. Robots could still disconnect during an episode. At four and five robots, some connection patterns can recur."],
    ["Action selection", "In deterministic mode, the policy uses the mean of its Gaussian distribution. In stochastic mode, it draws a sample from that distribution. Both values go through the same action transform."],
    ["Matching episodes", "Each action mode used the first episode in each of " + study.episodes_per_seed + " parallel simulations. The rollout seed was " +
      fmt(study.evaluation_seed) + " and the limit was " + study.episode_length +
      " steps. Task settings and initial public observations matched across modes and training seeds. The table counts a start once per checkpoint."],
    ["Variation across policies", "The standard deviation shows how much scores varied across the three training seeds. All policies used one rollout seed. The test does not measure variation across different samples of starting configurations or action noise."],
    ["Relation to the thesis", "The thesis used a feedforward policy on PO Wall and deterministic actions on both tasks, with up to 512 steps per episode. This study uses recurrent policies on both tasks and a newer simulator. The inference wrapper accommodates up to ten robots without adding learned parameters."],
    ["Evaluation hardware", study.runtime.gpu + " · CUDA " + study.runtime.cuda_runtime +
      " · PyTorch " + study.runtime.packages.torch + " · MuJoCo " + study.runtime.packages.mujoco],
  ];
  $("notes").innerHTML = notes.map(([label, text]) =>
    '<div><h3>' + esc(label) + '</h3><p>' + esc(text) + '</p></div>').join("");
  renderTransfer();
}

function renderTransfer() {
  const points = study.transfer[task].points;
  for (const button of $("size-tasks").children) {
    button.setAttribute("aria-pressed", button.dataset.task === task);
  }
  $("size-title").textContent = transferMetric() + " by swarm size";
  const rows = points.map(point => {
    const cells = modes.map(mode => '<td>' + valueLabel(transferValue(point[mode])) +
      ' <small>± ' + transferSd(point[mode]).toFixed(2) + '</small></td>').join("");
    const paired = point.paired;
    return '<tr data-units="' + point.units + '"><th scope="row">' + point.units +
      (study.training_units.includes(point.units) ? " *" : "") + '</th>' + cells + '<td>' + difference(point) +
      '</td><td>' + fmt(paired.deterministic_only) + '</td><td>' + fmt(paired.stochastic_only) + '</td></tr>';
  });
  $("size-table").innerHTML =
    '<h2>' + esc(study.tasks[task][0]) + ' · ' + transferMetric() + '</h2>' +
    '<p class="size-note">Means ± population SD across training seeds. Change is stochastic minus deterministic' +
    (metric ? ' in percentage points (pp)' : '') + '. An asterisk marks a training size.</p>' +
    '<div class="scroll" tabindex="0"><table><thead><tr><th scope="col">Robots</th><th scope="col">Deterministic</th>' +
    '<th scope="col">Stochastic</th><th scope="col">Change</th><th scope="col">Only deterministic<br>succeeded</th>' +
    '<th scope="col">Only stochastic<br>succeeded</th></tr></thead><tbody>' + rows.join("") + '</tbody></table></div>' +
    '<p class="size-note">The last two columns count pairs in which only one mode succeeded. Each row covers ' +
    fmt(study.seeds.length * study.episodes_per_seed) + ' matched pairs.</p>';
  drawTransferPlot();
}

function drawTransferPlot() {
  const plot = $("size-plot");
  if (!plot.clientWidth || !study?.transfer) return;
  const points = study.transfer[task].points;
  const values = points.flatMap(point => modes.map(mode => transferValue(point[mode])));
  const high = metric ? 100 : Math.ceil(Math.max(...values));
  const low = Math.min(Math.floor(Math.min(...values)), high - (metric ? 10 : 1));
  const tick = metric ? Math.ceil((high - low) / 20) * 5 : Math.ceil((high - low) / 2) / 2;
  const width = plot.clientWidth, height = plot.clientHeight;
  const left = 43, top = 14, bottom = height - 46;
  const step = (width - left) / points.length;
  const x = i => left + (i + .5) * step;
  const y = value => top + (bottom - top) * (high - value) / (4 * tick);
  const band = points.findIndex(p => study.training_units.includes(p.units));
  let svg = `<rect x="${x(band) - step/2}" y="${top}" width="${step*study.training_units.length}" height="${bottom-top}" fill="#eef2f1"/>`;
  for (let i = 0; i <= 4; i++) {
    const value = high - i * tick;
    const label = value + (metric ? "%" : "");
    svg += `<path d="M${left} ${y(value)}H${width}" stroke="#dbe4e2"/>
      <text x="${left-7}" y="${y(value)+4}" text-anchor="end">${label}</text>`;
  }
  for (const mode of modes) {
    const coords = points.map((point, i) => [x(i), y(transferValue(point[mode]))]);
    const line = coords.map(([x, y]) => x + "," + y).join(" ");
    svg += `<g class="${mode === "stochastic" ? "sto" : "det"}"><polyline points="${line}" stroke="currentColor" fill="none" stroke-width="2.5"/>`;
    // A hollow circle and a smaller square stay visible even when the means coincide.
    for (const [cx, cy] of coords) {
      svg += mode === "deterministic"
        ? `<circle cx="${cx}" cy="${cy}" r="6" stroke="currentColor" stroke-width="2" fill="white"/>`
        : `<rect x="${cx-3}" y="${cy-3}" width="6" height="6" fill="currentColor"/>`;
    }
    svg += "</g>";
  }
  const buttons = points.map((point, i) => {
    const label = point.units + " robots, deterministic " + valueLabel(transferValue(point.deterministic)) +
      ", stochastic " + valueLabel(transferValue(point.stochastic));
    return `<button data-units="${point.units}" aria-label="${label}" style="left:${x(i)-step/2}px;width:${step}px"><span>${point.units}</span></button>`;
  });
  plot.innerHTML = '<svg aria-hidden="true" width="100%" height="100%">' + svg + '</svg>' + buttons.join("");
  selectTransferSize(selectedSize);
}

function selectTransferSize(size) {
  selectedSize = size;
  const point = study.transfer[task].points.find(p => p.units === size);
  for (const button of $("size-plot").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", Number(button.dataset.units) === size);
  }
  for (const row of $("size-table").querySelectorAll("tbody tr")) {
    row.classList.toggle("selected", Number(row.dataset.units) === size);
  }
  const total = study.seeds.length * study.episodes_per_seed;
  const counts = point.paired;
  const changed = counts.deterministic_only + counts.stochastic_only;
  const pairs = [
    ["Both succeeded", counts.both], ["Only deterministic", counts.deterministic_only],
    ["Only stochastic", counts.stochastic_only], ["Neither succeeded", counts.neither],
  ];
  const scoreRow = (label, record) => '<tr><th scope="row">' + label + '</th>' +
    modes.map(mode => {
      const count = metric && record.seed !== undefined
        ? '<small>' + (record.paired.both + record.paired[mode + "_only"]) + ' / ' + study.episodes_per_seed + '</small>'
        : "";
      return '<td>' + valueLabel(transferValue(record[mode])) + count + '</td>';
    }).join("") + '</tr>';
  $("size-detail").innerHTML =
    '<div class="section-title"><h2>' + size + ' robots</h2><span>' + esc(study.tasks[task][0]) + '</span></div>' +
    '<h3>' + transferMetric() + ' by training seed</h3>' +
    '<table><thead><tr><th scope="col">Seed</th><th scope="col">Deterministic</th><th scope="col">Stochastic</th></tr></thead>' +
    '<tbody>' + point.runs.map(r => scoreRow(r.seed, r)).join("") + scoreRow("Mean", point) + '</tbody></table>' +
    '<h3>Outcomes on matched starts</h3><dl>' + pairs.map(([label, value]) =>
      '<div><dt>' + label + '</dt><dd>' + fmt(value) + '</dd></div>').join("") +
    '</dl><p class="size-note">Only one mode succeeded in ' + fmt(changed) + ' of ' + fmt(total) +
    ' pairs (' + (100 * changed / total).toFixed(1) + '%).</p>';
}

document.getElementById("size-tasks").addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button) return;
  task = button.dataset.task;
  renderTransfer();
});
document.getElementById("size-plot").addEventListener("click", event => {
  const button = event.target.closest("button");
  if (button) selectTransferSize(Number(button.dataset.units));
});
document.getElementById("size-plot").addEventListener("keydown", event => {
  if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  const adjacent = event.key === "ArrowLeft" ? event.target.previousElementSibling : event.target.nextElementSibling;
  if (adjacent?.matches("button")) {
    adjacent.focus();
    adjacent.click();
  }
});
new ResizeObserver(drawTransferPlot).observe(document.getElementById("size-plot"));
