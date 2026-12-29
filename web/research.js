"use strict";

function showResearchNote(key) {
  const note = researchNotes.find(item => item.key === key) ?? researchNotes[0];
  const link = "#research/" + note.key;
  const date = day => '<time datetime="' + day + '">' + utcDate.format(new Date(day)) + '</time>';
  document.title = note.title + " · Research notes · SwarmBots";
  $("research-title").textContent = note.title;
  $("note-meta").innerHTML =
    '<span>' + esc(note.status) + '</span>' + date(note.date) +
    (note.updated ? '<span>Updated ' + date(note.updated) + '</span>' : '') +
    '<a href="' + sourceRepo + '/tree/' + note.revision + '">SwarmBots ' + esc(note.version) +
    ' · ' + note.revision.slice(0, 8) + ' ↗</a><a href="' + link + '">Permalink</a>';
  $("note-csv").href = note.csv;
  $("note-script").hidden = !note.script;
  if (note.script) $("note-script").href = note.script;
  for (const field of ["observation", "evidence", "interpretation", "limitations"]) {
    $(field).textContent = note[field];
  }
  $("measurement").open = false;
  $("method-text").innerHTML = note.method.map(text => '<p>' + esc(text) + '</p>').join("");
  $("note-setup").innerHTML = Object.entries(note.setup).map(([name, value]) =>
    '<div><dt>' + esc(name) + '</dt><dd>' + esc(value) + '</dd></div>').join("");
  const related = studies.find(item => item.key === note.related);
  $("note-related").hidden = !related;
  if (related) {
    $("note-related").innerHTML = '<h3>Related experiment</h3><a href="#' + related.key + '">' +
      esc(related.name) + ' →</a>' + (note.context ? '<p>' + esc(note.context) + '</p>' : '');
  }
  $("more-notes").hidden = researchNotes.length < 2;
  $("note-links").innerHTML = researchNotes.filter(item => item !== note).map(item =>
    '<li><a href="#research/' + item.key + '">' + esc(item.title) + '</a>' + date(item.date) + '</li>').join("");
  $("kl-results").hidden = !note.kl;
  if (note.kl) showKL(note.kl);
}

function showKL(rows) {
  const buttons = [...$("kl-seed").children];
  const maximum = Math.max(...rows.flatMap(row => [...row.small, ...row.large]));
  const cell = value => '<td><span style="--width:' + (100 * value / maximum) + '%">' +
    (value * 1e5).toFixed(2) + '</span></td>';
  function display(index) {
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", i === index));
    const value = values => index === 0 ? average(values) : values[index - 1];
    $("kl-means").innerHTML = rows.map(row => {
      const small = value(row.small), large = value(row.large);
      return '<tr><th scope="row">' + methodLink(row.variant, row.label) + '</th>' + cell(small) + cell(large) +
        '<td>' + (large / small).toFixed(2) + '×</td></tr>';
    }).join("");
    $("kl-caption").textContent = (index === 0 ? "Mean across three seeds" : "Seed " + buttons[index].textContent) +
      " · Each seed contributes the mean KL divergence after the first optimizer step across eight rollouts. Ratios use unrounded values.";
  }
  buttons.forEach((button, i) => button.onclick = () => display(i));
  display(0);
}
