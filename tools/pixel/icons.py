# 11x11 pixel icons. k = ink (or currentColor for single-colour icons), f = fill (status colour).
ICONS = {
 'good': ["...kkkkk...",".kkfffffkk.",".kfffffffk.","kfffffffkfk","kffffffkkfk","kfkfffkkffk","kfkkfkkfffk","kffkkkffffk",".kffkffffk.",".kkfffffkk.","...kkkkk..."],
 'warning': [".....k.....","....kfk....","....kfk....","...kfffk...","...kfkfk...","..kffkffk..","..kffkffk..",".kfffffffk.",".kfffkfffk.","kfffffffffk","kkkkkkkkkkk"],
 'serious': [".....k.....","....kfk....","...kfffk...","..kfkkkfk..",".kfkfffkfk.","kfffffkfffk",".kfffkfffk.","..kfffffk..","...kfkfk...","....kfk....",".....k....."],
 'critical': [".kkkkkkkkk.","kfffffffffk","kfkfffffkfk","kffkfffkffk","kfffkfkfffk","kffffkffffk","kfffkfkfffk","kffkfffkffk","kfkfffffkfk","kfffffffffk",".kkkkkkkkk."],
 'neutral': [".fffffffff.","f.........f","f.........f","f.........f","f.........f","f..fffff..f","f.........f","f.........f","f.........f","f.........f",".fffffffff."],
 'today': ["..k.....k..","kkkkkkkkkkk","kkkkkkkkkkk","k.........k","k.k.k.k.k.k","k.........k","k.k.k.kkk.k","k.....kkk.k","k.k.k.kkk.k","k.........k","kkkkkkkkkkk"],
 'renewals': ["...kkkkk.k.",".kk.....kk.",".k.....kkk.","k..........","k..........","k.........k","..........k","..........k",".kkk.....k.",".kk.....kk.",".k.kkkkk..."],
 'spend': ["...kkkkk...",".kk.....kk.",".k...k...k.","k...kkkk..k","k..k.k....k","k...kkk...k","k....k.k..k","k..kkkk...k",".k...k...k.",".kk.....kk.","...kkkkk..."],
 'title': [".kkkkkk....",".k....kk...",".k.kk.k.k..",".k....kkkk.",".k.kkkkk.k.",".k.......k.",".k.kkkkk.k.",".k.......k.",".k.kkkk..k.",".k.......k.",".kkkkkkkkk."],
 'register': [".kkkkkkkkk.",".k.k.....k.",".k.k.kkk.k.",".k.k.....k.",".k.k.kkk.k.",".k.k.....k.",".k.k.....k.",".k.k.....k.",".kkkkkkkkk.",".k.......k.","..kkkkkkkk."],
 'servicenow': ["kkkkkkkkkkk","k.........k","k.k.......k","k..k......k","k.k..kkk..k","k.........k","k.........k","kkkkkkkkkkk","....kkk....","..kkkkkkk..","..........."],
 'paper': [".kkkkkkkk..","k.k......k.",".kk.kkkk.k.","..k......k.","..k.kkkk.k.","..k......k.","..k.kkk..k.","..k......k.","..k.....kkk","..k....k..k","...kkkkkkk."],
 'seats': [".....k.....",".....k.....","....kkk....","....kkk....","kkkkkkkkkkk",".kkkkkkkkk.","...kkkkk...","..kkk.kkk..","..kk...kk..",".kk.....kk.","..........."],
 'hygiene': ["...kkkkk...","....k.k....","....k.k....","...k...k...","..k.....k..",".k.......k.","k.kkkkkkk.k","k.kkkkkkk.k","k.kkkkkkk.k",".k.......k.","..kkkkkkk.."],
 'other': ["...k...k...","....kkk....","...k...k...","..k.....k..",".k...k...k.","k...kkk...k","k....k....k","k.........k","k.........k",".k.......k.","..kkkkkkk.."],
 'settings': ["....kkk....",".kk.k.k.kk.",".k.k...k.k.","..k.....k..","kk..kkk..kk","k...k.k...k","kk..kkk..kk","..k.....k..",".k.k...k.k.",".kk.k.k.kk.","....kkk...."],
 'theme': ["...kkkkk...",".kk..kkkkk.",".k...kkkkk.","k....kkkkkk","k....kkkkkk","k....kkkkkk","k....kkkkkk","k....kkkkkk",".k...kkkkk.",".kk..kkkkk.","...kkkkk..."],
 'cursor': ["kk......","kfk.....","kffk....","kfffk...","kffffk..","kfffffk.","kffffk..","kfffk...","kffk....","kfk.....","kk......"],
}
def path(rows, ch):
    d=[]
    for y,row in enumerate(rows):
        x=0
        while x<len(row):
            if row[x]==ch:
                s=x
                while x<len(row) and row[x]==ch: x+=1
                d.append(f"M{s} {y}h{x-s}v1h-{x-s}z")
            else: x+=1
    return ''.join(d)
def sprite():
    out=['<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>']
    for name,rows in ICONS.items():
        w=len(rows[0]); h=len(rows)
        for r in rows: assert len(r)==w,(name,r)
        assert h==11,name
        k=path(rows,'k'); f=path(rows,'f')
        out.append(f'<symbol id="i-{name}" viewBox="0 0 {w} {h}" shape-rendering="crispEdges">'
                   +(f'<path d="{f}" style="fill:var(--ic-f,currentColor)"/>' if f else '')
                   +(f'<path d="{k}" style="fill:var(--ic-k,currentColor)"/>' if k else '')+'</symbol>')
    out.append('<filter id="px-crisp" color-interpolation-filters="sRGB"><feComponentTransfer><feFuncA type="discrete" tableValues="0 1"/></feComponentTransfer></filter>')
    out.append('</defs></svg>')
    return ''.join(out)
