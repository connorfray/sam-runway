/* SAM Runway widget: riskmap.
   What to act on now: one point per record, days until a date across (negative = already past) against an
   amount up (log scale by default), colored by a readiness field with at most three classes plus a gray Other.
   A softly tinted zone in the top-left marks "soon and big". Points beyond the day range sit in a labeled strip
   at the edge as arrows; records with no date or no positive amount are counted in a footnote and listed in the
   table view. Nearest-point hover (24px), arrow-key navigation, a legend with words, a table twin.
   Plain browser JavaScript (ES2015 level), no build step. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  var NS = 'http://www.w3.org/2000/svg';
  var MAX_CLASSES = 3;          // a scatter is an all-pairs form: three hues plus a gray Other
  var HIT_PX = 24;              // nearest-point radius, in screen pixels
  var GUTTER = 24;              // width of the "earlier" / "later" strips for points beyond the day range
  var LABEL_MAX = 28;           // direct label length before it is shortened
  var CLASS_RX = /^(s-(good|warning|serious|critical|neutral)|c[1-8]|cother)$/;
  var TOKEN = {
    c1: '--series-1', c2: '--series-2', c3: '--series-3', c4: '--series-4',
    c5: '--series-5', c6: '--series-6', c7: '--series-7', c8: '--series-8', cother: '--series-other',
    's-good': '--status-good', 's-warning': '--status-warning', 's-serious': '--status-serious',
    's-critical': '--status-critical', 's-neutral': '--status-neutral'
  };
  /* Each color class also gets its own marker shape, so color is never the only cue (red and green status dots
     look alike under CVD, and the warning yellow is faint on a light surface). Status classes keep a fixed shape;
     categorical classes take the first free one. Other is a smaller dot. */
  var SHAPES = ['circle', 'square', 'diamond', 'triangle'];
  var STATUS_SHAPE = { 's-good': 'circle', 's-warning': 'triangle', 's-serious': 'square', 's-critical': 'diamond' };
  var X_TICKS = [0, 30, 60, 90, 180, 365, 730, 1095, 1460, 1825, 2190, 2555, 2920, 3285, 3650];
  var X_TICKS_PAST = [-30, -60, -90, -180, -365, -730, -1095];
  var DEFAULT_RANGE = [-30, 365];
  var DEFAULT_ZONE = { x_max: 90, y_min: 100000, label: 'Act now', color: 's-critical' };
  var NO_PARAM_TEXT = 'No title selected. Pick one in the box above.';

  // ------------------------------------------------------------------ styles (riskmap only, role tokens only)
  function buildCss() {
    var css =
      '.riskmap { min-width: 0; }\n' +
      '.riskmap-plot { position: relative; width: 100%; min-width: 0; }\n' +
      '.riskmap-svg { display: block; width: 100%; height: auto; overflow: visible; font-size: 10.5px; -webkit-tap-highlight-color: transparent; }\n' +
      '.riskmap-svg:focus { outline: none; }\n' +
      '.riskmap-svg:focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }\n' +
      '.riskmap-svg text { fill: var(--text-muted); }\n' +
      '.riskmap-svg .riskmap-tick { font-variant-numeric: tabular-nums; }\n' +
      '.riskmap-svg .riskmap-tick-today { fill: var(--text-secondary); font-weight: 600; }\n' +
      '.riskmap-svg .riskmap-axis-title { fill: var(--text-secondary); font-size: 11px; }\n' +
      '.riskmap-svg .riskmap-grid { stroke: var(--grid); stroke-width: 1; fill: none; shape-rendering: crispEdges; }\n' +
      '.riskmap-svg .riskmap-axis { stroke: var(--baseline); stroke-width: 1; fill: none; shape-rendering: crispEdges; }\n' +
      '.riskmap-svg .riskmap-today { stroke: var(--text-muted); stroke-width: 1; fill: none; shape-rendering: crispEdges; }\n' +
      '.riskmap-svg .riskmap-gutter { fill: var(--surface-2); }\n' +
      '.riskmap-svg .riskmap-zone { fill-opacity: 0.08; }\n' +
      '.riskmap-svg .riskmap-zone-edge { fill: none; stroke-width: 1; stroke-opacity: 0.45; shape-rendering: crispEdges; }\n' +
      '.riskmap-svg .riskmap-zone-label { fill: var(--text-primary); font-size: 11.5px; font-weight: 650; }\n' +
      '.riskmap-svg .riskmap-chip { fill: var(--surface-1); fill-opacity: 0.9; }\n' +
      '.riskmap-svg .riskmap-lbl { fill: var(--text-secondary); font-size: 11px; }\n' +
      '.riskmap-svg .riskmap-halo { paint-order: stroke; stroke: var(--surface-1); stroke-width: 3px; stroke-linejoin: round; }\n' +
      '.riskmap-svg .riskmap-pt { fill-opacity: 0.85; stroke: var(--surface-1); stroke-width: 2; stroke-linejoin: round; }\n' +
      '.riskmap-svg .riskmap-hot { fill: none; stroke: var(--text-primary); stroke-width: 1.5; pointer-events: none; }\n' +
      '.riskmap-svg .riskmap-hit { fill: none; pointer-events: all; }\n' +
      '.riskmap-lsw { display: inline-block; flex: none; width: 12px; height: 12px; overflow: visible; vertical-align: middle; }\n' +
      '.riskmap-legend .riskmap-n { color: var(--text-muted); font-variant-numeric: tabular-nums; }\n' +
      '.riskmap-note { display: flex; flex-direction: column; gap: 2px; margin-top: 6px; font-size: 11.5px; line-height: 1.45; color: var(--text-muted); }\n' +
      '.riskmap-key { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; }\n' +
      '.riskmap-tipkey { display: inline-block; width: 12px; height: 3px; border-radius: 2px; margin-right: 6px; vertical-align: middle; }\n' +
      '.riskmap-tablewrap { max-height: 520px; }\n' +
      /* keep the last column in view at width 8: a shorter title cell (full name on hover and in the CSV), and the
         "On the map" words may wrap */
      'table.data.riskmap-table td .ellipsis { max-width: 190px; }\n' +
      '.riskmap-table td.riskmap-where { color: var(--text-secondary); min-width: 100px; }\n' +
      '.riskmap-table th { cursor: default; }\n' +
      '.riskmap-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); clip-path: inset(50%); white-space: nowrap; }\n' +
      /* the marks keep their colors in forced-colors mode (shapes carry the class there too) */
      '@media (forced-colors: active) { .riskmap-svg .riskmap-pt, .riskmap-svg .riskmap-zone, .riskmap-lsw { forced-color-adjust: none; } }\n';
    Object.keys(TOKEN).forEach(function (k) {
      css += '.riskmap-f-' + k + ' { fill: var(' + TOKEN[k] + '); }\n';
      css += '.riskmap-s-' + k + ' { stroke: var(' + TOKEN[k] + '); }\n';
    });
    return css;
  }
  function ensureStyle() {
    if (!document.head || document.getElementById('riskmap-widget-style')) return;
    document.head.appendChild(el('style', { id: 'riskmap-widget-style', text: buildCss() }));
  }

  // ------------------------------------------------------------------ small helpers
  function isObj(v) { return !!v && typeof v === 'object' && !Array.isArray(v); }
  function has(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }
  function str(v) { return (typeof v === 'string' || typeof v === 'number') ? String(v) : ''; }
  /* Config numbers are read leniently ("360px" is 360). */
  function num(v, dflt) {
    if (typeof v === 'boolean' || (v !== null && typeof v === 'object')) return dflt;
    var n = U.toNumber(v);
    return (n === null || isNaN(n) || !isFinite(n)) ? dflt : n;
  }
  /* Data values strictly: a number, or a string that is a whole number once "$", commas and spaces are gone
     ("$1,234,567", "-45"). U.toNumber would read "FY27" as 27 and plot it; here it is not a value. */
  function dataNum(v) {
    if (typeof v === 'number') return isFinite(v) ? v : null;
    if (typeof v !== 'string') return null;
    var s = v.replace(/[$,\s]/g, '');
    if (!/^[-+]?(\d+(\.\d*)?|\.\d+)$/.test(s)) return null;
    var n = parseFloat(s);
    return isFinite(n) ? n : null;
  }
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function fieldName(v, dflt) { return (typeof v === 'string' && v.trim()) ? v.trim() : dflt; }
  function humanize(f) { return String(f || '').replace(/[_.]+/g, ' ').replace(/\s+/g, ' ').trim(); }
  function cap(s) { s = String(s || ''); return s ? s.charAt(0).toUpperCase() + s.slice(1) : s; }
  function lg(v) { return Math.log(v) / Math.LN10; }
  function r1(v) { return Math.round(v * 10) / 10; }
  function crisp(v) { return Math.round(v) + 0.5; }
  function textW(s, px) { return String(s).length * px * 0.56 + 2; }
  function plural(n, one, many) { return U.fmtNum(n) + ' ' + (n === 1 ? one : (many || one + 's')); }
  function shorten(s, n) { s = String(s); return s.length > n ? s.slice(0, n - 1).replace(/\s+$/, '') + String.fromCharCode(8230) : s; }

  function svgEl(tag, attrs, parent) {
    var n = document.createElementNS(NS, tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      n.setAttribute(k, String(v));
    });
    if (parent) parent.appendChild(n);
    return n;
  }
  /* Every text in the plot is decorative for assistive tech: the chart's aria-label, the live readout, the
     footnote and the table carry the same words, so a screen reader does not read a stream of tick labels. */
  function svgText(parent, x, y, text, cls, anchor) {
    var t = svgEl('text', { x: r1(x), y: r1(y), class: cls, 'text-anchor': anchor || null, 'aria-hidden': 'true' }, parent);
    t.textContent = text;
    return t;
  }
  function line(parent, x1, y1, x2, y2, cls) {
    return svgEl('line', { x1: r1(x1), y1: r1(y1), x2: r1(x2), y2: r1(y2), class: cls }, parent);
  }

  /* One marker centered on (x, y): circle, square, diamond, triangle (about equal area) or dot (Other, smaller).
     d is the visible fill diameter; grow widens the outline so a centered 2px surface ring still leaves d of
     fill (1 for points on the plot, 0 for legend and table swatches). */
  function shapeNode(shape, x, y, d, grow, cls, parent) {
    var r = d / 2, pts;
    if (shape === 'dot') return svgEl('circle', { class: cls, cx: r1(x), cy: r1(y), r: r1(r * 0.72 + grow) }, parent);
    if (shape === 'square') {
      var h = r * 0.886 + grow;
      pts = [[x - h, y - h], [x + h, y - h], [x + h, y + h], [x - h, y + h]];
    } else if (shape === 'diamond') {
      var q = r * 1.253 + grow * 1.414;
      pts = [[x, y - q], [x + q, y], [x, y + q], [x - q, y]];
    } else if (shape === 'triangle') {
      // points up, centered on its centroid
      var t = r * 2.694 + grow * 3.464, th = t * 0.866;
      pts = [[x, y - th * 2 / 3], [x + t / 2, y + th / 3], [x - t / 2, y + th / 3]];
    } else {
      return svgEl('circle', { class: cls, cx: r1(x), cy: r1(y), r: r1(r + grow) }, parent);
    }
    return svgEl('path', { class: cls, d: 'M' + pts.map(function (p) { return r1(p[0]) + ' ' + r1(p[1]); }).join('L') + 'Z' }, parent);
  }
  /* The same marker as a 12px swatch for the legend and the table. */
  function swatch(shape, cls) {
    var s = svgEl('svg', { class: 'riskmap-lsw', width: 12, height: 12, viewBox: '0 0 12 12', 'aria-hidden': 'true', focusable: 'false' });
    shapeNode(shape, 6, shape === 'triangle' ? 7 : 6, 9, 0, 'riskmap-f-' + cls, s);
    return s;
  }

  /* 45 -> "45 days", 365 -> "1 year", 730 -> "2 years" */
  function spanWord(d) {
    d = Math.abs(Math.round(d));
    if (d && d % 365 === 0) return d === 365 ? '1 year' : (d / 365) + ' years';
    return U.fmtNum(d) + (d === 1 ? ' day' : ' days');
  }

  /* "in 12 days", "today", "3 days ago" */
  function relDays(d) {
    if (d === null || d === undefined || isNaN(d)) return '';
    d = Math.round(d);
    if (d === 0) return 'today';
    if (d === 1) return 'in 1 day';
    if (d === -1) return '1 day ago';
    return d > 0 ? 'in ' + U.fmtNum(d) + ' days' : U.fmtNum(-d) + ' days ago';
  }

  /* Axis and threshold labels: $1K, $10K, $2.5M (or 1K, 10K for plain numbers). */
  function fmtShort(v, money) {
    var a = Math.abs(v), s;
    function t(n) { return String(Math.round(n * 10) / 10); }
    if (a >= 1e9) s = t(a / 1e9) + 'B';
    else if (a >= 1e6) s = t(a / 1e6) + 'M';
    else if (a >= 1e3) s = t(a / 1e3) + 'K';
    else s = t(a);
    return (v < 0 ? '-' : '') + (money ? '$' : '') + s;
  }

  /* x value in days: a number of days, or a date (days from today). Returns {d, date}. */
  function toDays(v) {
    if (v === null || v === undefined || v === '' || typeof v === 'boolean') return { d: null, date: null };
    if (typeof v === 'number') return { d: isFinite(v) ? v : null, date: null };
    if (v instanceof Date) return isNaN(v.getTime()) ? { d: null, date: null } : { d: U.daysTo(v), date: U.isoOf(v) };
    if (typeof v !== 'string') return { d: null, date: null };
    var s = v.trim();
    if (/^\d{4}-\d{2}-\d{2}/.test(s) || /^\d{1,2}\/\d{1,2}\/\d{2,4}/.test(s)) {
      var d = U.daysTo(s);
      return (d === null || isNaN(d)) ? { d: null, date: null } : { d: d, date: s };
    }
    return { d: dataNum(s), date: null };
  }

  function tickLabel(v) {
    if (v === 0) return 'today';
    if (v < 0) return U.fmtNum(-v) + 'd ago';
    if (v % 365 === 0) return (v / 365) + (v === 365 ? ' year' : ' years');
    return U.fmtNum(v) + 'd';
  }

  function niceStep(span, count) {
    var raw = span / Math.max(1, count);
    if (!(raw > 0) || !isFinite(raw)) return 1;
    var p = Math.pow(10, Math.floor(lg(raw) + 1e-9));
    var f = raw / p;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
  }

  /* First URL param that a where clause requires (op "param" or "in_param" with "optional": false) and that is not set. */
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

  // ------------------------------------------------------------------ options
  function options(cfg) {
    var o = {};
    o.dataset = fieldName(cfg.dataset, 'entities');
    o.query = isObj(cfg.query) ? cfg.query : (Array.isArray(cfg.query) ? { where: cfg.query } : {});
    o.xField = fieldName(cfg.x_field, 'days_to_end');
    var xr = Array.isArray(cfg.x_range) ? cfg.x_range : null;
    var x0 = xr ? num(xr[0], null) : null, x1 = xr ? num(xr[1], null) : null;
    if (x0 === null || x1 === null || !(x1 > x0)) { x0 = DEFAULT_RANGE[0]; x1 = DEFAULT_RANGE[1]; }
    o.xMin = x0; o.xMax = x1;
    o.yField = fieldName(cfg.y_field, 'annual_current');
    o.log = String(cfg.y_scale || 'log').toLowerCase() !== 'linear';
    var yf = typeof cfg.y_format === 'string' ? cfg.y_format.toLowerCase() : '';
    o.money = yf ? yf === 'money' : (typeof SAM.isMoneyField === 'function' ? SAM.isMoneyField(o.yField) : true);
    o.labelField = fieldName(cfg.label_field, 'name');
    o.labelTitle = str(cfg.label_title) || cap(humanize(o.labelField));
    o.colorBy = fieldName(cfg.color_by, null);
    o.colors = isObj(cfg.colors) ? cfg.colors : {};
    o.order = Array.isArray(cfg.order) ? cfg.order.filter(function (k) { return typeof k === 'string' || typeof k === 'number'; }).map(String) : [];
    o.blankLabel = str(cfg.blank_label) || 'Not set';
    o.colorLabel = str(cfg.color_label) || cap(humanize(o.colorBy || ''));
    o.yLabel = str(cfg.y_label) || humanize(o.yField);
    if (cfg.zone === false || cfg.zone === null) o.zone = null;
    else {
      var z = isObj(cfg.zone) ? cfg.zone : {};
      o.zone = {
        xMax: num(z.x_max, DEFAULT_ZONE.x_max),
        xMin: num(z.x_min, null),
        yMin: num(z.y_min, DEFAULT_ZONE.y_min),
        label: typeof z.label === 'string' ? z.label : DEFAULT_ZONE.label,
        cls: (typeof z.color === 'string' && CLASS_RX.test(z.color)) ? z.color : DEFAULT_ZONE.color
      };
    }
    o.labelTop = clamp(Math.round(num(cfg.label_top, 6)), 0, 20);
    o.click = cfg.click === undefined ? { entity: true } : cfg.click;
    var hgt = num(cfg.height, 360), ps = num(cfg.point_size, 9);
    o.height = hgt > 0 ? clamp(hgt, 220, 900) : 360;
    o.pointSize = ps > 0 ? clamp(ps, 4, 24) : 9;
    o.width = clamp(Math.round(num(cfg.width, 12)), 1, 12);
    o.emptyText = str(cfg.empty_text) || 'No records match.';
    return o;
  }

  /* The date behind the x value, for tooltips and the table: "date_field" when set; for x_field
     "days_to_<name>" (or "days_until_<name>") the record's "<name>_date" or "<name>" when it holds dates;
     for a bare "days_to" (events) the record's "date". */
  function dateFieldFor(cfg, o, records) {
    if (typeof cfg.date_field === 'string' && cfg.date_field) return cfg.date_field;
    var m = /^days_(?:to|until)(?:_(.+))?$/.exec(o.xField);
    if (!m) return null;
    var cands = m[1] ? [m[1] + '_date', m[1]] : ['date'];
    for (var i = 0; i < cands.length; i++) {
      for (var j = 0; j < records.length && j < 400; j++) {
        var v = U.getField(records[j], cands[i]);
        if (typeof v === 'string' && U.parseISO(v)) return cands[i];
      }
    }
    return null;
  }

  // ------------------------------------------------------------------ color classes
  function keyOf(rec, o) {
    var v = U.getField(rec, o.colorBy);
    if (U.isBlank(v)) return o.blankLabel;
    if (Array.isArray(v)) { var j = v.filter(function (x) { return !U.isBlank(x) && typeof x !== 'object'; }).join(', '); return j || o.blankLabel; }
    if (typeof v === 'object') return o.blankLabel;
    return String(v);
  }

  /* Up to three keys get a color, in a fixed order that follows the value, not its rank in the current filter:
     "order" first, then keys pinned in "colors", then the most common values across the whole dataset. Pinned
     keys take their class; the others take c1, c2, c3 (skipping any c-class already pinned). The rest is Other. */
  function classPlan(records, o, ctx) {
    if (!o.colorBy) return null;
    var universe = null;
    try {
      universe = SAM.query(o.dataset, o.query.derive ? { derive: o.query.derive } : {},
        { params: (ctx && ctx.params) || {}, filters: {}, filterDefs: [], search: '' }, { skipGlobalFilters: true, noLimit: true });
    } catch (e) { universe = null; }
    if (!Array.isArray(universe) || !universe.length) universe = records;
    // null-prototype maps: a data value such as "constructor" must not find an inherited property
    var counts = Object.create(null), keys = [];
    function pinned(k) { var c = has(o.colors, k) ? o.colors[k] : null; return (typeof c === 'string' && CLASS_RX.test(c)) ? c : null; }
    function add(r, w) {
      if (!isObj(r)) return;
      var k = keyOf(r, o);
      if (!has(counts, k)) { counts[k] = 0; keys.push(k); }
      counts[k] += w;
    }
    universe.forEach(function (r) { add(r, 1); });
    records.forEach(function (r) { add(r, 0); });
    var ranked = [];
    o.order.forEach(function (k) { if (has(counts, k) && ranked.indexOf(k) < 0) ranked.push(k); });
    var byCount = function (a, b) { return (counts[b] - counts[a]) || a.localeCompare(b); };
    keys.filter(function (k) { return ranked.indexOf(k) < 0 && pinned(k); })
      .sort(byCount).forEach(function (k) { ranked.push(k); });
    keys.filter(function (k) { return ranked.indexOf(k) < 0; }).sort(byCount).forEach(function (k) { ranked.push(k); });
    var kept = ranked.slice(0, MAX_CLASSES);
    var used = Object.create(null), map = Object.create(null), slot = 0;
    kept.forEach(function (k) { var c = pinned(k); if (c) used[c] = 1; });
    kept.forEach(function (k) {
      var c = pinned(k);
      if (c) { map[k] = c; return; }
      do { slot += 1; } while (used['c' + slot] && slot < 8);
      map[k] = 'c' + slot;
      used[map[k]] = 1;
    });
    // shapes: status classes keep their own, the rest take the first free one; a key pinned to cother is Other
    var shape = Object.create(null), taken = Object.create(null);
    kept.forEach(function (k) {
      var s = STATUS_SHAPE[map[k]];
      if (map[k] === 'cother') shape[k] = 'dot';
      else if (s && !taken[s]) { shape[k] = s; taken[s] = 1; }
    });
    kept.forEach(function (k) {
      if (shape[k]) return;
      for (var i = 0; i < SHAPES.length; i++) if (!taken[SHAPES[i]]) { shape[k] = SHAPES[i]; taken[SHAPES[i]] = 1; return; }
      shape[k] = 'circle';
    });
    return { keys: kept, map: map, shape: shape };
  }

  // ------------------------------------------------------------------ render
  function render(body, cfg, ctx) {
    ensureStyle();
    cfg = isObj(cfg) ? cfg : {};
    ctx = ctx || {};
    try {
      renderInner(body, cfg, ctx);
    } catch (e) {
      U.clear(body);
      body.appendChild(el('div', { class: 'empty', text: 'Could not draw the risk map: ' + (e && e.message ? e.message : String(e)) }));
      if (window.console) console.error('riskmap widget', e);
    }
  }

  function renderInner(body, cfg, ctx) {
    var o = options(cfg);
    if (missingRequiredParam(cfg.query, ctx.params)) {
      body.appendChild(el('div', { class: 'empty', text: (typeof cfg.no_param_text === 'string' && cfg.no_param_text.trim()) ? cfg.no_param_text : NO_PARAM_TEXT }));
      return;
    }
    var records = SAM.query(o.dataset, o.query, ctx);
    records = Array.isArray(records) ? records.filter(isObj) : [];
    if (!records.length) { body.appendChild(el('div', { class: 'empty', text: o.emptyText })); return; }

    var plan = classPlan(records, o, ctx);
    var dateField = dateFieldFor(cfg, o, records);
    var xFromDates = false;
    var zone = o.zone;

    // ---- one item per record
    var items = records.map(function (rec, i) {
      var xv = toDays(U.getField(rec, o.xField));
      if (xv.date) xFromDates = true;
      var y = dataNum(U.getField(rec, o.yField));
      var label = U.getField(rec, o.labelField);
      label = (U.isBlank(label) || typeof label === 'object') ? (str(rec.name) || str(rec.title) || str(rec.id) || 'Record ' + (i + 1)) : String(label);
      var date = null;
      if (dateField) { var dv = U.getField(rec, dateField); if (typeof dv === 'string' && U.parseISO(dv)) date = dv; }
      if (!date && xv.date) date = xv.date;
      var key = plan ? keyOf(rec, o) : null;
      var cls = plan ? (plan.map[key] || 'cother') : 'c1';
      var it = {
        rec: rec, i: i, label: label, x: xv.d, y: y, date: date, key: key, cls: cls,
        shape: cls === 'cother' ? 'dot' : (plan ? (plan.shape[key] || 'circle') : 'circle'),
        reason: xv.d === null ? 'no_x' : ((y === null || !(y > 0)) ? 'no_y' : null),
        clamp: 0, inZone: false, px: 0, py: 0
      };
      if (!it.reason) {
        it.clamp = it.x < o.xMin ? -1 : (it.x > o.xMax ? 1 : 0);
        it.inZone = !!zone && it.x <= zone.xMax && (zone.xMin === null || it.x >= zone.xMin) && it.y >= zone.yMin;
      }
      return it;
    });
    var plotted = items.filter(function (it) { return !it.reason; });
    var noX = items.filter(function (it) { return it.reason === 'no_x'; }).length;
    var noY = items.filter(function (it) { return it.reason === 'no_y'; }).length;
    var nLeft = plotted.filter(function (it) { return it.clamp === -1; }).length;
    var nRight = plotted.filter(function (it) { return it.clamp === 1; }).length;
    var nZone = plotted.filter(function (it) { return it.inZone; }).length;

    var xWord = dateField ? humanize(dateField) : humanize(o.xField);
    var xLabel = str(cfg.x_label) || (dateField || xFromDates ? 'Days until ' + xWord : cap(humanize(o.xField)));
    var yWord = o.yLabel;
    function yText(v) { return o.money ? U.fmtMoney(v, false) : U.fmtNum(v, false); }

    // ---- click
    function entityId(rec) {
      if (!U.isBlank(rec.entity_id) && typeof rec.entity_id !== 'object') return String(rec.entity_id);
      if (U.isBlank(rec.id) || typeof rec.id === 'object') return null;
      var id = String(rec.id);
      return (o.dataset === 'entities' || id.indexOf(':') > 0) ? id : null;
    }
    /* What a click on one point does. The shared chart click (SAM.chartClick) handles the view, param, filter
       and entity forms with the point's value as the key; a point is one record, so the fallback (and "record")
       opens that record's details instead of a one-row records list. */
    function filterField(id) {
      var defs = Array.isArray(ctx.filterDefs) ? ctx.filterDefs : [];
      for (var i = 0; i < defs.length; i++) if (defs[i] && defs[i].id === id && typeof defs[i].field === 'string') return defs[i].field;
      return String(id);
    }
    function clickPlan(it) {
      var c = o.click, rec = it.rec;
      if (c === 'none' || c === false || c === null) return null;
      if (isObj(c) && (c.filter || c.param || (typeof c.view === 'string' && c.view))) {
        if (!c.filter && !c.param) return { click: c, key: it.label, hint: 'Click to open ' + c.view };
        var f = (typeof c.field === 'string' && c.field) ? c.field : (c.filter ? filterField(c.filter) : 'id');
        var v = U.getField(rec, f);
        if (!U.isBlank(v) && typeof v !== 'object') {
          var key = String(v);
          return { click: c, key: key, hint: c.filter && typeof ctx.setFilter === 'function' ? 'Click to filter by ' + key : (c.view ? 'Click to open ' + c.view : 'Click to select ' + key) };
        }
      } else if (isObj(c) && c.entity) {
        var id = entityId(rec);
        if (id) return { click: { view: (SAM.cfg() || {}).entity_view || 'title', param: 'entity' }, key: id, hint: 'Click to open the title' };
      }
      return { click: null, hint: 'Click for details' };
    }
    function clickHint(it) { var p = clickPlan(it); return p ? p.hint : ''; }
    function act(it) {
      if (!it) return;
      var p = clickPlan(it), rec = it.rec;
      if (!p) return;
      U.hideTip();
      try {
        if (p.click && typeof SAM.chartClick === 'function') {
          SAM.chartClick(p.click, p.key, [rec], ctx, { title: it.label, dataset: o.dataset, columns: modalColumns() });
        } else if (typeof ctx.openRecord === 'function') {
          ctx.openRecord(rec, { dataset: o.dataset, asOf: SAM.recordAsOf(rec, o.dataset), title: it.label });
        }
      } catch (e) {
        if (SAM.toast) SAM.toast('Could not open: ' + (e && e.message ? e.message : 'unknown error'), true);
      }
    }
    // columns for the records list SAM.chartClick falls back to (for example a filter click with no setFilter)
    function modalColumns() {
      var cols = [{ field: o.labelField, label: o.labelTitle }, { field: o.xField, label: cap(humanize(o.xField)), format: 'number' },
        { field: o.yField, label: cap(o.yLabel), format: o.money ? 'money' : 'number' }];
      if (o.colorBy) cols.push({ field: o.colorBy, label: o.colorLabel || cap(humanize(o.colorBy)) });
      if (dateField && dateField !== o.xField) cols.push({ field: dateField, label: cap(humanize(dateField)), format: 'date' });
      return cols;
    }

    // ---- words for one point (tooltip, live region, table)
    function xText(it) {
      var s = cap(relDays(it.x));
      if (it.date) s += ', ' + xWord + ' ' + U.fmtDate(it.date, true);
      return s;
    }
    function keyText(it) {
      if (!plan) return '';
      return (o.colorLabel ? o.colorLabel + ': ' : '') + it.key + (it.cls === 'cother' && plan.map[it.key] !== 'cother' ? ' (shown as Other)' : '');
    }
    /* Where the points beyond the day range are: "More than 1 year out", "More than 30 days ago". */
    function beyondText(dir) {
      if (dir === 1) return o.xMax === 0 ? 'Still ahead' : (o.xMax > 0 ? 'More than ' + spanWord(o.xMax) + ' out' : 'Less than ' + spanWord(o.xMax) + ' ago');
      return o.xMin === 0 ? 'Already past' : (o.xMin < 0 ? 'More than ' + spanWord(o.xMin) + ' ago' : 'Sooner than ' + spanWord(o.xMin) + ' out');
    }
    function edgeText(it) {
      if (it.clamp === 1) return beyondText(1) + ': shown as an arrow in the "later" strip at the right edge';
      if (it.clamp === -1) return beyondText(-1) + ': shown as an arrow in the "earlier" strip at the left edge';
      return '';
    }
    function tipLines(it) {
      var lines = [yText(it.y) + ' ' + yWord, xText(it)];
      if (plan) lines.push(el('div', {}, [el('span', { class: 'riskmap-tipkey ' + it.cls, 'aria-hidden': 'true' }), keyText(it)]));
      if (it.inZone) lines.push('In the ' + (zone.label || 'highlighted') + ' zone');
      var e = edgeText(it); if (e) lines.push(e);
      var h = clickHint(it); if (h) lines.push(h);
      return lines;
    }
    function sayText(it) {
      var parts = [it.label, yText(it.y) + ' ' + yWord, xText(it)];
      if (plan) parts.push(keyText(it));
      if (it.inZone) parts.push('in the ' + (zone.label || 'highlighted') + ' zone');
      var e = edgeText(it); if (e) parts.push(e);
      return parts.join('. ') + '.';
    }

    // ---- containers
    var chartBox = el('div', { class: 'riskmap' });
    var tableBox = el('div', { class: 'tablewrap riskmap-tablewrap hidden' });

    // legend: the marker (color and shape) and the word for every class present, so color is never the only cue
    if (plan && plotted.length) {
      var counts = Object.create(null);
      plotted.forEach(function (it) { var k = it.cls === 'cother' ? '\u0000other' : it.key; counts[k] = (counts[k] || 0) + 1; });
      var legend = el('div', { class: 'legend riskmap-legend', role: 'list', 'aria-label': (o.colorLabel || 'Color') + ' legend' });
      plan.keys.forEach(function (k) {
        if (!has(counts, k) || plan.map[k] === 'cother') return;
        legend.appendChild(el('span', { class: 'key', role: 'listitem' }, [
          swatch(plan.shape[k], plan.map[k]), k + ' ',
          el('span', { class: 'riskmap-n', text: '(' + U.fmtNum(counts[k]) + ')' })
        ]));
      });
      if (has(counts, '\u0000other')) {
        legend.appendChild(el('span', { class: 'key', role: 'listitem' }, [
          swatch('dot', 'cother'), 'Other ',
          el('span', { class: 'riskmap-n', text: '(' + U.fmtNum(counts['\u0000other']) + ')' })
        ]));
      }
      if (legend.childNodes.length) chartBox.appendChild(legend);
    }

    var plotBox = el('div', { class: 'riskmap-plot' });
    var live = el('div', { class: 'riskmap-sr', 'aria-live': 'polite' });
    if (plotted.length) chartBox.appendChild(plotBox);
    else chartBox.appendChild(el('div', { class: 'empty', text: 'Nothing to plot: each point needs a value for ' + xWord + ' and ' + yWord + ' above ' + (o.money ? '$0' : '0') + ', and none of the ' + plural(items.length, 'record') + ' has both. The table lists them.' }));
    chartBox.appendChild(live);

    // footnote
    var note = el('div', { class: 'riskmap-note' });
    if (zone && plotted.length) {
      var zx = zone.xMin === null ? 'within ' + U.fmtNum(zone.xMax) + ' days or already past' : 'from ' + relDays(zone.xMin) + ' to ' + relDays(zone.xMax);
      note.appendChild(el('div', { text: (zone.label || 'Zone') + ': ' + zx + ', and ' + yWord + ' of ' + fmtShort(zone.yMin, o.money) + ' or more. ' + plural(nZone, 'record') + '.' }));
    }
    if (nRight) note.appendChild(el('div', { text: plural(nRight, 'record') + ' ' + beyondText(1).toLowerCase() + (nRight === 1 ? ' sits' : ' sit') + ' in the "later" strip at the right edge, drawn as arrows.' }));
    if (nLeft) note.appendChild(el('div', { text: plural(nLeft, 'record') + ' ' + beyondText(-1).toLowerCase() + (nLeft === 1 ? ' sits' : ' sit') + ' in the "earlier" strip at the left edge, drawn as arrows.' }));
    if (noX || noY) {
      var bits = [];
      if (noX) bits.push(U.fmtNum(noX) + ' with no ' + xWord);
      if (noY) bits.push(U.fmtNum(noY) + ' with no ' + yWord + ' above ' + (o.money ? '$0' : '0'));
      note.appendChild(el('div', { text: plural(noX + noY, 'record') + ' not plotted: ' + bits.join(', ') + '. The table lists every record.' }));
    }
    if (note.childNodes.length) chartBox.appendChild(note);

    // ---- chart drawing (redrawn at the real width so text stays at its true size)
    var svgNode = null, lastW = 0, cur = -1;
    var nav = plotted.slice().sort(function (a, b) { return (a.x - b.x) || (b.y - a.y); });

    function draw(W) {
      W = Math.max(300, Math.round(W));
      lastW = W;
      var H = o.height;
      var hasL = nLeft > 0, hasR = nRight > 0;

      // y scale
      var lo = Infinity, hi = -Infinity;
      plotted.forEach(function (it) { if (it.y < lo) lo = it.y; if (it.y > hi) hi = it.y; });
      var yTicks = [], yLabelSkip = 1, yA, yB, linMax;
      if (o.log) {
        yA = Math.floor(lg(lo) + 1e-9); yB = Math.ceil(lg(hi) - 1e-9);
        if (yB <= yA) yB = yA + 1;
        for (var k = yA; k <= yB; k++) {
          yTicks.push(Math.pow(10, k));
          if (yB - yA <= 2 && k < yB) { yTicks.push(2 * Math.pow(10, k)); yTicks.push(5 * Math.pow(10, k)); }
        }
        yTicks.sort(function (a, b) { return a - b; });
        if (yB - yA > 7) yLabelSkip = 2;
      } else {
        var step = niceStep(hi, 5);
        linMax = Math.ceil(hi / step - 1e-9) * step;
        if (!(linMax > 0)) linMax = hi > 0 ? hi : 1;
        for (var t = 0; t <= linMax + step / 2; t += step) yTicks.push(Math.round(t * 1e6) / 1e6);
      }
      var yLabels = yTicks.map(function (v, idx) {
        if (o.log && yLabelSkip > 1) { var e = Math.round(lg(v)); if (Math.abs(lg(v) - e) > 1e-6 || (e - yA) % yLabelSkip) return ''; }
        return fmtShort(v, o.money);
      });
      var yLabW = 0;
      yLabels.forEach(function (s) { yLabW = Math.max(yLabW, textW(s, 10.5)); });

      var mL = Math.max(34, Math.ceil(yLabW) + 8), mR = 10, mT = 22, mB = 40;
      var plotL = mL + (hasL ? GUTTER : 0), plotR = W - mR - (hasR ? GUTTER : 0);
      var plotT = mT, plotB = H - mB;
      var pw = Math.max(40, plotR - plotL), ph = Math.max(40, plotB - plotT);
      function xs(v) { return plotL + (v - o.xMin) / (o.xMax - o.xMin) * pw; }
      function ys(v) {
        var f = o.log ? (lg(v) - yA) / (yB - yA) : v / linMax;
        return plotB - clamp(f, 0, 1) * ph;
      }
      var gutterLX = mL + GUTTER / 2 - 1, gutterRX = plotR + 2 + (GUTTER - 2) / 2;

      var svg = svgEl('svg', {
        class: 'riskmap-svg', viewBox: '0 0 ' + W + ' ' + H, tabindex: '0', role: 'group',
        'aria-roledescription': 'scatter plot',
        'aria-label': (cfg.title ? cfg.title + ': ' : 'Risk map: ') + plural(plotted.length, 'point') + ' plotted. Arrow keys move between points, Enter opens one. The Table button lists every record.'
      });

      // strips for points beyond the day range
      if (hasL) {
        svgEl('rect', { class: 'riskmap-gutter', x: mL, y: plotT, width: GUTTER - 2, height: ph }, svg);
        svgText(svg, mL + (GUTTER - 2) / 2, plotT - 8, 'earlier', 'riskmap-tick', 'middle');
      }
      if (hasR) {
        svgEl('rect', { class: 'riskmap-gutter', x: plotR + 2, y: plotT, width: GUTTER - 2, height: ph }, svg);
        svgText(svg, plotR + 2 + (GUTTER - 2) / 2, plotT - 8, 'later', 'riskmap-tick', 'middle');
      }

      // zone (soon and big)
      var zoneBox = null;
      if (zone && zone.xMax >= o.xMin && (zone.xMin === null || zone.xMin <= o.xMax)) {
        var zl = zone.xMin === null ? plotL : xs(Math.max(zone.xMin, o.xMin));
        var zr = xs(Math.min(zone.xMax, o.xMax));
        var zb = (o.log ? (zone.yMin > 0 ? ys(zone.yMin) : plotB) : ys(Math.max(0, zone.yMin)));
        if (zone.yMin > (o.log ? Math.pow(10, yB) : linMax)) zb = plotT;
        if (zr - zl > 1 && zb - plotT > 1) {
          svgEl('rect', { class: 'riskmap-zone riskmap-f-' + zone.cls, x: r1(zl), y: plotT, width: r1(zr - zl), height: r1(zb - plotT) }, svg);
          zoneBox = { zl: zl, zr: zr, zb: zb };
        }
      }

      // grid: horizontal at y ticks (across the strips), vertical at day ticks
      yTicks.forEach(function (v, idx) {
        var y = crisp(ys(v));
        line(svg, mL, y, W - mR, y, 'riskmap-grid');
        if (yLabels[idx]) svgText(svg, mL - 6, ys(v) + 3.5, yLabels[idx], 'riskmap-tick', 'end');
      });

      // past ticks only inside the range: the left edge itself is the axis end and sits under the y labels
      var xt = X_TICKS.filter(function (v) { return v >= o.xMin && v <= o.xMax; })
        .concat(X_TICKS_PAST.filter(function (v) { return v > o.xMin && v <= o.xMax; }));
      if (xt.length < 2) {
        var st = niceStep(o.xMax - o.xMin, 5);
        xt = [];
        for (var tv = Math.ceil(o.xMin / st) * st; tv <= o.xMax + 1e-9; tv += st) xt.push(Math.round(tv * 1e6) / 1e6);
      }
      xt.forEach(function (v) { if (v !== 0) line(svg, crisp(xs(v)), plotT, crisp(xs(v)), plotB, 'riskmap-grid'); });
      line(svg, mL, crisp(plotB), W - mR, crisp(plotB), 'riskmap-axis');
      if (o.xMin <= 0 && o.xMax >= 0) line(svg, crisp(xs(0)), plotT - 4, crisp(xs(0)), plotB + 4, 'riskmap-today');

      // zone edges and its label
      var placed = [];
      if (zoneBox) {
        if (zoneBox.zr < plotR - 1) line(svg, crisp(zoneBox.zr), plotT, crisp(zoneBox.zr), zoneBox.zb, 'riskmap-zone-edge riskmap-s-' + zone.cls);
        if (zoneBox.zb < plotB - 1) line(svg, zoneBox.zl, crisp(zoneBox.zb), zoneBox.zr, crisp(zoneBox.zb), 'riskmap-zone-edge riskmap-s-' + zone.cls);
      }

      // x tick labels: today first, then "past", then the rest; a label that would overlap one already placed is skipped
      var row = plotB + 15, taken = [], minLeft = mL - 4;
      function tryLabel(x, text, cls) {
        var w = textW(text, 10.5), a = x - w / 2, b = x + w / 2;
        // never under the y labels (the lowest one sits on the axis line)
        if (a < minLeft) { a = minLeft; b = a + w; }
        if (b > W) { b = W; a = W - w; }
        for (var q = 0; q < taken.length; q++) if (a < taken[q][1] + 6 && b > taken[q][0] - 6) return false;
        taken.push([a, b]);
        svgText(svg, (a + b) / 2, row, text, cls, 'middle');
        return true;
      }
      var hasToday = o.xMin <= 0 && o.xMax >= 0;
      if (hasToday) tryLabel(xs(0), 'today', 'riskmap-tick riskmap-tick-today');
      /* "past" names the side left of today. With the default range that side is narrow (30 of 395 days), so the
         label sits as close to its middle as the today label allows; when it cannot fit in the tick row it goes on
         the axis-title row under that side instead of being dropped. */
      var pastAt = null;
      if (o.xMin < 0) {
        // not under the "earlier" strip when it is drawn: that strip has its own caption
        var x0 = xs(Math.min(0, o.xMax)), pw0 = textW('past', 10.5), pastMin = hasL ? plotL - 2 : minLeft;
        var pr = Math.min((plotL + x0) / 2 + pw0 / 2, hasToday ? x0 - textW('today', 10.5) / 2 - 7 : x0);
        if (!(pr - pw0 >= pastMin && tryLabel(pr - pw0 / 2, 'past', 'riskmap-tick')) && x0 - plotL >= 8) {
          pastAt = Math.max((plotL + x0) / 2, pastMin + pw0 / 2);
        }
      }
      xt.filter(function (v) { return v > 0; }).sort(function (a, b) { return a - b; }).forEach(function (v) { tryLabel(xs(v), tickLabel(v), 'riskmap-tick'); });
      xt.filter(function (v) { return v < 0; }).sort(function (a, b) { return b - a; }).forEach(function (v) { tryLabel(xs(v), tickLabel(v), 'riskmap-tick'); });
      var xtCenter = (plotL + plotR) / 2, xtHalf = textW(xLabel, 11) / 2;
      svgText(svg, xtCenter, H - 6, xLabel, 'riskmap-axis-title', 'middle');
      if (pastAt !== null && pastAt + textW('past', 10.5) / 2 + 8 < xtCenter - xtHalf) svgText(svg, pastAt, H - 6, 'past', 'riskmap-tick', 'middle');
      // y title above the y labels; right of the "earlier" caption when that strip is drawn
      var yTitleX = hasL ? mL + (GUTTER - 2) / 2 + textW('earlier', 10.5) / 2 + 8 : 0;
      svgText(svg, yTitleX, 12, cap(yWord) + (o.log ? ' (log scale)' : ''), 'riskmap-axis-title', 'start');

      // point positions
      var r = o.pointSize / 2;
      plotted.forEach(function (it) {
        it.py = ys(it.y);
        it.px = it.clamp === 1 ? gutterRX : (it.clamp === -1 ? gutterLX : xs(it.x));
      });

      // points: smaller amounts first so the large ones sit on top; zone points last
      var order = plotted.slice().sort(function (a, b) { return ((a.inZone ? 1 : 0) - (b.inZone ? 1 : 0)) || (a.y - b.y); });
      var g = svgEl('g', { 'aria-hidden': 'true' }, svg);
      order.forEach(function (it) {
        var cls = 'riskmap-pt riskmap-f-' + it.cls;
        if (it.clamp) {
          var s = o.pointSize, dir = it.clamp, x = it.px, y = it.py;
          var tip = x + dir * s * 0.62, back = x - dir * s * 0.48, half = s * 0.62;
          svgEl('path', { class: cls, d: 'M' + r1(back) + ' ' + r1(y - half) + 'L' + r1(tip) + ' ' + r1(y) + 'L' + r1(back) + ' ' + r1(y + half) + 'Z' }, g);
        } else {
          shapeNode(it.shape, it.px, it.py, o.pointSize, 1, cls, g);
        }
      });

      // direct labels: the largest points in the zone (or overall without a zone), never overlapping
      if (zoneBox && zone.label) {
        var zt = (zone.label || '') + ' (' + U.fmtNum(nZone) + ')';
        var zx0 = zoneBox.zl + 6, zy0 = plotT + 14;
        // a surface chip behind the label so the today line and grid never run through it
        svgEl('rect', { class: 'riskmap-chip', x: r1(zx0 - 4), y: r1(zy0 - 12), width: r1(textW(zt, 11.5) + 6), height: 16, rx: 3 }, svg);
        svgText(svg, zx0, zy0, zt, 'riskmap-zone-label', 'start');
        placed.push([zx0 - 2, zy0 - 11, zx0 + textW(zt, 11.5) + 2, zy0 + 3]);
      }
      if (o.labelTop > 0) {
        var cands = plotted.filter(function (it) { return !it.clamp && (zone ? it.inZone : true); })
          .sort(function (a, b) { return b.y - a.y; }).slice(0, o.labelTop);
        var ringR = r * 1.25 + 2;   // clears the diamond and triangle tips too, ring included
        cands.forEach(function (it) {
          var text = shorten(it.label, LABEL_MAX), w = textW(text, 11), hh = 13;
          var opts = [
            { x: it.px + ringR + 4, y: it.py + 4, a: 'start', box: [it.px + ringR + 3, it.py - hh / 2, it.px + ringR + 5 + w, it.py + hh / 2] },
            { x: it.px - ringR - 4, y: it.py + 4, a: 'end', box: [it.px - ringR - 5 - w, it.py - hh / 2, it.px - ringR - 3, it.py + hh / 2] },
            { x: it.px, y: it.py - ringR - 5, a: 'middle', box: [it.px - w / 2, it.py - ringR - 5 - 11, it.px + w / 2, it.py - ringR - 3] },
            { x: it.px, y: it.py + ringR + 13, a: 'middle', box: [it.px - w / 2, it.py + ringR + 2, it.px + w / 2, it.py + ringR + 16] }
          ];
          // a centered label (above or below) may slide sideways to stay inside the plot, as long as it still spans its point
          opts.forEach(function (op) {
            if (op.a !== 'middle') return;
            var shift = 0;
            if (op.box[0] < plotL) shift = plotL - op.box[0];
            else if (op.box[2] > W - 2) shift = (W - 2) - op.box[2];
            if (!shift || Math.abs(shift) > w / 2 - 4) return;
            op.x += shift; op.box[0] += shift; op.box[2] += shift;
          });
          var best = null, bestHits = Infinity;
          opts.forEach(function (op) {
            var b = op.box;
            if (b[0] < plotL - 2 || b[2] > W - 2 || b[1] < plotT - 2 || b[3] > plotB + 2) return;
            for (var q = 0; q < placed.length; q++) {
              var p = placed[q];
              if (b[0] < p[2] && b[2] > p[0] && b[1] < p[3] && b[3] > p[1]) return;
            }
            var hits = 0;
            plotted.forEach(function (o2) {
              if (o2 === it) return;
              if (o2.px + ringR > b[0] && o2.px - ringR < b[2] && o2.py + ringR > b[1] && o2.py - ringR < b[3]) hits += 1;
            });
            if (hits < bestHits) { best = op; bestHits = hits; }
          });
          if (!best) return; // no free spot: skip this label rather than overlap another
          placed.push(best.box);
          var tn = svgText(svg, best.x, best.y, text, 'riskmap-lbl riskmap-halo', best.a);
          tn.setAttribute('aria-hidden', 'true');
        });
      }

      // hover ring and the nearest-point hit layer
      var hot = svgEl('circle', { class: 'riskmap-hot', r: r1(r + 4), cx: -100, cy: -100, visibility: 'hidden' }, svg);
      var hit = svgEl('rect', { class: 'riskmap-hit', x: 0, y: 0, width: W, height: H }, svg);

      function showHot(it) {
        if (!it) { hot.setAttribute('visibility', 'hidden'); return; }
        hot.setAttribute('cx', r1(it.px)); hot.setAttribute('cy', r1(it.py));
        hot.setAttribute('visibility', 'visible');
      }
      function nearest(clientX, clientY) {
        var m = svg.getScreenCTM ? svg.getScreenCTM() : null, inv = null;
        if (!m) return null;
        // a collapsed chart has a singular matrix, and SVGMatrix.inverse() throws on one
        try { inv = m.inverse(); } catch (e) { return null; }
        var sx = inv.a * clientX + inv.c * clientY + inv.e, sy = inv.b * clientX + inv.d * clientY + inv.f;
        var scale = Math.sqrt(Math.abs(m.a * m.d - m.b * m.c)) || 1;
        var lim = HIT_PX / scale, best = null, bd = lim * lim;
        plotted.forEach(function (it) {
          var dx = it.px - sx, dy = it.py - sy, d = dx * dx + dy * dy;
          if (d <= bd) { bd = d; best = it; }
        });
        return best;
      }
      function screenOf(it) {
        var m = svg.getScreenCTM ? svg.getScreenCTM() : null;
        if (!m) { var b = svg.getBoundingClientRect(); return { x: b.left + it.px, y: b.top + it.py }; }
        return { x: m.a * it.px + m.c * it.py + m.e, y: m.b * it.px + m.d * it.py + m.f };
      }
      hit.addEventListener('pointermove', function (e) {
        var it = nearest(e.clientX, e.clientY);
        showHot(it);
        hit.style.cursor = it && clickHint(it) ? 'pointer' : 'default';
        if (it) U.showTip(it.label, tipLines(it), e.clientX, e.clientY);
        else U.hideTip();
      });
      hit.addEventListener('pointerleave', function () { if (document.activeElement !== svg) showHot(null); U.hideTip(); });
      hit.addEventListener('click', function (e) { var it = nearest(e.clientX, e.clientY); if (it) act(it); });

      // keyboard: arrow keys walk the points in day order, Enter opens, Escape hides the readout
      function focusPoint(idx) {
        if (!nav.length) return;
        cur = clamp(idx, 0, nav.length - 1);
        var it = nav[cur];
        showHot(it);
        var p = screenOf(it);
        U.showTip(it.label, tipLines(it), p.x, p.y);
        live.textContent = 'Point ' + (cur + 1) + ' of ' + nav.length + '. ' + sayText(it);
      }
      // start on the largest point in the zone when there is one, else the first in day order
      function startIndex() {
        var bestZ = -1;
        nav.forEach(function (it, idx) { if (it.inZone && (bestZ < 0 || it.y > nav[bestZ].y)) bestZ = idx; });
        return bestZ >= 0 ? bestZ : 0;
      }
      // a mouse click also focuses the chart; only keyboard focus shows the readout (the click acts on its own point)
      function keyboardFocus() { try { return svg.matches(':focus-visible'); } catch (e) { return true; } }
      svg.addEventListener('focus', function () {
        if (!nav.length || !keyboardFocus()) return;
        focusPoint(cur < 0 ? startIndex() : cur);
      });
      svg.addEventListener('blur', function () { showHot(null); U.hideTip(); });
      svg.addEventListener('keydown', function (e) {
        if (!nav.length) return;
        var k = e.key;
        if (cur < 0 && /^Arrow/.test(k)) { e.preventDefault(); focusPoint(startIndex()); }
        else if (k === 'ArrowRight' || k === 'ArrowDown') { e.preventDefault(); focusPoint(cur + 1); }
        else if (k === 'ArrowLeft' || k === 'ArrowUp') { e.preventDefault(); focusPoint(cur - 1); }
        else if (k === 'Home') { e.preventDefault(); focusPoint(0); }
        else if (k === 'End') { e.preventDefault(); focusPoint(nav.length - 1); }
        else if (k === 'Enter' || k === ' ' || k === 'Spacebar') { e.preventDefault(); if (cur >= 0) act(nav[cur]); }
        else if (k === 'Escape') { showHot(null); U.hideTip(); }
      });

      var hadFocus = svgNode && document.activeElement === svgNode;
      U.clear(plotBox);
      plotBox.appendChild(svg);
      svgNode = svg;
      if (hadFocus) svg.focus();
    }

    if (plotted.length) {
      var vw = window.innerWidth || 1200;
      var span = vw <= 720 ? 12 : (vw <= 1100 ? (o.width <= 5 ? 6 : (o.width <= 9 ? 12 : o.width)) : o.width);
      draw(Math.max(300, (vw - 64) * span / 12 - 30));
      if (typeof window.ResizeObserver === 'function') {
        var pending = false;
        var ro = new window.ResizeObserver(function () {
          if (!plotBox.isConnected) { ro.disconnect(); return; }
          if (pending) return;
          pending = true;
          window.requestAnimationFrame(function () {
            pending = false;
            var w = Math.floor(plotBox.clientWidth);
            if (w >= 120 && Math.abs(w - lastW) > 2) draw(w);
          });
        });
        ro.observe(plotBox);
      }
    }

    // ---- table twin: every record, sorted by days (no date last)
    var rows = items.slice().sort(function (a, b) {
      if (a.x === null && b.x === null) return (b.y || 0) - (a.y || 0);
      if (a.x === null) return 1;
      if (b.x === null) return -1;
      return (a.x - b.x) || ((b.y || 0) - (a.y || 0));
    });
    var hasDate = !!(dateField || xFromDates);
    function whereText(it) {
      if (it.reason === 'no_x') return 'Not plotted: no ' + xWord;
      if (it.reason === 'no_y') return 'Not plotted: no ' + yWord + ' above ' + (o.money ? '$0' : '0');
      if (it.inZone) return (zone.label || 'Zone') + (it.clamp ? ', at the edge' : '');
      if (it.clamp === 1) return 'Later strip';
      if (it.clamp === -1) return 'Earlier strip';
      return 'Plotted';
    }
    // CSV of exactly this table, with plain numbers (days signed, amount unformatted) for a spreadsheet
    function downloadCsv() {
      var cols = [{ field: 'label', label: o.labelTitle }, { field: 'days', label: 'Days (negative = past)' }, { field: 'amount', label: cap(yWord) }];
      if (plan) cols.push({ field: 'key', label: o.colorLabel || 'Color' });
      if (hasDate) cols.push({ field: 'date', label: cap(xWord) });
      cols.push({ field: 'where', label: 'On the map' });
      var out = rows.map(function (it) {
        return { label: it.label, days: it.x === null ? '' : Math.round(it.x), amount: it.y === null ? '' : it.y, key: it.key, date: it.date || '', where: whereText(it) };
      });
      SAM.download(String(cfg.title || 'risk_map').replace(/[^A-Za-z0-9]+/g, '_') + '.csv', SAM.toCSV(out, cols), 'text/csv');
    }
    function buildTable() {
      var t = el('table', { class: 'data riskmap-table' });
      var hr = el('tr', {}, [el('th', { text: o.labelTitle }), el('th', { class: 'right', text: 'Days' }), el('th', { class: 'right', text: cap(yWord) })]);
      if (plan) hr.appendChild(el('th', { text: o.colorLabel || 'Color' }));
      if (hasDate) hr.appendChild(el('th', { text: cap(xWord) }));
      hr.appendChild(el('th', { text: 'On the map' }));
      t.appendChild(el('thead', {}, [hr]));
      var tb = el('tbody');
      var clickable = !(o.click === 'none' || o.click === false || o.click === null);
      rows.forEach(function (it) {
        var attrs = {};
        if (clickable) {
          attrs.tabindex = 0;
          attrs.onclick = function () { act(it); };
          attrs.onkeydown = function (e) { if (e.key === 'Enter') { e.preventDefault(); act(it); } };
        }
        var tr = el('tr', attrs);
        tr.appendChild(el('td', {}, [el('span', { class: 'ellipsis', text: it.label, title: it.label })]));
        tr.appendChild(el('td', { class: 'days', text: it.x === null ? '' : relDays(it.x) }));
        tr.appendChild(el('td', { class: o.money ? 'money' : 'num', text: it.y === null ? '' : yText(it.y) }));
        if (plan) {
          var shown = it.cls === 'cother' && plan.map[it.key] !== 'cother' ? it.key + ' (Other)' : it.key;
          tr.appendChild(el('td', {}, [el('span', { class: 'riskmap-key' }, [swatch(it.shape, it.cls), shown])]));
        }
        if (hasDate) {
          var td = el('td', { class: 'date' });
          if (it.date) {
            var asOf = (dateField && SAM.fieldAsOf ? SAM.fieldAsOf(it.rec, dateField) : null) || SAM.recordAsOf(it.rec, o.dataset);
            if (typeof SAM.dateCell === 'function') td.appendChild(SAM.dateCell(it.date, asOf, U.dateChipMode(dateField || o.xField)));
            else td.textContent = U.fmtDate(it.date, true);
          }
          tr.appendChild(td);
        }
        tr.appendChild(el('td', { class: 'riskmap-where', text: whereText(it) }));
        tb.appendChild(tr);
      });
      t.appendChild(tb);
      return t;
    }
    tableBox.appendChild(el('div', { class: 'tabletools' }, [
      el('button', { class: 'btn small', type: 'button', text: 'CSV', title: 'Download this table as CSV (plain numbers)', onclick: function () {
        try { downloadCsv(); } catch (e) { if (SAM.toast) SAM.toast('Could not build the CSV: ' + (e && e.message ? e.message : 'unknown error'), true); }
      } }),
      el('span', { class: 'count', text: plural(items.length, 'record') + ', ' + U.fmtNum(plotted.length) + ' plotted' + (nZone ? ', ' + U.fmtNum(nZone) + ' in ' + (zone.label || 'the zone') : '') })
    ]));
    tableBox.appendChild(buildTable());

    // ---- chart / table toggle (the frame's Table button)
    var frame = body.parentNode;
    var asTable = !!(frame && frame.classList && frame.classList.contains('as-table'));
    function applyMode() {
      U.hideTip();
      if (asTable) { chartBox.classList.add('hidden'); tableBox.classList.remove('hidden'); }
      else { chartBox.classList.remove('hidden'); tableBox.classList.add('hidden'); }
    }
    applyMode();
    body.addEventListener('sam:toggle-table', function () {
      if (frame && frame.classList) asTable = frame.classList.contains('as-table');
      else asTable = !asTable;
      applyMode();
    });

    body.appendChild(chartBox);
    body.appendChild(tableBox);
  }

  // ------------------------------------------------------------------ register
  var IMPL = {
    label: 'Risk map',
    description: 'What to act on now: days until a date against the amount, colored by readiness, with an "act now" zone.',
    help:
      'riskmap fields:\n' +
      '"dataset": dataset name (default "entities"). "query": the standard query (derive, where, any, sort, limit); global view filters apply.\n' +
      '"x_field": days until a date, negative = already past (default "days_to_end"). A field holding dates also works (converted to days from today). "x_label": the x axis title (default "Days until <date field>").\n' +
      '"x_range": [min, max] days shown on the axis (default [-30, 365]). Ticks at today, 30, 60, 90 and 180 days and 1 year (more on wider ranges, and "30d ago" style ticks inside a wider past); the past side is labeled "past"; on a narrow chart a tick label that would touch another is left out (the grid line stays). Points outside the range are drawn as arrows in an "earlier" or "later" strip at that edge, and their tooltip says so.\n' +
      '"date_field": the date shown in tooltips and the table (default: for x_field "days_to_<name>", the record\'s "<name>_date", for example end_date; for "days_to" (events), the record\'s "date").\n' +
      '"y_field": the amount (default "annual_current"). "y_scale": "log" (default; ticks $1K, $10K, $100K, $1M, $10M over the data range) | "linear" (round ticks from 0). "y_format": "money" | "number" (default money when the field name looks like money). "y_label": axis and tooltip wording (default the field name).\n' +
      'Records with no x value or no y above 0 are not plotted (a value must be a number or a plain amount such as "$1,200"; text such as "TBD" or "FY27" is not a value); a footnote counts them and the table view lists them.\n' +
      '"label_field": the point name (default "name"). "label_title": its table header. "label_top": direct labels for the largest points inside the zone, or overall when "zone" is false (default 6, 0 for none, at most 20); a label that would overlap another label or the zone title is skipped.\n' +
      '"color_by": optional field that colors the points. At most 3 values get a color (a scatter compares every point with every other, so more hues would blur); the rest are gray "Other". Which 3: "order" first, then values pinned in "colors", then the most common values across the whole dataset, so a value keeps its color when filters change. "colors": {"value": "s-good|s-warning|s-serious|s-critical|s-neutral|c1..c8|cother"} (status classes only when the value means good or bad; unpinned values take c1, c2, c3; unknown class names are ignored). "order": ["value", ...] also sets the legend order. "color_label": legend, tooltip and table wording (default the field name). "blank_label": the value used for blanks (default "Not set"). Each color also has its own marker shape, so color is never the only cue: s-good circle, s-warning triangle, s-serious square, s-critical diamond, other classes the first free shape, Other a small dot; the legend and the table show the same marker.\n' +
      '"zone": {"x_max": 90, "y_min": 100000, "label": "Act now", "x_min": optional, "color": "s-critical"} a softly tinted area in the top-left (soon and big) with its label and count; without x_min it also takes every past point. The footnote spells out the rule. false hides it.\n' +
      '"click": {"entity": true} (default: opens the title view for the point\'s entity_id or id, else the record details) | "record" (always the record details) | {"view": "viewId", "param": "name", "field": "id", "filters": {}} (navigate; param = the point\'s field) | {"filter": "filterId", "field": optional} (sets that view filter to the point\'s value; field defaults to the filter\'s own field) | {"param": "name", "field": "id"} | "none". The object forms go through the shared chart click (SAM.chartClick); a point whose field is blank opens its record details.\n' +
      '"height": chart height in pixels including the axes (default 360, 220 to 900). "point_size": marker diameter in pixels (default 9, 4 to 24). "empty_text": shown when the query returns nothing (default "No records match."). "no_param_text": shown when a required URL param is missing.\n' +
      'Hover finds the nearest point within 24px. Focus the chart with Tab and use the arrow keys (Home, End) to step through points in day order, Enter to open, Escape to hide the readout. The Table button lists every record with days, amount, color value, date and where it sits on the map, sorted by days; its CSV button downloads that table with plain numbers.',
    defaults: {
      title: 'Risk map',
      width: 12,
      dataset: 'entities',
      query: { where: [{ field: 'open', op: 'eq', value: 'Yes' }] },
      x_field: 'days_to_end',
      x_range: [-30, 365],
      y_field: 'annual_current',
      y_scale: 'log',
      label_field: 'name',
      color_by: 'evidence',
      color_label: 'Evidence',
      colors: { Validated: 's-good', Candidate: 's-warning', Tracker: 's-serious' },
      order: ['Tracker', 'Candidate', 'Validated'],
      zone: { x_max: 90, y_min: 100000, label: 'Act now' },
      label_top: 6,
      click: { entity: true },
      height: 360,
      point_size: 9
    },
    tableView: true,
    render: render
  };

  function register() {
    if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('riskmap', IMPL);
  }
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
