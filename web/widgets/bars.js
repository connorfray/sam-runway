/* SAM Runway widget: bars.
   Horizontal bar chart from grouped records, optional stacking by a second field,
   a records modal (or filter / param / navigation) on click, and a table view.
   Plain browser JavaScript (ES2015 level), no build step. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  var MAX_SERIES = 8;
  var DEFAULT_TOP = 12;
  // Money by field name: a whole money word (or a $ sign), and none of the count or size words.
  var MONEY_NAME = /(^|[_ ]|sub)(price|total|amount|spend|cost|fee|annual|dollars)([_ ]|$)|\$/i;
  var NOT_MONEY_NAME = /bytes|count|size|qty|quantity|_id|days|months|year/i;
  function isMoneyName(field) { var f = String(field); return MONEY_NAME.test(f) && !NOT_MONEY_NAME.test(f); }

  // Styles only this widget needs. Series and status colors stay in styles.css (c1..c8, cother).
  var CSS =
    '.bars.bars-w .bfill { flex: 0 0 auto; }\n' +
    '.bars.bars-w .bval { flex: none; }\n' +
    '.bars.bars-w .btrack { min-width: 0; }\n' +
    '.bars-w-table tfoot td { font-weight: 600; border-top: 1px solid var(--baseline); }\n' +
    '.bars-w-table th.right { text-align: right; }\n' +
    '.bars-w-modal .mhead { display: flex; align-items: baseline; gap: 10px; margin-bottom: 8px; }\n' +
    '.bars-w-modal .mhead h3 { margin: 0; }\n' +
    '.bars-w-modal .mhead .count { color: var(--text-muted); font-size: 11.5px; margin-left: auto; white-space: nowrap; }\n' +
    '.bars-w-modal .tablewrap { max-height: 60vh; }\n';
  if (document.head && !document.getElementById('bars-widget-style')) {
    document.head.appendChild(el('style', { id: 'bars-widget-style', text: CSS }));
  }

  // ------------------------------------------------------------------ helpers
  function normAgg(a) {
    if (!a) return { fn: 'count' };
    if (typeof a === 'string') return { fn: a.toLowerCase() };
    var fn = a.fn ? String(a.fn).toLowerCase() : 'count';
    return { fn: fn, field: a.field };
  }

  function fmtKey(key, row, fmt) {
    key = U.text(key);
    if (row && row.isOther) return key;
    if (fmt === 'month') {
      if (/^\d{4}-\d{2}$/.test(key)) return U.monthLabel(key);
      if (U.parseISO(key)) return U.monthLabel(U.monthKey(key));
      return key;
    }
    if (fmt === 'fy_quarter') {
      if (/^\d{4}-\d{2}-\d{2}/.test(key) && U.parseISO(key)) return U.fiscalQuarter(key) || key;
      return key;
    }
    if (fmt === 'money') {
      var n = U.toNumber(key);
      return n === null ? key : U.fmtMoney(n);
    }
    return key;
  }

  function fmtVal(v, fmt, compact) {
    if (v === null || v === undefined || v === '' || isNaN(+v)) return '';
    if (fmt === 'money') return U.fmtMoney(v, compact);
    if (fmt === 'pct') return U.fmtPct(v);
    return U.fmtNum(v, compact);
  }

  function plural(n, word) { return n + ' ' + word + (n === 1 ? '' : 's'); }

  /* Records in a group, and how many of them carry a value for the aggregate (r.n).
     For sum, avg, min, max and distinct, r.n counts only records with a value. */
  function groupCount(r) { return Array.isArray(r.records) ? r.records.length : (r.n || 0); }
  function countText(r) {
    var total = groupCount(r), withVal = r.n || 0;
    var s = plural(total, 'record');
    if (withVal !== total) s += ', ' + withVal + ' with a value';
    return s;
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
      emptyMsg(body, 'Could not draw this chart: ' + (e && e.message ? e.message : String(e)));
      if (window.console) console.error('bars widget', e);
    }
  }

  function renderInner(body, cfg, ctx) {
    if (!cfg.dataset) { emptyMsg(body, 'Set "dataset" and "group_by" in this widget\'s config.'); return; }
    if (!cfg.group_by) { emptyMsg(body, 'Set "group_by" (the field that names each bar) in this widget\'s config.'); return; }

    var agg = normAgg(cfg.aggregate);
    if (agg.fn !== 'count' && !agg.field) {
      emptyMsg(body, 'aggregate.field is required when aggregate.fn is "' + agg.fn + '".');
      return;
    }

    if (missingRequiredParam(cfg.query, ctx.params)) { emptyMsg(body, noParamText(cfg)); return; }

    var records = SAM.query(cfg.dataset, cfg.query, ctx);
    if (!records || !records.length) { emptyMsg(body, 'No records match.'); return; }

    // top: default 12, 0 / null / false shows every group
    var top = DEFAULT_TOP;
    if (cfg.top === 0 || cfg.top === null || cfg.top === false) top = 0;
    else if (U.toNumber(cfg.top) !== null && +cfg.top > 0) top = Math.floor(+cfg.top);

    var sortMode;
    if (cfg.sort === 'key' || cfg.sort === 'key_desc' || cfg.sort === 'none') sortMode = cfg.sort;

    var rows = SAM.aggregate(records, {
      group_by: cfg.group_by,
      aggregate: agg,
      stack_by: cfg.stack_by,
      top: top,
      sort: sortMode,
      other_label: cfg.other_label,
      blank_label: cfg.blank_label
    });
    if (!rows || !rows.length) { emptyMsg(body, 'Nothing to group.'); return; }

    var stacked = !!cfg.stack_by;
    var keyFmt = cfg.key_format || 'text';
    var valFmt = cfg.value_format;
    if (!valFmt) valFmt = (agg.fn !== 'count' && agg.field && isMoneyName(agg.field)) ? 'money' : 'number';
    var compact = cfg.compact !== false;
    var showValues = cfg.show_values !== false;
    var barH = U.toNumber(cfg.bar_height);
    if (barH !== null) barH = Math.max(4, Math.min(48, Math.round(barH)));
    var blankLabel = cfg.blank_label || '(blank)';
    var click = cfg.click === undefined ? 'records' : cfg.click;
    var clickable = !!click && click !== 'none';
    var numCls = valFmt === 'money' ? 'money' : 'num';

    var STACK_CLASS = /^(s-(good|warning|serious|critical|neutral|req)|c[1-8]|cother)$/;
    // ---- series (stack_by): fixed color order = first appearance across the whole aggregate.
    // The first eight distinct series (in the order they first appear, scanning rows top to bottom)
    // get c1..c8; every later series folds into one "Other" series with class cother.
    var series = [];      // [{name, cls, total, order}] in display order, Other last
    var seriesMap = {};   // raw stack name -> series entry (folded names point at the Other entry)
    if (stacked) {
      var seen = {}, all = [];
      rows.forEach(function (r) {
        Object.keys(r.stacks || {}).forEach(function (s) {
          if (!seen[s]) { seen[s] = { name: s, total: 0, order: all.length }; all.push(seen[s]); }
          seen[s].total += (+r.stacks[s] || 0);
        });
      });
      // "stack_order": listed series first, in that order (the rest keep first appearance after them)
      if (Array.isArray(cfg.stack_order) && cfg.stack_order.length) {
        var rank = function (n) { var k = cfg.stack_order.indexOf(n); return k < 0 ? cfg.stack_order.length + seen[n].order : k; };
        all.sort(function (a, b) { return rank(a.name) - rank(b.name); });
      }
      // "stack_colors": {"series name": "s-critical"} pins a series to a status (or c1..c8) color, for series that
      // mean good or bad (severity, urgency). Unlisted series keep the next free c-slot in order.
      var pinned = (cfg.stack_colors && typeof cfg.stack_colors === 'object') ? cfg.stack_colors : {};
      var kept = all.slice(0, MAX_SERIES), slot = 0;
      kept.forEach(function (s) {
        var pc = pinned[s.name];
        s.cls = (typeof pc === 'string' && STACK_CLASS.test(pc)) ? pc : 'c' + (++slot);
        series.push(s); seriesMap[s.name] = s;
      });
      if (all.length > kept.length) {
        var otherSeries = { name: 'Other (' + (all.length - kept.length) + ')', cls: 'cother', total: 0, order: all.length, isOther: true };
        all.slice(MAX_SERIES).forEach(function (s) {
          seriesMap[s.name] = otherSeries;
          otherSeries.total += s.total;
        });
        series.push(otherSeries);
      }
    }

    function rowSeriesValues(r) {
      var acc = {};
      Object.keys(r.stacks || {}).forEach(function (s) {
        var se = seriesMap[s];
        if (!se) return;
        acc[se.name] = (acc[se.name] || 0) + (+r.stacks[s] || 0);
      });
      return acc;
    }
    function rowSegments(r) {
      var acc = rowSeriesValues(r);
      return series
        .map(function (se) { return { series: se, value: acc[se.name] || 0 }; })
        .filter(function (x) { return x.value > 0; });
    }

    // ---- scale and labels
    var max = 0;
    rows.forEach(function (r) { var t = +r.total || 0; if (t > max) max = t; });
    var labels = rows.map(function (r) { return fmtKey(r.key, r, keyFmt); });
    var tipValues = rows.map(function (r) { return showValues ? fmtVal(r.total === null ? 0 : r.total, valFmt, compact) : ''; });
    var maxValLen = 0;
    tipValues.forEach(function (t) { if (t.length > maxValLen) maxValLen = t.length; });
    // room at the right of each track for the tip value (about 7px per character, plus the 2px gaps between segments)
    var reserve = showValues ? (maxValLen * 7 + 10 + (stacked ? 2 * series.length : 0)) : 0;

    // ---- click behaviour
    function openRecords(r) {
      var recs = r.records || [];
      var label = fmtKey(r.key, r, keyFmt);
      var box = el('div', { class: 'box bars-w-modal' });
      box.appendChild(el('div', { class: 'mhead' }, [
        el('h3', { text: (cfg.title ? cfg.title + ': ' : '') + label }),
        el('span', { class: 'count', text: plural(recs.length, 'record') })
      ]));
      var cols = modalColumns(recs);
      if (!recs.length) {
        box.appendChild(el('div', { class: 'empty', text: 'No records in this group.' }));
      } else {
        var table = el('table', { class: 'data' });
        var hr = el('tr');
        cols.forEach(function (c) { hr.appendChild(el('th', { text: c.label })); });
        table.appendChild(el('thead', {}, [hr]));
        var tbody = el('tbody');
        recs.forEach(function (rec) {
          var open = function () {
            if (typeof ctx.openRecord !== 'function') return;
            SAM.closeModal();
            ctx.openRecord(rec, { dataset: cfg.dataset, asOf: recAsOf(rec, cfg.dataset) });
          };
          var tr = el('tr', { tabindex: 0, onclick: open, onkeydown: function (e) { if (e.key === 'Enter') { e.preventDefault(); open(); } } });
          cols.forEach(function (c) { tr.appendChild(cellFor(rec, c)); });
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        box.appendChild(el('div', { class: 'tablewrap' }, [table]));
      }
      box.appendChild(el('div', { class: 'mfoot' }, [
        el('button', {
          class: 'btn small', text: 'CSV', title: 'Download these records',
          onclick: function () {
            var name = ((cfg.title || 'bars') + '_' + label).replace(/[^A-Za-z0-9]+/g, '_') + '.csv';
            SAM.download(name, SAM.toCSV(recs, cols), 'text/csv');
          }
        }),
        el('button', { class: 'btn', text: 'Close', onclick: function () { SAM.closeModal(); } })
      ]));
      SAM.openModal(box);
    }

    function modalColumns(recs) {
      if (Array.isArray(cfg.columns) && cfg.columns.length) {
        return cfg.columns.map(function (c) {
          if (typeof c === 'string') return { field: c, label: c };
          return { field: c && c.field, label: (c && (c.label || c.field)) || '', format: c && c.format };
        }).filter(function (c) { return !!c.field; });
      }
      var cols = [];
      var first = recs[0] || {};
      Object.keys(first).forEach(function (k) {
        if (cols.length >= 6) return;
        if (k.charAt(0) === '_' || k.indexOf('ann_') === 0 || k === 'annotation_key') return;
        var v = first[k];
        if (v !== null && typeof v === 'object' && !Array.isArray(v)) return;
        cols.push({ field: k, label: k });
      });
      function has(f) { return cols.some(function (c) { return c.field === f; }); }
      if (agg.field && !has(agg.field)) cols.push({ field: agg.field, label: agg.field });
      if (cfg.stack_by && !has(cfg.stack_by)) cols.push({ field: cfg.stack_by, label: cfg.stack_by });
      return cols;
    }

    function cellFor(rec, c) {
      var v = U.getField(rec, c.field);
      var fmt = c.format;
      if (!fmt) {
        if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v)) fmt = 'date';
        else if (isMoneyName(c.field) && (typeof v === 'number' || /^\s*[-$]?[\d,]+(\.\d+)?\s*$/.test(String(v)))) fmt = 'money';
        else if (typeof v === 'number') fmt = 'number';
        else fmt = 'text';
      }
      if (fmt === 'date') {
        var td = el('td', { class: 'date' });
        if (!U.isBlank(v)) td.appendChild(SAM.dateCell(v, recAsOf(rec, cfg.dataset), 'future'));
        return td;
      }
      if (fmt === 'money') return el('td', { class: 'money', text: U.fmtMoney(U.toNumber(v)) });
      if (fmt === 'number') return el('td', { class: 'num', text: U.fmtNum(U.toNumber(v)) });
      var s;
      if (Array.isArray(v)) s = v.map(function (x) { return (x !== null && typeof x === 'object') ? JSON.stringify(x) : U.text(x); }).join('; ');
      else if (v !== null && typeof v === 'object') s = JSON.stringify(v);
      else s = U.text(v);
      return el('td', {}, [el('span', { class: 'ellipsis', text: s, title: s })]);
    }

    function onRowClick(r) {
      if (!clickable) return;
      var special = !!r.isOther || r.key === blankLabel;
      if (click === 'records' || typeof click !== 'object' || special) { openRecords(r); return; }
      if (click.filter && typeof ctx.setFilter === 'function') { ctx.setFilter(click.filter, r.key); return; }
      if (click.view && typeof ctx.navigate === 'function') {
        var p = {};
        if (click.param) p[click.param] = r.key;
        ctx.navigate(click.view, p);
        return;
      }
      if (click.param && typeof ctx.setParam === 'function') { ctx.setParam(click.param, r.key); return; }
      openRecords(r);
    }

    // ---- marks
    function mark(cls, pct, tipInfo, handler) {
      var attrs = {
        class: cls,
        tabindex: 0,
        role: clickable ? 'button' : 'img',
        'aria-label': tipInfo.title + ', ' + tipInfo.lines.filter(Boolean).join(', ')
      };
      if (clickable) {
        attrs.onkeydown = function (e) {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); handler(); }
        };
      }
      var m = el('div', attrs);
      m.style.width = (Math.max(0, pct)).toFixed(2) + '%';
      if (barH !== null) { m.style.height = barH + 'px'; m.style.maxHeight = barH + 'px'; }
      U.bindTip(m, function () { return tipInfo; });
      return m;
    }

    // ---- bars
    var bars = el('div', { class: 'bars bars-w' + (clickable ? ' clickable' : ''), role: 'group', 'aria-label': cfg.title || 'Bar chart' });
    rows.forEach(function (r, i) {
      var label = labels[i];
      var total = r.total === null || r.total === undefined ? 0 : +r.total;
      var frac = max > 0 ? Math.max(0, total) / max : 0;
      var nText = countText(r);
      var totalText = fmtVal(total, valFmt, false);
      var handler = function () { onRowClick(r); };

      var lbl = el('div', { class: 'blabel', text: label, title: label });
      var track = el('div', { class: 'btrack' });
      if (reserve) track.style.paddingRight = reserve + 'px';
      if (barH !== null) track.style.height = (barH + 4) + 'px';
      if (clickable) {
        lbl.addEventListener('click', handler);
        track.addEventListener('click', handler);
      }

      var segs = stacked ? rowSegments(r) : [];
      if (stacked && segs.length) {
        var sum = 0;
        segs.forEach(function (s) { sum += s.value; });
        segs.forEach(function (s) {
          var w = sum > 0 ? frac * (s.value / sum) * 100 : 0;
          track.appendChild(mark('bfill seg ' + s.series.cls, w, {
            title: label,
            lines: [s.series.name + ': ' + fmtVal(s.value, valFmt, false), 'Total: ' + totalText, nText]
          }, handler));
        });
      } else {
        track.appendChild(mark('bfill' + (stacked ? ' cother' : ''), frac * 100, {
          title: label,
          lines: [totalText, nText]
        }, handler));
      }
      if (showValues) track.appendChild(el('span', { class: 'bval', text: tipValues[i] }));

      bars.appendChild(lbl);
      bars.appendChild(track);
    });

    // ---- legend (always when stacked)
    var legend = null;
    if (stacked && series.length) {
      legend = el('div', { class: 'legend', 'aria-label': 'Series' });
      series.forEach(function (s) {
        legend.appendChild(el('span', { class: 'key', title: fmtVal(s.total, valFmt, false) }, [
          el('span', { class: 'sw ' + s.cls }),
          s.name
        ]));
      });
    }

    // ---- table view
    function buildTable() {
      var t = el('table', { class: 'data bars-w-table' });
      var hr = el('tr', {}, [el('th', { text: cfg.group_by })]);
      series.forEach(function (s) { hr.appendChild(el('th', { class: 'right', text: s.name })); });
      hr.appendChild(el('th', { class: 'right', text: 'Total' }));
      // "Records" is every record in the group; "With a value" (shown only when it differs somewhere)
      // counts the records that carry a value for the aggregate field.
      var showWith = rows.some(function (r) { return (r.n || 0) !== groupCount(r); });
      hr.appendChild(el('th', { class: 'right', text: 'Records' }));
      if (showWith) hr.appendChild(el('th', { class: 'right', text: 'With a value' }));
      t.appendChild(el('thead', {}, [hr]));

      var tb = el('tbody');
      var grand = 0, grandN = 0, grandW = 0, grandS = {};
      rows.forEach(function (r, i) {
        var total = r.total === null || r.total === undefined ? 0 : +r.total;
        var handler = function () { onRowClick(r); };
        var attrs = { tabindex: clickable ? 0 : null };
        if (clickable) {
          attrs.onclick = handler;
          attrs.onkeydown = function (e) { if (e.key === 'Enter') { e.preventDefault(); handler(); } };
        }
        var tr = el('tr', attrs);
        tr.appendChild(el('td', { text: labels[i] }));
        var vals = stacked ? rowSeriesValues(r) : {};
        series.forEach(function (s) {
          var v = vals[s.name] || 0;
          grandS[s.name] = (grandS[s.name] || 0) + v;
          tr.appendChild(el('td', { class: numCls, text: v ? fmtVal(v, valFmt, false) : '' }));
        });
        tr.appendChild(el('td', { class: numCls, text: fmtVal(total, valFmt, false) }));
        tr.appendChild(el('td', { class: 'num', text: U.fmtNum(groupCount(r)) }));
        if (showWith) tr.appendChild(el('td', { class: 'num', text: U.fmtNum(r.n || 0) }));
        grand += total;
        grandN += groupCount(r);
        grandW += (r.n || 0);
        tb.appendChild(tr);
      });
      t.appendChild(tb);

      if (agg.fn === 'count' || agg.fn === 'sum') {
        var fr = el('tr', {}, [el('td', { text: 'Total' })]);
        series.forEach(function (s) { fr.appendChild(el('td', { class: numCls, text: fmtVal(grandS[s.name] || 0, valFmt, false) })); });
        fr.appendChild(el('td', { class: numCls, text: fmtVal(grand, valFmt, false) }));
        fr.appendChild(el('td', { class: 'num', text: U.fmtNum(grandN) }));
        if (showWith) fr.appendChild(el('td', { class: 'num', text: U.fmtNum(grandW) }));
        t.appendChild(el('tfoot', {}, [fr]));
      }
      return t;
    }

    var chartBox = el('div', { class: 'bars-w-chart' }, [legend, bars]);
    var tableBox = el('div', { class: 'tablewrap hidden' }, [buildTable()]);

    var frame = body.parentNode;
    var asTable = !!(frame && frame.classList && frame.classList.contains('as-table'));
    function applyMode() {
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
    label: 'Bars',
    description: 'Horizontal bars from grouped records, optionally stacked by a second field.',
    help:
      'bars fields:\n' +
      '"dataset": dataset name (required). "query": the standard query (derive, where, any, sort, limit).\n' +
      '"group_by": field that names each bar (required, dotted paths allowed). "blank_label": label for blank keys (default "(blank)").\n' +
      '"aggregate": {"fn": "count|sum|avg|min|max", "field": "..."} (default count; field required for sum, avg, min, max). A plain string such as "count" also works.\n' +
      '"stack_by": field that splits each bar into series. The first 8 series to appear (scanning bars top to bottom) get colors c1..c8 in that fixed order, any later series fold into "Other". A legend is shown whenever stack_by is set.\n' +
      '"stack_order": ["high", "medium", "low"] puts those series first, in that order (stack and legend). "stack_colors": {"high": "s-critical", "medium": "s-warning", "low": "s-neutral"} pins series to status colors (s-good, s-warning, s-serious, s-critical, s-neutral, s-req) when the series means good or bad; other series take c1..c8 in order.\n' +
      '"top": number of rows to keep, the rest fold into one "Other (n)" row (default 12; 0 shows all). "other_label": label for that row.\n' +
      '"sort": "value" (default, largest first) | "key" | "key_desc" | "none" (first appearance).\n' +
      '"key_format": "text" (default) | "month" (2026-03 becomes Mar 26) | "fy_quarter" (ISO dates become FY26 Q1) | "money".\n' +
      '"value_format": "money" | "number" | "pct" (default: money when the aggregate field looks like money, otherwise number).\n' +
      '"show_values": true|false (default true) prints the value at the bar tip. "compact": true|false (default true) abbreviates those tip values ($1.2M, 12K); tooltips and the table always show full values.\n' +
      '"click": "records" (default: modal listing the group, each row opens the record drawer) | {"filter": "filterId"} (sets that view filter to the key) | {"param": "name"} (sets a URL param) | {"view": "viewId", "param": "name"} (navigates) | "none". The Other and blank rows always open the records modal.\n' +
      '"columns": [{"field", "label", "format": "date|money|number|text"}] for the records modal and its CSV (default: the first six fields of the record).\n' +
      '"bar_height": bar thickness in pixels (default 14, range 4 to 48).\n' +
      '"no_param_text": shown instead of the chart when a where clause with op "param" or "in_param" and "optional": false names a URL param that is not set (default "No title selected. Pick one in the box above.").\n' +
      'Tooltips give the number of records in the bar and, for sum, avg, min, max and distinct, how many of them have a value when that differs.\n' +
      'The Table button in the widget header swaps the bars for a table with key, one column per series, total, Records (all records in the group) and With a value (only when some group has records without a value).',
    defaults: {
      title: 'Bars',
      width: 6,
      dataset: 'entities',
      query: {},
      group_by: 'vendor',
      aggregate: { fn: 'count' },
      top: 12,
      sort: 'value',
      key_format: 'text',
      show_values: true,
      click: 'records'
    },
    tableView: true,
    render: render
  };

  function register() {
    if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('bars', IMPL);
  }
  // index.html loads widget files before app.js (which creates SAM.widgets), so defer when the registry is not there yet.
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
