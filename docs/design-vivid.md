# Vivid style and the operator layout

This note is the design brief for the Vivid style and the six chart widgets that came with it (hero, donut,
stages, treemap, columns, riskmap). It is written for whoever extends the dashboard next.

## 1. Start from the questions, not the layout

Every view answers one of the questions a software asset management team asks every morning. A panel that
answers none of them is cut.

| Question | Where it is answered |
|---|---|
| Is the portfolio healthy? | **Today**: hero banner (what is due, what is at risk, what is unknown), risk map |
| Where is the bottleneck? | **Renewals**: stages strip (how many titles sit in each window), owner workload, fields to fix |
| What changed? | **Today** and **Files**: changes since the previous sheet, new paper found in shared folders |
| What action should someone take? | **Today**: action queue; **Title**: brief bottom line, deadlines, open gaps |
| Where is the money? | **Spend**: renewal wave by month, vendor treemap, movers |
| Is the paper behind it? | **Paper** and **Files**: evidence coverage, confirmations and contradictions from folder reviews |

Sections follow a common dashboard order: overview (Today), performance (Renewals pipeline), resources
(Spend), then service-specific views (Title, Paper, Files, ServiceNow, Seats, Hygiene, Register, Other).
Common filters are view filters ("variables"): owner, fiscal quarter, vendor search, window in days.

## 2. The Vivid look

Vivid is one of the styles beside Classic (`standard`), Pixel, Editorial and Blueprint. It is chosen in the
header selector, in Settings, with `?style=vivid`, or as the default with `"style": "vivid"` in
`config/dashboard.json`. Everything it changes lives in `web/themes/vivid/vivid.css`, scoped to
`:root[data-style="vivid"]`, so the other styles are untouched. The data colors stay validated; the extra
color is chrome:

- a **brand gradient banner** (brand blue into violet and magenta) behind the title bar and the hero widget;
- **per-view accents**: each view sets `"accent": "c1".."c8"` and an `"icon"`; the app puts `--accent` on
  `<main>` and on each nav link, and Vivid tints the active tab, the view title and a 3px band on top of
  every widget card with it;
- **icon tiles**: KPI tiles get a round icon chip in the tile's severity or accent color, values stay in
  text ink (text never wears a series color);
- softer cards (16px radius, layered shadow), a faint color wash on the page background;
- marks stay thin (bars 14px, 2px gaps, 4px rounded ends); large areas (treemap cells) use tints, not
  saturated fills.

Status colors are reserved for good / warning / serious / critical and always ship with an icon and a word.
Categorical hues are assigned in fixed order c1..c8 and follow the entity, never its rank.

## 3. Tokens

Vivid re-points the existing roles (`--page`, `--surface-1`, `--surface-2`, `--text-*`, `--grid`,
`--baseline`, `--ring*`, `--shadow`, `--series-1..8`, `--series-other`, `--seq-*`, `--status-*`) for light
and dark, validated with the palette validator (`palette.md` beside the CSS holds the report). It adds:

| Token | Use |
|---|---|
| `--accent` | set per view by the app (falls back to `--series-1`) |
| `--brand-grad` | the banner gradient (title bar, hero) |
| `--brand-ink` | text on the banner (white, 4.5:1 or better on every stop) |
| `--card-radius`, `--card-shadow` | widget cards |
| `--wash` | the page background wash |

To rebrand, change `--brand-grad` in `vivid.css` and re-check that white text keeps 4.5:1 on every stop.

## 4. Chart widgets added with Vivid

All six follow `docs/widget-contract.md`: `SAM.query` for records, `SAM.aggregate` for groups, a Table
button twin (`tableView: true`), tooltips on every mark with keyboard focus, a legend whenever there are two
or more series, the shared click rules (`SAM.chartClick`: records modal, filter, param, view, or the
title of a single entity), no `innerHTML`, ES2015, no long dashes. They work in every style.

| Widget | Job | Key config |
|---|---|---|
| `hero` | the headline band: greeting, as-of line, 3 to 6 big figures, up to 3 callouts | `headline`, `tiles` (kpi tiles), `callouts` |
| `donut` | part-to-whole at a glance, 6 segments at most | `group_by`, `aggregate`, `colors`, `center_label` |
| `stages` | an ordered pipeline (time windows, workflow states) with count and money per stage | `field`, `stages` [{value, label, color}], `sum_field` |
| `treemap` | where the money is, by vendor or title, colored by an ordered or categorical field | `group_by`, `size` {fn, field}, `color_by`, `color_mode` |
| `columns` | a wave over time: amounts or counts per month or fiscal quarter, stacked by a field | `date_field`, `bucket`, `range`, `aggregate`, `stack_by` |
| `riskmap` | what to act on: days until a date against the amount, colored by readiness | `x_field`, `y_field`, `color_by`, `zone` |

## 5. Pointing it at shared folders

Every source in `config/sources.json` is a path. A folder that is shared through a sync client (OneDrive or
SharePoint, for example) appears as an ordinary local path once it is synced to the PC, and the loaders read it
unchanged. The folder review pipeline (`tools/file_review/`) writes its register into `data/registers/`, where
the `file_review` loader picks it up on the next refresh.
