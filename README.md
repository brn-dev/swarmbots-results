# SwarmBots results

[Explore the results](https://results.swarmbots.dev/) or download the data below. The [SwarmBots repository](https://github.com/brn-dev/swarmbots) contains the environments, learning algorithms and [evaluation protocol](https://docs.swarmbots.dev/benchmark-protocol/).

The alpha studies target 100 million environment steps per training run, except for the 40 million-step isolation study. Most configurations use seeds 42, 43 and 44. Three seeds give a first indication of variability.

| Study | Dates (UTC) | Design | Policies | Scores | Data |
| --- | --- | --- | ---: | --- | --- |
| [Isolation penalty](https://results.swarmbots.dev/#isolation) | 27 Dec 2026 – ongoing | PO Wall Medium, 2 methods × 2 encoder settings × 2 sizes × 4 penalty weights | 54 of 96 as of 31 Dec | [CSV](data/isolation.csv) | [ZIP](data/isolation.zip) |
| [PO Wall methods](https://results.swarmbots.dev/#wall-methods) | 20–24 Dec 2026 | 8 methods on PO Wall Medium, γ = 0.99 | 21 new + 3 reused | [CSV](data/wall-methods.csv) | [ZIP](https://results.swarmbots.dev/wall-methods.zip) |
| [Zero-shot transfer](https://results.swarmbots.dev/#transfer) | 19 Dec 2026 | PO Wall Medium and FindOpening, 2–10 robots, two action modes | 6 from the mini evaluation | [CSV](data/transfer.csv) | [ZIP](data/transfer.zip) |
| [Discount study](https://results.swarmbots.dev/#discount) | 17–19 Dec 2026 | TMASAC on PO Wall Medium, γ = 0.99 or 0.995 | 6 | [CSV](data/discount.csv) | [ZIP](data/discount.zip) |
| [Mini eval](https://results.swarmbots.dev/#mini) | 24 Nov – 17 Dec 2026 | 8 methods × 4 tasks, γ = 0.995 | 96 | [CSV](data/mini.csv) | [ZIP](data/mini.zip) |

<details>
<summary>Archived study · Shared encoders on PO Wall Medium (24–27 Dec 2026)</summary>

The [5M study](https://results.swarmbots.dev/#wall-shared) covered three methods with three seeds each. The [2.5M pilot](https://results.swarmbots.dev/#wall-shared/pilot) used only seed 42 for each method. All 12 policies trained without an isolation penalty and recorded zero successes. The [isolation study](https://results.swarmbots.dev/#isolation) compares encoder settings at each penalty weight.

The [CSV](data/wall-shared.csv) and [ZIP](data/wall-shared.zip) contain both groups. Filter by `model_scale` to separate them. The 5M-2L and 2.5M presets allocate an additional 1M and 0.75M parameters to next-observation prediction, respectively.

</details>

## Findings

[Findings](https://results.swarmbots.dev/findings.html) groups related studies by question, newest results first. Each section links to the original experiments. Historical training results and preliminary evaluations are labelled separately.

List the studies that supply each finding in its HTML marker, for example `<!-- finding: discount wall-methods -->`. The build uses the latest result date among those studies. The timeline uses study start dates. Keep earlier context with the finding it explains. Findings with the same date retain their order in the template.

When publishing new data, review the conclusions in [findings.html](web/findings.html). Update an existing question when the new study addresses it. The [build helper](scripts/findings.py) calculates the tables from the validated study records, including the number of available seeds for incomplete conditions. Check the interpretation, study links and any reuse of earlier runs before publication.

## Compare runs

[Compare runs](https://results.swarmbots.dev/compare.html) opens the two discount conditions on PO Wall Medium. Select a task and choose whole configurations or individual training seeds. Search accepts a method, a seed, a discount factor or part of a revision. Filters narrow the list without removing curves already selected. Each study also links to the comparison for the selected result.

The chart shows the mean and optional population standard deviation across selected training seeds. Smoothing computes a trailing mean of the available bins within each seed before aggregation. Gaps remain missing. The final scores use the recorded checkpoint and do not depend on smoothing. Only the final scores change when selecting a wall height or transfer swarm size. The thesis provides historical averages under an earlier protocol. Its curves remain separate from seed-level estimates and final evaluations.

Copy the comparison link to preserve the task, selected runs, references, metric, test case and plot settings. SVG and PNG exports include the training curves and their legend. The CSV contains the displayed training series and both final action modes in the selected metric. Summary rows give the sample size, mean and population SD. Individual rows identify the training seed and fingerprint. Success and its SD use percent and percentage points, respectively.

The build derives the [run catalogue](https://results.swarmbots.dev/catalogue.json) from the validated study archives. Each training fingerprint occurs once. Transfer evaluations link to the original checkpoint. The comparison page filters metadata locally and loads the curves and scores for selected configurations from generated scripts under `runs/`. No database service or network connection is required to use a local build. The catalogue covers the published training studies. Research notes have separate measurement protocols. Older archives report the model preset without exact parameter counts.

## Research notes

[Research notes](https://results.swarmbots.dev/#research) report short experiments with their own protocols and limitations.

**25 December 2026 · [Model size and KL divergence in PPO](https://results.swarmbots.dev/#research/ppo-model-size)** compares the 2.5M and 5M shared-encoder presets at a fixed learning rate on PO Wall Medium. The [archived measurements](data/po-wall-medium-fixed-lr-kl.csv) cover 18 runs of 32,768 environment steps. Each row represents one rollout. The table uses `approx_kl_vs_rollout_after_1_updates`, averaged first over eight rollouts and then over three training seeds. The ratio divides the two unrounded means.

To repeat the experiment, run `python scripts/measure_ppo_kl.py measurements.csv` in a CUDA environment with [SwarmBots 0.1.0a5](https://github.com/brn-dev/swarmbots/tree/385be528eccd77bbb8cd075ab8979bc4bc1f12e5) installed. The [script](scripts/measure_ppo_kl.py) requires a new output file. The published runs used an RTX 5070 Ti and PyTorch 2.13.0+cu132. Repeated runs can differ slightly even with the same seeds. The site uses the archived CSV.

## Master’s thesis

The [historical study](https://results.swarmbots.dev/#thesis) predates the alpha benchmark. **The two versions are not directly comparable.** The [version notes](https://results.swarmbots.dev/#thesis/protocol) describe differences in the policies, simulator, rewards and evaluation procedures. The September 2026 entry in the timeline marks the [research archive release](https://github.com/brn-dev/msc-thesis-swarmbots-qcx-tmasac-nop-smb/blob/main/CITATION.cff).

- [Published tables](data/thesis.csv) cover the [thesis](https://dominikbaron.eu/thesis/MSc%20Thesis.pdf#page=59), Tables 5.1–5.4, C.2–C.6 and the hard-wall training results in § C.3. The build checks the CSV against the [transcription](data/thesis-tables.json). Success is in percent and its population SD in percentage points.
- [Training curves](https://results.swarmbots.dev/thesis-curves.csv) cover 65 runs from Table 5.1. At each million transitions, each run contributes the mean of its last ten finite logged EMA values up to that point. The curves report means and population SDs across runs. The final means match Table 5.1. Two return SDs (PO Wall TMASAC and FindOpening TMASAC+sLSTM) are just below 0.095 in the logs and appear as 0.10 in the thesis.
- The frozen evaluations used 69,120 episodes for transfer and 20,480 for disconnected starts. Success counts were checked against individual [evaluation records](https://github.com/brn-dev/msc-thesis-swarmbots-qcx-tmasac-nop-smb/tree/main/experiments). For the hard wall with connector control, the case files and thesis agree on 4,210 successes in 5,120 episodes. The archive’s separate global summary differs. One FindOpening transfer checkpoint has the filename `model_best.pt`.

The [aggregation script](scripts/summarize_thesis.py) runs from the original training log root. Its output contains only group statistics. Each point in [the saved curves](data/thesis-curves.json) contains mean return, return SD, mean success and success SD, in that order. The build checks every endpoint against the printed table. The dashboard keeps these historical data separate from alpha action modes and training seeds.

## Reading the alpha results

The [benchmark timeline](https://results.swarmbots.dev/#timeline) places experiments alongside selected changes and releases. The bars show each study’s date range, with markers for releases during that period. The transfer study uses the evaluation date because it reused existing policies.

Open **Changes since this snapshot** or **Study modifications** to review differences in training and evaluation. The [shared change log](data/changes.json) records which changes each source snapshot includes. The source version comes from the snapshot’s `pyproject.toml`. Each training record includes the exact source hash.

- **Mini eval** used [ff55338a](https://github.com/brn-dev/swarmbots/tree/ff55338a2167e712e5d997c195e0e6e549044b2d), which declares 0.1.0a3 and includes the simulator and learner code released in 0.1.0a4. Its wall critics lacked the climb indicator.
- **Discount study** and **PO Wall methods** used different modified snapshots of [7ac06498](https://github.com/brn-dev/swarmbots/tree/7ac06498dceaaf3cc5055785a7967342479ebfdc), both declaring 0.1.0a4. Both added the climb indicator for the critic. Only the methods snapshot also changed the default γ to 0.99. Compare discount factors within the discount study.
- The PO Wall methods table reuses the three feedforward TMASAC runs from 17–18 December in the discount study, which explicitly set γ = 0.99. The CSV and published ZIP include all 24 runs. The build combines the [21 original records](data/wall-methods.zip) with the matching entries from the [discount archive](data/discount.zip). Both studies refer to the same three runs in the catalogue.
- **Shared encoders** used [0.1.0a5](https://github.com/brn-dev/swarmbots/tree/385be528eccd77bbb8cd075ab8979bc4bc1f12e5). Compared with PO Wall methods, the shared presets change critic inputs and prediction features. MAT-QCX also uses two decoder blocks instead of one. These differences limit conclusions about encoder sharing alone.
- **Isolation penalty** compares MAT-Independent and feedforward TMASAC with shared or separate encoders. Each training step adds the weight (0, −0.0015, −0.003 or −0.005) times the fraction of active robots with no connection. Both evaluation modes set the weight to zero. The 31 December update includes all 48 MAT-Independent runs and six of 24 TMASAC runs with separate encoders. The 24 shared TMASAC runs are pending.

The original isolation runs use `snapshot.deb488100035`, based on [385be528](https://github.com/brn-dev/swarmbots/commit/385be528eccd77bbb8cd075ab8979bc4bc1f12e5). The [shared TMASAC preset](https://docs.swarmbots.dev/methods/?variant=tmasac__shared#architecture) uses `snapshot.552075e58783`. Its learner matches [77c5478c](https://github.com/brn-dev/swarmbots/commit/77c5478cb3093a609fd5a3c269153064785875dd).

Both training snapshots use the same experimental wall reward and connectivity measurements. The later [public wall implementation](https://github.com/brn-dev/swarmbots/commit/3b99d237d880354a8e114c48ccc3409cc1fb4050) supports the same PO Wall Medium settings. The [scenario guide](https://github.com/brn-dev/swarmbots/blob/3b99d237d880354a8e114c48ccc3409cc1fb4050/docs/scenarios.md#wall-isolation-penalty-and-connectivity) describes the weight and episode metrics.

The shared preset changes the input to the next-observation predictor and computes the actor and critic losses before either optimiser updates the weights. These differences limit conclusions about the effect of encoder sharing alone.

### Zero-shot transfer

The [transfer study](https://results.swarmbots.dev/#transfer) reuses the final TMASAC + sLSTM checkpoints from the mini evaluation, three per task. The study keeps the weights and observation normalization fixed. Training used four or five robots. At test time, each policy controlled groups of two through ten robots.

For each size, 50 held-out seeds (1,000,000–1,000,049) generated connected starting configurations. Training allowed missing connections, so even the four- and five-robot tests change the starting distribution. Connection patterns can recur across seeds. The robots could connect and disconnect during the episode.

Each checkpoint ran 512 episodes per size and action mode, giving 55,296 episodes on an NVIDIA GeForce RTX 5080. The evaluation used rollout seed 2,000,000 and the first episode in each parallel simulation, with a 500-step limit. The two action modes shared starts. The evaluation checked that the task settings and initial public observations matched. The inference wrapper allowed up to ten robots without changing the learned parameters.

The table gives the mean and population standard deviation across three training seeds. The change column subtracts the deterministic score from the stochastic score before rounding. The last two columns count pairs where only one mode succeeded. All checkpoints used a single rollout seed, so these results cannot quantify the effect of drawing a different test population.

The [thesis experiment](https://dominikbaron.eu/thesis/MSc%20Thesis.pdf#page=63) used an older simulator, a different episode limit and a feedforward policy on PO Wall. Use the [project homepage](https://swarmbots.dev/#generalization) to view the two studies separately.

### Training and final evaluation

Dates span the earliest recorded training window through completion of the last evaluated run, in UTC.

Select a score to inspect the individual policies and their training curves. Deterministic and stochastic actions are evaluated separately on the same final checkpoint. Each test case uses 256 first episodes per evaluation seed, from 1000 through 1004. The dashboard averages over completed **training seeds** and reports population standard deviations for two or more seeds. Success rates appear as percentages, with deviations in percentage points. Return shading is relative to each task because the reward scales differ.

- **WallMixed** samples either a 30 cm or a 40 cm wall at reset. Each checkpoint is tested separately at both heights. The combined score weights them equally. The pooled CSV rows summarize the same episodes as the two height rows.
- **FindOpening** and **PO Wall Medium** use the registered task settings at the recorded revisions except for the isolation experiment described above.
- **PayloadGoalSequence** uses a custom fixed starting orientation, three ordered goals, additional goal and payload observations, a smooth approach potential and partial reward for holding. The archive records the exact overrides.
- MAPPO, MASAC and MATD3 use Deep Set critics here. TMASAC Dec uses a decentralized actor. The CSV includes the exact preset names for all methods.

## Data

The [transfer CSV](data/transfer.csv) has one row per task, swarm size and training seed. Each row gives both scores and the four possible paired outcomes. The [archive](data/transfer.zip) has one JSON file per task, size, training seed and mode. The `returns`, `lengths` and `successes` arrays use parallel simulation order. Match modes by task, size, training seed and array index. The build recomputes all scores from those arrays and checks the six checkpoint hashes against the mini evaluation.

In each training study, a CSV row identifies a training run, action mode and evaluation case. The `seed` column is the training seed. The `*_sd_eval_seeds` columns describe dispersion across **evaluation seeds** within that run. For pooled results, cases are averaged within each evaluation seed first. CSV success rates and their deviations are fractions from 0 to 1.

Training archives contain a JSON file per completed run, named by its fingerprint. Each record includes the source and checkpoint hashes, task settings, model scale, training budget, actual steps and runtime versions. The recorded package version alone cannot identify a modified source snapshot.

- `evaluations[mode][case]` contains five seed records. Each has 256 aligned episode returns, lengths and success flags in environment order.
- `curve` contains pairs of training return and success percentage. Each point pools logged training windows ending in the corresponding two-million-step interval, weighted by the episode count for each metric. Empty intervals are null. Windows ending beyond the training target are excluded. The final evaluation uses the actual last checkpoint, including any batch overshoot.
- The isolation CSV separates training and evaluation weights. In the ZIP, `connected_fraction` gives the mean fraction of active robots with a connection in each training interval, weighted by episode length.

## Preview and update

Python 3.11 or later is sufficient. From the repository root, run

```sh
python -m unittest discover -s tests
python scripts/build.py
```

Open `_site/index.html` directly in a browser. The site works offline. The build recomputes scores from the episodes and checks the CSVs, seed coverage and task settings against [the study definitions](data/studies.json).

For the optional browser checks, run `node tests/compare.cjs` after building with Playwright and Chromium available. Set `PLAYWRIGHT_BROWSER_CHANNEL=msedge` to use an installed Edge browser.

To rebuild the transfer archive from a completed evaluation directory with `summary.json` and `cells/`, run `python scripts/transfer.py /path/to/evaluation` followed by `python scripts/build.py --refresh-csv`. The build also writes [transfer.json](https://results.swarmbots.dev/transfer.json) for the homepage.

To add a training study, run the exporter on the machine that holds the completed scheduler batches and checkpoints. Provide one or more batch directories containing `manifest.json` and `jobs/`.

```sh
python scripts/export.py /path/to/finished-batch -o data/my-study.zip
```

Register the study and its comparison guidance in [studies.json](data/studies.json). Studies normally use a single source snapshot. The isolation study records a reviewed snapshot for each preset in `variant_revisions` because shared TMASAC required a later implementation. The build checks each run against the declared revision and requires matching task settings and evaluation conditions. The exporter reads each batch’s `source/pyproject.toml`, first logged training window and completion record. The build derives the date range from the exported records.

### Refreshing an ongoing study

Updates are manual. Define the full set of conditions and seeds in [studies.json](data/studies.json) and set `"ongoing": true`. To refresh the isolation archive, run

```sh
python scripts/export.py --ongoing /path/to/original-queue /path/to/shared-tmasac-queue -o data/isolation.zip
```

The exporter skips jobs without `completion.json` and validates every completed run. Review the observations in `studies.json` and [Findings](web/findings.html), update `reviewed_on` in [changes.json](data/changes.json) and run `python scripts/build.py --refresh-csv`. Check the counts and dates in the table above against the new CSV and review the preview before publishing. Once all planned runs finish, remove the ongoing flag and export both queues again without `--ongoing`.

### Adding a research note

Add an entry to [notes.json](data/notes.json) with a unique, stable `key`. The newest note appears at `#research`. Each note retains its own `#research/<key>` link. Keep the original `date` and add `updated` when revising a note. Both dates use YYYY-MM-DD. A note records the release, source revision, observation, evidence, interpretation, limitations, setup and measurement procedure.

Store the measurement `csv` under `data/` and an optional reproduction `script` under `scripts/`. The optional `related` field links a study by key, with `context` explaining differences in protocol. Notes appear separately from study tabs and the shared timeline. The PPO note adds a table calculated from the CSV by [ppo_kl.py](scripts/ppo_kl.py). A text-only finding with a CSV needs no custom renderer.

### Keeping comparisons current

1. Record each material change once in [changes.json](data/changes.json). Give it a stable ID, a short title and an explanation of how it affects comparisons. Include `tasks` for changes limited to specific benchmark IDs. Add a `date` and an `evidence` label such as “Training snapshot” or “Development review” for the timeline. Use `context` for study-specific implications. Once a change ships, set `released_in` to the matching release milestone version and retain the original date.
2. Under `included_changes`, map each new full `source_revision` to the change IDs already present in that snapshot. Include any worktree suffix. The build shows each relevant change that the snapshot lacks, so a new change can reach many older studies at once.
3. Check the study-specific guidance, set the comparison `reference` and update `reviewed_on`. The build flags unknown snapshots and reviews older than the results.
4. Run `python scripts/build.py --refresh-csv` after adding run data. Inspect the CSV and preview before committing. Changes to comparison notes alone only need a normal build.

Keep raw scheduler directories, checkpoint files and videos outside this repository.

The timeline automatically includes all studies and comparison changes. Use `milestones` for historical development commits and release summaries. Each entry takes a date, title, detail and either a full `commit` hash or a `release` version without the leading v. Use the date in the release changelog for releases. The study keys `timeline` and `research` are reserved.

### Sharing the timeline

The same build writes [timeline.json](https://results.swarmbots.dev/timeline.json) for the project homepage. The feed contains `version` (currently `1`), `reviewed_on` and an `events` array, newest first. Each event has a UTC `date` (`YYYY-MM-DD`), `kind` (`study`, `release` or `change`), `title`, `detail`, absolute `url` and boolean `featured`.

Each study has a `study` key. Alpha studies use their first training date or, for re-evaluations, their first evaluation date. Completed studies include an inclusive `end_date`. The thesis uses its archive release date for both dates. Ongoing studies omit `end_date` and include `ongoing: true`, `updated_on` (the latest completed run’s UTC date), `completed` and `planned` run counts.

Releases include the `release` version and development milestones include the `commit` hash. Changes with a `released_in` version link to the corresponding release notes. By default, the feed features studies and releases. Set `featured` to `true` or `false` on an entry in `studies.json` or `changes.json` to override that choice. The complete timeline always includes every event.

To archive a study, set `"archived": true` in `studies.json` to remove its experiment tab and `"featured": false` to omit it from homepage highlights. The timeline, direct links, downloads and Compare runs remain available. The optional `follow_up` field links to another study by key.

The [Pages workflow](.github/workflows/pages.yml) validates pull requests and deploys the site on pushes to `main`. Select **GitHub Actions** as the source in [Pages settings](https://github.com/brn-dev/swarmbots-results/settings/pages).
