/* SAM Runway widget "list": a compact action-queue list.
   One row per record: date with a status chip on the left, title plus a detail line in the middle, amount on the right.
   Click or Enter opens the record drawer. Plain browser JavaScript (ES2015 level), no build step.
   Registers through SAM.widgets.register('list', ...) at load time (core.js, which defines the registry, loads first);
   if the registry is somehow not there yet, registration is retried on DOMContentLoaded. */
(function () {
  'use strict';
  var SAM = window.SAM = window.SAM || {};

  var TYPE = 'list';
  var SEP = ' \u00b7 ';   // space, middle dot, space
  var ELLIPSIS = '\u2026';  // one ellipsis character
  var NOTE_MAX = 140;
  var DEFAULT_LIMIT = 15;
  var TITLE_FALLBACKS = ['label', 'name', 'title', 'Title'];
  var STATUS_ORDER = ['confirm', 'overdue', 'today', 'soon', 'near', 'later', 'resolved', 'none'];
  var shownCleared = {};  // widget id -> true while cleared items are shown
  var GROUP_LABEL = {
    confirm: 'Passed, confirm outcome',
    overdue: 'Past at last update',
    today: 'Due today',
    soon: 'Soon',
    near: 'Upcoming',
    later: 'Later',
    resolved: 'Marked not overdue',
    none: 'No date'
  };
  var CHIP_LABEL = { confirm: 'confirm', overdue: 'overdue', today: 'today', soon: 'soon', near: 'upcoming', resolved: 'not overdue' };
  var BADGE_CLASSES = ['b-good', 'b-warning', 'b-serious', 'b-critical', 'b-neutral', 'b-info', 'b-req'];

  /* Badge color heuristic: the same exact-match lists the table widget uses for its badge columns.
     Values not in any list are neutral. */
  var BADGE_GOOD = ['yes', 'executed', 'in effect', 'open', 'validated', 'active', 'on track', 'done', 'ok'];
  var BADGE_NEUTRAL = ['no', 'expired', 'not renewing', 'candidate', 'closed', 'none', 'n/a'];
  var BADGE_CRITICAL = ['conflicting', 'missed', 'error', 'blocked', 'failed'];
  var BADGE_INFO = ['quoted', 'proposed', 'unknown', 'pending', 'draft'];
  var BADGE_WARNING = ['at risk', 'waiting on vendor', 'waiting on stakeholder', 'expiring'];

  var CSS = [
    '.list-grp { font-size: 11px; font-weight: 600; color: var(--text-muted); letter-spacing: 0.04em; text-transform: uppercase; margin: 8px 0 0; padding: 0 2px; }',
    '.list-grp:first-child { margin-top: 0; }',
    '.list-meta { display: flex; align-items: center; gap: 6px; margin-top: 2px; }',
    '.list-meta .datecell .st.today { background: color-mix(in srgb, var(--status-critical) 20%, transparent); border-color: transparent; color: var(--text-primary); }',
    '.list-badge { display: inline-block; margin-left: 6px; padding: 0 7px; border-radius: 10px; font-size: 11px; line-height: 1.6; border: 1px solid var(--ring); color: var(--text-secondary); white-space: nowrap; vertical-align: 1px; font-weight: 400; }',
    '.list-handled { opacity: 0.55; }',
    '.list-note { color: var(--text-muted); }',
    '.list-foot { font-size: 11.5px; color: var(--text-muted); margin-top: 6px; }',
    '.list-items .item .what { min-width: 0; }',
    '.list-items .item .what .sub { overflow-wrap: anywhere; }'
  ].join('\n');

  function ensureStyle() {
    if (!document.getElementById('list-acts-style')) {
      var sa = document.createElement('style'); sa.id = 'list-acts-style';
      sa.appendChild(document.createTextNode('.list-acts { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 5px; } .list-acts .btn { padding: 1px 8px; } .datecell .st.resolved { border-color: var(--ring); color: var(--text-secondary); }'));
      document.head.appendChild(sa);
    }
    if (document.getElementById('list-widget-style')) return;
    var s = document.createElement('style');
    s.id = 'list-widget-style';
    s.textContent = CSS;
    (document.head || document.documentElement).appendChild(s);
  }

  // ------------------------------------------------------------------ small helpers
  function textOf(v) {
    if (v === null || v === undefined) return '';
    if (Array.isArray(v)) return v.map(textOf).filter(function (s) { return s !== ''; }).join(', ');
    if (typeof v === 'object') { try { return JSON.stringify(v); } catch (e) { return ''; } }
    return String(v);
  }

  function truncate(s, max) {
    s = String(s).replace(/\s+/g, ' ').trim();
    if (s.length <= max) return s;
    return s.slice(0, max - 1).replace(/\s+$/, '') + ELLIPSIS;
  }

  function toList(v) {
    if (Array.isArray(v)) return v.filter(function (x) { return x !== null && x !== undefined && x !== ''; }).map(String);
    if (v === null || v === undefined || v === '') return [];
    return [String(v)];
  }

  /* A config field name must be a non-empty string; anything else falls back to the default. */
  function fieldName(v, def) {
    return (typeof v === 'string' && v.trim() !== '') ? v.trim() : def;
  }

  function normalizeBadgeClass(c) {
    var s = String(c || '').trim().toLowerCase();
    if (s.indexOf('b-') !== 0) s = 'b-' + s;
    return BADGE_CLASSES.indexOf(s) >= 0 ? s : 'b-neutral';
  }

  function badgeClass(value, map) {
    var v = String(value).trim().toLowerCase();
    if (map && typeof map === 'object' && !Array.isArray(map)) {
      var keys = Object.keys(map);
      for (var i = 0; i < keys.length; i++) {
        if (String(keys[i]).trim().toLowerCase() === v) return normalizeBadgeClass(map[keys[i]]);
      }
    }
    if (BADGE_GOOD.indexOf(v) >= 0) return 'b-good';
    if (BADGE_NEUTRAL.indexOf(v) >= 0) return 'b-neutral';
    if (BADGE_CRITICAL.indexOf(v) >= 0) return 'b-critical';
    if (BADGE_INFO.indexOf(v) >= 0) return 'b-info';
    if (BADGE_WARNING.indexOf(v) >= 0) return 'b-warning';
    if (v === 'req in progress') return 'b-req';
    return 'b-neutral';
  }

  function pickTitle(rec, U, field) {
    var v;
    if (field) {
      v = U.getField(rec, field);
      if (!U.isBlank(v)) return textOf(v);
    }
    for (var i = 0; i < TITLE_FALLBACKS.length; i++) {
      v = U.getField(rec, TITLE_FALLBACKS[i]);
      if (!U.isBlank(v)) return textOf(v);
    }
    return '(untitled)';
  }

  function effectiveLimit(cfg, U) {
    var raw = cfg.limit;
    if (raw === undefined || raw === null || raw === '') {
      raw = (cfg.query && cfg.query.limit !== undefined && cfg.query.limit !== null) ? cfg.query.limit : DEFAULT_LIMIT;
    }
    var n = U.toNumber(raw);
    if (n === null || isNaN(n) || n < 0) return DEFAULT_LIMIT;
    return Math.floor(n); // 0 means no limit
  }

  function formatAmount(v, fmt, U) {
    var n = U.toNumber(v);
    if (n === null || isNaN(n)) return '';
    return fmt === 'number' ? U.fmtNum(n) : U.fmtMoney(n);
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

  /* Name of the first URL param that a where clause requires (op "param" or "in_param" with
     "optional": false) and that is not set; null when every required param is present. */
  var NO_PARAM_TEXT = 'No title selected. Pick one in the box above.';
  function missingRequiredParam(query, params) {
    var where = Array.isArray(query) ? query : ((query && Array.isArray(query.where)) ? query.where : []);
    params = params || {};
    for (var i = 0; i < where.length; i++) {
      var w = where[i];
      if (!w || typeof w !== 'object' || w.optional !== false || (w.op !== 'param' && w.op !== 'in_param')) continue;
      var name = w.param || w.field;
      var v = params[name];
      if (v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length)) return String(name);
    }
    return null;
  }
  function noParamText(cfg) {
    var t = cfg && cfg.no_param_text;
    return (typeof t === 'string' && t.trim() !== '') ? t : NO_PARAM_TEXT;
  }

  /* Status of the record's date against the record's own as-of date (events carry one each). */
  function statusOf(rec, o) {
    var v = o.U.getField(rec, o.dateField);
    if (o.U.isBlank(v) || !o.U.parseISO(v)) return 'none';
    var st;
    try { st = o.U.dateStatus(v, recAsOf(rec, o.dataset)) || 'none'; } catch (e) { st = 'none'; }
    if (rec.ann_not_overdue === 'Yes' && (st === 'overdue' || st === 'confirm')) st = 'resolved';
    return st;
  }

  /* Save one change to the record's note: add or remove its date in a list field (done_dates, not_overdue_dates). */
  function toggleDate(rec, field, on) {
    var key = rec.annotation_key;
    if (!key || !rec.date) { if (SAM.toast) SAM.toast('This item has no title to attach the change to.', true); return; }
    var prev = SAM.annotation(key) || {};
    var val = {};
    Object.keys(prev).forEach(function (k) { val[k] = prev[k]; });
    var list = Array.isArray(prev[field]) ? prev[field].slice() : [];
    var i = list.indexOf(rec.date);
    if (on && i < 0) list.push(rec.date);
    if (!on && i >= 0) list.splice(i, 1);
    val[field] = list.length ? list : null;
    var wire = {}; wire[field] = list.length ? list : null;
    SAM.saveAnnotation(key, val, wire);
  }

  // ------------------------------------------------------------------ one row
  function buildItem(rec, o) {
    var U = o.U, el = o.el;
    var title = pickTitle(rec, U, o.titleField);
    var dateVal = U.getField(rec, o.dateField);
    var hasDate = !U.isBlank(dateVal) && !!U.parseISO(dateVal);
    var iso = hasDate ? dateVal : null;
    var st = hasDate ? statusOf(rec, o) : 'none';
    var handled = rec.ann_handled === 'Yes';

    // left: date, countdown, status chip
    var when = el('div', { class: 'when' });
    if (hasDate) {
      when.appendChild(el('b', { text: U.fmtDate(iso) }));
      var meta = el('div', { class: 'list-meta' });
      meta.appendChild(el('span', { text: U.countdown(iso) }));
      if (o.showStatus && st !== 'later' && st !== 'none') {
        meta.appendChild(el('span', { class: 'datecell' }, [el('span', { class: 'st ' + st, text: CHIP_LABEL[st] || st })]));
      }
      when.appendChild(meta);
    } else {
      when.appendChild(el('span', { class: 'muted', text: 'no date' }));
    }

    // middle: title, badge, sub line
    var what = el('div', { class: 'what' });
    what.appendChild(el('b', { text: title }));
    var badgeText = '';
    if (o.badgeField) {
      var bv = U.getField(rec, o.badgeField);
      if (!U.isBlank(bv)) {
        badgeText = textOf(bv);
        if (badgeText) what.appendChild(el('span', { class: 'badge list-badge ' + badgeClass(badgeText, o.badgeMap), text: badgeText }));
      }
    }
    if (handled) what.appendChild(el('span', { class: 'badge list-badge b-neutral', text: 'handled' }));

    var subParts = [];
    o.subFields.forEach(function (f) {
      var v = U.getField(rec, f);
      if (U.isBlank(v)) return;
      var s = textOf(v);
      if (s) subParts.push(s);
    });
    var noteFull = '';
    if (!U.isBlank(rec.ann_next_action)) noteFull = textOf(rec.ann_next_action);
    else if (!U.isBlank(rec.ann_note)) noteFull = textOf(rec.ann_note);
    noteFull = noteFull.replace(/\s+/g, ' ').trim();
    if (subParts.length || noteFull) {
      var sub = el('div', { class: 'sub' });
      if (subParts.length) sub.appendChild(document.createTextNode(subParts.join(SEP)));
      if (noteFull) {
        if (subParts.length) sub.appendChild(document.createTextNode(SEP));
        sub.appendChild(el('span', { class: 'list-note', text: 'Note: ' + truncate(noteFull, NOTE_MAX) }));
      }
      what.appendChild(sub);
    }

    // right: amount
    var amtText = formatAmount(U.getField(rec, o.amountField), o.amountFormat, U);
    var amt = el('div', { class: 'amt', text: amtText });

    var item = el('div', { class: 'item' + (handled ? ' list-handled' : ''), tabindex: 0, role: 'listitem' }, [when, what, amt]);

    // per-item actions: Clear (or Restore) and Not overdue (or Undo)
    if (o.actions && rec.annotation_key && hasDate) {
      var acts = el('div', { class: 'list-acts' });
      function act(label, title, fn) {
        return el('button', { type: 'button', class: 'btn small', text: label, title: title, onclick: function (e) { e.stopPropagation(); fn(); },
          onkeydown: function (e) { e.stopPropagation(); } });
      }
      if (handled) {
        if ((rec.ann_confirmed_through && iso <= rec.ann_confirmed_through) && !((SAM.annotation(rec.annotation_key) || {}).done_dates || []).length) {
          acts.appendChild(el('span', { class: 'muted', text: 'cleared by "Confirmed through" in the notes' }));
        } else {
          acts.appendChild(act('Restore', 'Put this item back in the queue', function () { toggleDate(rec, 'done_dates', false); }));
        }
      } else {
        acts.appendChild(act('Clear', 'Remove this item from the queue (kept in your notes; Show cleared brings it back)', function () { toggleDate(rec, 'done_dates', true); }));
        if (st === 'overdue' || st === 'confirm') {
          acts.appendChild(act('Not overdue', 'Keep it listed but drop the overdue flag (for example, the date was extended)', function () { toggleDate(rec, 'not_overdue_dates', true); }));
        } else if (st === 'resolved') {
          acts.appendChild(act('Undo', 'Flag it as overdue again', function () { toggleDate(rec, 'not_overdue_dates', false); }));
        }
      }
      what.appendChild(acts);
    }

    var open = function () {
      var fn = typeof o.ctx.openRecord === 'function' ? o.ctx.openRecord : SAM.openRecord;
      if (typeof fn !== 'function') return;
      try { fn(rec, { dataset: o.dataset, asOf: recAsOf(rec, o.dataset) }); }
      catch (e) { if (typeof SAM.toast === 'function') SAM.toast('Could not open record: ' + e.message, true); }
    };
    item.addEventListener('click', open);
    item.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); }
    });

    U.bindTip(item, function () {
      var lines = [];
      if (hasDate) {
        var full = U.fmtDate(iso, true) + ' (' + U.countdown(iso) + ')';
        if (st !== 'later' && st !== 'none' && U.STATUS_LABEL[st]) full += ', ' + U.STATUS_LABEL[st];
        lines.push(full);
      } else {
        lines.push('No date');
      }
      if (subParts.length) lines.push(subParts.join(SEP));
      if (badgeText) lines.push(o.badgeField + ': ' + badgeText);
      if (amtText) lines.push(amtText);
      if (noteFull) lines.push('Note: ' + noteFull);
      if (handled) lines.push('Handled: confirmed by you');
      lines.push('Click or press Enter to open details');
      return { title: title, lines: lines };
    });

    return item;
  }

  // ------------------------------------------------------------------ render
  function render(body, cfg, ctx) {
    var U = SAM.util;
    if (!U || !U.el) { body.textContent = 'List widget: SAM.util is not loaded.'; return; }
    var el = U.el;
    ensureStyle();
    cfg = cfg || {};
    ctx = ctx || {};

    var dataset = cfg.dataset;
    if (!dataset) {
      body.appendChild(el('div', { class: 'empty', text: 'No dataset set. Edit this widget and add "dataset" (for example "events").' }));
      return;
    }

    if (missingRequiredParam(cfg.query, ctx.params)) {
      body.appendChild(el('div', { class: 'empty', text: noParamText(cfg) }));
      return;
    }

    var records = [];
    try { records = SAM.query(dataset, cfg.query, ctx, { noLimit: true }); }
    catch (e) {
      var why = (e && e.message) ? e.message : String(e);
      body.appendChild(el('div', { class: 'werror', text: 'List query failed: ' + why + '. Check the "query" of this widget.' }));
      return;
    }
    if (!Array.isArray(records)) records = [];
    records = records.filter(function (r) { return r && typeof r === 'object'; });

    var hideHandled = cfg.hide_handled !== false;
    var showStatus = cfg.show_status !== false;
    var groupBy = cfg.group_by_status === true;
    var titleField = fieldName(cfg.title_field, null);
    var dateField = fieldName(cfg.date_field, 'date');
    var amountField = fieldName(cfg.amount_field, 'amount');
    var amountFormat = cfg.amount_format === 'number' ? 'number' : 'money';
    var subFields = (cfg.sub_fields === undefined || cfg.sub_fields === null) ? ['vendor', 'type'] : toList(cfg.sub_fields);
    var badgeField = fieldName(cfg.badge_field, null);
    var limit = effectiveLimit(cfg, U);

    var hiddenHandled = 0;
    var wid = cfg.id || cfg.title || 'list';
    var actions = cfg.actions === true;
    if (actions && shownCleared[wid]) hideHandled = false;
    if (hideHandled) {
      records = records.filter(function (r) {
        if (r.ann_handled === 'Yes') { hiddenHandled += 1; return false; }
        return true;
      });
    }
    var total = records.length;
    var shown = limit > 0 ? records.slice(0, limit) : records;

    if (!shown.length) {
      var msg = cfg.empty_text || 'Nothing in the queue.';
      if (hiddenHandled) msg += ' ' + hiddenHandled + ' handled item' + (hiddenHandled === 1 ? '' : 's') + ' hidden.';
      body.appendChild(el('div', { class: 'empty', text: msg }));
      return;
    }

    var o = {
      U: U, el: el, cfg: cfg, ctx: ctx, dataset: dataset, showStatus: showStatus,
      titleField: titleField, dateField: dateField, amountField: amountField, amountFormat: amountFormat, actions: actions,
      subFields: subFields, badgeField: badgeField, badgeMap: cfg.badge_map
    };

    var list = el('div', { class: 'items list-items', role: 'list' });
    if (groupBy) {
      var groups = {};
      shown.forEach(function (r) {
        var st = statusOf(r, o);
        if (!groups[st]) groups[st] = [];
        groups[st].push(r);
      });
      STATUS_ORDER.forEach(function (st) {
        var g = groups[st];
        if (!g || !g.length) return;
        // st-<status> lets the pixel style draw its sprite; there the count gets its own (muted) span
        var grpText = (GROUP_LABEL[st] || st) + ' (' + g.length + ')';
        list.appendChild(SAM.style && SAM.style.isPixel()
          ? el('div', { class: 'list-grp st-' + st }, [el('span', { text: GROUP_LABEL[st] || st }), el('span', { class: 'list-grp-n', text: ' (' + g.length + ')' })])
          : el('div', { class: 'list-grp st-' + st, text: grpText }));
        g.forEach(function (r) { list.appendChild(buildItem(r, o)); });
      });
    } else {
      shown.forEach(function (r) { list.appendChild(buildItem(r, o)); });
    }
    body.appendChild(list);

    var footParts = [];
    if (total > shown.length) footParts.push('Showing ' + shown.length + ' of ' + total + '.' + (cfg.more_text ? ' ' + cfg.more_text : ''));
    if (hiddenHandled && !actions) footParts.push(hiddenHandled + ' handled item' + (hiddenHandled === 1 ? '' : 's') + ' hidden.');
    var nCleared = records.filter(function (r) { return r.ann_handled === 'Yes'; }).length + hiddenHandled;
    var foot = el('div', { class: 'list-foot', text: footParts.join(' ') });
    if (actions && (nCleared || shownCleared[wid])) {
      foot.appendChild(el('button', { type: 'button', class: 'btn small', style: { marginLeft: '8px' },
        text: shownCleared[wid] ? 'Hide cleared' : 'Show cleared (' + nCleared + ')',
        onclick: function () { shownCleared[wid] = !shownCleared[wid]; U.clear(body); render(body, cfg, ctx); } }));
    }
    if (foot.childNodes.length) body.appendChild(foot);
  }

  // ------------------------------------------------------------------ registration
  var HELP = [
    'List widget fields:',
    '"dataset": records to list (required, for example "events").',
    '"query": {where, any, sort, limit, derive} applied through SAM.query; sort by your date field for a queue.',
    '"title_field": field for the bold title (default: first non-blank of label, name, title, Title).',
    '"sub_fields": fields joined with a middle dot on the detail line (default ["vendor", "type"]; use [] for none).',
    '"date_field": date shown on the left (default "date").',
    '"amount_field": value shown on the right (default "amount").',
    '"amount_format": "money" (default) or "number".',
    '"badge_field": optional field shown as a colored badge after the title. Colors follow the table widget: yes, executed, in effect, open, validated, active, on track, done, ok are good; no, expired, not renewing, candidate, closed, none, n/a are neutral; conflicting, missed, error, blocked, failed are critical; quoted, proposed, unknown, pending, draft are info; at risk, waiting on vendor, waiting on stakeholder, expiring are warning; anything else is neutral.',
    '"badge_map": optional {"value": "good|warning|serious|critical|neutral|info|req"} to force the badge color for specific values (req in progress is violet, b-req, by default).',
    '"limit": max rows (default 15; 0 shows all; falls back to query.limit when set).',
    '"hide_handled": hide records with ann_handled = "Yes" (default true; when false they render muted with a "handled" badge).',
    '"actions": true adds Clear (hide the item; saved in the title\'s notes as done_dates) and Not overdue (keep it listed without the overdue flag; saved as not_overdue_dates) to each item, with Restore, Undo and a Show cleared toggle.',
    '"show_status": status chip next to the date, computed with the as_of of the record itself when it has one, else the source as-of date (default true).',
    '"group_by_status": insert muted headers per status in the order confirm, overdue, today, soon, near, later, none (default false).',
    '"empty_text": message when nothing matches (default "Nothing in the queue.").',
    '"no_param_text": message when a where clause with op "param" or "in_param" and "optional": false names a URL param that is not set (default "No title selected. Pick one in the box above.").',
    'Records carrying ann_next_action or ann_note show it on the detail line as "Note: ..." (truncated to 140 characters). Click or Enter opens the record drawer.'
  ].join('\n');

  var IMPL = {
    label: 'Action queue list',
    description: 'Compact list of dated records: date and status, title and details, amount. Click a row to open it.',
    help: HELP,
    defaults: {
      title: 'Action queue',
      width: 6,
      dataset: 'events',
      query: { sort: [{ field: 'date', dir: 'asc' }] },
      title_field: 'label',
      sub_fields: ['vendor', 'type'],
      date_field: 'date',
      amount_field: 'amount',
      amount_format: 'money',
      limit: 15,
      hide_handled: true,
      show_status: true,
      group_by_status: false,
      empty_text: 'Nothing in the queue.'
    },
    tableView: false,
    render: render
  };

  function register() {
    var S = window.SAM;
    if (!S || !S.widgets || typeof S.widgets.register !== 'function') return false;
    S.widgets.register(TYPE, IMPL);
    return true;
  }

  if (!register()) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
    else setTimeout(register, 0);
  }
})();
