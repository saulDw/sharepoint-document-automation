"""Relief maps for the documentaries: real elevation, an adjustable sea level and an animal's range that shrinks over time.

Elevation: Terrain Tiles (Mapzen/Tilezen on AWS Open Data; ETOPO1, GMTED2010, SRTM, Geoscience Australia...), 0.1 m Terrarium PNGs.
Two renderers: `flat()` looks straight down, `oblique()` flies over the relief in real perspective (numba, one ray per column).
"""
from __future__ import annotations

import io
import math
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from numba import njit

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "longform" / "maps"
TILE = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
CREDIT = "Relief: Terrain Tiles (Mapzen/Tilezen, AWS Open Data), with data from ETOPO1, GMTED2010, SRTM and Geoscience Australia"
W, H = 1920, 1080
AREAS = {"sahul": (5, 85, 179.5, -54, 14), "strait": (7, 134, 160, -48, -34), "tasmania": (9, 143.2, 149.6, -44.2, -38.9),
         "atlantic": (5, -100, 45, 32, 73), "newfoundland": (7, -66, -45, 43.5, 54), "iceland": (9, -25.5, -19.6, 62.7, 65.2)}   # zoom, lon, lat


def merc(lon, lat, z):
    """lon/lat -> global pixel at zoom z."""
    n = 256 * 2 ** z
    la = np.radians(lat)
    return (np.asarray(lon) + 180) / 360 * n, (1 - np.arcsinh(np.tan(la)) / math.pi) / 2 * n


class Area:
    def __init__(self, name: str):
        self.z, lo0, lo1, la0, la1 = AREAS[name]
        x0, y0 = merc(lo0, la1, self.z)
        x1, y1 = merc(lo1, la0, self.z)
        self.tx, self.ty = int(x0 // 256), int(y0 // 256)
        self.nx, self.ny = int(x1 // 256) - self.tx + 1, int(y1 // 256) - self.ty + 1
        self.name = name
        self.elev = self._elevation()
        self.h, self.w = self.elev.shape
        gy, gx = np.gradient(cv2.GaussianBlur(self.elev, (0, 0), 0.8))
        k = {5: 0.012, 7: 0.03, 9: 0.05}[self.z]
        nz = 1 / np.sqrt(1 + (gx * k) ** 2 + (gy * k) ** 2)
        self.shade = ((0.62 * nz + 0.55 * (-gx * k * -0.7 + -gy * k * -0.7) * nz) * 1.25).clip(0.12, 1.5).astype(np.float32)

    def _elevation(self) -> np.ndarray:
        p = ASSETS / f"{self.name}_{self.z}_{self.tx}_{self.ty}_{self.nx}x{self.ny}.npy"     # the name holds the area: new bounds, new file
        if p.exists():
            return np.load(p)
        import requests
        from PIL import Image

        def get(ij):
            r = requests.get(TILE.format(z=self.z, x=self.tx + ij[0], y=self.ty + ij[1]), timeout=60)
            r.raise_for_status()
            a = np.asarray(Image.open(io.BytesIO(r.content)).convert("RGB"), np.float32)
            return ij, a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
        out = np.zeros((self.ny * 256, self.nx * 256), np.float32)
        with ThreadPoolExecutor(6) as ex:
            for (i, j), a in ex.map(get, [(i, j) for i in range(self.nx) for j in range(self.ny)]):
                out[j * 256:j * 256 + 256, i * 256:i * 256 + 256] = a
        # land below sea level (Lake Eyre) is not sea: only what is joined to the ocean is
        n, lab, st, _ = cv2.connectedComponentsWithStats((out <= 0).astype(np.uint8), connectivity=4)
        small = st[:, cv2.CC_STAT_AREA] < 0.01 * out.size
        small[0] = False
        out[small[lab]] = 1.5
        p.parent.mkdir(parents=True, exist_ok=True)
        np.save(p, out)
        return out

    def px(self, lon, lat):
        """lon/lat -> pixel in this area's arrays."""
        x, y = merc(lon, lat, self.z)
        return x - self.tx * 256, y - self.ty * 256


@lru_cache(maxsize=2)
def area(name: str) -> Area:
    return Area(name)


# ------------------------------------------------------------------------------ colour
def _lut(stops):
    v, c = zip(*stops)
    c = np.array(c, np.float32)
    return np.array(v, np.float32), c


LAND = _lut([(0, (74, 84, 62)), (150, (92, 98, 68)), (400, (118, 112, 78)), (900, (140, 126, 96)), (1600, (168, 158, 136)), (4000, (235, 235, 232))])
SEA = _lut([(-6000, (7, 15, 26)), (-3000, (9, 22, 36)), (-200, (14, 40, 58)), (-60, (22, 62, 80)), (0, (36, 88, 104))])


def _ramp(lut, e):
    v, c = lut
    return np.stack([np.interp(e, v, c[:, k]) for k in range(3)], -1).astype(np.float32)


def ground(a: Area, sea: float = 0.0) -> np.ndarray:
    """RGB float texture of the whole area for a sea level in metres; the exposed shelf has its own pale green."""
    e = a.elev
    land = _ramp(LAND, np.maximum(e, 0))
    shelf = np.array((108, 112, 80), np.float32)
    k = np.clip(-e / 25, 0, 1)[..., None]
    land = (land * (1 - k) + shelf * k) * a.shade[..., None]
    water = _ramp(SEA, np.minimum(e - sea, 0)) * (0.75 + 0.25 * a.shade[..., None])
    m = np.clip((e - sea) / 6 + 0.5, 0, 1)[..., None]
    img = water * (1 - m) + land * m
    edge = np.exp(-((e - sea) / 7.0) ** 2)[..., None] * 60 * (e > -200)[..., None]       # a thin bright coast line
    img = img + edge * np.array((0.8, 0.95, 1.0), np.float32)
    x = np.minimum(np.arange(a.w), np.arange(a.w)[::-1]) / 130                # fade to open sea at the sides, nothing smears out there
    k = np.clip(x, 0, 1).astype(np.float32)[None, :, None]
    return img * k + np.array((8, 19, 31), np.float32) * (1 - k)


# ------------------------------------------------------------------------------ the range of an animal
def noise(shape, seed=3, octaves=(6, 14, 34)) -> np.ndarray:
    rng = np.random.default_rng(seed)
    out = np.zeros(shape, np.float32)
    for i, n in enumerate(octaves):
        g = rng.normal(size=(n, int(n * shape[1] / shape[0]) + 1)).astype(np.float32)
        out += cv2.resize(g, (shape[1], shape[0]), interpolation=cv2.INTER_CUBIC) / (i + 1)
    return out / out.std()


def gone_by(a: Area, anchors, wobble: float) -> np.ndarray:
    """For every place the moment at which the animal had gone there: a smooth surface through anchor points (lon, lat, time).
    The range at time t is `gone > t`, so it shrinks towards the places where it held out longest."""
    from scipy.interpolate import RBFInterpolator
    k = 16
    pts = np.array([a.px(lon, lat) for lon, lat, _ in anchors]) / a.w
    val = np.array([v for *_, v in anchors], float)
    yy, xx = np.mgrid[0:a.h:k, 0:a.w:k] / a.w
    f = RBFInterpolator(pts, val, kernel="linear", smoothing=0.002)(np.stack([xx.ravel(), yy.ravel()], 1)).reshape(xx.shape)
    f = cv2.resize(np.clip(f, val.min(), val.max()).astype(np.float32), (a.w, a.h), interpolation=cv2.INTER_CUBIC)
    return np.clip(f + wobble * noise(f.shape), val.min(), val.max())


def home(a: Area, sea: float, lon: float, lat: float) -> np.ndarray:
    """1 on the land mass that holds (lon, lat) at this sea level, 0 on every other island."""
    _, lab = cv2.connectedComponents((a.elev > sea).astype(np.uint8), connectivity=4)
    x, y = a.px(lon, lat)
    m = (lab == lab[int(y), int(x)]).astype(np.uint8)
    return cv2.GaussianBlur(cv2.dilate(m, np.ones((5, 5), np.uint8)).astype(np.float32), (0, 0), 1)


AMBER = np.array((255, 150, 38), np.float32)


def with_range(a: Area, img: np.ndarray, gone: np.ndarray, t: float, soft: float, sea: float = 0.0, strength: float = 0.62,
               inside=1.0) -> np.ndarray:
    """Amber where the animal still lives, with faint tiger stripes and a glowing border."""
    d = (gone - t) / soft
    land = np.clip((a.elev - sea) / 6 + 0.5, 0, 1) * inside
    m = np.clip(d + 0.5, 0, 1) * land
    yy, xx = np.mgrid[0:a.h, 0:a.w].astype(np.float32)
    s = 0.5 + 0.5 * np.sin((xx * 0.92 + yy * 0.25 + 9 * np.sin(yy / 41)) * 2 * np.pi / {5: 15, 7: 24, 9: 40}[a.z])
    k = (m * strength * (0.80 + 0.20 * s))[..., None]
    lum = (0.45 + 0.55 * a.shade)[..., None]
    out = img * (1 - k) + AMBER * lum * k
    glow = np.exp(-(d / 0.55) ** 2) * land * (m > 0)
    return out + glow[..., None] * np.array((120, 80, 25), np.float32)


# ------------------------------------------------------------------------------ cameras
def flat(a: Area, img: np.ndarray, lon: float, lat: float, width_deg: float) -> np.ndarray:
    """Straight down: `width_deg` degrees of longitude across the frame."""
    x, y = a.px(lon, lat)
    s = W / (width_deg / 360 * 256 * 2 ** a.z)
    M = np.array([[s, 0, W / 2 - s * x], [0, s, H / 2 - s * y]], np.float32)
    return cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).clip(0, 255)


def flat_xy(a: Area, lon, lat, clon, clat, width_deg):
    x, y = a.px(lon, lat)
    cx, cy = a.px(clon, clat)
    s = W / (width_deg / 360 * 256 * 2 ** a.z)
    return W / 2 + s * (x - cx), H / 2 + s * (y - cy)


@njit(cache=True, fastmath=True)
def _fly(elev, tex, out, cx, cy, cz, yaw, focal, hor, far, zs):
    h, w = elev.shape
    oh, ow = out.shape[:2]
    fx, fy = np.sin(yaw), -np.cos(yaw)
    rx, ry = np.cos(yaw), np.sin(yaw)
    for i in range(ow):
        k = (i - ow / 2) / focal
        dx, dy = fx + rx * k, fy + ry * k
        top = oh
        z = 1.0
        while z < far and top > 0:
            x, y = cx + dx * z, cy + dy * z
            if 1 <= x < w - 2 and 1 <= y < h - 2:
                x0, y0 = int(x), int(y)
                ax, ay = x - x0, y - y0
                a, b, c, d = (1 - ax) * (1 - ay), ax * (1 - ay), (1 - ax) * ay, ax * ay
                e = elev[y0, x0] * a + elev[y0, x0 + 1] * b + elev[y0 + 1, x0] * c + elev[y0 + 1, x0 + 1] * d
                s = (cz - e * zs) / z * focal + hor
                if s < top:
                    y1 = max(0, int(s))
                    f = min(1.0, max(0.0, (z / far - 0.45) / 0.55))
                    f = f * f
                    for q in range(3):
                        v = tex[y0, x0, q] * a + tex[y0, x0 + 1, q] * b + tex[y0 + 1, x0, q] * c + tex[y0 + 1, x0 + 1, q] * d
                        v = v * (1 - f) + (26.0, 38.0, 50.0)[q] * f
                        for r in range(y1, min(top, oh)):
                            out[r, i, q] = v
                    top = y1
            z += max(0.35, z * z / (focal * cz) * 0.7)


def oblique(a: Area, img: np.ndarray, sea: float, lon: float, lat: float, height: float, dist: float, yaw_deg: float,
            zs: float = 0.02, look: float = 0.42) -> np.ndarray:
    """Fly over the relief. The camera looks at (lon, lat) from `dist` pixels away at `height` pixels; zs exaggerates the mountains."""
    ss = 2
    x, y = a.px(lon, lat)
    yaw = math.radians(yaw_deg)
    cx, cy = x - math.sin(yaw) * dist, y + math.cos(yaw) * dist
    focal = 1.15 * W * ss
    out = np.empty((H * ss, W * ss, 3), np.float32)
    out[:] = (26, 38, 50)
    hor = H * ss * (0.5 + look * 0.1) - height / dist * focal         # the target lands just below the middle
    e = np.maximum(a.elev, sea).astype(np.float32)
    _fly(e, img.astype(np.float32), out, cx, cy, height + max(0.0, sea) * zs, yaw, focal, hor, dist * 6.0, zs)
    return cv2.resize(out, (W, H), interpolation=cv2.INTER_AREA).clip(0, 255)


def vignette(img: np.ndarray, k: float = 0.55) -> np.ndarray:
    return img * _vig(k)


@lru_cache(maxsize=4)
def _vig(k):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.hypot((xx - W / 2) / (W / 2), (yy - H / 2) / (H / 2))
    return (1 - k * np.clip(r - 0.45, 0, 1) ** 1.6)[..., None]
