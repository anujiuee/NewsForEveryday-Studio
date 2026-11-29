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
    name = 'TECH FOR EVERYDAY' if TECH else 'NEWS FOR EVERYDAY'
    if TECH:
        title = 'From source discovery to delivery'
        subtitle = 'Selected production path with local review and authorized release checks.'
        steps = [
            ('Create a job', 'Controller', 'Brief and private setup', 'Durable job ID and state', BLUE),
            ('Gather evidence', 'Discovery tools', 'Fetch current primary sources', 'Record a retrieval receipt', BLUE),
            ('Select a topic', 'Independent discovery gate', 'Verify freshness and novelty', 'Approve the evidence for use', ORANGE),
            ('Write + plan', 'Creative roles', 'Script, storyboard and cover', 'Define exact on-screen text', BLUE),
            ('Review before voice', 'Independent script gate', 'Review roughs and pilot', 'Check script and voice rights', ORANGE),
            ('Voice + captions', 'ElevenLabs + Whisper', 'Reuse matching narration', 'Align canonical text to speech', BLUE),
            ('Render master + cover', 'Remotion + Bubblewrap', 'Editable scenes and JPEG cover', 'Local full decode and DOM check', BLUE),
            ('Review release assets', 'Independent media gate', 'Bounds, AV and cover crops', 'Review exact master and copy', ORANGE),
            ('Authorize release', 'Operator authorization', 'Approve the exact release files', 'Keep local media if paused here', ORANGE),
            ('Upload + process', 'Official publisher', 'Track existing YouTube and', 'Instagram jobs without reupload', BLUE),
            ('Verify platform playback', 'Browser + reviewer', 'Inspect player and grid', 'Record observations and review', ORANGE),
            ('Deliver archive', 'Controller package + finish', 'Editable source and evidence', 'Verified platform results', GREEN),
        ]
        first_note = 'Review failures call for a repair and a new review of the affected files.'
        second_note = 'Fixtures end at preview completion. A production archive requires both platforms’ results.'
    else:
        title = 'From news evidence to review'
        subtitle = 'A ten-story Hindi bulletin with separate script, calibration and final media reviews.'
        steps = [
            ('Create today’s edition', 'Operator + CLI', 'Freeze the 24-hour window', 'Create the evidence folders', BLUE),
            ('Collect leads', 'Collector or router', 'Group related developments', 'Keep leads for fact-checking', BLUE),
            ('Verify ten events', 'Human editor', 'Primary + independent sources', 'Save exact event-time evidence', ORANGE),
            ('Write + prepare visuals', 'Editor + artwork tools', 'Hindi narration and story art', 'Supply posters and motion clips', BLUE),
            ('Approve exact script', 'Human script gate', 'Read the canonical narration', 'Bind the approval to file hashes', ORANGE),
            ('Prepare narration', 'Sarvam + preflight', 'Reuse audio and closing take', 'Check layout and full timing', BLUE),
            ('Calibrate lip-sync', 'MuseTalk + SyncNet', 'Measure a short speech clip', 'Review that clip with sound', ORANGE),
            ('Render portrait master', 'FFmpeg + Pillow', '1080 × 1920, 55/45 layout', 'Optional shared closing art', BLUE),
            ('Check the export', 'Automated QA', 'Decode, geometry and captions', 'Audit sync across the master', ORANGE),
            ('Create review package', 'Packager + proof tool', 'Opening, middle, ending frames', 'Optional cover crop previews', BLUE),
            ('Review the exact video', 'Human media gate', 'Listen and check phone playback', 'Verify lip-sync and facts', ORANGE),
            ('Refresh final package', 'Package + review record', 'Bind files to review evidence', 'Publication stays manual', GREEN),
        ]
        first_note = 'A verified story shortfall, failed sync calibration or failed automated QA stops its stage.'
        second_note = 'Local crop proofs support review. Check the framing again in the actual platform player.'
    c = Canvas(1210)
    c.text(54,32,name,19,BLUE,True)
    c.text(54,72,title,42,bold=True)
    c.text(54,137,subtitle,22,MUTED)
    coords = [(54 + column * 346, 213 + row * 285)
              for row in range(3)
              for column in (range(4) if row % 2 == 0 else reversed(range(4)))]
    for index, ((title, role, first, second, color), (x, y)) in enumerate(zip(steps, coords), start=1):
        c.box(x,y,302,218,'#FFFFFF','#D7E0EC')
        c.box(x+18,y+18,42,36,color)
        c.text(x+(29 if index < 10 else 24),y+21,str(index),20,'#FFFFFF',True)
        c.text(x+18,y+72,title,19,bold=True)
        c.text(x+18,y+108,role,16,color,True)
        c.text(x+18,y+147,first,16,MUTED)
        c.text(x+18,y+175,second,16,MUTED)
    for (x,y), (nx,ny) in zip(coords, coords[1:]):
        if ny != y:
            c.arrow(x+151,y+223,nx+151,ny-10)
        elif nx > x:
            c.arrow(x+307,y+109,nx-8,ny+109)
        else:
            c.arrow(x-5,y+109,nx+310,ny+109)
    c.box(54,1053,1332,112,'#E2E8F0')
    c.text(78,1074,first_note,20,bold=True)
    c.text(78,1116,second_note,18,MUTED)
    c.save('workflow')
    c=Canvas(850);c.text(54,32,name,19,BLUE,True);c.text(54,75,'What each layer contributes',42,bold=True)
    c.text(54,140,'Configuration stays private. Editable source, generated media and evidence have different roles.',20,MUTED)
    if TECH:
        columns = [
            ('INPUTS', ['Operator brief', 'Primary URLs and receipts', 'Private router and voice', 'Licensed artwork and fonts']),
            ('CONTROLLER', ['Bounded Python planner', 'FreeLLM actual routes', 'Independent review routes', 'Durable state + signed journal']),
            ('MEDIA TOOLS', ['ElevenLabs + Whisper', 'ComfyUI art', 'Remotion + Bubblewrap', 'DOM, bounds and crop proofs']),
            ('DELIVERY', ['Master, cover and copy', 'Editable Remotion project', 'QA and provenance receipts', 'Platform observations']),
        ]
        evidence = 'The signed journal binds source, tool and review receipts to artifact and policy hashes.'
        release = 'The YouTube and Instagram worker records upload and processing. The browser checks player and grid.'
    else:
        columns = [
            ('EDITION INPUTS', ['Frozen 24-hour window', 'Source snapshots and hashes', 'Story posters and motion', 'Approved presenter portrait']),
            ('EDITORIAL', ['Feed collector or router', 'Independent corroboration', 'Canonical Hindi narration', 'Hash-bound script approval']),
            ('MEDIA TOOLS', ['Sarvam takes + shared outro', 'MuseTalk + SyncNet', 'Pillow + RAQM Hindi text', 'FFmpeg portrait composition']),
            ('REVIEW OUTPUT', ['Master and subtitles', 'Cover and platform copy', 'Sync, QA and crop proofs', 'Package manifest']),
        ]
        evidence = 'Story evidence, narration, sync and export hashes identify the files being reviewed.'
        release = 'The studio packages files for local review. Any upload uses a separate operator workflow.'
    for index, (title, lines) in enumerate(columns):
        x=54+index*346
        c.box(x,235,302,280,'#FFFFFF','#D7E0EC')
        c.text(x+20,259,title,20,BLUE,True)
        for row,line in enumerate(lines):
            c.text(x+20,315+row*43,line,16,INK)
        if index<3:
            c.arrow(x+307,375,x+337,375)
    c.box(54,578,1332,88,'#E0E7FF')
    c.text(78,594,'REVIEW EVIDENCE',18,BLUE,True)
    c.text(78,626,evidence,20)
    c.box(54,702,1332,88,'#FEF3C7')
    c.text(78,718,'PLATFORM HANDOFF',18,ORANGE,True)
    c.text(78,750,release,19)
    c.save('architecture')
if __name__=='__main__':main()
