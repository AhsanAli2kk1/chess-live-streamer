"""Re-generate and upload the thumbnail of broadcast(s) that are live on the channel right now."""
import requests
from . import lichess, youtube
from .main import game_state
from .thumbnail import make_thumbnail
from .commentary import short


def main():
    h = {"Authorization": f"Bearer {youtube._token()}"}
    r = requests.get(f"{youtube.API}/liveBroadcasts", params={"part": "id,snippet,status", "broadcastStatus": "active", "maxResults": 10}, headers=h, timeout=30)
    r.raise_for_status(); broadcasts = r.json().get("items", [])
    rounds = lichess.find_live_rounds()
    print("active broadcasts:", [(b["id"], b["snippet"]["title"]) for b in broadcasts], "| live rounds:", rounds)
    for b in broadcasts:
        title = b["snippet"]["title"].lower()
        cand = None
        for rd in rounds:
            g, live = lichess.pick_game(lichess.fetch_round_games(rd["round_id"]))
            if g and short(g.headers.get("White")).lower() in title and short(g.headers.get("Black")).lower() in title:
                cand = (rd, g); break
        if not cand and len(rounds) == 1 and len(broadcasts) == 1:
            rd = rounds[0]; g, _ = lichess.pick_game(lichess.fetch_round_games(rd["round_id"])); cand = (rd, g)
        if not cand:
            print("no matching round for", b["id"]); continue
        rd, g = cand
        youtube.set_thumbnail(b["id"], make_thumbnail(game_state(g, rd["tour_name"]), rd["tour_name"], rd["round_name"]))
        print(f"::notice title=thumbnail updated::{b['id']} -> {rd['tour_name']} {rd['round_name']}")


main()
