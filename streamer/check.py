"""Detect live important rounds; writes rounds=<json list> and live=true/false to $GITHUB_OUTPUT."""
import json, os, sys
from . import lichess
from .config import MAX_STREAMS, VERTICAL_STREAMS, FALLBACK_ANY


def main():
    manual = os.environ.get("INPUT_ROUND", "").strip()
    rounds = []
    if manual:
        rounds = [{"round_id": manual, "round_name": "", "tour_name": "Live Chess"}]
    else:
        try:
            if os.environ.get("WATCH_KEYWORDS", "").strip():       # explicit override
                rounds = lichess.find_live_rounds()[:MAX_STREAMS]
            else:                                                   # World Chess Championship, else the best FAST game
                rounds = lichess.pick_streams(allow_fast=FALLBACK_ANY)
                if rounds:
                    kind = "World Chess Championship" if lichess.is_wcc(rounds[0]["tour_name"]) else "fast game"
                    print(f"::notice title=selected::{kind}: {rounds[0]['tour_name']} {rounds[0]['round_name']}")
        except Exception as e:
            print(f"::warning title=live-check error::{type(e).__name__}: {e}")
        try:
            print(f"::notice title=lichess active broadcasts::{lichess.active_summary()}")
        except Exception as e:
            print(f"::warning title=active summary error::{e}")
    slim = []
    for r in rounds:
        for layout in (["landscape", "vertical"] if VERTICAL_STREAMS else ["landscape"]):
            slim.append({"round_id": r["round_id"], "round_name": r["round_name"], "tour_name": r["tour_name"], "layout": layout})
    print(f"::notice title=live-check::live rounds matching WATCH_KEYWORDS: {slim}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"rounds={json.dumps(slim)}\nlive={'true' if slim else 'false'}\n")


main()
