"""Quick YouTube API health check: prints whether the token works and, if not, the exact reason (quota, permission, ...)."""
import requests
from . import youtube


def one_line(r):
    try:
        e = r.json().get("error", {})
        reasons = [x.get("reason") for x in e.get("errors", [])]
        return f"{r.status_code} reason={reasons} message={str(e.get('message'))[:200]}"
    except Exception:
        return f"{r.status_code} {r.text[:200]!r}"


def main():
    try:
        h = {"Authorization": f"Bearer {youtube._token()}"}
    except Exception as e:
        print(f"::error title=token::{type(e).__name__}: {str(e)[:200]}"); return
    print("::notice title=token::access token obtained")
    r = requests.get(f"{youtube.API}/channels", params={"part": "snippet,statistics", "mine": "true"}, headers=h, timeout=20)
    if r.status_code == 200:
        it = r.json().get("items", [{}])[0]
        print(f"::notice title=channel::{it.get('snippet', {}).get('title')} | videos {it.get('statistics', {}).get('videoCount')}")
    else:
        print(f"::error title=channels.list::{one_line(r)}")
    r = requests.get(f"{youtube.API}/liveBroadcasts", params={"part": "snippet,status", "mine": "true", "maxResults": 5}, headers=h, timeout=20)
    if r.status_code == 200:
        print("::notice title=liveBroadcasts.list::ok: " + str([(i['snippet']['title'][:40], i['status']['lifeCycleStatus']) for i in r.json().get('items', [])]))
    else:
        print(f"::error title=liveBroadcasts.list::{one_line(r)}")


main()
