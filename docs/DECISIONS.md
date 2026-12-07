# Decisions

Decisions made while turning a private, single-team dashboard into the public SAM Runway. Each entry says what was decided and why, so the owner can reverse it.

## Identity

- **Name.** The product is "SAM Runway". The name lives in `server/util.py` (`APP_NAME`, `APP_SLUG`, `SNAPSHOT_STEM`) and in `config/dashboard.json` (`title`). The web app falls back to the same name when the config has no title. The repository folder keeps its working name.
- **`SAM` stays as the JavaScript namespace.** The browser global `SAM`, the `sam.*` localStorage keys, `sam:` DOM events, the "SAM Pixel" font and the quokka mascot "Sam" are kept. SAM (software asset management) is a neutral industry term and the family name; renaming the global would touch thousands of lines for no gain.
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
- **A fiscal helper bug fixed:** `util.fiscal_year` returned the following year for every month when the fiscal year starts in January.

## The demo

- **One shared fictional company.** All demo data comes from `tools/demo/company.json` (Larkfield Group), the same file the other SAM family demos use. No other vendor or people names are invented by the generator; a few extra products were added under listed vendors to reach 74 titles.
- **`demo/` is generated, not committed.** Dates are relative to the day the generator runs and file modified times carry meaning, and git preserves neither. `docs/demo/index.html` is a committed standalone snapshot for static hosting; rebuild it with `server/app.py build` and copy `snapshot/SAM_Runway_latest.html` over it.
- **The demo tracker is a plain workbook** (`demo/tracker/FY<yy> Renewals Tracker_<m>.<d>.<yy>.xlsx`, sheet `Renewals`) so other tools can read it as a renewal-dates feed.

## Kept on purpose, and why the scanner may still flag them

- "REQ in Progress" (a tracker status), "service owner" (a tracker column), "(name)" (the redaction token and JavaScript parameters): generic words.
- A list of common first names in `server/privacy.py` and `tools/file_review/scrub_names.py`: the name pass needs it. It contains ordinary names only.
- Integration names: ServiceNow, Microsoft Entra, SharePoint, OneDrive, Excel, Power Automate, Claude Code.

## Open for the owner

- **License.** None chosen; no LICENSE file is included.
- **Repository name.** The folder is still the working name.
- **Changes list and the privacy pass.** In the "what changed" list, a change to a person-valued field shows as "(name) to (name)". Either add `old` and `new` to `redact_keep_fields` or stop tracking `service_owner` in `snapshots`.
- **Spend treemap grouping.** Two Spend widgets group by the tracker's reseller column under the label "Vendor", so resellers and the purchasing-card label appear next to vendors. This matches the original; a `vendor_group` field exists if a cleaner grouping is wanted.
- **Sweep column names.** The notice-sweep workbook keeps terse headers ("J after", "K after", "Basis (paper)") that refer to tracker columns. Renaming them needs the generator and the config changed together.
- **Other platforms.** Only Windows was tested.
