#!/usr/bin/env python3
"""Compose an approved News for Everyday presenter with one verified story poster."""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from editorial import approved_presenter, require_verified
from render_reel import HINDI_MONTHS, font, wrap

ROOT = Path(__file__).resolve().parents[1]
SIZE = (1080, 1920)
NAVY, RED, WHITE = '#0c1930', '#d52339', '#f7f8fc'


def approved_portrait():
    policy = json.loads((ROOT / 'config/news-policy.json').read_text())['presenter']
    crop = policy.get('thumbnail_crop')
    return approved_presenter(ROOT, policy['portrait']), tuple(crop) if crop else None


def cover_art(canvas, poster, portrait, portrait_crop, mirrored=False):
    """Put the large face in the same center-safe row as the lead image."""
    with Image.open(poster) as image:
        story = ImageOps.fit(image.convert('RGB'), (500, 515), Image.Resampling.LANCZOS)
    with Image.open(portrait) as image:
        image = image.convert('RGB')
        if portrait_crop:
            image = image.crop(portrait_crop)
        presenter = ImageOps.fit(image, (450, 515),
                                 Image.Resampling.LANCZOS, centering=(.5, .35))
    artwork = Image.new('RGB', (960, 515), NAVY)
    artwork.paste(presenter, (0 if mirrored else 510, 0))
    artwork.paste(story, (460 if mirrored else 0, 0))
    draw = ImageDraw.Draw(artwork)
    divider = 450 if mirrored else 500
    draw.rectangle((divider, 0, divider + 9, 514), fill=RED)
    mask = Image.new('L', artwork.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 959, 514), radius=32, fill=255)
    canvas.paste(artwork, (60, 456), mask)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('edition', type=Path)
    parser.add_argument('--story', required=True, help='Lead story ID from stories.json')
    parser.add_argument('--headline', required=True, help='Short, verified Hindi cover line, up to two lines')
    parser.add_argument('--variant', default='cover', choices=('cover', 'cover-alt'))
    args = parser.parse_args()
    edition = args.edition.resolve()
    if edition.parent != ROOT / 'reels':
        raise SystemExit('Choose a dated edition under reels/.')
    doc = require_verified(edition)
    story = next((story for story in doc['stories'] if story['id'] == args.story), None)
    if story is None:
        raise SystemExit('Choose a verified story ID from this edition.')
    if not args.headline.strip() or '\n' in args.headline:
        raise SystemExit('Enter one short cover line.')
    poster = next((edition / 'images' / f'{args.story}.{ext}' for ext in ('png', 'jpg', 'jpeg', 'webp')
                   if (edition / 'images' / f'{args.story}.{ext}').is_file()), None)
    if not poster:
        raise SystemExit('Save the lead story poster before designing its cover.')
    target = edition / 'thumbnail' / f'{args.variant}.jpg'
    if target.exists():
        raise SystemExit(f'{target} exists. Use the other variant or archive the reviewed copy first.')

    canvas = Image.new('RGB', SIZE, NAVY)
    portrait, crop = approved_portrait()
    cover_art(canvas, poster, portrait, crop, mirrored=args.variant == 'cover-alt')
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((60, 966, 1020, 1342), radius=32, fill='#162843')
    draw.rounded_rectangle((92, 1010, 368, 1082), radius=18, fill=RED)
    draw.text((230, 1046), 'टॉप 10 खबरें', font=font('bold', 48), fill=WHITE, anchor='mm')
    draw.text((984, 1052), 'सांकेतिक चित्र' if story['image']['kind'] == 'generated' else 'स्रोत विवरण में',
              font=font('regular', 28), fill=WHITE, anchor='rm')
    headline_font = font('bold', 76)
    lines = wrap(draw, args.headline.strip(), headline_font, 860)
    if len(lines) > 2 or any(draw.textlength(line, font=headline_font) > 860 for line in lines):
        raise SystemExit('Cover headline is too long. Shorten it to fit two lines.')
    for index, line in enumerate(lines):
        draw.text((94, 1110 + 94 * index), line, font=headline_font, fill=WHITE)

    year, month, day = map(int, doc['bulletin_date'].split('-'))
    date = f'{day} {HINDI_MONTHS[month - 1]} {year}'
    logo_path = ROOT / 'branding/previews/profile-globe-mic-news-v2.png'
    brand_x = 96
    if logo_path.is_file():
        with Image.open(logo_path) as image:
            logo = image.convert('RGB').resize((79, 79), Image.Resampling.LANCZOS)
        circular = Image.new('L', logo.size)
        ImageDraw.Draw(circular).ellipse((0, 0, 78, 78), fill=255)
        canvas.paste(logo, (96, 1380), circular)
        brand_x = 194
    draw.text((brand_x, 1420), 'NEWS FOR EVERYDAY', font=font('bold', 38), fill=WHITE, anchor='lm')
    draw.text((984, 1420), date, font=font('regular', 36), fill=WHITE, anchor='rm')
    # Preserve every cover word in centered 1:1, 3:4 and 4:5 previews.
    # This is padding, not a crop of the reviewed source composition.
    safe_canvas = Image.new('RGB', SIZE, NAVY)
    safe_canvas.paste(canvas.resize((810, 1440), Image.Resampling.LANCZOS), (135, 240))
    canvas = safe_canvas
    target.parent.mkdir(exist_ok=True)
    with target.open('xb') as output:
        canvas.save(output, format='JPEG', quality=93, subsampling=0, optimize=True)
    print(target)


if __name__ == '__main__':
    main()
