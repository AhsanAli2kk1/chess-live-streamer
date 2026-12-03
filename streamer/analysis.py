"""Optional Stockfish evaluation in a background thread (silently disabled if not installed)."""
import shutil, threading
import chess, chess.engine


class Analyzer:
    def __init__(self):
        self.path = shutil.which("stockfish")
        self.result = {"cp": None, "mate": None, "pv": ""}
        self._fen, self._lock, self._ev = None, threading.Lock(), threading.Event()
        self._stop = False
        if self.path:
            threading.Thread(target=self._run, daemon=True).start()

    def request(self, board):
        with self._lock:
            self._fen = board.fen()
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
                fen = self._fen
            if not fen:
                continue
            b = chess.Board(fen)
            try:
                info = eng.analyse(b, chess.engine.Limit(time=1.5), info=chess.engine.INFO_ALL)
                sc = info["score"].white()
                pv, bb, sans = info.get("pv", [])[:5], b.copy(), []
                for m in pv:
                    sans.append(bb.san(m)); bb.push(m)
                with self._lock:
                    if self._fen == fen:  # still current
                        self.result = {"cp": sc.score(), "mate": sc.mate(), "pv": " ".join(sans)}
            except Exception:
                pass
        eng.quit()
