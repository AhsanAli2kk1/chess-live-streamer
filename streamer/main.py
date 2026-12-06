"""Stream a live Lichess broadcast game to YouTube as a rendered board with engine eval.

  python -m streamer.main                      # auto: find live round, create broadcast, stream
  python -m streamer.main --round-id XXXXXXXX  # force a specific Lichess broadcast round
  python -m streamer.main --pgn samples/sample.pgn --dry-run --seconds 15   # local test -> out.mp4
"""
import argparse, glob, os, random, subprocess, sys, tempfile, threading, time
import chess, chess.pgn
from . import config as C, lichess, render, render_v, youtube
from .analysis import Analyzer
from .commentary import Commentator


def game_state(game, event):
    board, moves, last = game.board(), [], None
    wclk = bclk = None; clks = []
    for node in game.mainline():
        moves.append(board.san(node.move)); last = node.move
        c = node.clock(); clks.append(c)
        if board.turn == chess.WHITE: wclk = c
        else: bclk = c
        board.push(node.move)
    h = game.headers
    return {"event": event, "white": h.get("White", "White"), "black": h.get("Black", "Black"),
            "welo": h.get("WhiteElo", ""), "belo": h.get("BlackElo", ""), "board": board, "last": last,
            "wclk": wclk, "bclk": bclk, "moves_san": moves, "clks": clks, "opening": game.headers.get("Opening", ""), "result": h.get("Result", "*")}


class Shared:
    def __init__(self):
        self.lock = threading.Lock(); self.state = None; self.version = 0
        self.finished = False; self.live = True; self.error_since = None
        self.featured, self.recaps = set(), {}; self.state_time = time.time()


def poller(sh, an, round_id, event, pgn_file):
    last_key = None
    while not sh.finished:
        try:
            games = lichess.parse_games(open(pgn_file).read()) if pgn_file else lichess.fetch_round_games(round_id)
            g, live = lichess.pick_game(games)
            for gg in games:   # remember games we featured, so a recap Short can be made when they finish
                k = (gg.headers.get("White"), gg.headers.get("Black"))
                if g is not None and gg is g: sh.featured.add(k)
                if k in sh.featured and gg.headers.get("Result", "*") != "*": sh.recaps[k] = gg
            if g:
                st = game_state(g, event)
                key = (st["white"], st["black"], len(st["moves_san"]), st["result"], st["wclk"], st["bclk"])
                if key != last_key:
                    if last_key is None or key[:3] != last_key[:3]: an.request(st["board"], len(st["moves_san"]))
                    last_key = key
                    with sh.lock: sh.state = st; sh.version += 1; sh.state_time = time.time()
                sh.live = live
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


def with_ticking(st, elapsed):
    """Show the running clock counting down between moves (display only)."""
    s = dict(st)
    key = "wclk" if st["board"].turn == chess.WHITE else "bclk"
    if s.get(key) is not None:
        s[key] = max(0, s[key] - elapsed)
    return s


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
    threading.Thread(target=poller, args=(sh, an, round_id, event, args.pgn), daemon=True).start()
    while sh.state is None and not sh.finished: time.sleep(0.5)
    if sh.state is None: return 1
    st = sh.state
    if not sh.live and not args.pgn and (args.auto or not args.round_id):
        print("Round has no game in progress; not creating a broadcast."); sh.finished = True; an.stop(); return 0

    bid, sink = None, None
    if not args.dry_run and youtube.api_enabled():   # never start a 2nd broadcast of a game that is already live
        try:
            from .commentary import short as _sh
            a, b = _sh(st["white"]).lower(), _sh(st["black"]).lower()
            if any(a in t and b in t and (("#shorts" in t) == vertical) for t in youtube.active_titles()):
                print("This game is already being streamed on the channel; exiting."); sh.finished = True; an.stop(); return 0
        except Exception as e:
            print(f"::warning title=duplicate check failed::{e}")
    if not args.dry_run:
        from .commentary import short
        base = f"🔴 LIVE: {short(st['white'])} vs {short(st['black'])} | {event}"
        title = (base[:88] + " #Shorts") if vertical else base[:86] + " | Live Analysis"
        desc = ("Live board, engine evaluation and analysis of this game. Unofficial stream: no official video or audio is used. "
                "Moves and clocks via the Lichess broadcast feed.\nLichess round: " + str(round_id) + ("\n#Shorts #chess" if vertical else ""))
        if youtube.api_enabled():
            if vertical: time.sleep(10)   # stagger so the two broadcasts are not created at the same instant
            b = youtube.create_broadcast(title, desc); bid, sink = b["broadcast_id"], b["rtmp_url"]
            print("YouTube broadcast:", f"https://youtube.com/watch?v={bid}")
            try:
                from .thumbnail import make_thumbnail
                youtube.set_thumbnail(bid, make_thumbnail(st, tour_name, round_name))
                print("Thumbnail set")
            except Exception as e:  # never let a thumbnail problem stop the stream
                print(f"::warning title=thumbnail failed::{type(e).__name__}: {e}")
        elif C.YT_STREAM_KEY:
            sink = f"rtmp://a.rtmp.youtube.com/live2/{C.YT_STREAM_KEY}"
        else:
            print("Set YT_* API secrets or YT_STREAM_KEY"); return 2

    ff = start_ffmpeg(sink, args.dry_run, args.seconds, (C.VW, C.VH) if vertical else None, C.VERTICAL_BITRATE if vertical else None,
                      C.VERTICAL_OUT if vertical else None)
    t0, tick, nxt, done_at, ver, frame, cver, com = time.time(), 1.0 / C.FPS, time.time(), None, -1, None, -1, Commentator()
    last_sec = -1
    try:
        while True:
            now = time.time()
            if now - t0 > min(C.MAX_SECONDS, args.seconds or 1e9): break
            tick_due = sh.live and int(now) != last_sec
            if sh.version != ver or an.result is not getattr(frame, "_ev", None) or com.version != cver or frame is None or tick_due:
                last_sec = int(now)
                with sh.lock: st, ver, t_state = sh.state, sh.version, sh.state_time
                ev = dict(an.result)
                com.update_state(st); com.on_eval(ev); cver = com.version
                dst = with_ticking(st, now - t_state) if (sh.live and st["result"] == "*") else st
                frame = render_v.draw_frame_v(dst, ev, com.lines, event, com.hist) if vertical else render.draw_frame(dst, ev, com.lines, com.hist)
                frame._ev = an.result
                raw = frame.tobytes()
            ff.stdin.write(raw)
            if not sh.live and done_at is None: done_at = now
            if done_at and now - done_at > C.POST_GAME_SECONDS: break
            if sh.finished: break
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
