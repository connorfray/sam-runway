/* SAM Runway app shell: bootstrap, routing, view rendering, widget frames, drawer, settings, customize mode.
   Widgets live in web/widgets/*.js and register through SAM.widgets.register(type, impl). */
(function () {
  'use strict';
  var SAM = window.SAM;
  var U = SAM.util;
  var el = U.el, clear = U.clear;

  // ------------------------------------------------------------------ widget registry lives in core.js (SAM.widgets)

  // ------------------------------------------------------------------ api
  var api = SAM.api = {
    get: function (path) { return fetch(path, { cache: 'no-store' }).then(function (r) { return r.json(); }); },
    post: function (path, body) {
      return fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })
        .then(function (r) { return r.json().then(function (j) { if (!r.ok || j.error) throw new Error(j.error || ('HTTP ' + r.status)); return j; }); });
    }
  };

  // ------------------------------------------------------------------ toasts
  var toastBox;
  SAM.toast = function (msg, isErr) {
    if (!toastBox || !toastBox.isConnected) { toastBox = el('div', { class: 'toasts' }); document.body.appendChild(toastBox); }
    var t = el('div', { class: 'toast' + (isErr ? ' err' : ''), text: msg });
    toastBox.appendChild(t);
    setTimeout(function () { t.remove(); }, isErr ? 6000 : 3000);
  };

  // ------------------------------------------------------------------ bootstrap
  function boot() {
    var pre = window.__SAM_BOOTSTRAP__;
    if (pre) { SAM.state.static = true; return Promise.resolve(pre); }
    return api.get('/api/bootstrap');
  }

  /* Snapshot customizations and notes live in this browser's localStorage. file:// pages share one
     localStorage, so the keys carry the snapshot identity (its generated_at); an override saved in one
     snapshot never replaces the embedded config or notes of another. The old un-namespaced keys are only
     read to offer discarding them on Settings. */
  var LEGACY_KEYS = { config: 'sam.config.override', annotations: 'sam.annotations.override' };
  function overrideKey(kind, payload) {
    var b = payload || SAM.state.boot || {};
    return LEGACY_KEYS[kind] + ':' + (b.generated_at || 'snapshot');
  }
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsRemove(k) { try { localStorage.removeItem(k); } catch (e) { /* ignore */ } }
  function lsSet(k, v) { localStorage.setItem(k, v); }

  function applyLocalOverrides(payload) {
    // In static mode customizations live in this browser, keyed by snapshot.
    try {
      if (SAM.state.static) {
        var o = JSON.parse(lsGet(overrideKey('config', payload)) || 'null');
        if (o) payload.config = o;
        var a = JSON.parse(lsGet(overrideKey('annotations', payload)) || 'null');
        if (a) payload.annotations = a;
      }
      var t = localStorage.getItem('sam.today.override');
      if (t) payload.today_override = t;
      var theme = localStorage.getItem('sam.theme');
      if (theme) document.documentElement.setAttribute('data-theme', theme);
    } catch (e) { /* ignore */ }
    // ?theme= in the address wins over the stored theme; the style falls back to dashboard.json "style"
    if (SAM.style.urlTheme) document.documentElement.setAttribute('data-theme', SAM.style.urlTheme);
    SAM.style.apply((payload && payload.config || {}).style);
    document.documentElement.setAttribute('data-px-crisp', ((payload && payload.config) || {}).pixel_crisp === true ? 'on' : 'off');
    return payload;
  }

  SAM.applyAnnotations = function () {
    // Overlay user annotations onto any record carrying annotation_key.
    var ann = SAM.annotations();
    var ds = SAM.datasets();
    Object.keys(ds).forEach(function (name) {
      var recs = ds[name]; if (!Array.isArray(recs)) return;
      recs.forEach(function (r) {
        if (!r || !r.annotation_key) return;
        var a = ann[r.annotation_key] || {};
        r.ann_note = a.note || null; r.ann_next_action = a.next_action || null; r.ann_next_date = a.next_date || null;
        r.ann_owner = a.owner || null; r.ann_status = a.status || null; r.ann_confirmed_through = a.confirmed_through || null;
        r.ann_tags = a.tags || null;
        if (r.date) {
          var done = (a.done_dates || []).indexOf(r.date) >= 0 || (a.confirmed_through && r.date <= a.confirmed_through);
          r.ann_handled = done ? 'Yes' : null;
          // "Not overdue": the date passed but the item is resolved or extended; it stays listed without the flag
          r.ann_not_overdue = (a.not_overdue_dates || []).indexOf(r.date) >= 0 ? 'Yes' : null;
        }
      });
    });
    SAM.clearLookupCache();
  };

  function start() {
    boot().then(applyLocalOverrides).then(function (payload) {
      SAM.state.boot = payload;
      SAM.state.today = payload.today_override || payload.today;
      SAM.applyAnnotations();
      renderShell();
      window.addEventListener('hashchange', function () { memHash = null; route(); });
      // in-app links (#/view...) go through SAM.go, so they also work inside preview frames that block address changes
      document.addEventListener('click', function (e) {
        if (e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
        var a = e.target && e.target.closest ? e.target.closest('a[href^="#/"]') : null;
        if (!a) return;
        e.preventDefault();
        SAM.go(a.getAttribute('href'));
      });
      route();
    }).catch(function (e) {
      document.body.appendChild(el('div', { class: 'werror', style: { padding: '30px' } }, [
        'Could not load the dashboard data: ' + e.message + '. Is the server running? Start it from the app folder (see the README).'
      ]));
    });
  }

  // ------------------------------------------------------------------ shell
  var dom = {};
  function renderShell() {
    clear(document.body);
    SAM.style.ensureFilter();
    var cfg = SAM.cfg();
    var top = el('header', { class: 'topbar' });
    top.appendChild(el('div', { class: 'brand' }, [
      el('h1', { text: SAM.fyText(cfg.title) || 'SAM Runway' }),
      dom.sub = el('span', { class: 'sub', text: headerSub() })
    ]));
    top.appendChild(el('div', { class: 'spacer' }));
    var search = el('div', { class: 'search' });
    var sinput = el('input', { type: 'search', placeholder: 'Search titles, vendors, contracts  ( / )', 'aria-label': 'Search', title: 'Press / to search' });
    var sres = el('div', { class: 'search-results hidden' });
    sinput.addEventListener('input', function () { runSearch(sinput.value, sres); });
    sinput.addEventListener('keydown', function (e) { if (e.key === 'Escape') { sinput.value = ''; sres.classList.add('hidden'); } if (e.key === 'ArrowDown' && sres.firstChild) sres.firstChild.focus(); });
    document.addEventListener('click', function (e) { if (!search.contains(e.target)) sres.classList.add('hidden'); });
    search.appendChild(sinput); search.appendChild(sres);
    top.appendChild(search);
    var tools = el('div', { class: 'tools' });
    if (!SAM.state.static) {
      // when the data was read, and whether it is behind (see dataState)
      dom.dataChip = el('button', { class: 'datachip', type: 'button', onclick: dataChipClick });
      tools.appendChild(dom.dataChip);
      renderDataChip();
      tools.appendChild(el('button', { class: 'btn', text: 'Refresh data', title: 'Re-read every source file now', onclick: refreshData }));
    }
    tools.appendChild(el('button', { class: 'btn' + (SAM.state.customize ? ' active' : ''), text: 'Customize', id: 'customizeBtn', onclick: toggleCustomize }));
    // the look: Vivid, Classic, or Pixel (saved in this browser; the dashboard default applies until one is picked)
    var stylePick = el('select', { class: 'style-pick', id: 'styleBtn', 'aria-label': 'Dashboard style', title: 'Dashboard style (saved in this browser)',
      onchange: function () { setStyle(stylePick.value); } });
    SAM.style.list.forEach(function (s) { stylePick.appendChild(el('option', { value: s, text: SAM.style.labels[s] || s })); });
    stylePick.value = SAM.style.current();
    tools.appendChild(stylePick);
    // text size: steps from 90% to 150%, saved in this browser
    var sizeBox = el('span', { class: 'textsize', role: 'group', 'aria-label': 'Text size' });
    var sizeDown = el('button', { class: 'btn ghost', text: 'A−', 'aria-label': 'Smaller text', onclick: function () { stepTextSize(-1); } });
    var sizeUp = el('button', { class: 'btn ghost', text: 'A+', 'aria-label': 'Larger text', onclick: function () { stepTextSize(1); } });
    sizeBox.appendChild(sizeDown); sizeBox.appendChild(sizeUp);
    tools.appendChild(sizeBox);
    applyTextSize(textSizeIndex());
    tools.appendChild(el('button', { class: 'btn ghost', text: '◑', title: 'Toggle light/dark', 'aria-label': 'Toggle theme', onclick: toggleTheme }));
    top.appendChild(tools);
    document.body.appendChild(top);

    var stale = staleCopyNote();
    if (stale) document.body.appendChild(stale);
    dom.alerts = el('div', { class: 'alertbar hidden', role: 'alert' });
    document.body.appendChild(dom.alerts);
    renderAlerts();
    startStatusPoll();

    // source freshness is listed on Settings; the strip under the header is shown only with "show_freshness_strip": true
    dom.fresh = el('div', { class: 'freshbar' });
    if (cfg.show_freshness_strip === true) document.body.appendChild(dom.fresh);
    renderFreshBar();
    document.title = SAM.fyText(cfg.title) || 'SAM Runway';

    dom.nav = el('nav', { class: 'nav', 'aria-label': 'Views' });
    document.body.appendChild(dom.nav);
    renderNav();

    dom.main = el('main');
    document.body.appendChild(dom.main);

    dom.overlay = el('div', { class: 'overlay hidden', onclick: closeDrawer });
    document.body.appendChild(dom.overlay);
    dom.drawer = el('aside', { class: 'drawer', 'aria-label': 'Details', 'aria-hidden': 'true', inert: true });
    document.body.appendChild(dom.drawer);
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { closeDrawer(); closeModal(); return; }
      // "/" focuses search unless the user is typing in a field
      var tag = (e.target && e.target.tagName) || '';
      if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(tag) && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); sinput.focus(); sinput.select(); }
    });
    if (SAM.quokka) SAM.quokka.mount();   // the shell cleared the body: put the quokka back (web/quokka.js)
  }

  function renderFreshBar() {
    clear(dom.fresh);
    dom.fresh.appendChild(el('span', { class: 'lbl', text: 'Data as of' }));
    var list = SAM.sourceStatuses().filter(function (s) { return s.enabled && (s.status === 'ok' || s.status === 'cached' || s.status === 'error'); });
    var pixel = SAM.style.isPixel();
    list.forEach(function (s) {
      var f = U.freshness(s);
      var tipText = (s.label || s.id) + ': ' + f.label + (s.error ? '. ' + s.error : '');
      var cname = s.short || s.label || s.id, cdate = s.as_of ? U.fmtDate(s.as_of) : (s.status === 'error' ? 'failed' : '?');
      var go = function () { SAM.go('#/settings'); };
      // pixel style: name, date and state word in separate spans so they line up in fixed columns
      var chip = el('span', { class: 'chip ' + f.cls, title: pixel ? null : tipText }, [
        el('span', { class: 'dot' }),
        pixel ? el('button', { 'aria-label': tipText, onclick: go }, [
          el('span', { class: 'chip-n', text: cname }), ' ',
          el('span', { class: 'chip-d', text: cdate }),
          el('span', { class: 'chip-s', text: FRESH_WORD[f.cls] || f.cls })
        ]) : el('button', { text: cname + ' ' + cdate, onclick: go })
      ]);
      // pixel style: a tooltip with the age first and the 10-block age meter
      if (pixel) U.bindTip(chip, function () {
        var lines = [el('div', { class: 'px-tipmeter' }, [U.pxMeter(f.age, f.limit, f.cls)])];
        lines.push((s.label || s.id) + ', ' + (FRESH_WORD[f.cls] || f.cls));
        lines.push(s.as_of ? 'As of ' + U.fmtDate(s.as_of, true) : 'As-of date unknown');
        if (f.limit) lines.push('Stale after ' + f.limit + ' days');
        if (s.error) lines.push(s.error);
        return { title: f.age === null || f.age === undefined ? (FRESH_WORD[f.cls] || f.cls) : (f.age === 0 ? 'today' : f.age + 'd old'), lines: lines };
      });
      dom.fresh.appendChild(chip);
    });
    var st = (SAM.state.boot.status || {});
    dom.fresh.appendChild(el('span', { class: 'muted', style: { marginLeft: 'auto' }, text: st.refreshed_at ? 'files re-read ' + st.refreshed_at : '' }));
  }

  /* Problems the server reports in status: config files that failed to parse (config_errors), loaders that
     could not be imported or crashed (loader_errors), and a model failure (model.error). Each entry may be a
     string, an object ({file|source|id|name|path, error|message}) or a map of name to message.
     Returns [{title, text}] where title is a one-line summary and text the full message. */
  function problemText(v) {
    if (v === null || v === undefined) return '';
    if (typeof v === 'string') return v;
    if (typeof v === 'object') {
      var m = v.error || v.message || v.detail;
      if (m) return typeof m === 'string' ? m : JSON.stringify(m);
      return JSON.stringify(v);
    }
    return String(v);
  }
  function problemList(kind, x) {
    var out = [];
    if (U.isBlank(x)) return out;
    function add(name, v) {
      var full = problemText(v);
      var extra = (v && typeof v === 'object' && v.traceback) ? '\n' + v.traceback : '';
      out.push({ kind: kind, name: name || '', text: full + extra, line: (name ? name + ': ' : '') + full.split('\n')[0] });
    }
    if (Array.isArray(x)) x.forEach(function (v) {
      var name = (v && typeof v === 'object') ? (v.file || v.source || v.id || v.name || v.type || v.path || '') : '';
      add(String(name), v);
    });
    else if (typeof x === 'object') Object.keys(x).forEach(function (k) { add(k, x[k]); });
    else add('', x);
    return out;
  }
  function statusProblems(st) {
    st = st || ((SAM.state.boot || {}).status) || {};
    var probs = [];
    problemList('Configuration', st.config_errors).forEach(function (p) { probs.push(p); });
    problemList('Loader', st.loader_errors).forEach(function (p) { probs.push(p); });
    var me = (st.model || {}).error;
    if (me) {
      var full = problemText(me) + ((st.model || {}).traceback ? '\n' + st.model.traceback : '');
      probs.push({ kind: 'Model', name: '', text: full, line: problemText(me).split('\n')[0] });
    }
    publishProblems(st.publish).forEach(function (p) { probs.push(p); });
    var od = st.tracker_onedrive;
    if (od && od.text && !SAM.state.static) {
      var odLine = od.kind === 'extra_copy' ? od.text + '.'
        : 'the tracker on this PC has not synced for 10 minutes or more, so the dashboard may show old tracker data and tracker edits wait. Click the OneDrive icon in the taskbar to fix it.';
      probs.push({ kind: 'OneDrive', name: '', text: od.text + '.', line: odLine });
    }
    currencyProblems(st).forEach(function (p) { probs.push(p); });
    return probs;
  }
  /* About keeping the live data current (local dashboard only): sources that failed to read, sources marked
     alert_when_stale that are past their age limit, the automatic re-read, OneDrive. */
  function currencyProblems(st) {
    var out = [];
    if (SAM.state.static) return out;
    function add(kind, line) { out.push({ kind: kind, name: '', text: line, line: line }); }
    (st.sources || []).forEach(function (s) {
      if (!s.enabled) return;
      var name = s.label || s.id;
      if (s.status === 'error') add('Data source', name + ' could not be read' + (s.error ? ' (' + problemText(s.error).split('\n')[0] + ')' : '') + '. Its views are empty or show the last good copy.');
      else if (s.status === 'cached') add('Data source', name + ' could not be read just now, so the copy read on ' + (s.as_of ? U.fmtDate(s.as_of, true) : 'an earlier day') + ' is shown' + (s.error ? ' (' + problemText(s.error).split('\n')[0] + ')' : '') + '.');
      else if (s.alert_when_stale) {
        var f = U.freshness(s);
        if (f.cls === 'stale') add('Old data', name + ' is from ' + U.fmtDate(s.as_of, true) + ', ' + f.age + ' days ago' + (s.expected ? ', but it should arrive ' + s.expected : '') + '. Views built on it are out of date until a new file arrives.');
      }
    });
    var cur = st.currency || {};
    if (cur.error) add('Data age', 'the automatic re-read of source files stopped with an error (' + cur.error + '). Press Refresh data; restart the PC if this stays.');
    var late = (cur.behind || []).filter(function (b) { return (b.minutes || 0) >= 5; });
    if (late.length) add('Data age', late.map(function (b) { return b.label || b.id; }).join(', ') + ' changed ' + late[0].minutes + ' minutes ago and has not been read again yet. Press Refresh data.');
    if (cur.onedrive_running === false) add('OneDrive', 'OneDrive is not running on this PC, so changes made by others to the tracker and the shared folders do not arrive. Start OneDrive from the Start menu.');
    return out;
  }
  /* Problems with the shared copy (the snapshot published to a shared folder; status.publish), on the local
     dashboard only, and only when dashboard.json has a "publish" block. */
  function publishProblems(pub) {
    var out = [];
    if (SAM.state.static || !SAM.cfg().publish || !pub || typeof pub !== 'object') return out;
    function add(line) { out.push({ kind: 'Shared copy', name: '', text: line, line: line }); }
    var emptyNew = pub.error && pub.created_new_file;
    if (pub.error) add('not published at ' + (pub.at || '?') + ' (' + pub.error + '). ' + (emptyNew ? 'An empty latest.html was created and could not be filled; the next publish fills it.' : 'Readers still see the build before it.'));
    if (pub.created_new_file_at || pub.created_new_file) add('latest.html was missing on ' + (pub.created_new_file_at || pub.at || '?') + ', so a new file was created. The link file next to it still works; sharing links and embedded tabs made before then point at the old file. To keep them: turn publishing off (Settings, Edit dashboard.json: set "on_refresh": false under "publish"), delete the new latest.html in the shared folder, restore the old one from the recycle bin of that folder, then set "on_refresh" back to true. This note goes away once latest.html is the restored file.');
    if (pub.unexpected && pub.unexpected.length) add('other files sit next to latest.html (' + pub.unexpected.join(', ') + '). A sync conflict copy? Check which file the shared folder shows, then remove the extra one.');
    if (pub.link_error) add('the link file next to latest.html could not be updated (' + pub.link_error + '). It still opens the newest build; only its Modified date is behind.');
    if (pub.link_note) add(pub.link_note + '. Check the link file in the shared folder.');
    if (pub.archive_error) add('the build before ' + (pub.archive_error_at || pub.at || '?') + ' was not copied to the archive (' + pub.archive_error + '). It is still in the version history of latest.html.');
    return out;
  }

  /* A shared copy (static snapshot) more than one working day old says so, with the link that always opens the newest
     build (dashboard.json publish.team_link), so old downloads and archive copies explain themselves. */
  function staleCopyNote() {
    if (!SAM.state.static) return null;
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(SAM.state.boot.generated_at || ''));
    if (!m) return null;
    var now = new Date(), day = new Date(+m[1], +m[2] - 1, +m[3]), work = 0;
    now = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    while (day < now && work < 500) {
      day.setDate(day.getDate() + 1);
      if (day.getDay() !== 0 && day.getDay() !== 6) work++;
    }
    if (work < 2) return null;
    var link = (SAM.cfg().publish || {}).team_link;
    return el('div', { class: 'alertbar stalecopy', role: 'status' }, [
      el('span', {}, [el('b', { text: 'Built ' + U.fmtDate(m[1] + '-' + m[2] + '-' + m[3], true) + ',' }), ' ' + work + ' working days ago.' + (link ? ' The newest build is always at this link:' : '')]),
      link ? el('a', { href: link, target: '_blank', rel: 'noopener', text: 'Download the latest dashboard' }) : null
    ]);
  }
  var NOTICE_KINDS = { 'Shared copy': 1, 'OneDrive': 1, 'Old data': 1, 'Data age': 1 };  // problems that are not failures of the dashboard itself
  function renderAlerts() {
    if (!dom.alerts) return;
    clear(dom.alerts);
    var probs = statusProblems();
    dom.alerts.classList.toggle('hidden', !probs.length);
    if (!probs.length) return;
    var ul = el('ul');
    probs.forEach(function (p) {
      var line = p.line.length > 220 ? p.line.slice(0, 217) + '...' : p.line;
      ul.appendChild(el('li', {}, [el('b', { text: NOTICE_KINDS[p.kind] ? p.kind + ':' : p.kind + ' error' }), ' ' + line]));
    });
    dom.alerts.appendChild(ul);
    dom.alerts.appendChild(el('a', { href: '#/settings', text: 'Details in Settings' }));
  }

  function renderNav() {
    clear(dom.nav);
    (SAM.cfg().views || []).forEach(function (v) {
      if (v.hidden && !SAM.state.customize) return;
      var a = el('a', { href: '#/' + v.id, class: (SAM.state.view === v.id ? 'active' : '') + (v.hidden ? ' muted' : ''), 'aria-current': SAM.state.view === v.id ? 'page' : null }, [
        v.icon ? el('span', { class: 'nav-ico', 'aria-hidden': 'true', text: v.icon }) : null, SAM.fyText(v.title) || v.id]);
      a.style.setProperty('--accent', accentVar(v));
      dom.nav.appendChild(a);
    });
    dom.nav.appendChild(el('a', { href: '#/settings', text: 'Settings', class: 'settings' + (SAM.state.view === 'settings' ? ' active' : '') }));
  }

  var FRESH_WORD = { fresh: 'fresh', aging: 'aging', stale: 'stale', cached: 'cached', error: 'failed', off: 'off', unknown: 'unknown' };

  /* The style for this browser (localStorage 'sam.style'): 'vivid', 'standard' (Classic) or 'pixel'; null follows the
     dashboard default. The page re-renders in place. */
  var TEXT_SIZES = [0.9, 1, 1.1, 1.2, 1.35, 1.5];
  var TEXT_SIZE_KEY = 'sam:text-size';
  function textSizeIndex() {
    var i = TEXT_SIZES.indexOf(parseFloat(lsGet(TEXT_SIZE_KEY)));
    return i >= 0 ? i : 1;
  }
  function applyTextSize(i) {
    var z = TEXT_SIZES[i];
    document.documentElement.style.setProperty('--text-zoom', String(z));
    var pct = Math.round(z * 100) + '%';
    ['Smaller text', 'Larger text'].forEach(function (what, k) {
      var b = document.querySelector('.textsize .btn:nth-child(' + (k + 1) + ')');
      if (b) { b.title = what + ' (now ' + pct + ', saved in this browser)'; b.disabled = k === 0 ? i === 0 : i === TEXT_SIZES.length - 1; }
    });
  }
  function stepTextSize(d) {
    var i = Math.max(0, Math.min(TEXT_SIZES.length - 1, textSizeIndex() + d));
    try { lsSet(TEXT_SIZE_KEY, String(TEXT_SIZES[i])); } catch (e) { /* private mode: applies until reload */ }
    applyTextSize(i);
  }

  function setStyle(s) {
    SAM.style.set(s);
    syncStyleUi();
  }
  /* After data-style changes: the header button state and the freshness chips (their markup differs per style) live
     outside <main>, so they are redrawn here; route() redraws the view unless the caller does it (saveConfig). */
  function syncStyleUi(noRoute) {
    var b = document.getElementById('styleBtn');
    if (b) b.value = SAM.style.current();
    renderFreshBar();
    if (!noRoute) route();
  }

  /* Pixel style only: the pixel font is crisp only when its text starts on a whole pixel. Auto-width table columns,
     badges after proportional text and centred boxes land on fractions, so after every render this nudges each
     element that holds pixel-font text by less than half a pixel (CSS translate, no layout change). The runway and
     the gantt place their own text on whole pixels and are skipped. Runs again on resize and after transitions. */
  var snapped = new Set(), snapQueued = false, settle1 = null, settle2 = null;
  function queueSnap() {
    if (snapQueued) return;
    snapQueued = true;
    // a short timer, not requestAnimationFrame: rAF can stall in background tabs and leave the queue flag set
    setTimeout(function () { snapQueued = false; pixelSnap(); }, 30);
  }
  // fallback fonts for rare characters load late and can nudge auto-width table columns: check again once it settles
  function snapSoon() {
    queueSnap();
    clearTimeout(settle1); clearTimeout(settle2);
    settle1 = setTimeout(queueSnap, 400);
    settle2 = setTimeout(queueSnap, 1500);
  }
  /* Incremental: each pass measures where the text is now (translate included) and adds the remaining fraction,
     so it settles even when a nudge changes an auto-width table's layout. */
  function curTranslate(e) {
    var m = /^(-?[\d.e-]+)px(?:\s+(-?[\d.e-]+)px)?/.exec(e.style.translate || '');
    return m ? [parseFloat(m[1]), m[2] ? parseFloat(m[2]) : 0] : [0, 0];
  }
  function nudge(e, dx, dy) {
    var c = curTranslate(e), nx = c[0] + dx, ny = c[1] + dy;
    if (Math.abs(nx) < 0.005 && Math.abs(ny) < 0.005) { e.style.translate = ''; snapped.delete(e); return; }
    e.style.translate = nx + 'px ' + ny + 'px';
    snapped.add(e);
  }
  /* Pixel style only: a widget title that does not fit its 20px tab drops to the 10px tab; if it still does not fit
     it keeps the ellipsis and gets a title attribute so the full name shows on hover. */
  function fitTitleTabs(on) {
    var hs = document.body.querySelectorAll('.whead h3');
    for (var i = 0; i < hs.length; i++) {
      var h = hs[i];
      h.classList.remove('px-tab-sm');
      if (h.hasAttribute('data-px-title')) { h.removeAttribute('title'); h.removeAttribute('data-px-title'); }
      if (!on || h.scrollWidth <= h.clientWidth + 1) continue;
      h.classList.add('px-tab-sm');
      if (h.scrollWidth > h.clientWidth + 1 && !h.hasAttribute('title')) { h.setAttribute('title', h.textContent); h.setAttribute('data-px-title', ''); }
    }
  }
  /* The 1-bit filter thresholds alpha, so it cannot clean up text drawn over an opaque fill: the fill is in the same
     layer and the grey anti-aliasing stays. The text of filled pixel-font elements (buttons, the active tab, badges,
     table headers, title tabs, date labels) goes into a span.px-t that carries the filter itself (pixel.css). */
  function opaqueFill(cs) {
    if (cs.backgroundImage && cs.backgroundImage !== 'none') return true;
    var m = /rgba?\(([^)]*)\)/.exec(cs.backgroundColor || '');
    if (!m) return false;
    var parts = m[1].split(',');
    return parts.length < 4 || parseFloat(parts[3]) > 0;
  }
  // true when a fill sits under the text inside the filtered layer: on the element itself or on any ancestor up to and
  // including the nearest element that carries the filter (a runway date label, a tab, a button)
  function needsWrap(e, cs) {
    var opaque = false;
    for (var p = e, pcs = cs, depth = 0; p && p !== document.body && depth < 8; depth++) {
      if (!opaque && opaqueFill(pcs)) opaque = true;
      if (pcs.filter.indexOf('px-crisp') >= 0) return opaque;
      p = p.parentElement; pcs = p ? getComputedStyle(p) : null;
    }
    return false;
  }
  function wrapText(e) {
    var nodes = [];
    for (var c = e.firstChild; c; c = c.nextSibling) if (c.nodeType === 3 && c.textContent.trim()) nodes.push(c);
    nodes.forEach(function (n) { var sp = document.createElement('span'); sp.className = 'px-t'; e.insertBefore(sp, n); sp.appendChild(n); });
  }
  function pixelSnap() {
    if (!SAM.style.isPixel()) {
      snapped.forEach(function (e) { e.style.translate = ''; });
      snapped.clear();
      fitTitleTabs(false);
      return;
    }
    fitTitleTabs(true);
    // the runway and gantt lay out their insides on whole pixels; move each one as a whole onto the grid
    var roots = document.body.querySelectorAll('.runway.rw-root, .gantt-root');
    for (var q = 0; q < roots.length; q++) {
      var rr = roots[q].getBoundingClientRect();
      var rx = Math.round(rr.left) - rr.left, ry = Math.round(rr.top) - rr.top;
      if (Math.abs(rx) > 0.01 || Math.abs(ry) > 0.01) nudge(roots[q], rx, ry);
    }
    var all = document.body.querySelectorAll('*');
    var shift = new Map(), todo = [];
    for (var i = 0; i < all.length; i++) {
      var e = all[i], t = null;
      for (var c = e.firstChild; c; c = c.nextSibling) if (c.nodeType === 3 && c.textContent.trim()) { t = c; break; }
      if (!t || e.namespaceURI !== 'http://www.w3.org/1999/xhtml') continue;
      var cs = getComputedStyle(e);
      if (cs.fontFamily.indexOf('SAM Pixel') < 0) continue;
      var isWrap = e.classList.contains('px-t');
      if (!isWrap && needsWrap(e, cs)) wrapText(e);
      if (e.closest('.runway, .gantt-root')) continue;
      var rg = document.createRange(); rg.selectNodeContents(t);
      var r = rg.getClientRects()[0];
      if (!r) continue;
      // a span.px-t is inline, and translate does not move inline boxes: nudge the element that holds it
      todo.push({ e: isWrap ? e.parentElement : e, x: r.left, y: r.top });
    }
    todo.forEach(function (it) {
      var ax = 0, ay = 0;
      for (var p = it.e.parentElement; p; p = p.parentElement) { var s = shift.get(p); if (s) { ax = s[0]; ay = s[1]; break; } }
      var x = it.x + ax, y = it.y + ay;
      var dx = Math.round(x) - x, dy = Math.round(y) - y;
      if (Math.abs(dx) > 0.01 || Math.abs(dy) > 0.01) nudge(it.e, dx, dy);
      shift.set(it.e, [ax + dx, ay + dy]);
    });
  }
  SAM.pixelSnap = queueSnap;
  if (window.MutationObserver) {
    // tooltips and toasts sit on whole pixels already; skipping them keeps hovering cheap
    new MutationObserver(function (recs) {
      if (!SAM.style.isPixel() && !snapped.size) return;
      for (var i = 0; i < recs.length; i++) {
        var tg = recs[i].target;
        if (!(tg.closest && tg.closest('.tooltip, .toasts'))) { snapSoon(); return; }
      }
    })
      .observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-style', 'data-theme'] });
  }
  window.addEventListener('resize', snapSoon);
  // text metrics change once the pixel font has loaded
  if (document.fonts) { document.fonts.addEventListener('loadingdone', snapSoon); document.fonts.ready.then(snapSoon); }
  document.addEventListener('transitionend', queueSnap);

  function toggleTheme() {
    var cur = document.documentElement.getAttribute('data-theme');
    var prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
    var next = cur ? (cur === 'dark' ? 'light' : 'dark') : (prefersDark ? 'light' : 'dark');
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem('sam.theme', next);
    // an explicit toggle beats ?theme= in the address for the rest of this page (Refresh data re-applies the URL otherwise)
    SAM.style.urlTheme = null;
  }

  function refreshData() {
    SAM.toast('Re-reading source files ...');
    dom.main.classList.add('loading');
    api.post('/api/refresh').then(function (st) {
      // another refresh was already running: wait for it, then load what it produced
      if (st && st.refreshing) return waitForRefresh();
    }).then(function () { return api.get('/api/bootstrap'); }).then(function (payload) {
      var keepToday = SAM.state.boot.today_override;
      SAM.state.boot = applyLocalOverrides(payload);
      SAM.state.today = keepToday || payload.today_override || payload.today;
      SAM.applyAnnotations();
      live.pending = null;
      renderAlerts(); renderFreshBar(); route(); renderDataChip();
      SAM.toast('Data refreshed');
    }).catch(function (e) { SAM.toast('Refresh failed: ' + e.message, true); }).then(function () { dom.main.classList.remove('loading'); });
  }
  /* Reload the data the server already has (no file re-read), for example after a note changes derived figures.
     The server rebuilds the derived data in the background after a note is saved, so wait a moment first. */
  SAM.reloadBootstrap = function (delayMs) {
    if (SAM.state.static) return Promise.resolve(false);
    return new Promise(function (r) { setTimeout(r, delayMs || 0); }).then(function () { return api.get('/api/bootstrap'); }).then(function (payload) {
      var keepToday = SAM.state.boot.today_override;
      SAM.state.boot = applyLocalOverrides(payload);
      SAM.state.today = keepToday || payload.today_override || payload.today;
      SAM.applyAnnotations();
      route({ keepDrawer: true });
      renderAlerts(); renderFreshBar(); renderDataChip();
      return true;
    });
  };
  /* Keeping the open page current. The server re-reads a source file soon after it changes (server/watcher.py) and
     counts each new data set in status.data_version. Once a minute the page asks for the status: the header chip and
     the red bar follow it, and new data loads by itself unless the user is in the middle of something (a dialog,
     Customize, or typing since the page last drew), in which case the chip offers it instead. */
  var statusPoll = null;
  var live = { st: null, down: 0, pending: null, pendingReason: null };
  var typedSinceRender = false;
  document.addEventListener('input', function () { typedSinceRender = true; }, true);
  function startStatusPoll() {
    if (SAM.state.static || statusPoll) return;
    statusPoll = setInterval(pollStatus, 60 * 1000);
    setInterval(renderDataChip, 30 * 1000);  // the age in the chip moves on even when nothing else changes
  }
  function pollStatus() {
    return api.get('/api/status').then(function (st) {
      live.down = 0; live.st = st;
      var cur = SAM.state.boot.status || (SAM.state.boot.status = {});
      ['publish', 'tracker_onedrive', 'currency', 'server_time'].forEach(function (k) { cur[k] = st[k]; });
      if (!cur.data_version) cur.data_version = st.data_version;
      if (st.data_version && st.data_version !== cur.data_version && !st.refreshing) {
        if (pageIsIdle()) return loadNewData(st.refresh_reason);
        live.pending = st.data_version; live.pendingReason = st.refresh_reason;
      }
      renderAlerts(); renderDataChip();
    }).catch(function () { live.down += 1; renderDataChip(); });
  }
  function pageIsIdle() {
    if (modal || SAM.state.customize || typedSinceRender) return false;
    var a = document.activeElement, tag = (a && a.tagName) || '';
    return !(/INPUT|TEXTAREA|SELECT/.test(tag) || (a && a.isContentEditable));
  }
  function loadNewData(reason) {
    live.pending = null; live.pendingReason = null;
    return SAM.reloadBootstrap(0).then(function () {
      if (reason && /changed|new day|trying again/.test(reason)) SAM.toast('Newer data loaded (' + reason + ')');
    }).catch(function (e) { SAM.toast('Could not load the newer data: ' + e.message, true); });
  }
  function dataChipClick() {
    if (live.pending) { loadNewData(live.pendingReason); return; }
    if (live.down) { pollStatus(); return; }
    SAM.go('#/settings');
  }

  function parseStamp(s) {
    var m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/.exec(String(s || ''));
    return m ? new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] || 0)) : null;
  }
  function fmtClock(d) {
    var h = d.getHours(), mi = d.getMinutes();
    return (h % 12 || 12) + ':' + (mi < 10 ? '0' : '') + mi + (h < 12 ? ' AM' : ' PM');
  }
  function headerSub() {
    var cfg = SAM.cfg(), b = SAM.state.boot || {};
    var tail = SAM.state.static ? 'snapshot ' + (b.generated_at || '')
      : (b.today_override ? 'viewing as of ' : 'today ') + U.fmtDate(SAM.state.today, true);
    return (SAM.fyText(cfg.subtitle) || 'Software Asset Management') + ' · ' + tail;
  }
  /* The header chip: when the source files were last read and whether the page is behind. Status colors come with
     an icon and a word. */
  function dataState() {
    var st = (SAM.state.boot || {}).status || {}, cur = st.currency || {};
    var auto = SAM.cfg().auto_refresh || {}, now = new Date();
    var read = parseStamp(st.refreshed_at);
    var when = !read ? 'never' : (read.toDateString() === now.toDateString() ? fmtClock(read)
      : U.fmtDate(String(st.refreshed_at).slice(0, 10)) + ', ' + fmtClock(read));
    var tip = [];
    if (read) tip.push('Source files last read ' + U.fmtDate(String(st.refreshed_at).slice(0, 10), true) + ' at ' + fmtClock(read) + (st.refresh_reason ? ' (' + st.refresh_reason + ').' : '.'));
    var checked = parseStamp(cur.checked_at);
    if (checked) tip.push('Files last checked for changes at ' + fmtClock(checked) + '.');
    tip.push(cur.auto === false || auto.enabled === false ? 'Automatic re-reads are off (auto_refresh in dashboard.json); press Refresh data.'
      : 'A source file is re-read within about a minute of changing on this PC.');
    if (live.down >= 2) return { cls: 'bad', icon: '✕', text: 'Server not answering', tip: ['The dashboard server on this PC did not answer the last ' + live.down + ' checks, so this page still shows data read ' + when + '. Start the server again from the app folder, or restart the PC.'] };
    if (live.pending) return { cls: 'new', icon: '↻', text: 'Newer data: click to load', tip: ['The server has newer data (' + (live.pendingReason || 'files changed') + '). It was not loaded because you were working on the page.'].concat(tip) };
    var ageH = read ? (now - read) / 3600000 : Infinity, maxH = +(auto.max_age_hours || 6) || 6;
    var today = (live.st && live.st.today) || (SAM.state.boot || {}).today;
    var behind = cur.behind || [];
    if (cur.error || ageH > Math.max(2 * maxH, 12)) {
      if (cur.error) tip.unshift('The automatic re-read stopped with an error: ' + cur.error + '.');
      return { cls: 'bad', icon: '▲', text: 'Data old: read ' + when, tip: tip };
    }
    if (behind.length || (st.data_today && today && st.data_today < today) || ageH > maxH * 1.25) {
      if (behind.length) tip.unshift('Changed since the last read: ' + behind.map(function (x) { return x.label || x.id; }).join(', ') + '.');
      return { cls: 'warn', icon: '▲', text: 'Data behind: read ' + when, tip: tip };
    }
    return { cls: 'ok', icon: '●', text: 'Data read ' + when, tip: tip };
  }
  function renderDataChip() {
    if (dom.sub) dom.sub.textContent = headerSub();
    if (!dom.dataChip) return;
    var s = dataState();
    dom.dataChip.className = 'datachip ' + s.cls;
    dom.dataChip.title = s.tip.join(' ');
    dom.dataChip.setAttribute('aria-label', s.text + '. ' + s.tip.join(' '));
    clear(dom.dataChip);
    dom.dataChip.appendChild(el('span', { class: 'ico', 'aria-hidden': 'true', text: s.icon }));
    dom.dataChip.appendChild(el('span', { text: s.text }));
  }

  // poll /api/status once a second until the server says the refresh is done (gives up after 10 minutes)
  function waitForRefresh() {
    var tries = 0;
    return new Promise(function (resolve, reject) {
      function tick() {
        tries += 1;
        api.get('/api/status').then(function (st) {
          if (st && st.refreshing && tries < 600) setTimeout(tick, 1000); else resolve(st);
        }).catch(reject);
      }
      setTimeout(tick, 1000);
    });
  }

  // ------------------------------------------------------------------ routing
  /* The current route: normally the page address (#/view?...). Where the address cannot be changed (an HTML file
     opened inside a Teams or SharePoint preview frame), the route is kept here instead and the view re-renders directly. */
  var memHash = null;
  function currentHash() { return memHash !== null ? memHash : (location.hash || ''); }
  // inside another app's frame (Teams, SharePoint or Outlook previews) never touch the address: route in memory
  var inFrame = (function () { try { return window.self !== window.top; } catch (e) { return true; } })();
  SAM.go = function (h, replace) {
    h = String(h || '#/');
    if (inFrame) { memHash = h; route(); return; }
    var moved = false;
    try {
      if (replace) { history.replaceState(history.state, '', h); moved = location.hash === h; if (moved) { memHash = null; route(); return; } }
      else if (location.hash === h) { memHash = null; route(); return; }
      else { location.hash = h; moved = location.hash === h; }
    } catch (e) { moved = false; }
    if (moved) { memHash = null; return; }  // the hashchange event renders the view
    memHash = h;
    route();
  };
  function parseHash() {
    var h = currentHash().replace(/^#\/?/, '');
    var parts = h.split('?');
    var view = parts[0] || ((SAM.cfg().views || [{}])[0] || {}).id || 'overview';
    var params = {}, filters = {};
    (parts[1] || '').split('&').forEach(function (kv) {
      if (!kv) return; var p = kv.split('='); var k = decodeURIComponent(p[0]); var v = decodeURIComponent(p.slice(1).join('=') || '');
      if (k.indexOf('f.') === 0) filters[k.slice(2)] = v; else params[k] = v;
    });
    return { view: view, params: params, filters: filters };
  }
  function buildHash(view, params, filters) {
    var q = [];
    Object.keys(params || {}).forEach(function (k) { if (!U.isBlank(params[k])) q.push(encodeURIComponent(k) + '=' + encodeURIComponent(params[k])); });
    Object.keys(filters || {}).forEach(function (k) { if (!U.isBlank(filters[k])) q.push('f.' + encodeURIComponent(k) + '=' + encodeURIComponent(filters[k])); });
    return '#/' + view + (q.length ? '?' + q.join('&') : '');
  }
  SAM.navigate = function (view, params, filters) { SAM.go(buildHash(view, params || {}, filters || {})); };
  SAM.setParam = function (k, v) { var p = Object.assign({}, SAM.state.params); p[k] = v; SAM.go(buildHash(SAM.state.view, p, SAM.state.filters)); };
  /* Typing in a search filter replaces the current history entry (otherwise every pause would add one)
     and re-renders directly, since replaceState fires no hashchange. Select and days filters push a
     normal entry so the Back button undoes them. */
  function replaceHash(h) {
    if (currentHash() === h) return;
    SAM.go(h, true);
  }
  SAM.setFilter = function (k, v, replace) {
    var f = Object.assign({}, SAM.state.filters); f[k] = v;
    var h = buildHash(SAM.state.view, SAM.state.params, f);
    if (replace) replaceHash(h); else if (currentHash() !== h) SAM.go(h);
  };
  SAM.clearFilters = function () { replaceHash(buildHash(SAM.state.view, SAM.state.params, {})); };

  /* route(opts): opts.keepDrawer leaves the details drawer open (used after saving notes). Called with the
     hashchange Event too, which carries no keepDrawer. */
  function route(opts) {
    typedSinceRender = false;
    var keepDrawer = !!(opts && opts.keepDrawer === true);
    var r = parseHash();
    // remember a focused filter control so a re-render does not drop the user's typing
    var ae = document.activeElement, refocus = null;
    if (ae && dom.main && dom.main.contains(ae) && ae.getAttribute && ae.getAttribute('data-filter')) {
      refocus = { id: ae.getAttribute('data-filter'), start: null, end: null };
      try { refocus.start = ae.selectionStart; refocus.end = ae.selectionEnd; } catch (e) { /* select has no caret */ }
    }
    // staying on the same view (a filter, a pipeline window, a saved note): keep the page where it was instead of
    // letting the re-render collapse it and jump to the top
    var sameView = SAM.state.view === r.view && JSON.stringify(SAM.state.params || {}) === JSON.stringify(r.params || {});
    var keepY = sameView ? (window.pageYOffset || document.documentElement.scrollTop || 0) : null;
    if (sameView && dom.main) dom.main.style.minHeight = dom.main.offsetHeight + 'px';
    SAM.state.view = r.view; SAM.state.params = r.params; SAM.state.filters = r.filters;
    renderNav();
    if (!keepDrawer) closeDrawer();
    if (r.view === 'settings') return renderSettings();
    var view = (SAM.cfg().views || []).filter(function (v) { return v.id === r.view; })[0];
    if (!view) { clear(dom.main); dom.main.appendChild(el('div', { class: 'empty', text: 'No view named "' + r.view + '". Pick one above.' })); return; }
    renderView(view);
    if (keepY !== null) {
      window.scrollTo(0, keepY);
      // let the page shrink again once the new content is laid out, without moving what is on screen
      setTimeout(function () { if (dom.main) dom.main.style.minHeight = ''; window.scrollTo(0, Math.min(keepY, document.documentElement.scrollHeight)); }, 0);
    } else if (dom.main) dom.main.style.minHeight = '';
    if (refocus) {
      var nodes = dom.main.querySelectorAll('[data-filter]'), target = null;
      for (var i = 0; i < nodes.length; i++) if (nodes[i].getAttribute('data-filter') === refocus.id) { target = nodes[i]; break; }
      if (target) {
        target.focus();
        if (refocus.start !== null && refocus.start !== undefined) {
          try { target.setSelectionRange(Math.min(refocus.start, target.value.length), Math.min(refocus.end, target.value.length)); } catch (e2) { /* not a text input */ }
        }
      }
    }
  }

  // ------------------------------------------------------------------ view rendering
  function viewCtx(view) {
    return {
      view: view, params: SAM.state.params, filters: SAM.state.filters, filterDefs: view.filters || [], search: SAM.state.search,
      openRecord: openRecord, setParam: SAM.setParam, navigate: SAM.navigate, setFilter: SAM.setFilter
    };
  }

  /* A view's accent ("accent": "c1".."c8" in dashboard.json) as a CSS color; the Vivid style tints the nav tab, the
     view header and the widget frames with it. Other styles ignore it. */
  function accentVar(v) {
    var m = /^c([1-8])$/.exec(String((v && v.accent) || ''));
    return m ? 'var(--series-' + m[1] + ')' : 'var(--series-1)';
  }

  /* `view` is the stored config, which Customize edits and saves with its fiscal-year tokens ({FY}, {FY+1} ...)
     intact. Everything drawn comes from `xv`, a copy with the tokens expanded for today's fiscal year
     (SAM.expandFY in core.js); the expanded text is never saved. */
  function renderView(view) {
    clear(dom.main);
    var xv = SAM.expandFY(view);
    dom.main.style.setProperty('--accent', accentVar(view));
    dom.main.setAttribute('data-view', view.id || '');
    var head = el('div', { class: 'view-head' }, [el('h2', { text: xv.title || xv.id })]);
    if (xv.icon) head.insertBefore(el('span', { class: 'view-ico', 'aria-hidden': 'true', text: xv.icon }), head.firstChild);
    if (xv.description) head.appendChild(el('span', { class: 'desc', text: xv.description }));
    var actions = el('div', { class: 'actions' });
    if (SAM.state.customize) {
      actions.appendChild(el('button', { class: 'btn small', text: 'Edit view', onclick: function () { editJSON('View "' + (view.title || view.id) + '"', view, VIEW_HELP, function (nv) { Object.keys(view).forEach(function (k) { delete view[k]; }); Object.assign(view, nv); saveConfig(); }); } }));
      actions.appendChild(el('button', { class: 'btn small', text: 'Add widget', onclick: function () { addWidget(view); } }));
      actions.appendChild(el('button', { class: 'btn small', text: 'Add view', onclick: addView }));
      actions.appendChild(el('button', { class: 'btn small danger', text: 'Delete view', onclick: function () { if (confirm('Delete the view "' + (view.title || view.id) + '" and its widgets?')) { var vs = SAM.cfg().views; vs.splice(vs.indexOf(view), 1); saveConfig(); SAM.go('#/'); } } }));
    }
    head.appendChild(actions);
    dom.main.appendChild(head);

    if (SAM.state.customize) {
      dom.main.appendChild(el('div', { class: 'custbar' }, [
        el('b', { text: 'Customize mode.' }),
        el('span', { class: 'note', text: ' Hover a widget for its tools: edit JSON, hide, move, duplicate, remove. Changes save to config/dashboard.json' + (SAM.state.static ? ' (in this snapshot they stay in this browser only).' : '.') }),
        el('button', { class: 'btn small', text: 'Export config', onclick: function () { SAM.download('dashboard.json', JSON.stringify(SAM.cfg(), null, 2), 'application/json'); } }),
        el('button', { class: 'btn small', text: 'Done', onclick: toggleCustomize })
      ]));
    }

    if (xv.filters && xv.filters.length) dom.main.appendChild(renderFilters(xv));

    var grid = el('div', { class: 'grid' });
    dom.main.appendChild(grid);
    var ctx = viewCtx(xv);
    (view.widgets || []).forEach(function (w, i) { grid.appendChild(renderWidget(w, i, view, ctx, (xv.widgets || [])[i])); });
    if (!(view.widgets || []).length) grid.appendChild(el('div', { class: 'empty', text: 'This view has no widgets yet. Turn on Customize and add one.' }));
  }

  function renderFilters(view) {
    var box = el('div', { class: 'filters', role: 'group', 'aria-label': 'Filters' });
    (view.filters || []).forEach(function (f) {
      var cur = SAM.state.filters[f.id] || '';
      if (f.type === 'search') {
        var inp = el('input', { type: 'search', placeholder: f.label || 'Search', value: cur, 'aria-label': f.label || 'Search', 'data-filter': f.id });
        var tmr; inp.addEventListener('input', function () { clearTimeout(tmr); tmr = setTimeout(function () { SAM.setFilter(f.id, inp.value, true); }, 250); });
        box.appendChild(el('label', {}, [inp]));
        return;
      }
      var sel = el('select', { 'aria-label': f.label || f.id, 'data-filter': f.id });
      sel.appendChild(el('option', { value: '', text: f.all_label || ('All ' + (f.label || f.id).toLowerCase()) }));
      var opts = f.options || (f.type === 'days' ? [['7', 'next 7 days'], ['30', 'next 30 days'], ['90', 'next 90 days'], ['120', 'next 120 days'], ['365', 'next 12 months'], ['passed', 'already passed'], ['none', 'no date']] : SAM.distinct(f.dataset, f.field).map(function (v) { return [v, v]; }));
      opts.forEach(function (o) { var val = Array.isArray(o) ? o[0] : o, lab = Array.isArray(o) ? o[1] : o; sel.appendChild(el('option', { value: val, text: lab, selected: String(cur) === String(val) })); });
      sel.addEventListener('change', function () { SAM.setFilter(f.id, sel.value); });
      box.appendChild(el('label', {}, [el('span', { text: f.label || f.id }), sel]));
    });
    if (Object.keys(SAM.state.filters).some(function (k) { return !U.isBlank(SAM.state.filters[k]); })) {
      box.appendChild(el('button', { class: 'btn small clear', text: 'Clear filters', onclick: function () { SAM.clearFilters(); } }));
    }
    return box;
  }

  /* w is the stored widget config (the Customize tools edit it); xw is the same widget with the fiscal-year tokens
     expanded, which is what gets drawn and what the widget's render() receives. */
  function renderWidget(w, index, view, ctx, xw) {
    xw = xw || SAM.expandFY(w);
    var width = Math.max(1, Math.min(12, +w.width || 12));
    var frame = el('section', { class: 'widget w' + width + (w.hidden ? ' hidden-widget' : ''), 'aria-label': xw.title || w.type, dataset: { wid: w.id || String(index) } });
    var head = el('div', { class: 'whead' }, [el('h3', { text: xw.title || w.type })]);
    if (xw.description) head.appendChild(el('span', { class: 'wdesc', text: xw.description }));
    var tools = el('div', { class: 'wtools' });
    if (SAM.state.customize) {
      tools.appendChild(el('button', { class: 'btn small', text: 'Edit', onclick: function () { editJSON('Widget "' + (w.title || w.type) + '"', w, widgetHelp(w.type), function (nw) { view.widgets[index] = nw; saveConfig(); }); } }));
      tools.appendChild(el('button', { class: 'btn small', text: w.hidden ? 'Show' : 'Hide', onclick: function () { w.hidden = !w.hidden; saveConfig(); } }));
      tools.appendChild(el('button', { class: 'btn small', text: '↑', title: 'Move up', onclick: function () { if (index > 0) { view.widgets.splice(index, 1); view.widgets.splice(index - 1, 0, w); saveConfig(); } } }));
      tools.appendChild(el('button', { class: 'btn small', text: '↓', title: 'Move down', onclick: function () { if (index < view.widgets.length - 1) { view.widgets.splice(index, 1); view.widgets.splice(index + 1, 0, w); saveConfig(); } } }));
      tools.appendChild(el('button', { class: 'btn small', text: 'Duplicate', onclick: function () { var c = JSON.parse(JSON.stringify(w)); c.id = uniqueWidgetId((w.id || w.type) + '_copy'); view.widgets.splice(index + 1, 0, c); saveConfig(); } }));
      tools.appendChild(el('button', { class: 'btn small danger', text: 'Remove', onclick: function () { if (confirm('Remove widget "' + (w.title || w.type) + '"?')) { view.widgets.splice(index, 1); saveConfig(); } } }));
    } else {
      var impl0 = SAM.widgets.get(w.type);
      if (impl0 && impl0.tableView) tools.appendChild(el('button', { class: 'btn small ghost', text: 'Table', title: 'Show as table', onclick: function () { frame.classList.toggle('as-table'); body.dispatchEvent(new CustomEvent('sam:toggle-table')); } }));
      if (xw.dataset) tools.appendChild(el('button', { class: 'btn small ghost', text: 'CSV', title: 'Download the records behind this widget', onclick: function () { var recs = SAM.query(xw.dataset, xw.query, ctx, { noLimit: true }); SAM.download((xw.title || w.type).replace(/[^A-Za-z0-9]+/g, '_') + '.csv', SAM.toCSV(recs, xw.columns), 'text/csv'); } }));
    }
    head.appendChild(tools);
    frame.appendChild(head);
    var body = el('div', { class: 'wbody' });
    frame.appendChild(body);
    var impl = SAM.widgets.get(w.type);
    try {
      if (!impl) body.appendChild(el('div', { class: 'werror', text: 'Unknown widget type "' + w.type + '". Available: ' + SAM.widgets.types().join(', ') }));
      else impl.render(body, xw, ctx);
    } catch (e) {
      body.appendChild(el('div', { class: 'werror', text: 'Widget error: ' + e.message }));
      if (window.console) console.error(w.type, e);
    }
    // footer: source freshness
    var foot = el('div', { class: 'wfoot' });
    var names = [].concat(xw.dataset || [], (xw.datasets || []), (xw.tiles || []).map(function (t) { return t.dataset; })).filter(Boolean);
    var seen = {};
    // per-widget source lines are off unless dashboard.json sets "show_widget_sources": true (Settings lists every source)
    if (SAM.cfg().show_widget_sources !== true) names = [];
    names.forEach(function (n) {
      var s = SAM.sourceFor(n); var key = s ? s.id : n; if (seen[key]) return; seen[key] = 1;
      var f = U.freshness(s);
      foot.appendChild(el('span', { class: 'src ' + f.cls, title: s ? (s.label + ': ' + f.label) : 'Derived from several sources' }, [el('span', { class: 'dot' }), (s ? (s.short || s.label || s.id) + ', ' + f.label : n + ' (derived)')]));
    });
    if (xw.note) foot.appendChild(el('span', { text: xw.note }));
    if (foot.childNodes.length) frame.appendChild(foot);
    return frame;
  }

  // ------------------------------------------------------------------ customize
  function toggleCustomize() {
    SAM.state.customize = !SAM.state.customize;
    document.body.classList.toggle('customize', SAM.state.customize);
    var b = document.getElementById('customizeBtn'); if (b) b.classList.toggle('active', SAM.state.customize);
    route();
  }

  // base, then base_2, base_3 ... until no widget in any view uses the id
  function uniqueWidgetId(base) {
    var used = {};
    (SAM.cfg().views || []).forEach(function (v) { (v.widgets || []).forEach(function (x) { if (x && x.id) used[String(x.id)] = 1; }); });
    if (!used[base]) return base;
    var n = 2;
    while (used[base + '_' + n]) n += 1;
    return base + '_' + n;
  }

  function saveConfig() {
    var cfg = SAM.cfg();
    if (SAM.state.static) {
      try { lsSet(overrideKey('config'), JSON.stringify(cfg)); }
      catch (e) { SAM.toast('Could not save in this browser: ' + e.message, true); return; }
      SAM.toast('Saved in this browser (snapshot mode). Use Export config to apply it to the app.');
      route(); return;
    }
    api.post('/api/config', cfg).then(function () { SAM.toast('Saved config/dashboard.json'); route(); })
      .catch(function (e) { SAM.toast('Save failed: ' + e.message, true); });
  }
  SAM.saveConfig = saveConfig;

  function addWidget(view) {
    var types = SAM.widgets.types();
    var box = el('div', { class: 'box' });
    box.appendChild(el('h3', { text: 'Add a widget' }));
    box.appendChild(el('p', { class: 'help', text: 'Pick a type. You can then edit its JSON (dataset, query, columns) before it is added.' }));
    var list = el('div', { class: 'items' });
    types.forEach(function (t) {
      var impl = SAM.widgets.get(t);
      list.appendChild(el('div', { class: 'item', tabindex: 0, onclick: function () { pick(t); }, onkeydown: function (e) { if (e.key === 'Enter') pick(t); } }, [
        el('div', { class: 'when', text: t }),
        el('div', { class: 'what' }, [el('b', { text: impl.label || t }), el('div', { class: 'sub', text: impl.description || '' })]),
        el('div')
      ]));
    });
    box.appendChild(list);
    box.appendChild(el('div', { class: 'mfoot' }, [el('button', { class: 'btn', text: 'Cancel', onclick: closeModal })]));
    openModal(box);
    function pick(t) {
      var impl = SAM.widgets.get(t);
      var def = JSON.parse(JSON.stringify(impl.defaults || {}));
      def.type = t; def.id = t + '_' + Date.now().toString(36); def.title = def.title || (impl.label || t); def.width = def.width || 6;
      closeModal();
      editJSON('New ' + (impl.label || t) + ' widget', def, widgetHelp(t), function (nw) { view.widgets = view.widgets || []; view.widgets.push(nw); saveConfig(); });
    }
  }

  function addView() {
    var def = { id: 'view_' + Date.now().toString(36), title: 'New view', description: '', filters: [], widgets: [] };
    editJSON('New view', def, VIEW_HELP, function (nv) { SAM.cfg().views.push(nv); saveConfig(); SAM.go('#/' + nv.id); });
  }

  var FY_HELP = 'Any text or query value may carry the fiscal-year tokens {FY}, {FY-1}, {FY+1}, {FY+2}: they are shown as the label of the current fiscal year and its neighbours (for example FY27) and stay as tokens in the saved file.';
  var VIEW_HELP = 'A view: {"id", "title", "description", "hidden", "filters": [{"id","label","type":"select|search|days","dataset","field"}], "widgets": [...]} . Filters apply to every widget on the view that reads the same dataset (set a filter\'s "datasets": [..] to limit it). ' + FY_HELP;
  function widgetHelp(type) {
    var impl = SAM.widgets.get(type);
    var common = 'Common fields: "id", "type", "title", "description", "width" (1 to 12), "hidden", "dataset", "query": {"where": [{"field","op","value"}], "sort": [{"field","dir"}], "limit", "derive": {"newField": {"fn": "days_to|fy_quarter|month|status|pct_change|lookup|...", "field": "..."}}}, "note" (footer text). Ops: eq ne in not_in contains startswith is_null not_null gt gte lt lte between within_days [min,max] before_today after_today date_status [confirm,overdue,soon,...] param filter search. ' + FY_HELP;
    return common + (impl && impl.help ? '\n\n' + impl.help : '');
  }

  // ------------------------------------------------------------------ modal / JSON editor
  var modal;
  function openModal(box) { closeModal(); modal = el('div', { class: 'modal', onclick: function (e) { if (e.target === modal) closeModal(); } }, [box]); document.body.appendChild(modal); }
  function closeModal() { if (modal) { modal.remove(); modal = null; } }
  SAM.openModal = openModal; SAM.closeModal = closeModal;

  function editJSON(title, obj, help, onSave) {
    var box = el('div', { class: 'box' });
    box.appendChild(el('h3', { text: title }));
    if (help) box.appendChild(el('p', { class: 'help', text: help }));
    var ta = el('textarea', { spellcheck: 'false' }); ta.value = JSON.stringify(obj, null, 2);
    box.appendChild(ta);
    var err = el('span', { class: 'err' });
    box.appendChild(el('div', { class: 'mfoot' }, [
      el('button', { class: 'btn primary', text: 'Save', onclick: function () { try { var v = JSON.parse(ta.value); closeModal(); onSave(v); } catch (e) { err.textContent = 'Invalid JSON: ' + e.message; } } }),
      el('button', { class: 'btn', text: 'Cancel', onclick: closeModal }), err
    ]));
    openModal(box);
    ta.focus();
  }
  SAM.editJSON = editJSON;

  // ------------------------------------------------------------------ drawer (record details)
  // money only for whole-word money names (annual_current, total_cost, "FY $") and never for sizes, counts or periods
  var MONEYISH = /(^|[_ ]|sub)(price|total|amount|spend|cost|fee|annual|dollars)([_ ]|$)|\$/i;
  var NOT_MONEY = /bytes|count|size|qty|quantity|_id|days|months|year/i;
  function isMoneyField(name, v) { return MONEYISH.test(name) && !NOT_MONEY.test(name) && (typeof v === 'number' || /^\s*[-$]?[\d,]+(\.\d+)?\s*$/.test(String(v))); }
  function isDateField(name, v) { return typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v); }

  var drawerOpener = null;
  function openRecord(rec, meta) {
    meta = Object.assign({}, meta || {});
    // as-of for date chips: the caller's, else the record's own as_of, else its dataset source's
    if (!meta.asOf) meta.asOf = SAM.recordAsOf(rec, meta.dataset);
    var wasOpen = dom.drawer.classList.contains('open');
    var ae = document.activeElement;
    if (!wasOpen || !drawerOpener) drawerOpener = (ae && ae !== document.body && !dom.drawer.contains(ae)) ? ae : null;
    clear(dom.drawer);
    var title = meta.title || rec.title || rec.Title || rec.name || rec.vendor || rec.short_description || rec.label || 'Record';
    var closeBtn = el('button', { class: 'btn small close', text: 'Close', onclick: function () { closeDrawer(); } });
    dom.drawer.appendChild(el('div', { class: 'dhead' }, [
      el('h3', { text: String(title) }),
      closeBtn
    ]));
    var body = el('div', { class: 'dbody' });
    dom.drawer.appendChild(body);

    // entity summary (if linked)
    var entity = null;
    var eid = rec.entity_id || (meta.dataset === 'entities' ? rec.id : null);
    if (eid) entity = SAM.dataset('entities').filter(function (e) { return e.id === eid; })[0] || null;
    if (entity && entity !== rec) {
      var sec = el('div', { class: 'dsec' }, [el('h4', { text: 'Linked title' })]);
      sec.appendChild(el('div', { class: 'kv' }, [
        el('span', { class: 'k', text: 'Title' }), el('span', { class: 'v' }, [el('a', { href: buildHash((SAM.cfg().entity_view || 'vendor'), { entity: entity.id }), text: entity.name || entity.id })]),
        el('span', { class: 'k', text: 'Vendor' }), el('span', { class: 'v', text: U.text(entity.vendor) }),
        el('span', { class: 'k', text: 'Term end' }), el('span', { class: 'v' }, [dateCell(entity.end_date, SAM.fieldAsOf(entity, 'end_date'), 'end_date')]),
        el('span', { class: 'k', text: 'Notice by' }), el('span', { class: 'v' }, [dateCell(entity.notice_by, SAM.fieldAsOf(entity, 'notice_by'), 'notice_by')]),
        el('span', { class: 'k', text: 'Next date' }), el('span', { class: 'v' }, [dateCell(entity.next_date, SAM.fieldAsOf(entity, 'next_date'), 'next_date'), entity.next_date_type ? el('span', { class: 'muted', text: ' ' + entity.next_date_type }) : null]),
        el('span', { class: 'k', text: 'Annual $' }), el('span', { class: 'v money', text: U.fmtMoney(entity.annual_current) })
      ]));
      body.appendChild(sec);
    }

    // links
    var links = rec._links || (entity && entity._links) || null;
    if (links && Object.keys(links).length) {
      var ls = el('div', { class: 'dsec' }, [el('h4', { text: 'Open' })]);
      var row = el('div', { class: 'linkrow' });
      Object.keys(links).forEach(function (k) {
        var p = links[k]; if (!p) return;
        if (/\.md$/i.test(p)) row.appendChild(el('button', { class: 'btn small', text: 'View ' + k, onclick: function () { viewTextFile(p, k); } }));
        row.appendChild(el('button', { class: 'btn small', text: (SAM.state.static ? 'Copy path: ' : 'Open ') + k, title: p, onclick: function () { openPath(p); } }));
      });
      ls.appendChild(row);
      body.appendChild(ls);
    }

    // annotations
    var key = rec.annotation_key || (entity && entity.annotation_key);
    if (key) body.appendChild(annotationEditor(key, rec));

    // fields
    var fs = el('div', { class: 'dsec' }, [el('h4', { text: 'Fields' + (meta.dataset ? ' (' + meta.dataset + ')' : '') })]);
    var kv = el('div', { class: 'kv' });
    Object.keys(rec).forEach(function (k) {
      if (k.charAt(0) === '_' || k.indexOf('ann_') === 0 || k === 'annotation_key') return;
      var v = rec[k];
      if (U.isBlank(v)) return;
      kv.appendChild(el('span', { class: 'k', text: k }));
      var cell = el('span', { class: 'v' + (isMoneyField(k, v) ? ' money' : '') });
      if (isDateField(k, v)) cell.appendChild(dateCell(v, SAM.fieldAsOf(rec, k) || meta.asOf, k));
      else if (isMoneyField(k, v)) cell.textContent = U.fmtMoney(U.toNumber(v));
      else if (Array.isArray(v)) cell.textContent = v.map(function (x) { return typeof x === 'object' ? JSON.stringify(x) : x; }).join('; ');
      else if (typeof v === 'object') cell.appendChild(el('pre', { class: 'mono', style: { margin: 0, whiteSpace: 'pre-wrap', fontSize: '11px' }, text: JSON.stringify(v, null, 1) }));
      else if (typeof v === 'string' && /^[A-Za-z]:\\/.test(v)) cell.appendChild(el('a', { href: '#', text: v, onclick: function (e) { e.preventDefault(); openPath(v); } }));
      else cell.textContent = String(v);
      kv.appendChild(cell);
    });
    fs.appendChild(kv);
    body.appendChild(fs);
    dom.drawer.removeAttribute('inert');
    dom.drawer.setAttribute('aria-hidden', 'false');
    dom.drawer.classList.add('open');
    dom.overlay.classList.remove('hidden');
    try { closeBtn.focus({ preventScroll: true }); } catch (e) { closeBtn.focus(); }
  }
  SAM.openRecord = openRecord;
  /* Closing hides the drawer from the tab order (inert + visibility in CSS) and returns focus to whatever
     opened it, when that element is still on the page. */
  function closeDrawer() {
    if (!dom.drawer) return;
    var wasOpen = dom.drawer.classList.contains('open');
    dom.drawer.classList.remove('open');
    dom.drawer.setAttribute('inert', '');
    dom.drawer.setAttribute('aria-hidden', 'true');
    dom.overlay.classList.add('hidden');
    if (wasOpen) {
      var back = drawerOpener; drawerOpener = null;
      if (back && document.body.contains(back) && typeof back.focus === 'function') { try { back.focus({ preventScroll: true }); } catch (e) { back.focus(); } }
      else if (dom.drawer.contains(document.activeElement)) document.activeElement.blur();
    }
  }

  /* Date with a status chip. The third argument is the field name (or a mode 'all' | 'future' | 'none');
     it decides whether a past date is an obligation to confirm or just history (see U.dateChipMode). */
  function dateCell(iso, asOf, fieldOrMode) {
    var span = el('span', { class: 'datecell' });
    if (!iso) { span.textContent = ''; return span; }
    span.appendChild(el('span', { text: U.fmtDate(iso, true) }));
    var mode = U.dateChipMode(fieldOrMode);
    if (mode === 'none') return span;
    var st = U.dateStatus(iso, asOf);
    var past = st === 'confirm' || st === 'overdue';
    if (past && mode === 'future') { span.appendChild(el('span', { class: 'muted', text: U.countdown(iso) })); return span; }
    if (st !== 'later' && st !== 'none') span.appendChild(el('span', { class: 'st ' + st, text: (U.STATUS_LABEL[st] || st) + (st === 'today' ? '' : ', ' + U.countdown(iso)) }));
    else span.appendChild(el('span', { class: 'muted', text: U.countdown(iso) }));
    return span;
  }
  SAM.dateCell = dateCell;

  function openPath(p) {
    if (SAM.state.static) { navigator.clipboard && navigator.clipboard.writeText(p); SAM.toast('Path copied: ' + p); return; }
    api.post('/api/open', { path: p }).then(function () { SAM.toast('Opened ' + p.split('\\').pop()); }).catch(function (e) { SAM.toast('Could not open: ' + e.message, true); });
  }
  SAM.openPath = openPath;

  function viewTextFile(p, label) {
    var box = el('div', { class: 'box' });
    box.appendChild(el('h3', { text: label || p.split('\\').pop() }));
    var md = el('div', { class: 'md', text: 'Loading ...' });
    box.appendChild(md);
    box.appendChild(el('div', { class: 'mfoot' }, [el('button', { class: 'btn', text: 'Open file', onclick: function () { openPath(p); } }), el('button', { class: 'btn', text: 'Close', onclick: closeModal })]));
    openModal(box);
    // briefs dataset may carry the text already (works in snapshot mode)
    var cached = SAM.dataset('briefs').filter(function (b) { return b.path === p; })[0];
    if (cached && cached.text) { md.innerHTML = SAM.markdown(cached.text); return; }
    if (SAM.state.static) { md.textContent = 'File text is not embedded in this snapshot. Path: ' + p; return; }
    api.get('/api/file?path=' + encodeURIComponent(p)).then(function (j) { if (j.error) throw new Error(j.error); md.innerHTML = SAM.markdown(j.text); }).catch(function (e) { md.textContent = 'Could not read file: ' + e.message; });
  }
  SAM.viewTextFile = viewTextFile;

  function annotationEditor(key, rec) {
    var a = Object.assign({}, SAM.annotation(key) || {});
    var sec = el('div', { class: 'dsec ann' }, [el('h4', { text: 'Your notes and overrides' })]);
    var note = el('textarea', { placeholder: 'Notes for this title (kept in config/annotations.json, never overwritten by a data refresh)' }); note.value = a.note || '';
    var next = el('input', { type: 'text', placeholder: 'Next action' }); next.value = a.next_action || '';
    var nextDate = el('input', { type: 'date' }); nextDate.value = a.next_date || '';
    var owner = el('input', { type: 'text', placeholder: 'Owner' }); owner.value = a.owner || '';
    var status = el('select');
    ['', 'On track', 'At risk', 'Blocked', 'Waiting on vendor', 'Waiting on stakeholder', 'Done', 'Not renewing'].forEach(function (s) { status.appendChild(el('option', { value: s, text: s || '(no status override)', selected: (a.status || '') === s })); });
    var confirmed = el('input', { type: 'date', title: 'Everything dated on or before this day has been confirmed; those dates stop showing as "passed, confirm"' }); confirmed.value = a.confirmed_through || '';
    sec.appendChild(note);
    sec.appendChild(el('div', { class: 'row' }, [
      el('label', {}, ['Next action', next]), el('label', {}, ['Next action date', nextDate]),
      el('label', {}, ['Owner', owner]), el('label', {}, ['Status override', status]),
      el('label', {}, ['Confirmed through', confirmed])
    ]));
    // tracker titles: update the term end and PO issued here when the tracker has not caught up yet
    var isTracker = String(key).indexOf('r:') === 0;
    var endUpd = el('input', { type: 'date', title: 'New term end. Overrides the tracker in every view until the tracker shows it, or changes.' });
    endUpd.value = a.end_date_update || '';
    var poUpd = el('select', { title: 'Overrides the tracker in every view until the tracker shows it, or changes' });
    // in pipeline order: no PO, requisition in approvals, PO issued, not renewing
    [['', '(as on the tracker)'], ['No', 'No'], ['REQ in Progress', 'REQ in Progress'], ['Yes', 'Yes'], ['Not Renewing', 'Not Renewing']].forEach(function (o) {
      poUpd.appendChild(el('option', { value: o[0], text: o[1], selected: (a.po_issued_update || '') === o[0] }));
    });
    if (isTracker) {
      var trEnd = rec && (rec.tracker_end_date !== undefined ? rec.tracker_end_date : rec.end_date);
      var trPo = rec && (rec.tracker_po_issued !== undefined ? rec.tracker_po_issued : (rec.po_issued || 'No'));
      sec.appendChild(el('div', { class: 'row' }, [
        el('label', {}, ['Term end (your update)', endUpd, el('span', { class: 'muted', text: 'tracker: ' + (trEnd ? U.fmtDate(trEnd, true) : 'blank') })]),
        el('label', {}, ['PO issued (your update)', poUpd, el('span', { class: 'muted', text: 'tracker: ' + (trPo || 'No') })])
      ]));
    }
    var saved = el('span', { class: 'saved' });
    sec.appendChild(el('div', { class: 'save' }, [
      el('button', { class: 'btn primary small', text: 'Save notes', onclick: function () {
        // start from the stored annotation so keys the form does not show (done_dates, tags, hand edits) survive;
        // a blank form field removes that key
        var form = { note: note.value.trim() || null, next_action: next.value.trim() || null, next_date: nextDate.value || null, owner: owner.value.trim() || null, status: status.value || null, confirmed_through: confirmed.value || null };
        var updChanged = false;
        var before = SAM.annotation(key) || {};
        if (isTracker) {
          form.end_date_update = endUpd.value || null;
          form.po_issued_update = poUpd.value || null;
          // keep the tracker's value from the moment an override is set: if the tracker later changes on its own,
          // or comes to agree, the server drops the override and the tracker wins again
          if (form.end_date_update !== (before.end_date_update || null)) form.end_date_base = form.end_date_update ? (trEnd || '') : null;
          if (form.po_issued_update !== (before.po_issued_update || null)) form.po_issued_base = form.po_issued_update ? (trPo || 'No') : null;
          updChanged = (form.end_date_update || null) !== (before.end_date_update || null) || (form.po_issued_update || null) !== (before.po_issued_update || null);
        }
        var val = Object.assign({}, before);
        var cleared = [];
        Object.keys(form).forEach(function (k) { if (form[k] === null) { if (k in val) cleared.push(k); delete val[k]; } else val[k] = form[k]; });
        delete val.updated;
        var wire = null;
        if (Object.keys(val).length === 0) val = null; // nothing left: treat as delete
        else {
          val.updated = U.isoOf(new Date());
          // the server merges into the stored value, so a cleared field is sent as null to remove it there too
          wire = Object.assign({}, val);
          cleared.forEach(function (k) { wire[k] = null; });
        }
        saveAnnotation(key, val, wire).then(function (ok) {
          if (!ok) return;
          if (document.body.contains(saved)) { saved.textContent = 'Saved'; setTimeout(function () { saved.textContent = ''; }, 2000); }
          else SAM.toast('Saved');
          // a new term end or PO status changes statuses, deadlines and totals: reload the recomputed data
          if (updChanged && SAM.reloadBootstrap) SAM.reloadBootstrap(1500).then(function () { SAM.toast('Updated across the dashboard'); }).catch(function () {});
        });
      } }),
      el('button', { class: 'btn small', text: 'Clear', title: 'Delete every note and override for this key', onclick: function () {
        var cur = SAM.annotation(key) || {};
        var hadUpd = !!(cur.end_date_update || cur.po_issued_update);
        saveAnnotation(key, null).then(function (ok) {
          if (!ok) return;
          note.value = next.value = nextDate.value = owner.value = status.value = confirmed.value = endUpd.value = poUpd.value = '';
          // a cleared term end or PO status puts the tracker's values back: reload the recomputed data
          if (hadUpd && SAM.reloadBootstrap) SAM.reloadBootstrap(1500).then(function () { SAM.toast('Updated across the dashboard'); }).catch(function () {});
        });
      } }),
      saved, el('span', { class: 'muted', text: 'key: ' + key })
    ]));
    return sec;
  }

  SAM.annotationEditor = annotationEditor;

  /* Save one annotation. Applies it in memory at once, persists it (server, or this browser for a snapshot),
     and re-renders the view while keeping the details drawer open. On failure the previous value is restored.
     wireValue (optional) is what is POSTed instead of value, e.g. with null for fields the user cleared.
     Resolves true when saved, false when not. */
  function saveAnnotation(key, value, wireValue) {
    var ann = SAM.state.boot.annotations = SAM.state.boot.annotations || {};
    ann.items = ann.items || {};
    var had = Object.prototype.hasOwnProperty.call(ann.items, key);
    var prev = had ? ann.items[key] : undefined;
    function put(v, present) { if (!present || v === null || v === undefined) delete ann.items[key]; else ann.items[key] = v; }
    put(value, true);
    SAM.applyAnnotations();
    var p;
    if (SAM.state.static) {
      p = new Promise(function (resolve) { lsSet(overrideKey('annotations'), JSON.stringify(ann)); resolve(); });
    } else p = api.post('/api/annotation', { key: key, value: (value !== null && wireValue) ? wireValue : value });
    return p.then(function () {
      route({ keepDrawer: true });
      return true;
    }, function (e) {
      put(prev, had);
      SAM.applyAnnotations();
      route({ keepDrawer: true });
      SAM.toast('Could not save note: ' + e.message, true);
      return false;
    });
  }
  SAM.saveAnnotation = saveAnnotation;

  // ------------------------------------------------------------------ search
  function runSearch(q, box) {
    clear(box);
    q = (q || '').trim().toLowerCase();
    if (q.length < 2) { box.classList.add('hidden'); return; }
    var spec = SAM.cfg().search || { datasets: [{ dataset: 'entities', fields: ['name', 'vendor', 'aliases'], title: 'name', sub: 'vendor' }] };
    var hits = [];
    (spec.datasets || []).forEach(function (d) {
      SAM.dataset(d.dataset).some(function (r) {
        var ok = (d.fields || Object.keys(r)).some(function (f) { var v = U.getField(r, f); return !U.isBlank(v) && U.text(Array.isArray(v) ? v.join(' ') : v).toLowerCase().indexOf(q) >= 0; });
        if (ok) hits.push({ rec: r, ds: d });
        return hits.length >= 40;
      });
    });
    if (!hits.length) { box.appendChild(el('div', { class: 'hit' }, [el('span', { class: 'muted', text: 'No matches' })])); box.classList.remove('hidden'); return; }
    hits.slice(0, 40).forEach(function (h) {
      var title = U.text(U.getField(h.rec, h.ds.title || 'title')) || U.text(h.rec.name) || U.text(h.rec.Title) || '(untitled)';
      var sub = U.text(U.getField(h.rec, h.ds.sub || 'vendor'));
      var node = el('div', { class: 'hit', tabindex: 0 }, [
        el('div', {}, [el('b', { text: title }), sub ? el('span', { class: 'muted', text: '  ' + sub }) : null]),
        el('div', { class: 'where', text: h.ds.label || h.ds.dataset })
      ]);
      var go = function () { box.classList.add('hidden'); if (h.ds.dataset === 'entities' && SAM.cfg().entity_view) SAM.navigate(SAM.cfg().entity_view, { entity: h.rec.id }); else openRecord(h.rec, { dataset: h.ds.dataset, asOf: (SAM.sourceFor(h.ds.dataset) || {}).as_of }); };
      node.addEventListener('click', go);
      node.addEventListener('keydown', function (e) { if (e.key === 'Enter') go(); if (e.key === 'ArrowDown' && node.nextSibling) node.nextSibling.focus(); if (e.key === 'ArrowUp' && node.previousSibling) node.previousSibling.focus(); });
      box.appendChild(node);
    });
    box.classList.remove('hidden');
  }

  // ------------------------------------------------------------------ settings view
  function renderSettings() {
    clear(dom.main);
    var wrap = el('div', { class: 'settings' });
    wrap.appendChild(el('div', { class: 'view-head' }, [el('h2', { text: 'Settings' }), el('span', { class: 'desc', text: 'Sources, freshness thresholds, the as-of date used for countdowns, and the raw configuration files.' })]));

    // problems reported by the server (same list as the red banner, with the full text)
    var probs = statusProblems();
    if (probs.length) {
      var hasTeam = probs.some(function (p) { return p.kind === 'Shared copy'; });
      var hasSync = probs.some(function (p) { return p.kind === 'OneDrive'; });
      var pc = el('div', { class: 'card problems', id: 'problems' }, [el('h3', { text: 'Problems (' + probs.length + ')' }), el('p', { text: 'The dashboard is running, but these parts failed. Fix the file named and refresh; the last good data stays in use meanwhile.' + (hasTeam ? ' Shared copy lines are about the snapshot published to the shared folder.' : '') + (hasSync ? ' OneDrive lines are about this PC\'s copy of the tracker.' : '') })]);
      probs.forEach(function (pr) {
        pc.appendChild(el('div', { class: 'problem' }, [
          el('b', { text: NOTICE_KINDS[pr.kind] ? pr.kind : pr.kind + ' error' + (pr.name ? ': ' + pr.name : '') }),
          el('pre', { class: 'mono', text: pr.text })
        ]));
      });
      wrap.appendChild(pc);
    }

    // sources: one line each, expand for details
    var card = el('div', { class: 'card', 'data-open': '1' }, [el('h3', { text: 'Data sources' }), el('p', { text: 'Each source is a file or folder read on refresh. Expand a source for its files, record counts and notes. Paths live in config/sources.json.' })]);
    var srcCfg = (SAM.state.boot.sources_config || {}).sources || [];
    var on = el('div', { class: 'src-list' });
    SAM.sourceStatuses().forEach(function (s) {
      var f = U.freshness(s);
      var cfgRow = srcCfg.filter(function (c) { return c.id === s.id; })[0] || {};
      var statusTxt = s.enabled ? s.status : 'off';
      var det = el('details', { class: 'src-item' });
      det.appendChild(el('summary', {}, [
        el('span', { class: 'chip ' + (s.enabled ? f.cls : 'off') }, [el('span', { class: 'dot' }), s.short || s.label || s.id]),
        el('span', { class: 'src-meta', text: s.enabled ? (statusTxt + (s.as_of ? ', as of ' + U.fmtDate(s.as_of, true) : '') + (f.age !== null && f.age !== undefined ? ' (' + f.age + ' days)' : '')) : (cfgRow.disabled_reason || 'turned off') })
      ]));
      var kv = el('div', { class: 'kv' });
      function addKV(k, v) { if (v === null || v === undefined || v === '') return; kv.appendChild(el('span', { class: 'k', text: k })); kv.appendChild(el('span', { class: 'v', text: String(v) })); }
      addKV('Source', s.label);
      addKV('Type', s.type);
      addKV('As of basis', s.as_of_basis);
      addKV('Stale after', s.stale_after_days ? s.stale_after_days + ' days' : ((SAM.cfg().thresholds || {}).stale_after_days || 30) + ' days (default)');
      addKV('Records', Object.keys(s.counts || {}).map(function (k) { return k.split('.').pop() + ' ' + s.counts[k]; }).join(', '));
      addKV('Files read', (s.paths || []).join('\n'));
      addKV('Error', s.error);
      addKV('Notes', (s.warnings || []).join(' | '));
      det.appendChild(kv);
      det.appendChild(el('div', { class: 'linkrow' }, [el('button', { class: 'btn small', text: 'All details', onclick: function () { openRecord(Object.assign({}, s, { config: cfgRow }), { title: s.label, dataset: 'source status' }); } })]));
      if (s.enabled) on.appendChild(det);
    });
    card.appendChild(on);
    var row = el('div', { class: 'row' });
    if (!SAM.state.static) {
      row.appendChild(el('button', { class: 'btn primary', text: 'Refresh data now', onclick: refreshData }));
      row.appendChild(el('button', { class: 'btn', text: 'Build standalone snapshot', title: 'Writes snapshot/SAM_Runway_<date>.html with all data embedded', onclick: function () { api.post('/api/snapshot').then(function (j) { SAM.toast('Snapshot written: ' + j.path); }).catch(function (e) { SAM.toast(e.message, true); }); } }));
    }
    card.appendChild(row);
    var mi = (SAM.state.boot.status || {}).model || {};
    if (Object.keys(mi).length) card.appendChild(el('details', {}, [el('summary', { text: 'How the sources were joined (model details)' }), el('pre', { text: JSON.stringify(mi, null, 1) })]));
    wrap.appendChild(card);

    // thresholds and today
    var th = SAM.cfg().thresholds = SAM.cfg().thresholds || {};
    var c2 = el('div', { class: 'card' }, [el('h3', { text: 'Thresholds and the as-of date' }), el('p', { text: 'Countdowns and status chips use these. Setting an as-of date lets you review the dashboard as it would look on another day (for example the date of a stale source).' })]);
    function numInput(key, def, label) {
      var inp = el('input', { type: 'number', value: th[key] || def, min: 1 });
      inp.addEventListener('change', function () { th[key] = +inp.value || def; saveConfig(); });
      return el('label', {}, [label + ' ', inp]);
    }
    c2.appendChild(el('div', { class: 'row' }, [numInput('soon_days', 30, '"Soon" within (days)'), numInput('near_days', 90, '"Upcoming" within (days)'), numInput('runway_days', 120, 'Runway window (days)'), numInput('stale_after_days', 30, 'Default stale after (days)')]));
    var today = el('input', { type: 'date', value: SAM.state.today });
    today.addEventListener('change', function () { SAM.state.today = today.value || SAM.state.boot.today; if (today.value && today.value !== SAM.state.boot.today) localStorage.setItem('sam.today.override', today.value); else localStorage.removeItem('sam.today.override'); SAM.state.boot.today_override = today.value || null; renderShell(); route(); SAM.toast('Countdowns now relative to ' + SAM.state.today); });
    var realToday = SAM.state.boot.today;
    c2.appendChild(el('div', { class: 'row' }, [el('label', {}, ['Treat today as ', today]), el('button', { class: 'btn small', text: 'Reset to real today (' + realToday + ')', onclick: function () { today.value = realToday; today.dispatchEvent(new Event('change')); } })]));
    wrap.appendChild(c2);

    // style: this browser's choice, and the default for everyone who opens this dashboard
    var cfgStyle = SAM.style.list.indexOf(SAM.cfg().style) >= 0 ? SAM.cfg().style : 'standard';
    var stored = SAM.style.stored();
    var cs = el('div', { class: 'card' }, [el('h3', { text: 'Style' }), el('p', { text: 'Vivid: colorful, with a gradient banner and colored view accents. Classic: the quiet original. Pixel: an 8-bit look with a pixel font. Editorial: a business-newspaper look with serif headlines and fine rules. Blueprint: a technical drawing on blue drafting paper. Every style shows the same data, works in day and night, and keeps the colors that carry meaning validated. The header selector and the buttons below change this browser only; the default for everyone is saved to config/dashboard.json as "style". ?style=vivid, standard, pixel, editorial or blueprint in the address overrides both for that page.' })]);
    function styleBtn(s, label) {
      var on = SAM.style.current() === s;
      return el('button', { class: 'btn' + (on ? ' active' : ''), type: 'button', 'aria-pressed': on ? 'true' : 'false', text: label, onclick: function () { setStyle(s); } });
    }
    var rowA = el('div', { class: 'row style-row' }, [el('span', { class: 'secondary', text: 'This browser:' })].concat(
      SAM.style.list.map(function (s) { return styleBtn(s, SAM.style.labels[s] || s); })));
    if (stored) rowA.appendChild(el('button', { class: 'btn small', type: 'button', text: 'Use the dashboard default', title: 'Forget the choice saved in this browser', onclick: function () { setStyle(null); } }));
    rowA.appendChild(el('span', { class: 'muted', text: stored ? 'Saved in this browser: ' + (SAM.style.labels[stored] || stored) + '.' : 'Following the dashboard default.' }));
    cs.appendChild(rowA);
    var styleSel = el('select', { 'aria-label': 'Default style' }, SAM.style.list.map(function (s) {
      return el('option', { value: s, text: SAM.style.labels[s] || s, selected: cfgStyle === s });
    }));
    styleSel.addEventListener('change', function () {
      SAM.cfg().style = styleSel.value;
      SAM.style.apply(SAM.cfg().style);
      syncStyleUi(true);
      saveConfig();
    });
    cs.appendChild(el('div', { class: 'row' }, [el('label', {}, ['Default for this dashboard (dashboard.json) ', styleSel])]));
    if (SAM.quokka) {
      var qOn = SAM.quokka.allowed(), qOff = SAM.quokka.offForEveryone();
      var qBtn = function (on, label) {
        var act = on === qOn;
        return el('button', { class: 'btn' + (act ? ' active' : ''), type: 'button', 'aria-pressed': act ? 'true' : 'false', text: label, disabled: qOff,
          onclick: function () { SAM.quokka.set(on); renderSettings(); } });
      };
      cs.appendChild(el('div', { class: 'row style-row' }, [el('span', { class: 'secondary', text: 'Quokka, this browser:' }), qBtn(true, 'Show'), qBtn(false, 'Hide'),
        el('span', { class: 'muted', text: qOff ? 'Turned off for everyone ("quokka": false in dashboard.json).' : 'A small pixel quokka hops around the edges of the window and now and then goes home to its den in the bottom-left corner. It never gets in the way of clicks.' })]));
    }
    wrap.appendChild(cs);

    // raw config editors
    var c3 = el('div', { class: 'card' }, [el('h3', { text: 'Configuration files' }), el('p', { text: 'Everything the dashboard shows is defined here. Edit as JSON and save; the app re-renders. Back-ups (.bak) are kept next to each file.' })]);
    c3.appendChild(el('div', { class: 'row' }, [
      el('button', { class: 'btn', text: 'Edit dashboard.json (views and widgets)', onclick: function () { editJSON('dashboard.json', SAM.cfg(), 'Top level: {"title","subtitle","fiscal_year_start_month","thresholds","entity_view","search","seat_cost","tracker_write","publish","views":[...]}. ' + FY_HELP, function (v) { SAM.state.boot.config = v; SAM.style.apply(v.style); syncStyleUi(true); if (SAM.quokka) SAM.quokka.mount(); saveConfig(); }); } }),
      el('button', { class: 'btn', text: 'Edit sources.json (data sources)', onclick: function () { editJSON('sources.json', SAM.state.boot.sources_config, 'Each source: {"id","type","label","short","enabled","path","glob","pick":"newest","stale_after_days","options":{...}}. Loader types available: ' + ((SAM.state.boot.loader_types || []).join(', ')) + '. Saving triggers a data refresh.', function (v) { if (SAM.state.static) { SAM.toast('Sources cannot change in a snapshot', true); return; } api.post('/api/sources', v).then(function () { SAM.state.boot.sources_config = v; refreshData(); }).catch(function (e) { SAM.toast(e.message, true); }); }); } }),
      el('button', { class: 'btn', text: 'Edit annotations.json (your notes)', onclick: function () { editJSON('annotations.json', SAM.state.boot.annotations || {}, '{"items": {"<key>": {"note","next_action","next_date","owner","status","confirmed_through","done_dates":[]}}}', function (v) { SAM.state.boot.annotations = v; SAM.applyAnnotations(); if (SAM.state.static) { try { lsSet(overrideKey('annotations'), JSON.stringify(v)); SAM.toast('Saved in this browser (snapshot mode)'); } catch (e) { SAM.toast('Could not save in this browser: ' + e.message, true); } } else api.post('/api/annotations', v).then(function () { SAM.toast('Saved'); }).catch(function (e) { SAM.toast(e.message, true); }); }); } }),
      el('button', { class: 'btn', text: 'Export all', onclick: function () { SAM.download('sam_runway_export.json', JSON.stringify({ config: SAM.cfg(), sources: SAM.state.boot.sources_config, annotations: SAM.state.boot.annotations }, null, 2), 'application/json'); } })
    ]));
    // browser-saved changes for this snapshot (config and/or notes), and older un-namespaced ones from earlier versions
    if (SAM.state.static) {
      var hasCfg = !!lsGet(overrideKey('config')), hasAnn = !!lsGet(overrideKey('annotations'));
      if (hasCfg || hasAnn) {
        var what = hasCfg && hasAnn ? 'a config and notes' : (hasCfg ? 'a config' : 'notes');
        c3.appendChild(el('div', { class: 'row' }, [el('span', { class: 'muted', text: 'This snapshot is using ' + what + ' saved in this browser.' }), el('button', { class: 'btn small', text: 'Discard browser changes', onclick: function () { lsRemove(overrideKey('config')); lsRemove(overrideKey('annotations')); location.reload(); } })]));
      }
    }
    if (lsGet(LEGACY_KEYS.config) || lsGet(LEGACY_KEYS.annotations)) {
      c3.appendChild(el('div', { class: 'row' }, [el('span', { class: 'muted', text: 'Older browser changes not tied to any snapshot are stored here; they are no longer applied.' }), el('button', { class: 'btn small', text: 'Discard old browser changes', onclick: function () { lsRemove(LEGACY_KEYS.config); lsRemove(LEGACY_KEYS.annotations); route(); } })]));
    }
    wrap.appendChild(c3);

    // datasets reference
    var c4 = el('div', { class: 'card' }, [el('h3', { text: 'Datasets available to widgets' }), el('p', { text: 'Use these names in a widget\'s "dataset". Click one to see its fields and a sample record.' })]);
    var dl = el('div', { class: 'linkrow' });
    var ds = SAM.datasets();
    Object.keys(ds).sort().forEach(function (name) {
      if (!Array.isArray(ds[name])) return;
      dl.appendChild(el('button', { class: 'btn small', text: name + ' (' + ds[name].length + ')', onclick: function () { var sample = ds[name][0] || {}; openRecord(Object.assign({ _fields: Object.keys(sample) }, sample), { title: 'Dataset ' + name, dataset: name }); } }));
    });
    c4.appendChild(dl);
    c4.appendChild(el('p', { class: 'muted', text: 'Widget types: ' + SAM.widgets.types().join(', ') + '. App version ' + (SAM.state.boot.version || '') + '.' }));
    wrap.appendChild(c4);

    Array.prototype.slice.call(wrap.querySelectorAll(':scope > .card')).forEach(function (c) {
      var h = c.querySelector(':scope > h3');
      if (!h) return;
      var det = el('details', { class: 'card set-sec' });
      if (c.getAttribute('data-open') || c.classList.contains('problems')) det.setAttribute('open', '');
      if (c.id) det.id = c.id;
      det.appendChild(el('summary', {}, [el('h3', { text: h.textContent })]));
      h.remove();
      while (c.firstChild) det.appendChild(c.firstChild);
      c.parentNode.replaceChild(det, c);
    });
    dom.main.appendChild(wrap);
  }

  // ------------------------------------------------------------------ go
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
