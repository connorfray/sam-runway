/* SAM Runway widget: calendar.
   A month grid of dated records (renewals, notice deadlines, next actions). Each day lists pills colored by
   date status; clicking a pill opens the record drawer, clicking the day number or "+n more" opens a modal
   listing everything on that day. Prev / Next shift the start month and the shift survives rerenders.
   Plain ES2015 browser JavaScript, no build step. Registers type "calendar". */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  // ------------------------------------------------------------------ styles (appended once)
  var STYLE_ID = 'cal-widget-style';
  var CSS = [
    '.cal-wrap { display: flex; flex-direction: column; gap: 10px; min-width: 0; }',
    '.cal-bar { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }',
    '.cal-bar .cal-range { font-weight: 600; font-size: 12.5px; margin-left: 4px; }',
    '.cal-bar .cal-sp { flex: 1; }',
    '.cal-months { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 14px; }',
    '.cal-month { min-width: 0; }',
    '.cal-mhead { display: flex; align-items: baseline; gap: 8px; margin-bottom: 6px; font-weight: 650; font-size: 13px; }',
    '.cal-mhead .cal-count { color: var(--text-muted); font-weight: 400; font-size: 11.5px; }',
    '.cal-grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 2px; }',
    '.cal-grid.cal-5 { grid-template-columns: repeat(5, minmax(0, 1fr)); }',
    '.cal-dow { font-size: 10.5px; color: var(--text-muted); text-align: center; padding: 2px 0; letter-spacing: 0.02em; }',
    '.cal-day { min-height: 64px; border: 1px solid var(--grid); border-radius: 6px; padding: 3px 4px 4px; background: var(--surface-1); display: flex; flex-direction: column; gap: 2px; min-width: 0; }',
    '.cal-day.cal-wkend { background: var(--surface-2); }',
    '.cal-day.cal-out { opacity: 0.45; }',
    '.cal-day.cal-today { outline: 2px solid var(--focus); outline-offset: -1px; }',
    '.cal-num { font-size: 11px; color: var(--text-secondary); font-variant-numeric: tabular-nums; align-self: flex-end; line-height: 1.3; }',
    'button.cal-num { border: 0; background: transparent; padding: 0 4px; margin: 0; cursor: pointer; color: var(--text-primary); font-weight: 600; border-radius: 4px; }',
    'button.cal-num:hover { background: var(--surface-2); }',
    '.cal-pill { display: flex; align-items: center; gap: 4px; font-size: 11px; line-height: 1.5; padding: 0 4px; border-radius: 4px; border: 1px solid var(--grid); background: var(--surface-1); cursor: pointer; min-width: 0; }',
    '.cal-pill:hover, .cal-pill:focus { background: var(--surface-2); outline: none; }',
    '.cal-pill:focus-visible { outline: 2px solid var(--focus); outline-offset: 1px; }',
    '.cal-done { opacity: 0.55; }',
    '.cal-dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; flex: none; background: var(--status-neutral); }',
    '.cal-txt { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }',
    '.cal-more { border: 0; background: transparent; margin: 0; cursor: pointer; font-size: 10.5px; color: var(--text-secondary); padding: 0 4px; border-radius: 4px; text-align: left; }',
    '.cal-more:hover, .cal-more:focus { background: var(--surface-2); color: var(--text-primary); }',
    '.cal-legend .sw { border-radius: 50%; }',
    '.cal-daylist .item .when .cal-dot { margin-right: 5px; vertical-align: 1px; }',
    '@media (max-width: 720px) { .cal-months { grid-template-columns: 1fr; } .cal-day { min-height: 48px; } }'
  ].join('\n');

  function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var st = document.createElement('style');
    st.id = STYLE_ID;
    st.textContent = CSS;
    (document.head || document.body).appendChild(st);
  }

  // ------------------------------------------------------------------ constants
  var MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  var DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  var STATUS_CLASS = { confirm: 's-serious', overdue: 's-critical', today: 's-warning', soon: 's-warning', near: 's-good', later: 's-neutral' };
  var LEGEND = [
    { cls: 's-critical', statuses: ['overdue'], label: 'past at last update' },
    { cls: 's-serious', statuses: ['confirm'], label: 'passed, confirm outcome' },
    { cls: 's-warning', statuses: ['today', 'soon'], label: 'today or soon' },
    { cls: 's-good', statuses: ['near'], label: 'upcoming' },
    { cls: 's-neutral', statuses: ['later'], label: 'later' }
  ];

  // Month shift per widget id, kept across rerenders (route change, filter change, refresh).
  var offsets = {};

  // ------------------------------------------------------------------ small helpers
  function stateKey(cfg) { return String(cfg.id || cfg.title || 'calendar'); }
  function clampInt(v, def, min, max) {
    var n = parseInt(v, 10);
    if (isNaN(n)) n = def;
    if (n < min) n = min;
    if (n > max) n = max;
    return n;
  }
  function monthStart(d) { return new Date(d.getFullYear(), d.getMonth(), 1); }
  function shiftMonths(d, n) { return new Date(d.getFullYear(), d.getMonth() + n, 1); }
  function sameMonth(a, b) { return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth(); }
  function monthTitle(d) { return MONTH_NAMES[d.getMonth()] + ' ' + d.getFullYear(); }

  function baseStart(cfg) {
    var today = U.todayDate();
    var s = cfg.start || 'this_month';
    if (s === 'today_minus_1') return shiftMonths(monthStart(today), -1);
    if (s === 'this_month') return monthStart(today);
    var d = U.parseISO(s);
    return d ? monthStart(d) : monthStart(today);
  }

  function labelOf(rec, field) {
    var v = U.getField(rec, field);
    if (U.isBlank(v)) v = rec.title || rec.name || rec.label || rec.vendor;
    if (Array.isArray(v)) v = v.join(', ');
    return U.isBlank(v) ? '(untitled)' : String(v);
  }
  function subOf(rec, field) {
    var v = U.getField(rec, field);
    if (Array.isArray(v)) v = v.join(', ');
    return U.text(v);
  }
  function truncate(s, n) {
    s = String(s);
    if (s.length <= n) return s;
    return s.slice(0, n - 1).replace(/\s+$/, '') + String.fromCharCode(8230);
  }
  function plural(n, word) { return n + ' ' + word + (n === 1 ? '' : 's'); }

  // ------------------------------------------------------------------ render
  function render(body, cfg, ctx) {
    ensureStyle();
    cfg = cfg || {};
    ctx = ctx || {};
    var dataset = U.isBlank(cfg.dataset) ? 'events' : String(cfg.dataset);
    var dateField = cfg.date_field || 'date';
    var labelField = cfg.label_field || 'label';
    var subField = cfg.sublabel_field || 'vendor';
    var months = clampInt(cfg.months, 2, 1, 6);
    var maxPerDay = clampInt(cfg.max_per_day, 3, 1, 50);
    var hideHandled = cfg.hide_handled !== false;
    var weekends = cfg.weekends !== false;
    var key = stateKey(cfg);
    if (typeof offsets[key] !== 'number') offsets[key] = 0;

    // records
    var records = [];
    var loadError = null;
    try {
      records = SAM.query(dataset, cfg.query, ctx, { noLimit: true });
    } catch (e) {
      records = [];
      loadError = (e && e.message) ? e.message : String(e);
    }
    if (!Array.isArray(records)) records = [];
    records = records.filter(function (r) { return r && typeof r === 'object'; });   // U.getField throws on primitives
    var rawCount = records.length;
    if (hideHandled) records = records.filter(function (r) { return r.ann_handled !== 'Yes'; });

    var src = SAM.sourceFor(dataset);
    var srcAsOf = (src && src.as_of) ? src.as_of : null;
    function asOfFor(rec) { return (rec && !U.isBlank(rec.as_of)) ? rec.as_of : srcAsOf; }
    function openRec(rec, asOf) {
      var fn = (typeof ctx.openRecord === 'function') ? ctx.openRecord : SAM.openRecord;
      if (typeof fn === 'function') fn(rec, { dataset: dataset, asOf: asOf });
    }

    // index records by day
    var byDay = {};
    var dated = 0;
    records.forEach(function (r) {
      if (!r) return;
      var d = U.parseISO(U.getField(r, dateField));
      if (!d) return;
      var iso = U.isoOf(d);
      if (!byDay[iso]) byDay[iso] = [];
      byDay[iso].push(r);
      dated++;
    });

    var first = shiftMonths(baseStart(cfg), offsets[key]);
    var last = shiftMonths(first, months - 1);
    var rangeEnd = shiftMonths(last, 1);          // first day after the visible range
    var today = U.todayDate();
    var todayIso = U.isoOf(today);

    var statusesPresent = {};
    var shown = 0;

    var wrap = el('div', { class: 'cal-wrap' });
    body.appendChild(wrap);

    // toolbar
    function rerender() { U.clear(body); render(body, cfg, ctx); }
    function shift(n) { offsets[key] += n; rerender(); }
    var bar = el('div', { class: 'cal-bar' }, [
      el('button', { class: 'btn small', text: 'Prev', title: 'Earlier month', 'aria-label': 'Earlier month', onclick: function () { shift(-1); } }),
      el('button', { class: 'btn small', text: 'Next', title: 'Later month', 'aria-label': 'Later month', onclick: function () { shift(1); } }),
      el('span', { class: 'cal-range', text: months === 1 ? monthTitle(first) : monthTitle(first) + ' to ' + monthTitle(last) }),
      el('span', { class: 'cal-sp' }),
      offsets[key] !== 0 ? el('button', { class: 'btn small ghost', text: 'Reset', title: 'Back to the configured start month', onclick: function () { offsets[key] = 0; rerender(); } }) : null
    ]);
    wrap.appendChild(bar);
    if (loadError) wrap.appendChild(el('div', { class: 'werror', text: 'Could not read "' + dataset + '": ' + loadError }));

    // day modal
    function openDay(iso, recs) {
      var box = el('div', { class: 'box cal-daylist' });
      box.appendChild(el('h3', { text: U.fmtDate(iso, true) + ': ' + plural(recs.length, 'item') }));
      var list = el('div', { class: 'items' });
      recs.forEach(function (rec) {
        var asOf = asOfFor(rec);
        var st = U.dateStatus(iso, asOf);
        var label = labelOf(rec, labelField);
        var sub = subOf(rec, subField);
        var handled = rec.ann_handled === 'Yes';
        var item = el('div', { class: 'item' + (handled ? ' cal-done' : ''), tabindex: 0, role: 'button', title: label + (sub ? ' (' + sub + ')' : '') }, [
          el('div', { class: 'when' }, [
            el('span', { class: 'cal-dot ' + (STATUS_CLASS[st] || 's-neutral') }),
            el('b', { text: U.countdown(iso) })
          ]),
          el('div', { class: 'what' }, [
            el('b', { text: label }),
            sub ? el('div', { class: 'sub', text: sub }) : null
          ]),
          el('div', { class: 'amt', text: (U.STATUS_LABEL[st] || '') + (handled ? (U.STATUS_LABEL[st] ? ', handled' : 'handled') : '') })
        ]);
        function go() { SAM.closeModal(); openRec(rec, asOf); }
        item.addEventListener('click', go);
        item.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
        list.appendChild(item);
      });
      box.appendChild(list);
      box.appendChild(el('div', { class: 'mfoot' }, [
        el('button', { class: 'btn', text: 'Close', onclick: function () { SAM.closeModal(); } })
      ]));
      SAM.openModal(box);
    }

    // one pill
    function renderPill(rec, iso) {
      var asOf = asOfFor(rec);
      var st = U.dateStatus(iso, asOf);
      if (STATUS_CLASS[st]) statusesPresent[st] = true;
      shown++;
      var label = labelOf(rec, labelField);
      var sub = subOf(rec, subField);
      var handled = rec.ann_handled === 'Yes';
      var full = label + (sub ? ' (' + sub + ')' : '');
      var pill = el('div', { class: 'cal-pill' + (handled ? ' cal-done' : ''), tabindex: 0, role: 'button', title: full, 'aria-label': full }, [
        el('span', { class: 'cal-dot ' + (STATUS_CLASS[st] || 's-neutral') }),
        el('span', { class: 'cal-txt', text: truncate(label, 22) })
      ]);
      function go(e) { if (e) e.stopPropagation(); U.hideTip(); openRec(rec, asOf); }
      pill.addEventListener('click', go);
      pill.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(e); } });
      U.bindTip(pill, function () {
        var lines = [];
        if (sub) lines.push(sub);
        var when = U.fmtDate(iso, true);
        if (U.STATUS_LABEL[st]) when += ', ' + U.STATUS_LABEL[st];
        if (st !== 'today') when += ', ' + U.countdown(iso);
        lines.push(when);
        var kind = rec.kind || rec.type || rec.event_type;
        if (!U.isBlank(kind)) lines.push(String(kind));
        if (handled) lines.push('Handled (confirmed)');
        return { title: label, lines: lines };
      });
      return pill;
    }

    // one day cell
    function renderDay(d, inside) {
      var iso = U.isoOf(d);
      var dow = d.getDay();
      var covered = d >= first && d < rangeEnd;   // this date belongs to one of the rendered months
      var recs = (inside || !covered) ? (byDay[iso] || []) : [];
      var cls = 'cal-day' + (inside ? '' : ' cal-out') + (iso === todayIso ? ' cal-today' : '') + ((dow === 0 || dow === 6) ? ' cal-wkend' : '');
      var cell = el('div', { class: cls, 'aria-label': U.fmtDate(iso, true) + (recs.length ? ', ' + plural(recs.length, 'item') : '') });
      var numText = String(d.getDate());
      if (recs.length) {
        cell.appendChild(el('button', { class: 'cal-num', text: numText, title: 'List all ' + plural(recs.length, 'item') + ' on ' + U.fmtDate(iso, true), onclick: function () { openDay(iso, recs); } }));
      } else {
        cell.appendChild(el('span', { class: 'cal-num', text: numText }));
      }
      var limit = recs.length > maxPerDay ? maxPerDay : recs.length;
      for (var i = 0; i < limit; i++) cell.appendChild(renderPill(recs[i], iso));
      if (recs.length > limit) {
        cell.appendChild(el('button', { class: 'cal-more', text: '+' + (recs.length - limit) + ' more', title: 'List all ' + plural(recs.length, 'item') + ' on ' + U.fmtDate(iso, true), onclick: function () { openDay(iso, recs); } }));
      }
      return cell;
    }

    // one month
    function renderMonth(md) {
      var box = el('div', { class: 'cal-month' });
      var mEnd = shiftMonths(md, 1);
      var inMonth = 0;
      Object.keys(byDay).forEach(function (iso) {
        var d = U.parseISO(iso);
        if (d && d >= md && d < mEnd) inMonth += byDay[iso].length;
      });
      box.appendChild(el('div', { class: 'cal-mhead' }, [
        el('span', { text: monthTitle(md) }),
        el('span', { class: 'cal-count', text: inMonth ? plural(inMonth, 'item') : 'nothing scheduled' })
      ]));
      var grid = el('div', { class: 'cal-grid' + (weekends ? '' : ' cal-5'), 'aria-label': monthTitle(md) });
      DOW.forEach(function (name, i) {
        if (!weekends && (i === 0 || i === 6)) return;
        grid.appendChild(el('div', { class: 'cal-dow', text: name }));
      });
      var lead = md.getDay();                                                   // weekday of the 1st
      var daysIn = new Date(md.getFullYear(), md.getMonth() + 1, 0).getDate();   // days in this month
      var cells = Math.ceil((lead + daysIn) / 7) * 7;
      for (var i = 0; i < cells; i++) {
        var d = new Date(md.getFullYear(), md.getMonth(), 1 - lead + i);         // day overflow handled by Date, no DST drift
        var dow = d.getDay();
        if (!weekends && (dow === 0 || dow === 6)) continue;
        grid.appendChild(renderDay(d, sameMonth(d, md)));
      }
      box.appendChild(grid);
      return box;
    }

    var monthsBox = el('div', { class: 'cal-months' });
    for (var m = 0; m < months; m++) monthsBox.appendChild(renderMonth(shiftMonths(first, m)));
    wrap.appendChild(monthsBox);

    // legend of the status colors actually on screen
    var keys = LEGEND.filter(function (L) { return L.statuses.some(function (s) { return statusesPresent[s]; }); });
    if (keys.length) {
      var legend = el('div', { class: 'legend cal-legend', 'aria-label': 'Status colors' });
      keys.forEach(function (L) {
        legend.appendChild(el('div', { class: 'key' }, [el('span', { class: 'sw ' + L.cls }), L.label]));
      });
      wrap.appendChild(legend);
    }

    // empty states (the grid above still renders)
    if (!shown) {
      var msg;
      if (loadError) msg = 'Nothing to place on the calendar.';
      else if (!records.length) msg = rawCount ? 'Every record in "' + dataset + '" is already handled. Set "hide_handled": false to show them.' : 'No records in "' + dataset + '".';
      else if (!dated) msg = 'None of the ' + plural(records.length, 'record') + ' carries a date in "' + dateField + '".';
      else msg = 'Nothing dated in these months. Use Prev and Next to move, or Reset.';
      wrap.appendChild(el('div', { class: 'empty', text: msg }));
    }
  }

  // ------------------------------------------------------------------ registration
  // index.html loads widget files before app.js (which creates SAM.widgets), so registration is deferred
  // to DOMContentLoaded when the registry is not there yet. app.js runs synchronously before that event.
  var IMPL = {
    label: 'Calendar',
    description: 'Month grid of dated records with status-colored pills. Click a pill for the record, a day number for everything that day.',
    help: 'Calendar fields: "dataset" (default "events"), "query" (where, any, sort, derive; limit is ignored so every record is placed), ' +
      '"date_field" (default "date", the field that puts a record on the grid), "label_field" (default "label", pill text, falls back to title, name, label, vendor), ' +
      '"sublabel_field" (default "vendor", shown in tooltips and in the day list), "months" (default 2, 1 to 6), ' +
      '"start": "this_month" (default) | "today_minus_1" (the month before the current one) | an ISO date such as "2026-01-01", ' +
      '"max_per_day" (default 3, extra records collapse into a "+n more" pill), "hide_handled" (default true, hides records with ann_handled = Yes; false shows them muted), ' +
      '"weekends" (default true, false hides the Saturday and Sunday columns). Prev and Next shift the start month for this widget id until the page reloads. ' +
      'Pill colors use the date status against the source as-of date (or the record\'s own as_of field): critical = past at last update, serious = passed, confirm, warning = today or soon, good = upcoming, neutral = later.',
    defaults: {
      title: 'Calendar', width: 12, dataset: 'events', query: {},
      date_field: 'date', label_field: 'label', sublabel_field: 'vendor',
      months: 2, start: 'this_month', max_per_day: 3, hide_handled: true, weekends: true
    },
    tableView: false,
    render: render
  };

  function register() {
    var S = window.SAM;
    if (!S || !S.widgets || typeof S.widgets.register !== 'function') return false;
    S.widgets.register('calendar', IMPL);
    return true;
  }

  if (!register()) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
    else setTimeout(register, 0);
  }
})();
