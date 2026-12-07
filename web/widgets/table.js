/* SAM Runway widget: table.
   Sortable, filterable records table bound to a dataset through SAM.query.
   Plain browser JavaScript (ES2015 level), no build step. Registers type "table". */
(function () {
  'use strict';
  var SAM = window.SAM = window.SAM || {};
  var U = SAM.util;
  var el = U.el;

  // Sort state survives re-renders: keyed by widget id (falls back to title).
  var SORT = {};

  var TYPES = ['text', 'money', 'number', 'date', 'days', 'pct', 'badge', 'list', 'status', 'path', 'bool'];
  var BADGE_CLASSES = ['b-good', 'b-warning', 'b-serious', 'b-critical', 'b-neutral', 'b-info', 'b-req'];
  // Money by field name: a whole money word (or a $ sign), and none of the count or size words.
  var MONEY_NAME = /(^|[_ ]|sub)(price|total|amount|spend|cost|fee|annual|dollars)([_ ]|$)|\$/i;
  var NOT_MONEY_NAME = /bytes|count|size|qty|quantity|_id|days|months|year/i;
  function isMoneyName(field) { var f = String(field); return MONEY_NAME.test(f) && !NOT_MONEY_NAME.test(f); }
  var ISO = /^\d{4}-\d{2}-\d{2}$/;
  var WINPATH = /^[A-Za-z]:\\/;

  // dateStatus -> badge class for "status" columns
  var STATUS_BADGE = { confirm: 'b-serious', overdue: 'b-critical', today: 'b-warning', soon: 'b-warning', near: 'b-good', later: 'b-neutral', none: 'b-neutral' };

  // Heuristic badge colors for "badge" columns without a map, and for ann_status chips.
  var GOOD = ['yes', 'executed', 'in effect', 'open', 'validated', 'active', 'on track', 'done', 'ok'];
  var NEUTRAL = ['no', 'expired', 'not renewing', 'candidate', 'closed', 'none', 'n/a'];
  var CRITICAL = ['conflicting', 'missed', 'error', 'blocked', 'failed'];
  var INFO = ['quoted', 'proposed', 'unknown', 'pending', 'draft'];
  var WARNING = ['at risk', 'waiting on vendor', 'waiting on stakeholder', 'expiring'];
  var REQ = ['req in progress']; // requisition raised, in approvals (the violet workflow-stage color)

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

  /* As-of date for one date field of a record: the field's own source (entities name it in
     <field>_source, through SAM.fieldAsOf when core.js has it), else the record's as-of. */
  function cellAsOf(rec, field, ds) {
    var a = (typeof SAM.fieldAsOf === 'function') ? SAM.fieldAsOf(rec, field) : null;
    return a || recAsOf(rec, ds);
  }

  function safeBadge(cls) { return BADGE_CLASSES.indexOf(cls) >= 0 ? cls : 'b-neutral'; }

  function badgeClass(value, map) {
    var low = U.text(value).trim().toLowerCase();
    if (map && typeof map === 'object') {
      var keys = Object.keys(map);
      for (var i = 0; i < keys.length; i++) {
        if (String(keys[i]).trim().toLowerCase() === low) return safeBadge(String(map[keys[i]]));
      }
    }
    if (GOOD.indexOf(low) >= 0) return 'b-good';
    if (NEUTRAL.indexOf(low) >= 0) return 'b-neutral';
    if (CRITICAL.indexOf(low) >= 0) return 'b-critical';
    if (INFO.indexOf(low) >= 0) return 'b-info';
    if (WARNING.indexOf(low) >= 0) return 'b-warning';
    if (REQ.indexOf(low) >= 0) return 'b-req';
    return 'b-neutral';
  }

  function badge(label, cls, title) {
    var attrs = { class: 'badge ' + safeBadge(cls), text: label };
    if (title) attrs.title = title;
    return el('span', attrs);
  }

  function humanize(field) {
    var s = String(field).replace(/[_.]+/g, ' ').trim();
    return s ? s.charAt(0).toUpperCase() + s.slice(1) : String(field);
  }

  function truthy(v) {
    if (typeof v === 'boolean') return v;
    if (typeof v === 'number') return v !== 0;
    var s = U.text(v).trim().toLowerCase();
    return s === 'yes' || s === 'true' || s === 'y' || s === '1' || s === 'x';
  }

  function cellText(v) {
    if (U.isBlank(v)) return '';
    if (Array.isArray(v)) {
      return v.map(function (x) {
        if (x !== null && typeof x === 'object') { try { return JSON.stringify(x); } catch (e) { return ''; } }
        return U.text(x);
      }).join(', ');
    }
    if (typeof v === 'object') { try { return JSON.stringify(v); } catch (e2) { return ''; } }
    return U.text(v);
  }

  function inferType(field, v) {
    if (typeof v === 'boolean') return 'bool';
    if (Array.isArray(v)) return 'list';
    if (typeof v === 'number') return isMoneyName(field) ? 'money' : 'number';
    if (typeof v === 'string') {
      if (ISO.test(v)) return 'date';
      if (WINPATH.test(v)) return 'path';
      if (isMoneyName(field) && /^\s*[-$]?[\d,]+(\.\d+)?\s*$/.test(v)) return 'money';
    }
    return 'text';
  }

  function firstValue(records, key) {
    var n = Math.min(records.length, 20);
    for (var i = 0; i < n; i++) {
      var v = records[i][key];
      if (!U.isBlank(v)) return v;
    }
    return null;
  }

  function inferColumns(records) {
    var cols = [];
    var first = null;
    for (var i = 0; i < records.length; i++) {
      if (records[i] && typeof records[i] === 'object') { first = records[i]; break; }
    }
    if (!first) return cols;
    var keys = Object.keys(first);
    for (var k = 0; k < keys.length && cols.length < 10; k++) {
      var key = keys[k];
      if (key.charAt(0) === '_' || key.indexOf('ann_') === 0 || key === 'annotation_key') continue;
      var v = firstValue(records, key);
      if (v !== null && typeof v === 'object' && !Array.isArray(v)) continue; // nested objects do not fit a cell
      cols.push({ field: key, label: humanize(key), type: inferType(key, v), width: null, wrap: false, compact: false, map: null, hidden: false });
    }
    return cols;
  }

  function normalizeColumns(list) {
    if (!Array.isArray(list)) return [];
    var out = [];
    list.forEach(function (c) {
      if (typeof c === 'string') c = { field: c };
      if (!c || typeof c !== 'object' || U.isBlank(c.field)) return;
      out.push({
        field: String(c.field),
        label: U.isBlank(c.label) ? humanize(c.field) : String(c.label),
        type: TYPES.indexOf(c.type) >= 0 ? c.type : 'text',
        width: U.isBlank(c.width) ? null : c.width,
        wrap: !!c.wrap,
        compact: !!c.compact,
        map: (c.map && typeof c.map === 'object') ? c.map : null,
        chip: (c.chip === 'all' || c.chip === 'future' || c.chip === 'none') ? c.chip : null,
        // optional: a field holding a hover note for the cell, and one holding a short line shown under the value
        note_field: U.isBlank(c.note_field) ? null : String(c.note_field),
        sub_field: U.isBlank(c.sub_field) ? null : String(c.sub_field),
        hidden: !!c.hidden
      });
    });
    return out;
  }

  function tdClass(type) {
    switch (type) {
      case 'money': return 'money';
      case 'number': return 'num';
      case 'pct': return 'num';
      case 'days': return 'days';
      case 'date': return 'date';
      default: return '';
    }
  }
  function isRight(type) { return type === 'money' || type === 'number' || type === 'pct' || type === 'days'; }

  function cellExtras(td, col, rec) {
    var note = col.note_field ? U.getField(rec, col.note_field) : null;
    var sub = col.sub_field ? U.getField(rec, col.sub_field) : null;
    if (!U.isBlank(note)) { td.title = cellText(note); td.classList.add('tbl-noted'); }
    if (!U.isBlank(sub)) td.appendChild(el('span', { class: 'tbl-sub', text: cellText(sub) }));
    return td;
  }

  function renderCell(col, rec, ds) {
    var td = renderValue(col, rec, ds);
    return (col.note_field || col.sub_field) ? cellExtras(td, col, rec) : td;
  }

  function renderValue(col, rec, ds) {
    var v = U.getField(rec, col.field);
    var asOf = (col.type === 'date' || col.type === 'status') ? cellAsOf(rec, col.field, ds) : null;
    var cls = tdClass(col.type);
    if (col.wrap) cls += (cls ? ' ' : '') + 'wrap';
    var td = el('td', { class: cls || null });
    if (U.isBlank(v)) return td;
    var s, st;
    switch (col.type) {
      case 'money':
        td.textContent = U.fmtMoney(U.toNumber(v), !!col.compact);
        break;
      case 'number':
        td.textContent = U.fmtNum(U.toNumber(v), !!col.compact);
        break;
      case 'pct':
        td.textContent = U.fmtPct(U.toNumber(v));
        break;
      case 'date':
        if (U.parseISO(v)) td.appendChild(SAM.dateCell(v, asOf, col.chip || col.field));
        else td.textContent = cellText(v);
        break;
      case 'days':
        s = U.countdown(v);
        if (s) { td.textContent = s; td.title = U.fmtDate(v, true); }
        else td.textContent = cellText(v);
        break;
      case 'status':
        st = U.dateStatus(v, asOf);
        if (st !== 'none') td.appendChild(badge(U.STATUS_LABEL[st] || st, STATUS_BADGE[st] || 'b-neutral', U.fmtDate(v, true) + ', ' + U.countdown(v)));
        else td.textContent = cellText(v);
        break;
      case 'badge':
        td.appendChild(badge(cellText(v), badgeClass(v, col.map)));
        break;
      case 'list':
        td.textContent = cellText(v);
        break;
      case 'path':
        s = U.text(v);
        td.appendChild(el('span', { class: 'tbl-ell', text: s.split(/[\\\/]/).pop() || s, title: s }));
        break;
      case 'bool':
        td.textContent = truthy(v) ? 'Yes' : 'No';
        break;
      default:
        s = cellText(v);
        if (!col.wrap && s.length > 60) td.appendChild(el('span', { class: 'tbl-ell', text: s, title: s }));
        else td.textContent = s;
    }
    return td;
  }

  function sortRecords(records, sort) {
    if (!sort || !sort.field) return records;
    var dir = sort.dir === 'desc' ? -1 : 1;
    return records.slice().sort(function (a, b) {
      var va = U.getField(a, sort.field), vb = U.getField(b, sort.field);
      var ba = U.isBlank(va), bb = U.isBlank(vb);
      if (ba && bb) return 0;
      if (ba) return 1;   // blanks last regardless of direction
      if (bb) return -1;
      if (Array.isArray(va)) va = va.join(', ');
      if (Array.isArray(vb)) vb = vb.join(', ');
      return U.cmpVals(va, vb) * dir;
    });
  }

  function matchesQuick(rec, cols, q) {
    for (var i = 0; i < cols.length; i++) {
      var v = U.getField(rec, cols[i].field);
      if (!U.isBlank(v) && cellText(v).toLowerCase().indexOf(q) >= 0) return true;
      var sub = cols[i].sub_field ? U.getField(rec, cols[i].sub_field) : null;   // the grey line under the value
      if (!U.isBlank(sub) && cellText(sub).toLowerCase().indexOf(q) >= 0) return true;
    }
    if (!U.isBlank(rec.ann_status) && U.text(rec.ann_status).toLowerCase().indexOf(q) >= 0) return true;
    return false;
  }

  function rowAction(cfg, ctx, rec) {
    var rc = (cfg.row_click === undefined || cfg.row_click === null) ? 'drawer' : cfg.row_click;
    if (rc === 'none') return null;
    if (rc && typeof rc === 'object') {
      return function () {
        if (U.isBlank(rc.view)) return;
        var field = rc.field || rc.param || 'id';
        var pname = rc.param || rc.field || 'id';
        var val = U.getField(rec, field);
        if (U.isBlank(val)) return;
        if (Array.isArray(val)) val = val[0];
        var params = {};
        params[pname] = String(val);
        if (typeof ctx.navigate === 'function') ctx.navigate(String(rc.view), params, {});
        else if (typeof SAM.navigate === 'function') SAM.navigate(String(rc.view), params, {});
      };
    }
    return function () {
      var meta = { dataset: cfg.dataset, asOf: recAsOf(rec, cfg.dataset) };
      if (typeof ctx.openRecord === 'function') ctx.openRecord(rec, meta);
      else if (typeof SAM.openRecord === 'function') SAM.openRecord(rec, meta);
    };
  }

  var STYLE_ID = 'sam-widget-table-style';
  function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = [
      '.tbl-table tr.tbl-handled td { color: var(--text-muted); }',
      '.tbl-table tr.tbl-handled .badge, .tbl-table tr.tbl-handled .datecell .st { opacity: 0.6; }',
      '.tbl-ann { margin-left: 6px; font-size: 10.5px; vertical-align: 1px; }',
      '.tbl-ell { display: inline-block; max-width: 380px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; vertical-align: bottom; }',
      '.tbl-more { margin-top: 8px; }',
      '.tbl-sub { display: block; font-size: 11px; font-weight: 400; line-height: 1.25; color: var(--text-muted); white-space: nowrap; }',
      '.tbl-noted { cursor: help; }',
      'table.data.tbl-fit th { white-space: normal; vertical-align: bottom; }',
      'table.data.tbl-fit td, table.data.tbl-fit td.date { white-space: normal; }',
      'table.data.tbl-fit td.wrap { min-width: 130px; max-width: 320px; }',
      'table.data.tbl-fit .datecell { flex-direction: column; align-items: flex-start; gap: 1px; }',
      'table.data.tbl-fit .datecell .st { white-space: normal; max-width: 120px; }',
      'table.data.tbl-fit th, table.data.tbl-fit td { padding: 5px 6px; }',
      'table.data.tbl-fit .tbl-ell { max-width: 220px; }',
      'table.data.tbl-fit .badge { white-space: normal; }',
      '.tbl-table tfoot td { font-weight: 600; border-bottom: none; border-top: 1px solid var(--baseline); background: var(--surface-1); }',
      '.tbl-table td.tbl-none { color: var(--text-muted); padding: 10px 8px; cursor: default; }',
      '.tbl-table tbody tr.tbl-static { cursor: default; }',
      '.tbl-table tbody tr.tbl-static:hover { background: transparent; }'
    ].join('\n');
    var st = el('style', { id: STYLE_ID });
    st.textContent = css;
    (document.head || document.body).appendChild(st);
  }

  function render(body, cfg, ctx) {
    cfg = cfg || {};
    ctx = ctx || {};
    ensureStyle();

    if (U.isBlank(cfg.dataset)) {
      body.appendChild(el('div', { class: 'empty', text: 'No dataset configured. Set "dataset" in this widget\'s JSON.' }));
      return;
    }

    if (missingRequiredParam(cfg.query, ctx.params)) {
      body.appendChild(el('div', { class: 'empty', text: noParamText(cfg) }));
      return;
    }

    var records;
    try { records = SAM.query(cfg.dataset, cfg.query || {}, ctx, {}); } catch (e) { records = []; }
    if (!Array.isArray(records)) records = [];
    records = records.filter(function (r) { return r && typeof r === 'object'; });
    if (cfg.hide_handled) records = records.filter(function (r) { return r.ann_handled !== 'Yes'; });

    var cols = normalizeColumns(cfg.columns);
    if (!cols.length) cols = inferColumns(records);
    cols = cols.filter(function (c) { return !c.hidden; });

    var emptyText = U.isBlank(cfg.empty_text) ? 'No records to show.' : String(cfg.empty_text);
    if (!records.length) { body.appendChild(el('div', { class: 'empty', text: emptyText })); return; }
    if (!cols.length) { body.appendChild(el('div', { class: 'empty', text: 'No columns to show. Add "columns" to this widget\'s JSON.' })); return; }

    var key = U.isBlank(cfg.id) ? (U.isBlank(cfg.title) ? 'table' : String(cfg.title)) : String(cfg.id);
    var sort = SORT[key] || null;
    if (!sort && cfg.default_sort && typeof cfg.default_sort === 'object' && !U.isBlank(cfg.default_sort.field)) {
      sort = { field: String(cfg.default_sort.field), dir: cfg.default_sort.dir === 'desc' ? 'desc' : 'asc' };
    }
    var pageSize = (cfg.page_size === undefined || cfg.page_size === null) ? 25 : (U.toNumber(cfg.page_size) || 0);
    var showAll = pageSize <= 0;
    var quick = '';
    var quickOn = cfg.quick_filter !== false;
    var showCount = cfg.show_count !== false;
    var totals = Array.isArray(cfg.total_fields) ? cfg.total_fields.map(function (f) { return String(f); }) : [];
    var highlight = U.isBlank(cfg.highlight_field) ? null : String(cfg.highlight_field);

    // tools row: quick filter and count
    var tools = el('div', { class: 'tabletools' });
    var input = null;
    if (quickOn) {
      input = el('input', { type: 'search', placeholder: 'Filter rows', 'aria-label': 'Filter rows in ' + (cfg.title || 'table') });
      input.addEventListener('input', function () { quick = input.value.trim().toLowerCase(); draw(); });
      tools.appendChild(input);
    }
    // "show_all_button": true adds "Show all titles" while any view filter narrows this table
    var activeFilters = (ctx.filterDefs || []).filter(function (f) {
      return !U.isBlank((ctx.filters || {})[f.id]) && (!f.datasets || f.datasets.indexOf(cfg.dataset) >= 0);
    });
    if (cfg.show_all_button === true && activeFilters.length && typeof SAM.clearFilters === 'function') {
      tools.appendChild(el('span', { class: 'muted', style: { fontSize: '12px' }, text: 'Filtered by ' + activeFilters.map(function (f) {
        return (f.label || f.id) + ': ' + (ctx.filters || {})[f.id];
      }).join(', ') }));
      tools.appendChild(el('button', { type: 'button', class: 'btn small primary', text: 'Show all titles', onclick: function () { SAM.clearFilters(); } }));
    }
    var count = el('span', { class: 'count' });
    if (showCount) tools.appendChild(count);
    if (quickOn || showCount || tools.childNodes.length) body.appendChild(tools);

    // table skeleton
    // "fit_width": true lets headers, text and date chips wrap so a wide table fits the screen without side scrolling
    var table = el('table', { class: 'data tbl-table' + (cfg.fit_width ? ' tbl-fit' : '') });
    var thead = el('thead');
    var tbody = el('tbody');
    var tfoot = el('tfoot');
    table.appendChild(thead);
    table.appendChild(tbody);
    table.appendChild(tfoot);
    body.appendChild(el('div', { class: 'tablewrap' }, [table]));
    var more = el('div', { class: 'tbl-more' });
    body.appendChild(more);

    function setSort(field) {
      if (sort && sort.field === field) sort = { field: field, dir: sort.dir === 'asc' ? 'desc' : 'asc' };
      else sort = { field: field, dir: 'asc' };
      SORT[key] = sort;
      draw();
    }

    function drawHead() {
      U.clear(thead);
      var tr = el('tr');
      cols.forEach(function (c) {
        var cls = isRight(c.type) ? 'right' : '';
        var sorted = sort && sort.field === c.field;
        if (sorted) cls += (cls ? ' ' : '') + 'sorted' + (sort.dir === 'desc' ? ' desc' : '');
        var attrs = { class: cls || null, text: c.label, scope: 'col', tabindex: 0, title: 'Sort by ' + c.label };
        if (sorted) attrs['aria-sort'] = sort.dir === 'desc' ? 'descending' : 'ascending';
        if (c.width !== null) {
          var w = typeof c.width === 'number' ? c.width + 'px' : String(c.width);
          attrs.style = { width: w, minWidth: w };
        }
        var th = el('th', attrs);
        th.addEventListener('click', function () { setSort(c.field); });
        th.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setSort(c.field); } });
        tr.appendChild(th);
      });
      thead.appendChild(tr);
    }

    function drawRow(rec) {
      var action = rowAction(cfg, ctx, rec);
      var handled = rec.ann_handled === 'Yes';
      var cls = (handled ? 'tbl-handled' : '') + (action ? '' : ' tbl-static');
      cls = cls.trim();
      var attrs = { class: cls || null };
      if (action) {
        attrs.tabindex = 0;
        attrs.onclick = action;
        attrs.onkeydown = function (e) { if (e.key === 'Enter') { e.preventDefault(); action(); } };
      }
      var tr = el('tr', attrs);
      cols.forEach(function (c, i) {
        var td = renderCell(c, rec, cfg.dataset);
        if (i === 0) {
          if (!U.isBlank(rec.ann_status)) {
            td.appendChild(el('span', { class: 'badge tbl-ann ' + badgeClass(rec.ann_status, null), text: U.text(rec.ann_status), title: 'Your status override' }));
          }
          if (highlight) {
            var st = handled ? 'none' : U.dateStatus(U.getField(rec, highlight), cellAsOf(rec, highlight, cfg.dataset));
            var color = 'transparent';
            if (st === 'overdue') color = 'var(--status-critical)';
            else if (st === 'confirm') color = 'var(--status-serious)';
            td.style.borderLeft = '3px solid ' + color;
            if (st === 'overdue' || st === 'confirm') tr.title = humanize(highlight) + ': ' + (U.STATUS_LABEL[st] || st);
          }
        }
        tr.appendChild(td);
      });
      return tr;
    }

    function drawFoot(filtered) {
      U.clear(tfoot);
      if (!totals.length) return;
      var any = false;
      var tr = el('tr');
      cols.forEach(function (c, i) {
        var td = el('td', { class: tdClass(c.type) || null });
        if (totals.indexOf(c.field) >= 0 && (c.type === 'money' || c.type === 'number')) {
          var sum = null;
          filtered.forEach(function (r) {
            var n = U.toNumber(U.getField(r, c.field));
            if (n !== null) sum = (sum === null ? 0 : sum) + n;
          });
          td.textContent = sum === null ? '' : (c.type === 'money' ? U.fmtMoney(sum, !!c.compact) : U.fmtNum(sum, !!c.compact));
          td.title = 'Total of ' + filtered.length + (filtered.length === 1 ? ' row' : ' rows');
          any = true;
        } else if (i === 0) {
          td.textContent = 'Total';
        }
        tr.appendChild(td);
      });
      if (any) tfoot.appendChild(tr);
    }

    function draw() {
      drawHead();
      var filtered = quick ? records.filter(function (r) { return matchesQuick(r, cols, quick); }) : records;
      var sorted = sortRecords(filtered, sort);
      var shown = showAll ? sorted : sorted.slice(0, pageSize);
      U.clear(tbody);
      if (!shown.length) {
        tbody.appendChild(el('tr', { class: 'tbl-static' }, [
          el('td', { colspan: cols.length, class: 'tbl-none', text: quick ? 'No rows match "' + quick + '".' : emptyText })
        ]));
      }
      shown.forEach(function (rec) { tbody.appendChild(drawRow(rec)); });
      drawFoot(filtered);
      U.clear(more);
      if (!showAll && sorted.length > shown.length) {
        more.appendChild(el('button', {
          class: 'btn small', text: 'Show all (' + (sorted.length - shown.length) + ' more)',
          onclick: function () { showAll = true; draw(); }
        }));
      }
      if (showCount) {
        var total = records.length, nf = filtered.length, ns = shown.length;
        var txt = ns < nf ? 'Showing ' + ns + ' of ' + nf : nf + (nf === 1 ? ' record' : ' records');
        if (nf !== total) txt += ' (filtered from ' + total + ')';
        count.textContent = txt;
      }
    }

    draw();
  }

  var IMPL = {
    label: 'Table',
    description: 'Sortable, filterable table of records from one dataset, with typed columns, totals and a details drawer.',
    help: 'Table fields: "dataset" (required), "query" (standard query), "columns": [{"field", "label", "type": "text|money|number|date|days|pct|badge|list|status|path|bool", "width" (px number or CSS width), "wrap": true (allow wrapping), "compact": true (short money/number), "map": {"value": "b-good|b-warning|b-serious|b-critical|b-neutral|b-info|b-req"} (badge colors), "chip": "all|future|none" (date chip override; default from the field name), "hidden": true}] (omit "columns" to infer up to 10 from the first record), "page_size" (default 25; 0 shows everything; a "Show all" button appends the rest), "quick_filter" (default true, text box filtering across visible columns), "show_count" (default true), "row_click": "drawer" (default) or "none" or {"view", "param", "field"} (navigate to that view with param = the record\'s field), "empty_text" (shown when there are no records), "total_fields": ["field", ...] (totals row for money/number columns), "default_sort": {"field", "dir": "asc|desc"} (header clicks override it and the choice is remembered per widget id), "fit_width": true (headers, text, badges and date chips wrap so the table fits the screen), "highlight_field" (a date field; rows whose date status is confirm or overdue get a colored left border), "hide_handled": true (skip records with ann_handled = Yes; otherwise they render muted). Date and status columns use the as_of of the record itself when it has one (events), else the as-of of the source named in <field>_source (entities), else the as-of of the dataset source. "no_param_text": shown instead of the table when a where clause with op "param" or "in_param" and "optional": false names a URL param that is not set (default "No title selected. Pick one in the box above."). Records with ann_status show a small badge after the first column.',
    defaults: {
      title: 'Records',
      width: 12,
      dataset: 'entities',
      query: { sort: [{ field: 'term_end', dir: 'asc' }] },
      columns: [
        { field: 'name', label: 'Title' },
        { field: 'vendor', label: 'Vendor' },
        { field: 'term_end', label: 'Term end', type: 'date' },
        { field: 'notice_by', label: 'Notice by', type: 'date' },
        { field: 'annual_current', label: 'Annual $', type: 'money' }
      ],
      page_size: 25,
      quick_filter: true,
      show_count: true,
      row_click: 'drawer',
      total_fields: ['annual_current'],
      default_sort: { field: 'term_end', dir: 'asc' },
      highlight_field: 'term_end',
      hide_handled: false
    },
    tableView: false,
    render: render
  };

  function register() {
    if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('table', IMPL);
  }
  // index.html loads widgets before app.js (which creates SAM.widgets), so defer when the registry is not there yet.
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else document.addEventListener('DOMContentLoaded', register);
})();
