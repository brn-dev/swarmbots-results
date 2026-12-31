"""Populate the editorial findings page from the same validated scores as the dashboard."""

from datetime import date
from html import escape
from statistics import mean
from string import Template

from export import Record, require

WALL = "SwarmBots-POWallMedium-v0"
OPENING = "SwarmBots-FindOpening-v0"


def cells(study: Record, variant: str, *, gamma: float = 0.99, model: str = "5M-2L NOP1M") -> Record:
    (row,) = (
        row for row in study["rows"]
        if (row["variant"], row["gamma"], row["model"]) == (variant, gamma, model)
    )
    return row["cells"]


def rates(runs: list[Record], case: str = "default") -> list[float]:
    return [run["scores"]["deterministic"][case][1] for run in runs]


def score(values: list[float], *, planned: int = 3) -> str:
    if not values:
        return '<td class="missing">Pending</td>'
    pct = mean(values)
    partial = f" <small>({len(values)} of {planned} seeds)</small>" if len(values) < planned else ""
    return f'<td class="rate" style="--rate:{pct:.2f}%">{pct:.2f}%{partial}</td>'


def mini_rows(study: Record) -> str:
    methods = [cells(study, v, gamma=0.995) for v in ("tmasac__slstm", "mappo__deepset_critic")]
    rows = []
    for task, (name, *_) in study["tasks"].items():
        case = "pooled" if task == "SwarmBots-WallMixed-v0" else "default"
        scores = "".join(score(rates(method[task], case)) for method in methods)
        rows.append(f'<tr><th scope="row">{escape(name)}</th>{scores}</tr>')
    return "".join(rows)


def discount_rows(study: Record) -> str:
    rows = []
    for gamma in (0.995, 0.99):
        values = rates(cells(study, "tmasac", gamma=gamma)[WALL])
        rows.append(
            f'<tr><th scope="row">{gamma}</th><td>{min(values):.2f}–{max(values):.2f}%</td>{score(values)}</tr>'
        )
    return "".join(rows)


def isolation_rows(study: Record) -> str:
    labels = {
        "mat_ind__shared": "MAT-IND · shared encoder",
        "mat_ind": "MAT-IND · separate encoders",
        "tmasac": "TMASAC · separate encoders",
        "tmasac__shared": "TMASAC · shared encoder",
    }
    sections = []
    for variant in dict.fromkeys(row["variant"] for row in study["rows"]):
        models = [cells(study, variant, model=m) for m in ("2.5M NOP0.75M", "5M-2L NOP1M")]
        rows = []
        for weight in study["sweep"]["values"]:
            runs = [model[str(weight)] for model in models]
            if any(runs):
                scores = "".join(score(rates(group), planned=len(study["seeds"])) for group in runs)
                label = str(weight).replace("-", "−")
                rows.append(f'<tr><th scope="row">{label}</th>{scores}</tr>')
        if rows:
            heading = f'<tr><th scope="rowgroup" colspan="3">{labels[variant]}</th></tr>'
            sections.append(f'<tbody>{heading}{"".join(rows)}</tbody>')
    return "".join(sections)


def transfer_summary(study: Record) -> Record:
    points = {(task, p["units"]): p["runs"] for task, data in study["transfer"].items() for p in data["points"]}
    rows = []
    for size, mode in ((5, "deterministic"), (10, "deterministic"), (10, "stochastic")):
        scores = "".join(score([100 * r[mode]["success_rate"] for r in points[task, size]]) for task in (WALL, OPENING))
        rows.append(f'<tr><th scope="row">{size} · {mode.title()}</th>{scores}</tr>')
    paired = [r["paired"] for r in points[OPENING, 10]]
    gains = [p["stochastic_only"] - p["deterministic_only"] for p in paired]
    return dict(
        transfer_rows="".join(rows),
        gain=sum(gains),
        largest_gain=max(gains),
        trials=f'{len(gains) * study["episodes_per_seed"]:,}',
    )


def order_findings(template: str, studies: dict[str, Record]) -> str:
    """Keep related material together and preserve editorial order for equal dates."""
    content, end, footer = template.partition("<!-- end findings -->")
    header, *blocks = content.split("<!-- finding:")
    require(bool(end and blocks), "Missing findings markers")
    dated = []
    for block in blocks:
        sources, marker, body = block.partition("-->")
        keys = sources.split()
        require(bool(marker and keys) and all(key in studies for key in keys), f"Invalid finding sources: {sources}")
        latest = max(date.fromisoformat(studies[key]["last_date"]) for key in keys)
        label = latest.strftime("%d %b %Y").lstrip("0")
        stamp = f'<time datetime="{latest.isoformat()}">{label}</time>'
        dated.append((latest, body.replace("$latest", stamp)))
    dated.sort(key=lambda item: item[0], reverse=True)
    return header + "".join(body for _, body in dated) + footer


def render_findings(template: str, studies: list[Record]) -> str:
    by_key = {s["key"]: s for s in studies}
    mini = by_key["mini"]
    isolation = by_key["isolation"]
    progress = ""
    if isolation["ongoing"]:
        progress = (
            f'<span class="ongoing">Preliminary</span> '
            f'{isolation["completed"]} of {isolation["planned"]} runs published'
        )
    (thesis,) = (
        r for r in by_key["thesis"]["tables"]["main_100m"]
        if r["task"] == "PO-wall" and r["method"] == "MAT-IND"
    )
    wall = by_key["wall-methods"]
    recurrent = mean(rates(cells(wall, "tmasac__slstm")[WALL]))
    require(wall["reuse"]["study"] == "discount", "Review the TMASAC comparison in Findings")
    return Template(order_findings(template, by_key)).substitute(
        mini_rows=mini_rows(mini),
        feedforward=f'{mean(rates(cells(mini, "tmasac", gamma=0.995)[WALL])):.2f}%',
        with_memory=f'{mean(rates(cells(mini, "tmasac__slstm", gamma=0.995)[WALL])):.2f}%',
        discount_rows=discount_rows(by_key["discount"]),
        recurrent=f"{recurrent:.2f}%",
        thesis_rate=f'{thesis["success_percent"][0]:.2f}%',
        progress=progress,
        isolation_rows=isolation_rows(isolation),
        **transfer_summary(by_key["transfer"]),
    )
