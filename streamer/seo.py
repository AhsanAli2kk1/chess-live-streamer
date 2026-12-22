"""YouTube SEO for every live stream.

What the research says matters (and what we do about it):
  * the main keyword in the first ~30 characters of the title and in the first line of the description  -> built here;
  * 2-3 relevant hashtags (YouTube shows 3 above the title, counts at most 15) and a few tags only       -> built here;
  * keywords people really type                                                                         -> YouTube autocomplete;
  * chapters (>= 3, first at 0:00, >= 10 s) and clearly named playlists                                  -> main.py / youtube.py;
  * after a live stream, rewrite the title/description so the recording is searchable                    -> final_meta().
Honest note: SEO improves *discoverability*; nobody can guarantee a video goes viral.
"""
import re
import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; chess-live-streamer)"}
KINDS = (("chess960", "Chess960"), ("fischer random", "Chess960"), ("bullet", "Bullet Chess"), ("blitz", "Blitz Chess"), ("rapid", "Rapid Chess"))


def short(n):
    n = n or "?"
    return (n.split(",")[0] if "," in n else n.split()[0]).strip()


def suggestions(q, limit=8):
    """What people actually type on YouTube after `q` (unofficial autocomplete endpoint; returns [] if unreachable)."""
    try:
        r = requests.get("https://suggestqueries.google.com/complete/search", params={"client": "firefox", "ds": "yt", "q": q, "hl": "en"},
                         headers=UA, timeout=8)
        r.raise_for_status()
        return [s for s in r.json()[1] if isinstance(s, str)][:limit]
    except Exception:
        return []


def split_event(tour):
    parts = [p.strip() for p in (tour or "").split("|")]
    return parts[0], (parts[1] if len(parts) > 1 else "")


def cut(s, n):
    """Truncate at a word boundary."""
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0]


def shorten(text, limit=44):
    """Make an event name fit: common compressions first, then keep the start and the last word (usually the year)."""
    for old, new in (("Chess & Fischer Random", "Chess960"), ("Championships", "Champs"), ("Championship", "Champs")):
        if len(text) <= limit:
            break
        text = text.replace(old, new)
    if len(text) <= limit:
        return text
    words = text.split()
    for k in range(len(words) - 1, 1, -1):
        cand = " ".join(words[:k] + words[-1:])
        if len(cand) <= limit:
            return cand
    return text[:limit].rsplit(" ", 1)[0]


def kind_label(tour, wcc):
    if wcc:
        return "World Championship"
    core, qual = split_event(tour)
    for text in (qual.lower(), core.lower()):
        for key, label in KINDS:
            if key in text:
                return label
    return "Fast Chess"


def camel(text, words=3, limit=26):
    w = [x for x in re.findall(r"[A-Za-z0-9]+", text) if x.lower() not in ("the", "of", "and", "chess")][:words]
    tag = "".join(x.capitalize() if not x.isdigit() else x for x in w)
    return ("#" + tag)[:limit] if tag else ""


def hashtags(tour, wcc, kind):
    core, _ = split_event(tour)
    ev = "#WorldChessChampionship" if wcc else camel(core)
    first = [t for t in (ev, "#livechess", "#chess") if t]          # YouTube shows the first three above the title
    more = [t for t in ("#" + kind.replace(" ", ""), "#chessstream", "#chesstournament") if t.lower() not in [x.lower() for x in first]]
    return first, more[:3]


def live_title(tour, rnd, names, kind, wcc, top_player, vertical):
    core, qual = split_event(tour); core = shorten(core)
    rnd = (rnd or "").strip()
    if wcc:
        body, suffix = f"🔴 {names} LIVE | {core} {rnd}".strip(), " | Win Chance & Blunder Alerts"
    else:
        ft = f" ft. {top_player}" if top_player else ""
        q = f" {qual}" if qual and qual.lower() not in core.lower() and qual.lower() not in kind.lower() else ""
        body, suffix = f"🔴 {kind} LIVE | {core}{q} {rnd}{ft}".replace("  ", " ").strip(), " | Guess the Move & Win Chance"
    if vertical:
        return cut(body, 90) + " #Shorts"
    return body + suffix if len(body) + len(suffix) <= 100 else cut(body, 100)


def research(names, tour, kind, wcc):
    """Real search phrases (YouTube autocomplete) for this stream, de-duplicated."""
    core, _ = split_event(tour)
    queries = [f"{names} live" if wcc else f"{kind.lower()} live", core + " live", "live chess"] + ([f"{names}"] if wcc else [])
    out, seen = [], set()
    for q in queries:
        for s in suggestions(q):
            s = s.strip().lower()
            if s and s not in seen and "chess" in s or (s and s not in seen and any(w in s for w in names.lower().split())):
                seen.add(s); out.append(s)
    return out[:14]


def live_meta(st, tour, rnd, kind, wcc, vertical, lag, playlist_url, credits, round_id, keywords=None):
    A, B = short(st["white"]), short(st["black"])
    names = f"{A} vs {B}"
    top = None
    try:
        elo = {A: int(st.get("welo") or 0), B: int(st.get("belo") or 0)}
        best = max(elo, key=elo.get)
        top = best if elo[best] >= 2650 else None
    except Exception:
        pass
    kws = keywords if keywords is not None else research(names, tour, kind, wcc)
    first, more = hashtags(tour, wcc, kind)
    core, _ = split_event(tour)
    ev = f"{core} {rnd}".strip()
    title = live_title(tour, rnd, names, kind, wcc, top, vertical)
    hook = (f"Watch {names} LIVE in the {ev}: every move shown one by one with win chance, engine best move, blunder alerts and guess-the-move challenges."
            if wcc else
            f"Watch {kind.lower()} chess LIVE from the {ev}: top games move by move with win chance, engine best move, blunder alerts and guess-the-move challenges.")
    d = [hook, " ".join(first), "",
         f"{ev}: every game is shown move by move, never skipping a move, about {int(lag)} seconds behind the live feed so it is easy to follow.", "",
         "WHAT YOU WILL SEE",
         "- WIN CHANCE bar and graph: who is winning right now, plus the engine's best move (green arrow)",
         "- BLUNDER / MISTAKE / BRILLIANT alerts the moment they happen",
         "- GUESS THE MOVE: type your move in the chat before it is played",
         "- RESULT CARD after every game: accuracy of both players, blunders and the turning point", "",
         "PREDICT THE WINNER in the chat: W (White), B (Black) or D (Draw)."]
    if st.get("white") and st.get("welo"):
        d += ["", f"Top board: {st['white']} ({st.get('welo')}) vs {st['black']} ({st.get('belo')})."]
    if kws:
        d += ["", "People also search: " + ", ".join(kws[:4]) + "."]
    if playlist_url:
        d += ["", f"More live chess games: {playlist_url}"]
    d += ["", "Like and subscribe so you never miss a game!", "",
          "Unofficial stream: no official video or audio is used. Moves and clocks via the Lichess broadcast feed.",
          f"Lichess round: {round_id}"]
    if credits:
        d += ["", "Player photos (Wikimedia Commons): " + "; ".join(credits)]
    d += ["", " ".join(first + more) + (" #Shorts" if vertical else "")]
    primary = (f"{names} live" if wcc else f"{kind.lower()} live")
    tags = [primary, f"{names}", core, f"{kind.lower()}", "chess live", "live chess", "chess today", "chess analysis", "chess engine analysis",
            "chess tournament live", "chess live stream", "chess 2026"] + kws
    seen, out, total = set(), [], 0
    for t in tags:
        t = t.strip()
        if t and t.lower() not in seen and total + len(t) + 1 <= 450:
            seen.add(t.lower()); out.append(t); total += len(t) + 1
    return {"title": cut(title, 100), "description": "\n".join(d)[:4900], "tags": out, "hashtags": first + more, "keywords": kws}


def chapters_text(chapters):
    """[(offset_seconds, label)] -> 'm:ss label' lines; needs >= 3 chapters, first at 0:00."""
    if len(chapters) < 3:
        return ""
    lines = []
    for i, (t, label) in enumerate(chapters):
        t = 0 if i == 0 else int(t)
        lines.append(f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d} {label}" if t >= 3600 else f"{t // 60}:{t % 60:02d} {label}")
    return "\n".join(lines)


def final_meta(live, tour, rnd, kind, wcc, games, chapters, vertical):
    """After the stream: a searchable title (no 'LIVE') + description with the result and chapters. games = [(white, black, result)]"""
    core, _ = split_event(tour); core = shorten(core); rnd = (rnd or "").strip()
    if len(games) == 1:
        w, b, res = games[0]
        outcome = {"1-0": f"{short(w)} wins", "0-1": f"{short(b)} wins", "1/2-1/2": "Draw"}.get(res, "Full game")
        title = f"{short(w)} vs {short(b)}: {outcome} | {core} {rnd} Full Game Analysis"
        summary = f"{short(w)} vs {short(b)} - {outcome} ({res}). Full game with win chance, blunder alerts and engine analysis."
    elif games:
        title = f"{core} {rnd}: {len(games)} Games with Analysis & Blunder Alerts"
        summary = f"{len(games)} games from the {core} {rnd}, shown move by move with win chance, blunder alerts and engine analysis."
    else:
        return None
    title = (cut(title, 90) + " #Shorts") if vertical else cut(title, 100)
    ch = chapters_text(chapters)
    body = live["description"].split("\n", 1)
    desc = summary + "\n" + (body[1] if len(body) > 1 else "") + (("\n\nCHAPTERS\n" + ch) if ch else "")
    return {"title": title, "description": desc[:4900], "tags": live["tags"]}
