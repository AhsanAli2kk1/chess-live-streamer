"""The watcher. Decides what to stream and writes rounds=<json list> and live=true/false to $GITHUB_OUTPUT.

GitHub's own cron fires only a few times a day, so this job is a long-lived watcher: it polls Lichess once a minute for up to
WATCH_MIN minutes (default 330), then the workflow starts the next watcher (see live.yml 'handoff'). Rules:
- only one watcher at a time;
- if a stream is already running: do nothing, except that the World Chess Championship replaces a lower-priority stream;
- otherwise stream the World Chess Championship or the best fast game as soon as one is live."""
import json, os, time
from . import lichess, running, youtube
from .config import MAX_STREAMS, VERTICAL_STREAMS, FALLBACK_ANY


def pick_once():
    try:
        if os.environ.get("WATCH_KEYWORDS", "").strip():           # explicit override
            return lichess.find_live_rounds()[:MAX_STREAMS]
        return lichess.pick_streams(allow_fast=FALLBACK_ANY)       # World Chess Championship, else the best FAST game
    except Exception as e:
        print(f"::warning title=live-check error::{type(e).__name__}: {e}")
        return []


def write(rounds):
    slim = []
    for r in rounds:
        for layout in (["landscape", "vertical"] if VERTICAL_STREAMS else ["landscape"]):
            slim.append({"round_id": r["round_id"], "round_name": r["round_name"], "tour_name": r["tour_name"], "layout": layout,
                         "auto": "" if r.get("manual") else "--auto"})      # a manual round id may be replayed even if finished
    print(f"::notice title=live-check::rounds to stream: {slim}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"rounds={json.dumps(slim)}\nlive={'true' if slim else 'false'}\n")


def guard(rounds):
    """Safety checks before starting a stream: no restart loops, and no attempt while the YouTube quota is used up."""
    jobs = safe(running.recent_stream_jobs, [])
    if running.breaker_open(jobs):
        return [], "several streams failed or were cut short in the last 45 min - pausing to protect the YouTube quota"
    if running.round_cooling(rounds[0]["round_id"], jobs):
        return [], f"{rounds[0]['tour_name']} {rounds[0]['round_name']}: its last stream ended early or failed - cooling down 45 min"
    ok, why = safe(youtube.quota_ok, (True, ""))
    if not ok:
        return [], f"YouTube API not available ({why}) - quotaExceeded resets daily at 08:00 UTC; waiting"
    return rounds, ""


def safe(fn, default):
    try:
        return fn()
    except Exception as e:
        print(f"::warning title=github-api error::{type(e).__name__}: {str(e)[:150]}")
        return default


def main():
    manual = os.environ.get("INPUT_ROUND", "").strip()
    if manual:
        return write([{"round_id": manual, "round_name": "", "tour_name": "Live Chess", "manual": True}])

    if safe(running.other_watchers, []):
        print("::notice title=watcher::another watcher is already running - this run ends")
        return write([])

    minutes = int(os.environ.get("WATCH_MIN") or 330)
    deadline = time.time() + minutes * 60
    print(f"::notice title=watcher::watching Lichess every minute for {minutes} min")
    rounds, announced, last_note = [], False, ""
    while True:
        streams = safe(running.running_streams, [])
        rounds = pick_once()
        if rounds and not streams:
            rounds, note = guard(rounds)
            if note and note != last_note:
                print(f"::notice title=holding back::{note}"); last_note = note
        if streams:
            if rounds and lichess.is_wcc(rounds[0]["tour_name"]) and not any(lichess.is_wcc(s["name"]) for s in streams):
                for run_id in sorted({s["run_id"] for s in streams}):
                    print(f"::notice title=World Championship::started - stopping run {run_id} (code {running.cancel_run(run_id)})")
                break
            rounds = []                                             # something is already streaming: do nothing
            if not announced:
                print(f"::notice title=already streaming::{[s['name'] for s in streams][:2]} - waiting"); announced = True
        elif rounds:
            break
        if time.time() >= deadline:
            rounds = []
            break
        time.sleep(60)
    if rounds:
        kind = "World Chess Championship" if lichess.is_wcc(rounds[0]["tour_name"]) else "fast game"
        print(f"::notice title=selected::{kind}: {rounds[0]['tour_name']} {rounds[0]['round_name']}")
    write(rounds)


if __name__ == "__main__":
    main()
