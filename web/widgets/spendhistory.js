/* SAM Runway widget: spendhistory.
   Annual spend by fiscal year for one or more vendors, from the price_history dataset (one record per title with
   points [{fy, amount, source}] and a clean vendor_group). A vendor's spend in a year is the sum of its titles'
   annual amounts that year. Pick vendors from a searchable list; view them as lines (default), grouped bars or a
   table. The selection and view are saved in this browser. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;
  var SVGNS = 'http://www.w3.org/2000/svg';
  var MAX = 8;

  var CSS =
    '.sh { display: grid; grid-template-columns: minmax(220px, 280px) 1fr; gap: 16px; align-items: start; }\n' +
    '@media (max-width: 900px) { .sh { grid-template-columns: 1fr; } }\n' +
    '.sh-pick { display: flex; flex-direction: column; gap: 6px; }\n' +
    '.sh-pick input { padding: 5px 8px; border: 1px solid var(--ring-strong); border-radius: 7px; background: var(--page); color: var(--text-primary); font-size: 12.5px; }\n' +
    '.sh-list { max-height: 420px; overflow: auto; border: 1px solid var(--ring); border-radius: 8px; }\n' +
    '.sh-list label { display: flex; align-items: center; gap: 8px; padding: 4px 8px; font-size: 12.5px; cursor: pointer; border-bottom: 1px solid var(--grid); }\n' +
    '.sh-list label:hover { background: var(--surface-2); }\n' +
    '.sh-list label .n { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }\n' +
    '.sh-list label .v { color: var(--text-muted); font-size: 11px; font-variant-numeric: tabular-nums; }\n' +
    '.sh-list label.dis { opacity: 0.45; cursor: default; }\n' +
    '.sh-hint { font-size: 11px; color: var(--text-muted); }\n' +
    '.sh-top { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-bottom: 8px; }\n' +
    '.sh-chip { display: inline-flex; align-items: center; gap: 6px; padding: 2px 4px 2px 8px; border-radius: 12px; border: 1px solid var(--ring); font-size: 12px; background: var(--surface-1); }\n' +
    '.sh-chip i { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }\n' +
    '.sh-chip button { border: none; background: none; color: var(--text-muted); cursor: pointer; font-size: 13px; line-height: 1; padding: 0 3px; }\n' +
    '.sh-modes { margin-left: auto; display: inline-flex; gap: 4px; }\n' +
    '.sh svg { width: 100%; height: auto; display: block; }\n' +
    '.sh svg text { font-size: 11px; fill: var(--text-secondary); }\n' +
    '.sh svg .grid { stroke: var(--grid); }\n' +
    '.sh svg .axis { stroke: var(--baseline); }\n' +
    '.sh-note { font-size: 11px; color: var(--text-muted); margin-top: 6px; }\n';
  if (document.head && !document.getElementById('spendhistory-style')) document.head.appendChild(el('style', { id: 'spendhistory-style', text: CSS }));

  function svg(tag, attrs, kids) {
    var n = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    (kids || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }
  function fyLabel(fy) { return 'FY' + String(fy).slice(-2); }
  function color(i) { return 'var(--series-' + (i % 8 + 1) + ')'; }
  function niceMax(v) {
    if (!(v > 0)) return 1;
    var p = Math.pow(10, Math.floor(Math.log(v) / Math.LN10)), m = v / p;
    return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
  }
  function load(key) { try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch (e) { return null; } }
  function save(key, v) { try { localStorage.setItem(key, JSON.stringify(v)); } catch (e) { /* private mode */ } }

  /* vendor -> {name, years: {fy: total}, titles: {fy: [{name, amount, source}]}, latest} */
  function index(recs) {
    var by = {};
    recs.forEach(function (r) {
      var v = r.vendor_group || r.vendor || r.name;
      if (!v) return;
      var g = by[v] = by[v] || { name: v, years: {}, titles: {}, latest: 0, latestFy: 0 };
      (r.points || []).forEach(function (p) {
        var a = U.toNumber(p.amount);
        // history: up to this fiscal year (multi-year contracts can list later years)
        if (!(a > 0) || !p.fy || (r.current_fy && p.fy > r.current_fy)) return;
        g.years[p.fy] = (g.years[p.fy] || 0) + a;
        (g.titles[p.fy] = g.titles[p.fy] || []).push({ name: r.name, amount: a, source: p.source });
      });
    });
    return Object.keys(by).map(function (k) {
      var g = by[k], fys = Object.keys(g.years).map(Number).sort();
      g.fys = fys;
      if (fys.length) { g.latestFy = fys[fys.length - 1]; g.latest = g.years[g.latestFy]; }
      return g;
    }).filter(function (g) { return g.fys.length; }).sort(function (a, b) { return b.latest - a.latest; });
  }

  function tipFor(g, fy) {
    var ts = (g.titles[fy] || []).slice().sort(function (a, b) { return b.amount - a.amount; });
    var lines = ts.slice(0, 6).map(function (t) { return t.name + ': ' + U.fmtMoney(t.amount) + ' (' + t.source + ')'; });
    if (ts.length > 6) lines.push('and ' + (ts.length - 6) + ' more');
    return { title: g.name + ', ' + fyLabel(fy) + ': ' + U.fmtMoney(g.years[fy]), lines: lines };
  }

  function chart(sel, mode) {
    var fyMin = Infinity, fyMax = -Infinity, vMax = 0;
    sel.forEach(function (g) { g.fys.forEach(function (f) { fyMin = Math.min(fyMin, f); fyMax = Math.max(fyMax, f); vMax = Math.max(vMax, g.years[f]); }); });
    var fys = []; for (var f = fyMin; f <= fyMax; f++) fys.push(f);
    var W = 860, H = 360, L = 70, R = 16, T = 14, B = 34, pw = W - L - R, ph = H - T - B;
    var top = niceMax(vMax);
    // round steps: 5 of them ($0, $1M ... $5M), or 4 when the top starts with 2 ($0, $0.5M ... $2M)
    var mant = top / Math.pow(10, Math.floor(Math.log(top) / Math.LN10 + 1e-9));
    var nT = Math.abs(mant - 2) < 1e-6 ? 4 : 5;
    var x = function (i) { return L + (fys.length === 1 ? pw / 2 : (i * pw) / (fys.length - 1)); };
    var y = function (v) { return T + ph - (v / top) * ph; };
    var s = svg('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': 'Annual spend by fiscal year' });
    for (var k = 0; k <= nT; k++) {
      var v = (top * k) / nT, yy = y(v);
      s.appendChild(svg('line', { x1: L, x2: W - R, y1: yy, y2: yy, class: k ? 'grid' : 'axis' }));
      var t = svg('text', { x: L - 8, y: yy + 4, 'text-anchor': 'end' }); t.textContent = U.fmtMoney(v, true); s.appendChild(t);
    }
    var bandW = pw / Math.max(1, fys.length);
    var step = Math.ceil(fys.length / 14);
    fys.forEach(function (f, i) {
      if (i % step) return;
      var xx = mode === 'bars' ? L + bandW * (i + 0.5) : x(i);
      var t = svg('text', { x: xx, y: H - 12, 'text-anchor': 'middle' }); t.textContent = fyLabel(f); s.appendChild(t);
    });
    sel.forEach(function (g, gi) {
      var c = color(gi);
      if (mode === 'bars') {
        var bw = Math.max(2, (bandW * 0.8) / sel.length);
        fys.forEach(function (f, i) {
          var a = g.years[f]; if (!a) return;
          var bx = L + bandW * i + bandW * 0.1 + bw * gi;
          var r = svg('rect', { x: bx, y: y(a), width: bw - 1, height: Math.max(1, y(0) - y(a)), rx: 2, style: 'fill:' + c });
          U.bindTip(r, function () { return tipFor(g, f); });
          s.appendChild(r);
        });
        return;
      }
      // lines: a gap in the years breaks the line, so a missing year never reads as a drop to zero
      var d = '', prev = false;
      fys.forEach(function (f, i) {
        var a = g.years[f];
        if (a) { d += (prev ? ' L' : ' M') + x(i).toFixed(1) + ' ' + y(a).toFixed(1); prev = true; } else prev = false;
      });
      s.appendChild(svg('path', { d: d, style: 'fill:none;stroke:' + c + ';stroke-width:2.5;stroke-linejoin:round;stroke-linecap:round' }));
      fys.forEach(function (f, i) {
        var a = g.years[f]; if (!a) return;
        var dot = svg('circle', { cx: x(i), cy: y(a), r: 4, style: 'fill:' + c + ';stroke:var(--surface-1);stroke-width:1.5' });
        U.bindTip(dot, function () { return tipFor(g, f); });
        s.appendChild(dot);
      });
    });
    return s;
  }

  function table(sel) {
    var all = {}; sel.forEach(function (g) { g.fys.forEach(function (f) { all[f] = 1; }); });
    var fys = Object.keys(all).map(Number).sort();
    var hr = el('tr', {}, [el('th', { text: 'Vendor' })].concat(fys.map(function (f) { return el('th', { class: 'right', text: fyLabel(f) }); })));
    var tb = el('tbody');
    sel.forEach(function (g) {
      tb.appendChild(el('tr', { class: 'tbl-static' }, [el('td', { text: g.name })].concat(fys.map(function (f) {
        return el('td', { class: 'money', text: g.years[f] ? U.fmtMoney(g.years[f]) : '' });
      }))));
    });
    return el('div', { class: 'tablewrap' }, [el('table', { class: 'data' }, [el('thead', {}, [hr]), tb])]);
  }

  function render(body, cfg, ctx) {
    var key = 'sam:spendhistory:' + (cfg.id || 'spendhistory');
    var recs = SAM.query(cfg.dataset || 'price_history', cfg.query, ctx, { noLimit: true });
    var vendors = index(recs);
    if (!vendors.length) { body.appendChild(el('div', { class: 'empty', text: 'No spend history yet.' })); return; }
    var byName = {}; vendors.forEach(function (g) { byName[g.name] = g; });
    var st = load(key) || {};
    var picked = (st.picked || []).filter(function (n) { return byName[n]; });
    if (!st.picked) picked = vendors.slice(0, Math.min(3, cfg.default_count || 3)).map(function (g) { return g.name; });
    var mode = st.mode || cfg.default_view || 'line';
    var filter = '';

    var wrap = el('div', { class: 'sh' });
    var pick = el('div', { class: 'sh-pick' });
    var search = el('input', { type: 'search', placeholder: 'Find a vendor', 'aria-label': 'Find a vendor' });
    var list = el('div', { class: 'sh-list', role: 'group', 'aria-label': 'Vendors' });
    var hint = el('div', { class: 'sh-hint' });
    pick.appendChild(search); pick.appendChild(list); pick.appendChild(hint);
    var main = el('div');
    wrap.appendChild(pick); wrap.appendChild(main);
    body.appendChild(wrap);

    function persist() { save(key, { picked: picked, mode: mode }); }
    function toggle(n) {
      var i = picked.indexOf(n);
      if (i >= 0) picked.splice(i, 1); else if (picked.length < MAX) picked.push(n);
      persist(); drawList(); drawMain();
    }
    function drawList() {
      U.clear(list);
      var q = filter.toLowerCase(), shown = 0;
      vendors.forEach(function (g) {
        if (q && g.name.toLowerCase().indexOf(q) < 0) return;
        if (++shown > 300) return;
        var on = picked.indexOf(g.name) >= 0, full = !on && picked.length >= MAX;
        var cb = el('input', { type: 'checkbox' }); cb.checked = on; cb.disabled = full;
        cb.addEventListener('change', function () { toggle(g.name); });
        list.appendChild(el('label', { class: full ? 'dis' : null, title: g.name }, [cb, el('span', { class: 'n', text: g.name }),
          el('span', { class: 'v', text: fyLabel(g.latestFy) + ' ' + U.fmtMoney(g.latest, true) })]));
      });
      if (!shown) list.appendChild(el('div', { class: 'empty', style: { padding: '8px' }, text: 'No vendor matches.' }));
      hint.textContent = vendors.length + ' vendors, largest first. Pick up to ' + MAX + '.';
    }
    function drawMain() {
      U.clear(main);
      var sel = picked.map(function (n) { return byName[n]; });
      var top = el('div', { class: 'sh-top' });
      sel.forEach(function (g, i) {
        top.appendChild(el('span', { class: 'sh-chip' }, [el('i', { style: { background: color(i) } }), document.createTextNode(g.name),
          el('button', { type: 'button', 'aria-label': 'Remove ' + g.name, text: '×', onclick: function () { toggle(g.name); } })]));
      });
      if (sel.length) top.appendChild(el('button', { type: 'button', class: 'btn small ghost', text: 'Clear', onclick: function () { picked = []; persist(); drawList(); drawMain(); } }));
      var modes = el('span', { class: 'sh-modes', role: 'group', 'aria-label': 'View' });
      [['line', 'Line'], ['bars', 'Bars'], ['table', 'Table']].forEach(function (m) {
        modes.appendChild(el('button', { type: 'button', class: 'btn small' + (mode === m[0] ? ' active' : ''), 'aria-pressed': mode === m[0] ? 'true' : 'false',
          text: m[1], onclick: function () { mode = m[0]; persist(); drawMain(); } }));
      });
      top.appendChild(modes);
      main.appendChild(top);
      if (!sel.length) { main.appendChild(el('div', { class: 'empty', text: 'Pick one or more vendors on the left.' })); return; }
      main.appendChild(mode === 'table' ? table(sel) : chart(sel, mode));
      main.appendChild(el('div', { class: 'sh-note', text: cfg.note ||
        'Annual spend per fiscal year. The figure for a vendor is the sum of its titles that year, each from the best source for that year: vendor documentation, the archived price files, ServiceNow, or the tracker. Hover a point for the titles behind it. A break in a line means no figure for that year.' }));
    }
    search.addEventListener('input', function () { filter = search.value; drawList(); });
    drawList(); drawMain();
  }

  var IMPL = {
    label: 'Spend history',
    description: 'Annual spend by fiscal year for chosen vendors, as lines, bars or a table.',
    help: 'spendhistory fields:\n"dataset": default "price_history". "default_view": "line" | "bars" | "table" (default "line"). ' +
      '"default_count": vendors pre-selected the first time (largest first, default 3). "note": text under the chart. ' +
      'The selection and view are saved in this browser.',
    defaults: { title: 'Spend history by vendor', width: 12, dataset: 'price_history' },
    tableView: false,
    render: render
  };
  function register() { if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('spendhistory', IMPL); }
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
