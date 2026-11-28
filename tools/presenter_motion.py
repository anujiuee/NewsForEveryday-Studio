#!/usr/bin/env python3
"""Make the approved presenter feel alive: natural head motion, blinks, posture.

LivePortrait transfers *motion only* from a short driving clip onto presenter-05.png;
the face/identity stays the approved presenter. The result (presenter/motion/base.mp4)
is made once and reused every day; MuseTalk then lip-syncs each bulletin onto it.

Driving clip (recommended): record yourself 20-40 s, phone on a stand, head-and-shoulders,
looking at the lens, mouth CLOSED (no talking), relaxed small nods/head tilts, normal
blinking, even light. Save as presenter/driving/idle.mp4. Your face is not used —
only the motion.

  bash tools/setup_liveportrait.sh            # once
  python3 tools/presenter_motion.py --driving presenter/driving/idle.mp4
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys
import os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT / 'vendor/LivePortrait'
PY = ROOT / 'runtime/liveportrait-env/bin/python'
PORTRAIT = ROOT / 'presenter/previews/presenter-05.png'
APPROVED_SHA = os.environ.get('NEWS_PRESENTER_SHA256', '')

def clean_env():
    env = {k: v for k, v in os.environ.items() if not any(s in k.upper() for s in ['API_KEY', 'TOKEN', 'SECRET', 'PASSWORD'])}
    env.update(PYTHONDONTWRITEBYTECODE='1', HF_HOME=str(ROOT / 'runtime/huggingface'), TORCH_HOME=str(ROOT / 'runtime/torch'))
    return env

def flag(help_text, *names):
    """LivePortrait uses tyro; accept whichever spelling this checkout prints."""
    for n in names:
        if n in help_text: return n
    return None

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--driving', type=Path, required=True)
    ap.add_argument('--out', type=Path, default=Path('presenter/motion/base.mp4'))
    ap.add_argument('--fp16', action='store_true', help='half precision (MuseTalk FP16 gave NaNs on this GPU; default FP32)')
    a = ap.parse_args()
    if hashlib.sha256(PORTRAIT.read_bytes()).hexdigest() != APPROVED_SHA: raise SystemExit('presenter-05.png is not the approved image.')
    if not PY.is_file() or not (REPO / 'inference.py').is_file(): raise SystemExit('Run: bash tools/setup_liveportrait.sh')
    drv = (ROOT / a.driving).resolve() if not a.driving.is_absolute() else a.driving.resolve()
    out = (ROOT / a.out).resolve()
    for p in (drv, out):
        if not p.is_relative_to(ROOT): raise SystemExit('Paths must stay inside the news project.')
    if not drv.is_file(): raise SystemExit(f'Missing driving clip {drv}')
    if out.exists(): raise SystemExit(f'{out} exists; it is reused daily. Move it aside yourself to remake it.')
    work = out.parent / '_liveportrait'; work.mkdir(parents=True, exist_ok=True)

    help_text = subprocess.run([str(PY), 'inference.py', '--help'], cwd=REPO, env=clean_env(), capture_output=True, text=True).stdout
    cmd = [str(PY), 'inference.py', '-s', str(PORTRAIT), '-d', str(drv), '-o', str(work)]
    if not a.fp16:
        f = flag(help_text, '--no-flag-use-half-precision', '--no_flag_use_half_precision')
        if f: cmd.append(f)
    f = flag(help_text, '--flag-crop-driving-video', '--flag_crop_driving_video')
    if f: cmd.append(f)                       # phone clips: crop the driver's face automatically
    f = flag(help_text, '--flag-pasteback', '--flag_pasteback')
    if f: cmd.append(f)                       # keep the full 832x1216 frame so the renderer crop matches
    print('Running LivePortrait (motion transfer only)…')
    subprocess.run(cmd, cwd=REPO, env=clean_env(), check=True)
    cands = [p for p in work.glob('*.mp4') if not p.name.endswith('_concat.mp4')]
    if not cands: raise SystemExit('LivePortrait produced no video; see its log above.')
    res = max(cands, key=lambda p: p.stat().st_mtime)
    # normalise: 25 fps (MuseTalk), same size as the approved portrait, no audio
    subprocess.run(['ffmpeg', '-v', 'error', '-i', str(res), '-r', '25', '-vf', 'scale=832:1216:flags=lanczos,format=yuv420p',
                    '-an', '-c:v', 'libx264', '-crf', '16', str(out)], check=True)
    probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=width,height,r_frame_rate', '-of', 'json', str(out)],
                           capture_output=True, text=True).stdout
    rec = {'engine': 'LivePortrait', 'commit': (ROOT / 'setup-evidence/liveportrait-commit.txt').read_text().strip() if (ROOT / 'setup-evidence/liveportrait-commit.txt').is_file() else None,
           'portrait_sha256': APPROVED_SHA, 'driving_sha256': hashlib.sha256(drv.read_bytes()).hexdigest(),
           'output': str(out.relative_to(ROOT)), 'output_sha256': hashlib.sha256(out.read_bytes()).hexdigest(), 'probe': json.loads(probe),
           'precision': 'fp16' if a.fp16 else 'fp32', 'identity_review': 'pending — watch it before use', 'production_approved': False}
    out.with_suffix('.receipt.json').write_text(json.dumps(rec, indent=2) + '\n')
    print(json.dumps({k: rec[k] for k in ('output', 'probe', 'identity_review')}, indent=2))
    print('Next: watch presenter/motion/base.mp4. If identity looks right, the pipeline uses it automatically for lip-sync.')

if __name__ == '__main__':
    main()
