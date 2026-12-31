"use strict";

const thesisPdf = "https://dominikbaron.eu/thesis/MSc%20Thesis.pdf#page=";
const thesisMethods = {
  "MAPPO": 44, "MAT original decoder": 45, "MAT-QCX": 46, "MAT-IND": 47,
  "R-MAT-IND": 47, "TMASAC": 48, "TMASAC+sLSTM": 49
};

function commitLink(id) {
  const link = document.createElement("a");
  link.href = "https://github.com/brn-dev/swarmbots/commit/" + encodeURIComponent(id);
  link.textContent = id.slice(0, 8);
  return link.outerHTML;
}

function methodLink(variant, label, iconOnly = false) {
  const href = "https://docs.swarmbots.dev/methods/?variant=" + encodeURIComponent(variant) + "#architecture";
  return methodAnchor(href, label, "Current architecture · " + variant, iconOnly);
}

function thesisMethodLink(label, iconOnly = false) {
  return methodAnchor(thesisPdf + thesisMethods[label], label, label + " in the thesis (PDF)", iconOnly);
}

function methodAnchor(href, label, title, iconOnly) {
  const link = document.createElement("a");
  link.href = href;
  link.title = title;
  link.className = "method-link";
  link.target = "_blank";
  link.rel = "noopener";
  link.textContent = iconOnly ? "↗" : label;
  if (iconOnly) link.setAttribute("aria-label", link.title);
  return link.outerHTML;
}
