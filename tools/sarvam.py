#!/usr/bin/env python3
"""Sarvam adapter and saved-playground-take importer.

Actions:
  configure            store the key privately (never overwrites)
  check                show config/credential presence (no value printed)
  synthesize           approved setup test only (--approved-test, presenter/voice-test-hi.txt)
  synthesize-bulletin  one WAV per narration line for reels/<date>, ONLY when
                       reels/<date>/script-approval.json matches the current narration.txt
                       and stories.json bytes (SHA-256). Matching existing audio is reused.
"""
import argparse, base64, getpass, hashlib, json, os, shutil, stat, urllib.error, urllib.request, wave
from pathlib import Path
from editorial import (STANDARD_OUTRO_DIR, STANDARD_OUTRO_TEXT, approval_matches, digest,
                       narration_lines, require_verified)
ROOT=Path(__file__).resolve().parents[1]
KEY=ROOT/'state/secrets/sarvam.key'
_voice = json.loads((ROOT / 'config/news-policy.json').read_text())['voice']
MODEL, SPEAKER, LANG, RATE = _voice['model'], _voice['speaker'], 'hi-IN', 24000
DEFAULT_PACE = _voice.get('pace', 1.0)
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args): raise RuntimeError('Credential-bearing redirects are forbidden')
def load_key():
    key=os.getenv('SARVAM_API_KEY')
    if key: return key
    if not KEY.is_file():raise SystemExit('SARVAM_KEY_REQUIRED: run tools/sarvam.py configure privately.')
    if stat.S_IMODE(KEY.stat().st_mode)!=0o600:raise SystemExit('Credential file must have permissions 600.')
    return KEY.read_text().strip()
def synth(text,out,key,pace=1.0,extra=None,speaker=SPEAKER):
    if not text or len(text)>2500:raise SystemExit('Text must contain 1–2500 characters.')
    payload={'text':text,'language_code':LANG,'model':MODEL,'speaker':speaker,'pace':pace,'speech_sample_rate':RATE}
    req=urllib.request.Request('https://api.sarvam.ai/text-to-speech',data=json.dumps(payload,ensure_ascii=False).encode(),headers={'Content-Type':'application/json','api-subscription-key':key})
    try:
        with urllib.request.build_opener(NoRedirect).open(req,timeout=90) as response:data=json.load(response)
    except urllib.error.HTTPError as e:raise SystemExit('Sarvam request failed: HTTP '+str(e.code)+'. No credentials or provider body logged.')
    audios=data.get('audios',[])
    if len(audios)!=1:raise SystemExit('Unexpected number of audio outputs.')
    audio=base64.b64decode(audios[0],validate=True)
    if audio[:4]!=b'RIFF' or audio[8:12]!=b'WAVE':raise SystemExit('Expected WAV audio.')
    out.parent.mkdir(parents=True,exist_ok=True)
    temp = out.with_suffix('.tmp.wav')
    temp.write_bytes(audio)
    validate_wav(temp)
    temp.replace(out)
    receipt={'provider':'sarvam','source':'api','model':MODEL,'speaker':speaker,'pace':pace,'request_id':data.get('request_id'),'text_sha256':hashlib.sha256(text.encode()).hexdigest(),'audio_sha256':hashlib.sha256(audio).hexdigest(),'characters':len(text),'human_listening':'unassessed','production_approved':False}
    if extra:receipt.update(extra)
    out.with_suffix('.receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    return data.get('request_id'),len(audio)
def validate_wav(path):
    with wave.open(str(path)) as wav:
        if (wav.getframerate() != RATE or wav.getnchannels() != 1
                or wav.getsampwidth() != 2 or wav.getnframes() == 0):
            raise SystemExit(f'{path} must be nonempty mono 24 kHz PCM WAV.')


def matching_audio(out, text_hash, pace):
    receipt = out.with_suffix('.receipt.json')
    if not out.is_file() or not receipt.is_file():
        return False
    try:
        record = json.loads(receipt.read_text())
    except (OSError, ValueError):
        return False
    if not isinstance(record, dict):
        return False
    expected = {'provider':'sarvam', 'model': MODEL, 'speaker': SPEAKER, 'pace': pace,
                'text_sha256': text_hash, 'audio_sha256': digest(out)}
    return all(record.get(key) == value for key, value in expected.items())


def reusable_outro(text, pace):
    if text != STANDARD_OUTRO_TEXT:
        return None
    path = ROOT / STANDARD_OUTRO_DIR / 'narration.wav'
    if not matching_audio(path, hashlib.sha256(text.encode()).hexdigest(), pace):
        return None
    receipt = json.loads(path.with_suffix('.receipt.json').read_text())
    if not receipt.get('production_approved'):
        return None
    validate_wav(path)
    return path


def bulletin(reel,pace,mode,take_dir=None):
    reel=reel.resolve()
    if not reel.is_relative_to(ROOT):raise SystemExit('Reel must be inside this news project.')
    doc = require_verified(reel)
    if not approval_matches(reel):
        raise SystemExit('Production speech requires a matching, verified script approval.')
    lines = narration_lines(doc)
    narration = reel / 'narration.txt'
    if narration.read_text().splitlines() != lines:
        raise SystemExit('Approved narration does not match the story document.')
    ids = ['intro', *(story['id'] for story in doc['stories']), 'outro']
    key, results, pending = None, [], []
    for index, (sid, text) in enumerate(zip(ids, lines)):
        out = reel / 'audio' / f'{index:02d}-{sid}.wav'
        text_hash = hashlib.sha256(text.encode()).hexdigest()
        if matching_audio(out, text_hash, pace):
            validate_wav(out)
            results.append({'segment':sid,'reused':True})
            continue
        source = take_dir / out.name if take_dir is not None else None
        shared = reusable_outro(text, pace) if sid == 'outro' and (source is None or not source.is_file()) else None
        if shared is not None:
            source = shared
        if source is not None:
            if source.resolve() == out.resolve():
                raise SystemExit('Keep playground downloads separate from the active audio directory.')
            if not source.is_file():
                raise SystemExit(f'Missing playground take: {source}')
            validate_wav(source)
        pending.append((sid, text, out, source, text_hash, shared is not None))
    missing = [item[2].name for item in pending if item[3] is None]
    if mode == 'verify-bulletin' and missing:
        raise SystemExit('Missing matching Sarvam audio: ' + ', '.join(missing)
                         + '. Use run --voice-dir PATH to import or explicitly select --voice-api.')
    if mode == 'synthesize-bulletin' and missing:
        key = load_key()
    if pending:
        from datetime import datetime
        archive = reel / 'history' / datetime.now().strftime('audio-%Y%m%d-%H%M%S-%f')
        (reel / 'audio').mkdir(exist_ok=True)
    for sid, text, out, source, text_hash, shared in pending:
        receipt = out.with_suffix('.receipt.json')
        for old in (out, receipt):
            if old.exists():
                archive.mkdir(parents=True, exist_ok=True)
                old.rename(archive / old.name)
        info = {'approval_narration_sha256': digest(narration), 'segment': sid, 'production_approved': True}
        if source is not None:
            shutil.copyfile(source, out)
            origin = json.loads(source.with_suffix('.receipt.json').read_text()) if shared else {}
            record = {**origin, **info, 'source':'shared-outro' if shared else 'playground-import', 'provider':'sarvam', 'model':MODEL,
                      'speaker':SPEAKER, 'pace':pace, 'text_sha256':text_hash,
                      'audio_sha256':digest(out), 'characters':len(text), 'human_listening':'unassessed'}
            receipt.write_text(json.dumps(record,indent=2)+'\n')
            results.append({'segment':sid, 'reused':True, 'source':'shared-outro'} if shared
                           else {'segment':sid, 'imported':True})
        else:
            request_id, size = synth(text, out, key, pace, info)
            results.append({'segment':sid,'request_id':request_id,'bytes':size})
    print(json.dumps(results,indent=2))
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('action',choices=['configure','check','synthesize','synthesize-bulletin','import-playground','verify-bulletin'])
    ap.add_argument('--text-file',type=Path)
    ap.add_argument('--output',type=Path)
    ap.add_argument('--approved-test',action='store_true')
    ap.add_argument('--reel',type=Path)
    ap.add_argument('--pace',type=float,default=DEFAULT_PACE)
    ap.add_argument('--take-dir',type=Path)
    a=ap.parse_args()
    if a.action=='configure':
        if KEY.exists():raise SystemExit('Credential exists; refusing to overwrite it.')
        key=getpass.getpass('Paste Sarvam API key (hidden): ').strip()
        if not key or any(c.isspace() for c in key):raise SystemExit('Invalid key format.')
        KEY.parent.mkdir(parents=True,exist_ok=True,mode=0o700);KEY.parent.chmod(0o700)
        fd=os.open(KEY,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:f.write(key+'\n')
        print('Saved private Sarvam credential. Value hidden.');return
    if a.action=='check':
        print(json.dumps({'provider':'sarvam','model':MODEL,'speaker':SPEAKER,'pace':DEFAULT_PACE,'credential_present':bool(os.getenv('SARVAM_API_KEY')) or KEY.is_file(),'private_file':KEY.is_file() and stat.S_IMODE(KEY.stat().st_mode)==0o600}));return
    if a.action in {'synthesize-bulletin','import-playground','verify-bulletin'}:
        if not a.reel:ap.error('--reel required')
        if a.action == 'import-playground' and not a.take_dir:ap.error('--take-dir required')
        if a.action != 'import-playground' and a.take_dir:ap.error('--take-dir applies only to import-playground')
        if not 0.8<=a.pace<=1.3:raise SystemExit('Pace must be between 0.8 and 1.3.')
        return bulletin(a.reel,a.pace,a.action,a.take_dir)
    if not a.text_file or not a.output:ap.error('--text-file and --output required')
    out=a.output.resolve()
    if not out.is_relative_to(ROOT):raise SystemExit('Output must remain in this news project.')
    if out.exists():raise SystemExit('Output exists; matching audio must be reused.')
    if not a.approved_test:raise SystemExit('Production speech uses synthesize-bulletin with a hash-bound script approval.')
    if a.text_file.resolve()!=ROOT/'presenter/voice-test-hi.txt':raise SystemExit('Only the approved setup-test path is allowed.')
    rid,n=synth(a.text_file.read_text().strip(),out,load_key(),DEFAULT_PACE)
    print(json.dumps({'saved':str(out),'request_id':rid,'bytes':n}))
if __name__=='__main__':main()
