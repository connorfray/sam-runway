# Decisions

Decisions made while turning a private, single-team dashboard into the public SAM Runway. Each entry says what was decided and why, so the owner can reverse it.

## Identity

- **Name.** The product is "SAM Runway". The name lives in `server/util.py` (`APP_NAME`, `APP_SLUG`, `SNAPSHOT_STEM`) and in `config/dashboard.json` (`title`). The web app falls back to the same name when the config has no title. The local folder keeps its working name, `renewal-runway`; the repository is published as `sam-runway` (github.com/connorfray/sam-runway).
- **`SAM` stays as the JavaScript namespace.** The browser global `SAM`, the `sam.*` localStorage keys, `sam:` DOM events, the "SAM Pixel" font and the quokka mascot "Sam" are kept. SAM (software asset management) is a neutral industry term and the family name; renaming the global would touch thousands of lines for no gain.
- **License.** MIT, copyright Connor Fray; see `LICENSE`.
- **`sam_owner` stays** as a tracker field (the asset manager assigned to a row). The owner bucket is now the first name in the cell, or "Unassigned", with no built-in names.

## What was removed

- **Two loaders deleted:** a vendor-console seat export loader (it read names and user ids; the Entra group export replaced it) and a procurement case matrix loader (specific to one purchasing system). Model code that only served them (case links, a department tracking-sheet link, roster masking) went with them.
- **All built-in name tables deleted:** vendor aliases, reseller lists, person-named folders, category folders, duplicate folder groups, owner spelling fixes, knowledge-note people and stop words, vendor-specific quote-number formats. Each is now a source option or a `dashboard.json` key with an empty or generic default (see the loader docstrings and the README settings table).
- **Internal history docs deleted** (a vendor-library move note, dated change notes, old screenshots, two font specimen images that showed real figures).
- **The pixel font was rebuilt** from its glyph sources because its name table carried an organization name. Glyphs and metrics are unchanged.
- **The Vivid banner's first gradient stop** was an organization's brand color and is now a neutral navy; the palette notes were updated to match.

## What was generalized

- **AI seat licensing.** The view built for one vendor's enterprise plan is now a neutral "AI assistant seats" view: widgets `seatlive` and `seatform`, dataset `ai_seats`, config key `seat_cost` with a configurable `product_name`, tenants "Primary" and "Regulated" (a tab belongs to the Regulated tenant when its name contains a keyword from the source option `regulated_keywords`). All logic is kept: run rate, upfront prorated additions, room under the cap and the change-order trigger, disabled accounts, dual licenses, proposed-rate comparison. Code defaults are zeros; without `seat_cost` the cost rows are skipped.
- **Payment method.** A purchasing-card label in a reseller or vendor cell is recognized through `payment_method_labels` (default "Purchasing card", "P-Card", "Credit card") and the field is `is_card_purchase`.
- **Fiscal years.** No code or config hard-codes a fiscal year. Logic computes from today's date and `fiscal_year_start_month`; config strings use `{FY}`, `{FY-1}`, `{FY+1}`; the seat term may use `{FY_START}` and `{FY_END}`. Renamed for this reason: `vendors.active_this_fy`, the summary metric `open_current_fy_dollars`, price register fields `current_check` and `corrected_current`.
- **Higher-education wording.** Campus user ids became "user id", a directory-group export became the Entra group export, department and team names became neutral, and the second historical price source became `prices_archive` ("archived vendor folders").
- **File-review pipeline.** Every fact about the original run (reviewer, organization, dates, folder names, skip lists) is now a parameter in the work folder's `collection.json`. The review prompt is neutral.

## Behavior changes

- **Write features are off by default.** Tracker write-back needs `tracker_write.enabled`; the five write endpoints answer 403 otherwise and the widgets show a note. Publishing needs `publish.folder` and an explicit `"on_refresh": true` (it used to default to on once a folder was set). Nothing creates scheduled tasks or startup entries; `tools/scheduled_build.py` is left for manual scheduling.
- **Relative paths.** `util.expand` resolves relative paths against the app folder, so the shipped config points at `demo/` and works from any location. `roots` may be relative too.
- **Snapshots carry relative paths** for anything inside the app folder, in addition to the existing removal of the local user name, so a published demo snapshot says nothing about the machine that built it.
- **Two small model fixes found while building the demo:** a price point's `executed` accepts true/false as well as "yes"/"no" (the documented form was being ranked as an unsigned quote), and the "passed since as-of" counts now include a date that falls on the as-of day, matching the browser's rule.
- **Service Owner is not tracked in the "what changed" list.** The privacy pass masks person names, so a change to that column showed as "(name) to (name)" and told the reader nothing. `service_owner` is out of `snapshots.renewals.fields` in `config/dashboard.json` and in the built-in default in `server/snapshots.py`. Older snapshots that still hold the field are compared without it.
- **A fiscal helper bug fixed:** `util.fiscal_year` returned the following year for every month when the fiscal year starts in January.

## The demo

- **One shared fictional company.** All demo data comes from `tools/demo/company.json` (Larkfield Group), the same file the other SAM family demos use. No other vendor or people names are invented by the generator; a few extra products were added under listed vendors to reach 74 titles.
- **`demo/` is generated, not committed.** Dates are relative to the day the generator runs and file modified times carry meaning, and git preserves neither. `docs/demo/index.html` is a committed standalone snapshot for static hosting; rebuild it with `server/app.py build` and copy `snapshot/SAM_Runway_latest.html` over it.
- **The demo tracker is a plain workbook** (`demo/tracker/Renewals Tracker FY<yy>_<YYYY-MM-DD>.xlsx`, sheet `Renewals`; earlier versions under `demo/tracker/Archive`) so other tools can read it as a renewal-dates feed.

## One story with SAM Daybook

An integration check found that SAM Daybook's demo and this one named the same 15 titles with different dates, amounts and statuses (Tessaly CRM ended on a different day at a different price, with a PO in one demo and open in the other). These choices make the two demos one story; `docs/FAMILY.md` has the cross-check.

- **This generator is the single source of truth.** It writes `tools/demo/portfolio.json`, the per-title facts behind the tracker with no dates in them (days to the term end, notice days, term length, amounts, ServiceNow terms for Previous $, PO and requisition numbers, owners, the fixed tracker notes). The facts are the same whatever day the demo is built (a test builds them on fourteen days from July 2026 to June 2028), so the file is committed and only changes when the plan does. Dates would have made the file go stale every day.
- **The date rules travel with the facts.** `tools/demo/portfolio_resolve.py` (standard library only) turns the facts into one day's tracker rows and cells. Other demos carry an unchanged copy of it rather than their own reading of the rules, and a test here checks it against the generator's own tracker cells on those fourteen days.
- **Generated tracker notes are not shared.** About half the titles get a routine note picked at random ("Renewal quote requested from the vendor..."). Only the fixed, story-bearing notes are in `portfolio.json`; a copy built from the file leaves the other Notes cells empty. Dates, amounts and statuses are unaffected.
- **`portfolio.json` is written only by a default run** (default seed, output into `demo/`). SAM Daybook's tests run this generator into a temp folder, and a test must not write into a sibling repository.
- **`company.json` lists every product either demo uses**, including the three department contracts as `<product> (<department>)`, and is byte-identical in `tools/demo/`, in SAM Daybook's `scripts/demo/` and in the shared `sam-demo-company` repository (github.com/connorfray/sam-demo-company), which holds the master. A test fails when a tracker title is not a product of its vendor, or a product is neither on the tracker nor on the deliberate off-tracker list.
- **`GET /api/ping`** answers `{"app": "sam-runway", "version", "profile"}` with no file read, so a sibling can tell which program holds a port. `profile` is `demo` only when every configured source path (enabled or not, `also_paths` too) sits inside the app's own `demo/` folder; anything else, or no path at all, is `real`, so a real config is never mistaken for the demo.
- **SAM Daybook's tracker headers are aliases.** `Quarter Due`, `Business Owner`, `Buyer`, `Contract Owner` and `Ticket Updated?` are extra spellings of this app's columns; `Renewal $` stands for the year's dollars only when there is no `FY<yy> $` header, and the basis label then reads "Renewal $" because the header names no year. This app's own header wins when a sheet has both.
- **`.gitignore` is anchored.** It said `demo/`, which also ignored `tools/demo/` and `docs/demo/`, so the first commit left out the demo generator and the demo snapshot and a fresh clone could not build the demo. It now ignores `/demo/`, `/data/` and `/snapshot/` at the top only.
- **`.gitattributes` covers the three shared files only** (`eol=lf`), so a byte comparison with the other repositories holds on any PC. Every other file keeps the repository's usual line-end handling, so nothing else is rewritten.

## Kept on purpose, and why the scanner may still flag them

- "REQ in Progress" (a tracker status), "service owner" (a tracker column), "(name)" (the redaction token and JavaScript parameters): generic words.
- A list of common first names in `server/privacy.py` and `tools/file_review/scrub_names.py`: the name pass needs it. It contains ordinary names only.
- Integration names: ServiceNow, Microsoft Entra, SharePoint, OneDrive, Excel, Power Automate, Claude Code.

## Open for the owner

- **Spend treemap grouping.** Two Spend widgets group by the tracker's reseller column under the label "Vendor", so resellers and the purchasing-card label appear next to vendors. This matches the original; a `vendor_group` field exists if a cleaner grouping is wanted.
- **Sweep column names.** The notice-sweep workbook keeps terse headers ("J after", "K after", "Basis (paper)") that refer to tracker columns. Renaming them needs the generator and the config changed together.
- **Other platforms.** Only Windows was tested.
