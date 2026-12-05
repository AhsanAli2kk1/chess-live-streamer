import os

def env(name, default=""):
    return os.environ.get(name) or default

# Important events, most important first (also the order streams are prioritised in).
DEFAULT_WATCH = ("world chess championship,world championship,candidates,world cup,grand swiss,olympiad,norway chess,"
                 "tata steel,grand chess tour,sinquefield,superbet,freestyle,london chess classic,women's world,"
                 "speed chess,champions chess tour,chennai grand masters")
MAX_STREAMS = int(env("MAX_STREAMS", "1"))   # only the single most important live event

# Which Lichess broadcasts to auto-stream (matched against the tournament name, case-insensitive).
WATCH = [s.strip().lower() for s in env("WATCH_KEYWORDS", DEFAULT_WATCH).split(",") if s.strip()]

W, H = 1280, 720
VW, VH = 1080, 1920   # native vertical (9:16) stream size
FPS = int(env("FPS", "5"))
VIDEO_BITRATE = env("VIDEO_BITRATE", "2500k")
POLL_SECONDS = float(env("POLL_SECONDS", "4"))
MAX_SECONDS = int(env("MAX_SECONDS", str(5 * 3600 + 45 * 60)))  # stay under the 6h GitHub Actions limit
POST_GAME_SECONDS = int(env("POST_GAME_SECONDS", "90"))
CHANNEL_TAG = env("CHANNEL_TAG", "@CheckmateGenz")

# YouTube: either full API (auto-creates a titled broadcast) or a plain stream key.
YT_CLIENT_ID = env("YT_CLIENT_ID")
YT_CLIENT_SECRET = env("YT_CLIENT_SECRET")
YT_LIVE_REFRESH_TOKEN = env("YT_LIVE_REFRESH_TOKEN")
YT_STREAM_KEY = env("YT_STREAM_KEY")
MUSIC_VOLUME = env("MUSIC_VOLUME", "0.35")
VERTICAL_STREAMS = env("VERTICAL_STREAMS", "true").lower() in ("1", "true", "yes")
VERTICAL_BITRATE = env("VERTICAL_BITRATE", "4500k")
BROADCAST_PRIVACY = env("BROADCAST_PRIVACY", "public")   # public | unlisted | private (use unlisted for tests)
FALLBACK_ANY = env("FALLBACK_ANY", "true").lower() in ("1", "true", "yes")   # nothing important live -> stream the strongest live game
