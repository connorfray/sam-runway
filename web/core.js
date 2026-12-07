/* SAM Runway core: state, dates, formatting, the record query engine, freshness logic.
   Plain browser JavaScript, no build step. Everything hangs off window.SAM. */
(function () {
  'use strict';
  var SAM = window.SAM = window.SAM || {};

  // ------------------------------------------------------------------ style (vivid, standard or pixel) and theme
  /* Runs before the shell renders, so the page never paints in the wrong style. Sources, highest first:
     the URL query (?style=vivid|standard|pixel, ?theme=dark|light), this browser's choice (localStorage 'sam.style'),
     then the "style" key of config/dashboard.json (applied once the config is loaded; "standard" when unset).
     "standard" is the Classic look (styles.css alone, no data-style attribute). The Vivid rules live in
     themes/vivid/vivid.css under <html data-style="vivid">, the Pixel rules in themes/pixel/pixel.css under
     <html data-style="pixel">. */
  var STYLES = ['vivid', 'standard', 'pixel', 'editorial', 'blueprint'];
  var STYLE_LABELS = { vivid: 'Vivid', standard: 'Classic', pixel: 'Pixel', editorial: 'Editorial', blueprint: 'Blueprint' };
  function queryParam(name) {
    try {
      var m = new RegExp('[?&]' + name + '=([^&#]*)').exec(window.location.search || '');
      return m ? decodeURIComponent(m[1]).toLowerCase() : null;
    } catch (e) { return null; }
  }
  function storedStyle() { try { var s = localStorage.getItem('sam.style'); return STYLES.indexOf(s) >= 0 ? s : null; } catch (e) { return null; } }
  var urlStyle = queryParam('style'); if (STYLES.indexOf(urlStyle) < 0) urlStyle = null;
  var urlTheme = queryParam('theme'); if (urlTheme !== 'dark' && urlTheme !== 'light') urlTheme = null;
  function setStyleAttr(s) {
    var root = document.documentElement;
    if (s && s !== 'standard' && STYLES.indexOf(s) >= 0) root.setAttribute('data-style', s); else root.removeAttribute('data-style');
  }
  SAM.style = {
    list: STYLES,
    labels: STYLE_LABELS,
    current: function () { var a = document.documentElement.getAttribute('data-style'); return STYLES.indexOf(a) >= 0 ? a : 'standard'; },
    isPixel: function () { return document.documentElement.getAttribute('data-style') === 'pixel'; },
    isVivid: function () { return document.documentElement.getAttribute('data-style') === 'vivid'; },
    stored: storedStyle,
    fromUrl: function () { return urlStyle; },
    urlTheme: urlTheme,
    resolve: function (cfgDefault) { return urlStyle || storedStyle() || (STYLES.indexOf(cfgDefault) >= 0 ? cfgDefault : 'standard'); },
    apply: function (cfgDefault) { setStyleAttr(this.resolve(cfgDefault)); },
    /* The viewer's choice in this browser ('vivid' | 'standard' | 'pixel'); null forgets it so the dashboard default applies.
       An explicit choice also beats a ?style= in the address for the rest of this page. */
    set: function (s) {
      try { if (s) localStorage.setItem('sam.style', s); else localStorage.removeItem('sam.style'); } catch (e) { /* private mode */ }
      urlStyle = null;
      setStyleAttr(this.resolve((SAM.state.boot && SAM.state.boot.config || {}).style));
    },
    /* The 1-bit text filter pixel.css references as url(#px-crisp). Re-added after the shell clears <body>. */
    ensureFilter: function () {
      if (document.getElementById('px-crisp') || !document.body) return;
      var NS = 'http://www.w3.org/2000/svg';
      var svg = document.createElementNS(NS, 'svg');
      svg.setAttribute('width', '0'); svg.setAttribute('height', '0'); svg.setAttribute('aria-hidden', 'true');
      svg.style.position = 'absolute';
      var f = document.createElementNS(NS, 'filter');
      f.setAttribute('id', 'px-crisp'); f.setAttribute('color-interpolation-filters', 'sRGB');
      // a roomy filter region so 2px outlines and hard shadows drawn by the element are not cut off. The offsets are
      // whole multiples of the box (x -1, width 3), so an odd-width box never starts its filter layer on a half pixel.
      f.setAttribute('x', '-1'); f.setAttribute('y', '-1'); f.setAttribute('width', '3'); f.setAttribute('height', '3');
      var ct = document.createElementNS(NS, 'feComponentTransfer');
      var fa = document.createElementNS(NS, 'feFuncA');
      fa.setAttribute('type', 'discrete'); fa.setAttribute('tableValues', '0 1');
      ct.appendChild(fa); f.appendChild(ct); svg.appendChild(f);
      document.body.appendChild(svg);
    }
  };
  SAM.style.apply(null);
  // Pixel text is drawn smoothed by default (easier to read); "pixel_crisp": true in dashboard.json turns the 1-bit look back on
  document.documentElement.setAttribute('data-px-crisp', 'off');
  if (urlTheme) document.documentElement.setAttribute('data-theme', urlTheme);

  // ------------------------------------------------------------------ state
  SAM.state = {
    boot: null,          // bootstrap payload (config, sources_config, annotations, datasets, status)
    today: null,         // 'YYYY-MM-DD' (overridable from Settings for "as of" reviews)
    view: null,          // current view id
    params: {},          // view-scoped params (e.g. vendor) kept in the URL hash
    filters: {},         // active global filter values for the current view
    search: '',
    customize: false,
    static: false
  };

  // ------------------------------------------------------------------ widget registry
  // Lives here (not in app.js) so widget files loaded before app.js can register at load time.
  var REG = {};
  SAM.widgets = {
    register: function (type, impl) { REG[type] = impl; },
    get: function (type) { return REG[type]; },
    types: function () { return Object.keys(REG).sort(); }
  };

  // ------------------------------------------------------------------ dates
  var MS = 86400000;
  var MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  function parseISO(s) {
    if (!s) return null;
    if (s instanceof Date) return s;
    var str = String(s).trim();
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(str);
    if (m) return new Date(+m[1], +m[2] - 1, +m[3]);
    m = /^(\d{1,2})\/(\d{1,2})\/(\d{2,4})/.exec(str);
    if (m) { var y = +m[3]; if (y < 100) y += 2000; return new Date(y, +m[1] - 1, +m[2]); }
    return null;
  }
  function isoOf(d) {
    if (!d) return null;
    var y = d.getFullYear(), m = d.getMonth() + 1, dd = d.getDate();
    return y + '-' + (m < 10 ? '0' : '') + m + '-' + (dd < 10 ? '0' : '') + dd;
  }
  function todayDate() { return parseISO(SAM.state.today) || new Date(new Date().getFullYear(), new Date().getMonth(), new Date().getDate()); }
  function daysTo(iso) { var d = parseISO(iso); if (!d) return null; return Math.round((d - todayDate()) / MS); }
  function daysBetween(a, b) { var da = parseISO(a), db = parseISO(b); if (!da || !db) return null; return Math.round((db - da) / MS); }
  // calendar arithmetic (not n * 24h), so crossing a daylight-saving change keeps local midnight
  function addDays(d, n) { return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n); }
  function fmtDate(iso, withYear) {
    var d = parseISO(iso); if (!d) return '';
    var s = MON[d.getMonth()] + ' ' + d.getDate();
    if (withYear || d.getFullYear() !== todayDate().getFullYear()) s += ', ' + d.getFullYear();
    return s;
  }
  // A fiscal year is named for the calendar year it ends in; a January start is the calendar year itself.
  function fiscalYear(iso) {
    var d = parseISO(iso); if (!d) return null;
    var sm = +SAM.cfg().fiscal_year_start_month || 7;
    if (sm <= 1) return d.getFullYear();
    return d.getMonth() + 1 >= sm ? d.getFullYear() + 1 : d.getFullYear();
  }
  function fiscalQuarter(iso) {
    var d = parseISO(iso); if (!d) return null;
    var sm = SAM.cfg().fiscal_year_start_month || 7;
    var fy = fiscalYear(iso);
    var q = Math.floor((((d.getMonth() + 1) - sm + 12) % 12) / 3) + 1;
    return 'FY' + String(fy).slice(-2) + ' Q' + q;
  }
  /* Due bands for a fiscal quarter label ("FY27 Q3"), relative to today's fiscal quarter, so nothing needs editing
     when a quarter ends: the current quarter and everything before it ("FY27 Q2 or earlier"), each later quarter of
     this fiscal year, next fiscal year ("FY28"), and everything after ("FY29 or later").
     dueBands().order lists them from the farthest to the nearest; dueBands().of(label) gives a label's band. */
  function quarterIndex(label) {
    var m = /^FY(\d{2,4})\s*Q([1-4])$/i.exec(String(label === null || label === undefined ? '' : label).trim());
    if (!m) return null;
    return (+m[1] % 100) * 4 + (+m[2] - 1);
  }
  function dueBands() {
    var ci = quarterIndex(fiscalQuarter(isoOf(todayDate())));
    if (ci === null) return { order: [], of: function () { return null; } };
    var fy = Math.floor(ci / 4), q = ci % 4;
    var p2 = function (n) { n = ((n % 100) + 100) % 100; return (n < 10 ? '0' : '') + n; };
    var first = 'FY' + p2(fy) + ' Q' + (q + 1) + ' or earlier';
    var rest = [];
    for (var k = q + 1; k < 4; k++) rest.push('FY' + p2(fy) + ' Q' + (k + 1));
    var next = 'FY' + p2(fy + 1), later = 'FY' + p2(fy + 2) + ' or later';
    return {
      order: [later, next].concat(rest.slice().reverse()).concat([first]),
      of: function (label) {
        var i = quarterIndex(label);
        if (i === null) return null;
        if (i <= ci) return first;
        if (Math.floor(i / 4) === fy) return 'FY' + p2(fy) + ' Q' + ((i % 4) + 1);
        return Math.floor(i / 4) === fy + 1 ? next : later;
      }
    };
  }
  /* Fiscal-year tokens for dashboard.json strings: {FY} is the label of today's fiscal year (FY plus the last two
     digits of the year, the same form fiscalQuarter prints), {FY-1}, {FY+1} and {FY+2} its neighbours (any {FY+n} or
     {FY-n} works). "Today" is the dashboard's date (SAM.state.today, which Settings can set back for a review), the
     same day the countdowns use. fyLabel(offset) gives one label, fyText(str) expands the tokens in one string, and
     expandFY(value) returns a deep copy of a JSON value with the tokens expanded in every string and object key
     (the value itself when it holds none). The stored config keeps its tokens: expand a copy at render time and
     never save the result. */
  var FY_TOKEN = /\{FY(?:\s*([+-])\s*(\d{1,2}))?\}/g;
  function fyLabel(offset) {
    var fy = fiscalYear(isoOf(todayDate()));
    if (fy === null) return '';
    var n = (((fy + (+offset || 0)) % 100) + 100) % 100;
    return 'FY' + (n < 10 ? '0' : '') + n;
  }
  function fyText(s) {
    if (typeof s !== 'string' || s.indexOf('{FY') < 0) return s;
    return s.replace(FY_TOKEN, function (m, sign, n) { return fyLabel(sign ? (sign === '-' ? -1 : 1) * +n : 0); });
  }
  function fyWalk(v) {
    if (typeof v === 'string') return fyText(v);
    if (Array.isArray(v)) return v.map(fyWalk);
    if (v && typeof v === 'object') {
      var o = {};
      Object.keys(v).forEach(function (k) { o[fyText(k)] = fyWalk(v[k]); });
      return o;
    }
    return v;
  }
  function expandFY(v) {
    if (v === null || v === undefined || typeof v === 'number' || typeof v === 'boolean') return v;
    var json;
    try { json = JSON.stringify(v); } catch (e) { return v; }
    if (typeof json !== 'string' || json.indexOf('{FY') < 0) return v;
    return fyWalk(v);
  }
  /* Fiscal-year date tokens for date settings such as seat_cost.term_end: "{FY_START}" is the first day and
     "{FY_END}" the last day of today's fiscal year as an ISO date, "{FY_END+1}" or "{FY_START-1}" the same day a
     number of fiscal years later or earlier. Any other value is returned unchanged. */
  var FY_DATE_TOKEN = /^\{FY_(START|END)(?:\s*([+-])\s*(\d{1,2}))?\}$/;
  function fyDate(v) {
    var m = typeof v === 'string' ? FY_DATE_TOKEN.exec(v.trim()) : null;
    var fy = m ? fiscalYear(isoOf(todayDate())) : null;
    if (fy === null) return v;
    var sm = +SAM.cfg().fiscal_year_start_month || 7;
    if (sm < 1 || sm > 12) sm = 7;
    fy += m[2] ? (m[2] === '-' ? -1 : 1) * +m[3] : 0;
    var firstYear = sm > 1 ? fy - 1 : fy;   // a fiscal year is named for the calendar year it ends in
    return isoOf(m[1] === 'START' ? new Date(firstYear, sm - 1, 1) : new Date(firstYear + 1, sm - 1, 0));
  }
  SAM.fyLabel = fyLabel; SAM.fyText = fyText; SAM.expandFY = expandFY; SAM.fyDate = fyDate;
  function monthKey(iso) { var d = parseISO(iso); if (!d) return null; return d.getFullYear() + '-' + (d.getMonth() < 9 ? '0' : '') + (d.getMonth() + 1); }
  function monthLabel(key) { if (!key) return ''; var p = key.split('-'); return MON[+p[1] - 1] + ' ' + p[0].slice(2); }

  /* Status of a date relative to today and to the source's as-of date.
     confirm  = passed on or after the day the source was last updated: outcome unknown, confirm it
                (also every past date when the as-of date is missing or unreadable)
     overdue  = already past when the source was updated (the source itself may say why)
     today    = due today
     soon     = within the "soon" window (default 30 days)
     near     = within the "near" window (default 90 days)
     later    = beyond that
     none     = no date */
  function dateStatus(iso, asOf) {
    var d = daysTo(iso);
    if (d === null) return 'none';
    var th = SAM.cfg().thresholds || {};
    var soon = th.soon_days || 30, near = th.near_days || 90;
    if (d < 0) {
      var ad = asOf ? parseISO(asOf) : null;
      if (!ad || isNaN(ad.getTime())) return 'confirm';
      return parseISO(iso) >= ad ? 'confirm' : 'overdue';
    }
    if (d === 0) return 'today';
    if (d <= soon) return 'soon';
    if (d <= near) return 'near';
    return 'later';
  }
  var STATUS_LABEL = { confirm: 'passed, confirm', overdue: 'past at last update', today: 'today', soon: 'soon', near: 'upcoming', later: 'later', none: '' };

  /* Which status chips a date field earns.
     'all'    obligations (notices, expiries, due dates, end dates of open items): past dates get confirm/overdue chips
     'future' terms and periods: only upcoming dates get a chip; a past term end is history, not a miss
     'none'   history (starts, last seen, modified, as-of): plain date, no chip
     A caller may pass the mode itself instead of a field name. */
  var HISTORY_RX = /start|effective|seen|mtime|modif|created|updated|as_of|asof|recorded|txn|signed|opened|^last|_last|^first|_first|newest|oldest|loaded|refreshed|generated/i;
  var OBLIGATION_RX = /notice|expir|due|deadline|^date$|^next|_next|end_date|^ends$|cut|renewal|follow/i;
  function dateChipMode(fieldOrMode) {
    if (fieldOrMode === 'all' || fieldOrMode === 'future' || fieldOrMode === 'none') return fieldOrMode;
    if (!fieldOrMode) return 'all';
    var f = String(fieldOrMode);
    if (HISTORY_RX.test(f)) return 'none';
    if (OBLIGATION_RX.test(f)) return 'all';
    return 'future';
  }
  function countdown(iso) {
    var d = daysTo(iso);
    if (d === null) return '';
    if (d === 0) return 'today';
    if (d < 0) return Math.abs(d) + 'd ago';
    return 'in ' + d + 'd';
  }

  // ------------------------------------------------------------------ formatting
  function fmtMoney(n, compact) {
    if (n === null || n === undefined || n === '' || isNaN(+n)) return '';
    n = +n;
    if (compact) {
      var a = Math.abs(n);
      if (a >= 1e6) return (n < 0 ? '-' : '') + '$' + (a / 1e6).toFixed(a >= 1e7 ? 0 : 1) + 'M';
      if (a >= 1e4) return (n < 0 ? '-' : '') + '$' + Math.round(a / 1e3) + 'K';
      if (a >= 1e3) return (n < 0 ? '-' : '') + '$' + (a / 1e3).toFixed(1) + 'K';
      return (n < 0 ? '-' : '') + '$' + Math.round(a);
    }
    return (n < 0 ? '-' : '') + '$' + Math.abs(n).toLocaleString('en-US', { maximumFractionDigits: 0 });
  }
  function fmtNum(n, compact) {
    if (n === null || n === undefined || n === '' || isNaN(+n)) return '';
    n = +n;
    if (compact && Math.abs(n) >= 1e4) return Math.round(n / 1e3) + 'K';
    return n.toLocaleString('en-US', { maximumFractionDigits: 1 });
  }
  function fmtPct(n) { if (n === null || n === undefined || isNaN(+n)) return ''; return (n > 0 ? '+' : '') + (+n).toFixed(1) + '%'; }
  function toNumber(v) {
    if (v === null || v === undefined || v === '') return null;
    if (typeof v === 'number') return v;
    var s = String(v).replace(/[$,\s]/g, '');
    var m = /-?\d+(\.\d+)?/.exec(s);
    return m ? parseFloat(m[0]) : null;
  }
  function text(v) { return v === null || v === undefined ? '' : String(v); }

  // ------------------------------------------------------------------ config access
  SAM.cfg = function () { return (SAM.state.boot && SAM.state.boot.config) || {}; };
  SAM.datasets = function () { return (SAM.state.boot && SAM.state.boot.datasets) || {}; };
  SAM.dataset = function (name) { var d = SAM.datasets()[name]; return Array.isArray(d) ? d : []; };
  SAM.sourceStatuses = function () { return ((SAM.state.boot || {}).status || {}).sources || []; };
  SAM.sourceFor = function (datasetName) {
    if (!datasetName) return null;
    var sid = datasetName.split('.')[0];
    var list = SAM.sourceStatuses();
    for (var i = 0; i < list.length; i++) if (list[i].id === sid) return list[i];
    // derived datasets (entities, events, quality) carry no single source
    return null;
  };
  /* The as-of date that decides "passed, confirm" versus "past at last update" for one record:
     the record's own as_of when it is a readable date (events and other derived records carry it),
     else the as_of of the dataset's source, else null. */
  SAM.recordAsOf = function (rec, datasetName) {
    var a = getField(rec, 'as_of');
    if (a && parseISO(a)) return a;
    var src = SAM.sourceFor(datasetName);
    return (src && src.as_of) || null;
  };
  /* Map a source label used in a *_source field ("Renewals sheet", "Contract matrix (executed paper)")
     to that source's as_of. Matches the source short name, label or id; null when nothing matches. */
  SAM.sourceAsOfByLabel = function (label) {
    if (isBlank(label)) return null;
    var base = String(label).split(' (')[0].trim().toLowerCase();
    if (!base) return null;
    var list = SAM.sourceStatuses();
    var hit = null;
    list.forEach(function (s) {
      if (hit) return;
      var names = [s.short, s.label, s.id].filter(function (x) { return !isBlank(x); }).map(function (x) { return String(x).toLowerCase(); });
      if (names.indexOf(base) >= 0) hit = s;
    });
    if (!hit) list.forEach(function (s) { if (!hit && s.short && base.indexOf(String(s.short).toLowerCase() + ' ') === 0) hit = s; });
    return (hit && hit.as_of && parseISO(hit.as_of)) ? hit.as_of : null;
  };
  /* As-of date for one date field of a record whose fields come from different sources (entities):
     reads <field>_source (end_date also term_end_source) and maps the label to that source's as_of. */
  var FIELD_SOURCE_ALIASES = { end_date: ['end_date_source', 'term_end_source'] };
  SAM.fieldAsOf = function (rec, field) {
    if (!rec || !field) return null;
    var keys = FIELD_SOURCE_ALIASES[field] || [field + '_source'];
    for (var i = 0; i < keys.length; i++) {
      var a = SAM.sourceAsOfByLabel(getField(rec, keys[i]));
      if (a) return a;
    }
    return null;
  };
  SAM.annotations = function () { return ((SAM.state.boot || {}).annotations || {}).items || {}; };
  SAM.annotation = function (key) { return SAM.annotations()[key] || null; };

  /* Freshness of a source: fresh | aging | stale | cached | error | off | unknown */
  function freshness(src) {
    if (!src) return { cls: 'unknown', label: 'derived', age: null };
    if (!src.enabled) return { cls: 'off', label: 'off', age: null };
    if (src.status === 'error') return { cls: 'error', label: 'failed to load', age: null };
    var age = src.as_of ? -daysTo(src.as_of) : null;
    var limit = src.stale_after_days || (SAM.cfg().thresholds || {}).stale_after_days || 30;
    var cls = 'unknown';
    if (age !== null) cls = age <= limit * 0.6 ? 'fresh' : (age <= limit ? 'aging' : 'stale');
    if (src.status === 'cached') cls = 'cached';
    var label = age === null ? 'as of unknown' : (age === 0 ? 'as of today' : 'as of ' + fmtDate(src.as_of) + ' (' + age + 'd)');
    if (src.status === 'cached') label += ', cached copy';
    return { cls: cls, label: label, age: age, limit: limit };
  }

  // ------------------------------------------------------------------ query engine
  /* A widget binds to a dataset and an optional query:
     { where: [ {field, op, value|param} ... ], sort: [{field, dir}], limit, derive: {newField: {fn, field, ...}} }
     ops: eq ne in not_in contains not_contains startswith is_null not_null gt gte lt lte between
          within_days [min,max] (relative to today), before_today, after_today, since_as_of, param, search, in_param
     derive fns: days_to, fy_quarter, fiscal_year, month, age_days, pct_change(field, other), sum(fields), coalesce(fields),
                 lookup(dataset, key_field, match_field, return_field), status(field), concat(fields, sep), count_list, first_date(fields)
  */
  function getField(rec, field) {
    if (!rec || field === undefined || field === null) return undefined;
    if (field in rec) return rec[field];
    // dotted path
    var parts = String(field).split('.');
    var cur = rec;
    for (var i = 0; i < parts.length; i++) { if (cur === null || cur === undefined) return undefined; cur = cur[parts[i]]; }
    return cur;
  }
  function isBlank(v) { return v === null || v === undefined || v === '' || (Array.isArray(v) && v.length === 0); }
  function cmpVals(a, b) {
    var na = toNumber(a), nb = toNumber(b);
    var da = parseISO(a), db = parseISO(b);
    if (da && db) return da - db;
    if (na !== null && nb !== null && typeof a !== 'string' && typeof b !== 'string') return na - nb;
    if (na !== null && nb !== null && /^\s*[-$\d]/.test(String(a)) && /^\s*[-$\d]/.test(String(b))) return na - nb;
    return text(a).localeCompare(text(b), undefined, { sensitivity: 'base', numeric: true });
  }
  var lookupCache = {};
  function lookupIndex(dataset, keyField) {
    var k = dataset + '|' + keyField;
    if (lookupCache[k]) return lookupCache[k];
    var idx = {};
    SAM.dataset(dataset).forEach(function (r) {
      var v = getField(r, keyField);
      (Array.isArray(v) ? v : [v]).forEach(function (vv) { if (!isBlank(vv)) { var key = String(vv).toLowerCase(); if (!idx[key]) idx[key] = r; } });
    });
    lookupCache[k] = idx;
    return idx;
  }
  SAM.clearLookupCache = function () { lookupCache = {}; };

  function derive(rec, spec, ctx) {
    var out = Object.assign({}, rec);
    Object.keys(spec || {}).forEach(function (name) {
      var d = spec[name]; var v = null;
      try {
        switch (d.fn) {
          case 'days_to': v = daysTo(getField(out, d.field)); break;
          case 'age_days': { var dd = daysTo(getField(out, d.field)); v = dd === null ? null : -dd; break; }
          case 'fy_quarter': v = fiscalQuarter(getField(out, d.field)); break;
          case 'fiscal_year': v = fiscalYear(getField(out, d.field)); break;
          case 'month': v = monthKey(getField(out, d.field)); break;
          case 'status': { var ra = getField(out, 'as_of'); v = dateStatus(getField(out, d.field), d.as_of || ((ra && parseISO(ra)) ? ra : (ctx && ctx.asOf))); break; }
          case 'pct_change': { var a = toNumber(getField(out, d.field)), b = toNumber(getField(out, d.other)); v = (a === null || !b) ? null : (a - b) / Math.abs(b) * 100; break; }
          case 'diff': { var a2 = toNumber(getField(out, d.field)), b2 = toNumber(getField(out, d.other)); v = (a2 === null || b2 === null) ? null : a2 - b2; break; }
          case 'sum': v = (d.fields || []).reduce(function (s, f) { var n = toNumber(getField(out, f)); return n === null ? s : (s === null ? n : s + n); }, null); break;
          case 'coalesce': v = null; (d.fields || []).some(function (f) { var x = getField(out, f); if (!isBlank(x)) { v = x; return true; } return false; }); break;
          case 'first_date': { var ds = (d.fields || []).map(function (f) { return getField(out, f); }).filter(function (x) { return parseISO(x); }).sort(); v = ds.length ? ds[0] : null; break; }
          case 'concat': v = (d.fields || []).map(function (f) { return text(getField(out, f)); }).filter(Boolean).join(d.sep || ' '); break;
          case 'count_list': { var l = getField(out, d.field); v = Array.isArray(l) ? l.length : (isBlank(l) ? 0 : 1); break; }
          case 'number': v = toNumber(getField(out, d.field)); break;
          case 'lookup': {
            var key = getField(out, d.field);
            var hit = isBlank(key) ? null : lookupIndex(d.dataset, d.match_field)[String(key).toLowerCase()];
            v = hit ? (d.return_field ? getField(hit, d.return_field) : hit) : null; break;
          }
          case 'const': v = d.value; break;
          case 'due_band': { // {"fn": "due_band", "field": "fy_qtr_due", "default": "later"}: see dueBands()
            var db = dueBands();
            v = db.of(getField(out, d.field));
            if (v === null && d['default'] !== undefined) v = d['default'] === 'later' ? (db.order[0] || null) : d['default'];
            break;
          }
          case 'map': { // {"fn": "map", "field": "severity", "values": {"high": 1, "medium": 2}, "default": 9}
            var mk = getField(out, d.field);
            var mv = d.values || {};
            v = (!isBlank(mk) && Object.prototype.hasOwnProperty.call(mv, String(mk))) ? mv[String(mk)]
              : (d['default'] === undefined ? null : d['default']);
            break;
          }
          default: v = null;
        }
      } catch (e) { v = null; }
      out[name] = v;
    });
    return out;
  }

  // value list for in / not_in: an array, a comma-separated string (e.g. from a URL param), or nothing
  function listOf(val) {
    if (Array.isArray(val)) return val.map(function (x) { return String(x).toLowerCase(); });
    if (isBlank(val)) return [];
    return String(val).split(',').map(function (x) { return x.trim().toLowerCase(); });
  }

  function matches(rec, w, ctx) {
    var v = getField(rec, w.field);
    var val = w.value;
    if (w.param !== undefined && w.op !== 'param') val = (ctx.params || {})[w.param];
    switch (w.op || 'eq') {
      case 'eq': return !isBlank(v) && String(v).toLowerCase() === String(val).toLowerCase();
      case 'ne': return isBlank(v) || String(v).toLowerCase() !== String(val).toLowerCase();
      case 'in': return !isBlank(v) && listOf(val).indexOf(String(v).toLowerCase()) >= 0;
      case 'not_in': return isBlank(v) || listOf(val).indexOf(String(v).toLowerCase()) < 0;
      case 'contains': return !isBlank(v) && text(v).toLowerCase().indexOf(String(val).toLowerCase()) >= 0;
      case 'not_contains': return isBlank(v) || text(v).toLowerCase().indexOf(String(val).toLowerCase()) < 0;
      case 'startswith': return !isBlank(v) && text(v).toLowerCase().indexOf(String(val).toLowerCase()) === 0;
      case 'is_null': return isBlank(v);
      case 'not_null': return !isBlank(v);
      case 'truthy': return !!v && v !== 'No' && v !== 'no' && v !== 'false';
      case 'gt': return toNumber(v) !== null && toNumber(v) > toNumber(val);
      case 'gte': return toNumber(v) !== null && toNumber(v) >= toNumber(val);
      case 'lt': return toNumber(v) !== null && toNumber(v) < toNumber(val);
      case 'lte': return toNumber(v) !== null && toNumber(v) <= toNumber(val);
      case 'between': { var n = toNumber(v); return n !== null && n >= toNumber(val[0]) && n <= toNumber(val[1]); }
      case 'within_days': { var d = daysTo(v); if (d === null) return false; var lo = val[0], hi = val[1]; return (lo === null || lo === undefined || d >= lo) && (hi === null || hi === undefined || d <= hi); }
      case 'before_today': { var d1 = daysTo(v); return d1 !== null && d1 < 0; }
      case 'after_today': { var d2 = daysTo(v); return d2 !== null && d2 >= 0; }
      case 'date_status': { var ra = getField(rec, 'as_of'); var st = dateStatus(v, (ra && parseISO(ra)) ? ra : ctx.asOf); return (Array.isArray(val) ? val : [val]).indexOf(st) >= 0; }
      case 'param': { var p = (ctx.params || {})[w.param || w.field]; if (isBlank(p)) return w.optional !== false ? true : false; return !isBlank(v) && String(v).toLowerCase() === String(p).toLowerCase(); }
      case 'in_param': { var p2 = (ctx.params || {})[w.param || w.field]; if (isBlank(p2)) return w.optional !== false; var arr = Array.isArray(v) ? v : [v]; return arr.some(function (x) { return !isBlank(x) && String(x).toLowerCase() === String(p2).toLowerCase(); }); }
      case 'search': { var s = (ctx.search || '').toLowerCase(); if (!s) return true; return (w.fields || Object.keys(rec)).some(function (f) { return text(getField(rec, f)).toLowerCase().indexOf(s) >= 0; }); }
      case 'filter': { // bound to a global filter of the view
        var fv = (ctx.filters || {})[w.filter || w.field];
        if (isBlank(fv)) return true;
        if (Array.isArray(fv)) return fv.length === 0 || fv.map(function (x) { return String(x).toLowerCase(); }).indexOf(String(v).toLowerCase()) >= 0;
        return !isBlank(v) && String(v).toLowerCase() === String(fv).toLowerCase();
      }
      default: return true;
    }
  }

  function applyFilters(records, ctx, filterDefs) {
    // global view filters: each def {id, field, type: select|search|days} applied when a value is set
    var fl = ctx.filters || {};
    return records.filter(function (r) {
      return (filterDefs || []).every(function (f) {
        var val = fl[f.id];
        if (isBlank(val)) return true;
        var v = getField(r, f.field);
        if (f.type === 'search') return (f.fields || [f.field]).some(function (ff) { return text(getField(r, ff)).toLowerCase().indexOf(String(val).toLowerCase()) >= 0; });
        if (f.type === 'days') { var d = daysTo(v); if (d === null) return val === 'none'; if (val === 'none') return false; if (val === 'passed') return d < 0; return d >= 0 && d <= +val; }
        if (Array.isArray(v)) return v.some(function (x) { return String(x).toLowerCase() === String(val).toLowerCase(); });
        return !isBlank(v) && String(v).toLowerCase() === String(val).toLowerCase();
      });
    });
  }

  SAM.query = function (datasetName, q, ctx, opts) {
    q = q || {}; ctx = ctx || {}; opts = opts || {};
    var recs = SAM.dataset(datasetName);
    var src = SAM.sourceFor(datasetName);
    ctx = Object.assign({ asOf: src ? src.as_of : null }, ctx);
    if (q.derive) recs = recs.map(function (r) { return derive(r, q.derive, ctx); });
    if (q.where && q.where.length) recs = recs.filter(function (r) { return q.where.every(function (w) { return matches(r, w, ctx); }); });
    if (q.any && q.any.length) recs = recs.filter(function (r) { return q.any.some(function (w) { return matches(r, w, ctx); }); });
    // "ignore_filters": true skips every view filter; a list of filter ids skips only those (for example a pipeline
    // strip that sets the "status" filter keeps showing every window while the tables below narrow)
    var skipIds = Array.isArray(q.ignore_filters) ? q.ignore_filters : null;
    if (!opts.skipGlobalFilters && ctx.filterDefs && q.ignore_filters !== true) recs = applyFilters(recs, ctx, ctx.filterDefs.filter(function (f) {
      return (!f.datasets || f.datasets.indexOf(datasetName) >= 0) && !(skipIds && skipIds.indexOf(f.id) >= 0);
    }));
    if (q.sort && q.sort.length) {
      recs = recs.slice().sort(function (a, b) {
        for (var i = 0; i < q.sort.length; i++) {
          var s = q.sort[i]; var va = getField(a, s.field), vb = getField(b, s.field);
          var ba = isBlank(va), bb = isBlank(vb);
          if (ba && bb) continue; if (ba) return 1; if (bb) return -1;  // blanks last
          var c = cmpVals(va, vb); if (c !== 0) return s.dir === 'desc' ? -c : c;
        }
        return 0;
      });
    }
    if (q.limit && !opts.noLimit) recs = recs.slice(0, q.limit);
    return recs;
  };

  /* Aggregate records: {group_by, aggregate: {fn: count|sum|avg|min|max|distinct, field}, stack_by, top, other_label} */
  SAM.aggregate = function (records, spec) {
    spec = spec || {};
    var agg = spec.aggregate || { fn: 'count' };
    var fn = agg.fn || 'count';
    var groups = Object.create(null);  // no prototype: a group named "constructor" is just a group
    var order = [];
    // seen-value sets for 'distinct' live outside the returned group objects
    var seenSets = Object.create(null);
    function newGroup(key, extra) {
      var grp = { key: key, total: fn === 'distinct' ? 0 : null, n: 0, stacks: {}, records: [] };
      if (extra) Object.keys(extra).forEach(function (k) { grp[k] = extra[k]; });
      return grp;
    }
    function stackOf(r) {
      if (!spec.stack_by) return null;
      var s = getField(r, spec.stack_by); if (isBlank(s)) s = '(blank)'; return String(s);
    }
    function addRecord(grp, r, seenKey) {
      grp.records.push(r);
      var s = stackOf(r);
      if (fn === 'distinct') {
        var seen = seenSets[seenKey] = seenSets[seenKey] || { all: {}, stacks: {} };
        var raw = getField(r, agg.field);
        var any = false;
        (Array.isArray(raw) ? raw : [raw]).forEach(function (x) {
          if (isBlank(x)) return;
          any = true;
          var k = String(x);
          if (!seen.all[k]) { seen.all[k] = 1; grp.total += 1; }
          if (s !== null) {
            var ss = seen.stacks[s] = seen.stacks[s] || {};
            if (!ss[k]) { ss[k] = 1; grp.stacks[s] = (grp.stacks[s] || 0) + 1; }
          }
        });
        if (any) grp.n += 1;
        return;
      }
      var val = fn === 'count' ? 1 : toNumber(getField(r, agg.field));
      if (val === null) return;
      grp.n += 1;
      if (fn === 'count' || fn === 'sum') grp.total = (grp.total || 0) + val;
      else if (fn === 'min') grp.total = grp.total === null ? val : Math.min(grp.total, val);
      else if (fn === 'max') grp.total = grp.total === null ? val : Math.max(grp.total, val);
      else if (fn === 'avg') grp.total = (grp.total || 0) + val; // divide in finish()
      if (s !== null) grp.stacks[s] = (grp.stacks[s] || 0) + val;
    }
    function finish(grp) { if (fn === 'avg' && grp.n) grp.total = grp.total / grp.n; return grp; }
    records.forEach(function (r) {
      var g = spec.group_by ? getField(r, spec.group_by) : 'all';
      if (isBlank(g)) g = spec.blank_label || '(blank)';
      if (Array.isArray(g)) g = g.join(', ');
      g = String(g);
      if (!groups[g]) { groups[g] = newGroup(g); order.push(g); }
      addRecord(groups[g], r, 'g:' + g);
    });
    var rows = order.map(function (k) { return finish(groups[k]); });
    if (spec.sort === 'key') rows.sort(function (a, b) { return cmpVals(a.key, b.key); });
    else if (spec.sort === 'key_desc') rows.sort(function (a, b) { return cmpVals(b.key, a.key); });
    else if (spec.sort !== 'none') rows.sort(function (a, b) { return (b.total || 0) - (a.total || 0); });
    if (spec.top && rows.length > spec.top) {
      var keep = rows.slice(0, spec.top), rest = rows.slice(spec.top);
      // recompute Other from its records with the same fn (an average of averages or a sum of maxima would be wrong)
      var other = newGroup(spec.other_label || 'Other (' + rest.length + ')', { isOther: true });
      rest.forEach(function (g) { g.records.forEach(function (r) { addRecord(other, r, 'other'); }); });
      finish(other);
      if (other.total === null) other.total = 0;
      rows = keep.concat([other]);
    }
    return rows;
  };

  SAM.distinct = function (datasetName, field, ctx) {
    var seen = {}; var out = [];
    SAM.dataset(datasetName).forEach(function (r) {
      var v = getField(r, field);
      (Array.isArray(v) ? v : [v]).forEach(function (x) { if (isBlank(x)) return; var k = String(x); if (!seen[k]) { seen[k] = 1; out.push(k); } });
    });
    return out.sort(function (a, b) { return cmpVals(a, b); });
  };

  // ------------------------------------------------------------------ export helpers
  SAM.toCSV = function (records, columns) {
    var cols = columns && columns.length ? columns : Object.keys(records[0] || {}).map(function (k) { return { field: k, label: k }; });
    function esc(v) { v = v === null || v === undefined ? '' : (Array.isArray(v) ? v.join('; ') : (typeof v === 'object' ? JSON.stringify(v) : String(v))); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
    var lines = [cols.map(function (c) { return esc(c.label || c.field); }).join(',')];
    records.forEach(function (r) { lines.push(cols.map(function (c) { return esc(getField(r, c.field)); }).join(',')); });
    return lines.join('\n');
  };
  SAM.download = function (name, content, type) {
    var blob = new Blob([content], { type: type || 'text/plain;charset=utf-8' });
    var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  };

  // ------------------------------------------------------------------ shared chart helpers (records modal, click)
  /* A modal listing records (one row each, Enter or click opens the record drawer) with a CSV button.
     opts: {title, records, dataset, columns: [{field, label, format: date|money|number|text}], ctx}.
     Without columns: the first six scalar fields of the first record. Used by the chart widgets
     (donut, treemap, columns, riskmap, stages) for their "records" click; bars keeps its own copy. */
  var MONEY_FIELD = /(^|[_ ]|sub)(price|total|amount|spend|cost|fee|annual|dollars)([_ ]|$)|\$/i;
  var NOT_MONEY_FIELD = /bytes|count|size|qty|quantity|_id|days|months|year/i;
  SAM.isMoneyField = function (f) { f = String(f || ''); return MONEY_FIELD.test(f) && !NOT_MONEY_FIELD.test(f); };
  SAM.recordsModal = function (opts) {
    opts = opts || {};
    var recs = opts.records || [], ctx = opts.ctx || {}, ds = opts.dataset;
    var cols = (opts.columns && opts.columns.length ? opts.columns : null);
    if (cols) {
      cols = cols.map(function (c) { return typeof c === 'string' ? { field: c, label: c } : { field: c.field, label: c.label || c.field, format: c.format }; })
        .filter(function (c) { return !!c.field; });
    } else {
      cols = [];
      var first = recs[0] || {};
      Object.keys(first).forEach(function (k) {
        if (cols.length >= 6 || k.charAt(0) === '_' || k.indexOf('ann_') === 0 || k === 'annotation_key') return;
        var v = first[k];
        if (v !== null && typeof v === 'object' && !Array.isArray(v)) return;
        cols.push({ field: k, label: k });
      });
    }
    function cell(rec, c) {
      var v = getField(rec, c.field), fmt = c.format;
      if (!fmt) {
        if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v)) fmt = 'date';
        else if (SAM.isMoneyField(c.field) && (typeof v === 'number' || /^\s*[-$]?[\d,]+(\.\d+)?\s*$/.test(String(v)))) fmt = 'money';
        else if (typeof v === 'number') fmt = 'number';
        else fmt = 'text';
      }
      if (fmt === 'date') {
        var td = el('td', { class: 'date' });
        if (!isBlank(v)) td.appendChild(SAM.dateCell(v, SAM.recordAsOf(rec, ds), c.chip || SAM.util.dateChipMode(c.field)));
        return td;
      }
      if (fmt === 'money') return el('td', { class: 'money', text: SAM.util.fmtMoney(SAM.util.toNumber(v)) });
      if (fmt === 'number') return el('td', { class: 'num', text: SAM.util.fmtNum(SAM.util.toNumber(v)) });
      var s = Array.isArray(v) ? v.map(function (x) { return (x !== null && typeof x === 'object') ? JSON.stringify(x) : SAM.util.text(x); }).join('; ')
        : (v !== null && typeof v === 'object' ? JSON.stringify(v) : SAM.util.text(v));
      return el('td', {}, [el('span', { class: 'ellipsis', text: s, title: s })]);
    }
    var box = el('div', { class: 'box rec-modal' });
    box.appendChild(el('div', { class: 'mhead', style: { display: 'flex', alignItems: 'baseline', gap: '10px', marginBottom: '8px' } }, [
      el('h3', { text: opts.title || 'Records', style: { margin: 0 } }),
      el('span', { class: 'muted', style: { marginLeft: 'auto', fontSize: '11.5px', whiteSpace: 'nowrap' }, text: recs.length + ' record' + (recs.length === 1 ? '' : 's') })
    ]));
    if (!recs.length) box.appendChild(el('div', { class: 'empty', text: 'No records in this group.' }));
    else {
      var hr = el('tr');
      cols.forEach(function (c) { hr.appendChild(el('th', { text: c.label })); });
      var tbody = el('tbody');
      recs.forEach(function (rec) {
        var open = function () {
          if (typeof ctx.openRecord !== 'function') return;
          SAM.closeModal();
          ctx.openRecord(rec, { dataset: ds, asOf: SAM.recordAsOf(rec, ds) });
        };
        var tr = el('tr', { tabindex: 0, onclick: open, onkeydown: function (e) { if (e.key === 'Enter') { e.preventDefault(); open(); } } });
        cols.forEach(function (c) { tr.appendChild(cell(rec, c)); });
        tbody.appendChild(tr);
      });
      box.appendChild(el('div', { class: 'tablewrap', style: { maxHeight: '60vh' } }, [el('table', { class: 'data' }, [el('thead', {}, [hr]), tbody])]));
    }
    box.appendChild(el('div', { class: 'mfoot' }, [
      el('button', { class: 'btn small', text: 'CSV', title: 'Download these records', onclick: function () {
        SAM.download(String(opts.title || 'records').replace(/[^A-Za-z0-9]+/g, '_') + '.csv', SAM.toCSV(recs, cols), 'text/csv');
      } }),
      el('button', { class: 'btn', text: 'Close', onclick: function () { SAM.closeModal(); } })
    ]));
    SAM.openModal(box);
  };
  /* The standard chart click, shared by the chart widgets. click: "records" (default) | {"filter": id} |
     {"param": name} | {"view": id, "param": name} | {"entity": true} (opens the Title view for the group's single
     entity_id, else the records modal) | "none". key: the group key; records: the group's records. */
  SAM.chartClick = function (click, key, records, ctx, opts) {
    opts = opts || {};
    if (click === 'none') return;
    var special = !!opts.isOther || !!opts.isBlank;
    if (!special && click && typeof click === 'object') {
      if (click.filter && typeof ctx.setFilter === 'function') { ctx.setFilter(click.filter, key); return; }
      if (click.view && typeof ctx.navigate === 'function') { var p = {}; if (click.param) p[click.param] = key; ctx.navigate(click.view, p, click.filters || {}); return; }
      if (click.param && typeof ctx.setParam === 'function') { ctx.setParam(click.param, key); return; }
      if (click.entity) {
        var ids = {}; (records || []).forEach(function (r) { var id = r.entity_id || (String(r.id || '').indexOf(':') > 0 ? r.id : null); if (id) ids[id] = 1; });
        var only = Object.keys(ids);
        var ev = (SAM.cfg().entity_view) || 'title';
        if (only.length === 1 && typeof ctx.navigate === 'function') { ctx.navigate(ev, { entity: only[0] }); return; }
      }
    }
    SAM.recordsModal({ title: opts.title, records: records || [], dataset: opts.dataset, columns: opts.columns, ctx: ctx });
  };

  // ------------------------------------------------------------------ DOM helpers
  function el(tag, attrs, children) {
    var e = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
      else if (k === 'style' && typeof v === 'object') Object.assign(e.style, v);
      else if (k.indexOf('on') === 0 && typeof v === 'function') e.addEventListener(k.slice(2), v);
      else if (k === 'dataset') Object.keys(v).forEach(function (dk) { e.dataset[dk] = v[dk]; });
      else e.setAttribute(k, v === true ? '' : v);
    });
    (children || []).forEach(function (c) { if (c === null || c === undefined || c === false) return; e.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return e;
  }
  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); return node; }

  // ------------------------------------------------------------------ tooltip
  var tip = null;
  // re-created when the shell has cleared <body>
  function tooltip() { if (!tip || !tip.isConnected) { tip = el('div', { class: 'tooltip', role: 'tooltip' }); document.body.appendChild(tip); } return tip; }
  // lines are strings, or DOM nodes built with el() (for example a pxMeter)
  function showTip(title, lines, x, y) {
    var t = tooltip(); clear(t);
    if (title) t.appendChild(el('div', { class: 'tv', text: title }));
    (lines || []).forEach(function (l) { if (l === null || l === undefined || l === '') return; t.appendChild(l.nodeType ? l : el('div', { text: String(l) })); });
    t.style.display = 'block';
    var r = t.getBoundingClientRect();
    var left = Math.min(x + 14, window.innerWidth - r.width - 10);
    var top = (y + 16 + r.height > window.innerHeight) ? y - r.height - 10 : y + 16;
    t.style.left = Math.max(6, left) + 'px'; t.style.top = Math.max(6, top) + 'px';
  }
  function hideTip() { if (tip) tip.style.display = 'none'; }
  function bindTip(node, mk) {
    node.addEventListener('pointermove', function (e) { var r = mk(); if (r) showTip(r.title, r.lines, e.clientX, e.clientY); });
    node.addEventListener('pointerleave', hideTip);
    node.addEventListener('focus', function () { var b = node.getBoundingClientRect(); var r = mk(); if (r) showTip(r.title, r.lines, b.left + 20, b.top); });
    node.addEventListener('blur', hideTip);
  }

  /* Pixel style age meter: 10 blocks, age in days against the source's stale limit, plus "Nd/Md".
     Only shown under data-style="pixel" (class px-only). */
  var FRESH_STATUS = { fresh: 'good', aging: 'warning', stale: 'critical', error: 'critical', cached: 'serious' };
  function freshStatus(cls) { return FRESH_STATUS[cls] || 'neutral'; }
  function pxMeter(age, limit, cls, blocksOnly) {
    var blocks = el('span', { class: 'px-blocks', 'aria-hidden': 'true' });
    var on = (age === null || age === undefined || !limit) ? 0 : Math.max(0, Math.min(10, Math.round(age / limit * 10)));
    if (age > 0 && on === 0) on = 1;
    for (var i = 0; i < 10; i++) blocks.appendChild(el('i', { class: i < on ? 'on' : null }));
    return el('span', { class: 'px-only px-meter m-' + freshStatus(cls) }, [blocks,
      blocksOnly ? null : el('span', { text: (age === null || age === undefined ? '?' : age) + 'd/' + (limit || '?') + 'd' })]);
  }

  // ------------------------------------------------------------------ tiny markdown
  function escapeHtml(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
  function inline(s) {
    s = escapeHtml(s);
    s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
    s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
    s = s.replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    return s;
  }
  SAM.markdown = function (md) {
    var lines = String(md || '').replace(/\r/g, '').split('\n');
    var out = []; var i = 0;
    function flushList(tag, items) { out.push('<' + tag + '>' + items.map(function (x) { return '<li>' + inline(x) + '</li>'; }).join('') + '</' + tag + '>'); }
    while (i < lines.length) {
      var l = lines[i];
      if (/^\s*$/.test(l)) { i++; continue; }
      if (/^```/.test(l)) { var code = []; i++; while (i < lines.length && !/^```/.test(lines[i])) code.push(lines[i++]); i++; out.push('<pre><code>' + escapeHtml(code.join('\n')) + '</code></pre>'); continue; }
      var h = /^(#{1,6})\s+(.*)$/.exec(l);
      if (h) { var lvl = Math.min(h[1].length, 3); out.push('<h' + lvl + '>' + inline(h[2]) + '</h' + lvl + '>'); i++; continue; }
      if (/^\s*\|/.test(l)) {
        var rows = []; while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(lines[i++]);
        var cells = rows.map(function (r) { return r.replace(/^\s*\|/, '').replace(/\|\s*$/, '').split('|').map(function (c) { return c.trim(); }); });
        var body = cells.filter(function (c, idx) { return !(idx === 1 && c.every(function (x) { return /^:?-{2,}:?$/.test(x); })); });
        var html = '<table>';
        body.forEach(function (c, idx) { html += '<tr>' + c.map(function (x) { return (idx === 0 ? '<th>' : '<td>') + inline(x) + (idx === 0 ? '</th>' : '</td>'); }).join('') + '</tr>'; });
        out.push(html + '</table>'); continue;
      }
      if (/^\s*[-*]\s+/.test(l)) { var items = []; while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*[-*]\s+/, '')); flushList('ul', items); continue; }
      if (/^\s*\d+[.)]\s+/.test(l)) { var items2 = []; while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) items2.push(lines[i++].replace(/^\s*\d+[.)]\s+/, '')); flushList('ol', items2); continue; }
      if (/^\s*>\s?/.test(l)) { var q = []; while (i < lines.length && /^\s*>\s?/.test(lines[i])) q.push(lines[i++].replace(/^\s*>\s?/, '')); out.push('<blockquote>' + inline(q.join(' ')) + '</blockquote>'); continue; }
      var para = []; while (i < lines.length && !/^\s*$/.test(lines[i]) && !/^(#{1,6}\s|\s*[-*]\s|\s*\d+[.)]\s|\s*\||```|\s*>)/.test(lines[i])) para.push(lines[i++]);
      if (para.length) out.push('<p>' + inline(para.join(' ')) + '</p>'); else i++;
    }
    return out.join('\n');
  };

  // ------------------------------------------------------------------ exports
  SAM.util = {
    parseISO: parseISO, isoOf: isoOf, todayDate: todayDate, daysTo: daysTo, daysBetween: daysBetween, addDays: addDays,
    fmtDate: fmtDate, fiscalYear: fiscalYear, fiscalQuarter: fiscalQuarter, monthKey: monthKey, monthLabel: monthLabel,
    dateStatus: dateStatus, STATUS_LABEL: STATUS_LABEL, countdown: countdown, dateChipMode: dateChipMode,
    fmtMoney: fmtMoney, fmtNum: fmtNum, fmtPct: fmtPct, toNumber: toNumber, text: text, isBlank: isBlank, cmpVals: cmpVals,
    getField: getField, derive: derive, freshness: freshness, dueBands: dueBands,
    fyLabel: fyLabel, fyText: fyText, expandFY: expandFY, fyDate: fyDate,
    recordAsOf: SAM.recordAsOf, fieldAsOf: SAM.fieldAsOf, sourceAsOfByLabel: SAM.sourceAsOfByLabel,
    el: el, clear: clear, showTip: showTip, hideTip: hideTip, bindTip: bindTip, escapeHtml: escapeHtml,
    pxMeter: pxMeter, freshStatus: freshStatus
  };
})();
