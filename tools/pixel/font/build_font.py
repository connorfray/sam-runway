"""Build SAM Pixel (TrueType + WOFF) from glyphs.py bitmaps."""
import os
import sys

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.agl import UV2AGL
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib
import glyphs as G
importlib.reload(G)

PX = 100
UPM = 1000
ASC, DESC = 1000, -300          # 1.3 em line, caps (0..700) centred in it
CAP, XH = 700, 500

APP = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))  # tools/pixel/font -> app folder
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(APP, 'web', 'themes', 'pixel')


def gname(cp):
    if isinstance(cp, str):
        return cp
    if cp < 128 and cp in UV2AGL:
        return UV2AGL[cp]
    return "uni%04X" % cp


def rects(rows, top):
    """Horizontal runs per row, merged vertically when identical."""
    out, open_ = [], {}
    for i, row in enumerate(rows):
        y1 = (top - i) * PX
        y0 = y1 - PX
        runs, x = [], 0
        while x < len(row):
            if row[x] == "#":
                s = x
                while x < len(row) and row[x] == "#":
                    x += 1
                runs.append((s, x))
            else:
                x += 1
        nxt = {}
        for r in runs:
            if r in open_:
                rc = open_.pop(r)
                rc[1] = y0
                nxt[r] = rc
            else:
                rc = [r, y0, y1]
                out.append(rc)
                nxt[r] = rc
        open_ = nxt
    return [(a * PX, y0, b * PX, y1) for (a, b), y0, y1 in out]


def draw(rows, top):
    pen = TTGlyphPen(None)
    for x0, y0, x1, y1 in rects(rows, top):
        pen.moveTo((x0, y0)); pen.lineTo((x0, y1)); pen.lineTo((x1, y1)); pen.lineTo((x1, y0))
        pen.closePath()
    return pen.glyph()


def build():
    order = [".notdef"]
    cmap, glyf, hmtx = {}, {}, {}

    # .notdef: hollow 5x7 box
    nd = ["#####"] + ["#...#"] * 5 + ["#####"]
    glyf[".notdef"] = draw(nd, 7); hmtx[".notdef"] = (600, 0)

    def add(key, rows, top):
        n = gname(key)
        order.append(n)
        glyf[n] = draw(rows, top)
        w = len(rows[0])
        hmtx[n] = ((w + 1) * PX, 0)
        if not isinstance(key, str):
            cmap[key] = n
        return n

    keys = sorted([k for k in G.GLYPHS if not isinstance(k, str)]) + [k for k in G.GLYPHS if isinstance(k, str)]
    for k in keys:
        rows, top = G.GLYPHS[k]
        add(k, rows, top)
    for cp, src in G.ALIASES.items():
        rows, top = G.GLYPHS[src]
        add(cp, rows, top)

    # tabular digits: one advance for all (5 px ink + 1 px)
    digits = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
    for i, d in enumerate(digits):
        t = d + ".tnum"
        if t in glyf:
            continue
        rows, top = G.GLYPHS[ord(str(i))]
        assert len(rows[0]) == 5, d
        order.append(t)
        glyf[t] = draw(rows, top)
        hmtx[t] = (600, 0)
    # one.tnum was defined in glyphs.py under the name "one.tnum"
    assert hmtx["one.tnum"][0] == 600

    # lsb = xMin of each glyph (0 for all inked glyphs)
    fb = FontBuilder(UPM, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyf)
    for n in order:
        g = fb.font["glyf"][n]
        xmin = getattr(g, "xMin", 0) if g.numberOfContours else 0
        hmtx[n] = (hmtx[n][0], xmin)
    fb.setupHorizontalMetrics(hmtx)
    fb.setupHorizontalHeader(ascent=ASC, descent=DESC, lineGap=0)
    fb.setupNameTable({
        "familyName": "SAM Pixel",
        "styleName": "Regular",
        "uniqueFontIdentifier": "SAM Pixel Regular 1.000",
        "fullName": "SAM Pixel Regular",
        "psName": "SAMPixel-Regular",
        "version": "Version 1.000",
        "copyright": "SAM Pixel, the SAM Runway pixel theme font.",
        "description": "Bitmap-style face on a 100-unit pixel grid (10 px rows per em). Use at 10, 20, 30, 40 px.",
        "designer": "SAM Runway",
    })
    fb.setupOS2(
        version=4, usWeightClass=400, usWidthClass=5, fsType=0,
        sTypoAscender=ASC, sTypoDescender=DESC, sTypoLineGap=0,
        usWinAscent=ASC, usWinDescent=-DESC,
        sxHeight=XH, sCapHeight=CAP, achVendID="SAM ",
        fsSelection=0x40 | 0x80,      # REGULAR | USE_TYPO_METRICS
        usDefaultChar=0, usBreakChar=32, usMaxContext=1,
        ulCodePageRange1=1, ulCodePageRange2=0,
    )
    fb.setupPost(isFixedPitch=0, underlinePosition=-200, underlineThickness=100)
    fb.font["head"].lowestRecPPEM = 10
    fb.font["head"].flags |= 0x0008   # force integer ppem
    # gasp: render unhinted, greyscale, symmetric smoothing at every size
    from fontTools.ttLib import newTable
    gasp = newTable("gasp"); gasp.version = 1; gasp.gaspRange = {0xFFFF: 0x000F}
    fb.font["gasp"] = gasp
    # Minimal no-op TrueType programs. The outlines already sit on the pixel
    # grid; declaring the font "hinted" stops FreeType (Linux, ChromeOS,
    # Pillow) from running its autohinter, which nudges some diagonal glyphs
    # off the grid. Every program is PUSHB 0, POP.
    from fontTools.ttLib.tables import ttProgram
    for tag in ("fpgm", "prep"):
        t = newTable(tag); t.program = ttProgram.Program()
        t.program.fromAssembly(["PUSHB[ ]", "0", "POP[ ]"])
        fb.font[tag] = t
    mx = fb.font["maxp"]
    mx.maxStackElements = max(mx.maxStackElements, 1)
    mx.maxSizeOfInstructions = max(mx.maxSizeOfInstructions, 3)

    tnum_subs = " ".join(digits)
    fea = f"""
languagesystem DFLT dflt;
languagesystem latn dflt;
feature tnum {{
    sub [{tnum_subs}] by [{' '.join(d + '.tnum' for d in digits)}];
}} tnum;
"""
    addOpenTypeFeaturesFromString(fb.font, fea)
    os2 = fb.font["OS/2"]
    os2.recalcAvgCharWidth(fb.font)
    os2.recalcUnicodeRanges(fb.font)

    os.makedirs(OUT, exist_ok=True)
    ttf = os.path.join(OUT, "sampixel.ttf")
    fb.font.save(ttf)
    from fontTools.ttLib import TTFont
    f = TTFont(ttf)
    f.flavor = "woff"
    f.save(os.path.join(OUT, "sampixel.woff"))
    return ttf, len(order), len(cmap)


if __name__ == "__main__":
    ttf, n, c = build()
    print(ttf, "glyphs:", n, "mapped codepoints:", c)
