#!/usr/bin/env python3
"""Non-repeating presenter motion with brief, isolated eyelid retargeting.

Slow head poses are generated every 80 ms and interpolated; eyelids and body
motion are evaluated at 25 fps. Eye changes never replace cheeks or brows.
"""
import argparse,json,math,time
from pathlib import Path
import cv2,numpy as np
from scipy.interpolate import CubicSpline
from scipy.io import wavfile
from lp import LP
from fp_common import sess,detect_face,landmarks68

def main():
    ap=argparse.ArgumentParser();ap.add_argument('portrait');ap.add_argument('audio');ap.add_argument('output')
    ap.add_argument('--start',type=float,default=0)
    ap.add_argument('--crop', help='Optional square portrait crop x,y,size in pixels')
    ap.add_argument('--seconds',type=float);ap.add_argument('--test-blink',type=float)
    a=ap.parse_args();sr,wav=wavfile.read(a.audio);duration=len(wav)/sr;fps=25;n=math.ceil(duration*fps)
    if a.start < 0 or (a.seconds is not None and a.seconds <= 0):
        ap.error('The motion range must start at or after zero and have a positive length.')
    first = round(a.start * fps)
    end = min(n, first + round(a.seconds * fps)) if a.seconds is not None else n
    if first >= end:
        ap.error('The motion range is outside the narration.')
    out=Path(a.output);(out/'frames').mkdir(parents=True,exist_ok=True)
    img = cv2.imread(a.portrait)
    if img is None:
        ap.error('The presenter portrait is unreadable.')
    h, w = img.shape[:2]
    yolo = sess('yoloface_8n.onnx')
    box, kps, score = detect_face(img, yolo)
    if score < .7:
        ap.error('Choose a clear portrait with a visible, forward-facing face.')
    if a.crop:
        try:
            x0, y0, size = map(int, a.crop.split(','))
        except ValueError:
            ap.error('--crop requires x,y,size')
    else:
        center_x = (box[0] + box[2]) / 2
        center_y = (box[1] + box[3]) / 2
        size = min(h, w, max(32, round(2 * max(box[2:] - box[:2]))))
        x0 = max(0, min(w - size, round(center_x - size / 2)))
        y0 = max(0, min(h - size, round(center_y - size * .55)))
    if min(x0, y0) < 0 or size < 32 or x0 + size > w or y0 + size > h:
        ap.error('The square motion crop must fit inside the presenter portrait.')
    crop = img[y0:y0+size, x0:x0+size]
    fan = sess('2dfan4.onnx')
    eye = sess('live_portrait_eye_retargeter.onnx')
    points = landmarks68(img, box, fan)
    ratios=[np.linalg.norm(points[p]-points[q])/np.linalg.norm(points[r]-points[s]) for p,q,r,s in [(37,40,39,36),(43,46,45,42)]]
    del yolo,fan
    lp=LP();lp.setup(cv2.resize(crop,(256,256)))
    eye_delta=eye.run(None,{'input':np.r_[lp.kp_src.ravel(),ratios,[0.]][None].astype(np.float32)})[0]
    time_scale = max(1., (duration + 2 / fps) / 64)
    knots=np.array([0,4.1,8.7,13.5,20.1,27.4,34.6,42.8,50,57.2,64.]) * time_scale
    poses=[CubicSpline(knots,v,bc_type='natural') for v in [
        [0,.25,.4,-.1,.1,-.35,.25,.1,.4,-.1,0],
        [0,.35,-.55,.1,.75,-.3,.15,-.65,.25,.48,0],
        [0,-.1,.18,.05,-.15,.16,.06,-.1,.15,0,0]]]
    blinks=np.zeros(n);blink_times=[]
    if a.test_blink is not None:blink_times=[a.test_blink]
    else:
        # Find a quiet phrase boundary near each irregularly spaced candidate.
        mono=wav.astype(float);mono=mono.mean(1) if mono.ndim>1 else mono
        padded = np.pad(mono, (0, max(0, math.ceil(n * sr / fps) - len(mono))))
        energies=np.array([np.mean(padded[int(i/fps*sr):int((i+1)/fps*sr)]**2) for i in range(n)])
        energies=np.convolve(energies,np.ones(3)/3,'same')
        for center in np.array([8.3,22.7,39.4,55.2]) * time_scale:
            lo=max(0,int((center-.8)*fps));hi=min(n-5,int((center+.8)*fps))
            if hi>lo:blink_times.append((lo+int(np.argmin(energies[lo:hi])))/fps)
    for bt in blink_times:
        k=round(bt*fps)
        for j,v in enumerate([.32,.98,.56,.08]):
            if k+j<n:blinks[k+j]=v
    margin = round(size * .12)
    mask = np.zeros((size, size), np.float32)
    mask[margin:-margin, margin:-margin] = 1
    mask = cv2.GaussianBlur(mask, (0, 0), size * .06)[..., None]
    em = np.zeros((size, size), np.float32)
    eye_axes = (max(1, round(size * .078)), max(1, round(size * .034)))
    for ex, ey in kps[:2]:
        cv2.ellipse(em, (round(ex - x0), round(ey - y0)), eye_axes, 0, 0, 360, 1, -1)
    em = cv2.GaussianBlur(em, (0, 0), size * .006)[..., None]
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    face_center_x = (box[0] + box[2]) / 2
    torso_center_y = box[3] + size * .5
    torso = np.exp(-((yy - torso_center_y) / (size * .46))**2) * np.exp(-((xx - face_center_x) / (size * .6))**4)
    def head(t,blink=0):
        kd=lp.kp(*[float(p(t)) for p in poses],np.zeros_like(lp.m['exp']))
        kd=lp.st.run(None,{'target':kd,'source':lp.kp_src})[0].astype(np.float32)+eye_delta*blink
        o=lp.gen.run(None,{'feature_volume':lp.fv,'source':kd.astype(np.float32),'target':lp.kp_src})[0][0].transpose(1,2,0)
        if not np.isfinite(o).all():raise RuntimeError('Non-finite LivePortrait pixels')
        return cv2.resize((np.clip(o,0,1)*255)[...,::-1].astype(np.uint8),(size,size))
    base = first - first % 2
    start=time.time();prev=head(base/fps)
    for i in range(base,end,2):
        nxt=head((i+2)/fps)
        for j in range(2):
            index=i+j
            if index>=end:break
            if index<first:continue
            t=index/fps;neutral=prev if not j else cv2.addWeighted(prev,.5,nxt,.5,0)
            face=neutral.astype(np.float32)
            if blinks[index]:face=head(t,float(blinks[index])).astype(np.float32)*em+face*(1-em)
            # Sub-pixel breathing, anchored at the hips; the newsroom stays still.
            breath=math.sin(2*math.pi*(t/4.8+.0008*t*t))
            frame=cv2.remap(img,xx-torso*(.7*math.sin(t*.41)),yy+torso*(1.6*breath),cv2.INTER_LINEAR)
            frame[y0:y0+size,x0:x0+size]=(face*mask+frame[y0:y0+size,x0:x0+size]*(1-mask)).astype(np.uint8)
            if not cv2.imwrite(str(out/'frames'/f'{index-first:04d}.png'),frame):
                raise RuntimeError(f'Could not write motion frame {index}')
        prev=nxt
        if (i-base)%50==0:print(f'{i-base}/{end-first} {time.time()-start:.0f}s',flush=True)
    (out/'loop.json').write_text(json.dumps({'fps':fps,'frames':end-first,'start_frame':first,'crop':[x0,y0,size],'loop':False,'blinks_at_s':[t for t in blink_times if first/fps <= t < end/fps],'blink_duration_s':.16,'eye_method':'LivePortrait eye retargeter, eyelid-only mask','head_keyframe_fps':12.5},indent=2)+'\n')
    print('DONE',time.time()-start,flush=True)

if __name__=='__main__':main()
