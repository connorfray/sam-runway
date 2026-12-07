/* SAM Runway widget: donut.
   Part-to-whole at a glance: an SVG ring of at most six segments (the tail folds into "Other"),
   the total in the center, a legend with value and percent, tooltips and keyboard focus on every
   segment and legend row, the shared chart click (SAM.chartClick), and a table view.
   Plain browser JavaScript (ES2015 level), no build step. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;
  var SVGNS = 'http://www.w3.org/2000/svg';

  var MAX_SEGMENTS = 6;
  var DEFAULT_TOP = 5;
  var FNS = ['count', 'sum', 'avg', 'min', 'max', 'distinct'];
  var COLOR_CLASS = /^(c[1-8]|cother|s-(good|warning|serious|critical|neutral|req))$/;
  var CENTER_DEFAULT = { count: 'total', sum: 'total', avg: 'average, all records', min: 'lowest, all records', max: 'highest, all records', distinct: 'distinct, all records' };
  var FN_HEAD = { sum: 'Sum of ', avg: 'Average ', min: 'Lowest ', max: 'Highest ', distinct: 'Distinct ' };
  var FN_WORD = { avg: 'average', min: 'lowest value', max: 'highest value', distinct: 'count of distinct values' };

  // Ring geometry in viewBox units (the SVG scales to 160 to 240px). Thickness is 22 percent of the radius.
  var C = 100, R_OUT = 98, R_IN = 98 * 0.78, GAP = 2;
  // Smallest angle a drawn segment gets, so a tiny share stays visible and hoverable (about 2 units at the inner edge).
  var MIN_ARC = (GAP + 2) / R_IN;

  // Styles only this widget needs. Segment fills map the shared color classes onto role tokens.
  var CSS =
    '.donut-w { container-type: inline-size; container-name: donut-w; }\n' +
    '.donut-chart { display: flex; flex-direction: row; align-items: center; gap: 14px 24px; }\n' +
    '.donut-ring { position: relative; flex: none; width: 200px; width: clamp(160px, 40cqi, 240px); aspect-ratio: 1 / 1; }\n' +
    '.donut-ring svg { display: block; width: 100%; height: 100%; overflow: visible; }\n' +
    '.donut-seg { transition: opacity .12s; outline: none; }\n' +
    '.donut-w.clickable .donut-seg, .donut-w.clickable .donut-row { cursor: pointer; }\n' +
    // the focus ring is a stroke on the arc itself (an outline would draw the path's bounding box; Pixel sets one on every :focus-visible)
    '.donut-w .donut-seg:focus-visible { outline: none; stroke: var(--focus); stroke-width: 2.5px; }\n' +
    '.donut-seg.c1 { fill: var(--series-1); } .donut-seg.c2 { fill: var(--series-2); } .donut-seg.c3 { fill: var(--series-3); }\n' +
    '.donut-seg.c4 { fill: var(--series-4); } .donut-seg.c5 { fill: var(--series-5); } .donut-seg.c6 { fill: var(--series-6); }\n' +
    '.donut-seg.c7 { fill: var(--series-7); } .donut-seg.c8 { fill: var(--series-8); } .donut-seg.cother { fill: var(--series-other); }\n' +
    '.donut-seg.s-good { fill: var(--status-good); } .donut-seg.s-warning { fill: var(--status-warning); } .donut-seg.s-serious { fill: var(--status-serious); }\n' +
    '.donut-seg.s-critical { fill: var(--status-critical); } .donut-seg.s-neutral { fill: var(--status-neutral); }\n' +
    '.donut-seg.s-req { fill: var(--req); }\n' +
    '.donut-center { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; pointer-events: none; text-align: center; }\n' +
    '.donut-total { font-size: 28px; font-weight: 650; line-height: 1.1; letter-spacing: -0.015em; color: var(--text-primary); font-variant-numeric: normal; white-space: nowrap; }\n' +
    '.donut-total.long { font-size: 26px; }\n' +
    '.donut-clabel, .donut-csub { max-width: 64%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 11.5px; line-height: 1.35; }\n' +
    '.donut-clabel { color: var(--text-muted); margin-top: 3px; }\n' +
    '.donut-csub { color: var(--text-secondary); }\n' +
    // the swatch column is max-content: 10px swatches, 11px status icons in Pixel
    '.donut-w .legend.donut-legend { display: grid; grid-template-columns: max-content minmax(0, 1fr) auto auto; column-gap: 10px; row-gap: 0; margin: 0; flex: 1 1 220px; min-width: 0; max-width: 480px; font-size: 12px; color: var(--text-primary); }\n' +
    '.donut-w .legend.donut-legend.no-pct { grid-template-columns: max-content minmax(0, 1fr) auto; }\n' +
    '.donut-w .donut-row { display: grid; grid-column: 1 / -1; grid-template-columns: 11px minmax(0, 1fr) 6em 3.6em; grid-template-columns: subgrid; column-gap: 10px; align-items: center; padding: 4px 6px; margin: 0 -6px; border-radius: 6px; transition: opacity .12s; }\n' +
    '.donut-w .no-pct .donut-row { grid-template-columns: 11px minmax(0, 1fr) 6em; grid-template-columns: subgrid; }\n' +
    '.donut-w .donut-row:hover { background: var(--surface-2); }\n' +
    '.donut-w .donut-row:focus { outline: none; }\n' +
    '.donut-w .donut-row:focus-visible { outline: 2px solid var(--focus); outline-offset: -2px; background: var(--surface-2); }\n' +
    // a very long label wraps to three lines at most; the full text is in the tooltip, the aria-label and the table view
    '.donut-lbl { color: var(--text-primary); overflow-wrap: anywhere; line-height: 1.3; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; }\n' +
    '.donut-val { color: var(--text-primary); text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }\n' +
    '.donut-pct { color: var(--text-secondary); text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }\n' +
    '.donut-w.donut-hl .donut-seg:not(.on), .donut-w.donut-hl .donut-row:not(.on) { opacity: .35; }\n' +
    '.donut-note { margin-top: 8px; font-size: 11.5px; color: var(--text-secondary); }\n' +
    '.donut-table tfoot td { font-weight: 600; border-top: 1px solid var(--baseline); }\n' +
    '.donut-table th.right { text-align: right; }\n' +
    '.donut-table .sw { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 7px; vertical-align: -1px; }\n' +
    '.donut-w.donut-bottom .donut-chart { flex-direction: column; align-items: stretch; }\n' +
    '.donut-w.donut-bottom .donut-ring { align-self: center; width: clamp(160px, 72cqi, 240px); }\n' +
    '.donut-w.donut-bottom .legend.donut-legend { max-width: none; flex: none; }\n' +
    '@container donut-w (max-width: 419px) {\n' +
    '  .donut-chart { flex-direction: column; align-items: stretch; }\n' +
    '  .donut-ring { align-self: center; width: clamp(160px, 72cqi, 240px); }\n' +
    '  .donut-w .legend.donut-legend { max-width: none; flex: none; }\n' +
    '}\n' +
    ':root[data-style="pixel"] .donut-total { font-family: var(--px-font); font-weight: 400; font-synthesis: none; font-kerning: none; letter-spacing: 0; font-size: 30px; line-height: 39px; }\n' +
    ':root[data-style="pixel"] .donut-total.long { font-size: 20px; line-height: 26px; }\n' +
    ':root[data-style="pixel"]:not([data-px-crisp="off"]) .donut-total { filter: url(#px-crisp); }\n' +
    '@media (forced-colors: active) { .donut-seg, .donut-row .sw { forced-color-adjust: none; } }\n';
  if (document.head && !document.getElementById('donut-widget-style')) {
    document.head.appendChild(el('style', { id: 'donut-widget-style', text: CSS }));
  }

  // ------------------------------------------------------------------ helpers
  var hasOwn = Object.prototype.hasOwnProperty;

  function emptyMsg(body, msg) { body.appendChild(el('div', { class: 'empty', text: msg })); }

  function normAgg(a) {
    if (!a) return { fn: 'count' };
    if (typeof a === 'string') return { fn: a.toLowerCase() };
    if (typeof a !== 'object') return { fn: 'count' };
    return { fn: a.fn ? String(a.fn).toLowerCase() : 'count', field: a.field };
  }

  function plural(n, word) { return U.fmtNum(n) + ' ' + word + (n === 1 ? '' : 's'); }

  function num(v) {
    if (v === null || v === undefined || v === '') return 0;
    var n = +v;
    return isNaN(n) || !isFinite(n) ? 0 : n;
  }

  function compactNum(n) {
    var a = Math.abs(n), s = n < 0 ? '-' : '';
    if (a >= 1e6) return s + (a / 1e6).toFixed(a >= 1e7 ? 0 : 1) + 'M';
    if (a >= 1e5) return s + Math.round(a / 1e3) + 'K';
    return U.fmtNum(n, false);
  }

  function fmtVal(v, fmt, compact) {
    if (v === null || v === undefined || v === '' || isNaN(+v)) return '';
    if (fmt === 'money') return U.fmtMoney(+v, compact);
    return compact ? compactNum(+v) : U.fmtNum(+v, false);
  }

  // whole percents in the middle of the range, one decimal near 0 and 100 so a small slice never reads as 0% or 100%
  // (always printed with its decimal, so 2.0% does not sit beside 2.6% as a bare 2%)
  function pctText(p) {
    if (p === null || p === undefined || isNaN(p)) return '';
    if (p >= 100) return '100%';
    if (p <= 0) return '0%';
    if (p < 0.05) return '<0.1%';
    var r = Math.round(p * 10) / 10;
    if (r < 10 || r > 90) return (r >= 100 ? '99.9' : r.toFixed(1)) + '%';
    return Math.round(p) + '%';
  }

  function listText(names, max) {
    var shown = names.slice(0, max);
    var s = shown.join(', ');
    if (names.length > max) s += ' and ' + (names.length - max) + ' more';
    return s;
  }

  function pinOf(pins, key) {
    if (!pins || !hasOwn.call(pins, key)) return null;
    var c = pins[key];
    return (typeof c === 'string' && COLOR_CLASS.test(c)) ? c : null;
  }

  /* Name of the first URL param that a where clause requires (op "param" or "in_param" with
     "optional": false) and that is not set; null when every required param is present. */
  var NO_PARAM_TEXT = 'No title selected. Pick one in the box above.';
  function missingRequiredParam(query, params) {
    var where = Array.isArray(query) ? query : ((query && Array.isArray(query.where)) ? query.where : []);
    params = params || {};
    for (var i = 0; i < where.length; i++) {
      var w = where[i];
      if (!w || typeof w !== 'object' || w.optional !== false || (w.op !== 'param' && w.op !== 'in_param')) continue;
      var name = w.param || w.field;
      var v = params[name];
      if (v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length)) return String(name);
    }
    return null;
  }
  function noParamText(cfg) {
    var t = cfg && cfg.no_param_text;
    return (typeof t === 'string' && t.trim() !== '') ? t : NO_PARAM_TEXT;
  }

  // ------------------------------------------------------------------ grouping
  /* Groups records the way SAM.aggregate does (same keys: blank as blank_label, arrays joined with ", "; same
     fns; n = records with a value), in first-appearance order. It keeps its groups in a prototype-free map, so a
     key such as "constructor" or "toString" groups like any other value (SAM.aggregate's plain {} map fails on
     those keys). groupBy null puts every record in one group. */
  function aggregateRows(records, groupBy, agg, blankLabel) {
    var groups = Object.create(null), order = [];
    records.forEach(function (r) {
      var g = groupBy ? U.getField(r, groupBy) : 'all';
      if (U.isBlank(g)) g = blankLabel;
      if (Array.isArray(g)) g = g.join(', ');
      g = String(g);
      if (!(g in groups)) { groups[g] = { key: g, total: null, n: 0, records: [], seen: Object.create(null) }; order.push(g); }
      addToGroup(groups[g], r, agg);
    });
    return order.map(function (k) {
      var g = groups[k];
      if (agg.fn === 'avg' && g.n) g.total = g.total / g.n;
      if (agg.fn === 'distinct' && g.total === null) g.total = 0;
      return g;
    });
  }
  function addToGroup(g, r, agg) {
    g.records.push(r);
    if (agg.fn === 'distinct') {
      var raw = U.getField(r, agg.field), any = false;
      (Array.isArray(raw) ? raw : [raw]).forEach(function (x) {
        if (U.isBlank(x)) return;
        any = true;
        var k = String(x);
        if (!(k in g.seen)) { g.seen[k] = 1; g.total = (g.total || 0) + 1; }
      });
      if (any) g.n += 1;
      return;
    }
    var v = agg.fn === 'count' ? 1 : U.toNumber(U.getField(r, agg.field));
    if (v === null || isNaN(v)) return;
    g.n += 1;
    if (agg.fn === 'min') g.total = g.total === null ? v : Math.min(g.total, v);
    else if (agg.fn === 'max') g.total = g.total === null ? v : Math.max(g.total, v);
    else g.total = (g.total || 0) + v; // count, sum, and avg (divided once the group is complete)
  }

  function groupRows(records, groupBy, agg, blankLabel) {
    var rows = aggregateRows(records, groupBy, agg, blankLabel);
    return rows.map(function (r) {
      var key = String(r.key);
      var has = r.total !== null && r.total !== undefined && !isNaN(+r.total);
      return { key: key, label: key, value: has ? num(r.total) : 0, hasValue: has, n: r.n || 0, records: Array.isArray(r.records) ? r.records : [], isOther: false, isBlank: key === blankLabel };
    });
  }

  function sortModeOf(cfg) {
    if (cfg.sort === 'value' || cfg.sort === 'key' || cfg.sort === 'order') return cfg.sort;
    return (Array.isArray(cfg.order) && cfg.order.length) ? 'order' : 'value';
  }

  function sortRows(rows, mode, order) {
    var byValue = function (a, b) { return (b.value - a.value) || U.cmpVals(a.key, b.key); };
    if (mode === 'key') return rows.slice().sort(function (a, b) { return U.cmpVals(a.key, b.key); });
    if (mode === 'order') {
      var rank = Object.create(null);
      order.forEach(function (k, i) { var s = String(k); if (!(s in rank)) rank[s] = i; });
      return rows.slice().sort(function (a, b) {
        var ra = (a.key in rank) ? rank[a.key] : -1, rb = (b.key in rank) ? rank[b.key] : -1;
        if (ra >= 0 && rb >= 0) return ra - rb;
        if (ra >= 0) return -1;
        if (rb >= 0) return 1;
        return byValue(a, b);
      });
    }
    return rows.slice().sort(byValue);
  }

  function topOf(cfg) {
    var t = U.toNumber(cfg.top);
    if (t === null || isNaN(t) || t < 1) return DEFAULT_TOP;
    return Math.min(MAX_SEGMENTS - 1, Math.floor(t));
  }

  // The folded tail, recomputed from its records with the same fn (an average of averages would be wrong).
  function otherRow(rest, agg, cfg) {
    var recs = [];
    rest.forEach(function (r) { Array.prototype.push.apply(recs, r.records); });
    var g = (recs.length ? aggregateRows(recs, null, agg, '')[0] : null) || { total: null, n: 0 };
    var has = g.total !== null && g.total !== undefined && !isNaN(+g.total);
    var label = (typeof cfg.other_label === 'string' && cfg.other_label.trim()) ? cfg.other_label : 'Other (' + rest.length + ')';
    return { key: label, label: label, value: has ? num(g.total) : 0, hasValue: has, n: g.n || 0, records: recs, isOther: true, isBlank: false, members: rest.map(function (r) { return r.label; }) };
  }

  /* Color slots that follow the key, not its rank: c1..c8 in the fixed sort order of the data before view
     filters, skipping slots pinned in "colors". A filter that removes a key does not repaint the others. */
  function stableSlots(cfg, ctx, agg, blankLabel, mode, order, pins) {
    var map = Object.create(null);
    var all = null;
    try { all = SAM.query(cfg.dataset, cfg.query, ctx, { skipGlobalFilters: true }); } catch (e) { all = null; }
    if (!Array.isArray(all)) return map;
    all = all.filter(function (r) { return r !== null && typeof r === 'object'; });
    if (!all.length) return map;
    var pinned = {};
    Object.keys(pins).forEach(function (k) { var c = pinOf(pins, k); if (c) pinned[c] = 1; });
    var slot = 1;
    sortRows(groupRows(all, cfg.group_by, agg, blankLabel), mode, order).forEach(function (r) {
      if (pinOf(pins, r.key)) return;
      while (slot <= 8 && pinned['c' + slot]) slot++;
      if (slot > 8) return;
      map[r.key] = 'c' + slot;
      slot++;
    });
    return map;
  }

  function assignColors(segs, pins, stable) {
    var used = {};
    segs.forEach(function (s) {
      s.cls = null;
      if (s.isOther) { s.cls = 'cother'; return; }
      var p = pinOf(pins, s.key);
      if (p) { s.cls = p; used[p] = 1; }
    });
    segs.forEach(function (s) {
      if (s.cls) return;
      var st = stable[s.key];
      if (st && !used[st]) { s.cls = st; used[st] = 1; }
    });
    segs.forEach(function (s) {
      if (s.cls) return;
      for (var i = 1; i <= 8; i++) {
        if (!used['c' + i]) { s.cls = 'c' + i; used['c' + i] = 1; return; }
      }
      s.cls = 'cother';
    });
  }

  // ------------------------------------------------------------------ geometry
  /* Angles for the drawn values (all > 0), summing to a full turn. A share smaller than MIN_ARC is lifted to it
     and the difference comes from the others in proportion (never more than a few degrees with six segments). */
  function layoutAngles(vals) {
    var TWO = Math.PI * 2, n = vals.length;
    var fixed = vals.map(function () { return false; });
    var spans = [];
    for (var pass = 0; pass <= n; pass++) {
      var freeSum = 0, k = 0;
      vals.forEach(function (v, i) { if (fixed[i]) k++; else freeSum += v; });
      var room = TWO - k * MIN_ARC;
      spans = vals.map(function (v, i) { return fixed[i] ? MIN_ARC : (freeSum > 0 ? v / freeSum * room : 0); });
      var changed = false;
      if (n > 1) spans.forEach(function (s, i) { if (!fixed[i] && s < MIN_ARC) { fixed[i] = true; changed = true; } });
      if (!changed) break;
    }
    return spans;
  }

  function pt(r, a) { return (C + r * Math.cos(a)).toFixed(2) + ' ' + (C + r * Math.sin(a)).toFixed(2); }

  /* An annular sector from a0 to a1 (radians) with a constant-width surface gap of GAP units on both radial edges:
     the edge is inset by GAP / 2 measured along each arc, so the gap does not widen toward the outside. */
  function segPath(a0, a1) {
    var go = (GAP / 2) / R_OUT, gi = (GAP / 2) / R_IN;
    var o0 = a0 + go, o1 = a1 - go, i0 = a0 + gi, i1 = a1 - gi;
    var lo = (o1 - o0) > Math.PI ? 1 : 0, li = (i1 - i0) > Math.PI ? 1 : 0;
    return 'M' + pt(R_OUT, o0) + ' A' + R_OUT + ' ' + R_OUT + ' 0 ' + lo + ' 1 ' + pt(R_OUT, o1) +
      ' L' + pt(R_IN, i1) + ' A' + R_IN.toFixed(2) + ' ' + R_IN.toFixed(2) + ' 0 ' + li + ' 0 ' + pt(R_IN, i0) + ' Z';
  }

  // one segment: the whole ring, no gap (drawn with fill-rule evenodd)
  function ringPath() {
    var ri = R_IN.toFixed(2);
    return 'M' + C + ' ' + (C - R_OUT) + ' A' + R_OUT + ' ' + R_OUT + ' 0 1 1 ' + C + ' ' + (C + R_OUT) +
      ' A' + R_OUT + ' ' + R_OUT + ' 0 1 1 ' + C + ' ' + (C - R_OUT) + ' Z' +
      ' M' + C + ' ' + (C - R_IN).toFixed(2) + ' A' + ri + ' ' + ri + ' 0 1 0 ' + C + ' ' + (C + R_IN).toFixed(2) +
      ' A' + ri + ' ' + ri + ' 0 1 0 ' + C + ' ' + (C - R_IN).toFixed(2) + ' Z';
  }

  function svgEl(tag, attrs) {
    var n = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v !== null && v !== undefined && v !== false) n.setAttribute(k, String(v));
    });
    return n;
  }

  // ------------------------------------------------------------------ render
  function render(body, cfg, ctx) {
    cfg = cfg || {};
    ctx = ctx || {};
    try {
      renderInner(body, cfg, ctx);
    } catch (e) {
      U.clear(body);
      emptyMsg(body, 'Could not draw this chart: ' + (e && e.message ? e.message : String(e)));
      if (window.console) console.error('donut widget', e);
    }
  }

  function renderInner(body, cfg, ctx) {
    if (!cfg.dataset) { emptyMsg(body, 'Set "dataset" and "group_by" in this widget\'s config.'); return; }
    if (!cfg.group_by) { emptyMsg(body, 'Set "group_by" (the field that names each segment) in this widget\'s config.'); return; }
    var agg = normAgg(cfg.aggregate);
    if (FNS.indexOf(agg.fn) < 0) { emptyMsg(body, 'aggregate.fn must be count, sum, avg, min, max or distinct (got "' + agg.fn + '").'); return; }
    if (agg.fn !== 'count' && !agg.field) { emptyMsg(body, 'aggregate.field is required when aggregate.fn is "' + agg.fn + '".'); return; }
    if (missingRequiredParam(cfg.query, ctx.params)) { emptyMsg(body, noParamText(cfg)); return; }

    var emptyText = (typeof cfg.empty_text === 'string' && cfg.empty_text.trim()) ? cfg.empty_text : 'No records match.';
    var records = SAM.query(cfg.dataset, cfg.query, ctx);
    records = Array.isArray(records) ? records.filter(function (r) { return r !== null && typeof r === 'object'; }) : [];
    if (!records.length) { emptyMsg(body, emptyText); return; }

    var additive = agg.fn === 'count' || agg.fn === 'sum';
    var blankLabel = (typeof cfg.blank_label === 'string' && cfg.blank_label !== '') ? cfg.blank_label : '(blank)';
    var mode = sortModeOf(cfg);
    var order = Array.isArray(cfg.order) ? cfg.order.map(function (k) { return U.text(k); }) : [];
    var rows = sortRows(groupRows(records, cfg.group_by, agg, blankLabel), mode, order);
    if (!rows.length) { emptyMsg(body, emptyText); return; }

    // ---- fold the tail: top keys plus one Other, never more than six segments; a lone leftover is shown, not folded
    var top = topOf(cfg);
    var segs = rows, rest = [];
    if (rows.length > top + 1) { segs = rows.slice(0, top); rest = rows.slice(top); }
    if (rest.length) segs = segs.concat([otherRow(rest, agg, cfg)]);

    // ---- colors
    var pins = (cfg.colors && typeof cfg.colors === 'object' && !Array.isArray(cfg.colors)) ? cfg.colors : {};
    assignColors(segs, pins, stableSlots(cfg, ctx, agg, blankLabel, mode, order, pins));

    // ---- values, shares, center
    var valFmt = (cfg.value_format === 'money' || cfg.value_format === 'number') ? cfg.value_format
      : ((agg.fn !== 'count' && agg.fn !== 'distinct' && agg.field && SAM.isMoneyField(agg.field)) ? 'money' : 'number');
    var base = 0;
    segs.forEach(function (s) { if (s.value > 0) base += s.value; });
    if (!(base > 0)) {
      var anyValue = segs.some(function (s) { return s.hasValue; });
      emptyMsg(body, anyValue ? 'Nothing to draw: every group totals zero or less.'
        : 'Nothing to draw: no record has a number in "' + U.text(agg.field) + '".');
      return;
    }
    segs.forEach(function (s) {
      s.drawn = s.value > 0;
      s.pct = s.drawn ? s.value / base * 100 : null;
    });
    var drawn = segs.filter(function (s) { return s.drawn; });

    var centerValue = base;
    if (!additive) {
      var overall = aggregateRows(records, null, agg, '')[0];
      centerValue = overall && overall.total !== null && overall.total !== undefined ? overall.total : null;
    }
    var centerText = fmtVal(centerValue, valFmt, true);
    var centerLabel = typeof cfg.center_label === 'string' ? cfg.center_label : CENTER_DEFAULT[agg.fn];

    var click = (cfg.click === undefined || cfg.click === null) ? 'records' : cfg.click;
    var clickable = click !== 'none' && click !== false;
    var title = cfg.title || 'Donut chart';
    var groupWord = U.text(cfg.group_by);

    function valueText(s, compact) { return s.hasValue ? fmtVal(s.value, valFmt, compact) : 'no value'; }
    function countText(s) {
      var total = s.records.length;
      var t = plural(total, 'record');
      if (agg.fn !== 'count' && (s.n || 0) !== total) t += ', ' + U.fmtNum(s.n || 0) + ' with a value';
      return t;
    }
    function tipFor(s) {
      var lines = [valueText(s, false) + (additive && s.drawn ? ', ' + pctText(s.pct) + ' of total' : '')];
      if (!s.drawn) lines.push(s.hasValue ? 'Not drawn: zero or less' : 'Not drawn: no value');
      lines.push(countText(s));
      if (s.isOther && s.members && s.members.length) lines.push('Includes ' + listText(s.members, 5));
      return { title: s.label, lines: lines };
    }
    function ariaFor(s) {
      var t = tipFor(s);
      return t.title + ', ' + t.lines.join(', ');
    }
    function onClick(s) {
      if (!clickable) return;
      SAM.chartClick(click, s.key, s.records, ctx, {
        title: (cfg.title ? cfg.title + ': ' : '') + s.label,
        dataset: cfg.dataset, columns: cfg.columns, isOther: !!s.isOther, isBlank: !!s.isBlank
      });
    }
    function keyHandler(s) {
      return function (e) {
        if (!clickable) return;
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onClick(s); }
      };
    }

    // ---- wrapper, highlight and center readout
    var legendBottom = cfg.legend === 'bottom';
    var wrap = el('div', { class: 'donut-w' + (legendBottom ? ' donut-bottom' : '') + (clickable ? ' clickable' : '') });
    var segNodes = [], rowNodes = [];

    var totalNode = el('div', { class: 'donut-total' });
    var clabelNode = el('div', { class: 'donut-clabel' });
    var csubNode = el('div', { class: 'donut-csub' });
    function setCenter(big, label, sub) {
      totalNode.textContent = big;
      totalNode.classList.toggle('long', big.length > 6);
      clabelNode.textContent = label || '';
      clabelNode.style.display = label ? '' : 'none';
      csubNode.textContent = sub || '';
      csubNode.style.display = sub ? '' : 'none';
    }
    function showCenter(s) {
      if (!s) { setCenter(centerText, centerLabel, ''); return; }
      setCenter(valueText(s, true), s.label, additive && s.drawn ? pctText(s.pct) + ' of total' : '');
    }
    function highlight(i) {
      wrap.classList.add('donut-hl');
      segs.forEach(function (s, j) {
        if (segNodes[j]) segNodes[j].classList.toggle('on', j === i);
        if (rowNodes[j]) rowNodes[j].classList.toggle('on', j === i);
      });
      showCenter(segs[i]);
    }
    // keyboard focus keeps its item lit; focus left behind by a mouse click (or by a closed modal) does not
    function keyboardFocused(node) {
      try { return node.matches(':focus-visible'); } catch (e) { return true; }
    }
    function unhighlight() {
      var a = document.activeElement, k = -1;
      segs.forEach(function (s, j) { if (a && (segNodes[j] === a || rowNodes[j] === a)) k = j; });
      if (k >= 0 && !keyboardFocused(a)) k = -1;
      if (k >= 0) { highlight(k); return; }
      wrap.classList.remove('donut-hl');
      segs.forEach(function (s, j) {
        if (segNodes[j]) segNodes[j].classList.remove('on');
        if (rowNodes[j]) rowNodes[j].classList.remove('on');
      });
      showCenter(null);
    }
    function bindItem(node, s, i) {
      node.addEventListener('pointerenter', function () { highlight(i); });
      node.addEventListener('pointerleave', unhighlight);
      node.addEventListener('focus', function () { highlight(i); });
      node.addEventListener('blur', unhighlight);
      node.addEventListener('click', function () { onClick(s); });
      node.addEventListener('keydown', keyHandler(s));
      U.bindTip(node, function () { return tipFor(s); });
    }

    // ---- ring
    var svg = svgEl('svg', {
      viewBox: '0 0 200 200', role: 'group',
      'aria-label': title + (centerText ? ': ' + centerText + (centerLabel ? ' ' + centerLabel : '') : '')
    });
    var spans = layoutAngles(drawn.map(function (s) { return s.value; }));
    var angle = -Math.PI / 2;
    drawn.forEach(function (s, di) {
      var a0 = angle, a1 = angle + spans[di];
      angle = a1;
      var i = segs.indexOf(s);
      var p = svgEl('path', {
        d: drawn.length === 1 ? ringPath() : segPath(a0, a1),
        'fill-rule': drawn.length === 1 ? 'evenodd' : null,
        class: 'donut-seg ' + s.cls,
        tabindex: 0,
        role: clickable ? 'button' : 'img',
        'aria-label': ariaFor(s)
      });
      bindItem(p, s, i);
      segNodes[i] = p;
      svg.appendChild(p);
    });
    var center = el('div', { class: 'donut-center', 'aria-hidden': 'true' }, [totalNode, clabelNode, csubNode]);
    var ring = el('div', { class: 'donut-ring' }, [svg, center]);
    showCenter(null);

    // ---- legend: swatch, label, value, percent (text in ink, the swatch carries the color)
    var legend = el('div', { class: 'legend donut-legend' + (additive ? '' : ' no-pct'), role: 'group', 'aria-label': 'Legend' });
    segs.forEach(function (s, i) {
      var row = el('div', {
        class: 'donut-row' + (s.drawn ? '' : ' off'),
        tabindex: 0,
        role: clickable ? 'button' : 'img',
        'aria-label': ariaFor(s)
      }, [
        el('span', { class: 'sw ' + s.cls, 'aria-hidden': 'true' }),
        el('span', { class: 'donut-lbl', text: s.label }),
        el('span', { class: 'donut-val', text: valueText(s, true) }),
        additive ? el('span', { class: 'donut-pct', text: s.drawn ? pctText(s.pct) : 'n/a' }) : null
      ]);
      bindItem(row, s, i);
      rowNodes[i] = row;
      legend.appendChild(row);
    });

    // ---- notes (said in words, not left to the reader to notice)
    var notes = [];
    var off = segs.filter(function (s) { return !s.drawn; });
    if (off.length) {
      var noVal = off.filter(function (s) { return !s.hasValue; }).length, low = off.length - noVal;
      var what = [];
      if (low) what.push(plural(low, 'group') + ' at zero or less');
      if (noVal) what.push(plural(noVal, 'group') + ' without a value');
      notes.push(what.join(' and ') + (off.length === 1 ? ' is' : ' are') +
        ' listed but not drawn' + (additive ? ' or counted in the total' : '') + '.');
    }
    if (!additive) {
      notes.push('Segments compare each group\'s ' + (FN_WORD[agg.fn] || 'value') + '; they are not parts of a whole. The center is the figure across all records.');
    }
    var note = notes.length ? el('div', { class: 'donut-note', text: notes.join(' ') }) : null;

    wrap.appendChild(el('div', { class: 'donut-chart' }, [ring, legend]));
    if (note) wrap.appendChild(note);

    // ---- table view
    function buildTable() {
      var keyHead = (typeof cfg.key_label === 'string' && cfg.key_label) ? cfg.key_label : groupWord;
      var valHead = (typeof cfg.value_label === 'string' && cfg.value_label) ? cfg.value_label
        : (agg.fn === 'count' ? 'Count' : (FN_HEAD[agg.fn] || '') + U.text(agg.field));
      var numCls = valFmt === 'money' ? 'money' : 'num';
      var showRecs = agg.fn !== 'count';
      var t = el('table', { class: 'data donut-table' });
      var hr = el('tr', {}, [el('th', { text: keyHead }), el('th', { class: 'right', text: valHead })]);
      if (additive) hr.appendChild(el('th', { class: 'right', text: 'Percent' }));
      if (showRecs) hr.appendChild(el('th', { class: 'right', text: 'Records' }));
      t.appendChild(el('thead', {}, [hr]));
      var tb = el('tbody');
      var sumRecs = 0;
      segs.forEach(function (s) {
        var attrs = { tabindex: clickable ? 0 : null };
        if (clickable) {
          attrs.onclick = function () { onClick(s); };
          attrs.onkeydown = function (e) { if (e.key === 'Enter') { e.preventDefault(); onClick(s); } };
        }
        var tr = el('tr', attrs, [
          el('td', {}, [el('span', { class: 'sw ' + s.cls, 'aria-hidden': 'true' }), s.label]),
          el('td', { class: numCls, text: s.hasValue ? fmtVal(s.value, valFmt, false) : '' })
        ]);
        if (additive) tr.appendChild(el('td', { class: 'num', text: s.drawn ? pctText(s.pct) : 'n/a' }));
        if (showRecs) tr.appendChild(el('td', { class: 'num', text: U.fmtNum(s.records.length) }));
        sumRecs += s.records.length;
        tb.appendChild(tr);
      });
      t.appendChild(tb);
      if (additive) {
        // the footer matches the center: the drawn groups only (it differs from the row sum only when a group is below zero)
        var fr = el('tr', {}, [el('td', { text: off.length ? 'Total, drawn groups' : 'Total' }), el('td', { class: numCls, text: fmtVal(base, valFmt, false) }), el('td', { class: 'num', text: '100%' })]);
        if (showRecs) fr.appendChild(el('td', { class: 'num', text: U.fmtNum(sumRecs) }));
        t.appendChild(el('tfoot', {}, [fr]));
      }
      return t;
    }

    var tableBox = el('div', { class: 'tablewrap hidden' }, [buildTable()]);
    var frame = body.parentNode;
    var asTable = !!(frame && frame.classList && frame.classList.contains('as-table'));
    function applyMode() {
      if (asTable) { wrap.classList.add('hidden'); tableBox.classList.remove('hidden'); U.hideTip(); }
      else { wrap.classList.remove('hidden'); tableBox.classList.add('hidden'); }
    }
    applyMode();
    body.addEventListener('sam:toggle-table', function () {
      if (frame && frame.classList) asTable = frame.classList.contains('as-table');
      else asTable = !asTable;
      applyMode();
    });

    body.appendChild(wrap);
    body.appendChild(tableBox);
  }

  // ------------------------------------------------------------------ register
  var IMPL = {
    label: 'Donut',
    description: 'Part-to-whole at a glance: up to six segments, the total in the center, a legend with value and percent.',
    help:
      'donut fields:\n' +
      '"dataset": dataset name (required). "query": the standard query (derive, where, any, sort, limit).\n' +
      '"group_by": field that names each segment (required, dotted paths allowed). "blank_label": label for blank keys (default "(blank)").\n' +
      '"aggregate": {"fn": "count|sum|avg|min|max|distinct", "field": "..."} (default count; field required for the others). count and sum are parts of a whole. avg, min, max and distinct only compare groups: the center then shows the figure across all records and percents are left out.\n' +
      '"top": segments kept before the rest fold into one "Other (n)" segment (default 5, at most 5, so the ring never has more than 6 segments; a single leftover group is shown instead of folded). "other_label": label for that segment.\n' +
      '"sort": "value" (default, largest first) | "key" | "order". "order": ["key", ...] a fixed segment order (sort defaults to "order" when it is set); keys not listed follow, largest first.\n' +
      '"colors": {"key": "c1".."c8" | "s-good" | "s-warning" | "s-serious" | "s-critical" | "s-neutral" | "s-req"} pins a key to a series color, or to a status color only when the key means good or bad (s-req: REQ in Progress). Other keys take c1..c8 in the fixed sort order of the data before view filters, so a key keeps its color when filters change. Other is always gray.\n' +
      '"value_format": "money" | "number" (default: money when the aggregate field looks like money, otherwise number).\n' +
      '"center_label": text under the center total (default "total"; "" hides it). Hover or focus on a segment shows its value, label and percent there.\n' +
      '"legend": "right" (default; moves under the ring when the widget is narrower than 420px) | "bottom".\n' +
      '"click": "records" (default: modal listing the segment\'s records, each row opens the record drawer) | {"filter": "filterId"} | {"param": "name"} | {"view": "viewId", "param": "name"} | {"entity": true} | "none". Other and blank segments always open the records modal.\n' +
      '"columns": [{"field", "label", "format": "date|money|number|text"}] for the records modal and its CSV (default: the first six fields of the record).\n' +
      '"key_label", "value_label": table view headers (default the group_by field and the aggregate).\n' +
      '"empty_text": shown when no records match (default "No records match."). "no_param_text": shown when a where clause with op "param" or "in_param" and "optional": false names a URL param that is not set.\n' +
      'Groups that total zero or less are listed (legend and table) but not drawn. A very small share is drawn at a minimum width so it stays visible and hoverable; exact values are in the legend, tooltip and table.\n' +
      'The Table button swaps the ring for a table with key, value, percent and records (records only when the aggregate is not count).',
    defaults: {
      title: 'Donut',
      width: 4,
      dataset: 'renewals',
      query: {},
      group_by: 'status',
      aggregate: { fn: 'count' },
      top: 5,
      center_label: 'total',
      legend: 'right',
      click: 'records'
    },
    tableView: true,
    render: render
  };

  function register() {
    if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('donut', IMPL);
  }
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
