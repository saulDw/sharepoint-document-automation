"""Upload rendered Shorts to YouTube (YouTube Data API v3), scheduled one per day.

One-time setup (done by the channel owner, never paste keys in chat):
  1. Google Cloud Console: create a project, enable "YouTube Data API v3", configure the OAuth
     consent screen (External, add your own Google account as test user) and create an OAuth
     client of type "TVs and Limited Input devices".
  2. Put its client id and secret in the environment as YT_CLIENT_ID and YT_CLIENT_SECRET.
  3. python3 youtube_upload.py auth        # shows a code: enter it at google.com/device

Then:
  python3 youtube_upload.py plan            # what would be uploaded, with titles and times
  python3 youtube_upload.py upload --start 2026-12-14T18:00 --tz Europe/Brussels

Videos are uploaded as private with a publishAt time, so YouTube publishes them by itself
(one per day by default). Already uploaded files are remembered in out/videos/uploaded.json.
Note: API projects that Google has not audited can only upload private videos; until the
audit passes, publish them by hand in YouTube Studio (the metadata is already filled in).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

HERE = Path(__file__).resolve().parent
VIDEOS = HERE / "out" / "videos"
STATE = VIDEOS / "uploaded.json"
TOKEN = Path(os.environ.get("YT_TOKEN_FILE", Path.home() / ".config" / "whowins" / "youtube_token.json"))
SCOPE = "https://www.googleapis.com/auth/youtube"
DEVICE_URL = "https://oauth2.googleapis.com/device/code"
TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
CATEGORY_PETS_ANIMALS = "15"


# ----------------------------------------------------------------------------- metadata
def video_meta(mp4: Path) -> dict:
    """Title, description and tags for one rendered video (from its .txt description)."""
    desc = mp4.with_suffix(".txt").read_text(encoding="utf-8")
    first = desc.splitlines()[0]
    tags = [w.lstrip("#") for w in desc.split() if w.startswith("#")]
    if mp4.name.startswith("awc_"):
        # "🏆 Animal World Cup – Quarter-Final 3: Hippo vs Gorilla! ..." -> short, searchable title
        head = first.split("!")[0].replace("🏆 ", "")
        stage, pair = head.split(": ", 1)
        stage = stage.replace("Animal World Cup – ", "")
        title = f"{pair}: who wins? 🏆 Animal World Cup {stage} #shorts"
    elif mp4.name.startswith(("story_", "quiz_", "clip_", "diff_")) or "_rematch_" in mp4.name:
        title = first + " #shorts"
    elif mp4.name.startswith("pop_"):
        # "Which Country Has The Most Elephants? 🌍 Watch until #1 ..." -> the question is the title
        title = first.split("?")[0].title() + "? 🌍 #shorts"
    else:
        title = first.split(":")[0] + ": who wins? #shorts"
    return {"title": title[:100], "description": desc[:5000], "tags": tags[:30]}


def queue() -> list[Path]:
    """Videos to post, in order: the World Cup first (match order), then stories, population rankings, then the rest."""
    done = set(load_state())
    vids = (sorted(VIDEOS.glob("awc_*.mp4")) + sorted(VIDEOS.glob("story_*.mp4")) + sorted(VIDEOS.glob("pop_*.mp4"))
            + sorted(VIDEOS.glob("diff_*.mp4")) + sorted(VIDEOS.glob("clip_*.mp4"))
            + sorted(VIDEOS.glob("quiz_*.mp4")) + sorted(VIDEOS.glob("*_photo.mp4"))
            + sorted((VIDEOS / "batch1").glob("*.mp4")))
    return [v for v in vids if v.with_suffix(".txt").exists() and str(v.relative_to(VIDEOS)) not in done]


def schedule(n: int, start: str, tz: str, every_h: float = 24) -> list[str]:
    """RFC 3339 UTC publish times: start, start + every_h, ..."""
    t0 = dt.datetime.fromisoformat(start).replace(tzinfo=ZoneInfo(tz))
    return [(t0 + dt.timedelta(hours=every_h * i)).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            for i in range(n)]


def fmt_of(name: str) -> str:
    """Format of a video file: awc, story, pop, diff, quiz_<game>, fight."""
    if name.startswith("quiz_"):
        return "quiz_" + name.removeprefix("quiz_").removesuffix(".mp4").rstrip("0123456789")
    head = name.split("_")[0]
    return head if head in ("awc", "story", "pop", "diff", "clip") else "fight"


def family(name: str) -> str:
    """Formats that feel the same to a viewer: all quiz games; cup matches and "who wins" fights."""
    f = fmt_of(name).split("_")[0]
    return "fight" if f == "awc" else f


def free_slots(taken: set[str], start: str, tz: str, every_h: float, n: int) -> list[str]:
    """The first n publish times from start on, every_h apart, that are not used by an earlier upload."""
    out, k = [], 0
    while len(out) < n:
        batch = schedule(200, start, tz, every_h)[k:]
        if not batch:
            raise ValueError("no free slots within 200 steps")
        t = batch[0]
        k += 1
        if t not in taken:
            out.append(t)
    return out


def arrange(names: list[str], slots: list[str], posted: dict[str, str]) -> list[tuple[str, str]]:
    """Alternate the formats: no two neighbours of the same family when it can be avoided.

    World Cup matches keep their order: a match is only placed after the previous one is published.
    posted: name -> publish time of everything already scheduled.
    """
    left, plan = list(names), dict(posted)
    every_min = 13                               # hours: more than one 12-hour step
    out = []
    for t in slots:
        ok = [n for n in left if fmt_of(n) != "awc" or all(
            plan.get(m, "") < t for m in plan if fmt_of(m) == "awc" and m < n) and not any(
            fmt_of(m) == "awc" and m < n for m in left)]
        if not ok:
            continue

        def score(n):
            fam = family(n)
            near = min((abs(_hours(t, u)) for m, u in plan.items() if u and family(m) == fam), default=1e6)
            game = min((abs(_hours(t, u)) for m, u in plan.items() if u and fmt_of(m) == fmt_of(n)), default=1e6)
            waiting = sum(family(m) == fam for m in left)
            # never side by side; then the cup and fresh stories first; then the largest pile
            return (fmt_of(n) == "awc" and game >= 24, near >= every_min, fam == "story" and near >= 48, waiting, game, -names.index(n))
        best = max(ok, key=score)
        out.append((best, t))
        plan[best] = t
        left.remove(best)
    return out


def promote(stories: list[str], posted: dict[str, str], slots: list[str], gap_h: float = 48) -> list[tuple]:
    """Give new stories an early slot: [(story, time, displaced video or None, its new time or None)].

    slots: all publish times from the first allowed one on, reaching past the end of the queue.
    A story takes the first slot that is empty or held by a ranking or a fight, at least gap_h away from
    others of its own format (24 h for another quiz game); the displaced video moves to the first empty slot after the whole queue.
    """
    plan, out = dict(posted), []
    for s in stories:
        gap = max(gap_h, 120) if fmt_of(s) == "diff" else gap_h      # only a few of these: spread them out
        for t in slots:
            held = [n for n, u in plan.items() if u == t]
            if any(fmt_of(n) not in ("pop", "fight") for n in held):
                continue
            if any(abs(_hours(t, u)) < (gap if fmt_of(n) == fmt_of(s) else 24 if family(n) == family(s) else 0)
                   for n, u in plan.items()):
                continue
            old = held[0] if held else None
            new = next(u for u in slots if u > max(plan.values())) if old else None
            if old:
                plan[old] = new
            plan[s] = t
            out.append((s, t, old, new))
            break
    return out


def _hours(a: str, b: str) -> float:
    p = lambda x: dt.datetime.strptime(x, "%Y-%m-%dT%H:%M:%SZ")
    return (p(a) - p(b)).total_seconds() / 3600


def body(meta: dict, publish_at: str | None) -> dict:
    status = {"privacyStatus": "private", "selfDeclaredMadeForKids": False}
    if publish_at:
        status["publishAt"] = publish_at
    return {"snippet": {**meta, "categoryId": CATEGORY_PETS_ANIMALS, "defaultLanguage": "en",
                        "defaultAudioLanguage": "en"},
            "status": status}


# ----------------------------------------------------------------------------- state
def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(s: dict):
    STATE.write_text(json.dumps(s, indent=2))


# ----------------------------------------------------------------------------- OAuth (device flow)
def client() -> tuple[str, str]:
    cid, sec = os.environ.get("YT_CLIENT_ID"), os.environ.get("YT_CLIENT_SECRET")
    if not cid or not sec:
        sys.exit("YT_CLIENT_ID / YT_CLIENT_SECRET are not set (add them in the environment settings).")
    return cid, sec


def auth():
    cid, sec = client()
    r = requests.post(DEVICE_URL, data={"client_id": cid, "scope": SCOPE}, timeout=30).json()
    if "device_code" not in r:
        sys.exit(f"Google refused the device request: {r.get('error')} {r.get('error_description', '')}")
    print(f"Open {r['verification_url']} and enter the code: {r['user_code']}", flush=True)
    wait = r.get("interval", 5)
    deadline = time.time() + r["expires_in"]
    while time.time() < deadline:
        time.sleep(wait)
        t = requests.post(TOKEN_URL, data={"client_id": cid, "client_secret": sec, "device_code": r["device_code"],
                                           "grant_type": "urn:ietf:params:oauth:grant-type:device_code"},
                          timeout=30).json()
        if "refresh_token" in t:
            TOKEN.parent.mkdir(parents=True, exist_ok=True)
            TOKEN.write_text(json.dumps({"refresh_token": t["refresh_token"]}))
            TOKEN.chmod(0o600)
            print("Linked. Token saved locally (not in the repo).")
            return
        if t.get("error") == "slow_down":
            wait += 5
        elif t.get("error") != "authorization_pending":
            sys.exit(f"Authorization failed: {t.get('error')} {t.get('error_description', '')}")
    sys.exit("The code expired; run auth again.")


def access_token() -> str:
    cid, sec = client()
    refresh = os.environ.get("YT_REFRESH_TOKEN") or (json.loads(TOKEN.read_text())["refresh_token"]
                                                      if TOKEN.exists() else None)
    if not refresh:
        sys.exit("Not linked yet: run python3 youtube_upload.py auth")
    t = requests.post(TOKEN_URL, data={"client_id": cid, "client_secret": sec, "refresh_token": refresh,
                                       "grant_type": "refresh_token"}, timeout=30).json()
    if "access_token" not in t:
        sys.exit(f"Token refresh failed: {t.get('error')} {t.get('error_description', '')}")
    return t["access_token"]


# ----------------------------------------------------------------------------- upload
def upload_one(token: str, mp4: Path, meta_body: dict) -> str:
    h = {"Authorization": f"Bearer {token}"}
    r = requests.post(UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"},
                      headers={**h, "Content-Type": "application/json; charset=UTF-8",
                               "X-Upload-Content-Type": "video/mp4",
                               "X-Upload-Content-Length": str(mp4.stat().st_size)},
                      data=json.dumps(meta_body), timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"start upload {mp4.name}: {r.status_code} {r.text[:300]}")
    with open(mp4, "rb") as f:
        r2 = requests.put(r.headers["Location"], headers={**h, "Content-Type": "video/mp4"}, data=f, timeout=600)
    if r2.status_code not in (200, 201):
        raise RuntimeError(f"upload {mp4.name}: {r2.status_code} {r2.text[:300]}")
    return r2.json()["id"]


def set_publish(token: str, video_id: str, publish_at: str | None, scheduled: bool = True):
    """Give a private video a publish time, or none (it then stays private); other status fields are kept."""
    url, h = "https://www.googleapis.com/youtube/v3/videos", {"Authorization": f"Bearer {token}"}
    r = requests.get(url, params={"part": "status", "id": video_id}, headers=h, timeout=30)
    r.raise_for_status()
    st = r.json()["items"][0]["status"]
    if st["privacyStatus"] != "private" or (scheduled and "publishAt" not in st):
        raise RuntimeError(f"{video_id} is not a scheduled video any more")
    keep = {k: st[k] for k in ("license", "embeddable", "publicStatsViewable", "selfDeclaredMadeForKids") if k in st}
    when = {"publishAt": publish_at} if publish_at else {}
    r = requests.put(url, params={"part": "status"}, headers=h, timeout=30, json={
        "id": video_id, "status": {**keep, "privacyStatus": "private", **when}})
    if r.status_code != 200:
        raise RuntimeError(f"set_publish {video_id}: {r.status_code} {r.text[:300]}")


def replace(token: str, name: str, state: dict):
    """Swap a scheduled video for its newly rendered file, same publish time. The old upload stays, private and undated."""
    x = state[name]
    left = _hours(x["publishAt"], dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    if left < 0.5:
        return print(f"skipped {name}: already public or about to be")
    if "new" not in x:                           # kept in the state, so a rerun never uploads twice
        x["new"] = upload_one(token, VIDEOS / name, body(video_meta(VIDEOS / name), None))
        save_state(state)
    if x["id"] not in x.setdefault("old", []):
        set_publish(token, x["id"], None)        # first the old one out, so they never both go public
        x["old"].append(x["id"])
        save_state(state)
    set_publish(token, x["new"], x["publishAt"], scheduled=False)
    x["id"] = x.pop("new")
    save_state(state)
    print(f"replaced {name} -> {x['id']}  ({x['publishAt']})", flush=True)


def fix_titles(token: str, state: dict, dry: bool = False, names=()):
    """Give scheduled videos the title that video_meta makes now, soonest first. Public videos only when named."""
    url, h = "https://www.googleapis.com/youtube/v3/videos", {"Authorization": f"Bearer {token}"}
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for name, x in sorted(state.items(), key=lambda a: a[1].get("publishAt") or ""):
        if (name not in names if names else (x.get("publishAt") or "") <= now) or not (VIDEOS / name).with_suffix(".txt").exists():
            continue
        r = requests.get(url, params={"part": "snippet", "id": x["id"]}, headers=h, timeout=30)
        r.raise_for_status()
        sn, title = r.json()["items"][0]["snippet"], video_meta(VIDEOS / name)["title"]
        if sn["title"] == title:
            continue
        if not dry:
            keep = {k: sn[k] for k in ("description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage") if k in sn}
            r = requests.put(url, params={"part": "snippet"}, headers=h, timeout=30, json={"id": x["id"], "snippet": {**keep, "title": title}})
            if r.status_code != 200:
                raise RuntimeError(f"title {name}: {r.status_code} {r.text[:300]}")
        print(("would set " if dry else "set ") + f"{name}: {title}", flush=True)


def deletable(entry: dict, live: dict[str, dict]) -> list[str]:
    """Replaced uploads of one video that may go: private and undated, and the new version is scheduled or public."""
    now = live.get(entry["id"])
    if not now or not (now.get("publishAt") or now["privacyStatus"] == "public"):
        return []
    return [i for i in entry.get("old", []) if i != entry["id"] and i in live
            and live[i]["privacyStatus"] == "private" and "publishAt" not in live[i]]


def cleanup(token: str, state: dict, dry: bool = False):
    """Delete our own replaced uploads (the user's request, 2026-12-27). Never touches anything that is not in `old`."""
    url, h = "https://www.googleapis.com/youtube/v3/videos", {"Authorization": f"Bearer {token}"}
    ids = [i for x in state.values() for i in [x["id"], *x.get("old", [])]]
    live = {}
    for n in range(0, len(ids), 50):
        q = requests.get(url, params={"part": "status", "id": ",".join(ids[n:n + 50])}, headers=h, timeout=30)
        q.raise_for_status()
        live.update({v["id"]: v["status"] for v in q.json()["items"]})
    for name, x in state.items():
        for i in deletable(x, live):
            if not dry:
                q = requests.delete(url, params={"id": i}, headers=h, timeout=30)
                if q.status_code != 204:
                    raise RuntimeError(f"delete {i}: {q.status_code} {q.text[:300]}")
                x["old"].remove(i)
                save_state(state)
            print(("would delete" if dry else "deleted"), i, name, flush=True)


def promote_stories(args):
    state = load_state()
    todo = {v.name: v for v in queue() if fmt_of(v.name) in ("story", "diff", "clip")}
    if args.names:                               # these videos (any format), in this order
        new = {v.name: v for v in queue()}
        todo = {n: new[n] for n in args.names if n in new}
    if not todo:
        return print("no new stories")
    posted = {k: x["publishAt"] for k, x in state.items() if x.get("publishAt")}
    soon = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
    slots = [t for t in schedule(400, args.start, args.tz, args.every) if t > soon]
    moves = promote(list(todo), posted, slots, args.gap)[: args.limit]
    token = None if args.dry_run else access_token()
    for story, t, old, new in moves:
        if token and old:                        # first free the slot, then fill it; a gap is refilled by a rerun
            set_publish(token, state[old]["id"], new)
            state[old]["publishAt"] = new
            save_state(state)
        if token:
            vid = upload_one(token, todo[story], body(video_meta(todo[story]), t))
            state[story] = {"id": vid, "publishAt": t}
            save_state(state)
        print(f"{story} -> {t}" + (f"  ({old} moves to {new})" if old else ""))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["auth", "plan", "upload", "promote", "replace", "cleanup", "titles"])
    ap.add_argument("names", nargs="*", help="replace: re-rendered videos, e.g. quiz_truth1.mp4; promote: which, in order")
    ap.add_argument("--start", help="first publish time, local, e.g. 2026-12-14T18:00")
    ap.add_argument("--tz", default="Europe/Brussels")
    ap.add_argument("--every", type=float, default=24, help="hours between posts")
    ap.add_argument("--gap", type=float, default=48, help="promote: hours between two videos of the same format")
    ap.add_argument("--limit", type=int, default=6, help="max videos this run (API quota: ~6 uploads/day)")
    ap.add_argument("--mix", action="store_true", help="fill the free slots from --start on, alternating formats")
    ap.add_argument("--dry-run", action="store_true", help="promote, cleanup, titles: only show what would happen")
    args = ap.parse_args(argv)
    if args.cmd == "auth":
        return auth()
    if args.cmd == "replace":
        token, state = access_token(), load_state()
        for n in args.names:
            replace(token, n, state)
        return
    if args.cmd == "cleanup":
        return cleanup(access_token(), load_state(), args.dry_run)
    if args.cmd == "titles":
        return fix_titles(access_token(), load_state(), args.dry_run, args.names)
    if args.cmd == "promote":
        return promote_stories(args)
    if args.mix:
        state, todo = load_state(), {str(v.relative_to(VIDEOS)): v for v in queue()}
        posted = {k: x["publishAt"] for k, x in state.items() if x.get("publishAt")}
        slots = free_slots(set(posted.values()), args.start, args.tz, args.every, len(todo) + 30)
        order = arrange(list(todo), slots, posted)
        if args.cmd == "upload":
            order = order[: args.limit]
        vids, times = [todo[n] for n, _ in order], [t for _, t in order]
    else:
        vids = queue()[: args.limit]
        times = schedule(len(vids), args.start, args.tz, args.every) if args.start else [None] * len(vids)
    if args.cmd == "plan":
        for v, t in zip(vids, times):
            print(f"{t or 'private, no date'}  {v.name}  |  {video_meta(v)['title']}")
        return
    token = access_token()
    state = load_state()
    for v, t in zip(vids, times):
        vid = upload_one(token, v, body(video_meta(v), t))
        state[str(v.relative_to(VIDEOS))] = {"id": vid, "publishAt": t}
        save_state(state)
        print(f"uploaded {v.name} -> https://youtube.com/shorts/{vid}  (publishes {t or 'never: private'})")


if __name__ == "__main__":
    main()
