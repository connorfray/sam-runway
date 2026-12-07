/* SAM Runway widget: movers.
   Price changes over time per title, from the price_history dataset (annual price by fiscal year, best documented
   source per year). Buttons switch the range (1, 3, 5 years, or all history) and the sort (dollars or percent).
   Each row shows the two fiscal years compared, both amounts, the change in dollars and percent, the yearly rate,
   a bar scaled to the percent change, and where the newer figure came from. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  var CSS =
    '.mv-bar { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; margin-bottom: 10px; }\n' +
    '.mv-bar .mv-lbl { font-size: 11.5px; color: var(--text-secondary); margin-right: 2px; }\n' +
    '.mv-bar .mv-sp { width: 14px; }\n' +
    '.mv-bar .mv-sum { margin-left: auto; font-size: 12px; color: var(--text-secondary); }\n' +
    '.mv-bar .mv-sum b { color: var(--text-primary); }\n' +
    '.mv-t td.mv-pct { min-width: 190px; }\n' +
    '.mv-pc { display: flex; align-items: center; gap: 8px; }\n' +
    '.mv-pc .mv-track { position: relative; flex: 1; height: 12px; min-width: 90px; }\n' +
    '.mv-pc .mv-fill { position: absolute; top: 0; height: 12px; border-radius: 0 4px 4px 0; left: 0; }\n' +
    '.mv-pc .mv-fill.down { border-radius: 4px 0 0 4px; right: auto; }\n' +
    '.mv-pc .mv-num { font-variant-numeric: tabular-nums; white-space: nowrap; min-width: 64px; text-align: right; font-weight: 600; }\n' +
    '.mv-dir { font-size: 11px; margin-right: 3px; }\n' +
    '.mv-t td .mv-src { font-size: 11px; color: var(--text-muted); }\n' +
    '.mv-t td .mv-note { display: -webkit-box; -webkit-line-clamp: 1; -webkit-box-orient: vertical; overflow: hidden; max-width: 520px; }\n';
  if (document.head && !document.getElementById('movers-style')) document.head.appendChild(el('style', { id: 'movers-style', text: CSS }));

  var RANGES = [{ k: '1', label: '1 year' }, { k: '3', label: '3 years' }, { k: '5', label: '5 years' }, { k: 'all', label: 'All history' }];
  var state = {}; // per widget id: {range, sort, dir}

  function fyLabel(fy) { return 'FY' + String(fy).slice(-2); }

  /* The comparison for one title: latest point at or before the current fiscal year, against the point
     N years earlier (exact for 1 year; for 3 and 5 years the closest year at or before the target, at most one
     year further back), or the earliest point for all history. */
  function compare(rec, range) {
    var pts = (rec.points || []).filter(function (p) { return p && p.fy <= (rec.current_fy || 9999) && U.toNumber(p.amount) > 0; });
    if (pts.length < 2) return null;
    var last = pts[pts.length - 1], base = null;
    if (range === 'all') base = pts[0];
    else {
      var n = +range, target = last.fy - n;
      for (var i = pts.length - 2; i >= 0; i--) {
        if (pts[i].fy <= target) { if (n === 1 ? pts[i].fy === target : pts[i].fy >= target - 1) base = pts[i]; break; }
      }
    }
    if (!base || base === last) return null;
    var years = last.fy - base.fy;
    var delta = last.amount - base.amount, pct = base.amount ? delta / base.amount : null;
    var cagr = (base.amount > 0 && years > 0) ? Math.pow(last.amount / base.amount, 1 / years) - 1 : null;
    // a big jump between figures from different kinds of source is more often a change of scope than of price
    var mixed = base.source !== last.source && (base.source === 'Renewals tracker' || last.source === 'Renewals tracker');
    var check = mixed && pct !== null && (pct > 2 || pct < -0.67);
    return { rec: rec, base: base, last: last, years: years, delta: delta, pct: pct, cagr: cagr, check: check };
  }

  function render(body, cfg, ctx) {
    var id = cfg.id || 'movers';
    var st = state[id] = state[id] || { range: String(cfg.default_range || '1'), sort: cfg.default_sort || 'delta', dir: cfg.default_direction || 'up' };
    var recs = SAM.query(cfg.dataset || 'price_history', cfg.query, ctx, { noLimit: true });
    if (!recs.length) { body.appendChild(el('div', { class: 'empty', text: cfg.empty_text || 'No titles have prices for two or more years yet.' })); return; }
    var minBase = U.toNumber(cfg.min_base); if (minBase === null) minBase = 1000;

    var bar = el('div', { class: 'mv-bar', role: 'group', 'aria-label': 'Range and sort' });
    bar.appendChild(el('span', { class: 'mv-lbl', text: 'Compare over' }));
    RANGES.forEach(function (r) {
      bar.appendChild(el('button', { type: 'button', class: 'btn small' + (st.range === r.k ? ' active' : ''), 'aria-pressed': st.range === r.k ? 'true' : 'false',
        text: r.label, onclick: function () { st.range = r.k; redraw(); } }));
    });
    bar.appendChild(el('span', { class: 'mv-sp' }));
    bar.appendChild(el('span', { class: 'mv-lbl', text: 'Show' }));
    [['up', 'Increases'], ['down', 'Decreases']].forEach(function (d) {
      bar.appendChild(el('button', { type: 'button', class: 'btn small' + (st.dir === d[0] ? ' active' : ''), 'aria-pressed': st.dir === d[0] ? 'true' : 'false',
        text: d[1], onclick: function () { st.dir = d[0]; redraw(); } }));
    });
    bar.appendChild(el('span', { class: 'mv-sp' }));
    bar.appendChild(el('span', { class: 'mv-lbl', text: 'Rank by' }));
    [['delta', 'Dollars'], ['pct', 'Percent']].forEach(function (d) {
      bar.appendChild(el('button', { type: 'button', class: 'btn small' + (st.sort === d[0] ? ' active' : ''), 'aria-pressed': st.sort === d[0] ? 'true' : 'false',
        text: d[1], onclick: function () { st.sort = d[0]; redraw(); } }));
    });
    function redraw() { U.clear(body); render(body, cfg, ctx); }

    var rows = recs.map(function (r) { return compare(r, st.range); }).filter(function (c) {
      return c && c.base.amount >= minBase && (st.dir === 'up' ? c.delta > 0 : c.delta < 0);
    });
    rows.sort(function (a, b) {
      var ka = st.sort === 'pct' ? Math.abs(a.pct || 0) : Math.abs(a.delta), kb = st.sort === 'pct' ? Math.abs(b.pct || 0) : Math.abs(b.delta);
      return kb - ka;
    });
    var total = rows.reduce(function (s, c) { return s + (c.check ? 0 : c.delta); }, 0);
    var nCheck = rows.filter(function (c) { return c.check; }).length;
    var sum = el('span', { class: 'mv-sum' });
    sum.appendChild(document.createTextNode(rows.length + ' titles, '));
    sum.appendChild(el('b', { text: (total >= 0 ? '+' : '') + U.fmtMoney(total, true) }));
    sum.appendChild(document.createTextNode((st.dir === 'up' ? ' a year more than before' : ' a year less than before') +
      (nCheck ? ' (' + nCheck + ' marked "check scope" left out of the total)' : '')));
    bar.appendChild(sum);
    body.appendChild(bar);

    var limit = +cfg.limit || 15;
    var shown = rows.slice(0, limit);
    if (!shown.length) { body.appendChild(el('div', { class: 'empty', text: 'No titles change in this direction over this range.' })); return; }
    var maxPct = shown.reduce(function (m, c) { return Math.max(m, Math.abs(c.pct || 0)); }, 0) || 1;

    var hr = el('tr', {}, ['Title', 'From', 'To', 'Change $', 'Change %', 'Per year', 'Newer figure from'].map(function (h, i) {
      return el('th', { class: (i >= 1 && i <= 3) || i === 5 ? 'right' : null, text: h });
    }));
    var tb = el('tbody');
    shown.forEach(function (c) {
      var up = c.delta > 0;
      var w = Math.max(2, Math.round(Math.abs(c.pct || 0) / maxPct * 100));
      var open = function () { if (ctx.navigate) ctx.navigate(SAM.cfg().entity_view || 'title', { entity: c.rec.entity_id }); };
      var tr = el('tr', { tabindex: 0, onclick: open, onkeydown: function (e) { if (e.key === 'Enter') { e.preventDefault(); open(); } } }, [
        el('td', {}, [el('span', { text: c.rec.name || c.rec.entity_id }),
          c.check ? el('span', { class: 'badge b-warning', style: { marginLeft: '6px' }, title: 'The two figures come from different sources; the change may be a change of scope (seats, modules, term) rather than price.', text: 'check scope' }) : null,
          c.rec.scope_note ? el('div', { class: 'mv-src mv-note', title: c.rec.scope_note, text: c.rec.scope_note }) : null]),
        el('td', { class: 'money', text: fyLabel(c.base.fy) + '  ' + U.fmtMoney(c.base.amount) }),
        el('td', { class: 'money', text: fyLabel(c.last.fy) + '  ' + U.fmtMoney(c.last.amount) }),
        el('td', { class: 'money', text: (up ? '+' : '') + U.fmtMoney(c.delta) }),
        el('td', { class: 'mv-pct' }, [el('div', { class: 'mv-pc' }, [
          el('span', { class: 'mv-num' }, [el('span', { class: 'mv-dir', 'aria-hidden': 'true', text: up ? '▲' : '▼' }),
            (up ? '+' : '') + (c.pct === null ? '' : (c.pct * 100).toFixed(1) + '%')]),
          el('span', { class: 'mv-track', 'aria-hidden': 'true' }, [el('span', { class: 'mv-fill ' + (up ? 's-serious' : 's-good down'), style: { width: w + '%' } })])
        ])]),
        el('td', { class: 'num', text: c.cagr === null || c.years < 2 ? '' : ((c.cagr >= 0 ? '+' : '') + (c.cagr * 100).toFixed(1) + '% a year') }),
        el('td', {}, [el('span', { class: 'mv-src', text: c.last.source + (c.base.source !== c.last.source ? '; from ' + c.base.source : '') })])
      ]);
      U.bindTip(tr, function () {
        return { title: c.rec.name, lines: [
          fyLabel(c.base.fy) + ': ' + U.fmtMoney(c.base.amount) + ' (' + c.base.source + (c.base.basis ? ', ' + c.base.basis : '') + ')',
          fyLabel(c.last.fy) + ': ' + U.fmtMoney(c.last.amount) + ' (' + c.last.source + (c.last.basis ? ', ' + c.last.basis : '') + ')'] };
      });
      tb.appendChild(tr);
    });
    body.appendChild(el('div', { class: 'tablewrap' }, [el('table', { class: 'data mv-t' }, [el('thead', {}, [hr]), tb])]));
    if (rows.length > limit) body.appendChild(el('div', { class: 'muted', style: { fontSize: '11.5px', marginTop: '6px' }, text: 'Showing the top ' + limit + ' of ' + rows.length + '. The CSV button exports every title.' }));
  }

  var IMPL = {
    label: 'Price movers',
    description: 'Biggest price changes per title over 1, 3, 5 years or all history, from documented annual prices.',
    help: 'movers fields:\n' +
      '"dataset": default "price_history" (one record per title with points [{fy, amount, source, basis}], current_fy).\n' +
      '"query": the standard query (filters and search on the view apply).\n' +
      '"default_range": "1" | "3" | "5" | "all" (default "1"). "default_sort": "delta" | "pct" (default "delta"). "default_direction": "up" | "down".\n' +
      '"min_base": smallest earlier annual amount to include (default 1000, so tiny bases do not dominate the percent ranking).\n' +
      '"limit": rows shown (default 15). Click a row to open the title.\n' +
      'Ranges: 1 year compares the latest year with the year before; 3 and 5 years use the closest year at or before the target (at most one year further back); all history uses the earliest year.',
    defaults: { title: 'Biggest price movers', width: 12, dataset: 'price_history', default_range: '1', limit: 15 },
    tableView: false,
    render: render
  };
  function register() { if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('movers', IMPL); }
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
