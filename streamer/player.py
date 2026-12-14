"""Smooth match player.

Lichess delivers fast games in bursts (nothing for 20-30 s, then 3-4 moves at once). Showing that raw feed is confusing, so the
stream shows a *replay with a short buffer*:
  - every move is shown one at a time, in order, never skipped, spaced by the time the player really spent (from the clocks,
    clamped to MIN_GAP..MAX_GAP) - a burst of 4 moves is spread out instead of popping up together;
  - a move is never shown earlier than LAG seconds after we received it (a jitter buffer; 'fast' games get a bigger one);
  - one game at a time: we stay on it until it is over, show who won for RESULT_HOLD seconds, then start the next game
    from move 1 (catching up quickly if it is already underway).
The player is pure logic (time is passed in), so it is easy to test.
"""
import chess
from . import config as C


def clamp(x, a, b):
    return max(a, min(b, x))


def short(n):
    n = n or "?"
    return (n.split(",")[0] if "," in n else n.split()[0]).strip()


def elo_sum(game):
    try:
        return int(game.headers.get("WhiteElo", 0)) + int(game.headers.get("BlackElo", 0))
    except ValueError:
        return 0


def game_state(game, event, upto=None, reveal=True):
    """Board state after `upto` plies (default all). The result is only revealed when `reveal` is True."""
    board, moves, last = game.board(), [], None
    start_fen, c960 = board.fen(), bool(board.chess960)
    wclk = bclk = None; clks = []
    for i, node in enumerate(game.mainline()):
        if upto is not None and i >= upto:
            break
        moves.append(board.san(node.move)); last = node.move
        c = node.clock(); clks.append(c)
        if board.turn == chess.WHITE:
            wclk = c if c is not None else wclk
        else:
            bclk = c if c is not None else bclk
        board.push(node.move)
    h = game.headers
    return {"event": event, "white": h.get("White", "White"), "black": h.get("Black", "Black"),
            "welo": h.get("WhiteElo", ""), "belo": h.get("BlackElo", ""), "board": board, "last": last,
            "wclk": wclk, "bclk": bclk, "moves_san": moves, "clks": clks, "opening": h.get("Opening", ""),
            "result": h.get("Result", "*") if reveal else "*", "banner": None,
            "start_fen": start_fen, "chess960": c960,
            "wfide": h.get("WhiteFideId"), "bfide": h.get("BlackFideId")}


class Player:
    def __init__(self, event, fast_hint=False, allow_finished=False, lag_fast=None, lag_classical=None):
        self.event, self.fast_hint, self.allow_finished = event, fast_hint, allow_finished
        self.lag_fast = C.LAG_FAST if lag_fast is None else lag_fast
        self.lag_classical = C.LAG_CLASSICAL if lag_classical is None else lag_classical
        self.cur, self.shown, self.t_shown, self.gap_next = None, 0, 0.0, C.MIN_GAP
        self.phase, self.hold_until, self.idle_since = "idle", 0.0, None
        self.done, self.version, self.last_st = set(), 0, None

    # ---- helpers
    def _is_fast(self, rec):
        c = next((x for x in rec["clks"] if x is not None), None)
        return c <= 1800 if c is not None else self.fast_hint

    def _lag(self, rec):
        return self.lag_fast if self._is_fast(rec) else self.lag_classical

    def _gap(self, rec, k, now):
        """Seconds between showing ply k-1 and ply k: what the player really spent, clamped; faster when far behind."""
        clks, t = rec["clks"], None
        if k >= 3 and clks[k - 1] is not None and clks[k - 3] is not None:
            t = clks[k - 3] - clks[k - 1]
        g = clamp(t if (t is not None and t > 0) else C.MIN_GAP * 1.5, C.MIN_GAP, C.MAX_GAP)
        behind = now - rec["arrival"][k - 1]
        if rec["n"] - self.shown >= 10 or behind > C.LAG_MAX:   # catching up: quicker, but still one move at a time
            g = max(C.CATCHUP_MIN, g * C.CATCHUP_FACTOR)
        return g

    def _choose(self, games, now):
        """Next game: a game still being played first (highest rated); otherwise a recently finished one we have not shown yet
        (replayed from move 1), so the stream keeps showing matches instead of waiting for the next round."""
        key = lambda kr: (-elo_sum(kr[1]["game"]), kr[1]["order"])
        todo = [(k, r) for k, r in games.items() if k not in self.done]
        live = [kr for kr in todo if kr[1]["game"].headers.get("Result", "*") == "*" and kr[1]["n"] > 0]   # needs moves to show
        if live:
            return min(live, key=key)[0]
        old = [kr for kr in todo if kr[1]["n"] > 0 and (self.allow_finished or now - kr[1].get("last_change", now) <= C.BACKLOG_SECONDS)]
        return min(old, key=key)[0] if old else None

    # ---- state machine
    def tick(self, games, now):
        changed = False
        if self.phase == "idle":
            k = self._choose(games, now)
            if k is None:
                if self.idle_since is None:
                    self.idle_since = now
            else:
                self.cur, self.shown, self.t_shown, self.phase, self.idle_since = k, 0, now, "playing", None
                changed = True
        else:
            rec = games.get(self.cur)
            if rec is None:                                   # game disappeared from the feed
                self.phase, changed = "idle", True
            elif self.phase == "playing":
                if self.shown < rec["n"]:
                    k = self.shown + 1
                    self.gap_next = self._gap(rec, k, now)
                    due = rec["arrival"][k - 1] + self._lag(rec)
                    if self.shown > 0:
                        due = max(due, self.t_shown + self.gap_next)
                    if now >= due:
                        self.shown, self.t_shown, changed = k, now, True
                if self.shown == rec["n"] and rec["game"].headers.get("Result", "*") != "*":
                    self.phase, self.hold_until, changed = "result", now + C.RESULT_HOLD, True
                    self.done.add(self.cur)
            elif self.phase == "result" and now >= self.hold_until:
                self.phase, changed = "idle", True
        if changed:
            self.version += 1
        return changed

    # ---- what to draw
    def view(self, games, now):
        rec = games.get(self.cur) if self.cur is not None else None
        if rec is None:
            if self.last_st is None:
                return None
            st = dict(self.last_st); st["banner"] = ("Next game starting soon", "")
            return st
        reveal = self.phase == "result"
        st = game_state(rec["game"], self.event, upto=self.shown, reveal=reveal)
        self._glide_clock(st, rec, now)
        if reveal:
            h = rec["game"].headers; res = h.get("Result", "*")
            text = {"1-0": f"{short(h.get('White'))} wins", "0-1": f"{short(h.get('Black'))} wins", "1/2-1/2": "Draw"}.get(res, "Game over")
            sub = {"1-0": "1-0", "0-1": "0-1", "1/2-1/2": "½-½"}.get(res, res) + f"  ·  {(rec['n'] + 1) // 2} moves"
            st["banner"] = (text, sub)
        self.last_st = st
        return st

    def _glide_clock(self, st, rec, now):
        """Running clock: glide to the value the next (already known) move will show, so it never jumps."""
        if self.phase != "playing" or st["result"] != "*" or self.shown == 0:
            return
        k, key = self.shown, ("wclk" if self.shown % 2 == 0 else "bclk")
        prev = st.get(key)
        if prev is None:
            return
        el = now - self.t_shown
        if k < rec["n"] and rec["clks"][k] is not None:
            tgt = min(prev, rec["clks"][k])
            st[key] = prev + (tgt - prev) * min(1.0, el / max(self.gap_next, 0.5))
        else:
            st[key] = max(0.0, prev - el)
