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
    if ev.get("wp") is not None and ev.get("ply") is not None:
        return max(0.02, min(0.98, ev["wp"] / 100))
    if ev.get("mate") is not None: return 1.0 if ev["mate"] > 0 else 0.0
    if ev.get("cp") is None: return 0.5
    return max(0.02, min(0.98, 0.5 + ev["cp"] / 1600))


KIND = {"bad": (255, 80, 80), "warn": (255, 170, 60), "great": (0, 205, 255)}


def sq_center(sq, bx, by, size, coords):
    """Pixel centre of a square on a board drawn by chess.svg at (bx, by) with the given pixel size (white at the bottom)."""
    m = 0.05 * size if coords else 0
    q = (size - 2 * m) / 8
    return bx + m + (chess.square_file(sq) + 0.5) * q, by + m + (7 - chess.square_rank(sq) + 0.5) * q, q


def draw_badge(im, centre, sym, kind):
    """Round '!!' / '??' / '?' badge on the top-right corner of a square (like Chess.com move reviews)."""
    x, y, q = centre
    d = ImageDraw.Draw(im, "RGBA"); r = max(12, int(q * 0.30)); cx, cy = x + q * 0.34, y - q * 0.34
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=KIND[kind] + (255,), outline=(255, 255, 255, 255), width=2)
    d.text((cx, cy), sym, font=font(int(r * 1.15), True), fill=(255, 255, 255), anchor="mm")


def winbar(im, box, wp):
    """Win-chance bar: white share on the left, black on the right; percentages are written above it so they are always readable."""
    d = ImageDraw.Draw(im); x0, y0, x1, y1 = box; w = x1 - x0
    d.rounded_rectangle(box, 7, fill=(18, 18, 22), outline=(70, 74, 84), width=1)
    cut = x0 + int(w * max(0.0, min(100.0, wp)) / 100)
    if cut > x0 + 4:
        d.rounded_rectangle([x0, y0, cut, y1], 7, fill=(238, 238, 238))
    fs = max(16, int((y1 - y0) * 0.78)); ty = y0 - 4
    d.text((x0, ty), f"White {wp:.0f}%", font=font(fs, True), fill=(238, 238, 238), anchor="ls")
    d.text(((x0 + x1) // 2, ty), "WIN CHANCE", font=font(max(12, fs - 6), True), fill=MUTED, anchor="ms")
    d.text((x1, ty), f"{100 - wp:.0f}% Black", font=font(fs, True), fill=(238, 238, 238), anchor="rs")


def draw_wp_graph(d, box, hist, total=24):
    """Win-chance history (white's chance, 0-100%) over the moves played so far."""
    x0, y0, x1, y1 = box; w, h = x1 - x0, y1 - y0; mid = y0 + h // 2
    d.rectangle(box, fill=(26, 28, 33)); d.line([(x0, mid), (x1, mid)], fill=(70, 74, 84))
    pts = sorted(hist or [])
    if len(pts) < 2: return
    span = max(total, pts[-1][0])
    xy = [(x0 + p / span * w, y1 - 2 - v / 100 * (h - 4)) for p, v in pts]
    d.polygon([(xy[0][0], mid)] + xy + [(xy[-1][0], mid)], fill=(110, 116, 128))
    d.line(xy, fill=ACCENT, width=2)


def draw_flash(im, box, title, sub, kind, scale=1.0):
    """Dramatic banner for a blunder / mistake / brilliant move."""
    d = ImageDraw.Draw(im, "RGBA"); x0, y0, x1, y1 = box; cx = (x0 + x1) // 2; col = KIND[kind]
    d.rounded_rectangle(box, 22, fill=(8, 8, 12, 238), outline=col, width=6)
    d.text((cx, y0 + (y1 - y0) * 0.38), title, font=fit_font(d, title, (x1 - x0) - 40, int(64 * scale), True), fill=col, anchor="mm")
    d.text((cx, y0 + (y1 - y0) * 0.78), sub, font=fit_font(d, sub, (x1 - x0) - 40, int(24 * scale)), fill=FG, anchor="mm")


def draw_quiz(im, box, quiz):
    """'Guess the move' card with a countdown bar."""
    d = ImageDraw.Draw(im, "RGBA"); x0, y0, x1, y1 = box; cx = (x0 + x1) // 2; w = x1 - x0
    d.rounded_rectangle(box, 20, fill=(10, 14, 40, 245), outline=ACCENT, width=5)
    d.text((cx, y0 + (y1 - y0) * 0.20), "GUESS THE MOVE!", font=fit_font(d, "GUESS THE MOVE!", w - 40, 52, True), fill=ACCENT, anchor="mm")
    d.text((cx, y0 + (y1 - y0) * 0.45), f"{quiz['side']} to play - what would you play?", font=fit_font(d, "x" * 34, w - 40, 26), fill=FG, anchor="mm")
    frac = max(0.0, min(1.0, quiz["left"] / max(quiz["total"], 0.1)))
    bx0, bx1, by0, by1 = x0 + 30, x1 - 30, y0 + (y1 - y0) * 0.64, y0 + (y1 - y0) * 0.64 + 18
    d.rounded_rectangle([bx0, by0, bx1, by1], 9, fill=(40, 44, 64)); d.rounded_rectangle([bx0, by0, bx0 + (bx1 - bx0) * frac, by1], 9, fill=ACCENT)
    d.text((cx, y0 + (y1 - y0) * 0.86), f"Type your move in the chat!   {quiz['left']:.0f}s", font=fit_font(d, "x" * 34, w - 40, 24, True), fill=FG, anchor="mm")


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
    y = 66
    res = st["result"]
    status = {"1-0": "White wins", "0-1": "Black wins", "1/2-1/2": "Draw"}.get(res, "LIVE")
    d.text((px + 20, y), status, font=font(34, True), fill=(255, 90, 90) if res == "*" else ACCENT)
    if st.get("opening"):
        ox = px + 20 + d.textlength(status, font=font(34, True)) + 24
        d.text((ox, y + 14), st["opening"], font=fit_font(d, st["opening"], W - 50 - ox, 20), fill=MUTED)
    wp = ev.get("wp", 50.0) if ev.get("ply") is not None else 50.0
    winbar(im, (px + 20, 138, W - 50, 160), wp)
    d = ImageDraw.Draw(im)
    e = fmt_eval(ev)
    if e:
        d.text((px + 20, 168), f"Eval {e}   {ev.get('pv', '')}", font=fit_font(d, f"Eval {e}   {ev.get('pv', '')}", W - 70 - px, 17), fill=MUTED)
    draw_wp_graph(d, (px + 20, 198, W - 50, 258), st.get("hist") or [], max(24, len(st["moves_san"])))
    mv = st["moves_san"]; y = 270
    pairs = [(i // 2 + 1, mv[i], mv[i + 1] if i + 1 < len(mv) else "") for i in range(0, len(mv), 2)][-5:]
    for n, w, b in pairs:
        d.text((px + 20, y), f"{n}.", font=font(22), fill=MUTED)
        d.text((px + 80, y), w, font=font(22, True), fill=FG)
        d.text((px + 230, y), b, font=font(22, True), fill=FG); y += 29
    if lines:
        d.text((px + 20, 428), "COMMENTARY", font=font(16, True), fill=ACCENT)
        yy = 452
        for ln in lines[-3:]:
            for part in textwrap.wrap(ln, 46)[:2]:
                d.text((px + 20, yy), part, font=font(20), fill=FG); yy += 24
            yy += 4
    if st.get("ticker"):
        d.text((px + 20, 646), st["ticker"], font=fit_font(d, st["ticker"], W - 70 - px, 21, True), fill=ACCENT)
    d.text((px + 20, 676), f"{CHANNEL_TAG}  ·  unofficial, moves via Lichess broadcast", font=font(14), fill=MUTED)
    # drama on top of the board
    if st.get("badge"):
        sq, sym, kind = st["badge"]; draw_badge(im, sq_center(sq, bx, by, BOARD, True), sym, kind)
    if st.get("flash"):
        draw_flash(im, (px + 16, 262, W - 46, 400), *st["flash"])
    if st.get("quiz"):
        draw_quiz(im, (px + 16, 262, W - 46, 440), st["quiz"])
    if st.get("banner"):
        draw_banner(im, (46, 215, 574, 215 + (330 if len(st["banner"]) > 2 and st["banner"][2] else 160)), *st["banner"])
    return im


def fit_font(d, text, max_w, size, bold=False):
    while size > 12 and d.textlength(text, font=font(size, bold)) > max_w: size -= 1
    return font(size, bold)


def waiting_frame(msg):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    d.text((W // 2, H // 2), msg, font=font(40, True), fill=FG, anchor="mm")
    return im


def draw_banner(im, box, title, sub="", lines=(), scale=1.0):
    """Result card over the board: who won + match stats ('Next game starting soon' uses it too)."""
    d = ImageDraw.Draw(im, "RGBA")
    x0, y0, x1, y1 = box; cx = (x0 + x1) // 2
    d.rounded_rectangle(box, 26, fill=(8, 8, 12, 238), outline=ACCENT, width=5)
    d.text((cx, y0 + 52 * scale), title, font=fit_font(d, title, (x1 - x0) - 50, int(70 * scale), True), fill=ACCENT, anchor="mm")
    if sub:
        d.text((cx, y0 + 108 * scale), sub, font=font(int(30 * scale)), fill=FG, anchor="mm")
    yy = y0 + 160 * scale
    for ln in lines or ():
        d.text((cx, yy), ln, font=fit_font(d, ln, (x1 - x0) - 40, int(24 * scale)), fill=FG, anchor="mm"); yy += 40 * scale
