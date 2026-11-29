#!/usr/bin/env python3
"""Measure mouth/audio offset with the original Oxford SyncNet model.

Face tracks use the crop geometry from joonson/syncnet_python/run_pipeline.py.
Positive offset has the same convention as SyncNet's evaluate method.
"""
import argparse, json, subprocess, sys
from pathlib import Path
import cv2, numpy as np, python_speech_features, torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'vendor/syncnet'))
sys.path.insert(0, str(ROOT / 'tools'))
from editorial import digest
from SyncNetModel import S
from fp_common import sess, detect_face


def measure(video_features, audio_features, begin, end):
    shift = 15
    distances = [
        torch.nn.functional.pairwise_distance(
            video_features[begin + shift:end - shift],
            audio_features[begin + shift + lag:end - shift + lag],
        ).mean().item()
        for lag in range(-shift, shift + 1)
    ]
    offset = shift - int(np.argmin(distances))
    return {'offset_frames': offset, 'offset_ms': offset * 40,
            'confidence': round(float(np.median(distances) - min(distances)), 4),
            'minimum_distance': round(min(distances), 4)}


def local_spans(frame_count):
    step, minimum = 200, 60
    for begin in range(0, frame_count, step):
        end = min(frame_count, begin + step)
        if end - begin < minimum:
            # Use an overlapping window to measure the tail when the last span would be too short.
            begin = max(0, end - step)
        yield begin, end


def main():
    ap=argparse.ArgumentParser();ap.add_argument('video');ap.add_argument('report')
    ap.add_argument('--starts', default='1,9,29,44');ap.add_argument('--seconds',type=float,default=8)
    ap.add_argument('--face-region',default=None,help='x,y,w,h containing the presenter in a composed reel')
    ap.add_argument('--local-windows', action='store_true', help='Measure short spans throughout the input, including the tail')
    a=ap.parse_args();torch.set_num_threads(4)
    model=S().cuda().eval();model.load_state_dict(torch.load(ROOT/'runtime/face-models/syncnet_v2.model',map_location='cpu',weights_only=True))
    yolo=sess('yoloface_8n.onnx');reports=[]
    region=[int(x) for x in a.face_region.split(',')] if a.face_region else None
    for start in map(float,a.starts.split(',')):
        pcm=subprocess.check_output(['ffmpeg','-v','error','-ss',str(start),'-t',str(a.seconds),'-i',a.video,'-vn','-ar','16000','-ac','1','-f','s16le','pipe:1'])
        audio=np.frombuffer(pcm,np.int16);mfcc=python_speech_features.mfcc(audio,16000).T.astype(np.float32)
        cap=cv2.VideoCapture(a.video);cap.set(cv2.CAP_PROP_POS_MSEC,start*1000);src_fps=cap.get(cv2.CAP_PROP_FPS)
        faces=[];box=None;next_frame=round(start*src_fps)
        for i in range(round(a.seconds*25)):
            wanted=round((start+i/25)*src_fps)
            while next_frame<=wanted:
                ok,fr=cap.read();next_frame+=1
                if not ok:break
            if not ok:break
            if region:
                x,y,w,h=region;fr=fr[y:y+h,x:x+w]
            if i%25==0:
                box,_,score=detect_face(fr,yolo)
                if score<.7:raise RuntimeError('Face not detected confidently')
            x1,y1,x2,y2=box;bs=max(x2-x1,y2-y1)/2;cx=(x1+x2)/2;cy=(y1+y2)/2;pad=int(bs*1.8)+2
            padded=cv2.copyMakeBorder(fr,pad,pad,pad,pad,cv2.BORDER_CONSTANT,value=(110,110,110));cx+=pad;cy+=pad
            crop=padded[int(cy-bs):int(cy+bs*1.8),int(cx-bs*1.4):int(cx+bs*1.4)]
            faces.append(cv2.resize(crop,(224,224)))
        cap.release();n=min(len(faces)-5,mfcc.shape[1]//4-5);vf=[];af=[]
        if n < 60:
            raise RuntimeError('SyncNet requires at least 2.4 seconds of usable features.')
        with torch.inference_mode():
            for i in range(0,n,8):
                ids=range(i,min(i+8,n))
                v=np.stack([np.stack(faces[j:j+5],axis=1).transpose(3,1,0,2) for j in ids])
                au=np.stack([mfcc[:,j*4:j*4+20][None] for j in ids])
                # B,C,T,H,W (the list above is B,C,T,H,W after transpose).
                vo=model.forward_lip(torch.from_numpy(v.astype(np.float32)).cuda())
                ao=model.forward_aud(torch.from_numpy(au).cuda())
                assert torch.isfinite(vo).all() and torch.isfinite(ao).all()
                vf.append(vo.cpu());af.append(ao.cpu())
        vf, af = torch.cat(vf), torch.cat(af)
        measured_seconds = min(len(faces) / 25, len(audio) / 16000, a.seconds)
        item = {'start_s': start, 'seconds': measured_seconds, **measure(vf, af, 0, n)}
        reports.append(item);print(json.dumps(item),flush=True)
        if a.local_windows or a.seconds >= 30:
            # Reuse the full-track features to catch local drift in eight-second spans.
            for begin, end in local_spans(n):
                span = {'start_s': round(start + begin / 25, 2), 'seconds': round((end - begin) / 25, 2),
                        **measure(vf, af, begin, end), 'scope': 'local span'}
                reports.append(span);print(json.dumps(span),flush=True)
    report={'method':'Oxford SyncNet v2; original BGR/0-255, MFCC, 25fps face-track preprocessing','video':a.video,
            'video_sha256':digest(Path(a.video)),'windows':reports,'median_offset_frames':float(np.median([r['offset_frames'] for r in reports])),'note':'A model estimate; perceptual review remains required.'}
    Path(a.report).write_text(json.dumps(report,indent=2)+'\n')

if __name__=='__main__':main()
