# Widget contract

Widgets are plain browser JavaScript files in `web/widgets/`. Each file is an IIFE that registers one widget type:

```js
(function () {
  'use strict';
  var SAM = window.SAM, U = SAM.util, el = U.el;
  SAM.widgets.register('mytype', {
    label: 'My widget',                 // shown in the Add widget picker
    description: 'One line on what it shows.',
    help: 'Config fields this type understands, one line each.',   // shown in the JSON editor
    defaults: { title: 'My widget', width: 6, dataset: 'entities', query: {} },
    tableView: false,                   // true if render() listens for the 'sam:toggle-table' event on the body node
    render: function (body, cfg, ctx) { /* append DOM to body */ }
  });
})();
```

The registry (`SAM.widgets`) is defined in `web/core.js`, which loads before every widget file, so calling `SAM.widgets.register` at load time is correct. A deferred registration (waiting for DOMContentLoaded) also works but is not needed.

`render(body, cfg, ctx)` is called with an empty `body` element every time the view renders (route change, filter change, refresh, a saved note). It must never throw on missing data: show `<div class="empty">` text instead.

## What render() gets

- `cfg`: the widget's JSON from `config/dashboard.json`, with the fiscal-year tokens already expanded (see below). It is a copy made for this render: read it, do not write to it or save it. Common fields the frame already handles: `id`, `type`, `title`, `description`, `width` (1 to 12), `hidden`, `note`. Everything else is the widget's own.
- `ctx`:
  - `ctx.view` the view JSON (tokens expanded), `ctx.params` (URL params such as `{entity: "..."}`), `ctx.filters` (global filter values), `ctx.filterDefs` (the view's filter definitions), `ctx.search`.
  - `ctx.openRecord(record, {dataset, asOf, title})` opens the details drawer (fields, links, annotations). When `asOf` is omitted the drawer uses `SAM.recordAsOf(record, dataset)`.
  - `ctx.setParam(key, value)`, `ctx.setFilter(key, value)`, `ctx.navigate(viewId, params, filters)`. `setFilter` (and `SAM.clearFilters()`) replace the current history entry instead of adding one.

### Fiscal-year tokens

Any string in `config/dashboard.json` may carry `{FY}`, `{FY-1}`, `{FY+1}` or `{FY+2}` (any `{FY+n}` or `{FY-n}` works): the label of the current fiscal year and its neighbours, written as FY plus the last two digits of the year the fiscal year ends in (for example `FY27`). The current fiscal year comes from the dashboard's date (`SAM.state.today`, which Settings can set back for a review, the same day the countdowns use) and `fiscal_year_start_month`. Tokens work in titles, descriptions, labels, column labels, filter options, object keys and query values:

```json
{ "type": "kpi", "title": "Open in {FY}", "dataset": "renewals",
  "query": { "where": [ { "field": "fy_label", "op": "eq", "value": "{FY}" } ] },
  "columns": [ { "field": "fy_dollars", "label": "{FY} $" }, { "field": "tracker_previous", "label": "{FY-1} $" } ] }
```

The app expands them at render time: `renderView` in `web/app.js` calls `SAM.expandFY(view)` and draws the view head, the filters and every widget from that copy, so `render(body, cfg, ctx)` never sees a token. The top-level `title` and `subtitle` and the view titles in the nav go through `SAM.fyText`. The stored config keeps its tokens; Customize mode and the JSON editors show and save the raw text. Helpers (also on `U`): `SAM.fyLabel(offset)` returns one label (`SAM.fyLabel(0)` is the current fiscal year, `SAM.fyLabel(1)` the next), `SAM.fyText(string)` expands one string, `SAM.expandFY(value)` returns a deep copy of a JSON value with every token expanded (the value itself when it holds none). A widget that builds its own fiscal-year label must use these, never a fixed year. Date settings that must follow the fiscal year (`seat_cost.billing_start` and `seat_cost.term_end`) accept the date tokens `{FY_START}` and `{FY_END}`, the first and last day of the current fiscal year, with an optional year offset such as `{FY_END+1}`; `SAM.fyDate(value)` on the web side and `util.fy_date_token(value, today)` on the server turn a token into an ISO date and return any other value unchanged.

### Required URL params

A widget whose query depends on a URL param (a `where` clause with op `param` or `in_param` and `"optional": false`, as on the Title view) should check for it before querying and, when the param is not set, show `cfg.no_param_text` (default "No title selected. Pick one in the box above.") instead of its `empty_text`. The built-in text, table, list, bars, entity, and gantt widgets do this; document `no_param_text` in your `help` if you follow the same pattern.

## Data access (all in web/core.js)

- `SAM.query(datasetName, cfg.query, ctx, {noLimit, skipGlobalFilters})` returns records after `derive`, `where`, `any`, global view filters, `sort`, `limit`. Always use this instead of `SAM.dataset()` directly so filters and params apply. `in` and `not_in` take an array or a comma-separated string; with no value, `in` matches nothing and `not_in` matches everything.
- `SAM.aggregate(records, {group_by, aggregate: {fn, field}, stack_by, top, sort, other_label, blank_label})` returns `[{key, total, n, stacks: {k: v}, records, isOther}]`. `fn` is `count`, `sum`, `avg`, `min`, `max`, or `distinct` (distinct non-blank values; array values count per element). The Other row (beyond `top`) is recomputed from its records with the same fn (0 when none of them has a value).
- `SAM.distinct(dataset, field)` sorted distinct values.
- `SAM.sourceFor(dataset)` the source status (`as_of`, `label`, `status`, `cached`, `stale_after_days`) or null for derived datasets. `stale_after_days` is null when the source does not set one; `U.freshness(source)` then uses the dashboard default. `U.freshness(source)` gives `{cls, label, age, limit}`.
- `SAM.recordAsOf(rec, datasetName)` the as-of date for one record: its own `as_of` when that is a readable date (events and other derived records carry one), else the as-of of the dataset's source, else null. Use it for date chips and pass it to `openRecord`.
- `SAM.fieldAsOf(rec, field)` the as-of date for one date field of a record whose fields come from different sources (entities): it reads `<field>_source` (for `end_date`, `end_date_source` then `term_end_source`) and maps that source label to the source's as-of. Null when no source matches; fall back to `SAM.recordAsOf`.
- `SAM.sourceAsOfByLabel(label)` maps a source label such as "Contract matrix (executed paper)" to that source's as-of (matches the source short name, label, or id, then a short-name prefix). The three as-of helpers are also on `U`.
- `SAM.dataset(name)` raw records; `SAM.datasets()` all.
- `SAM.annotation(key)` and `SAM.annotationEditor(key, record)` (returns a DOM node), `SAM.saveAnnotation(key, value, wireValue)`. `saveAnnotation` applies the value in memory, saves it (the server merges it into the stored note; in a snapshot it goes to this browser's storage), re-renders the view with the drawer kept open, and returns a Promise that resolves `true` when saved or `false` when not (the previous value is restored and an error toast shown). `value` null deletes the note. `wireValue`, when given, is what is sent to the server instead of `value`, for example with `null` for each field the user cleared so the server removes it.
- `SAM.dateCell(iso, asOf, fieldOrMode)` returns a DOM node with the formatted date and a status chip. Pass the field name (or `cfg.chip` when a column sets one) so history dates are not flagged: `U.dateChipMode(field)` returns `'all'` for obligations (notice, expiry, due, `date`, `end_date`, `next_*`: past dates get "passed, confirm" or "past at last update"), `'none'` for history (start, effective, last seen, modified, as-of: plain date), and `'future'` for everything else (only upcoming dates get a chip). A config column or field may override with `"chip": "all" | "future" | "none"`; the built-in table (`columns`), entity (`fields`), and picker (`summary_fields`) widgets pass it through.
- `SAM.markdown(text)` returns HTML for a small markdown subset (safe: it escapes the input first).
- `SAM.toCSV(records, columns)`, `SAM.download(name, text, mime)`, `SAM.toast(msg, isError)`, `SAM.openModal(boxNode)`, `SAM.closeModal()`, `SAM.openPath(path)`, `SAM.viewTextFile(path, label)`, `SAM.clearFilters()`, `SAM.api.get/post` (unavailable when `SAM.state.static`).
- `SAM.cfg()` the stored `config/dashboard.json` (tokens not expanded). Top-level keys the web app reads: `title` (default "SAM Runway"), `subtitle`, `style`, `pixel_crisp`, `quokka`, `fiscal_year_start_month`, `thresholds`, `entity_view`, `search`, `auto_refresh`, `show_freshness_strip`, `show_widget_sources`, `seat_cost`, `tracker_write`, `publish`, `views`.

## Helpers in `U` (SAM.util)

`el(tag, attrs, children)` builds DOM (attrs: class, text, style object, on<event> handlers, dataset, any attribute; there is no `html` option); `clear(node)`; `parseISO`, `daysTo(iso)`, `daysBetween(a, b)`, `addDays(date, n)` (calendar days, safe across daylight-saving changes), `todayDate()`, `fmtDate(iso, withYear)`, `fiscalQuarter(iso)`, `fiscalYear(iso)` (fiscal start month from `fiscal_year_start_month`; 1 means the calendar year), `fyLabel(offset)`, `fyText(s)`, `expandFY(value)` (fiscal-year tokens, see above), `monthKey(iso)`, `monthLabel(key)`, `countdown(iso)`, `dateStatus(iso, asOf)` returns `confirm | overdue | today | soon | near | later | none`, `STATUS_LABEL`, `fmtMoney(n, compact)`, `fmtNum(n, compact)`, `fmtPct(n)`, `toNumber(v)`, `text(v)`, `isBlank(v)`, `cmpVals(a, b)`, `getField(rec, "a.b")`, `recordAsOf`, `fieldAsOf`, `sourceAsOfByLabel`, `showTip(title, lines, x, y)`, `hideTip()`, `bindTip(node, fn)` where fn returns `{title, lines}`, `escapeHtml(s)`.

## Date status semantics (important for this dashboard)

Data is often weeks old. `dateStatus(iso, asOf)` for a past date:

- `confirm` ("passed, confirm"): the date is on or after the as-of day, so it passed after the source was last updated and the outcome is unknown. Also every past date when `asOf` is missing or unreadable.
- `overdue` ("past at last update"): the date was already past when the source was updated.

Pass the right as-of for each record, not one per widget: `SAM.recordAsOf(rec, cfg.dataset)`, and for date fields of entities `SAM.fieldAsOf(rec, field) || SAM.recordAsOf(rec, cfg.dataset)`. The `date_status` query op and the `status` derive fn already use the record's own `as_of` first (an explicit `as_of` in a derive spec wins). Records carrying `ann_handled === 'Yes'` (user confirmed) should render muted or be hidden when the widget offers `hide_handled`.

## Style rules

- Colors: status colors only via classes `s-good s-warning s-serious s-critical s-neutral` (background) or the CSS variables `--status-*`, plus `s-req` and `--req` for REQ in Progress (a workflow stage, not a severity; each style's violet series slot); categorical series via classes `c1 ... c8`, `cother`; never invent colors. Text never wears a series color.
- Use the existing CSS classes in `web/styles.css` (`.kpis .tile`, `table.data`, `.bars`, `.runway`, `.items .item`, `.legend`, `.badge b-good|b-warning|b-serious|b-critical|b-neutral|b-info|b-req` (b-req: REQ in Progress, a workflow stage tinted with `--req`, each style's violet; fill class `s-req`), `.datecell`, `.empty`, `.werror`, `.tablewrap`, `.tabletools`). Add a small `<style>` block inside your file only for classes your widget alone needs, prefixed with your type (for example `.cal-`).
- Thin marks, 4px rounded data ends, 2px surface gaps between adjacent fills, a legend whenever more than one series, selective direct labels, tooltips on marks plus keyboard focus (`tabindex="0"`).
- Build DOM with `el()` and `textContent`. Never put data into `innerHTML`. The only HTML injection allowed is `SAM.markdown()` output, which escapes its input.
- The server sends a Content-Security-Policy (`script-src 'self'`, `connect-src 'self'`, `img-src 'self' data:`, `style-src 'self' 'unsafe-inline'`): no inline `<script>`, no `on...=` attributes in HTML strings, no `eval` or `new Function`, no requests or images from other hosts. Event handlers attached with `el()` or `addEventListener` and `<style>` elements are fine.
- No long dashes (em or en) anywhere in UI strings, comments or docs. Use a comma, colon, or period; where code must match the character itself, write an escape such as `\u2014`.
- ES2015-level JavaScript only (no optional chaining `?.`, no nullish `??`), so the file also runs when inlined in the standalone snapshot.
- Numbers right-aligned with `tabular-nums` in tables (class `num` or `money`); hero and tile values proportional.

## Built-in widget types

`bars`, `calendar`, `columns`, `donut`, `entity`, `freshness`, `gantt`, `hero`, `kpi`, `list`, `movers`, `picker`, `riskmap`, `runway`, `seatform`, `seatlive`, `spendhistory`, `stages`, `table`, `text`, `trackeredit`, `trackersync`, `treemap`, each in `web/widgets/<type>.js` and loaded by a `<script>` tag in `web/index.html`. Settings lists the registered types, and the Add widget picker and the JSON editor show each type's `help`.

Three groups depend on top-level config:

- **Seat widgets** (`seatlive`, `seatform`) read `seat_cost`: `product_name` (default "AI assistant"), `standard_rate`, `premium_rate` (per seat per month), `standard_rate_proposed` (optional, adds a price switch), `term_end` (`YYYY-MM-DD`), `nte` (the not-to-exceed), `change_order_trigger`, `invoiced_to_date`, `invoiced_standard`, `invoiced_premium` (seats already invoiced) and `extra_usage`. Every figure defaults to 0, meaning not set: the code holds no rates or contract figures. Without rates `seatlive` shows seat counts only and `seatform` shows a note that says what to configure. `seatlive` reads the dataset `ai_seats` (rows with `tenant` "Primary" or "Regulated", `license` "Standard" or "Premium", `account` "Active" or "Disabled", `department`, `department_code`, `usertype`, `also_other_license`); `seatform` keeps dated entries under the annotation key `ai:seats` (`primary_standard`, `primary_premium`, `regulated_standard`, `regulated_premium`, optional `invoiced_to_date`). Example: `"seat_cost": {"product_name": "Brightwell Insight", "standard_rate": 12, "premium_rate": 30, "term_end": "2031-06-30", "nte": 90000, "change_order_trigger": 81000}`.
- **Tracker write-back widgets** (`trackeredit`, `trackersync`) show their controls only in the live dashboard and only when the config has `"tracker_write": {"enabled": true}`. Otherwise they show the note "Tracker write-back is off. Set tracker_write.enabled to true in config/dashboard.json to turn it on." (the server refuses the write endpoints with the same message). In a static snapshot they say that editing works in the live dashboard.
- **Publishing**: notices about the shared copy of the snapshot appear only when the config has a `publish` block; `publish.team_link` is the link a stale snapshot offers for the newest build.
