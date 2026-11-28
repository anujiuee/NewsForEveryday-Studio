#!/usr/bin/env python3
"""Original procedural TV-news transition sounds (no third-party audio).
Writes assets/sfx/top10-whoosh.wav (transition: noise whoosh + low hit + bright ping)
and assets/sfx/top10-open.wav (opener: riser + impact). Never overwrites."""
import wave, sys
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]
SR = 48000
rng = np.random.default_rng(7)

def env(n, a, d):
    t = np.arange(n) / SR
    return np.minimum(1, t / a) * np.exp(-np.maximum(0, t - a) / d)

def whoosh(dur, f0, f1):
    n = int(dur * SR); x = rng.standard_normal(n)
    # sweeping one-pole lowpass on noise
    t = np.linspace(0, 1, n); fc = f0 * (f1 / f0) ** t
    a = np.exp(-2 * np.pi * fc / SR); y = np.zeros(n); s = 0.0
    for i in range(n): s = a[i] * s + (1 - a[i]) * x[i]; y[i] = s
    shape = np.sin(np.pi * t) ** 1.5
    return y / (np.abs(y).max() + 1e-9) * shape

def hit(dur, f=55):
    n = int(dur * SR); t = np.arange(n) / SR
    body = np.sin(2 * np.pi * (f + 40 * np.exp(-t * 30)) * t) * env(n, 0.002, 0.18)
    click = rng.standard_normal(n) * env(n, 0.0005, 0.012) * 0.5
    return body + click

def ping(dur, f=1320):
    n = int(dur * SR); t = np.arange(n) / SR
    return (np.sin(2 * np.pi * f * t) + 0.4 * np.sin(2 * np.pi * f * 2.01 * t)) * env(n, 0.002, 0.12)

def place(buf, sig, at, gain):
    i = int(at * SR); j = min(len(buf), i + len(sig)); buf[i:j] += sig[:j - i] * gain

def save(path, x):
    if path.exists(): print('exists, kept:', path); return
    x = x / (np.abs(x).max() + 1e-9) * 0.89
    st = np.stack([x, x], 1); pcm = (st * 32767).astype('<i2')
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
    print('wrote', path)

tr = np.zeros(int(0.75 * SR))
place(tr, whoosh(0.45, 400, 6000), 0.0, 0.8)
place(tr, hit(0.45), 0.22, 0.9)
place(tr, ping(0.4), 0.24, 0.35)
save(ROOT / 'assets/sfx/top10-whoosh.wav', tr)

op = np.zeros(int(1.4 * SR))
place(op, whoosh(0.7, 200, 9000), 0.0, 0.7)
place(op, hit(0.9, 45), 0.62, 1.0)
place(op, ping(0.6, 990), 0.64, 0.3)
save(ROOT / 'assets/sfx/top10-open.wav', op)
