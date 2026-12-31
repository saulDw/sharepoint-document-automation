"""Download files from the list made by list_commons.py, one polite request at a time (run from wiewint/).

Originals are refused for shared addresses (429); Wikimedia asks for its standard thumbnail sizes (w.wiki/GHai) instead, so take the
largest of those. A file that is refused goes to the back of the queue, so that one film cannot block all the photos.

    python3 longform/tools/get_commons.py 3 12 23 ...     # numbers in the list -> commons/<number>.<ext>
"""
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, ".")
import photos

D = Path("assets/longform/thylacine/commons")
SIZES = (1920, 1280, 960, 500, 330)


def thumb(v):
    """URL of the largest standard thumbnail that is smaller than the original."""
    url = v["url"].split("?")[0]
    name = url.rsplit("/", 1)[1]
    w = next((s for s in SIZES if s < v["w"]), 250)
    return url.replace("upload.", "thumb.").replace("/commons/", "/commons/thumb/") + f"/{w}px-{name}" + (".png" if name.endswith(".svg") else "")


def main(args):
    items = list(json.loads((D / "list.json").read_text()).values())
    queue = [(a.partition("=")[0], a.partition("=")[2] or thumb(items[int(a)])) for a in args]
    refused = 0
    while queue and refused < 60:
        i, url = queue.pop(0)
        f = D / f"{i}{Path(url.split('?')[0]).suffix.lower()}"
        if f.exists():
            continue
        r = requests.get(url, headers={"User-Agent": photos.UA}, timeout=100)
        if r.status_code == 200:
            f.write_bytes(r.content)
            refused = 0
            print(i, len(r.content), url.rsplit("/", 1)[1][:60], flush=True)
            time.sleep(3)
        elif r.status_code == 429 or r.status_code >= 500:
            refused += 1
            ra = r.headers.get("retry-after", "")
            print(time.strftime("%H:%M:%S"), i, r.status_code, "retry-after", ra, flush=True)
            queue.append((i, url))
            time.sleep((int(ra) if ra.isdigit() else 60) + min(5 * refused, 50))
        else:
            print(i, r.status_code, url, flush=True)
    print("DONE, left:", [i for i, _ in queue], flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
