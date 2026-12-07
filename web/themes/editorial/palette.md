# Editorial palette (day / night edition)

The Editorial style's instance of the dataviz color method. Same roles and variable names as `web/styles.css`; the values live in `editorial.css` beside this file, scoped to `:root[data-style="editorial"]`. Night edition applies for `[data-theme="dark"]` and for the OS setting unless the viewer stamped `data-theme="light"` (the `:where(:not([data-theme="light"]))` guard, mirroring `styles.css`). Checked in headless Chrome at 1440px on every view and Settings in light and explicit dark, plus the first view with the OS set to dark and no theme stamp. A scope check confirms all 159 selectors start with `:root[data-style="editorial"]` (one of them as `:where(:root[data-style="editorial"]) a`, so the link ink stays at element specificity, as in Vivid) and the braces balance (128 / 128).

**The idea.** A business daily's market pages: warm salmon paper, ink-black type, serif headlines, hairline rules instead of shadows, and one restrained claret accent. The chrome carries almost no color; the data colors are muted, print-like hues (oxford blue, claret, violet, plum, ochre, sky, olive, teal) that still pass every gate. Status keeps the app's fixed steps and always ships with a glyph and a word.

- Day edition: pale salmon page, a slightly lighter paper for panels, warm near-black ink.
- Night edition: deep warm charcoal, never pure black, with paper-colored ink and paper-colored rules.

## Type

Local stacks only (the CSP blocks web fonts, and none are needed).

| Role | Stack | Used for |
|---|---|---|
| `--ed-serif` | "Iowan Old Style", Charter, "Bitstream Charter", Georgia, "Times New Roman", serif | masthead, view titles, panel titles, hero headline and standfirst, list headlines, drawer and modal titles |
| `--ed-figures` | "Iowan Old Style", Charter, Cambria, "Palatino Linotype", Georgia, "Times New Roman", serif, with `lining-nums proportional-nums` | KPI and hero figures, donut and stage counts, tooltip value |
| `--ed-sans` | "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif | body, tables, labels, kickers |

On Windows the serif resolves to Georgia (headlines) and Cambria (figures, because Georgia has old-style figures that read poorly at 30 to 42px); on a Mac both resolve to Iowan Old Style. Kickers (tile labels, table heads, nav, filter labels, the hero eyebrow) are 10.5 to 11.5px sans, uppercase, letter-spaced 0.08 to 0.14em.

The dataviz anti-pattern list advises the same sans for hero figures; Editorial departs from it on purpose, because the brief asked for serif figures as part of the newspaper look. The figures stay proportional (no `tabular-nums` on standalone values) and table numbers stay sans with `tabular-nums`.

## Surfaces (for the validator)

- Light chart surface (`--surface-1`): `#fff8f2`
- Dark chart surface (`--surface-1`): `#221e1b`

All contrast figures are WCAG ratios, listed as page / surface-1 / surface-2.

## Page, surfaces and ink

| Role | Variable | Light | Light contrast | Dark | Dark contrast | Gate |
|---|---|---|---|---|---|---|
| Page (paper) | `--page` | `#fcefe3` | | `#181513` | | |
| Panel / chart surface | `--surface-1` | `#fff8f2` | | `#221e1b` | | |
| Hover, code, wash | `--surface-2` | `#f4e1d1` | | `#2d2824` | | |
| Primary ink | `--text-primary` | `#1d1917` | 15.45 / 16.58 / 13.74 | `#f6eadc` | 15.34 / 13.96 / 12.30 | 4.5:1 |
| Secondary ink | `--text-secondary` | `#4b423c` | 8.67 / 9.31 / 7.71 | `#d9c9b8` | 11.25 / 10.24 / 9.02 | 4.5:1 |
| Muted ink | `--text-muted` | `#665a50` | 5.92 / 6.35 / 5.26 | `#b2a292` | 7.34 / 6.68 / 5.88 | 4.5:1 |
| Success text | `--success-text` | `#1d6b2a` | 5.83 / 6.26 / 5.19 | `#5cc96f` | 8.69 / 7.91 / 6.97 | 4.5:1 |
| Link ink (Editorial addition) | `--ed-link` | `#0b5d66` | 6.71 / 7.20 / 5.97 | `#7fd0d6` | 10.29 / 9.37 / 8.26 | 4.5:1 |
| Error text (Editorial addition) | `--ed-critical-ink` | `#a8192e` | 6.54 / 7.02 / 5.82 | `#ff9a9a` | 8.95 / 8.15 / 7.18 | 4.5:1 |

Every ink clears 4.5:1 on all three planes in both modes, muted included (lowest 5.26 light surface-2). Inverted ink (primary buttons, the active Customize button, tooltips, toasts) is page on primary: 15.45 light, 15.34 dark; the primary-button hover (page on secondary) is 8.67 / 11.25.

`--ed-link` exists because the base sheet colors links with `--series-1`, and text never wears a series color (dark slot 1 is also only 3.18:1). `--ed-critical-ink` exists because `.werror`, `.btn.danger`, `.alertbar b` and the modal error line use `--status-critical` as text, which is 3.44:1 on the dark surface.

## Chrome: rules, grid, focus

| Role | Variable | Light | Light contrast | Dark | Dark contrast | Note |
|---|---|---|---|---|---|---|
| Ink rule | `--ed-rule` | `#1d1917` | as primary ink | `#f6eadc` | as primary ink | masthead double rule (3px + 1px), 2px panel head, 1px under view titles, table heads and the last table row |
| Panel hairline | `--ed-hair` | ink at 18% | | paper at 16% | | panel sides, filter strip, callout tops |
| Gridline | `--grid` | `#ebd8c8` | 1.22 / 1.31 / 1.09 | `#38322d` | 1.44 / 1.31 / 1.15 | solid, recessive |
| Baseline / axis | `--baseline` | `#c6ad99` | 1.89 / 2.03 / 1.68 | `#5a5048` | 2.32 / 2.11 / 1.86 | one step stronger than grid |
| Outline | `--ring` / `--ring-strong` | ink at 16% / 42% | | paper at 16% / 40% | | inputs, buttons |
| Focus ring | `--focus` | `#0b5d66` | 6.71 / 7.20 / 5.97 | `#7fd0d6` | 10.29 / 9.37 / 8.26 | 2px, offset 2px; non-text gate 3:1 |
| Claret accent | `--ed-accent` | `#981238` | 7.50 / 8.05 / 6.67 | `#da6881` | 5.43 / 4.95 / 4.36 | rules and small blocks only (active tab bar, hero kicker block, blockquote rule), never text |
| Status neutral | `--status-neutral` | `#7a6d63` | 4.43 / 4.76 / 3.94 | `#998a7c` | 5.44 / 4.95 / 4.36 | warm gray mark |
| Other / fold | `--series-other` | `#b9a493` | 2.27 on surface-1 | `#5e544c` | 2.24 on surface-1 | recessive on purpose; Other is always labeled |

No card shadows. `--shadow` is kept only for popovers (search results, drawer, modal, tooltip, toasts). Radii are 0 on panels, tiles, drawer and modal, 2px on buttons, inputs, badges and chips.

## Categorical palette

Eight print-like hues in one fixed order shared by both modes; the dark column is the same family stepped for the dark band.

| Slot | Hue | Light | L / C | contrast on surface-1 | Dark | L / C | contrast on surface-1 |
|---|---|---|---|---|---|---|---|
| 1 | oxford blue | `#3956ae` | 0.480 / 0.145 | 6.41 | `#3368d0` | 0.540 / 0.171 | 3.18 |
| 2 | claret | `#981238` | 0.441 / 0.165 | 8.05 | `#da6881` | 0.660 / 0.144 | 4.95 |
| 3 | violet | `#8c69dd` | 0.610 / 0.170 | 3.85 | `#9b79ee` | 0.661 / 0.170 | 5.01 |
| 4 | plum rose | `#942578` | 0.470 / 0.170 | 7.14 | `#b04b80` | 0.560 / 0.144 | 3.28 |
| 5 | ochre | `#a7850e` | 0.631 / 0.126 | 3.32 | `#b68a36` | 0.660 / 0.113 | 5.26 |
| 6 | sky | `#1296d6` | 0.640 / 0.139 | 3.14 | `#1090cd` | 0.621 / 0.134 | 4.64 |
| 7 | olive | `#436804` | 0.471 / 0.125 | 6.20 | `#6b7f09` | 0.561 / 0.131 | 3.67 |
| 8 | teal | `#1094a0` | 0.609 / 0.102 | 3.46 | `#14a6ac` | 0.660 / 0.109 | 5.58 |
| other | warm gray | `#b9a493` | | 2.27 | `#5e544c` | | 2.24 |

Results (full validator outputs below):

- Adjacent pairlist (stacks, bars, lines): **every check PASSes in both modes, no WARN.** Worst adjacent CVD Delta E **16.6 light / 16.3 dark** (target 8). Worst adjacent normal-vision Delta E **19.2 / 17.9** (floor 15). All 8 slots clear **3:1** on their surface in both modes, so there is no contrast-relief obligation.
- All-pairs (scatter, risk map, small multiples): the **first three slots** (oxford blue, claret, violet) pass in both modes: CVD 10.7 light / 8.9 dark, normal 15.2 / 15.4. The series cap for those forms is three; past three, fold to Other or facet.
- Across all eight, the closest unsimulated pairs are sky vs teal (8.3 light, 9.3 dark, slots 6 and 8) and claret vs plum rose (9.9 light, slots 2 and 4); the order never puts either pair side by side.
- Restrained by design: mean OKLCH chroma 0.143 light / 0.140 dark (Vivid 0.181 / 0.180), with the brightest slot capped at C 0.171.

### How the hues and the order were chosen

Per `color-formula.md`. Each family (OKLCH hue: blue 262, claret 8, violet 300, rose 340, ochre 80, sky 228, olive 125, teal 205, each with a plus or minus 10 degree allowance) was stepped in 0.02 lightness steps inside the mode's band, at up to 97% of the sRGB gamut chroma capped at 0.17 (so nothing goes neon on paper), keeping only steps at 3.08:1 or better on the surface and at **Delta E 10 or more from every status color**. Light slot 1 and claret were held to L 0.42 to 0.50 (an oxford-blue and claret read), sky to 0.58 to 0.68 so it never doubles slot 1. A simulated-annealing search (40 restarts) then picked the step per family per mode and the order of slots 3 to 8, maximizing the minimum adjacent CVD Delta E across both modes under the normal-vision floor and a first-three all-pairs gate. Slot 1 is fixed to oxford blue because the app reads `--series-1` as the default view accent and the primary series; slot 2 is fixed to claret, the house accent. Claret was then nudged from L 0.42 to 0.441 to sit inside the validator's light band.

## Sequential hue

Single hue **petrol** (OKLCH hue 222), between the teal and sky slots and away from slot 1, so a heatmap does not read as series 1. Light runs light to dark; dark flips the anchor so step 100 sits nearest the surface.

| Step | Light | L | contrast on surface-1 | Dark | L | contrast on surface-1 |
|---|---|---|---|---|---|---|
| 100 | `#ceecf7` | 0.925 | 1.18 | `#083c4a` | 0.331 | 1.38 |
| 250 | `#6ab7d1` | 0.739 | 2.14 | `#17647a` | 0.469 | 2.47 |
| 450 | `#2184a0` | 0.571 | 4.10 | `#2a9aba` | 0.639 | 5.06 |
| 600 | `#0f5062` | 0.401 | 8.52 | `#88d0e9` | 0.819 | 9.65 |

- Ordinal use (discrete ordered marks): steps 250, 450, 600 pass `--ordinal` in both modes (light end 2.14:1 light, 2.47:1 dark; floor 2:1; hue spread 0 degrees).
- Sequential use (continuous magnitude) adds step 100, which recedes toward the surface because it means near zero. The 4-step run passes monotone lightness, step gaps and single hue; its light-end gate FAILs by design, the exemption the method gives the 100 step for sequential use (Vivid, Pixel and the reference palette carry the same FAIL). Step 100 is also the selected-row wash, so it has to stay pale: `--text-primary` on it is 14.09:1 light / 10.09:1 dark. This is the only FAIL in the file and it was left on purpose.
- No `--seq-700`: the treemap's fifth step falls back to its own mix of step 600 and the primary ink.

## Status palette (fixed, never themed)

The app's steps are kept unchanged in both modes. Status always ships with a glyph and a word; color never carries the meaning alone.

| Role | Hex | Light contrast | Dark contrast | Nearest categorical slot (unsimulated Delta E), light / dark |
|---|---|---|---|---|
| good | `#0ca30c` | 2.97 / 3.19 / 2.64 | 5.42 / 4.93 / 4.35 | ochre 16.5 / olive 11.7 |
| warning | `#fab219` | 1.62 / 1.74 / 1.44 | 9.91 / 9.02 / 7.95 | ochre 18.6 / ochre 15.9 |
| serious | `#ec835a` | 2.34 / 2.51 / 2.08 | 6.89 / 6.27 / 5.53 | ochre 14.0 / claret 10.0 |
| critical | `#d03b3b` | 4.25 / 4.57 / 3.78 | 3.78 / 3.44 / 3.03 | claret 14.1 / claret 10.7 |
| neutral | light `#7a6d63`, dark `#998a7c` | 4.43 / 4.76 / 3.94 | 5.44 / 4.95 / 4.36 | warm gray, not a hue |

- Distinct from the categorical slots: every status color is at least **10.0** from every slot (the search rejected any step closer than 10). There is no green, yellow, orange or red series slot.
- Light: good, warning and serious are below 3:1 on the paper by design (as in the reference palette); the glyph and word pairing is the mitigation.

### KPI severity flags

Editorial turns the base sheet's 7px dot into a 17px square block before the figure (no radius, like a printed bullet), with one glyph per level, and adds the level word after the figure in a letter-spaced kicker:

| Tile | Block | Glyph | Contrast |
|---|---|---|---|
| `.critical` | `--status-critical` | "!" white | 4.80 |
| `.serious` | `--status-serious` | filled triangle (U+25B2) `#1d1917` | 6.61 |
| `.warning` | `--status-warning` | open triangle (U+25B3) `#1d1917` | 9.51 |
| `.good` | `--status-good` | check (U+2713) `#1d1917` | 5.20 |

The word ("Critical", "Serious", "Warning", "Good") is 10.5px bold uppercase in `--text-secondary` (8.67 light / 11.25 dark on the page, more on surface-1). Tiles rendered by other widgets without a `.flag` span still get the word. The block is `aria-hidden` (set by `kpi.js`) and the tile's `aria-label` already carries the level.

### Badge tints

The base sheet mixes the status color into the surface. Editorial sets `--text-primary` on the tinted badges inside tables too (the base `table.data .badge` rule otherwise leaves them in secondary ink). Both inks on the tint over surface-1:

| Badge | Light tint | primary | secondary | Dark tint | primary | secondary |
|---|---|---|---|---|---|---|
| good (18%) | `#d3e9c9` | 13.52 | 7.59 | `#1e3618` | 11.10 | 8.14 |
| warning (28%) | `#fee4b5` | 14.11 | 7.92 | `#5e471a` | 7.41 | 5.43 |
| serious (26%) | `#fadaca` | 13.25 | 7.44 | `#57382b` | 8.83 | 6.48 |
| critical (20%) | `#f6d2cd` | 12.48 | 7.01 | `#452421` | 11.60 | 8.51 |
| info (16% slot 1) | `#dfdee7` | 13.08 | 7.34 | `#252a38` | 12.08 | 8.86 |

## The front-page lead (hero widget)

No box and no gradient: the hero sits on the page between a 4px ink rule and a 1px ink rule. A claret block precedes the uppercase kicker (`.hero-eyebrow`), the headline is 42px serif, the standfirst 17px italic serif, the figures are ruled columns (a 1px ink rule over each number), and the callouts are "in brief" items under a hairline with a kicker label and a bold serif line. hero.js hooks: `--hero-ink` primary ink, `--hero-ink-2` secondary ink, callout background and ring transparent. Every ink in the hero is a text token on the page, so the contrast figures above apply.

## Validator outputs

`validate_palette.py` from the dataviz color method (Python twin), run on the final values with `PYTHONIOENCODING=utf-8`. Dashes in the tool's output are shown as hyphens.

```
$ python validate_palette.py #3956ae,#981238,#8c69dd,#942578,#a7850e,#1296d6,#436804,#1094a0 --mode light --surface #fff8f2

Palette (light, surface #fff8f2, categorical): 8 slots
  [PASS] Lightness band         all 8 inside L 0.43-0.77
  [PASS] Chroma floor           all 8 >= 0.1
  [PASS] CVD separation         worst adjacent #942578↔#8c69dd ΔE 16.6 (deutan) · tritan 16.7
  [PASS] Normal-vision floor    worst adjacent #942578↔#8c69dd ΔE 19.2 (normal)
  [PASS] Contrast vs surface    all 8 >= 3:1

  → ALL CHECKS PASS  (CVD in the 6-8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
  scope: categorical palettes only. For a lone status/text color check WCAG text contrast; for a sequential ramp, lightness monotonicity.

(exit 0)

$ python validate_palette.py #3956ae,#981238,#8c69dd --mode light --surface #fff8f2 --pairs all

Palette (light, surface #fff8f2, categorical): 3 slots
  [PASS] Lightness band         all 3 inside L 0.43-0.77
  [PASS] Chroma floor           all 3 >= 0.1
  [PASS] CVD separation         worst all-pairs #8c69dd↔#3956ae ΔE 10.7 (protan) · tritan 14.1
  [PASS] Normal-vision floor    worst all-pairs #8c69dd↔#3956ae ΔE 15.2 (normal)
  [PASS] Contrast vs surface    all 3 >= 3:1

  → ALL CHECKS PASS  (CVD in the 6-8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
  scope: categorical palettes only. For a lone status/text color check WCAG text contrast; for a sequential ramp, lightness monotonicity.

(exit 0)

$ python validate_palette.py #3368d0,#da6881,#9b79ee,#b04b80,#b68a36,#1090cd,#6b7f09,#14a6ac --mode dark --surface #221e1b

Palette (dark, surface #221e1b, categorical): 8 slots
  [PASS] Lightness band         all 8 inside L 0.48-0.67
  [PASS] Chroma floor           all 8 >= 0.1
  [PASS] CVD separation         worst adjacent #da6881↔#3368d0 ΔE 16.3 (protan) · tritan 12.2
  [PASS] Normal-vision floor    worst adjacent #b04b80↔#9b79ee ΔE 17.9 (normal)
  [PASS] Contrast vs surface    all 8 >= 3:1

  → ALL CHECKS PASS  (CVD in the 6-8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
  scope: categorical palettes only. For a lone status/text color check WCAG text contrast; for a sequential ramp, lightness monotonicity.

(exit 0)

$ python validate_palette.py #3368d0,#da6881,#9b79ee --mode dark --surface #221e1b --pairs all

Palette (dark, surface #221e1b, categorical): 3 slots
  [PASS] Lightness band         all 3 inside L 0.48-0.67
  [PASS] Chroma floor           all 3 >= 0.1
  [PASS] CVD separation         worst all-pairs #9b79ee↔#3368d0 ΔE 8.9 (protan) · tritan 13.1
  [PASS] Normal-vision floor    worst all-pairs #9b79ee↔#3368d0 ΔE 15.4 (normal)
  [PASS] Contrast vs surface    all 3 >= 3:1

  → ALL CHECKS PASS  (CVD in the 6-8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
  scope: categorical palettes only. For a lone status/text color check WCAG text contrast; for a sequential ramp, lightness monotonicity.

(exit 0)

$ python validate_palette.py #6ab7d1,#2184a0,#0f5062 --mode light --surface #fff8f2 --ordinal

Palette (light, surface #fff8f2, ordinal ramp): 3 slots
  [PASS] Lightness monotone     steps read light→dark
  [PASS] Adjacent ΔL            all gaps >= 0.06
  [PASS] Light-end contrast     #6ab7d1 at 2.14:1 vs surface
  [PASS] Single hue             hue spread 0°

  → ALL CHECKS PASS  (ordinal: one hue, monotone L, visible step gaps, light end clears surface)
(exit 0)

$ python validate_palette.py #ceecf7,#6ab7d1,#2184a0,#0f5062 --mode light --surface #fff8f2 --ordinal

Palette (light, surface #fff8f2, ordinal ramp): 4 slots
  [PASS] Lightness monotone     steps read light→dark
  [PASS] Adjacent ΔL            all gaps >= 0.06
  [FAIL] Light-end contrast     #ceecf7 at 1.18:1 vs surface - below 2:1 floor
  [PASS] Single hue             hue spread 0°

  → FAILED - fix the marked checks  (ordinal: one hue, monotone L, visible step gaps, light end clears surface)
(exit 1)

$ python validate_palette.py #17647a,#2a9aba,#88d0e9 --mode dark --surface #221e1b --ordinal

Palette (dark, surface #221e1b, ordinal ramp): 3 slots
  [PASS] Lightness monotone     steps read light→dark
  [PASS] Adjacent ΔL            all gaps >= 0.06
  [PASS] Light-end contrast     #17647a at 2.47:1 vs surface
  [PASS] Single hue             hue spread 0°

  → ALL CHECKS PASS  (ordinal: one hue, monotone L, visible step gaps, light end clears surface)
(exit 0)

$ python validate_palette.py #083c4a,#17647a,#2a9aba,#88d0e9 --mode dark --surface #221e1b --ordinal

Palette (dark, surface #221e1b, ordinal ramp): 4 slots
  [PASS] Lightness monotone     steps read light→dark
  [PASS] Adjacent ΔL            all gaps >= 0.06
  [FAIL] Light-end contrast     #083c4a at 1.38:1 vs surface - below 2:1 floor
  [PASS] Single hue             hue spread 1°

  → FAILED - fix the marked checks  (ordinal: one hue, monotone L, visible step gaps, light end clears surface)
(exit 1)
```

Every categorical run passes with no WARN. The two FAILs are the step-100 light-end gate on the full sequential run, explained under Sequential hue; the same ramps without step 100 pass as ordinal ramps.

## Notes for the rest of the app

- Editorial ignores the per-view `--accent`; the house claret is the only chrome color. Views keep their accent for any widget that reads it.
- Widgets need nothing Editorial-specific: they use the role tokens and classes, and Editorial re-points them. `.donut-total` and `.stages-count` pick up the serif figures by class.
- Nav icons and view icons stay hidden (the base default); a newspaper section bar reads better as words.
- The freshness strip, when enabled, gets squared tags and a focus ring on the tag (the base `.chip button { all: unset; }` drops the button's own ring).
