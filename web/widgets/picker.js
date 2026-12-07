/* SAM Runway widget: picker.
   A selector that writes one URL param for the view (default "vendor") so other widgets on the
   same view can filter on it with where ops "param" or "in_param".
   Modes: select (default), buttons (12 or fewer options), search (text input with a datalist). */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  var MAX_BUTTONS = 12;
  var STYLE_ID = 'picker-widget-style';
  var CSS = [
    '.picker-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }',
    '.picker-row select, .picker-row input { padding: 5px 9px; border: 1px solid var(--ring-strong); border-radius: 8px; background: var(--page); color: var(--text-primary); font-size: 12.5px; min-width: 180px; max-width: 100%; }',
    '.picker-row input { flex: 1 1 180px; }',
    '.picker-count { color: var(--text-muted); font-size: 11.5px; white-space: nowrap; }',
    '.picker-buttons { display: flex; flex-wrap: wrap; gap: 6px; }',
    '.picker-btn { display: inline-flex; flex-direction: column; align-items: flex-start; gap: 1px; padding: 5px 10px; border: 1px solid var(--ring-strong); border-radius: 8px; background: var(--surface-1); color: var(--text-secondary); font-size: 12.5px; line-height: 1.3; text-align: left; cursor: pointer; }',
    '.picker-btn:hover { background: var(--surface-2); color: var(--text-primary); }',
    '.picker-btn.active { background: var(--text-primary); color: var(--page); border-color: transparent; }',
    '.picker-btn .picker-sub { font-size: 11px; opacity: 0.75; }',
    '.picker-note { color: var(--text-muted); font-size: 11.5px; margin-top: 6px; }',
    '.picker-summary { margin-top: 10px; padding: 9px 12px; border: 1px solid var(--ring); border-radius: 9px; background: var(--surface-1); }',
    '.picker-summary .picker-title { font-weight: 600; font-size: 13px; }',
    '.picker-summary .picker-sub { color: var(--text-muted); font-size: 11.5px; margin-top: 1px; }',
    '.picker-summary .kv { margin-top: 6px; }',
    '.picker-summary .picker-actions { margin-top: 8px; display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }'
  ].join('\n');

  function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var s = document.createElement('style');
    s.id = STYLE_ID;
    s.textContent = CSS;
    document.head.appendChild(s);
  }

  // A short, human readable version of a sublabel value (ISO dates become "Jun 30, 2027").
  function fmtSub(v) {
    if (U.isBlank(v)) return '';
    if (Array.isArray(v)) return v.map(function (x) { return U.text(x); }).join(', ');
    if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}/.test(v)) return U.fmtDate(v, true);
    if (typeof v === 'object') return '';
    return U.text(v);
  }

  // Distinct options from the records. Values are de-duplicated case-insensitively;
  // the first record carrying a value supplies its label, sublabel and sort key.
  function buildOptions(records, cfg) {
    var valueField = cfg.value_field;
    var labelField = cfg.label_field || valueField;
    var subField = cfg.sublabel_field || null;
    var sortField = cfg.sort_field || subField || valueField;
    var seen = {};
    var out = [];
    records.forEach(function (rec) {
      if (!rec || typeof rec !== 'object') return;
      var raw = U.getField(rec, valueField);
      var vals = Array.isArray(raw) ? raw : [raw];
      vals.forEach(function (v) {
        if (U.isBlank(v) || typeof v === 'object') return;
        var value = String(v);
        var key = value.toLowerCase();
        if (seen[key]) { seen[key].n += 1; return; }
        var label = value;
        if (labelField !== valueField) {
          var lab = U.getField(rec, labelField);
          if (Array.isArray(lab)) lab = lab.join(', ');
          if (!U.isBlank(lab) && typeof lab !== 'object') label = U.text(lab);
        }
        var opt = {
          value: value,
          label: label,
          sublabel: subField ? U.getField(rec, subField) : null,
          sortVal: U.getField(rec, sortField),
          record: rec,
          n: 1,
          missing: false
        };
        seen[key] = opt;
        out.push(opt);
      });
    });
    return out;
  }

  function sortOptions(opts, cfg) {
    var mode = cfg.sort || 'label';
    var dir = cfg.sort_dir === 'desc' ? -1 : 1;
    function keyOf(o) {
      if (mode === 'value') return o.value;
      if (mode === 'date') return o.sortVal;
      return o.label;
    }
    opts.sort(function (a, b) {
      var ka = keyOf(a), kb = keyOf(b);
      var c;
      if (mode === 'date') {
        var da = U.parseISO(ka), db = U.parseISO(kb);
        if (!da && !db) return U.cmpVals(a.label, b.label);
        if (!da) return 1;
        if (!db) return -1;
        c = da - db;
        if (c !== 0) return c * dir;
        return U.cmpVals(a.label, b.label);
      }
      var ba = U.isBlank(ka), bb = U.isBlank(kb);
      if (ba && bb) return 0;
      if (ba) return 1;
      if (bb) return -1;
      c = U.cmpVals(ka, kb);
      if (c !== 0) return c * dir;
      return U.cmpVals(a.label, b.label);
    });
    return opts;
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

  // As-of for one date field: the source named in <field>_source (SAM.fieldAsOf, entities), else the record as-of.
  function fieldAsOf(rec, field, ds) {
    var a = (typeof SAM.fieldAsOf === 'function') ? SAM.fieldAsOf(rec, field) : null;
    return a || recAsOf(rec, ds);
  }

  // One value cell of the summary block. type: date | money | number | pct | text (default).
  // A summary field's "chip" ("all" | "future" | "none") overrides the date chip chosen from the field name.
  function summaryValue(rec, f, ds) {
    var v = U.getField(rec, f.field);
    var cell = el('span', { class: 'v' + (f.type === 'money' ? ' money' : '') });
    if (U.isBlank(v)) { cell.className += ' muted'; cell.textContent = 'none'; return cell; }
    if (f.type === 'date') cell.appendChild(SAM.dateCell(v, fieldAsOf(rec, f.field, ds), f.chip || f.field));
    else if (f.type === 'money') cell.textContent = U.fmtMoney(U.toNumber(v)) || U.text(v);
    else if (f.type === 'number') cell.textContent = U.fmtNum(U.toNumber(v)) || U.text(v);
    else if (f.type === 'pct') cell.textContent = U.fmtPct(U.toNumber(v)) || U.text(v);
    else if (Array.isArray(v)) cell.textContent = v.map(function (x) { return (x !== null && typeof x === 'object') ? JSON.stringify(x) : U.text(x); }).join('; ');
    else if (typeof v === 'object') cell.textContent = JSON.stringify(v);
    else cell.textContent = String(v);
    return cell;
  }

  function renderSummary(opt, cfg, ctx) {
    var box = el('div', { class: 'picker-summary' });
    box.appendChild(el('div', { class: 'picker-title', text: opt.label }));
    var sub = fmtSub(opt.sublabel);
    if (sub) box.appendChild(el('div', { class: 'picker-sub', text: (cfg.sublabel_label ? U.text(cfg.sublabel_label) + ': ' : '') + sub }));
    var fields = Array.isArray(cfg.summary_fields) ? cfg.summary_fields : [];
    if (fields.length && opt.record) {
      var kv = el('div', { class: 'kv' });
      fields.forEach(function (f) {
        if (!f || !f.field) return;
        kv.appendChild(el('span', { class: 'k', text: U.text(f.label) || U.text(f.field) }));
        kv.appendChild(summaryValue(opt.record, f, cfg.dataset));
      });
      box.appendChild(kv);
    }
    var actions = el('div', { class: 'picker-actions' });
    if (opt.record && typeof ctx.openRecord === 'function') {
      actions.appendChild(el('button', { class: 'btn small', type: 'button', text: 'Open details', onclick: function () {
        ctx.openRecord(opt.record, { dataset: cfg.dataset, asOf: recAsOf(opt.record, cfg.dataset), title: opt.label });
      } }));
    }
    if (opt.n > 1) actions.appendChild(el('span', { class: 'muted', text: opt.n + ' records share this value. Details show the first one.' }));
    if (actions.childNodes.length) box.appendChild(actions);
    return box;
  }

  function render(body, cfg, ctx) {
    ensureStyle();
    cfg = cfg || {};
    ctx = ctx || {};
    var param = U.text(cfg.param) || 'vendor';
    if (!cfg.dataset) {
      body.appendChild(el('div', { class: 'empty', text: 'Set "dataset" (and "value_field") in this widget config.' }));
      return;
    }
    if (!cfg.value_field) {
      body.appendChild(el('div', { class: 'empty', text: 'Set "value_field": the field whose distinct values become the options.' }));
      return;
    }

    var records = [];
    try { records = SAM.query(cfg.dataset, cfg.query, ctx, { noLimit: true }); } catch (e) { records = []; }
    if (!Array.isArray(records)) records = [];

    var opts = sortOptions(buildOptions(records, cfg), cfg);
    var count = opts.length;
    var current = U.text((ctx.params || {})[param]);
    var currentLower = current.toLowerCase();
    var selected = null;
    for (var i = 0; i < opts.length; i++) {
      if (opts[i].value.toLowerCase() === currentLower) { selected = opts[i]; break; }
    }
    var missing = current !== '' && !selected;
    if (missing) {
      selected = { value: current, label: current, sublabel: null, sortVal: null, record: null, n: 0, missing: true };
      opts = [selected].concat(opts);
    }
    if (!count && current === '') {
      body.appendChild(el('div', { class: 'empty', text: 'No options: no records in "' + cfg.dataset + '" have a value in "' + cfg.value_field + '" (check the query and the active filters).' }));
      return;
    }

    var mode = cfg.mode || 'select';
    var modeNote = null;
    if (mode === 'buttons' && count > MAX_BUTTONS) {
      mode = 'select';
      modeNote = 'Shown as a list because there are more than ' + MAX_BUTTONS + ' options.';
    }
    var placeholder = U.text(cfg.placeholder) || 'Choose ...';
    var aria = U.text(cfg.title) || param;

    function setValue(v) {
      if (typeof ctx.setParam !== 'function') return;
      ctx.setParam(param, (v === null || v === undefined) ? '' : String(v));
    }

    var row = el('div', { class: 'picker-row' });

    if (mode === 'buttons') {
      var wrap = el('div', { class: 'picker-buttons', role: 'group', 'aria-label': aria });
      opts.forEach(function (o) {
        var active = (o === selected);
        var sub = o.missing ? '(not in the current data)' : fmtSub(o.sublabel);
        var b = el('button', {
          type: 'button',
          class: 'picker-btn' + (active ? ' active' : ''),
          'aria-pressed': active ? 'true' : 'false',
          onclick: function () { setValue(active ? '' : o.value); }
        });
        b.appendChild(el('span', { text: o.label }));
        if (sub) b.appendChild(el('span', { class: 'picker-sub', text: sub }));
        U.bindTip(b, function () {
          return {
            title: o.label,
            lines: [sub || null, o.missing ? null : (o.n + (o.n === 1 ? ' record' : ' records')), active ? 'Click to clear' : 'Click to select']
          };
        });
        wrap.appendChild(b);
      });
      row.appendChild(wrap);
    } else if (mode === 'search') {
      var listId = 'picker-list-' + String(cfg.id || param).replace(/[^A-Za-z0-9_-]/g, '_') + '-' + Math.floor(Math.random() * 1e6);
      var inp = el('input', { type: 'text', list: listId, placeholder: placeholder, 'aria-label': aria, autocomplete: 'off' });
      inp.value = selected ? selected.label : '';
      var dl = el('datalist', { id: listId });
      opts.forEach(function (o) {
        if (o.missing) return;
        var sub = fmtSub(o.sublabel);
        var dopt = el('option', { value: o.label });
        if (sub) dopt.textContent = sub;
        dl.appendChild(dopt);
      });
      var resolve = function (txt) {
        var t = U.text(txt).trim();
        if (!t) return '';
        var lower = t.toLowerCase();
        for (var k = 0; k < opts.length; k++) {
          if (opts[k].missing) continue;
          if (opts[k].label.toLowerCase() === lower || opts[k].value.toLowerCase() === lower) return opts[k].value;
        }
        return t;
      };
      var apply = function () {
        var v = resolve(inp.value);
        if (v.toLowerCase() === currentLower) return;
        setValue(v);
      };
      inp.addEventListener('change', apply);
      inp.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') { e.preventDefault(); apply(); }
      });
      row.appendChild(inp);
      row.appendChild(dl);
    } else {
      var sel = el('select', { 'aria-label': aria });
      sel.appendChild(el('option', { value: '', text: placeholder }));
      opts.forEach(function (o) {
        var t = o.label;
        var sub = fmtSub(o.sublabel);
        if (sub) t += ' (' + sub + ')';
        if (o.missing) t += ' (not in the current data)';
        sel.appendChild(el('option', { value: o.value, text: t, selected: o === selected }));
      });
      sel.addEventListener('change', function () { setValue(sel.value); });
      row.appendChild(sel);
    }

    row.appendChild(el('span', { class: 'picker-count', text: '(' + count + (count === 1 ? ' option)' : ' options)') }));
    if (current !== '') {
      row.appendChild(el('button', {
        class: 'btn small', type: 'button',
        text: U.text(cfg.clear_label) || 'Clear',
        title: 'Clear the "' + param + '" selection',
        onclick: function () { setValue(''); }
      }));
    }
    body.appendChild(row);

    if (modeNote) body.appendChild(el('div', { class: 'picker-note', text: modeNote }));
    if (missing) body.appendChild(el('div', { class: 'picker-note', text: '"' + current + '" is selected but is not in the current data. Clear it or choose another option.' }));
    if (cfg.show_summary !== false && selected && !missing) body.appendChild(renderSummary(selected, cfg, ctx));
  }

  SAM.widgets.register('picker', {
    label: 'Picker',
    description: 'Choose a value (for example a vendor) that other widgets on the view filter on.',
    help: 'Picker fields: "param" (URL param to set, default "vendor"; other widgets filter with where ops "param" or "in_param"), ' +
      '"dataset" (where the options come from), "query" (optional, restricts the records that supply options), ' +
      '"value_field" (field whose distinct values are the options), "label_field" (shown text, default value_field), ' +
      '"sublabel_field" (optional, shown muted, for example "term_end"), "sublabel_label" (optional prefix for the sublabel in the summary), ' +
      '"sort": "label" | "value" | "date" with "sort_field" (default sublabel_field, then value_field) and "sort_dir": "asc" | "desc", ' +
      '"placeholder" (default "Choose ..."), "mode": "select" (default) | "buttons" (12 or fewer options, otherwise falls back to select) | "search" (text input with suggestions, for long lists), ' +
      '"show_summary" (default true: shows the selected record with "summary_fields" and an Open details button), ' +
      '"summary_fields": [{"field", "label", "type": "date" | "money" | "number" | "pct" | "text", "chip": "all" | "future" | "none" (date chip override)}], ' +
      '"clear_label" (default "Clear"). Options are de-duplicated (case-insensitive) and the count is shown. ' +
      'A current param value missing from the options is still shown as selected with the note "(not in the current data)". Choosing the empty option clears the param.',
    defaults: {
      title: 'Pick a vendor',
      width: 4,
      param: 'vendor',
      dataset: 'entities',
      value_field: 'vendor',
      label_field: 'vendor',
      sublabel_field: 'term_end',
      sort: 'label',
      mode: 'select',
      placeholder: 'Choose a vendor ...',
      show_summary: true,
      summary_fields: [
        { field: 'name', label: 'Title', type: 'text' },
        { field: 'term_end', label: 'Term end', type: 'date' },
        { field: 'notice_by', label: 'Notice by', type: 'date' },
        { field: 'annual_current', label: 'Annual $', type: 'money' }
      ],
      clear_label: 'Clear'
    },
    tableView: false,
    render: render
  });
})();
