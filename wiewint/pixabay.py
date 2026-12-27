"""Find free animal video clips on Pixabay (Pixabay Content License: commercial use allowed, no resale as stock).

Needs PIXABAY_API_KEY as an environment variable; the key goes in the URL, so never print a URL or a raw error.
python3 pixabay.py "jaguar cat" "male lion"   -> adds the results to clips.json (metadata only, no footage)
"""
import json
import os
import sys
from pathlib import Path

import requests

API = "https://pixabay.com/api/videos/"
CATALOG = Path(__file__).with_name("clips.json")


def entry(hit, query):
    """One catalogue line: the best rendition up to 1920 px wide, plus what the credits need."""
    sizes = [v for v in hit["videos"].values() if v.get("url") and v.get("width")]
    fit = [v for v in sizes if v["width"] <= 1920] or sizes
    best = max(fit, key=lambda v: v["width"])
    return {"query": query, "tags": hit["tags"], "duration": hit["duration"], "w": best["width"], "h": best["height"],
            "url": best["url"], "thumb": best.get("thumbnail", ""), "user": hit["user"], "page": hit["pageURL"]}


def search(query, key, n=20):
    try:
        r = requests.get(API, params={"key": key, "q": query, "category": "animals", "video_type": "film",
                                      "safesearch": "true", "per_page": n}, timeout=30)
    except requests.RequestException as e:
        raise SystemExit(f"Pixabay request failed: {type(e).__name__}") from None
    if r.status_code != 200:
        raise SystemExit(f"Pixabay answered {r.status_code}: {r.text[:120].replace(key, '***')}")
    return {str(h["id"]): entry(h, query) for h in r.json()["hits"]}


def main(queries):
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        raise SystemExit("PIXABAY_API_KEY is not set")
    clips = json.loads(CATALOG.read_text()) if CATALOG.exists() else {}
    for q in queries:
        found = search(q, key)
        new = {k: v for k, v in found.items() if k not in clips}
        clips.update(new)
        print(f"{q}: {len(found)} found, {len(new)} new")
    CATALOG.write_text(json.dumps(clips, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
