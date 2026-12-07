# Vivid palette (light / dark)

The Vivid style's instance of the dataviz color method. Same roles and variable names as `web/styles.css`; the values live in `vivid.css` beside this file, scoped to `:root[data-style="vivid"]`. Dark applies for `[data-theme="dark"]` and for the OS setting unless the viewer stamped `data-theme="light"` (the `:where(:not([data-theme="light"]))` guard, mirroring `styles.css`). Cascade verified in headless Chrome for: light, explicit dark, OS dark, OS dark with a light stamp, and no `data-style` (Classic) and `data-style="pixel"` (both unchanged). After the six chart widgets landed, the live app was checked again at 1400px (Today, Renewals and Spend in Vivid light and dark, Today in Classic and Pixel), plus a drawer and a records modal in both modes. A review pass then re-ran the validator on the final hexes (same verdicts as below), parsed `vivid.css` to confirm every hex in this file matches it and that both dark blocks are identical, re-checked every contrast figure, walked the live app with the Tab key (every control shows a ring), checked OS dark through emulated media, printed Today to PDF, and confirmed Classic and Pixel resolve none of Vivid's rules; a scope check confirms all 153 selectors start with `:root[data-style="vivid"]`.

**The idea.** The extra color lives in the chrome (a brand blue to violet to magenta banner, per-view accents, icon chips, a faint page wash). The data colors are livelier than Classic but go through the same gates, and they pass with more margin than Classic does. Status keeps the app's fixed steps and always ships with an icon and a word.

- Light: white cards on a cool, faintly tinted page; deep navy ink.
- Dark: navy-indigo page and cards (never pure black), so the banner and the accents read as one family.

## Surfaces (for the validator)

- Light chart surface (`--surface-1`): `#ffffff`
- Dark chart surface (`--surface-1`): `#151a2e`

All contrast figures are WCAG ratios, listed as page / surface-1 / surface-2 unless noted.

## Page, surfaces and ink

| Role | Variable | Light | Light contrast | Dark | Dark contrast | Gate |
|---|---|---|---|---|---|---|
| Page plane | `--page` | `#f4f6fb` | | `#0b0e1c` | | |
| Card / chart surface | `--surface-1` | `#ffffff` | | `#151a2e` | | |
| Hover, code, tile wash | `--surface-2` | `#eef1f8` | | `#1e243d` | | |
| Primary ink | `--text-primary` | `#0f1430` | 16.70 / 18.06 / 15.97 | `#f4f6ff` | 17.80 / 15.97 / 14.16 | 4.5:1 |
| Secondary ink | `--text-secondary` | `#454b68` | 7.90 / 8.54 / 7.55 | `#c3c8de` | 11.55 / 10.37 / 9.19 | 4.5:1 |
| Muted ink (axis, captions) | `--text-muted` | `#5f6582` | 5.29 / 5.72 / 5.06 | `#9ea4c2` | 7.81 / 7.01 / 6.21 | 3:1, aim 4.5 |
| Success text (delta up good) | `--success-text` | `#08773a` | 5.23 / 5.66 / 5.01 | `#45c974` | 9.01 / 8.09 / 7.17 | 4.5:1 |
| Link ink (Vivid addition) | `--vv-link` | `#194fe3` | 5.94 / 6.42 / 5.68 | `#8db1ff` | 9.02 / 8.09 / 7.18 | 4.5:1 |
| Error text (Vivid addition) | `--vv-critical-ink` | `#b4232a` | 6.04 / 6.53 / 5.78 | `#ff8f8f` | 8.76 / 7.86 / 6.97 | 4.5:1 |

Every ink clears 4.5:1 on all three planes in both modes; muted clears 4.5:1 too (lowest 5.06 light surface-2). The page wash (below) costs at most a few hundredths: muted on the strongest wash corner is 4.84 light, 7.61 dark.

`--vv-link` exists because the base sheet colors links with `--series-1`, and dark slot 1 (`#2269f4`) is a mark color at 3.61:1, not a text color. `--vv-critical-ink` exists because `.werror`, `.btn.danger`, `.alertbar b` and the modal error line use `--status-critical` as text, which is 3.59:1 on the dark surface; Vivid points those four at the error ink instead (on the alert bar's pink wash it is 4.82 light, 7.77 dark).

### Text on accent tints

The app puts `--accent` (one of `--series-1..8`) on `<main>` and on each nav link. Vivid mixes it into `--surface-1` and keeps the ink in text tokens. Worst slot in each case:

| Mix | Used for | Light, worst slot | Dark, worst slot |
|---|---|---|---|
| 6% | table row hover, list item hover | primary 16.36 (magenta) | primary 14.71 (teal) |
| 7% | KPI tile background | primary 16.11, secondary 7.62, muted 5.11 (magenta) | primary 14.56, secondary 9.45, muted 6.39 (teal) |
| 8% | table header, nav hover | primary 15.87, secondary 7.51, muted 5.03 (magenta) | primary 14.25, secondary 9.24, muted 6.25 (teal) |
| 12% | KPI tile hover | primary 14.85, secondary 7.02, muted 4.71 (magenta) | primary 13.49, secondary 8.76, muted 5.92 (teal) |
| 16% | active nav tab | primary 13.91, secondary 6.58 (magenta) | primary 12.58, secondary 8.16 (teal) |
| 18% | view icon chip (emoji only) | primary 13.38 (magenta) | primary 12.12 (teal) |

## Chrome: grid, baseline, outlines, shadow, focus

| Role | Variable | Light | Light contrast | Dark | Dark contrast | Note |
|---|---|---|---|---|---|---|
| Gridline (hairline, solid) | `--grid` | `#e6e9f2` | 1.12 / 1.21 / 1.07 | `#262c47` | 1.40 / 1.26 / 1.12 | recessive by design |
| Baseline / axis | `--baseline` | `#c3c8d9` | 1.54 / 1.67 / 1.48 | `#3a4163` | 1.93 / 1.74 / 1.54 | one step stronger than grid |
| Soft outline | `--ring` | `rgba(15,20,48,0.08)` | | `rgba(255,255,255,0.08)` | | card and chip edge; the shadow does the lifting |
| Outline (inputs) | `--ring-strong` | `rgba(15,20,48,0.20)` | | `rgba(255,255,255,0.20)` | | |
| Focus ring | `--focus` | `#194fe3` | 5.94 / 6.42 / 5.68 | `#7ea6ff` | 8.03 / 7.21 / 6.39 | non-text gate 3:1; white on the banner |
| Status neutral | `--status-neutral` | `#666c8b` | 4.76 / 5.14 / 4.55 | `#8a90ae` | 6.11 / 5.48 / 4.86 | gray, not a hue |
| Other / fold | `--series-other` | `#a9aec2` | 2.04 / 2.21 / 1.95 | `#4f5674` | 2.67 / 2.39 / 2.12 | recessive on purpose; Other is always labeled |

Vivid additions: `--card-radius` 16px; `--card-shadow` three soft layers in light (`0 1px 2px`, `0 4px 12px`, `0 16px 36px`, navy at 5 to 7%), a faint top highlight plus black shadows in dark; `--shadow` (popovers) one step deeper. `--wash` is four large radial glows (brand blue top left 6%, magenta top right 5%, violet bottom right 4.5%, teal bottom left 4%) fixed to the viewport; dark uses 2.5 to 3.5%.

## Brand gradient and glass

`--brand-grad: linear-gradient(120deg, #0b3a75 0%, #1a4fd0 38%, #6a2bd6 72%, #a8177a 100%)`, ink `--brand-ink: #ffffff`. Used by the title bar, the hero widget, primary buttons, and the thin line under the drawer header. Checked on the four stops and on 31 interpolated samples (10 per segment, sRGB, as browsers blend):

| Pair | Where | Worst contrast |
|---|---|---|
| white on each stop | title, buttons, hero title | `#0b3a75` 11.19, `#1a4fd0` 6.83, `#6a2bd6` 7.17, `#a8177a` 6.84 (min over samples 6.83) |
| white at 80% | `.brand .sub` | 4.85 |
| white at 90% | hero eyebrow, sub, footer | 5.78; over a 6% decorative circle 5.19 |
| white on 14% glass | search, buttons, style selector, hero tiles and callouts | 5.07 |
| white on 18% glass | control hover | 4.66 |
| white at 92% on 14% glass | search placeholder | 4.56 |
| white on 14% glass over a 6% circle | worst hero tile spot | 4.54 |
| white focus ring on the gradient | non-text, 3:1 | 6.83 |
| `#0b3a75` on white | active Customize button | 11.19 |

So glass stays at 14% (hover 18% in the bar; hero tiles change their border on hover, not their fill), the hero's decorative circles stop at 6% and sit in opposite corners, and every label inside glass is full white rather than a softer white. Figures are for 8-bit compositing, as browsers blend (a float blend reads 0.01 to 0.03 higher).

The hero and primary buttons keep a transparent 1px border, so their gradient is drawn with `background-origin: border-box`. Without it the gradient is sized to the padding box and tiles into the border, which put a magenta hairline on the hero's left edge and a navy one on its right and bottom.

On paper: browsers drop backgrounds when printing, which would leave the hero's white ink on white. The hero and the KPI tiles (their chips) set `print-color-adjust: exact`, so they print as on screen; everything else prints in ink on white. In forced-colors mode the system repaints the gradient and glass, and the style selector falls back to its native arrow (its drawn arrow is a white image that would vanish on a white Canvas).

## Categorical palette

Eight hues in one fixed order shared by both modes. The dark column is the same hue family stepped for the dark band, not a separate palette.

| Slot | Hue | Light | L / C | contrast on surface-1 | Dark | L / C | contrast on surface-1 |
|---|---|---|---|---|---|---|---|
| 1 | blue | `#194fe3` | 0.499 / 0.230 | 6.42 | `#2269f4` | 0.564 / 0.220 | 3.61 |
| 2 | orange | `#c76a1e` | 0.621 / 0.144 | 3.81 | `#c4691e` | 0.615 / 0.142 | 4.42 |
| 3 | magenta | `#b81d80` | 0.529 / 0.205 | 5.96 | `#c9218c` | 0.565 / 0.219 | 3.35 |
| 4 | lime | `#8b9d23` | 0.660 / 0.141 | 3.02 | `#89a023` | 0.665 / 0.146 | 5.84 |
| 5 | sky | `#2599eb` | 0.661 / 0.156 | 3.07 | `#269aed` | 0.664 / 0.157 | 5.68 |
| 6 | raspberry | `#f7357f` | 0.650 / 0.231 | 3.64 | `#f84976` | 0.666 / 0.211 | 5.09 |
| 7 | violet | `#9249eb` | 0.580 / 0.231 | 4.80 | `#974ef0` | 0.595 / 0.231 | 3.83 |
| 8 | teal | `#27a592` | 0.651 / 0.109 | 3.05 | `#29aa94` | 0.665 / 0.113 | 5.96 |
| other | gray | `#a9aec2` | | 2.21 | `#4f5674` | | 2.39 |

Results (full validator outputs below):

- Adjacent pairlist (stacks, bars, lines): **every check PASSes in both modes, no WARN.** Worst adjacent CVD Delta E **17.7 light / 15.8 dark** (target 8; Classic is 9.1 / 8.4, Pixel 13.4 / 17.0). Worst adjacent normal-vision Delta E **21.7 / 21.3** (floor 15). All 8 slots clear **3:1** on their surface in both modes, so there is no contrast-relief obligation.
- All-pairs (scatter, risk map, small multiples): the **first three slots** (blue, orange, magenta) pass in both modes: CVD 16.3 light / 15.8 dark, normal 21.7 / 21.3. The series cap for those forms is three; past three, fold to Other or facet.
- Across all eight, the closest unsimulated pairs are lime vs teal (13.2 light, 12.9 dark) and magenta vs raspberry (13.8 / 13.0); the order never puts either pair side by side. Tritan is reported, not gated (worst 10.6 light, 8.2 dark).
- Livelier than Classic: mean OKLCH chroma 0.181 light / 0.180 dark (Classic 0.165 / 0.157), with slots 1, 3, 6 and 7 at 0.205 to 0.231, and still every slot at 3:1 or better on white (Classic's light set dips to 2.11).

### How the hues and the order were chosen

Per `color-formula.md` (Themes). Steps were searched per mode inside the lightness band (light 0.50 to 0.72, dark 0.565 to 0.67), at up to 92% of the sRGB gamut chroma (capped at 0.23 so nothing goes neon), at 3:1 or better on the surface, and at **Delta E 10 or more from every status color**. Several family sets were scored on chroma, adjacent CVD and all-pairs distinctness. The shipped set (blue, orange, magenta, lime, sky, raspberry, violet, teal) ties for the widest all-pairs spacing (closest pair of any two slots 12.9); sets with a gold slot came in at 11.4 to 11.8 (on white, gold can only be a dark mustard close to orange and lime), a set with both violet and fuchsia at 7.2, and the one other set at 12.9 carried three purple-pink hues. Then **all 40,320 orders** of the final hexes were enumerated:

```
orders enumerated: 40320; passing every adjacent gate in both modes (CVD >= 8, normal >= 15): 2992
best min adjacent CVD across both modes: 17.8 (32 orders tied, all opening on magenta)
blue-first orders passing: 292; best blue-first min adjacent CVD: 15.8 (8 tied)
of those 8, passing first-three all-pairs (CVD >= 8, normal >= 15): 2; shipped order is one of the 2
```

Slot 1 is fixed to blue because the app reads `--series-1` as the default view accent, the primary color and the base link color, and blue is the brand hue of the banner. Among the two blue-first orders that tie at the best minimum and also pass all-pairs on their first three slots, the shipped one opens blue, orange, magenta (the other opens blue, lime, magenta, a duller lead pair). The magenta-first optimum (17.8) was not taken: 15.8 is still twice the target, and keeping blue first keeps every view without an explicit accent on-brand.

## Sequential hue

Single hue **indigo** (OKLCH hue 278), between the blue slot and the violet slot and on-brand with the banner, so a heatmap does not read as series 1. Light runs light to dark; dark flips the anchor so step 100 sits nearest the surface.

| Step | Light | L | contrast on surface-1 | Dark | L | contrast on surface-1 |
|---|---|---|---|---|---|---|
| 100 | `#e5e8fd` | 0.935 | 1.21 | `#2c2e63` | 0.330 | 1.38 |
| 250 | `#a0aaf8` | 0.760 | 2.19 | `#4b37dd` | 0.480 | 2.37 |
| 450 | `#5e59f2` | 0.561 | 5.02 | `#777eee` | 0.641 | 4.92 |
| 600 | `#3e1fc6` | 0.420 | 9.48 | `#b7c0f9` | 0.821 | 9.78 |

- Ordinal use (discrete ordered marks such as stages): steps 250, 450, 600 pass `--ordinal` in both modes (light end 2.19:1 light, 2.37:1 dark; floor 2:1; hue spread 0 to 1 degree).
- Sequential use (continuous magnitude) adds step 100, which may recede toward the surface because it means near zero. The 4-step run passes monotone lightness, step gaps of 0.06 or more and single hue; its light-end gate FAILs by design, exactly as the method describes for the 100 step (and as in the reference and Pixel palettes). Step 100 is also the selected-row wash: `--text-primary` on it is 14.87:1 light / 11.60:1 dark.

## Status palette (fixed, never themed)

The app's steps are kept unchanged in both modes. Status always ships with an icon and a label; color never carries the meaning alone.

| Role | Hex | Light contrast | Dark contrast | Nearest categorical slot (unsimulated Delta E), light / dark |
|---|---|---|---|---|
| good | `#0ca30c` | 3.10 / 3.35 / 2.97 | 5.72 / 5.13 / 4.55 | lime `#8b9d23` 10.6 / lime `#89a023` 10.2 |
| warning | `#fab219` | 1.70 / 1.83 / 1.62 | 10.47 / 9.39 / 8.33 | lime `#8b9d23` 18.4 / lime `#89a023` 18.3 |
| serious | `#ec835a` | 2.44 / 2.64 / 2.33 | 7.28 / 6.53 / 5.79 | orange `#c76a1e` 10.1 / orange `#c4691e` 10.7 |
| critical | `#d03b3b` | 4.44 / 4.80 / 4.25 | 4.00 / 3.59 / 3.18 | orange `#c76a1e` 10.2 / orange `#c4691e` 10.1 |
| neutral | light `#666c8b`, dark `#8a90ae` | 4.76 / 5.14 / 4.55 | 6.11 / 5.48 / 4.86 | gray, not a hue |

- Distinct from the categorical slots: the closest pair is **10.1** (orange vs serious and critical), against 4.8 in Classic and 9.1 in Pixel. There is no yellow or green series slot at all, so warning sits 18 from its nearest slot. Orange is squeezed between serious (hue 42) and critical (hue 25); it was pushed to hue 54 and a deeper step to keep 10 from both. Same-family neighbors still lean on icon, label and placement, never on hue alone.
- Light: warning and serious are sub-3:1 on white by design (as in the reference palette); the icon + label pairing is the mitigation. Dark: all four clear 3:1 on page and surface-1; critical is 3.18 on surface-2 (a hover wash; dots and chips sit on surface-1 or on their own fill).

### KPI icon chips

Vivid draws a 26px chip on each KPI tile (`::before`) and hides the old `.flag` dot. Each level has its own glyph, the same set the stages widget pairs with its words, so the three alert levels differ by shape as well as color. Glyph ink is picked by the disc's luminance:

| Tile | Disc | Glyph | Contrast |
|---|---|---|---|
| no level / neutral | 20% accent tint with a solid accent dot | none | decorative |
| `.critical` | `--status-critical` | "!" white | 4.80 |
| `.serious` | `--status-serious` | filled triangle (U+25B2) `#0f1430` | 6.84 (white would be 2.64) |
| `.warning` | `--status-warning` | open triangle (U+25B3) `#0f1430` | 9.84 |
| `.good` | `--status-good` | check (U+2713) `#0f1430` | 5.38 (white would be 3.35) |

The word rides after the value like a unit ("10 Warning", "19 Critical"), 12px weight 600 in `--text-secondary` (worst on the 7% tile tint: 7.62 light, 9.45 dark; white in the hero, 4.54 on the glass). Tile labels such as "Due within 30 days" do not name the level, so the word is what keeps the chip from carrying the meaning on color and shape alone. When a tile is narrow, the value's ellipsis trims the word, never the figure. The chip glyph itself is hidden from assistive tech (`content: "!" / ""`).

### Badge tints

The base sheet mixes the status color into the surface. In the base sheet the rule `table.data .badge` outranks `.badge.b-*`, so badges inside tables fall back to `--text-secondary`; Vivid sets `--text-primary` on the tinted badges in tables too (the neutral badge, which has no tint, keeps secondary ink). Both inks on the tint, over surface-1 / surface-2:

| Badge | Light tint | primary | secondary | Dark tint | primary | secondary |
|---|---|---|---|---|---|---|
| good (18%) | `#d3eed3` | 14.57 / 13.11 | 6.89 / 6.20 | `#133328` | 12.71 / 11.31 | 8.25 / 7.34 |
| warning (28%) | `#fee9bf` | 15.15 / 13.76 | 7.17 / 6.51 | `#554528` | 8.59 / 7.68 | 5.57 / 4.98 |
| serious (26%) | `#fadfd4` | 14.25 / 12.83 | 6.74 / 6.07 | `#4d3539` | 10.34 / 9.14 | 6.71 / 5.93 |
| critical (20%) | `#f6d8d8` | 13.53 / 12.12 | 6.40 / 5.73 | `#3a2131` | 13.51 / 12.05 | 8.76 / 7.82 |
| info (16% slot 1) | `#dae3fb` | 14.07 | | `#17274e` | 13.55 | |

So either ink clears 4.5:1; primary is chosen for crisper chips at 11px, weight 600.

## Diverging pair

Not used by the app today. If needed: indigo (the sequential ramp) against raspberry (slot 6 hue) with the neutral midpoint on `--surface-2`.

## Validator outputs

`validate_palette.py` from the dataviz color method (Python twin), run on the final values with `PYTHONIOENCODING=utf-8`. Dashes in the tool's output are shown as hyphens.

```
## Light categorical, adjacent (8 slots)
$ python validate_palette.py "#194fe3,#c76a1e,#b81d80,#8b9d23,#2599eb,#f7357f,#9249eb,#27a592" --mode light --surface "#ffffff"
Palette (light, surface #ffffff, categorical): 8 slots
  [PASS] Lightness band         all 8 inside L 0.43-0.77
  [PASS] Chroma floor           all 8 >= 0.1
  [PASS] CVD separation         worst adjacent #b81d80↔#c76a1e ΔE 17.7 (deutan) · tritan 10.6
  [PASS] Normal-vision floor    worst adjacent #b81d80↔#c76a1e ΔE 21.7 (normal)
  [PASS] Contrast vs surface    all 8 >= 3:1

  → ALL CHECKS PASS  (CVD in the 6-8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
  scope: categorical palettes only. For a lone status/text color check WCAG text contrast; for a sequential ramp, lightness monotonicity.
(exit 0)

## Light first three slots, --pairs all
$ python validate_palette.py "#194fe3,#c76a1e,#b81d80" --mode light --surface "#ffffff" --pairs all
Palette (light, surface #ffffff, categorical): 3 slots
  [PASS] Lightness band         all 3 inside L 0.43-0.77
  [PASS] Chroma floor           all 3 >= 0.1
  [PASS] CVD separation         worst all-pairs #b81d80↔#194fe3 ΔE 16.3 (protan) · tritan 10.6
  [PASS] Normal-vision floor    worst all-pairs #b81d80↔#c76a1e ΔE 21.7 (normal)
  [PASS] Contrast vs surface    all 3 >= 3:1

  → ALL CHECKS PASS  (CVD in the 6-8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
  scope: categorical palettes only. For a lone status/text color check WCAG text contrast; for a sequential ramp, lightness monotonicity.
(exit 0)

## Dark categorical, adjacent (8 slots)
$ python validate_palette.py "#2269f4,#c4691e,#c9218c,#89a023,#269aed,#f84976,#974ef0,#29aa94" --mode dark --surface "#151a2e"
Palette (dark, surface #151a2e, categorical): 8 slots
  [PASS] Lightness band         all 8 inside L 0.48-0.67
  [PASS] Chroma floor           all 8 >= 0.1
  [PASS] CVD separation         worst adjacent #c9218c↔#c4691e ΔE 15.8 (deutan) · tritan 8.2
  [PASS] Normal-vision floor    worst adjacent #c9218c↔#c4691e ΔE 21.3 (normal)
  [PASS] Contrast vs surface    all 8 >= 3:1

  → ALL CHECKS PASS  (CVD in the 6-8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
  scope: categorical palettes only. For a lone status/text color check WCAG text contrast; for a sequential ramp, lightness monotonicity.
(exit 0)

## Dark first three slots, --pairs all
$ python validate_palette.py "#2269f4,#c4691e,#c9218c" --mode dark --surface "#151a2e" --pairs all
Palette (dark, surface #151a2e, categorical): 3 slots
  [PASS] Lightness band         all 3 inside L 0.48-0.67
  [PASS] Chroma floor           all 3 >= 0.1
  [PASS] CVD separation         worst all-pairs #c9218c↔#c4691e ΔE 15.8 (deutan) · tritan 8.2
  [PASS] Normal-vision floor    worst all-pairs #c9218c↔#c4691e ΔE 21.3 (normal)
  [PASS] Contrast vs surface    all 3 >= 3:1

  → ALL CHECKS PASS  (CVD in the 6-8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
  scope: categorical palettes only. For a lone status/text color check WCAG text contrast; for a sequential ramp, lightness monotonicity.
(exit 0)

## Light sequential ramp 250..600 as ordinal (--ordinal)
$ python validate_palette.py "#a0aaf8,#5e59f2,#3e1fc6" --mode light --surface "#ffffff" --ordinal
Palette (light, surface #ffffff, ordinal ramp): 3 slots
  [PASS] Lightness monotone     steps read light→dark
  [PASS] Adjacent ΔL            all gaps >= 0.06
  [PASS] Light-end contrast     #a0aaf8 at 2.19:1 vs surface
  [PASS] Single hue             hue spread 0°

  → ALL CHECKS PASS  (ordinal: one hue, monotone L, visible step gaps, light end clears surface)
(exit 0)

## Light full sequential ramp 100..600, monotone check (light-end gate not applicable to step 100)
$ python validate_palette.py "#e5e8fd,#a0aaf8,#5e59f2,#3e1fc6" --mode light --surface "#ffffff" --ordinal
Palette (light, surface #ffffff, ordinal ramp): 4 slots
  [PASS] Lightness monotone     steps read light→dark
  [PASS] Adjacent ΔL            all gaps >= 0.06
  [FAIL] Light-end contrast     #e5e8fd at 1.21:1 vs surface - below 2:1 floor
  [PASS] Single hue             hue spread 2°

  → FAILED - fix the marked checks  (ordinal: one hue, monotone L, visible step gaps, light end clears surface)
(exit 1)

## Dark sequential ramp 250..600 as ordinal (--ordinal)
$ python validate_palette.py "#4b37dd,#777eee,#b7c0f9" --mode dark --surface "#151a2e" --ordinal
Palette (dark, surface #151a2e, ordinal ramp): 3 slots
  [PASS] Lightness monotone     steps read light→dark
  [PASS] Adjacent ΔL            all gaps >= 0.06
  [PASS] Light-end contrast     #4b37dd at 2.37:1 vs surface
  [PASS] Single hue             hue spread 1°

  → ALL CHECKS PASS  (ordinal: one hue, monotone L, visible step gaps, light end clears surface)
(exit 0)

## Dark full sequential ramp 100..600, monotone check (light-end gate not applicable to step 100)
$ python validate_palette.py "#2c2e63,#4b37dd,#777eee,#b7c0f9" --mode dark --surface "#151a2e" --ordinal
Palette (dark, surface #151a2e, ordinal ramp): 4 slots
  [PASS] Lightness monotone     steps read light→dark
  [PASS] Adjacent ΔL            all gaps >= 0.06
  [FAIL] Light-end contrast     #2c2e63 at 1.38:1 vs surface - below 2:1 floor
  [PASS] Single hue             hue spread 1°

  → FAILED - fix the marked checks  (ordinal: one hue, monotone L, visible step gaps, light end clears surface)
(exit 1)
```

The two FAILs are the step-100 light-end gate on the full sequential run, which the method exempts for sequential (near zero) use; the same steps without 100 pass as an ordinal ramp. Every categorical run passes with no WARN, so no secondary-encoding obligation comes from the palette itself (the dashboard still ships legends, 2px gaps and the table view).

## Notes for the rest of the app

- Views get their color from `"accent": "c1".."c8"` and an `"icon"` in `config/dashboard.json`; without an accent, Vivid falls back to slot 1 blue.
- Widgets need nothing Vivid-specific: they use the role tokens and classes, and Vivid re-points them. The hero widget's `--hero-ink`, `--hero-ink-2` and `--hero-callout-*` hooks are set on `.widget.widget-hero`.
- Text never wears a series or accent color: tabs, titles and tiles use the text tokens; the accent only fills tints, bands, dots and chips.
- Large areas: the sequential steps are tuned for marks and cells of ordinary size. On a treemap, the 450 and 600 steps over big cells read as saturated blocks; a widget that fills large areas should prefer tints of the ramp (as the brief asks) and pick its cell ink by contrast, which `treemap.js` already does.
- Base sheet: `table.data .badge` outranks `.badge.b-*` in `styles.css`, so Classic table badges sit in secondary ink (still 4.5:1 or better). Vivid corrects it for itself; Classic can do the same by raising the `.badge.b-*` rules to `table.data .badge.b-*` if wanted.
- Base sheet: `.chip button { all: unset; }` outranks `:focus-visible`, so the freshness-strip buttons show no focus ring in Classic. Vivid draws the ring on the pill (`.chip:has(button:focus-visible)`); Classic needs a `.chip button:focus-visible` rule of its own.
- `kpi.js`: a tile's `aria-label` is "label: value" without the level, and the chip glyph is decorative, so a screen reader on a focusable tile does not hear "warning" or "critical" (the tooltip says it on hover and focus). Adding the level word to the `aria-label` would close that.
