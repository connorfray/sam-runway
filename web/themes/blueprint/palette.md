# Blueprint palette (dark cyanotype / light whiteprint)

The Blueprint style's instance of the dataviz color method. Same roles and variable names as `web/styles.css`; the values live in `blueprint.css` beside this file, scoped to `:root[data-style="blueprint"]`. Light (the whiteprint) is the base block; dark (the cyanotype) applies for `[data-theme="dark"]` and for the OS dark setting unless the viewer stamped `data-theme="light"` (the `:where(:not([data-theme="light"]))` guard, mirroring `styles.css` and `vivid.css`). Both dark blocks are identical.

**The idea.** An engineering drawing. Dark is deep Prussian-blue drafting paper with a fine light grid and pale cyan line work; light is off-white paper with a faint blue grid and navy line work. The chrome is line work, not color: double-ruled sheets with crop-mark corner ticks, title-block headers in monospace caps over a dimension line, numbered sheet tabs, spec-callout tiles with a balloon. The data colors are warm and light hues chosen to stand off the blue paper, and they go through the same gates as every other style. Status keeps its meaning and always ships with a glyph and a word.

Fonts: monospace (`"Cascadia Mono", Consolas, ui-monospace`) for labels, kickers, tab names, tile figures and the hero title; sans (`"Segoe UI", system-ui`) for body copy, table cells and descriptions. No web fonts, no URLs.

## Surfaces (for the validator)

- Dark chart surface (`--surface-1`): `#0c2c52`
- Light chart surface (`--surface-1`): `#fbfaf5`

All contrast figures are WCAG ratios, listed as page / surface-1 / surface-2.

## Page, surfaces and ink

| Role | Variable | Dark | Dark contrast | Light | Light contrast | Gate |
|---|---|---|---|---|---|---|
| Page plane (gridded paper) | `--page` | `#113a66` | | `#f3f1e8` | | |
| Sheet / chart surface | `--surface-1` | `#0c2c52` | | `#fbfaf5` | | |
| Hover, tab, callout fill | `--surface-2` | `#15406d` | | `#ecebe1` | | |
| Primary ink | `--text-primary` | `#f2f8ff` | 10.79 / 13.12 / 9.89 | `#0d2342` | 13.89 / 15.04 / 13.12 | 4.5:1 |
| Secondary ink | `--text-secondary` | `#c6ddf2` | 8.25 / 10.03 / 7.57 | `#2c4669` | 8.49 / 9.19 / 8.02 | 4.5:1 |
| Muted ink | `--text-muted` | `#a6c4e1` | 6.37 / 7.75 / 5.84 | `#4b6385` | 5.42 / 5.87 / 5.12 | 4.5:1 |
| Success text | `--success-text` | `#74e09a` | 7.07 / 8.59 / 6.48 | `#1b7438` | 5.15 / 5.58 / 4.87 | 4.5:1 |
| Link ink (Blueprint addition) | `--bp-link` | `#a8dcff` | 7.88 / 9.58 / 7.22 | `#1a56a0` | 6.44 / 6.97 / 6.08 | 4.5:1 |
| Error text (Blueprint addition) | `--bp-critical-ink` | `#ffa3a3` | 6.05 / 7.36 / 5.55 | `#b0261e` | 5.91 / 6.40 / 5.58 | 4.5:1 |
| Inverse ink on inverse fill (primary and active buttons) | `--bp-inverse-ink` on `--bp-inverse-bg` | `#0c2c52` on `#f2f8ff` | 13.12 | `#fbfaf5` on `#0d2342` | 15.04 | 4.5:1 |
| White on error toast | `--bp-err-bg` | `#9e1f24` | 7.85 | `#9e1f24` | 7.85 | 4.5:1 |

Every ink clears 4.5:1 on all three planes in both modes. `--bp-link` exists because the base sheet colors links with `--series-1`, a mark color; `--bp-critical-ink` because `.werror`, `.btn.danger`, `.alertbar b` and the modal error line use `--status-critical` as text (light `#d9302c` is 4.21 on the page). The base primary button draws white on `--series-1`; Blueprint draws it as an inverse fill in text ink instead, so text never wears a series color.

### The grid texture

Drawn on `body` only, as four 1px linear-gradients (20px minor, 100px major). Sheets, tables, chart plots, the title bar and the nav are opaque surfaces, so the grid never sits behind data or table text. Strength:

| Mode | Minor | Major | Worst pixel (both lines crossing) | Muted ink there | Secondary ink there | Primary ink there |
|---|---|---|---|---|---|---|
| Dark | `rgba(169,210,255,0.045)` | `rgba(169,210,255,0.08)` | `#244d79` | 4.81 | 6.23 | 8.14 |
| Light | `rgba(31,90,170,0.045)` | `rgba(31,90,170,0.08)` | `#d9dee0` | 4.52 | 7.08 | 11.58 |

So even a glyph pixel landing on a grid crossing keeps 4.5:1 for every ink. (A first pass at 0.13 / 0.07 dark took muted to 3.78 at crossings; the grid was softened and dark muted lifted from `#9bbcdc` to `#a6c4e1`.)

## Chrome: line work, grid, focus

| Role | Variable | Dark | Dark contrast | Light | Light contrast | Note |
|---|---|---|---|---|---|---|
| Line work (frames, active tab, dimension lines) | `--bp-line` | `#a9cdef` | 6.96 / 8.46 / 6.38 | `#1f3f6b` | 9.37 / 10.14 / 8.85 | non-text 3:1 |
| Soft line work (inner rule, tile edges, inputs) | `--bp-line-soft` | `#4f7cab` | 2.64 / 3.21 / 2.42 | `#8ea3bf` | 2.28 / 2.47 / 2.15 | decorative second rule; inputs also carry a label |
| Corner ticks | `--bp-tick` | `#cfe6ff` | | `#1f3f6b` | | decorative |
| Chart gridline | `--grid` | `#234d7a` | 1.33 / 1.61 / 1.22 | `#dfe3e6` | 1.14 / 1.24 / 1.08 | recessive by design |
| Baseline / axis | `--baseline` | `#5683b0` | 2.89 / 3.52 / 2.65 | `#a7b5c6` | 1.84 / 2.00 / 1.74 | one step stronger than grid |
| Focus ring | `--focus` | `#ffd166` | 8.00 / 9.72 / 7.33 | `#1d5fbf` | 5.39 / 5.84 / 5.10 | amber on the cyanotype, like a markup pencil |
| Status neutral | `--status-neutral` | `#8fadcb` | 4.95 / 6.01 / 4.54 | `#5f7088` | 4.46 / 4.83 / 4.22 | gray-blue, not a hue |
| Other / fold | `--series-other` | `#4d6f93` | 2.20 / 2.68 / 2.02 | `#b3bcc8` | 1.70 / 1.84 / 1.60 | recessive on purpose; Other is always labeled |
| `--ring` / `--ring-strong` | | `rgba(169,205,239,0.30 / 0.55)` | | `rgba(31,63,107,0.28 / 0.50)` | | used by base rules Blueprint does not restyle |

## Categorical series (validated)

Fixed slot order, same hue families in both modes; dark steps sit at OKLCH L 0.58 to 0.67 so every slot clears 3:1 on the blue sheet (most blues at that lightness fail, so the set leans warm and light, with sky, violet and ultramarine kept bright enough to pass).

| Slot | Family | Dark | Light |
|---|---|---|---|
| 1 | orange | `#e16c10` | `#b4540a` |
| 2 | sky | `#0aa0d2` | `#158cb7` |
| 3 | olive | `#718509` | `#566609` |
| 4 | magenta | `#d14bca` | `#c33dbd` |
| 5 | ochre | `#b38c15` | `#9e7b0b` |
| 6 | violet | `#9754ed` | `#7429c3` |
| 7 | teal | `#19aa8e` | `#11957c` |
| 8 | ultramarine | `#386bfa` | `#3f73fe` |

The order came from a search over candidate hue orders (slot 1 pinned to orange) that maximized the worst adjacent CVD distance in both modes at once; red and green were left out of the series so status keeps them.

Validator (`scripts/validate_palette.py`, `PYTHONIOENCODING=utf-8`):

```
Palette (dark, surface #0c2c52, categorical): 8 slots
  [PASS] Lightness band         all 8 inside L 0.48-0.67
  [PASS] Chroma floor           all 8 >= 0.1
  [PASS] CVD separation         worst adjacent #19aa8e<->#9754ed ΔE 21.1 (deutan) · tritan 9.1
  [PASS] Normal-vision floor    worst adjacent #718509<->#0aa0d2 ΔE 23.1 (normal)
  [PASS] Contrast vs surface    all 8 >= 3:1
  -> ALL CHECKS PASS

Palette (light, surface #fbfaf5, categorical): 8 slots
  [PASS] Lightness band         all 8 inside L 0.43-0.77
  [PASS] Chroma floor           all 8 >= 0.1
  [PASS] CVD separation         worst adjacent #158cb7<->#b4540a ΔE 21.2 (deutan) · tritan 5.1
  [PASS] Normal-vision floor    worst adjacent #566609<->#158cb7 ΔE 22.0 (normal)
  [PASS] Contrast vs surface    all 8 >= 3:1
  -> ALL CHECKS PASS
```

(Range dashes and arrows in the validator's own output are rewritten here as hyphens and `<->`.) Worst adjacent CVD distance is 21.1 dark and 21.2 light, far above the 8 target; worst normal-vision neighbors 23.1 and 22.0, above the 15 floor.

## Sequential (one hue, a cyan-blue ramp)

| Step | Dark | OKLCH L | Light | OKLCH L |
|---|---|---|---|---|
| `--seq-100` | `#174a7c` | 0.403 | `#d5e7f6` | 0.919 |
| `--seq-250` | `#1f6ba6` | 0.512 | `#8ec0e6` | 0.786 |
| `--seq-450` | `#3b9cd8` | 0.663 | `#2f80bf` | 0.581 |
| `--seq-600` | `#94d2f3` | 0.833 | `#1a5283` | 0.428 |

Monotone in both modes (dark flips the anchor: low values sit near the paper, high values glow). `--seq-100` is also the selected-row fill: primary ink on it is 8.52 dark, 12.42 light.

## Status (fixed meaning, distinct from the series)

| Level | Dark | vs surface-1 | Light | vs surface-1 | Nearest series (normal ΔE) dark / light |
|---|---|---|---|---|---|
| good | `#4fd67a` | 7.50 | `#0ca30c` | 3.21 | teal 14.5 / teal 13.0 |
| warning | `#ffcc33` | 9.31 | `#fab219` | 1.76 | 21.1 / 21.7 |
| serious | `#ffa36b` | 7.15 | `#ec835a` | 2.52 | orange 14.2 / orange 15.7 |
| critical | `#ff5c6c` | 4.67 | `#d9302c` | 4.56 | orange 10.9 / orange 9.2 |

Light keeps the app's fixed steps for good, warning and serious (critical moves from `#d03b3b` to `#d9302c` to step away from the orange slot). Dark lifts every step above the series lightness band, so status fills read lighter than any series mark on the blue paper. Red against orange is the closest pair (9.2 to 10.9), which is why status never travels alone: KPI balloons carry a glyph (`!` critical, filled triangle serious, open triangle warning, check good) and the level word after the value; badges and date chips carry their word. On light, warning and serious sit below 3:1 by design (as in every style); the glyph and word are the mitigation.

Balloon glyph ink: dark `#0b2340` on every status disc (8.45 good, 10.49 warning, 8.06 serious, 5.27 critical); light `#0d2342` on good, warning and serious (4.68, 8.57, 5.96) and white on critical (4.76).

## Checks run

- Scope: a script stripped comments and confirmed all 160 selectors in `blueprint.css` start with `:root[data-style="blueprint"]` (one, the link-ink rule, uses `:where(:root[data-style="blueprint"]) a` so it stays at element specificity, the same pattern `vivid.css` uses). Braces balance (128 / 128). No `url(`, no em or en dashes.
- Headless Chrome at 1440px against a running server: every view and Settings, each in dark and light.
- Focus: `--focus` outlines are kept on every control; nav tabs and freshness chips get their own ring. Sticky table headers keep an opaque surface-1 fill. `prefers-reduced-motion: reduce` drops every transition. Print drops the grid and corner ticks; forced-colors drops the grid, ticks and the title-block stamp.
