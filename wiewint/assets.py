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
LICENSE = "CC BY 4.0"


def path(species: str) -> Path:
    return ASSETS / f"{species}.glb"


def fetch(species: str, force: bool = False) -> Path:
    uid = MODELS[species][0]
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


def credits(species=None) -> str:
    keys = species or MODELS
    return "\n".join(
        f'"{MODELS[k][2]}" by {MODELS[k][1]} (sketchfab.com/3d-models/{MODELS[k][0]}), {LICENSE}' for k in keys
    )


if __name__ == "__main__":
    for sp in sys.argv[1:] or MODELS:
        print(sp, fetch(sp))
    print(credits(sys.argv[1:] or None))
