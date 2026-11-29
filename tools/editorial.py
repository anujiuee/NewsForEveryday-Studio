"""Validate a dated bulletin against its frozen window and saved source evidence."""
import datetime as dt
import hashlib
import json
import math
import re
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

IST = ZoneInfo('Asia/Kolkata')
STORY_COUNT = 10
MAX_NARRATION_CHARS = 1750
TRANSITION_SECONDS = 0.5
STANDARD_OUTRO_TEXT = 'ये थीं आज की दस बड़ी खबरें। जुड़े रहिए न्यूज़ फॉर एवरीडे के साथ।'
STANDARD_OUTRO_DIR = Path('assets/standard-outro')
EDITION_DIRS = ('research/evidence', 'images', 'audio', 'lipsync', 'render', 'thumbnail')
ID_PATTERN = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
DISCOVERY_ONLY_HOSTS = {'inshorts.com', 'jionews.com'}


def bulletin_seconds(segment_seconds):
    return math.fsum(segment_seconds) + (len(segment_seconds) - 1) * TRANSITION_SECONDS


def duration_in_range(seconds, video_policy):
    return (type(seconds) in (float, int)
            and video_policy['minimum_duration_seconds'] <= seconds < video_policy['maximum_duration_seconds_exclusive'])


def require_bulletin_duration(seconds, video_policy, label, *, narration=False):
    if duration_in_range(seconds, video_policy):
        return
    low = video_policy['minimum_duration_seconds']
    high = video_policy['maximum_duration_seconds_exclusive']
    message = f'{label} is {seconds:.3f}s. A daily Top 10 must run at least {low}s and under {high}s.'
    if narration:
        change = 'add verified context' if seconds < low else 'shorten the narration'
        message += f' Please {change}, then reapprove the script and record the changed takes.'
    raise SystemExit(message)


def top_news_title(count):
    return f'आज की {top_news_badge(count)} खबरें'


def top_news_badge(count):
    return f'टॉप {count}'


def digest(path):
    checksum = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            checksum.update(chunk)
    return checksum.hexdigest()


def approved_presenter(root, filename):
    policy = json.loads((root / 'config/news-policy.json').read_text())
    if not policy['approvals']['presenter_identity']:
        raise SystemExit('Approve an authorized presenter in config/news-policy.json first.')
    portrait = (root / filename).resolve()
    if not portrait.is_relative_to(root / 'presenter') or not portrait.is_file():
        raise SystemExit('Supply the configured presenter image inside presenter/.')
    return portrait


def timestamp(value):
    if not isinstance(value, str) or not re.search(r'[Tt]\d\d:\d\d', value):
        raise ValueError('expected a date and clock time')
    parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.utcoffset() is None:
        raise ValueError('expected an explicit timezone')
    return parsed


def normalized(text):
    return ' '.join(text.casefold().split())


def publisher_host(url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('expected a public HTTPS source URL')
    host = parsed.hostname.lower().removeprefix('www.').removeprefix('m.')
    parts = host.split('.')
    if len(parts) < 2:
        raise ValueError('expected a public publisher hostname')
    suffix = '.'.join(parts[-2:])
    return '.'.join(parts[-3:]) if suffix in {'co.in', 'co.uk', 'gov.in', 'gov.uk', 'nic.in'} else suffix


def read_document(reel):
    return json.loads((reel / 'stories.json').read_text())


def validate_source(reel, source):
    url = source['url']
    host = publisher_host(url)
    name, organization = source['name'].strip(), normalized(source['organization'])
    if not name or not organization:
        raise ValueError('missing publisher name or organization')
    published = timestamp(source['published'])
    retrieved = timestamp(source['retrieved_at'])
    if published > retrieved:
        raise ValueError('publication time is after retrieval time')
    evidence_dir = (reel / 'research/evidence').resolve()
    path = (reel / source['snapshot']).resolve()
    if not path.is_relative_to(evidence_dir) or not path.is_file():
        raise ValueError('snapshot must be saved under research/evidence')
    if digest(path) != source['snapshot_sha256']:
        raise ValueError('snapshot hash mismatch')
    snapshot = json.loads(path.read_text())
    if snapshot['url'] != url or timestamp(snapshot['retrieved_at']) != retrieved:
        raise ValueError('snapshot URL or retrieval time does not match')
    quote = normalized(source['excerpt'])
    if len(quote) < 12 or quote not in normalized(snapshot['text']):
        raise ValueError('excerpt is missing from the saved source text')
    return host, organization, quote


def research_window(reel):
    locked = json.loads((reel / 'research/window.json').read_text())
    start, end = timestamp(locked['start_utc']), timestamp(locked['end_utc'])
    if end - start != dt.timedelta(hours=24):
        raise ValueError('window must span exactly 24 hours')
    if end > dt.datetime.now(dt.timezone.utc):
        raise ValueError('window cutoff is in the future')
    if reel.name != end.astimezone(IST).date().isoformat():
        raise ValueError('edition folder must match the cutoff date in IST')
    return locked, start, end


def verify_event(reel, story, start, end):
    event = timestamp(story['event_at'])
    if not start <= event <= end:
        raise ValueError('event is outside the frozen 24-hour window')
    sources = story.get('sources')
    if not isinstance(sources, list) or len(sources) != 2 or any(not isinstance(source, dict) for source in sources):
        raise ValueError('supply exactly two evidence-backed sources')
    if [source.get('role') for source in sources] != ['primary', 'independent']:
        raise ValueError('list the primary source, then the independent corroboration')
    p_host, p_org, p_excerpt = validate_source(reel, sources[0])
    i_host, i_org, _ = validate_source(reel, sources[1])
    if {p_host, i_host} & DISCOVERY_ONLY_HOSTS:
        raise ValueError('use original source pages for event verification')
    if p_host == i_host or p_org == i_org:
        raise ValueError('sources must be from different publishers and organizations')
    event_quote = normalized(story['event_timestamp_quote'])
    if len(event_quote) < 8 or event_quote not in p_excerpt:
        raise ValueError('event timestamp quote must appear in the primary excerpt')
    return event


def validate_edition(reel, doc):
    errors = []
    try:
        window = doc['window']
        locked, start, end = research_window(reel)
        if window != locked:
            raise ValueError('stories.json window differs from the original research cutoff')
        if doc['bulletin_date'] != reel.name:
            raise ValueError('edition date and folder must match the cutoff date in IST')
    except (OSError, TypeError, KeyError, ValueError) as exc:
        return [f'Window: {exc}']

    stories = doc.get('stories')
    if not isinstance(stories, list):
        return ['stories must be a list']
    if len(stories) != STORY_COUNT:
        errors.append(f'Found {len(stories)} stories. Exactly {STORY_COUNT} verified stories are required.')
    seen = {'id': {'intro', 'outro'}, 'event_key': set(), 'headline': set()}
    for index, story in enumerate(stories, 1):
        label = f'Story {index}'
        if not isinstance(story, dict):
            errors.append(f'{label}: expected an object')
            continue
        for field, values in seen.items():
            raw = story.get(field)
            value = normalized(raw) if isinstance(raw, str) else ''
            if not value or value in values or (field != 'headline' and not ID_PATTERN.fullmatch(raw)):
                errors.append(f'{label}: invalid or duplicate {field}')
            values.add(value)
        if story.get('verification') != 'CONFIRMED_IN_WINDOW':
            errors.append(f'{label}: verification must be CONFIRMED_IN_WINDOW')
        if not all(isinstance(story.get(field), str) and story[field].strip() for field in ('category', 'place')):
            errors.append(f'{label}: category and place are required for the story card')
        try:
            verify_event(reel, story, start, end)
        except (KeyError, AttributeError, OSError, TypeError, ValueError) as exc:
            errors.append(f'{label}: {exc}')
        image = story.get('image')
        if not isinstance(image, dict) or image.get('kind') not in {'generated', 'photo'}:
            errors.append(f'{label}: describe generated visual or licensed photo in image.kind')
        elif image['kind'] == 'photo' and not image.get('credit'):
            errors.append(f'{label}: missing visual credit and license')

    try:
        lines = narration_lines(doc)
        if any(not isinstance(line, str) or not line.strip() or '\n' in line or '\r' in line for line in lines):
            raise ValueError('each narration segment needs one nonempty line')
        if sum(map(len, lines)) > MAX_NARRATION_CHARS:
            raise ValueError(f'narration exceeds the {MAX_NARRATION_CHARS}-character planning budget')
    except (KeyError, TypeError, ValueError) as exc:
        errors.append(f'Script: {exc}')
    return errors


def narration_lines(doc):
    return [doc['intro']['narration'], *(story['narration'] for story in doc['stories']), doc['outro']['narration']]


def require_verified(reel):
    doc = read_document(reel)
    errors = validate_edition(reel, doc)
    if errors:
        raise SystemExit('Editorial checks failed:\n- ' + '\n- '.join(errors))
    return doc


def approval_matches(reel):
    approval = reel / 'script-approval.json'
    stories, narration = reel / 'stories.json', reel / 'narration.txt'
    if not all(path.is_file() for path in (approval, stories, narration)):
        return False
    record = json.loads(approval.read_text())
    return (record.get('stories_sha256') == digest(stories)
            and record.get('narration_sha256') == digest(narration)
            and not record.get('accepted_flagged'))
