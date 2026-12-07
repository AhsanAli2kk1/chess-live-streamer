"""Draw one 1280x720 frame: board, players, clocks, eval bar, moves."""
import io, textwrap
import chess, chess.svg, cairosvg
from PIL import Image, ImageDraw, ImageFont
from .config import W, H, CHANNEL_TAG

FD = "/usr/share/fonts/truetype/dejavu/"
def font(sz, bold=False):
    try:
        return ImageFont.truetype(FD + ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"), sz)
    except OSError:
        return ImageFont.load_default()

BG, PANEL, FG, MUTED, ACCENT = (24, 26, 30), (36, 39, 45), (240, 240, 240), (150, 155, 165), (255, 196, 61)
BOARD = 560
_cache = {}


def board_img(board, last, best=None):
    key = (board.board_fen(), last, best)
    if key not in _cache:
        if len(_cache) > 50: _cache.clear()
        svg = chess.svg.board(board, lastmove=last, size=BOARD, coordinates=True, arrows=arrows(best))
        png = cairosvg.svg2png(bytestring=svg.encode(), output_width=BOARD, output_height=BOARD)
        _cache[key] = Image.open(io.BytesIO(png)).convert("RGB")
    return _cache[key]


def arrows(best):
    """Green arrow for the engine's best move (uci string) or none."""
    if not best: return []
    try:
        m = chess.Move.from_uci(best)
        return [chess.svg.Arrow(m.from_square, m.to_square, color="#15a05acc")]
    except Exception:
        return []


def best_for(st, ev):
    """Best-move arrow only when the engine result belongs to the position on the board."""
    return ev.get("best") if ev.get("ply") == len(st["moves_san"]) else None


def draw_graph(d, box, hist, total=24):
    x0, y0, x1, y1 = box; w, h = x1 - x0, y1 - y0; mid = y0 + h // 2
    d.rectangle(box, fill=(26, 28, 33)); d.line([(x0, mid), (x1, mid)], fill=(70, 74, 84))
    pts = sorted((hist or {}).items())
    if len(pts) < 2: return
    span = max(total, pts[-1][0])
    xy = [(x0 + p / span * w, mid - max(-250, min(250, v)) / 250 * (h / 2 - 2)) for p, v in pts]
    d.polygon([(xy[0][0], mid)] + xy + [(xy[-1][0], mid)], fill=(110, 116, 128))
    d.line(xy, fill=ACCENT, width=2)


def fmt_clock(s):
    if s is None: return "--:--"
    s = int(s); return f"{s//3600}:{s%3600//60:02d}:{s%60:02d}"


def fmt_eval(ev):
    if ev.get("mate") is not None: return f"M{abs(ev['mate'])}" if ev["mate"] else "0.0"
    if ev.get("cp") is None: return ""
    return f"{ev['cp']/100:+.1f}"


def bar_fraction(ev):
    if ev.get("mate") is not None: return 1.0 if ev["mate"] > 0 else 0.0
    if ev.get("cp") is None: return 0.5
    return max(0.02, min(0.98, 0.5 + ev["cp"] / 1600))


def draw_frame(st, ev, lines=None, hist=None):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    d.text((30, 12), st["event"], font=font(26, True), fill=ACCENT)
    bx, by = 30, 88
    for name, elo, clk, y, mark in ((st["black"], st["belo"], st["bclk"], 52, "●"), (st["white"], st["welo"], st["wclk"], 654, "○")):
        d.text((bx, y), f"{mark} {name}  {elo}", font=font(22, True), fill=FG)
        d.text((bx + BOARD, y), fmt_clock(clk), font=font(22, True), fill=FG, anchor="ra")
    im.paste(board_img(st["board"], st["last"], best_for(st, ev)), (bx, by))
    ex = bx + BOARD + 12
    frac = bar_fraction(ev)
    d.rectangle([ex, by, ex + 16, by + BOARD], fill=(30, 30, 30))
    d.rectangle([ex, by + int(BOARD * (1 - frac)), ex + 16, by + BOARD], fill=(235, 235, 235))
    px = 640
    d.rounded_rectangle([px, 52, W - 30, H - 24], 14, fill=PANEL)
    y = 68
    res = st["result"]
    status = {"1-0": "White wins", "0-1": "Black wins", "1/2-1/2": "Draw"}.get(res, "LIVE")
    d.text((px + 20, y), status, font=font(34, True), fill=(255, 90, 90) if res == "*" else ACCENT)
    if st.get("opening"):
        ox = px + 20 + d.textlength(status, font=font(34, True)) + 24
        d.text((ox, y + 14), st["opening"], font=fit_font(d, st["opening"], W - 50 - ox, 20), fill=MUTED)
    y += 52
    e = fmt_eval(ev)
    if e:
        d.text((px + 20, y), f"Engine {e}", font=font(26, True), fill=FG)
        d.text((px + 20, y + 34), ev.get("pv", ""), font=font(18), fill=MUTED); y += 74
        if hist and len(hist) >= 2:
            draw_graph(d, (px + 20, y, W - 50, y + 62), hist, max(24, len(st["moves_san"]))); y += 72
    mv = st["moves_san"]
    pairs = [(i // 2 + 1, mv[i], mv[i + 1] if i + 1 < len(mv) else "") for i in range(0, len(mv), 2)][-5:]
    for n, w, b in pairs:
        d.text((px + 20, y), f"{n}.", font=font(22), fill=MUTED)
        d.text((px + 80, y), w, font=font(22, True), fill=FG)
        d.text((px + 230, y), b, font=font(22, True), fill=FG); y += 30
    if lines:
        d.text((px + 20, 452), "COMMENTARY", font=font(16, True), fill=ACCENT)
        yy = 480
        for ln in lines[-3:]:
            for part in textwrap.wrap(ln, 46)[:2]:
                d.text((px + 20, yy), part, font=font(20), fill=FG); yy += 25
            yy += 4
    d.text((px + 20, H - 62), f"Live commentary & analysis • {CHANNEL_TAG}", font=font(18), fill=MUTED)
    d.text((px + 20, H - 40), "Unofficial · moves via Lichess broadcast", font=font(14), fill=MUTED)
    if st.get("banner"):
        draw_banner(im, (50, 300, 570, 450), *st["banner"])
    return im


def fit_font(d, text, max_w, size, bold=False):
    while size > 12 and d.textlength(text, font=font(size, bold)) > max_w: size -= 1
    return font(size, bold)


def waiting_frame(msg):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    d.text((W // 2, H // 2), msg, font=font(40, True), fill=FG, anchor="mm")
    return im


def draw_banner(im, box, title, sub=""):
    """Big result banner over the board ('Sindarov wins', 'Draw', 'Next game starting soon')."""
    d = ImageDraw.Draw(im, "RGBA")
    x0, y0, x1, y1 = box; cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    d.rounded_rectangle(box, 26, fill=(8, 8, 12, 235), outline=ACCENT, width=5)
    d.text((cx, cy - (24 if sub else 0)), title, font=fit_font(d, title, (x1 - x0) - 50, 76, True), fill=ACCENT, anchor="mm")
    if sub:
        d.text((cx, cy + 46), sub, font=font(32), fill=FG, anchor="mm")
