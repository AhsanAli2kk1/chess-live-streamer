"""Give recent broadcasts on the channel the new-style thumbnail (live ones and just-finished recordings).
Skips broadcasts created by the new code (title starts with the red dot), which already have one."""
import re, sys
import requests
from . import youtube
try:
    from .thumbnail import make_thumbnail
except Exception as e:
    print(f"::error title=thumbnail module import failed::{type(e).__name__}: {str(e)[:300]}"); sys.exit(1)


def parse_old(title):
    m = re.match(r"^(.*?) vs (.*?) LIVE \| (.*?) \| ", title)
    if not m: return None
    tour, _, rnd = m.group(3).partition(" – ")
    return m.group(1), m.group(2), tour.strip(), rnd.strip()


def main():
    try:
        h = {"Authorization": f"Bearer {youtube._token()}"}
        r = requests.get(f"{youtube.API}/liveBroadcasts", params={"part": "id,snippet,status", "broadcastStatus": "all", "maxResults": 8}, headers=h, timeout=30)
        if r.status_code != 200:
            print(f"::error title=list broadcasts failed::{r.status_code} {r.text[:300]}"); sys.exit(1)
        items = r.json().get("items", [])
        print("broadcasts:", [(i["id"], i["snippet"]["title"], i["status"]["lifeCycleStatus"]) for i in items])
        done = 0
        for i in items:
            title = i["snippet"]["title"]
            if title.startswith("🔴"): continue
            p = parse_old(title)
            if not p: continue
            w, b, tour, rnd = p
            try:
                youtube.set_thumbnail(i["id"], make_thumbnail({"white": w, "black": b, "welo": "", "belo": ""}, tour, rnd))
                print(f"::notice title=thumbnail updated::{i['id']} {tour} {rnd}"); done += 1
            except Exception as e:
                print(f"::error title=thumbnail failed for {i['id']}::{type(e).__name__}: {str(e)[:300]}")
        print("updated:", done)
    except Exception as e:
        print(f"::error title=updater crashed::{type(e).__name__}: {str(e)[:300]}"); sys.exit(1)


main()
