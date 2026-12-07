/* SAM Runway widget: kpi
   A row of stat tiles. Each tile queries one dataset, reduces the records to a single figure
   (count, sum, avg, min, max, distinct), formats it, optionally flags a severity level, and
   either navigates to a view or opens a modal listing the underlying records. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  var MAX_LIST = 60;
  var TITLE_FIELDS = ['name', 'Title', 'title', 'vendor', 'short_description', 'label'];
  var LEVELS = ['critical', 'serious', 'warning', 'good', 'neutral'];

  // ---------------------------------------------------------------- small style block (kpi only)
  function ensureStyle() {
    if (document.getElementById('kpi-style')) return;
    var css = '' +
      '.kpi-tiles .tile:focus { outline: 2px solid var(--focus); outline-offset: 1px; }' +
      '.kpi-tiles .tile .value { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }' +
      '.kpi-tiles .tile .sub { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }' +
      '.kpi-modal .items { max-height: 62vh; overflow: auto; margin-top: 8px; }' +
      '.kpi-modal .item:focus { outline: 2px solid var(--focus); outline-offset: 1px; background: var(--surface-2); }' +
      '.kpi-modal .meta { font-size: 12px; color: var(--text-secondary); }';
    var st = document.createElement('style');
    st.id = 'kpi-style';
    st.appendChild(document.createTextNode(css));
    document.head.appendChild(st);
  }

  // ---------------------------------------------------------------- helpers
  function isObj(rec) {
    return !!rec && typeof rec === 'object';
  }

  function titleOf(rec) {
    if (!rec || typeof rec !== 'object') return 'Record';
    for (var i = 0; i < TITLE_FIELDS.length; i++) {
      var v = rec[TITLE_FIELDS[i]];
      if (!U.isBlank(v)) return Array.isArray(v) ? v.join(', ') : String(v);
    }
    if (!U.isBlank(rec.id)) return String(rec.id);
    return 'Record';
  }

  function levelOk(level) {
    return typeof level === 'string' && LEVELS.indexOf(level) >= 0;
  }

  /* Reduce records to one number (or null when nothing numeric was found). */
  function computeMetric(records, metric) {
    metric = metric || {};
    var fn = String(metric.fn || 'count').toLowerCase();
    var field = metric.field;
    if (fn === 'count') return records.length;
    if (fn === 'distinct') {
      var seen = {}; var n = 0;
      records.forEach(function (r) {
        if (!isObj(r)) return;
        var v = U.getField(r, field);
        var arr = Array.isArray(v) ? v : [v];
        arr.forEach(function (x) {
          if (U.isBlank(x)) return;
          // prefixed key so values like "constructor" do not collide with inherited properties
          var k = 'k:' + String(x).toLowerCase();
          if (!Object.prototype.hasOwnProperty.call(seen, k)) { seen[k] = 1; n += 1; }
        });
      });
      return n;
    }
    if (fn !== 'sum' && fn !== 'avg' && fn !== 'min' && fn !== 'max') {
      // unknown fn: fall back to count so the tile still shows something sensible
      return records.length;
    }
    var nums = [];
    records.forEach(function (r) {
      if (!isObj(r)) return;
      var raw = U.getField(r, field);
      if (U.isBlank(raw)) return;
      var num = U.toNumber(raw);
      if (num !== null && !isNaN(num)) nums.push(num);
    });
    if (!nums.length) return null;
    var total = 0;
    var i;
    if (fn === 'sum' || fn === 'avg') {
      for (i = 0; i < nums.length; i++) total += nums[i];
      return fn === 'sum' ? total : total / nums.length;
    }
    if (fn === 'min') {
      var mn = nums[0];
      for (i = 1; i < nums.length; i++) if (nums[i] < mn) mn = nums[i];
      return mn;
    }
    // max
    var mx = nums[0];
    for (i = 1; i < nums.length; i++) if (nums[i] > mx) mx = nums[i];
    return mx;
  }

  /* Format a value for display. compact defaults to true for money, false otherwise. */
  function formatValue(v, format, compact) {
    if (v === null || v === undefined || v === '') return '';
    format = String(format || 'number').toLowerCase();
    if (format === 'text') return U.text(v);
    var n = typeof v === 'number' ? v : U.toNumber(v);
    if (n === null || isNaN(n)) return U.text(v);
    if (format === 'money') return U.fmtMoney(n, compact !== false);
    if (format === 'pct') return U.fmtPct(n);
    if (format === 'days') return U.fmtNum(Math.round(n), false) + 'd';
    // number
    return U.fmtNum(n, compact === true);
  }

  /* Severity: a fixed level string, or an ordered list of rules evaluated on the value.
     Rule fields: gte, gt, lte, lt, eq (any combination, all must hold); a rule with no
     condition always matches, which makes it a handy default at the end of the list. */
  function hasCond(rule, key) {
    return rule[key] !== undefined && rule[key] !== null;
  }

  function ruleMatches(rule, v) {
    if (!rule || typeof rule !== 'object') return false;
    var t;
    // a threshold that is not numeric never matches (so a malformed rule does not flag every tile)
    if (hasCond(rule, 'gte')) { t = U.toNumber(rule.gte); if (t === null || isNaN(t) || !(v >= t)) return false; }
    if (hasCond(rule, 'gt')) { t = U.toNumber(rule.gt); if (t === null || isNaN(t) || !(v > t)) return false; }
    if (hasCond(rule, 'lte')) { t = U.toNumber(rule.lte); if (t === null || isNaN(t) || !(v <= t)) return false; }
    if (hasCond(rule, 'lt')) { t = U.toNumber(rule.lt); if (t === null || isNaN(t) || !(v < t)) return false; }
    if (hasCond(rule, 'eq')) { t = U.toNumber(rule.eq); if (t === null || isNaN(t) || v !== t) return false; }
    // every present condition held (or there were none): the rule matches
    return true;
  }

  function severityOf(tile, value) {
    if (levelOk(tile.level)) return tile.level;
    var sev = tile.severity;
    if (levelOk(sev)) return sev;
    if (!Array.isArray(sev)) return null;
    if (value === null || value === undefined) return null;
    var num = typeof value === 'number' ? value : U.toNumber(value);
    if (num === null || isNaN(num)) return null;
    for (var i = 0; i < sev.length; i++) {
      var rule = sev[i];
      if (ruleMatches(rule, num)) return levelOk(rule.level) ? rule.level : null;
    }
    return null;
  }

  function subText(tile, records, value) {
    var sub = tile.sub;
    if (sub === null || sub === undefined || sub === '') return '';
    if (typeof sub === 'string') return sub;
    if (typeof sub !== 'object') return String(sub);
    var sv = sub.metric ? computeMetric(records, sub.metric) : value;
    var txt = formatValue(sv, sub.format || 'number', sub.compact);
    if (txt === '') txt = 'n/a';
    return U.text(sub.prefix) + txt + U.text(sub.suffix);
  }

  function sourceLine(src) {
    if (!src) return 'Derived dataset, no single source';
    var f = U.freshness(src);
    return (src.short || src.label || src.id || 'Source') + ', ' + f.label;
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

  // ---------------------------------------------------------------- modal with the records
  function openList(tile, dsName, records, asOf, ctx) {
    var n = records.length;
    var shown = records.filter(isObj).slice(0, MAX_LIST);
    var box = el('div', { class: 'box kpi-modal' });
    box.appendChild(el('h3', { text: U.text(tile.label) || 'Records' }));
    var meta = dsName + ': ' + n + (n === 1 ? ' record' : ' records');
    if (n > MAX_LIST) meta += ', showing the first ' + MAX_LIST;
    if (asOf) meta += '. Source as of ' + U.fmtDate(asOf, true) + '.';
    box.appendChild(el('div', { class: 'meta', text: meta }));
    if (!n) {
      box.appendChild(el('div', { class: 'empty', text: 'No records match this tile right now.' }));
    } else {
      var list = el('div', { class: 'items', role: 'list' });
      var field = tile.metric && tile.metric.field;
      shown.forEach(function (rec, i) {
        var open = function () {
          SAM.closeModal();
          if (ctx && typeof ctx.openRecord === 'function') ctx.openRecord(rec, { dataset: dsName, asOf: recAsOf(rec, dsName), title: titleOf(rec) });
        };
        var title = titleOf(rec);
        var what = el('span', { class: 'what' }, [el('b', { text: title })]);
        var subBits = [];
        if (!U.isBlank(rec.vendor) && String(rec.vendor) !== title) subBits.push(String(rec.vendor));
        if (!U.isBlank(rec.id) && String(rec.id) !== title) subBits.push(String(rec.id));
        if (subBits.length) what.appendChild(el('div', { class: 'sub', text: subBits.join(', ') }));
        var amt = '';
        if (field) {
          var raw = U.getField(rec, field);
          if (!U.isBlank(raw)) {
            var fmt = tile.format || 'number';
            amt = (fmt === 'money' || fmt === 'pct' || fmt === 'days' || fmt === 'number') ? formatValue(raw, fmt, false) : U.text(raw);
            if (amt === '') amt = Array.isArray(raw) ? raw.join(', ') : U.text(raw);
          }
        }
        var item = el('div', {
          class: 'item', role: 'listitem', tabindex: '0',
          onclick: open,
          onkeydown: function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } }
        }, [
          el('span', { class: 'when num', text: String(i + 1) }),
          what,
          el('span', { class: 'amt', text: amt })
        ]);
        list.appendChild(item);
      });
      box.appendChild(list);
    }
    box.appendChild(el('div', { class: 'mfoot' }, [el('button', { class: 'btn', text: 'Close', onclick: function () { SAM.closeModal(); } })]));
    SAM.openModal(box);
  }

  // ---------------------------------------------------------------- one tile
  function buildTile(tile, cfg, ctx) {
    var dsName = tile.dataset || cfg.dataset || '';
    var query = tile.query || (tile.dataset ? null : cfg.query) || {};
    var records = [];
    var known = !!SAM.datasets()[dsName];
    var err = null;
    try {
      records = dsName ? SAM.query(dsName, query, ctx, { noLimit: !query.limit }) : [];
      if (!Array.isArray(records)) records = [];
    } catch (e) {
      err = e && e.message ? e.message : 'query failed';
      records = [];
    }
    var src = dsName ? SAM.sourceFor(dsName) : null;
    var asOf = src ? src.as_of : null;

    // when the query failed, leave the value empty so a failed query does not read as a genuine zero
    var value = null;
    if (!err) {
      try { value = computeMetric(records, tile.metric); } catch (e2) { value = null; err = 'metric failed'; }
    }
    var format = String(tile.format || 'number').toLowerCase();
    var compact = tile.compact;
    if (compact === undefined || compact === null) compact = (format === 'money');
    var valueText = formatValue(value, format, compact);
    if (valueText === '') valueText = U.text(tile.empty_text) || 'n/a';

    if (tile.hide_zero === true && (value === 0 || value === null)) return null;

    var level = null;
    try { level = severityOf(tile, value); } catch (e3) { level = null; }

    var hasLink = !!(tile.link && typeof tile.link === 'object' && tile.link.view);
    var clickable = hasLink || (tile.clickable !== false);
    var classes = 'tile';
    if (level) classes += ' ' + level;
    if (tile.hero === true) classes += ' hero';
    if (clickable) classes += ' link';

    var LEVEL_WORD = { critical: 'critical', serious: 'serious', warning: 'warning', good: 'good' };
    var ariaLevel = level && LEVEL_WORD[level] ? ' (' + LEVEL_WORD[level] + ')' : '';
    var node = el('div', { class: classes, role: clickable ? 'button' : null, tabindex: '0', 'aria-label': U.text(tile.label) + ': ' + valueText + ariaLevel });
    node.appendChild(el('div', { class: 'label', text: U.text(tile.label) || dsName || 'Tile' }));
    var valueEl = el('div', { class: 'value' + (tile.small === true ? ' sm' : '') });
    if (level) valueEl.appendChild(el('span', { class: 'flag', 'aria-hidden': 'true' }));
    valueEl.appendChild(document.createTextNode(valueText));
    node.appendChild(valueEl);

    var sub = '';
    try { sub = subText(tile, records, value); } catch (e4) { sub = ''; }
    if (err) sub = sub ? sub + '. ' + err : err;
    else if (!dsName) sub = sub || 'no dataset configured';
    else if (!known) sub = sub || 'dataset not loaded';
    if (sub) node.appendChild(el('div', { class: 'sub', text: sub }));

    // tooltip on hover and keyboard focus
    U.bindTip(node, function () {
      var lines = [];
      lines.push('Dataset: ' + (dsName || 'none'));
      lines.push(records.length + (records.length === 1 ? ' record' : ' records'));
      if (tile.metric && tile.metric.fn && tile.metric.fn !== 'count') lines.push('Metric: ' + tile.metric.fn + (tile.metric.field ? ' of ' + tile.metric.field : ''));
      lines.push(sourceLine(src));
      if (level) lines.push('Status: ' + level);
      if (err) lines.push('Error: ' + err);
      if (hasLink) lines.push('Click to open ' + tile.link.view);
      else if (clickable) lines.push('Click to list the records');
      return { title: U.text(tile.label) || dsName, lines: lines };
    });

    if (clickable) {
      var act = function () {
        U.hideTip();
        try {
          if (hasLink) {
            if (ctx && typeof ctx.navigate === 'function') ctx.navigate(tile.link.view, tile.link.params || {}, tile.link.filters || {});
            else SAM.navigate(tile.link.view, tile.link.params || {}, tile.link.filters || {});
          } else {
            openList(tile, dsName, records, asOf, ctx);
          }
        } catch (e5) {
          if (SAM.toast) SAM.toast('Could not open: ' + (e5 && e5.message ? e5.message : 'unknown error'), true);
        }
      };
      node.addEventListener('click', act);
      node.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); act(); } });
    }
    return node;
  }

  // ---------------------------------------------------------------- register
  var IMPL = {
    label: 'KPI tiles',
    description: 'A row of stat tiles, each one a count, sum, average, min, max or distinct count over a dataset query.',
    help: 'KPI fields: "tiles": [ {' +
      ' "label" (tile caption),' +
      ' "dataset" (falls back to the widget "dataset"),' +
      ' "query" (same shape as the widget query; falls back to the widget "query" when the tile has no dataset of its own),' +
      ' "metric": {"fn": "count|sum|avg|min|max|distinct", "field"} (default count),' +
      ' "format": "money|number|pct|days|text" (default number; pct uses the shared signed form, for example "+12.0%", matching tables and bars),' +
      ' "compact": true|false (default true for money, false otherwise),' +
      ' "sub": "text" or {"metric": {fn, field}, "format", "prefix", "suffix", "compact"} computed on the same records,' +
      ' "severity": "critical|serious|warning|good|neutral" or [ {"gte": n, "level": "critical"}, {"gte": n, "level": "warning"}, {"level": "good"} ] evaluated in order on the value, first match wins (rules may use gte, gt, lte, lt, eq; a rule without a condition always matches),' +
      ' "level": fixed level (same as a string severity),' +
      ' "link": {"view", "params", "filters"} navigates on click; without a link, clicking lists up to 60 underlying records,' +
      ' "clickable": false disables the click entirely,' +
      ' "hero": true shows the value at 36px,' +
      ' "small": true shows the value at 18px,' +
      ' "hide_zero": true hides the tile when the value is 0 or empty (default false),' +
      ' "empty_text": shown when there is no value (default "n/a")' +
      ' } ],' +
      ' "columns": fixed grid column count (default auto-fit, 150px minimum per tile),' +
      ' "dataset" and "query": defaults for tiles that do not name their own.' +
      ' Hovering or focusing a tile shows the dataset, record count and the source as-of date.',
    defaults: {
      title: 'Key figures',
      width: 12,
      tiles: [
        { label: 'Titles tracked', dataset: 'entities', metric: { fn: 'count' } },
        { label: 'Annual spend', dataset: 'entities', metric: { fn: 'sum', field: 'annual_current' }, format: 'money', hero: true },
        { label: 'Renewals in 90 days', dataset: 'entities', query: { where: [{ field: 'term_end', op: 'within_days', value: [0, 90] }] }, metric: { fn: 'count' }, severity: [{ gte: 10, level: 'critical' }, { gte: 5, level: 'warning' }, { level: 'good' }] }
      ]
    },
    tableView: false,
    render: function (body, cfg, ctx) {
      ensureStyle();
      cfg = cfg || {};
      ctx = ctx || {};
      var tiles = Array.isArray(cfg.tiles) ? cfg.tiles : [];
      if (!tiles.length) {
        body.appendChild(el('div', { class: 'empty', text: 'No tiles configured. Add "tiles": [{"label", "dataset", "metric": {"fn": "count"}}] to this widget.' }));
        return;
      }
      var row = el('div', { class: 'kpis kpi-tiles' });
      var cols = U.toNumber(cfg.columns);
      if (cols !== null && cols >= 1) row.style.gridTemplateColumns = 'repeat(' + Math.min(12, Math.round(cols)) + ', minmax(0, 1fr))';
      var shown = 0;
      tiles.forEach(function (tile, i) {
        if (!tile || typeof tile !== 'object') return;
        var node = null;
        try {
          node = buildTile(tile, cfg, ctx);
        } catch (e) {
          node = el('div', { class: 'tile' }, [
            el('div', { class: 'label', text: U.text(tile.label) || ('Tile ' + (i + 1)) }),
            el('div', { class: 'value sm', text: 'n/a' }),
            el('div', { class: 'sub', text: 'Could not render: ' + (e && e.message ? e.message : 'unknown error') })
          ]);
        }
        if (node) { row.appendChild(node); shown += 1; }
      });
      if (!shown) {
        body.appendChild(el('div', { class: 'empty', text: 'All tiles are hidden (hide_zero) or empty.' }));
        return;
      }
      body.appendChild(row);
    }
  };

  function register() {
    if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('kpi', IMPL);
  }
  // index.html loads widget files before app.js (which creates SAM.widgets), so defer when the registry is not there yet.
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
