#!/usr/bin/env python3
"""Produce labeled local platform crop simulations; never attests to app review."""
import argparse, json, subprocess
from pathlib import Path
from PIL import Image, ImageOps
from editorial import digest

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('edition',type=Path)
a=p.parse_args(); edition=a.edition.resolve()
video=edition/'package/video_master.mp4'; cover=edition/'package/thumbnail.jpg'
out=edition/'research/release-review/proofs'; out.mkdir(parents=True,exist_ok=True)
probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration:stream=width,height,sample_aspect_ratio,display_aspect_ratio','-of','json',str(video)]))
duration=float(probe['format']['duration'])
video_sha = digest(video)
times = {'opening': 0, 'middle': duration / 2, 'ending': max(0, duration - 3)}
receipt = edition / 'render/final.receipt.json'
if receipt.is_file():
    record = json.loads(receipt.read_text())
    if record.get('sha256') == video_sha and (captions := record.get('caption_timeline')):
        longest = max(captions, key=lambda c: len(c['text']))
        times['caption-longest'] = longest['start'] + longest['dur'] / 2
proofs = []
for label,t in times.items():
    target=out/f'{label}-full.jpg'
    subprocess.run(['ffmpeg','-v','error','-y','-ss',str(t),'-i',str(video),'-frames:v','1','-vf','scale=390:694,setsar=1',str(target)],check=True)
    proofs.append(target.name)
for source,label in [(cover,'cover')]:
    if source.exists():
        im=Image.open(source).convert('RGB')
        for name,size in [('square',(540,540)),('3x4',(540,720)),('4x5',(540,675)),('full',(540,960))]:
            target = out / f'{label}-{name}.jpg'
            ImageOps.fit(im,size,Image.Resampling.LANCZOS).save(target,quality=93)
            proofs.append(target.name)
report={'kind':'local simulations; app/phone playback not verified','video_sha256':video_sha,'probe':probe,'cover_sha256':digest(cover) if cover.exists() else None,'sample_times_seconds':times,'proofs':proofs}
(out/'manifest.json').write_text(json.dumps(report,indent=2)+'\n')
print(out)
