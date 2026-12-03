"""Cheap check run by the cron workflow: prints 'live=true/false' for $GITHUB_OUTPUT."""
import os, sys
from . import lichess

def main():
    try:
        rounds = lichess.find_live_rounds()
    except Exception as e:
        print(f"::warning title=live-check error::{type(e).__name__}: {e}"); rounds = []
    live = "true" if rounds else "false"
    print(f"::notice title=live-check::live rounds matching WATCH_KEYWORDS: {rounds}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f: f.write(f"live={live}\n")

main()
