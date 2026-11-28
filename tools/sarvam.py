#!/usr/bin/env python3
"""Sarvam Chandrika adapter. Credentials are never logged or sent to an LLM.

Actions:
  configure            store the key privately (never overwrites)
  check                show config/credential presence (no value printed)
  synthesize           approved setup test only (--approved-test, presenter/voice-test-hi.txt)
  synthesize-bulletin  one WAV per narration line for reels/<date>, ONLY when
                       reels/<date>/script-approval.json matches the current narration.txt
                       and stories.json bytes (SHA-256). Matching existing audio is reused.
"""
import argparse, base64, getpass, hashlib, json, os, stat, sys, urllib.error, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
KEY=ROOT/'state/secrets/sarvam.key'
_voice=json.loads((ROOT/'config/news-policy.json').read_text())['voice']
MODEL,SPEAKER,LANG,RATE=_voice['model'],_voice['speaker'],'hi-IN',24000
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args): raise RuntimeError('Credential-bearing redirects are forbidden')
def load_key():
    key=os.getenv('SARVAM_API_KEY')
    if key: return key
    if not KEY.is_file():raise SystemExit('SARVAM_KEY_REQUIRED: run tools/sarvam.py configure privately.')
    if stat.S_IMODE(KEY.stat().st_mode)!=0o600:raise SystemExit('Credential file must have permissions 600.')
    return KEY.read_text().strip()
def synth(text,out,key,pace=1.0,extra=None):
    if not text or len(text)>2500:raise SystemExit('Text must contain 1–2500 characters.')
    payload={'text':text,'language_code':LANG,'model':MODEL,'speaker':SPEAKER,'pace':pace,'speech_sample_rate':RATE}
    req=urllib.request.Request('https://api.sarvam.ai/text-to-speech',data=json.dumps(payload,ensure_ascii=False).encode(),headers={'Content-Type':'application/json','api-subscription-key':key})
    try:
        with urllib.request.build_opener(NoRedirect).open(req,timeout=90) as response:data=json.load(response)
    except urllib.error.HTTPError as e:raise SystemExit('Sarvam request failed: HTTP '+str(e.code)+'. No credentials or provider body logged.')
    audios=data.get('audios',[])
    if len(audios)!=1:raise SystemExit('Unexpected number of audio outputs.')
    audio=base64.b64decode(audios[0],validate=True)
    if audio[:4]!=b'RIFF' or audio[8:12]!=b'WAVE':raise SystemExit('Expected WAV audio.')
    out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(audio)
    receipt={'provider':'sarvam','model':MODEL,'speaker':SPEAKER,'pace':pace,'request_id':data.get('request_id'),'text_sha256':hashlib.sha256(text.encode()).hexdigest(),'audio_sha256':hashlib.sha256(audio).hexdigest(),'characters':len(text),'human_listening':'unassessed','production_approved':False}
    if extra:receipt.update(extra)
    out.with_suffix('.receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    return data.get('request_id'),len(audio)
def bulletin(reel,pace):
    reel=reel.resolve()
    if not reel.is_relative_to(ROOT):raise SystemExit('Reel must be inside this news project.')
    appr=reel/'script-approval.json'
    if not appr.is_file():raise SystemExit('Production speech requires reels/<date>/script-approval.json (tools/approve_script.py, typed by the user).')
    rec=json.loads(appr.read_text())
    narr=(reel/'narration.txt').read_bytes();stories=(reel/'stories.json').read_bytes()
    if rec.get('narration_sha256')!=hashlib.sha256(narr).hexdigest() or rec.get('stories_sha256')!=hashlib.sha256(stories).hexdigest():
        raise SystemExit('Script changed after approval; approval no longer valid.')
    doc=json.loads(stories);lines=narr.decode().strip().split('\n')
    ids=['intro']+[s['id'] for s in doc['stories']]+['outro']
    if len(lines)!=len(ids):raise SystemExit('narration.txt line count does not match stories.json.')
    key=None;results=[]
    for i,(sid,text) in enumerate(zip(ids,lines)):
        out=reel/'audio'/f'{i:02d}-{sid}.wav';h=hashlib.sha256(text.encode()).hexdigest()
        r=out.with_suffix('.receipt.json')
        if out.is_file() and r.is_file() and json.loads(r.read_text()).get('text_sha256')==h and json.loads(r.read_text()).get('pace')==pace:
            results.append({'segment':sid,'reused':True});continue
        if out.exists():raise SystemExit(f'{out} exists but does not match the approved text/pace; move it aside yourself.')
        key=key or load_key()
        rid,n=synth(text,out,key,pace,{'approval_narration_sha256':rec['narration_sha256'],'segment':sid,'production_approved':True})
        results.append({'segment':sid,'request_id':rid,'bytes':n})
    print(json.dumps(results,indent=2))
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('action',choices=['configure','check','synthesize','synthesize-bulletin'])
    ap.add_argument('--text-file',type=Path)
    ap.add_argument('--output',type=Path)
    ap.add_argument('--approved-test',action='store_true')
    ap.add_argument('--reel',type=Path)
    ap.add_argument('--pace',type=float,default=1.0)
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
        print(json.dumps({'provider':'sarvam','model':MODEL,'speaker':SPEAKER,'credential_present':bool(os.getenv('SARVAM_API_KEY')) or KEY.is_file(),'private_file':KEY.is_file() and stat.S_IMODE(KEY.stat().st_mode)==0o600,'live_api_tested':(ROOT/'presenter/previews/chandrika-test.receipt.json').is_file()}));return
    if a.action=='synthesize-bulletin':
        if not a.reel:ap.error('--reel required')
        if not 0.8<=a.pace<=1.3:raise SystemExit('Pace must be between 0.8 and 1.3.')
        return bulletin(a.reel,a.pace)
    if not a.text_file or not a.output:ap.error('--text-file and --output required')
    out=a.output.resolve()
    if not out.is_relative_to(ROOT):raise SystemExit('Output must remain in this news project.')
    if out.exists():raise SystemExit('Output exists; matching audio must be reused.')
    if not a.approved_test:raise SystemExit('Production speech uses synthesize-bulletin with a hash-bound script approval.')
    if a.text_file.resolve()!=ROOT/'presenter/voice-test-hi.txt':raise SystemExit('Only the approved setup-test path is allowed.')
    rid,n=synth(a.text_file.read_text().strip(),out,load_key())
    print(json.dumps({'saved':str(out),'request_id':rid,'bytes':n}))
if __name__=='__main__':main()
