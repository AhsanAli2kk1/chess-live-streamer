"""Native vertical 9:16 frame (1080x1920) for a YouTube vertical live stream.
Safe zones: content stays inside x 110..970 and above y~1760 so the Shorts UI (right-hand icons, bottom title) never covers it."""
import io, textwrap
import chess, chess.svg, cairosvg
from PIL import Image, ImageDraw
from .render import (font, fmt_clock, fmt_eval, arrows, best_for, winbar, draw_wp_graph, draw_flash, draw_quiz, draw_badge,
                     sq_center, draw_banner, BG, PANEL, FG, MUTED, ACCENT)
from .config import VW as W, VH as H, CHANNEL_TAG

BS, BX, BY = 860, 110, 310
_cache = {}


def _board(board, last, best=None):
    key = (board.board_fen(), last, best)
    if key not in _cache:
        if len(_cache) > 40: _cache.clear()
        svg = chess.svg.board(board, lastmove=last, size=BS, coordinates=False, arrows=arrows(best))
        _cache[key] = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=BS))).convert("RGB")
    return _cache[key]


def _fit(d, text, max_w, size, bold=True):
    while size > 20 and d.textlength(text, font=font(size, bold)) > max_w: size -= 2
    return font(size, bold)


def short(n):
    return (n.split(",")[0] if "," in n else n.split()[0]).strip()


def draw_frame_v(st, ev, lines, event, hist=None):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    for y in range(0, H, 4):                      # subtle vertical gradient
        c = int(10 * y / H); d.rectangle([0, y, W, y + 4], fill=(24 + c, 26 + c, 30 + c + 4))
    res = st["result"]; live = res == "*"
    d.rounded_rectangle([BX, 48, BX + 170, 108], 14, fill=(214, 40, 40) if live else (90, 90, 90))
    d.text((BX + 85, 78), "LIVE" if live else "FINAL", font=font(38, True), fill=(255, 255, 255), anchor="mm")
    d.text((BX + 200, 78), event, font=_fit(d, event, W - BX - 200 - 110, 34), fill=ACCENT, anchor="lm")
    d.text((W // 2, 170), f"{short(st['white'])} vs {short(st['black'])}", font=_fit(d, "x", 860, 66), fill=FG, anchor="mm")
    if st.get("opening"):
        d.text((W // 2, 218), st["opening"], font=_fit(d, st["opening"], 860, 28, False), fill=MUTED, anchor="mm")

    for name, elo, clk, y, mark in ((st["black"], st["belo"], st["bclk"], 262, "●"), (st["white"], st["welo"], st["wclk"], 1256, "○")):
        d.text((BX, y), f"{mark} {name}  {elo}", font=_fit(d, f"{name}  {elo}", 600, 38), fill=FG, anchor="lm")
        d.text((BX + BS, y), fmt_clock(clk), font=font(44, True), fill=FG, anchor="rm")
    im.paste(_board(st["board"], st["last"], best_for(st, ev)), (BX, BY))
    wp = ev.get("wp", 50.0) if ev.get("ply") is not None else 50.0
    winbar(im, (BX, 1190, BX + BS, 1220), wp)
    d = ImageDraw.Draw(im)

    d.rounded_rectangle([BX, 1300, BX + BS, 1700], 24, fill=PANEL)
    mv = st["moves_san"]
    if mv:
        n = len(mv); num = (n + 1) // 2
        d.text((BX + 30, 1345), f"{num}.{'' if n % 2 else '..'} {mv[-1]}", font=font(60, True), fill=FG, anchor="lm")
    draw_wp_graph(d, (BX + 400, 1316, BX + BS - 24, 1380), hist or st.get("hist") or [], max(24, len(mv)))
    e = fmt_eval(ev)
    status = {"1-0": "White wins", "0-1": "Black wins", "1/2-1/2": "Draw"}.get(res, "")
    line = (status + " · " if status else "") + (f"Eval {e} · " if e else "") + ("Engine: " + ev["pv"] if ev.get("pv") else "")
    if line.strip(" ·"):
        d.text((BX + 30, 1410), line, font=_fit(d, line, BS - 60, 28, False), fill=ACCENT if status else MUTED, anchor="lm")
    d.text((BX + 30, 1452), "COMMENTARY", font=font(24, True), fill=ACCENT, anchor="lm")
    rows = []
    for ln in (lines or [])[-3:]:
        rows += textwrap.wrap(ln, 42)[:2]
    y = 1490
    for r in rows[-5:]:
        d.text((BX + 30, y), r, font=font(32), fill=FG, anchor="lm"); y += 40
    if st.get("ticker"):
        d.text((W // 2, 1738), st["ticker"], font=_fit(d, st["ticker"], 880, 32, True), fill=ACCENT, anchor="mm")
    d.text((W // 2, 1788), f"{CHANNEL_TAG}  ·  live chess every day", font=font(30, True), fill=MUTED, anchor="mm")

    if st.get("badge"):
        sq, sym, kind = st["badge"]; draw_badge(im, sq_center(sq, BX, BY, BS, False), sym, kind)
    if st.get("flash"):
        draw_flash(im, (BX + 16, 1316, BX + BS - 16, 1500), *st["flash"], scale=1.45)
    if st.get("quiz"):
        draw_quiz(im, (BX + 16, 1316, BX + BS - 16, 1690), st["quiz"])
    if st.get("banner"):
        b = st["banner"]; tall = len(b) > 2 and b[2]
        draw_banner(im, (BX + 20, 480, BX + BS - 20, 480 + (560 if tall else 280)), *b, scale=1.6)
    return im
