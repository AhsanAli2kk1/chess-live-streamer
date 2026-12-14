"""Automatic player portraits: FIDE id -> Wikidata -> Wikimedia Commons photo -> face-centred square crop (+ credit line).

Order of preference for a player's picture (see thumbnail.player_info):
  1. a photo you put in assets/players/<surname>.jpg  (always wins - use it for the best quality)
  2. a free-licensed portrait from Wikimedia Commons found automatically here
  3. an initials panel (no photo available)
"""
import io, re, urllib.parse
import requests
from PIL import Image, ImageOps

UA = {"User-Agent": "chess-live-streamer/1.0 (https://github.com/AhsanAli2kk1/chess-live-streamer; personal chess channel)"}
CHESS_PLAYER = "Q10873124"
_cache = {}


def _get(url, **kw):
    r = requests.get(url, headers=UA, timeout=15, **kw)
    r.raise_for_status()
    return r


def flip_name(name):
    """'Sindarov, Javokhir' -> 'Javokhir Sindarov'"""
    if "," in (name or ""):
        last, first = [x.strip() for x in name.split(",", 1)]
        return f"{first} {last}"
    return (name or "").strip()


def wikidata_image(fide_id, name):
    """-> (commons file name, label) of a chess player's main image, via FIDE id first, then by name."""
    if fide_id:
        q = ('SELECT ?itemLabel ?img WHERE { ?item wdt:P1440 "%s" . OPTIONAL { ?item wdt:P18 ?img } '
             'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 1') % str(fide_id).strip()
        b = _get("https://query.wikidata.org/sparql", params={"query": q, "format": "json"}).json()["results"]["bindings"]
        if b and "img" in b[0]:
            return urllib.parse.unquote(b[0]["img"]["value"].rsplit("/", 1)[-1]), b[0].get("itemLabel", {}).get("value", "")
    n = flip_name(name)
    if not n:
        return None
    api = "https://www.wikidata.org/w/api.php"
    ids = [e["id"] for e in _get(api, params={"action": "wbsearchentities", "search": n, "language": "en", "type": "item",
                                              "limit": 6, "format": "json"}).json().get("search", [])]
    if not ids:
        return None
    ents = _get(api, params={"action": "wbgetentities", "ids": "|".join(ids), "props": "claims|labels", "format": "json"}).json()["entities"]
    for i in ids:                                                # keep the search ranking, require "chess player" + an image
        c = ents.get(i, {}).get("claims", {})
        jobs = {x["mainsnak"].get("datavalue", {}).get("value", {}).get("id") for x in c.get("P106", [])}
        img = c.get("P18")
        if CHESS_PLAYER in jobs and img:
            return img[0]["mainsnak"]["datavalue"]["value"], ents[i].get("labels", {}).get("en", {}).get("value", n)
    return None


def commons_info(filename, width=900):
    """-> (image url, 'Author / Licence') for a file on Wikimedia Commons."""
    r = _get("https://commons.wikimedia.org/w/api.php", params={"action": "query", "titles": "File:" + filename, "prop": "imageinfo",
                                                                "iiprop": "url|extmetadata", "iiurlwidth": width, "format": "json"}).json()
    ii = next(iter(r["query"]["pages"].values()))["imageinfo"][0]
    meta = ii.get("extmetadata", {})
    artist = re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", "")).strip()
    lic = meta.get("LicenseShortName", {}).get("value", "").strip()
    return ii.get("thumburl") or ii["url"], " / ".join(x for x in (artist[:60] or "unknown author", lic) if x)


def _face_box(img):
    """(x, y, w, h) in pixels of the most prominent face, or None. MediaPipe copes with players looking down at the board;
    the picture is padded so a face that fills the frame is still a size the detector likes."""
    import warnings; warnings.filterwarnings("ignore")
    import numpy as np
    w, h = img.size
    pad = ImageOps.expand(img, border=(w // 2, h // 2), fill=(30, 30, 40)); W, H = pad.size
    arr = np.array(pad); best = None
    try:
        import mediapipe as mp
        for model in (0, 1):
            with mp.solutions.face_detection.FaceDetection(model_selection=model, min_detection_confidence=0.3) as fd:
                for d in fd.process(arr).detections or []:
                    bb = d.location_data.relative_bounding_box
                    box = (bb.xmin * W - w // 2, bb.ymin * H - h // 2, bb.width * W, bb.height * H)
                    k = d.score[0] * box[2] * box[3]
                    if best is None or k > best[0]:
                        best = (k, box)
        if best:
            return best[1]
    except Exception as e:
        print("mediapipe unavailable, falling back:", type(e).__name__)
    try:                                                          # fallback: OpenCV frontal faces
        import cv2
        casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        if not casc.empty():
            f = casc.detectMultiScale(cv2.cvtColor(np.array(img), cv2.COLOR_RGB2GRAY), 1.1, 5, minSize=(max(40, w // 14),) * 2)
            if len(f):
                return tuple(float(v) for v in max(f, key=lambda a: a[2] * a[3]))
    except Exception:
        pass
    return None


def face_square(img, out=800, tight=2.3):
    """Square crop centred on the (largest) face; falls back to the upper centre of the picture."""
    img = img.convert("RGB"); w, h = img.size; cx, cy, side = w / 2, h * 0.38, min(w, h)
    box = _face_box(img)
    if box:
        x, y, fw, fh = box
        cx, cy, side = x + fw / 2, y + fh * 0.55, min(int(fw * tight), w, h)
    side = int(max(32, min(side, w, h)))
    left = int(max(0, min(cx - side / 2, w - side))); top = int(max(0, min(cy - side / 2, h - side)))
    return img.crop((left, top, left + side, top + side)).resize((out, out), Image.LANCZOS)


def get_photo(name, fide_id=None):
    """-> (PIL square portrait, credit line) or None. Never raises."""
    key = (str(fide_id or ""), flip_name(name).lower())
    if key in _cache:
        return _cache[key]
    res = None
    try:
        found = wikidata_image(fide_id, name)
        if found:
            url, credit = commons_info(found[0])
            res = (face_square(Image.open(io.BytesIO(_get(url).content))), f"{found[1] or flip_name(name)}: {credit}")
    except Exception as e:
        print(f"photo lookup failed for {name} ({fide_id}): {type(e).__name__}: {str(e)[:120]}")
    _cache[key] = res
    return res
