# music_card.py - what plays, as a picture: for a speaker with a glass (a board shows it while the
# song plays, and a tap on it brings the player's buttons up).
import io
import logging
from pathlib import Path

logger = logging.getLogger('music')

BG, TEXT, DIM, ACCENT, BAR = (12, 14, 20), (236, 238, 244), (150, 156, 170), (120, 170, 255), (44, 48, 60)
_covers = {}                # track id -> a small PIL image (or None): one song's cover is read once


def _font(size):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                           # an older Pillow: its one small font
        return ImageFont.load_default()


def _fit(draw, text, font, width, lines=1):
    """The text in at most `lines` lines no wider than `width`, the last cut with an ellipsis."""
    words, out, line = str(text or '').split(), [], ''
    for w in words:
        test = f'{line} {w}'.strip()
        if draw.textlength(test, font=font) <= width or not line:
            line = test
        else:
            out.append(line)
            line = w
    out.append(line)
    if len(out) > lines:
        out = out[:lines - 1] + [' '.join(out[lines - 1:])]
    last = out[-1]
    while last and draw.textlength(last, font=font) > width:
        last = last[:-2].rstrip() + '…' if len(last) > 2 else ''
    out[-1] = last
    return [x for x in out if x]


def _cover(track, side):
    from PIL import Image
    key = (track.get('id'), side)
    if key in _covers:
        return _covers[key]
    img = None
    try:
        import music_library
        art = music_library.cover(track)
        if art is not None:
            img = Image.open(art if isinstance(art, Path) else io.BytesIO(art))
            img.draft('RGB', (side, side))      # a scan of many megapixels is read small, never whole
            img.thumbnail((side, side))
            img = img.convert('RGB')
    except Exception as e:
        logger.debug(f"[MUSIC] no cover for {track.get('title')} ({e})")
    if len(_covers) > 64:
        _covers.clear()
    _covers[key] = img
    return img


def clock(secs):
    secs = int(secs or 0)
    return f'{secs // 60}:{secs % 60:02d}'


def card(w, h, track, at=0.0, paused=False, then=''):
    """JPEG bytes, exactly w x h: the cover, the song, who it is by, how far it is."""
    from PIL import Image, ImageDraw
    img = Image.new('RGB', (w, h), BG)
    d = ImageDraw.Draw(img)
    pad = 12
    wide = w >= h
    side = min(h - 96, w // 2 - pad) if wide else min(w - 2 * pad, h - 176)
    side = max(48, side)
    art = _cover(track, side) if track else None
    if wide:
        x, y, width = (pad + side + pad if art else pad), pad + 2, (w - 2 * pad - (side + pad if art else 0))
        if art:
            img.paste(art, (pad, pad + (side - art.height) // 2))
    else:
        x, y, width = pad, pad + (side + pad if art else 0), w - 2 * pad
        if art:
            img.paste(art, ((w - art.width) // 2, pad))
    title, small, tiny = _font(24), _font(17), _font(14)
    if not track:
        d.text((pad, pad), 'Nothing is playing', fill=DIM, font=small)
    else:
        for line in _fit(d, track.get('title'), title, width, 2):
            d.text((x, y), line, fill=TEXT, font=title)
            y += 29
        y += 4
        for line in _fit(d, track.get('artist'), small, width, 2 if wide else 1):
            d.text((x, y), line, fill=ACCENT, font=small)
            y += 21
        for line in _fit(d, track.get('album'), tiny, width, 1):
            d.text((x, y + 2), line, fill=DIM, font=tiny)
        dur = float(track.get('dur') or 0)
        by = h - 58
        d.rounded_rectangle([pad, by, w - pad, by + 6], 3, fill=BAR)
        if dur > 0:
            d.rounded_rectangle([pad, by, pad + max(6, int((w - 2 * pad) * min(1.0, at / dur))), by + 6], 3, fill=ACCENT)
        d.text((pad, by + 12), ('paused  ' if paused else '') + clock(at), fill=TEXT if paused else DIM, font=tiny)
        end = clock(dur)
        d.text((w - pad - d.textlength(end, font=tiny), by + 12), end, fill=DIM, font=tiny)
        if then:
            for line in _fit(d, 'next: ' + then, tiny, w - 2 * pad, 1):
                d.text((pad, h - 22), line, fill=DIM, font=tiny)
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=80)
    return out.getvalue()
