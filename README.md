# chess-live-streamer

Auto-streams live chess broadcasts (World Championship, Candidates, ...) to YouTube as a rendered board with
clocks, move list and Stockfish eval. Runs free on GitHub Actions (public repo). No official video/audio is used.

## One-time setup
1. Create a **public** GitHub repo named `chess-live-streamer` and upload everything in this folder.
2. YouTube: make sure live streaming is enabled on the channel (Studio -> Create -> Go live; can take up to 24h).
3. Get a live-capable token (one time, on your PC):
   `pip install google-auth-oauthlib` then `python scripts/get_refresh_token.py client_secret.json`
   (reuse the same Google Cloud OAuth client as checkmategenz-bot; download its client_secret.json).
4. Repo -> Settings -> Secrets and variables -> Actions -> add secrets:
   `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_LIVE_REFRESH_TOKEN`
   (Fallback instead of 2-3: a single secret `YT_STREAM_KEY` from YouTube Studio -> Go live -> Stream key; then you may need to press "Go live" in Studio.)
5. Optional variable `WATCH_KEYWORDS` (default `world chess championship,world championship,candidates`), e.g. add `tata steel,grand chess tour`.

## Use
- Automatic: the workflow checks Lichess every ~10 min; when a matching round is live it creates a YouTube broadcast
  (title: "A vs B LIVE | event | Analysis", public, auto-start/auto-stop) and streams until the game ends.
- Manual: Actions -> live-chess-stream -> Run workflow (optionally give a Lichess broadcast round id).
- Local test: `python -m streamer.main --pgn samples/sample.pgn --dry-run --seconds 15` -> writes out.mp4.

## Make a Short from any game
`python -m streamer.short samples/game6.pgn short.mp4` -> vertical 1080x1920 replay (~50s) with clocks, eval bar
(needs `stockfish`), think-time captions and the biggest eval swing flagged.

## Commentary & audio (no voice needed)
- On-screen captions are generated automatically from the clocks and Stockfish: long thinks (10+ min), time trouble
  (under 10 / 5 / 1 min), big eval swings, queen trades, promotions and the result.
- `assets/music.m4a` is an original synthesized ambient loop (made by `scripts/make_music.py`), played quietly under the
  stream. Replace it with your own royalty-free track any time; set `MUSIC_VOLUME` (default 0.22) to change the level.
- Each broadcast also gets an auto-generated thumbnail (`streamer/thumbnail.py`).

## More events, thumbnails, music
- **What streams:** only the World Chess Championship (classical match) and *fast* games (rapid / blitz / bullet, detected from the event name, the event's time control and the PGN `TimeControl`). Slow classical events, children's/junior events and engine (TCEC) events are never streamed. The World Championship has priority; otherwise the strongest live fast game (by player ratings) is chosen. One event at a time, each with a horizontal and a vertical broadcast.
- Thumbnails: player photos in `assets/players/<surname>.jpg`, names/flags in `assets/players.json`, optional event logo
  `assets/logo.png`. Unknown players get a clean text-only thumbnail.
- Music: every track in `assets/music/` is shuffled into a loop. Add your own royalty-free mp3/m4a files there.
- Fix the thumbnail of a stream that is already live: Actions -> update-live-thumbnail -> Run workflow.
- Reliable timing: GitHub's own cron can be skipped for hours. Use https://cron-job.org (free) to call
  POST https://api.github.com/repos/<you>/chess-live-streamer/actions/workflows/live.yml/dispatches every 5 min,
  body {"ref":"main"}, header Authorization: Bearer <fine-grained token, Actions: read/write on this repo only>.

## Vertical 9:16 live (Shorts-style)
Every game also gets a separate, natively vertical 1080x1920 broadcast (title ends with #Shorts, square pixels,
board and text kept inside the Shorts UI safe zone). Turn it off with the repo variable `VERTICAL_STREAMS=false`.
Local test: `python -m streamer.main --pgn samples/game7.pgn --layout vertical --dry-run --seconds 8`.

## Fallback
If no *important* event is live, the strongest live game (by player ratings; children's/junior events skipped) is streamed
instead, so a manual run always streams something when any game is live. Disable with repo variable `FALLBACK_ANY=false`.

## On-screen extras and auto recap Shorts
- Live frames show a green best-move arrow, an eval graph, the opening name, think-time / time-trouble captions.
- (OFF by default - set repo variable `AUTO_RECAP=true` to enable.) When a streamed game finishes, the landscape job makes a ~1 minute recap Short (`streamer/recap.py`) and uploads it to the
  channel (max 3 per job). If YouTube shows it as private, that is YouTube's rule for API projects that have not passed
  the YouTube API compliance audit - make it public in Studio or request the audit.

## Music on recap Shorts
Every recap Short gets a punchy ~1 minute track (fade in/out) from `assets/music_shorts/` (3 synthesized tracks; add your
own royalty-free mp3/m4a there and they are used too). The track varies per game. Regenerate/extend the synthesized ones with
`python scripts/make_music.py`.

## Fast games (rapid / blitz / bullet)
Clocks tick live between moves; captions switch to seconds ("thought for 26 sec", "under 30 seconds left"); polling is every 3 s.
Set repo variable `FALLBACK_ANY=false` to stream only the World Chess Championship.

## Bitrate (no "bitrate too low" warnings)
Streams are encoded at a constant bitrate with a steady 30 fps output: horizontal 1280x720 at 4500k (`VIDEO_BITRATE`), vertical
720x1280 at 4500k (`VERTICAL_BITRATE`, `VERTICAL_OUT`; frames are drawn at 1080x1920 and scaled down). Our picture barely changes, so without CBR padding YouTube saw <1 Mbps and warned.

Timestamps come from the wall clock and audio is read in real time, so the stream cannot fall behind real time
(YouTube's "not receiving enough video" / buffering error).

## Smooth move-by-move replay (player.py)
Lichess sends fast games in bursts, so the stream does not show the raw feed. It shows a replay with a short buffer:
- every move one at a time, in order, never skipped; spacing follows the time the player really spent (clocks), clamped to
  `MIN_GAP`..`MAX_GAP`; a burst of 4 moves is spread out instead of popping up together;
- each move is held back `LAG_FAST` seconds (default 30; `LAG_CLASSICAL` 5 for the World Championship) so bursts can be absorbed;
  if we fall more than `LAG_MAX` seconds behind, it moves a little faster;
- one game at a time, no mid-game switching; when it ends a banner shows who won (`RESULT_HOLD` s), then the next game
  starts from move 1 (ongoing games first, then recently finished ones not yet shown);
- the running clock glides to the value of the next move instead of jumping.
Local test: `python -m streamer.main --pgn samples/game7.pgn --dry-run --seconds 30`.

## Schedule (hands-free)
The workflow runs every 30 minutes (cron `*/30`). If a stream is already running it exits immediately without doing anything.
The World Chess Championship is the one exception: when it starts it replaces a lower-priority stream (e.g. a blitz round).
A scheduled run that finds nothing keeps watching for up to 28 minutes, so no manual runs are needed.

## Self-restarting watcher (no dependence on GitHub's cron)
GitHub's own `schedule` only fires a few times a day. So the `detect` job is a long-lived watcher: it checks Lichess every
minute for 330 minutes, and when it ends (game found, or time up) the `handoff` job dispatches the next run. There is always
exactly one watcher alive (others exit at once). The cron entry is only a backup to restart the chain if it ever breaks.
To stop everything: Actions -> cancel the running "live-chess-stream" run(s). To restart: Run workflow once.

## Engagement layer (why people stay)
The picture itself does the "commentary" (no voice needed):
- **Win-chance bar + graph** (who is winning, how the game swung), engine best move as a green arrow.
- **BLUNDER / MISTAKE / BRILLIANT alerts** with a !! / ?? badge on the piece, backed by an engine that analyses every move *ahead* of the screen (`evalbook.py`).
- **GUESS THE MOVE** pause (up to `QUIZ_MAX` per game): the board freezes with a countdown, viewers answer in the chat, then the real move is revealed.
- **Result card** after every game: winner, accuracy of both players, blunders/mistakes/brilliant counts, turning point.
- Rotating prompts (predict W/B/D, like, subscribe) and a welcome + result message in the live chat (`CHAT_MAX` per stream).
- Titles/descriptions that say what the stream offers; player photos (Wikimedia) in thumbnails with credits.
Tunables: `QUIZ_MAX`, `QUIZ_FAST`, `QUIZ_CLASSICAL`, `FLASH_SECONDS`, `CHAT_ENABLED`, `CHAT_MAX` (repo variables / env).

## Safeguards (what went wrong on Dec 23 and how it is prevented)
Leftover test variables (`MAX_SECONDS`, `BROADCAST_PRIVACY`) cut every stream to ~5 minutes and made it unlisted; the watcher kept
restarting the same round and burned the daily YouTube API quota (10,000 units, resets 08:00 UTC). Now:
- test variables only apply to *manual* `round_id` runs, never to automatic streams;
- a round whose last stream failed or ended early is not restarted for 45 minutes;
- if 4+ streams failed/ended early recently, the watcher pauses (circuit breaker);
- before starting, the watcher probes the YouTube quota and waits if it is exhausted;
- a round only counts as live if a game in it already has moves; apt installs retry;
- less quota per stream (no explicit "complete" call, chat only on the horizontal stream, `CHAT_MAX` 3).
`yt-check` (Actions -> Run workflow) prints whether the YouTube API works and, if not, the exact reason.
