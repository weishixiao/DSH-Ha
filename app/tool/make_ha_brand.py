#!/usr/bin/env python3
"""Generate the original DSH-Ha current-whale brand and platform icons.

Run from repository root with Pillow. All artwork derives from the same cubic paths.
The open tail, swept fin and rising signal are original DSH-Ha artwork (AGPL-3.0).
"""
from pathlib import Path
from PIL import Image, ImageDraw
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BRAND = ROOT / 'app/assets/brand'
# Original current-whale: a rounded head, open rising tail and swept inner fin.
# Keep the full silhouette inside the adaptive launcher's 72-unit safe square.
BODY = 'M28 54 C28 44 36 39 46 40 C56 40 61 46 68 47 C73 48 76 45 77 41 C73 39 72 35 73 31 C79 31 83 34 84 39 C88 37 90 34 92 33 C94 41 90 48 82 50 C81 64 69 75 54 76 C39 77 28 69 28 57 C28 56 28 55 28 54Z'
BODY += ' M36 51 C36 52.1 36.9 53 38 53 C39.1 53 40 52.1 40 51 C40 49.9 39.1 49 38 49 C36.9 49 36 49.9 36 51Z'
FIN_PATH = 'M48 59 C55 62 62 61 68 56 C65 65 57 70 50 68 C47 66 46 62 48 59Z'
BELLY_PATH = 'M32 61 C39 68 50 71 61 68 C54 75 39 73 34 67 C33 65 32 63 32 61Z'
SIGNAL = 'M40 30 C40 27 42 25 45 25 C48 25 50 27 50 30 C50 33 48 35 45 35 C42 35 40 33 40 30Z'
import re

def shift_left(data):
    index = 0
    def coordinate(match):
        nonlocal index
        value = float(match.group()) - (5 if index % 2 == 0 else 0)
        index += 1
        return f'{value:g}'
    return re.sub(r'-?\d+(?:\.\d+)?', coordinate, data)

BODY, FIN_PATH, BELLY_PATH, SIGNAL = map(shift_left, (BODY, FIN_PATH, BELLY_PATH, SIGNAL))
LIGHT = ('#235BD8', '#235BD8')
DARK = ('#FFFFFF', '#FFFFFF')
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
    return '<defs>'+''.join(f'<linearGradient id="{n}" gradientUnits="userSpaceOnUse" x1="29" y1="34" x2="84" y2="78"><stop offset="0" stop-color="{colors[0]}"/><stop offset="1" stop-color="{colors[1]}"/></linearGradient>' for n in ['tail','fin','belly','bubble'])+'<linearGradient id="tile-bg" gradientUnits="userSpaceOnUse" x1="7.57" y1="-5.87" x2="100.43" y2="113.87"><stop offset="0" stop-color="#357BFA"/><stop offset="1" stop-color="#214CCB"/></linearGradient></defs>'

def glyph():
    return ''.join(f'<path id="{name}" fill="url(#{fill})" d="{d}"/>' for name,fill,d in [('body','tail',BODY),('fin-layer','fin',FIN_PATH),('belly-layer','belly',BELLY_PATH),('bubble-layer','bubble',SIGNAL)])

for name,light in [('glyph-light.svg',True),('glyph-dark.svg',False)]:
    (BRAND/name).write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="23 25 66 52">\n<!-- Original DSH-Ha current-whale; AGPL-3.0. -->\n'+defs(light)+glyph()+'\n</svg>\n',encoding='utf-8', newline='\n')
(BRAND/'glyph-mono.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="23 25 66 52"><path fill="currentColor" d="'+BODY+SIGNAL+'"/></svg>\n',encoding='utf-8', newline='\n')
(BRAND/'tile.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="18 18 72 72">\n<!-- Original DSH-Ha current-whale; AGPL-3.0. -->\n'+defs()+f'<path id="tile" fill="url(#tile-bg)" d="{path([(18,18),(90,18),(90,90),(18,90)])}"/>'+glyph()+'\n</svg>\n',encoding='utf-8', newline='\n')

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
    # Supersample curved edges and the negative-space eye consistently.
    mask = Image.new('L', (size * 4, size * 4))
    draw = ImageDraw.Draw(mask)
    def polygon(points, fill):
        draw.polygon([((x - left) * scale * 4, (y - top) * scale * 4) for x, y in points], fill=fill)
    import re
    def curve_polygon(data):
        tokens = re.findall(r'[MCZ]|-?\d+(?:\.\d+)?', data)
        polygons, points, current, i = [], [], None, 0
        while i < len(tokens):
            command = tokens[i]; i += 1
            if command == 'M':
                if points:
                    polygons.append(points)
                current = (float(tokens[i]), float(tokens[i + 1])); i += 2
                points = [current]
            elif command == 'C':
                a, b, c, d, e, f = map(float, tokens[i:i + 6]); i += 6
                x, y = current
                for k in range(1, 49):
                    t = k / 48; u = 1 - t
                    points.append((u*u*u*x + 3*u*u*t*a + 3*u*t*t*c + t*t*t*e,
                                   u*u*u*y + 3*u*u*t*b + 3*u*t*t*d + t*t*t*f))
                current = (e, f)
        return polygons + [points]
    for data in (BODY, SIGNAL):
        for points in curve_polygon(data):
            area = sum(a[0]*b[1] - b[0]*a[1] for a, b in zip(points, points[1:] + points[:1]))
            polygon(points, 255 if area > 0 else 0)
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
mono.write_text('<?xml version="1.0" encoding="utf-8"?>\n<!-- Original DSH-Ha current-whale; AGPL-3.0. -->\n<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="108dp" android:height="108dp" android:viewportWidth="108" android:viewportHeight="108"><path android:fillColor="#FFFFFFFF" android:pathData="'+BODY+SIGNAL+'"/></vector>\n',encoding='utf-8', newline='\n')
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
# iOS alternate app icons and matching launch handover art.
assets = ROOT / 'app/ios/Runner/Assets.xcassets'
for suffix, variant in [('', ''), ('Night', 'night'), ('Frost', 'frost'), ('Ink', 'ink')]:
    icon = assets / f'AppIcon{suffix}.appiconset/AppIcon{suffix}-1024.png'
    with Image.open(icon) as previous:
        assert previous.size == (1024, 1024)
    image(1024, variant=variant).convert('RGB').save(icon)
    launch_name = suffix or 'Mist'
    launch = assets / f'LaunchIcon{launch_name}.imageset/LaunchIcon{launch_name}.png'
    with Image.open(launch) as previous:
        size = previous.width
    image(size, variant=variant).convert('RGB').save(launch)

# A notification is monochrome and uses the same full silhouette as themed icons.
notification = res / 'drawable/ic_stat_dsh.xml'
notification.write_text(mono.read_text(encoding='utf-8').replace('108dp', '24dp'), encoding='utf-8', newline='\n')

# Website favicons and current product artwork derive from these exact masters.
for relative in ['site/home/dist/assets/dsh-go.svg', 'site/home/dist/assets/dsh-go-pop.svg']:
    target = ROOT / relative
    target.write_text((BRAND / 'tile.svg').read_text(encoding='utf-8'), encoding='utf-8', newline='\n')
(ROOT / 'site/share/favicon.svg').write_text((BRAND / 'glyph-light.svg').read_text(encoding='utf-8'), encoding='utf-8', newline='\n')
for relative in ['site/share/apple-touch-icon.png', 'CydiaIcon.png']:
    target = ROOT / relative
    with Image.open(target) as previous:
        size = previous.width
    image(size).convert('RGB').save(target)

# Empty runtime log artwork is product branding too, not a separate mascot.
log_art = ROOT / 'app/assets/engine/log/dsh-ha-log.jpg'
with Image.open(log_art) as previous:
    dimensions = previous.size
sheet = Image.new('RGB', dimensions, '#F1F5FF')
mark_size = round(min(dimensions) * 0.55)
mark = image(mark_size, foreground=True, variant='frost')
sheet.paste(mark, ((dimensions[0] - mark_size) // 2, (dimensions[1] - mark_size) // 2), mark)
sheet.save(log_art, quality=94, subsampling=0)
subprocess.run([sys.executable,str(ROOT/'app/tool/make_brand_mark.py')],check=True)
print('Generated DSH-Ha current-whale brand across Flutter, Android, iOS, OHOS, web and APT')
