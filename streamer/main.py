"""Stream a live Lichess broadcast game to YouTube as a rendered board with engine eval.

  python -m streamer.main                      # auto: find live round, create broadcast, stream
  python -m streamer.main --round-id XXXXXXXX  # force a specific Lichess broadcast round
  python -m streamer.main --pgn samples/sample.pgn --dry-run --seconds 15   # local test -> out.mp4
"""
import argparse, os, subprocess, sys, threading, time
import chess, chess.pgn
from . import config as C, lichess, render, youtube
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
            "wclk": wclk, "bclk": bclk, "moves_san": moves, "clks": clks, "result": h.get("Result", "*")}


class Shared:
    def __init__(self):
        self.lock = threading.Lock(); self.state = None; self.version = 0
        self.finished = False; self.live = True; self.error_since = None


def poller(sh, an, round_id, event, pgn_file):
    last_key = None
    while not sh.finished:
        try:
            games = lichess.parse_games(open(pgn_file).read()) if pgn_file else lichess.fetch_round_games(round_id)
            g, live = lichess.pick_game(games)
            if g:
                st = game_state(g, event)
                key = (st["white"], st["black"], len(st["moves_san"]), st["result"], st["wclk"], st["bclk"])
                if key != last_key:
                    if last_key is None or key[:3] != last_key[:3]: an.request(st["board"], len(st["moves_san"]))
                    last_key = key
                    with sh.lock: sh.state = st; sh.version += 1
                sh.live = live
            sh.error_since = None
        except Exception as e:
            print("poll error:", e, file=sys.stderr)
            sh.error_since = sh.error_since or time.time()
            if time.time() - sh.error_since > 600: sh.finished = True
        time.sleep(C.POLL_SECONDS)


MUSIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "music.m4a")


def start_ffmpeg(sink, dry_run, seconds):
    cmd = ["ffmpeg", "-loglevel", "warning", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{C.W}x{C.H}",
           "-r", str(C.FPS), "-i", "-"]
    if os.path.exists(MUSIC):   # quiet looping background music (replace assets/music.m4a with your own anytime)
        cmd += ["-stream_loop", "-1", "-i", MUSIC, "-af", f"volume={C.MUSIC_VOLUME}"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-b:v", C.VIDEO_BITRATE, "-maxrate", C.VIDEO_BITRATE,
           "-bufsize", "5000k", "-pix_fmt", "yuv420p", "-g", str(C.FPS * 2), "-c:a", "aac", "-b:a", "128k", "-shortest"]
    cmd += ["out.mp4"] if dry_run else ["-f", "flv", sink]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE)


def run(args):
    round_id, event = args.round_id, "Live Chess"
    if not args.pgn and not round_id:
        rounds = lichess.find_live_rounds()
        if not rounds:
            print("No live broadcast matching WATCH_KEYWORDS."); return 0
        round_id = rounds[0]["round_id"]; event = f"{rounds[0]['tour_name']} – {rounds[0]['round_name']}"
    elif args.pgn: event = "Sample Game"
    print("Streaming round", round_id or args.pgn)

    sh, an = Shared(), Analyzer()
    threading.Thread(target=poller, args=(sh, an, round_id, event, args.pgn), daemon=True).start()
    while sh.state is None and not sh.finished: time.sleep(0.5)
    if sh.state is None: return 1
    st = sh.state
    if not sh.live and not args.pgn and not args.round_id:
        print("Round has no game in progress; not creating a broadcast."); sh.finished = True; an.stop(); return 0

    bid, sink = None, None
    if not args.dry_run:
        title = f"{st['white']} vs {st['black']} LIVE | {event} | Analysis"
        desc = ("Live board, engine evaluation and analysis of this game. Unofficial stream: no official video or audio is used. "
                "Moves and clocks via the Lichess broadcast feed.")
        if youtube.api_enabled():
            b = youtube.create_broadcast(title, desc); bid, sink = b["broadcast_id"], b["rtmp_url"]
            print("YouTube broadcast:", f"https://youtube.com/watch?v={bid}")
            try:
                from .thumbnail import make_thumbnail
                youtube.set_thumbnail(bid, make_thumbnail(st, event))
                print("Thumbnail set")
            except Exception as e:  # never let a thumbnail problem stop the stream
                print(f"::warning title=thumbnail failed::{type(e).__name__}: {e}")
        elif C.YT_STREAM_KEY:
            sink = f"rtmp://a.rtmp.youtube.com/live2/{C.YT_STREAM_KEY}"
        else:
            print("Set YT_* API secrets or YT_STREAM_KEY"); return 2

    ff = start_ffmpeg(sink, args.dry_run, args.seconds)
    t0, tick, nxt, done_at, ver, frame, cver, com = time.time(), 1.0 / C.FPS, time.time(), None, -1, None, -1, Commentator()
    try:
        while True:
            now = time.time()
            if now - t0 > min(C.MAX_SECONDS, args.seconds or 1e9): break
            if sh.version != ver or an.result is not getattr(frame, "_ev", None) or com.version != cver or frame is None:
                with sh.lock: st, ver = sh.state, sh.version
                ev = dict(an.result)
                com.update_state(st); com.on_eval(ev); cver = com.version
                frame = render.draw_frame(st, ev, com.lines); frame._ev = an.result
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
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--round-id"); ap.add_argument("--pgn"); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--seconds", type=int, default=0)
    sys.exit(run(ap.parse_args()))
