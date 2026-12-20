#!/usr/bin/env python3
"""FPL Agent logo round two: the letters F, P, L and A as the mark. Letters are drawn as strokes, not a font.
  python3 brand/make_marks.py    writes m*.svg and sheet-letters.png beside this file"""
import os, subprocess
INK, LIME, PAPER, GREEN = '#17211B', '#D8E467', '#F8F8F3', '#5F8F6D'
def svg(body, bg): return f'<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024"><rect width="1024" height="1024" fill="{bg}"/>{body}</svg>'
def stroke(d, colour, sw, cap='butt'): return f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{sw}" stroke-linecap="{cap}" stroke-linejoin="round"/>'
def letter(ch, x, y, w, h, sw, colour, bar=True):
    if ch == 'F': d = f'M{x} {y + h} V{y} H{x + w} M{x} {y + h * 0.52} H{x + w * 0.78}'
    if ch == 'L': d = f'M{x} {y} V{y + h} H{x + w}'
    if ch == 'P': r = h * 0.27; d = f'M{x} {y + h} V{y} H{x + w - r} A{r} {r} 0 0 1 {x + w - r} {y + 2 * r} H{x}'
    if ch == 'A': d = f'M{x} {y + h} L{x + w / 2} {y} L{x + w} {y + h}' + (f' M{x + w * 0.2} {y + h * 0.66} H{x + w * 0.8}' if bar else '')
    return stroke(d, colour, sw)
def word(x, y, w, h, gap, sw, colour): return ''.join(letter(c, x + i * (w + gap), y, w, h, sw, colour) for i, c in enumerate('FPL'))
BIG = lambda colour: letter('A', 212, 170, 600, 680, 120, colour, bar=False)

def aframe(bg, a, small, tick):
    """A as the roof, FPL living under it, the tick as the crossbar."""
    t = lambda c, w: stroke('M396 540 L478 626 L672 404', c, w, 'round')
    return svg(BIG(a) + t(bg, 138) + t(tick, 78) + word(372, 716, 70, 134, 35, 32, small), bg)

def band(bg, a, strap, cut):
    """A wearing the captain's armband, FPL on the band."""
    return svg(BIG(a) + f'<rect x="206" y="486" width="612" height="168" rx="20" fill="{bg}"/><rect x="226" y="506" width="572" height="128" rx="12" fill="{strap}"/>' + word(380, 532, 62, 76, 39, 26, cut), bg)

def shades(bg, a, lens, small):
    """The agent: an A in sunglasses, FPL under it."""
    g = (f'<rect x="262" y="470" width="500" height="150" rx="40" fill="{bg}"/>'
         f'<path d="M290 500 H734" stroke="{lens}" stroke-width="34" stroke-linecap="round"/>'
         f'<path d="M316 500 H496 V552 a52 52 0 0 1 -52 52 H368 a52 52 0 0 1 -52 -52 Z M528 500 H708 V552 a52 52 0 0 1 -52 52 H580 a52 52 0 0 1 -52 -52 Z" fill="{lens}"/>')
    return svg(BIG(a) + g + word(372, 716, 70, 134, 35, 32, small), bg)

def grid(bg, text, tile, a):
    """Four letters, four squares, the A lit up."""
    cell = lambda ch, cx, cy, c: letter(ch, cx - (95 if ch == 'A' else 80), cy - 115, 190 if ch == 'A' else 160, 230, 60, c)
    return svg(cell('F', 322, 322, text) + cell('P', 702, 322, text) + cell('L', 322, 702, text)
               + f'<rect x="522" y="522" width="360" height="360" rx="64" fill="{tile}"/>' + cell('A', 702, 702, a), bg)

def arrow(bg, text, up):
    """FPL then an A that is a green arrow: rank going up."""
    x, y, h = 112, 352, 320
    a = f'<polygon points="{x + 600} {y + h + 32} {x + 705} {y - 32} {x + 810} {y + h + 32} {x + 705} {y + h * 0.66}" fill="{up}" stroke="{up}" stroke-width="24" stroke-linejoin="round"/>'
    return svg(f'<g transform="translate(512 512) skewX(-9) translate(-512 -512)">{word(x, y, 140, h, 62, 66, text)}{a}</g>', bg)

def slash(bg, text, accent):
    """FPL/A, written like a call sign."""
    x, y, h = 92, 372, 280
    s = stroke(f'M{x + 520} {y + h + 50} L{x + 620} {y - 50}', accent, 50, 'round')
    return svg(f'<g transform="translate(512 512) skewX(-9) translate(-512 -512)">{word(x, y, 124, h, 52, 58, text)}{s}{letter("A", x + 664, y, 176, h, 58, accent)}</g>', bg)

icons = {
    '06a-aframe-dark': aframe(INK, PAPER, PAPER, LIME),   '06b-aframe-lime': aframe(LIME, INK, INK, GREEN),
    '07a-band-dark': band(INK, PAPER, LIME, INK),         '07b-band-lime': band(LIME, INK, PAPER, INK),
    '08a-shades-dark': shades(INK, PAPER, LIME, PAPER),   '08b-shades-lime': shades(LIME, INK, PAPER, INK),
    '09a-grid-dark': grid(INK, PAPER, LIME, INK),         '09b-grid-lime': grid(LIME, INK, INK, LIME),
    '10a-arrow-dark': arrow(INK, PAPER, LIME),            '10b-arrow-lime': arrow(LIME, INK, GREEN),
    '11a-slash-dark': slash(INK, PAPER, LIME),            '11b-slash-paper': slash(PAPER, INK, GREEN),
}
here = os.path.dirname(os.path.abspath(__file__)); tiles = []
for name, s in icons.items():
    open(f'{here}/m{name}.svg', 'w').write(s)
    subprocess.run(['rsvg-convert', '-w', '1024', f'{here}/m{name}.svg', '-o', f'{here}/m{name}.png'], check=True)
    cmd = ['magick', '-size', '700x560', 'xc:#3a4150']
    for size, x, y, r in [(512, 24, 24, 0.225), (96, 570, 24, 0.5), (48, 594, 150, 0.5)]:
        rr = int(size * r)
        cmd += ['(', f'{here}/m{name}.png', '-resize', f'{size}x{size}', '(', '+clone', '-alpha', 'extract', '-fill', 'black', '-colorize', '100', '-fill', 'white', '-draw', f'roundrectangle 0,0 {size - 1},{size - 1} {rr},{rr}', ')', '-alpha', 'off', '-compose', 'CopyOpacity', '-composite', ')', '-geometry', f'+{x}+{y}', '-compose', 'over', '-composite']
    cmd += ['-fill', 'white', '-font', 'DejaVu-Sans-Bold', '-pointsize', '30', '-annotate', '+566+300', name[:3].upper().lstrip('0'), f'{here}/_{name}.png']
    subprocess.run(cmd, check=True); tiles.append(f'{here}/_{name}.png')
subprocess.run(['magick', 'montage'] + tiles + ['-tile', '4x', '-geometry', '+6+6', '-background', '#20242c', f'{here}/sheet-letters.png'], check=True)
for t in tiles: os.remove(t)
print(len(icons), 'marks')
