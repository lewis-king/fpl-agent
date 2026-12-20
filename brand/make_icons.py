#!/usr/bin/env python3
"""FPL Agent logo candidates as flat vector shapes (see the armoury app-icon skill).
  python3 brand/make_icons.py    writes <name>.svg and sheet.png beside this file"""
import math, os, subprocess
INK, LIME, PAPER, GREEN = '#17211B', '#D8E467', '#F8F8F3', '#5F8F6D'
def pol(cx, cy, r, deg): a = math.radians(deg); return cx + r * math.cos(a), cy + r * math.sin(a)
def svg(body, bg): return f'<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024"><rect width="1024" height="1024" fill="{bg}"/>{body}</svg>'
def arc(cx, cy, r, a0, a1, colour, width, cap='butt'):
    x0, y0 = pol(cx, cy, r, a0); x1, y1 = pol(cx, cy, r, a1); big = 1 if abs(a1 - a0) > 180 else 0
    return f'<path d="M{x0:.1f} {y0:.1f} A{r} {r} 0 {big} 1 {x1:.1f} {y1:.1f}" fill="none" stroke="{colour}" stroke-width="{width}" stroke-linecap="{cap}"/>'

def armband(bg, band, letter, trim):
    """The captain's armband: a band wrapping out of both edges, a bold C on it."""
    b = arc(512, 2112, 1600, 245, 295, band, 500)                       # a gentle curve, as if round an arm
    t = arc(512, 2112, 1806, 245, 295, trim, 32) + arc(512, 2112, 1394, 245, 295, trim, 32)
    c = arc(512, 512, 158, 48, 312, letter, 104)
    return svg(b + t + c, bg)

def call(bg, bubble, out, into):
    """The agent ringing with the deal: a speech bubble holding one arrow out and one in."""
    b = f'<path d="M232 212 H792 a80 80 0 0 1 80 80 V612 a80 80 0 0 1 -80 80 H470 L300 846 V692 H232 a80 80 0 0 1 -80 -80 V292 a80 80 0 0 1 80 -80 Z" fill="{bubble}"/>'
    def arrow(y, d, colour):
        x0, x1 = (312, 712) if d > 0 else (712, 312)
        return (f'<path d="M{x0} {y} H{x1 - 40 * d}" stroke="{colour}" stroke-width="62" stroke-linecap="round" fill="none"/>'
                f'<path d="M{x1 - 96 * d} {y - 78} L{x1} {y} L{x1 - 96 * d} {y + 78}" stroke="{colour}" stroke-width="62" stroke-linecap="round" stroke-linejoin="round" fill="none"/>')
    return svg(b + arrow(366, 1, out) + arrow(540, -1, into), bg)

def board(bg, line, tick):
    """Sorted: a pitch on the tactics board with one bold tick through the centre circle."""
    p = (f'<rect x="262" y="152" width="500" height="720" rx="44" fill="none" stroke="{line}" stroke-width="40"/>'
         f'<path d="M262 512 H762" stroke="{line}" stroke-width="40"/>'
         f'<circle cx="512" cy="512" r="116" fill="{bg}" stroke="{line}" stroke-width="40"/>'
         f'<path d="M412 152 V262 H612 V152 M412 872 V762 H612 V872" fill="none" stroke="{line}" stroke-width="40"/>')
    t = lambda colour, w: f'<path d="M330 520 L474 664 L800 300" fill="none" stroke="{colour}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>'
    return svg(p + t(bg, 190) + t(tick, 116), bg)

def deadline(bg, dot, bright):
    """Always watching the clock: eleven hour dots and one lit at the deadline, the hand on it."""
    d = ''.join(f'<circle cx="{pol(512, 512, 330, 30 * k - 90)[0]:.1f}" cy="{pol(512, 512, 330, 30 * k - 90)[1]:.1f}" r="38" fill="{dot}"/>' for k in range(12) if k != 11)
    x, y = pol(512, 512, 330, 240); hx, hy = pol(512, 512, 180, 240)
    hand = f'<path d="M512 512 L{hx:.1f} {hy:.1f}" stroke="{bright}" stroke-width="56" stroke-linecap="round"/><circle cx="512" cy="512" r="46" fill="{bright}"/>'
    return svg(d + hand + f'<circle cx="{x:.1f}" cy="{y:.1f}" r="92" fill="{bright}"/>', bg)

def initial(bg, leg, tick):
    """A for Agent, with the tick as its crossbar."""
    a = f'<path d="M236 820 L512 204 L788 820" fill="none" stroke="{leg}" stroke-width="124" stroke-linecap="round" stroke-linejoin="round"/>'
    t = lambda colour, w: f'<path d="M400 600 L492 700 L700 452" fill="none" stroke="{colour}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>'
    return svg(a + t(bg, 150) + t(tick, 84), bg)

icons = {
    '1a-armband-dark': armband(INK, LIME, INK, INK),   '1b-armband-lime': armband(LIME, INK, LIME, LIME),
    '2a-call-dark': call(INK, LIME, INK, INK),       '2b-call-lime': call(LIME, INK, LIME, PAPER),
    '3a-tick-dark': board(INK, PAPER, LIME),           '3b-tick-paper': board(PAPER, INK, GREEN),
    '4a-deadline-dark': deadline(INK, PAPER, LIME),    '4b-deadline-lime': deadline(LIME, GREEN, INK),
    '5a-initial-dark': initial(INK, PAPER, LIME),      '5b-initial-paper': initial(PAPER, INK, GREEN),
}
here = os.path.dirname(os.path.abspath(__file__)); tiles = []
for name, s in icons.items():
    open(f'{here}/{name}.svg', 'w').write(s)
    subprocess.run(['rsvg-convert', '-w', '1024', f'{here}/{name}.svg', '-o', f'{here}/{name}.png'], check=True)
    cmd = ['magick', '-size', '700x560', 'xc:#3a4150']
    for size, x, y, r in [(512, 24, 24, 0.225), (96, 570, 24, 0.5), (48, 594, 150, 0.5)]:       # square tile, then round as WhatsApp shows a group photo
        rr = int(size * r)
        cmd += ['(', f'{here}/{name}.png', '-resize', f'{size}x{size}', '(', '+clone', '-alpha', 'extract', '-fill', 'black', '-colorize', '100', '-fill', 'white', '-draw', f'roundrectangle 0,0 {size - 1},{size - 1} {rr},{rr}', ')', '-alpha', 'off', '-compose', 'CopyOpacity', '-composite', ')', '-geometry', f'+{x}+{y}', '-compose', 'over', '-composite']
    cmd += ['-fill', 'white', '-pointsize', '26', '-annotate', '+570+300', name[:2].upper(), f'{here}/_{name}.png']
    subprocess.run(cmd, check=True); tiles.append(f'{here}/_{name}.png')
subprocess.run(['magick', 'montage'] + tiles + ['-tile', '4x', '-geometry', '+6+6', '-background', '#20242c', f'{here}/sheet.png'], check=True)
for t in tiles: os.remove(t)
print(len(icons), 'icons')
