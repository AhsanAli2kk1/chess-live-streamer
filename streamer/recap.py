"""After a streamed game ends: make the ~1 minute recap Short and upload it to the channel."""
import os, tempfile
from . import short, youtube
from .commentary import short as sname


def post_recaps(games, tour, rnd, limit=3):
    tmp = tempfile.mkdtemp()
    for n, g in enumerate(games[:limit]):
        try:
            h = g.headers
            pgn, out = os.path.join(tmp, f"g{n}.pgn"), os.path.join(tmp, f"g{n}.mp4")
            with open(pgn, "w") as f:
                f.write(str(g) + "\n\n")
            short.main(pgn, out, tour=tour, rnd_label=rnd)
            a, b = sname(h.get("White", "White")), sname(h.get("Black", "Black"))
            res = {"1-0": f"{a} wins", "0-1": f"{b} wins", "1/2-1/2": "Draw"}.get(h.get("Result", ""), "")
            title = f"{a} vs {b} ({res}) | {tour} {rnd} | Game Recap #Shorts".replace("()", "").replace("  ", " ")
            desc = (f"Full game recap in one minute: {a} vs {b}, {tour} {rnd}. {res}.\n"
                    "Clocks, think times and engine evaluation. Moves via the Lichess broadcast feed.\n#chess #shorts")
            vid = youtube.upload_video(out, title, desc)
            print(f"::notice title=recap uploaded::https://youtube.com/shorts/{vid}")
        except Exception as e:  # a recap problem must never fail the job
            print(f"::warning title=recap failed::{type(e).__name__}: {str(e)[:300]}")
