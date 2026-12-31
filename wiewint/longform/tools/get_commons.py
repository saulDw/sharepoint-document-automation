"""Download files from the list made by list_commons.py, one polite request at a time (run from wiewint/).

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
L = list(json.loads((D / "list.json").read_text()).values())
for a in sys.argv[1:]:                                  # a number in the list, or name=url (films)
    i, _, url = a.partition("=")
    if not url:
        v = L[int(i)]
        url = v["thumb"] if v["thumb"] and (v["w"] > 1920 or "svg" in v["mime"]) else v["url"]
    f = D / f"{i}{Path(url.split('?')[0]).suffix.lower()}"
    if f.exists():
        continue
    for k in range(20):
        r = requests.get(url, headers={"User-Agent": photos.UA}, timeout=100)
        if r.status_code == 200:
            f.write_bytes(r.content)
            print(i, len(r.content), flush=True)
            break
        if r.status_code != 429 and r.status_code < 500:
            print(i, r.status_code, url, flush=True)
            break
        ra = r.headers.get("retry-after", "")
        print(time.strftime("%H:%M:%S"), i, r.status_code, "retry-after", ra, flush=True)
        time.sleep((int(ra) if ra.isdigit() else 60) + min(5 * k, 60))
    time.sleep(2)
print("DONE", flush=True)
