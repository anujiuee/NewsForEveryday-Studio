#!/usr/bin/env python3
"""Render the user's globe-microphone-left, NEWS-right revision."""
import json
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
ROOT=Path(__file__).resolve().parents[1]
spec=json.loads((ROOT/'branding/revised-direction.json').read_text())
assert set(spec['direction']['exact_text'])=={'NEWS','हिंदी'}
navy=spec['direction']['palette']['navy'];red=spec['direction']['palette']['red'];white='#FFFFFF'
out=ROOT/'branding/previews';im=Image.new('RGB',(1024,1024),navy);d=ImageDraw.Draw(im)
for y in range(1024):
    d.line((0,y,1024,y),fill=(11+int(4*y/1024),31+int(7*y/1024),58+int(12*y/1024)))
d.ellipse((42,42,982,982),outline=red,width=9)
d.ellipse((65,65,959,959),outline='#23405F',width=2)
# A single globe-shaped microphone capsule; meridians form its grille.
d.rounded_rectangle((170,267,430,620),radius=128,fill=navy,outline=white,width=11)
d.arc((185,280,415,510),190,350,fill=white,width=6)
d.arc((185,320,415,490),0,180,fill=white,width=5)
d.ellipse((232,282,368,520),outline=white,width=5)
d.line((301,281,301,515),fill=white,width=5)
d.line((150,408,450,408),fill=red,width=10)
for x in [273,300,327]:d.ellipse((x-4,305,x+4,313),fill=red)
d.rounded_rectangle((239,537,361,550),radius=6,fill=white)
d.rounded_rectangle((252,565,348,578),radius=6,fill=white)
d.polygon([(271,620),(329,620),(324,666),(276,666)],fill=red)
d.line((300,666,300,716),fill=white,width=10)
d.rounded_rectangle((263,713,337,723),radius=5,fill=red)
latin='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
hindi='/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf'
if not Path(hindi).exists():hindi='/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf'
d.text((675,436),'NEWS',font=ImageFont.truetype(latin,143),anchor='mm',fill=white)
d.line((488,525,865,525),fill=red,width=8)
d.text((675,609),'हिंदी',font=ImageFont.truetype(hindi,108),anchor='mm',fill=white)
im.save(out/'profile-globe-mic-news-v2.png')
im.resize((128,128),Image.Resampling.LANCZOS).save(out/'profile-globe-mic-news-v2-128.png')
sheet=Image.new('RGB',(1000,1120),'#F3F5F9');s=ImageDraw.Draw(sheet)
s.text((500,65),'NEWS FOR EVERYDAY',font=ImageFont.truetype(latin,36),anchor='mm',fill=navy)
large=im.resize((790,790),Image.Resampling.LANCZOS);mask=Image.new('L',large.size,0);ImageDraw.Draw(mask).ellipse((0,0,789,789),fill=255);sheet.paste(large,(105,135),mask)
sheet.paste(im.resize((100,100),Image.Resampling.LANCZOS),(120,965))
s.text((570,1009),'Revised globe + microphone / NEWS on right',font=ImageFont.truetype(latin,23),anchor='mm',fill=navy)
sheet.save(out/'profile-revised-preview.png')
(ROOT/'branding/revised-render-receipt.json').write_text(json.dumps({'source_receipt':spec['receipt'],'actual_route':spec['actual_route'],'render_method':'Deterministic vector-style Pillow drawing with exact Devanagari shaping','text':['NEWS','हिंदी'],'user_upload_approval':False},ensure_ascii=False,indent=2)+'\n')
print('Saved revised globe-microphone logo and small-size proof.')
