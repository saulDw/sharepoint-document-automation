"""Free CC-BY animal models from Sketchfab, downloaded with the user's API token.

The token is injected by the network proxy for api.sketchfab.com, so no key is
stored here. Models land in assets/<species>.glb (not committed). CC-BY requires
credit: put `credits()` in every video description.
"""
import json
import sys
import urllib.request
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"
API = "https://api.sketchfab.com/v3/models/"

# species -> (sketchfab uid, author, title, default action, real height in m)
MODELS = {
    "lion": ("6da45f5d5a9f4733b195c6f03c92d33c", "Tarun.Teja", "realistic Lion 3d model", "Unreal Take", 1.25),
    "tiger": ("860f119b7a9f485096136789eedee908", "animalanimator", "Siberian Tiger - Rigged, Animated, Fur (Amur)", "01_Idle", 1.1),
    "elephant": ("436483857ce84c77bd0f6c76fb3d4d2d", "animalanimator", "African Elephant Bull - Rigged & Animated", "01_Idle", 3.2),
    "grizzly": ("bffc3c87d2d148ff8533e1cc8a11c9f1", "WildMesh_3D", "Realistic Animated Bear 3D Model", "Attack_StandAngry_01_High", 2.1),
    "wolf": ("23a3a563d48049d5b9844ddc1b5b6e79", "igor-lir", "Animated Wolf", "GltfAnimation 0", 0.85),
}
# scenery: name -> (sketchfab uid, author, title, height in m)
PROPS = {
    "acacia": ("6ebb011b88ce43e6b7f8b21ac3a6af96", "scadl", "Acacia", 7.0),
    "acacia_big": ("8ecbf19fc881403c8183cfe3892371ea", "horatimer", "Free Acacia African", 9.0),
    "tree": ("d989c0f801d847b9a74992ec4ddcfdfc", "danielpetrov", "Realistic Tree", 10.0),
    "tree_small": ("07844825706d4d86bd36302ece765ee8", "syedabbas0815", "Realistic Tree", 6.0),
}
LICENSE = "CC BY 4.0"


def _entry(name: str):
    return MODELS.get(name) or PROPS[name]


def path(species: str) -> Path:
    return ASSETS / f"{species}.glb"


def fetch(species: str, force: bool = False) -> Path:
    uid = _entry(species)[0]
    out = path(species)
    if out.exists() and not force:
        return out
    with urllib.request.urlopen(API + uid + "/download") as r:
        info = json.load(r)
    url = (info.get("glb") or info["source"])["url"]
    if not url.startswith("https://sketchfab-prod-media.s3.amazonaws.com/"):
        raise ValueError(f"unexpected download host: {url[:60]}")
    ASSETS.mkdir(exist_ok=True)
    urllib.request.urlretrieve(url, out)
    return out


def credits(names=None) -> str:
    keys = names or [*MODELS, *PROPS]
    return "\n".join(
        f'"{_entry(k)[2]}" by {_entry(k)[1]} (sketchfab.com/3d-models/{_entry(k)[0]}), {LICENSE}' for k in keys
    )


if __name__ == "__main__":
    for sp in sys.argv[1:] or [*MODELS, *PROPS]:
        print(sp, fetch(sp))
    print(credits(sys.argv[1:] or None))
