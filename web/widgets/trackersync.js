/* SAM Runway widget: trackersync.
   Brings a ServiceNow export into the dashboard and the renewals tracker, and shows what is waiting for approval.
   Drop the ast_contract .csv on the box (or choose it): the server saves it in the ServiceNow exports folder,
   refreshes, and writes each title's ServiceNow spend for last fiscal year into the tracker's Previous $. Changes that
   look drastic, and titles new in ServiceNow (proposed as new tracker rows), wait here for Approve or Reject.
   Also lists changes held because the tracker is open in Excel or OneDrive is still syncing it, failures, and the
   last changes written.
   Server API: GET /api/tracker_sync; POST /api/tracker_sync/upload, /run, /decide, /retry. Live dashboard only,
   and only when dashboard.json has "tracker_write": {"enabled": true}; otherwise the widget shows a note. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  var CSS =
    '.ts-drop { border: 2px dashed var(--ring-strong); border-radius: 10px; padding: 18px; text-align: center; color: var(--text-secondary); cursor: pointer; }\n' +
    '.ts-drop.over { border-color: var(--series-1); background: color-mix(in srgb, var(--series-1) 8%, transparent); }\n' +
    '.ts-drop b { color: var(--text-primary); }\n' +
    '.ts-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 10px 0; }\n' +
    '.ts-status { font-size: 12.5px; padding: 8px 10px; border-radius: 8px; background: var(--surface-2); margin: 10px 0; }\n' +
    '.ts-status.err { background: color-mix(in srgb, var(--status-critical) 14%, transparent); }\n' +
    '.ts-h { font-size: 13px; font-weight: 650; margin: 16px 0 6px; }\n' +
    '.ts-t td.ts-why { color: var(--text-secondary); font-size: 12px; }\n' +
    '.ts-t td .ts-new { font-size: 12px; color: var(--text-secondary); }\n' +
    '.ts-act { white-space: nowrap; }\n' +
    '.ts-act .btn { margin-right: 4px; }\n';
  if (document.head && !document.getElementById('trackersync-style')) document.head.appendChild(el('style', { id: 'trackersync-style', text: CSS }));

  function money(v) { var n = U.toNumber(v); return n === null ? 'blank' : U.fmtMoney(n); }
  function show(col, v) {
    if (v === null || v === undefined || v === '') return 'blank';
    if (/\$\s*$/.test(String(col || ''))) return money(v);   // Previous $ and the sheet's fiscal-year amount column
    if (/Date/.test(col)) return U.fmtDate(String(v).slice(0, 10), true);
    return String(v);
  }
  function newRowText(v) {
    v = v || {};
    return [v.Reseller, v['Start Date'] && v['End Date'] ? U.fmtDate(v['Start Date'], true) + ' to ' + U.fmtDate(v['End Date'], true) : null,
      v['Previous $'] ? 'Previous $ ' + money(v['Previous $']) : null].filter(Boolean).join(' | ');
  }

  // after a write the server refreshes in the background: wait for it, then reload the dashboard data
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

  function render(body, cfg) {
    if (SAM.state.static) {
      body.appendChild(el('div', { class: 'empty', text: 'Bringing in a ServiceNow export and approving tracker changes work in the live dashboard on the PC that runs it, not in this shared copy.' }));
      return;
    }
    var tw = SAM.cfg().tracker_write;
    if (!(tw && tw.enabled === true)) {
      body.appendChild(el('div', { class: 'empty', text: 'Tracker write-back is off. Set tracker_write.enabled to true in config/dashboard.json to turn it on.' }));
      return;
    }
    var box = el('div');
    body.appendChild(box);
    var selected = {};
    var lastRunning = null;

    function post(path, payload, okMsg) {
      return SAM.api.post(path, payload).then(function (j) {
        if (okMsg) SAM.toast(okMsg);
        if (j && j.result && j.result.written) reloadWhenRefreshed();
        if (j && j.result && j.result.error) SAM.toast(j.result.error, true);
        load();
        return j;
      }).catch(function (e) { SAM.toast(e.message, true); load(); });
    }
    function upload(file) {
      if (!file) return;
      if (!/\.csv$/i.test(file.name)) { SAM.toast('Drop the ServiceNow export as a .csv file', true); return; }
      var rd = new FileReader();
      rd.onload = function () {
        var text = String(rd.result || '');
        SAM.api.post('/api/tracker_sync/upload', { filename: file.name, text: text }).then(function () {
          SAM.toast('Uploaded ' + file.name + '; processing'); load();
        }).catch(function (e) {
          if (/looks partial/.test(e.message) && window.confirm(e.message + '\n\nUse this export anyway? Only do this if ServiceNow really has fewer contracts now.')) {
            post('/api/tracker_sync/upload', { filename: file.name, text: text, force: true }, 'Uploaded ' + file.name + '; processing');
          } else SAM.toast(e.message, true);
        });
      };
      rd.onerror = function () { SAM.toast('Could not read ' + file.name, true); };
      rd.readAsText(file);
    }

    function load(first) {
      if (!first && !body.isConnected) return;   // the view was left: stop polling (the first call runs before the body is attached)
      SAM.api.get('/api/tracker_sync').then(draw).catch(function (e) {
        U.clear(box); box.appendChild(el('div', { class: 'werror', text: 'Could not load the tracker sync state: ' + e.message }));
      });
    }

    function table(items, cols, actions) {
      var tb = el('tbody');
      items.forEach(function (i) {
        var tds = [];
        if (actions === 'pending') {
          var cb = el('input', { type: 'checkbox', 'aria-label': 'Select ' + i.title });
          cb.checked = !!selected[i.id];
          cb.addEventListener('change', function () { selected[i.id] = cb.checked; });
          tds.push(el('td', {}, [cb]));
        }
        tds.push(el('td', { text: i.title || '' }));
        if (i.kind === 'new_row') {
          tds.push(el('td', {}, [el('span', { class: 'badge b-req', text: 'New tracker row' })]));
          tds.push(el('td', { colspan: '2' }, [el('span', { class: 'ts-new', text: newRowText(i.new) })]));
        } else {
          tds.push(el('td', { text: i.column || '' }));
          tds.push(el('td', { class: 'money', text: i.kind === 'info' && !i.column ? '' : show(i.column, i.old) }));
          tds.push(el('td', { class: 'money', text: i.kind === 'info' && !i.column ? '' : show(i.column, i.new) }));
        }
        tds.push(el('td', { class: 'ts-why', text: (i.error ? i.error + '. ' : '') + (i.note ? i.note + '. ' : '') + (i.reason || '') }));
        if (cols.indexOf('when') >= 0) tds.push(el('td', { text: i.applied_at || i.decided_at || i.at || '' }));
        if (actions === 'pending' || actions === 'failed' || actions === 'stale') {
          tds.push(el('td', { class: 'ts-act' }, [
            el('button', { type: 'button', class: 'btn small primary', text: actions === 'failed' ? 'Try again' : actions === 'stale' ? 'Approve again' : 'Approve', onclick: function () { post('/api/tracker_sync/decide', { ids: [i.id], decision: 'approve' }); } }),
            el('button', { type: 'button', class: 'btn small', text: 'Reject', onclick: function () { post('/api/tracker_sync/decide', { ids: [i.id], decision: 'reject' }); } })
          ]));
        }
        tb.appendChild(el('tr', { class: 'tbl-static' }, tds));
      });
      var head = (actions === 'pending' ? ['', 'Title', 'Field', 'Now', 'Proposed', 'Why'] : ['Title', 'Field', 'Was', 'Now', 'Note'])
        .concat(cols.indexOf('when') >= 0 ? ['When'] : []).concat(actions === 'pending' || actions === 'failed' || actions === 'stale' ? [''] : []);
      return el('div', { class: 'tablewrap' }, [el('table', { class: 'data ts-t' }, [
        el('thead', {}, [el('tr', {}, head.map(function (h) { return el('th', { text: h }); }))]), tb])]);
    }

    function draw(st) {
      U.clear(box);
      var items = st.items || [];
      var input = el('input', { type: 'file', accept: '.csv,text/csv', style: { display: 'none' } });
      input.addEventListener('change', function () { upload(input.files && input.files[0]); input.value = ''; });
      var drop = el('div', { class: 'ts-drop', role: 'button', tabindex: '0', 'aria-label': 'Drop or choose the ServiceNow export' }, [
        el('div', {}, [el('b', { text: 'Drop the ServiceNow export here' }), document.createTextNode(' (the ast_contract .csv with yearly_cost), or click to choose it.')]),
        el('div', { style: { fontSize: '11.5px', marginTop: '4px' }, text: 'It is saved in the ServiceNow exports folder, the dashboard refreshes, and the ServiceNow spend of each title for last fiscal year goes into the Previous $ column of the tracker. Drastic changes and new titles wait below for your approval.' })
      ]);
      drop.addEventListener('click', function () { input.click(); });
      drop.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } });
      drop.addEventListener('dragover', function (e) { e.preventDefault(); drop.classList.add('over'); });
      drop.addEventListener('dragleave', function () { drop.classList.remove('over'); });
      drop.addEventListener('drop', function (e) { e.preventDefault(); drop.classList.remove('over'); upload(e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]); });
      box.appendChild(drop); box.appendChild(input);
      box.appendChild(el('div', { class: 'ts-row' }, [
        el('button', { type: 'button', class: 'btn small', text: 'Sync Previous $ from the loaded export', disabled: st.running,
          title: 'Run the same check against the ServiceNow export already loaded, without uploading a new one',
          onclick: function () { post('/api/tracker_sync/run', {}, 'Checking the tracker against ServiceNow'); } }),
        st.tracker_open_by ? el('span', { class: 'badge b-warning', text: 'Tracker open in Excel (' + st.tracker_open_by + '): writes wait until it is closed' }) : null,
        !st.tracker_open_by && st.tracker_sync_wait ? el('span', { class: 'badge b-warning', title: st.tracker_sync_wait, text: 'OneDrive is still syncing the tracker: writes wait until it finishes' }) : null
      ]));
      if (st.tracker_problem) box.appendChild(el('div', { class: 'ts-status err', text: 'Nothing can be written to the tracker right now: ' + st.tracker_problem }));

      var b = (st.batches || [])[(st.batches || []).length - 1];
      if (b) {
        var c = b.counts || {};
        var txt = b.status === 'processing' ? 'Working on ' + (b.file || 'the loaded export') + ' (started ' + b.started + ')... this takes about a minute.'
          : b.status === 'failed' ? 'The last run failed (' + (b.finished || '') + '): ' + (b.message || '')
          : 'Last run ' + (b.finished || '') + (b.file ? ' on ' + b.file : ' on the loaded export') + ': ' + (c.written || 0) + ' change(s) written to the tracker, ' +
            (c.waiting_approval || 0) + ' waiting for your approval (' + (c.new_titles || 0) + ' new title(s)), ' + (c.info || 0) + ' note(s)' +
            (c.tracker_busy ? ', ' + c.tracker_busy + ' held (the tracker was open in Excel or OneDrive was still syncing it)' : '') + (c.stale ? ', ' + c.stale + ' changed in the tracker since proposed' : '') +
            (c.failed ? ', ' + c.failed + ' failed' : '') + '.';
        box.appendChild(el('div', { class: 'ts-status' + (b.status === 'failed' ? ' err' : ''), text: txt }));
      }

      var pending = items.filter(function (i) { return i.status === 'pending'; });
      box.appendChild(el('div', { class: 'ts-h', text: 'Waiting for your approval (' + pending.length + ')' }));
      if (pending.length) {
        box.appendChild(el('div', { class: 'ts-row' }, [
          el('button', { type: 'button', class: 'btn small primary', text: 'Approve selected', onclick: function () {
            var ids = pending.filter(function (i) { return selected[i.id]; }).map(function (i) { return i.id; });
            if (!ids.length) { SAM.toast('Tick the rows to approve first', true); return; }
            post('/api/tracker_sync/decide', { ids: ids, decision: 'approve' }, 'Approved ' + ids.length);
          } }),
          el('button', { type: 'button', class: 'btn small', text: 'Reject selected', onclick: function () {
            var ids = pending.filter(function (i) { return selected[i.id]; }).map(function (i) { return i.id; });
            if (!ids.length) { SAM.toast('Tick the rows to reject first', true); return; }
            post('/api/tracker_sync/decide', { ids: ids, decision: 'reject' }, 'Rejected ' + ids.length);
          } }),
          el('button', { type: 'button', class: 'btn small', text: 'Select all', onclick: function () { pending.forEach(function (i) { selected[i.id] = true; }); draw(st); } })
        ]));
        box.appendChild(table(pending, [], 'pending'));
      } else box.appendChild(el('div', { class: 'empty', text: 'Nothing is waiting.' }));

      var waiting = items.filter(function (i) { return i.status === 'waiting'; });
      if (waiting.length) {
        box.appendChild(el('div', { class: 'ts-h', text: 'Approved, not written yet (' + waiting.length + ')' }));
        box.appendChild(el('div', { class: 'ts-row' }, [el('button', { type: 'button', class: 'btn small primary', text: 'Write them now',
          onclick: function () { post('/api/tracker_sync/retry', {}, 'Trying again'); } })]));
        box.appendChild(table(waiting, [], 'waiting'));
      }
      var stale = items.filter(function (i) { return i.status === 'stale'; });
      if (stale.length) {
        box.appendChild(el('div', { class: 'ts-h', text: 'Changed in the tracker since proposed (' + stale.length + ')' }));
        box.appendChild(el('div', { class: 'muted', style: { fontSize: '11.5px', marginBottom: '6px' }, text: 'Someone changed these cells after the proposal. Approve again to write the ServiceNow figure over the new value, or Reject to keep it.' }));
        box.appendChild(table(stale, [], 'stale'));
      }
      var failed = items.filter(function (i) { return i.status === 'failed'; });
      if (failed.length) {
        box.appendChild(el('div', { class: 'ts-h', text: 'Could not be written (' + failed.length + ')' }));
        box.appendChild(table(failed, [], 'failed'));
      }
      var done = items.filter(function (i) { return i.status === 'applied'; }).slice(-40).reverse();
      box.appendChild(el('div', { class: 'ts-h', text: 'Written to the tracker (latest ' + done.length + ')' }));
      box.appendChild(done.length ? table(done, ['when'], null) : el('div', { class: 'empty', text: 'Nothing written yet.' }));
      var info = items.filter(function (i) { return i.status === 'info' || i.status === 'rejected' || i.status === 'superseded'; }).slice(-60).reverse();
      if (info.length) {
        var det = el('details', {}, [el('summary', { text: 'Notes and rejected changes (' + info.length + ')' })]);
        det.appendChild(table(info, ['when'], null));
        box.appendChild(det);
      }

      // keep polling while a run is going; reload the dashboard data when it finishes
      if (st.running) setTimeout(load, 3000);
      if (lastRunning === true && !st.running) reloadWhenRefreshed();
      lastRunning = st.running;
    }
    load(true);
  }

  var IMPL = {
    label: 'Tracker sync',
    description: 'Drop a ServiceNow export; approve drastic changes and new titles before they are written to the tracker.',
    help: 'trackersync: no fields. Needs dashboard.json "tracker_write": {"enabled": true}. Uses GET /api/tracker_sync and POST /api/tracker_sync/upload|run|decide|retry. Thresholds for "drastic": dashboard.json "tracker_sync": {"drastic_pct": 25, "drastic_min_usd": 2500}.',
    defaults: { title: 'ServiceNow export and tracker updates', width: 12 },
    tableView: false,
    render: render
  };
  function register() { if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('trackersync', IMPL); }
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
