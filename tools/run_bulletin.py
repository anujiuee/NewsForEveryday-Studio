#!/usr/bin/env python3
"""Initialize, validate or render a dated News for Everyday bulletin."""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import math
import subprocess
import sys
import wave
from pathlib import Path

from editorial import (EDITION_DIRS, IST, STANDARD_OUTRO_DIR, STANDARD_OUTRO_TEXT, TRANSITION_SECONDS, approval_matches, approved_presenter, bulletin_seconds,
                       digest, narration_lines, read_document, require_bulletin_duration, require_verified, validate_edition)
from sarvam import matching_audio, reusable_outro, validate_wav

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
FACE = ROOT / 'tools/face/run.sh'


def write_json(path, value):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    tmp.replace(path)


def edition_date(value):
    try:
        date = dt.date.fromisoformat(value)
        if value == date.isoformat():
            return value
    except ValueError:
        pass
    raise argparse.ArgumentTypeError('Expected YYYY-MM-DD')


def reel_dir(day):
    path = ROOT / 'reels' / day
    if path.resolve() != path:
        raise SystemExit('Edition directory must not be a symlink.')
    return path


def cmd_new(args):
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    today = now.astimezone(IST).date().isoformat()
    if args.date != today:
        raise SystemExit(f'New editions use today in IST ({today}).')
    reel = reel_dir(today)
    try:
        reel.mkdir(parents=True)
    except FileExistsError:
        raise SystemExit(f'{reel} already exists. Continue that edition to preserve its cutoff.')
    for directory in EDITION_DIRS:
        (reel / directory).mkdir(parents=True)
    start = now - dt.timedelta(hours=24)
    window = {'start_utc': start.isoformat(), 'end_utc': now.isoformat(),
              'start_ist': start.astimezone(IST).isoformat(), 'end_ist': now.astimezone(IST).isoformat()}
    write_json(reel / 'research/window.json', window)
    document = {'bulletin_date': today, 'window': window, 'status': 'RESEARCH',
                'intro': {'narration': 'नमस्कार! पिछले चौबीस घंटों की दस बड़ी खबरें।'},
                'stories': [], 'outro': {'narration': STANDARD_OUTRO_TEXT}}
    write_json(reel / 'stories.json', document)
    print(f'{reel}\nFrozen window (IST) {window["start_ist"]} to {window["end_ist"]}')


def prepare_script(reel):
    doc = require_verified(reel)
    new_text = '\n'.join(narration_lines(doc)) + '\n'
    path = reel / 'narration.txt'
    if not path.is_file() or new_text != path.read_text():
        tmp = path.with_suffix('.txt.tmp')
        tmp.write_text(new_text)
        tmp.replace(path)
    return doc


def execute(*command):
    print('  $', ' '.join(map(str, command)), flush=True)
    subprocess.run([str(part) for part in command], cwd=ROOT, check=True)


def stage_inputs(paths, options=None):
    return {'files': {str(path.relative_to(ROOT)): digest(path) for path in paths},
            'options': options or {}}


def checkpoint(reel, name, inputs, outputs, action, *, replace_dir=None):
    state_dir = reel / '.checkpoints'
    state_dir.mkdir(exist_ok=True)
    receipt = state_dir / f'{name}.json'
    previous = json.loads(receipt.read_text()) if receipt.is_file() else {}
    if previous.get('inputs') == inputs and all(path.is_file() for path in outputs):
        current = {str(path.relative_to(reel)): digest(path) for path in outputs}
        if current == previous.get('outputs'):
            print(f'  reused {name}', flush=True)
            return
    # Preserve both interrupted attempts and outputs from earlier approvals.
    old = [path for path in outputs if path.exists()]
    if replace_dir is not None and replace_dir.exists():
        old = [replace_dir]
    if old:
        archive = reel / 'history' / dt.datetime.now(IST).strftime('%Y%m%d-%H%M%S-%f')
        for path in old:
            destination = archive / path.relative_to(reel)
            destination.parent.mkdir(parents=True, exist_ok=True)
            path.rename(destination)
    action()
    write_json(receipt, {'inputs': inputs,
                         'outputs': {str(path.relative_to(reel)): digest(path) for path in outputs}})


def visual_inputs(reel, stories):
    files, missing = [], []
    for story in stories:
        sid = story['id']
        still = next((reel / 'images' / f'{sid}.{ext}' for ext in ('png', 'jpg', 'jpeg', 'webp')
                      if (reel / 'images' / f'{sid}.{ext}').is_file()), None)
        clip = reel / 'images' / f'{sid}.mp4'
        if not still or not clip.is_file():
            missing.append(sid)
        else:
            files.extend((still, clip))
    if missing:
        raise SystemExit('Add a matching poster and moving story clip for: ' + ', '.join(missing))
    return files


def prepare_audio(args, reel, doc, policy):
    if not approval_matches(reel):
        raise SystemExit(f'Script approval needed. Review narration.txt and run tools/approve_script.py {reel}.')
    if args.voice_dir:
        execute(PY, 'tools/sarvam.py', 'import-playground', '--reel', reel, '--pace', policy['voice']['pace'],
                '--take-dir', args.voice_dir.resolve())
    elif args.voice_api:
        execute(PY, 'tools/sarvam.py', 'synthesize-bulletin', '--reel', reel, '--pace', policy['voice']['pace'])
    execute(PY, 'tools/sarvam.py', 'verify-bulletin', '--reel', reel, '--pace', policy['voice']['pace'])
    ids = ['intro', *(story['id'] for story in doc['stories']), 'outro']
    segments = [reel / 'audio' / f'{index:02d}-{sid}.wav' for index, sid in enumerate(ids)]
    seconds, usage = [], {}
    for segment in segments:
        with wave.open(str(segment)) as wav:
            seconds.append(wav.getnframes() / wav.getframerate())
        info = json.loads(segment.with_suffix('.receipt.json').read_text())
        source = info.get('source', 'unknown')
        entry = usage.setdefault(source, {'takes': 0, 'characters': 0})
        entry['takes'] += 1
        entry['characters'] += info.get('characters', 0)
    write_json(reel / 'audio/usage.json', {'approved_active_takes': usage,
               'note': 'Counts active takes, excluding discarded attempts. This is not a bill or token total.'})
    duration = bulletin_seconds(seconds)
    require_bulletin_duration(duration, policy['video'], 'Approved narration with transitions', narration=True)

    renderer = ROOT / 'tools/render_reel.py'
    track = reel / 'audio/narration-track.wav'
    checkpoint(reel, 'narration', stage_inputs([*segments, renderer], {'gap': TRANSITION_SECONDS}), [track, track.with_suffix('.json')],
               lambda: execute(PY, renderer, reel, '--narration-track'))
    return track, segments, seconds, duration


def preflight(reel, doc):
    policy = json.loads((ROOT / 'config/news-policy.json').read_text())
    errors = validate_edition(reel, doc)
    editorial_ok = not errors
    if editorial_ok:
        layout = subprocess.run([str(PY), str(ROOT / 'tools/render_reel.py'), str(reel),
                                 '--presenter-framing', 'below-waist', '--check-layout'],
                                capture_output=True, text=True)
        if layout.returncode:
            errors.append(layout.stderr.strip() or layout.stdout.strip() or 'Layout check failed.')
        try:
            visual_inputs(reel, doc['stories'])
        except SystemExit as exc:
            errors.append(str(exc))
    pace = policy['voice']['pace']
    audio, seconds = {}, []
    if editorial_ok:
        ids = ['intro', *(story['id'] for story in doc['stories']), 'outro']
        for index, (sid, line) in enumerate(zip(ids, narration_lines(doc), strict=True)):
            wav = reel / 'audio' / f'{index:02d}-{sid}.wav'
            if matching_audio(wav, hashlib.sha256(line.encode()).hexdigest(), pace):
                audio[sid] = 'saved'
            elif sid == 'outro' and (shared := reusable_outro(line, pace)):
                wav = shared
                audio[sid] = 'shared'
            else:
                audio[sid] = 'needs take'
                continue
            try:
                validate_wav(wav)
                with wave.open(str(wav)) as clip:
                    seconds.append(clip.getnframes() / clip.getframerate())
            except (SystemExit, OSError, EOFError, wave.Error) as exc:
                audio[sid] = 'invalid take'
                errors.append(str(exc))
    duration = round(bulletin_seconds(seconds), 3) if editorial_ok and len(seconds) == len(audio) else None
    if duration is not None:
        try:
            require_bulletin_duration(duration, policy['video'], 'Narration with transitions', narration=True)
        except SystemExit as exc:
            errors.append(str(exc))
    approved = approval_matches(reel)
    ready = approved and not errors and duration is not None
    print(json.dumps({'inputs_ready': ready, 'script_approved': approved,
                      'narration_with_transitions_seconds': duration, 'issues': errors,
                      'audio': audio}, ensure_ascii=False, indent=2))


def calibration_options(track, portrait, preset, settings, intro_seconds, duration, *, at=None, shift=None):
    identity = {'narration_sha256': digest(track), 'portrait_sha256': digest(portrait)}
    prior = settings if settings.get('identity') == identity else {}
    preview_seconds = preset['calibration_seconds']
    start = at if at is not None else prior.get('start', max(0.0, min(intro_seconds - 1.25, duration - preview_seconds)))
    if not math.isfinite(start) or not 0 <= start <= duration - 4:
        raise SystemExit('Choose a preview start that leaves at least four seconds of actual narration.')
    start = round(start * 25) / 25
    if start > duration - 4:
        start = math.floor((duration - 4) * 25) / 25
    selected_shift = shift if shift is not None else prior.get('shift_frames', preset['conditioning_shift_frames'])
    return {'identity': identity, 'start': start,
            'seconds': min(preview_seconds, math.floor((duration - start) * 25 + 1e-6) / 25),
            'shift_frames': selected_shift}


def calibrate(args, reel, policy, portrait, track, intro_seconds, duration):
    root = reel / 'lipsync/calibration'
    root.mkdir(exist_ok=True)
    settings_path = root / 'settings.json'
    old = json.loads(settings_path.read_text()) if settings_path.is_file() else {}
    config = calibration_options(track, portrait, policy['lip_sync'], old, intro_seconds, duration,
                                 at=getattr(args, 'at', None), shift=getattr(args, 'shift', None))
    motion = root / 'motion'
    motion_tool = ROOT / 'tools/face/make_natural_motion.py'
    tracking_tool = ROOT / 'tools/face/track_motion.py'
    muse = ROOT / 'tools/face/lipsync_muse.py'
    audit = ROOT / 'tools/face/audit_sync.py'
    start, seconds, shift = config['start'], config['seconds'], config['shift_frames']

    crop = policy.get('presenter', {}).get('motion_crop')
    crop_args = ['--crop', crop] if crop else []

    def create_motion():
        execute('bash', FACE, motion_tool, portrait, track, motion, '--start', start, '--seconds', seconds, *crop_args)
        execute('bash', FACE, tracking_tool, motion)

    checkpoint(reel, 'calibration-motion', stage_inputs([track, portrait, motion_tool, tracking_tool],
               {'start': start, 'seconds': seconds, 'crop': crop}), [motion / 'loop.json', motion / 'faces.npz'],
               create_motion, replace_dir=motion)
    clip = root / 'hindi-preview.mp4'
    checkpoint(reel, 'calibration-video', stage_inputs([track, muse, motion / 'loop.json', motion / 'faces.npz'],
               {'shift_frames': shift}), [clip, clip.with_suffix('.json')],
               lambda: execute('bash', FACE, muse, motion, track, clip, '--conditioning-shift-frames', shift))
    render_info = json.loads(clip.with_suffix('.json').read_text())
    sync = clip.with_suffix('.sync.json')
    checkpoint(reel, 'calibration-sync', stage_inputs([clip, audit]), [sync],
               lambda: execute('bash', FACE, audit, clip, sync, '--starts', 0, '--seconds', render_info['frames'] / 25))
    window = json.loads(sync.read_text())['windows'][0]
    limits = policy['qa']
    metrics_pass = (abs(window['offset_ms']) <= limits['lip_sync_max_local_offset_ms']
                    and window['confidence'] >= limits['lip_sync_min_confidence'])
    preview_hash = digest(clip)
    same_preview = old.get('preview_sha256') == preview_hash and all(old.get(key) == value for key, value in config.items())
    human_reviewed = same_preview and old.get('human_reviewed') is True
    settings = {**config, 'offset_ms': window['offset_ms'], 'confidence': window['confidence'],
                'automatic_check_passed': metrics_pass, 'preview_sha256': preview_hash,
                'human_reviewed': human_reviewed}
    write_json(settings_path, settings)
    print(f'Hindi lip-sync preview: {clip}. Check closures, fast words and restarts against the actual voice.')
    if not metrics_pass:
        raise SystemExit('Short sync check failed. Try an alternate speech passage with calibrate --at, '
                         'or test a one-frame timing adjustment with calibrate --shift.')
    if getattr(args, 'reviewed', False) and not human_reviewed:
        if not same_preview:
            raise SystemExit('The preview changed. Watch this file with sound before recording its review.')
        if not sys.stdin.isatty():
            raise SystemExit('Record the exact preview review in an interactive terminal.')
        if input('Type REVIEWED after watching this preview at normal speed with sound: ').strip() != 'REVIEWED':
            raise SystemExit('Preview review is still pending.')
        write_json(settings_path, {**settings, 'human_reviewed': True})
        human_reviewed = True
    return shift, human_reviewed


def render_edition(args, reel, doc):
    policy = json.loads((ROOT / 'config/news-policy.json').read_text())
    portrait = approved_presenter(ROOT, policy['presenter']['portrait'])
    execute(PY, 'tools/render_reel.py', reel, '--presenter-framing', 'below-waist', '--check-layout')
    preview_only = args.command == 'calibrate'
    if not preview_only:
        visuals = visual_inputs(reel, doc['stories'])
    track, segments, segment_seconds, duration = prepare_audio(args, reel, doc, policy)
    shift, preview_reviewed = calibrate(args, reel, policy, portrait, track, segment_seconds[0], duration)
    if preview_only:
        return
    if policy['lip_sync']['preview_approval_required'] and not preview_reviewed:
        raise SystemExit(f'Watch the current preview, then run tools/run_bulletin.py calibrate {reel.name} --reviewed.')
    renderer = ROOT / 'tools/render_reel.py'
    motion = reel / 'lipsync/motion'
    motion_tool = ROOT / 'tools/face/make_natural_motion.py'
    tracking_tool = ROOT / 'tools/face/track_motion.py'

    crop = policy['presenter'].get('motion_crop')
    crop_args = ['--crop', crop] if crop else []

    def create_motion():
        execute('bash', FACE, motion_tool, portrait, track, motion, *crop_args)
        execute('bash', FACE, tracking_tool, motion)

    checkpoint(reel, 'motion', stage_inputs([track, portrait, motion_tool, tracking_tool], {'crop': crop}),
               [motion / 'loop.json', motion / 'faces.npz'], create_motion, replace_dir=motion)
    motion_info = json.loads((motion / 'loop.json').read_text())
    if len(list((motion / 'frames').glob('*.png'))) != motion_info['frames']:
        raise SystemExit('Presenter motion frame count changed. Move this edition’s lipsync/motion aside, then resume.')
    lip = reel / 'lipsync/presenter.mp4'
    muse = ROOT / 'tools/face/lipsync_muse.py'
    lip_inputs = stage_inputs([track, portrait, motion / 'loop.json', motion / 'faces.npz', muse], {'shift_frames': shift})
    checkpoint(reel, 'musetalk', lip_inputs, [lip, lip.with_suffix('.json')],
               lambda: execute('bash', FACE, muse, motion, track, lip, '--conditioning-shift-frames', shift))

    final = reel / 'render/final.mp4'
    brand = ROOT / 'branding/previews/profile-globe-mic-news-v2.png'
    sfx = [ROOT / policy['audio'][name] for name in ('sfx_transition', 'sfx_opener', 'sfx')]
    render_assets = [path for path in [brand, ROOT / STANDARD_OUTRO_DIR / 'card.png',
                     *sfx, *sorted((ROOT / 'assets/fonts').glob('*.ttf'))] if path.is_file()]
    final_inputs = stage_inputs([renderer, reel / 'stories.json', track, *segments, *visuals, *render_assets,
                                 portrait, lip, lip.with_suffix('.json')],
                               {'framing': 'below-waist', 'crop': policy['presenter']['reel_crop'],
                                'crf': policy['video']['master_crf'], 'audio_kbps': policy['audio']['master_kbps'],
                                'minimum_duration_seconds': policy['video']['minimum_duration_seconds'],
                                'maximum_duration_seconds_exclusive': policy['video']['maximum_duration_seconds_exclusive']})
    reel_crop = policy['presenter'].get('reel_crop')
    crop_args = ['--presenter-crop', reel_crop] if reel_crop else []
    checkpoint(reel, 'render', final_inputs, [final, final.with_suffix('.receipt.json')],
               lambda: execute(PY, renderer, reel, '--portrait', portrait, '--presenter-video', lip,
                               '--presenter-framing', 'below-waist', *crop_args))
    probe = json.loads(final.with_suffix('.receipt.json').read_text())
    audit = ROOT / 'tools/face/audit_sync.py'
    sync = final.with_suffix('.sync.json')
    checkpoint(reel, 'sync', stage_inputs([final, audit]), [sync],
               lambda: execute('bash', FACE, audit, final, sync, '--starts', 0, '--seconds',
                               min(probe['duration_s'], duration), '--face-region', '0,1064,1080,856', '--local-windows'))
    execute(PY, 'tools/qa_reel.py', reel, '--reuse')
    report = json.loads(final.with_suffix('.qa.json').read_text())
    if report['overall'] == 'FAIL':
        failed = [key for key, value in report['checks'].items() if value['status'] == 'FAIL']
        raise SystemExit('QA failed: ' + ', '.join(failed))
    execute(PY, 'tools/package_reel.py', reel, '--allow-pending-human')
    execute(PY, 'tools/platform_proofs.py', reel)
    print(f'Local review copy: {final}. Check mouth shapes against the Hindi voice on your phone before sign-off.')


def main():
    today = dt.datetime.now(IST).date().isoformat()
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    discovery = commands.add_parser('discover', help='Run the router-assisted lead collector')
    discovery.add_argument('date', nargs='?', type=edition_date)
    for name in ('new', 'validate', 'status', 'preflight', 'calibrate', 'run'):
        sub = commands.add_parser(name)
        sub.add_argument('date', nargs='?', default=today, type=edition_date)
        if name in ('calibrate', 'run'):
            voice = sub.add_mutually_exclusive_group()
            voice.add_argument('--voice-api', action='store_true', help='Explicitly use the configured Sarvam API for missing clips')
            voice.add_argument('--voice-dir', type=Path, help='Import numbered WAVs from the Sarvam playground')
        if name == 'run':
            sub.add_argument('--lipsync', choices=['musetalk'], default='musetalk')
        if name == 'calibrate':
            sub.add_argument('--at', type=float, help='Start in seconds from the beginning of the narration')
            sub.add_argument('--shift', type=int, choices=range(-3, 4), help='Try a conditioning shift in 25 fps frames')
            sub.add_argument('--reviewed', action='store_true', help='Record a review of the existing preview after watching it with sound')
    args = parser.parse_args()
    if args.command == 'discover':
        return execute(PY, 'tools/news_discovery.py', '--max-bulletins', '6')
    if args.command == 'new':
        return cmd_new(args)
    reel = reel_dir(args.date)
    if not (reel / 'stories.json').is_file():
        raise SystemExit(f'No edition at {reel}. Initialize today with run_bulletin.py new.')
    if args.command == 'preflight':
        return preflight(reel, read_document(reel))
    if args.command == 'status':
        doc = read_document(reel)
        print(json.dumps({'directory': str(reel), 'window': doc.get('window'), 'story_count': len(doc.get('stories', [])),
                          'errors': validate_edition(reel, doc), 'script_approved': approval_matches(reel),
                          'checkpoints': sorted(p.stem for p in (reel / '.checkpoints').glob('*.json'))}, ensure_ascii=False, indent=2))
        return
    with (reel / '.run.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('An edition command is already running for this date.') from None
        doc = prepare_script(reel)
        if args.command == 'validate':
            print(f'Validated {len(doc["stories"])} stories and wrote {reel / "narration.txt"}.')
            return
        render_edition(args, reel, doc)


if __name__ == '__main__':
    main()
