/* SAM Runway widget: seatlive.
   Seats and spend for one per-seat product, live from a directory group export (dataset ai_seats: one row per
   license seat with tenant, license, department, department code, user type and account status; no names or ids).
   Every row is a billed seat. Shows seats, monthly and annual spend at the chosen Standard price (the current one,
   or a proposed one when configured), seats held by disabled accounts, people billed for two licenses, the
   projection against the purchase order to the term end, and a breakdown by any attribute, with filters by tenant,
   license and account status. Settings are saved in this browser.
   The product name, prices and purchase-order figures all come from dashboard.json "seat_cost" (same keys as the
   server model). Nothing is assumed: without rates the widget shows seat counts only and says what to configure. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  // numeric keys of "seat_cost"; all default to 0 (not set). term_end (ISO date) and product_name are read apart.
  var NUM_KEYS = ['standard_rate', 'standard_rate_proposed', 'premium_rate', 'extra_usage', 'nte', 'change_order_trigger',
    'invoiced_to_date', 'invoiced_standard', 'invoiced_premium'];
  var DAYS_PER_MONTH = 30.44;
  var GROUPS = [
    { key: 'department', label: 'Department' },
    { key: 'department_code', label: 'Department code' },
    { key: 'usertype', label: 'User type' },
    { key: 'account', label: 'Account status' },
    { key: 'tenant', label: 'Tenant' },
    { key: 'license', label: 'License' },
    { key: 'companyname', label: 'Company' },
    { key: 'officelocation', label: 'Office location' },
    { key: 'employeetype', label: 'Employee type' }
  ];
  var FILTERS = [
    { key: 'tenant', label: 'Tenant', options: ['Primary', 'Regulated'] },
    { key: 'license', label: 'License', options: ['Standard', 'Premium'] },
    { key: 'account', label: 'Account', options: ['Active', 'Disabled'] }
  ];
  var SHOW = 20;

  var CSS =
    '.sl-bar { display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: center; margin-bottom: 10px; }\n' +
    '.sl-bar .sl-grp { display: inline-flex; gap: 4px; align-items: center; }\n' +
    '.sl-bar .sl-lbl { font-size: 11.5px; color: var(--text-secondary); margin-right: 2px; }\n' +
    '.sl-asof { margin-left: auto; font-size: 11.5px; color: var(--text-muted); }\n' +
    '.sl-po { font-size: 12px; color: var(--text-secondary); margin: 8px 0 12px; }\n' +
    '.sl-po b { color: var(--text-primary); }\n' +
    '.sl-gap { font-size: 12.5px; padding: 8px 10px; border-radius: 8px; margin: 0 0 10px; background: color-mix(in srgb, var(--status-warning) 22%, transparent); }\n' +
    '.sl-gb { display: flex; gap: 8px; align-items: center; margin: 4px 0 8px; font-size: 12px; }\n' +
    '.sl-gb select { padding: 3px 6px; border: 1px solid var(--ring-strong); border-radius: 7px; background: var(--page); color: var(--text-primary); }\n' +
    '.sl-t td.sl-cost { min-width: 180px; }\n' +
    '.sl-cb { display: flex; align-items: center; gap: 8px; }\n' +
    '.sl-cb .sl-track { flex: 1; height: 10px; min-width: 60px; }\n' +
    '.sl-cb .sl-fill { height: 10px; border-radius: 0 4px 4px 0; background: var(--series-1); }\n' +
    '.sl-cb .sl-num { font-variant-numeric: tabular-nums; white-space: nowrap; min-width: 70px; text-align: right; }\n';
  if (document.head && !document.getElementById('seatlive-style')) document.head.appendChild(el('style', { id: 'seatlive-style', text: CSS }));

  function load(key) { try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch (e) { return null; } }
  function save(key, v) { try { localStorage.setItem(key, JSON.stringify(v)); } catch (e) { /* private mode */ } }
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
  function tile(label, value, sub, level) {
    var v = el('div', { class: 'value', text: value });
    if (level) v.appendChild(el('span', { class: 'flag', 'aria-hidden': 'true' }));  // same flag the kpi widget uses
    return el('div', { class: 'tile' + (level ? ' ' + level : '') }, [
      el('div', { class: 'label', text: label }), v, sub ? el('div', { class: 'sub', text: sub }) : null
    ]);
  }
  function seg(label, opts, cur, onPick) {
    var g = el('span', { class: 'sl-grp', role: 'group', 'aria-label': label }, [el('span', { class: 'sl-lbl', text: label })]);
    opts.forEach(function (o) {
      g.appendChild(el('button', { type: 'button', class: 'btn small' + (cur === o[0] ? ' active' : ''), 'aria-pressed': cur === o[0] ? 'true' : 'false',
        text: o[1], onclick: function () { onPick(o[0]); } }));
    });
    return g;
  }

  function render(body, cfg, ctx) {
    var key = 'sam:seatlive:' + (cfg.id || 'seatlive');
    var dsName = cfg.dataset || 'ai_seats';
    var c = cost();
    var all = SAM.query(dsName, cfg.query, ctx, { noLimit: true });
    if (!all.length) {
      body.appendChild(el('div', { class: 'empty', text: cfg.empty_text || 'No seat export loaded yet for ' + c.product_name + '. Add or enable the source "' + dsName.split('.')[0] + '" in config/sources.json (Settings lists every source).' }));
      return;
    }
    var st = load(key) || {};
    var hasProposed = c.standard_rate_proposed > 0;
    st.rate = st.rate === 'proposed' && hasProposed ? 'proposed' : 'current';
    st.group = st.group || 'department';
    st.f = st.f || {};
    var stdRate = st.rate === 'proposed' ? c.standard_rate_proposed : c.standard_rate;
    var groups = GROUPS.filter(function (g) { return all.some(function (r) { return !U.isBlank(r[g.key]); }); });
    if (!groups.some(function (g) { return g.key === st.group; })) st.group = groups[0] ? groups[0].key : 'tenant';

    function redraw() { save(key, st); U.clear(body); render(body, cfg, ctx); }
    var rows = all.filter(function (r) { return FILTERS.every(function (f) { return !st.f[f.key] || r[f.key] === st.f[f.key]; }); });
    var filtered = FILTERS.some(function (f) { return !!st.f[f.key]; });
    var monthly = function (list) { return list.reduce(function (s, r) { return s + (r.license === 'Premium' ? c.premium_rate : stdRate); }, 0); };
    var count = function (list, lic) { return list.filter(function (r) { return r.license === lic; }).length; };

    if (!c.priced) {
      body.appendChild(el('div', { class: 'sl-gap', role: 'note', text:
        'Seat prices are not set, so only seat counts are shown. Add a "seat_cost" block to config/dashboard.json: ' +
        '"standard_rate" and "premium_rate" (per seat, per month), and optionally "product_name", "standard_rate_proposed", "term_end", ' +
        '"nte", "change_order_trigger", "invoiced_to_date", "invoiced_standard", "invoiced_premium" and "extra_usage".' }));
    }

    // controls
    var bar = el('div', { class: 'sl-bar' });
    if (hasProposed) bar.appendChild(seg('Standard price', [['current', U.fmtMoney(c.standard_rate) + ' now'], ['proposed', U.fmtMoney(c.standard_rate_proposed) + ' proposed']], st.rate, function (v) { st.rate = v; redraw(); }));
    FILTERS.forEach(function (f) {
      bar.appendChild(seg(f.label, [['', 'All']].concat(f.options.map(function (o) { return [o, o]; })), st.f[f.key] || '', function (v) { st.f[f.key] = v || undefined; redraw(); }));
    });
    var src = SAM.sourceFor ? SAM.sourceFor(dsName) : null;
    // when the source says how often the export should arrive ("expected"), an old export says how old it is
    var fr = src && U.freshness ? U.freshness(src) : null;
    var expected = (src && src.expected) ? String(src.expected) : '';
    var ageNote = !src || !src.as_of ? '' : (fr && fr.age > 1 ? ' (' + fr.age + ' days old' + (expected ? '; the export should arrive ' + expected : '') + ')' : (expected ? ' (the export arrives ' + expected + ')' : ''));
    bar.appendChild(el('span', { class: 'sl-asof' + (fr && fr.cls === 'stale' ? ' stale' : ''), text: 'Seat export as of ' + ((src && src.as_of) ? U.fmtDate(src.as_of, true) : '?') + ageNote }));
    body.appendChild(bar);
    // an old export is flagged here, next to the figures it affects, rather than in the bar across the dashboard
    if (fr && fr.cls === 'stale') {
      body.appendChild(el('div', { class: 'sl-gap', role: 'note' }, [
        el('b', { text: '▲ Old data: ' }),
        'the seat export last arrived ' + U.fmtDate(src.as_of, true) + ', ' + fr.age + ' days ago' + (expected ? '. It should arrive ' + expected : '') +
        ', so the seat counts and costs below are out of date until the export runs again.'
      ]));
    }

    // tiles
    var std = count(rows, 'Standard'), prem = count(rows, 'Premium');
    var mo = monthly(rows);
    var end = c.term_end ? U.parseISO(c.term_end) : null;
    // the dashboard's own date (it can be set back for a review), not the browser clock
    var today = U.todayDate(); today = new Date(today.getFullYear(), today.getMonth(), today.getDate());
    var months = end ? Math.max(0, Math.round((end - today) / 86400000) + 1) / DAYS_PER_MONTH : 0;
    var disabled = rows.filter(function (r) { return r.account === 'Disabled'; });
    var twice = rows.filter(function (r) { return r.also_other_license === 'Yes' && r.license === 'Standard'; });
    // reconcile: the export against the latest admin console counts (the seatform entries) and the invoiced seats
    var sAll0 = count(all, 'Standard'), pAll0 = count(all, 'Premium');
    var ann = SAM.annotation(cfg.annotation_key || 'ai:seats') || {};
    var ents = (ann.entries || []).filter(function (e) { return e && e.date; }).sort(function (a, b) { return a.date < b.date ? -1 : 1; });
    var con = ents.length ? ents[ents.length - 1] : null;
    var conS = con ? (U.toNumber(con.primary_standard) || 0) + (U.toNumber(con.regulated_standard) || 0) : null;
    var conP = con ? (U.toNumber(con.primary_premium) || 0) + (U.toNumber(con.regulated_premium) || 0) : null;
    var short = function (live, ref) { return !!ref && live < ref * 0.95; };
    var hasInvoiced = c.invoiced_standard > 0 || c.invoiced_premium > 0;
    var gap = short(sAll0, c.invoiced_standard) || short(pAll0, c.invoiced_premium) || (!!con && (short(sAll0, conS) || short(pAll0, conP)));
    var floor = Math.max(sAll0, c.invoiced_standard) * stdRate + Math.max(pAll0, c.invoiced_premium) * c.premium_rate;
    if (gap) {
      body.appendChild(el('div', { class: 'sl-gap', role: 'note', text:
        'Check the counts: the export lists ' + U.fmtNum(sAll0) + ' Standard and ' + U.fmtNum(pAll0) + ' Premium seats' +
        (con ? ', the admin console showed ' + U.fmtNum(conS) + ' and ' + U.fmtNum(conP) + ' on ' + U.fmtDate(con.date, true) : '') +
        (hasInvoiced ? ', and ' + U.fmtNum(c.invoiced_standard) + ' Standard and ' + U.fmtNum(c.invoiced_premium) + ' Premium are invoiced' : '') + '. ' +
        'If the export misses people (members of nested groups, for example), the spend below is too low.' +
        (c.priced && hasInvoiced ? ' Billing is at least ' + U.fmtMoney(floor) + ' a month (invoiced seats stay billed to the term end).' : '') }));
    }
    var tiles = el('div', { class: 'kpis' }, [
      tile('Seats' + (filtered ? ' (filtered)' : ''), U.fmtNum(rows.length), 'Standard ' + U.fmtNum(std) + ', Premium ' + U.fmtNum(prem)),
      c.priced ? tile('Monthly spend (seats in the export)', U.fmtMoney(mo), U.fmtNum(std) + ' x ' + U.fmtMoney(stdRate) + ' + ' + U.fmtNum(prem) + ' x ' + U.fmtMoney(c.premium_rate)) : null,
      !c.priced || filtered || !hasInvoiced ? null : tile('Monthly, committed floor', U.fmtMoney(floor), 'the larger of exported and invoiced seats per license', gap ? 'warning' : null),
      c.priced ? tile('Annual run rate', U.fmtMoney(mo * 12, true), 'monthly spend x 12') : null,
      c.priced && end ? tile('Through term end', U.fmtMoney(mo * months, true), 'at this rate to ' + U.fmtDate(c.term_end, true)) : null,
      tile('Seats on disabled accounts', U.fmtNum(disabled.length), c.priced ? U.fmtMoney(monthly(disabled)) + ' a month still billed' : 'still holding a seat', disabled.length ? 'warning' : null),
      tile('People with two licenses', U.fmtNum(twice.length), 'Standard and Premium in one tenant' + (c.priced ? ': ' + U.fmtMoney(twice.length * stdRate) + ' a month for the extra Standard seat' : ''), twice.length ? 'warning' : null)
    ]);
    body.appendChild(tiles);

    /* Projection against the purchase order (all seats, same arithmetic as the server model): what is invoiced so
       far, plus the seats beyond the invoiced ones billed from today to the term end, plus extra usage. Shown once a
       term end is set; the cap and the change-order lines appear when "nte" and "change_order_trigger" are set. */
    if (!filtered && c.priced && end) {
      var sAll = count(all, 'Standard'), pAll = count(all, 'Premium');
      var newStd = Math.max(0, sAll - c.invoiced_standard), newPrem = Math.max(0, pAll - c.invoiced_premium);
      var proj = c.invoiced_to_date + (newStd * stdRate + newPrem * c.premium_rate) * months + c.extra_usage;
      var po = el('div', { class: 'sl-po' }, [
        document.createTextNode('Projection to ' + U.fmtDate(c.term_end, true) + ': '), el('b', { text: U.fmtMoney(proj) }),
        document.createTextNode(' (' + U.fmtMoney(c.invoiced_to_date, true) + ' invoiced for ' + U.fmtNum(c.invoiced_standard) + ' Standard and ' +
          U.fmtNum(c.invoiced_premium) + ' Premium, plus ' + U.fmtNum(newStd) + ' Standard and ' + U.fmtNum(newPrem) + ' Premium seats beyond those).')
      ]);
      if (c.nte > 0) {
        po.appendChild(document.createTextNode(' Room under the ' + U.fmtMoney(c.nte, true) + ' not-to-exceed: '));
        po.appendChild(el('b', { text: U.fmtMoney(c.nte - proj) }));
        po.appendChild(document.createTextNode('.'));
      }
      if (c.change_order_trigger > 0) {
        po.appendChild(document.createTextNode(' Room before the change order at ' + U.fmtMoney(c.change_order_trigger, true) + ': '));
        po.appendChild(el('b', { text: U.fmtMoney(c.change_order_trigger - proj) }));
        po.appendChild(document.createTextNode('.'));
      }
      body.appendChild(po);
    }

    // breakdown
    var sel = el('select', { 'aria-label': 'Group by', onchange: function () { st.group = sel.value; redraw(); } });
    groups.forEach(function (g) { sel.appendChild(el('option', { value: g.key, text: g.label, selected: g.key === st.group })); });
    body.appendChild(el('div', { class: 'sl-gb' }, [el('span', { class: 'sl-lbl', text: 'Group by' }), sel]));
    var by = {};
    rows.forEach(function (r) {
      var k = U.isBlank(r[st.group]) ? '(none)' : String(r[st.group]);
      var g = by[k] = by[k] || { name: k, std: 0, prem: 0, disabled: 0, list: [] };
      if (r.license === 'Premium') g.prem++; else g.std++;
      if (r.account === 'Disabled') g.disabled++;
      g.list.push(r);
    });
    // ranked by monthly spend, or by seats while no prices are set
    var list = Object.keys(by).map(function (k) { var g = by[k]; g.cost = c.priced ? monthly(g.list) : g.list.length; return g; })
      .sort(function (a, b) { return b.cost - a.cost || a.name.localeCompare(b.name); });
    var maxCost = list.length ? list[0].cost : 0;
    var label = (groups.filter(function (g) { return g.key === st.group; })[0] || {}).label || 'Group';
    var tb = el('tbody');
    var shown = st.showAll ? list : list.slice(0, SHOW);
    shown.forEach(function (g) {
      tb.appendChild(el('tr', { class: 'tbl-static' }, [
        el('td', { text: g.name }), el('td', { class: 'num', text: U.fmtNum(g.std) }), el('td', { class: 'num', text: U.fmtNum(g.prem) }),
        el('td', { class: 'num', text: U.fmtNum(g.std + g.prem) }), el('td', { class: 'num', text: g.disabled ? U.fmtNum(g.disabled) : '' }),
        el('td', { class: 'sl-cost' }, [el('div', { class: 'sl-cb' }, [
          el('div', { class: 'sl-track' }, [el('div', { class: 'sl-fill', style: { width: (maxCost ? Math.max(2, 100 * g.cost / maxCost) : 0) + '%' } })]),
          el('span', { class: 'sl-num', text: c.priced ? U.fmtMoney(g.cost) : U.fmtNum(g.cost) })
        ])])
      ]));
    });
    var hr = el('tr', {}, [el('th', { text: label }), el('th', { class: 'right', text: 'Standard' }), el('th', { class: 'right', text: 'Premium' }),
      el('th', { class: 'right', text: 'Seats' }), el('th', { class: 'right', text: 'Disabled' }), el('th', { text: c.priced ? 'Monthly spend' : 'Share of seats' })]);
    body.appendChild(el('div', { class: 'tablewrap' }, [el('table', { class: 'data sl-t' }, [el('thead', {}, [hr]), tb])]));
    if (list.length > SHOW) {
      body.appendChild(el('button', { type: 'button', class: 'btn small', style: { marginTop: '8px' },
        text: st.showAll ? 'Show the top ' + SHOW : 'Show all ' + list.length, onclick: function () { st.showAll = !st.showAll; redraw(); } }));
    }
  }

  var IMPL = {
    label: 'Seats and spend (live)',
    description: 'Seats and spend for a per-seat product from a directory group export, by department and other attributes.',
    help: 'seatlive fields:\n"dataset": default "ai_seats" (rows: tenant "Primary" or "Regulated", license "Standard" or "Premium", department, department_code, usertype, account "Active" or "Disabled", also_other_license; no names or ids).\n' +
      '"annotation_key": the seatform entries used to cross-check the export (default "ai:seats"). "empty_text": shown when the dataset is empty.\n' +
      'Product name, prices and purchase-order figures: dashboard.json "seat_cost" {"product_name" (default "AI assistant"), "standard_rate", "premium_rate" (per seat per month), "standard_rate_proposed" (adds a price switch), "term_end" (YYYY-MM-DD, or "{FY_END}" for the last day of the current fiscal year), "nte" (not-to-exceed), "change_order_trigger", "invoiced_to_date", "invoiced_standard", "invoiced_premium" (seats already invoiced), "extra_usage"}. Every figure defaults to 0 (not set); without rates only seat counts are shown.\n' +
      'The Standard price switch, filters and group-by are saved in this browser.',
    defaults: { title: 'Seats and spend', width: 12, dataset: 'ai_seats' },
    tableView: false,
    render: render
  };
  function register() { if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('seatlive', IMPL); }
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
