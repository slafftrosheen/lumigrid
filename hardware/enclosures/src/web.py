"""Lossless originals and full-resolution compressed web versions."""
import json, zipfile
from pathlib import Path
from PIL import Image
D=Path(__file__).resolve().parents[1]
F=D/'website'
out={}
for name,alt in [
    ('LumiGrid','LumiGrid Compact controller and R10 handset in graphite, shown together.'),
    ('Compact','Compact Rev E with its threaded antenna jack, vent slots and labelled terminal access.'),
    ('R10','R10 with a colour screen, twin encoder knobs and ten marked channel keys.'),
    ('Boards','Both cases open with the key switches, rotary encoders and controller terminals exposed.'),
    ('Face','Front view of the LumiGrid controller and remote.'),
    ('Antenna','Both antenna connections viewed from the top ends of the cases.'),
    ('Exploded','Separated housings, electronics, display, knobs, battery and printed overlay.')]:
    src=F/(name+'.png')
    converted=F/(name+'.webp')
    with Image.open(src) as im:
        im.load()
        assert im.width>=1760
        if name in ['R10','Compact','Face','Exploded']:
            x,y,r,d=im.getbbox()
            assert min(x,y,im.width-r,im.height-d)>1
        else:im=im.convert('RGB')
        im.save(converted,quality=92,method=5)
        with Image.open(converted) as check:
            check.load()
            assert check.size==im.size
        out[name]={'width':im.width,'height':im.height,'alt':alt,'bytes':converted.stat().st_size}
        print(name,out[name]['bytes'],flush=True)
(F/'images.json').write_text(json.dumps(out,indent=2))
with zipfile.ZipFile(D/'LumiGrid-web.zip','w',zipfile.ZIP_DEFLATED) as z:
    for f in [*sorted(F.glob('*.webp')),F/'images.json']:z.write(f,f.name)
