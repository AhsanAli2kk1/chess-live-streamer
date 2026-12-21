"""Engine 'book': Stockfish analyses every move of the game being shown *ahead of the screen*, so each displayed move already
has its win chance, best move, and quality label (blunder / mistake / brilliant ...)."""
import math, threading
import chess, chess.engine
from .analysis import find_stockfish

VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}


def wp_from_cp(cp):
    """Win chance (%) for the side that is `cp` centipawns up (Lichess formula)."""
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * max(-1500, min(1500, cp)))) - 1)


def material(board, color):
    return sum(VAL[p.piece_type] for p in board.piece_map().values() if p.color == color and p.piece_type in VAL)


class EvalBook:
    def __init__(self, think_fast=0.45, think_classical=0.9):
        self.path = find_stockfish(); self.ok = bool(self.path)
        self.think_fast, self.think_classical = think_fast, think_classical
        self.lock, self.wake, self._stop = threading.Lock(), threading.Event(), False
        self.data, self.fens, self.moves, self.c960, self.board, self.fast = {}, {}, {}, {}, {}, {}
        self.focus = None
        if self.ok:
            threading.Thread(target=self._run, daemon=True).start()

    # ---- feeding positions
    def feed(self, key, game, fast=True):
        """Register (or extend) the positions of a game."""
        with self.lock:
            if key not in self.fens:
                b = game.board()
                self.fens[key], self.moves[key], self.c960[key], self.board[key] = [b.fen()], [], bool(b.chess960), b
            self.fast[key] = fast
            for i, node in enumerate(game.mainline()):
                if i < len(self.moves[key]):
                    continue
                b = self.board[key]
                try:
                    b.push(node.move)
                except Exception:
                    break
                self.moves[key].append(node.move.uci()); self.fens[key].append(b.fen())
        self.wake.set()

    def set_focus(self, key):
        self.focus = key; self.wake.set()

    def stop(self):
        self._stop = True; self.wake.set()

    # ---- worker
    def _next(self):
        with self.lock:
            k = self.focus
            if k is None or k not in self.fens:
                return None
            for ply in range(len(self.fens[k])):
                if (k, ply) not in self.data:
                    return k, ply, self.fens[k][ply], self.c960[k], (self.think_fast if self.fast.get(k, True) else self.think_classical)
        return None

    def _run(self):
        eng = chess.engine.SimpleEngine.popen_uci(self.path)
        try:
            eng.configure({"Threads": 2, "Hash": 128})
        except Exception:
            pass
        while not self._stop:
            job = self._next()
            if job is None:
                self.wake.wait(0.5); self.wake.clear(); continue
            key, ply, fen, c960, secs = job
            entry = {"cp": 0, "mate": None, "best": None, "pv": "", "wp": 50.0}
            try:
                eng.configure({"UCI_Chess960": c960})
            except Exception:
                pass
            try:
                b = chess.Board(fen, chess960=c960)
                info = eng.analyse(b, chess.engine.Limit(time=secs))
                sc = info["score"].white(); cp, mate = sc.score(), sc.mate()
                pv, bb, sans = info.get("pv", [])[:4], b.copy(), []
                for m in pv:
                    sans.append(bb.san(m)); bb.push(m)
                if mate is not None:
                    wpw = 100.0 if mate > 0 else (0.0 if mate < 0 else (0.0 if b.turn == chess.WHITE else 100.0))
                else:
                    wpw = wp_from_cp(cp)
                entry = {"cp": cp, "mate": mate, "best": pv[0].uci() if pv else None, "pv": " ".join(sans), "wp": wpw}
            except Exception:
                pass                                   # keep a neutral entry so the show goes on
            with self.lock:
                self.data[(key, ply)] = entry

    # ---- reading
    def ready(self, key, ply):
        return (key, ply) in self.data

    def get(self, key, ply):
        return self.data.get((key, ply))

    def series(self, key, upto):
        return [(p, self.data[(key, p)]["wp"]) for p in range(upto + 1) if (key, p) in self.data]

    def _san(self, fen, uci, c960):
        try:
            b = chess.Board(fen, chess960=c960)
            return b.san(chess.Move.from_uci(uci))
        except Exception:
            return uci

    def classify(self, key, k):
        """Quality of move k (1-based): {'label', 'loss', 'best_san', 'played_san'} or None if not analysed yet."""
        e0, e1 = self.data.get((key, k - 1)), self.data.get((key, k))
        if not (e0 and e1) or k > len(self.moves.get(key, [])):
            return None
        white = k % 2 == 1
        before = e0["wp"] if white else 100 - e0["wp"]
        after = e1["wp"] if white else 100 - e1["wp"]
        loss = before - after
        played, best = self.moves[key][k - 1], e0["best"]
        label = "blunder" if loss >= 30 else "mistake" if loss >= 20 else "inaccuracy" if loss >= 10 else None
        if label is None and loss <= 2 and best and played == best and 40 <= after and before <= 85 and self._sacrifice(key, k, e1):
            label = "brilliant"
        fen0, c960 = self.fens[key][k - 1], self.c960[key]
        return {"label": label, "loss": loss, "before": before, "after": after,
                "played_san": self._san(fen0, played, c960), "best_san": self._san(fen0, best, c960) if best else None}

    def _sacrifice(self, key, k, e1):
        """The mover gives up >= 2 points of material (after the engine's best reply) yet stays fine."""
        try:
            b = chess.Board(self.fens[key][k - 1], chess960=self.c960[key]); mover = b.turn
            m0 = material(b, mover) - material(b, not mover)
            b.push(chess.Move.from_uci(self.moves[key][k - 1]))
            if e1.get("best"):
                b.push(chess.Move.from_uci(e1["best"]))
            m2 = material(b, mover) - material(b, not mover)
            return m0 - m2 >= 2
        except Exception:
            return False

    def stats(self, key, n):
        """Accuracy per side, counts and the biggest turning point, for plies 1..n."""
        loss = {True: [], False: []}; cnt = {True: {"blunder": 0, "mistake": 0, "brilliant": 0}, False: {"blunder": 0, "mistake": 0, "brilliant": 0}}
        turning = None
        for k in range(1, n + 1):
            c = self.classify(key, k)
            if not c:
                continue
            white = k % 2 == 1
            loss[white].append(max(0.0, c["loss"]))
            if c["label"] in cnt[white]:
                cnt[white][c["label"]] += 1
            if c["label"] in ("blunder", "mistake") and (turning is None or c["loss"] > turning[0]):
                turning = (c["loss"], k, c["played_san"], white)
        acc = {}
        for side in (True, False):
            ls = loss[side]
            m = sum(ls) / len(ls) if ls else 0.0
            acc[side] = max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * m) - 3.1669))
        return {"acc_white": acc[True], "acc_black": acc[False], "cnt_white": cnt[True], "cnt_black": cnt[False], "turning": turning}
