# Pixel style sources

`web/themes/pixel/pixel.css` and the SAM Pixel font are generated from the files here. Edit these, then rebuild; do not hand-edit `pixel.css`, because the next rebuild overwrites it.

| File | What it holds |
|---|---|
| `pixel.src.css` | The Pixel stylesheet with shorthand macros (`$P` for the `:root[data-style="pixel"]` scope, `FRAME`, `HARD2`, `HARD4`, `NOTCH`, `O2(...)`) and placeholders for the font groups and sprites |
| `build_css.py` | Expands the macros, writes the font-size groups (10, 20, 30, 40 px), and inlines the sprites; writes `web/themes/pixel/pixel.css` |
| `sprites.py`, `icons.py` | The 11x11 pixel sprites (status icons, view icons, cursor) as ASCII art, turned into SVG data URIs |
| `font/glyphs.py` | Every glyph of the SAM Pixel font as ASCII art (`#` is a lit pixel) |
| `font/build_font.py` | Builds `sampixel.ttf` and `sampixel.woff` into `web/themes/pixel/` with fontTools |

Rebuild from the app folder (`build_css.py` needs only Python; `build_font.py` also needs `pip install fonttools`):

```bash
python tools/pixel/build_css.py
```

```bash
python tools/pixel/font/build_font.py
```

Then reload the dashboard page. The colours are not here: they live in `web/themes/pixel/palette.css`, documented in `palette.md`. If you change a series or status colour, re-run the palette validator from the dataviz color method for both modes, as `palette.md` describes.
