"""Delete stale, never-started broadcasts ('created' / 'ready', title starts with the red dot) left behind by failed runs.
Never touches a broadcast that is live or finished."""
import os, requests
from . import youtube


def main():
    h = {"Authorization": f"Bearer {youtube._token()}"}
    items, tok = [], None
    for _ in range(4):                                        # up to 200 most recent broadcasts
        p = {"part": "snippet,status", "mine": "true", "maxResults": 50}
        if tok: p["pageToken"] = tok
        r = requests.get(f"{youtube.API}/liveBroadcasts", params=p, headers=h, timeout=30)
        if r.status_code != 200:
            print(f"::error title=list failed::{r.status_code} {' '.join(r.text.split())[:200]}"); break
        d = r.json(); items += d.get("items", []); tok = d.get("nextPageToken")
        if not tok: break
    stale = [i for i in items if i["status"]["lifeCycleStatus"] in ("created", "ready") and i["snippet"]["title"].startswith("🔴")]
    limit = int(os.environ.get("MAX_DELETE", "40"))
    print(f"::notice title=cleanup::{len(items)} broadcasts seen, {len(stale)} stale (never started); deleting up to {limit}")
    gone = 0
    for i in stale[:limit]:
        r = requests.delete(f"{youtube.API}/liveBroadcasts", params={"id": i["id"]}, headers=h, timeout=30)
        if r.status_code in (200, 204): gone += 1
        else:
            print(f"::warning title=delete failed::{r.status_code} {' '.join(r.text.split())[:150]}"); break
    print(f"::notice title=cleanup done::deleted {gone}; {max(0, len(stale) - gone)} stale left")


main()
