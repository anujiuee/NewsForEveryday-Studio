#!/usr/bin/env python3
"""Stage 1 for MuseTalk: face landmarks/bboxes for a portrait image OR a folder of frames
(numbered 00000000.png …), saved as the pickle scripts.inference reuses (--use_saved_coord).
Run with cwd=vendor/MuseTalk and PYTHONPATH=vendor/MuseTalk. MUSETALK_PREPROC_DEVICE=cpu avoids the GPU."""
import glob,os,pickle,sys,torch
from musetalk.utils.preprocessing import get_landmark_and_bbox,coord_placeholder
src,out=sys.argv[1],sys.argv[2]
if os.path.isdir(src):
    imgs=sorted(glob.glob(os.path.join(src,'*.png')),key=lambda x:int(os.path.splitext(os.path.basename(x))[0]))
else:
    imgs=[src]
if not imgs:raise SystemExit('No frames found.')
coords,frames=get_landmark_and_bbox(imgs,0)
missing=sum(1 for c in coords if c==coord_placeholder)
if missing:raise SystemExit(f'No face found in {missing} of {len(coords)} frames.')
pickle.dump(coords,open(out,'wb'))
print('frames',len(coords),'first bbox',coords[0])
if torch.cuda.is_available():print('peak GPU MiB',torch.cuda.max_memory_allocated()//2**20)
