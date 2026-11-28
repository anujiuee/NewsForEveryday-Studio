#!/usr/bin/env python3
"""News for Everyday — start-to-end bulletin pipeline (independent of the tech studio).

  python3 tools/run_bulletin.py new 2026-11-25          # dated folder + exact 24 h window
  python3 tools/run_bulletin.py discover 2026-11-25     # Aaj Tak 100-news leads (collector)
  # research: fill reels/<date>/stories.json with 10 verified stories (agent-assisted)
  python3 tools/run_bulletin.py run 2026-11-25          # runs every automatic stage, stops at gates
  python3 tools/run_bulletin.py status 2026-11-25

Stages run by `run` (each skipped when its output already exists and is still valid):
  check → images (ComfyUI, symbolic, labelled सांकेतिक चित्र) → preview → [GATE: you approve the script] → voice → timing → narration-track
  → lipsync (MuseTalk on presenter/motion/base.mp4 if present, else the still) → render
  → qa → package (review package) → [GATE: your human QA + publication decision]
GPU stages (lipsync) and the voice call run on this PC. Nothing is ever published.
"""
import argparse, datetime, hashlib, json, subprocess, sys, wave
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
MAX_NARRATION_CHARS = 950
GAP = 0.5

def reel_dir(date): return ROOT / 'reels' / date
def sh(*cmd, **kw):
    print('  $', ' '.join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], cwd=ROOT, **kw)
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def state_path(r): return r / 'pipeline-state.json'
def load_state(r): return json.loads(state_path(r).read_text()) if state_path(r).is_file() else {'stages': {}}
def save_state(r, s): state_path(r).write_text(json.dumps(s, ensure_ascii=False, indent=2) + '\n')
def mark(r, s, stage, **info):
    s['stages'][stage] = {'at': datetime.datetime.now(IST).isoformat(timespec='seconds'), **info}; save_state(r, s)

def cmd_new(a):
    r = reel_dir(a.date)
    if (r / 'stories.json').exists(): raise SystemExit(f'{r}/stories.json exists.')
    now = datetime.datetime.now(datetime.timezone.utc); start = now - datetime.timedelta(hours=24)
    r.mkdir(parents=True, exist_ok=True)
    doc = {'bulletin_date': a.date, 'window': {'start_utc': start.isoformat(timespec='seconds'), 'end_utc': now.isoformat(timespec='seconds'),
           'start_ist': start.astimezone(IST).strftime('%Y-%m-%d %H:%M IST'), 'end_ist': now.astimezone(IST).strftime('%Y-%m-%d %H:%M IST'),
           'note': 'Fixed when research began; nothing earlier than start may be included.'},
           'status': 'RESEARCH', 'intro': {'narration': 'नमस्कार! पिछले चौबीस घंटों की दस बड़ी खबरें।'},
           'stories': [], 'outro': {'narration': 'रोज़ की खबरों के लिए फॉलो करें न्यूज़ फॉर एवरीडे।'}}
    (r / 'stories.json').write_text(json.dumps(doc, ensure_ascii=False, indent=2) + '\n')
    print(f'Created {r}/stories.json  window {doc["window"]["start_ist"]} → {doc["window"]["end_ist"]}')
    print('Each story needs: id, category, place, headline, narration (one short Hindi sentence), sensitive, verification,'
          ' event_time_evidence, sources[{name,url,published ISO-8601 with timezone}].')

def cmd_discover(a):
    sh(PY, 'tools/news_discovery.py', '--max-bulletins', '6')

def check_stories(r):
    doc = json.loads((r / 'stories.json').read_text())
    lo = datetime.datetime.fromisoformat(doc['window']['start_utc'].replace('Z', '+00:00'))
    hi = datetime.datetime.fromisoformat(doc['window']['end_utc'].replace('Z', '+00:00'))
    errs, warn, ids = [], [], set()
    st = doc.get('stories', [])
    if len(st) != 10: errs.append(f'{len(st)} stories; exactly 10 required (never backfill older news — report a shortfall instead).')
    for s in st:
        if s['id'] in ids: errs.append('duplicate id ' + s['id'])
        ids.add(s['id'])
        for k in ('headline', 'narration', 'sources', 'verification', 'event_time_evidence', 'image'):
            if not s.get(k): errs.append(f"{s['id']}: missing {k}")
        dated = []
        for so in s.get('sources', []):
            try:
                t = datetime.datetime.fromisoformat(so['published'].replace('Z', '+00:00'))
                if t.tzinfo is None: raise ValueError
                dated.append(t)
            except Exception: warn.append(f"{s['id']}: source '{so.get('name')}' has no full timestamp")
        if dated and not any(lo <= t <= hi + datetime.timedelta(hours=6) for t in dated):
            errs.append(f"{s['id']}: no source published inside the window")
        if s.get('verification') != 'CONFIRMED_IN_WINDOW': warn.append(f"{s['id']}: flagged {s.get('verification')} — drop it or accept it explicitly at approval")
    heads = [s.get('headline', '') for s in st]
    if len(set(heads)) != len(heads): errs.append('duplicate headlines')
    lines = [doc['intro']['narration']] + [s.get('narration', '') for s in st] + [doc['outro']['narration']]
    chars = sum(len(l) for l in lines)
    if chars > MAX_NARRATION_CHARS: errs.append(f'narration {chars} chars > {MAX_NARRATION_CHARS} (would exceed 90 s); shorten')
    text = '\n'.join(lines) + '\n'
    n = r / 'narration.txt'
    if not errs:
        if n.is_file() and n.read_text() != text and (r / 'script-approval.json').is_file():
            errs.append('stories.json narration changed after approval; delete script-approval.json and re-approve')
        elif not n.is_file() or n.read_text() != text: n.write_text(text)
    return doc, errs, warn, chars

def approval_ok(r):
    p = r / 'script-approval.json'
    if not p.is_file(): return False
    j = json.loads(p.read_text())
    return j.get('narration_sha256') == sha(r / 'narration.txt') and j.get('stories_sha256') == sha(r / 'stories.json')

def wav_sec(p):
    with wave.open(str(p)) as w: return w.getnframes() / w.getframerate()

def cmd_run(a):
    r = reel_dir(a.date); s = load_state(r); pol = json.loads((ROOT / 'config/news-policy.json').read_text())
    print(f'== {a.date}: check'); doc, errs, warn, chars = check_stories(r)
    for w in warn: print('  warning:', w)
    if errs:
        for e in errs: print('  ERROR:', e)
        mark(r, s, 'check', ok=False, errors=errs); raise SystemExit('STOP: fix stories.json (research stage).')
    mark(r, s, 'check', ok=True, narration_chars=chars, warnings=warn)

    missing = [x['id'] for x in doc['stories'] if not any((r / 'images' / f"{x['id']}.{e}").is_file() for e in ('png', 'jpg', 'jpeg', 'webp'))]
    if missing:
        print(f'== images ({len(missing)} missing) — local ComfyUI on the GPU')
        p = sh(PY, 'tools/story_images.py', r)
        if p.returncode: print('  WARNING: some story images missing (ComfyUI). Continuing with colour cards; QA will ask you to review.')
        mark(r, s, 'images', generated=missing)
    if not (r / 'render/preview.mp4').is_file():
        print('== preview'); sh(PY, 'tools/render_reel.py', r, '--preview', check=True); mark(r, s, 'preview', file='render/preview.mp4')
    if not approval_ok(r):
        mark(r, s, 'approval', ok=False)
        flagged = ','.join(x['id'] for x in doc['stories'] if x.get('verification') != 'CONFIRMED_IN_WINDOW')
        print('\nGATE — watch render/preview.mp4, then approve the exact script yourself:\n'
              f'  python3 tools/approve_script.py reels/{a.date}' + (f' --accept-flagged {flagged}' if flagged else '') +
              f'\nthen run again: python3 tools/run_bulletin.py run {a.date}'); return
    mark(r, s, 'approval', ok=True)

    print('== voice'); pace = pol['voice'].get('pace', 1.0)
    sh(PY, 'tools/sarvam.py', 'synthesize-bulletin', '--reel', r, '--pace', pace, check=True)
    ids = ['intro'] + [x['id'] for x in doc['stories']] + ['outro']
    total = sum(wav_sec(r / 'audio' / f'{i:02d}-{sid}.wav') for i, sid in enumerate(ids)) + GAP * (len(ids) - 1)
    mark(r, s, 'voice', pace=pace, seconds=round(total, 2))
    print(f'== timing: {total:.1f}s')
    if total >= pol['video']['maximum_duration_seconds_exclusive']:
        raise SystemExit(f'STOP: {total:.1f}s ≥ 90 s. Shorten narration (re-approve) or set voice.pace 1.1 in config/news-policy.json '
                         '(then move reels/<date>/audio/*.wav aside so voice is regenerated at the new pace).')

    track = r / 'audio/narration-track.wav'
    if not track.is_file():
        print('== narration track'); sh(PY, 'tools/render_reel.py', r, '--narration-track', check=True)
    lip = r / 'lipsync/v15/presenter.mp4'
    if not lip.is_file():
        base = ROOT / 'presenter/motion/base.mp4'
        src = base if base.is_file() else ROOT / 'presenter/previews/presenter-05.png'
        engine = a.lipsync
        ok = False
        if engine in ('auto', 'musetalk'):
            print(f'== lipsync (MuseTalk on {src.relative_to(ROOT)}) — GPU, can take a while')
            p = sh(PY, 'tools/musetalk.py', 'run', '--audio', track, '--portrait', src, '--run-dir', r / 'lipsync', '--output-name', 'presenter.mp4',
                   env={**__import__('os').environ, 'PYTHONDONTWRITEBYTECODE': '1'})
            ok = p.returncode == 0 and lip.is_file()
            if not ok and engine == 'musetalk':
                mark(r, s, 'lipsync', ok=False); raise SystemExit('STOP: MuseTalk failed; see log (or use --lipsync cloud).')
        if not ok:
            print('== lipsync (cloud_lipsync: CPU, audio-driven mouth, blinks, head motion)')
            if lip.exists(): raise SystemExit(f'{lip} exists but MuseTalk did not finish; move it aside.')
            sh(PY, 'tools/cloud_lipsync.py', '--audio', track, '--out', lip, check=True)  # PY = musetalk env when launched by NEWS-START.sh
            src = ROOT / 'presenter/previews/presenter-05.png'
        mark(r, s, 'lipsync', ok=True, base=str(src.relative_to(ROOT)))
    final = r / 'render/final.mp4'
    if not final.is_file():
        print('== render'); sh(PY, 'tools/render_reel.py', r, '--presenter-video', lip, check=True); mark(r, s, 'render', file='render/final.mp4')
    print('== qa'); sh(PY, 'tools/qa_reel.py', r, check=True)
    qa = json.loads((r / 'render/final.qa.json').read_text()); mark(r, s, 'qa', overall=qa['overall'])
    if qa['overall'] == 'FAIL':
        raise SystemExit('STOP: automated QA failed: ' + ', '.join(k for k, c in qa['checks'].items() if c['status'] == 'FAIL'))
    print('== package (review)'); sh(PY, 'tools/package_reel.py', r, '--allow-pending-human', check=True); mark(r, s, 'package', dir='package')
    print(f'\nGATE — watch reels/{a.date}/package/video_master.mp4 on your phone, then record:\n'
          f'  python3 tools/qa_reel.py reels/{a.date} --human listening=pass phone=pass lipsync=pass facts=pass\n'
          'Publishing is not configured or authorized.')

def cmd_status(a):
    r = reel_dir(a.date); s = load_state(r)
    print(json.dumps(s, ensure_ascii=False, indent=2))
    print('approval valid:', approval_ok(r) if (r / 'narration.txt').is_file() else False)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name, fn in [('new', cmd_new), ('discover', cmd_discover), ('run', cmd_run), ('status', cmd_status)]:
        p = sub.add_parser(name); p.set_defaults(fn=fn)
        if name == 'run': p.add_argument('--lipsync', choices=['auto', 'musetalk', 'cloud'], default='musetalk', help='MuseTalk by default; auto/cloud require your own validated portrait landmarks')
        if name != 'discover': p.add_argument('date')
    a = ap.parse_args(); a.fn(a)

if __name__ == '__main__':
    main()
