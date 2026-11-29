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
import argparse, difflib, json, math, re, subprocess, sys, unicodedata, wave
from array import array
from importlib.metadata import version
from itertools import groupby
from pathlib import Path
from editorial import approval_matches, digest, duration_in_range, top_news_badge, validate_edition
ROOT = Path(__file__).resolve().parents[1]
HUMAN = ('listening', 'phone', 'lipsync', 'facts')

def lip_sync_evidence(video, duration, policy):
    report_path = video.with_suffix('.sync.json')
    if not report_path.is_file():
        return False, 'Missing full-video SyncNet report'
    report = json.loads(report_path.read_text())
    if report.get('video_sha256') != digest(video):
        return False, 'SyncNet report does not match this video'
    windows = report.get('windows', [])
    summary = [window for window in windows if window.get('scope') != 'local span']
    local = [window for window in windows if window.get('scope') == 'local span']
    if len(summary) != 1 or summary[0]['start_s'] != 0 or summary[0]['seconds'] < duration - .15:
        return False, 'SyncNet must cover the entire export'
    coverage = 0.
    previous_start = -1.
    for span in local:
        if not 0 <= span['start_s'] <= coverage + .05 or span['start_s'] <= previous_start or span['seconds'] <= 0:
            return False, 'SyncNet review spans have a gap'
        previous_start = span['start_s']
        coverage = max(coverage, span['start_s'] + span['seconds'])
    if coverage < duration - .35:
        return False, 'Missing local sync checks through the end'
    too_far = [w['start_s'] for w in windows if abs(w['offset_ms']) > policy['lip_sync_max_local_offset_ms']
               or w['confidence'] < policy['lip_sync_min_confidence']]
    return not too_far, {'flagged_at_s': too_far, 'local_offsets_ms': [w['offset_ms'] for w in local]}

def run(cmd): return subprocess.run(cmd, capture_output=True, text=True)

def silent_seconds(video):
    rate = 8000
    pcm = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(video), '-map', '0:a:0',
                                   '-ac', '1', '-ar', str(rate), '-f', 's16le', 'pipe:1'])
    samples = array('h')
    samples.frombytes(pcm)
    if sys.byteorder != 'little':
        samples.byteswap()
    threshold = 32768 * 10 ** (-45 / 20)
    quiet = []
    for start in range(0, len(samples), rate):
        block = samples[start:start + rate]
        if len(block) >= rate / 4 and math.sqrt(sum(sample * sample for sample in block) / len(block)) < threshold:
            quiet.append(start // rate)
    return quiet

def norm_hi(s):
    s = unicodedata.normalize('NFC', s)
    s = s.replace('\u093c', '')                       # nukta variants (ज़/ज)
    return re.sub(r'[^\u0900-\u097F0-9a-z]', '', s.lower().replace('।', ''))


def asr_segments(reel, model_path, ids, lines):
    from faster_whisper import WhisperModel
    model_files = {path.name: [path.stat().st_size, path.stat().st_mtime_ns]
                   for path in model_path.iterdir() if path.is_file()}
    identity = {'model': str(model_path.resolve()), 'files': model_files, 'engine': version('faster-whisper'),
                'language': 'hi', 'beam_size': 5, 'compute_type': 'int8'}
    cache_path = reel / 'audio/.hindi-asr.json'
    try:
        prior = json.loads(cache_path.read_text())
    except (OSError, ValueError):
        prior = {}
    cached = prior.get('takes', {}) if prior.get('identity') == identity else {}
    takes, per, model = {}, [], None
    for i, (sid, line) in enumerate(zip(ids, lines, strict=True)):
        wav = reel / 'audio' / f'{i:02d}-{sid}.wav'
        key = digest(wav)
        heard = takes.get(key, cached.get(key))
        if not isinstance(heard, str):
            if model is None:
                model = WhisperModel(str(model_path), device='cpu', compute_type=identity['compute_type'], local_files_only=True)
            segments, _ = model.transcribe(str(wav), language=identity['language'], beam_size=identity['beam_size'])
            heard = ' '.join(segment.text for segment in segments).strip()
        takes[key] = heard
        ratio = difflib.SequenceMatcher(None, norm_hi(line), norm_hi(heard), autojunk=False).ratio()
        per.append({'segment': sid, 'similarity': round(ratio, 3), 'heard': heard})
    cache = {'identity': identity, 'takes': takes}
    if cache != prior:
        tmp = cache_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(cache, ensure_ascii=False) + '\n')
        tmp.replace(cache_path)
    return per


def edition_render_evidence(rec, doc, lines, narration_hash):
    story_ids = [story['id'] for story in doc['stories']]
    matched_title = rec.get('story_ids') == story_ids and rec.get('opening_title') == top_news_badge(len(story_ids))
    caption_blocks = [(sid, ' '.join(c['text'] for c in captions).split())
                      for sid, captions in groupby(rec['caption_timeline'], key=lambda c: c['seg'])]
    expected = list(zip(['intro', *story_ids, 'outro'], [line.split() for line in lines], strict=True))
    matched_voice = narration_hash is not None and rec.get('narration_track_sha256') == narration_hash
    return matched_title, caption_blocks == expected, matched_voice


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('reel', type=Path)
    ap.add_argument('--video', default='render/final.mp4')
    ap.add_argument('--human', nargs='*', default=[], help='key=pass|fail for listening, phone, lipsync, facts')
    ap.add_argument('--asr-model', default='small')
    ap.add_argument('--reuse', action='store_true', help='reuse QA for identical media, policy and evidence')
    a = ap.parse_args()
    reel = a.reel.resolve(); video = reel / a.video
    video = video.resolve()
    if not reel.is_relative_to(ROOT) or not video.is_relative_to(reel): raise SystemExit('Video must be inside the edition.')
    report_path = video.with_name(video.stem + '.qa.json')
    prev = json.loads(report_path.read_text()) if report_path.is_file() else {}
    if a.human:
        if not sys.stdin.isatty(): raise SystemExit('Human review must be entered in an interactive terminal.')
        if not prev: raise SystemExit('Run automated QA first.')
        if prev.get('video_sha256') != digest(video): raise SystemExit('Video changed since QA; rerun.')
        updates = dict(kv.split('=', 1) for kv in a.human)
        if any(k not in HUMAN or v not in {'pass', 'fail'} for k, v in updates.items()):
            raise SystemExit('Accepted checks are listening, phone, lipsync and facts, each pass or fail.')
        if input('Type REVIEWED to attest to these checks on this exact video: ').strip() != 'REVIEWED':
            raise SystemExit('Review was not recorded.')
        prev['human'].update(updates)
        prev['overall'] = overall(prev); report_path.write_text(json.dumps(prev, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps({'overall': prev['overall'], 'human': prev['human']}, ensure_ascii=False)); return

    policy = json.loads((ROOT / 'config/news-policy.json').read_text())
    local_asr = ROOT / 'runtime/huggingface/whisper-small-ct2' if a.asr_model == 'small' else Path(a.asr_model)
    if not video.is_file(): raise SystemExit(f'Missing {video}')
    video_hash = digest(video)
    narration_track = reel / 'audio/narration-track.wav'
    evidence_hashes = {'stories': digest(reel / 'stories.json'), 'narration': digest(reel / 'narration.txt'),
                       'narration_track': digest(narration_track) if narration_track.is_file() else None,
                       'sync': digest(video.with_suffix('.sync.json')) if video.with_suffix('.sync.json').is_file() else None}
    doc = json.loads((reel / 'stories.json').read_text())
    errors = validate_edition(reel, doc)
    model_file = local_asr / 'model.bin'
    qa_inputs = {'tool': digest(Path(__file__)), 'policy': digest(ROOT / 'config/news-policy.json'),
                 'receipt': digest(video.with_suffix('.receipt.json')), 'script_approved': approval_matches(reel),
                 'model': str(local_asr), 'model_mtime_ns': model_file.stat().st_mtime_ns if model_file.is_file() else None}
    if (a.reuse and not errors and qa_inputs['script_approved'] and prev.get('video_sha256') == video_hash
            and prev.get('evidence_sha256') == evidence_hashes and prev.get('qa_inputs') == qa_inputs):
        print(json.dumps({'overall': overall(prev), 'reused': True}, ensure_ascii=False))
        return
    checks = {}
    def chk(name, ok, detail): checks[name] = {'status': 'PASS' if ok else 'FAIL', 'detail': detail}
    pr = json.loads(run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=codec_type,width,height,r_frame_rate,sample_rate,channels,sample_aspect_ratio,display_aspect_ratio:stream_side_data=rotation',
                         '-of', 'json', str(video)]).stdout)
    v = next(s for s in pr['streams'] if s['codec_type'] == 'video'); au = [s for s in pr['streams'] if s['codec_type'] == 'audio']
    dur = float(pr['format']['duration'])
    chk('format_1080x1920_30fps', (v['width'], v['height'], v['r_frame_rate']) == (1080, 1920, '30/1'), f"{v['width']}x{v['height']} @ {v['r_frame_rate']}")
    rotations = [entry['rotation'] for entry in v.get('side_data_list', []) if 'rotation' in entry]
    sar, dar = v.get('sample_aspect_ratio'), v.get('display_aspect_ratio')
    chk('native_portrait_geometry', sar in (None, '1:1') and dar in (None, '9:16')
        and all(angle % 360 == 0 for angle in rotations),
        {'sample_aspect_ratio': sar or 'default square pixels',
         'display_aspect_ratio': dar, 'rotation_degrees': rotations})
    chk('daily_bulletin_duration', duration_in_range(dur, policy['video']),
        {'seconds': dur, 'minimum': policy['video']['minimum_duration_seconds'],
         'maximum_exclusive': policy['video']['maximum_duration_seconds_exclusive']})
    chk('audio_present_48k', bool(au) and au[0].get('sample_rate') == '48000', au[0] if au else 'none')
    decode = run(['ffmpeg', '-hide_banner', '-nostats', '-xerror', '-i', str(video), '-vf', 'blackdetect=d=0.4:pix_th=0.08',
                  '-af', 'silencedetect=n=-45dB:d=1.2,ebur128=peak=true', '-f', 'null', '-'])
    log = decode.stderr
    chk('full_decode', decode.returncode == 0, 'clean' if decode.returncode == 0 else log[-600:])
    integrated = re.findall(r'I:\s+(-?[\d.]+) LUFS', log)
    I = float(integrated[-1]) if integrated else None
    tp = re.findall(r'Peak:\s+(-?[\d.]+) dBFS', log)
    tp = float(tp[-1]) if tp else None
    chk('loudness_-14_LUFS', I is not None and -16 <= I <= -12, f'I={I} LUFS')
    chk('true_peak', tp is not None and tp <= -0.5, f'{tp} dBTP')
    blacks = re.findall(r'black_start:([\d.]+) black_end:([\d.]+)', log)
    chk('no_black_frames', not blacks, blacks or 'none')
    sil = re.findall(r'silence_start: ([\d.]+)', log)
    chk('no_dead_air_over_1.2s', not sil, sil or 'none')
    quiet = silent_seconds(video)
    chk('one_second_audio_rms', not quiet, {'seconds_below_minus_45_dbfs': quiet})

    rec = json.loads(video.with_suffix('.receipt.json').read_text())
    narr_lines = (reel / 'narration.txt').read_text().strip().split('\n')
    title_ok, captions_ok, voice_ok = edition_render_evidence(rec, doc, narr_lines, evidence_hashes['narration_track'])
    chk('ten_story_title_and_order', title_ok, rec.get('opening_title'))
    chk('captions_equal_approved_script', captions_ok, 'Burned captions match each approved segment in order')
    track_duration = None
    if narration_track.is_file():
        with wave.open(str(narration_track)) as track:
            track_duration = track.getnframes() / track.getframerate()
    chk('exact_narration_master', voice_ok and track_duration is not None and abs(track_duration - dur) <= 0.08,
        {'narration_seconds': track_duration, 'video_seconds': dur})
    ok = qa_inputs['script_approved']
    chk('script_approval_matches', ok, 'hash-bound typed approval' if ok else 'missing or stale')
    chk('lip_sync_video_used', bool(rec.get('lip_sync')), rec.get('presenter_video'))
    no_img = [x['id'] for x in doc['stories'] if not any((reel / 'images' / f"{x['id']}.{e}").is_file() for e in ('png', 'jpg', 'jpeg', 'webp'))]
    no_motion = [x['id'] for x in doc['stories'] if not (reel / 'images' / f"{x['id']}.mp4").is_file()]
    photos_no_credit = [x['id'] for x in doc['stories'] if (x.get('image') or {}).get('kind') == 'photo' and not x['image'].get('credit')]
    chk('story_media', not (no_img or no_motion or photos_no_credit),
        {'missing_poster': no_img, 'missing_motion': no_motion, 'photo_without_credit': photos_no_credit})
    chk('story_verification', not errors, errors or 'Ten stories match the frozen window and two saved sources each')
    sync_ok, sync_detail = lip_sync_evidence(video, dur, policy['qa'])
    chk('mouth_audio_sync', sync_ok, sync_detail)

    # caption ↔ voice cross-check (local ASR, Hindi)
    asr = {'status': 'UNASSESSED', 'detail': 'faster-whisper not installed (pip install faster-whisper)'}
    try:
        if not (local_asr / 'model.bin').is_file():
            raise FileNotFoundError(local_asr)
        ids = ['intro', *(s['id'] for s in doc['stories']), 'outro']
        per = asr_segments(reel, local_asr, ids, narr_lines)
        low = [p for p in per if p['similarity'] < 0.75]
        asr = {'status': 'PASS' if not low else 'REVIEW', 'detail': {'model': f'faster-whisper {a.asr_model} (local, timing/consistency only)', 'segments': per,
               'note': 'Hindi ASR often writes numbers as digits; REVIEW means listen to those lines, not that captions are wrong.'}}
    except (ImportError, FileNotFoundError) as exc:
        asr['detail'] = f'Local Hindi ASR unavailable. Confirm the exact narration during listening review ({exc}).'
    checks['caption_voice_consistency'] = asr

    previous_human = prev.get('human', {}) if (prev.get('video_sha256') == video_hash
                                              and prev.get('evidence_sha256') == evidence_hashes) else {}
    report = {'video': str(video.relative_to(ROOT)), 'video_sha256': video_hash, 'duration_seconds': dur, 'checks': checks,
              'evidence_sha256': evidence_hashes, 'qa_inputs': qa_inputs,
              'human': {key: previous_human.get(key, 'unassessed') for key in HUMAN},
              'publication_authorized': policy['publication']['enabled']}
    report['overall'] = overall(report)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'overall': report['overall'], 'failed': [k for k, c in checks.items() if c['status'] == 'FAIL']}, ensure_ascii=False))

def overall(r):
    if any(c['status'] == 'FAIL' for c in r['checks'].values()) or 'fail' in r['human'].values(): return 'FAIL'
    if any(r['human'].get(key) != 'pass' for key in HUMAN):
        return 'AUTOMATED_PASS_HUMAN_REVIEW_PENDING'
    return 'PASS'

if __name__ == '__main__':
    main()
