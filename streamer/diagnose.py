"""Summarise a Lichess broadcast round as workflow annotations (what games exist, which have moves)."""
import os, sys
from . import lichess
from .player import elo_sum


def main():
    rid = os.environ.get("ROUND_ID", "").strip()
    if not rid:
        import contextlib, io
        try:
            print(f"::notice title=lichess active broadcasts::{lichess.active_summary(14)}")
        except Exception as e:
            print(f"::warning title=active::{e}")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            r = lichess.pick_streams()
        print(f"::notice title=selection log::{' | '.join(buf.getvalue().splitlines())[:900] or '(nothing considered)'}")
        rid = r[0]["round_id"] if r else ""
        print(f"::notice title=picked::{r[0]['tour_name']} {r[0]['round_name']} ({rid})" if r else "::notice title=picked::nothing live")
    if not rid:
        return
    games = lichess.fetch_round_games(rid)
    rows = []
    for g in games:
        h = g.headers
        rows.append((elo_sum(g), h.get("White"), h.get("Black"), sum(1 for _ in g.mainline()), h.get("Result"), h.get("TimeControl"), h.get("Variant", ""), "FEN" if h.get("FEN") else ""))
    rows.sort(reverse=True)
    withm = sum(1 for r in rows if r[3] > 0); ongoing = sum(1 for r in rows if r[4] == "*")
    print(f"::notice title=round summary::{len(rows)} games, {withm} with moves, {ongoing} ongoing (Result *)")
    for r in rows[:8]:
        print(f"::notice title=top board::{r[1]} vs {r[2]} | elo {r[0]} | plies {r[3]} | result {r[4]} | tc {r[5]} | {r[6]} {r[7]}")
    print(f"::notice title=with most moves::" + str(sorted([(r[3], r[1], r[2], r[4]) for r in rows], reverse=True)[:4]))

main()
