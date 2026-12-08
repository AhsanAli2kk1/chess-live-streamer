"""Optional Stockfish evaluation in a background thread (silently disabled if not installed)."""
import os, shutil, threading
import chess, chess.engine


def find_stockfish():
    return shutil.which("stockfish") or ("/usr/games/stockfish" if os.path.exists("/usr/games/stockfish") else None)


class Analyzer:
    def __init__(self):
        self.path = find_stockfish()
        self.result = {"cp": None, "mate": None, "pv": "", "ply": None, "best": None}
        self._req, self._lock, self._ev = None, threading.Lock(), threading.Event()
        self._stop = False
        if self.path:
            threading.Thread(target=self._run, daemon=True).start()

    def request(self, board, ply=None, secs=1.5):
        with self._lock:
            self._req = (board.fen(), ply, secs, bool(board.chess960))
        self._ev.set()

    def stop(self):
        self._stop = True; self._ev.set()

    def _run(self):
        eng = chess.engine.SimpleEngine.popen_uci(self.path)
        try:
            eng.configure({"Threads": 2, "Hash": 128})
        except Exception:
            pass
        while not self._stop:
            self._ev.wait(); self._ev.clear()
            with self._lock:
                req = self._req
            if not req:
                continue
            fen, ply, secs, c960 = req
            b = chess.Board(fen, chess960=c960)
            try:
                eng.configure({"UCI_Chess960": c960})
            except Exception:
                pass
            try:
                info = eng.analyse(b, chess.engine.Limit(time=secs), info=chess.engine.INFO_ALL)
                sc = info["score"].white()
                pv, bb, sans = info.get("pv", [])[:5], b.copy(), []
                for m in pv:
                    sans.append(bb.san(m)); bb.push(m)
                with self._lock:
                    if self._req == req:  # still the current position
                        self.result = {"cp": sc.score(), "mate": sc.mate(), "pv": " ".join(sans), "ply": ply, "best": pv[0].uci() if pv else None}
            except Exception:
                pass
        eng.quit()
