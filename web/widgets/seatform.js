/* SAM Runway widget: seatform.
   A compact form for the seat counts of one per-seat product (Primary and Regulated tenants, Standard and Premium
   licenses), saved as dated entries in config/annotations.json (item "ai:seats"), plus the cost figures those counts
   imply against the purchase order: monthly and annual run rate, projected spend to the term end, and the room left
   before the change order and under the not-to-exceed. The figures use the same arithmetic as the server model.
   The product name, rates and purchase-order figures all come from dashboard.json "seat_cost"; when it holds no
   rates the widget says what to configure instead of showing figures. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  // numeric keys of "seat_cost"; all default to 0 (not set). term_end (ISO date) and product_name are read apart.
  var NUM_KEYS = ['standard_rate', 'premium_rate', 'extra_usage', 'nte', 'change_order_trigger',
    'invoiced_to_date', 'invoiced_standard', 'invoiced_premium'];
  var FIELDS = [
    { key: 'primary_standard', label: 'Primary, Standard' },
    { key: 'primary_premium', label: 'Primary, Premium' },
    { key: 'regulated_standard', label: 'Regulated, Standard' },
    { key: 'regulated_premium', label: 'Regulated, Premium' }
  ];
  var DAYS_PER_MONTH = 30.44;

  var CSS =
    '.sf-form { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: flex-end; }\n' +
    '.sf-form label { display: flex; flex-direction: column; gap: 3px; font-size: 11.5px; color: var(--text-secondary); }\n' +
    '.sf-form input { width: 112px; padding: 5px 8px; border: 1px solid var(--ring-strong); border-radius: 7px; background: var(--page); color: var(--text-primary); font-variant-numeric: tabular-nums; }\n' +
    '.sf-form input[type="date"] { width: 140px; }\n' +
    '.sf-form .sf-wide input { width: 130px; }\n' +
    '.sf-form .sf-actions { display: flex; gap: 8px; align-items: center; }\n' +
    '.sf-form .sf-msg { font-size: 11.5px; color: var(--text-muted); }\n' +
    '.sf-tiles { margin-top: 12px; }\n' +
    '.sf-basis { margin-top: 8px; font-size: 11.5px; color: var(--text-muted); max-width: 120ch; }\n' +
    '.sf-hist { margin-top: 8px; font-size: 12px; }\n' +
    '.sf-hist summary { cursor: pointer; color: var(--text-secondary); }\n';
  if (document.head && !document.getElementById('seatform-style')) {
    document.head.appendChild(el('style', { id: 'seatform-style', text: CSS }));
  }

  /* dashboard.json "seat_cost" as numbers (0 when a key is missing or unreadable), plus term_end (an ISO date or ''; the
     token "{FY_END}" is resolved by SAM.fyDate),
     product_name (default "AI assistant") and priced: true once at least one seat rate is set. */
  function cost() {
    var c = {}, cfg = (SAM.cfg() || {}).seat_cost || {};
    NUM_KEYS.forEach(function (k) { var n = U.toNumber(cfg[k]); c[k] = (n === null || isNaN(n) || n < 0) ? 0 : n; });
    var end = SAM.fyDate(cfg.term_end);   // "{FY_END}" follows the current fiscal year
    c.term_end = (typeof end === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(end)) ? end : '';
    c.product_name = (typeof cfg.product_name === 'string' && cfg.product_name.trim()) ? cfg.product_name.trim() : 'AI assistant';
    c.priced = c.standard_rate > 0 || c.premium_rate > 0;
    return c;
  }

  function entriesOf(key) {
    var a = SAM.annotation(key) || {};
    var list = Array.isArray(a.entries) ? a.entries.slice() : [];
    list = list.filter(function (e) { return e && /^\d{4}-\d{2}-\d{2}$/.test(String(e.date || '')); });
    list.sort(function (x, y) { return String(x.date) < String(y.date) ? -1 : String(x.date) > String(y.date) ? 1 : 0; });
    return list;
  }

  /* Same arithmetic as the server model: invoiced to date, plus seats added since the last invoice billed upfront
     from the count date to the term end, plus extra usage. Without a term end the additions count for 0 months. */
  function project(en, c) {
    function n(k) { var v = U.toNumber(en[k]); return v === null ? 0 : v; }
    var std = n('primary_standard') + n('regulated_standard');
    var prem = n('primary_premium') + n('regulated_premium');
    var inv = U.toNumber(en.invoiced_to_date); if (inv === null) inv = c.invoiced_to_date;
    var newStd = Math.max(0, std - c.invoiced_standard), newPrem = Math.max(0, prem - c.invoiced_premium);
    var d0 = U.parseISO(en.date), d1 = c.term_end ? U.parseISO(c.term_end) : null;
    var days = (d0 && d1) ? Math.max(0, Math.round((d1 - d0) / 86400000) + 1) : 0;
    var months = days / DAYS_PER_MONTH;
    var monthly = std * c.standard_rate + prem * c.premium_rate;
    var projection = inv + (newStd * c.standard_rate + newPrem * c.premium_rate) * months + c.extra_usage;
    return {
      std: std, prem: prem, primary: n('primary_standard') + n('primary_premium'), regulated: n('regulated_standard') + n('regulated_premium'),
      inv: inv, newStd: newStd, newPrem: newPrem, months: months, monthly: monthly, annual: monthly * 12,
      projection: projection, toTrigger: c.change_order_trigger - projection, toNte: c.nte - projection
    };
  }

  function tile(label, value, sub, level) {
    return el('div', { class: 'tile' + (level ? ' ' + level : ''), tabindex: '0',
      'aria-label': label + ': ' + value + (level ? ' (' + level + ')' : '') }, [
      el('div', { class: 'label', text: label }),
      el('div', { class: 'value', text: value }),
      sub ? el('div', { class: 'sub', text: sub }) : null
    ]);
  }

  function render(body, cfg, ctx) {
    var key = cfg.annotation_key || 'ai:seats';
    var c = cost();
    var list = entriesOf(key);
    var last = list.length ? list[list.length - 1] : null;

    // ---- the form, prefilled with the latest entry
    var form = el('form', { class: 'sf-form', onsubmit: function (e) { e.preventDefault(); save(); } });
    var dateIn = el('input', { type: 'date', value: (SAM.state.today || '').slice(0, 10), required: 'required' });
    form.appendChild(el('label', {}, ['As of', dateIn]));
    var inputs = {};
    FIELDS.forEach(function (f) {
      var inp = el('input', { type: 'number', min: '0', step: '1', inputmode: 'numeric',
        value: last && last[f.key] !== undefined && last[f.key] !== null ? String(last[f.key]) : '' });
      inputs[f.key] = inp;
      form.appendChild(el('label', {}, [f.label + ' seats', inp]));
    });
    var invIn = el('input', { type: 'number', min: '0', step: '0.01', placeholder: c.invoiced_to_date ? U.fmtMoney(c.invoiced_to_date) : '',
      value: last && last.invoiced_to_date !== undefined && last.invoiced_to_date !== null ? String(last.invoiced_to_date) : '' });
    form.appendChild(el('label', { class: 'sf-wide', title: 'Leave blank to use "invoiced_to_date" from "seat_cost" in dashboard.json' }, ['Invoiced to date ($)', invIn]));
    var msg = el('span', { class: 'sf-msg', text: last ? 'Last entry ' + U.fmtDate(last.date, true) + '.' : 'No counts entered yet.' });
    form.appendChild(el('div', { class: 'sf-actions' }, [
      el('button', { class: 'btn primary', type: 'submit', text: 'Save counts' }), msg]));
    body.appendChild(form);

    function save() {
      var entry = { date: dateIn.value };
      var ok = /^\d{4}-\d{2}-\d{2}$/.test(entry.date);
      FIELDS.forEach(function (f) {
        var v = U.toNumber(inputs[f.key].value);
        if (v === null || v < 0) ok = false;
        entry[f.key] = v;
      });
      var inv = U.toNumber(invIn.value);
      if (inv !== null) entry.invoiced_to_date = inv;
      if (!ok) { SAM.toast('Enter a date and all four seat counts', true); return; }
      var next = list.filter(function (e) { return e.date !== entry.date; });
      next.push(entry);
      next.sort(function (x, y) { return x.date < y.date ? -1 : x.date > y.date ? 1 : 0; });
      var prev = SAM.annotation(key) || {};
      var val = {}; Object.keys(prev).forEach(function (k) { val[k] = prev[k]; });
      val.entries = next;
      SAM.saveAnnotation(key, val).then(function (saved) {
        if (!saved) return;
        SAM.toast('Seat counts saved for ' + U.fmtDate(entry.date, true));
        // the server re-derives the summary rows (and the over-the-cap check) in the background
        if (SAM.reloadBootstrap) SAM.reloadBootstrap(1500).catch(function () { /* the next refresh picks it up */ });
      });
    }

    if (!c.priced) {
      body.appendChild(el('div', { class: 'empty', text:
        'Seat costs are not set up yet, so no cost figures are shown. Add a "seat_cost" block to config/dashboard.json: ' +
        '"standard_rate" and "premium_rate" (per seat, per month), and optionally "product_name", "term_end" (YYYY-MM-DD), "nte", ' +
        '"change_order_trigger", "invoiced_to_date", "invoiced_standard", "invoiced_premium" and "extra_usage".' }));
      if (!last) return;
    } else if (!last) {
      body.appendChild(el('div', { class: 'empty', text: 'Enter the seat counts from the ' + c.product_name + ' admin console to see the cost against the purchase order.' }));
      return;
    }

    // ---- figures for the latest entry
    var p = project(last, c);
    var trigLevel = p.toTrigger < 0 ? 'critical' : (p.toTrigger < 0.1 * c.change_order_trigger ? 'warning' : 'good');
    var nteLevel = p.toNte < 0 ? 'critical' : (p.toNte < 0.1 * c.nte ? 'warning' : 'good');
    var trigPct = c.nte > 0 && c.change_order_trigger > 0 ? ' (' + Math.round(100 * c.change_order_trigger / c.nte) + ' percent of the not-to-exceed)' : '';
    var tiles = el('div', { class: 'kpis sf-tiles' }, [
      tile('Seats, both tenants', U.fmtNum(p.std + p.prem), 'Primary ' + U.fmtNum(p.primary) + ', Regulated ' + U.fmtNum(p.regulated)),
      tile('Standard / Premium', U.fmtNum(p.std) + ' / ' + U.fmtNum(p.prem), c.priced ? U.fmtMoney(c.standard_rate) + ' and ' + U.fmtMoney(c.premium_rate) + ' a seat a month' : null),
      c.priced ? tile('Monthly run rate', U.fmtMoney(p.monthly, true), U.fmtMoney(p.annual, true) + ' a year at these counts') : null,
      c.priced && c.term_end ? tile('Projected spend to ' + U.fmtDate(c.term_end, true), U.fmtMoney(p.projection, true), U.fmtMoney(p.inv, true) + ' invoiced plus seats added since') : null,
      c.priced && c.term_end && c.change_order_trigger > 0 ? tile('Room before the change order', U.fmtMoney(p.toTrigger, true), 'change order at ' + U.fmtMoney(c.change_order_trigger, true) + trigPct, trigLevel) : null,
      c.priced && c.term_end && c.nte > 0 ? tile('Room under the cap', U.fmtMoney(p.toNte, true), 'not-to-exceed ' + U.fmtMoney(c.nte, true), nteLevel) : null
    ]);
    body.appendChild(tiles);
    if (c.priced) {
      body.appendChild(el('div', { class: 'sf-basis', text:
        'Counts as of ' + U.fmtDate(last.date, true) + ' for ' + c.product_name + '. ' +
        (c.term_end ? 'Seats added since the last invoice (' + U.fmtNum(Math.round(p.newStd)) + ' Standard, ' +
          U.fmtNum(Math.round(p.newPrem)) + ' Premium beyond the ' + U.fmtNum(c.invoiced_standard) + ' and ' + U.fmtNum(c.invoiced_premium) +
          ' invoiced) are billed upfront to the term end, ' + p.months.toFixed(1) + ' months. Extra usage ' + U.fmtMoney(c.extra_usage) + '. '
          : 'Set "term_end" in "seat_cost" to see the projection against the purchase order. ') +
        'Rates and purchase-order figures come from "seat_cost" in config/dashboard.json.' }));
    }

    // ---- history
    if (list.length > 1) {
      var det = el('details', { class: 'sf-hist' }, [el('summary', { text: 'Earlier entries (' + (list.length - 1) + ')' })]);
      var hr = el('tr', {}, ['As of', 'Primary Std', 'Primary Prem', 'Regulated Std', 'Regulated Prem', 'Total', 'Monthly'].map(function (h) { return el('th', { text: h }); }));
      var tb = el('tbody');
      list.slice().reverse().forEach(function (en) {
        var q = project(en, c);
        tb.appendChild(el('tr', {}, [
          el('td', { class: 'date', text: U.fmtDate(en.date, true) }),
          el('td', { class: 'num', text: U.fmtNum(U.toNumber(en.primary_standard)) }),
          el('td', { class: 'num', text: U.fmtNum(U.toNumber(en.primary_premium)) }),
          el('td', { class: 'num', text: U.fmtNum(U.toNumber(en.regulated_standard)) }),
          el('td', { class: 'num', text: U.fmtNum(U.toNumber(en.regulated_premium)) }),
          el('td', { class: 'num', text: U.fmtNum(q.std + q.prem) }),
          el('td', { class: 'money', text: c.priced ? U.fmtMoney(q.monthly) : '' })
        ]));
      });
      det.appendChild(el('div', { class: 'tablewrap' }, [el('table', { class: 'data' }, [el('thead', {}, [hr]), tb])]));
      body.appendChild(det);
    }
  }

  var IMPL = {
    label: 'Seat counts and cost',
    description: 'Enter seat counts by tenant and license for a per-seat product; shows run rate and spend against the purchase order.',
    help: 'seatform fields:\n' +
      '"annotation_key": where the dated entries are kept in config/annotations.json (default "ai:seats"). Each entry: {"date", "primary_standard", "primary_premium", "regulated_standard", "regulated_premium", "invoiced_to_date" (optional)}.\n' +
      'The product name, rates, term end, invoiced figures, the change-order trigger and the not-to-exceed come from "seat_cost" in dashboard.json ' +
      '{"product_name" (default "AI assistant"), "standard_rate", "premium_rate" (per seat per month), "term_end" (YYYY-MM-DD, or "{FY_END}" for the last day of the current fiscal year), "extra_usage", "nte", "change_order_trigger", "invoiced_to_date", "invoiced_standard", "invoiced_premium"}. Every figure defaults to 0 (not set); without rates the widget shows a note instead of cost figures.\n' +
      'An entry with the same date replaces the earlier one. "Invoiced to date" left blank uses invoiced_to_date.',
    defaults: { title: 'Seat counts and cost', width: 12, annotation_key: 'ai:seats' },
    tableView: false,
    render: render
  };
  function register() { if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('seatform', IMPL); }
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
