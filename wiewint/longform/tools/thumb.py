"""YouTube thumbnail (1280x720) from a real photo: python3 -m longform.tools.thumb thylacine   (the recipe is `thumb` in the json)."""
import json
import sys

import numpy as np
from PIL import Image, ImageEnhance

from longform import doc


def main(key):
    q = json.loads((doc.HERE / f"{key}.json").read_text())["thumb"]
    im = Image.open(doc.PICS / key / f"{q['photo']}.jpg").convert("RGB")
    x, y, w = (v * im.width for v in q["box"])
    im = im.crop((int(x), int(y), int(x + w), int(y + w * 9 / 16))).resize((1280, 720), Image.LANCZOS)
    im = ImageEnhance.Contrast(im).enhance(1.25)
    a = np.asarray(im, np.float32)
    dark = np.clip((np.linspace(0, 1, 720) - 0.45) / 0.5, 0, 1)[:, None, None] * 0.85        # the text stands on the dark lower part
    im = Image.fromarray(np.uint8(np.clip(a * np.array([1.04, 0.98, 0.86]) * (1 - dark), 0, 255)))
    yy = q.get("y", 430)
    for line, col, size in q["lines"]:
        t = doc.label(line, size, tuple(col), "Black")
        im.paste(t.convert("RGB"), (q.get("x", 30), yy), t.getchannel("A"))
        yy += int(size * 1.08)
    out = doc.OUT / f"{key}_thumb.jpg"
    im.save(out, quality=92)
    print(out)


if __name__ == "__main__":
    main(sys.argv[1])
