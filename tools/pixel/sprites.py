"""Pixel sprite data URIs for pixel.css. Bitmaps: icons.py plus a few small extras below.
Status sprites: fill = status hex, k = ink #1b1d30. Masks: one colour (black), used with background:currentColor."""
import sys, os, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # icons.py sits next to this file
from icons import ICONS

EXTRA = {
 'search': [".kkk...", "k...k..", "k...k..", "k...k..", ".kkk...", "....kk.", ".....kk"],
 'close':  ["k.....k", ".k...k.", "..k.k..", "...k...", "..k.k..", ".k...k.", "k.....k"],
 'csv':    ["...k...", "...k...", "...k...", ".k.k.k.", "..kkk..", "...k...", "kkkkkkk"],
 'sortdn': ["kkkkk", ".kkk.", "..k.."],
 'sortup': ["..k..", ".kkk.", "kkkkk"],
 'chev':   ["k.....k", ".k...k.", "..k.k..", "...k..."],
 'open':   ["k....", "kk...", ".kk..", "..kk.", "...kk", "..kk.", ".kk..", "kk...", "k...."],
 'brand':  ["...........", ".......kk..", ".......kk..", "....kk.kk..", "....kk.kk..", ".kk.kk.kk..", ".kk.kk.kk..", ".kk.kk.kk..", ".kk.kk.kk..", "...........", "kkkkkkkkkkk"],
 'pixel':  ["...........", "..k.....k..", "...k...k...", "..kkkkkkk..", ".kk.kkk.kk.", "kkkkkkkkkkk", "k.kkkkkkk.k", "k.k.....k.k", "...kk.kk...", "...........", "..........."],
}
ALL = dict(ICONS); ALL.update(EXTRA)

def runs(rows, ch):
    d = []
    for y, row in enumerate(rows):
        x = 0
        while x < len(row):
            if row[x] == ch:
                s = x
                while x < len(row) and row[x] == ch: x += 1
                d.append(f"M{s} {y}h{x-s}v1h-{x-s}z")
            else: x += 1
    return ''.join(d)

def svg(rows, colors):
    w, h = len(rows[0]), len(rows)
    for r in rows: assert len(r) == w
    parts = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{w}' height='{h}' viewBox='0 0 {w} {h}' shape-rendering='crispEdges'>"]
    for ch in ('f', 'k'):
        p = runs(rows, ch)
        if p and colors.get(ch): parts.append(f"<path fill='{colors[ch]}' d='{p}'/>")
    parts.append('</svg>')
    s = ''.join(parts)
    return 'url("data:image/svg+xml,' + s.replace('%', '%25').replace('#', '%23').replace('<', '%3C').replace('>', '%3E').replace('"', '%22') + '")'

INK = '#1b1d30'
STATUS = {'good': '#0ca30c', 'warning': '#fab219', 'serious': '#ec835a', 'critical': '#d03b3b'}
NEUTRAL = {'day': '#8a7d66', 'night': '#8088aa'}
CURSOR = {'day': ('#006666', '#1b1d30'), 'night': ('#11aabb', '#f4f0e0')}
CHEV = {'day': '#1b1d30', 'night': '#f4f0e0'}

def css():
    out = {}
    out['base'] = []
    for k, c in STATUS.items():
        out['base'].append(f"  --px-i-{k}: {svg(ALL[k], {'f': c, 'k': INK})};")
    for k in ['today', 'renewals', 'spend', 'title', 'register', 'servicenow', 'paper', 'seats', 'hygiene', 'other', 'settings', 'theme',
              'search', 'close', 'csv', 'sortdn', 'sortup', 'chev', 'open', 'brand', 'pixel']:
        out['base'].append(f"  --px-m-{k}: {svg(ALL[k], {'k': '#000', 'f': '#000'})};")
    for mode in ('day', 'night'):
        out[mode] = [f"  --px-i-neutral: {svg(ALL['neutral'], {'f': NEUTRAL[mode]})};",
                     f"  --px-cursor: {svg(ALL['cursor'], {'f': CURSOR[mode][0], 'k': CURSOR[mode][1]})};",
                     f"  --px-chev: {svg(ALL['chev'], {'k': CHEV[mode]})};"]
    return out

if __name__ == '__main__':
    o = css()
    for k, v in o.items(): print(k, len(v))
