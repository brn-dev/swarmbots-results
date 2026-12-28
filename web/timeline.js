"use strict";

const eventTypes = {all: "All", change: "Changes", release: "Releases", study: "Studies"};
const sourceRepo = "https://github.com/brn-dev/swarmbots";
let eventType = "all", newestFirst = true;

function releaseLink(version, text) {
  return '<a href="' + sourceRepo + '/blob/v' + version + '/CHANGELOG.md">' + text + ' ↗</a>';
}

function eventCard(event) {
  const {kind, date, commit, release} = event;
  const experiment = kind === "study" && studies.find(s => s.key === event.study);
  const day = utcDate.format(new Date(date));
  let title = event.title, detail = event.detail, label, link = "", context = "";
  if (experiment) {
    title = experiment.name;
    detail = experiment.description;
    if (experiment.archive_date) {
      label = "Historical study · Archive release";
    } else if (experiment.archived) {
      label = "Archived study · " + experiment.completed + " runs";
    } else {
      const models = experiment.seeds.length * Object.keys(experiment.tasks).length;
      label = experiment.transfer ? "Study · " + models + " checkpoints re-evaluated" :
        experiment.ongoing ? "Ongoing · " + experiment.completed + " of " + experiment.planned + " runs" :
        experiment.reuse ? "Study · " + (experiment.completed - experiment.reuse.count) + " new runs + " +
          experiment.reuse.count + " reused" :
        "Study · " + experiment.completed + " runs";
    }
    link = '<a href="#' + experiment.key + '">Open results →</a>';
  } else if (release) {
    label = "Release · " + release;
    link = releaseLink(release, "Release notes");
  } else if (commit) {
    label = "Development";
    link = '<a href="' + sourceRepo + '/commit/' + commit + '">Commit ' + commit.slice(0, 8) + ' ↗</a>';
  } else {
    label = event.evidence;
    link = event.released_in ? releaseLink(event.released_in, "Released in " + event.released_in) : "Unreleased";
    if (event.context) context = '<p class="event-context">' + esc(event.context) + '</p>';
  }
  return '<li class="event ' + kind + '">' +
    '<div class="event-date"><time datetime="' + date + '">' + day + '</time>' +
      (experiment?.ongoing ? '<small>Updated ' + utcDate.format(new Date(experiment.last_date)) + '</small>' :
        experiment && date !== experiment.last_date ? '<small>to ' + utcDate.format(new Date(experiment.last_date)) + '</small>' : '') + '</div>' +
    '<article><div class="event-meta"><span>' + esc(label) + '</span>' + link + '</div>' +
    '<h2>' + esc(title) + '</h2><p>' + esc(detail) + '</p>' + context + '</article></li>';
}

function renderEvents() {
  const events = timelineEvents.filter(e => eventType === "all" || e.kind === eventType);
  if (!newestFirst) events.reverse();
  $("events").innerHTML = events.map(eventCard).join("");
  for (const button of $("event-filter").children) {
    button.setAttribute("aria-pressed", button.dataset.type === eventType);
  }
  $("order").textContent = newestFirst ? "Newest first ↓" : "Oldest first ↑";
  $("event-count").textContent = events.length + " events, " + (newestFirst ? "newest first" : "oldest first");
}

function studyWindows() {
  const byStart = studies.filter(s => !s.archive_date).sort((a,b) => a.first_date.localeCompare(b.first_date));
  const first = byStart[0].first_date;
  const last = byStart.map(s => s.last_date).sort().at(-1);
  // Whole UTC days keep both endpoints visible, including single-day studies.
  const day = 86400000;
  const duration = Date.parse(last) - Date.parse(first) + day;
  const position = date => 100 * (Date.parse(date) - Date.parse(first)) / duration;
  const releases = timelineEvents.filter(e => e.release && e.date >= first && e.date <= last);
  const markers = releases.map(e => '<i style="left:' + position(e.date) + '%"></i>').join("");
  const bars = byStart.map(s => {
    const start = position(s.first_date);
    const width = position(s.last_date) + 100 * day / duration - start;
    return '<a class="window" href="#' + s.key + '"><strong>' + esc(s.name) + ' ↗</strong>' +
      '<span>' + dateRange(s) + '</span><div class="track" aria-hidden="true">' +
      '<div style="width:' + width + '%;left:' + start + '%"></div>' + markers + '</div></a>';
  });
  const legend = releases.map(e => '<p class="milestone">' + esc(e.release) + ' released on ' +
    utcDate.format(new Date(e.date)) + '</p>');
  $("windows").innerHTML = bars.join("") + legend.join("");
}

function showTimeline() {
  if ($("event-filter").children.length) return;
  $("timeline-caption").textContent = "Selected changes, releases and experiments through " +
    utcDate.format(new Date(studies[0].history.reviewed_on)) + ".";
  $("event-filter").innerHTML = Object.entries(eventTypes).map(([type, name]) =>
    '<button type="button" data-type="' + type + '">' + name + '</button>').join("");
  $("event-filter").addEventListener("click", e => {
    const button = e.target.closest("button");
    if (!button) return;
    eventType = button.dataset.type;
    renderEvents();
  });
  $("order").addEventListener("click", () => {
    newestFirst = !newestFirst;
    renderEvents();
  });
  renderEvents();
  studyWindows();
}
