#!/usr/bin/env python3
"""Human script approval for one bulletin. Run it yourself in a terminal; it binds the
approval to the exact bytes of narration.txt and stories.json (SHA-256). Any later edit
invalidates it, and tools/sarvam.py / tools/render_reel.py will refuse to proceed.

  python3 tools/approve_script.py reels/2026-11-24
"""
import argparse, datetime, getpass, hashlib, json, sys
from pathlib import Path
from editorial import approval_matches, require_verified
ROOT = Path(__file__).resolve().parents[1]

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('reel', type=Path)
    a = ap.parse_args()
    reel = a.reel.resolve()
    if not reel.is_relative_to(ROOT): raise SystemExit('Reel must be inside the news project.')
    if not sys.stdin.isatty(): raise SystemExit('Approval must be typed by a person in an interactive terminal.')
    out = reel / 'script-approval.json'
    if approval_matches(reel): raise SystemExit(f'{out} already approves the current script.')
    doc = require_verified(reel)
    narration = (reel / 'narration.txt').read_bytes()
    lines = narration.decode().strip().split('\n')
    expect = [doc['intro']['narration']] + [s['narration'] for s in doc['stories']] + [doc['outro']['narration']]
    if lines != expect: raise SystemExit('narration.txt does not match stories.json; regenerate it.')
    print(f"Window: {doc['window']['start_ist']} → {doc['window']['end_ist']}\n")
    for i, l in enumerate(lines):
        sid = 'intro' if i == 0 else ('outro' if i == len(lines) - 1 else doc['stories'][i - 1]['id'])
        print(f'{i:02d} [{sid}] {l}')
    if input('\nType APPROVE to approve this exact script for voice synthesis and rendering: ').strip() != 'APPROVE':
        raise SystemExit('Not approved.')
    rec = {'narration_sha256': hashlib.sha256(narration).hexdigest(),
           'stories_sha256': hashlib.sha256((reel / 'stories.json').read_bytes()).hexdigest(),
           'approved_by': getpass.getuser(), 'approved_at': datetime.datetime.now().astimezone().isoformat(),
           'method': 'typed APPROVE in interactive terminal',
           'scope': 'voice synthesis + unpublished render only; publication NOT approved'}
    if out.exists():
        history = reel / 'history'
        history.mkdir(exist_ok=True)
        out.rename(history / ('script-approval-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.json'))
    out.write_text(json.dumps(rec, indent=2) + '\n')
    print('Saved', out)

if __name__ == '__main__':
    main()
