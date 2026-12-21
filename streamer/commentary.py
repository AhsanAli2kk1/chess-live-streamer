"""Automatic on-screen commentary lines from clocks and engine evals (no voice, no cost)."""
import chess
from .render import fmt_eval


def short(n):
    n = n or "?"
    return (n.split(",")[0] if "," in n else n.split()[0]).strip()


def val(ev):
    if ev.get("mate") is not None:
        return 10000 if ev["mate"] > 0 else -10000
    return max(-1500, min(1500, ev["cp"] or 0))


class Commentator:
    def __init__(self):
        self.reset()

    def reset(self):
        self.board, self.n, self.lines, self.version = chess.Board(), 0, [], 0
        self.prev, self.low, self.labels = {}, set(), {}
        self.last_eval, self.queens_off, self.done = None, False, False
        self.hist = {}

    def _add(self, text):
        self.lines = (self.lines + [text])[-4:]; self.version += 1

    def update_state(self, st):
        mv, clks = st["moves_san"], st.get("clks", [])
        if self.n == 0 and "start_fen" in st:
            self.board = chess.Board(st["start_fen"], chess960=st.get("chess960", False))
        if len(mv) < self.n:
            self.reset()
        names = (short(st["white"]), short(st["black"]))
        first = next((c for c in clks if c is not None), None)
        fast = first is not None and first <= 1800                  # <= 30 min on the clock = rapid / blitz / bullet
        long_think = max(20, int(first * 0.08)) if fast else 600
        lows = ((10, "10 seconds"), (30, "30 seconds"), (60, "1 minute")) if fast else ((60, "1 minute"), (300, "5 minutes"), (600, "10 minutes"))
        for i in range(self.n + 1, len(mv) + 1):
            san, side, num = mv[i - 1], 0 if i % 2 else 1, (i + 1) // 2
            name, label = names[side], f"{num}.{'' if side == 0 else '..'}{san}"
            self.labels[i] = label
            try:
                self.board.push_san(san)
            except Exception:
                pass
            c = clks[i - 1] if i - 1 < len(clks) else None
            if c is not None:
                p = self.prev.get(side)
                if p is not None and (num != 40 or fast):
                    t = p + (0 if fast else (30 if num > 40 else 0)) - c
                    if t >= long_think:
                        self._add(f"{name} thought for {int(t) // 60} min on {label}" if t >= 120 else f"{name} thought for {int(t)} sec on {label}")
                self.prev[side] = c
                for lim, txt in lows:
                    if c < lim:
                        if (side, lim) not in self.low:
                            self.low |= {(side, l) for l, _ in lows if l >= lim}
                            self._add(f"{name} has under {txt} left")
                        break
            if san.endswith("#"):
                self._add(f"Checkmate! {name} wins")
            elif "=" in san:
                self._add(f"{name} promotes: {label}")
            if not self.queens_off and not self.board.pieces(chess.QUEEN, chess.WHITE) and not self.board.pieces(chess.QUEEN, chess.BLACK):
                self.queens_off = True; self._add("Queens are off the board")
        self.n = len(mv)
        res = st.get("result", "*")
        if res != "*" and not self.done:
            self.done = True
            self._add({"1/2-1/2": "Game drawn", "1-0": f"{names[0]} wins", "0-1": f"{names[1]} wins"}.get(res, "Game over"))

    def on_eval(self, ev):
        ply = ev.get("ply")
        if ply is None or (ev.get("cp") is None and ev.get("mate") is None):
            return
        self.hist[ply] = val(ev)
        if self.last_eval and ply > self.last_eval[0]:
            pply, pev = self.last_eval
            if ply - pply <= 2 and abs(val(ev) - val(pev)) >= 120 and ply in self.labels and not (abs(val(ev)) >= 600 and abs(val(pev)) >= 600):
                self._add(f"Eval swings {fmt_eval(pev)} → {fmt_eval(ev)} after {self.labels[ply]}")
        if not self.last_eval or ply > self.last_eval[0]:
            self.last_eval = (ply, ev)
