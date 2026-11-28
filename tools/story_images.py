#!/usr/bin/env python3
"""One image per story for the news card (upper 70% of the screen).

Two kinds, both recorded in stories.json → story.image:
  generated : local ComfyUI (DreamShaper XL Lightning, tools/comfy.py), symbolic scene only —
              never a real person's face, no gore, no logos/text. Shown with the tag "सांकेतिक चित्र".
  photo     : a real photo YOU have rights to use (e.g. Wikimedia Commons CC-BY/CC0, PIB).
              Put it at reels/<date>/images/<story-id>.jpg and set image.kind="photo",
              image.credit="Name / licence / source URL". Shown with "फोटो: <credit>".

  python3 tools/story_images.py reels/2026-11-24            # generate all missing
  python3 tools/story_images.py reels/2026-11-24 --only s03-sooryavanshi-204 --seed 7

Existing images are never overwritten (delete one yourself to regenerate it). Each generated
image gets a .image.json receipt (model, seed, prompt). Look at every image before approving.
"""
import argparse, json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
W, H = 1216, 704      # ≈ card aspect, divisible by 64, < 1.1 MP for the 6 GB GPU

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('reel', type=Path); ap.add_argument('--only'); ap.add_argument('--seed', type=int)
    a = ap.parse_args()
    reel = a.reel.resolve()
    if not reel.is_relative_to(ROOT): raise SystemExit('Reel must be inside the news project.')
    doc = json.loads((reel / 'stories.json').read_text())
    out_dir = reel / 'images'; out_dir.mkdir(exist_ok=True)
    report = []
    for s in doc['stories']:
        if a.only and s['id'] != a.only: continue
        img = s.get('image') or {}
        existing = [p for p in (out_dir / f"{s['id']}.png", out_dir / f"{s['id']}.jpg") if p.is_file()]
        if existing: report.append({'story': s['id'], 'status': 'exists', 'file': existing[0].name}); continue
        if img.get('kind') == 'photo':
            report.append({'story': s['id'], 'status': 'MISSING licensed photo', 'expected': f"images/{s['id']}.jpg"}); continue
        if not img.get('prompt'):
            report.append({'story': s['id'], 'status': 'no prompt'}); continue
        pf = out_dir / f"{s['id']}.prompt.txt"; nf = out_dir / f"{s['id']}.negative.txt"
        pf.write_text(img['prompt'] + '\n'); nf.write_text(img.get('negative', '') + '\n')
        cmd = [sys.executable, str(ROOT / 'tools/comfy.py'), '--prompt-file', str(pf), '--negative-prompt-file', str(nf),
               '--output', str(out_dir / f"{s['id']}.png"), '--width', str(W), '--height', str(H)]
        if a.seed is not None: cmd += ['--seed', str(a.seed)]
        print('generating', s['id'], flush=True)
        p = subprocess.run(cmd, cwd=ROOT)
        report.append({'story': s['id'], 'status': 'generated' if p.returncode == 0 else f'FAILED ({p.returncode})'})
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if any(r['status'].startswith(('FAILED', 'MISSING')) for r in report): raise SystemExit(1)

if __name__ == '__main__':
    main()
