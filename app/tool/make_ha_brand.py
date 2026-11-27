#!/usr/bin/env python3
"""Create original DSH-Ha HA monogram masters and Android/OHOS launcher assets.

Run from repository root. Requires Pillow. Does not change iOS assets.
The simple HA polygons are original DSH-Ha artwork, licensed AGPL-3.0.
"""
from pathlib import Path
from PIL import Image, ImageDraw
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BRAND = ROOT / 'app/assets/brand'
# Keep the HA narrow enough for the drawer lockup without FittedBox scaling,
# and inside the launcher's visible 72-unit square. All renderings use this grid.
H = [(29,34),(37,34),(37,50.5),(47,50.5),(47,34),(55,34),(55,78),(47,78),(47,59.3),(37,59.3),(37,78),(29,78)]
A = [(58,78),(67,34),(75,34),(84,78),(76,78),(74,67),(67,67),(65,78)]
HOLE = [(69,58.2),(73,58.2),(71,46.1)]
FIN = [(29,34),(37,34),(37,78),(29,78)]
BELLY = [(47,34),(55,34),(55,78),(47,78)]
LIGHT = ('#216CB5', '#147F8B')
DARK = ('#F5FBFF', '#97F3E2')
MONO = '#F5F7FB'
NS = '{http://schemas.android.com/apk/res/android}'


def background_spec(variant):
    import xml.etree.ElementTree as ET
    suffix = f'_{variant}' if variant else ''
    source = ROOT / f'app/android/app/src/main/res/drawable/ic_launcher{suffix}_background.xml'
    gradient = ET.parse(source).getroot().find('.//gradient')
    coords = tuple(float(gradient.get(NS + key)) for key in ('startX', 'startY', 'endX', 'endY'))
    colors = tuple('#' + item.get(NS + 'color')[3:] for item in gradient.findall('item'))
    return coords, colors

def path(points):
    out = 'M' + ' '.join(map(str,points[0]))
    for x,y in points[1:] + points[:1]:
        out += f'C{x} {y} {x} {y} {x} {y}'
    return out+'Z'

def defs(light=False):
    colors = LIGHT if light else DARK
    return '<defs>'+''.join(f'<linearGradient id="{n}" gradientUnits="userSpaceOnUse" x1="29" y1="34" x2="84" y2="78"><stop offset="0" stop-color="{colors[0]}"/><stop offset="1" stop-color="{colors[1]}"/></linearGradient>' for n in ['tail','fin','belly','bubble'])+'<linearGradient id="tile-bg" gradientUnits="userSpaceOnUse" x1="18" y1="18" x2="90" y2="90"><stop offset="0" stop-color="#123E67"/><stop offset="1" stop-color="#087E83"/></linearGradient></defs>'

def glyph():
    return ''.join(f'<path id="{name}" fill="url(#{fill})" d="{d}"/>' for name,fill,d in [('body','tail',path(H)),('fin-layer','fin',path(FIN)),('belly-layer','belly',path(BELLY)),('bubble-layer','bubble',path(A)+path(HOLE))])

for name,light in [('glyph-light.svg',True),('glyph-dark.svg',False)]:
    (BRAND/name).write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="29 34 55 44">\n<!-- Original DSH-Ha HA monogram; AGPL-3.0. -->\n'+defs(light)+glyph()+'\n</svg>\n',encoding='utf-8', newline='\n')
(BRAND/'glyph-mono.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="29 34 55 44"><path fill="currentColor" d="'+path(H)+path(A)+path(HOLE)+'"/></svg>\n',encoding='utf-8', newline='\n')
(BRAND/'tile.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="18 18 72 72">\n<!-- Original DSH-Ha HA monogram; AGPL-3.0. -->\n'+defs()+f'<path id="tile" fill="url(#tile-bg)" d="{path([(18,18),(90,18),(90,90),(18,90)])}"/>'+glyph()+'\n</svg>\n',encoding='utf-8', newline='\n')

from functools import lru_cache
from PIL import ImageColor


@lru_cache(maxsize=None)
def gradient_image(size, box, coords, colors):
    """SVG/Flutter user-space linear gradient, sampled at pixel centres."""
    left, top, width = box
    x1, y1, x2, y2 = coords
    dx, dy = x2 - x1, y2 - y1
    length2 = dx * dx + dy * dy
    step = width / size
    xs = [(left + (x + 0.5) * step - x1) * dx for x in range(size)]
    ramp = Image.new('L', (size, size))
    ramp.putdata([
        round(255 * max(0, min(1, (x + (top + (y + 0.5) * step - y1) * dy) / length2)))
        for y in range(size) for x in xs
    ])
    start, end = (ImageColor.getrgb(color) for color in colors)
    channels = [ramp.point([round(a + (b - a) * t / 255) for t in range(256)]) for a, b in zip(start, end)]
    return Image.merge('RGB', channels).convert('RGBA')


def background(size, variant='', box=(0, 0, 108)):
    coords, colors = background_spec(variant)
    return gradient_image(size, box, coords, colors).copy()


@lru_cache(maxsize=None)
def image(size, foreground=False, variant=''):
    # Adaptive foregrounds include the full 108 grid. Legacy icons show the same
    # visible 72 as AppIconPreview, rather than shrinking the glyph a second time.
    box = (0, 0, 108) if foreground else (18, 18, 72)
    left, top, width = box
    scale = size / width
    # Supersample the common mask so the A counter and diagonal retain coverage.
    mask = Image.new('L', (size * 4, size * 4))
    draw = ImageDraw.Draw(mask)
    def polygon(points, fill):
        draw.polygon([((x - left) * scale * 4, (y - top) * scale * 4) for x, y in points], fill=fill)
    for points in [H, A]:
        polygon(points, 255)
    polygon(HOLE, 0)
    mask = mask.resize((size, size), Image.Resampling.LANCZOS)
    if variant == 'ink':
        glyph = Image.new('RGBA', (size, size), MONO)
    else:
        glyph = gradient_image(size, box, (29, 34, 84, 78), LIGHT if variant == 'frost' else DARK)
    glyph = glyph.copy()
    glyph.putalpha(mask)
    out = Image.new('RGBA', (size, size)) if foreground else background(size, variant, box)
    return Image.alpha_composite(out, glyph)
image(1024).save(BRAND/'dsh-ha-icon.png')
res=ROOT/'app/android/app/src/main/res'
for folder in ['mdpi','hdpi','xhdpi','xxhdpi','xxxhdpi']:
    for file in (res/f'mipmap-{folder}').glob('ic_launcher*.png'):
        with Image.open(file) as old:
            size=old.width
        variant=next((v for v in ['night','frost','ink'] if v in file.stem),'')
        image(size,'foreground' in file.stem,variant).save(file)
mono=res/'drawable/ic_launcher_monochrome.xml'
mono.write_text('<?xml version="1.0" encoding="utf-8"?>\n<!-- Original DSH-Ha HA monogram; AGPL-3.0. -->\n<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="108dp" android:height="108dp" android:viewportWidth="108" android:viewportHeight="108"><path android:fillColor="#FFFFFFFF" android:pathData="'+path(H)+path(A)+path(HOLE)+'"/></vector>\n',encoding='utf-8', newline='\n')
for base in [ROOT/'app/ohos/AppScope/resources/base/media',ROOT/'app/ohos/entry/src/main/resources/base/media']:
    for file in base.glob('*.png'):
        if file.stem not in ['foreground','background','night_foreground','night_background','frost_foreground','frost_background','ink_foreground','ink_background','icon','start_icon']:
            continue
        with Image.open(file) as old:
            size=old.width
        variant=next((v for v in ['night','frost','ink'] if v in file.stem),'')
        if 'background' in file.stem:
            background(size, variant).save(file)
        else:
            image(size,'foreground' in file.stem,variant).save(file)
subprocess.run([sys.executable,str(ROOT/'app/tool/make_brand_mark.py')],check=True)
print('Generated original DSH-Ha brand masters and Android/OHOS launchers')
