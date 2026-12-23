"""Free animal photos from Wikimedia Commons, with license check and credits.

Only licenses that allow commercial reuse are accepted (CC0, public domain, CC BY, CC BY-SA).
Every photo used in a video must be credited: see `credits()`.

    python3 photos.py search lion            # list candidates (title, size, license)
    python3 photos.py fetch                  # download every photo in PHOTOS
"""
import os
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://commons.wikimedia.org/w/api.php"
UA = "WhoWinsVideoPipeline/0.1 (python script fetching CC-licensed images)"
DIR = Path(__file__).parent / "assets" / "photos"
OK_LICENSES = re.compile(r"^(CC0|Public domain|PD|CC BY(-SA)? [0-9.]+)", re.I)

# species -> Commons file title (picked by hand: animal clearly visible, side or 3/4 view)
PHOTOS: dict[str, list[str]] = {
    # order: 0 portrait (face), 1 full body side view, 2 aggressive / roaring
    "lion": ["File:011 The lion king Tryggve in the Serengeti National Park Photo by Giles Laurent.jpg",
             "File:Asiatic lion 03.jpg",
             "File:Lion (Panthera leo) old male Chobe.jpg"],
    "tiger": ["File:Roaring tiger.JPG",
              "File:Bengal tiger (Panthera tigris tigris) female.jpg",
              "File:Bengal tiger roaring.png"],
    "elephant": ["File:Desert elephant (Loxodonta africana) male.jpg",
                 "File:178 Male African bush elephant in Etosha National Park Photo by Giles Laurent.jpg",
                 "File:016c Desert-adapted elephant dust bathing in Damaraland Photo by Giles Laurent.jpg"],
    "bull": ["File:Bull (Bos taurus) (33950814286).jpg",
             "File:Bos taurus indicus (cropped).jpg",
             "File:Bull 001.JPG"],
    "hippo": ["File:Hippo (Hippopotamus amphibius) head in water.jpg",
              "File:Hipopótamo (Hippopotamus amphibius), parque nacional de Chobe, Botsuana, 2018-07-28, DD 82.jpg",
              "File:Chobe River Front, Botswana (2625496300).jpg"],
    "rhino": ["File:White Rhinoceros Alert 2019-07-27.jpg",
              "File:166 White rhinoceros in Otjozondjupa Region Photo by Giles Laurent.jpg",
              "File:109 Male White rhinoceros walking in the Kalahari Desert of Namibia Photo by Giles Laurent.jpg"],
    "grizzly": ["File:Grizzly Bear (Ursus arctos ssp.).jpg",
                "File:Ursus arctos horribilis - 3.jpg",
                "File:Grizzly Denali edit.jpg"],
    "gorilla": ["File:Portrait of western lowland silverback in rainforest.jpg",
                "File:Lowland Gorilla (8973697544).jpg",
                "File:Mountain gorilla (Gorilla beringei beringei) yawn.jpg"],
    "crocodile": ["File:Cocodrilo del Nilo (Crocodylus niloticus), reserva natural Masái Mara, Kenia, 2024-05-20, DD 70.jpg",
                  "File:Cocodrilo del Nilo (Crocodylus niloticus), reserva natural Masái Mara, Kenia, 2024-05-20, DD 71.jpg",
                  "File:Crocodylus niloticus - Oasis Park - 001.jpg"],
    "wolf": ["File:Loup gris (Canis lupus ).jpg",
             "File:Canis lupus Ernstbrunn.jpg",
             "File:Canis lupus lupus in Alpenzoo, Innsbruck.jpg"],
    # population rankings and quizzes only (no fight stats)
    "snowleopard": ["File:Panthera uncia Shynghyz Tama Zoo 2015-09-20.jpg",
             "File:Panthera uncia - Zoo Karlsruhe.jpg",
             "File:Panthera uncia (33172899150).jpg"],
    "camel": ["File:Camelus dromedarius in Saudi Arabia (8400052348).jpg",
             "File:07. Camel Profile, near Silverton, NSW, 07.07.2007.jpg",
             "File:Camelus dromedarius - Réserve africaine de Sigean 01.jpg"],
    "horse": ["File:Biandintz eta zaldiak - modified2.jpg",
             "File:Equus ferus caballus, Hückeswagen (DE) -- 2022 -- 0066.jpg"],
    "goat": ["File:Bovidae Capra aegagrus hircus (Westafrikanische Zwergziege) 1.1.jpg",
             "File:Cabra (Capra aegagrus hircus), Zoo de Ciudad Ho Chi Minh, Vietnam, 2013-08-14, DD 03.JPG"],
    "chicken": ["File:Gallus gallus domesticus (Parque Quevedo).006 - Leon.jpg",
             "File:Gallus gallus domesticus - Lanzarote.jpg"],
}


def _open(url: str, timeout: int = 30) -> bytes:
    """GET with a descriptive User-Agent; waits and retries when Wikimedia rate-limits (429)."""
    for attempt in range(10):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 9:
                raise
            time.sleep(min(60, int(e.headers.get("Retry-After") or 0) or 5 * 2 ** attempt))
    raise RuntimeError("unreachable")


def _get(params: dict) -> dict:
    return json.loads(_open(API + "?" + urllib.parse.urlencode({"format": "json", **params})))


def _clean(html: str) -> str:
    return re.sub(r"<[^>]+>", "", html or "").strip()


def info(titles: list[str]) -> list[dict]:
    """Image url, size, license and author for Commons file titles."""
    out = []
    for i in range(0, len(titles), 40):
        d = _get({"action": "query", "titles": "|".join(titles[i:i + 40]), "prop": "imageinfo",
                  "iiprop": "url|size|extmetadata", "iiurlwidth": int(os.environ.get("PHOTO_WIDTH", 1920)),
                  "iiextmetadatafilter": "LicenseShortName|Artist|LicenseUrl"})
        for p in d.get("query", {}).get("pages", {}).values():
            if "imageinfo" not in p:
                continue
            ii = p["imageinfo"][0]
            m = ii.get("extmetadata", {})
            out.append({"title": p["title"], "url": ii.get("thumburl") or ii["url"],
                        "width": ii["width"], "height": ii["height"],
                        "license": _clean(m.get("LicenseShortName", {}).get("value")),
                        "author": _clean(m.get("Artist", {}).get("value")),
                        "page": "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(p["title"].replace(" ", "_"))})
    return out


def allowed(lic: str) -> bool:
    return bool(OK_LICENSES.match(lic or "")) and "NC" not in (lic or "").upper()


def search(query: str, n: int = 40) -> list[dict]:
    d = _get({"action": "query", "list": "search", "srsearch": f"{query} filetype:bitmap",
              "srnamespace": 6, "srlimit": n})
    titles = [s["title"] for s in d.get("query", {}).get("search", [])]
    return [x for x in info(titles) if allowed(x["license"]) and x["width"] >= 1200]


def path(species: str, i: int = 0) -> Path:
    return DIR / f"{species}_{i}.jpg"


def fetch(species: str | None = None) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    meta_file = DIR / "credits.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    for sp, titles in PHOTOS.items():
        if species and sp != species:
            continue
        titles = [titles] if isinstance(titles, str) else titles
        found = {x["title"]: x for x in info(titles)}
        small = [t for t in titles if t in found and "/thumb/" not in found[t]["url"]]
        if small:  # smaller than 1920 px: ask for the next standard thumbnail width, never the original
            os.environ["PHOTO_WIDTH"], width = "1280", os.environ.get("PHOTO_WIDTH")
            found.update({x["title"]: x for x in info(small)})
            os.environ.pop("PHOTO_WIDTH") if width is None else os.environ.__setitem__("PHOTO_WIDTH", width)
        for i, title in enumerate(titles):
            x = found[title]  # Commons returns pages in its own order: keep ours
            if not allowed(x["license"]):
                raise SystemExit(f"{x['title']}: license {x['license']!r} not allowed")
            if not path(sp, i).exists() or meta.get(f"{sp}_{i}", {}).get("title") != title:
                path(sp, i).write_bytes(_open(x["url"], timeout=60))
                time.sleep(1)
                print("ok", sp, i, x["title"], x["license"])
            meta[f"{sp}_{i}"] = x
            meta_file.write_text(json.dumps(meta, indent=1))   # after every photo: retries resume


def cut(species: str | None = None) -> None:
    """Cut the animal out of each fetched photo with rembg (transparent PNG in DIR/cut/)."""
    from rembg import new_session, remove
    session = new_session("isnet-general-use")
    (DIR / "cut").mkdir(parents=True, exist_ok=True)
    for src in sorted(DIR.glob("*_[0-9].jpg")):
        dst = DIR / "cut" / (src.stem + ".png")
        if (species and not src.stem.startswith(species + "_")) or (dst.exists() and dst.stat().st_mtime > src.stat().st_mtime):
            continue
        from PIL import Image
        remove(Image.open(src).convert("RGB"), session=session).save(dst)
        print("cut", src.stem)


def credits(species: list[str]) -> list[str]:
    meta_file = DIR / "credits.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    lines = []
    for key, x in sorted(meta.items()):
        if key.rsplit("_", 1)[0] in species:
            name = x["title"].removeprefix("File:")
            lines.append(f'"{name}" by {x["author"] or "unknown"} ({x["page"]}), {x["license"]}')
    return lines


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "search":
        for x in search(" ".join(sys.argv[2:])):
            print(f'{x["width"]}x{x["height"]}  {x["license"]:<14} {x["title"]}')
    elif len(sys.argv) >= 2 and sys.argv[1] == "fetch":
        fetch(sys.argv[2] if len(sys.argv) > 2 else None)
    elif len(sys.argv) >= 2 and sys.argv[1] == "cut":
        cut(sys.argv[2] if len(sys.argv) > 2 else None)
    else:
        print(__doc__)
