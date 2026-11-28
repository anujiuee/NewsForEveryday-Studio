#!/usr/bin/env python3
"""Render reviewed FreeLLM branding concepts with exact Hindi typography."""
import json, math, wave, struct
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
ROOT=Path(__file__).resolve().parents[1]
review=json.loads((ROOT/'branding/creative-review.json').read_text())
if review['review']['verdict']!='PASS':raise SystemExit('Creative review must pass.')
OUT=ROOT/'branding/previews'
navy='#101c38';red='#ed3549';white='#ffffff';slate='#65728b'
latin='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
hindi='/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf'
if not Path(hindi).is_file():hindi='/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf'
def text(d,xy,t,size,path,fill):
    f=ImageFont.truetype(path,size)
    d.text(xy,t,font=f,fill=fill,anchor='mm')
for variant in ['globe','microphone']:
    im=Image.new('RGB',(1024,1024),navy);d=ImageDraw.Draw(im)
    d.ellipse((44,44,980,980),outline=red,width=13)
    d.ellipse((70,70,954,954),outline='#263755',width=2)
    if variant=='globe':
        d.ellipse((376,156,648,428),outline=white,width=9)
        d.ellipse((440,156,584,428),outline=white,width=6)
        d.arc((376,220,648,364),0,360,fill=white,width=6)
        d.line((376,292,648,292),fill=red,width=11)
        d.arc((340,120,684,464),218,265,fill=red,width=11)
        d.ellipse((690,196,710,216),fill=red)
    else:
        d.rounded_rectangle((456,154,568,348),radius=54,fill=white)
        for y in [196,224,252]:d.line((482,y,542,y),fill=navy,width=8)
        d.arc((410,210,614,408),0,180,fill=white,width=12)
        d.line((512,406,512,444),fill=white,width=12)
        d.rounded_rectangle((463,438,561,451),radius=6,fill=red)
    text(d,(512,566),'NEWS',174,latin,white)
    d.rounded_rectangle((275,671,749,838),radius=24,fill=red)
    text(d,(512,755),'हिंदी',116,hindi,white)
    im.save(OUT/f'profile-{variant}.png')
    im.resize((128,128),Image.Resampling.LANCZOS).save(OUT/f'profile-{variant}-128.png')
sheet=Image.new('RGB',(1280,900),'#f3f5f9');d=ImageDraw.Draw(sheet)
text(d,(640,55),'NEWS FOR EVERYDAY',34,latin,navy)
text(d,(640,101),'Profile image concepts · awaiting your choice',20,latin,slate)
for i,v in enumerate(['globe','microphone']):
    x=70+i*640
    d.rounded_rectangle((x-25,145,x+525,860),radius=25,fill=white)
    im=Image.open(OUT/f'profile-{v}.png').resize((480,480),Image.Resampling.LANCZOS)
    mask=Image.new('L',(480,480),0);ImageDraw.Draw(mask).ellipse((0,0,479,479),fill=255)
    sheet.paste(im,(x+10,180),mask)
    text(d,(x+250,712),'A · Globe' if i==0 else 'B · Microphone',26,latin,navy)
    small=im.resize((72,72),Image.Resampling.LANCZOS);sheet.paste(small,(x+110,754))
    text(d,(x+330,790),'Small-size preview',17,latin,slate)
sheet.save(OUT/'profile-options.png')
sr=48000;n=int(.4*sr);samples=[]
for i in range(n):
    t=i/sr
    env=min(1,t/.02)*min(1,(.4-t)/.2)
    value=.25118864*env*(math.sin(2*math.pi*440*t)+.5*math.sin(2*math.pi*660*t))/1.5
    samples.append(int(value*32767))
out=ROOT/'assets/sfx/news-transition.wav'
with wave.open(str(out),'wb') as w:
    w.setnchannels(1);w.setsampwidth(2);w.setframerate(sr);w.writeframes(struct.pack('<'+'h'*len(samples),*samples))
(ROOT/'assets/sfx/provenance.json').write_text(json.dumps({'file':out.name,'origin':'Original procedural synthesis from reviewed FreeLLM specification','creator_receipt':review['creator_receipt'],'reviewer_receipt':review['reviewer_receipt'],'duration_seconds':.4,'peak_target_dbfs':-12,'frequencies_hz':[440,660],'copied_music':False},indent=2)+'\n')
print('Rendered two profile concepts, small-size proofs and original transition WAV.')
