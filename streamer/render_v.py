"""Native vertical 9:16 frame (1080x1920) for a YouTube vertical live stream.
Safe zones: content stays inside x 110..970 and above y~1700 so the Shorts UI (right-hand icons, bottom title) never covers it."""
import io, textwrap
import chess, chess.svg, cairosvg
from PIL import Image, ImageDraw
from .render import font, fmt_clock, fmt_eval, bar_fraction, arrows, best_for, draw_graph, draw_banner, BG, PANEL, FG, MUTED, ACCENT
from .config import VW as W, VH as H, CHANNEL_TAG

BS, BX = 860, 110
_cache = {}


def _board(board, last, best=None):
    key = (board.board_fen(), last, best)
    if key not in _cache:
        if len(_cache) > 40: _cache.clear()
        svg = chess.svg.board(board, lastmove=last, size=BS, coordinates=False, arrows=arrows(best))
        _cache[key] = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=BS))).convert("RGB")
    return _cache[key]


def _fit(d, text, max_w, size, bold=True):
    while size > 24 and d.textlength(text, font=font(size, bold)) > max_w: size -= 2
    return font(size, bold)


def short(n):
    return (n.split(",")[0] if "," in n else n.split()[0]).strip()


def draw_frame_v(st, ev, lines, event, hist=None):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    for y in range(0, H, 4):                      # subtle vertical gradient
        c = int(10 * y / H); d.rectangle([0, y, W, y + 4], fill=(24 + c, 26 + c, 30 + c + 4))
    res = st["result"]
    live = res == "*"
    d.rounded_rectangle([BX, 48, BX + 170, 108], 14, fill=(214, 40, 40) if live else (90, 90, 90))
    d.text((BX + 85, 78), "LIVE" if live else "FINAL", font=font(38, True), fill=(255, 255, 255), anchor="mm")
    d.text((BX + 200, 78), event, font=_fit(d, event, W - BX - 200 - 110, 34), fill=ACCENT, anchor="lm")
    d.text((W // 2, 170), f"{short(st['white'])} vs {short(st['black'])}", font=_fit(d, "x" * 1, 860, 66), fill=FG, anchor="mm")

    for name, elo, clk, y, mark in ((st["black"], st["belo"], st["bclk"], 262, "●"), (st["white"], st["welo"], st["wclk"], 1238, "○")):
        d.text((BX, y), f"{mark} {name}  {elo}", font=_fit(d, f"{name}  {elo}", 600, 38), fill=FG, anchor="lm")
        d.text((BX + BS, y), fmt_clock(clk), font=font(44, True), fill=FG, anchor="rm")
    im.paste(_board(st["board"], st["last"], best_for(st, ev)), (BX, 310))
    if st.get("opening"):
        d.text((W // 2, 218), st["opening"], font=_fit(d, st["opening"], 860, 28, False), fill=MUTED, anchor="mm")
    f = bar_fraction(ev)
    d.rectangle([BX, 1184, BX + BS, 1200], fill=(30, 30, 30)); d.rectangle([BX, 1184, BX + int(BS * f), 1200], fill=(235, 235, 235))

    d.rounded_rectangle([BX, 1290, BX + BS, 1700], 24, fill=PANEL)
    status = {"1-0": "White wins", "0-1": "Black wins", "1/2-1/2": "Draw"}.get(res, "")
    mv = st["moves_san"]
    if mv:
        n = len(mv); num = (n + 1) // 2
        d.text((BX + 30, 1335), f"{num}.{'' if n % 2 else '..'} {mv[-1]}", font=font(64, True), fill=FG, anchor="lm")
    e = fmt_eval(ev)
    if hist and len(hist) >= 2:
        draw_graph(d, (BX + 440, 1305, BX + BS - 24, 1375), hist, max(24, len(mv)))
    line = (status + " · " if status else "") + (f"Eval {e} · " if e else "") + ("Engine: " + ev["pv"] if ev.get("pv") else "")
    if line.strip(" ·"):
        d.text((BX + 30, 1405), line, font=_fit(d, line, BS - 60, 28, False), fill=ACCENT if status else MUTED, anchor="lm")
    d.text((BX + 30, 1445), "COMMENTARY", font=font(24, True), fill=ACCENT, anchor="lm")
    rows = []
    for ln in (lines or [])[-3:]:
        rows += textwrap.wrap(ln, 42)[:2]
    y = 1485
    for r in rows[-5:]:
        d.text((BX + 30, y), r, font=font(32), fill=FG, anchor="lm"); y += 40
    d.text((W // 2, 1780), f"Live analysis • {CHANNEL_TAG}", font=font(34, True), fill=MUTED, anchor="mm")
    if st.get("banner"):
        draw_banner(im, (140, 640, 940, 860), *st["banner"])
    return im
