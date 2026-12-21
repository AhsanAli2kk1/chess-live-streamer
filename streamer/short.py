"""Make a vertical (1080x1920) YouTube Short replaying a game from a PGN (any game, ~1 minute).

  python -m streamer.short samples/game7.pgn game7_short.mp4
Eval bar: uses [%eval] from the PGN if present, else Stockfish. Captions: long thinks ([%emt] or clock deltas),
time scrambles (<5 min), and the biggest eval swing if it is >= 1.5 pawns.
"""
import io, os, re, shutil, subprocess, sys, tempfile
import chess, chess.pgn, chess.svg, chess.engine, cairosvg
from PIL import Image, ImageDraw
from .render import font, fmt_clock, bar_fraction, fmt_eval, BG, FG, MUTED, ACCENT
from .config import CHANNEL_TAG

W, H, BS = 1080, 1920, 1000
TARGET_S = 58.0  # whole video, stays inside the 60s Shorts sweet spot
ORANGE, RED = (255, 150, 90), (255, 90, 90)
MUSIC_GAIN = 0.9
TITLE = None   # set by main() for any event, e.g. "TATA STEEL 2027 · ROUND 7"


def pick_music(g):
    """A punchy track for the Short: assets/music_shorts first, else the stream tracks; varies by game."""
    import glob, random
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")
    files = sorted(f for d in ("music_shorts", "music") for ext in ("m4a", "mp3", "wav", "ogg")
                   for f in glob.glob(os.path.join(base, d, f"*.{ext}")))
    shorts = [f for f in files if "music_shorts" in f]
    pool = shorts or files
    if not pool: return None
    h = g.headers
    return random.Random(f"{h.get('White')}{h.get('Black')}{h.get('Round')}").choice(pool)


def short_name(n):
    return n.split(",")[0].strip() if "," in n else n.split()[0]


def game_no(h):
    m = re.match(r"\d+", h.get("Round", ""))
    return str(int(m[0])) if m else "?"


def comment_text(node):
    """All comments of a PGN node (python-chess 1.x: .comment, 2.x: .comments)."""
    c = getattr(node, "comments", None)
    return " ".join(c) if c else (getattr(node, "comment", "") or "")


def emt_seconds(node):
    m = re.search(r"\[%emt (\d+):(\d+):(\d+)\]", comment_text(node))
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) if m else None


def pgn_eval(node):
    m = re.search(r"\[%eval (#?-?[\d.]+)\]", comment_text(node))
    if not m: return None
    v = m[1]
    if v.startswith("#"): return {"cp": None, "mate": int(v[1:])}
    return {"cp": round(float(v) * 100), "mate": None}


def sf_analyse(boards):
    sf = shutil.which("stockfish") or ("/usr/games/stockfish" if os.path.exists("/usr/games/stockfish") else None)
    if not sf: return [None] * len(boards)
    eng, out = chess.engine.SimpleEngine.popen_uci(sf), []
    for b in boards:
        s = eng.analyse(b, chess.engine.Limit(time=0.4))["score"].white()
        out.append({"cp": s.score(), "mate": s.mate()})
    eng.quit(); return out


def val(ev):
    if ev is None: return 0
    return (10000 if ev["mate"] > 0 else -10000) if ev["mate"] is not None else max(-1500, min(1500, ev["cp"]))


def think_seconds(i, nodes, prev_clk, fast=False):
    """Think time for ply i (1-based): [%emt] if present, else estimated from the clock."""
    t = emt_seconds(nodes[i - 1])
    if t is not None: return t
    cur, prev = nodes[i - 1].clock(), prev_clk.get(i % 2)
    move_no = (i + 1) // 2
    if cur is None or prev is None or (move_no == 40 and not fast): return None
    inc = 0 if fast else (30 if move_no > 40 else 0)
    return prev + inc - cur if prev + inc - cur > 0 else None


def frame(g, board, last, ply, san, clocks, ev, note, intro=False, outro=None):
    h = g.headers; rnd = game_no(h)
    wn, bn = short_name(h["White"]), short_name(h["Black"])
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    title = TITLE or f"WORLD CHAMPIONSHIP · GAME {rnd}"
    tf = font(44, True)
    for sz in range(44, 22, -2):
        tf = font(sz, True)
        if d.textlength(title, font=tf) <= 980: break
    d.text((W // 2, 80), title, font=tf, fill=ACCENT, anchor="mm")
    d.text((W // 2, 150), f"{wn} vs {bn}", font=font(60, True), fill=FG, anchor="mm")
    if intro:
        d.text((W // 2, 740), wn.upper(), font=font(120, True), fill=FG, anchor="mm")
        d.text((W // 2, 880), "vs", font=font(60), fill=MUTED, anchor="mm")
        d.text((W // 2, 1020), bn.upper(), font=font(120, True), fill=FG, anchor="mm")
        site = h.get("Site", "").split(",")[0]
        if site and not re.search(r"chess\.com|lichess|\?", site, re.I): d.text((W // 2, 1230), site, font=font(46), fill=MUTED, anchor="mm")
        if h.get("Opening"): d.text((W // 2, 1310), h["Opening"], font=font(38), fill=MUTED, anchor="mm")
        d.text((W // 2, 1420), "The whole game in one minute", font=font(52, True), fill=ACCENT, anchor="mm")
        d.text((W // 2, 1840), CHANNEL_TAG, font=font(40, True), fill=FG, anchor="mm")
        return im
    for name, elo, clk, y, mark in ((h["Black"], h.get("BlackElo", ""), clocks[1], 235, "●"), (h["White"], h.get("WhiteElo", ""), clocks[0], 1395, "○")):
        d.text((40, y), f"{mark} {name}  {elo}", font=font(40, True), fill=FG)
        d.text((W - 40, y), fmt_clock(clk), font=font(44, True), fill=FG, anchor="ra")
    svg = chess.svg.board(board, lastmove=last, size=BS, coordinates=False)
    im.paste(Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=BS))).convert("RGB"), (40, 300))
    if ev:
        f = bar_fraction(ev); d.rectangle([40, 1308, 1040, 1328], fill=(30, 30, 30))
        d.rectangle([40, 1308, 40 + int(1000 * f), 1328], fill=(235, 235, 235))
    if outro:
        d.text((W // 2, 1560), outro[0], font=font(86, True), fill=ACCENT, anchor="mm")
        d.text((W // 2, 1680), outro[1], font=font(44), fill=FG, anchor="mm")
    else:
        d.text((W // 2, 1540), f"{(ply + 1) // 2}.{'' if ply % 2 else '..'} {san}", font=font(100, True), fill=FG, anchor="mm")
        if note: d.text((W // 2, 1650), note[0], font=font(48, True), fill=note[1], anchor="mm")
        if ev: d.text((W // 2, 1730), f"Eval {fmt_eval(ev)}", font=font(40), fill=MUTED, anchor="mm")
    d.text((W // 2, 1850), CHANNEL_TAG, font=font(40, True), fill=MUTED, anchor="mm")
    return im


def main(pgn_path, out, tour=None, rnd_label=None):
    global TITLE
    TITLE = (f"{tour} · {rnd_label}" if rnd_label else tour).upper() if tour else None
    g = chess.pgn.read_game(open(pgn_path))
    nodes = list(g.mainline()); board = g.board()
    boards, sans, lasts = [board.copy()], [""], [None]
    for n in nodes:
        sans.append(board.san(n.move)); board.push(n.move); boards.append(board.copy()); lasts.append(n.move)
    evs = [{"cp": 0, "mate": None}] + [pgn_eval(n) for n in nodes]
    if any(e is None for e in evs): evs = sf_analyse(boards)
    drops = [(-(val(evs[i]) - val(evs[i - 1])) * (1 if i % 2 else -1), i) for i in range(1, len(boards))] if evs[0] else []
    big = max(drops) if drops and max(drops)[0] >= 150 else None

    # pass 1: notes + clocks per ply
    firstc = next((n.clock() for n in nodes if n.clock() is not None), None)
    fast = firstc is not None and firstc <= 1800
    LONG, LOW, LOWTXT = (max(20, int(firstc * 0.08)), 30, "30 seconds") if fast else (600, 300, "5 minutes")
    notes, clocks_at, clocks, prev, low = {}, {}, [firstc or 7200] * 2, {}, set()
    for i in range(1, len(boards)):
        c = nodes[i - 1].clock(); side = i % 2
        t = think_seconds(i, nodes, prev, fast)
        if c is not None: clocks[0 if side else 1] = c; prev[side] = c
        name = short_name(g.headers["White" if side else "Black"])
        if t and t >= LONG: notes[i] = (f"{name} thinks {int(t) // 60} min" if t >= 120 else f"{name} thinks {int(t)} sec", ORANGE)
        elif c is not None and c < LOW and side not in low: low.add(side); notes[i] = (f"{name} under {LOWTXT}", RED)
        if big and big[1] == i:
            notes[i] = (f"Biggest swing: {fmt_eval(evs[i-1])} → {fmt_eval(evs[i])}", RED)
        clocks_at[i] = list(clocks)
    n = len(boards) - 1
    units = n + 1.5 * len(notes)
    ply_s = max(0.3, min(0.7, (TARGET_S - 8) / units))
    print(f"plies={n} notes={len(notes)} ply_s={ply_s:.2f} biggest_swing={big}")

    tmp = tempfile.mkdtemp(); lst = []
    def add(im, dur):
        p = f"{tmp}/f{len(lst):04d}.png"; im.save(p); lst.append((p, dur))
    add(frame(g, boards[0], None, 0, "", [7200, 7200], None, None, intro=True), 3.0)
    for i in range(1, len(boards)):
        add(frame(g, boards[i], lasts[i], i, sans[i], clocks_at[i], evs[i], notes.get(i)), ply_s * (2.5 if i in notes else 1))
    r = g.headers["Result"]; rnd = game_no(g.headers)
    w, b = short_name(g.headers["White"]), short_name(g.headers["Black"])
    res = {"0-1": (f"{b} wins  0-1", f"Black wins Game {rnd}"), "1-0": (f"{w} wins  1-0", f"White wins Game {rnd}"),
           "1/2-1/2": ("Draw  ½-½", f"Game {rnd} drawn")}[r]
    add(frame(g, boards[-1], lasts[-1], n, "", clocks_at[n], evs[-1], None,
              outro=(res[0], f"Clocks: {fmt_clock(clocks_at[n][0])} vs {fmt_clock(clocks_at[n][1])}")), 5.0)
    with open(f"{tmp}/list.txt", "w") as f:
        for p, d_ in lst: f.write(f"file '{p}'\nduration {d_}\n")
        f.write(f"file '{lst[-1][0]}'\n")
    total = sum(d_ for _, d_ in lst)
    music = pick_music(g)
    afilter = f"afade=t=in:d=0.6,afade=t=out:st={max(0, total - 3):.2f}:d=3,volume={MUSIC_GAIN}"
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", f"{tmp}/list.txt"]
    cmd += (["-stream_loop", "-1", "-i", music, "-af", afilter] if music else
            ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
    cmd += ["-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "160k",
            "-t", f"{total:.2f}", "-movflags", "+faststart", out]
    subprocess.run(cmd, check=True)
    print("music:", os.path.basename(music) if music else "none (silent)")
    print("notes:", {k: v[0] for k, v in notes.items()})
    print("total seconds:", round(sum(d_ for _, d_ in lst), 1))

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
