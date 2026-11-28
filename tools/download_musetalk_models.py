#!/usr/bin/env python3
"""Download official model components into this project, recording actual hashes."""
import concurrent.futures,hashlib,json,time,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
MODELS=ROOT/'vendor/MuseTalk/models'
FILES=[
 ('TMElyralab/MuseTalk','musetalkV15/musetalk.json','musetalkV15/musetalk.json'),
 ('TMElyralab/MuseTalk','musetalkV15/unet.pth','musetalkV15/unet.pth'),
 ('stabilityai/sd-vae-ft-mse','config.json','sd-vae/config.json'),
 ('stabilityai/sd-vae-ft-mse','diffusion_pytorch_model.bin','sd-vae/diffusion_pytorch_model.bin'),
 ('openai/whisper-tiny','config.json','whisper/config.json'),
 ('openai/whisper-tiny','pytorch_model.bin','whisper/pytorch_model.bin'),
 ('openai/whisper-tiny','preprocessor_config.json','whisper/preprocessor_config.json'),
 ('yzd-v/DWPose','dw-ll_ucoco_384.pth','dwpose/dw-ll_ucoco_384.pth'),
 ('ByteDance/LatentSync','latentsync_syncnet.pt','syncnet/latentsync_syncnet.pt'),
]
def get(item):
 repo,file,dest=item;url=f'https://huggingface.co/{repo}/resolve/main/{file}';p=MODELS/dest
 p.parent.mkdir(parents=True,exist_ok=True)
 if not p.exists():
  tmp=p.with_suffix(p.suffix+'.download')
  with urllib.request.urlopen(url,timeout=90) as r,tmp.open('wb') as f:
   length=int(r.headers.get('Content-Length','0'));n=0
   while b:=r.read(1024*1024):f.write(b);n+=len(b)
   if length and n!=length:raise RuntimeError('Incomplete download: '+dest)
  tmp.rename(p)
 h=hashlib.sha256()
 with p.open('rb') as f:
  while b:=f.read(1024*1024):h.update(b)
 print('Ready:',dest,p.stat().st_size,flush=True)
 return {'source':url,'file':str(p.relative_to(ROOT)),'bytes':p.stat().st_size,'sha256':h.hexdigest()}
if __name__=='__main__':
 import argparse
 argparse.ArgumentParser(description=__doc__).parse_args()
 (ROOT/'setup-evidence').mkdir(exist_ok=True)
 rows=[];errors=[]
 with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
  pending={pool.submit(get,x):x for x in FILES}
  for future in concurrent.futures.as_completed(pending):
   try:rows.append(future.result())
   except Exception as e:errors.append({'file':pending[future][2],'error':type(e).__name__});print('Download failed:',pending[future][2],type(e).__name__,flush=True)
 (ROOT/'setup-evidence/musetalk-model-receipts.json').write_text(json.dumps({'at':time.time(),'files':rows,'errors':errors,'remaining':['face-parse-bisent/79999_iter.pth','face-parse-bisent/resnet18-5c106cde.pth','S3FD detector']},indent=2)+'\n')
 if errors:raise SystemExit(1)
