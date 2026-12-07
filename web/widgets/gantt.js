/* SAM Runway widget: gantt.
   Instrument lineage timeline: one row per record that has a start date (and usually an end date),
   drawn as a bar on a shared time axis. Built for the contract matrix agreements of one vendor.
   Plain browser JavaScript (ES2015 level), registered through SAM.widgets.register. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;
  var MS = 86400000;

  // ------------------------------------------------------------------ styles (appended once)
  var STYLE_ID = 'gantt-style';
  var CSS = [
    '.gantt-root { position: relative; --gantt-lw: 220px; }',
    '.gantt-axis { position: relative; height: 34px; margin-left: var(--gantt-lw); border-bottom: 1px solid var(--baseline); }',
    '.gantt-tick { position: absolute; top: 0; transform: translateX(-50%); font-size: 10.5px; color: var(--text-muted); white-space: nowrap; }',
    '.gantt-tick b { color: var(--text-secondary); font-weight: 600; }',
    '.gantt-todaytag { position: absolute; bottom: 1px; transform: translateX(-50%); font-size: 10px; font-weight: 600; color: var(--text-primary); white-space: nowrap; }',
    '.gantt-rows { position: relative; }',
    '.gantt-gridlayer { position: absolute; top: 0; bottom: 0; left: var(--gantt-lw); right: 0; pointer-events: none; z-index: 1; }',
    '.gantt-vline { position: absolute; top: 0; bottom: 0; width: 1px; background: var(--grid); }',
    '.gantt-vline.gantt-today { width: 2px; background: var(--text-muted); }',
    '.gantt-row { display: grid; grid-template-columns: var(--gantt-lw) 1fr; align-items: center; min-height: 32px; border-radius: 6px; }',
    '.gantt-row:hover { background: var(--surface-2); }',
    '.gantt-row.gantt-muted { opacity: 0.5; }',
    '.gantt-label { padding: 2px 10px 2px 4px; text-align: right; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; cursor: pointer; line-height: 1.25; }',
    '.gantt-label b { display: block; font-size: 12px; font-weight: 600; color: var(--text-primary); overflow: hidden; text-overflow: ellipsis; }',
    '.gantt-label .gantt-sub { display: block; font-size: 11px; color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; }',
    '.gantt-track { position: relative; height: 26px; z-index: 2; }',
    '.gantt-bar { position: absolute; top: 8px; height: 10px; border-radius: 4px; min-width: 3px; cursor: pointer; background: var(--series-other); }',
    '.gantt-bar.gantt-open { border-radius: 4px 0 0 4px; border-right: 2px dashed var(--text-secondary); opacity: 0.75; }',
    '.gantt-bar:hover, .gantt-bar:focus { filter: brightness(1.12); }',
    '.gantt-dlabel { position: absolute; top: 5px; font-size: 11px; color: var(--text-secondary); white-space: nowrap; pointer-events: none; font-variant-numeric: tabular-nums; }',
    '.legend .sw.gantt-sw-open { background: transparent !important; border: 1px dashed var(--text-secondary); box-sizing: border-box; }',
    '.gantt-note { font-size: 11px; color: var(--text-muted); margin-top: 6px; }',
    '@media (max-width: 720px) { .gantt-root { --gantt-lw: 130px !important; } }'
  ].join('\n');

  function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var s = document.createElement('style');
    s.id = STYLE_ID;
    s.textContent = CSS;
    document.head.appendChild(s);
  }

  // ------------------------------------------------------------------ config helpers
  var DEFAULT_CLASSES = { 'Executed': 'c1', 'Expired': 'cother', 'Superseded': 'cother', 'Quoted': 'c2', 'Proposed': 'c4', 'Declined': 's-neutral' };
  var ALLOWED_CLASSES = ['c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7', 'c8', 'cother', 's-good', 's-warning', 's-serious', 's-critical', 's-neutral'];

  function numOr(v, def) { var n = U.toNumber(v); return n === null ? def : n; }
  function strOr(v, def) { return U.isBlank(v) ? def : String(v); }

  function normalizeQuery(q) {
    if (!q) return {};
    if (Array.isArray(q)) return { where: q };
    if (typeof q === 'object') return q;
    return {};
  }

  /* As-of date for one record: SAM.recordAsOf when core.js provides it, else the record's own
     readable as_of, else the as_of of the dataset's source, else null. */
  function recAsOf(rec, ds) {
    if (typeof SAM.recordAsOf === 'function') return SAM.recordAsOf(rec, ds);
    var U = SAM.util;
    var a = rec && U.getField(rec, 'as_of');
    if (a && U.parseISO(a)) return a;
    var s = SAM.sourceFor(ds);
    return (s && s.as_of) ? s.as_of : null;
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

  /* Name of the first "param" clause whose URL param is not set, or null when all are present. */
  function missingParam(q, ctx) {
    var where = Array.isArray(q.where) ? q.where : [];
    var params = (ctx && ctx.params) || {};
    for (var i = 0; i < where.length; i++) {
      var w = where[i];
      if (w && w.op === 'param') {
        var name = w.param || w.field;
        if (U.isBlank(params[name])) return name;
      }
    }
    return null;
  }

  function classFor(status, map) {
    var key = U.text(status).trim().toLowerCase();
    var cls = null;
    Object.keys(map).forEach(function (k) { if (String(k).trim().toLowerCase() === key) cls = map[k]; });
    if (!cls || ALLOWED_CLASSES.indexOf(String(cls)) < 0) return 'cother';
    return String(cls);
  }

  function tipLines(r) {
    var lines = [];
    if (r.sub) lines.push('Type: ' + r.sub);
    lines.push('Status: ' + r.statusLabel);
    lines.push(U.fmtDate(r.start, true) + ' to ' + (r.open ? 'open (no end date)' : U.fmtDate(r.end, true)));
    if (r.months !== null) lines.push('Term: ' + r.months + ' month' + (r.months === 1 ? '' : 's'));
    else if (r.days !== null) lines.push('Term: ' + r.days + ' day' + (r.days === 1 ? '' : 's'));
    var annual = U.toNumber(U.getField(r.rec, 'annual_current'));
    var total = U.toNumber(U.getField(r.rec, 'printed_term_total'));
    if (annual !== null) lines.push('Annual: ' + U.fmtMoney(annual));
    if (total !== null) lines.push('Term total: ' + U.fmtMoney(total));
    return lines;
  }

  // ------------------------------------------------------------------ render
  /* Outer guard: the frame also catches, but a widget must never throw on odd data. */
  function render(body, cfg, ctx) {
    cfg = cfg || {}; ctx = ctx || {};
    try {
      renderInner(body, cfg, ctx);
    } catch (e) {
      U.clear(body);
      body.appendChild(el('div', { class: 'empty', text: 'Could not draw the timeline: ' + (e && e.message ? e.message : String(e)) }));
      if (window.console) console.error('gantt widget', e);
    }
  }

  function renderInner(body, cfg, ctx) {
    ensureStyle();

    var dataset = strOr(cfg.dataset, 'matrix.agreements');
    var startField = strOr(cfg.start_field, 'term_start');
    var endField = strOr(cfg.end_field, 'term_end');
    var labelField = strOr(cfg.label_field, 'agreement_id');
    var sublabelField = strOr(cfg.sublabel_field, 'instrument_type');
    var statusField = strOr(cfg.status_field, 'status');
    var labelStatus = strOr(cfg.label_status, 'Executed').trim().toLowerCase();
    var openDays = Math.max(1, Math.round(numOr(cfg.open_ended_days, 365)));
    var sortBy = strOr(cfg.sort, 'start').toLowerCase();
    var maxRows = Math.max(1, Math.round(numOr(cfg.max_rows, 30)));
    var labelWidth = Math.max(60, Math.round(numOr(cfg.label_width, 220)));
    var userClasses = (cfg.status_classes && typeof cfg.status_classes === 'object' && !Array.isArray(cfg.status_classes)) ? cfg.status_classes : {};
    var classMap = Object.assign({}, DEFAULT_CLASSES, userClasses);

    var q = normalizeQuery(cfg.query);

    // empty state: a required URL param ("optional": false) is not set
    if (missingRequiredParam(q, ctx.params)) {
      body.appendChild(el('div', { class: 'empty', text: noParamText(cfg) }));
      return;
    }
    // empty state: an optional URL param is not set
    var missing = missingParam(q, ctx);
    if (missing) {
      body.appendChild(el('div', { class: 'empty', text: 'No ' + missing + ' selected. Pick one to see its agreement timeline.' }));
      return;
    }

    var recs = [];
    try {
      recs = SAM.query(dataset, q, ctx, { noLimit: true }) || [];
    } catch (e) {
      body.appendChild(el('div', { class: 'empty', text: 'Could not read ' + dataset + ': ' + (e && e.message ? e.message : 'unknown error') }));
      return;
    }

    var paramName = null;
    (Array.isArray(q.where) ? q.where : []).forEach(function (w) { if (w && w.op === 'param' && !paramName) paramName = w.param || w.field; });
    var paramValue = paramName ? (ctx.params || {})[paramName] : null;
    var forWhom = U.isBlank(paramValue) ? '' : ' for ' + paramValue;

    if (!recs.length) {
      body.appendChild(el('div', { class: 'empty', text: 'No agreements found' + forWhom + '.' }));
      return;
    }

    // build rows
    var today = U.todayDate();
    var todayT = today.getTime();
    var rows = [];
    var skipped = 0;
    recs.forEach(function (r) {
      if (!r || typeof r !== 'object') { skipped++; return; }
      var start = U.parseISO(U.getField(r, startField));
      var end = U.parseISO(U.getField(r, endField));
      if (!start) { skipped++; return; }
      var open = false;
      if (!end) {
        open = true;
        end = U.addDays(today, openDays);
        if (end.getTime() < start.getTime()) end = U.addDays(start, openDays);
      } else if (end.getTime() < start.getTime()) {
        var tmp = start; start = end; end = tmp;
      }
      var status = U.getField(r, statusField);
      var statusLabel = U.isBlank(status) ? '(no status)' : U.text(status);
      var months = null, days = null;
      var tm = U.toNumber(U.getField(r, 'term_months'));
      if (tm !== null && tm > 0) months = Math.round(tm * 10) / 10;
      else if (!open) {
        months = Math.round((end.getTime() - start.getTime()) / MS / 30.4375);
        if (months <= 0) {
          // shorter than about two weeks: say it in days instead of "0 months"
          months = null;
          days = Math.max(1, Math.round((end.getTime() - start.getTime()) / MS));
        }
      }
      var label = U.text(U.getField(r, labelField));
      if (!label) label = U.text(r.title) || U.text(r.name) || '(untitled)';
      rows.push({
        rec: r, start: start, end: end, open: open,
        status: status, statusLabel: statusLabel, cls: classFor(status, classMap),
        isHighlight: U.text(status).trim().toLowerCase() === labelStatus,
        label: label, sub: U.text(U.getField(r, sublabelField)), months: months, days: days,
        muted: r.ann_handled === 'Yes'
      });
    });

    if (!rows.length) {
      body.appendChild(el('div', { class: 'empty', text: 'No agreements with a ' + startField + ' date' + forWhom + '.' }));
      return;
    }

    // sort
    var statusOrder = Object.keys(classMap).map(function (k) { return String(k).toLowerCase(); });
    function rank(st) { var i = statusOrder.indexOf(U.text(st).toLowerCase()); return i < 0 ? 999 : i; }
    rows.sort(function (a, b) {
      var c = 0;
      if (sortBy === 'end') c = a.end.getTime() - b.end.getTime();
      else if (sortBy === 'status') c = rank(a.status) - rank(b.status);
      if (c === 0) c = a.start.getTime() - b.start.getTime();
      if (c === 0) c = a.end.getTime() - b.end.getTime();
      if (c === 0) c = U.cmpVals(a.label, b.label);
      return c;
    });
    var total = rows.length;
    if (rows.length > maxRows) rows = rows.slice(0, maxRows);

    // time window: min start to max end, include today, pad 5%
    var minT = Infinity, maxT = -Infinity;
    rows.forEach(function (r) {
      if (r.start.getTime() < minT) minT = r.start.getTime();
      if (r.end.getTime() > maxT) maxT = r.end.getTime();
    });
    if (todayT < minT) minT = todayT;
    if (todayT > maxT) maxT = todayT;
    if (maxT - minT < MS * 30) { minT -= MS * 180; maxT += MS * 180; }
    var pad = (maxT - minT) * 0.05;
    var winStart = minT - pad, winEnd = maxT + pad;
    var winSpan = winEnd - winStart;
    function pct(t) { return Math.max(0, Math.min(100, (t - winStart) / winSpan * 100)); }

    // ticks: yearly if the span is over 3 years, else quarterly
    var spanYears = winSpan / (MS * 365.25);
    var yearly = spanYears > 3;
    var yearStep = yearly ? Math.max(1, Math.ceil(spanYears / 12)) : 1;
    var ticks = [];
    var d0 = new Date(winStart);
    var cur = yearly ? new Date(d0.getFullYear(), 0, 1) : new Date(d0.getFullYear(), Math.floor(d0.getMonth() / 3) * 3, 1);
    var guard = 0;
    while (cur.getTime() <= winEnd && guard < 400) {
      if (cur.getTime() >= winStart) ticks.push(new Date(cur.getTime()));
      cur = yearly ? new Date(cur.getFullYear() + yearStep, 0, 1) : new Date(cur.getFullYear(), cur.getMonth() + 3, 1);
      guard++;
    }

    // container
    var wrap = el('div', { class: 'gantt-root' });
    wrap.style.setProperty('--gantt-lw', labelWidth + 'px');

    // legend (statuses present, plus the open-ended style when used)
    var present = [], seen = {}, anyOpen = false;
    rows.forEach(function (r) {
      if (r.open) anyOpen = true;
      var key = U.text(r.status).trim().toLowerCase() || '(no status)';
      if (!seen[key]) { seen[key] = 1; present.push({ label: r.statusLabel, cls: r.cls }); }
    });
    var legend = el('div', { class: 'legend' });
    present.forEach(function (p) { legend.appendChild(el('span', { class: 'key' }, [el('span', { class: 'sw ' + p.cls }), p.label])); });
    if (anyOpen) legend.appendChild(el('span', { class: 'key' }, [el('span', { class: 'sw gantt-sw-open' }), 'no end date (drawn to today + ' + openDays + 'd)']));
    wrap.appendChild(legend);

    // axis
    var axis = el('div', { class: 'gantt-axis' });
    ticks.forEach(function (t) {
      var tick = el('div', { class: 'gantt-tick', style: { left: pct(t.getTime()) + '%' }, dataset: { t: String(t.getTime()) } });
      if (yearly) tick.appendChild(el('b', { text: String(t.getFullYear()) }));
      else if (t.getMonth() === 0) tick.appendChild(el('b', { text: U.monthLabel(U.monthKey(t)) }));
      else tick.textContent = U.monthLabel(U.monthKey(t));
      axis.appendChild(tick);
    });
    axis.appendChild(el('span', { class: 'gantt-todaytag', style: { left: pct(todayT) + '%' }, dataset: { t: String(todayT) }, text: 'today' }));
    wrap.appendChild(axis);

    // rows with a grid layer behind them
    var rowsBox = el('div', { class: 'gantt-rows' });
    var grid = el('div', { class: 'gantt-gridlayer' });
    ticks.forEach(function (t) { grid.appendChild(el('div', { class: 'gantt-vline', style: { left: pct(t.getTime()) + '%' }, dataset: { t: String(t.getTime()) } })); });
    grid.appendChild(el('div', { class: 'gantt-vline gantt-today', style: { left: pct(todayT) + '%' }, dataset: { t: String(todayT) }, title: 'Today, ' + U.fmtDate(today, true) }));
    rowsBox.appendChild(grid);

    rows.forEach(function (r) {
      var left = pct(r.start.getTime()), right = pct(r.end.getTime());
      var width = Math.max(right - left, 0.4);
      var aria = r.label + (r.sub ? ', ' + r.sub : '') + ', ' + r.statusLabel + ', ' + U.fmtDate(r.start, true) + ' to ' + (r.open ? 'open' : U.fmtDate(r.end, true));
      var openRec = function () {
        if (typeof ctx.openRecord === 'function') ctx.openRecord(r.rec, { dataset: dataset, asOf: recAsOf(r.rec, dataset), title: r.label });
      };
      var bar = el('div', {
        class: 'gantt-bar ' + r.cls + (r.open ? ' gantt-open' : ''),
        tabindex: 0, role: 'button', 'aria-label': aria,
        style: { left: left + '%', width: width + '%' },
        dataset: { t0: String(r.start.getTime()), t1: String(r.end.getTime()) },
        onclick: openRec,
        onkeydown: function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openRec(); } }
      });
      U.bindTip(bar, function () { return { title: r.label, lines: tipLines(r) }; });
      var track = el('div', { class: 'gantt-track' }, [bar]);
      if (r.isHighlight) {
        var dl = el('span', { class: 'gantt-dlabel', text: r.open ? 'open' : U.fmtDate(r.end, true), dataset: { t0: String(r.start.getTime()), t1: String(r.end.getTime()) } });
        if (right > 82) dl.style.right = (100 - left + 0.8) + '%';
        else dl.style.left = (right + 0.8) + '%';
        track.appendChild(dl);
      }
      var lab = el('div', { class: 'gantt-label', title: r.label + (r.sub ? ', ' + r.sub : ''), onclick: openRec }, [
        el('b', { text: r.label }),
        r.sub ? el('span', { class: 'gantt-sub', text: r.sub }) : null
      ]);
      rowsBox.appendChild(el('div', { class: 'gantt-row' + (r.muted ? ' gantt-muted' : '') }, [lab, track]));
    });
    wrap.appendChild(rowsBox);

    // notes
    var notes = [];
    if (total > rows.length) notes.push('Showing ' + rows.length + ' of ' + total + ' agreements. Raise max_rows to see more.');
    if (skipped) notes.push(skipped + ' record' + (skipped === 1 ? '' : 's') + ' without a ' + startField + ' date not shown.');
    if (notes.length) wrap.appendChild(el('div', { class: 'gantt-note', text: notes.join(' ') }));

    body.appendChild(wrap);
    pixelLayout(wrap, winStart, winSpan);
  }

  /* Pixel style only (html[data-style="pixel"]): whole-pixel positions computed from the track width instead of
     percentages, ticks 4px right of their gridline (the last one ends 4px left of it), the today tag starting on the
     today line, end labels past the bar end unless they do not fit. Recomputed on resize. */
  function pixelLayout(wrap, winStart, winSpan) {
    if (!window.ResizeObserver) return;
    function layout() {
      if (!SAM.style || !SAM.style.isPixel() || !wrap.isConnected) return;
      var track = wrap.querySelector('.gantt-track');
      var W = track ? track.clientWidth : 0;
      if (!W) return;
      function X(t) { return Math.round(Math.max(0, Math.min(1, (t - winStart) / winSpan)) * W); }
      var ticks = wrap.querySelectorAll('.gantt-tick');
      for (var i = 0; i < ticks.length; i++) {
        var tk = ticks[i], x = X(+tk.dataset.t) + 4;
        if (i === ticks.length - 1 && i > 0 && x + tk.offsetWidth > W) x = X(+tk.dataset.t) - 4 - tk.offsetWidth;
        tk.style.left = Math.max(0, x) + 'px';
      }
      var tag = wrap.querySelector('.gantt-todaytag');
      if (tag) { var tx = X(+tag.dataset.t); if (tx + tag.offsetWidth > W) tx = W - tag.offsetWidth; tag.style.left = tx + 'px'; }
      var vl = wrap.querySelectorAll('.gantt-vline');
      for (var j = 0; j < vl.length; j++) {
        var vx = X(+vl[j].dataset.t);
        vl[j].style.left = (vl[j].classList.contains('gantt-today') ? vx - 1 : vx) + 'px';
      }
      var bars = wrap.querySelectorAll('.gantt-bar');
      for (var k = 0; k < bars.length; k++) {
        var b = bars[k], a = X(+b.dataset.t0), e = X(+b.dataset.t1);
        b.style.left = a + 'px'; b.style.width = Math.max(2, e - a) + 'px';
      }
      var dls = wrap.querySelectorAll('.gantt-dlabel');
      for (var m = 0; m < dls.length; m++) {
        var d = dls[m], s0 = X(+d.dataset.t0), e0 = X(+d.dataset.t1), w = d.offsetWidth, lx = e0 + (d.textContent === 'open' ? 12 : 6); // clear of the open-end marker
        if (lx + w > W) lx = Math.max(0, s0 - 6 - w);
        d.style.right = 'auto'; d.style.left = lx + 'px';
      }
    }
    var ro = new ResizeObserver(function () { layout(); });
    ro.observe(wrap);
  }

  // ------------------------------------------------------------------ register
  SAM.widgets.register('gantt', {
    label: 'Agreement timeline (gantt)',
    description: 'One bar per agreement from term start to term end, colored by status, with today marked.',
    help: 'Gantt fields: "dataset" (default "matrix.agreements"); "query" (object {"where": [{"field": "vendor", "op": "param", "param": "vendor"}]}; use the object form, not a bare array, so the frame CSV download applies the same filter as the chart; an unset param shows an empty state: "no_param_text" when the clause has "optional": false, default "No title selected. Pick one in the box above."); ' +
      '"start_field" (default "term_start"); "end_field" (default "term_end"); "label_field" (default "agreement_id", bold label left of the track); "sublabel_field" (default "instrument_type"); ' +
      '"status_field" (default "status"); "status_classes" (map from status value to a class c1..c8, cother, s-good, s-warning, s-serious, s-critical or s-neutral; default {"Executed": "c1", "Expired": "cother", "Superseded": "cother", "Quoted": "c2", "Proposed": "c4", "Declined": "s-neutral"}); ' +
      '"label_status" (default "Executed": rows with this status get a direct end-date label at the bar end); "open_ended_days" (default 365: records with a start but no end are drawn to today plus this many days with a dashed right edge); ' +
      '"sort": "start" | "end" | "status" (default "start"; status follows the order of status_classes); "max_rows" (default 30); "label_width" (default 220, pixels). ' +
      'Tooltips show type, status, start to end, term months (term_months field or computed) and annual_current / printed_term_total when present. Click a bar or label to open the record.',
    defaults: {
      title: 'Agreement timeline',
      width: 12,
      dataset: 'matrix.agreements',
      query: { where: [{ field: 'vendor', op: 'param', param: 'vendor' }] },
      start_field: 'term_start',
      end_field: 'term_end',
      label_field: 'agreement_id',
      sublabel_field: 'instrument_type',
      status_field: 'status',
      status_classes: { 'Executed': 'c1', 'Expired': 'cother', 'Superseded': 'cother', 'Quoted': 'c2', 'Proposed': 'c4', 'Declined': 's-neutral' },
      open_ended_days: 365,
      sort: 'start',
      max_rows: 30,
      label_width: 220
    },
    tableView: false,
    render: render
  });
})();
