"""Upload a finished long film (never #shorts), private with a publish time, plus its thumbnail.

    python3 -m longform.tools.upload thylacine --at 2027-01-03T17:00 [--dry-run]       # Brussels time
The .srt cannot go along: captions need a scope that Google's device flow (code at google.com/device) does not give. Add it in Studio.
"""
import argparse
import datetime as dt
import json
from zoneinfo import ZoneInfo

import requests

import youtube_upload as yt
from longform import doc

STATE = doc.OUT / "uploaded.json"


def meta(key):
    d = json.loads((doc.HERE / f"{key}.json").read_text())
    m = {"title": d["yt_title"], "description": (doc.OUT / f"{key}.txt").read_text(), "tags": d["hashtags"]}
    assert len(m["title"]) <= 100 and len(m["description"].encode()) < 5000 and "#short" not in (m["title"] + m["description"]).lower()
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("key")
    ap.add_argument("--at", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    at = dt.datetime.fromisoformat(a.at).replace(tzinfo=ZoneInfo("Europe/Brussels")).astimezone(dt.timezone.utc)
    assert at > dt.datetime.now(dt.timezone.utc), "the publish time is in the past"
    b = yt.body(meta(a.key), at.strftime("%Y-%m-%dT%H:%M:%SZ"))
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if a.dry_run or a.key in state:
        return print(state.get(a.key), json.dumps(b, indent=1, ensure_ascii=False))
    token = yt.access_token()
    state[a.key] = {"id": yt.upload_one(token, doc.OUT / f"{a.key}.mp4", b), "publishAt": b["status"]["publishAt"]}
    STATE.write_text(json.dumps(state, indent=1))                # before the thumbnail, so a rerun never uploads twice
    print("uploaded", state[a.key], flush=True)
    r = requests.post("https://www.googleapis.com/upload/youtube/v3/thumbnails/set", params={"videoId": state[a.key]["id"]}, timeout=120,
                      headers={"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"}, data=(doc.OUT / f"{a.key}_thumb.jpg").read_bytes())
    print("thumbnail", r.status_code, "" if r.ok else r.text[:300])


if __name__ == "__main__":
    main()
