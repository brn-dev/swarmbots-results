"use strict";

window.comparisonPlot = (() => {
  const plots = new WeakMap();
  const font = '"Segoe UI", "Helvetica Neue", Arial, sans-serif';
  const ink = "#142d30", slate = "#51646a";

  function add(parent, name, attributes, text) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    parent?.append(node);
    return node;
  }

  function stepLabel(value) {
    if (value >= 1e6) return +(value / 1e6).toFixed(3) + "M";
    if (value >= 1000) return +(value / 1000).toFixed(3) + "k";
    return String(value);
  }

  function interval(span, count) {
    const target = span / count;
    const unit = 10 ** Math.floor(Math.log10(target));
    return [1, 2, 2.5, 5, 10].find(n => n * unit >= target) * unit;
  }

  function range({series, percent, showBand, showSeeds}) {
    if (percent) return {low:0, high:100, spacing:25};
    let min = 0, max = 0;
    for (const {points} of series) {
      for (const {mean, sd, seeds} of points) {
        if (Number.isFinite(mean)) {
          const spread = showBand && Number.isFinite(sd) ? sd : 0;
          min = Math.min(min, mean - spread);
          max = Math.max(max, mean + spread);
        }
        if (showSeeds) {
          const values = seeds.filter(Number.isFinite);
          min = Math.min(min, ...values);
          max = Math.max(max, ...values);
        }
      }
    }
    const spacing = interval(max - min || 1, 5);
    const low = Math.floor(min / spacing) * spacing;
    const high = Math.ceil(max / spacing) * spacing;
    return {low, high:high === low ? 1 : high, spacing};
  }

  // Keep the gaps in the mean, seed traces and uncertainty bands independent.
  function segments(points, value) {
    const parts = [];
    let part;
    for (const p of points) {
      if (!Number.isFinite(value(p))) {
        part = null;
        continue;
      }
      if (!part) parts.push(part = []);
      part.push(p);
    }
    return parts;
  }

  function render(options, width, height) {
    const {series, percent, showSeeds, showBand} = options;
    const {low, high, spacing} = range(options);
    const steps = [...new Set(series.flatMap(s => s.points.map(p => p.x)))].sort((a,b) => a-b);
    const end = steps.at(-1) || 1;
    const left = 43, right = width - 19, top = 14, bottom = height - 46;
    const x = step => left + (right-left) * step / end;
    const y = v => bottom - (bottom-top) * (v-low) / (high-low);
    const svg = add(null, "svg", {width, height, viewBox:"0 0 " + width + " " + height});
    svg.style.cssText = "display:block;width:100%;font:12px " + font + ";fill:" + slate;
    const dx = interval(end, Math.max(2, Math.floor((right-left) / 86)));
    const ticks = [0];
    for (let t = dx; t < end - dx * .55; t += dx) ticks.push(t);
    ticks.push(end);
    for (const t of ticks) {
      add(svg, "line", {x1:x(t), x2:x(t), y1:top, y2:bottom, stroke:"#eff3f2"});
      add(svg, "text", {x:x(t), y:bottom+19, "text-anchor":"middle"}, stepLabel(t));
    }
    add(svg, "text", {x:(left+right)/2, y:height-4, "text-anchor":"middle"}, "Environment steps");
    for (let i = 0; i <= Math.round((high-low)/spacing); i++) {
      const v = +(low + i*spacing).toPrecision(8);
      add(svg, "line", {x1:left, x2:right, y1:y(v), y2:y(v), stroke:v ? "#e0e7e5" : "#b7c8c4"});
      add(svg, "text", {x:left-8, y:y(v)+4, "text-anchor":"end"}, v + (percent ? "%" : ""));
    }

    const traces = add(svg, "g", {"stroke-linecap":"round", "stroke-linejoin":"round", fill:"none"});
    const means = add(svg, "g", {"stroke-linecap":"round", "stroke-linejoin":"round", fill:"none"});
    const xy = (p, value) => x(p.x).toFixed(2) + "," + y(value).toFixed(2);
    for (const {points, color, seedLabels} of series) {
      if (showBand) {
        for (const part of segments(points, p => Number.isFinite(p.mean) ? p.sd : null)) {
          const upper = part.map(p => xy(p, Math.min(high, p.mean + p.sd)));
          const lower = part.map(p => xy(p, Math.max(low, p.mean - p.sd))).reverse();
          add(traces, "polygon", {points:upper.concat(lower).join(" "), fill:color, opacity:.13});
        }
      }
      function line(parent, value, weight, opacity) {
        for (const part of segments(points, value)) {
          if (part.length === 1) {
            const p = part[0];
            add(parent, "circle", {cx:x(p.x), cy:y(value(p)), r:weight, fill:color, opacity});
          } else {
            const vertices = part.map(p => xy(p, value(p))).join(" ");
            add(parent, "polyline", {points:vertices, stroke:color, "stroke-width":weight, opacity});
          }
        }
      }
      if (showSeeds && seedLabels.length > 1) {
        seedLabels.forEach((_, i) => line(traces, p => p.seeds[i], 1.15, .36));
      }
      line(means, p => p.mean, 2.4, 1);
    }
    return {svg, steps, x, y, top, bottom};
  }

  function draw(container, options) {
    const width = container.clientWidth;
    if (!width) return false;
    if (!options.series.some(s => s.points.some(p => Number.isFinite(p.mean)))) {
      plots.delete(container);
      container.textContent = "No recorded training windows.";
      return false;
    }
    const height = Math.round(Math.min(334, Math.max(244, width * .44)));
    const {svg, steps, x, y, top, bottom} = render(options, width, height);
    plots.set(container, options);
    const control = document.createElement("div");
    control.tabIndex = 0;
    control.setAttribute("role", "slider");
    control.setAttribute("aria-label", options.title + " by training step");
    control.setAttribute("aria-valuemin", steps[0]);
    control.setAttribute("aria-valuemax", steps.at(-1));
    svg.setAttribute("aria-hidden", "true");
    const cursor = add(svg, "g", {});
    const tip = document.createElement("div");
    tip.setAttribute("aria-hidden", "true");
    tip.style.cssText = "position:absolute;top:3px;pointer-events:none;background:#142d30;color:white;" +
      "font-size:12px;line-height:1.55;border-radius:7px;padding:8px 11px;max-width:100%;width:max-content;z-index:1";
    if (width < 340) {
      tip.style.fontSize = "11px";
      tip.style.padding = "6px";
    }
    control.append(svg, tip);
    container.replaceChildren(control);
    const lookup = options.series.map(s => new Map(s.points.map(p => [p.x, p])));
    let index = steps.length - 1;

    function show(i) {
      index = Math.max(0, Math.min(i, steps.length-1));
      const step = steps[index], pixel = x(step);
      cursor.replaceChildren();
      add(cursor, "line", {x1:pixel, x2:pixel, y1:top, y2:bottom, stroke:slate, "stroke-dasharray":"3 3"});
      cursor.setAttribute("visibility", "visible");
      const text = [step.toLocaleString("en-US") + " steps"];
      tip.replaceChildren(text[0]);
      options.series.forEach(({name:shortLabel, label, color, seedLabels}, j) => {
        const point = lookup[j].get(step);
        const valid = Number.isFinite(point?.mean);
        if (valid) add(cursor, "circle", {cx:pixel, cy:y(point.mean), r:4, fill:color, stroke:"white", "stroke-width":1.5});
        const value = valid ? point.mean.toFixed(2) + (options.percent ? "%" : "") : "—";
        const row = document.createElement("div");
        row.style.cssText = "display:flex;align-items:center;gap:5px";
        const dot = document.createElement("i");
        dot.style.cssText = "flex:none;width:8px;height:8px;border-radius:50%;border:1px solid #ffffff70";
        dot.style.backgroundColor = color;
        const name = document.createElement("span");
        name.style.cssText = "white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:1";
        name.textContent = shortLabel;
        row.append(dot, name, value);
        tip.append(row);
        text.push(label + " " + value);
        if (options.showSeeds && seedLabels.length > 1 && point && options.series.length <= 4) {
          const seeds = document.createElement("div");
          seeds.style.cssText = "font-size:11px;color:#d0e7e1;padding-left:16px";
          seeds.textContent = seedLabels.map((s,k) => s + " · " +
            (Number.isFinite(point.seeds[k]) ? point.seeds[k].toFixed(2) + (options.percent ? "%" : "") : "—")
          ).join("  /  ");
          tip.append(seeds);
          text.push(seeds.textContent);
        }
      });
      tip.hidden = false;
      const offset = pixel > width/2 ? pixel - tip.offsetWidth - 10 : pixel + 10;
      tip.style.left = Math.max(0, Math.min(width - tip.offsetWidth, offset)) + "px";
      control.setAttribute("aria-valuenow", step);
      control.setAttribute("aria-valuetext", text.join(", "));
    }
    function hide() {
      tip.hidden = true;
      cursor.setAttribute("visibility", "hidden");
    }
    control.onpointermove = control.onpointerdown = event => {
      const pixel = event.clientX - svg.getBoundingClientRect().left;
      const nearest = steps.reduce((best, step, i) =>
        Math.abs(x(step) - pixel) < Math.abs(x(steps[best]) - pixel) ? i : best, 0);
      if (tip.hidden || nearest !== index) show(nearest);
    };
    control.onfocus = () => show(index);
    control.onblur = control.onpointerleave = control.onpointercancel = hide;
    control.onkeydown = event => {
      const next = {ArrowLeft:index-1, ArrowDown:index-1, ArrowRight:index+1, ArrowUp:index+1, Home:0, End:steps.length-1};
      if (event.key === "Escape") hide();
      if (Object.hasOwn(next, event.key)) {
        event.preventDefault();
        show(next[event.key]);
      }
    };
    show(index);
    hide();
    return true;
  }

  function figure(options) {
    const width = 1000, margin = 30;
    const svg = add(null, "svg", {width, "font-family":font, fill:ink});
    add(svg, "rect", {width:"100%", height:"100%", fill:"white"});
    const ctx = document.createElement("canvas").getContext("2d");
    let current = margin;
    function paragraph(text, size, weight, fill) {
      ctx.font = weight + " " + size + "px " + font;
      const lines = [""];
      for (const word of text.split(/\s+/)) {
        const combined = (lines.at(-1) + " " + word).trim();
        if (ctx.measureText(combined).width > width - 2*margin) lines.push(word);
        else lines[lines.length-1] = combined;
      }
      for (const line of lines) {
        current += size;
        add(svg, "text", {x:margin, y:current, "font-size":size, "font-weight":weight, fill}, line);
        current += 6;
      }
    }
    paragraph(options.title, 24, 600, ink);
    if (options.subtitle) paragraph(options.subtitle, 15, 400, slate);
    const chart = render(options, width - 2*margin, 375).svg;
    chart.style.removeProperty("width");
    chart.setAttribute("x", margin);
    chart.setAttribute("y", current + 14);
    svg.append(chart);
    current += 420;
    ctx.font = "14px " + font;
    let x = margin;
    for (const {label:method, color, seedLabels, n} of options.series) {
      const sample = seedLabels.length ? (seedLabels.length > 1 ? "seeds " : "seed ") + seedLabels.join(", ") : "n = " + n;
      const label = method + " (" + sample + ")";
      const item = ctx.measureText(label).width + 34;
      if (x > margin && x + item > width - margin) {
        x = margin;
        current += 26;
      }
      add(svg, "line", {x1:x, x2:x+23, y1:current-5, y2:current-5, stroke:color, "stroke-width":3});
      add(svg, "text", {x:x+32, y:current, "font-size":14}, label);
      x += item + 24;
    }
    const height = current + margin;
    svg.setAttribute("height", height);
    svg.setAttribute("viewBox", "0 0 " + width + " " + height);
    return new Blob([new XMLSerializer().serializeToString(svg)], {type:"image/svg+xml;charset=utf-8"});
  }

  async function rasterize(blob) {
    const image = new Image();
    image.src = URL.createObjectURL(blob);
    try {
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = image.naturalWidth * 2;
      canvas.height = image.naturalHeight * 2;
      canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
      const png = await new Promise(resolve => canvas.toBlob(resolve, "image/png"));
      if (!png) throw new Error("The browser could not encode the image.");
      return png;
    } finally {
      URL.revokeObjectURL(image.src);
    }
  }

  async function download(container, format, filename) {
    const options = plots.get(container);
    if (!options || !container.querySelector("svg")) throw new Error("Select training curves to export.");
    const svg = figure(options);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(format === "png" ? await rasterize(svg) : svg);
    link.download = filename + "." + format;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  }

  return {draw, download};
})();
