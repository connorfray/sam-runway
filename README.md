# SAM Runway

A local-first renewals and software asset dashboard that runs on your spreadsheets.

SAM Runway reads the files a software asset management (SAM) team already keeps: a renewals tracker workbook, a ServiceNow contract export, a contract matrix, a folder of vendor contracts, notes, and a Microsoft Entra license-group export. It joins them into one picture of every title: when it ends, when notice is due, what it costs, what the contract says, and where the records disagree. It runs on your own machine. Nothing is sent anywhere, and the source files are only ever read.

![Today view](docs/screenshots/today.jpg)

![Spend view: biggest price changes](docs/screenshots/spend.jpg)

More screenshots: [Renewals](docs/screenshots/renewals.jpg), [AI assistant seats](docs/screenshots/seats.jpg), [a title page in night mode](docs/screenshots/title-night.jpg). A prebuilt standalone copy of the demo is in `docs/demo/index.html` (open it from disk in any browser).

Part of the SAM family (with SAM Daybook). All demo data describes one fictional company, Larkfield Group; every vendor, product, person and figure in it is invented.

## Quick start (about 60 seconds)

Requirements: Python 3.10 or newer and `openpyxl`. No build step, no database, no other dependencies.

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt     # macOS/Linux: .venv/bin/pip
.venv\Scripts\python tools/demo/make_demo.py      # writes the demo source files into demo/
.venv\Scripts\python server/app.py serve          # opens http://127.0.0.1:8765
```

On Windows you can also double-click **Start Dashboard.bat** after generating the demo.

`make_demo.py` is a seeded generator: it writes a fictional mid-size company's portfolio (74 tracker titles across 45 vendors) as source files in the same formats the loaders read, with every date placed relative to the day you run it, so the demo always looks current. Run it again any time; it rewrites only `demo/`, its own snapshot history under `data/snapshots/` and `tools/demo/portfolio.json` (below). Options: `--today YYYY-MM-DD`, `--seed N`, `--out DIR`, `--no-snapshots`.

### One story across the SAM family

The demo is the single source of truth for the family's fictional portfolio. Beside the demo files, a run with the default seed into `demo/` writes `tools/demo/portfolio.json`: the per-title facts (days to the term end, notice days, amounts, PO state, owners) with no dates in them, so the file is the same whatever day it is built and is committed. `tools/demo/portfolio_resolve.py` (standard library only) turns those facts into the tracker rows of any day. SAM Daybook carries unchanged copies of both files and of `company.json` and builds its own demo tracker from them, so the two demos show the same term ends, notice dates, amounts and statuses on the same day. A test fails when the committed file no longer matches the generator; see `docs/FAMILY.md`.

| Command | What it does |
|---|---|
| `server/app.py serve` | start the server and open the browser. Options: `--port`, `--host`, `--no-browser`, `--verbose` |
| `server/app.py refresh` | re-read every source and print a status table |
| `server/app.py build` | refresh, then write a standalone HTML copy to `snapshot/` (data embedded; opens from disk without the server) |
| `server/app.py check` | validate the config files, list loader types, report loaders that fail to import and source paths that do not exist |
| `server/app.py title <query>` and `titles [filters]` | look up one title, or list titles, from the merged data on the command line |

If port 8765 is in use, the server tries the next nine ports and says which one it took.

`GET /api/ping` answers `{"app": "sam-runway", "version": "1.0.0", "profile": "demo"}` without reading any file, so another program (a SAM Daybook, a script) can tell which program holds a port and whether it shows the demo. `profile` is `demo` when every source path in `config/sources.json` points inside the app's own `demo/` folder, and `real` otherwise.

## The views

| View | What it answers |
|---|---|
| Today | What needs attention: a headline banner, open renewals by days to term end and annual cost, the action queue, the deadline runway, notice deadlines, changes since the previous tracker copy, high findings |
| Renewals | Tracker rows by time to term end: a pipeline strip with dollars per window and stage, dollars by quarter, fields to update on the tracker, notice windows and the contract language behind them |
| Spend | Biggest price changes (1, 3, 5 years or all history), spend by fiscal year from ServiceNow child contracts, commitments for the current fiscal year, the renewal wave by month, a vendor treemap |
| Spend history | Annual spend by fiscal year for up to eight vendors at once |
| Title | Everything about one title: position, brief, notes, tracker facts checked against vendor files, contract history, price history, quotes, deadlines, clauses, gaps, files |
| Vendor files | Contract documents from a reviewed folder compared with the tracker: confirmed facts, disagreements, contracts not on the tracker, renewal terms |
| Contracts | Which vendor folders hold executed contracts and briefs, contract-matrix coverage |
| Register | Every dated obligation from every source on a calendar and in a table |
| AI assistant seats | Seats and spend for a per-seat AI assistant license, from an Entra group export, against a spending cap |
| Tracker updates | Take in a new ServiceNow export and write approved changes back to the tracker (off by default) |
| Hygiene | Every record problem found while joining the sources, with what to do about it |
| Settings | Each data source with its age and warnings, thresholds, style, and the raw config files |

Click any row to open a details drawer with the record, the linked title, buttons to open the folder or document, and a notes panel. Five styles ship (Vivid, Classic, Pixel, Editorial, Blueprint), each in day and night; status colors always come with an icon and a word.

## Pointing it at your own files

Everything is configuration. Two files in `config/` drive the app:

- `config/sources.json`: where the data comes from.
- `config/dashboard.json`: what the dashboard shows.

Start by editing `sources.json`. Each source names a loader `type`, a `path` (a file, or a folder plus a `glob`, newest match wins), an optional `stale_after_days`, and type-specific `options`. Paths may be absolute or relative to the app folder. The `roots` list at the top names the folders the dashboard may read, list and open; it is read once at startup and cannot be changed through the browser.

Remove or disable (`"enabled": false`) the sources you do not have. The dashboard works with only a tracker; every other source adds depth.

| Loader type | Reads |
|---|---|
| `renewals_sheet` | The renewals tracker workbook: one row per title with dates, notice columns, PO status and dollars. File name pattern `FY27 Renewals Tracker_3.14.27.xlsx` |
| `sn_contracts`, `sn_child_contracts` | A ServiceNow `ast_contract` CSV export: parent contracts, and one child contract per year with `yearly_cost` for spend |
| `contract_matrix` | A workbook of deep contract reads: agreements, pricing lines, clauses, deadlines, contacts, open gaps, runs |
| `vendor_folders`, `vendor_briefs` | A folder tree with one folder per vendor, and renewal briefs in markdown inside them |
| `portfolio_notes` | Knowledge notes in markdown: one block per title, plus practice-level doctrine and gaps |
| `file_review`, `price_review` | JSON registers produced by a document review (see "The file-review pipeline") |
| `entra_groups` | A workbook listing the members of Microsoft Entra license groups, one tab per license |
| `generic_table`, `generic_workbook` | Any sheet, CSV or workbook as a dataset, with no code |

The exact input format of every loader (file names, sheet names, headers, markdown conventions, JSON keys, options) is documented in the docstring at the top of its module in `server/loaders/`. The quickest way to learn a format is to generate the demo and open the matching file in `demo/`.

Sources kept in OneDrive or SharePoint work as ordinary folders once they are synced to the machine. Workbooks are read from a private copy in the temp folder (`sam_runway`), so a file locked by Excel or a sync client still loads.

### A new source without code

`generic_table` turns one sheet or CSV into a dataset; `generic_workbook` turns every sheet into a dataset named `<id>.<sheet_slug>`. Add an entry, press **Refresh data**, and point a widget at it.

### A new loader type

Drop a file in `server/loaders/` that defines `TYPE = "my_type"` and `load(source, ctx) -> LoadResult(datasets={"": records}, meta={"as_of": ..., "as_of_basis": ..., "paths": [...], "warnings": [...]})`. Copy `generic_table.py` as a pattern. It is picked up on the next refresh with no restart. Records are flat dicts with ISO date strings and plain numbers. A file that fails to import is skipped and reported; the other loaders still run.

## The config model

### Views and widgets

`dashboard.json` holds a list of views; each view holds widgets on a 12-column grid.

```json
{
  "id": "ren_notice", "type": "table", "title": "Notice windows", "width": 12,
  "dataset": "renewals",
  "query": {
    "any": [{"field": "notice_required", "op": "eq", "value": "Yes"}, {"field": "notice_by", "op": "not_null"}],
    "sort": [{"field": "end_date", "dir": "asc"}]
  },
  "columns": [
    {"field": "title", "label": "Title"},
    {"field": "end_date", "label": "End date", "type": "date"},
    {"field": "fy_dollars", "label": "{FY} $", "type": "money"}
  ]
}
```

- `type`: `kpi`, `table`, `bars`, `runway`, `list`, `text`, `picker`, `entity`, `freshness`, `calendar`, `gantt`, `hero`, `donut`, `stages`, `treemap`, `columns`, `riskmap`, `movers`, `spendhistory`, `seatlive`, `seatform`, `trackeredit`, `trackersync`. Each type's help text (in the widget editor) lists its fields.
- `dataset`: any dataset listed on Settings, for example `renewals`, `sn`, `matrix.titles`, `entities`, `events`, `quality`.
- `query.where` / `query.any`: filters. Operators: `eq ne in not_in contains not_contains startswith is_null not_null truthy gt gte lt lte between within_days before_today after_today date_status param in_param filter search`.
- `query.derive`: computed fields (`days_to age_days fy_quarter fiscal_year month status pct_change diff sum coalesce first_date concat count_list number lookup const map`), then `query.sort` and `query.limit`.
- Fiscal-year tokens: `{FY}`, `{FY-1}`, `{FY+1}` in any string of a view are replaced at render time with the label of the current fiscal year and its neighbours, so nothing needs editing when the year rolls over.

You can edit the dashboard three ways: **Customize** mode in the header (edit, hide, move, duplicate, add widgets and views), the JSON editors on Settings, or a text editor followed by **Refresh data**. Every save from the browser goes through a temporary file, keeps a `.bak`, and keeps timestamped copies in `config/backups`.

A view may define filters (`select`, `search`, `days`) that apply to every widget on the view reading the same dataset. Filter values live in the URL, so a filtered view can be bookmarked.

To write a new widget type, see `docs/widget-contract.md`. The design reasoning behind the views and chart widgets is in `docs/design-vivid.md`.

### Top-level settings in dashboard.json

| Key | What it does |
|---|---|
| `title`, `subtitle`, `style` | header text and default style (`vivid`, `standard`, `pixel`, `editorial`, `blueprint`) |
| `fiscal_year_start_month` | first month of the fiscal year (7 = July; 1 = calendar year) |
| `thresholds` | `soon_days`, `near_days`, `runway_days`, `stale_after_days` |
| `resellers` | reseller names, so a reseller is never taken for a title's vendor |
| `payment_method_labels` | labels such as "Purchasing card" that may sit in a reseller or vendor cell and are a payment method, not a vendor |
| `own_name_words` | words of your organization's name, never used alone to link records |
| `seat_cost` | rates, term and cap for the AI assistant seat view (below) |
| `snapshots` | which datasets and fields the "what changed" list tracks |
| `redact_names`, `redact_keep_fields`, `redact_keep_terms`, `redact_first_names`, `redact_drop_datasets` | the privacy pass (below) |
| `tracker_write`, `tracker_sync`, `publish` | the write features, all off by default (below) |
| `auto_refresh` | the file watcher: `enabled`, `check_seconds`, `folders_minutes`, `max_age_hours` |

## How the sources are joined

On every refresh the server (`server/model.py`) builds derived datasets:

- `entities`: one record per title, starting from every tracker row, linked to its ServiceNow record, vendor folder, contract-matrix title, brief and knowledge block. Each carries the best available term end, notice date and annual figure, the next date that matters, the evidence level, and an explanation of every link. Anything that could not be linked still appears and is flagged on Hygiene; nothing is dropped.
- `events`: every dated obligation from every source (term ends, notice dates, quote expiries, PO cuts, true-up reports, key dates from notes, your own next-action dates), deduplicated, each with its source and that source's as-of date.
- `quality`: record problems found while joining: duplicate contract numbers, blank vendors, stale states, undocumented notice windows, tracker dollars that are blank or far from the contract, contracts found in vendor files that are not on the tracker, and more.
- `price_history`, `sn_spend`, `sn_fy_spend`, `sn_title_spend`: prices and spend by fiscal year.
- `portfolio_summary`: one row per headline figure.
- `changes`: a field-by-field diff of the two newest snapshots of the tracker and the ServiceNow export.

### Working with data that is weeks old

Every source carries an as-of date (from its file name, a cell, its newest run, or its modified date). Past dates are judged against it:

| Chip | Meaning |
|---|---|
| passed, confirm | the date passed on or after the day the source was last updated, so the outcome is unknown. Confirm it before treating it as missed |
| past at last update | the date was already past when the source was updated and the record still says open. This is the real overdue signal |
| soon, upcoming | within the `soon_days` and `near_days` windows |

Evidence labels: **Validated** means an executed contract or a vendor-issued quote; **Candidate** means an email, a verbal, or a note; **Tracker** means the figure comes only from the working sheet. Totals never silently mix them.

Deadlines close themselves when the tracker shows the title as PO issued or not renewing, when a quote was never signed and its date has passed, or when the tracker's term already runs past them. Your own notes are never closed this way.

### Spend from ServiceNow child contracts

A multi-year agreement is modelled as one child contract per year under a PARENT container. The `yearly_cost` of a child is the cost of its whole term, and it is split over fiscal years by days: a fiscal year gets cost x the child's days in that year / the child's days. A child that starts one day before the fiscal year ends puts one day's worth in that year, not a month's. Children are matched to tracker titles by name (allowing small typos), helped by the vendor and by a tag in parentheses such as "(Facilities)" that marks a department's own contract. Within a title, children are arranged into contract lines and read as the central agreement, a line item of it, an earlier agreement, separate spend to check, or a possible duplicate (left out of totals).

### Biggest price changes and "check scope"

The annual price per title per fiscal year comes from the most reliable source for that year: documented prices from a price review, contract-matrix paid years, executed documents from the folder review, quotes, and the tracker's own figures last. A row whose two figures come from different kinds of source and jump by more than 200 percent (or drop by more than two thirds) is marked **check scope** and left out of the headline total, because that is usually a change in seats, modules or term, not in price.

### AI assistant seats (`seat_cost`)

The seat view reads an Entra group export (see `docs/entra-seat-export-flow.md`) with one tab per license and tenant. Every row is a billed seat. From the counts and `seat_cost`:

- monthly run rate = Standard seats x `standard_rate` + Premium seats x `premium_rate`
- projection to the term end = `invoiced_to_date` + (seats beyond `invoiced_standard` and `invoiced_premium`, at their rates) x months from today to `term_end` + `extra_usage`. Added seats are billed upfront to the term end, prorated from the day they are added.
- room under the cap = `nte` minus the projection; room before the change order = `change_order_trigger` minus the projection

It also shows seats on disabled accounts, people holding both a Standard and a Premium license in one tenant, a comparison at `standard_rate_proposed`, and a breakdown by department, user type and tenant. `billing_start` and `term_end` accept ISO dates or the tokens `{FY_START}` and `{FY_END}`. The demo values in the shipped config are invented.

## Privacy and security design

**Local only.** The server listens on 127.0.0.1 and answers only requests addressed to `127.0.0.1:<port>` or `localhost:<port>`; anything else gets 403, which blocks DNS-rebinding tricks. Writes must be `Content-Type: application/json`, and a write whose `Origin` names any other site is refused, so a web page open in your browser cannot change your notes or settings. Every response carries a strict Content-Security-Policy (`script-src 'self'`, no inline scripts, no other hosts) and `X-Content-Type-Options: nosniff`. The page loads nothing from the internet: fonts and sprites are local.

**Read-only by default.** Files can be viewed, listed or opened only under the `roots` in `sources.json` and the app folder. Open launches only folders and a fixed list of document types. The app writes to its own `config/`, `data/` and `snapshot/` folders and to its temp folder, nowhere else.

**Write features are off until you turn them on.**

- Tracker write-back (editing dates and dollars in the tracker workbook, writing ServiceNow spend into it, saving an uploaded export next to the sources) needs `"tracker_write": {"enabled": true}`. Until then the endpoints answer 403 and the widgets show a note. When on, only the target cells are changed, the workbook is backed up first, re-read afterwards, and restored on any mismatch; nothing is written while Excel has the file open.
- Publishing the standalone snapshot to a shared folder needs a `publish` block with a `folder` and `"on_refresh": true`.
- Nothing installs a scheduled task or a startup entry. `tools/scheduled_build.py` exists for you to schedule yourself if you want regular builds.

**People's names are kept out.** After every refresh, before anything is shown or written to a snapshot, a privacy pass (`server/privacy.py`, `"redact_names": true`) replaces email addresses with "(email)" and people's names with "(name)" in every text field: names known from the sources and any "First Last" that starts with a common first name. Contact lists are emptied and owner fields removed; the tracker's service owner column is kept by default as a business field (`redact_keep_fields`). The Entra loader keeps only an allowlist of non-identifying columns; the user id is used inside the loader to find people with two licenses and is then dropped. The pass is a pattern match: an unusual name can slip through, and a vendor named like a person can be masked (list it in `redact_keep_terms`). File and folder names are left as they are.

**Standalone snapshots** carry the same privacy pass, drop the machine-specific settings, and turn paths inside the app folder into relative ones. Read a snapshot before sharing it outside your team: it contains your contract data.

**Your notes are safe.** Notes, next actions and confirmations live in `config/annotations.json`, are merged one note at a time, backed up on every save, and never touched by a data refresh. If the file cannot be parsed, the dashboard refuses to save instead of overwriting it.

**When something breaks.** A source that is locked, missing or failing keeps its last good copy and is marked cached. A config file that does not parse keeps the last good version and shows the line and column in a red bar. A broken loader file is skipped. If the model fails, the last good derived data stays in use.

## The file-review pipeline

`tools/file_review/` reviews a folder of contract documents against what the dashboard already knows: it inventories the files, extracts text (with OCR for scans), builds batches with the known facts per title, has an AI model read each batch and return findings with verbatim quotes, checks every quote against the extracted text, has a second reader re-check the important findings, masks people's names, and writes a register (`file_review_<id>.json`) that the `file_review` loader reads. The review step runs as a Claude Code workflow; the other steps are plain Python. Findings are only as good as the second-reader check, so treat them as leads with citations, not as facts. See `tools/file_review/README.md` for the steps, the optional packages and the `collection.json` format.

## Tests

```bash
.venv\Scripts\pip install pytest
.venv\Scripts\python -m pytest -q
```

The smoke suite generates the demo into a temp folder with a fixed date, runs the loaders and the model in-process, and asserts that the key datasets are populated and a few business rules hold: tracker status windows and the confirm/overdue rule, fiscal-year proration by days, the check-scope flag, the seat cost projection, the purchasing-card helper, and that the generator is deterministic. `tests/test_portfolio.py` checks that the committed `tools/demo/portfolio.json` is what the generator writes and that `portfolio_resolve.py` gives the generator's own tracker cells on many days; other tests cover `/api/ping` and a tracker with SAM Daybook's headers.

## Files

```
Start Dashboard.bat, Build Snapshot.bat   Windows launchers
config/dashboard.json     views, widgets, thresholds (yours to edit)
config/sources.json       data sources, roots, staleness thresholds
config/annotations.json   notes and confirmations
server/app.py             server, CLI, snapshot builder
server/model.py           entity, event, quality, spend and summary derivation
server/loaders/           one module per source type
server/privacy.py         the name and email pass
web/                      the browser app (no build step); web/widgets/ has one file per widget type
web/themes/               the Vivid, Pixel, Editorial and Blueprint styles
tools/demo/               the demo generator, the fictional company it draws from, and the shared portfolio files
tools/file_review/        the document review pipeline
tools/pixel/              sources and build scripts for the Pixel style and its font
tests/                    smoke tests
docs/                     widget contract, design notes, Entra export how-to, DECISIONS.md, FAMILY.md, demo snapshot, screenshots
data/, snapshot/, demo/   written at run time (git-ignored)
```

## Limits

- Built and tested on Windows with Python 3.12. The server and loaders are plain standard-library Python plus openpyxl and should run elsewhere, but opening files from the browser, the Excel lock handling and the launchers are Windows-oriented, and other platforms are untested.
- One user, one machine. There is no login and no multi-user server; sharing is done with the standalone snapshot.
- The loaders expect the documented layouts. A tracker with different headers needs its columns renamed or a small loader of its own. SAM Daybook's own tracker headers (Quarter Due, Business Owner, Buyer, Contract Owner, Ticket Updated?, Renewal $) are read as they are.
- Title matching across sources is by name with typo tolerance and a few hints. It is good, not perfect; the Hygiene view shows what did not link.
- File modified times drive some signals (newest file in a folder, files newer than a brief). Tools that reset them (a fresh git clone, some sync clients) blur those signals.
- The privacy pass is pattern matching, not a guarantee.
- Tracker write-back edits a workbook in place. It is careful, and it is off by default for a reason: try it on a copy first.

## About the code

The code in this repository was written by Claude Code (Anthropic's coding agent) under the owner's direction and specification. Decisions made while preparing the public version are recorded in `docs/DECISIONS.md`.

## License

No license has been chosen yet, so no LICENSE file is included. Until one is added, default copyright applies: you may read the code, but reuse is not granted.
