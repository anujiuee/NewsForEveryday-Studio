#!/usr/bin/env python3
"""Isolated MuseTalk CLI for this news project; never touches the old studio."""
import argparse,hashlib,json,os,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REPO=ROOT/'vendor/MuseTalk'
PY=ROOT/'runtime/musetalk-env/bin/python'
REQUIRED=['musetalkV15/musetalk.json','musetalkV15/unet.pth','sd-vae/config.json','sd-vae/diffusion_pytorch_model.bin','whisper/config.json','whisper/pytorch_model.bin','whisper/preprocessor_config.json','dwpose/dw-ll_ucoco_384.pth','face-parse-bisent/79999_iter.pth','face-parse-bisent/resnet18-5c106cde.pth']
def environment():
    env=os.environ.copy()
    # No provider keys or credentials are exposed to third-party model code.
    env={k:v for k,v in env.items() if not any(s in k.upper() for s in ['API_KEY','TOKEN','SECRET','PASSWORD'])}
    env.update(PYTHONDONTWRITEBYTECODE='1',PYTORCH_CUDA_ALLOC_CONF='max_split_size_mb:128',TORCH_HOME=str(ROOT/'runtime/torch'),HF_HOME=str(ROOT/'runtime/huggingface'),PATH=str(Path.home()/'.local/bin')+':'+env.get('PATH',''))
    return env
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('action',choices=['check','run']);ap.add_argument('--audio',type=Path);ap.add_argument('--portrait',type=Path);ap.add_argument('--run-dir',type=Path,default=Path('presenter/lipsync-test'),help='in-project folder for this job');ap.add_argument('--output-name',default='presenter-test.mp4');a=ap.parse_args()
    missing=[x for x in REQUIRED if not (REPO/'models'/x).is_file()]
    if a.action=='check':
        status={'interpreter':PY.is_file(),'repo':REPO.is_dir(),'missing_weights':missing,'inference_tested':False}
        if PY.is_file():
            p=subprocess.run([str(PY),'-c',"import torch,cv2,numpy,diffusers,transformers,mmcv._ext,mmpose;print(torch.__version__,torch.cuda.is_available())"],env=environment(),capture_output=True,text=True,timeout=90)
            status['imports_pass']=p.returncode==0;status['runtime_summary']=p.stdout.strip();status['import_error']=p.stderr[-1600:] if p.returncode else None
        print(json.dumps(status,indent=2));return
    cfg=json.loads((ROOT/'config/news-policy.json').read_text())
    if not cfg['approvals']['presenter_identity']:raise SystemExit('PRESENTER_APPROVAL_REQUIRED')
    if not a.audio or not a.portrait:ap.error('--audio and --portrait required')
    if missing:raise SystemExit('Missing MuseTalk weights: '+', '.join(missing))
    for p in [a.audio,a.portrait]:
        if not p.resolve().is_relative_to(ROOT) or not p.is_file():raise SystemExit('Inputs must be existing files in this news project.')
    run=(ROOT/a.run_dir).resolve()
    if not run.is_relative_to(ROOT):raise SystemExit('--run-dir must be inside this news project.')
    run.mkdir(parents=True,exist_ok=True)
    if not a.output_name.endswith('.mp4') or '/' in a.output_name:raise SystemExit('--output-name must be a plain .mp4 file name.')
    output=run/a.output_name
    if output.exists():raise SystemExit('Output exists; preserve previous sample.')
    src=a.portrait.resolve()
    if src.suffix.lower() in ['.mp4','.mov','.mkv']:
        # Motion base video (LivePortrait): split into numbered 25 fps frames that both stages share.
        fdir=run/('frames_'+src.stem)
        if not fdir.is_dir():
            fdir.mkdir(parents=True)
            subprocess.run(['ffmpeg','-v','error','-i',str(src),'-r','25','-start_number','0',str(fdir/'%08d.png')],check=True)
        src=fdir
    job={'news_presenter':{'video_path':str(src),'audio_path':str(a.audio.resolve()),'result_name':output.name}}
    config=run/'inference.json';config.write_text(json.dumps(job,indent=2))
    # GTX 1660 Ti testing produced non-finite values in FP16; FP32 passed.
    # Stage 1: landmarks/bboxes alone on an empty GPU (full stack OOMed at this step).
    pre=ROOT/'tools/musetalk_landmarks.py'
    coord=run.parent/((src.name.split('.')[0] if src.is_dir() else a.portrait.stem)+'.pkl')  # where scripts.inference looks: result_dir/../<stem>.pkl
    env1=environment();env1['PYTHONPATH']=str(REPO)
    p1=subprocess.run([str(PY),str(pre),str(src),str(coord)],cwd=REPO,env=env1)
    if p1.returncode or not coord.is_file():raise SystemExit('Landmark stage failed; see log. Retry with MUSETALK_PREPROC_DEVICE=cpu.')
    # Stage 2: inference with saved coords; preprocessing models forced onto CPU so UNet/VAE/Whisper own the GPU.
    env=environment();env['MUSETALK_PREPROC_DEVICE']='cpu'
    command=[str(PY),'-m','scripts.inference','--version','v15','--batch_size','1','--fps','25','--use_saved_coord','--saved_coord','--unet_model_path','models/musetalkV15/unet.pth','--unet_config','models/musetalkV15/musetalk.json','--inference_config',str(config),'--result_dir',str(run),'--output_vid_name',output.name]
    p=subprocess.run(command,cwd=REPO,env=env)
    if p.returncode:raise SystemExit(p.returncode)
    candidates=list(run.rglob(output.name))
    if not candidates:raise SystemExit('Inference returned without a video; not complete.')
    receipt={'engine':'MuseTalk 1.5','audio_sha256':hashlib.sha256(a.audio.read_bytes()).hexdigest(),'portrait_sha256':hashlib.sha256(a.portrait.read_bytes()).hexdigest(),'outputs':[str(p) for p in candidates],'quality_review':'pending','production_approved':False}
    (run/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt,indent=2))
if __name__=='__main__':main()
