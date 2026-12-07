/* SAM Runway widget: hero.
   The headline band at the top of a view: an eyebrow line (how old the data is), a large title with date
   tokens, an optional sub line, a row of KPI tiles (rendered by the registered kpi widget, so every tile
   option keeps working) and up to three callouts that each fill a sentence from the first record of a query.
   Classic and Pixel get a plain panel with a large title; the Vivid style sheet paints the banner on
   .widget.widget-hero. Plain browser JavaScript (ES2015 level), no build step. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;

  var MAX_CALLOUTS = 3;
  var MISSING = 'n/a';
  var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  var WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  var TITLE_FIELDS = ['name', 'title', 'Title', 'label', 'vendor', 'id'];

  // ------------------------------------------------------------------ styles (hero only, role tokens only)
  /* Text and callout colors go through --hero-* custom properties that fall back to the role tokens, so a style
     sheet (Vivid) can repaint the whole band by setting four properties on .widget.widget-hero. */
  // .hero:not(.tile): the kpi widget also puts class "hero" on a tile with "hero": true
  var CSS =
    '.hero:not(.tile) { display: flex; flex-direction: column; gap: 10px; min-width: 0; padding: 2px 0 0; }\n' +
    '.hero-eyebrow { font-size: 11px; line-height: 1.4; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase; color: var(--hero-ink-2, var(--text-secondary)); }\n' +
    '.hero-title { margin: 0; font-size: 26px; line-height: 1.2; font-weight: 650; letter-spacing: -0.015em; color: var(--hero-ink, var(--text-primary)); overflow-wrap: anywhere; }\n' +
    '.hero-sub { margin: -4px 0 0; font-size: 13.5px; line-height: 1.45; color: var(--hero-ink-2, var(--text-secondary)); max-width: 90ch; overflow-wrap: anywhere; }\n' +
    '.hero-tiles { min-width: 0; margin-top: 2px; }\n' +
    /* Classic only: Vivid sets its own tile sizes, and Pixel's bitmap font is only crisp at its own sizes (10, 20, 30, 40px) */
    ':root:not([data-style]) .hero-tiles .tile:not(.hero) .value:not(.sm) { font-size: 28px; }\n' +
    '.hero-callouts { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 8px; min-width: 0; }\n' +
    '.hero-callout { display: flex; flex-direction: column; gap: 2px; min-width: 0; padding: 8px 12px; border-radius: 9px; cursor: pointer;' +
    ' border: 1px solid var(--hero-callout-ring, var(--ring)); background: var(--hero-callout-bg, var(--surface-2)); color: var(--hero-ink, var(--text-primary)); text-decoration: none; }\n' +
    '.hero-callout:hover { text-decoration: none; border-color: var(--hero-callout-ring-hover, var(--ring-strong)); }\n' +
    '.hero-callout:focus-visible { outline: 2px solid var(--focus); outline-offset: 1px; }\n' +
    '.hero-callout .hc-label { font-size: 11px; line-height: 1.4; font-weight: 600; letter-spacing: 0.02em; color: var(--hero-ink-2, var(--text-secondary)); }\n' +
    '.hero-callout .hc-text { font-size: 13px; line-height: 1.4; color: var(--hero-ink, var(--text-primary)); overflow-wrap: anywhere; }\n' +
    '.hero-callout .hc-text::after { content: "\\00a0\\2192"; color: var(--hero-ink-2, var(--text-muted)); }\n' +
    '.hero-empty { color: var(--hero-ink-2, var(--text-muted)); }\n' +
    ':root[data-style="pixel"] .hero-callout { border-radius: 0; }\n' +
    /* the frame title duplicates the headline: keep it for assistive tech, hide it on screen. The tools stay usable,
       and Customize mode shows the title again so the widget can be found and edited. */
    'body:not(.customize) .widget.widget-hero.hero-titled > .whead > h3, body:not(.customize) .widget.widget-hero.hero-titled > .whead > .wdesc {' +
    ' position: absolute !important; width: 1px !important; height: 1px !important; padding: 0 !important; margin: -1px !important;' +
    ' overflow: hidden !important; clip: rect(0 0 0 0) !important; clip-path: inset(50%) !important; white-space: nowrap !important;' +
    ' border: 0 !important; box-shadow: none !important; background: none !important; }\n' +
    'body:not(.customize) .widget.widget-hero.hero-titled > .whead { height: 0; min-height: 0; margin: 0 !important; overflow: visible; }\n' +
    '.widget.widget-hero.hero-titled > .whead .wtools { z-index: 2; }\n' +
    /* Pixel reserves 36px at the top of every frame for the title tab; the hero has no tab */
    ':root[data-style="pixel"] body:not(.customize) .widget.widget-hero.hero-titled { padding-top: 20px; }\n';

  function ensureStyle() {
    if (!document.head || document.getElementById('hero-widget-style')) return;
    document.head.appendChild(el('style', { id: 'hero-widget-style', text: CSS }));
  }

  // ------------------------------------------------------------------ small helpers
  function isObj(v) { return !!v && typeof v === 'object' && !Array.isArray(v); }
  function str(v) { return (typeof v === 'string' || typeof v === 'number') ? String(v) : ''; }

  function titleOf(rec) {
    if (!isObj(rec)) return 'Record';
    for (var i = 0; i < TITLE_FIELDS.length; i++) {
      var v = rec[TITLE_FIELDS[i]];
      if (!U.isBlank(v) && typeof v !== 'object') return String(v);
    }
    return 'Record';
  }

  function longDate(d) { return MONTHS[d.getMonth()] + ' ' + d.getDate() + ', ' + d.getFullYear(); }

  function greeting() {
    var h = new Date().getHours();
    if (h < 12) return 'Good morning';
    if (h < 17) return 'Good afternoon';
    return 'Good evening';
  }

  /* Tokens every hero string understands: {today} "March 14, 2031", {weekday} "Friday",
     {greeting} "Good morning" (by the clock), {as_of} the eyebrow's as-of date. */
  function globalTokens(asOf) {
    var d = U.todayDate();
    return {
      today: longDate(d),
      weekday: WEEKDAYS[d.getDay()],
      greeting: greeting(),
      as_of: asOf ? U.fmtDate(asOf, true) : MISSING
    };
  }

  function fillGlobal(text, tokens) {
    return String(text).replace(/\{([a-z_]+)\}/g, function (m, name) {
      return Object.prototype.hasOwnProperty.call(tokens, name) ? tokens[name] : m;
    });
  }

  /* A value as a number, strictly: a number, or a string that is a plain amount once "$", commas and spaces are
     gone ("$1,234,567", "-45"). U.toNumber would read "FY27 Q2" as 27 and print "$27" or "in 27 days". */
  function strictNum(v) {
    if (typeof v === 'number') return isFinite(v) ? v : null;
    if (typeof v !== 'string') return null;
    var s = v.replace(/[$,\s]/g, '');
    if (!/^[-+]?(\d+(\.\d*)?|\.\d+)$/.test(s)) return null;
    var n = parseFloat(s);
    return isFinite(n) ? n : null;
  }

  /* Relative days: a number of days, or a date (days from today). */
  function relDays(v) {
    var d = null;
    if (typeof v === 'number') d = isFinite(v) ? v : null;
    else if (typeof v === 'string' && U.parseISO(v)) d = U.daysTo(v);
    else d = strictNum(v);
    if (d === null || isNaN(d)) return '';
    d = Math.round(d);
    if (d === 0) return 'today';
    if (d === 1) return 'in 1 day';
    if (d === -1) return '1 day ago';
    return d > 0 ? 'in ' + U.fmtNum(d) + ' days' : U.fmtNum(-d) + ' days ago';
  }

  /* One template value: formats money, money_compact, date, date_long, number, days; '' when there is no value. */
  function fmtValue(v, fmt) {
    if (U.isBlank(v)) return '';
    if (Array.isArray(v)) {
      return v.map(function (x) { return fmtValue(x, fmt); }).filter(function (s) { return s !== ''; }).join(', ');
    }
    if (typeof v === 'object') return '';
    var n;
    switch (fmt) {
      case 'money': n = strictNum(v); return n === null ? '' : U.fmtMoney(n, false);
      case 'money_compact': n = strictNum(v); return n === null ? '' : U.fmtMoney(n, true);
      case 'number': n = strictNum(v); return n === null ? '' : U.fmtNum(n, false);
      case 'date': return (typeof v === 'string' && U.parseISO(v)) ? U.fmtDate(v) : '';
      case 'date_long': { var dd = typeof v === 'string' ? U.parseISO(v) : null; return dd && !isNaN(dd.getTime()) ? longDate(dd) : ''; }
      case 'days': return relDays(v);
      default: return String(v);
    }
  }

  /* "{name}: {annual_current:money}, ends {end_date:date}" filled from one record. A field the record does not
     carry falls back to the global tokens ({today}, {weekday}, {greeting}); a blank value prints the fallback. */
  function fillTemplate(tpl, rec, tokens, missing) {
    return String(tpl).replace(/\{([^{}]+)\}/g, function (m, inner) {
      var cut = inner.lastIndexOf(':');
      var field = (cut > 0 ? inner.slice(0, cut) : inner).trim();
      var fmt = (cut > 0 ? inner.slice(cut + 1) : '').trim().toLowerCase();
      if (!field) return m;
      var has = isObj(rec) && U.getField(rec, field) !== undefined;
      if (!has && Object.prototype.hasOwnProperty.call(tokens, field)) return tokens[field];
      var s = has ? fmtValue(U.getField(rec, field), fmt) : '';
      return s === '' ? missing : s;
    });
  }

  /* The same hash app.js builds, so a callout is a real link (focus, middle-click, copy link). */
  function hashFor(view, params, filters) {
    var q = [];
    Object.keys(params || {}).forEach(function (k) { if (!U.isBlank(params[k])) q.push(encodeURIComponent(k) + '=' + encodeURIComponent(params[k])); });
    Object.keys(filters || {}).forEach(function (k) { if (!U.isBlank(filters[k])) q.push('f.' + encodeURIComponent(k) + '=' + encodeURIComponent(filters[k])); });
    return '#/' + String(view) + (q.length ? '?' + q.join('&') : '');
  }

  // ------------------------------------------------------------------ eyebrow: how old the data behind the tiles is
  function datasetsUsed(cfg) {
    var names = [];
    function add(n) { if (typeof n === 'string' && n && names.indexOf(n) < 0) names.push(n); }
    var tiles = Array.isArray(cfg.tiles) ? cfg.tiles : [];
    tiles.forEach(function (t) { if (isObj(t)) add(t.dataset || cfg.dataset); });
    var callouts = Array.isArray(cfg.callouts) ? cfg.callouts : [];
    callouts.slice(0, MAX_CALLOUTS).forEach(function (c) { if (isObj(c)) add(c.dataset || cfg.dataset); });
    return names;
  }

  /* The sources behind the datasets the tiles and callouts use (SAM.sourceFor), oldest first. A derived dataset
     (entities, events) has no single source: it merges the core sources, so those count for it. A dataset that is
     not loaded says nothing about freshness and is skipped. With no dataset at all, the core sources count. */
  function sourceInfo(cfg) {
    var found = [], seen = {}, derived = [];
    var loaded = SAM.datasets() || {};
    function take(s) {
      if (!s || s.enabled === false || !s.as_of || !U.parseISO(s.as_of) || seen['k:' + s.id]) return;
      seen['k:' + s.id] = 1;
      found.push(s);
    }
    var used = datasetsUsed(cfg).filter(function (n) { return Object.prototype.hasOwnProperty.call(loaded, n); });
    used.forEach(function (n) {
      var s = SAM.sourceFor(n);
      if (s) take(s); else derived.push(n);
    });
    if (derived.length || !found.length) {
      (SAM.sourceStatuses() || []).forEach(function (s) { if (s && s.group === 'core') take(s); });
    }
    if (!found.length) return null;
    found.sort(function (a, b) { return U.parseISO(a.as_of) - U.parseISO(b.as_of); });
    return { source: found[0], newest: found[found.length - 1], all: found, derived: derived, none: !used.length };
  }

  function srcName(s) { return s.short || s.label || s.id; }
  function daysWord(n) { return U.fmtNum(n) + (n === 1 ? ' day' : ' days'); }

  function buildEyebrow(cfg, tokens, info) {
    if (cfg.eyebrow === false) return null;
    if (typeof cfg.eyebrow === 'string') {
      var t = fillGlobal(cfg.eyebrow, tokens).trim();
      return t ? el('div', { class: 'hero-eyebrow', text: t }) : null;
    }
    if (!info) return null;
    var s = info.source, n = info.newest;
    var da = U.parseISO(s.as_of), dn = U.parseISO(n.as_of);
    var same = da.getTime() === dn.getTime();
    var age = -U.daysTo(s.as_of);
    // one date: "Data as of Mar 14, 2031"; several: "Data as of Jan 24 to Mar 14, 2031 (oldest 49 days)"
    var text = 'Data as of ' + (same ? U.fmtDate(s.as_of, true)
      : U.fmtDate(s.as_of, da.getFullYear() !== dn.getFullYear()) + ' to ' + U.fmtDate(n.as_of, true));
    if (age > 0) text += same ? ' (' + daysWord(age) + ' old)' : ' (oldest ' + daysWord(age) + ')';
    var detail = '';
    if (info.derived.length) detail += 'Derived ' + (info.derived.length === 1 ? 'dataset ' : 'datasets ') + info.derived.join(', ') + (info.derived.length === 1 ? ' combines' : ' combine') + ' the core sources. ';
    else if (info.none) detail += 'No dataset named here, so the core sources count. ';
    detail += 'Oldest: ' + srcName(s) + ', ' + U.fmtDate(s.as_of, true) + '.';
    if (info.all.length > 1) {
      detail += ' Also: ' + info.all.slice(1).map(function (o) { return srcName(o) + ' ' + U.fmtDate(o.as_of, true); }).join('; ') + '.';
    }
    return el('div', { class: 'hero-eyebrow', text: text, title: detail });
  }

  // ------------------------------------------------------------------ callouts
  function buildCallout(c, cfg, ctx, tokens) {
    var dsName = (typeof c.dataset === 'string' && c.dataset) ? c.dataset : cfg.dataset;
    if (!dsName) return null;
    var records = [];
    try {
      records = SAM.query(dsName, isObj(c.query) ? c.query : {}, ctx);
    } catch (e) {
      records = [];
    }
    if (!Array.isArray(records)) return null;
    var rec = null;
    for (var i = 0; i < records.length; i++) { if (isObj(records[i])) { rec = records[i]; break; } }
    if (!rec) return null; // the query found nothing: skip this callout

    var missing = (typeof c.missing_text === 'string') ? c.missing_text : MISSING;
    var lf = (typeof c.label_field === 'string' && c.label_field.trim()) ? c.label_field.trim() : 'name';
    var tpl = (typeof c.template === 'string' && c.template.trim()) ? c.template : '{' + lf + '}';
    var text = fillTemplate(tpl, rec, tokens, missing).trim();
    if (!text) text = titleOf(rec);
    var label = str(c.label).trim();

    var link = isObj(c.link) && typeof c.link.view === 'string' && c.link.view ? c.link : null;
    var params = {}, filters = {};
    if (link) {
      if (isObj(link.params)) Object.keys(link.params).forEach(function (k) { params[k] = link.params[k]; });
      if (isObj(link.filters)) Object.keys(link.filters).forEach(function (k) { filters[k] = link.filters[k]; });
      if (typeof link.param === 'string' && link.param) {
        var pv = U.getField(rec, link.field || 'id');
        // a record without the linking value would land on an empty view: open its details instead
        if (!U.isBlank(pv) && typeof pv !== 'object') params[link.param] = String(pv);
        else link = null;
      }
    }
    var href = link ? hashFor(link.view, params, filters) : null;

    function act() {
      U.hideTip();
      try {
        if (link) {
          if (typeof ctx.navigate === 'function') ctx.navigate(link.view, params, filters);
          else if (typeof SAM.navigate === 'function') SAM.navigate(link.view, params, filters);
          else if (SAM.go) SAM.go(href); else window.location.hash = href;
        } else if (typeof ctx.openRecord === 'function') {
          ctx.openRecord(rec, { dataset: dsName, asOf: SAM.recordAsOf(rec, dsName), title: titleOf(rec) });
        }
      } catch (e) {
        if (SAM.toast) SAM.toast('Could not open: ' + (e && e.message ? e.message : 'unknown error'), true);
      }
    }

    var attrs = { class: 'hero-callout' };
    if (href) attrs.href = href;
    else { attrs.role = 'button'; attrs.tabindex = '0'; }
    attrs['aria-label'] = (label ? label + ': ' : '') + text + (link ? '' : '. Opens the record details.');
    var a = el('a', attrs, [
      label ? el('span', { class: 'hc-label', text: label }) : null,
      el('span', { class: 'hc-text', text: text })
    ]);
    a.addEventListener('click', function (e) {
      // let the browser open a new tab or window for a modified click on a real link
      if (href && (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey)) return;
      e.preventDefault();
      act();
    });
    if (!href) {
      a.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' || e.key === ' ' || e.key === 'Spacebar') { e.preventDefault(); act(); }
      });
    }
    return a;
  }

  // ------------------------------------------------------------------ render
  function renderInner(body, cfg, ctx) {
    var info = null;
    try { info = sourceInfo(cfg); } catch (e0) { info = null; }
    var tokens = globalTokens(info ? info.source.as_of : null);

    var headline = (typeof cfg.headline === 'string') ? fillGlobal(cfg.headline, tokens).trim() : '';
    var sub = (typeof cfg.sub === 'string') ? fillGlobal(cfg.sub, tokens).trim() : '';

    var frame = null;
    if (typeof body.closest === 'function') frame = body.closest('.widget');
    else { var p = body.parentNode; while (p && !(p.classList && p.classList.contains('widget'))) p = p.parentNode; frame = p || null; }
    if (frame && frame.classList) {
      frame.classList.add('widget-hero');
      if (headline) frame.classList.add('hero-titled'); else frame.classList.remove('hero-titled');
    }

    var hero = el('div', { class: 'hero' });
    var eyebrow = null;
    try { eyebrow = buildEyebrow(cfg, tokens, info); } catch (e1) { eyebrow = null; }
    if (eyebrow) hero.appendChild(eyebrow);
    if (headline) hero.appendChild(el('h2', { class: 'hero-title', text: headline }));
    if (sub) hero.appendChild(el('p', { class: 'hero-sub', text: sub }));

    var shown = 0;
    var tiles = Array.isArray(cfg.tiles) ? cfg.tiles.filter(isObj) : [];
    if (tiles.length) {
      var tbox = el('div', { class: 'hero-tiles' });
      var kpi = SAM.widgets && typeof SAM.widgets.get === 'function' ? SAM.widgets.get('kpi') : null;
      if (!kpi || typeof kpi.render !== 'function') {
        tbox.appendChild(el('div', { class: 'empty hero-empty', text: 'The kpi widget is not loaded, so the tiles cannot be drawn.' }));
      } else {
        try {
          kpi.render(tbox, { tiles: tiles, columns: cfg.columns, dataset: cfg.dataset, query: cfg.query }, ctx);
          // every tile hidden by hide_zero: the kpi widget's config hint does not belong in a banner, drop the row
          if (!tbox.querySelector('.tile')) U.clear(tbox);
        } catch (e2) {
          U.clear(tbox);
          tbox.appendChild(el('div', { class: 'empty hero-empty', text: 'Could not draw the tiles: ' + (e2 && e2.message ? e2.message : 'unknown error') }));
        }
      }
      if (tbox.childNodes.length) {
        hero.appendChild(tbox);
        shown += 1;
      }
    }

    var callouts = Array.isArray(cfg.callouts) ? cfg.callouts.filter(isObj).slice(0, MAX_CALLOUTS) : [];
    if (callouts.length) {
      var cbox = el('div', { class: 'hero-callouts' });
      callouts.forEach(function (c) {
        var node = null;
        try { node = buildCallout(c, cfg, ctx, tokens); } catch (e3) { node = null; }
        if (node) cbox.appendChild(node);
      });
      if (cbox.childNodes.length) {
        hero.appendChild(cbox);
        shown += 1;
      }
    }

    if (!headline && !sub && !shown) {
      body.appendChild(el('div', { class: 'empty', text: (typeof cfg.empty_text === 'string' && cfg.empty_text) || 'Nothing to show. Set "headline", "tiles" or "callouts" in this widget\'s config.' }));
      return;
    }
    body.appendChild(hero);
  }

  function render(body, cfg, ctx) {
    ensureStyle();
    cfg = isObj(cfg) ? cfg : {};
    ctx = ctx || {};
    try {
      renderInner(body, cfg, ctx);
    } catch (e) {
      U.clear(body);
      body.appendChild(el('div', { class: 'empty', text: 'Could not draw the headline: ' + (e && e.message ? e.message : String(e)) }));
      if (window.console) console.error('hero widget', e);
    }
  }

  // ------------------------------------------------------------------ register
  var IMPL = {
    label: 'Hero banner',
    description: 'The headline band of a view: an as-of line, a large title, 3 to 6 big figures and up to 3 callouts.',
    help:
      'hero fields:\n' +
      '"headline": the large title. Tokens: {today} (long date, for example "March 14, 2031"), {weekday} ("Friday"), {greeting} ("Good morning", "Good afternoon" or "Good evening" by the clock), {as_of} (the eyebrow date). When a headline is set, the frame title and description are hidden on screen (they stay for screen readers, and Customize mode shows them) because the headline replaces them.\n' +
      '"sub": optional line under the headline (same tokens).\n' +
      '"eyebrow": the small line above the headline. Default: "Data as of" plus the as-of dates of the sources behind the datasets the tiles and callouts use, oldest first: one date ("Data as of Mar 14, 2031"), or a range with the age of the oldest ("Data as of Jan 24 to Mar 14, 2031 (oldest 49 days)"); hover for the source names. A derived dataset (entities, events) merges the core sources, so it counts as all of them; a dataset that is not loaded is skipped. A string replaces the default (same tokens); false hides it.\n' +
      '"tiles": KPI tiles, exactly the kpi widget\'s tile objects ("label", "dataset", "query", "metric", "format", "compact", "sub", "severity", "level", "link", "clickable", "hero", "small", "hide_zero", "empty_text"). They are drawn by the kpi widget, so every tile option, severity and link works the same. 3 to 6 tiles read best. When every tile is hidden by hide_zero the tile row is left out. "columns": fixed tile column count (default auto-fit). "dataset" and "query" at the widget level are the defaults for tiles that do not name their own ("dataset" also for callouts).\n' +
      '"callouts": up to 3 one-line callouts (the first 3 in the list; one whose query finds nothing is skipped, not replaced), each [{"label": "Next big renewal", "dataset": "entities", "query": {"where": [...], "sort": [...], "limit": 1}, "template": "{name}: {annual_current:money}, ends {end_date:date}", "link": {"view": "title", "param": "entity", "field": "id"}, "missing_text": "n/a"}]. The first record of the query (after its sort; view filters apply) fills the template. Template fields are {field} or {field:format} with format money ($1,234,567), money_compact ($1.2M), date (Oct 31; the year is added when it is not this year), date_long (October 31, 2026), number, days ("in 12 days", "3 days ago"; a number of days or a date); any other format prints the value as is. A blank value, or one the format cannot read (text such as "TBD" or "FY27 Q2" in a money, number or days field), prints "missing_text" (default "n/a"). Without a template the callout shows the record\'s "label_field" (default "name"). "link": {"view", "param", "field" (default "id"), "params", "filters"} navigates to that view with param = the record\'s field; without a link (or when that field is blank on the record) the callout opens the record details. Callouts are links: Tab reaches them, Enter opens them, a Ctrl or middle click opens a new tab.\n' +
      '"empty_text": shown when there is no headline, sub, tile or callout.\n' +
      'Styling hooks: the frame gets class "widget-hero" (and "hero-titled" when a headline is set); markup is div.hero > div.hero-eyebrow, h2.hero-title, p.hero-sub, div.hero-tiles, div.hero-callouts > a.hero-callout (span.hc-label, span.hc-text). Text colors read --hero-ink and --hero-ink-2, callouts --hero-callout-bg and --hero-callout-ring, each falling back to the role tokens.',
    defaults: {
      title: 'Today',
      width: 12,
      headline: '{greeting}. It is {weekday}, {today}.',
      sub: 'What is due, what is at risk, and what still needs confirming.',
      tiles: [
        { label: 'Open renewals', dataset: 'entities', query: { where: [{ field: 'open', op: 'eq', value: 'Yes' }] }, metric: { fn: 'count' }, format: 'number' },
        { label: 'Due within 30 days', dataset: 'events', query: { where: [{ field: 'date', op: 'within_days', value: [0, 30] }, { field: 'ann_handled', op: 'ne', value: 'Yes' }] }, metric: { fn: 'count' }, format: 'number', severity: [{ gte: 1, level: 'warning' }] }
      ],
      callouts: [
        { label: 'Next big renewal', dataset: 'entities', query: { where: [{ field: 'open', op: 'eq', value: 'Yes' }, { field: 'end_date', op: 'within_days', value: [0, 120] }, { field: 'annual_current', op: 'gte', value: 50000 }], sort: [{ field: 'end_date', dir: 'asc' }], limit: 1 }, template: '{name}: {annual_current:money}, ends {end_date:date} ({end_date:days})', link: { view: 'title', param: 'entity', field: 'id' } }
      ]
    },
    tableView: false,
    render: render
  };

  function register() {
    if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('hero', IMPL);
  }
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
