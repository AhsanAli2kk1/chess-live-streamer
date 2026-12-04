"""Detect live important rounds; writes rounds=<json list> and live=true/false to $GITHUB_OUTPUT."""
import json, os, sys
from . import lichess
from .config import MAX_STREAMS


def main():
    manual = os.environ.get("INPUT_ROUND", "").strip()
    rounds = []
    if manual:
        rounds = [{"round_id": manual, "round_name": "", "tour_name": "Live Chess"}]
    else:
        try:
            rounds = lichess.find_live_rounds()[:MAX_STREAMS]
        except Exception as e:
            print(f"::warning title=live-check error::{type(e).__name__}: {e}")
        try:
            print(f"::notice title=lichess active broadcasts::{lichess.active_summary()}")
        except Exception as e:
            print(f"::warning title=active summary error::{e}")
    slim = [{k: r[k] for k in ("round_id", "round_name", "tour_name")} for r in rounds]
    print(f"::notice title=live-check::live rounds matching WATCH_KEYWORDS: {slim}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"rounds={json.dumps(slim)}\nlive={'true' if slim else 'false'}\n")


main()
