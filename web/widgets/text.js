/* SAM Runway widget: text
   Renders markdown given inline in the config, the text field of the first matching record of a
   dataset, or a markdown/text file read through /api/file (with a snapshot-mode fallback to the
   "briefs" dataset). Plain browser JavaScript, ES2015 level, no build step. */
(function () {
  'use strict';
  var SAM = window.SAM = window.SAM || {};

  var STYLE_ID = 'text-widget-style';
  var CSS = [
    '.text-wrap { min-width: 0; }',
    '.text-title { font-size: 13px; font-weight: 650; margin: 0 0 6px; }',
    '.text-body { overflow: auto; }',
    '.text-body.md { max-width: none; }',
    '.text-foot { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-top: 8px; font-size: 11px; color: var(--text-muted); }',
    '.text-foot .text-name { font-weight: 600; color: var(--text-secondary); }',
    '.text-foot .text-open { margin-left: auto; }',
    '.text-path { font-family: var(--mono); font-size: 11.5px; word-break: break-all; color: var(--text-secondary); }'
  ].join('\n');

  function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var s = document.createElement('style');
    s.id = STYLE_ID;
    s.appendChild(document.createTextNode(CSS));
    (document.head || document.documentElement).appendChild(s);
  }

  // ------------------------------------------------------------------ small helpers
  function txt(v) { return v === null || v === undefined ? '' : String(v); }
  function isBlankStr(s) { return !s || /^\s*$/.test(String(s)); }
  function isWinPath(v) { return typeof v === 'string' && /^[A-Za-z]:[\\\/]/.test(v.trim()); }
  function isMdPath(v) { return isWinPath(v) && /\.md\s*$/i.test(v); }
  function baseName(p) { var parts = txt(p).split(/[\\/]/); return parts[parts.length - 1] || txt(p); }
  function normPath(p) { return txt(p).trim().toLowerCase().replace(/\//g, '\\'); }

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

  function toMarkdownText(v) {
    if (v === null || v === undefined) return '';
    if (Array.isArray(v)) return v.map(function (x) { return txt(x); }).join('\n');
    if (typeof v === 'object') { try { return '```\n' + JSON.stringify(v, null, 2) + '\n```'; } catch (e) { return ''; } }
    return String(v);
  }

  function headingLevel(line) {
    var m = /^(#{1,6})\s+\S/.exec(line);
    return m ? m[1].length : 0;
  }
  function headingText(line) {
    return line.replace(/^#{1,6}\s+/, '').trim();
  }
  function prefixMatch(line, prefixes) {
    var full = line.trim().toLowerCase();
    var inner = headingText(line).toLowerCase();
    for (var i = 0; i < prefixes.length; i++) {
      var p = txt(prefixes[i]).trim().toLowerCase();
      if (!p) continue;
      if (full.indexOf(p) === 0) return true;
      if (inner.indexOf(p) === 0) return true;
    }
    return false;
  }

  /* Keep only the sections whose heading starts with one of the prefixes. A section runs from
     its heading to the next heading of the same or a higher level. Code fences are left intact. */
  function keepSections(md, prefixes) {
    var lines = String(md).replace(/\r/g, '').split('\n');
    var out = [];
    var keeping = false, keepLevel = 0, matched = 0, inCode = false;
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (/^```/.test(line)) { inCode = !inCode; if (keeping) out.push(line); continue; }
      if (inCode) { if (keeping) out.push(line); continue; }
      var lvl = headingLevel(line);
      if (lvl) {
        if (prefixMatch(line, prefixes)) { keeping = true; keepLevel = lvl; matched += 1; out.push(line); continue; }
        if (keeping && lvl <= keepLevel) { keeping = false; continue; }
      }
      if (keeping) out.push(line);
    }
    return { text: out.join('\n'), matched: matched };
  }

  /* Drop every markdown heading line (outside code fences). */
  function stripHeaders(md) {
    var lines = String(md).replace(/\r/g, '').split('\n');
    var out = [];
    var inCode = false;
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (/^```/.test(line)) { inCode = !inCode; out.push(line); continue; }
      if (inCode) { out.push(line); continue; }
      if (headingLevel(line)) continue;
      out.push(line);
    }
    return out.join('\n');
  }

  function briefFor(path) {
    var want = normPath(path);
    if (!want) return null;
    var list = SAM.dataset ? SAM.dataset('briefs') : [];
    for (var i = 0; i < list.length; i++) {
      var b = list[i];
      if (b && normPath(b.path) === want) return b;
    }
    return null;
  }

  // ------------------------------------------------------------------ render
  function render(body, cfg, ctx) {
    ensureStyle();
    var U = SAM.util || {};
    var el = U.el;
    cfg = cfg || {};
    ctx = ctx || {};

    var maxH = U.toNumber ? U.toNumber(cfg.max_height) : null;
    if (maxH === null || maxH === undefined || isNaN(maxH)) maxH = 480;
    var emptyText = isBlankStr(cfg.empty_text) ? 'Nothing to show.' : String(cfg.empty_text);
    var showOpen = cfg.show_open_button !== false;
    var prefixes = Array.isArray(cfg.truncate_sections) ? cfg.truncate_sections.filter(function (p) { return !isBlankStr(p); }) : null;
    if (prefixes && !prefixes.length) prefixes = null;
    var hideHeaders = cfg.hide_headers === true;

    var wrap = el('div', { class: 'text-wrap' });
    body.appendChild(wrap);
    var titleNode = el('div', { class: 'text-title hidden' });
    wrap.appendChild(titleNode);
    var content = el('div', { class: 'md text-body' });
    if (maxH > 0) content.style.maxHeight = maxH + 'px';
    wrap.appendChild(content);
    var foot = el('div', { class: 'text-foot hidden' });
    wrap.appendChild(foot);

    function clearNode(n) { while (n.firstChild) n.removeChild(n.firstChild); }

    function openButton(path) {
      var label = SAM.state && SAM.state.static ? 'Copy path' : 'Open file';
      return el('button', {
        class: 'btn small ghost text-open', text: label, title: txt(path),
        onclick: function () { if (SAM.openPath) SAM.openPath(path); }
      });
    }

    /* meta: {title, path, date, dateLabel} */
    function showFooter(meta) {
      clearNode(foot);
      meta = meta || {};
      var hasPath = !isBlankStr(meta.path);
      var hasDate = !isBlankStr(meta.date);
      if (!hasPath && !hasDate) { foot.classList.add('hidden'); return; }
      if (hasPath) foot.appendChild(el('span', { class: 'text-name', text: baseName(meta.path), title: txt(meta.path) }));
      if (hasDate) {
        var d = U.fmtDate ? U.fmtDate(meta.date, true) : txt(meta.date);
        if (!d) d = txt(meta.date);
        foot.appendChild(el('span', { text: (meta.dateLabel || 'modified') + ' ' + d }));
      }
      if (hasPath && showOpen) foot.appendChild(openButton(meta.path));
      foot.classList.remove('hidden');
    }

    function showEmpty(msg, meta) {
      meta = meta || {};
      if (!isBlankStr(meta.title)) { titleNode.textContent = String(meta.title); titleNode.classList.remove('hidden'); }
      clearNode(content);
      content.appendChild(el('div', { class: 'empty', text: msg || emptyText }));
      showFooter(meta);
    }

    function showMarkdown(md, meta) {
      meta = meta || {};
      var text = toMarkdownText(md);
      if (prefixes) {
        var kept = keepSections(text, prefixes);
        if (!kept.matched) {
          showEmpty('No sections start with: ' + prefixes.join(', '), meta);
          return;
        }
        text = kept.text;
      }
      if (hideHeaders) text = stripHeaders(text);
      if (isBlankStr(text)) { showEmpty(null, meta); return; }
      if (!isBlankStr(meta.title)) { titleNode.textContent = String(meta.title); titleNode.classList.remove('hidden'); }
      clearNode(content);
      var html = '';
      try { html = SAM.markdown ? SAM.markdown(text) : ''; } catch (e) { html = ''; }
      if (!html) {
        // SAM.markdown unavailable: show the raw text safely.
        content.appendChild(el('pre', { style: { whiteSpace: 'pre-wrap', margin: 0 }, text: text }));
      } else {
        content.innerHTML = html; // SAM.markdown escapes its input; this is the one allowed injection
      }
      showFooter(meta);
    }

    /* Static-mode fallback for a path: use the briefs dataset or show the path with a copy button. */
    function showStaticPath(path, meta) {
      meta = meta || {};
      var b = briefFor(path);
      if (b && !isBlankStr(b.text)) {
        showMarkdown(b.text, { title: meta.title, path: path, date: b.as_of || b.mtime || meta.date, dateLabel: b.as_of ? 'as of' : 'modified' });
        return;
      }
      clearNode(content);
      content.appendChild(el('div', { class: 'empty', text: 'File text is not embedded in this snapshot.' }));
      content.appendChild(el('div', { class: 'text-path', text: txt(path) }));
      showFooter({ path: path, date: meta.date, dateLabel: meta.dateLabel });
      if (!showOpen) {
        // show_open_button is off, yet the path is the only thing we have: offer the copy button anyway
        foot.appendChild(openButton(path));
        foot.classList.remove('hidden');
      }
    }

    function fetchPath(path, meta) {
      meta = meta || {};
      if (SAM.state && SAM.state.static) { showStaticPath(path, meta); return; }
      if (!SAM.api || typeof SAM.api.get !== 'function') { showStaticPath(path, meta); return; }
      clearNode(content);
      content.appendChild(el('div', { class: 'empty', text: 'Loading ' + baseName(path) + ' ...' }));
      showFooter({ path: path, date: meta.date, dateLabel: meta.dateLabel });
      var p;
      try { p = SAM.api.get('/api/file?path=' + encodeURIComponent(path)); } catch (e) { p = Promise.reject(e); }
      p.then(function (j) {
        if (!j || j.error) throw new Error((j && j.error) || 'empty response');
        showMarkdown(j.text, { title: meta.title, path: j.path || path, date: j.mtime || meta.date, dateLabel: 'modified' });
      }).catch(function (e) {
        // the server could not read it: fall back to an embedded brief if there is one
        var b = briefFor(path);
        if (b && !isBlankStr(b.text)) {
          showMarkdown(b.text, { title: meta.title, path: path, date: b.as_of || meta.date, dateLabel: 'as of' });
          return;
        }
        clearNode(content);
        content.appendChild(el('div', { class: 'empty', text: 'Could not read file: ' + (e && e.message ? e.message : 'unknown error') }));
        content.appendChild(el('div', { class: 'text-path', text: txt(path) }));
        showFooter({ path: path, date: meta.date, dateLabel: meta.dateLabel });
      });
    }

    // 1. inline markdown
    var inlineMd = toMarkdownText(cfg.markdown);
    if (!isBlankStr(inlineMd)) { showMarkdown(inlineMd, {}); return; }

    // 2. source: first matching record's field
    var src = cfg.source;
    if (src && typeof src === 'object') {
      var dsName = src.dataset || cfg.dataset;
      if (isBlankStr(dsName)) { showEmpty('source.dataset is not set.'); return; }
      var srcQuery = src.query || cfg.query || {};
      if (missingRequiredParam(srcQuery, ctx.params)) { showEmpty(noParamText(cfg)); return; }
      var recs = [];
      try { recs = SAM.query(dsName, srcQuery, ctx) || []; } catch (e) { recs = []; }
      if (!recs.length) { showEmpty(); return; }
      var rec = recs[0] || {};
      var field = isBlankStr(src.field) ? 'text' : String(src.field);
      var getField = U.getField || function (r, f) { return r ? r[f] : undefined; };
      var value = getField(rec, field);
      var title = isBlankStr(src.title_field) ? '' : txt(getField(rec, src.title_field));
      var recDate = rec.as_of || rec.mtime || rec.modified || null;
      var recDateLabel = rec.as_of ? 'as of' : 'modified';
      var srcObj = SAM.sourceFor ? SAM.sourceFor(dsName) : null;
      if (!recDate && srcObj && srcObj.as_of) { recDate = srcObj.as_of; recDateLabel = 'as of'; }

      if (isMdPath(value)) {
        var vpath = String(value).trim();
        if (!isBlankStr(rec.text) && field !== 'text') {
          showMarkdown(rec.text, { title: title, path: vpath, date: recDate, dateLabel: recDateLabel });
        } else {
          fetchPath(vpath, { title: title, date: recDate, dateLabel: recDateLabel });
        }
        return;
      }
      var valueText = toMarkdownText(value);
      if (isBlankStr(valueText)) {
        // the field is empty: if the record carries a .md path, read that instead
        var alt = isMdPath(rec.path) ? String(rec.path).trim() : (isMdPath(rec.file) ? String(rec.file).trim() : null);
        if (alt) { fetchPath(alt, { title: title, date: recDate, dateLabel: recDateLabel }); return; }
        showEmpty(null, { title: title });
        return;
      }
      var recPath = isWinPath(rec.path) ? String(rec.path).trim() : null;
      showMarkdown(valueText, { title: title, path: recPath, date: recDate, dateLabel: recDateLabel });
      return;
    }

    // 3. file path
    if (!isBlankStr(cfg.file)) {
      var fpath = String(cfg.file).trim();
      if (!isWinPath(fpath)) { showEmpty('file must be a full Windows path (for example C:\\Users\\...\\brief.md). Got: ' + fpath); return; }
      fetchPath(fpath, {});
      return;
    }

    // 4. nothing configured
    showEmpty(isBlankStr(cfg.empty_text) ? 'Nothing to show. Set "markdown", "source" or "file" in this widget\'s JSON.' : String(cfg.empty_text));
  }

  // ------------------------------------------------------------------ registration
  var IMPL = {
    label: 'Text / markdown',
    description: 'Inline markdown, a record\'s text field, or a markdown file from disk (a brief, notes).',
    help: [
      'Text widget fields (pick one of "markdown", "source" or "file"; the first one found wins in that order):',
      '"markdown": string or array of strings (joined with newlines), rendered as markdown.',
      '"source": {"dataset", "query", "field" (default "text"), "title_field"}: renders the named field of the first matching record. If the field holds a Windows path ending in .md and the record has no "text", the file is read from disk. "title_field" adds a heading above the text. Top-level "dataset"/"query" are used when "source" omits them.',
      '"file": full Windows path to a .md/.txt/.csv/.json/.html/.log file under the allowed roots, read through /api/file. In a snapshot the text comes from the "briefs" dataset record with the same path, else the path is shown with a copy button.',
      '"max_height": px, default 480; the body scrolls beyond it (0 = no limit).',
      '"empty_text": message when there is nothing to show (default "Nothing to show.").',
      '"no_param_text": shown instead of "empty_text" when the source query has a where clause with op "param" or "in_param" and "optional": false whose URL param is not set (default "No title selected. Pick one in the box above.").',
      '"show_open_button": default true; shows a small Open file (Copy path in a snapshot) button when a path is known.',
      '"truncate_sections": array of heading prefixes to keep, e.g. ["## 1.", "## 10."]; only those sections (heading through the next heading of the same or higher level) are rendered. Prefixes may include or omit the # marks.',
      '"hide_headers": true removes markdown heading lines from the rendered text.',
      'Footer shows the file name and the modified date (/api/file mtime) or as-of date (briefs as_of) when known.'
    ].join('\n'),
    defaults: {
      title: 'Notes',
      width: 6,
      markdown: ['Write **markdown** here.', '', '- one array item per line', '- or set "file" to a .md path, or "source" to a dataset record'],
      max_height: 480,
      show_open_button: true
    },
    tableView: false,
    render: render
  };

  function register() {
    if (SAM.widgets && typeof SAM.widgets.register === 'function') { SAM.widgets.register('text', IMPL); return true; }
    return false;
  }
  if (!register()) {
    // Widget scripts load before app.js defines the registry; register once the document has parsed.
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', register);
    else setTimeout(register, 0);
  }
})();
