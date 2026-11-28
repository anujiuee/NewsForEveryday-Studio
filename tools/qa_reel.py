#!/usr/bin/env python3
"""Automated technical QA for a rendered bulletin. Every check is measured; nothing is assumed.
Human checks (listening, phone playback, lip-sync look, final fact re-read) stay 'unassessed'
until you record them with --human.

  python3 tools/qa_reel.py reels/<date> [--video render/final.mp4]
  python3 tools/qa_reel.py reels/<date> --human listening=pass phone=pass lipsync=pass facts=pass

Caption/audio consistency: local faster-whisper (multilingual, Hindi) transcribes each approved
segment WAV and is compared with the canonical line. ASR is a cross-check only; captions always
come from the approved script (pattern copied from TechForEveryday align.py, adapted to Hindi).
"""
import argparse, difflib, hashlib, json, re, subprocess, sys, unicodedata
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def run(cmd): return subprocess.run(cmd, capture_output=True, text=True)

def norm_hi(s):
    s = unicodedata.normalize('NFC', s)
    s = s.replace('\u093c', '')                       # nukta variants (ज़/ज)
    return re.sub(r'[^\u0900-\u097F0-9a-z]', '', s.lower().replace('।', ''))

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('reel', type=Path)
    ap.add_argument('--video', default='render/final.mp4')
    ap.add_argument('--human', nargs='*', default=[], help='key=pass|fail for listening, phone, lipsync, facts')
    ap.add_argument('--asr-model', default='small')
    a = ap.parse_args()
    reel = a.reel.resolve(); video = reel / a.video
    if not reel.is_relative_to(ROOT): raise SystemExit('Reel must be inside the news project.')
    report_path = video.with_name(video.stem + '.qa.json')
    prev = json.loads(report_path.read_text()) if report_path.is_file() else {}
    if a.human:
        if not prev: raise SystemExit('Run automated QA first.')
        if prev.get('video_sha256') != hashlib.sha256(video.read_bytes()).hexdigest(): raise SystemExit('Video changed since QA; rerun.')
        for kv in a.human:
            k, v = kv.split('='); prev['human'][k] = v
        prev['overall'] = overall(prev); report_path.write_text(json.dumps(prev, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps({'overall': prev['overall'], 'human': prev['human']}, ensure_ascii=False)); return

    policy = json.loads((ROOT / 'config/news-policy.json').read_text())
    checks = {}
    def chk(name, ok, detail): checks[name] = {'status': 'PASS' if ok else 'FAIL', 'detail': detail}
    if not video.is_file(): raise SystemExit(f'Missing {video}')
    pr = json.loads(run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=codec_type,width,height,r_frame_rate,sample_rate,channels',
                         '-of', 'json', str(video)]).stdout)
    v = next(s for s in pr['streams'] if s['codec_type'] == 'video'); au = [s for s in pr['streams'] if s['codec_type'] == 'audio']
    dur = float(pr['format']['duration'])
    chk('format_1080x1920_30fps', (v['width'], v['height'], v['r_frame_rate']) == (1080, 1920, '30/1'), f"{v['width']}x{v['height']} @ {v['r_frame_rate']}")
    chk('duration_under_90s', dur < policy['video']['maximum_duration_seconds_exclusive'], f'{dur:.2f}s')
    chk('audio_present_48k', bool(au) and au[0].get('sample_rate') == '48000', au[0] if au else 'none')
    dec = run(['ffmpeg', '-v', 'error', '-i', str(video), '-f', 'null', '-'])
    chk('full_decode', not dec.stderr.strip(), dec.stderr.strip()[:300] or 'clean')
    eb = run(['ffmpeg', '-hide_banner', '-nostats', '-i', str(video), '-af', 'ebur128=peak=true', '-f', 'null', '-']).stderr
    I = float(re.findall(r'I:\s+(-?[\d.]+) LUFS', eb)[-1]); tp = re.findall(r'Peak:\s+(-?[\d.]+) dBFS', eb)
    tp = float(tp[-1]) if tp else None
    chk('loudness_-14_LUFS', -16 <= I <= -12, f'I={I} LUFS'); chk('true_peak', tp is not None and tp <= -0.5, f'{tp} dBTP')
    bd = run(['ffmpeg', '-hide_banner', '-i', str(video), '-vf', 'blackdetect=d=0.4:pix_th=0.08', '-an', '-f', 'null', '-']).stderr
    blacks = re.findall(r'black_start:([\d.]+) black_end:([\d.]+)', bd)
    chk('no_black_frames', not blacks, blacks or 'none')
    sd = run(['ffmpeg', '-hide_banner', '-i', str(video), '-af', 'silencedetect=n=-45dB:d=1.2', '-vn', '-f', 'null', '-']).stderr
    sil = re.findall(r'silence_start: ([\d.]+)', sd)
    chk('no_dead_air_over_1.2s', not sil, sil or 'none')

    rec = json.loads(video.with_suffix('.receipt.json').read_text())
    narr_lines = (reel / 'narration.txt').read_text().strip().split('\n')
    tl_text = ' '.join(c['text'] for c in rec['caption_timeline']).split()
    chk('captions_equal_approved_script', tl_text == ' '.join(narr_lines).split(), 'burned captions are the approved words in order')
    appr = reel / 'script-approval.json'
    ok = appr.is_file() and json.loads(appr.read_text()).get('narration_sha256') == hashlib.sha256((reel / 'narration.txt').read_bytes()).hexdigest()
    chk('script_approval_matches', ok, 'hash-bound typed approval' if ok else 'missing or stale')
    chk('lip_sync_video_used', bool(rec.get('lip_sync')), rec.get('presenter_video'))
    doc = json.loads((reel / 'stories.json').read_text())
    flagged = [s['id'] for s in doc['stories'] if s.get('verification') != 'CONFIRMED_IN_WINDOW']
    accepted = json.loads(appr.read_text()).get('accepted_flagged', []) if appr.is_file() else []
    no_img = [x['id'] for x in doc['stories'] if not any((reel / 'images' / f"{x['id']}.{e}").is_file() for e in ('png', 'jpg', 'jpeg', 'webp'))]
    photos_no_credit = [x['id'] for x in doc['stories'] if (x.get('image') or {}).get('kind') == 'photo' and not x['image'].get('credit')]
    checks['story_images'] = {'status': 'FAIL' if photos_no_credit else ('REVIEW' if no_img else 'PASS'),
                              'detail': {'missing': no_img, 'photo_without_credit': photos_no_credit}}
    chk('story_verification', set(flagged) <= set(accepted), {'flagged': flagged, 'accepted_by_user': accepted})

    # caption ↔ voice cross-check (local ASR, Hindi)
    asr = {'status': 'UNASSESSED', 'detail': 'faster-whisper not installed (pip install faster-whisper)'}
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(a.asr_model, device='cpu', compute_type='int8')
        ids = ['intro'] + [s['id'] for s in doc['stories']] + ['outro']; per = []
        for i, (sid, line) in enumerate(zip(ids, narr_lines)):
            wav = reel / 'audio' / f'{i:02d}-{sid}.wav'
            segs, _ = model.transcribe(str(wav), language='hi', beam_size=5)
            heard = ' '.join(s.text for s in segs)
            ratio = difflib.SequenceMatcher(None, norm_hi(line), norm_hi(heard), autojunk=False).ratio()
            per.append({'segment': sid, 'similarity': round(ratio, 3), 'heard': heard.strip()})
        low = [p for p in per if p['similarity'] < 0.75]
        asr = {'status': 'PASS' if not low else 'REVIEW', 'detail': {'model': f'faster-whisper {a.asr_model} (local, timing/consistency only)', 'segments': per,
               'note': 'Hindi ASR often writes numbers as digits; REVIEW means listen to those lines, not that captions are wrong.'}}
    except ImportError:
        pass
    checks['caption_voice_consistency'] = asr

    report = {'video': str(video.relative_to(ROOT)), 'video_sha256': hashlib.sha256(video.read_bytes()).hexdigest(), 'checks': checks,
              'human': {'listening': 'unassessed', 'phone': 'unassessed', 'lipsync': 'unassessed', 'facts': 'unassessed'},
              'publication_authorized': policy['publication']['enabled']}
    report['overall'] = overall(report)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'overall': report['overall'], 'failed': [k for k, c in checks.items() if c['status'] == 'FAIL']}, ensure_ascii=False))

def overall(r):
    if any(c['status'] == 'FAIL' for c in r['checks'].values()): return 'FAIL'
    if any(v != 'pass' for v in r['human'].values()) or any(c['status'] in ('REVIEW', 'UNASSESSED') for c in r['checks'].values()):
        return 'AUTOMATED_PASS_HUMAN_REVIEW_PENDING'
    return 'PASS'

if __name__ == '__main__':
    main()
