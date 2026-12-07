/* SAM Runway widget: trackeredit.
   Edit Start Date, End Date, Previous $ and the sheet's FY $ of tracker titles in place, and write them straight back
   to the renewals tracker workbook (POST /api/tracker_edit; the server patches only those cells, keeps a backup,
   refuses a cell that changed in the tracker since this page loaded, and re-reads the file to confirm). One Save per
   row, enabled once something in that row changed. Values typed but not saved are kept while you search, page or the
   dashboard reloads. A Previous $ you set here is kept when the next ServiceNow export comes in.
   The fields start from the tracker's own values (not a term-end override from the notes). Live dashboard only,
   and only when dashboard.json has "tracker_write": {"enabled": true}; otherwise the widget shows a note. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;
  var PAGE = 25;

  var CSS =
    '.te-bar { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; margin-bottom: 8px; }\n' +
    '.te-bar input[type="search"] { padding: 4px 8px; border: 1px solid var(--ring-strong); border-radius: 7px; background: var(--page); color: var(--text-primary); width: 240px; }\n' +
    '.te-bar label { font-size: 12px; color: var(--text-secondary); display: inline-flex; gap: 5px; align-items: center; }\n' +
    '.te-t input { width: 100%; min-width: 0; box-sizing: border-box; padding: 3px 6px; border: 1px solid var(--ring); border-radius: 6px; background: var(--page); color: var(--text-primary); font: inherit; font-variant-numeric: tabular-nums; }\n' +
    '.te-t input.changed { border-color: var(--series-1); box-shadow: 0 0 0 1px var(--series-1); }\n' +
    '.te-t td.te-in { width: 140px; }\n' +
    '.te-t td.te-money input { text-align: right; }\n' +
    '.te-t td.te-msg { font-size: 11.5px; color: var(--text-muted); }\n' +
    '.te-t td.te-msg.err { color: var(--status-critical); }\n' +
    '.te-pager { display: flex; gap: 8px; align-items: center; margin-top: 8px; font-size: 12px; color: var(--text-secondary); }\n';
  if (document.head && !document.getElementById('trackeredit-style')) document.head.appendChild(el('style', { id: 'trackeredit-style', text: CSS }));

  function iso(v) { return v ? String(v).slice(0, 10) : ''; }
  function num(v) { var n = U.toNumber(v); return n === null ? '' : String(Math.round(n * 100) / 100); }
  function fields(r) {
    // the sheet's fiscal-year amount column: the record's own label, else the current fiscal year
    var fy = (r.fy_label ? String(r.fy_label) : SAM.fyLabel(0)) + ' $';
    return [
      { col: 'Start Date', type: 'date', label: 'Start', base: r.start_date },
      // the tracker's own term end; a term-end override from the notes is shown elsewhere and is not the cell's value
      { col: 'End Date', type: 'date', label: 'End', base: r.tracker_end_date !== undefined && r.tracker_end_date !== null ? r.tracker_end_date : r.end_date },
      { col: 'Previous $', type: 'money', label: 'Previous $', base: r.tracker_previous },
      { col: fy, type: 'money', label: fy, base: r.fy_dollars }
    ];
  }
  function same(f, a, b) {
    if (f.type === 'money') { var x = U.toNumber(a), y = U.toNumber(b); return (x === null && y === null) || (x !== null && y !== null && Math.abs(x - y) < 0.005); }
    return iso(a) === iso(b);
  }

  // after a write the server refreshes in the background; reload the dashboard data when it is done
  function reloadWhenRefreshed() {
    var tries = 0;
    (function tick() {
      tries++;
      SAM.api.get('/api/status').then(function (s) {
        if (s.refreshing && tries < 120) setTimeout(tick, 2000);
        else if (SAM.reloadBootstrap) SAM.reloadBootstrap(0);
      }).catch(function () { if (tries < 120) setTimeout(tick, 3000); });
    })();
  }

  var STATE = {};   // per widget id: {q, openOnly, page, drafts: {rowKey: {col: text}}, notes: {rowKey: {text, err}}}

  function render(body, cfg, ctx) {
    if (SAM.state.static) {
      body.appendChild(el('div', { class: 'empty', text: 'Editing the tracker works in the live dashboard on the PC that runs it, not in this shared copy.' }));
      return;
    }
    var tw = SAM.cfg().tracker_write;
    if (!(tw && tw.enabled === true)) {
      body.appendChild(el('div', { class: 'empty', text: 'Tracker write-back is off. Set tracker_write.enabled to true in config/dashboard.json to turn it on.' }));
      return;
    }
    var st = STATE[cfg.id || 'trackeredit'] = STATE[cfg.id || 'trackeredit'] || { q: '', openOnly: true, page: 0, drafts: {}, notes: {} };
    var all = SAM.query(cfg.dataset || 'renewals', cfg.query, ctx, { noLimit: true }).filter(function (r) { return r._row && r.title; });
    var search = el('input', { type: 'search', placeholder: 'Find a title or vendor', 'aria-label': 'Find a title or vendor', value: st.q });
    var openCb = el('input', { type: 'checkbox' }); openCb.checked = st.openOnly;
    var nDrafts = Object.keys(st.drafts).length;
    body.appendChild(el('div', { class: 'te-bar' }, [search, el('label', {}, [openCb, 'Open titles only']),
      nDrafts ? el('span', { class: 'badge b-warning', text: nDrafts + ' row(s) with unsaved changes' }) : null,
      el('span', { class: 'muted', style: { fontSize: '11.5px' }, text: 'Save writes to the tracker workbook (a backup is kept). A Previous $ you set here is kept when the next ServiceNow export comes in.' })]));
    var wrap = el('div');
    body.appendChild(wrap);

    function keyOf(r) { return r.entity_id || r.title; }
    function rows() {
      var q = st.q.trim().toLowerCase();
      return all.filter(function (r) {
        if (st.openOnly && r.open !== 'Yes' && !st.drafts[keyOf(r)]) return false;
        return !q || (String(r.title) + ' ' + (r.reseller || '')).toLowerCase().indexOf(q) >= 0;
      }).sort(function (a, b) {
        var ea = iso(a.end_date) || '9999', eb = iso(b.end_date) || '9999';
        return ea < eb ? -1 : ea > eb ? 1 : String(a.title).localeCompare(String(b.title));
      });
    }

    function draw() {
      U.clear(wrap);
      var list = rows();
      var pages = Math.max(1, Math.ceil(list.length / PAGE));
      if (st.page >= pages) st.page = pages - 1;
      var tb = el('tbody');
      list.slice(st.page * PAGE, st.page * PAGE + PAGE).forEach(function (r) { tb.appendChild(rowEl(r)); });
      var f0 = fields(list[0] || {});
      var head = el('tr', {}, [el('th', { text: 'Title' })].concat(f0.map(function (f) { return el('th', { class: f.type === 'money' ? 'right' : null, text: f.label }); }))
        .concat([el('th', { text: '' }), el('th', { text: '' })]));
      wrap.appendChild(el('div', { class: 'tablewrap' }, [el('table', { class: 'data te-t tbl-fit' }, [el('thead', {}, [head]), tb])]));
      if (!list.length) wrap.appendChild(el('div', { class: 'empty', text: 'No title matches.' }));
      wrap.appendChild(el('div', { class: 'te-pager' }, [
        el('button', { type: 'button', class: 'btn small', text: 'Previous', disabled: st.page === 0, onclick: function () { st.page--; draw(); } }),
        el('span', { text: 'Page ' + (st.page + 1) + ' of ' + pages + ' (' + list.length + ' titles)' }),
        el('button', { type: 'button', class: 'btn small', text: 'Next', disabled: st.page >= pages - 1, onclick: function () { st.page++; draw(); } })
      ]));
    }

    function rowEl(r) {
      var key = keyOf(r), F = fields(r), inputs = {};
      var note = st.notes[key] || {};
      var msg = el('td', { class: 'te-msg' + (note.err ? ' err' : ''), text: note.text || '' });
      var save = el('button', { type: 'button', class: 'btn small primary', text: 'Save', disabled: true });
      function read() {
        // {changes, expect, bad}: what differs from the tracker, the tracker values those edits are based on, and a
        // field whose text cannot be used (a half-typed date or number never clears a cell)
        var out = { changes: {}, expect: {}, bad: null };
        F.forEach(function (f) {
          var inp = inputs[f.col], v = inp.value.trim();
          if (inp.validity && inp.validity.badInput) { out.bad = f.label; return; }
          if (same(f, v, f.base)) return;
          var val;
          if (v === '') val = null;   // an emptied box clears the cell
          else if (f.type === 'money') { val = U.toNumber(v); if (val === null || val < 0) { out.bad = f.label; return; } }
          else { if (!/^\d{4}-\d{2}-\d{2}$/.test(v) || v < '2000-01-01' || v > '2100-12-31') { out.bad = f.label; return; } val = v; }
          out.changes[f.col] = val;
          out.expect[f.col] = f.type === 'money' ? (U.toNumber(f.base) === null ? null : U.toNumber(f.base)) : (iso(f.base) || null);
        });
        return out;
      }
      function mark() {
        var d = read(), n = Object.keys(d.changes).length;
        F.forEach(function (f) { inputs[f.col].classList.toggle('changed', f.col in d.changes); });
        save.disabled = !n && !d.bad;
        var draft = {};
        F.forEach(function (f) { if (!same(f, inputs[f.col].value.trim(), f.base) || (inputs[f.col].validity && inputs[f.col].validity.badInput)) draft[f.col] = inputs[f.col].value; });
        if (Object.keys(draft).length) st.drafts[key] = draft; else delete st.drafts[key];
        if (n || d.bad) { msg.textContent = d.bad ? d.bad + ' is not a valid value' : 'not saved'; msg.className = 'te-msg' + (d.bad ? ' err' : ''); delete st.notes[key]; }
        else if (!st.notes[key]) msg.textContent = '';
      }
      var cells = [el('td', { text: r.title })];
      var draft = st.drafts[key] || {};
      F.forEach(function (f) {
        var start = f.col in draft ? draft[f.col] : (f.type === 'date' ? iso(f.base) : num(f.base));
        var inp = f.type === 'date' ? el('input', { type: 'date', min: '2000-01-01', max: '2100-12-31', value: start, 'aria-label': f.label + ' for ' + r.title })
          : el('input', { type: 'number', step: '0.01', min: '0', value: start, 'aria-label': f.label + ' for ' + r.title });
        inp.addEventListener('input', mark);
        inp.addEventListener('change', mark);
        inp.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !save.disabled) save.click(); });
        inputs[f.col] = inp;
        cells.push(el('td', { class: 'te-in' + (f.type === 'money' ? ' te-money' : '') }, [inp]));
      });
      save.addEventListener('click', function () {
        var d = read();
        if (d.bad) { msg.textContent = d.bad + ' is not a valid value'; msg.className = 'te-msg err'; return; }
        if (!Object.keys(d.changes).length) return;
        save.disabled = true; msg.textContent = 'saving to the tracker...'; msg.className = 'te-msg';
        SAM.api.post('/api/tracker_edit', { entity_id: r.entity_id, title: r.title, row: r._row, changes: d.changes, expect: d.expect }).then(function () {
          F.forEach(function (f) { if (f.col in d.changes) f.base = d.changes[f.col]; inputs[f.col].classList.remove('changed'); });
          delete st.drafts[key];
          st.notes[key] = { text: 'saved to the tracker ' + new Date().toLocaleTimeString() };
          msg.textContent = st.notes[key].text; msg.className = 'te-msg';
          SAM.toast('Saved ' + r.title + ' to the tracker');
          reloadWhenRefreshed();
        }).catch(function (e) {
          st.notes[key] = { text: e.message, err: true };
          msg.textContent = e.message; msg.className = 'te-msg err'; save.disabled = false;
        });
      });
      cells.push(el('td', {}, [save]));
      cells.push(msg);
      var tr = el('tr', { class: 'tbl-static' }, cells);
      if (draft && Object.keys(draft).length) setTimeout(mark, 0);   // restore the unsaved marks after a redraw
      return tr;
    }

    var t = null;
    search.addEventListener('input', function () { clearTimeout(t); t = setTimeout(function () { st.q = search.value; st.page = 0; draw(); }, 200); });
    openCb.addEventListener('change', function () { st.openOnly = openCb.checked; st.page = 0; draw(); });
    draw();
  }

  var IMPL = {
    label: 'Edit the tracker',
    description: 'Edit Start, End, Previous $ and FY $ in place; each Save writes to the renewals tracker workbook.',
    help: 'trackeredit: "dataset" (default "renewals"), "query". Saves go to POST /api/tracker_edit with the values the edit was based on. Live dashboard only, and only when dashboard.json has "tracker_write": {"enabled": true}.',
    defaults: { title: 'Edit the tracker', width: 12, dataset: 'renewals' },
    tableView: false,
    render: render
  };
  function register() { if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('trackeredit', IMPL); }
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
