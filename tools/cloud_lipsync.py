#!/usr/bin/env python3
"""Lightweight audio-driven presenter animation (CPU only, no AI weights, no GPU).

Fallback when MuseTalk can't run. It animates the approved portrait presenter-05.png:
  * jaw/lip opening driven by the voice envelope (mouth leads audio by one frame),
  * mouth width from the spectrum (wide for ee/e, narrower/rounder for o/u, near-closed on s/sh),
  * a rendered mouth interior with upper teeth when the mouth opens,
  * natural blinks (eyelid + lashes slide down) every 2.5–5.5 s,
  * small head drift, breathing and speech-emphasis nods.
Output keeps the portrait frame size (832x1216), so tools/render_reel.py crops it like MuseTalk output.

  python3 tools/cloud_lipsync.py --audio reels/<date>/audio/narration-track.wav --out reels/<date>/lipsync/v15/presenter.mp4

Landmarks were measured on presenter-05.png (SHA-256 operator-configured hash); another portrait needs new landmarks.
Quality is below a trained lip-sync model (MuseTalk). Review before use.
"""
import argparse, hashlib, json, math, subprocess, sys
import os
from pathlib import Path
import numpy as np, cv2
from scipy.io import wavfile
from scipy.ndimage import gaussian_filter1d

ROOT = Path(__file__).resolve().parents[1]
PORTRAIT = ROOT / 'presenter/previews/presenter-05.png'
APPROVED_SHA = os.environ.get('NEWS_PRESENTER_SHA256', '')
# measured landmarks (full-resolution pixels)
M = dict(cx=383.0, cy=344.0, hw=43.0, chin=409.0, up_top=332.0, low_bot=364.0)
EYES = [dict(cx=329.0, top=225.0, bot=246.0, a=27.0), dict(cx=430.0, top=226.0, bot=246.0, a=26.0)]
ROI = (240, 170, 540, 500)          # x0,y0,x1,y1 region edited per frame
MAX_DROP, MAX_LIFT, MAX_WIDEN = 17.0, 2.5, 3.5

def features(wav_path, fps, n):
    sr, x = wavfile.read(str(wav_path))
    x = x.astype(np.float32)
    if x.ndim > 1: x = x.mean(1)
    x /= (np.abs(x).max() + 1e-9)
    hop = sr / fps; win = int(sr * 0.04)
    rms, cen, zcr = np.zeros(n), np.zeros(n), np.zeros(n)
    hann = np.hanning(win)
    freqs = np.fft.rfftfreq(win, 1 / sr)
    for i in range(n):
        c = int((i + 1) * hop)                         # +1 frame: mouth leads the sound slightly
        seg = x[max(0, c - win // 2): c + win // 2]
        if len(seg) < win: seg = np.pad(seg, (0, win - len(seg)))
        rms[i] = np.sqrt(np.mean(seg ** 2) + 1e-12)
        sp = np.abs(np.fft.rfft(seg * hann))
        cen[i] = (sp * freqs).sum() / (sp.sum() + 1e-9)
        zcr[i] = np.mean(np.abs(np.diff(np.sign(seg)))) / 2
    db = 20 * np.log10(rms + 1e-9)
    voiced = db[db > db.max() - 45]
    lo, hi = np.percentile(voiced, 15), np.percentile(voiced, 97)
    o = np.clip((db - lo) / (hi - lo + 1e-9), 0, 1) ** 0.8
    o *= np.clip(1.25 - zcr * 6, 0.35, 1)               # fricatives (s, sh, f): teeth close, mouth small
    # asymmetric smoothing: open fast, close a bit slower
    s = np.zeros(n); v = 0
    for i in range(n):
        v += (o[i] - v) * (0.65 if o[i] > v else 0.45); s[i] = v
    cen_n = np.clip((gaussian_filter1d(cen, 1.5) - 900) / 1800, 0, 1)   # 0 = round (o/u), 1 = spread (ee)
    width = (cen_n - 0.45) * 2 * s                       # −1..1 scaled by openness
    return s, np.clip(width, -1, 1), db

def blink_curve(n, fps, seed=11):
    rng = np.random.default_rng(seed); c = np.zeros(n); t = rng.uniform(1.0, 2.5)
    shape = [0.35, 0.8, 1.0, 1.0, 0.7, 0.35, 0.1]           # ≈ 0.28 s at 25 fps
    while t * fps < n:
        k = int(t * fps)
        for j, v in enumerate(shape):
            if k + j < n: c[k + j] = max(c[k + j], v)
        t += rng.uniform(2.5, 5.5)
    return c

def smooth_noise(n, fps, freqs, seed):
    rng = np.random.default_rng(seed); t = np.arange(n) / fps
    return sum(np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28)) * rng.uniform(0.6, 1.0) for f in freqs) / len(freqs)

def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1); return t * t * (3 - 2 * t)

def frame(src, o, wd, blink, ox, oy, rot, sc, lid_col=None):
    x0, y0, x1, y1 = ROI
    h, w = y1 - y0, x1 - x0
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    X = xs + x0; Y = ys + y0
    cx, cy, hw = M['cx'], M['cy'], M['hw']
    drop = MAX_DROP * o; lift = MAX_LIFT * o
    dxn = (X - cx) / hw
    prof = np.clip(1 - dxn ** 2, 0, 1) ** 0.9                         # oval opening, zero at the corners
    jawp = np.exp(-((X - cx) / 70.0) ** 2)                            # whole jaw moves smoothly
    d_lip = drop * prof
    d_jaw = drop * 0.75 * jawp
    t = smoothstep(M['low_bot'], M['chin'], Y)                        # lip shape → rigid jaw → neck
    neck = 1 - smoothstep(M['chin'] + 4, M['chin'] + 60, Y)
    d = (d_lip * (1 - t) + d_jaw * t) * neck
    lip_edge = cy + d_lip                                             # where the lower lip now starts
    mapx = X.copy(); mapy = Y.copy()
    mapy = np.where(Y >= lip_edge, Y - d, mapy)
    fu = np.clip(1 - (cy - Y) / 16, 0, 1) * (Y < cy)
    up = lift * prof
    mapy = np.where(Y < cy, Y + up * fu, mapy)
    gap_top = cy - up                                                 # opening between the lips
    band = np.clip(1 - np.abs(Y - cy) / 28, 0, 1) * np.clip(1 - (np.abs(X - cx) - hw) / 30, 0, 1)
    mapx = mapx - MAX_WIDEN * wd * np.clip(dxn, -1.4, 1.4) * band
    # blink by warping real pixels: lid skin above the eye stretches down, the eye squashes onto the lower lid
    if blink > 0.02:
        for e in EYES:
            ex = (X - e['cx']) / (e['a'] + 4); pr = np.sqrt(np.clip(1 - ex ** 2, 0, 1)) ** 1.3
            U0 = e['top'] - 11.0; L0 = e['top'] - 5.5; T = e['top'] - 0.5; Bt = e['bot'] + 0.5
            sh = (Bt - T) * blink * 0.97 * pr                          # how far the lash line travels
            En = T + sh
            r1 = (Y >= U0) & (Y < L0 + sh)                              # lid skin stretches: [U0,L0+sh] ← [U0,L0]
            src_y1 = U0 + (Y - U0) * (L0 - U0) / np.maximum(L0 + sh - U0, 1e-3)
            r1b = (Y >= L0 + sh) & (Y < En)                             # lash band moves rigidly
            src_y1b = Y - sh
            r2 = (Y >= En) & (Y <= Bt)                                  # eye squashes onto the lower lid
            src_y2 = np.minimum(T + (Y - En) * (Bt - T) / np.maximum(Bt - En, 0.35), Bt)
            src_y1 = np.where(r1b, src_y1b, src_y1); r1 = r1 | r1b
            sel = (np.abs(ex) < 1)
            mapy = np.where(r1 & sel, src_y1, mapy); mapy = np.where(r2 & sel, src_y2, mapy)
    warped = cv2.remap(src, mapx.astype(np.float32), mapy.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT).astype(np.float32)
    if o > 0.05:
        inside = ((Y > gap_top + 0.6) & (Y < lip_edge - 0.4) & (np.abs(dxn) < 1)).astype(np.float32)
        al = cv2.GaussianBlur(inside, (0, 0), 0.8)
        depth = np.clip(1 - np.abs(dxn), 0, 1)
        gh = np.maximum(lip_edge - gap_top, 1e-3); v = np.clip((Y - gap_top) / gh, 0, 1)
        col = np.stack([22 + 14 * (1 - depth), 18 + 10 * (1 - depth), 48 + 30 * (1 - depth)], -1)       # dark mouth (BGR)
        if o > 0.4:                                                   # tongue hint low in the centre
            tg = np.clip((v - 0.55) / 0.45, 0, 1) * depth * min(1, (o - 0.4) * 2)
            col = col * (1 - tg[..., None] * 0.6) + np.array([70, 70, 150]) * tg[..., None] * 0.6
            tth = np.clip(1 - v / 0.28, 0, 1) * np.clip(1 - np.abs(dxn) / 0.55, 0, 1) * min(1, (o - 0.4) * 2.5)   # upper teeth
            tth = cv2.GaussianBlur(tth.astype(np.float32), (0, 0), 1.0)
            col = col * (1 - tth[..., None] * 0.75) + np.array([196, 200, 210]) * tth[..., None] * 0.75
        warped = warped * (1 - al[..., None]) + col * al[..., None]
    out = src.astype(np.float32).copy(); out[y0:y1, x0:x1] = warped
    Hh, Ww = out.shape[:2]
    A = cv2.getRotationMatrix2D((385, 760), rot, sc); A[0, 2] += ox; A[1, 2] += oy
    out = cv2.warpAffine(out, A, (Ww, Hh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return np.clip(out, 0, 255).astype(np.uint8)

def lid_colours(src):
    """Eyelid skin tone per eye: median of the clean skin band between brow and lashes (centre columns)."""
    out = []
    for e in EYES:
        band = src[int(e['top']) - 12:int(e['top']) - 8, int(e['cx']) - 8:int(e['cx']) + 8].reshape(-1, 3).astype(np.float32)
        out.append(np.median(band, 0) * 0.96)
    return out

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--audio', type=Path, required=True); ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--fps', type=int, default=25)
    ap.add_argument('--root', type=Path, default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args()
    portrait = a.root / 'presenter/previews/presenter-05.png'
    if hashlib.sha256(portrait.read_bytes()).hexdigest() != APPROVED_SHA: raise SystemExit('Portrait is not the approved presenter-05.png')
    if a.out.exists(): raise SystemExit(f'{a.out} exists; preserve it.')
    src = cv2.imread(str(portrait))
    sr, raw = wavfile.read(str(a.audio)); dur = len(raw) / sr
    n = int(math.ceil(dur * a.fps))
    o, wd, db = features(a.audio, a.fps, n)
    bl = blink_curve(n, a.fps)
    emph = np.clip(np.diff(gaussian_filter1d(o, 3), prepend=0) * 25, 0, 1)
    nod = gaussian_filter1d(emph, 4) * 2.2                     # small dip on emphasis
    ox = smooth_noise(n, a.fps, [0.07, 0.13, 0.21], 1) * 3.0
    oy = smooth_noise(n, a.fps, [0.05, 0.11], 2) * 2.0 + nod
    rot = smooth_noise(n, a.fps, [0.06, 0.15, 0.23], 3) * 0.7
    sc = 1 + 0.004 * np.sin(2 * np.pi * 0.23 * np.arange(n) / a.fps)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = a.out.with_suffix('.noaudio.mp4')
    ff = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{src.shape[1]}x{src.shape[0]}',
                           '-r', str(a.fps), '-i', '-', '-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-pix_fmt', 'yuv420p', str(tmp)],
                          stdin=subprocess.PIPE)
    lc = None
    for i in range(n):
        ff.stdin.write(frame(src, o[i], wd[i], bl[i], ox[i], oy[i], rot[i], sc[i], lc).tobytes())
        if i % 250 == 0: print(f'frame {i}/{n}', flush=True)
    ff.stdin.close(); ff.wait()
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(tmp), '-i', str(a.audio), '-c:v', 'copy', '-c:a', 'aac', '-shortest', str(a.out)], check=True)
    tmp.unlink()
    rec = {'engine': 'cloud_lipsync (procedural, CPU, no model weights)', 'portrait_sha256': APPROVED_SHA,
           'audio_sha256': hashlib.sha256(a.audio.read_bytes()).hexdigest(), 'frames': n, 'fps': a.fps,
           'mean_openness': round(float(o.mean()), 3), 'blinks': int((np.diff((bl > 0.9).astype(int)) == 1).sum()),
           'quality_review': 'pending', 'note': 'Fallback; MuseTalk on GPU gives more realistic lips.'}
    a.out.with_suffix('.receipt.json').write_text(json.dumps(rec, indent=2) + '\n')
    print(json.dumps(rec))

if __name__ == '__main__':
    main()
