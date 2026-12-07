/* SAM Runway widget: treemap.
   Where the money is: one cell per group (vendor, title, owner), its area the group's sum or count, laid out
   with the squarified algorithm (Bruls, Huizing and van Wijk). Categorical and single-color cells are light
   tints with a 4px band of the full color along the top, so large areas never become saturated blocks.
   Ordinal cells (ordered keys such as fiscal quarters) take the sequential ramp steps directly, with the ink
   picked per cell for 4.5:1 contrast from the resolved colors of the active style and theme.
   Labels sit inside a cell only when they fit; the tooltip and the table view carry everything else.
   Plain browser JavaScript (ES2015 level), no build step. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  var DEFAULT_TOP = 24;
  var DEFAULT_HEIGHT = 340;
  var MAX_SERIES = 8;
  var MAX_RAMP_KEYS = 8;             // longer ordinal orders get a compact ramp strip in the legend
  var MAX_STRIP = 24;                // steps drawn in that strip
  var GAP = 2;                      // surface gap between neighboring cells
  var PAD_X = 8;                     // label padding, left and right
  var PAD_TOP = 9;                   // top padding clears the 4px color band
  var PAD_BOTTOM = 6;
  var MIN_LABEL_W = 40, MIN_LABEL_H = 26;   // smaller cells never get a label
  var NO_PARAM_TEXT = 'No title selected. Pick one in the box above.';

  /* Ordinal ramp, light to dark. Dark themes flip the --seq tokens, so a later step always means more
     contrast against the surface. The fifth step is --seq-700 when a style defines it, else --seq-600
     pushed toward the text ink (darker in light mode, lighter in dark mode). */
  var RAMP = ['var(--seq-100)', 'var(--seq-250)', 'var(--seq-450)', 'var(--seq-600)',
    'var(--seq-700, color-mix(in srgb, var(--seq-600) 72%, var(--text-primary)))'];
  // Which ramp steps N ordered keys use: the documented steps directly up to five keys, evenly spread past that.
  var RAMP_PICK = { 1: [2], 2: [1, 3], 3: [1, 2, 3], 4: [1, 2, 3, 4], 5: [0, 1, 2, 3, 4] };

  var SINGLE = { color: 'var(--series-1)', cls: 'c1' };
  var OTHER = { color: 'var(--series-other)', cls: 'cother', other: true };

  // Styles only this widget needs. The tint strength is a custom property so dark themes can raise it.
  var CSS =
    '.treemap-root { --treemap-tint: 34%; position: relative; }\n' +
    ':root[data-theme="dark"] .treemap-root { --treemap-tint: 45%; }\n' +
    '@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) .treemap-root { --treemap-tint: 45%; } }\n' +
    '.treemap-plot { position: relative; width: 100%; }\n' +
    '.treemap-cell { position: absolute; box-sizing: border-box; border-radius: 6px; color: var(--text-primary);' +
    ' background: color-mix(in srgb, var(--treemap-c, var(--series-1)) var(--treemap-tint), var(--surface-1));' +
    ' box-shadow: inset 0 4px 0 0 var(--treemap-c, var(--series-1)); }\n' +
    '.treemap-cell.treemap-ord { background: var(--treemap-c, var(--seq-450)); box-shadow: none; }\n' +
    '.treemap-root.treemap-click .treemap-cell { cursor: pointer; }\n' +
    '.treemap-cell:hover, .treemap-cell:focus-visible { outline: 2px solid var(--text-primary); outline-offset: -2px; z-index: 1;' +
    ' box-shadow: inset 0 4px 0 0 var(--treemap-c, var(--series-1)), inset 0 0 0 4px var(--surface-1); }\n' +
    '.treemap-cell.treemap-ord:hover, .treemap-cell.treemap-ord:focus-visible { box-shadow: inset 0 0 0 4px var(--surface-1); }\n' +
    '.treemap-label { position: absolute; left: ' + PAD_X + 'px; top: ' + PAD_TOP + 'px; pointer-events: none;' +
    ' font-size: 12px; line-height: 1.25; overflow-wrap: normal; word-break: normal; }\n' +
    '.treemap-label .treemap-k { font-weight: 600; }\n' +
    '.treemap-label .treemap-v { font-size: 11.5px; }\n' +
    '.treemap-probe { position: absolute; left: 0; top: 0; width: 0; height: 0; overflow: hidden; visibility: hidden; pointer-events: none; }\n' +
    '.treemap-legend .treemap-lead { color: var(--text-muted); }\n' +
    '.treemap-ramp { display: inline-flex; gap: 1px; margin: 0 2px; box-shadow: 0 0 0 1px var(--ring-strong); }\n' +
    // ramp swatches get a hairline ring: the lightest step sits close to the surface in both themes and would vanish
    '.treemap-legend .sw.treemap-osw, .treemap-sw.treemap-osw { box-shadow: inset 0 0 0 1px var(--ring-strong); }\n' +
    '.treemap-ramp i { display: block; width: 5px; height: 10px; background: var(--seq-450); }\n' +
    '.treemap-sw { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: -1px; background: var(--series-1); }\n' +
    '.treemap-note { margin-top: 6px; font-size: 11.5px; color: var(--text-muted); }\n' +
    '.treemap-table th.right { text-align: right; }\n' +
    '.treemap-table td.treemap-off { color: var(--text-muted); }\n' +
    '.treemap-table tfoot td { font-weight: 600; border-top: 1px solid var(--baseline); }\n';
  function ensureStyle() {
    if (!document.head || document.getElementById('treemap-widget-style')) return;
    document.head.appendChild(el('style', { id: 'treemap-widget-style', text: CSS }));
  }

  // ------------------------------------------------------------------ helpers
  function emptyMsg(body, msg) { body.appendChild(el('div', { class: 'empty', text: msg })); }
  function plural(n, word) { return U.fmtNum(n) + ' ' + word + (n === 1 ? '' : 's'); }
  function has(obj, k) { return Object.prototype.hasOwnProperty.call(obj, k); }

  function normSize(s) {
    if (!s) return { fn: 'count' };
    if (typeof s === 'string') return { fn: s.toLowerCase() };
    var fn = s.fn ? String(s.fn).toLowerCase() : (s.field ? 'sum' : 'count');
    return { fn: fn, field: s.field };
  }

  function parseHeight(v, dflt) {
    var n = U.toNumber(v);
    if (n === null || !isFinite(n)) return dflt;
    return Math.max(120, Math.min(1200, Math.round(n)));
  }

  /* Compact amount for cell labels: $1.2M, $35K, 2.4B, 1,500. Each unit rolls over to the next (never 1000K),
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
  /* A field value as a key: arrays joined, objects as JSON (never "[object Object]"). */
  function keyText(v) {
    if (Array.isArray(v)) return v.map(function (x) { return (x !== null && typeof x === 'object') ? JSON.stringify(x) : U.text(x); }).join(', ');
    if (v !== null && typeof v === 'object') { try { return JSON.stringify(v); } catch (e) { return String(v); } }
    return String(v);
  }

  function fmtShare(f) {
    if (!isFinite(f)) return '';
    var p = f * 100;
    if (p > 0 && p < 0.1) return 'under 0.1%';
    return p.toFixed(1) + '%';
  }

  /* One value of an arbitrary field, formatted for a cell label or table: money compact, dates short. */
  function fmtField(v, field) {
    if (U.isBlank(v)) return '';
    if (Array.isArray(v)) return v.map(function (x) { return U.text(x); }).join(', ');
    if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}/.test(v) && U.parseISO(v)) return U.fmtDate(v, true);
    var n = (typeof v === 'number') ? v : null;
    if (SAM.isMoneyField(field)) {
      var m = U.toNumber(v);
      if (m !== null && (typeof v === 'number' || /^\s*[-$]?[\d,]+(\.\d+)?\s*$/.test(String(v)))) return U.fmtMoney(m, true);
    }
    if (n !== null) return U.fmtNum(n);
    if (v !== null && typeof v === 'object') return '';
    return String(v);
  }

  /* Distinct values of a field across a group's records: one value, or the first one and "+n". */
  function fieldSummary(records, field) {
    var seen = {}, vals = [];
    records.forEach(function (r) {
      var v = U.getField(r, field);
      if (U.isBlank(v)) return;
      var k = 'k:' + (Array.isArray(v) ? v.join('|') : String(v));
      if (!has(seen, k)) { seen[k] = 1; vals.push(v); }
    });
    if (!vals.length) return '';
    var first = fmtField(vals[0], field);
    return vals.length > 1 ? first + ', +' + (vals.length - 1) : first;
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

  /* Color of the ordinal step i of n (0-based): a ramp token, or a mix of two neighboring tokens past five keys. */
  function rampColor(n, i) {
    var pick = RAMP_PICK[n];
    if (pick) return RAMP[pick[i]];
    var p = n <= 1 ? 2 : 4 * i / (n - 1);
    var lo = Math.floor(p + 1e-9), f = p - lo;
    if (lo >= 4 || f < 0.01) return RAMP[Math.min(4, lo)];
    if (f > 0.99) return RAMP[lo + 1];
    return 'color-mix(in srgb, ' + RAMP[lo + 1] + ' ' + Math.round(f * 100) + '%, ' + RAMP[lo] + ')';
  }

  // ------------------------------------------------------------------ squarified layout
  /* Worst aspect ratio of a row of areas laid along a side of the given length. */
  function worst(sum, minV, maxV, side) {
    var s2 = side * side, sum2 = sum * sum;
    return Math.max(s2 * maxV / sum2, sum2 / (s2 * minV));
  }
  /* items: [{v}] areas that add up to w * h, largest first. Returns one rect {x, y, w, h} per item, in order.
     Each row is laid along the shorter side of the space left and kept while it improves the worst ratio. */
  function squarify(items, x, y, w, h) {
    var out = [], n = items.length, i = 0, k, off;
    while (i < n) {
      var side = Math.min(w, h);
      if (!(side > 0)) { for (; i < n; i++) out.push({ x: x, y: y, w: 0, h: 0 }); break; }
      var sum = items[i].v, minV = sum, maxV = sum;
      var best = worst(sum, minV, maxV, side);
      var j = i + 1;
      while (j < n) {
        var v = items[j].v;
        var s2 = sum + v, mn = Math.min(minV, v), mx = Math.max(maxV, v);
        var wr = worst(s2, mn, mx, side);
        if (wr > best) break;
        sum = s2; minV = mn; maxV = mx; best = wr; j++;
      }
      if (w >= h) {
        // a column at the left edge of the space left
        var cw = sum / h;
        off = y;
        for (k = i; k < j; k++) { var ch = items[k].v / cw; out.push({ x: x, y: off, w: cw, h: ch }); off += ch; }
        x += cw; w -= cw;
      } else {
        // a row along the top edge of the space left
        var rh = sum / w;
        off = x;
        for (k = i; k < j; k++) { var rw = items[k].v / rh; out.push({ x: off, y: y, w: rw, h: rh }); off += rw; }
        y += rh; h -= rh;
      }
      i = j;
    }
    return out;
  }

  /* Worst aspect ratio of a set of rects as drawn (after the gap), the score a layout is judged by. */
  function worstAspect(rects) {
    var w = 1;
    rects.forEach(function (r) {
      var a = Math.max(0.5, r.w - GAP), b = Math.max(0.5, r.h - GAP);
      w = Math.max(w, a / b, b / a);
    });
    return w;
  }
  /* Layout for cells sorted largest first, with an optional folded Other cell at the end. Squarify alone
     squeezes the cell before a large last item into a sliver, so with an Other cell this tries four
     placements (last in order, a strip at the right edge, a strip along the bottom, its own size rank)
     and keeps the one whose thinnest cell is least thin. The size-rank placement, which can put the gray
     Other cell top left, has to be clearly better to win. Returns one rect per cell, in cell order. */
  function bestLayout(cells, total, W, H) {
    var area = W * H;
    function items(list) { return list.map(function (c) { return { v: c.total / total * area }; }); }
    var n = cells.length;
    var hasOther = n > 1 && cells[n - 1].isOther;
    if (!hasOther) return squarify(items(cells), 0, 0, W, H);
    var named = cells.slice(0, n - 1), other = cells[n - 1], share = other.total / total;
    var cands = [];
    cands.push({ rects: squarify(items(cells), 0, 0, W, H), bias: 1 });
    var ow = share * W;
    if (ow > 0 && ow < W) cands.push({ rects: squarify(items(named), 0, 0, W - ow, H).concat([{ x: W - ow, y: 0, w: ow, h: H }]), bias: 1 });
    var oh = share * H;
    if (oh > 0 && oh < H) cands.push({ rects: squarify(items(named), 0, 0, W, H - oh).concat([{ x: 0, y: H - oh, w: W, h: oh }]), bias: 1 });
    // its own size rank: sort a copy, lay it out, then map the rects back to cell order
    var idx = cells.map(function (c, i) { return i; });
    idx.sort(function (a, b) { return (cells[b].total - cells[a].total) || (a - b); });
    var sortedRects = squarify(items(idx.map(function (i) { return cells[i]; })), 0, 0, W, H);
    var back = new Array(n);
    idx.forEach(function (ci, k) { back[ci] = sortedRects[k]; });
    cands.push({ rects: back, bias: 1.5 });
    var best = null, bestScore = Infinity;
    cands.forEach(function (c) {
      var s = worstAspect(c.rects) * c.bias;
      if (s < bestScore) { bestScore = s; best = c; }
    });
    return best.rects;
  }

  // ------------------------------------------------------------------ color resolution (ink per cell)
  var canvasCtx = null;
  function clamp01(v) { return v < 0 ? 0 : (v > 1 ? 1 : v); }
  /* A computed CSS color as [r, g, b, a] in 0..1 sRGB, or null. Reads rgb() and color(srgb ...) directly and
     lets a 1x1 canvas convert anything else (oklch, lab, display-p3). */
  function toRGB(s) {
    if (!s) return null;
    s = String(s).trim();
    var m = /^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)(?:\s*[,\/]\s*([\d.]+)(%?))?\s*\)$/i.exec(s);
    if (m) return [+m[1] / 255, +m[2] / 255, +m[3] / 255, m[4] === undefined ? 1 : (m[5] ? +m[4] / 100 : +m[4])];
    m = /^color\(\s*srgb\s+([-\d.e]+)\s+([-\d.e]+)\s+([-\d.e]+)(?:\s*\/\s*([\d.]+)(%?))?\s*\)$/i.exec(s);
    if (m) return [clamp01(+m[1]), clamp01(+m[2]), clamp01(+m[3]), m[4] === undefined ? 1 : (m[5] ? +m[4] / 100 : +m[4])];
    try {
      if (!canvasCtx) {
        var cv = document.createElement('canvas');
        cv.width = 1; cv.height = 1;
        canvasCtx = cv.getContext('2d', { willReadFrequently: true });
      }
      if (!canvasCtx) return null;
      canvasCtx.fillStyle = '#010203';
      canvasCtx.fillStyle = s;
      if (String(canvasCtx.fillStyle).toLowerCase() === '#010203') return null;   // the canvas could not read it
      canvasCtx.clearRect(0, 0, 1, 1);
      canvasCtx.fillRect(0, 0, 1, 1);
      var d = canvasCtx.getImageData(0, 0, 1, 1).data;
      return [d[0] / 255, d[1] / 255, d[2] / 255, d[3] / 255];
    } catch (e) {
      return null;
    }
  }
  function lin(c) { return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); }
  function lum(rgb) { return 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2]); }
  function contrast(a, b) { var la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); }
  function over(fg, bg) {
    var a = fg[3] === undefined ? 1 : fg[3];
    if (a >= 0.999 || !bg) return fg;
    return [fg[0] * a + bg[0] * (1 - a), fg[1] * a + bg[1] * (1 - a), fg[2] * a + bg[2] * (1 - a), 1];
  }

  /* Live treemaps re-pick their ink when the theme or style changes without a re-render (the theme toggle,
     the OS dark setting). Detached entries are dropped; an entry not yet attached gets a few seconds. */
  var LIVE = [];
  var watching = false;
  function pruneLive() {
    var now = Date.now();
    LIVE = LIVE.filter(function (x) { return x.root.isConnected || (!x.seen && now - x.born < 10000); });
  }
  function onThemeChange() {
    pruneLive();
    LIVE.forEach(function (x) { if (x.root.isConnected) { try { x.recolor(); } catch (e) { /* keep the old ink */ } } });
  }
  function watchTheme() {
    if (watching) return;
    watching = true;
    if (window.MutationObserver) {
      new MutationObserver(onThemeChange).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-style'] });
    }
    if (window.matchMedia) {
      var mq = window.matchMedia('(prefers-color-scheme: dark)');
      if (mq.addEventListener) mq.addEventListener('change', onThemeChange);
      else if (mq.addListener) mq.addListener(onThemeChange);
    }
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
      emptyMsg(body, 'Could not draw this treemap: ' + (e && e.message ? e.message : String(e)));
      if (window.console) console.error('treemap widget', e);
    }
  }

  function renderInner(body, cfg, ctx) {
    if (!cfg.dataset) { emptyMsg(body, 'Set "dataset" and "group_by" in this widget\'s config.'); return; }
    if (!cfg.group_by) { emptyMsg(body, 'Set "group_by" (the field that names each cell, for example vendor) in this widget\'s config.'); return; }
    var size = normSize(cfg.size || cfg.aggregate);
    if (size.fn !== 'sum' && size.fn !== 'count') { emptyMsg(body, 'size.fn must be "sum" or "count": a treemap needs amounts that add up.'); return; }
    if (size.fn === 'sum' && !size.field) { emptyMsg(body, 'size.field is required when size.fn is "sum".'); return; }
    if (missingRequiredParam(cfg.query, ctx.params)) { emptyMsg(body, noParamText(cfg)); return; }

    var records = SAM.query(cfg.dataset, cfg.query, ctx);
    records = Array.isArray(records) ? records.filter(function (r) { return !!r && typeof r === 'object'; }) : [];
    if (!records.length) { emptyMsg(body, cfg.empty_text || 'No records match.'); return; }

    var blankLabel = (typeof cfg.blank_label === 'string' && cfg.blank_label) ? cfg.blank_label : '(blank)';
    var groups = SAM.aggregate(records, { group_by: cfg.group_by, aggregate: size, blank_label: blankLabel }) || [];

    // Only positive sizes have an area. Zero, negative and empty groups stay in the table.
    var pos = [], nonpos = [];
    groups.forEach(function (g) {
      var t = +g.total;
      var row = { key: String(g.key), total: (g.total === null || !isFinite(t)) ? null : t, n: g.n || 0, records: g.records || [], isOther: false };
      if (row.total !== null && row.total > 0) pos.push(row); else nonpos.push(row);
    });
    pos.sort(function (a, b) { return b.total - a.total; });

    var top = DEFAULT_TOP;
    if (cfg.top === 0 || cfg.top === null || cfg.top === false) top = 0;
    else if (U.toNumber(cfg.top) !== null && +cfg.top > 0) top = Math.floor(+cfg.top);
    var cells = pos.slice(0, top > 0 ? top : pos.length);
    var rest = top > 0 ? pos.slice(top) : [];
    if (rest.length === 1) cells.push(rest[0]);          // one leftover group keeps its own name
    else if (rest.length > 1) {
      var other = {
        key: (typeof cfg.other_label === 'string' && cfg.other_label) ? cfg.other_label : 'Other (' + rest.length + ')',
        total: 0, n: 0, records: [], isOther: true, members: rest.length
      };
      rest.forEach(function (g) { other.total += g.total; other.n += g.n; other.records = other.records.concat(g.records); });
      cells.push(other);
    }
    if (!cells.length) {
      emptyMsg(body, size.fn === 'sum'
        ? 'Nothing to draw: every group has a zero, negative or missing ' + size.field + '.'
        : 'Nothing to draw.');
      return;
    }
    var total = 0;
    cells.forEach(function (c) { total += c.total; });

    var valFmt = (cfg.value_format === 'money' || cfg.value_format === 'number') ? cfg.value_format
      : ((size.fn === 'sum' && SAM.isMoneyField(size.field)) ? 'money' : 'number');
    var numCls = valFmt === 'money' ? 'money' : 'num';
    var sizeLabel = cfg.size_label || (size.fn === 'count' ? 'Records' : String(size.field));
    var groupLabel = cfg.group_label || String(cfg.group_by);
    var click = (cfg.click === undefined) ? 'records' : cfg.click;
    var clickable = !!click && click !== 'none';
    var height = parseHeight(cfg.height, DEFAULT_HEIGHT);
    var labelFields = (Array.isArray(cfg.label_fields) && cfg.label_fields.length) ? cfg.label_fields : ['key', 'size'];

    // ---- color: categorical (c1..c8 by a stable sort), ordinal (ramp steps in color_order) or single (c1)
    var mode = 'single';
    if (cfg.color_by) mode = (cfg.color_mode === 'ordinal' || cfg.color_mode === 'single') ? cfg.color_mode : 'categorical';
    var colorLabel = cfg.color_label || (cfg.color_by ? String(cfg.color_by) : '');
    var colorOrder = [];
    // "due_bands": the bands of the due_band derive, which follow the current fiscal quarter (core.js dueBands)
    var orderCfg = cfg.color_order === 'due_bands' ? U.dueBands().order : cfg.color_order;
    if (Array.isArray(orderCfg)) {
      var seenOrder = {};
      orderCfg.forEach(function (k) {
        if (U.isBlank(k)) return;
        var s = String(k);
        if (!has(seenOrder, 'k:' + s)) { seenOrder['k:' + s] = 1; colorOrder.push(s); }
      });
    }
    var pickFirst = cfg.color_pick === 'first';
    function colorKey(r) {
      var v = U.getField(r, cfg.color_by);
      if (U.isBlank(v)) return blankLabel;
      return keyText(v);
    }
    /* Color keys of the widget's own scope (its query without the view filters), so a filter never repaints
       the survivors: a key keeps its color whatever else is filtered out. */
    function scopeKeys() {
      var scope = records;
      try { scope = SAM.query(cfg.dataset, cfg.query, ctx, { skipGlobalFilters: true, noLimit: true }) || records; } catch (e) { scope = records; }
      scope = scope.filter(function (r) { return !!r && typeof r === 'object'; });
      var seen = {}, keys = [];
      scope.concat(records).forEach(function (r) {
        var k = colorKey(r);
        if (!has(seen, 'k:' + k)) { seen['k:' + k] = 1; keys.push(k); }
      });
      return keys;
    }
    var palette = {};          // 'k:' + key -> {color, cls, idx, steps}
    var paletteKeys = [];      // keys with their own color, in order
    var orderedSteps = 0;
    if (mode === 'categorical') {
      var keys = scopeKeys();
      keys.sort(function (a, b) {
        var ia = colorOrder.indexOf(a), ib = colorOrder.indexOf(b);
        if (ia >= 0 || ib >= 0) { if (ia < 0) return 1; if (ib < 0) return -1; return ia - ib; }
        if (a === blankLabel && b !== blankLabel) return 1;
        if (b === blankLabel && a !== blankLabel) return -1;
        return U.cmpVals(a, b);
      });
      keys.forEach(function (k, i) {
        if (i < MAX_SERIES) { palette['k:' + k] = { color: 'var(--series-' + (i + 1) + ')', cls: 'c' + (i + 1), idx: i }; paletteKeys.push(k); }
      });
    } else if (mode === 'ordinal') {
      var ord = colorOrder.slice();
      if (!ord.length) {
        ord = scopeKeys().filter(function (k) { return k !== blankLabel; });
        ord.sort(function (a, b) { return U.cmpVals(a, b); });
      }
      orderedSteps = ord.length;
      ord.forEach(function (k, i) { palette['k:' + k] = { color: rampColor(ord.length, i), idx: i, steps: ord.length }; paletteKeys.push(k); });
    }

    // the color key of each cell: the key holding most of its size (or the earliest in color order)
    cells.forEach(function (c) {
      if (c.isOther) { c.pal = OTHER; return; }
      if (mode === 'single') { c.pal = SINGLE; return; }
      var tally = {}, list = [];
      c.records.forEach(function (r) {
        var k = colorKey(r);
        var w = size.fn === 'count' ? 1 : (U.toNumber(U.getField(r, size.field)) || 0);
        if (!has(tally, 'k:' + k)) { tally['k:' + k] = { key: k, w: 0, n: 0 }; list.push(tally['k:' + k]); }
        tally['k:' + k].w += w;
        tally['k:' + k].n += 1;
      });
      function idxOf(k) { var p = palette['k:' + k]; return p ? p.idx : 1e9; }
      list.sort(function (a, b) {
        if (pickFirst) return (idxOf(a.key) - idxOf(b.key)) || (b.w - a.w);
        return (b.w - a.w) || (idxOf(a.key) - idxOf(b.key));
      });
      c.colorKeys = list.map(function (x) { return x.key; });
      c.colorKey = list.length ? list[0].key : blankLabel;
      c.pal = palette['k:' + c.colorKey] || OTHER;
    });

    // ---- text for tooltips, labels, table
    function sizeText(c, compact) {
      if (size.fn === 'count' && valFmt !== 'money') return plural(c.total, 'record');
      return fmtVal(c.total, valFmt, compact);
    }
    function countText(c) {
      var all = c.records.length, withVal = c.n || 0;
      var s = plural(all, 'record');
      if (size.fn === 'sum' && withVal !== all) s += ', ' + U.fmtNum(withVal) + ' with a value';
      return s;
    }
    function colorLines(c) {
      if (mode === 'single' || c.isOther || !c.colorKeys) return [];
      var main = colorLabel + ': ' + c.colorKey;
      var p = palette['k:' + c.colorKey];
      if (mode === 'ordinal' && p) main += ' (step ' + (p.idx + 1) + ' of ' + p.steps + ')';
      if (!p) main += ' (shown with the other values)';
      if (c.colorKeys.length < 2) return [main];
      main += pickFirst ? ', the earliest' : ', the largest share';
      var others = c.colorKeys.slice(1);
      var also = 'Also: ' + others.slice(0, 3).join(', ') + (others.length > 3 ? ' and ' + (others.length - 3) + ' more' : '');
      return [main, also];
    }
    function tipFor(c) {
      var lines = [sizeText(c, false), fmtShare(c.total / total) + ' of the total'];
      if (c.isOther) lines.push(c.members + ' smaller groups folded together');
      lines = lines.concat(colorLines(c));
      if (size.fn !== 'count' || valFmt === 'money') lines.push(countText(c));
      return { title: c.key, lines: lines };
    }
    function ariaFor(c) {
      var t = tipFor(c);
      return t.title + ', ' + t.lines.join(', ');
    }
    function labelText(c, f) {
      f = String(f);
      if (f === 'key') return c.key;
      if (f === 'size') return sizeText(c, true);
      if (f === 'share') return fmtShare(c.total / total);
      if (f === 'records') return plural(c.records.length, 'record');
      if (f === 'color') return c.colorKey || '';
      return fieldSummary(c.records, f);
    }

    // ---- click
    function act(c) {
      if (!clickable) return;
      U.hideTip();
      SAM.chartClick(click, c.key, c.records, ctx, {
        title: (cfg.title ? cfg.title + ': ' : '') + c.key,
        dataset: cfg.dataset, columns: cfg.columns,
        isOther: !!c.isOther, isBlank: c.key === blankLabel
      });
    }

    // ---- legend (whenever cells are colored by a field)
    var swatches = [];       // ramp swatches in the legend and table, kept in step with the cells by recolor()
    var legend = null;
    if (cfg.color_by && mode !== 'single' && cfg.legend !== false) {
      legend = el('div', { class: 'legend treemap-legend', role: 'list', 'aria-label': 'Colors: ' + colorLabel });
      // a list may only hold list items: the lead is visual, the list's own label already names the field
      legend.appendChild(el('span', { class: 'key treemap-lead', 'aria-hidden': 'true', text: colorLabel + ':' }));
      var usedKeys = {};
      var usesOther = false, otherCell = null;
      cells.forEach(function (c) {
        if (c.isOther) { otherCell = c; return; }
        if (c.pal === OTHER) usesOther = true; else usedKeys['k:' + c.colorKey] = 1;
      });
      if (mode === 'ordinal' && paletteKeys.length > MAX_RAMP_KEYS) {
        // a long order: first value, the ramp as one strip, last value (each cell's tooltip names its value)
        var nk = paletteKeys.length, ns = Math.min(nk, MAX_STRIP);
        var strip = el('span', { class: 'treemap-ramp', 'aria-hidden': 'true' });
        for (var j = 0; j < ns; j++) {
          var kc = palette['k:' + paletteKeys[ns === 1 ? 0 : Math.round(j * (nk - 1) / (ns - 1))]].color;
          var step = el('i');
          step.style.background = kc;
          swatches.push({ node: step, color: kc });
          strip.appendChild(step);
        }
        legend.appendChild(el('span', {
          class: 'key', role: 'listitem',
          'aria-label': nk + ' shades in order, from ' + paletteKeys[0] + ' to ' + paletteKeys[nk - 1]
        }, [paletteKeys[0], strip, paletteKeys[nk - 1] + ' (' + nk + ' steps)']));
      } else {
        paletteKeys.forEach(function (k) {
          // categorical: only keys present in this view; ordinal: the whole ramp in order
          if (mode === 'categorical' && !usedKeys['k:' + k]) return;
          var p = palette['k:' + k];
          var sw = el('span', { class: 'sw' + (p.cls ? ' ' + p.cls : ' treemap-osw'), 'aria-hidden': 'true' });
          if (!p.cls) { sw.style.background = p.color; swatches.push({ node: sw, color: p.color }); }
          legend.appendChild(el('span', { class: 'key', role: 'listitem' }, [sw, k]));
        });
      }
      var otherParts = [];
      if (usesOther) otherParts.push('other values');
      if (otherCell) otherParts.push(otherCell.key + ': the smaller groups');
      if (otherParts.length) {
        legend.appendChild(el('span', { class: 'key', role: 'listitem' }, [el('span', { class: 'sw cother', 'aria-hidden': 'true' }), otherParts.join('; ')]));
      }
    }

    // ---- chart
    var root = el('div', { class: 'treemap-root' + (clickable ? ' treemap-click' : '') });
    var plot = el('div', { class: 'treemap-plot', role: 'group', 'aria-label': (cfg.title || 'Treemap') + ': ' + plural(cells.length, 'cell') + ' sized by ' + sizeLabel });
    plot.style.height = height + 'px';
    var note = el('div', { class: 'treemap-note hidden' });
    var probe = el('div', { class: 'treemap-probe', 'aria-hidden': 'true' });
    if (legend) root.appendChild(legend);
    root.appendChild(plot);
    root.appendChild(note);
    root.appendChild(probe);

    var cellNodes = [];
    var lastW = -1;

    function setNote(hiddenCells) {
      var parts = [];
      if (nonpos.length) {
        parts.push(plural(nonpos.length, 'group') + ' with a zero, negative or missing ' + (size.fn === 'sum' ? size.field : 'size') + (nonpos.length === 1 ? ' is' : ' are') + ' not drawn');
      }
      if (hiddenCells) parts.push(plural(hiddenCells, 'group') + (hiddenCells === 1 ? ' is' : ' are') + ' too small to draw at this width');
      // only these groups are promised in the table: groups folded into Other stay one row there, as on the map
      note.textContent = parts.length ? parts.join('. ') + '. The table view lists ' + (parts.length > 1 || (nonpos.length + hiddenCells) > 1 ? 'them' : 'it') + '.' : '';
      note.classList.toggle('hidden', !parts.length);
    }

    function makeCell(c, x, y, w, h) {
      // ordinal steps are filled directly; gray "other" cells stay light tints with a band, so they recede
      var node = el('div', {
        class: 'treemap-cell' + (mode === 'ordinal' && c.pal !== OTHER ? ' treemap-ord' : ''),
        tabindex: 0,
        role: clickable ? 'button' : 'img',
        'aria-label': ariaFor(c)
      });
      node.style.left = x + 'px';
      node.style.top = y + 'px';
      node.style.width = w + 'px';
      node.style.height = h + 'px';
      node.style.setProperty('--treemap-c', c.pal.color);
      U.bindTip(node, function () { return tipFor(c); });
      if (clickable) {
        node.addEventListener('click', function () { act(c); });
        node.addEventListener('keydown', function (e) {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); act(c); }
        });
      }
      return node;
    }

    function buildLabel(lines, maxW) {
      var lab = el('div', { class: 'treemap-label', 'aria-hidden': 'true' });
      lab.style.width = maxW + 'px';
      lines.forEach(function (ln, i) { lab.appendChild(el('div', { class: i === 0 ? 'treemap-k' : 'treemap-v', text: ln })); });
      return lab;
    }
    function fits(cn) {
      var maxW = cn.w - 2 * PAD_X, maxH = cn.h - PAD_TOP - PAD_BOTTOM;
      return cn.label.scrollWidth <= maxW + 0.5 && cn.label.scrollHeight <= maxH + 0.5;
    }
    /* Labels only where they fit with padding: try every line, then the first line alone, else none.
       Writes and reads are batched so each pass costs one layout. */
    function fitLabels() {
      var tried = [];
      cellNodes.forEach(function (cn) {
        cn.label = null;
        if (cn.w < MIN_LABEL_W || cn.h < MIN_LABEL_H) return;
        var lines = [];
        labelFields.forEach(function (f) { var t = labelText(cn.cell, f); if (t) lines.push(t); });
        if (!lines.length) return;
        cn.lines = lines;
        cn.label = buildLabel(lines, cn.w - 2 * PAD_X);
        cn.node.appendChild(cn.label);
        tried.push(cn);
      });
      var retry = tried.filter(function (cn) { return !fits(cn); });
      retry.forEach(function (cn) {
        cn.node.removeChild(cn.label);
        cn.label = null;
        if (cn.lines.length > 1) { cn.label = buildLabel([cn.lines[0]], cn.w - 2 * PAD_X); cn.node.appendChild(cn.label); }
      });
      var fail = retry.filter(function (cn) { return cn.label && !fits(cn); });
      fail.forEach(function (cn) { cn.node.removeChild(cn.label); cn.label = null; });
    }

    /* Ink per cell: text-primary or surface-1, whichever contrasts more with the cell's resolved fill.
       A mid ramp step can sit where neither ink reaches 4.5:1 (Classic light --seq-450 gives 4.46 and 4.29);
       that step's fill is then mixed a little toward the opposite token until the chosen ink clears 4.5:1,
       and its legend and table swatches follow, so the key still matches the cells. Re-run on theme change. */
    function recolor() {
      if (!root.isConnected) return;
      // back to the documented colors first: after a theme change an earlier adjustment may not be needed
      cellNodes.forEach(function (cn) { cn.node.style.setProperty('--treemap-c', cn.cell.pal.color); });
      swatches.forEach(function (s) { s.node.style.background = s.color; });
      if (!cellNodes.length) return;
      probe.style.color = 'var(--text-primary)';
      var inkA = toRGB(getComputedStyle(probe).color);
      probe.style.color = 'var(--surface-1)';
      var inkB = toRGB(getComputedStyle(probe).color);
      if (!inkA || !inkB) return;
      function choose(bg, color, direct) {
        if (!bg) return { ink: 'var(--text-primary)', fill: null };
        bg = over(bg, inkB);
        var ca = contrast(bg, inkA), cb = contrast(bg, inkB);
        var useB = cb > ca;
        var r = { ink: useB ? 'var(--surface-1)' : 'var(--text-primary)', fill: null };
        if (Math.max(ca, cb) >= 4.5 || !direct) return r;
        var opp = useB ? 'var(--text-primary)' : 'var(--surface-1)', ink = useB ? inkB : inkA;
        for (var t = 8; t <= 40; t += 8) {
          var expr = 'color-mix(in srgb, ' + color + ' ' + (100 - t) + '%, ' + opp + ')';
          probe.style.backgroundColor = expr;
          var c2 = toRGB(getComputedStyle(probe).backgroundColor);
          if (c2 && contrast(over(c2, inkB), ink) >= 4.5) { r.fill = expr; break; }
        }
        probe.style.backgroundColor = '';
        return r;
      }
      var res = {};
      cellNodes.forEach(function (cn) {
        var k = cn.cell.pal.color;
        if (!has(res, k)) res[k] = choose(toRGB(getComputedStyle(cn.node).backgroundColor), k, cn.node.classList.contains('treemap-ord'));
      });
      cellNodes.forEach(function (cn) {
        var r = res[cn.cell.pal.color];
        if (r.fill) cn.node.style.setProperty('--treemap-c', r.fill);
        cn.node.style.color = r.ink;
      });
      swatches.forEach(function (s) { var r = res[s.color]; if (r && r.fill) s.node.style.background = r.fill; });
    }

    function layout(force) {
      var W = Math.floor(plot.getBoundingClientRect().width);   // whole pixels, never wider than the plot
      if (!W || W < 10) return;
      if (W === lastW && !force) return;
      lastW = W;
      U.clear(plot);
      cellNodes = [];
      var H = height;
      // lay out on a frame one gap larger, then pull each cell's right and bottom edges in by the gap:
      // neighbors end up exactly GAP apart and the outer cells sit flush with the plot
      var rects = bestLayout(cells, total, W + GAP, H + GAP);
      var tiny = 0;
      rects.forEach(function (r, i) {
        var x0 = Math.round(r.x), y0 = Math.round(r.y);
        var x1 = Math.round(r.x + r.w) - GAP, y1 = Math.round(r.y + r.h) - GAP;
        var w = x1 - x0, h = y1 - y0;
        if (w < 1 || h < 1) { tiny++; return; }
        var node = makeCell(cells[i], x0, y0, w, h);
        plot.appendChild(node);
        cellNodes.push({ node: node, cell: cells[i], w: w, h: h });
      });
      setNote(tiny);
      recolor();
      fitLabels();
    }

    // ---- table view
    function buildTable() {
      var showColor = !!cfg.color_by && mode !== 'single';
      var t = el('table', { class: 'data treemap-table' });
      var hr = el('tr', {}, [el('th', { text: groupLabel })]);
      if (showColor) hr.appendChild(el('th', { text: colorLabel }));
      hr.appendChild(el('th', { class: 'right', text: sizeLabel }));
      hr.appendChild(el('th', { class: 'right', text: 'Share' }));
      var showRecs = size.fn !== 'count';
      if (showRecs) hr.appendChild(el('th', { class: 'right', text: 'Records' }));
      t.appendChild(el('thead', {}, [hr]));
      var tb = el('tbody');
      var grand = 0, grandN = 0;
      function row(c, drawn) {
        var attrs = { tabindex: clickable ? 0 : null };
        if (clickable) {
          attrs.onclick = function () { act(c); };
          attrs.onkeydown = function (e) { if (e.key === 'Enter') { e.preventDefault(); act(c); } };
        }
        var tr = el('tr', attrs);
        tr.appendChild(el('td', { text: c.key }));
        if (showColor) {
          var td = el('td');
          if (drawn && c.pal) {
            var sw = el('span', { class: 'treemap-sw' + (c.pal.cls ? ' ' + c.pal.cls : ' treemap-osw'), 'aria-hidden': 'true' });
            if (!c.pal.cls) { sw.style.background = c.pal.color; swatches.push({ node: sw, color: c.pal.color }); }
            td.appendChild(sw);
          }
          var ck = c.isOther ? 'mixed' : (c.colorKeys ? c.colorKeys[0] + (c.colorKeys.length > 1 ? ', +' + (c.colorKeys.length - 1) : '') : '');
          if (!drawn && !c.colorKeys) ck = fieldSummary(c.records, cfg.color_by);
          td.appendChild(document.createTextNode(ck));
          tr.appendChild(td);
        }
        tr.appendChild(el('td', { class: numCls, text: c.total === null ? '' : fmtVal(c.total, valFmt, false) }));
        tr.appendChild(drawn ? el('td', { class: 'num', text: fmtShare(c.total / total) }) : el('td', { class: 'num treemap-off', text: 'not drawn' }));
        if (showRecs) tr.appendChild(el('td', { class: 'num', text: U.fmtNum(c.records.length) }));
        grand += (c.total || 0);
        grandN += c.records.length;
        tb.appendChild(tr);
      }
      cells.forEach(function (c) { row(c, true); });
      nonpos.forEach(function (c) { row(c, false); });
      t.appendChild(tb);
      var fr = el('tr', {}, [el('td', { text: 'Total' })]);
      if (showColor) fr.appendChild(el('td'));
      fr.appendChild(el('td', { class: numCls, text: fmtVal(grand, valFmt, false) }));
      fr.appendChild(el('td', { class: 'num', text: '' }));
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

    // ---- geometry needs the real width: lay out once attached, again when the width changes
    var entry = { root: root, recolor: recolor, born: Date.now(), seen: false };
    if (typeof ResizeObserver === 'function') {
      var ro = new ResizeObserver(function () {
        if (!root.isConnected) { if (entry.seen) ro.disconnect(); return; }
        entry.seen = true;
        layout(false);
      });
      ro.observe(plot);
    } else {
      // no ResizeObserver: a window listener that removes itself once this treemap has left the page
      var onResize = function () {
        if (!root.isConnected) {
          if (entry.seen || Date.now() - entry.born > 10000) window.removeEventListener('resize', onResize);
          return;
        }
        entry.seen = true;
        layout(false);
      };
      setTimeout(function () { if (root.isConnected) { entry.seen = true; layout(false); } }, 0);
      window.addEventListener('resize', onResize);
    }
    // label metrics change once a web font (the Pixel face) has loaded
    if (document.fonts && document.fonts.ready && typeof document.fonts.ready.then === 'function') {
      document.fonts.ready.then(function () { if (root.isConnected && lastW > 0) layout(true); });
    }
    pruneLive();
    LIVE.push(entry);
    watchTheme();
  }

  // ------------------------------------------------------------------ register
  var IMPL = {
    label: 'Treemap',
    description: 'Where the money is: one cell per group, its area the group\'s sum or count, colored by a field.',
    help:
      'treemap fields:\n' +
      '"dataset": dataset name (required). "query": the standard query (derive, where, any, sort, limit).\n' +
      '"group_by": field that names each cell, for example "vendor" or "name" (required, dotted paths allowed). "group_label": its column heading in the table (default the field name).\n' +
      '"size": {"fn": "sum", "field": "fy_dollars_est"} or {"fn": "count"} (default count). The cell area is the group total; groups whose total is zero, negative or empty are not drawn and are listed in the table. "aggregate" is accepted as another name for size. "size_label": the heading for the size (default the field name, or Records).\n' +
      '"top": number of cells to keep, largest first; the rest fold into one "Other (n)" cell in neutral gray (default 24; 0 shows every group). "other_label": label for that cell. "blank_label": label for blank keys (default "(blank)").\n' +
      '"color_by": field that colors each cell (optional). A group holding several values takes the value with the largest share of its size, or the earliest in color order with "color_pick": "first".\n' +
      '"color_mode": "categorical" (default when color_by is set: colors c1..c8 go to the values in color_order first, then a stable sort of every value in the widget\'s query, so view filters never repaint a value; values past the eighth show as gray Other) | "ordinal" (ordered values such as fiscal quarters: steps of the sequential ramp in color_order, each cell filled with its step and its text ink picked for 4.5:1 contrast; values not listed are light gray "other values" cells; past 8 values the legend shows one compact ramp) | "single" (default without color_by: every cell in color 1).\n' +
      '"color_order": ["{FY} Q1", "{FY} Q2", "{FY} Q3", "{FY} Q4"] the order of the values (ordinal: the faintest step first, the strongest last; dark themes flip the ramp, so the last value always stands out most from the card; default the sorted values). Map other values into a few ordered bands with a "map" derive in the query. "color_label": the field\'s name in the legend, tooltip and table (default the field name).\n' +
      '"legend": false hides the legend (shown whenever color_by is set and color_mode is not single; ordinal shows the whole ramp in order).\n' +
      '"label_fields": lines inside a cell, from "key", "size", "share", "records", "color" or any field name (default ["key", "size"]). A cell shows its label only when every line fits with padding, else the first line alone, else none; the tooltip and table always have it.\n' +
      '"value_format": "money" | "number" (default money when size.field looks like money). Labels are compact ($1.2M); tooltips and the table show full values.\n' +
      '"click": "records" (default: modal listing the group, each row opens the record drawer) | {"entity": true} (opens the title when the group holds one entity, else the records modal) | {"filter": "filterId"} (sets that view filter to the group key) | {"param": "name"} | {"view": "viewId", "param": "name"} | "none". The Other cell and blank keys always open the records modal.\n' +
      '"columns": [{"field", "label", "format": "date|money|number|text"}] for the records modal and its CSV (default: the first six fields of the record).\n' +
      '"height": plot height in pixels (default 340, range 120 to 1200). "empty_text": shown when no records match.\n' +
      '"no_param_text": shown instead of the chart when a where clause with op "param" or "in_param" and "optional": false names a URL param that is not set.\n' +
      'Hover or focus a cell (Tab, then Enter to click) for its size, share of the total, color value and record count. The Table button swaps the map for a table with group, color value, size, share and records.',
    defaults: {
      title: 'Where the money is',
      width: 6,
      dataset: 'entities',
      query: {},
      group_by: 'vendor',
      size: { fn: 'sum', field: 'annual_current' },
      top: 24,
      click: 'records'
    },
    tableView: true,
    render: render
  };

  function register() {
    if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('treemap', IMPL);
  }
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
