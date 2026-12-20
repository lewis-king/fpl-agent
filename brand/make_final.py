#!/usr/bin/env python3
"""The chosen FPL Agent logo (armband A, wide lettering, FPL green on near-black) and its exports.
  python3 brand/make_final.py    writes brand/final/*"""
import os, subprocess
GREEN, INK, WHITE = '#00FF85', '#10161A', '#FFFFFF'
def letter(ch, x, y, w, h, sw):
    k = sw / 2
    if ch == 'F': d = f'M{x + k} {y + h} V{y + k} H{x + w} M{x + k} {y + h * 0.47} H{x + w * 0.74}'
    if ch == 'L': d = f'M{x + k} {y} V{y + h - k} H{x + w}'
    if ch == 'P': r = h * 0.26 - k / 2; d = f'M{x + k} {y + h} V{y + k} H{x + w - k - r} A{r} {r} 0 0 1 {x + w - k - r} {y + k + 2 * r} H{x + k}'
    return f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="{sw}" stroke-linecap="butt" stroke-linejoin="miter"/>'
def mark(sw):
    w, h, gap, band = 128, 116, 56, 200
    x0, y, top = 512 - (3 * w + 2 * gap) / 2, 570 - h / 2, 570 - band / 2
    return (f'<path d="M212 850 L512 170 L812 850" fill="none" stroke="{WHITE}" stroke-width="120" stroke-linejoin="round"/>'
            f'<rect x="176" y="{top - 20}" width="672" height="{band + 40}" rx="26" fill="{INK}"/><rect x="196" y="{top}" width="632" height="{band}" rx="16" fill="{GREEN}"/>'
            + ''.join(letter(c, x0 + i * (w + gap), y, w, h, sw) for i, c in enumerate('FPL')))
def svg(body, scale=1.0, bg=INK):
    ground = f'<rect width="1024" height="1024" fill="{bg}"/>' if bg else ''
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">{ground}<g transform="translate(512 512) scale({scale}) translate(-512 -512)">{body}</g></svg>'
out = os.path.dirname(os.path.abspath(__file__)) + '/final'
def write(name, s, sizes):
    open(f'{out}/{name}.svg', 'w').write(s)
    for px in sizes: subprocess.run(['rsvg-convert', '-w', str(px), f'{out}/{name}.svg', '-o', f'{out}/{name}-{px}.png'], check=True)
write('fpl-agent-icon', svg(mark(25)), [1024, 512, 192, 64, 32])            # square, full bleed: app and web icon
write('fpl-agent-round', svg(mark(25), 0.84), [1024])                       # pulled in for a round crop: WhatsApp group photo
write('fpl-agent-mark', svg(mark(25), 1.0, None), [1024])                   # no ground, for dark pages
write('_thin', svg(mark(22)), [1024])                                       # as voted, for comparison only
