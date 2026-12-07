/* SAM Runway widget: runway (deadline runway timeline).
   One row per dated record inside a day window around today. A future date draws a bar from today out to the
   date; a past date draws a bar from the date back to today. Bars are colored by U.dateStatus relative to the
   source's as-of date, so a date that passed after the source was last updated reads "passed, confirm outcome"
   rather than "missed". Uses the .runway classes from styles.css (axis, gridlayer, rows, rrow, rlabel, track,
   bar, dlabel) plus a few rw- prefixed helpers defined below.
   Plain browser JavaScript (ES2015 level), no build step. index.html loads widget files before app.js (which
   creates SAM.widgets), so registration is deferred when the registry is not there yet. */
(function () {
  'use strict';
  var SAM = window.SAM = window.SAM || {};
  var U = SAM.util, el = U.el;

  var MS = 86400000;
  var TYPE = 'runway';

  // ------------------------------------------------------------------ styles only this widget needs
  var STYLE_ID = 'rw-widget-style';
  function ensureStyle() {
    if (!document.head || document.getElementById(STYLE_ID)) return;
    var css = '' +
      '.runway.rw-root .axis { height: 32px; }\n' +
      '.runway.rw-root .axis .tick.rw-first { transform: none; }\n' +
      '.runway.rw-root .axis .tick.rw-last { transform: translateX(-100%); }\n' +
      '.runway.rw-root .rrow:hover { background: var(--surface-2); }\n' +
      '.runway.rw-root .rrow.rw-handled { opacity: 0.5; }\n' +
      '.runway.rw-root .rlabel .rw-sub { color: var(--text-muted); }\n' +
      '.runway.rw-root .dlabel.rw-rt { text-align: right; }\n' +
      '.rw-more { color: var(--text-muted); font-size: 11.5px; margin-top: 6px; }\n';
    var node = document.createElement('style');
    node.id = STYLE_ID;
    node.appendChild(document.createTextNode(css));
    document.head.appendChild(node);
  }

  // ------------------------------------------------------------------ status mapping
  /* Status (from U.dateStatus) to a status background class. Colors only through these classes. */
  var STATUS_CLASS = {
    confirm: 's-serious',
    overdue: 's-critical',
    today: 's-warning',
    soon: 's-warning',
    near: 's-good',
    later: 's-neutral',
    none: 's-neutral'
  };

  /* Legend groups: today and soon share one swatch. */
  var LEGEND_ORDER = ['confirm', 'overdue', 'soon', 'near', 'later'];
  function legendGroup(status) {
    if (status === 'today' || status === 'soon') return 'soon';
    if (status === 'confirm' || status === 'overdue' || status === 'near') return status;
    return 'later';
  }
  function legendLabel(group, soonDays, nearDays) {
    switch (group) {
      case 'confirm': return 'passed, confirm outcome';
      case 'overdue': return 'past at last update';
      case 'soon': return 'due within ' + soonDays + ' days';
      case 'near': return 'due in ' + (soonDays + 1) + ' to ' + nearDays + ' days';
      default: return 'later';
    }
  }

  // ------------------------------------------------------------------ small helpers
  function numOr(v, fallback) {
    var n = U.toNumber(v);
    return n === null ? fallback : n;
  }

  function firstText(rec, fields) {
    for (var i = 0; i < fields.length; i++) {
      if (!fields[i]) continue;
      var v = U.getField(rec, fields[i]);
      if (U.isBlank(v)) continue;
      if (Array.isArray(v)) return U.text(v.join(', '));
      if (typeof v === 'object') continue;
      return U.text(v);
    }
    return '';
  }

  function plural(n, word) { return n + ' ' + word + (n === 1 ? '' : 's'); }

  function emptyMsg(body, msg) {
    body.appendChild(el('div', { class: 'empty', text: msg }));
  }

  // ------------------------------------------------------------------ render
  function render(body, cfg, ctx) {
    cfg = cfg || {};
    ctx = ctx || {};
    try {
      renderInner(body, cfg, ctx);
    } catch (e) {
      U.clear(body);
      emptyMsg(body, 'Could not draw the runway: ' + (e && e.message ? e.message : String(e)));
      if (window.console) console.error('runway widget', e);
    }
  }

  function renderInner(body, cfg, ctx) {
    ensureStyle();
    var th = SAM.cfg().thresholds || {};
    var soonDays = Math.round(numOr(th.soon_days, 30));
    var nearDays = Math.round(numOr(th.near_days, 90));

    // ---- config
    var dsName = cfg.dataset || 'events';
    var dateField = cfg.date_field || 'date';
    var labelField = cfg.label_field || 'label';
    var subFields = cfg.sublabel_field ? [cfg.sublabel_field] : ['entity_name', 'vendor'];
    var typeField = cfg.type_field || 'type';
    var amountField = cfg.amount_field || 'amount';
    var maxRows = Math.max(1, Math.round(numOr(cfg.max_rows, 40)));
    var hideHandled = cfg.hide_handled !== false;
    var labelWidth = Math.max(60, Math.round(numOr(cfg.label_width, 190)));
    var win = Array.isArray(cfg.window) ? cfg.window : [];
    var minDays = Math.round(numOr(win[0], -30));
    var maxDays = Math.round(numOr(win[1], numOr(th.runway_days, 120)));
    if (maxDays <= minDays) maxDays = minDays + 30;
    var span = maxDays - minDays;

    // ---- data
    var records = [];
    try { records = SAM.query(dsName, cfg.query, ctx, { noLimit: true }) || []; } catch (e) { records = []; }
    if (!records.length) {
      var hasAny = SAM.dataset(dsName).length > 0;
      emptyMsg(body, hasAny ? 'Nothing in "' + dsName + '" matches the current filters.' : 'Dataset "' + dsName + '" has no records.');
      return;
    }

    var src = SAM.sourceFor(dsName);
    var srcAsOf = (src && src.as_of) ? src.as_of : null;
    var today = U.todayDate();

    var all = [];
    var hiddenHandled = 0;
    records.forEach(function (rec) {
      if (!rec || typeof rec !== 'object') return;
      var iso = U.getField(rec, dateField);
      var d = U.parseISO(iso);
      if (!d) return;
      var days = Math.round((d - today) / MS);
      if (days < minDays || days > maxDays) return;
      var handled = rec.ann_handled === 'Yes';
      if (handled && hideHandled) { hiddenHandled += 1; return; }
      var ownAsOf = U.getField(rec, 'as_of');
      var asOf = (ownAsOf && U.parseISO(ownAsOf)) ? ownAsOf : srcAsOf;
      var status = U.dateStatus(iso, asOf);
      all.push({ rec: rec, iso: iso, date: d, days: days, asOf: asOf, status: status, handled: handled });
    });
    all.sort(function (a, b) { return a.date - b.date; });

    var windowText = U.fmtDate(U.addDays(today, minDays)) + ' to ' + U.fmtDate(U.addDays(today, maxDays));
    if (!all.length) {
      var msg = 'Nothing dated between ' + windowText + '.';
      if (hiddenHandled) msg += ' ' + plural(hiddenHandled, 'handled item') + ' hidden.';
      emptyMsg(body, msg);
      return;
    }
    var rows = all.slice(0, maxRows);

    // ---- geometry
    function pct(days) {
      var p = (days - minDays) / span * 100;
      if (p < 0) p = 0;
      if (p > 100) p = 100;
      return p;
    }
    var todayPct = pct(0);

    var tickDays = [];
    for (var t = 0; t <= maxDays; t += 30) { if (t >= minDays) tickDays.push(t); }
    if (tickDays.indexOf(minDays) < 0) {
      // keep the window-min tick unless it would sit on top of a neighbour
      var crowded = tickDays.some(function (x) { return Math.abs(x - minDays) / span < 0.06; });
      if (!crowded) tickDays.push(minDays);
    }
    if (!tickDays.length) tickDays.push(minDays, maxDays);
    tickDays.sort(function (a, b) { return a - b; });

    var root = el('div', { class: 'runway rw-root' });
    root.style.setProperty('--lw', labelWidth + 'px');

    // ---- legend (counts over everything in the window, not just the rows shown)
    var counts = {};
    all.forEach(function (r) { var g = legendGroup(r.status); counts[g] = (counts[g] || 0) + 1; });
    var legend = el('div', { class: 'legend', 'aria-label': 'Status legend' });
    LEGEND_ORDER.forEach(function (g) {
      if (!counts[g]) return;
      legend.appendChild(el('span', { class: 'key' }, [
        el('span', { class: 'sw ' + STATUS_CLASS[g] }),
        legendLabel(g, soonDays, nearDays) + ' (' + counts[g] + ')'
      ]));
    });
    root.appendChild(legend);

    // ---- axis
    var axis = el('div', { class: 'axis' });
    tickDays.forEach(function (days) {
      var p = pct(days);
      var cls = 'tick';
      if (p <= 0.5) cls += ' rw-first';
      else if (p >= 99.5) cls += ' rw-last';
      var head = days === 0 ? 'Today' : (days > 0 ? '+' + days + 'd' : days + 'd');
      if (days === 0) cls += ' rw-zero';
      var tick = el('div', { class: cls, style: { left: p + '%' }, dataset: { days: String(days) } }, [
        el('b', { text: head }),
        U.fmtDate(U.addDays(today, days))
      ]);
      axis.appendChild(tick);
    });
    root.appendChild(axis);

    // ---- rows with gridlines behind them
    var rowsBox = el('div', { class: 'rows', role: 'list', 'aria-label': cfg.title || 'Deadline runway' });
    var gridlayer = el('div', { class: 'gridlayer' });
    tickDays.forEach(function (days) {
      if (days === 0) return;
      gridlayer.appendChild(el('div', { class: 'vline', style: { left: pct(days) + '%' }, dataset: { days: String(days) } }));
    });
    if (minDays <= 0 && maxDays >= 0) gridlayer.appendChild(el('div', { class: 'vline today', style: { left: todayPct + '%' }, dataset: { days: '0' } }));
    rowsBox.appendChild(gridlayer);

    rows.forEach(function (r) {
      var rec = r.rec;
      var label = firstText(rec, [labelField, 'title', 'name']) || '(untitled)';
      var sub = firstText(rec, subFields);
      var typ = firstText(rec, [typeField]);
      var amt = U.toNumber(U.getField(rec, amountField));
      var cls = STATUS_CLASS[r.status] || 's-neutral';
      var group = legendGroup(r.status);
      var groupLabel = legendLabel(group, soonDays, nearDays);
      var p = pct(r.days);
      var cd = U.countdown(r.iso);
      var shortDate = U.fmtDate(r.iso);
      var longDate = U.fmtDate(r.iso, true);

      var open = function () {
        if (typeof ctx.openRecord === 'function') ctx.openRecord(rec, { dataset: dsName, asOf: r.asOf });
        else if (typeof SAM.openRecord === 'function') SAM.openRecord(rec, { dataset: dsName, asOf: r.asOf });
      };

      var titleText = label + (sub ? ', ' + sub : '') + '. ' + longDate + ', ' + cd;
      var rlabel = el('div', { class: 'rlabel', title: titleText, onclick: open }, [
        el('b', { text: label }),
        sub ? el('span', { class: 'rw-sub', text: ' ' + sub }) : null
      ]);

      var aria = label + (sub ? ', ' + sub : '') + ', ' + longDate + ', ' + cd + ', ' + groupLabel + '. Press Enter for details.';
      var bar = el('div', {
        class: 'bar ' + cls + (r.days < 0 ? ' past' : ''),
        dataset: { days: String(r.days) },
        tabindex: 0,
        role: 'button',
        'aria-label': aria,
        onclick: open,
        onkeydown: function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } }
      });
      if (r.days >= 0) {
        bar.style.left = todayPct + '%';
        bar.style.width = Math.max(0, p - todayPct) + '%';
      } else {
        bar.style.left = p + '%';
        bar.style.width = Math.max(0, todayPct - p) + '%';
      }

      // pixel style: the date in its own span, shown muted after a status sprite (the standard style is unchanged)
      var pixel = !!(SAM.style && SAM.style.isPixel());
      var dlabel = el('div', { class: 'dlabel rw-' + cls, dataset: { days: String(r.days) } }, pixel
        ? [el('b', { text: cd }), el('span', { class: 'rw-dsep', text: ', ' }), el('span', { class: 'rw-ddate', text: shortDate })]
        : [el('b', { text: cd }), ', ' + shortDate]);
      if (r.days >= 0) {
        if (p > 78 && todayPct >= 15) {
          // bar runs nearly to the right edge: put the label left of the today line instead
          dlabel.classList.add('rw-rt');
          dlabel.style.right = 'calc(' + (100 - todayPct) + '% + 6px)';
        } else {
          dlabel.style.left = 'calc(' + p + '% + 6px)';
        }
      } else {
        dlabel.style.left = 'calc(' + todayPct + '% + 6px)';
      }

      U.bindTip(bar, function () {
        var lines = [];
        lines.push(longDate + ' (' + cd + ')');
        lines.push('Status: ' + groupLabel);
        if (sub) lines.push(sub);
        if (typ) lines.push('Type: ' + typ);
        if (amt !== null) lines.push('Amount: ' + U.fmtMoney(amt));
        lines.push(r.asOf ? 'Source as of ' + U.fmtDate(r.asOf, true) : 'Source as-of date unknown');
        if (r.handled) lines.push('Marked handled');
        return { title: label, lines: lines };
      });

      var track = el('div', { class: 'track' }, [bar, dlabel]);
      rowsBox.appendChild(el('div', { class: 'rrow' + (r.handled ? ' rw-handled' : ''), role: 'listitem' }, [rlabel, track]));
    });
    root.appendChild(rowsBox);
    body.appendChild(root);
    pixelLayout(root, minDays, maxDays);

    // ---- footnote
    var notes = [];
    if (all.length > rows.length) notes.push('Showing the first ' + rows.length + ' of ' + all.length + ' items in the window (' + windowText + '). Raise max_rows or narrow the window to see more.');
    if (hiddenHandled) notes.push(plural(hiddenHandled, 'handled item') + ' hidden.');
    if (notes.length) body.appendChild(el('div', { class: 'rw-more', text: notes.join(' ') }));
  }

  /* Pixel style only (html[data-style="pixel"]): whole-pixel positions instead of percentages, so bars, gridlines
     and labels start on whole pixels. 7px per day when the track is wide enough, else Math.round(days * width / span).
     Ticks sit 4px right of their gridline (the last one ends 4px left of it). A date label goes past the bar end and
     flips left of the today line (or inside the bar) only when it does not fit before the track end.
     Recomputed whenever the runway resizes. The standard style keeps the percentage layout untouched. */
  function pixelLayout(root, minDays, maxDays) {
    if (!window.ResizeObserver) return;
    var span = maxDays - minDays;
    function layout() {
      if (!SAM.style || !SAM.style.isPixel() || !root.isConnected) return;
      var track = root.querySelector('.track');
      var W = track ? track.clientWidth : 0;
      if (!W) return;
      var ppd = W >= span * 7 ? 7 : W / span;
      function X(d) { d = Math.max(minDays, Math.min(maxDays, d)); return Math.round((d - minDays) * ppd); }
      var x0 = X(0);
      var ticks = root.querySelectorAll('.axis .tick');
      for (var i = 0; i < ticks.length; i++) {
        var t = ticks[i], td = +t.dataset.days;
        var left = X(td) + 4;
        if (i === ticks.length - 1 && i > 0) left = X(td) - 4 - t.offsetWidth;
        t.style.left = Math.max(0, left) + 'px';
        t.style.visibility = '';
      }
      // narrow tracks: hide a tick that would overprint its neighbour. The first, today and last ticks are kept.
      function kept(el, idx) { return idx === 0 || idx === ticks.length - 1 || el.classList.contains('rw-zero'); }
      var shown = [];
      for (var c = 0; c < ticks.length; c++) {
        var tc = ticks[c], lc = parseFloat(tc.style.left) || 0;
        while (shown.length) {
          var pv = shown[shown.length - 1];
          if (lc >= pv.left + pv.el.offsetWidth + 8) break;
          if (kept(tc, c) && !kept(pv.el, pv.i)) { pv.el.style.visibility = 'hidden'; shown.pop(); continue; }
          tc.style.visibility = 'hidden'; tc = null; break;
        }
        if (tc) shown.push({ el: tc, left: lc, i: c });
      }
      var vl = root.querySelectorAll('.gridlayer .vline');
      for (var j = 0; j < vl.length; j++) {
        var vx = X(+vl[j].dataset.days);
        vl[j].style.left = (vl[j].classList.contains('today') ? vx - 1 : vx) + 'px';
      }
      var bars = root.querySelectorAll('.track .bar');
      for (var k = 0; k < bars.length; k++) {
        var b = bars[k], bd = +b.dataset.days, bx = X(bd);
        if (bd >= 0) { b.style.left = x0 + 'px'; b.style.width = Math.max(2, bx - x0) + 'px'; }
        else { b.style.left = bx + 'px'; b.style.width = Math.max(2, x0 - bx) + 'px'; }
      }
      var labels = root.querySelectorAll('.track .dlabel');
      for (var m = 0; m < labels.length; m++) {
        var lab = labels[m], ld = +lab.dataset.days, lw = lab.offsetWidth, lx;
        lab.classList.remove('rw-rt');
        lab.style.right = 'auto';
        if (ld >= 0) {
          lx = Math.max(X(ld), x0 + 2) + 4;
          if (lx + lw > W) lx = (x0 - 4 - lw >= 0) ? x0 - 4 - lw : Math.max(0, X(ld) - 4 - lw);
        } else {
          lx = x0 + 6;
        }
        lab.style.left = lx + 'px';
      }
    }
    var ro = new ResizeObserver(function () { layout(); });
    ro.observe(root);
  }

  // ------------------------------------------------------------------ register
  var IMPL = {
    label: 'Deadline runway',
    description: 'Timeline of upcoming and recently passed dates, one row each, colored by how urgent they are.',
    help:
      'runway fields:\n' +
      '"dataset": dataset name (default "events"). "query": the standard query (derive, where, any, sort); limit is ignored, use max_rows.\n' +
      '"date_field": field holding the date (default "date"). Records without a parseable date are skipped.\n' +
      '"label_field": bold row label (default "label", falls back to title, then name).\n' +
      '"sublabel_field": muted text after the label (default: entity_name, then vendor).\n' +
      '"type_field": shown in the tooltip (default "type"). "amount_field": shown in the tooltip as money (default "amount").\n' +
      '"window": [minDays, maxDays] relative to today (default [-30, thresholds.runway_days or 120]). Only dates inside the window are drawn.\n' +
      '"max_rows": rows to draw, earliest dates first (default 40). A footnote says how many more are in the window.\n' +
      '"hide_handled": true (default) skips records whose ann_handled is "Yes"; false shows them muted.\n' +
      '"label_width": pixels for the label column (default 190), set as the --lw CSS variable on the root.\n' +
      'Colors: passed after the source as-of date = serious (confirm outcome), already past at last update = critical, ' +
      'due today or within thresholds.soon_days = warning, within thresholds.near_days = good, later = neutral. ' +
      'The as-of date comes from the dataset source, or from a record\'s own "as_of" field when present. ' +
      'Axis ticks sit at today and every 30 days out, plus the window minimum. Click a label or bar (or press Enter on a bar) to open the record.',
    defaults: {
      title: 'Deadline runway',
      width: 12,
      dataset: 'events',
      query: { where: [] },
      date_field: 'date',
      label_field: 'label',
      type_field: 'type',
      amount_field: 'amount',
      window: [-30, 120],
      max_rows: 40,
      hide_handled: true,
      label_width: 190
    },
    tableView: false,
    render: render
  };

  function register() {
    var S = window.SAM;
    if (!S || !S.widgets || typeof S.widgets.register !== 'function') return false;
    S.widgets.register(TYPE, IMPL);
    return true;
  }
  // index.html loads widget files before app.js (which creates SAM.widgets), so defer when the registry is not there yet.
  if (!register()) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
    else setTimeout(register, 0);
  }
})();
