#!/usr/bin/env python3
"""Collect candidate news leads, then rank only verified events for a dated edition."""
import argparse, datetime as dt, fcntl, hashlib, html, json, math, re, shutil, urllib.request
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode, urljoin

from editorial import ID_PATTERN, STORY_COUNT, digest, normalized, research_window, timestamp, verify_event

ROOT = Path(__file__).resolve().parents[1]
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'
SKIP_CATEGORIES = {'astrology', 'horoscope', 'rashifal', 'sponsored', 'advertisement', 'ad', 'lifestyle', 'fashion', 'shopping', 'deals'}
SKIP_WORDS = re.compile(r'horoscope|rashifal|राशिफल|zodiac|astrolog|\baries\b|\btaurus\b|gemini,|sponsored|advertorial|bridal|wedding fashion|shawls?\b|recipe|रेसिपी|budget-friendly ho', re.I)


def policy():
    return json.loads((ROOT / 'config/news-policy.json').read_text())['news']


def fetch(url, timeout=12):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'hi-IN,hi;q=0.9,en-IN;q=0.8'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', errors='replace')


def skip_card(category, text):
    categories = {part.strip().lower() for part in (category or '').split(',')}
    return bool(categories & SKIP_CATEGORIES or SKIP_WORDS.search(text or ''))


# ---------------------------------------------------------------- collectors
def inshorts_items(items):
    out = []
    for item in items:
        n = item.get('news_obj') or {}
        if not n.get('title'): continue
        out.append({'title': n['title'], 'summary': n.get('content', ''), 'category': ','.join(n.get('category_names') or []),
                    'published_at': dt.datetime.fromtimestamp(n['created_at'] / 1000, dt.timezone.utc).isoformat() if n.get('created_at') else None,
                    'publisher': n.get('source_name'), 'publisher_url': n.get('source_url'),
                    'url': f"https://inshorts.com/en/news/{n.get('hash_id', '')}" if n.get('hash_id') else None, 'language': 'en'})
    return out


def parse_inshorts(page_html):
    i = page_html.find('window.__STATE__')
    if i < 0: raise ValueError('Inshorts page has no window.__STATE__')
    raw = page_html[i:].split('</script>')[0]
    raw = re.sub(r'^window\.__STATE__\s*=\s*', '', raw).strip().rstrip(';')
    state = json.loads(raw)
    return inshorts_items(state['news_list']['list']), state['news_list'].get('news_offset')


def collect_inshorts(src, want, start, end):
    cards, offset = parse_inshorts(fetch(src['url']))
    pages_seen = set()
    for _ in range(3):
        if len(eligible_cards(cards, start, end)) >= want or not offset or offset in pages_seen:
            break
        pages_seen.add(offset)
        query = urlencode({'category': 'all_news', 'max_limit': 10, 'include_card_data': 'true', 'news_offset': offset})
        try:
            page = json.loads(fetch(f'https://inshorts.com/api/en/news?{query}'))['data']
            cards.extend(inshorts_items(page['news_list']))
            offset = page.get('min_news_id')
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return cards, f'Pagination stopped: {exc}'
    return cards, None


REL = re.compile(r'(few|a|an|\d+)\s+(second|minute|hour|day)s?\s+ago', re.I)


def parse_relative(text, now):
    m = REL.search(text or '')
    if not m: return None
    n = m.group(1).lower(); n = 1 if n in ('a', 'an') else (3 if n == 'few' else int(n))
    unit = {'second': 'seconds', 'minute': 'minutes', 'hour': 'hours', 'day': 'days'}[m.group(2).lower()]
    return (now - dt.timedelta(**{unit: n})).isoformat()


def parse_jionews_cards(cards, now):
    """cards: innerText of each <article> (label / relative time / category / summary / 'Tap to read more by X')
    or dicts with text/summary/time/category/publisher."""
    out = []
    for c in cards:
        if isinstance(c, dict) and 'summary' in c:
            summary, when, cat, pub = c.get('summary', ''), c.get('time', ''), c.get('category', ''), c.get('publisher')
        else:
            text = c['text'] if isinstance(c, dict) else c
            lines = [l.strip() for l in text.split('\n') if l.strip()]
            ti = next((k for k, l in enumerate(lines) if REL.search(l)), None)
            when = lines[ti] if ti is not None else ''
            cat = lines[ti + 1] if ti is not None and ti + 1 < len(lines) else ''
            body = lines[ti + 2:] if ti is not None else lines
            pub = None; keep = []
            for l in body:
                m = re.match(r'^(?:tap to read more\s*)?by\s*(\S.+)$', l, re.I)
                if m: pub = m.group(1).strip()
                else: keep.append(l)
            summary = ' '.join(keep)
        title = re.split(r'(?<=[.!?])\s', summary.strip(), maxsplit=1)[0][:160]
        out.append({'title': title, 'summary': summary, 'category': cat, 'published_at': parse_relative(when, now) if when else None,
                    'relative_time': when, 'publisher': pub, 'url': 'https://jionews.com/summary/', 'language': 'en'})
    return out


def collect_jionews(src, now, want, start, end):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise RuntimeError('Playwright unavailable; use the discovery environment or import captured cards.')
    with sync_playwright() as p:
        chrome = shutil.which('google-chrome')
        b = p.chromium.launch(channel='chrome') if chrome else p.chromium.launch()
        pg = b.new_page(viewport={'width': 1200, 'height': 1600})
        pg.route('**/*', lambda route: route.abort() if route.request.resource_type in {'image', 'media', 'font'} else route.continue_())
        pg.goto(src['url'], wait_until='domcontentloaded', timeout=15000)
        pg.locator('article').first.wait_for(timeout=12000)
        texts = []
        for _ in range(10):
            page_texts = pg.locator('article').all_inner_texts()
            texts = list(dict.fromkeys([*texts, *page_texts]))
            if len(eligible_cards(parse_jionews_cards(texts, now), start, end)) >= want:
                break
            pg.mouse.wheel(0, 2400)
            pg.wait_for_timeout(650)
        b.close()
    return parse_jionews_cards(texts, now), None


def parse_itemlist(page_html):
    for m in re.finditer(r'<script type="application/ld\+json"[^>]*>([\s\S]*?)</script>', page_html):
        try: j = json.loads(m.group(1))
        except Exception: continue
        if isinstance(j, dict) and j.get('@type') == 'ItemList':
            return [{'title': html.unescape(e.get('name', '')), 'url': e.get('url'), 'position': e.get('position')} for e in j.get('itemListElement', [])]
    return []


def article_time(url):
    try:
        h = fetch(url)
    except OSError:
        return None
    m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', h)
    return m.group(1) if m else None


AAJTAK_SKIP = re.compile(r'^/(lifestyle|auto|technology|literature|religion|utility|photo|astro|recipes?|trending|visualstories)(/|$)|/video/')


def aajtak_section(url):
    path = re.sub(r'^https?://[^/]+', '', url or '')
    first = path.strip('/').split('/')[0] if path else ''
    cat = {'world': 'world', 'sports': 'sports', 'entertainment': 'entertainment', 'business': 'business', 'india': 'national'}.get(first, 'state' if first else '')
    return path, cat


def collect_aajtak(src, want, start, end):
    out, seen = [], set()
    for page in (src['url'], src.get('fallback_url')):
        if not page:
            continue
        try:
            items = parse_itemlist(fetch(page))
        except OSError as exc:
            if out:
                return out, f'Fallback page unavailable: {exc}'
            raise
        batch = []
        for item in items:
            if not item['title'] or not item['url']:
                continue
            url = urljoin(page, item['url'])
            path, category = aajtak_section(url)
            if url in seen or AAJTAK_SKIP.search(path) or skip_card(category, item['title']):
                continue
            seen.add(url)
            batch.append({'title': item['title'], 'summary': '', 'category': category,
                          'publisher': 'Aaj Tak', 'url': url, 'language': 'hi'})
            if len(batch) >= want + 4:
                break
        with ThreadPoolExecutor(max_workers=6) as pool:
            for card, published in zip(batch, pool.map(article_time, (card['url'] for card in batch))):
                out.append({**card, 'published_at': published})
        if len(eligible_cards(out, start, end)) >= want:
            break
    return out, None


# ---------------------------------------------------------------- merge + scoring
STOP = set('the a an of to in on for and or is are was were be by with at from as that this it its after over into than has have had will says said amid new'.split())
SCORE_FIELDS = ('impact', 'hook', 'relevance', 'shareability')


def eligible_cards(cards, start, end):
    seen = set()
    eligible = []
    for rank, card in enumerate(cards, 1):
        title = (card.get('title') or '').strip()
        summary = card.get('summary') or ''
        identity = normalized(title)
        if not title or identity in seen or skip_card(card.get('category'), title + ' ' + summary):
            continue
        try:
            published = timestamp(card.get('published_at'))
        except (TypeError, ValueError):
            published = None
        approximate = bool(card.get('relative_time')) and published is not None
        # A live pull follows initialization, so allow newly published leads for events before the cutoff.
        # Rounded JioNews times near the boundary are uncertain and remain discovery leads.
        if published is not None and published < start and not approximate:
            continue
        if approximate and published < start - dt.timedelta(minutes=1):
            continue
        if published is not None and published > end + dt.timedelta(minutes=5):
            continue
        seen.add(identity)
        eligible.append({**card, 'title': title, 'summary': summary, 'feed_rank': rank,
                         'feed_time_status': 'approximate' if approximate else ('exact' if published else 'unknown')})
    return eligible


def title_keyset(card):
    # Keep Hindi marks attached to their letters, and remove incidental punctuation.
    words = re.findall(r'[\w\u0900-\u0963₹]+', card['title'].casefold())
    return {word for word in words if len(word) > 2 and word not in STOP}


def auto_merge(cards):
    """Suggest only high-overlap title matches. The editor confirms event identity."""
    def similar(left, right):
        if normalized(left['title']) == normalized(right['title']):
            return True
        overlap = len(keys[left['id']] & keys[right['id']])
        combined = len(keys[left['id']] | keys[right['id']])
        return overlap >= 5 and overlap / combined >= 0.67
    keys = {card['id']: title_keyset(card) for card in cards}
    groups = []
    for card in cards:
        group = next((group for group in groups if all(similar(card, other) for other in group)), None)
        if group is None:
            groups.append([card])
        else:
            group.append(card)
    return [[card['id'] for card in group] for group in groups]


def coverage_points(n):
    return {0: 0, 1: 5, 2: 12, 3: 17}.get(n, 20)


def score_group(g, by_id, event, win_end, weights):
    members = [by_id[i] for i in g['candidate_ids']]
    sources = sorted({m['source'] for m in members})
    mentions = {normalized(m['publisher']).removeprefix('the ') for m in members if m.get('publisher')}
    age_h = (win_end - event).total_seconds() / 3600
    best_rank = min(m['feed_rank'] for m in members)
    ed = g.get('scores') or {}
    for key in SCORE_FIELDS:
        score = ed.get(key)
        if type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 10:
            raise ValueError(f'{key} needs a numeric editorial score from 0 through 10')
    def e(key):
        return ed[key] / 10
    parts = {
        'cross_source_coverage': coverage_points(len(mentions)) * weights['cross_source_coverage'] / 20,
        'impact_on_common_people': e('impact') * weights['impact_on_common_people'],
        'curiosity_and_emotional_hook': e('hook') * weights['curiosity_and_emotional_hook'],
        'relevance_to_indian_hindi_audience': e('relevance') * weights['relevance_to_indian_hindi_audience'],
        'freshness': max(0.0, 1 - max(0.0, age_h) / 24) * weights['freshness'],
        'shareability_and_visual_potential': e('shareability') * weights['shareability_and_visual_potential'],
        'feed_rank_position': max(0.0, 1 - (best_rank - 1) / 10) * weights['feed_rank_position'],
    }
    return round(sum(parts.values()), 1), {k: round(v, 1) for k, v in parts.items()}, sources, len(mentions), age_h


def apply_mix(ranked, rules, n):
    def allowed(stories):
        states = [normalized(g['state']) for g in stories if g.get('state')]
        return (sum(g['category'] == 'politics' for g in stories) <= rules['max_politics']
                and sum(g['scope'] == 'international' for g in stories) <= rules['max_international']
                and all(states.count(state) <= rules['max_same_state'] for state in set(states)))

    lead = next((g for g in ranked if not g['sensitive'] and allowed([g])), None)
    if lead is None:
        return [], ranked[:5]
    chosen = [lead]
    for g in ranked:
        if len(chosen) == n:
            break
        if g is not lead and allowed([*chosen, g]):
            chosen.append(g)
    if len(chosen) < n <= len(ranked):
        # A greedy pick can exhaust two caps at once. Try a complete slate before reporting a shortfall.
        features = [(g['category'] == 'politics', g['scope'] == 'international', normalized(g.get('state') or ''))
                    for g in ranked]
        state_cap = rules['max_same_state']
        constrained = tuple(sorted({state for _, _, state in features if state and
                                    sum(other == state for _, _, other in features) > state_cap}))

        @lru_cache(maxsize=None)
        def complete(index, remaining, politics, international, state_counts):
            if remaining == 0:
                return ()
            if len(ranked) - index - (lead_index >= index) < remaining:
                return None
            if index == lead_index:
                return complete(index + 1, remaining, politics, international, state_counts)
            p, i, state = features[index]
            counts = list(state_counts)
            state_index = constrained.index(state) if state in constrained else None
            if state_index is not None:
                counts[state_index] += 1
            if (politics + p <= rules['max_politics'] and international + i <= rules['max_international']
                    and (state_index is None or counts[state_index] <= state_cap)):
                follow = complete(index + 1, remaining - 1, politics + p, international + i, tuple(counts))
                if follow is not None:
                    return (index, *follow)
            return complete(index + 1, remaining, politics, international, state_counts)

        for lead_index, possible_lead in enumerate(ranked):
            if possible_lead['sensitive'] or not allowed([possible_lead]):
                continue
            lead_p, lead_i, lead_state = features[lead_index]
            complete.cache_clear()
            follow = complete(0, n - 1, lead_p, lead_i, tuple(int(state == lead_state) for state in constrained))
            if follow is not None:
                lead = possible_lead
                chosen = [lead, *(ranked[index] for index in follow)]
                break
    wanted = ({'sports'}, {'business'}, {'tech', 'science', 'entertainment'})
    for categories in wanted:
        if len(chosen) != n or any(g['category'] in categories for g in chosen):
            continue
        for alt in ranked:
            if alt in chosen or alt['category'] not in categories:
                continue
            replaced = False
            for current in sorted(chosen[1:], key=lambda g: g['score']):
                remaining = [g for g in chosen if g is not current]
                if alt['score'] < current['score'] - 15 or not allowed([*remaining, alt]):
                    continue
                if any(current['category'] in beat and not any(g['category'] in beat for g in remaining)
                       for beat in wanted):
                    continue
                chosen = [*remaining, alt]
                replaced = True
                break
            if replaced:
                break
    chosen = [lead, *(g for g in ranked if g in chosen and g is not lead)]
    light = {'sports', 'entertainment', 'science', 'tech'}
    closer = next((g for g in reversed(chosen[1:]) if not g['sensitive'] and (g['category'] in light or g.get('positive'))), None)
    if closer:
        chosen.remove(closer)
        chosen.append(closer)
    reserves = [g for g in ranked if g not in chosen][:5]
    return chosen, reserves


# ---------------------------------------------------------------- commands
def save_json(path, data):
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    temporary.replace(path)


def load_source(source, imports, now, want, start, end):
    source_id = source['id']
    if source_id in imports:
        path = Path(imports[source_id])
        data = json.loads(path.read_text())
        if isinstance(data, dict):
            captured = timestamp(data['captured_at'])
            data = data['cards']
        else:
            captured = dt.datetime.fromtimestamp(path.stat().st_mtime, dt.timezone.utc)
        if not isinstance(data, list):
            raise ValueError('expected a list of captured cards')
        return (parse_jionews_cards(data, captured) if source_id == 'jionews' else data), None
    if source_id == 'inshorts':
        return collect_inshorts(source, want, start, end)
    if source_id == 'jionews':
        return collect_jionews(source, now, want, start, end)
    if source_id == 'aajtak_100':
        return collect_aajtak(source, want, start, end)
    raise ValueError('no live collector; use --import')


def cmd_collect(a):
    disc = policy()['discovery']
    reel = ROOT / 'reels' / a.date
    window, start, end = research_window(reel)
    candidate_file, editor_file = reel / 'candidates.json', reel / 'editorial.json'
    if candidate_file.exists() and editor_file.exists() and not a.overwrite_editorial:
        previous = json.loads(candidate_file.read_text())
        if previous.get('window') != window:
            raise SystemExit('Existing candidates use a different cutoff. Use --overwrite-editorial to recollect.')
        print(f'Reusing candidates and editorial sheet for {a.date}.')
        return
    imports = dict(item.split('=', 1) for item in (a.imports or []))
    known = {src['id'] for src in disc['sources']}
    if imports.keys() - known:
        raise SystemExit(f"Unknown import source: {', '.join(sorted(imports.keys() - known))}")
    enabled = [src for src in disc['sources'] if src.get('enabled') or src['id'] in imports]
    now, want = dt.datetime.now(dt.timezone.utc), disc['per_source_top_n']
    candidates, failures, counts = [], [], {}
    with ThreadPoolExecutor(max_workers=max(1, len(enabled))) as pool:
        pending = [(src['id'], pool.submit(load_source, src, imports, now, want, start, end)) for src in enabled]
        for source_id, result in pending:
            counts[source_id] = 0
            try:
                cards, warning = result.result()
                leads = eligible_cards(cards, start, end)[:want]
            except Exception as exc:
                failures.append({'source': source_id, 'error': f'{type(exc).__name__}: {exc}'})
                continue
            if warning or len(leads) < want:
                failures.append({'source': source_id, 'warning': warning or f'{len(leads)} of {want} candidate cards available'})
            counts[source_id] = len(leads)
            for card in leads:
                key = hashlib.sha256(normalized(card['title']).encode()).hexdigest()[:16]
                candidates.append({**card, 'id': f'{source_id}-{key}', 'source': source_id})
    if not candidates:
        raise SystemExit(json.dumps({'candidates': 0, 'per_source': counts, 'failures': failures}, ensure_ascii=False))

    groups = auto_merge(candidates)
    by_id = {c['id']: c for c in candidates}
    save_json(candidate_file, {'window': window, 'collected_at': now.isoformat(), 'per_source': counts,
                               'failures': failures, 'candidates': candidates, 'auto_groups': groups})
    template = {
        'instructions': ('Confirm grouping across languages; split mistaken matches and merge the same event. '
                         'Score only promising leads. Use a specific Hindi headline and one short Hindi hook that '
                         'states what changed and why it matters. Fill exact event time and evidence using RUNBOOK.md. '
                         'Use canonical state names. Mark crime, death and disasters sensitive. Set drop for rejected leads.'),
        'groups': [{'group_id': f'g{k + 1:02d}', 'candidate_ids': ids, 'titles': [by_id[i]['title'] for i in ids],
                    'event_key': '', 'event_at': '', 'event_timestamp_quote': '', 'sources': [],
                    'headline_hi': '', 'hook_hi': '', 'category': '', 'scope': '', 'state': '',
                    'sensitive': None, 'positive': False, 'scores': dict.fromkeys(SCORE_FIELDS), 'drop': False}
                   for k, ids in enumerate(groups)],
    }
    template['candidates_sha256'] = digest(candidate_file)
    save_json(editor_file, template)
    print(json.dumps({'candidates': len(candidates), 'groups': len(groups), 'per_source': counts, 'failures': failures},
                     ensure_ascii=False))


CATEGORIES = {'politics', 'business', 'sports', 'tech', 'science', 'entertainment',
              'national', 'world', 'crime', 'weather', 'other'}


def rank_group(reel, group, by_id, start, end, weights):
    event_key = group['event_key']
    if not ID_PATTERN.fullmatch(event_key):
        raise ValueError('provide a stable event_key before ranking')
    if group['category'] not in CATEGORIES or group['scope'] not in {'india', 'international'}:
        raise ValueError('set a valid editorial category and scope')
    if type(group.get('sensitive')) is not bool or not isinstance(group.get('state', ''), str):
        raise ValueError('review sensitivity and enter the state, if applicable')
    if group.get('state', '').strip() and group['scope'] == 'international':
        raise ValueError('state is only for stories set in an Indian state')
    for key in ('headline_hi', 'hook_hi'):
        if not isinstance(group.get(key), str) or not re.search(r'[\u0904-\u0939]', group[key]) or '\n' in group[key]:
            raise ValueError(f'{key} needs one factual line in Hindi')
    if len(set(group['candidate_ids'])) != len(group['candidate_ids']) or any(i not in by_id for i in group['candidate_ids']):
        raise ValueError('candidate_ids must be distinct IDs from this collection')
    event = verify_event(reel, group, start, end)
    score, breakdown, feeds, coverage, age_h = score_group(group, by_id, event, end, weights)
    return {**group, 'score': score, 'breakdown': breakdown, 'feeds': feeds, 'age_h': age_h,
            'reported_publisher_count': coverage,
            'sensitive': group['sensitive'] or group['category'] == 'crime'}


def cmd_rank(a):
    settings = policy()['discovery']['ranking']
    reel = ROOT / 'reels' / a.date
    window, start, end = research_window(reel)
    candidate_file = reel / 'candidates.json'
    cand = json.loads(candidate_file.read_text())
    editor_file = reel / 'editorial.json'
    ed = json.loads(editor_file.read_text())
    if cand.get('window') != window or ed.get('candidates_sha256') != digest(candidate_file):
        raise SystemExit('Editorial sheet and candidate collection must match this edition’s frozen window.')
    by_id = {card['id']: card for card in cand['candidates']}
    ranked, pending, event_keys, used_cards = [], [], set(), set()
    for group in ed['groups']:
        if group.get('drop') or not group.get('candidate_ids'):
            continue
        try:
            item = rank_group(reel, group, by_id, start, end, settings['weights'])
            if item['event_key'] in event_keys or used_cards.intersection(item['candidate_ids']):
                raise ValueError('duplicate event key or reused candidate; merge or split the groups')
        except (OSError, TypeError, ValueError, AttributeError, KeyError) as exc:
            pending.append({'group_id': group.get('group_id'), 'reason': str(exc)})
            continue
        event_keys.add(item['event_key'])
        used_cards.update(item['candidate_ids'])
        ranked.append(item)
    ranked.sort(key=lambda g: (-g['score'], -g['reported_publisher_count'], g['age_h'],
                               -g['breakdown']['impact_on_common_people'], g['event_key']))
    top, reserves = apply_mix(ranked, settings['mix_rules'], STORY_COUNT)
    ready = len(top) == STORY_COUNT
    status = 'READY FOR EDITORIAL APPROVAL' if ready else f'SHORTFALL: {len(top)} of {STORY_COUNT} selectable ({len(ranked)} verified)'
    out = {'status': status, 'window': window, 'candidates_sha256': ed['candidates_sha256'], 'editorial_sha256': digest(editor_file),
           'top': top, 'reserves': reserves, 'pending': pending}
    save_json(reel / 'ranking.json', out)
    lines = [f'# Ranked news for {a.date}', f'Status: {status}', '',
             '| # | Score | Story | Category | Discovery feeds |',
             '|---|---|---|---|---|']
    for i, g in enumerate(top, 1):
        headline = g['headline_hi'].replace('|', '&#124;')
        lines.append(f"| {i} | {g['score']} | {headline} | {g['category']} | {', '.join(g['feeds'])} |")
    if top:
        lines += ['', f"Proposed opener — {top[0]['hook_hi']}"]
    if reserves:
        lines += ['', '**Verified reserves**', ''] + [f"- {g['score']} · {g['headline_hi']}" for g in reserves]
    if pending:
        lines += ['', '**Pending evidence or editorial work**', '']
        lines += [f"- {g['group_id']} · {g['reason']}" for g in pending]
    (reel / 'ranking.md').write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))
    return 0 if ready else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('collect'); c.add_argument('date'); c.add_argument('--import', dest='imports', action='append', metavar='SOURCE=FILE')
    c.add_argument('--overwrite-editorial', action='store_true', help='replace both the candidates and editable sheet')
    r = sub.add_parser('rank'); r.add_argument('date')
    a = ap.parse_args()
    try:
        if dt.date.fromisoformat(a.date).isoformat() != a.date:
            raise ValueError()
    except ValueError:
        ap.error('date must be YYYY-MM-DD')
    reel = ROOT / 'reels' / a.date
    if reel.resolve() != reel or not (reel / 'research/window.json').is_file():
        ap.error('Initialize the dated edition to freeze its research window first.')
    with (reel / 'research/.discovery.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('A discovery command is already running for this edition.') from None
        return (cmd_collect if a.cmd == 'collect' else cmd_rank)(a)


if __name__ == '__main__':
    raise SystemExit(main())
