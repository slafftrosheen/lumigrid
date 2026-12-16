"""Create original print, silk and UI textures. No connector photo texture."""
import resvg_py, io, re, os
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
D=Path(__file__).resolve().parents[1]
W=D/'work'
def raster(svg,n):
    svg=svg.replace('mm"','"')
    return Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_string=svg,width=n))).convert('RGBA')
panel=(D.parent/'remote-concept/R10-panel.svg').read_text(encoding='utf8')
im=raster(panel,2400)
clear=ImageDraw.Draw(im)
clear.rounded_rectangle((19*30,15.4*30,61*30,47.4*30),radius=23,fill=(0,0,0,0))
for axis in (20,60):clear.ellipse(((axis-4)*30,64*30,(axis+4)*30,72*30),fill=(0,0,0,0))
im.save(W/'panel.png')
for y in [101,118]:
    for x in range(10,71,15):
        im.crop((x*30-165,y*30-165,x*30+165,y*30+165)).save(W/f'key{x}-{y}.png')
for k in 'ER':
    svg=(W/f'{k}.svg').read_text(encoding='utf8')
    raster(svg.replace('#F2EDA1','#ebece6'),2400).save(W/f'{k}-ink.png')
def canvas(w,l,bg=None):
    global img,d
    img=Image.new('RGBA',(round(w*40),round(l*40)),bg)
    d=ImageDraw.Draw(img)
def txt(x,y,text,h,col='#eef2f5',anchor='mm',weight='segoeuib'):
    f=ImageFont.truetype(os.getenv('WINDIR','C:/Windows')+'/Fonts/'+weight+'.ttf',int(h*40))
    d.text((round(x*40),round(y*40)),text,font=f,fill=col,anchor=anchor)
def bar(x,y,w,h,c):
    d.rounded_rectangle((x*40,y*40,(x+w)*40,(y+h)*40),radius=min(w,h)*17,fill=c)
teal='#52f5df'
fog='#b9c9d5'
canvas(40.8,30.6,'#051016')
for i in range(4):bar(2+i*1.1,4.4-.55*(i+1),.8,.55*(i+1),teal)
txt(7.5,3.2,'STUDIO  01',2.18,'#d7e5ea','lm')
txt(34.5,3.2,'82%',2.18,fog,'rm')
bar(35.6,2.4,3.0,1.8,fog)
bar(38.6,2.9,.45,.8,fog)
bar(2,6.35,7,4.6,teal)
txt(5.5,8.35,'A3',3.3,'#051016')
txt(10.7,8.35,'Counter',3.3,'white','lm')
txt(1.7,15.75,'68',10.7,'white','lm')
txt(15,18,'%',4,fog,'lm')
bar(2,22,36.8,1,'#24363b')
bar(2,22,25,1,teal)
txt(2,26.4,'Hue 172°',2.8,teal,'lm')
txt(38.8,26.4,'SCENE',2.15,fog,'rm')
img.save(W/'studio.png')
canvas(69,78)
# production wordmark outline from matching R10 film
logo=raster('<svg xmlns="http://www.w3.org/2000/svg" viewBox="6.8 5.7 27 4.65">'+''.join(panel.splitlines()[3:8])+'</svg>',1280)
img.alpha_composite(logo,(740,1328))
txt(34.5,41.25,'C O M P A C T    /    R E V   E',2.15,teal)
bar(15,45.1,39,.2,'#82909a')
txt(34.5,48.2,'5 PWM    +    5 PIXEL',2.7)
txt(34.5,52.4,'5  /  12  /  24 V   DC',2.08,fog)
# left of bulkhead
rf=raster((D/'src/reverse.svg').read_text(),326)
img.alpha_composite(rf,(600,822))
txt(26,23.2,'RECLAME',2.5,fog,'lm')
txt(26,26.1,'FABRIEK',2.5,fog,'lm')
txt(51.5,19.5,'ANT',1.8,teal)
for i,x in enumerate([8.5,12,15.5,28,31.5]):
    txt(9.5+x,14.2,'P'+str(i+1),1.96)
    bar(9.5+x-1.22,16.25,2.44,.65,['#ff777a','#70e7ad','#59abff','#ffd499','#c9edff'][i])
for i,x in enumerate([5.1,8.6,12.1,18,21.5]):
    txt(9.5+x,63.85,'A'+str(i+1),1.94)
bar(13.45,61.65,9.3,.28,teal);bar(26.35,61.65,5.9,.28,teal)
txt(48.95,60.9,'VIN+',1.94,'#ffaa85')
txt(53.95,60.9,'GND',1.94)
img.save(W/'legend.png')
canvas(14,12)
txt(7,3.7,'ESPRESSIF',1.85,'#484e54')
txt(7,6.3,'ESP32-WROOM',1.4,'#54585a')
txt(7,8.8,'32UE   •   N8',1.25,'#54585a')
img.save(W/'can.png')
