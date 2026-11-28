#!/usr/bin/env python3
"""Regenerate repository diagrams as SVG and PNG. Requires Pillow; no network calls."""
from pathlib import Path
from html import escape
from PIL import Image, ImageDraw, ImageFont
import math
ROOT=Path(__file__).resolve().parents[1]
TECH=(ROOT/'reel-tools').is_dir()
OUT=ROOT/'docs/images'
W=1440
BG='#F1F5F9';INK='#152238';MUTED='#52647A';BLUE='#2563EB';GREEN='#047857';ORANGE='#B45309'

def font(size,bold=False):
    name='DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'
    try:return ImageFont.truetype(name,size)
    except OSError:return ImageFont.load_default(size=size)
class Canvas:
    def __init__(self,height):
        self.h=height;self.image=Image.new('RGB',(W,height),BG);self.d=ImageDraw.Draw(self.image)
        self.svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" viewBox="0 0 {W} {height}" role="img"><title>Production workflow documentation</title><rect width="100%" height="100%" fill="{BG}"/>']
    def box(self,x,y,w,h,fill,stroke=None):
        self.d.rounded_rectangle((x,y,x+w,y+h),radius=16,fill=fill,outline=stroke,width=2)
        self.svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="{fill}" stroke="{stroke or fill}" stroke-width="2"/>')
    def text(self,x,y,text,size=20,fill=INK,bold=False):
        self.d.text((x,y),text,font=font(size,bold),fill=fill)
        self.svg.append(f'<text x="{x}" y="{y+size}" font-family="DejaVu Sans,sans-serif" font-size="{size}" font-weight="{700 if bold else 400}" fill="{fill}">{escape(text)}</text>')
    def arrow(self,x1,y1,x2,y2):
        self.d.line((x1,y1,x2,y2),fill=MUTED,width=3)
        a=math.atan2(y2-y1,x2-x1);points=[(x2,y2),(x2-11*math.cos(a-.45),y2-11*math.sin(a-.45)),(x2-11*math.cos(a+.45),y2-11*math.sin(a+.45))]
        self.d.polygon(points,fill=MUTED)
        self.svg.append(f'<path d="M{x1},{y1} L{x2},{y2}" stroke="{MUTED}" stroke-width="3"/><polygon points="'+ ' '.join(f'{x},{y}' for x,y in points)+f'" fill="{MUTED}"/>')
    def save(self,name):
        OUT.mkdir(parents=True,exist_ok=True);self.image.save(OUT/(name+'.png'));(OUT/(name+'.svg')).write_text('\n'.join(self.svg+['</svg>']))

def main():
    c=Canvas(950);name='TECH FOR EVERYDAY' if TECH else 'NEWS FOR EVERYDAY'
    c.text(54,32,name,19,BLUE,True);c.text(54,72,'From brief to reviewable video',42,bold=True)
    c.text(54,137,'Follow the arrows. Reviews are gates; a failed gate stops progress.',22,MUTED)
    steps=([
      ('Brief + setup','Operator','Audience, topic and duration','Private router + voice config'),
      ('Discover + verify','Scout / fact checker','Retrieve primary evidence','Compare fresh, distinct topics'),
      ('Write + storyboard','Creative roles','Script, art and exact text','Package the viewer promise'),
      ('Independent review','Review gate','Approve exact script hashes','Revise when evidence fails'),
      ('Voice + captions','Local tools + ElevenLabs','Generate matching narration','Align canonical captions'),
      ('Render + inspect','Remotion + sandbox','Editable scenes and cover','Inspect text and full decode'),
      ('Independent media QA','Review gate','Assess audio, video and crops','Keep unresolved gates blocked'),
      ('Package + release','Output / optional publishing','Editable bundle + evidence','Publish only when authorized')
    ] if TECH else [
      ('Create bulletin','Operator + CLI','Date and fixed 24-hour window','Private voice + asset setup'),
      ('Discover + verify','Scout / human editor','Collect bulletin leads','Verify 10 original events'),
      ('Write + preview','Editor + local tools','Hindi script + symbolic art','Silent preview for inspection'),
      ('Approve exact script','Human gate','Review the script and stories','Approval binds both hashes'),
      ('Voice + timing','Sarvam + local tools','Reuse matching segment audio','Build narration and captions'),
      ('Presenter + render','MuseTalk + FFmpeg','Own approved portrait','70/30 vertical composition'),
      ('Automated + human QA','Review gate','Decode, captions and timing','Listening, phone and facts'),
      ('Review package','Output / publication disabled','Master, cover and evidence','Separate publication decision')
    ])
    coords=[(54+i*346,225) for i in range(4)]+[(54+i*346,530) for i in reversed(range(4))]
    for i,((title,role,a,b),(x,y)) in enumerate(zip(steps,coords)):
        color=ORANGE if i in [3,6] else GREEN if i==7 else BLUE
        c.box(x,y,302,235,'#FFFFFF','#D7E0EC');c.box(x+18,y+18,42,36,color)
        c.text(x+29,y+21,str(i+1),20,'#FFFFFF',True);c.text(x+18,y+72,title,19,bold=True)
        c.text(x+18,y+112,role,16,color,True);c.text(x+18,y+156,a,16,MUTED);c.text(x+18,y+185,b,16,MUTED)
    for i in range(7):
        x,y=coords[i];nx,ny=coords[i+1]
        if ny==y:c.arrow(x+302 if nx>x else x-4,y+115,nx-8 if nx>x else nx+310,ny+115)
        else:c.arrow(x+151,y+240,nx+151,ny-10)
    c.box(54,820,1332,80,'#E2E8F0');c.text(78,835,'If a required check fails: preserve evidence, repair the changed inputs, then re-review.',20,bold=True)
    c.text(78,868,'Unavailable provider or tool = a recorded blocker. A diagram does not establish production success.',17,MUTED)
    c.save('workflow')
    c=Canvas(850);c.text(54,32,name,19,BLUE,True);c.text(54,75,'What each layer contributes',42,bold=True)
    c.text(54,140,'Configuration stays private. Editable source, generated media and evidence have different roles.',20,MUTED)
    columns=([
      ('01  INPUTS',['Operator brief','Authorized source URLs','Private provider config','Own licensed assets']),
      ('02  ORCHESTRATION',['Bounded Python planner','FreeLLM router','Independent reviewer routes','Signed private journal']),
      ('03  PRODUCTION',['ElevenLabs narration','Whisper timing','ComfyUI supporting art','Remotion + Bubblewrap']),
      ('04  DELIVERY',['video_master.mp4','thumbnail.jpg + copy','Editable TSX + captions','QA + provenance receipts'])
    ] if TECH else [
      ('01  INPUTS',['Dated stories.json','Original-event evidence','Private Sarvam config','Own approved presenter']),
      ('02  EDITORIAL',['Lead collector + router','Primary-source verification','Hindi narration authoring','Human script approval']),
      ('03  PRODUCTION',['Sarvam segment audio','Optional MuseTalk runtime','Pillow + RAQM captions','FFmpeg video composition']),
      ('04  DELIVERY',['video_master.mp4','Cover + platform copy','QA and review evidence','Review-only package'])
    ])
    for i,(title,lines) in enumerate(columns):
        x=54+i*346;c.box(x,235,302,280,'#FFFFFF','#D7E0EC');c.text(x+20,259,title,20,BLUE,True)
        for j,line in enumerate(lines):c.text(x+20,315+j*43,line,16,INK)
        if i<3:c.arrow(x+307,375,x+337,375)
    c.box(54,578,1332,88,'#E0E7FF');c.text(78,594,'EVIDENCE',18,BLUE,True)
    c.text(78,626,'Actual retrievals + artifact hashes + honest review results. Never manufacture approvals.',20)
    c.box(54,702,1332,88,'#FEF3C7');c.text(78,718,'RELEASE BOUNDARY',18,ORANGE,True)
    c.text(78,750,('Optional official APIs require your accounts, explicit authorization and passing release gates.' if TECH else 'No automatic upload or scheduler. Human QA and publication decisions remain separate.'),19)
    c.save('architecture')
if __name__=='__main__':main()
