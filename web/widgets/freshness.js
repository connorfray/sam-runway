/* SAM Runway widget: freshness
   Compact data-freshness table over every configured source (SAM.sourceStatuses()).
   One row per source: label, as-of date, age in days, status badge, record count, files read, notes.
   Clicking a row (or pressing Enter / Space on it) jumps to Settings. Below the table: a short legend
   line and, in server mode only, a Refresh data button that posts /api/refresh and reloads the page.
   Plain browser JavaScript, ES2015 level, no build step. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  // ---------------------------------------------------------------- small style block (freshness only)
  var STYLE_ID = 'fresh-widget-style';
  function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = '' +
      '.fresh-wrap table.data th { cursor: default; }' +
      '.fresh-wrap table.data tbody tr:focus { background: var(--surface-2); outline: 2px solid var(--focus); outline-offset: -2px; }' +
      '.fresh-wrap table.data tr.fresh-off td { color: var(--text-muted); }' +
      '.fresh-wrap table.data td.fresh-files .ellipsis, .fresh-wrap table.data td.fresh-notes .ellipsis { max-width: 260px; }' +
      '.fresh-wrap.fresh-compact table.data { font-size: 11.5px; }' +
      '.fresh-wrap.fresh-compact table.data th, .fresh-wrap.fresh-compact table.data td { padding: 3px 6px; }' +
      '.fresh-wrap.fresh-compact table.data .badge { font-size: 10.5px; }' +
      '.fresh-foot { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 8px; font-size: 11.5px; }' +
      '.fresh-foot .fresh-legend { color: var(--text-muted); flex: 1 1 240px; }';
    var node = document.createElement('style');
    node.id = STYLE_ID;
    node.appendChild(document.createTextNode(css));
    (document.head || document.documentElement).appendChild(node);
  }

  // ---------------------------------------------------------------- helpers
  /* Map a freshness class (from U.freshness) to a badge class and label. */
  function badgeFor(cls) {
    switch (cls) {
      case 'fresh': return { cls: 'b-good', label: 'fresh' };
      case 'aging': return { cls: 'b-warning', label: 'aging' };
      case 'stale': return { cls: 'b-critical', label: 'stale' };
      case 'cached': return { cls: 'b-serious', label: 'cached copy' };
      case 'error': return { cls: 'b-critical', label: 'failed' };
      case 'off': return { cls: 'b-neutral', label: 'off' };
      default: return { cls: 'b-neutral', label: 'unknown' };
    }
  }

  function fileName(p) {
    var s = U.text(p);
    var parts = s.split(/[\\\/]/);
    return parts[parts.length - 1] || s;
  }

  /* Sum of the per-dataset record counts; null when there are none. */
  function sumCounts(counts) {
    if (!counts || typeof counts !== 'object') return null;
    var total = null;
    Object.keys(counts).forEach(function (k) {
      var n = U.toNumber(counts[k]);
      if (n === null) return;
      total = (total === null ? 0 : total) + n;
    });
    return total;
  }

  function countParts(counts) {
    if (!counts || typeof counts !== 'object') return [];
    return Object.keys(counts).map(function (k) {
      var n = U.toNumber(counts[k]);
      return String(k).split('.').pop() + ' ' + (n === null ? U.text(counts[k]) : U.fmtNum(n));
    });
  }

  /* The error, else the first non-blank warning. */
  function firstNote(src) {
    if (!U.isBlank(src.error)) return U.text(src.error);
    var w = Array.isArray(src.warnings) ? src.warnings : [];
    for (var i = 0; i < w.length; i++) if (!U.isBlank(w[i])) return U.text(w[i]);
    return '';
  }

  function allNotes(src) {
    var out = [];
    if (!U.isBlank(src.error)) out.push('Error: ' + U.text(src.error));
    var w = Array.isArray(src.warnings) ? src.warnings : [];
    w.forEach(function (x) { if (!U.isBlank(x)) out.push(U.text(x)); });
    return out.join('\n');
  }

  function staleLimit(src) {
    var limit = U.toNumber(src.stale_after_days);
    if (limit === null) limit = U.toNumber((SAM.cfg().thresholds || {}).stale_after_days);
    if (limit === null || limit <= 0) limit = 30;
    return limit;
  }

  function goSettings() { if (SAM.go) SAM.go('#/settings'); else location.hash = '#/settings'; }

  function safeFreshness(src) {
    try {
      var f = U.freshness(src);
      if (f && typeof f === 'object') return f;
    } catch (e) { /* fall through */ }
    return { cls: 'unknown', label: '', age: null };
  }

  // ---------------------------------------------------------------- render
  function render(body, cfg, ctx) {
    ensureStyle();
    cfg = cfg || {};
    var showDisabled = cfg.show_disabled === true;
    var showFiles = cfg.show_files !== false;
    var showNotes = cfg.show_notes !== false;
    var compact = cfg.compact === true;

    var all = SAM.sourceStatuses();
    if (!Array.isArray(all)) all = [];
    all = all.filter(function (s) { return s && typeof s === 'object'; });
    var list = all.filter(function (s) { return showDisabled || !!s.enabled; });

    if (!list.length) {
      var msg = all.length
        ? 'All configured sources are disabled. Set show_disabled to true to list them.'
        : 'No data sources are configured. Add sources in config/sources.json.';
      body.appendChild(el('div', { class: 'empty', text: msg }));
      return;
    }

    var wrap = el('div', { class: 'tablewrap fresh-wrap' + (compact ? ' fresh-compact' : '') });
    var tbl = el('table', { class: 'data' });
    var heads = [
      { text: 'Source', cls: null },
      { text: 'As of', cls: null },
      { text: 'Age', cls: 'right' },
      { text: 'Status', cls: null },
      { text: 'Records', cls: 'right' }
    ];
    if (showFiles) heads.push({ text: 'Files', cls: null });
    if (showNotes) heads.push({ text: 'Notes', cls: null });
    tbl.appendChild(el('thead', {}, [el('tr', {}, heads.map(function (h) {
      return el('th', { class: h.cls, text: h.text });
    }))]));

    var tb = el('tbody');
    list.forEach(function (s) {
      var f = safeFreshness(s);
      var b = badgeFor(f.cls);
      var label = U.text(s.label || s.id) || '(unnamed source)';
      var asOf = s.as_of ? U.fmtDate(s.as_of, true) : '';
      var age = (f.age === null || f.age === undefined) ? '' : (f.age + 'd');
      var total = sumCounts(s.counts);
      var paths = Array.isArray(s.paths) ? s.paths.filter(function (p) { return !U.isBlank(p); }).map(function (p) { return U.text(p); }) : [];
      var limit = staleLimit(s);

      var tr = el('tr', {
        class: f.cls === 'off' ? 'fresh-off' : null,
        tabindex: '0',
        role: 'link',
        'aria-label': label + ', ' + b.label + '. Opens Settings.',
        onclick: goSettings,
        onkeydown: function (e) {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); goSettings(); }
        }
      });

      tr.appendChild(el('td', {}, [el('b', { text: label })]));
      tr.appendChild(el('td', { class: 'date', text: asOf }));
      // pixel style only: the 10-block age meter (hidden in the standard style)
      var hasAge = !(f.age === null || f.age === undefined);
      tr.appendChild(el('td', { class: 'num' }, [hasAge ? U.pxMeter(f.age, limit, f.cls, true) : null, age || null, hasAge ? el('span', { class: 'px-only', text: '/' + limit + 'd' }) : null]));
      tr.appendChild(el('td', {}, [el('span', { class: 'badge ' + b.cls, text: b.label })]));
      tr.appendChild(el('td', { class: 'num', text: total === null ? '' : U.fmtNum(total) }));
      if (showFiles) {
        tr.appendChild(el('td', { class: 'wrap fresh-files' }, [
          el('span', { class: 'ellipsis', title: paths.length ? paths.join('\n') : null, text: paths.map(fileName).join(', ') })
        ]));
      }
      if (showNotes) {
        var full = allNotes(s);
        tr.appendChild(el('td', { class: 'wrap fresh-notes' }, [
          el('span', { class: 'ellipsis', title: full || null, text: firstNote(s) })
        ]));
      }

      U.bindTip(tr, function () {
        var lines = [];
        lines.push(f.label || b.label);
        lines.push('Stale after ' + limit + ' days, fresh within ' + Math.round(limit * 0.6) + '.');
        if (!U.isBlank(s.type)) lines.push('Type: ' + U.text(s.type));
        var parts = countParts(s.counts);
        if (parts.length) lines.push('Records: ' + parts.join(', '));
        if (paths.length) lines.push('Files: ' + paths.map(fileName).join(', '));
        if (!U.isBlank(s.error)) lines.push('Error: ' + U.text(s.error));
        lines.push('Click to open Settings.');
        return { title: label, lines: lines };
      });

      tb.appendChild(tr);
    });
    tbl.appendChild(tb);
    wrap.appendChild(tbl);
    body.appendChild(wrap);

    // footer: legend line plus (server mode only) the refresh button
    var foot = el('div', { class: 'fresh-foot' });
    foot.appendChild(el('span', {
      class: 'muted fresh-legend',
      text: 'Fresh = within 60% of the stale threshold. Stale = beyond the threshold set per source in config/sources.json.'
    }));
    if (!SAM.state.static) {
      var btn = el('button', { class: 'btn small', text: 'Refresh data', title: 'Re-read every source file, then reload the page' });
      btn.addEventListener('click', function () {
        if (!SAM.api || typeof SAM.api.post !== 'function') {
          if (SAM.toast) SAM.toast('Refresh is not available here.', true);
          return;
        }
        btn.disabled = true;
        btn.textContent = 'Refreshing ...';
        var p;
        try { p = SAM.api.post('/api/refresh'); } catch (e) { p = Promise.reject(e); }
        p.then(function () {
          location.reload();
        }).catch(function (err) {
          btn.disabled = false;
          btn.textContent = 'Refresh data';
          var m = err && err.message ? err.message : String(err);
          if (SAM.toast) SAM.toast('Refresh failed: ' + m, true);
        });
      });
      foot.appendChild(btn);
    }
    body.appendChild(foot);
  }

  // ---------------------------------------------------------------- register
  var IMPL = {
    label: 'Data freshness',
    description: 'One row per data source: as-of date, age, status, record count, files read, and notes.',
    help: 'Freshness widget. Reads the source status list (SAM.sourceStatuses()), so no "dataset" or "query" is needed.\n' +
      '"show_disabled" (default false): also list sources with enabled=false, shown muted with an "off" badge.\n' +
      '"show_files" (default true): show the Files column (file names; full paths on hover).\n' +
      '"show_notes" (default true): show the Notes column (load error, else the first warning; everything on hover).\n' +
      '"compact" (default false): tighter rows and smaller text.\n' +
      'Status badges: fresh (within 60% of the stale threshold), aging, stale, cached copy, failed, off. ' +
      'Clicking a row opens Settings. In server mode a Refresh data button re-reads every source and reloads the page.',
    defaults: { title: 'Data freshness', width: 6, show_disabled: false, show_files: true, show_notes: true, compact: false },
    tableView: false,
    render: render
  };

  function register() {
    if (SAM.widgets && typeof SAM.widgets.register === 'function') { SAM.widgets.register('freshness', IMPL); return true; }
    return false;
  }
  if (!register()) {
    // Widget scripts load before app.js defines the registry; register once the document has parsed.
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
    else setTimeout(register, 0);
  }
})();
