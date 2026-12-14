"""Stream a live Lichess broadcast to YouTube as a rendered board, shown as a smooth move-by-move replay (see player.py).

  python -m streamer.main                      # auto: find live round, create broadcast, stream
  python -m streamer.main --round-id XXXXXXXX  # force a specific Lichess broadcast round
  python -m streamer.main --pgn samples/sample.pgn --dry-run --seconds 15   # local test -> out.mp4
"""
import argparse, glob, os, random, subprocess, sys, tempfile, threading, time
import chess, chess.pgn
from PIL import Image
from . import config as C, lichess, render, render_v, youtube
from .analysis import Analyzer
from .commentary import Commentator
from .player import Player, game_state, clamp


class Shared:
    def __init__(self):
        self.lock = threading.Lock(); self.games = {}      # (white, black) -> {game, n, clks, arrival[], order}
        self.finished = False; self.error_since = None; self.recaps = {}


def poller(sh, round_id, pgn_file):
    """Fetch the round every few seconds; remember when each move first arrived (the player uses that for its buffer)."""
    while not sh.finished:
        try:
            games = lichess.parse_games(open(pgn_file).read()) if pgn_file else lichess.fetch_round_games(round_id)
            now = time.time()
            with sh.lock:
                for idx, g in enumerate(games):
                    key = (g.headers.get("White", "?"), g.headers.get("Black", "?"))
                    clks = [n.clock() for n in g.mainline()]
                    rec = sh.games.get(key)
                    first = rec is None
                    if first:
                        rec = sh.games[key] = {"order": idx, "arrival": [], "last_change": now}
                    rec["game"], rec["clks"], rec["n"] = g, clks, len(clks)
                    if len(rec["arrival"]) < rec["n"]:
                        rec["last_change"] = now
                    while len(rec["arrival"]) < rec["n"]:
                        # moves that already existed when we first looked can be shown at once (no buffer wait);
                        # only moves that arrive later are held back by the jitter buffer
                        rec["arrival"].append(now - 3600 if first else now)
            sh.error_since = None
        except Exception as e:
            print("poll error:", e, file=sys.stderr)
            sh.error_since = sh.error_since or time.time()
            if time.time() - sh.error_since > 600: sh.finished = True
        time.sleep(C.POLL_SECONDS)


MUSIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "music")


def build_audio():
    """All tracks in assets/music/ shuffled into one looping playlist file (None = silence)."""
    files = [f for ext in ("m4a", "mp3", "wav", "ogg", "flac") for f in glob.glob(os.path.join(MUSIC_DIR, f"*.{ext}"))]
    if not files: return None
    random.shuffle(files)
    if len(files) == 1: return files[0]
    lst = os.path.join(tempfile.mkdtemp(), "list.txt")
    with open(lst, "w") as f:
        for p in files: f.write("file '%s'\n" % os.path.abspath(p).replace("'", "'\\''"))
    out = os.path.join(os.path.dirname(lst), "playlist.m4a")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", out], check=True)
    return out


def start_ffmpeg(sink, dry_run, seconds, size=None, bitrate=None, out_size=None):
    """Raw frames come from Python (software-paced), so timestamps are taken from the wall clock and the fps filter fills any
    gap: the stream timeline can never fall behind real time (that is what makes YouTube say 'not receiving enough video')."""
    size, bitrate = size or (C.W, C.H), bitrate or C.VIDEO_BITRATE
    kbps = int("".join(ch for ch in bitrate if ch.isdigit()))
    cmd = ["ffmpeg", "-loglevel", "warning", "-y",
           "-use_wallclock_as_timestamps", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-i", "-"]
    audio = None
    try: audio = build_audio()
    except Exception as e: print(f"::warning title=music::{e}")
    if audio:   # quiet looping background music, read in real time
        cmd += ["-re", "-stream_loop", "-1", "-i", audio, "-af", f"volume={C.MUSIC_VOLUME},aresample=async=1000"]
    else:
        cmd += ["-re", "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    vf = []
    if out_size and tuple(out_size) != tuple(size):
        vf.append(f"scale={out_size[0]}:{out_size[1]}:flags=bicubic")
    vf += [f"fps={C.OUT_FPS}", "setsar=1"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency", "-profile:v", "high",
            "-b:v", bitrate, "-minrate", bitrate, "-maxrate", bitrate, "-bufsize", f"{2 * kbps}k",
            "-x264-params", "nal-hrd=cbr:force-cfr=1",            # true constant bitrate (filler padding)
            "-vf", ",".join(vf), "-pix_fmt", "yuv420p",
            "-g", str(C.OUT_FPS * 2), "-keyint_min", str(C.OUT_FPS * 2), "-sc_threshold", "0",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-shortest"]
    cmd += ["out.mp4"] if dry_run else ["-f", "flv", sink]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE)


def run(args):
    round_id = args.round_id
    tour_name, round_name = args.tour or "Live Chess", args.round_name or ""
    if not args.pgn and not round_id:
        rounds = lichess.find_live_rounds()
        if not rounds:
            print("No live broadcast matching WATCH_KEYWORDS."); return 0
        round_id = rounds[0]["round_id"]; tour_name, round_name = rounds[0]["tour_name"], rounds[0]["round_name"]
    elif args.pgn: tour_name, round_name = "Sample Game", ""
    event = f"{tour_name} – {round_name}" if round_name else tour_name
    vertical = args.layout == "vertical"
    print("Streaming round", round_id or args.pgn)

    sh, an = Shared(), Analyzer()
    threading.Thread(target=poller, args=(sh, round_id, args.pgn), daemon=True).start()
    while not sh.games and not sh.finished: time.sleep(0.5)
    if not sh.games: return 1
    with sh.lock: games = dict(sh.games)
    live = any(r["game"].headers.get("Result", "*") == "*" for r in games.values())
    if not live and not args.pgn and (args.auto or not args.round_id):
        print("Round has no game in progress; not creating a broadcast."); sh.finished = True; an.stop(); return 0

    fast_hint = lichess.is_fast(tour_name)
    small = bool(args.pgn)   # local tests: short buffer
    pl = Player(event, fast_hint=fast_hint, allow_finished=bool(args.pgn),
                lag_fast=1.0 if small else None, lag_classical=1.0 if small else None)
    pl.tick(games, time.time())
    st = pl.view(games, time.time())
    if st is None: print("No game to show."); sh.finished = True; an.stop(); return 0

    bid, sink = None, None
    from .commentary import short as _short
    if not args.dry_run and youtube.api_enabled():   # never start a 2nd broadcast of an event that is already live on the channel
        try:
            key = tour_name.lower()[:40]
            if any(key in t and (("#shorts" in t) == vertical) for t in youtube.active_titles()):
                print("This event is already being streamed on the channel; exiting."); sh.finished = True; an.stop(); return 0
        except Exception as e:
            print(f"::warning title=duplicate check failed::{e}")
    if not args.dry_run:
        # one game (World Championship): names in the title; many games (fast events): the event name, games change over time
        base = (f"🔴 LIVE: {_short(st['white'])} vs {_short(st['black'])} | {event}" if lichess.is_wcc(tour_name)
                else f"🔴 LIVE: {event}")
        title = (base[:88] + " #Shorts") if vertical else base[:86] + " | Live Analysis"
        thumb = None
        try:                                           # build the thumbnail first so photo credits can go in the description
            from .thumbnail import make_thumbnail, CREDITS
            thumb = make_thumbnail(st, tour_name, round_name)
        except Exception as e:
            CREDITS = []
            print(f"::warning title=thumbnail failed::{type(e).__name__}: {e}")
        credit_txt = ("\nPlayer photos (Wikimedia Commons): " + "; ".join(CREDITS)) if CREDITS else ""
        desc = ("Live board, engine evaluation and analysis. Unofficial stream: no official video or audio is used. "
                "Games are shown move by move with a short delay so every move is easy to follow. "
                "Moves and clocks via the Lichess broadcast feed.\nLichess round: " + str(round_id) + credit_txt + ("\n#Shorts #chess" if vertical else ""))
        if youtube.api_enabled():
            if vertical: time.sleep(10)   # stagger so the two broadcasts are not created at the same instant
            b = youtube.create_broadcast(title, desc); bid, sink = b["broadcast_id"], b["rtmp_url"]
            print("YouTube broadcast:", f"https://youtube.com/watch?v={bid}")
            if thumb:
                try:
                    youtube.set_thumbnail(bid, thumb)
                    print("Thumbnail set")
                except Exception as e:  # never let a thumbnail problem stop the stream
                    print(f"::warning title=thumbnail upload failed::{type(e).__name__}: {e}")
        elif C.YT_STREAM_KEY:
            sink = f"rtmp://a.rtmp.youtube.com/live2/{C.YT_STREAM_KEY}"
        else:
            print("Set YT_* API secrets or YT_STREAM_KEY"); return 2

    size = (C.VW, C.VH) if vertical else (C.W, C.H)
    ff = start_ffmpeg(sink, args.dry_run, args.seconds, size if vertical else None, C.VERTICAL_BITRATE if vertical else None,
                      C.VERTICAL_OUT if vertical else None)
    raw = Image.new("RGB", size, (24, 26, 30)).tobytes()
    t0, tick, nxt, pver, frame, cver, com = time.time(), 1.0 / C.FPS, time.time(), -1, None, -1, Commentator()
    last_sec, last_req = -1, None
    try:
        while True:
            now = time.time()
            if now - t0 > min(C.MAX_SECONDS, args.seconds or 1e9): break
            with sh.lock: games = dict(sh.games)
            pl.tick(games, now)
            if pl.phase == "result" and pl.cur in games: sh.recaps[pl.cur] = games[pl.cur]["game"]
            if pl.idle_since is not None and now - pl.idle_since > C.POST_GAME_SECONDS: break   # nothing left to show
            if sh.finished: break
            if pl.version != pver or an.result is not getattr(frame, "_ev", None) or com.version != cver or frame is None or int(now) != last_sec:
                last_sec, pver = int(now), pl.version
                st = pl.view(games, now)
                if st is not None:
                    req = (pl.cur, pl.shown)
                    if req != last_req:      # analyse the position that is on screen (short thinking time when moves come fast)
                        last_req = req; an.request(st["board"], len(st["moves_san"]), clamp(pl.gap_next * 0.6, 0.3, 1.5))
                    ev = dict(an.result)
                    com.update_state(st); com.on_eval(ev); cver = com.version
                    frame = render_v.draw_frame_v(st, ev, com.lines, event, com.hist) if vertical else render.draw_frame(st, ev, com.lines, com.hist)
                    frame._ev = an.result
                    raw = frame.tobytes()
            ff.stdin.write(raw)
            nxt += tick; time.sleep(max(0, nxt - time.time()))
    except BrokenPipeError:
        print("ffmpeg closed the pipe", file=sys.stderr)
    finally:
        sh.finished = True; an.stop()
        try: ff.stdin.close()
        except Exception: pass
        ff.wait(timeout=60)
        if bid: youtube.complete_broadcast(bid)
    if C.AUTO_RECAP and not vertical and not args.dry_run and youtube.api_enabled() and sh.recaps:
        from .recap import post_recaps
        post_recaps(list(sh.recaps.values()), tour_name, round_name)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--round-id"); ap.add_argument("--pgn"); ap.add_argument("--auto", action="store_true"); ap.add_argument("--layout", default=os.environ.get("LAYOUT", "landscape"), choices=["landscape", "vertical"])
    ap.add_argument("--tour", default=os.environ.get("TOUR_NAME", "")); ap.add_argument("--round-name", default=os.environ.get("ROUND_NAME", "")); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--seconds", type=int, default=0)
    try:
        sys.exit(run(ap.parse_args()))
    except SystemExit:
        raise
    except Exception as e:   # make the reason visible in the run summary
        import traceback
        tb = " / ".join(traceback.format_exc().splitlines()[-5:])
        print(f"::error title=stream crashed::{type(e).__name__}: {str(e)[:300]} | {tb[:500]}")
        raise
