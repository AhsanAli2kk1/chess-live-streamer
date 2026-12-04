"""1280x720 thumbnail for a live broadcast: names, ratings, LIVE badge, event, board."""
import io, textwrap
import chess.svg, cairosvg
from PIL import Image, ImageDraw
from .render import font, FG, MUTED, ACCENT
from .config import CHANNEL_TAG

W, H = 1280, 720


def short(n):
    n = n or "?"
    return (n.split(",")[0] if "," in n else n.split()[0]).strip()


def fit(d, text, max_w, size, bold=True, min_size=40):
    while size > min_size and d.textlength(text, font=font(size, bold)) > max_w:
        size -= 4
    return font(size, bold)


def make_thumbnail(st, event, out="thumb.jpg"):
    im = Image.new("RGB", (W, H), (22, 24, 28)); d = ImageDraw.Draw(im)
    for y in range(H):  # subtle vertical gradient
        c = 22 + int(22 * y / H); d.line([(0, y), (W, y)], fill=(c, c + 2, c + 8))
    d.rectangle([0, 0, 14, H], fill=ACCENT)

    # board on the right
    bs = 520
    svg = chess.svg.board(st["board"], lastmove=st.get("last"), size=bs, coordinates=False)
    board = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=bs))).convert("RGB")
    d.rounded_rectangle([716, 86, 716 + bs + 16, 86 + bs + 16], 18, fill=(60, 64, 72))
    im.paste(board, (724, 94))

    # LIVE badge
    d.rounded_rectangle([50, 50, 230, 118], 14, fill=(214, 40, 40))
    d.ellipse([68, 73, 90, 95], fill=(255, 255, 255))
    d.text((104, 84), "LIVE", font=font(44, True), fill=(255, 255, 255), anchor="lm")

    # event (wrapped, small)
    y = 140
    for line in textwrap.wrap(event, 32)[:2]:
        d.text((50, y), line, font=font(30, True), fill=ACCENT); y += 40

    # names
    wn, bn = short(st["white"]).upper(), short(st["black"]).upper()
    f1, f2 = fit(d, wn, 620, 130), fit(d, bn, 620, 130)
    d.text((50, 285), wn, font=f1, fill=FG)
    d.text((50, 285 + 130), "vs", font=font(46), fill=MUTED)
    d.text((50, 285 + 185), bn, font=f2, fill=FG)
    d.text((50, 640), f"{st.get('welo','')} vs {st.get('belo','')}   ·   Live analysis   ·   {CHANNEL_TAG}",
           font=font(26), fill=MUTED)
    im.save(out, "JPEG", quality=90)
    return out
