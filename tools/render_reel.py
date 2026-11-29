#!/usr/bin/env python3
"""News for Everyday vertical reel renderer (independent of the old tech studio).

The default uses a 70/30 layout; --presenter-framing below-waist gives the
presenter a taller band, a clean opening and softer story transitions.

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
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from editorial import (STANDARD_OUTRO_DIR, STANDARD_OUTRO_TEXT, TRANSITION_SECONDS, approval_matches, bulletin_seconds, digest, require_bulletin_duration,
                       require_verified, top_news_badge, top_news_title)

ROOT = Path(__file__).resolve().parents[1]
W, H, FPS = 1080, 1920, 30
MODERN = False
CARD_Y, CARD_H = 200, 600
TOP_H = int(H * 0.70)            # 1344 news area
BOT_H = H - TOP_H                # 576 presenter area
TICKER_H = 64
EST_CPS = 11.0                   # preview-only speech-rate estimate (chars/sec)
YELLOW = (255, 204, 0)
NAVY, NAVY2, RED, WHITE, INK = (14, 27, 56), (24, 42, 82), (214, 40, 57), (255, 255, 255), (230, 236, 248)
CAT_COLORS = {'राजनीति': (196, 70, 40), 'खेल': (22, 140, 90), 'देश': (40, 92, 190), 'आस्था': (200, 130, 20),
              'राज्य': (120, 70, 170), 'दुनिया': (20, 120, 160), 'कारोबार': (60, 110, 60)}
HINDI_MONTHS = ['जनवरी','फ़रवरी','मार्च','अप्रैल','मई','जून','जुलाई','अगस्त','सितंबर','अक्टूबर','नवंबर','दिसंबर']

FONT_CANDIDATES = {
    'bold': [str(ROOT/'assets/fonts/FreeSansBold.ttf'), '/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf', str(ROOT/'assets/fonts/NotoSansDevanagari-Bold.ttf'),
             '/usr/share/fonts/truetype/freefont/FreeSansBold.ttf', str(ROOT/'assets/fonts/FreeSansBold.ttf')],
    'regular': [str(ROOT/'assets/fonts/FreeSans.ttf'), '/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf', str(ROOT/'assets/fonts/NotoSansDevanagari-Regular.ttf'),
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


def story_fill_filter(width, height):
    return (f'scale={width}:{height}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos,'
            f'crop={width}:{height},setsar=1')

def build_card(seg, idx, transparent=False):
    """Story card (1000x600). transparent=True returns only the decorations (shades, place, number, label)
    for drawing on top of a moving story video."""
    cat = seg.get('category', ''); accent = CAT_COLORS.get(cat, RED)
    cw, chh = W - 80, CARD_H
    if seg.get('standard_outro') and not transparent:
        with Image.open(ROOT / STANDARD_OUTRO_DIR / 'card.png') as artwork:
            return ImageOps.fit(artwork.convert('RGBA'), (cw, chh), Image.Resampling.LANCZOS)
    if transparent:
        card = Image.new('RGBA', (cw, chh), (0, 0, 0, 0))
    else:
        card = gradient((cw, chh), tuple(min(255, c + 40) for c in accent), tuple(max(0, c - 50) for c in accent)).convert('RGBA')
        ov = Image.new('RGBA', card.size, (0, 0, 0, 0)); cd = ImageDraw.Draw(ov)
        for y in range(0, chh, 36):
            for x in range(0, cw, 36):
                cd.ellipse([x + 16, y + 16, x + 20, y + 20], fill=(255, 255, 255, 38))
        card = Image.alpha_composite(card, ov)
    ip = seg.get('image_path')
    if ip:
        if not transparent:
            with Image.open(ip) as photo:
                card = ImageOps.fit(photo.convert('RGB'), (cw, chh), Image.LANCZOS).convert('RGBA')
        shade = Image.new('RGBA', card.size, (0, 0, 0, 0)); sd_ = ImageDraw.Draw(shade)
        for yy in range(200): sd_.line([(0, yy), (cw, yy)], fill=(0, 0, 0, int(170 * (1 - yy / 200))))
        for yy in range(120): sd_.line([(0, chh - 1 - yy), (cw, chh - 1 - yy)], fill=(0, 0, 0, int(150 * (1 - yy / 120))))
        card = Image.alpha_composite(card, shade)
        if idx:
            num = Image.new('RGBA', card.size, (0, 0, 0, 0))
            ImageDraw.Draw(num).text((cw - 40, chh - 10), f'{idx:02d}', font=font('bold', 200), fill=(255, 255, 255, 70), anchor='rd')
            card = Image.alpha_composite(card, num)
        lab = seg.get('image_label') or ''
        if lab:
            ImageDraw.Draw(card).text((24, chh - 22), lab, font=font('regular', 26), fill=(255, 255, 255, 230), anchor='ld')
    elif idx:
        ImageDraw.Draw(card).text((cw - 80, chh - 10), f'{idx:02d}', font=font('bold', 300), fill=(255, 255, 255, 60), anchor='rd')
    if seg.get('place'):
        ImageDraw.Draw(card).text((44, 60), seg['place'], font=font('bold', 64), fill=WHITE)
    return card


def layout_text_checks(doc):
    draw = ImageDraw.Draw(Image.new('L', (1, 1)))
    headline_font = font('bold', 49 if MODERN else 68)
    caption_font = font('bold', 44 if MODERN else 50)
    for item in doc['stories']:
        lines = wrap(draw, item['headline'], headline_font, W - 80)
        if len(lines) > 2 or any(draw.textlength(line, font=headline_font) > W - 80 for line in lines):
            raise SystemExit(f"{item['id']}: shorten the headline to fit two lines on the story card.")
    for item in [doc['intro'], *doc['stories'], doc['outro']]:
        for chunk in caption_chunks(item['narration']):
            lines = wrap(draw, chunk, caption_font, W - 140)
            if len(lines) > 2 or any(draw.textlength(line, font=caption_font) > W - 140 for line in lines):
                raise SystemExit(f"{item.get('id', 'intro/outro')}: caption is too wide for the screen. Check: {chunk}")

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
    d.text((W - 110, 75), top_news_badge(total), font=font('bold', 44), fill=(120, 0, 10), anchor='mm')
    card = build_card(seg, idx)
    mask = Image.new('L', card.size, 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, *card.size], radius=36, fill=255)
    base.paste(card, (40, CARD_Y), mask)
    y = CARD_Y + CARD_H + (20 if MODERN else 40)
    if cat:
        fs, bh = (28,44) if MODERN else (34,58)
        tw = d.textlength(cat, font=font('bold', fs))
        d.rounded_rectangle([40, y, 40 + tw + 44, y + bh], radius=bh//2, fill=accent)
        d.text((62, y + bh//2), cat, font=font('bold', fs), fill=WHITE, anchor='lm')
        y += bh + (10 if MODERN else 22)
    hs, lh = (49,54) if MODERN else (68,88)
    for line in wrap(d, seg['headline'], font('bold', hs), W - 80)[:2]:
        d.text((40, y), line, font=font('bold', hs), fill=NAVY); y += lh
    if seg.get('sources'):
        src = 'स्रोत: ' + ', '.join(s['name'].split(' (')[0] for s in seg['sources'][:2])
        d.text((40, y + 6), src, font=font('regular', 24 if MODERN else 28), fill=(70, 84, 110))

def draw_caption(base, text):
    d = ImageDraw.Draw(base)
    fs, lh, padding = (44,58,32) if MODERN else (50,66,40)
    f = font('bold', fs)
    lines = wrap(d, text, f, W - 140)[:2]
    bh = padding + lh * len(lines)
    box = Image.new('RGBA', (W - 60, bh), (10, 18, 38, 222))
    y0 = TOP_H - TICKER_H - 22 - bh
    base.paste(box, (30, y0), box)
    for i, line in enumerate(lines):
        d.text((W // 2, y0 + padding//2 + lh//2 + lh*i), line, font=f, fill=(255, 236, 140), anchor='mm')


def ease(x): return 1 - (1 - max(0, min(1, x))) ** 3

def transition_frame(prev_top, next_top, k, n, number):
    """Top-10 style stinger over the news area: red slab wipes in, shows the number, wipes out."""
    p = k / max(1, n - 1)
    if MODERN:
        blend=p*p*(3-2*p)
        top=Image.blend(prev_top,next_top,blend).convert('RGBA')
        opacity=math.sin(math.pi*p)**2
        veil=Image.new('RGBA',top.size,NAVY+(round(248*opacity),));top=Image.alpha_composite(top,veil)
        overlay=Image.new('RGBA',top.size,(0,0,0,0));d=ImageDraw.Draw(overlay);alpha=round(255*opacity)
        cy=top.height//2
        d.rounded_rectangle((W//2-260,cy-56,W//2+260,cy+56),radius=18,fill=RED+(alpha,))
        text=f'अगली खबर  {number:02d}' if number else 'न्यूज़ फॉर एवरीडे'
        d.text((W//2,cy),text,font=font('bold',54),fill=WHITE+(alpha,),anchor='mm')
        d.rounded_rectangle((W//2-190,cy+90,W//2-190+round(380*blend),cy+96),radius=3,fill=YELLOW+(alpha,))
        return Image.alpha_composite(top,overlay).convert('RGB')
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

def opener_frame(next_top, k, n, logo_big, date_hi, total):
    p = k / max(1, n - 1)
    area_h = TOP_H - TICKER_H
    if MODERN:
        im=gradient((W,area_h),(11,23,46),(26,46,77)).convert('RGBA');d=ImageDraw.Draw(im)
        d.rectangle((0,0,W,12),fill=RED)
        lg=logo_big.resize((220,220),Image.LANCZOS);im.paste(lg,((W-220)//2,115),lg)
        d.text((W//2,405),'NEWS FOR EVERYDAY',font=font('bold',64),fill=WHITE,anchor='mm')
        d.rounded_rectangle((130,490,W-130,616),radius=20,fill=RED)
        d.text((W//2,553),top_news_title(total),font=font('bold',70),fill=WHITE,anchor='mm')
        d.text((W//2,696),date_hi,font=font('regular',46),fill=INK,anchor='mm')
        d.rectangle((W//2-90,766,W//2+90,771),fill=YELLOW)
        if p>.76:
            im=Image.blend(im.convert('RGB'),next_top.crop((0,0,W,area_h)),ease((p-.76)/.24))
        return im.convert('RGB')
    im = gradient((W, area_h), (210, 20, 40), (110, 4, 16)).convert('RGBA'); d = ImageDraw.Draw(im)
    for i in range(-area_h, W, 60):
        d.line([(i, area_h), (i + area_h, 0)], fill=(255, 255, 255, 18), width=14)
    sc = 0.4 + 0.6 * ease(p / 0.35)
    lg = logo_big.resize((int(320 * sc), int(320 * sc)))
    im.paste(lg, ((W - lg.width) // 2, 260 - lg.height // 2 + 60), lg)
    bx = int(-W + W * ease((p - 0.25) / 0.3))
    bar = Image.new('RGBA', (W, 150), YELLOW + (255,)); bd = ImageDraw.Draw(bar)
    bd.text((W // 2, 75), top_news_title(total), font=font('bold', 78), fill=(120, 0, 10), anchor='mm')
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

def build_segments(story_doc, audio_dir, preview, *, lead_opener=False):
    segs = [dict(kind='intro', id='intro', headline=f'पिछले 24 घंटों की {len(story_doc["stories"])} बड़ी खबरें', category='', place=f'आज की टॉप {len(story_doc["stories"])}',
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
                v = img_dir / f"{s['id']}.mp4"
                if v.is_file(): s['video_path'] = v
                s['image_label'] = ('फोटो: ' + im['credit']) if im.get('kind') == 'photo' and im.get('credit') else im.get('label', 'सांकेतिक चित्र')
                break
    closing = segs[-1]
    closing['standard_outro'] = (MODERN and closing['narration'] == STANDARD_OUTRO_TEXT
                                 and 'image_path' not in closing
                                 and (ROOT / STANDARD_OUTRO_DIR / 'card.png').is_file())
    if lead_opener and 'image_path' in segs[1]:
        lead = segs[1]
        segs[0].update(headline=lead['headline'], place=lead['place'],
                       image_path=lead['image_path'], image_label=lead['image_label'])
    for i, s in enumerate(segs):
        wav = audio_dir / f'{i:02d}-{s["id"]}.wav'
        if wav.is_file(): s['audio'], s['dur'] = wav, wav_seconds(wav)
        elif preview: s['audio'], s['dur'] = None, round(len(s['narration']) / EST_CPS + 0.3, 2)
        else: raise SystemExit(f'Missing approved audio for segment {s["id"]}: {wav}')
    return segs

def main():
    global MODERN, TOP_H, BOT_H, CARD_Y, CARD_H
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('reel', type=Path, help='reels/<date> folder')
    ap.add_argument('--preview', action='store_true')
    ap.add_argument('--sample', action='store_true', help='experimental sample: real audio, no script-approval gate, never publishable')
    ap.add_argument('--presenter-video', type=Path)
    ap.add_argument('--name', default=None)
    ap.add_argument('--portrait', type=Path, default=None, help='approved presenter still (default presenter-05)')
    ap.add_argument('--presenter-crop', default=None, help='x,y,w,h crop of the portrait/presenter video for the lower band')
    ap.add_argument('--presenter-framing',choices=['close','below-waist'],default='close')
    ap.add_argument('--narration-track', action='store_true', help='only write audio/narration-track.wav (input for MuseTalk) with the exact render timing')
    ap.add_argument('--check-layout', action='store_true', help='verify signed-off visual text widths without creating media')
    a = ap.parse_args()
    if a.check_layout and (a.preview or a.sample or a.narration_track):
        ap.error('--check-layout checks an edition without producing media')
    if a.presenter_framing=='below-waist':
        MODERN=True;TOP_H=1056;BOT_H=H-TOP_H;CARD_Y=172;CARD_H=430
    reel = a.reel.resolve()
    if not reel.is_relative_to(ROOT): raise SystemExit('Reel folder must be inside the news project.')
    doc = json.loads((reel / 'stories.json').read_text())
    policy = json.loads((ROOT / 'config/news-policy.json').read_text())
    if not policy['approvals']['presenter_identity']: raise SystemExit('PRESENTER_APPROVAL_REQUIRED')
    production = not a.preview and not a.sample
    if production:
        require_verified(reel)
        if not a.narration_track:
            layout_text_checks(doc)
        if a.check_layout:
            print(f"Layout checked for {len(doc['stories'])} stories.")
            return
        if not approval_matches(reel):
            raise SystemExit('Final render requires a matching, verified script approval.')
        if not a.narration_track:
            if not a.presenter_video:
                raise SystemExit('Final render requires the verified local MuseTalk presenter video.')
            lip_receipt = a.presenter_video.with_suffix('.json')
            track = reel / 'audio/narration-track.wav'
            if not a.presenter_video.is_file() or not lip_receipt.is_file() or not track.is_file():
                raise SystemExit('Missing presenter video, MuseTalk receipt, or exact narration track.')
            signed = json.loads(lip_receipt.read_text())
            if (signed.get('engine') != 'MuseTalk 1.5' or signed.get('partial_preview') is not False
                    or signed.get('video_sha256') != digest(a.presenter_video)
                    or signed.get('narration_sha256') != digest(track)):
                raise SystemExit('MuseTalk output is partial or does not match the saved narration.')
    lead_opener = production
    segs = build_segments(doc, reel / 'audio', a.preview, lead_opener=lead_opener)
    planned_seconds = bulletin_seconds([s['dur'] for s in segs])
    if production:
        require_bulletin_duration(planned_seconds, policy['video'], 'Approved narration with transitions', narration=True)
    track = reel / 'audio/narration-track.wav'
    track_receipt = track.with_suffix('.json')
    if production and not a.narration_track:
        if not track_receipt.is_file():
            raise SystemExit('Missing narration-track receipt for the active voice clips.')
        source_hashes = {s['audio'].name: digest(s['audio']) for s in segs}
        track_info = json.loads(track_receipt.read_text())
        if track_info != {'sha256': digest(track), 'clips': source_hashes, 'gap_seconds': TRANSITION_SECONDS}:
            raise SystemExit('Narration track does not match the clips being mixed into this reel.')
    if a.narration_track:
        if a.preview: raise SystemExit('Narration track needs real approved audio.')
        if track.exists(): raise SystemExit(f'{track} exists; reuse it.')
        inputs, filt, labels, cursor = [], [], [], 0.0
        for i, s in enumerate(segs):
            inputs += ['-i', str(s['audio'])]
            filt.append(f'[{i}:a]aresample=24000,aformat=channel_layouts=mono,adelay={int(cursor*1000)}:all=1[n{i}]'); labels.append(f'[n{i}]')
            cursor += s['dur'] + (TRANSITION_SECONDS if i < len(segs) - 1 else 0)
        filt.append(f'{"".join(labels)}amix=inputs={len(labels)}:normalize=0,apad=whole_dur={cursor:.3f},atrim=0:{cursor:.3f}[a]')
        subprocess.run(['ffmpeg', '-v', 'error', *inputs, '-filter_complex', ';'.join(filt), '-map', '[a]', '-ar', '24000', '-ac', '1', '-c:a', 'pcm_s16le', str(track)], check=True)
        track_receipt.write_text(json.dumps({'sha256': digest(track), 'clips': {s['audio'].name: digest(s['audio']) for s in segs},
                                             'gap_seconds': TRANSITION_SECONDS}, indent=2) + '\n')
        print(json.dumps({'narration_track': str(track.relative_to(ROOT)), 'seconds': round(cursor, 3)})); return
    print(f'segments={len(segs)} estimated_total={planned_seconds:.2f}s')
    if planned_seconds >= policy['video']['maximum_duration_seconds_exclusive']:
        msg = f"Total {planned_seconds:.1f}s reaches the {policy['video']['maximum_duration_seconds_exclusive']}s limit."
        if a.preview: print('WARNING:', msg)
        else: raise SystemExit(msg + ' Shorten the script and re-approve.')

    out_dir = reel / 'render'; out_dir.mkdir(exist_ok=True)
    name = a.name or ('preview' if a.preview else 'sample' if a.sample else 'final')
    out = out_dir / f'{name}.mp4'
    if out.exists(): raise SystemExit(f'{out} exists; choose --name to preserve earlier output.')
    work = out_dir / f'_work_{name}'
    if work.exists(): shutil.rmtree(work)
    (work / 'frames').mkdir(parents=True)

    y, m, dd = map(int, doc['bulletin_date'].split('-'))
    date_hi = f'{dd} {HINDI_MONTHS[m - 1]} {y}'
    portrait_path = a.portrait.resolve() if a.portrait else ROOT / policy['presenter']['portrait']
    portrait = Image.open(portrait_path).convert('RGB')
    pres = presenter_crop(portrait)
    logo_src = ROOT / 'branding/previews/profile-globe-mic-news-v2.png'
    logo = Image.open(logo_src).convert('RGBA').resize((104, 104)) if logo_src.is_file() else None
    if logo is not None:
        lm = Image.new('L', logo.size, 0); ImageDraw.Draw(lm).ellipse([0, 0, 103, 103], fill=255); logo.putalpha(lm)

    if not lead_opener:
        logo_big = Image.open(logo_src).convert('RGBA').resize((320, 320))
        lmb = Image.new('L', (320, 320), 0); ImageDraw.Draw(lmb).ellipse([0, 0, 319, 319], fill=255); logo_big.putalpha(lmb)
    fdir = work / 'frames'
    entries, timeline, t = [], [], 0.0
    n_st = len(doc['stories'])
    TR_N = int(round(TRANSITION_SECONDS * FPS))
    area_h = TOP_H - TICKER_H
    bases = []
    for i, s in enumerate(segs):
        counter = f'{i}/{n_st}' if s['kind'] == 'story' else ''
        base = Image.new('RGB', (W, H), NAVY)
        title_bar = 'न्यूज़ फॉर एवरीडे' if s.get('standard_outro') else f'न्यूज़ फॉर एवरीडे • {date_hi}'
        draw_top(base, title_bar, s, i if s['kind'] == 'story' else 0, n_st, logo)
        draw_lower_band(base, date_hi, counter, None, a.preview)
        if a.sample:
            ImageDraw.Draw(base).text((W - 30, 162), 'SAMPLE', font=font('bold', 24), fill=(150, 160, 180), anchor='ra')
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
        if i == 0 and not lead_opener:
            n = min(36, int(s['dur'] * FPS * 0.45))
            for k in range(n):
                tk_ = k / FPS; c = next(cc for a0, a1, cc in spans if a0 <= tk_ < a1)
                f2 = base.copy(); f2.paste(opener_frame(base, k, n, logo_big, date_hi, n_st), (0, 0)); draw_caption(f2, c)
                if a.sample and MODERN:
                    ImageDraw.Draw(f2).text((W-30,162),'SAMPLE',font=font('bold',24),fill=(150,160,180),anchor='ra')
                put(f2, 1 / FPS, 'open')
            skip = n / FPS
        for a0, a1, c in spans:
            d = a1 - max(a0, skip)
            if d <= 0: continue
            fr = base.copy(); draw_caption(fr, c); put(fr, d, f'{i:02d}')
        s['t0'], s['t1'] = t, t + s['dur']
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
    if production:
        # This is the single narration waveform the face model already followed.
        add(track, 0, 1.0, 'narration')
    if op_sfx.is_file() and not lead_opener: add(op_sfx, 0.0, 0.20 if MODERN else 0.35, 'op')
    for i, s in enumerate(segs):
        if not production and s['audio'] is not None: add(s['audio'], cursor, 1.0, f'n{i}')
        cursor += s['dur']
        if i < len(segs) - 1:
            soft = s.get('sensitive') or segs[i + 1].get('sensitive')
            volume=(0.08 if soft else 0.20) if MODERN else (0.12 if soft else 0.32)
            add(tr_sfx, cursor - 0.05, volume, f'x{i}')
            cursor += TR_N / FPS
    filt.append(f'{"".join(labels)}amix=inputs={len(labels)}:normalize=0,apad=whole_dur={total:.3f},atrim=0:{total:.3f},loudnorm=I=-14:TP=-1.5:LRA=11[aout]')
    audio = work / 'mix.wav'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *inputs, '-filter_complex', ';'.join(filt), '-map', '[aout]', '-ar', '48000', '-ac', '2', str(audio)], check=True)

    # overlays: presenter (lip-sync video, or still for preview) with slow natural camera drift,
    # channel lower-third, scrolling headline ticker with a fixed label
    portrait_width, portrait_height = portrait.size
    top_px = int(portrait_height * 0.02)
    left_px, pw = 0, portrait_width
    ch = min(int(pw * BOT_H / 800), portrait_height - top_px)
    if a.presenter_crop:
        try:
            left_px, top_px, pw, ch = map(int, a.presenter_crop.split(','))
        except ValueError:
            ap.error('--presenter-crop requires x,y,width,height')
    if min(left_px, top_px) < 0 or min(pw, ch) < 2 or left_px + pw > portrait_width or top_px + ch > portrait_height:
        ap.error('Presenter crop must fit inside the presenter image.')
    if a.presenter_video:
        pv = a.presenter_video.resolve()
        if not pv.is_relative_to(ROOT) or not pv.is_file(): raise SystemExit('Presenter video must be an existing file in this project.')
        pres_in = ['-i', str(pv)]
    else:
        pres_in = ['-loop', '1', '-framerate', str(FPS), '-i', str(portrait_path)]
    lt = work / 'lower_third.png'; lower_third().save(lt)
    tk = work / 'ticker.png'; _tki = ticker_strip([x['headline'] for x in doc['stories']]); _tki.save(tk); tk_period = _tki.info['period']
    tl = work / 'ticker_label.png'; ticker_label().save(tl)
    tkw = Image.open(tk).width
    scale_w = int(pw * (BOT_H + 24) / ch) // 2 * 2
    fc = (f'[1:v]fps={FPS},crop={pw}:{ch}:{left_px}:{top_px},scale={scale_w}:{BOT_H + 24},'
          f"crop={scale_w - 24}:{BOT_H}:'12+10*sin(t*0.37)':'8+7*sin(t*0.23+1.1)'[pv];"
          f'[0:v]fps={FPS}[bg];[bg][pv]overlay=x={(W - scale_w + 24) // 2}:y={TOP_H + 8}:eof_action=repeat[v1];'
          f'[v1][2:v]overlay=x=60:y={H - 110}[v2];'
          f"[3:v]loop=-1:size=1:start=0,fps={FPS}[tk];[v2][tk]overlay=x='-mod(t*150\\,{tk_period})':y={TOP_H - TICKER_H}:shortest=1[v3];"
          f'[v3][4:v]overlay=x=0:y={TOP_H - TICKER_H},format=yuv420p,setsar=1[v]')
    if MODERN:
        pres_h=BOT_H-8;pres_w=int(pw*pres_h/ch)//2*2
        fc=(f'[1:v]fps={FPS},crop={pw}:{ch}:{left_px}:{top_px},scale={pres_w}:{pres_h}:flags=lanczos[pv];'
            f'[0:v]fps={FPS}[bg];[bg][pv]overlay=x={(W-pres_w)//2}:y={TOP_H+8}:eof_action=repeat[v1];'
            f'[v1][2:v]overlay=x=40:y={H-68}[v2];'
            f"[3:v]loop=-1:size=1:start=0,fps={FPS}[tk];[v2][tk]overlay=x='-mod(t*150\\,{tk_period})':y={TOP_H-TICKER_H}:shortest=1[v3];"
            f'[v3][4:v]overlay=x=0:y={TOP_H-TICKER_H},format=yuv420p,setsar=1[v]')
    # moving story pictures: video under the card decorations, only while the story is being read
    extra_in, chain, last, k = [], f'[0:v]fps={FPS}[b0];', 'b0', 6
    for i, s in enumerate(segs):
        if s['kind'] == 'story' and s.get('video_path'):
            ov = build_card(s, i, transparent=True)
            rm = Image.new('L', ov.size, 0); ImageDraw.Draw(rm).rounded_rectangle([0, 0, *ov.size], radius=36, fill=255)
            cardov = bases[i].crop((40, CARD_Y, 40 + ov.width, CARD_Y + ov.height)).convert('RGBA')
            cardov.putalpha(Image.eval(rm, lambda v: 255 - v)); cardov.alpha_composite(ov)
            pth = work / f'cardov_{i}.png'; cardov.save(pth)
            extra_in += ['-threads', '2', '-stream_loop', '-1', '-i', str(s['video_path']), '-loop', '1', '-i', str(pth)]
            en = f"enable='gte(t,{s['t0']:.3f})*lt(t,{s['t1']:.3f})'"
            sizing = story_fill_filter(W - 80, CARD_H)
            chain += (f"[{k}:v]fps={FPS},trim=duration={s['dur']:.4f},{sizing},setpts=PTS-STARTPTS+{s['t0']:.3f}/TB[sv{i}];"
                      f"[{last}][sv{i}]overlay=40:{CARD_Y}:{en}:eof_action=pass[c{i}];[c{i}][{k + 1}:v]overlay=40:{CARD_Y}:{en}[d{i}];")
            last, k = f'd{i}', k + 2
    fc = fc.replace(f'[0:v]fps={FPS}[bg];', chain + f'[{last}]null[bg];')
    crf = policy['video']['master_crf'] if production else 20
    bitrate = policy['audio']['master_kbps'] if production else 160
    encoded = work / 'master.mp4' if production else out
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(concat), *pres_in,
           '-loop', '1', '-i', str(lt), '-loop', '1', '-i', str(tk), '-loop', '1', '-i', str(tl), '-i', str(audio), *extra_in,
           '-filter_complex', fc, '-map', '[v]', '-map', '5:a',
           '-t', f'{total:.3f}', '-c:v', 'libx264', '-preset', 'medium', '-crf', str(crf), '-r', str(FPS),
           '-c:a', 'aac', '-b:a', f'{bitrate}k', '-movflags', '+faststart', str(encoded)]
    subprocess.run(cmd, check=True)

    probe = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
                                                'format=duration:stream=codec_type,width,height,r_frame_rate',
                                                '-of', 'json', str(encoded)]))
    duration = float(probe['format']['duration'])
    if production:
        require_bulletin_duration(duration, policy['video'], 'Encoded master')
        encoded.replace(out)
    # full decode check
    dec = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(out), '-f', 'null', '-'], capture_output=True, text=True)
    receipt = {'output': str(out.relative_to(ROOT)), 'sha256': hashlib.sha256(out.read_bytes()).hexdigest(), 'preview': a.preview,
               'duration_s': duration, 'streams': probe['streams'], 'full_decode_errors': dec.stderr.strip() or None,
               'presenter_video': str(a.presenter_video) if a.presenter_video else None, 'lip_sync': bool(a.presenter_video),
               'font_bold': font_path('bold'), 'caption_timeline': timeline, 'stories_sha256': hashlib.sha256((reel/'stories.json').read_bytes()).hexdigest(),
               'publishable': False, 'sample': a.sample, 'qa_status': 'pending human review'}
    receipt['presenter_framing']=a.presenter_framing
    receipt['presenter_crop']=a.presenter_crop
    receipt['story_ids'] = [story['id'] for story in doc['stories']]
    receipt['opening_title'] = top_news_badge(n_st) if lead_opener else top_news_title(n_st)
    receipt['narration_track_sha256'] = digest(track) if production else None
    receipt['master_crf'] = crf
    receipt['audio_bitrate_kbps'] = bitrate
    if segs[-1].get('standard_outro'):
        receipt['standard_outro_card_sha256'] = digest(ROOT / STANDARD_OUTRO_DIR / 'card.png')
    if production:
        outro_audio = segs[-1]['audio']
        outro_receipt_path = outro_audio.with_suffix('.receipt.json')
        outro_receipt = json.loads(outro_receipt_path.read_text()) if outro_receipt_path.is_file() else {}
        receipt['outro_audio'] = {'sha256': digest(outro_audio), 'source': outro_receipt.get('source'),
                                  'original_take': outro_receipt.get('original_take')}
    out.with_suffix('.receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    if a.sample or a.preview:
        shutil.copy(entries[min(40, len(entries)-1)][0], out_dir / f'{name}-frame.png')
    shutil.rmtree(work)
    print(json.dumps({k: receipt[k] for k in ('output', 'duration_s', 'full_decode_errors', 'lip_sync')}, ensure_ascii=False))

if __name__ == '__main__':
    main()
