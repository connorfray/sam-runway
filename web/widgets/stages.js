/* SAM Runway widget: stages.
   An ordered pipeline strip (time windows, workflow states): one card per stage with the count, an optional
   money sum, a thin bar for the stage's share of the largest count, and a marker in words on the stage that
   holds the most records (where work piles up). Cards wrap on narrow widths, are focusable, carry tooltips,
   use the shared chart click (SAM.chartClick), and the Table button swaps the strip for a table.
   Plain browser JavaScript (ES2015 level), no build step. */
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;
  var SVGNS = 'http://www.w3.org/2000/svg';

  var MAX_STAGES = 10;
  var COLOR_CLASS = /^(c[1-8]|cother|s-(good|warning|serious|critical|neutral|req))$/;
  // status classes always ship with a glyph and a word, so the color is never the only cue
  var STATUS = {
    's-good': { word: 'Good', glyph: '\u2713', badge: 'b-good' },
    's-warning': { word: 'Warning', glyph: '\u25B3', badge: 'b-warning' },
    's-serious': { word: 'Serious', glyph: '\u25B2', badge: 'b-serious' },
    's-critical': { word: 'Critical', glyph: '!', badge: 'b-critical' },
    's-neutral': { word: '', glyph: '\u25CB', badge: 'b-neutral' },
    's-req': { word: 'In approval', glyph: '\u21BB', badge: 'b-req' }
  };
  // grid sizing (must match the CSS below): smallest card width and the gap that holds the chevron
  var LAYOUT = { normal: { min: 112, gap: 20 }, compact: { min: 96, gap: 18 } };
  var MAX_CARD = 320;
  var BLANK_KEY = '\u0000blank';

  // Styles only this widget needs. Fill colors come from the shared classes (c1..c8, cother, s-*).
  var CSS =
    '.stages-card.is-active { outline: 3px solid var(--accent, var(--series-1)); outline-offset: 1px; }\n' +
    '.stages-card.is-dim { opacity: 0.55; }\n' +
    '.stages-filterbar { display: flex; align-items: center; gap: 10px; margin-top: 10px; font-size: 12.5px; }\n' +
    '.stages-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(112px, 1fr)); column-gap: 20px; row-gap: 10px; }\n' +
    '.stages-w.compact .stages-row { grid-template-columns: repeat(auto-fit, minmax(96px, 1fr)); column-gap: 18px; row-gap: 8px; }\n' +
    '.stages-item { position: relative; display: flex; min-width: 0; }\n' +
    '.stages-chev { position: absolute; left: -17px; top: 50%; width: 14px; height: 14px; margin-top: -7px; color: var(--text-muted); pointer-events: none; }\n' +
    '.stages-w.compact .stages-chev { left: -16px; }\n' +
    '.stages-chev svg { display: block; width: 14px; height: 14px; }\n' +
    '.stages-item:first-child .stages-chev, .stages-item.stages-rowstart .stages-chev { display: none; }\n' +
    '.stages-card { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; padding: 9px 11px 10px; border: 1px solid var(--ring); border-radius: 10px; background: var(--surface-1); color: var(--text-primary); }\n' +
    '.stages-w.clickable .stages-card { cursor: pointer; }\n' +
    '.stages-card:hover { background: var(--surface-2); }\n' +
    '.stages-card:focus { outline: none; }\n' +
    '.stages-card:focus-visible { outline: 2px solid var(--focus); outline-offset: 1px; background: var(--surface-2); }\n' +
    '.stages-card.is-max { border-color: var(--text-secondary); box-shadow: inset 0 0 0 1px var(--text-secondary); }\n' +
    '.stages-head { display: flex; align-items: baseline; gap: 5px; min-width: 0; font-size: 12px; line-height: 1.3; font-weight: 600; color: var(--text-secondary); }\n' +
    '.stages-icon { flex: none; color: var(--text-primary); font-weight: 400; }\n' +
    // a very long label wraps to three lines at most; the full text is in the tooltip, the aria-label and the table view
    '.stages-label { min-width: 0; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; }\n' +
    '.stages-fig { display: flex; align-items: baseline; flex-wrap: wrap; gap: 0 5px; margin-top: 2px; }\n' +
    '.stages-count { font-size: 24px; font-weight: 650; line-height: 1.1; letter-spacing: -0.015em; color: var(--text-primary); font-variant-numeric: normal; }\n' +
    '.stages-unit { font-size: 11.5px; color: var(--text-secondary); }\n' +
    '.stages-sum { font-size: 12px; line-height: 1.3; color: var(--text-secondary); }\n' +
    '.stages-sum.none { color: var(--text-muted); }\n' +
    '.stages-track { height: 6px; margin-top: 5px; background: var(--grid); border-radius: 0 3px 3px 0; overflow: hidden; }\n' +
    '.stages-fill { height: 100%; border-radius: 0 3px 3px 0; }\n' +
    '.stages-flags { display: flex; flex-wrap: wrap; gap: 4px; margin-top: auto; padding-top: 6px; }\n' +
    '.stages-badge { display: inline-flex; align-items: center; gap: 4px; padding: 0 7px; border-radius: 10px; font-size: 11px; line-height: 1.6; border: 1px solid var(--ring); color: var(--text-secondary); white-space: nowrap; }\n' +
    '.stages-glyph { font-weight: 700; }\n' +
    '.stages-max { display: inline-flex; align-items: center; padding: 0 7px; border-radius: 10px; font-size: 11px; line-height: 1.6; font-weight: 600; border: 1px solid var(--text-secondary); color: var(--text-primary); white-space: nowrap; }\n' +
    '.stages-note { margin-top: 8px; font-size: 11.5px; color: var(--text-secondary); }\n' +
    '.stages-w.compact .stages-card { padding: 6px 8px 7px; gap: 2px; border-radius: 8px; }\n' +
    '.stages-w.compact .stages-count { font-size: 20px; }\n' +
    '.stages-w.compact .stages-head { font-size: 11.5px; }\n' +
    '.stages-w.compact .stages-flags { padding-top: 4px; }\n' +
    '.stages-table tfoot td { font-weight: 600; border-top: 1px solid var(--baseline); }\n' +
    '.stages-table th.right { text-align: right; }\n' +
    '.stages-table .sw { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 7px; vertical-align: -1px; }\n' +
    ':root[data-style="pixel"] .stages-badge .stages-glyph { display: none; }\n' +
    ':root[data-style="pixel"] .stages-count { font-family: var(--px-font); font-weight: 400; font-synthesis: none; font-kerning: none; letter-spacing: 0; font-size: 20px; line-height: 26px; }\n' +
    ':root[data-style="pixel"]:not([data-px-crisp="off"]) .stages-count { filter: url(#px-crisp); }\n' +
    '@media (forced-colors: active) { .stages-fill, .stages-table .sw { forced-color-adjust: none; } .stages-card.is-max { outline: 2px solid CanvasText; } }\n';
  if (document.head && !document.getElementById('stages-widget-style')) {
    document.head.appendChild(el('style', { id: 'stages-widget-style', text: CSS }));
  }

  // ------------------------------------------------------------------ helpers
  var hasOwn = Object.prototype.hasOwnProperty;

  function emptyMsg(body, msg) { body.appendChild(el('div', { class: 'empty', text: msg })); }

  function validColor(c) { return typeof c === 'string' && COLOR_CLASS.test(c) ? c : null; }

  // the value a record (or a stage) is matched on: trimmed text, arrays joined like SAM.aggregate, blanks as one key
  function normKey(v) {
    if (Array.isArray(v)) v = v.filter(function (x) { return !U.isBlank(x); }).join(', ');
    if (U.isBlank(v)) return BLANK_KEY;
    var s = String(v).trim();
    return s === '' ? BLANK_KEY : s;
  }

  function unitWords(cfg) {
    var cl = cfg.count_label;
    if (Array.isArray(cl) && cl.length >= 2 && !U.isBlank(cl[0]) && !U.isBlank(cl[1])) return [String(cl[0]), String(cl[1])];
    if (typeof cl === 'string' && cl.trim()) {
      var p = cl.trim();
      return [/[^siu]s$/i.test(p) ? p.slice(0, -1) : p, p];
    }
    return ['title', 'titles'];
  }

  function capitalize(s) { s = String(s || ''); return s.charAt(0).toUpperCase() + s.slice(1); }

  // whole percents in the middle of the range, one decimal near 0 and 100 (always printed with its decimal)
  function pctText(p) {
    if (p === null || p === undefined || isNaN(p)) return '';
    if (p >= 100) return '100%';
    if (p <= 0) return '0%';
    if (p < 0.05) return '<0.1%';
    var r = Math.round(p * 10) / 10;
    if (r < 10 || r > 90) return (r >= 100 ? '99.9' : r.toFixed(1)) + '%';
    return Math.round(p) + '%';
  }

  function listText(names, max) {
    var s = names.slice(0, max).join(', ');
    if (names.length > max) s += ' and ' + (names.length - max) + ' more';
    return s;
  }

  function chevron() {
    var svg = document.createElementNS(SVGNS, 'svg');
    svg.setAttribute('viewBox', '0 0 14 14');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    var p = document.createElementNS(SVGNS, 'polyline');
    p.setAttribute('points', '5,2.5 9.5,7 5,11.5');
    p.setAttribute('fill', 'none');
    p.setAttribute('stroke', 'currentColor');
    p.setAttribute('stroke-width', '1.6');
    p.setAttribute('stroke-linecap', 'round');
    p.setAttribute('stroke-linejoin', 'round');
    svg.appendChild(p);
    return el('span', { class: 'stages-chev', 'aria-hidden': 'true' }, [svg]);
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

  // ------------------------------------------------------------------ stages from config (or from the data)
  /* Each stage: {values: [raw values], keys: [match keys], label, color, icon, word}. A config entry may be a
     plain value ("Within 30 days") or {"value": ..., "values": [...], "label", "color", "icon", "word"}. */
  function stagesFromConfig(list, blankLabel) {
    var out = [];
    (Array.isArray(list) ? list : []).forEach(function (s) {
      if (s === undefined) return;
      if (s === null || typeof s !== 'object' || Array.isArray(s)) s = { value: s };
      var vals = [];
      if (Array.isArray(s.values)) vals = vals.concat(s.values);
      if (Array.isArray(s.value)) vals = vals.concat(s.value);
      else if (hasOwn.call(s, 'value')) vals.push(s.value);
      if (!vals.length && !U.isBlank(s.label)) vals.push(s.label);
      if (!vals.length) return;
      var label = !U.isBlank(s.label) ? U.text(s.label)
        : vals.map(function (v) { return U.isBlank(v) ? blankLabel : U.text(v); }).join(', ');
      out.push({
        values: vals,
        keys: vals.map(normKey),
        label: label,
        color: validColor(s.color),
        icon: (typeof s.icon === 'string' || typeof s.icon === 'number') ? U.text(s.icon).trim() : '',
        word: (typeof s.word === 'string' || typeof s.word === 'number') && U.text(s.word).trim() ? U.text(s.word).trim() : null
      });
    });
    return out;
  }

  // no "stages" in the config: one stage per distinct value, in value order, blanks last
  function stagesFromData(records, field, blankLabel) {
    var seen = Object.create(null), keys = [], hasBlank = false;
    records.forEach(function (r) {
      var k = normKey(U.getField(r, field));
      if (k === BLANK_KEY) { hasBlank = true; return; }
      if (!(k in seen)) { seen[k] = 1; keys.push(k); }
    });
    keys.sort(function (a, b) { return U.cmpVals(a, b); });
    var out = keys.map(function (k) { return { values: [k], keys: [k], label: k, color: null, icon: '', word: null }; });
    if (hasBlank) out.push({ values: [null], keys: [BLANK_KEY], label: blankLabel, color: null, icon: '', word: null });
    return out;
  }

  /* Stages without a color use the first series color. Every bar shows the same measure (the count) and every card
     carries its label, so a hue per stage would only repeat the label (and run out of validated hues past eight).
     Color is set per stage in the config only when it means something (status for urgency, a series to group). */
  function assignColors(stages) {
    stages.forEach(function (s) { if (!s.color) s.color = 'c1'; });
  }

  // ------------------------------------------------------------------ render
  function render(body, cfg, ctx) {
    cfg = cfg || {};
    ctx = ctx || {};
    try {
      renderInner(body, cfg, ctx);
    } catch (e) {
      U.clear(body);
      emptyMsg(body, 'Could not draw this strip: ' + (e && e.message ? e.message : String(e)));
      if (window.console) console.error('stages widget', e);
    }
  }

  function renderInner(body, cfg, ctx) {
    if (!cfg.dataset) { emptyMsg(body, 'Set "dataset" and "field" in this widget\'s config.'); return; }
    if (!cfg.field) { emptyMsg(body, 'Set "field" (the field that holds each record\'s stage) in this widget\'s config.'); return; }
    if (missingRequiredParam(cfg.query, ctx.params)) { emptyMsg(body, noParamText(cfg)); return; }

    var emptyText = (typeof cfg.empty_text === 'string' && cfg.empty_text.trim()) ? cfg.empty_text : 'No records match.';
    var records = SAM.query(cfg.dataset, cfg.query, ctx);
    records = Array.isArray(records) ? records.filter(function (r) { return r !== null && typeof r === 'object'; }) : [];
    if (!records.length) { emptyMsg(body, emptyText); return; }

    var blankLabel = (typeof cfg.blank_label === 'string' && cfg.blank_label !== '') ? cfg.blank_label : '(blank)';
    var showOther = cfg.show_other === true;
    var compact = cfg.compact === true;
    var units = unitWords(cfg);
    var sumField = U.isBlank(cfg.sum_field) ? null : String(cfg.sum_field);
    var sumFmt = cfg.sum_format === 'number' ? 'number' : 'money';
    var sumLabel = !U.isBlank(cfg.sum_label) ? U.text(cfg.sum_label) : (sumField || '');
    var click = (cfg.click === undefined || cfg.click === null) ? 'records' : cfg.click;
    var clickable = click !== 'none' && click !== false;

    // ---- stages: from config (at most 10; later entries count as unlisted), else from the data
    var stages = stagesFromConfig(cfg.stages, blankLabel);
    if (!stages.length) stages = stagesFromData(records, cfg.field, blankLabel);
    stages = stages.slice(0, MAX_STAGES);
    assignColors(stages);

    var keyToStage = Object.create(null);
    stages.forEach(function (st, i) {
      st.keys.forEach(function (k) { if (!(k in keyToStage)) keyToStage[k] = i; });
      st.records = []; st.sum = 0; st.withVal = 0; st.isOther = false;
    });
    var other = { values: [], keys: [], label: (typeof cfg.other_label === 'string' && cfg.other_label.trim()) ? cfg.other_label : 'Other',
      color: 'cother', icon: '', word: null, records: [], sum: 0, withVal: 0, isOther: true, members: [] };
    var otherSeen = Object.create(null);
    var excluded = 0;
    records.forEach(function (r) {
      var k = normKey(U.getField(r, cfg.field));
      var st = (k in keyToStage) ? stages[keyToStage[k]] : (showOther ? other : null);
      if (!st) { excluded++; return; }
      st.records.push(r);
      if (st === other && !(k in otherSeen)) { otherSeen[k] = 1; other.members.push(k === BLANK_KEY ? blankLabel : k); }
      if (sumField) {
        var n = U.toNumber(U.getField(r, sumField));
        if (n !== null && !isNaN(n) && isFinite(n)) { st.sum += n; st.withVal++; }
      }
    });
    if (showOther && other.records.length) stages.push(other);

    var total = 0, maxCount = 0, sumTotal = 0, withValTotal = 0;
    stages.forEach(function (st) {
      var c = st.records.length;
      total += c;
      if (c > maxCount) maxCount = c;
      sumTotal += st.sum;
      withValTotal += st.withVal;
    });
    /* The busiest stage gets a marker in words. Ties all get it ("Tied for most"); when every stage ties
       there is no bottleneck to point at, so nothing is marked. */
    var atMax = stages.filter(function (st) { return st.records.length === maxCount; }).length;
    var markMax = cfg.highlight_max !== false && stages.length >= 2 && maxCount > 0 && atMax < stages.length;
    var maxText = atMax > 1 ? 'Tied for most' : 'Most ' + units[1];
    var maxTip = atMax > 1 ? 'Tied for most ' + units[1] + ' (' + atMax + ' stages)' : 'Most ' + units[1];
    stages.forEach(function (st) {
      st.count = st.records.length;
      st.share = total > 0 ? st.count / total * 100 : 0;
      st.isMax = markMax && st.count === maxCount;
      var status = STATUS[st.color];
      st.statusWord = st.word !== null ? st.word : (status ? status.word : '');
      st.badge = status ? status.badge : 'b-neutral';
      st.glyph = status ? status.glyph : '';
    });

    function fmtSum(v, compactNum) {
      if (sumFmt === 'money') return U.fmtMoney(v, compactNum);
      return U.fmtNum(v, compactNum);
    }
    function countWord(n) { return n === 1 ? units[0] : units[1]; }
    function sumText(st, compactNum) {
      if (st.withVal) return fmtSum(st.sum, compactNum);
      return st.count ? 'no amount' : fmtSum(0, compactNum);
    }
    function tipFor(st) {
      var lines = [U.fmtNum(st.count) + ' ' + countWord(st.count) + (total > 0 ? ', ' + pctText(st.share) + ' of ' + U.fmtNum(total) : '')];
      if (sumField) {
        var s = (sumLabel ? sumLabel + ': ' : '') + sumText(st, false);
        if (st.withVal && st.withVal < st.count) s += ' (' + st.withVal + ' of ' + st.count + ' with a value)';
        lines.push(s);
      }
      if (st.statusWord) lines.push(st.statusWord);
      if (st.isMax) lines.push(maxTip);
      if (st.isOther && st.members.length) lines.push('Values: ' + listText(st.members, 5));
      return { title: st.label, lines: lines };
    }
    // a stage click that sets a view filter: the chosen stage is marked, clicking it again (or "Show all titles") clears it
    var filterId = (click && typeof click === 'object' && click.filter) ? click.filter : null;
    var activeVal = filterId ? (ctx.filters || {})[filterId] : null;
    if (U.isBlank(activeVal)) activeVal = null;
    function isActive(st) { return activeVal !== null && !st.isOther && st.values.length === 1 && String(st.values[0]) === String(activeVal); }
    function clearFilter() { if (filterId && typeof ctx.setFilter === 'function') ctx.setFilter(filterId, ''); }
    function onClick(st) {
      if (!clickable) return;
      if (isActive(st)) { clearFilter(); return; }
      var single = !st.isOther && st.values.length === 1;
      SAM.chartClick(click, single ? st.values[0] : st.label, st.records, ctx, {
        title: (cfg.title ? cfg.title + ': ' : '') + st.label,
        dataset: cfg.dataset, columns: cfg.columns,
        isOther: !single,
        isBlank: single && U.isBlank(st.values[0])
      });
    }

    // ---- cards
    var wrap = el('div', { class: 'stages-w' + (compact ? ' compact' : '') + (clickable ? ' clickable' : '') });
    var row = el('div', { class: 'stages-row', role: 'list', 'aria-label': cfg.title || 'Stages' });
    var items = [];
    stages.forEach(function (st) {
      var tip = tipFor(st);
      var head = el('div', { class: 'stages-head' }, [
        st.icon ? el('span', { class: 'stages-icon', 'aria-hidden': 'true', text: st.icon }) : null,
        el('span', { class: 'stages-label', text: st.label })
      ]);
      var fig = el('div', { class: 'stages-fig' }, [
        el('span', { class: 'stages-count', text: U.fmtNum(st.count) }),
        el('span', { class: 'stages-unit', text: countWord(st.count) })
      ]);
      var sum = sumField ? el('div', { class: 'stages-sum' + (st.withVal ? '' : ' none'), text: sumText(st, true) }) : null;
      var fill = el('div', { class: 'stages-fill ' + st.color });
      var pct = maxCount > 0 ? st.count / maxCount * 100 : 0;
      fill.style.width = pct.toFixed(2) + '%';
      if (st.count > 0) fill.style.minWidth = '2px';
      var track = el('div', { class: 'stages-track', 'aria-hidden': 'true' }, [fill]);
      var flags = [];
      if (st.statusWord) {
        flags.push(el('span', { class: 'badge stages-badge ' + st.badge }, [
          st.glyph ? el('span', { class: 'stages-glyph', 'aria-hidden': 'true', text: st.glyph }) : null,
          st.statusWord
        ]));
      }
      if (st.isMax) flags.push(el('span', { class: 'stages-max', text: maxText }));
      var card = el('div', {
        class: 'stages-card' + (st.isMax ? ' is-max' : '') + (isActive(st) ? ' is-active' : '') + (activeVal !== null && !isActive(st) ? ' is-dim' : ''),
        'aria-pressed': filterId ? (isActive(st) ? 'true' : 'false') : null,
        tabindex: 0,
        role: clickable ? 'button' : 'group',
        'aria-label': tip.title + ', ' + tip.lines.join(', ')
      }, [head, fig, sum, track, flags.length ? el('div', { class: 'stages-flags' }, flags) : null]);
      if (clickable) {
        card.addEventListener('click', function () { onClick(st); });
        card.addEventListener('keydown', function (e) {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onClick(st); }
        });
      }
      U.bindTip(card, function () { return tipFor(st); });
      var item = el('div', { class: 'stages-item', role: 'listitem' }, [chevron(), card]);
      items.push(item);
      row.appendChild(item);
    });
    wrap.appendChild(row);

    if (filterId) {
      var bar = el('div', { class: 'stages-filterbar' });
      if (activeVal !== null) {
        var lbl = (stages.filter(isActive)[0] || {}).label || activeVal;
        bar.appendChild(el('span', { text: 'Showing ' + lbl + ' only in the tables below. ' }));
        bar.appendChild(el('button', { type: 'button', class: 'btn small primary', text: 'Show all titles', onclick: clearFilter }));
      } else {
        bar.appendChild(el('span', { class: 'muted', text: 'Select a window to narrow the tables below; select it again to show all titles.' }));
      }
      wrap.appendChild(bar);
    }

    if (excluded > 0) {
      wrap.appendChild(el('div', { class: 'stages-note', text: U.fmtNum(excluded) + ' ' + countWord(excluded) + ' outside these stages ' + (excluded === 1 ? 'is' : 'are') + ' not shown.' }));
    }

    /* Balanced rows: as many columns as fit (each card at least the minimum width), then spread the stages evenly
       over the rows (9 stages in room for 4 become 3 by 3, not 4, 4 and 1). Chevrons hide at the start of a row.
       Before this runs (or without ResizeObserver) the CSS auto-fit grid is the fallback. */
    var dims = compact ? LAYOUT.compact : LAYOUT.normal;
    var lastWidth = -1;
    function layout() {
      var w = row.clientWidth;
      if (!(w > 0) || w === lastWidth) return;
      lastWidth = w;
      var n = items.length;
      var fit = Math.max(1, Math.floor((w + dims.gap) / (dims.min + dims.gap)));
      var cols = n <= fit ? n : Math.ceil(n / Math.ceil(n / fit));
      row.style.gridTemplateColumns = 'repeat(' + cols + ', minmax(0, ' + MAX_CARD + 'px))';
      items.forEach(function (it, i) { it.classList.toggle('stages-rowstart', i % cols === 0); });
    }
    /* Run layout after the widget is in the page: on the next frame, or after a short timer when frames are paused
       (a background tab). Never inside the ResizeObserver's own delivery, which would log a loop warning. */
    var pending = false;
    function schedule() {
      if (pending) return;
      pending = true;
      var run = function () { if (!pending) return; pending = false; layout(); };
      if (typeof window.requestAnimationFrame === 'function') window.requestAnimationFrame(run);
      setTimeout(run, 80);
    }
    schedule();
    if (typeof window.ResizeObserver === 'function') {
      var ro = new window.ResizeObserver(function () {
        if (!wrap.isConnected) { ro.disconnect(); return; }
        schedule();
      });
      ro.observe(row);
    }

    // ---- table view
    function buildTable() {
      var showWith = !!sumField && stages.some(function (st) { return st.withVal !== st.count; });
      var showNote = stages.some(function (st) { return st.statusWord || st.isMax; });
      var t = el('table', { class: 'data stages-table' });
      var hr = el('tr', {}, [
        el('th', { text: !U.isBlank(cfg.stage_label) ? U.text(cfg.stage_label) : 'Stage' }),
        el('th', { class: 'right', text: capitalize(units[1]) }),
        el('th', { class: 'right', text: 'Share' })
      ]);
      if (sumField) hr.appendChild(el('th', { class: 'right', text: sumLabel }));
      if (showWith) hr.appendChild(el('th', { class: 'right', text: 'With a value' }));
      if (showNote) hr.appendChild(el('th', { text: 'Note' }));
      t.appendChild(el('thead', {}, [hr]));
      var tb = el('tbody');
      var sumCls = sumFmt === 'money' ? 'money' : 'num';
      stages.forEach(function (st) {
        var attrs = { tabindex: clickable ? 0 : null };
        if (clickable) {
          attrs.onclick = function () { onClick(st); };
          attrs.onkeydown = function (e) { if (e.key === 'Enter') { e.preventDefault(); onClick(st); } };
        }
        var tr = el('tr', attrs, [
          el('td', {}, [el('span', { class: 'sw ' + st.color, 'aria-hidden': 'true' }), st.label]),
          el('td', { class: 'num', text: U.fmtNum(st.count) }),
          el('td', { class: 'num', text: total > 0 ? pctText(st.share) : '' })
        ]);
        // an empty stage sums to 0 (as on its card); a stage whose records have no amount stays blank
        if (sumField) tr.appendChild(el('td', { class: sumCls, text: st.withVal ? fmtSum(st.sum, false) : (st.count ? '' : fmtSum(0, false)) }));
        if (showWith) tr.appendChild(el('td', { class: 'num', text: U.fmtNum(st.withVal) }));
        if (showNote) {
          var bits = [];
          if (st.statusWord) bits.push(st.statusWord);
          if (st.isMax) bits.push(maxTip);
          tr.appendChild(el('td', { text: bits.join(', ') }));
        }
        tb.appendChild(tr);
      });
      t.appendChild(tb);
      var fr = el('tr', {}, [
        el('td', { text: 'Total' }),
        el('td', { class: 'num', text: U.fmtNum(total) }),
        el('td', { class: 'num', text: total > 0 ? '100%' : '' })
      ]);
      if (sumField) fr.appendChild(el('td', { class: sumCls, text: withValTotal ? fmtSum(sumTotal, false) : '' }));
      if (showWith) fr.appendChild(el('td', { class: 'num', text: U.fmtNum(withValTotal) }));
      if (showNote) fr.appendChild(el('td', { text: excluded ? U.fmtNum(excluded) + ' outside these stages not shown' : '' }));
      t.appendChild(el('tfoot', {}, [fr]));
      return t;
    }

    var tableBox = el('div', { class: 'tablewrap hidden' }, [buildTable()]);
    var frame = body.parentNode;
    var asTable = !!(frame && frame.classList && frame.classList.contains('as-table'));
    function applyMode() {
      if (asTable) { wrap.classList.add('hidden'); tableBox.classList.remove('hidden'); U.hideTip(); }
      else {
        wrap.classList.remove('hidden'); tableBox.classList.add('hidden');
        lastWidth = -1;
        schedule();
      }
    }
    applyMode();
    body.addEventListener('sam:toggle-table', function () {
      if (frame && frame.classList) asTable = frame.classList.contains('as-table');
      else asTable = !asTable;
      applyMode();
    });

    body.appendChild(wrap);
    body.appendChild(tableBox);
  }

  // ------------------------------------------------------------------ register
  var IMPL = {
    label: 'Stages',
    description: 'An ordered pipeline strip: count and money per stage, with the stage that holds the most records marked.',
    help:
      'stages fields:\n' +
      '"dataset": dataset name (required). "query": the standard query (derive, where, any, sort, limit).\n' +
      '"field": the field that holds each record\'s stage (required, dotted paths allowed).\n' +
      '"stages": [{"value": "Within 30 days", "label": "30 days", "color": "s-critical", "icon": "\u25F7", "word": "Act now"}, ...] in pipeline order, 1 to 10 stages (later entries count as unlisted). "values": ["a", "b"] puts several values in one stage; a plain string is a stage with that value; "value": null matches blank fields. "color": the bar color, a status class (s-good, s-warning, s-serious, s-critical, s-neutral, s-req) when the stage means urgency or health, or c1..c8 / cother; stages without a color use c1 (every bar is the same measure, so one color unless the color means something). Status colors always show a glyph and a word ("word" overrides the default Good, Warning, Serious, Critical, and adds a word to any other stage). "icon": an optional short glyph shown before the label. Without "stages", each distinct value becomes a stage in value order (the first 10; the rest are counted in the note).\n' +
      '"show_other": true adds an "Other" stage for records whose value is not listed (default false: they are left out and counted in a note under the strip). "other_label": its label. "blank_label": label for blank values (a stage with "value": null and no label, a derived stage, an Other value; default "(blank)").\n' +
      '"sum_field": optional field summed per stage (money, shown compact on the card, in full in the tooltip and table). "sum_label": its name in the tooltip and table (default the field name). "sum_format": "money" (default) | "number".\n' +
      '"count_label": the word after each count (default "titles"; the singular drops a final s, or give ["entry", "entries"]).\n' +
      '"highlight_max": true (default) marks the stage with the most records with the words "Most titles" (the count_label) and a stronger outline, so it is not shown by color alone. Stages that tie at the top are each marked "Tied for most"; when every stage ties nothing is marked.\n' +
      '"click": "records" (default: modal listing the stage\'s records, each row opens the record drawer) | {"filter": "filterId"} | {"param": "name"} | {"view": "viewId", "param": "name"} | {"entity": true} | "none". Other, blank and multi-value stages always open the records modal.\n' +
      '"columns": [{"field", "label", "format": "date|money|number|text"}] for the records modal and its CSV (default: the first six fields of the record).\n' +
      '"compact": true for smaller cards. "stage_label": first column header in the table view (default "Stage").\n' +
      '"empty_text": shown when no records match (default "No records match."). "no_param_text": shown when a where clause with op "param" or "in_param" and "optional": false names a URL param that is not set.\n' +
      'Each card shows the label, the count, the sum, and a bar for the stage\'s share of the largest count; cards wrap into even rows on narrow widths. The Table button swaps the strip for a table with count, share, sum and notes.',
    defaults: {
      title: 'Stages',
      width: 12,
      dataset: 'renewals',
      query: {},
      field: 'status',
      stages: [],
      count_label: 'titles',
      highlight_max: true,
      click: 'records'
    },
    tableView: true,
    render: render
  };

  function register() {
    if (SAM.widgets && typeof SAM.widgets.register === 'function') SAM.widgets.register('stages', IMPL);
  }
  if (SAM.widgets && typeof SAM.widgets.register === 'function') register();
  else if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
  else setTimeout(register, 0);
})();
