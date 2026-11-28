#!/usr/bin/env python3
"""News for Everyday 70/30 vertical reel renderer (independent of the old tech studio).

Inputs (all inside this project):
  reels/<date>/stories.json   verified stories + Hindi narration (canonical captions)
  reels/<date>/audio/*.wav    per-segment Sarvam audio (from tools/sarvam.py synthesize-bulletin)
  --presenter-video           optional MuseTalk output for the full narration track
Modes:
  --preview   no approved audio yet: timings estimated, silent narration, presenter still,
              'PREVIEW' watermark. Never publishable.
  default     requires audio for every segment and a valid script approval; enforces < 90 s.

Outputs go to reels/<date>/render/ and are never overwritten.
"""
import argparse, hashlib, json, math, re, shutil, subprocess, sys, wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H, FPS = 1080, 1920, 30
TOP_H = int(H * 0.70)            # 1344 news area
BOT_H = H - TOP_H                # 576 presenter area
TICKER_H = 64
GAP = 0.5                       # seconds between stories (transition SFX plays here)
EST_CPS = 11.0                   # preview-only speech-rate estimate (chars/sec)
YELLOW = (255, 204, 0)
NAVY, NAVY2, RED, WHITE, INK = (14, 27, 56), (24, 42, 82), (214, 40, 57), (255, 255, 255), (230, 236, 248)
CAT_COLORS = {'राजनीति': (196, 70, 40), 'खेल': (22, 140, 90), 'देश': (40, 92, 190), 'आस्था': (200, 130, 20),
              'राज्य': (120, 70, 170), 'दुनिया': (20, 120, 160), 'कारोबार': (60, 110, 60)}
HINDI_MONTHS = ['जनवरी','फ़रवरी','मार्च','अप्रैल','मई','जून','जुलाई','अगस्त','सितंबर','अक्टूबर','नवंबर','दिसंबर']

FONT_CANDIDATES = {
    'bold': ['/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf', str(ROOT/'assets/fonts/NotoSansDevanagari-Bold.ttf'),
             '/usr/share/fonts/truetype/freefont/FreeSansBold.ttf', str(ROOT/'assets/fonts/FreeSansBold.ttf')],
    'regular': ['/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf', str(ROOT/'assets/fonts/NotoSansDevanagari-Regular.ttf'),
                '/usr/share/fonts/truetype/freefont/FreeSans.ttf', str(ROOT/'assets/fonts/FreeSans.ttf')],
}
_font_cache = {}
def font(kind, size):
    key = (kind, size)
    if key not in _font_cache:
        for p in FONT_CANDIDATES[kind]:
            if Path(p).is_file():
                from PIL import features
                if not features.check('raqm'):
                    raise SystemExit('This Python\'s Pillow lacks RAQM text shaping (Hindi would render broken). '
                                     'Run: python3 -m pip install --user --upgrade pillow')
                raqm = getattr(getattr(ImageFont, 'Layout', None), 'RAQM', None) or getattr(ImageFont, 'LAYOUT_RAQM')
                _font_cache[key] = ImageFont.truetype(p, size, layout_engine=raqm)
                break
        else:
            raise SystemExit('No Devanagari font found; install fonts-noto-core or place one in assets/fonts/.')
    return _font_cache[key]
def font_path(kind):
    return next(p for p in FONT_CANDIDATES[kind] if Path(p).is_file())

def wrap(draw, text, f, maxw):
    words, lines, cur = text.split(), [], ''
    for w in words:
        t = (cur + ' ' + w).strip()
        if draw.textlength(t, font=f) <= maxw: cur = t
        else:
            if cur: lines.append(cur)
            cur = w
    if cur: lines.append(cur)
    return lines

def caption_chunks(text, maxlen=34):
    """Split canonical narration into readable caption chunks (never alters wording)."""
    parts = [p.strip() for p in re.split(r'(?<=[,।!?])\s+', text) if p.strip()]
    out = []
    for p in parts:
        words, cur = p.split(), ''
        for w in words:
            t = (cur + ' ' + w).strip()
            if len(t) <= maxlen or not cur: cur = t
            else: out.append(cur); cur = w
        if cur:
            if out and len(cur) < 14 and len(out[-1]) + len(cur) < maxlen + 14: out[-1] += ' ' + cur
            else: out.append(cur)
    assert ' '.join(out).split() == text.split(), 'caption text must equal narration'
    return out

def wav_seconds(p):
    with wave.open(str(p)) as w: return w.getnframes() / w.getframerate()

def gradient(size, c1, c2):
    w, h = size
    g = Image.new('RGB', (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        g.putpixel((0, y), tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3)))
    return g.resize(size)

def presenter_crop(img):
    """Head-and-shoulders crop of the approved portrait for the 576 px band."""
    w, h = img.size
    ch = int(w * BOT_H / 800)           # crop height for an ~800 px wide placement
    top = int(h * 0.02)
    box = (0, top, w, min(h, top + ch))
    c = img.crop(box)
    return c.resize((int(c.width * BOT_H / c.height), BOT_H), Image.LANCZOS)

def draw_lower_band(base, date_hi, counter, presenter_img, preview):
    """Presenter is composited later by ffmpeg (video or still with natural camera drift)."""
    d = ImageDraw.Draw(base)
    base.paste(gradient((W, BOT_H), NAVY2, NAVY), (0, TOP_H))
    d.rectangle([0, TOP_H, W, TOP_H + 8], fill=RED)
    d.text((40, TOP_H + 60), 'हिंदी', font=font('bold', 40), fill=WHITE)
    d.text((40, TOP_H + 110), 'समाचार', font=font('regular', 30), fill=INK)
    if counter:
        d.text((W - 40, TOP_H + 56), 'खबर', font=font('regular', 28), fill=INK, anchor='ra')
        d.text((W - 40, TOP_H + 96), counter, font=font('bold', 52), fill=YELLOW, anchor='ra')
    return None

def lower_third():
    """Channel name strip drawn over the presenter (RGBA)."""
    im = Image.new('RGBA', (470, 64), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 14, 64], fill=YELLOW + (255,)); d.rectangle([14, 0, 470, 64], fill=RED + (240,))
    d.text((36, 33), 'NEWS FOR EVERYDAY', font=font('bold', 36), fill=WHITE, anchor='lm')
    return im

def draw_top(base, title_bar, seg, idx, total, logo):
    d = ImageDraw.Draw(base)
    cat = seg.get('category', '')
    accent = CAT_COLORS.get(cat, RED)
    base.paste(gradient((W, TOP_H), (234, 239, 248), (214, 223, 240)), (0, 0))
    # top bar
    base.paste(gradient((W, 150), (200, 18, 38), (150, 8, 24)), (0, 0))
    if logo is not None: base.paste(logo, (36, 23), logo)
    d.text((150, 75), title_bar, font=font('bold', 38), fill=WHITE, anchor='lm')
    d.rectangle([W - 190, 38, W - 30, 112], fill=YELLOW)
    d.text((W - 110, 75), 'टॉप 10', font=font('bold', 44), fill=(120, 0, 10), anchor='mm')
    # visual card: original abstract graphic (no third-party footage)
    card = gradient((W - 80, 600), tuple(min(255, c + 40) for c in accent), tuple(max(0, c - 50) for c in accent)).convert('RGBA')
    ov = Image.new('RGBA', card.size, (0, 0, 0, 0)); cd = ImageDraw.Draw(ov)
    for y in range(0, 600, 36):
        for x in range(0, W - 80, 36):
            cd.ellipse([x + 16, y + 16, x + 20, y + 20], fill=(255, 255, 255, 38))
    if idx:
        cd.text((W - 120, 600 - 10), f'{idx:02d}', font=font('bold', 300), fill=(255, 255, 255, 60), anchor='rd')
    card = Image.alpha_composite(card, ov)
    ip = seg.get('image_path')
    if ip:   # story image fills the card (cover-fit), darkened top band for the place name
        ph = Image.open(ip).convert('RGB'); cw, chh = card.size
        sc = max(cw / ph.width, chh / ph.height)
        ph = ph.resize((int(ph.width * sc + 0.5), int(ph.height * sc + 0.5)), Image.LANCZOS)
        ph = ph.crop(((ph.width - cw) // 2, (ph.height - chh) // 2, (ph.width - cw) // 2 + cw, (ph.height - chh) // 2 + chh))
        shade = Image.new('RGBA', card.size, (0, 0, 0, 0)); sd_ = ImageDraw.Draw(shade)
        for yy in range(200): sd_.line([(0, yy), (cw, yy)], fill=(0, 0, 0, int(170 * (1 - yy / 200))))
        for yy in range(120): sd_.line([(0, chh - 1 - yy), (cw, chh - 1 - yy)], fill=(0, 0, 0, int(150 * (1 - yy / 120))))
        card = Image.alpha_composite(ph.convert('RGBA'), shade)
        if idx:
            num = Image.new('RGBA', card.size, (0, 0, 0, 0))
            ImageDraw.Draw(num).text((cw - 40, chh - 10), f'{idx:02d}', font=font('bold', 200), fill=(255, 255, 255, 70), anchor='rd')
            card = Image.alpha_composite(card, num)
        lab = seg.get('image_label') or ''
        if lab:
            ImageDraw.Draw(card).text((24, chh - 22), lab, font=font('regular', 26), fill=(255, 255, 255, 230), anchor='ld')
    cd = ImageDraw.Draw(card)
    if seg.get('place'):
        cd.text((44, 60), seg['place'], font=font('bold', 64), fill=WHITE)
    mask = Image.new('L', card.size, 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, *card.size], radius=36, fill=255)
    base.paste(card, (40, 200), mask)
    y = 840
    if cat:
        tw = d.textlength(cat, font=font('bold', 34))
        d.rounded_rectangle([40, y, 40 + tw + 44, y + 58], radius=29, fill=accent)
        d.text((62, y + 29), cat, font=font('bold', 34), fill=WHITE, anchor='lm')
        y += 80
    for line in wrap(d, seg['headline'], font('bold', 68), W - 80)[:2]:
        d.text((40, y), line, font=font('bold', 68), fill=NAVY); y += 88
    if seg.get('sources'):
        src = 'स्रोत: ' + ', '.join(s['name'].split(' (')[0] for s in seg['sources'][:2])
        d.text((40, y + 6), src, font=font('regular', 28), fill=(70, 84, 110))

def draw_caption(base, text):
    d = ImageDraw.Draw(base)
    f = font('bold', 50)
    lines = wrap(d, text, f, W - 140)[:2]
    bh = 40 + 66 * len(lines)
    box = Image.new('RGBA', (W - 60, bh), (10, 18, 38, 222))
    y0 = TOP_H - TICKER_H - 22 - bh
    base.paste(box, (30, y0), box)
    for i, line in enumerate(lines):
        d.text((W // 2, y0 + 20 + 33 + 66 * i), line, font=f, fill=(255, 236, 140), anchor='mm')


def ease(x): return 1 - (1 - max(0, min(1, x))) ** 3

def transition_frame(prev_top, next_top, k, n, number):
    """Top-10 style stinger over the news area: red slab wipes in, shows the number, wipes out."""
    p = k / max(1, n - 1)
    top = (prev_top if p < 0.5 else next_top).copy()  # swap happens while the slab covers the area
    area_h = TOP_H - TICKER_H
    slab = Image.new('RGBA', (W + 400, area_h), (0, 0, 0, 0)); sd = ImageDraw.Draw(slab)
    sd.polygon([(200, 0), (W + 400, 0), (W + 200, area_h), (0, area_h)], fill=(200, 16, 36, 255))
    sd.polygon([(170, 0), (200, 0), (0, area_h), (-30, area_h)], fill=YELLOW + (255,))
    x = int(-W - 400 + (W + 200) * ease(p / 0.3)) if p < 0.7 else int(-200 + (W + 400) * ease((p - 0.7) / 0.3))
    if number:
        cx, cy = 200 + W // 2, area_h // 2
        sd.text((cx, cy - 170), 'खबर नंबर', font=font('bold', 70), fill=WHITE, anchor='mm')
        sd.text((cx, cy + 30), str(number), font=font('bold', 300), fill=YELLOW, anchor='mm')
        sd.text((cx, cy + 230), 'अगली खबर', font=font('bold', 54), fill=WHITE, anchor='mm')
    top.paste(slab, (x, 0), slab)
    return top

def opener_frame(next_top, k, n, logo_big, date_hi):
    p = k / max(1, n - 1)
    area_h = TOP_H - TICKER_H
    im = gradient((W, area_h), (210, 20, 40), (110, 4, 16)).convert('RGBA'); d = ImageDraw.Draw(im)
    for i in range(-area_h, W, 60):
        d.line([(i, area_h), (i + area_h, 0)], fill=(255, 255, 255, 18), width=14)
    sc = 0.4 + 0.6 * ease(p / 0.35)
    lg = logo_big.resize((int(320 * sc), int(320 * sc)))
    im.paste(lg, ((W - lg.width) // 2, 260 - lg.height // 2 + 60), lg)
    bx = int(-W + W * ease((p - 0.25) / 0.3))
    bar = Image.new('RGBA', (W, 150), YELLOW + (255,)); bd = ImageDraw.Draw(bar)
    bd.text((W // 2, 75), 'आज की टॉप 10 खबरें', font=font('bold', 78), fill=(120, 0, 10), anchor='mm')
    im.paste(bar, (bx, 560), bar)
    if p > 0.5:
        d.rectangle([W // 2 - 260, 740, W // 2 + 260, 820], fill=(20, 20, 24, 230))
        d.text((W // 2, 780), date_hi, font=font('bold', 52), fill=WHITE, anchor='mm')
    out = im.convert('RGB')
    if p > 0.85:  # quick dissolve into the intro card
        out = Image.blend(out, next_top.crop((0, 0, W, area_h)), (p - 0.85) / 0.15)
    return out

def ticker_strip(headlines):
    """Two identical copies side by side so the scroll loops seamlessly; .info['period'] = one copy."""
    f = font('bold', 36); txt = '   ◆   '.join(headlines) + '   ◆   '
    tmp = ImageDraw.Draw(Image.new('RGB', (1, 1))); tw = int(tmp.textlength(txt, font=f))
    im = Image.new('RGB', (2 * tw + W, TICKER_H), (20, 20, 24)); d = ImageDraw.Draw(im)
    for k in range(3): d.text((k * tw, TICKER_H // 2), txt, font=f, fill=WHITE, anchor='lm')
    im = im.crop((0, 0, 2 * tw, TICKER_H)); im.info['period'] = tw
    return im

def ticker_label():
    im = Image.new('RGBA', (230, TICKER_H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.polygon([(0, 0), (210, 0), (230, TICKER_H), (0, TICKER_H)], fill=RED + (255,))
    d.text((100, TICKER_H // 2), 'ताज़ा खबरें', font=font('bold', 34), fill=YELLOW, anchor='mm')
    return im

def build_segments(story_doc, audio_dir, preview):
    segs = [dict(kind='intro', id='intro', headline='पिछले 24 घंटों की 10 बड़ी खबरें', category='', place='आज की टॉप 10',
                 narration=story_doc['intro']['narration'])]
    for s in story_doc['stories']: segs.append(dict(kind='story', **s))
    segs.append(dict(kind='outro', id='outro', headline='लाइक • शेयर • फॉलो करें', category='', place='कल फिर मिलेंगे',
                     narration=story_doc['outro']['narration']))
    img_dir = audio_dir.parent / 'images'
    for s in segs:
        for ext in ('png', 'jpg', 'jpeg', 'webp'):
            f = img_dir / f"{s['id']}.{ext}"
            if f.is_file():
                im = s.get('image') or {}
                s['image_path'] = f
                s['image_label'] = ('फोटो: ' + im['credit']) if im.get('kind') == 'photo' and im.get('credit') else im.get('label', 'सांकेतिक चित्र')
                break
    for i, s in enumerate(segs):
        wav = audio_dir / f'{i:02d}-{s["id"]}.wav'
        if wav.is_file(): s['audio'], s['dur'] = wav, wav_seconds(wav)
        elif preview: s['audio'], s['dur'] = None, round(len(s['narration']) / EST_CPS + 0.3, 2)
        else: raise SystemExit(f'Missing approved audio for segment {s["id"]}: {wav}')
    return segs

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('reel', type=Path, help='reels/<date> folder')
    ap.add_argument('--preview', action='store_true')
    ap.add_argument('--presenter-video', type=Path)
    ap.add_argument('--name', default=None)
    ap.add_argument('--narration-track', action='store_true', help='only write audio/narration-track.wav (input for MuseTalk) with the exact render timing')
    a = ap.parse_args()
    reel = a.reel.resolve()
    if not reel.is_relative_to(ROOT): raise SystemExit('Reel folder must be inside the news project.')
    doc = json.loads((reel / 'stories.json').read_text())
    policy = json.loads((ROOT / 'config/news-policy.json').read_text())
    if not policy['approvals']['presenter_identity']: raise SystemExit('PRESENTER_APPROVAL_REQUIRED')
    if not a.preview:
        appr = reel / 'script-approval.json'
        if not appr.is_file(): raise SystemExit('Final render needs reels/<date>/script-approval.json (run tools/approve_script.py).')
        ap_doc = json.loads(appr.read_text())
        if ap_doc.get('narration_sha256') != hashlib.sha256((reel / 'narration.txt').read_bytes()).hexdigest():
            raise SystemExit('narration.txt changed after approval; re-approve.')
    segs = build_segments(doc, reel / 'audio', a.preview)
    if a.narration_track:
        if a.preview: raise SystemExit('Narration track needs real approved audio.')
        track = reel / 'audio' / 'narration-track.wav'
        if track.exists(): raise SystemExit(f'{track} exists; reuse it.')
        inputs, filt, labels, cursor = [], [], [], 0.0
        for i, s in enumerate(segs):
            inputs += ['-i', str(s['audio'])]
            filt.append(f'[{i}:a]aresample=24000,aformat=channel_layouts=mono,adelay={int(cursor*1000)}:all=1[n{i}]'); labels.append(f'[n{i}]')
            cursor += s['dur'] + (GAP if i < len(segs) - 1 else 0)
        filt.append(f'{"".join(labels)}amix=inputs={len(labels)}:normalize=0,apad=whole_dur={cursor:.3f},atrim=0:{cursor:.3f}[a]')
        subprocess.run(['ffmpeg', '-v', 'error', *inputs, '-filter_complex', ';'.join(filt), '-map', '[a]', '-ar', '24000', '-ac', '1', '-c:a', 'pcm_s16le', str(track)], check=True)
        print(json.dumps({'narration_track': str(track.relative_to(ROOT)), 'seconds': round(cursor, 3)})); return
    total = sum(s['dur'] for s in segs) + round(GAP * FPS) / FPS * (len(segs) - 1)
    print(f'segments={len(segs)} estimated_total={total:.2f}s')
    if total >= policy['video']['maximum_duration_seconds_exclusive']:
        msg = f'Total {total:.1f}s exceeds the <90 s rule.'
        if a.preview: print('WARNING:', msg)
        else: raise SystemExit(msg + ' Shorten the script and re-approve.')

    out_dir = reel / 'render'; out_dir.mkdir(exist_ok=True)
    name = a.name or ('preview' if a.preview else 'final')
    out = out_dir / f'{name}.mp4'
    if out.exists(): raise SystemExit(f'{out} exists; choose --name to preserve earlier output.')
    work = out_dir / f'_work_{name}'
    if work.exists(): shutil.rmtree(work)
    (work / 'frames').mkdir(parents=True)

    y, m, dd = map(int, doc['bulletin_date'].split('-'))
    date_hi = f'{dd} {HINDI_MONTHS[m - 1]} {y}'
    portrait = Image.open(ROOT / 'presenter/previews/presenter-05.png').convert('RGB')
    pres = presenter_crop(portrait)
    logo_src = ROOT / 'branding/previews/profile-globe-mic-news-v2.png'
    logo = Image.open(logo_src).convert('RGBA').resize((104, 104)) if logo_src.is_file() else None
    if logo is not None:
        lm = Image.new('L', logo.size, 0); ImageDraw.Draw(lm).ellipse([0, 0, 103, 103], fill=255); logo.putalpha(lm)

    logo_big = Image.open(logo_src).convert('RGBA').resize((320, 320))
    lmb = Image.new('L', (320, 320), 0); ImageDraw.Draw(lmb).ellipse([0, 0, 319, 319], fill=255); logo_big.putalpha(lmb)
    fdir = work / 'frames'
    entries, timeline, t = [], [], 0.0
    n_st = len(doc['stories'])
    OPEN_N, TR_N = 27, int(round(GAP * FPS))
    area_h = TOP_H - TICKER_H
    bases = []
    for i, s in enumerate(segs):
        counter = f'{i}/{n_st}' if s['kind'] == 'story' else ''
        base = Image.new('RGB', (W, H), NAVY)
        draw_top(base, f'न्यूज़ फॉर एवरीडे • {date_hi}', s, i if s['kind'] == 'story' else 0, n_st, logo)
        draw_lower_band(base, date_hi, counter, None, a.preview)
        if a.preview:
            ImageDraw.Draw(base).text((W - 30, 160), 'PREVIEW • आवाज़ स्वीकृति बाकी', font=font('bold', 28), fill=RED, anchor='ra')
        bases.append(base)
    def put(img, d, tag):
        p = fdir / f'{len(entries):05d}_{tag}.png'; img.save(p, compress_level=1); entries.append((p, d)); return p
    for i, s in enumerate(segs):
        base = bases[i]
        chunks = caption_chunks(s['narration'])
        lens = [len(c) for c in chunks]; tot = sum(lens)
        spans, tt = [], 0.0
        for j, c in enumerate(chunks):
            d = s['dur'] * lens[j] / tot; spans.append((tt, tt + d, c)); tt += d
            timeline.append({'seg': s['id'], 'start': round(t + spans[-1][0], 3), 'dur': round(d, 3), 'text': c})
        skip = 0.0
        if i == 0:   # animated opener over the first ~1.2 s of the intro narration
            n = min(36, int(s['dur'] * FPS * 0.45))
            for k in range(n):
                tk_ = k / FPS; c = next(cc for a0, a1, cc in spans if a0 <= tk_ < a1)
                f2 = base.copy(); f2.paste(opener_frame(base, k, n, logo_big, date_hi), (0, 0)); draw_caption(f2, c)
                put(f2, 1 / FPS, 'open')
            skip = n / FPS
        for a0, a1, c in spans:
            d = a1 - max(a0, skip)
            if d <= 0: continue
            fr = base.copy(); draw_caption(fr, c); put(fr, d, f'{i:02d}')
        t += s['dur']
        if i < len(segs) - 1:      # Top-10 stinger into the next story
            nxt = bases[i + 1]; number = i + 1 if segs[i + 1]['kind'] == 'story' else 0
            for k in range(TR_N):
                f2 = base.copy()
                top = transition_frame(base.crop((0, 0, W, area_h)), nxt.crop((0, 0, W, area_h)), k, TR_N, number)
                f2.paste(top, (0, 0)); put(f2, 1 / FPS, 'tr')
            t += TR_N / FPS
    concat = work / 'frames.txt'
    concat.write_text(''.join(f"file '{p}'\nduration {d:.4f}\n" for p, d in entries) + f"file '{entries[-1][0]}'\n")
    total = t

    # audio: narration + opener hit + transition whoosh (quieter around sensitive stories)
    tr_sfx = ROOT / 'assets/sfx/top10-whoosh.wav'
    if not tr_sfx.is_file(): tr_sfx = ROOT / policy['audio']['sfx']
    op_sfx = ROOT / 'assets/sfx/top10-open.wav'
    inputs, filt, labels, cursor = [], [], [], 0.0
    def add(path, at, vol, tag):
        nonlocal inputs
        inputs += ['-i', str(path)]; k = len(inputs) // 2 - 1
        filt.append(f'[{k}:a]aresample=48000,aformat=channel_layouts=mono,volume={vol},adelay={max(0,int(at*1000))}:all=1[{tag}]'); labels.append(f'[{tag}]')
    if op_sfx.is_file(): add(op_sfx, 0.0, 0.35, 'op')
    for i, s in enumerate(segs):
        if s['audio'] is not None: add(s['audio'], cursor, 1.0, f'n{i}')
        cursor += s['dur']
        if i < len(segs) - 1:
            soft = s.get('sensitive') or segs[i + 1].get('sensitive')
            add(tr_sfx, cursor - 0.05, 0.12 if soft else 0.32, f'x{i}')
            cursor += TR_N / FPS
    filt.append(f'{"".join(labels)}amix=inputs={len(labels)}:normalize=0,apad=whole_dur={total:.3f},atrim=0:{total:.3f},loudnorm=I=-14:TP=-1.5:LRA=11[aout]')
    audio = work / 'mix.wav'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *inputs, '-filter_complex', ';'.join(filt), '-map', '[aout]', '-ar', '48000', '-ac', '2', str(audio)], check=True)

    # overlays: presenter (lip-sync video, or still for preview) with slow natural camera drift,
    # channel lower-third, scrolling headline ticker with a fixed label
    pw, ph = portrait.size; ch = int(pw * BOT_H / 800); top_px = int(ph * 0.02)
    if a.presenter_video:
        pv = a.presenter_video.resolve()
        if not pv.is_relative_to(ROOT) or not pv.is_file(): raise SystemExit('Presenter video must be an existing file in this project.')
        pres_in = ['-i', str(pv)]
    else:
        pres_in = ['-loop', '1', '-framerate', str(FPS), '-i', str(ROOT / 'presenter/previews/presenter-05.png')]
    lt = work / 'lower_third.png'; lower_third().save(lt)
    tk = work / 'ticker.png'; _tki = ticker_strip([x['headline'] for x in doc['stories']]); _tki.save(tk); tk_period = _tki.info['period']
    tl = work / 'ticker_label.png'; ticker_label().save(tl)
    tkw = Image.open(tk).width
    scale_w = int(pw * (BOT_H + 24) / ch) // 2 * 2
    fc = (f'[1:v]fps={FPS},crop={pw}:{ch}:0:{top_px},scale={scale_w}:{BOT_H + 24},'
          f"crop={scale_w - 24}:{BOT_H}:'12+10*sin(t*0.37)':'8+7*sin(t*0.23+1.1)'[pv];"
          f'[0:v]fps={FPS}[bg];[bg][pv]overlay=x={(W - scale_w + 24) // 2}:y={TOP_H + 8}:eof_action=repeat[v1];'
          f'[v1][2:v]overlay=x=60:y={H - 110}[v2];'
          f"[3:v]loop=-1:size=1:start=0,fps={FPS}[tk];[v2][tk]overlay=x='-mod(t*150\\,{tk_period})':y={TOP_H - TICKER_H}:shortest=1[v3];"
          f'[v3][4:v]overlay=x=0:y={TOP_H - TICKER_H},format=yuv420p[v]')
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(concat), *pres_in,
           '-loop', '1', '-i', str(lt), '-loop', '1', '-i', str(tk), '-loop', '1', '-i', str(tl), '-i', str(audio),
           '-filter_complex', fc, '-map', '[v]', '-map', '5:a',
           '-t', f'{total:.3f}', '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-r', str(FPS),
           '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', str(out)]
    subprocess.run(cmd, check=True)

    # full decode check
    dec = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(out), '-f', 'null', '-'], capture_output=True, text=True)
    probe = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=codec_type,width,height,r_frame_rate',
                                       '-of', 'json', str(out)], capture_output=True, text=True).stdout)
    receipt = {'output': str(out.relative_to(ROOT)), 'sha256': hashlib.sha256(out.read_bytes()).hexdigest(), 'preview': a.preview,
               'duration_s': float(probe['format']['duration']), 'streams': probe['streams'], 'full_decode_errors': dec.stderr.strip() or None,
               'presenter_video': str(a.presenter_video) if a.presenter_video else None, 'lip_sync': bool(a.presenter_video),
               'font_bold': font_path('bold'), 'caption_timeline': timeline, 'stories_sha256': hashlib.sha256((reel/'stories.json').read_bytes()).hexdigest(),
               'publishable': False, 'qa_status': 'pending human review'}
    out.with_suffix('.receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    shutil.copy(entries[min(40, len(entries)-1)][0], out_dir / f'{name}-frame.png')
    shutil.rmtree(work)
    print(json.dumps({k: receipt[k] for k in ('output', 'duration_s', 'full_decode_errors', 'lip_sync')}, ensure_ascii=False))

if __name__ == '__main__':
    main()
