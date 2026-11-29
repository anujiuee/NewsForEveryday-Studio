#!/usr/bin/env python3
"""Package a QA'd bulletin for upload (does NOT upload). Writes into reels/<date>/package/:
  video_master.mp4, subtitles.srt (approved script, rendered timing),
  youtube_title_description.txt, instagram_caption.txt, production_manifest.json
Descriptions focus on the stories and their sources. Artifact list follows the
TechForEveryday delivery pattern (copied idea, independent code).

  python3 tools/package_reel.py reels/<date>
"""
import argparse, json, shutil
from pathlib import Path
from editorial import approval_matches, digest as sha, duration_in_range, require_verified, top_news_badge, top_news_title
ROOT = Path(__file__).resolve().parents[1]
HINDI_MONTHS = ['जनवरी','फ़रवरी','मार्च','अप्रैल','मई','जून','जुलाई','अगस्त','सितंबर','अक्टूबर','नवंबर','दिसंबर']
SOURCE_NOTE = 'खबरें स्रोतों से जाँची गई हैं।'

def stamp(t):
    ms = int(round(t * 1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('reel', type=Path); ap.add_argument('--video', default='render/final.mp4')
    ap.add_argument('--allow-pending-human', action='store_true', help='package for your review before human QA is recorded')
    ap.add_argument('--thumbnail', type=Path, help='attach an already reviewed JPEG thumbnail from this edition')
    a = ap.parse_args()
    reel = a.reel.resolve(); video = (reel / a.video).resolve()
    if not reel.is_relative_to(ROOT / 'reels') or not video.is_relative_to(reel):
        raise SystemExit('Video must be inside its edition.')
    doc = require_verified(reel)
    if not approval_matches(reel):
        raise SystemExit('Script approval is missing or stale.')
    qa = json.loads(video.with_name(video.stem + '.qa.json').read_text())
    if qa['video_sha256'] != sha(video): raise SystemExit('Video changed after QA; rerun QA.')
    video_policy = json.loads((ROOT / 'config/news-policy.json').read_text())['video']
    if not duration_in_range(qa.get('duration_seconds'), video_policy):
        raise SystemExit('Packaging requires QA with a measured runtime in the current daily Top 10 range.')
    evidence = qa.get('evidence_sha256', {})
    if any(not path.is_file() or evidence.get(key) != sha(path) for key, path in (
            ('stories', reel / 'stories.json'), ('narration', reel / 'narration.txt'),
            ('narration_track', reel / 'audio/narration-track.wav'), ('sync', video.with_suffix('.sync.json')))):
        raise SystemExit('Editorial or sync evidence changed after QA; rerun QA.')
    if qa['overall'] == 'FAIL': raise SystemExit('QA failed; fix before packaging.')
    if qa['overall'] != 'PASS' and not a.allow_pending_human: raise SystemExit('Human QA pending; use --allow-pending-human for a review package.')
    rec = json.loads(video.with_suffix('.receipt.json').read_text())
    story_ids = [story['id'] for story in doc['stories']]
    label = top_news_title(len(story_ids))
    if rec.get('story_ids') != story_ids or rec.get('opening_title') != top_news_badge(len(story_ids)):
        raise SystemExit('The master does not match the ten-story edition and its opening title.')
    if a.thumbnail and (not a.thumbnail.is_file() or a.thumbnail.suffix.lower() not in ('.jpg', '.jpeg')
                        or not a.thumbnail.resolve().is_relative_to(reel / 'thumbnail')):
        raise SystemExit('Supply a reviewed JPEG in this edition’s thumbnail directory.')
    out = reel / 'package'; out.mkdir(exist_ok=True)
    y, m, d = map(int, doc['bulletin_date'].split('-')); date_hi = f'{d} {HINDI_MONTHS[m-1]} {y}'

    shutil.copy(video, out / 'video_master.mp4')
    if a.thumbnail:
        shutil.copyfile(a.thumbnail, out / 'thumbnail.jpg')
    else:
        (out / 'thumbnail.jpg').unlink(missing_ok=True)
    srt = [f"{i+1}\n{stamp(c['start'])} --> {stamp(c['start'] + c['dur'])}\n{c['text']}" for i, c in enumerate(rec['caption_timeline'])]
    (out / 'subtitles.srt').write_text('\n\n'.join(srt) + '\n')

    lines = [f"{i}. {s['headline']}" for i, s in enumerate(doc['stories'], 1)]
    src = []
    for i, s in enumerate(doc['stories'], 1):
        for so in s['sources'][:2]: src.append(f"{i}. {so['name']}: {so['url']}")
    title = f"{label} | {date_hi} | News for Everyday"
    yt = (f"{title}\n\n" + f"पिछले 24 घंटों की 10 ज़रूरी खबरें, आसान हिंदी में।\n\n" + '\n'.join(lines) +
          "\n\nस्रोत:\n" + '\n'.join(src) + f"\n\n{SOURCE_NOTE}\n\n#HindiNews #TopNews #NewsForEveryday #Shorts")
    ig = (f"{label} • {date_hi} 📰\n\n" + '\n'.join(lines) + f"\n\nस्रोत विवरण: YouTube वीडियो के विवरण में।\n{SOURCE_NOTE}\n\n"
          "#HindiNews #India #TopNews #NewsForEveryday #ReelsIndia")
    (out / 'youtube_title_description.txt').write_text(yt + '\n'); (out / 'instagram_caption.txt').write_text(ig + '\n')
    files = ['video_master.mp4', 'subtitles.srt', 'youtube_title_description.txt', 'instagram_caption.txt']
    if a.thumbnail:
        files.append('thumbnail.jpg')
    manifest = {'bulletin_date': doc['bulletin_date'], 'window': doc['window'], 'duration_seconds': qa['duration_seconds'],
                'assets': {f: sha(out / f) for f in files},
                'qa_overall': qa['overall'], 'qa_report': str(video.with_name(video.stem + '.qa.json').relative_to(ROOT)),
                'script_approval': json.loads((reel / 'script-approval.json').read_text()),
                'thumbnail': 'attached' if a.thumbnail else 'deferred',
                'closing_assets': {'card_sha256': rec.get('standard_outro_card_sha256'),
                                   'audio': rec.get('outro_audio')},
                'ai_disclosure': {'review_native_disclosure_settings': ['YouTube', 'Instagram', 'Facebook'],
                                  'apply_according_to_assets_and_platform_requirements': True},
                'publication': 'NOT AUTHORIZED — upload only after your explicit go-ahead'}
    (out / 'production_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'package': str(out.relative_to(ROOT)), 'files': files + ['production_manifest.json'], 'qa': qa['overall']}, ensure_ascii=False))

if __name__ == '__main__':
    main()
