"""Builds web/themes/pixel/pixel.css from pixel.src.css: expands $P, FRAME, O2(), HARD2/HARD4, NOTCH,
the pixel font groups and the sprite variables (sprites.py)."""
import os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import sprites

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(os.path.dirname(HERE))  # tools/pixel -> app folder
OUT = os.path.join(APP, 'web', 'themes', 'pixel', 'pixel.css')
P = ':root[data-style="pixel"]'

W = 'var(--w)'
FRAME = (f'linear-gradient(var(--o) 0 0) {W} 0 / calc(100% - 2 * {W}) {W} no-repeat, '
         f'linear-gradient(var(--o) 0 0) {W} 100% / calc(100% - 2 * {W}) {W} no-repeat, '
         f'linear-gradient(var(--o) 0 0) 0 {W} / {W} calc(100% - 2 * {W}) no-repeat, '
         f'linear-gradient(var(--o) 0 0) 100% {W} / {W} calc(100% - 2 * {W}) no-repeat, '
         f'linear-gradient(var(--f) 0 0) {W} {W} / calc(100% - 2 * {W}) calc(100% - 2 * {W}) no-repeat')
S = 'var(--px-shadow-color)'
HARD4 = f'4px 2px 0 0 {S}, 4px 6px 0 0 {S}, 2px 4px 0 0 {S}, 6px 4px 0 0 {S}'
HARD2 = f'2px 2px 0 0 {S}, 2px 4px 0 0 {S}, 4px 2px 0 0 {S}'
NOTCH = 'polygon(0 0, calc(100% - 2px) 0, calc(100% - 2px) 2px, 100% 2px, 100% calc(100% - 2px), calc(100% - 2px) calc(100% - 2px), calc(100% - 2px) 100%, 0 100%)'
# NOTCH with the clip reaching 5px above and below the box, so a transparent ::after hit area is not clipped
NOTCHHIT = 'polygon(0 -5px, calc(100% - 2px) -5px, calc(100% - 2px) 2px, 100% 2px, 100% calc(100% - 2px), calc(100% - 2px) calc(100% - 2px), calc(100% - 2px) calc(100% + 5px), 0 calc(100% + 5px))'
NOTCHL = 'polygon(2px 0, 100% 0, 100% 100%, 2px 100%, 2px calc(100% - 2px), 0 calc(100% - 2px), 0 2px, 2px 2px)'

def O(n, c):
    return f'0 -{n}px 0 0 {c}, 0 {n}px 0 0 {c}, -{n}px 0 0 0 {c}, {n}px 0 0 0 {c}'

# pixel font groups (each selector keeps its own specificity, plus the $P prefix)
PX10 = """.nav a | .btn | .chip | .chip button | .badge | .ent-badge | .datecell | .tile .label | .tile .flag |
 .wfoot | .dsec h4 | .datecell .st | .tooltip .tv | .kv .v.money | table.data th | table.data td.money | table.data td.num | table.data td.days |
 table.data td.date | .runway .axis .tick | .runway .dlabel | .legend .key | .freshbar .lbl | .freshbar > .muted |
 .item .when | .item .amt | .list-grp | .tabletools .count | .picker-count | .rw-more | .gantt-tick | .gantt-todaytag |
 .gantt-dlabel | .ent-quick .ent-qd | .ent-quickhead | .picker-btn > span:first-child | .filters label > span |
 .alertbar b | .bars .bval | .cal-num | .cal-dow | .cal-mhead .cal-count | .cal-more | .cal-bar .cal-range |
 .bars-w-modal .mhead .count | .px-meter | .whead .wtools .btn"""
PX20 = """.brand h1 | .view-head h2 | .whead h3 | .drawer .dhead h3 | .modal .box > h3 | .modal .mhead h3 | .ent-head .ent-name |
 .cal-mhead > span:first-child | .picker-summary .picker-title | .settings .card h3 | .tile .value.sm"""
PX30 = ".tile .value"
PX40 = ".tile.hero .value"
TNUM = """table.data td.money | table.data td.num | table.data td.days | table.data td.date | .runway .axis .tick |
 .gantt-tick | .item .when | .item .amt | .legend .key | .chip .chip-d | .cal-num | .bars .bval | .datecell |
 .runway .dlabel | .gantt-dlabel | .ent-quick .ent-qd | .kv .v.money | .px-meter"""
CAPS = """.freshbar .lbl | table.data th | .dsec h4 | .list-grp | .filters label > span | .cal-dow | .ent-quickhead |
 .alertbar b"""

def sels(s): return [x.strip() for x in s.replace('\n', ' ').split('|') if x.strip()]
def group(s, prefix=P): return ',\n'.join(f'{prefix} {x}' for x in sels(s))

FONT = 'font-family: var(--px-font); font-weight: 400; font-style: normal; font-synthesis: none; font-kerning: none; letter-spacing: 0;'

def fonts():
    out = []
    out.append(group(PX10) + ' {\n  ' + FONT + ' font-size: 10px; line-height: 13px;\n}')
    out.append(group(PX30) + ' {\n  ' + FONT + ' font-size: 30px; line-height: 39px;\n}')
    out.append(group(PX20) + ' {\n  ' + FONT + ' font-size: 20px; line-height: 26px;\n}')
    out.append(group(PX40) + ' {\n  ' + FONT + ' font-size: 40px; line-height: 52px;\n}')
    out.append(group(TNUM) + ' {\n  font-variant-numeric: tabular-nums;\n}')
    out.append(group(CAPS) + ' {\n  text-transform: uppercase; letter-spacing: 1px;\n}')
    crisp = P + ':not([data-px-crisp="off"])'
    allpx = PX10 + ' | ' + PX20 + ' | ' + PX30
    out.append(group(allpx, crisp) + ' {\n  filter: url(#px-crisp);\n}')
    return '\n\n'.join(out)

def build():
    src = open(os.path.join(HERE, 'pixel.src.css'), encoding='utf-8').read()
    sp = sprites.css()
    src = src.replace('/*@FONTS@*/', fonts())
    src = src.replace('/*@BASE@*/', '\n'.join(sp['base']))
    src = src.replace('/*@DAY@*/', '\n'.join(sp['day']))
    src = src.replace('/*@NIGHT@*/', '\n'.join(sp['night']))
    src = src.replace('@MPIXEL@', sprites.svg(sprites.ALL['pixel'], {'k': '#000'}))
    src = re.sub(r'O(\d)\(([^()]*(?:\([^()]*\))?[^()]*)\)', lambda m: O(int(m.group(1)), m.group(2).strip()), src)
    src = src.replace('FRAME', FRAME).replace('HARD4', HARD4).replace('HARD2', HARD2)
    src = src.replace('NOTCHHIT', NOTCHHIT).replace('NOTCHL', NOTCHL).replace('NOTCH', NOTCH)
    src = src.replace('$P', P)
    assert '\u2014' not in src
    open(OUT, 'w', encoding='utf-8', newline='\n').write(src)
    print('wrote', OUT, len(src))

if __name__ == '__main__':
    build()
