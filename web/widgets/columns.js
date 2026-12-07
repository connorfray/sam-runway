/* SAM Runway widget: columns.
   A wave over time: vertical columns per month or fiscal quarter (amounts or counts), optionally stacked by a
   field, on one y axis with nice ticks and hairline grid. Empty months stay as empty slots, an optional
   "Earlier" column gathers dates before the range, the current month is marked in bold with a tick bar.
   Totals sit on the column caps when they fit; tooltips per segment and per column (keyboard focus per
   column); records modal, filter, param or view on click; a table view. Plain browser JavaScript
   (ES2015 level), no build step. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  var DEFAULT_HEIGHT = 260;
  var DEFAULT_MONTHS = 12;
  var MAX_SERIES = 8;
  var BLANK = '(blank)';
  var X_BAND = 34;                   // about the height of the two-line x axis (only used to drop sub-pixel segments)
  var SEG_GAP = 2;                   // surface gap between stacked segments (the flex gap in .columns-col)
  var MIN_SEG_PX = 1.5;              // thinner segments are not drawn
  var NO_PARAM_TEXT = 'No title selected. Pick one in the box above.';
  var STACK_CLASS = /^(s-(good|warning|serious|critical|neutral)|c[1-8]|cother)$/;
  // a series pinned to a status class carries a glyph beside its word in the legend (the same set as stages),
  // so the status color is never the only cue; Pixel draws its own status sprite on the swatch instead
  var STATUS_GLYPH = { 's-good': '\u2713', 's-warning': '\u25B3', 's-serious': '\u25B2', 's-critical': '!', 's-neutral': '\u25CB' };
  var MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  // Styles only this widget needs. Series and status colors stay in styles.css (c1..c8, cother, s-*).
  var CSS =
    '.columns-root { position: relative; }\n' +
    '.columns-chart { display: grid; grid-template-columns: max-content minmax(0, 1fr); grid-template-rows: minmax(0, 1fr) auto; }\n' +
    '.columns-y { grid-column: 1; grid-row: 1; position: relative; }\n' +
    '.columns-ysz { visibility: hidden; height: 0; overflow: hidden; padding-right: 8px; font-size: 10.5px; line-height: 1; white-space: nowrap; font-variant-numeric: tabular-nums; }\n' +
    '.columns-yin { position: absolute; left: 0; right: 0; bottom: 0; }\n' +
    '.columns-yt { position: absolute; right: 8px; transform: translateY(50%); font-size: 10.5px; line-height: 1; color: var(--text-muted); white-space: nowrap; font-variant-numeric: tabular-nums; }\n' +
    '.columns-plot { grid-column: 2; grid-row: 1; position: relative; min-width: 0; }\n' +
    '.columns-area { position: absolute; left: 0; right: 0; bottom: 0; }\n' +
    '.columns-gl { position: absolute; left: 0; right: 0; height: 1px; transform: translateY(50%); background: var(--grid); pointer-events: none; }\n' +
    '.columns-gl.columns-base { background: var(--baseline); }\n' +
    '.columns-cols { position: absolute; left: 0; right: 0; top: 0; bottom: 0; display: flex; }\n' +
    '.columns-slot { position: relative; flex: 1 1 0; min-width: 0; }\n' +
    '.columns-slot:hover { background: color-mix(in srgb, var(--text-primary) 4%, transparent); }\n' +
    '.columns-slot:focus-visible { outline: 2px solid var(--focus); outline-offset: -2px; }\n' +
    '.columns-root.columns-click .columns-slot { cursor: pointer; }\n' +
    '.columns-col { position: absolute; bottom: 0; left: 50%; transform: translateX(-50%); width: 56%; max-width: 24px; min-width: 1px; min-height: 2px;' +
    ' display: flex; flex-direction: column-reverse; gap: 2px; }\n' +
    '.columns-seg { flex: 1 1 0; min-height: 0; background: var(--series-1); }\n' +
    '.columns-seg.columns-top { border-radius: 4px 4px 0 0; }\n' +
    '.columns-seg:hover { filter: brightness(1.12); }\n' +
    '.columns-tot { position: absolute; left: 50%; transform: translateX(-50%); font-size: 11px; line-height: 1; color: var(--text-secondary); white-space: nowrap; pointer-events: none; }\n' +
    '.columns-x { grid-column: 2; grid-row: 2; display: flex; padding-top: 3px; }\n' +
    '.columns-xl { flex: 1 1 0; min-width: 0; display: flex; justify-content: center; font-size: 11px; line-height: 1.25; color: var(--text-secondary); white-space: nowrap; }\n' +
    '.columns-xi { display: inline-flex; flex-direction: column; align-items: center; }\n' +
    '.columns-xi::before { content: ""; align-self: stretch; height: 2px; margin-bottom: 2px; background: transparent; }\n' +
    '.columns-xy { color: var(--text-muted); min-height: 1.25em; }\n' +
    '.columns-xl.columns-today .columns-xm { font-weight: 700; color: var(--text-primary); }\n' +
    '.columns-xl.columns-today .columns-xi::before { background: var(--text-primary); }\n' +
    '.columns-off { visibility: hidden; }\n' +
    '.columns-tk { display: inline-block; width: 12px; height: 3px; border-radius: 2px; margin-right: 6px; vertical-align: middle; background: var(--series-1); }\n' +
    '.columns-note { margin-top: 6px; font-size: 11.5px; color: var(--text-muted); }\n' +
    '.columns-legend .columns-glyph { margin-left: -2px; font-weight: 700; color: var(--text-primary); }\n' +
    ':root[data-style="pixel"] .columns-legend .columns-glyph { display: none; }\n' +
    '.columns-table th.right { text-align: right; }\n' +
    '.columns-table tr.columns-today-row td:first-child { font-weight: 700; }\n' +
    '.columns-table tfoot td { font-weight: 600; border-top: 1px solid var(--baseline); }\n';
  function ensureStyle() {
    if (!document.head || document.getElementById('columns-widget-style')) return;
    document.head.appendChild(el('style', { id: 'columns-widget-style', text: CSS }));
  }

  // ------------------------------------------------------------------ helpers
  function emptyMsg(body, msg) { body.appendChild(el('div', { class: 'empty', text: msg })); }
  function plural(n, word) { return U.fmtNum(n) + ' ' + word + (n === 1 ? '' : 's'); }
  function has(obj, k) { return Object.prototype.hasOwnProperty.call(obj, k); }

  function normAgg(a) {
    if (!a) return { fn: 'count' };
    if (typeof a === 'string') return { fn: a.toLowerCase() };
    var fn = a.fn ? String(a.fn).toLowerCase() : (a.field ? 'sum' : 'count');
    return { fn: fn, field: a.field };
  }

  function parseHeight(v, dflt) {
    var n = U.toNumber(v);
    if (n === null || !isFinite(n)) return dflt;
    return Math.max(140, Math.min(1000, Math.round(n)));
  }

  /* Compact amount for column caps: $1.2M, $35K, 2.4B, 1,500. Each unit rolls over to the next (never 1000K),
     and plain numbers get M and B too (the core compact number format stops at K). */
  function scaled(x) { return x >= 9.95 ? Math.round(x).toLocaleString('en-US') : x.toFixed(1).replace(/\.0$/, ''); }
  function compactNum(n, money) {
    var a = Math.abs(n), sign = n < 0 ? '-' : '', p = money ? '$' : '', s;
    if (a >= 999.5e6) s = scaled(a / 1e9) + 'B';
    else if (a >= 999.5e3) s = scaled(a / 1e6) + 'M';
    else if (a >= (money ? 1e3 : 1e4)) s = scaled(a / 1e3) + 'K';
    else if (money) s = (a > 0 && a < 1) ? a.toFixed(2) : String(Math.round(a));
    else s = a.toLocaleString('en-US', { maximumFractionDigits: a < 1 ? 2 : 1 });
    return sign + p + s;
  }
  function fmtVal(v, fmt, compact) {
    if (v === null || v === undefined || v === '' || isNaN(+v) || !isFinite(+v)) return '';
    if (compact) return compactNum(+v, fmt === 'money');
    return fmt === 'money' ? U.fmtMoney(v, false) : U.fmtNum(v, false);
  }
  /* Axis tick: the unit by the tick's own size, as many decimals as the value needs (2.5M, 1.25M, 0.5),
     so neighbor ticks never round to the same or a wrong label. */
  function fmtAxis(v, money) {
    var a = Math.abs(v), sign = v < 0 ? '-' : '', div = 1, unit = '';
    if (a >= 1e9) { div = 1e9; unit = 'B'; }
    else if (a >= 1e6) { div = 1e6; unit = 'M'; }
    else if (a >= 1e4 || (money && a >= 1e3)) { div = 1e3; unit = 'K'; }
    var x = a / div, d = 0;
    while (d < 3 && Math.abs(Math.round(x * Math.pow(10, d)) - x * Math.pow(10, d)) > 1e-6 * Math.pow(10, d)) d++;
    return sign + (money ? '$' : '') + x.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) + unit;
  }
  /* A field value as a series name: arrays joined, objects as JSON (never "[object Object]"). */
  function keyText(v) {
    if (Array.isArray(v)) return v.map(function (x) { return (x !== null && typeof x === 'object') ? JSON.stringify(x) : U.text(x); }).join(', ');
    if (v !== null && typeof v === 'object') { try { return JSON.stringify(v); } catch (e) { return String(v); } }
    return String(v);
  }
  /* The segments of one column worth drawing: each at least MIN_SEG_PX tall after the 2px gaps between them.
     Thinner ones are dropped (the tooltip and the table keep them); a column too short to split shows its
     largest series alone. */
  function keepSegments(segs, colPx) {
    var kept = segs.slice();
    while (kept.length) {
      var sum = 0, i, next = [];
      for (i = 0; i < kept.length; i++) sum += kept[i].p.v;
      var avail = colPx - SEG_GAP * (kept.length - 1);
      for (i = 0; i < kept.length; i++) if (avail > 0 && sum > 0 && avail * kept[i].p.v / sum >= MIN_SEG_PX) next.push(kept[i]);
      if (next.length === kept.length) return kept;
      kept = next;
    }
    var big = segs[0];
    segs.forEach(function (s) { if (s.p.v > big.p.v) big = s; });
    return [big];
  }

  /* A readable calendar date, or null. U.parseISO rolls impossible dates over (2026-13-45 would land in
     February 2027), so the month and day written in the text must match the date it produced. An array
     uses its first non-blank value; other objects are not dates. */
  function readDate(v) {
    if (Array.isArray(v)) {
      for (var i = 0; i < v.length; i++) if (!U.isBlank(v[i])) return readDate(v[i]);
      return null;
    }
    if (U.isBlank(v)) return null;
    if (v instanceof Date) return isNaN(v.getTime()) ? null : v;
    if (typeof v === 'object') return null;
    var d = U.parseISO(v);
    if (!d || isNaN(d.getTime())) return null;
    var s = String(v).trim(), mo = null, dy = null;
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
    if (m) { mo = +m[2]; dy = +m[3]; }
    else {
      m = /^(\d{1,2})\/(\d{1,2})\//.exec(s);
      if (m) { mo = +m[1]; dy = +m[2]; }
    }
    if (mo !== null && (d.getMonth() + 1 !== mo || d.getDate() !== dy)) return null;
    return d;
  }

  function fyStartMonth() {
    var sm = Math.floor(+((SAM.cfg() || {}).fiscal_year_start_month) || 7);
    return (sm >= 1 && sm <= 12) ? sm : 7;
  }

  /* The first bucket and how many: {startMi (year * 12 + month0), step (1 or 3 months), nb}. */
  function resolveRange(range, bucket) {
    if (typeof range === 'number') range = { months: range };
    range = (range && typeof range === 'object') ? range : {};
    var months = U.toNumber(range.months);
    if (months === null || !isFinite(months) || months < 1) months = DEFAULT_MONTHS;
    months = Math.min(120, Math.round(months));
    var today = U.todayDate();
    var from = U.isBlank(range.from) ? 'today' : String(range.from);
    var d;
    if (from === 'today') d = today;
    else if (from === 'fy_start') {
      var sm = fyStartMonth();
      var y = today.getFullYear();
      if (today.getMonth() + 1 < sm) y -= 1;
      d = new Date(y, sm - 1, 1);
    } else d = U.parseISO(from) || today;
    if (isNaN(d.getTime())) d = today;
    var mi = d.getFullYear() * 12 + d.getMonth();
    if (bucket === 'fy_quarter') {
      var fm = ((d.getMonth() - (fyStartMonth() - 1)) % 12 + 12) % 12;   // months into the fiscal year
      mi -= fm % 3;
      return { startMi: mi, step: 3, nb: Math.max(1, Math.ceil(months / 3)) };
    }
    return { startMi: mi, step: 1, nb: months };
  }

  /* 0 to a clean maximum in 2 to 5 ticks (steps of 1, 2, 2.5 or 5 times a power of ten). */
  function niceScale(max, integer) {
    if (!(max > 0)) return { max: 4, step: 1 };   // nothing drawn (only zero or negative parts): a plain 0 to 4 frame
    var raw = max / 4;
    var mag = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10));
    var norm = raw / mag;
    var step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10) * mag;
    if (integer) step = Math.max(1, Math.ceil(step));
    var top = Math.ceil(max / step - 1e-9) * step;
    if (!(top > 0)) top = step;
    return { max: top, step: step };
  }

  /* Name of the first URL param a where clause requires (op "param" or "in_param" with "optional": false)
     that is not set; null when every required param is present. */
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

  // ------------------------------------------------------------------ render
  function render(body, cfg, ctx) {
    cfg = cfg || {};
    ctx = ctx || {};
    ensureStyle();
    try {
      renderInner(body, cfg, ctx);
    } catch (e) {
      U.clear(body);
      emptyMsg(body, 'Could not draw these columns: ' + (e && e.message ? e.message : String(e)));
      if (window.console) console.error('columns widget', e);
    }
  }

  function renderInner(body, cfg, ctx) {
    if (!cfg.dataset) { emptyMsg(body, 'Set "dataset" and "date_field" in this widget\'s config.'); return; }
    if (!cfg.date_field) { emptyMsg(body, 'Set "date_field" (the date that places each record in a month or quarter) in this widget\'s config.'); return; }
    var agg = normAgg(cfg.aggregate);
    if (agg.fn !== 'count' && agg.fn !== 'sum') { emptyMsg(body, 'aggregate.fn must be "count" or "sum": stacked columns need amounts that add up.'); return; }
    if (agg.fn === 'sum' && !agg.field) { emptyMsg(body, 'aggregate.field is required when aggregate.fn is "sum".'); return; }
    if (missingRequiredParam(cfg.query, ctx.params)) { emptyMsg(body, noParamText(cfg)); return; }

    var records = SAM.query(cfg.dataset, cfg.query, ctx);
    records = Array.isArray(records) ? records.filter(function (r) { return !!r && typeof r === 'object'; }) : [];
    if (!records.length) { emptyMsg(body, cfg.empty_text || 'No records match.'); return; }

    var bucketMode = cfg.bucket === 'fy_quarter' ? 'fy_quarter' : 'month';
    var unitWord = bucketMode === 'month' ? 'month' : 'quarter';
    var rng = resolveRange(cfg.range, bucketMode);
    var includePast = cfg.include_past === true;
    var todayMarker = (cfg.today_marker === undefined || cfg.today_marker === null) ? bucketMode === 'month' : cfg.today_marker === true;
    var stacked = !U.isBlank(cfg.stack_by);
    var valFmt = (cfg.value_format === 'money' || cfg.value_format === 'number') ? cfg.value_format
      : ((agg.fn === 'sum' && SAM.isMoneyField(agg.field)) ? 'money' : 'number');
    var numCls = valFmt === 'money' ? 'money' : 'num';
    var showTotals = cfg.show_totals !== false;
    var height = parseHeight(cfg.height, DEFAULT_HEIGHT);
    var topPad = showTotals ? 18 : 8;
    var click = (cfg.click === undefined) ? 'records' : cfg.click;
    var clickable = !!click && click !== 'none';
    var today = U.todayDate();
    var todayMi = today.getFullYear() * 12 + today.getMonth();

    // ---- series: stack_order first, then a stable sort of every value in the widget's own query (view
    // filters never repaint a series), blank last; c1..c8 in that order, the rest fold into Other.
    function stackKey(r) {
      var v = U.getField(r, cfg.stack_by);
      if (U.isBlank(v)) return BLANK;
      return keyText(v);
    }
    var series = [], seriesByRaw = {}, otherSeries = null;
    if (stacked) {
      var scope = records;
      try { scope = SAM.query(cfg.dataset, cfg.query, ctx, { skipGlobalFilters: true, noLimit: true }) || records; } catch (e) { scope = records; }
      scope = scope.filter(function (r) { return !!r && typeof r === 'object'; });
      var seen = {}, keys = [];
      scope.concat(records).forEach(function (r) {
        var k = stackKey(r);
        if (!has(seen, 'k:' + k)) { seen['k:' + k] = 1; keys.push(k); }
      });
      var order = Array.isArray(cfg.stack_order) ? cfg.stack_order.map(function (x) { return U.text(x); }) : [];
      keys.sort(function (a, b) {
        var ia = order.indexOf(a), ib = order.indexOf(b);
        if (ia >= 0 || ib >= 0) { if (ia < 0) return 1; if (ib < 0) return -1; return ia - ib; }
        if (a === BLANK && b !== BLANK) return 1;
        if (b === BLANK && a !== BLANK) return -1;
        return U.cmpVals(a, b);
      });
      // "stack_colors" pins a series to a status (or c1..c8) class; pinned c-classes are skipped for the rest
      var pinned = (cfg.stack_colors && typeof cfg.stack_colors === 'object') ? cfg.stack_colors : {};
      var kept = keys.slice(0, MAX_SERIES), usedC = {}, slot = 0;
      kept.forEach(function (k) { var pc = pinned[k]; if (typeof pc === 'string' && /^c[1-8]$/.test(pc)) usedC[pc] = 1; });
      kept.forEach(function (k) {
        var pc = pinned[k], cls;
        if (typeof pc === 'string' && STACK_CLASS.test(pc)) cls = pc;
        else {
          do { slot++; } while (usedC['c' + slot]);
          cls = slot <= MAX_SERIES ? 'c' + slot : 'cother';
        }
        var s = { name: k, cls: cls };
        series.push(s);
        seriesByRaw['k:' + k] = s;
      });
      if (keys.length > kept.length) {
        otherSeries = { name: 'Other (' + (keys.length - kept.length) + ')', cls: 'cother', isOther: true };
        series.push(otherSeries);
      }
    } else {
      var oneCls = (typeof cfg.color === 'string' && STACK_CLASS.test(cfg.color)) ? cfg.color : 'c1';
      series.push({ name: cfg.series_label || 'Total', cls: oneCls });
    }
    function seriesOf(r) {
      if (!stacked) return series[0];
      var s = seriesByRaw['k:' + stackKey(r)];
      if (s) return s;
      if (!otherSeries) { otherSeries = { name: 'Other', cls: 'cother', isOther: true }; series.push(otherSeries); }
      return otherSeries;
    }

    // ---- buckets
    var buckets = [];
    if (includePast) buckets.push({ key: 'Earlier', label: 'Earlier', top: 'Earlier', year: '', isEarlier: true });
    for (var bi = 0; bi < rng.nb; bi++) {
      var mi = rng.startMi + bi * rng.step;
      var y = Math.floor(mi / 12), m = mi - y * 12;
      var first = new Date(y, m, 1);
      var bk = { mi: mi, isToday: todayMarker && todayMi >= mi && todayMi < mi + rng.step };
      if (bucketMode === 'month') {
        bk.key = U.monthKey(first);
        bk.label = U.monthLabel(bk.key);
        bk.top = MON[m];
        bk.year = String(y);
      } else {
        bk.key = U.fiscalQuarter(first) || (y + '-' + (m + 1));
        bk.label = bk.key;
        var qm = /^(FY\d+)\s+(Q\d)$/.exec(bk.key);
        bk.top = qm ? qm[2] : bk.key;
        bk.year = qm ? qm[1] : '';
      }
      buckets.push(bk);
    }
    buckets.forEach(function (b) { b.total = 0; b.nv = 0; b.records = []; b.parts = {}; });
    var offset = includePast ? 1 : 0;
    var stats = { earlier: 0, later: 0, noDate: 0, placed: 0, negative: false };
    records.forEach(function (r) {
      if (!r || typeof r !== 'object') return;
      var d = readDate(U.getField(r, cfg.date_field));
      if (!d) { stats.noDate++; return; }
      var rmi = d.getFullYear() * 12 + d.getMonth();
      var b;
      if (rmi < rng.startMi) {
        if (!includePast) { stats.earlier++; return; }
        b = buckets[0];
      } else {
        var idx = Math.floor((rmi - rng.startMi) / rng.step);
        if (idx >= rng.nb) { stats.later++; return; }
        b = buckets[idx + offset];
      }
      stats.placed++;
      var se = seriesOf(r);
      var pk = 'k:' + se.name;
      var part = b.parts[pk] || (b.parts[pk] = { v: 0, n: 0, records: [] });
      b.records.push(r);
      part.records.push(r);
      var val = agg.fn === 'count' ? 1 : U.toNumber(U.getField(r, agg.field));
      if (val !== null && isFinite(val)) { b.total += val; b.nv++; part.v += val; part.n++; }
    });

    var firstReal = buckets[offset], lastReal = buckets[buckets.length - 1];
    var rangeText = firstReal.label + (rng.nb > 1 ? ' to ' + lastReal.label : '');
    function notShown() {
      var parts = [];
      if (stats.earlier) parts.push(plural(stats.earlier, 'record') + ' dated before ' + firstReal.label);
      if (stats.later) parts.push((parts.length ? U.fmtNum(stats.later) : plural(stats.later, 'record')) + ' dated after ' + lastReal.label);
      if (stats.noDate) parts.push((parts.length ? U.fmtNum(stats.noDate) : plural(stats.noDate, 'record')) + ' with no readable ' + cfg.date_field);
      return parts.length ? 'Not shown: ' + parts.join(', ') + '.' : '';
    }
    if (!stats.placed) {
      emptyMsg(body, 'Nothing dated ' + rangeText + ' in ' + cfg.date_field + '. ' + notShown());
      return;
    }

    // ---- drawn segments and the scale (negative parts are not drawn; totals and the table stay net)
    var maxDrawn = 0;
    var seriesTotals = {}, seriesValued = {};
    buckets.forEach(function (b) {
      b.segs = [];
      b.drawn = 0;
      series.forEach(function (se) {
        var p = b.parts['k:' + se.name];
        if (!p) return;
        seriesTotals['k:' + se.name] = (seriesTotals['k:' + se.name] || 0) + p.v;
        // a series whose records carry no value for the sum (blank amounts) adds nothing: kept out of legend and table
        if (p.n > 0) seriesValued['k:' + se.name] = 1;
        if (p.v < 0) stats.negative = true;
        if (p.v > 0) { b.segs.push({ se: se, p: p }); b.drawn += p.v; }
      });
      if (b.drawn > maxDrawn) maxDrawn = b.drawn;
    });
    var scale = niceScale(maxDrawn, agg.fn === 'count');
    var nTicks = Math.max(1, Math.round(scale.max / scale.step));
    var tickVals = [];
    // nothing above zero to draw (every part zero or negative): only the baseline, no invented 1 to 4 scale
    if (maxDrawn > 0) for (var ti = 0; ti <= nTicks; ti++) tickVals.push(ti * scale.step);
    else tickVals.push(0);
    function fmtTick(v) { return fmtAxis(v, valFmt === 'money'); }
    var areaPxEst = Math.max(20, height - X_BAND - topPad);

    // ---- text
    function full(v) {
      if (agg.fn === 'count' && valFmt !== 'money') return plural(v, 'record');
      return fmtVal(v, valFmt, false);
    }
    function countText(n, withVal) {
      var s = plural(n, 'record');
      if (agg.fn === 'sum' && withVal !== n) s += ', ' + U.fmtNum(withVal) + ' with a value';
      return s;
    }
    function bucketTitle(b) {
      return b.label + (b.isToday ? (bucketMode === 'month' ? ' (this month)' : ' (this quarter)') : '') +
        (b.isEarlier ? ' (before ' + firstReal.label + ')' : '');
    }
    function keyLine(se, txt) {
      return el('div', {}, [el('span', { class: 'columns-tk ' + se.cls, 'aria-hidden': 'true' }), txt]);
    }
    function colLines(b, asNodes) {
      if (!b.records.length) return ['No records'];
      var lines = [];
      if (stacked) {
        lines.push('Total: ' + full(b.total));
        series.forEach(function (se) {
          var p = b.parts['k:' + se.name];
          if (!p || !p.n) return;
          var t = se.name + ': ' + full(p.v);
          lines.push(asNodes ? keyLine(se, t) : t);
        });
      } else lines.push(full(b.total));
      if (agg.fn === 'sum') lines.push(countText(b.records.length, b.nv));
      return lines;
    }
    function colTip(b) { return { title: bucketTitle(b), lines: colLines(b, true) }; }
    function segTip(b, s) {
      var lines = [full(s.p.v)];
      if (agg.fn === 'sum') lines.push(countText(s.p.records.length, s.p.n));
      lines.push('Column total: ' + full(b.total));
      return { title: bucketTitle(b) + ', ' + s.se.name, lines: lines };
    }

    // ---- click
    function act(b, s) {
      if (!clickable) return;
      var recs = s ? s.p.records : b.records;
      if (!recs.length) return;
      U.hideTip();
      SAM.chartClick(click, b.key, recs, ctx, {
        title: (cfg.title ? cfg.title + ': ' : '') + b.label + (s ? ', ' + s.se.name : ''),
        dataset: cfg.dataset, columns: cfg.columns,
        isOther: !!b.isEarlier || !!(s && s.se.isOther), isBlank: false
      });
    }

    // ---- legend (whenever stacked): series with records in the range, in stack order (bottom first)
    var legend = null;
    if (stacked) {
      var shown = series.filter(function (se) { return has(seriesValued, 'k:' + se.name); });
      if (shown.length) {
        legend = el('div', { class: 'legend columns-legend', role: 'list', 'aria-label': 'Series: ' + cfg.stack_by });
        shown.forEach(function (se) {
          var glyph = has(STATUS_GLYPH, se.cls) ? STATUS_GLYPH[se.cls] : '';
          legend.appendChild(el('span', { class: 'key', role: 'listitem', title: full(seriesTotals['k:' + se.name]) }, [
            el('span', { class: 'sw ' + se.cls, 'aria-hidden': 'true' }),
            glyph ? el('span', { class: 'columns-glyph', 'aria-hidden': 'true', text: glyph }) : null,
            se.name
          ]));
        });
      }
    }

    // ---- chart (the fixed height includes the x-axis band, so the card never scrolls inside)
    var root = el('div', { class: 'columns-root' + (clickable ? ' columns-click' : '') });
    var chart = el('div', { class: 'columns-chart' });
    chart.style.height = height + 'px';

    var tickText = tickVals.map(fmtTick);
    var yAxis = el('div', { class: 'columns-y', 'aria-hidden': 'true' }, [
      el('div', { class: 'columns-ysz' }, tickText.map(function (t) { return el('div', { text: t }); }))
    ]);
    var yIn = el('div', { class: 'columns-yin' });
    yIn.style.top = topPad + 'px';
    tickVals.forEach(function (v, i) {
      var tk = el('div', { class: 'columns-yt', text: tickText[i] });
      tk.style.bottom = (v / scale.max * 100) + '%';
      yIn.appendChild(tk);
    });
    yAxis.appendChild(yIn);

    var plot = el('div', { class: 'columns-plot' });
    var area = el('div', { class: 'columns-area' });
    area.style.top = topPad + 'px';
    tickVals.forEach(function (v) {
      var gl = el('div', { class: 'columns-gl' + (v === 0 ? ' columns-base' : ''), 'aria-hidden': 'true' });
      gl.style.bottom = (v / scale.max * 100) + '%';
      area.appendChild(gl);
    });
    var colsEl = el('div', {
      class: 'columns-cols', role: 'group',
      'aria-label': (cfg.title || 'Columns') + ': ' + plural(buckets.length, 'column') + ', ' + rangeText
    });
    var totNodes = [];
    buckets.forEach(function (b, i) {
      var frac = scale.max > 0 ? b.drawn / scale.max : 0;
      var aria = bucketTitle(b) + ': ' + colLines(b, false).join(', ');
      var slotEl = el('div', {
        class: 'columns-slot',
        tabindex: 0,
        role: (clickable && b.records.length) ? 'button' : 'img',
        'aria-label': aria
      });
      if (b.drawn > 0) {
        var col = el('div', { class: 'columns-col' });
        col.style.height = (frac * 100) + '%';
        // segments thinner than MIN_SEG_PX after the gaps are not drawn (the tooltip and the table keep them)
        var kept = keepSegments(b.segs, frac * areaPxEst);
        var keptSum = 0;
        kept.forEach(function (s) { keptSum += s.p.v; });
        kept.forEach(function (s, j) {
          var seg = el('div', { class: 'columns-seg ' + s.se.cls + (j === kept.length - 1 ? ' columns-top' : '') });
          seg.style.flexGrow = String(keptSum > 0 ? s.p.v / keptSum : 1);
          U.bindTip(seg, function () { return segTip(b, s); });
          // the segment's own tooltip wins over the column's
          seg.addEventListener('pointermove', function (e) { e.stopPropagation(); });
          if (clickable) seg.addEventListener('click', function (e) { e.stopPropagation(); act(b, s); });
          col.appendChild(seg);
        });
        slotEl.appendChild(col);
      }
      if (showTotals && b.records.length && b.total !== 0) {
        var tot = el('div', { class: 'columns-tot', text: fmtVal(b.total, valFmt, true), 'aria-hidden': 'true' });
        tot.style.bottom = 'calc(' + (frac * 100) + '% + 4px)';
        slotEl.appendChild(tot);
        totNodes.push({ node: tot, v: b.drawn });
      }
      U.bindTip(slotEl, function () { return colTip(b); });
      if (clickable) {
        slotEl.addEventListener('click', function () { act(b, null); });
        slotEl.addEventListener('keydown', function (e) {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); act(b, null); }
        });
      }
      colsEl.appendChild(slotEl);
    });
    area.appendChild(colsEl);
    plot.appendChild(area);

    var xAxis = el('div', { class: 'columns-x', 'aria-hidden': 'true' });
    var xls = buckets.map(function (b) {
      var yr = el('span', { class: 'columns-xy', text: b.year });
      var inner = el('span', { class: 'columns-xi' }, [el('span', { class: 'columns-xm', text: b.top }), yr]);
      var xl = el('div', { class: 'columns-xl' + (b.isToday ? ' columns-today' : '') }, [inner]);
      xAxis.appendChild(xl);
      return { node: xl, inner: inner, yr: yr, b: b };
    });

    chart.appendChild(yAxis);
    chart.appendChild(plot);
    chart.appendChild(xAxis);
    if (legend) root.appendChild(legend);
    root.appendChild(chart);
    var noteText = [notShown(), stats.negative ? 'Negative amounts are not drawn; totals and the table are net.' : '']
      .filter(Boolean).join(' ');
    if (noteText) root.appendChild(el('div', { class: 'columns-note', text: noteText }));

    // ---- x labels and totals once the real width is known: keep the current month and Earlier, thin the
    // rest to a stride that never overlaps, show the year under the first label of each year, and pull
    // labels that would cross the right edge back inside.
    function layout() {
      var W = colsEl.clientWidth;
      if (!W) return;
      var n = buckets.length, slotW = W / n;
      xls.forEach(function (x) {
        x.node.classList.remove('columns-off');
        x.inner.style.transform = '';
        x.yr.textContent = x.b.year;
      });
      totNodes.forEach(function (t) { t.node.classList.remove('columns-off'); t.node.style.transform = ''; });
      var widths = xls.map(function (x) { return x.inner.offsetWidth; });
      var totW = 0;
      totNodes.forEach(function (t) { var w = t.node.offsetWidth; if (w > totW) totW = w; });

      var regMax = 0;
      xls.forEach(function (x, i) { if (!x.b.isEarlier && widths[i] > regMax) regMax = widths[i]; });
      var k = Math.max(1, Math.ceil((regMax + 8) / slotW));
      var todayIdx = -1;
      xls.forEach(function (x, i) { if (x.b.isToday) todayIdx = i; });
      var anchor = todayIdx >= 0 ? todayIdx : offset;
      var order = [];
      if (todayIdx >= 0) order.push(todayIdx);
      if (includePast) order.push(0);
      for (var i = offset; i < n; i++) if (i !== todayIdx && (((i - anchor) % k) + k) % k === 0) order.push(i);
      var taken = [], show = {};
      order.forEach(function (i) {
        var c = (i + 0.5) * slotW, half = widths[i] / 2 + 4;
        var lo = c - half, hi = c + half;
        for (var t = 0; t < taken.length; t++) if (lo < taken[t][1] && hi > taken[t][0]) return;
        taken.push([lo, hi]);
        show[i] = 1;
      });
      var prevYear = null;
      xls.forEach(function (x, i) {
        if (!show[i]) { x.node.classList.add('columns-off'); return; }
        if (x.b.isEarlier) return;
        x.yr.textContent = (x.b.year !== prevYear) ? x.b.year : '';
        prevYear = x.b.year;
      });
      // totals ride the caps only when every one fits its slot; otherwise just the tallest column keeps it
      if (totNodes.length && totW > slotW - 4) {
        var best = totNodes[0];
        totNodes.forEach(function (t) { if (t.v > best.v) best = t; });
        totNodes.forEach(function (t) { if (t !== best) t.node.classList.add('columns-off'); });
      }
      var right = chart.getBoundingClientRect().right;
      var shifts = [];
      xls.forEach(function (x) {
        if (x.node.classList.contains('columns-off')) return;
        var r = x.inner.getBoundingClientRect();
        if (r.right > right) shifts.push([x.inner, 'translateX(' + Math.floor(right - r.right) + 'px)']);
      });
      totNodes.forEach(function (t) {
        if (t.node.classList.contains('columns-off')) return;
        var r = t.node.getBoundingClientRect();
        if (r.right > right) shifts.push([t.node, 'translateX(calc(-50% - ' + Math.ceil(r.right - right) + 'px))']);
      });
      shifts.forEach(function (s) { s[0].style.transform = s[1]; });
    }

    // ---- table view: one row per bucket, one column per series, total, records
    function buildTable() {
      var t = el('table', { class: 'data columns-table' });
      var hr = el('tr', {}, [el('th', { text: bucketMode === 'month' ? 'Month' : 'Fiscal quarter' })]);
      var tableSeries = stacked ? series.filter(function (se) { return has(seriesValued, 'k:' + se.name); }) : [];
      tableSeries.forEach(function (se) { hr.appendChild(el('th', { class: 'right', text: se.name })); });
      var valueHead = cfg.value_label || (agg.fn === 'count' ? 'Records' : String(agg.field));
      hr.appendChild(el('th', { class: 'right', text: stacked ? 'Total' : valueHead }));
      var showRecs = agg.fn !== 'count';
      if (showRecs) hr.appendChild(el('th', { class: 'right', text: 'Records' }));
      t.appendChild(el('thead', {}, [hr]));
      var tb = el('tbody');
      var grand = 0, grandN = 0, grandS = {};
      buckets.forEach(function (b) {
        var attrs = { class: b.isToday ? 'columns-today-row' : null, tabindex: (clickable && b.records.length) ? 0 : null };
        if (clickable && b.records.length) {
          attrs.onclick = function () { act(b, null); };
          attrs.onkeydown = function (e) { if (e.key === 'Enter') { e.preventDefault(); act(b, null); } };
        }
        var tr = el('tr', attrs);
        tr.appendChild(el('td', { text: bucketTitle(b) }));
        tableSeries.forEach(function (se) {
          var p = b.parts['k:' + se.name];
          var v = p ? p.v : 0;
          grandS['k:' + se.name] = (grandS['k:' + se.name] || 0) + v;
          tr.appendChild(el('td', { class: numCls, text: p ? fmtVal(v, valFmt, false) : '' }));
        });
        tr.appendChild(el('td', { class: numCls, text: b.records.length ? fmtVal(b.total, valFmt, false) : '' }));
        if (showRecs) tr.appendChild(el('td', { class: 'num', text: b.records.length ? U.fmtNum(b.records.length) : '' }));
        grand += b.total;
        grandN += b.records.length;
        tb.appendChild(tr);
      });
      t.appendChild(tb);
      var fr = el('tr', {}, [el('td', { text: 'Total' })]);
      tableSeries.forEach(function (se) { fr.appendChild(el('td', { class: numCls, text: fmtVal(grandS['k:' + se.name] || 0, valFmt, false) })); });
      fr.appendChild(el('td', { class: numCls, text: fmtVal(grand, valFmt, false) }));
      if (showRecs) fr.appendChild(el('td', { class: 'num', text: U.fmtNum(grandN) }));
      t.appendChild(el('tfoot', {}, [fr]));
      return t;
    }

    var tableBox = el('div', { class: 'tablewrap hidden' }, [buildTable()]);
    var frame = body.parentNode;
    var asTable = !!(frame && frame.classList && frame.classList.contains('as-table'));
    function applyMode() {
      if (asTable) { root.classList.add('hidden'); tableBox.classList.remove('hidden'); }
      else { root.classList.remove('hidden'); tableBox.classList.add('hidden'); }
    }
    applyMode();
    body.addEventListener('sam:toggle-table', function () {
      if (frame && frame.classList) asTable = frame.classList.contains('as-table');
      else asTable = !asTable;
      applyMode();
    });

    body.appendChild(root);
    body.appendChild(tableBox);

    // geometry is CSS (percentages); only the label thinning needs the real width, once attached and on resize
    var lastW = -1, seenOnce = false;
    function relayout(force) {
      var W = colsEl.clientWidth;
      if (!W || (W === lastW && !force)) return;
      lastW = W;
      layout();
    }
    if (typeof ResizeObserver === 'function') {
      var ro = new ResizeObserver(function () {
        if (!root.isConnected) { if (seenOnce) ro.disconnect(); return; }
        seenOnce = true;
        relayout(false);
      });
      ro.observe(colsEl);
    } else {
      // no ResizeObserver: a window listener that removes itself once this chart has left the page
      var born = Date.now();
      var onResize = function () {
        if (!root.isConnected) {
          if (seenOnce || Date.now() - born > 10000) window.removeEventListener('resize', onResize);
          return;
        }
        seenOnce = true;
        relayout(false);
      };
      setTimeout(function () { if (root.isConnected) { seenOnce = true; relayout(false); } }, 0);
      window.addEventListener('resize', onResize);
    }
    if (document.fonts && document.fonts.ready && typeof document.fonts.ready.then === 'function') {
      document.fonts.ready.then(function () { if (root.isConnected && lastW > 0) relayout(true); });
    }
  }

  // ------------------------------------------------------------------ register
  var IMPL = {
    label: 'Columns over time',
    description: 'A wave over time: amounts or counts per month or fiscal quarter, optionally stacked by a field.',
    help:
      'columns fields:\n' +
      '"dataset": dataset name (required). "query": the standard query (derive, where, any, sort, limit).\n' +
      '"date_field": the date that places each record in a column, ISO or m/d/yyyy (required). Records with no readable date are counted in the note under the chart.\n' +
      '"bucket": "month" (default, labels Oct over 2026) | "fy_quarter" (labels Q2 over FY27, using fiscal_year_start_month).\n' +
      '"range": {"from": "today" | "fy_start" | "2026-07-01", "months": 12} (default from today, 12 months; fy_quarter shows months / 3 quarters, starting with the quarter that holds "from"). Empty months stay as empty slots. A plain number is read as months.\n' +
      '"include_past": true adds one "Earlier" column first for dates before the range (default false). Dates after the range, and before it without include_past, are counted in the note.\n' +
      '"aggregate": {"fn": "count" | "sum", "field": "..."} (default count; field required for sum). Negative parts are not drawn; totals and the table stay net.\n' +
      '"stack_by": field that splits each column into series, stacked bottom up with a legend. Colors c1..c8 go to stack_order first, then a stable sort of every value in the widget\'s query (view filters never repaint a series), blank last; values past the eighth fold into "Other".\n' +
      '"stack_order": ["{FY} $", "Previous $ (estimate)"] puts those series first, in that order. "stack_colors": {"Overdue": "s-critical", "Soon": "s-warning"} pins series to status classes (s-good, s-warning, s-serious, s-critical, s-neutral) when the series means good or bad (the legend then adds a status glyph beside the word), or to c1..c8 or cother.\n' +
      '"color": class for unstacked columns (default "c1"; c1..c8, cother or a status class). "series_label": the series name for unstacked columns.\n' +
      '"value_format": "money" | "number" (default money when the aggregate field looks like money). "value_label": the value column heading in the table of unstacked columns (stacked tables show one column per series and a Total).\n' +
      '"show_totals": true|false (default true) prints each column total, compact, on its cap; when they would collide only the tallest column keeps its total. Tooltips and the table always show full values.\n' +
      '"today_marker": true|false (default true for months, false for quarters) marks the current month or quarter label in bold with a tick bar above it, and "(this month)" in its tooltip and table row.\n' +
      '"click": "records" (default: modal listing the column, or the hovered segment\'s records, each row opens the record drawer) | {"entity": true} (opens the title when the column or segment holds one entity, else the records modal) | {"filter": "filterId"} | {"param": "name"} | {"view": "viewId", "param": "name"} (all receive the bucket key, 2027-06 for a month or FY27 Q2 for a quarter) | "none". The Earlier column always opens the records modal.\n' +
      '"columns": [{"field", "label", "format": "date|money|number|text"}] for the records modal and its CSV (default: the first six fields of the record).\n' +
      '"height": chart height in pixels including the x axis (default 260, range 140 to 1000). "empty_text": shown when no records match.\n' +
      '"no_param_text": shown instead of the chart when a where clause with op "param" or "in_param" and "optional": false names a URL param that is not set.\n' +
      'Hover a segment for its series, value, records and the column total; hover or focus a column (Tab, then Enter to click) for every series in it. The Table button swaps the chart for one row per month or quarter with a column per series, the total and the record count.',
    defaults: {
      title: 'Renewal wave',
      width: 6,
      dataset: 'renewals',
      query: {},
      date_field: 'end_date',
      bucket: 'month',
      range: { from: 'today', months: 12 },
      aggregate: { fn: 'count' },
      show_totals: true,
      click: 'records'
    },
    tableView: true,
    render: render
  };

  function register() {
    if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('columns', IMPL);
  }
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
