#!/usr/bin/env python3
"""FPL Agent logo round three: the A in a captain's armband reading FPL, in several colourways.
  python3 brand/make_band.py    writes b*.svg and sheet-band.png beside this file"""
import os, subprocess
def svg(body, bg): return f'<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024"><rect width="1024" height="1024" fill="{bg}"/>{body}</svg>'
def stroke(d, colour, sw): return f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{sw}" stroke-linecap="butt" stroke-linejoin="miter"/>'
def letter(ch, x, y, w, h, sw, colour):
    """Every letter sits exactly inside its box, so tops and bottoms line up."""
    k = sw / 2
    if ch == 'F': d = f'M{x + k} {y + h} V{y + k} H{x + w} M{x + k} {y + h * 0.5} H{x + w * 0.8}'
    if ch == 'L': d = f'M{x + k} {y} V{y + h - k} H{x + w}'
    if ch == 'P': r = h * 0.27 - k / 2; d = f'M{x + k} {y + h} V{y + k} H{x + w - k - r} A{r} {r} 0 0 1 {x + w - k - r} {y + k + 2 * r} H{x + k}'
    return stroke(d, colour, sw)
def mark(bg, a, strap, cut):
    legs = f'<path d="M212 850 L512 170 L812 850" fill="none" stroke="{a}" stroke-width="120" stroke-linejoin="round"/>'
    w, h, gap, sw = 84, 104, 44, 34
    x0 = 512 - (3 * w + 2 * gap) / 2
    fpl = ''.join(letter(c, x0 + i * (w + gap), 518, w, h, sw, cut) for i, c in enumerate('FPL'))
    return svg(legs + f'<rect x="196" y="470" width="632" height="200" rx="22" fill="{bg}"/><rect x="216" y="490" width="592" height="160" rx="14" fill="{strap}"/>' + fpl, bg)
INK, PAPER = '#17211B', '#F8F8F3'
icons = {
    'A-green':  mark(INK, PAPER, '#2FA36B', PAPER),
    'B-gold':   mark('#12382A', PAPER, '#F2B632', '#12382A'),
    'C-red':    mark('#101B33', '#FFFFFF', '#E5383B', '#FFFFFF'),
    'D-sky':    mark(INK, PAPER, '#6CC4EE', INK),
    'E-pitch':  mark('#1F7A4D', PAPER, INK, PAPER),
    'F-paper':  mark(PAPER, INK, '#2FA36B', PAPER),
    'G-orange': mark(INK, PAPER, '#FF7A1A', INK),
    'H-white':  mark(INK, '#2FA36B', PAPER, INK),
}
here = os.path.dirname(os.path.abspath(__file__)); tiles = []
for name, s in icons.items():
    open(f'{here}/b{name}.svg', 'w').write(s)
    subprocess.run(['rsvg-convert', '-w', '1024', f'{here}/b{name}.svg', '-o', f'{here}/b{name}.png'], check=True)
    cmd = ['magick', '-size', '700x560', 'xc:#3a4150']
    for size, x, y, r in [(512, 24, 24, 0.225), (96, 570, 24, 0.5), (48, 594, 150, 0.5)]:
        rr = int(size * r)
        cmd += ['(', f'{here}/b{name}.png', '-resize', f'{size}x{size}', '(', '+clone', '-alpha', 'extract', '-fill', 'black', '-colorize', '100', '-fill', 'white', '-draw', f'roundrectangle 0,0 {size - 1},{size - 1} {rr},{rr}', ')', '-alpha', 'off', '-compose', 'CopyOpacity', '-composite', ')', '-geometry', f'+{x}+{y}', '-compose', 'over', '-composite']
    cmd += ['-fill', 'white', '-font', 'DejaVu-Sans-Bold', '-pointsize', '34', '-annotate', '+590+300', name[0], f'{here}/_{name}.png']
    subprocess.run(cmd, check=True); tiles.append(f'{here}/_{name}.png')
subprocess.run(['magick', 'montage'] + tiles + ['-tile', '4x', '-geometry', '+6+6', '-background', '#20242c', f'{here}/sheet-band.png'], check=True)
for t in tiles: os.remove(t)
