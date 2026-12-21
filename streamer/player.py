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


TICKER = ["Who wins?  Type W, B or D in the chat!",
          "Guess the move: type yours in chat before it is played",
          "Like  ·  Subscribe  ·  @CheckmateGenz - live chess every day",
          "Green arrow = the engine's best move"]
FLASH = {"blunder": ("BLUNDER!", "??", "bad"), "mistake": ("MISTAKE", "?", "warn"), "brilliant": ("BRILLIANT!!", "!!", "great")}


class Player:
    def __init__(self, event, fast_hint=False, allow_finished=False, lag_fast=None, lag_classical=None, book=None):
        self.event, self.fast_hint, self.allow_finished, self.book = event, fast_hint, allow_finished, book
        self.lag_fast = C.LAG_FAST if lag_fast is None else lag_fast
        self.lag_classical = C.LAG_CLASSICAL if lag_classical is None else lag_classical
        self.cur, self.shown, self.t_shown, self.gap_next = None, 0, 0.0, C.MIN_GAP
        self.phase, self.hold_until, self.idle_since = "idle", 0.0, None
        self.done, self.version, self.last_st = set(), 0, None
        self._new_game_state()

    def _new_game_state(self):
        self.quizzes, self.last_quiz_ply, self.quiz, self.flash, self.gate_since, self.stats = 0, -99, None, None, None, None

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

    # ---- engine-driven drama
    def _book_ok(self):
        return bool(self.book and self.book.ok)

    def _engine_ready(self, k, now):
        """Wait (briefly) until the engine has looked at move k, so what we show is always backed by an evaluation."""
        if not self._book_ok() or self.book.ready(self.cur, k):
            self.gate_since = None
            return True
        if self.gate_since is None:
            self.gate_since = now
        return now - self.gate_since >= C.GATE_SECONDS

    def _show(self, k, now, lab, from_quiz=False):
        self.shown, self.t_shown, self.gate_since = k, now, None
        if lab and lab["label"] in FLASH:
            self.flash = {"until": now + C.FLASH_SECONDS + (3 if from_quiz else 0), "lab": lab, "k": k}

    def _advance(self, rec, k, now):
        lab = self.book.classify(self.cur, k) if (self._book_ok() and self.book.ready(self.cur, k)) else None
        if (lab and lab["label"] in ("blunder", "brilliant") and C.QUIZ_MAX > 0 and self.quizzes < C.QUIZ_MAX
                and k >= 10 and k - self.last_quiz_ply >= 16):
            secs = C.QUIZ_FAST if self._is_fast(rec) else C.QUIZ_CLASSICAL        # 'guess the move' pause before the move is shown
            self.phase, self.quizzes, self.last_quiz_ply = "quiz", self.quizzes + 1, k
            self.quiz = {"k": k, "until": now + secs, "total": secs, "side": "White" if k % 2 == 1 else "Black", "lab": lab}
            return
        self._show(k, now, lab)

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
                self._new_game_state(); changed = True
        else:
            rec = games.get(self.cur)
            if rec is None:                                   # game disappeared from the feed
                self.phase, changed = "idle", True
            elif self.phase == "quiz":
                if now >= self.quiz["until"]:
                    q = self.quiz; self.phase, self.quiz = "playing", None
                    self._show(q["k"], now, q["lab"], from_quiz=True); changed = True
            elif self.phase == "playing":
                if self.shown < rec["n"]:
                    k = self.shown + 1
                    self.gap_next = self._gap(rec, k, now)
                    due = rec["arrival"][k - 1] + self._lag(rec)
                    if self.shown > 0:
                        due = max(due, self.t_shown + self.gap_next)
                    if now >= due and self._engine_ready(k, now):
                        self._advance(rec, k, now); changed = True
                if self.phase == "playing" and self.shown == rec["n"] and rec["game"].headers.get("Result", "*") != "*":
                    self.phase, self.hold_until, changed = "result", now + C.RESULT_HOLD, True
                    self.done.add(self.cur)
                    self.stats = self.book.stats(self.cur, rec["n"]) if self._book_ok() else None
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
            st = dict(self.last_st); st["banner"] = ("Next game starting soon", ""); st["flash"] = st["quiz"] = None
            return st
        reveal = self.phase == "result"
        st = game_state(rec["game"], self.event, upto=self.shown, reveal=reveal)
        self._glide_clock(st, rec, now)
        h = rec["game"].headers
        # engine data for what is on the board
        ev = {"cp": None, "mate": None, "pv": "", "ply": None, "best": None, "wp": 50.0}
        if self._book_ok():
            e = self.book.get(self.cur, self.shown)
            if e:
                ev = {"cp": e["cp"], "mate": e["mate"], "pv": e["pv"], "ply": self.shown, "best": e["best"], "wp": e["wp"]}
            st["hist"] = self.book.series(self.cur, self.shown)
        else:
            st["hist"] = []
        st["flash"] = st["quiz"] = st["badge"] = None
        if self.phase == "quiz" and self.quiz:
            ev["best"], ev["pv"] = None, ""                    # do not give the answer away
            st["quiz"] = {"left": max(0.0, self.quiz["until"] - now), "total": self.quiz["total"], "side": self.quiz["side"]}
        elif self.flash and now < self.flash["until"] and self.flash["k"] == self.shown:
            lab = self.flash["lab"]; title, sym, kind = FLASH[lab["label"]]
            if lab["label"] == "brilliant":
                sub = f"{lab['played_san']}!!  ·  the engine's top choice - and a sacrifice!"
            else:
                sub = f"{lab['played_san']}{sym}  ·  best was {lab['best_san']}  ·  win chance -{lab['loss']:.0f}%"
            st["flash"] = (title, sub, kind)
            if st["last"] is not None:
                st["badge"] = (st["last"].to_square, sym, kind)
        st["ev"] = ev
        st["ticker"] = TICKER[int(now // 25) % len(TICKER)]
        if reveal:
            res = h.get("Result", "*")
            text = {"1-0": f"{short(h.get('White'))} wins", "0-1": f"{short(h.get('Black'))} wins", "1/2-1/2": "Draw"}.get(res, "Game over")
            sub = {"1-0": "1-0", "0-1": "0-1", "1/2-1/2": "½-½"}.get(res, res) + f"  ·  {(rec['n'] + 1) // 2} moves"
            lines = []
            if self.stats:
                s = self.stats
                lines.append(f"Accuracy   {short(h.get('White'))} {s['acc_white']:.0f}%   ·   {short(h.get('Black'))} {s['acc_black']:.0f}%")
                bw, bb = s["cnt_white"], s["cnt_black"]
                lines.append(f"Blunders {bw['blunder']}-{bb['blunder']}   ·   Mistakes {bw['mistake']}-{bb['mistake']}   ·   Brilliant {bw['brilliant']}-{bb['brilliant']}")
                if s["turning"]:
                    loss, k, san, white = s["turning"]
                    lines.append(f"Turning point: {(k + 1) // 2}.{'' if white else '..'}{san}  (-{loss:.0f}% win chance)")
            st["banner"] = (text, sub, lines)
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
