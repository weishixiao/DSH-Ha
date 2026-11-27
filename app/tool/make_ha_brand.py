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
H = [(29,34),(37,34),(37,49),(47,49),(47,34),(55,34),(55,74),(47,74),(47,57),(37,57),(37,74),(29,74)]
A = [(58,74),(67,34),(75,34),(84,74),(76,74),(74,64),(67,64),(65,74)]
HOLE = [(69,56),(73,56),(71,45)]
FIN = [(29,34),(37,34),(37,74),(29,74)]
BELLY = [(47,34),(55,34),(55,74),(47,74)]

def path(points):
    out = 'M' + ' '.join(map(str,points[0]))
    for x,y in points[1:] + points[:1]:
        out += f'C{x} {y} {x} {y} {x} {y}'
    return out+'Z'

def defs(light=False):
    colors = ['#216CB5','#147F8B'] if light else ['#F5FBFF','#97F3E2']
    return '<defs>'+''.join(f'<linearGradient id="{n}" gradientUnits="userSpaceOnUse" x1="29" y1="34" x2="84" y2="74"><stop offset="0" stop-color="{colors[0]}"/><stop offset="1" stop-color="{colors[1]}"/></linearGradient>' for n in ['tail','fin','belly','bubble'])+'<linearGradient id="tile-bg" gradientUnits="userSpaceOnUse" x1="18" y1="18" x2="90" y2="90"><stop offset="0" stop-color="#123E67"/><stop offset="1" stop-color="#087E83"/></linearGradient></defs>'

def glyph():
    return ''.join(f'<path id="{name}" fill="url(#{fill})" d="{d}"/>' for name,fill,d in [('body','tail',path(H)),('fin-layer','fin',path(FIN)),('belly-layer','belly',path(BELLY)),('bubble-layer','bubble',path(A)+path(HOLE))])

for name,light in [('glyph-light.svg',True),('glyph-dark.svg',False)]:
    (BRAND/name).write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="29 34 55 40">\n<!-- Original DSH-Ha HA monogram; AGPL-3.0. -->\n'+defs(light)+glyph()+'\n</svg>\n',encoding='utf-8', newline='\n')
(BRAND/'glyph-mono.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="29 34 55 40"><path fill="currentColor" d="'+path(H)+path(A)+path(HOLE)+'"/></svg>\n',encoding='utf-8', newline='\n')
(BRAND/'tile.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="18 18 72 72">\n<!-- Original DSH-Ha HA monogram; AGPL-3.0. -->\n'+defs()+f'<path id="tile" fill="url(#tile-bg)" d="{path([(18,18),(90,18),(90,90),(18,90)])}"/>'+glyph()+'\n</svg>\n',encoding='utf-8', newline='\n')

def image(size,foreground=False,variant=''):
    scale=size/108
    palette={'night':(15,26,47,255),'frost':(225,239,245,255),'ink':(33,39,48,255)}
    bg=palette.get(variant,(17,81,106,255))
    out=Image.new('RGBA',(size,size),(0,0,0,0) if foreground else bg)
    draw=ImageDraw.Draw(out)
    color=(25,88,116,255) if variant=='frost' else (240,253,255,255)
    for points in [H,A]:
        draw.polygon([(round(x*scale),round(y*scale)) for x,y in points],fill=color)
    draw.polygon([(round(x*scale),round(y*scale)) for x,y in HOLE],fill=(0,0,0,0) if foreground else bg)
    return out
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
            Image.new('RGBA',(size,size),(17,81,106,255)).save(file)
        else:
            image(size,'foreground' in file.stem,variant).save(file)
subprocess.run([sys.executable,str(ROOT/'app/tool/make_brand_mark.py')],check=True)
generated = ROOT/'app/lib/ui/shell/brand_glyph.g.dart'
generated.write_text(generated.read_text(encoding='utf-8'), encoding='utf-8', newline='\n')
print('Generated original DSH-Ha brand masters and Android/OHOS launchers')
