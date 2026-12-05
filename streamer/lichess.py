"""Lichess broadcast access (public, no token needed)."""
import io, time
import chess.pgn
import requests
from .config import WATCH

BASE = "https://lichess.org"
S = requests.Session()
S.headers["User-Agent"] = "chess-live-streamer (personal YouTube commentary bot)"


def _get(url, **kw):
    r = S.get(url, timeout=20, **kw)
    if r.status_code == 429:
        time.sleep(60)
        r = S.get(url, timeout=20, **kw)
    r.raise_for_status()
    return r


def _is_live(rd):
    if rd.get("ongoing"):
        return True
    starts = rd.get("startsAt")
    if starts and not rd.get("finished"):
        age = time.time() - starts / 1000
        return 0 <= age < 30 * 60  # just started; the 'ongoing' flag can lag a little
    return False


def find_live_rounds(keywords=None):
    """Return [{'round_id','round_name','tour_name'}] for live broadcast rounds matching keywords."""
    keywords = WATCH if keywords is None else keywords
    data = _get(f"{BASE}/api/broadcast/top").json()
    out = []
    for item in data.get("active", []):
        tour = item.get("tour", {})
        name = tour.get("name", "")
        hits = [i for i, k in enumerate(keywords) if k in name.lower()]
        if keywords and not hits:
            continue
        prio = min(hits) if hits else 0
        rounds = list(item.get("rounds", []))
        if item.get("round"):
            rounds.append(item["round"])
        for rd in rounds:
            if rd.get("id") and _is_live(rd):
                out.append({"round_id": rd["id"], "round_name": rd.get("name", ""), "tour_name": name, "prio": prio})
    seen, uniq = set(), []
    for r in sorted(out, key=lambda r: r["prio"]):
        if r["round_id"] not in seen:
            seen.add(r["round_id"]); uniq.append(r)
    return uniq


def parse_games(pgn_text):
    games, f = [], io.StringIO(pgn_text)
    while True:
        g = chess.pgn.read_game(f)
        if g is None:
            break
        games.append(g)
    return games


def fetch_round_games(round_id):
    r = _get(f"{BASE}/api/broadcast/round/{round_id}.pgn", params={"clocks": "true", "comments": "true"})
    return parse_games(r.text)


def _elo(g):
    try:
        return int(g.headers.get("WhiteElo", 0)) + int(g.headers.get("BlackElo", 0))
    except ValueError:
        return 0


def pick_game(games):
    """Prefer an ongoing game (highest rated); otherwise the last game."""
    live = [g for g in games if g.headers.get("Result", "*") == "*"]
    if live:
        return max(live, key=_elo), True
    return (games[-1] if games else None), False


def active_summary(limit=8):
    """Debug helper: [(tour name, round name, ongoing?)] for what Lichess lists as active."""
    data = _get(f"{BASE}/api/broadcast/top").json()
    out = []
    for item in data.get("active", [])[:limit]:
        rd = item.get("round") or (item.get("rounds") or [{}])[-1]
        out.append((item.get("tour", {}).get("name"), rd.get("name"), rd.get("ongoing")))
    return out


EXCLUDE = ("tcec", "computer", "engine", "cccc", "stockfish", "leela", "lc0", "children", "kids", "junior", "youth", "school", "cadet", "boys", "girls", " u8", " u10", " u12", " u14", " u16", " u18", " u20")


def live_rounds_any():
    """Every live broadcast round except children's / junior events."""
    data = _get(f"{BASE}/api/broadcast/top").json()
    out, seen = [], set()
    for item in data.get("active", []):
        name = item.get("tour", {}).get("name", "")
        if any(x in " " + name.lower() for x in EXCLUDE):
            continue
        rounds = list(item.get("rounds", [])) + ([item["round"]] if item.get("round") else [])
        for rd in rounds:
            if rd.get("id") and rd["id"] not in seen and _is_live(rd):
                seen.add(rd["id"]); out.append({"round_id": rd["id"], "round_name": rd.get("name", ""), "tour_name": name})
    return out


ENGINES = ("stockfish", "leela", "lc0", "komodo", "torch", "berserk", "obsidian", "viridithas", "caissa", "koivisto", "ethereal", "reckless", "monty", "alexandria")


def best_live_round():
    """Fallback: the live round whose top game has the highest combined rating."""
    best = None
    for r in live_rounds_any()[:8]:
        try:
            live = [g for g in fetch_round_games(r["round_id"]) if g.headers.get("Result", "*") == "*"]
        except Exception:
            continue
        if not live:
            continue
        if any(e in (g.headers.get("White", "") + g.headers.get("Black", "")).lower() for g in live for e in ENGINES):
            continue
        score = max(_elo(g) for g in live)
        print(f"fallback candidate: {r['tour_name']} {r['round_name']} score={score}")
        if best is None or score > best[0]:
            best = (score, r)
    return best[1] if best else None
