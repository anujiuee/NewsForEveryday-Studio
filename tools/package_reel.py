#!/usr/bin/env python3
"""Package a QA'd bulletin for upload (does NOT upload). Writes into reels/<date>/package/:
  video_master.mp4, thumbnail.jpg, subtitles.srt (approved script, rendered timing),
  youtube_title_description.txt, instagram_caption.txt, production_manifest.json
Every description lists sources and carries the AI-presenter disclosure. Artifact list follows the
TechForEveryday delivery pattern (copied idea, independent code).

  python3 tools/package_reel.py reels/<date>
"""
import argparse, hashlib, json, shutil, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
HINDI_MONTHS = ['जनवरी','फ़रवरी','मार्च','अप्रैल','मई','जून','जुलाई','अगस्त','सितंबर','अक्टूबर','नवंबर','दिसंबर']
DISCLOSURE = 'यह बुलेटिन AI प्रस्तुतकर्ता द्वारा पढ़ा गया है; खबरें स्रोतों से जाँची गई हैं। (AI-generated presenter)'

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def stamp(t):
    ms = int(round(t * 1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('reel', type=Path); ap.add_argument('--video', default='render/final.mp4')
    ap.add_argument('--allow-pending-human', action='store_true', help='package for your review before human QA is recorded')
    a = ap.parse_args()
    reel = a.reel.resolve(); video = reel / a.video
    qa = json.loads(video.with_name(video.stem + '.qa.json').read_text())
    if qa['video_sha256'] != sha(video): raise SystemExit('Video changed after QA; rerun QA.')
    if qa['overall'] == 'FAIL': raise SystemExit('QA failed; fix before packaging.')
    if qa['overall'] != 'PASS' and not a.allow_pending_human: raise SystemExit('Human QA pending; use --allow-pending-human for a review package.')
    doc = json.loads((reel / 'stories.json').read_text()); rec = json.loads(video.with_suffix('.receipt.json').read_text())
    out = reel / 'package'; out.mkdir(exist_ok=True)
    y, m, d = map(int, doc['bulletin_date'].split('-')); date_hi = f'{d} {HINDI_MONTHS[m-1]} {y}'

    shutil.copy(video, out / 'video_master.mp4')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', '0.9', '-i', str(video), '-frames:v', '1', '-q:v', '2', str(out / 'thumbnail.jpg')], check=True)
    srt = [f"{i+1}\n{stamp(c['start'])} --> {stamp(c['start'] + c['dur'])}\n{c['text']}" for i, c in enumerate(rec['caption_timeline'])]
    (out / 'subtitles.srt').write_text('\n\n'.join(srt) + '\n')

    lines = [f"{i}. {s['headline']}" for i, s in enumerate(doc['stories'], 1)]
    src = []
    for i, s in enumerate(doc['stories'], 1):
        for so in s['sources'][:2]: src.append(f"{i}. {so['name']}: {so['url']}")
    title = f"आज की टॉप 10 खबरें | {date_hi} | News for Everyday"
    yt = (f"{title}\n\n" + f"पिछले 24 घंटों की 10 ज़रूरी खबरें, आसान हिंदी में।\n\n" + '\n'.join(lines) +
          "\n\nस्रोत:\n" + '\n'.join(src) + f"\n\n{DISCLOSURE}\n\n#HindiNews #TopNews #NewsForEveryday #Shorts")
    ig = (f"आज की टॉप 10 खबरें • {date_hi} 📰\n\n" + '\n'.join(lines) + f"\n\nस्रोत विवरण: YouTube विवरण / bio लिंक\n{DISCLOSURE}\n\n"
          "#HindiNews #India #TopNews #NewsForEveryday #ReelsIndia")
    (out / 'youtube_title_description.txt').write_text(yt + '\n'); (out / 'instagram_caption.txt').write_text(ig + '\n')
    files = ['video_master.mp4', 'thumbnail.jpg', 'subtitles.srt', 'youtube_title_description.txt', 'instagram_caption.txt']
    manifest = {'bulletin_date': doc['bulletin_date'], 'window': doc['window'], 'assets': {f: sha(out / f) for f in files},
                'qa_overall': qa['overall'], 'qa_report': str(video.with_name(video.stem + '.qa.json').relative_to(ROOT)),
                'script_approval': json.loads((reel / 'script-approval.json').read_text()),
                'ai_disclosure': {'description': True, 'youtube_synthetic_content_setting': 'tick at upload (required)', 'instagram_ai_label': 'add at upload'},
                'publication': 'NOT AUTHORIZED — upload only after your explicit go-ahead'}
    (out / 'production_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'package': str(out.relative_to(ROOT)), 'files': files + ['production_manifest.json'], 'qa': qa['overall']}, ensure_ascii=False))

if __name__ == '__main__':
    main()
