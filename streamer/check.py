"""Decide what to stream; writes rounds=<json list> and live=true/false to $GITHUB_OUTPUT.

- If a stream is already running, do nothing (exit fast) - except that the World Chess Championship takes over from a
  lower-priority stream.
- Otherwise find the World Chess Championship / best fast game. Scheduled runs keep watching for up to WATCH_SECONDS."""
import json, os, sys, time
from . import lichess, running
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
            slim.append({"round_id": r["round_id"], "round_name": r["round_name"], "tour_name": r["tour_name"], "layout": layout})
    print(f"::notice title=live-check::rounds to stream: {slim}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"rounds={json.dumps(slim)}\nlive={'true' if slim else 'false'}\n")


def main():
    manual = os.environ.get("INPUT_ROUND", "").strip()
    if manual:
        return write([{"round_id": manual, "round_name": "", "tour_name": "Live Chess"}])

    # 1) already streaming?  then don't run the flow
    try:
        streams = running.running_streams()
    except Exception as e:
        print(f"::warning title=running-check error::{type(e).__name__}: {e}")
        streams = []
    if streams:
        peek = pick_once()
        if peek and lichess.is_wcc(peek[0]["tour_name"]) and not any(lichess.is_wcc(s["name"]) for s in streams):
            for run_id in sorted({s["run_id"] for s in streams}):
                print(f"::notice title=World Championship::started - stopping run {run_id} (code {running.cancel_run(run_id)})")
            return write(peek)
        print(f"::notice title=already streaming::{[s['name'] for s in streams][:2]} - nothing to do")
        return write([])

    # 2) nothing running: look for a game. Scheduled runs keep watching so a late timer cannot make us miss a start.
    watch = int(os.environ.get("WATCH_SECONDS", "1680")) if os.environ.get("GITHUB_EVENT_NAME") == "schedule" else 0
    deadline = time.time() + watch
    while True:
        rounds = pick_once()
        if rounds or time.time() >= deadline:
            break
        time.sleep(60)
    if rounds:
        kind = "World Chess Championship" if lichess.is_wcc(rounds[0]["tour_name"]) else "fast game"
        print(f"::notice title=selected::{kind}: {rounds[0]['tour_name']} {rounds[0]['round_name']}")
    try:
        print(f"::notice title=lichess active broadcasts::{lichess.active_summary()}")
    except Exception as e:
        print(f"::warning title=active summary error::{e}")
    write(rounds)


if __name__ == "__main__":
    main()
