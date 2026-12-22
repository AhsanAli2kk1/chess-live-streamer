import os

def env(name, default=""):
    return os.environ.get(name) or default

# Important events, most important first (also the order streams are prioritised in).
DEFAULT_WATCH = "world chess championship"   # the classical match; everything else must be a FAST game (see lichess.pick_streams)
MAX_STREAMS = int(env("MAX_STREAMS", "1"))   # only the single most important live event

# Which Lichess broadcasts to auto-stream (matched against the tournament name, case-insensitive).
WATCH = [s.strip().lower() for s in env("WATCH_KEYWORDS", DEFAULT_WATCH).split(",") if s.strip()]

W, H = 1280, 720
VW, VH = 1080, 1920   # native vertical (9:16) stream size
FPS = int(env("FPS", "5"))
VIDEO_BITRATE = env("VIDEO_BITRATE", "4500k")      # 720p horizontal, constant bitrate (YouTube warns if the stream is far below its recommendation)
OUT_FPS = int(env("OUT_FPS", "30"))                    # frames are duplicated up to this rate inside ffmpeg (cheap)
POLL_SECONDS = float(env("POLL_SECONDS", "3"))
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
VERTICAL_OUT = tuple(int(x) for x in env("VERTICAL_OUT", "720x1280").split("x"))   # what YouTube receives (frames are drawn at 1080x1920 and scaled down; lighter on CPU/bandwidth)
BROADCAST_PRIVACY = env("BROADCAST_PRIVACY", "public")   # public | unlisted | private (use unlisted for tests)
FALLBACK_ANY = env("FALLBACK_ANY", "true").lower() in ("1", "true", "yes")   # nothing important live -> stream the strongest live game
AUTO_RECAP = env("AUTO_RECAP", "false").lower() in ("1", "true", "yes")   # OFF: no recap Shorts are uploaded after live streams

# --- smooth match player (see player.py)
LAG_FAST = float(env("LAG_FAST", "30"))              # seconds a move is held back in fast games (jitter buffer)
LAG_CLASSICAL = float(env("LAG_CLASSICAL", "5"))
MIN_GAP = float(env("MIN_GAP", "1.6"))               # fastest we ever show two consecutive moves
MAX_GAP = float(env("MAX_GAP", "6"))                 # longest artificial wait between two moves that are both known
RESULT_HOLD = float(env("RESULT_HOLD", "15"))        # seconds the winner banner stays up
LAG_MAX = float(env("LAG_MAX", "45"))                # if the display falls this far behind what we received, move a little faster
CATCHUP_FACTOR = float(env("CATCHUP_FACTOR", "0.6"))  # spacing multiplier while catching up
CATCHUP_MIN = float(env("CATCHUP_MIN", "1.1"))       # never faster than this between two moves
BACKLOG_SECONDS = float(env("BACKLOG_SECONDS", "1200"))  # finished games older than this are not replayed

# --- engagement layer (engine book, alerts, "guess the move")
QUIZ_MAX = int(env("QUIZ_MAX", "2"))                 # 'guess the move' pauses per game (0 = off)
QUIZ_FAST = float(env("QUIZ_FAST", "8"))             # seconds viewers get to guess (fast games)
QUIZ_CLASSICAL = float(env("QUIZ_CLASSICAL", "12"))
FLASH_SECONDS = float(env("FLASH_SECONDS", "4.5"))   # how long a BLUNDER / BRILLIANT banner stays
GATE_SECONDS = float(env("GATE_SECONDS", "4"))       # max wait for the engine before showing a move anyway
CHAT_ENABLED = env("CHAT_ENABLED", "true").lower() in ("1", "true", "yes")   # welcome + result messages in the live chat
CHAT_MAX = int(env("CHAT_MAX", "12"))                                          # max chat messages per stream (API quota)
SEO_ENABLED = env("SEO_ENABLED", "true").lower() in ("1", "true", "yes")   # keyword-researched titles, tags, hashtags, playlist, chapters
CATEGORY_ID = env("CATEGORY_ID", "20")                                      # 20 = Gaming, 17 = Sports, 27 = Education
