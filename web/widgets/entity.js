/* SAM Runway widget: entity
   A detail card for one record (usually a unified title from the "entities" dataset), selected by a URL param.
   When nothing is selected, or the selection matches nothing, it shows a short quick-pick list instead.
   Plain browser JavaScript (ES2015 level), no build step. Registers through SAM.widgets.register. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  // ------------------------------------------------------------------ defaults
  var DEFAULT_FIELDS = [
    { field: 'name', label: 'Title', type: 'text' },
    { field: 'vendor', label: 'Vendor', type: 'text' },
    { field: 'kind', label: 'Kind', type: 'text' },
    { field: 'sam_owner', label: 'SAM owner', type: 'text' },
    { field: 'service_owner', label: 'Service owner', type: 'text' },
    { field: 'status', label: 'Status', type: 'badge' },
    { field: 'term_start', label: 'Term start', type: 'date' },
    { field: 'term_end', label: 'Term end', type: 'date' },
    { field: 'notice_by', label: 'Notice by', type: 'date' },
    { field: 'auto_renew', label: 'Auto renew', type: 'text' },
    { field: 'annual_current', label: 'Annual (current)', type: 'money' },
    { field: 'annual_previous', label: 'Annual (previous)', type: 'money' },
    { field: 'fy_dollars', label: 'FY dollars', type: 'money' },
    { field: 'po', label: 'PO', type: 'list' },
    { field: 'sn_numbers', label: 'ServiceNow numbers', type: 'list' },
    { field: 'evidence', label: 'Evidence', type: 'list' },
    { field: 'sources', label: 'Sources', type: 'list' }
  ];
  // Money by field name: a whole money word (or a $ sign), and none of the count or size words.
  var MONEY_NAME = /(^|[_ ]|sub)(price|total|amount|spend|cost|fee|annual|dollars)([_ ]|$)|\$/i;
  var NOT_MONEY_NAME = /bytes|count|size|qty|quantity|_id|days|months|year/i;
  function isMoneyName(field) { var f = String(field); return MONEY_NAME.test(f) && !NOT_MONEY_NAME.test(f); }
  var BADGE_CLASS = /^b-(good|warning|serious|critical|neutral|info|req)$/;

  // ------------------------------------------------------------------ style (only what this widget needs)
  var STYLE_ID = 'ent-style';
  function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = '' +
      '.ent-head{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;margin:0 0 2px}' +
      '.ent-head .ent-name{font-size:15px;font-weight:650;letter-spacing:-0.01em;margin:0;min-width:0;word-break:break-word}' +
      '.ent-sub{color:var(--text-secondary);font-size:12px;margin:0 0 10px}' +
      '.ent-badge{display:inline-block;padding:0 7px;border-radius:10px;font-size:11px;line-height:1.6;border:1px solid var(--ring);color:var(--text-secondary);white-space:nowrap;vertical-align:middle;margin-right:4px}' +
      '.ent-actions{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0 6px}' +
      '.ent-sources{color:var(--text-muted);font-size:11.5px;margin-top:10px}' +
      '.ent-raw{margin-top:10px}' +
      '.ent-raw summary{cursor:pointer;color:var(--text-secondary);font-size:12px}' +
      '.ent-raw .kv{margin-top:6px}' +
      '.ent-quickhead{color:var(--text-muted);font-size:11.5px;margin-top:2px}' +
      '.ent-quick{list-style:none;margin:4px 0 0;padding:0;display:flex;flex-direction:column}' +
      '.ent-quick li{display:grid;grid-template-columns:1fr auto;gap:10px;align-items:baseline;padding:4px 0;border-bottom:1px solid var(--grid);font-size:12.5px}' +
      '.ent-quick li:last-child{border-bottom:none}' +
      '.ent-quick .ent-qv{color:var(--text-muted);font-size:11.5px;margin-left:6px}' +
      '.ent-quick .ent-qd{color:var(--text-secondary);font-size:11.5px;white-space:nowrap;font-variant-numeric:tabular-nums}' +
      '.ent-path{font-family:var(--mono);font-size:11.5px;word-break:break-all}';
    document.head.appendChild(el('style', { id: STYLE_ID, text: css }));
  }

  // ------------------------------------------------------------------ small helpers
  function humanize(f) {
    var s = String(f).replace(/[_.]+/g, ' ').trim();
    return s ? s.charAt(0).toUpperCase() + s.slice(1) : String(f);
  }
  function joinList(v) {
    if (Array.isArray(v)) {
      return v.map(function (x) { return (x !== null && typeof x === 'object') ? JSON.stringify(x) : U.text(x); })
        .filter(function (x) { return x !== ''; }).join(', ');
    }
    if (v !== null && typeof v === 'object') return JSON.stringify(v);
    if (typeof v === 'boolean') return v ? 'Yes' : 'No';
    return U.text(v);
  }
  function looksLikePath(s) {
    return typeof s === 'string' && (/^[A-Za-z]:\\/.test(s) || /^\\\\/.test(s) || /^https?:\/\//i.test(s));
  }
  function pathNode(p) {
    var name = String(p).split(/[\\/]/).pop() || String(p);
    return el('a', { href: '#', class: 'ent-path', text: name, title: p, onclick: function (e) { e.preventDefault(); if (typeof SAM.openPath === 'function') SAM.openPath(p); } });
  }
  function paramSetter(ctx) {
    if (ctx && typeof ctx.setParam === 'function') return ctx.setParam;
    if (typeof SAM.setParam === 'function') return SAM.setParam;
    return function () {};
  }
  function toast(msg, isErr) { if (typeof SAM.toast === 'function') SAM.toast(msg, isErr); }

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

  /* Map a source label from a *_source field ("Renewals sheet", "Contract matrix (executed paper)")
     to that source's as_of: matches the source short name, label or id. Used only when core.js has no SAM.fieldAsOf. */
  function sourceAsOfByLabel(label) {
    if (U.isBlank(label) || typeof label !== 'string') return null;
    var base = label.split(' (')[0].trim().toLowerCase();
    if (!base || typeof SAM.sourceStatuses !== 'function') return null;
    var list = SAM.sourceStatuses() || [];
    var hit = null;
    list.forEach(function (s) {
      if (hit || !s) return;
      var names = [s.short, s.label, s.id].filter(function (x) { return !U.isBlank(x); }).map(function (x) { return String(x).toLowerCase(); });
      if (names.indexOf(base) >= 0) hit = s;
    });
    if (!hit) list.forEach(function (s) { if (!hit && s && s.short && base.indexOf(String(s.short).toLowerCase() + ' ') === 0) hit = s; });
    return (hit && hit.as_of && U.parseISO(hit.as_of)) ? hit.as_of : null;
  }
  var FIELD_SOURCE_ALIASES = { end_date: ['end_date_source', 'term_end_source'] };
  /* As-of date for one date field of a card record: the source named in <field>_source (entities mix
     sources per field), else the record's own as-of (record as_of or its dataset's source), else null. */
  function fieldAsOf(rec, field, ds) {
    var a = null;
    if (typeof SAM.fieldAsOf === 'function') a = SAM.fieldAsOf(rec, field);
    else if (rec && field) {
      var keys = FIELD_SOURCE_ALIASES[field] || [field + '_source'];
      for (var i = 0; i < keys.length && !a; i++) a = sourceAsOfByLabel(U.getField(rec, keys[i]));
    }
    return a || recAsOf(rec, ds);
  }

  // ------------------------------------------------------------------ badges (status colors only through b-* classes)
  function badgeClass(value, map) {
    var s = U.text(value).trim().toLowerCase();
    if (map && typeof map === 'object') {
      var keys = Object.keys(map);
      for (var i = 0; i < keys.length; i++) {
        if (String(keys[i]).trim().toLowerCase() === s) {
          var cls = String(map[keys[i]]);
          return BADGE_CLASS.test(cls) ? cls : 'b-info';
        }
      }
    }
    if (!s) return 'b-neutral';
    if (/^req in progress$/.test(s)) return 'b-req';
    if (/blocked|overdue|critical|expired|lapsed|past due/.test(s)) return 'b-critical';
    if (/not renewing|cancel|terminat|retired|inactive|closed|ended/.test(s)) return 'b-neutral';
    if (/risk|waiting|pending|expiring|soon|hold|review/.test(s)) return 'b-warning';
    if (/active|current|on track|done|renewed|good|complete|signed/.test(s)) return 'b-good';
    return 'b-info';
  }
  function badge(value, map) {
    return el('span', { class: 'badge ent-badge ' + badgeClass(value, map), text: U.text(value) });
  }

  // ------------------------------------------------------------------ value cells
  function inferType(name, v) {
    if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}/.test(v)) return 'date';
    var moneyShape = typeof v === 'number' ||
      (typeof v === 'string' && /^\s*[-$]?[\d,]+(\.\d+)?\s*$/.test(v)) ||
      (v !== null && typeof v === 'object' && !Array.isArray(v));
    if (isMoneyName(name) && moneyShape) return 'money';
    if (Array.isArray(v)) return 'list';
    return 'text';
  }
  function moneyText(x) {
    var n = U.toNumber(x);
    return n === null ? joinList(x) : U.fmtMoney(n);
  }
  function moneyNode(v) {
    var cell = el('span', { class: 'v money' });
    if (Array.isArray(v)) {
      cell.textContent = v.map(moneyText).join(', ');
    } else if (v !== null && typeof v === 'object') {
      cell.textContent = Object.keys(v).map(function (k) { return k + ': ' + moneyText(v[k]); }).join('; ');
    } else {
      cell.textContent = moneyText(v);
    }
    return cell;
  }
  function dateNode(v, field, asOf) {
    var cell = el('span', { class: 'v' });
    if (Array.isArray(v)) v = v[0];
    if (U.parseISO(v)) {
      if (typeof SAM.dateCell === 'function') cell.appendChild(SAM.dateCell(v, asOf || null, field));
      else cell.textContent = U.fmtDate(v, true);
    } else {
      cell.textContent = joinList(v);
    }
    return cell;
  }
  function valueNode(type, v, cfg, field, asOf) {
    var cell;
    var n;
    switch (type) {
      case 'money':
        return moneyNode(v);
      case 'date':
        return dateNode(v, field, asOf);
      case 'list':
        return el('span', { class: 'v', text: joinList(v) });
      case 'badge':
        cell = el('span', { class: 'v' });
        (Array.isArray(v) ? v : [v]).forEach(function (x) { if (!U.isBlank(x)) cell.appendChild(badge(x, cfg.badge_map)); });
        return cell;
      case 'number':
        n = U.toNumber(v);
        return el('span', { class: 'v num', text: n === null ? joinList(v) : U.fmtNum(n) });
      case 'pct':
        n = U.toNumber(v);
        return el('span', { class: 'v num', text: n === null ? joinList(v) : U.fmtPct(n) });
      case 'path':
        cell = el('span', { class: 'v' });
        (Array.isArray(v) ? v : [v]).forEach(function (p, i) {
          if (U.isBlank(p)) return;
          if (i > 0) cell.appendChild(document.createTextNode(' '));
          cell.appendChild(typeof p === 'string' ? pathNode(p) : el('span', { text: joinList(p) }));
        });
        return cell;
      default:
        cell = el('span', { class: 'v' });
        if (looksLikePath(v)) cell.appendChild(pathNode(v));
        else cell.textContent = joinList(v);
        return cell;
    }
  }

  // ------------------------------------------------------------------ field config
  function normFields(list) {
    var out = [];
    (Array.isArray(list) ? list : []).forEach(function (f) {
      if (typeof f === 'string' && f) out.push({ field: f, label: humanize(f), type: null });
      else if (f && typeof f === 'object' && f.field) {
        out.push({
          field: String(f.field), label: f.label ? String(f.label) : humanize(f.field), type: f.type ? String(f.type) : null,
          chip: (f.chip === 'all' || f.chip === 'future' || f.chip === 'none') ? f.chip : null
        });
      }
    });
    return out;
  }

  // ------------------------------------------------------------------ lookup
  function isRec(r) { return r !== null && typeof r === 'object' && !Array.isArray(r); }
  function sameKey(v, p) {
    if (U.isBlank(v)) return false;
    var target = String(p).trim().toLowerCase();
    var arr = Array.isArray(v) ? v : [v];
    return arr.some(function (x) { return !U.isBlank(x) && String(x).trim().toLowerCase() === target; });
  }
  function findRecord(records, fieldNames, value) {
    for (var i = 0; i < fieldNames.length; i++) {
      var f = fieldNames[i];
      for (var j = 0; j < records.length; j++) {
        if (isRec(records[j]) && sameKey(U.getField(records[j], f), value)) return records[j];
      }
    }
    return null;
  }

  // ------------------------------------------------------------------ quick list (nearest future date first)
  function sortForQuickList(records, sortField) {
    var scored = records.filter(isRec).map(function (r) {
      var dv = U.getField(r, sortField);
      if (Array.isArray(dv)) dv = dv[0];
      var d = U.daysTo(dv);
      var bucket = d === null ? 2 : (d >= 0 ? 0 : 1);   // future first, then past (most recent first), then no date
      return { r: r, d: d, bucket: bucket };
    });
    scored.sort(function (a, b) {
      if (a.bucket !== b.bucket) return a.bucket - b.bucket;
      if (a.bucket === 0) return a.d - b.d;
      if (a.bucket === 1) return b.d - a.d;
      return U.cmpVals(U.text(a.r.name), U.text(b.r.name));
    });
    return scored;
  }
  function pickSortField(records, configured) {
    if (typeof configured === 'string' && configured) return configured;
    function has(f) { return records.some(function (r) { return !U.isBlank(U.getField(r, f)); }); }
    if (has('term_end')) return 'term_end';
    if (has('end_date')) return 'end_date';
    return 'term_end';
  }
  function quickListNode(records, cfg, ctx, dataset, poolCount) {
    var sortField = pickSortField(records, cfg.quick_list_sort_field);
    var limit = Math.max(1, Math.min(50, Math.round(+cfg.quick_list_limit) || 12));
    var matchField = cfg.match_field || 'id';
    var param = cfg.param || 'entity';
    var setParam = paramSetter(ctx);
    var box = el('div', { class: 'ent-quickwrap' });
    if (!records.length) {
      var emptyMsg = (poolCount > 0)
        ? 'No records match the current filters. Clear the filters to pick a title.'
        : 'Dataset "' + dataset + '" has no records to pick from.';
      box.appendChild(el('div', { class: 'empty', text: emptyMsg }));
      return box;
    }
    var rows = sortForQuickList(records, sortField).slice(0, limit);
    box.appendChild(el('div', { class: 'ent-quickhead', text: 'Nearest ' + humanize(sortField).toLowerCase() + ' first, showing ' + rows.length + ' of ' + records.length + '.' }));
    var ul = el('ul', { class: 'ent-quick' });
    rows.forEach(function (row) {
      var r = row.r;
      var key = U.getField(r, matchField);
      if (Array.isArray(key)) key = key[0];
      var name = U.text(r.name) || U.text(r.title) || U.text(key) || '(untitled)';
      var vendor = U.text(r.vendor);
      var dv = U.getField(r, sortField);
      if (Array.isArray(dv)) dv = dv[0];
      var dateTxt = U.parseISO(dv) ? U.fmtDate(dv, true) + ', ' + U.countdown(dv) : 'no ' + humanize(sortField).toLowerCase();
      var link = el('a', {
        href: '#', text: name, title: 'Show ' + name + (vendor ? ' (' + vendor + ')' : ''),
        onclick: function (e) {
          e.preventDefault();
          if (U.isBlank(key)) { toast('This record has no "' + matchField + '" value to select by.', true); return; }
          setParam(param, String(key));
        }
      });
      var left = el('span', {}, [link]);
      if (vendor && vendor !== name) left.appendChild(el('span', { class: 'ent-qv', text: vendor }));
      ul.appendChild(el('li', {}, [left, el('span', { class: 'ent-qd', text: dateTxt })]));
    });
    box.appendChild(ul);
    return box;
  }

  // ------------------------------------------------------------------ the card
  function renderCard(body, rec, cfg, ctx, dataset) {
    var fields = normFields(cfg.fields && cfg.fields.length ? cfg.fields : DEFAULT_FIELDS);
    var showLinks = cfg.show_links !== false;
    var showAnn = cfg.show_annotations !== false;
    var showSrc = cfg.show_sources !== false;
    var showRaw = cfg.show_raw === true;
    var showDetails = cfg.show_details !== false;
    var matchField = cfg.match_field || 'id';
    var param = cfg.param || 'entity';
    var setParam = paramSetter(ctx);

    // headline
    var keyVal = U.getField(rec, matchField);
    var name = U.text(rec.name) || U.text(rec.title) || joinList(keyVal) || '(untitled)';
    var head = el('div', { class: 'ent-head' }, [el('div', { class: 'ent-name', text: name })]);
    if (!U.isBlank(rec.ann_status)) head.appendChild(badge(rec.ann_status, cfg.badge_map));
    body.appendChild(head);
    var subParts = [];
    if (!U.isBlank(rec.vendor) && U.text(rec.vendor) !== name) subParts.push(U.text(rec.vendor));
    if (!U.isBlank(rec.kind)) subParts.push(joinList(rec.kind));
    if (subParts.length) body.appendChild(el('div', { class: 'ent-sub', text: subParts.join(', ') }));

    // key/value grid
    var kv = el('div', { class: 'kv' });
    var shown = {};
    var count = 0;
    fields.forEach(function (f) {
      shown[f.field] = true;
      var v = U.getField(rec, f.field);
      if (U.isBlank(v)) return;
      var type = f.type || inferType(f.field, v);
      kv.appendChild(el('span', { class: 'k', text: f.label }));
      kv.appendChild(valueNode(type, v, cfg, f.chip || f.field, type === 'date' ? fieldAsOf(rec, f.field, dataset) : null));
      count++;
    });
    if (count) body.appendChild(kv);
    else body.appendChild(el('div', { class: 'empty', text: 'None of the configured fields have a value on this record.' }));

    // actions: links, drawer, clear
    var actions = el('div', { class: 'ent-actions' });
    if (showLinks && rec._links && typeof rec._links === 'object' && !Array.isArray(rec._links)) {
      Object.keys(rec._links).forEach(function (k) {
        var p = rec._links[k];
        if (typeof p !== 'string' || !p) return;
        if (/\.md$/i.test(p) && typeof SAM.viewTextFile === 'function') {
          actions.appendChild(el('button', { class: 'btn small', text: 'View ' + k, title: p, onclick: function () { SAM.viewTextFile(p, k); } }));
        }
        if (typeof SAM.openPath === 'function') {
          actions.appendChild(el('button', { class: 'btn small', text: (SAM.state && SAM.state.static ? 'Copy path: ' : 'Open ') + k, title: p, onclick: function () { SAM.openPath(p); } }));
        }
      });
    }
    if (showDetails && ctx && typeof ctx.openRecord === 'function') {
      actions.appendChild(el('button', { class: 'btn small ghost', text: 'All fields', title: 'Open the details drawer for this record', onclick: function () { ctx.openRecord(rec, { dataset: dataset, asOf: recAsOf(rec, dataset), title: name }); } }));
    }
    actions.appendChild(el('button', { class: 'btn small ghost', text: 'Clear selection', title: 'Remove the ' + param + ' param from the URL', onclick: function () { setParam(param, ''); } }));
    body.appendChild(actions);

    // annotations
    if (showAnn && typeof SAM.annotationEditor === 'function') {
      var key = !U.isBlank(rec.annotation_key) ? rec.annotation_key : rec.id;
      if (Array.isArray(key)) key = key[0];
      if (!U.isBlank(key)) {
        try { body.appendChild(SAM.annotationEditor(String(key), rec)); }
        catch (e) { body.appendChild(el('div', { class: 'empty', text: 'Notes editor unavailable: ' + (e && e.message ? e.message : String(e)) })); }
      }
    }

    // sources with as-of
    if (showSrc) {
      var srcs = rec.sources;
      if (typeof srcs === 'string') srcs = [srcs];
      if (Array.isArray(srcs) && srcs.length) {
        var parts = srcs.map(function (s) {
          var id = (s && typeof s === 'object') ? U.text(s.id || s.source || s.dataset || s.name) : U.text(s);
          if (!id) return joinList(s);
          var st = (typeof SAM.sourceFor === 'function') ? SAM.sourceFor(id) : null;
          if (!st) return id;
          var label = st.short || st.label || st.id || id;
          return label + (st.as_of ? ' (as of ' + U.fmtDate(st.as_of, true) + ')' : ' (as of unknown)');
        });
        body.appendChild(el('div', { class: 'ent-sources', text: 'Sources: ' + parts.join('; ') }));
      }
    }

    // raw: everything else
    if (showRaw) {
      var det = el('details', { class: 'ent-raw' }, [el('summary', { text: 'All other fields' })]);
      var raw = el('div', { class: 'kv' });
      var n = 0;
      Object.keys(rec).forEach(function (k) {
        if (shown[k] || k.charAt(0) === '_') return;
        var v = rec[k];
        if (U.isBlank(v)) return;
        raw.appendChild(el('span', { class: 'k', text: k }));
        var rawType = inferType(k, v);
        raw.appendChild(valueNode(rawType, v, cfg, k, rawType === 'date' ? fieldAsOf(rec, k, dataset) : null));
        n++;
      });
      det.appendChild(n ? raw : el('div', { class: 'empty', text: 'Nothing else on this record.' }));
      body.appendChild(det);
    }
  }

  // ------------------------------------------------------------------ render
  function render(body, cfg, ctx) {
    ensureStyle();
    cfg = cfg || {};
    ctx = ctx || {};
    var dataset = cfg.dataset || 'entities';
    var param = cfg.param || 'entity';
    var matchField = cfg.match_field || 'id';
    var value = (ctx.params || {})[param];

    var all = SAM.datasets() || {};
    if (!Array.isArray(all[dataset])) {
      body.appendChild(el('div', { class: 'empty', text: 'Dataset "' + dataset + '" is not loaded. See Settings for the datasets available.' }));
      return;
    }

    // lookup pool ignores global filters so the selected record always shows; the quick list respects them
    var pool, listRecords;
    try { pool = SAM.query(dataset, cfg.query, ctx, { noLimit: true, skipGlobalFilters: true }); } catch (e1) { pool = []; }
    try { listRecords = SAM.query(dataset, cfg.query, ctx, { noLimit: true }); } catch (e2) { listRecords = []; }
    if (!Array.isArray(pool)) pool = [];
    if (!Array.isArray(listRecords)) listRecords = [];
    // drop anything that is not a plain object so one malformed row cannot break the whole card
    pool = pool.filter(isRec);
    listRecords = listRecords.filter(isRec);

    if (missingRequiredParam(cfg.query, ctx.params)) {
      body.appendChild(el('div', { class: 'empty', text: noParamText(cfg) }));
      return;
    }

    if (U.isBlank(value)) {
      var hint = cfg.quick_list_hint || ('No ' + param + ' selected. Use the search box above, or pick a title below.');
      body.appendChild(el('div', { class: 'empty', text: hint }));
      body.appendChild(quickListNode(listRecords, cfg, ctx, dataset, pool.length));
      return;
    }

    var fieldsToTry = [matchField];
    var fb = cfg.fallback_dataset_field;
    var fbDataset = null, fbField = null;
    if (typeof fb === 'string' && fb) fieldsToTry.push(fb);
    else if (Array.isArray(fb)) fb.forEach(function (f) { if (typeof f === 'string' && f) fieldsToTry.push(f); });
    else if (fb && typeof fb === 'object' && typeof fb.dataset === 'string' && fb.dataset) {
      fbDataset = fb.dataset;
      fbField = (typeof fb.field === 'string' && fb.field) ? fb.field : matchField;
    }

    var rec = findRecord(pool, fieldsToTry, value);
    var recDataset = dataset;
    if (!rec && fbDataset && Array.isArray(all[fbDataset])) {
      var pool2;
      try { pool2 = SAM.query(fbDataset, null, ctx, { noLimit: true, skipGlobalFilters: true }); } catch (e3) { pool2 = []; }
      if (!Array.isArray(pool2)) pool2 = [];
      rec = findRecord(pool2.filter(isRec), [fbField], value);
      if (rec) recDataset = fbDataset;
    }
    if (!rec) {
      body.appendChild(el('div', { class: 'empty', text: 'No record in "' + dataset + '" has ' + matchField + ' equal to "' + String(value) + '". Pick one below.' }));
      body.appendChild(quickListNode(listRecords, cfg, ctx, dataset, pool.length));
      return;
    }
    renderCard(body, rec, cfg, ctx, recDataset);
  }

  // ------------------------------------------------------------------ register
  var HELP = [
    'entity: a detail card for one record chosen by a URL param (usually a title from "entities").',
    '"dataset" (default "entities"): dataset to look in.',
    '"param" (default "entity"): URL param whose value selects the record, for example #/vendor?entity=adobe-cc.',
    '"match_field" (default "id"): field compared (case-insensitive) with the param value; array fields match any element.',
    '"fallback_dataset_field" (optional): tried when match_field finds nothing. Either a field name (or list of names) in the same dataset, for example "aliases", or {"dataset": "other", "field": "id"} to look in a second dataset.',
    '"fields": [{"field", "label", "type": "text|money|date|list|badge|pct|number|path", "chip": "all|future|none" (date chip override)}] or plain field-name strings. Date chips use the as-of of the source named in <field>_source (end_date also reads term_end_source), else the record as-of, else none. Default: name, vendor, kind, sam_owner, service_owner, status, term_start, term_end, notice_by, auto_renew, annual_current, annual_previous, fy_dollars, po, sn_numbers, evidence, sources. Blank values are skipped; a missing type is inferred.',
    '"show_links" (default true): one button per key in record._links (Open via SAM.openPath; .md paths also get a View button).',
    '"show_annotations" (default true): notes editor keyed by record.annotation_key, or record.id when there is none.',
    '"show_sources" (default true): muted line listing record.sources with the as-of date of each source.',
    '"show_raw" (default false): collapsible "All other fields" section with every field not already shown.',
    '"show_details" (default true): an "All fields" button that opens the details drawer.',
    '"quick_list_sort_field" (default "term_end", or "end_date" when no record has a term_end): date field used to order the quick-pick list, nearest future date first, then past dates, then undated.',
    '"quick_list_limit" (default 12, max 50): how many records the quick-pick list shows.',
    '"quick_list_hint" (optional): text shown above the quick-pick list when nothing is selected.',
    '"badge_map" (optional): {"Status value": "b-good|b-warning|b-serious|b-critical|b-neutral|b-info|b-req"} to override badge colors for exact status values.',
    '"query" (optional): the usual where/any/sort/derive spec applied before lookup. The lookup ignores global view filters; the quick-pick list respects them.',
    '"no_param_text" (optional): shown instead of the card when a where clause in "query" with op "param" or "in_param" and "optional": false names a URL param that is not set (default "No title selected. Pick one in the box above.").'
  ].join('\n');

  var IMPL = {
    label: 'Title details',
    description: 'Detail card for the title selected by a URL param, with links, notes, and sources.',
    help: HELP,
    defaults: {
      title: 'Title details', width: 6, dataset: 'entities', param: 'entity', match_field: 'id',
      show_links: true, show_annotations: true, show_sources: true, show_raw: false, show_details: true,
      quick_list_limit: 12
    },
    tableView: false,
    render: function (body, cfg, ctx) {
      try {
        render(body, cfg, ctx);
      } catch (e) {
        U.clear(body);
        body.appendChild(el('div', { class: 'empty', text: 'Could not render this record: ' + (e && e.message ? e.message : String(e)) }));
        if (window.console) console.error('entity widget', e);
      }
    }
  };

  // core.js defines SAM.widgets before any widget file loads, so this registers immediately; the deferred path is only a safety net.
  function register() {
    if (SAM.widgets && typeof SAM.widgets.register === 'function') {
      SAM.widgets.register('entity', IMPL);
      return true;
    }
    return false;
  }
  if (!register()) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
    else setTimeout(register, 0);
  }
})();
