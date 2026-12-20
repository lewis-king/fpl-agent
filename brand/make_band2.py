#!/usr/bin/env python3
"""FPL Agent logo round four: the armband A in the Fantasy Premier League green, with eight letter styles for FPL.
  python3 brand/make_band2.py    writes c*.svg and sheet-band2.png beside this file"""
import os, subprocess
GREEN, PURPLE, INK, WHITE = '#00FF85', '#37003C', '#10161A', '#FFFFFF'
def svg(body, bg): return f'<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024"><rect width="1024" height="1024" fill="{bg}"/>{body}</svg>'
def letter(ch, x, y, w, h, sw, colour, soft=False):
    k = sw / 2; cap, join = ('round', 'round') if soft else ('butt', 'miter')
    if soft: x, y, w, h = x + k, y + k, w - sw, h - sw; k = 0
    if ch == 'F': d = f'M{x + k} {y + h} V{y + k} H{x + w} M{x + k} {y + h * 0.47} H{x + w * 0.74}'
    if ch == 'L': d = f'M{x + k} {y} V{y + h - k} H{x + w}'
    if ch == 'P': r = h * 0.26 - k / 2; d = f'M{x + k} {y + h} V{y + k} H{x + w - k - r} A{r} {r} 0 0 1 {x + w - k - r} {y + k + 2 * r} H{x + k}'
    return f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{sw}" stroke-linecap="{cap}" stroke-linejoin="{join}"/>'
def drawn(colour, strap, w=92, h=132, gap=46, sw=26, soft=False, skew=0, stencil=False, cy=570):
    x0, y = 512 - (3 * w + 2 * gap) / 2, cy - h / 2
    out = ''.join(letter(c, x0 + i * (w + gap), y, w, h, sw, colour, soft) for i, c in enumerate('FPL'))
    if stencil: out += ''.join(f'<rect x="{x0 + i * (w + gap) + sw + 5}" y="{y - 2}" width="9" height="{h + 4}" fill="{strap}"/>' for i in range(3))
    return f'<g transform="translate(512 {cy}) skewX({skew}) translate(-512 {-cy})">{out}</g>' if skew else out
def font(colour, strap, family='Adwaita Sans', weight=900, style='normal', size=176, spacing=14):
    return f'<text x="{512 + spacing / 2}" y="{570 + size * 0.364:.0f}" text-anchor="middle" font-family="{family}" font-weight="{weight}" font-style="{style}" font-size="{size}" letter-spacing="{spacing}" fill="{colour}">FPL</text>'
def mark(bg, a, strap, cut, letters, band=200, **kw):
    legs = f'<path d="M212 850 L512 170 L812 850" fill="none" stroke="{a}" stroke-width="120" stroke-linejoin="round"/>'
    top = 570 - band / 2
    return svg(legs + f'<rect x="176" y="{top - 20}" width="672" height="{band + 40}" rx="26" fill="{bg}"/><rect x="196" y="{top}" width="632" height="{band}" rx="16" fill="{strap}"/>' + letters(cut, strap, **kw), bg)
icons = {
    '01-heavy':      mark(INK, WHITE, GREEN, INK, font),
    '02-heavy-italic': mark(INK, WHITE, GREEN, INK, font, style='italic'),
    '03-block':      mark(INK, WHITE, GREEN, INK, drawn),
    '04-rounded':    mark(INK, WHITE, GREEN, INK, drawn, soft=True, sw=28),
    '05-stencil':    mark(INK, WHITE, GREEN, INK, drawn, stencil=True, sw=30, w=98),
    '06-tall':       mark(INK, WHITE, GREEN, INK, drawn, band=250, w=74, h=186, gap=52, sw=27),
    '07-wide':       mark(INK, WHITE, GREEN, INK, drawn, w=128, h=112, gap=56, sw=22),
    '08-sprint':     mark(INK, WHITE, GREEN, INK, drawn, skew=-14, sw=27),
    '09-purple':     mark(PURPLE, WHITE, GREEN, PURPLE, font),
    '10-green-ground': mark(GREEN, INK, INK, GREEN, font),
    '11-green-A':    mark(INK, GREEN, WHITE, INK, font),
    '12-white':      mark(WHITE, INK, GREEN, INK, font),
}
here = os.path.dirname(os.path.abspath(__file__)); tiles = []
for name, s in icons.items():
    open(f'{here}/c{name}.svg', 'w').write(s)
    subprocess.run(['rsvg-convert', '-w', '1024', f'{here}/c{name}.svg', '-o', f'{here}/c{name}.png'], check=True)
    cmd = ['magick', '-size', '700x560', 'xc:#3a4150']
    for size, x, y, r in [(512, 24, 24, 0.225), (96, 570, 24, 0.5), (48, 594, 150, 0.5)]:
        rr = int(size * r)
        cmd += ['(', f'{here}/c{name}.png', '-resize', f'{size}x{size}', '(', '+clone', '-alpha', 'extract', '-fill', 'black', '-colorize', '100', '-fill', 'white', '-draw', f'roundrectangle 0,0 {size - 1},{size - 1} {rr},{rr}', ')', '-alpha', 'off', '-compose', 'CopyOpacity', '-composite', ')', '-geometry', f'+{x}+{y}', '-compose', 'over', '-composite']
    cmd += ['-fill', 'white', '-font', 'DejaVu-Sans-Bold', '-pointsize', '34', '-annotate', '+586+300', str(int(name[:2])), f'{here}/_{name}.png']
    subprocess.run(cmd, check=True); tiles.append(f'{here}/_{name}.png')
subprocess.run(['magick', 'montage'] + tiles + ['-tile', '4x', '-geometry', '+6+6', '-background', '#20242c', f'{here}/sheet-band2.png'], check=True)
for t in tiles: os.remove(t)
