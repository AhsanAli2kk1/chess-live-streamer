"""Create a titled, auto-start/auto-stop YouTube live broadcast via the Data API (needs the 'youtube' OAuth scope)."""
import datetime as dt
import requests
from . import config as C

API = "https://www.googleapis.com/youtube/v3"


def _post(url, **kw):
    """POST with a few retries on rate-limit / server errors."""
    import time
    for i in range(4):
        r = requests.post(url, **kw)
        if r.status_code not in (429, 500, 502, 503, 504):
            break
        time.sleep(3 * (i + 1))
    if r.status_code >= 400:
        raise RuntimeError(f"YouTube API {r.status_code}: " + " ".join(r.text.split())[:300])
    return r


def _token():
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": C.YT_CLIENT_ID, "client_secret": C.YT_CLIENT_SECRET,
        "refresh_token": C.YT_LIVE_REFRESH_TOKEN, "grant_type": "refresh_token"}, timeout=20)
    r.raise_for_status()
    return r.json()["access_token"]


def api_enabled():
    return bool(C.YT_CLIENT_ID and C.YT_CLIENT_SECRET and C.YT_LIVE_REFRESH_TOKEN)


def create_broadcast(title, description):
    """Returns dict(broadcast_id, rtmp_url, token)."""
    h = {"Authorization": f"Bearer {_token()}"}
    start = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    b = _post(f"{API}/liveBroadcasts", params={"part": "snippet,contentDetails,status"}, headers=h, timeout=30, json={
        "snippet": {"title": title[:100], "description": description, "scheduledStartTime": start},
        "status": {"privacyStatus": C.BROADCAST_PRIVACY, "selfDeclaredMadeForKids": False},
        "contentDetails": {"enableAutoStart": True, "enableAutoStop": True, "enableDvr": True,
                           "latencyPreference": "low", "monitorStream": {"enableMonitorStream": False}},
    })
    b.raise_for_status(); bid = b.json()["id"]
    s = _post(f"{API}/liveStreams", params={"part": "snippet,cdn,contentDetails"}, headers=h, timeout=30, json={
        "snippet": {"title": title[:100]},
        "cdn": {"frameRate": "variable", "ingestionType": "rtmp", "resolution": "variable"},
        "contentDetails": {"isReusable": False}})
    s.raise_for_status(); sj = s.json()
    ing = sj["cdn"]["ingestionInfo"]
    bind = _post(f"{API}/liveBroadcasts/bind", params={"id": bid, "part": "id,contentDetails", "streamId": sj["id"]}, headers=h, timeout=30)
    bind.raise_for_status()
    return {"broadcast_id": bid, "rtmp_url": f"{ing['ingestionAddress']}/{ing['streamName']}"}


def complete_broadcast(bid):
    try:
        h = {"Authorization": f"Bearer {_token()}"}
        requests.post(f"{API}/liveBroadcasts/transition", params={"broadcastStatus": "complete", "id": bid, "part": "status"}, headers=h, timeout=30)
    except Exception:
        pass


def set_thumbnail(bid, path):
    """Upload a custom thumbnail (channel must be phone-verified for custom thumbnails)."""
    h = {"Authorization": f"Bearer {_token()}", "Content-Type": "image/jpeg"}
    r = requests.post("https://www.googleapis.com/upload/youtube/v3/thumbnails/set", params={"videoId": bid},
                      headers=h, data=open(path, "rb").read(), timeout=60)
    r.raise_for_status()


def active_titles():
    """Lower-cased titles of broadcasts that are live on the channel right now."""
    h = {"Authorization": f"Bearer {_token()}"}
    r = requests.get(f"{API}/liveBroadcasts", params={"part": "snippet", "broadcastStatus": "active", "maxResults": 25}, headers=h, timeout=30)
    r.raise_for_status()
    return [i["snippet"]["title"].lower() for i in r.json().get("items", [])]


def upload_video(path, title, description, privacy="public"):
    """Resumable upload of a (Short) video to the channel; returns the video id."""
    h = {"Authorization": f"Bearer {_token()}", "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": "video/mp4"}
    meta = {"snippet": {"title": title[:100], "description": description, "categoryId": "17", "tags": ["chess", "shorts"]},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    r = requests.post("https://www.googleapis.com/upload/youtube/v3/videos", params={"uploadType": "resumable", "part": "snippet,status"},
                      headers=h, json=meta, timeout=60)
    r.raise_for_status()
    with open(path, "rb") as f:
        r2 = requests.put(r.headers["Location"], headers={"Content-Type": "video/mp4"}, data=f.read(), timeout=300)
    r2.raise_for_status()
    return r2.json()["id"]


def live_chat_id(bid):
    h = {"Authorization": f"Bearer {_token()}"}
    r = requests.get(f"{API}/liveBroadcasts", params={"part": "snippet", "id": bid}, headers=h, timeout=20)
    r.raise_for_status()
    items = r.json().get("items", [])
    return items[0]["snippet"].get("liveChatId") if items else None


def post_chat(chat_id, text):
    h = {"Authorization": f"Bearer {_token()}"}
    _post(f"{API}/liveChat/messages", params={"part": "snippet"}, headers=h, timeout=20,
          json={"snippet": {"liveChatId": chat_id, "type": "textMessageEvent", "textMessageDetails": {"messageText": text[:200]}}})


def update_video(vid, title, description, tags, category="20", lang="en"):
    """Set title / description / tags / category / language of a broadcast (it is a video resource)."""
    h = {"Authorization": f"Bearer {_token()}"}
    body = {"id": vid, "snippet": {"title": title[:100], "description": description, "tags": tags, "categoryId": str(category),
                                   "defaultLanguage": lang, "defaultAudioLanguage": lang}}
    r = requests.put(f"{API}/videos", params={"part": "snippet"}, headers=h, json=body, timeout=30)
    if r.status_code >= 400:
        raise RuntimeError(f"YouTube API {r.status_code}: {r.text[:300]}")


def ensure_playlist(title, description):
    """Id of the channel's playlist with this title (created if missing): groups live games into a binge-able series."""
    h = {"Authorization": f"Bearer {_token()}"}
    r = requests.get(f"{API}/playlists", params={"part": "snippet", "mine": "true", "maxResults": 50}, headers=h, timeout=30)
    r.raise_for_status()
    for it in r.json().get("items", []):
        if it["snippet"]["title"] == title:
            return it["id"]
    c = _post(f"{API}/playlists", params={"part": "snippet,status"}, headers=h, timeout=30,
              json={"snippet": {"title": title, "description": description, "defaultLanguage": "en"}, "status": {"privacyStatus": "public"}})
    return c.json()["id"]


def add_to_playlist(pid, vid):
    h = {"Authorization": f"Bearer {_token()}"}
    _post(f"{API}/playlistItems", params={"part": "snippet"}, headers=h, timeout=30,
          json={"snippet": {"playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": vid}}})


def quota_ok():
    """(ok, reason). One cheap call; quotaExceeded means the daily YouTube API allowance is used up (resets 08:00 UTC)."""
    h = {"Authorization": f"Bearer {_token()}"}
    r = requests.get(f"{API}/liveBroadcasts", params={"part": "id", "mine": "true", "maxResults": 1}, headers=h, timeout=20)
    if r.status_code == 200:
        return True, ""
    try:
        reasons = [e.get("reason") for e in r.json().get("error", {}).get("errors", [])]
    except Exception:
        reasons = []
    return False, ",".join(x for x in reasons if x) or str(r.status_code)
