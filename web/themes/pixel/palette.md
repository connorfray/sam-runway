# Pixel palette (DAY / NIGHT)

The pixel style's instance of the dataviz color method. Same roles and variable names as `web/styles.css`; values live in `palette.css` beside this file. Load `palette.css` after `styles.css` and set `data-style="pixel"` on `<html>`; the existing `data-theme` toggle and the OS setting pick DAY or NIGHT (the `:not([data-theme="light"])` guard lets a light stamp beat OS-dark). Cascade verified in headless Chrome for: DAY, explicit dark, OS-dark, OS-dark with a light stamp, and no `data-style` (falls back to the base palette).

**The 8-bit constraint.** Every categorical slot and sequential step is a 12-bit color (each channel a doubled hex digit: `#009977`, `#ff0044`), the 4096-color space of late 8-bit and early 16-bit hardware. Candidates were drawn only from that space, kept near hand-picked retro anchors, then gated by the validator. Status steps are the app's fixed scale and are not quantized.

- DAY: warm paper, like a handheld console screen under a desk lamp. Ink is a deep night-navy that doubles as the outline ink for hard 2px frames.
- NIGHT: an 8-bit night scene. Indigo page, navy panels, lavender-silver frames (JRPG dialog-box borders), warm-white text.

## Surfaces (for the validator)

- DAY chart surface (`--surface-1`): `#fbf6e6`
- NIGHT chart surface (`--surface-1`): `#1b1d30`

All contrast figures are WCAG ratios, listed as page / surface-1 / surface-2 unless noted.

## Page, surfaces and ink

| Role | Variable | DAY | DAY contrast | NIGHT | NIGHT contrast | Gate |
|---|---|---|---|---|---|---|
| Page plane | `--page` | `#efe4c8` | | `#10111e` | | |
| Card / chart surface | `--surface-1` | `#fbf6e6` | | `#1b1d30` | | |
| Hover, code, tile wash | `--surface-2` | `#f3ead3` | | `#262940` | | |
| Primary ink | `--text-primary` | `#1b1d30` | 13.12 / 15.36 / 13.85 | `#f4f0e0` | 16.40 / 14.53 / 12.48 | 4.5:1 |
| Secondary ink | `--text-secondary` | `#4a4560` | 7.18 / 8.41 / 7.58 | `#a9b0cc` | 8.71 / 7.72 / 6.63 | 4.5:1 |
| Muted ink (axis, captions) | `--text-muted` | `#6e6577` | 4.38 / 5.12 / 4.62 | `#8c93b4` | 6.20 / 5.49 / 4.71 | 3:1 |
| Success text (delta up good) | `--success-text` | `#116611` | 5.66 / 6.62 / 5.97 | `#55bb44` | 7.65 / 6.78 / 5.82 | 4.5:1 |

Primary, secondary and success inks clear 4.5:1 on all three planes in both modes. Muted ink clears 4.5:1 on both surfaces in both modes (DAY 5.12 / 4.62, NIGHT 5.49 / 4.71) and stays above its 3:1 floor everywhere (lowest: 4.38 DAY page). NIGHT muted moved from #8088aa to #8c93b4 so muted text on surface-2 fills (chips, tiles, inputs) clears 4.5:1; it stays 1.41:1 below secondary.

## Chrome: grid, baseline, outlines, shadow, focus

| Role | Variable | DAY | DAY contrast | NIGHT | NIGHT contrast | Note |
|---|---|---|---|---|---|---|
| Gridline (hairline, solid) | `--grid` | `#e3d6b4` | 1.14 / 1.34 / 1.20 | `#2e3150` | 1.49 / 1.32 / 1.13 | recessive by design |
| Baseline / axis | `--baseline` | `#b8a77f` | 1.87 / 2.19 / 1.97 | `#4d5170` | 2.43 / 2.16 / 1.85 | one step stronger than grid |
| Soft outline (chips, cards, row rules) | `--ring` | `#8a7d66` | 3.19 / 3.73 / 3.37 | `#626890` | 3.48 / 3.08 / 2.65 | >= 3:1 on page, so a frame reads as a hard edge |
| Outline ink (hard 2px frames, inputs, popovers) | `--ring-strong` | `#1b1d30` | 13.12 / 15.36 / 13.85 | `#a9b0cc` | 8.71 / 7.72 / 6.63 | also exported as `--px-outline` |
| Hard shadow color | `--px-shadow-color` | `#c2ae84` | 1.71 / 2.01 / 1.81 | `#05060d` | 1.08 / 1.22 / 1.42 | `--shadow` is `4px 4px 0 0` of this color, no blur |
| Focus ring | `--focus` | `#3366cc` | 4.24 / 4.96 / 4.48 | `#66ccff` | 10.39 / 9.21 / 7.90 | non-text gate 3:1; never equal to the outline ink |
| Link ink (pixel addition) | `--px-link` | `#006666` | 5.37 / 6.28 / 5.67 | `#11aabb` | 6.68 / 5.92 / 5.08 | 4.5:1 text ink; teal `--series-1` is a mark color, not a text color |
| Ink on accent fills (pixel addition) | `--px-on-accent` | `#1b1d30` | 4.60 on series-1 | `#10111e` | 5.47 on series-1 | label on a `--series-1` fill (primary button) |

Notes. NIGHT's hard shadow is near-black on an already dark page, so it reads as depth only over surface-1; at night the separation comes from the lavender `--ring-strong` frame (7.72:1 on surface-1), which is the pixel-art convention anyway. NIGHT `--focus` is a cyan cursor (`#66ccff`) that matches no slot; DAY `--focus` shares the blue of slot 7 (`#3366cc`), acceptable because focus is drawn as a ring outside the mark, never as a fill. White text on `--series-1` is 3.61:1 DAY / 3.42:1 NIGHT (below 4.5:1), so the pixel stylesheet should label primary buttons with `--px-on-accent` and color links with `--px-link` (base `styles.css` uses `#fff` and `--series-1` there).

## Categorical palette

Eight 12-bit hues in one fixed order shared by both modes. The NIGHT column is the same hue family stepped for the dark band (OKLCH L 0.48 to 0.67), not a separate palette.

| Slot | Hue | DAY | L / C | contrast on surface-1 | NIGHT | L / C | contrast on surface-1 |
|---|---|---|---|---|---|---|---|
| 1 | teal | `#009977` | 0.607 / 0.120 | 3.34 | `#0099aa` | 0.625 / 0.108 | 4.85 |
| 2 | red | `#aa2222` | 0.482 / 0.172 | 6.56 | `#ff0044` | 0.633 / 0.254 | 4.22 |
| 3 | violet | `#6633cc` | 0.482 / 0.218 | 6.67 | `#9966ee` | 0.628 / 0.197 | 4.34 |
| 4 | amber | `#bb7700` | 0.626 / 0.136 | 3.38 | `#bb8800` | 0.659 / 0.136 | 5.24 |
| 5 | magenta | `#dd2299` | 0.605 / 0.237 | 4.08 | `#dd2299` | 0.605 / 0.237 | 3.77 |
| 6 | orange | `#ee5500` | 0.649 / 0.201 | 3.27 | `#ee5500` | 0.649 / 0.201 | 4.69 |
| 7 | blue | `#3366cc` | 0.532 / 0.168 | 4.96 | `#3388ee` | 0.628 / 0.173 | 4.66 |
| 8 | green | `#448833` | 0.563 / 0.138 | 4.03 | `#448833` | 0.563 / 0.138 | 3.81 |
| other | gray | `#a89c86` | | 2.50 | `#565b7e` | | 2.52 |

Results (full validator outputs below):

- Adjacent pairlist (stacks, bars, lines): every hard gate passes in both modes. Worst adjacent CVD Delta E **13.4 DAY / 17.0 NIGHT** (target 8, so no secondary-encoding obligation); worst adjacent normal-vision Delta E **20.0 / 20.0** (floor 15). All 8 slots clear **3:1** on their surface in both modes, so there is no contrast-relief obligation either.
- All-pairs (scatter, bubble, small multiples): the **first three slots** (teal, red, violet) pass in both modes: CVD 13.4 DAY / 11.9 NIGHT, normal 29.0 / 22.3. The series cap for those forms is three; past three, fold to Other or facet. Across all eight the closest unsimulated pairs are green vs teal (8.2 DAY) and orange vs red (9.8 NIGHT), which is why the order never puts them side by side.
- Tritan is reported, not gated: the teal/red neighbor measures 5.2 under tritan simulation in both modes.

### How the order was chosen

Per `color-formula.md` (Themes): steps were first snapped per mode (search over the 12-bit space near retro anchors, inside the lightness band, chroma >= 0.105, >= 3:1 on surface), then **all 40,320 orders** of the final hexes were enumerated and scored by the minimum adjacent CVD Delta E across both modes, keeping only orders that clear the normal-vision floor of 15 in both modes.

```
orders enumerated: 40320; passing every adjacent gate in both modes (CVD >= 8, normal >= 15): 720
best min adjacent CVD dE across both modes: 13.4; orders tied at the best: 16; shipped order is one of the 16 tied at 13.4
```

16 orders tie at the maximum (13.4). Only 4 of them also pass the all-pairs gates on their first three slots, and all 4 open teal, red, violet. Among those 4 the shipped order puts amber fourth so the run alternates cool and warm (teal, red, violet, amber, magenta, orange, blue, green). The best blue-first order (keeping the app's familiar blue `--series-1`) scored 12.2 and was rejected because it does not maximize the minimum. Consequence for the UI: links and primary buttons use `--px-link` and `--px-on-accent` rather than reading `--series-1` as text.

## Sequential hue

Single hue **blue** (the method's default sequential hue; it is slot 7 here, so a heatmap never reads as series 1). DAY runs light to dark; NIGHT flips the anchor so step 100 sits nearest the surface. `--seq-700` is a pixel addition (base `styles.css` stops at 600).

| Step | DAY | contrast on surface-1 | NIGHT | contrast on surface-1 |
|---|---|---|---|---|
| 100 | `#ccddff` | 1.27 | `#223366` | 1.37 |
| 250 | `#88aaee` | 2.15 | `#3355aa` | 2.39 |
| 450 | `#3366cc` | 4.96 | `#3388ee` | 4.66 |
| 600 | `#224499` | 8.25 | `#88bbff` | 8.38 |
| 700 | `#112266` | 13.45 | `#ccddff` | 12.14 |

- Ordinal use (discrete ordered marks): steps 250, 450, 600, 700 pass `--ordinal` in both modes (light end 2.15:1 DAY, 2.39:1 NIGHT; floor 2:1).
- Sequential use (continuous magnitude) adds step 100, which may recede toward the surface because it means near zero. The 5-step run passes monotone lightness, step gaps >= 0.06 and single hue; its light-end gate fails by design, as the method describes for the 100 step. Step 100 is also the selected-row wash: `--text-primary` on it is 12.14:1 DAY / 10.61:1 NIGHT.

## Status palette (fixed, never themed)

The app's steps are kept unchanged in both modes. Status always ships with an icon plus a label; color never carries the meaning alone.

| Role | Hex | DAY contrast | NIGHT contrast | Nearest categorical slot (unsimulated Delta E), DAY / NIGHT |
|---|---|---|---|---|
| good | `#0ca30c` | 2.65 / 3.10 / 2.80 | 5.58 / 4.95 / 4.25 | `#448833` 9.1 / `#448833` 9.1 |
| warning | `#fab219` | 1.45 / 1.70 / 1.53 | 10.21 / 9.05 / 7.77 | `#bb7700` 18.8 / `#bb8800` 15.5 |
| serious | `#ec835a` | 2.09 / 2.44 / 2.20 | 7.10 / 6.29 / 5.40 | `#ee5500` 9.2 / `#ee5500` 9.2 |
| critical | `#d03b3b` | 3.80 / 4.44 / 4.01 | 3.90 / 3.46 / 2.97 | `#ee5500` 9.1 / `#ee5500` 9.1 |
| neutral | DAY `#8a7d66`, NIGHT `#8088aa` | 3.19 / 3.73 / 3.37 | 5.37 / 4.76 / 4.09 | gray, not a hue |

- NIGHT: all four clear 3:1 on page and surface-1; critical is 2.97:1 on surface-2 (a hover wash; dots and flags sit on surface-1).
- DAY: good is 3.10:1 and critical 4.44:1 on surface-1; warning (1.70) and serious (2.44) are sub-3:1 on paper by design, as in the reference palette on its light surface. The icon + label pairing is the mitigation, and badges put `--text-primary` on a tint of the status color rather than status-colored text.
- Distinct from the categorical slots: the closest pair is 9.1 (good vs green slot 8, critical vs orange slot 6), against 4.8 in the reference palette. Warning sits 18.8 DAY / 15.5 NIGHT from the amber slot: amber was deliberately pushed to an ochre step so a series never impersonates warning. Same-family neighbors still lean on icon + label and placement, never on hue alone.

Badge tints (the app mixes the status color into the surface), `--text-primary` on the tint:

| Badge | DAY tint | contrast | NIGHT tint | contrast |
|---|---|---|---|---|
| good (18%) | `#d0e7bf` | 12.54 | `#18352a` | 11.63 |
| warning (28%) | `#fbe3ad` | 13.20 | `#59472a` | 7.79 |
| serious (26%) | `#f7d8c2` | 12.30 | `#51383b` | 9.29 |
| critical (20%) | `#f2d1c4` | 11.61 | `#3f2332` | 12.28 |

## Diverging pair

Not used by the app today. If needed: blue (the sequential ramp) <-> red (slot 2 hue) with the neutral midpoint on `--surface-2`.

## Validator outputs

`validate_palette.py` from the dataviz color method (Python twin), run on the final values. Dashes in the tool's output are shown as hyphens.

```
## DAY categorical, adjacent (8 slots)
$ python validate_palette.py "#009977,#aa2222,#6633cc,#bb7700,#dd2299,#ee5500,#3366cc,#448833" --mode light --surface "#fbf6e6"
Palette (light, surface #fbf6e6, categorical): 8 slots
  [PASS] Lightness band         all 8 inside L 0.43-0.77
  [PASS] Chroma floor           all 8 >= 0.1
  [PASS] CVD separation         worst adjacent #aa2222↔#009977 ΔE 13.4 (deutan) · tritan 5.2
  [PASS] Normal-vision floor    worst adjacent #ee5500↔#dd2299 ΔE 20.0 (normal)
  [PASS] Contrast vs surface    all 8 >= 3:1

  → ALL CHECKS PASS  (CVD in the 6-8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
  scope: categorical palettes only. For a lone status/text color check WCAG text contrast; for a sequential ramp, lightness monotonicity.
(exit 0)

## DAY first three slots, --pairs all
$ python validate_palette.py "#009977,#aa2222,#6633cc" --mode light --surface "#fbf6e6" --pairs all
Palette (light, surface #fbf6e6, categorical): 3 slots
  [PASS] Lightness band         all 3 inside L 0.43-0.77
  [PASS] Chroma floor           all 3 >= 0.1
  [PASS] CVD separation         worst all-pairs #aa2222↔#009977 ΔE 13.4 (deutan) · tritan 17.9
  [PASS] Normal-vision floor    worst all-pairs #6633cc↔#aa2222 ΔE 29.0 (normal)
  [PASS] Contrast vs surface    all 3 >= 3:1

  → ALL CHECKS PASS  (CVD in the 6-8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
  scope: categorical palettes only. For a lone status/text color check WCAG text contrast; for a sequential ramp, lightness monotonicity.
(exit 0)

## DAY sequential ramp 250..700 as ordinal (--ordinal)
$ python validate_palette.py "#88aaee,#3366cc,#224499,#112266" --mode light --surface "#fbf6e6" --ordinal
Palette (light, surface #fbf6e6, ordinal ramp): 4 slots
  [PASS] Lightness monotone     steps read light→dark
  [PASS] Adjacent ΔL            all gaps >= 0.06
  [PASS] Light-end contrast     #88aaee at 2.15:1 vs surface
  [PASS] Single hue             hue spread 5°

  → ALL CHECKS PASS  (ordinal: one hue, monotone L, visible step gaps, light end clears surface)
(exit 0)

## DAY full sequential ramp 100..700, monotone check (--ordinal; light-end gate not applicable to step 100)
$ python validate_palette.py "#ccddff,#88aaee,#3366cc,#224499,#112266" --mode light --surface "#fbf6e6" --ordinal
Palette (light, surface #fbf6e6, ordinal ramp): 5 slots
  [PASS] Lightness monotone     steps read light→dark
  [PASS] Adjacent ΔL            all gaps >= 0.06
  [FAIL] Light-end contrast     #ccddff at 1.27:1 vs surface - below 2:1 floor
  [PASS] Single hue             hue spread 5°

  → FAILED - fix the marked checks  (ordinal: one hue, monotone L, visible step gaps, light end clears surface)
(exit 1)

## NIGHT categorical, adjacent (8 slots)
$ python validate_palette.py "#0099aa,#ff0044,#9966ee,#bb8800,#dd2299,#ee5500,#3388ee,#448833" --mode dark --surface "#1b1d30"
Palette (dark, surface #1b1d30, categorical): 8 slots
  [PASS] Lightness band         all 8 inside L 0.48-0.67
  [PASS] Chroma floor           all 8 >= 0.1
  [PASS] CVD separation         worst adjacent #ff0044↔#0099aa ΔE 17.0 (deutan) · tritan 5.2
  [PASS] Normal-vision floor    worst adjacent #ee5500↔#dd2299 ΔE 20.0 (normal)
  [PASS] Contrast vs surface    all 8 >= 3:1

  → ALL CHECKS PASS  (CVD in the 6-8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
  scope: categorical palettes only. For a lone status/text color check WCAG text contrast; for a sequential ramp, lightness monotonicity.
(exit 0)

## NIGHT first three slots, --pairs all
$ python validate_palette.py "#0099aa,#ff0044,#9966ee" --mode dark --surface "#1b1d30" --pairs all
Palette (dark, surface #1b1d30, categorical): 3 slots
  [PASS] Lightness band         all 3 inside L 0.48-0.67
  [PASS] Chroma floor           all 3 >= 0.1
  [PASS] CVD separation         worst all-pairs #9966ee↔#0099aa ΔE 11.9 (deutan) · tritan 12.5
  [PASS] Normal-vision floor    worst all-pairs #9966ee↔#0099aa ΔE 22.3 (normal)
  [PASS] Contrast vs surface    all 3 >= 3:1

  → ALL CHECKS PASS  (CVD in the 6-8 floor band is legal ONLY with secondary encoding: direct labels, gaps, or texture)
  scope: categorical palettes only. For a lone status/text color check WCAG text contrast; for a sequential ramp, lightness monotonicity.
(exit 0)

## NIGHT sequential ramp 250..700 as ordinal (--ordinal)
$ python validate_palette.py "#3355aa,#3388ee,#88bbff,#ccddff" --mode dark --surface "#1b1d30" --ordinal
Palette (dark, surface #1b1d30, ordinal ramp): 4 slots
  [PASS] Lightness monotone     steps read light→dark
  [PASS] Adjacent ΔL            all gaps >= 0.06
  [PASS] Light-end contrast     #3355aa at 2.39:1 vs surface
  [PASS] Single hue             hue spread 10°

  → ALL CHECKS PASS  (ordinal: one hue, monotone L, visible step gaps, light end clears surface)
(exit 0)

## NIGHT full sequential ramp 100..700, monotone check (--ordinal; light-end gate not applicable to step 100)
$ python validate_palette.py "#223366,#3355aa,#3388ee,#88bbff,#ccddff" --mode dark --surface "#1b1d30" --ordinal
Palette (dark, surface #1b1d30, ordinal ramp): 5 slots
  [PASS] Lightness monotone     steps read light→dark
  [PASS] Adjacent ΔL            all gaps >= 0.06
  [FAIL] Light-end contrast     #223366 at 1.37:1 vs surface - below 2:1 floor
  [PASS] Single hue             hue spread 12°

  → FAILED - fix the marked checks  (ordinal: one hue, monotone L, visible step gaps, light end clears surface)
(exit 1)
```

## Readability update

The inks were later darkened and the planes brightened for legibility; the contrast figures in the table above predate this change.

| Role | DAY | NIGHT |
|---|---|---|
| `--page` | `#f7f0da` | `#141629` |
| `--surface-1` | `#fffdf3` | `#21243b` |
| `--surface-2` | `#f8f1dd` | `#2c3049` |
| `--text-primary` | `#0c0d1a` (16.9 to 18.9:1) | `#fffbf0` (12.5 to 17.3:1) |
| `--text-secondary` | `#2c2940` (12.3 to 13.8:1) | `#c8cde3` (8.2 to 11.3:1) |
| `--text-muted` | `#4a4458` (8.2 to 9.1:1) | `#a9afcc` (6.0 to 8.2:1) |

Ratios are WCAG contrast against page, surface-1 and surface-2. Series and status colors are unchanged.
