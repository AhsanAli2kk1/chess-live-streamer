"""Broadcast-style 1280x720 thumbnail: player photos, GAME banner, VS, flags, LIVE button.
Player photos / names / flags come from assets/players.json + assets/players/*.jpg (add your own)."""
import io, json, os, random, re, textwrap
import chess, chess.svg, cairosvg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from .config import CHANNEL_TAG

W, H = 1280, 720
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")
FD = "/usr/share/fonts/truetype/dejavu/"
YELLOW, RED, GOLD = (255, 204, 20), (226, 24, 24), (232, 186, 60)


def F(name, size):
    try:
        return ImageFont.truetype(FD + name, size)
    except OSError:
        return ImageFont.load_default()

BOLDI = lambda s: F("DejaVuSans-BoldOblique.ttf", s)
BOLD = lambda s: F("DejaVuSans-Bold.ttf", s)
SERIF = lambda s: F("DejaVuSerif-Bold.ttf", s)


def short(n):
    n = n or "?"
    return (n.split(",")[0] if "," in n else n.split()[0]).strip()


def load_players():
    try:
        return json.load(open(os.path.join(HERE, "players.json")))
    except Exception:
        return {}


CREDITS = []   # photo credit lines collected while building a thumbnail (added to the broadcast description)


def player_info(name, elo, players, fide=None):
    key = short(name).lower()
    p = dict(players.get(key, {}))
    p.setdefault("display", short(name).upper())
    p.setdefault("country", f"ELO {elo}" if elo else "")
    p.setdefault("flag", ""); p.setdefault("priority", 0)
    ph = p.get("photo")
    p["photo_img"] = Image.open(os.path.join(HERE, "players", ph)).convert("RGB") if ph and os.path.exists(os.path.join(HERE, "players", ph)) else None
    if p["photo_img"] is None:                       # no photo of ours: look for a free-licensed portrait (Wikimedia Commons)
        try:
            from . import photos
            got = photos.get_photo(name, fide)
            if got:
                p["photo_img"] = got[0]; CREDITS.append(got[1])
        except Exception as e:
            print("player photo lookup failed:", type(e).__name__, str(e)[:100])
    return p


# ---------- flags ----------
def flag_img(code, w=64, h=42):
    if not code: return None
    im = Image.new("RGB", (w, h), (255, 255, 255)); d = ImageDraw.Draw(im)
    if code == "in":
        d.rectangle([0, 0, w, h // 3], fill=(255, 153, 51)); d.rectangle([0, 2 * h // 3, w, h], fill=(19, 136, 8))
        cx, cy, r = w // 2, h // 2, h // 6
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(0, 0, 128), width=2)
        for a in range(0, 360, 30):
            import math; d.line([cx, cy, cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))], fill=(0, 0, 128))
        return im
    if code == "uz":
        u = h / 8
        d.rectangle([0, 0, w, 3 * u], fill=(0, 175, 202)); d.rectangle([0, 3 * u, w, 3.4 * u], fill=(206, 17, 38))
        d.rectangle([0, 4.6 * u, w, 5 * u], fill=(206, 17, 38)); d.rectangle([0, 5 * u, w, h], fill=(30, 181, 58))
        r = 1.2 * u; d.ellipse([w * .12 - r, 1.5 * u - r, w * .12 + r, 1.5 * u + r], fill=(255, 255, 255))
        d.ellipse([w * .12 - r + 3, 1.5 * u - r, w * .12 + r + 3, 1.5 * u + r - 0], fill=(0, 175, 202))
        for i in range(3):
            d.ellipse([w * .4 + i * 7, 0.9 * u, w * .4 + i * 7 + 3, 0.9 * u + 3], fill=(255, 255, 255))
        return im
    try:  # other countries: fetch from flagcdn at run time (needs internet; skipped quietly if unavailable)
        import requests
        r = requests.get(f"https://flagcdn.com/w160/{code}.png", timeout=8); r.raise_for_status()
        return Image.open(io.BytesIO(r.content)).convert("RGB").resize((w, h))
    except Exception:
        return None


# ---------- drawing helpers ----------
def brush(d, x0, y0, x1, y1, fill, seed=1, jag=5):
    """Rough 'brush stroke' rectangle."""
    rnd = random.Random(seed); pts = []
    n = max(6, int((x1 - x0) / 22))
    for i in range(n + 1): pts.append((x0 + (x1 - x0) * i / n, y0 + rnd.uniform(-jag, jag)))
    for i in range(n, -1, -1): pts.append((x0 + (x1 - x0) * i / n, y1 + rnd.uniform(-jag, jag)))
    d.polygon(pts, fill=fill)


def fit(d, text, max_w, make, size):
    while size > 24 and d.textlength(text, font=make(size)) > max_w: size -= 2
    return make(size)


def fade_paste(canvas, photo, x, y, size, side):
    ph = photo.copy(); ph.thumbnail((size, size)); w, h = ph.size
    a = np.ones((h, w), dtype=np.float32)
    ramp = np.clip(np.linspace(1.6, 0, w), 0, 1) if side == "left" else np.clip(np.linspace(0, 1.6, w), 0, 1)
    a = a * ramp[None, :] * np.clip(np.linspace(1, 1, h), 0, 1)[:, None]
    mask = Image.fromarray((a * 255).astype("uint8"))
    canvas.paste(ph, (x if side == "left" else W - w, y), mask)


def piece_img(sym_color, size):
    svg = chess.svg.piece(chess.Piece(chess.KING, sym_color), size=size)
    return Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=size))).convert("RGBA")


def make_thumbnail(st, tour, rnd, out="thumb.jpg"):
    players = load_players(); CREDITS.clear()
    a = player_info(st["white"], st.get("welo", ""), players, st.get("wfide"))
    b = player_info(st["black"], st.get("belo", ""), players, st.get("bfide"))
    left, right = (a, b) if a["priority"] >= b["priority"] else (b, a)

    # background: deep blue + glow
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    glow = np.exp(-(((xx - 640) / 520) ** 2 + ((yy - 330) / 330) ** 2))
    base = np.stack([6 + 22 * glow, 14 + 50 * glow, 46 + 120 * glow], -1)
    im = Image.fromarray(np.clip(base, 0, 255).astype("uint8")).convert("RGB")

    # player photos (or initials panel)
    for p, side in ((left, "left"), (right, "right")):
        if p["photo_img"] is not None:
            fade_paste(im, p["photo_img"], 0, 0, 450, side)
        else:
            d0 = ImageDraw.Draw(im); ini = "".join(w[0] for w in p["display"].split()[:2])
            f = BOLDI(190); tw = d0.textlength(ini, font=f)
            d0.text(((230 if side == "left" else 1050) - tw / 2, 130), ini, font=f, fill=(40, 70, 140))
    d = ImageDraw.Draw(im, "RGBA")

    # event header (center top)
    logo = os.path.join(HERE, "logo.png")
    year = re.search(r"\b20\d\d\b", tour or ""); year = year.group(0) if year else ""
    name = re.sub(r"\b20\d\d\b", "", tour or "LIVE CHESS").upper().replace("FIDE ", "FIDE  ").strip()
    if os.path.exists(logo):
        lg = Image.open(logo).convert("RGBA"); lg.thumbnail((420, 120)); im.paste(lg, (640 - lg.width // 2, 18), lg)
    else:
        y = 22
        for ln in textwrap.wrap(name, 22)[:3]:
            d.text((640, y), ln, font=fit(d, ln, 400, SERIF, 32), fill=(255, 255, 255), anchor="ma"); y += 38
        if year: d.text((640, y), year, font=SERIF(46), fill=GOLD, anchor="ma")

    # GAME / ROUND banner
    label = (rnd or "").upper() or "LIVE"
    label = re.sub(r"^QUARTI ", "", label)
    brush(d, 440, 168, 840, 262, YELLOW, seed=3)
    d.text((643, 217), label, font=fit(d, label, 360, BOLDI, 84), fill=(0, 0, 0), anchor="mm")

    # name banners
    for p, side in ((left, "left"), (right, "right")):
        xs = (lambda x: x) if side == "left" else (lambda x: W - x)
        d.polygon([(xs(0), 430), (xs(530), 420), (xs(505), 510), (xs(0), 520)], fill=(8, 8, 10, 235))
        d.line([(xs(0), 421), (xs(530), 411)], fill=(255, 150, 0), width=5)
        cx = 255 if side == "left" else W - 255
        d.text((cx, 470), p["display"], font=fit(d, p["display"], 470, BOLDI, 78), fill=(255, 255, 255), anchor="mm")
        d.polygon([(xs(70), 516), (xs(480), 512), (xs(455), 566), (xs(70), 570)], fill=YELLOW)
        fl = flag_img(p["flag"], 64, 42); fx = 92 if side == "left" else W - 92 - 64
        if fl: im.paste(fl, (fx, 524))
        tx = 175 if side == "left" else W - 175
        d.text((tx, 543), p["country"], font=fit(d, p["country"], 260 if fl else 380, BOLDI, 36), fill=(0, 0, 0),
               anchor="lm" if side == "left" else "rm") if fl else d.text((cx - 20, 543), p["country"], font=fit(d, p["country"], 380, BOLDI, 36), fill=(0, 0, 0), anchor="mm")

    # pieces
    for col, x in ((chess.WHITE, 330), (chess.BLACK, 800)):
        pc = piece_img(col, 150); im.paste(pc, (x, 590), pc)
    d = ImageDraw.Draw(im, "RGBA")

    # VS
    d.text((640, 392), "VS", font=BOLDI(150), fill=YELLOW, anchor="mm", stroke_width=9, stroke_fill=(190, 20, 20))

    # LIVE button + signal arcs
    for s in (-1, 1):
        for i, r in enumerate((20, 34, 48)):
            cx = 640 + s * 215
            d.arc([cx - r, 610 - r, cx + r, 610 + r], 300 if s < 0 else 120, 60 if s < 0 else 240, fill=(240, 30, 30), width=5)
    d.rounded_rectangle([455, 560, 825, 668], 30, fill=RED, outline=(255, 255, 255), width=5)
    d.polygon([(500, 586), (500, 642), (550, 614)], fill=(255, 255, 255))
    d.text((690, 614), "LIVE", font=BOLDI(84), fill=(255, 255, 255), anchor="mm")

    # WATCH LIVE banner (bottom right) + handle (bottom left)
    d.polygon([(985, 640), (1280, 622), (1280, 716), (965, 716)], fill=(214, 20, 20))
    d.text((1125, 662), "WATCH LIVE", font=BOLDI(32), fill=(255, 255, 255), anchor="mm")
    d.text((1125, 696), label, font=fit(d, label, 250, BOLDI, 42), fill=YELLOW, anchor="mm")
    d.text((28, 690), CHANNEL_TAG, font=BOLD(30), fill=(255, 255, 255), anchor="lm", stroke_width=3, stroke_fill=(0, 0, 0))

    im.save(out, "JPEG", quality=92)
    return out
