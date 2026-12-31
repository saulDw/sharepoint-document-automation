"""Voice-over (free and offline) and word-timed captions.

The narrator is `voices/narrator_A.wav` (speak.py, Qwen3-TTS), chosen by the user on 2026-12-31. The Kokoro voices (bm_george...) still
work by name; for those:
Every line of the script is synthesized separately, so we know exactly when it starts and
ends; inside a line, word times are spread by character length (good enough for captions).
Model files (Apache 2.0) come from the kokoro-onnx GitHub releases and are not committed.
"""
from __future__ import annotations

import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TTS_DIR = HERE / "assets" / "tts"
RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
VOICE = "narrator_A"          # see speak.py; the Kokoro voices are faster to make but sound more synthetic
TTS_PYTHON = Path("/root/ttsenv/bin/python")
SPEED = 1.1
SR = 24000

STAT_WORDS = {  # field -> (spoken label, unit)
    "weight_kg": ("Weight", "kilos"),
    "speed_kmh": ("Top speed", "kilometers per hour"),
    "bite_N": ("Bite force", "newtons"),
    "weapons": ("Weapons", "out of ten"),
    "armor": ("Armor", "out of ten"),
}


@dataclass
class Line:
    key: str                     # "hook", "stat:weight_kg", "fight", "result", "cta"
    text: str
    audio: np.ndarray | None = None
    words: list[tuple[str, float, float]] = field(default_factory=list)   # (word, start s, end s)

    @property
    def duration(self) -> float:
        return 0.0 if self.audio is None else len(self.audio) / SR


def spoken_number(v: float) -> str:
    return f"{v:,.0f}" if v >= 1000 else f"{v:g}"


def script(a: dict, b: dict, result: dict, stat_fields) -> list[Line]:
    """The words of a 1 vs 1 video. English only, no disclaimer."""
    lines = [Line("hook", f"{a['name']} versus {b['name']}. Who wins?")]
    for f in stat_fields:
        label, unit = STAT_WORDS[f]
        va, vb = a[f], b[f]
        if va is None and vb is None:
            continue
        sa = spoken_number(va) if va is not None else "none"
        sb = spoken_number(vb) if vb is not None else "none"
        lines.append(Line(f"stat:{f}", f"{label}: {sa} versus {sb} {unit}."))
    lines.append(Line("fight", "Fight!"))
    lines.append(Line("result", result["reason"].replace("K.O.", "K O")))
    lines.append(Line("cta", "Disagree? Tell us in the comments!"))
    return lines


def group_counts(result: dict) -> list[int]:
    """Counts shown in a 1 vs N video: the steps up to the tipping point, or a few failures."""
    return result.get("steps") or [1, 10, 100, 1000]


def group_script(g: dict, single: dict, result: dict, stat_fields) -> list[Line]:
    """The words of a 1 vs N video ("How many wolves does it take to beat one grizzly?")."""
    plural, one = g["plural"].lower(), single["name"].lower()
    lines = [Line("hook", f"How many {plural} does it take to beat one {one}?")]
    lines += [ln for ln in script(g, single, {"reason": ""}, stat_fields) if ln.key.startswith("stat:")]
    counts = group_counts(result)
    n = result.get("tipping_point")
    for i, c in enumerate(counts):
        who = f"One {g['name'].lower()}" if c == 1 else f"{c} {plural}"
        lines.append(Line(f"step:{i}", f"{who}!" if c == n else f"{who}? Not enough!"))
    lines.append(Line("result", result["reason"]))
    lines.append(Line("cta", "Disagree? Tell us in the comments!"))
    return lines


def ensure_models() -> tuple[Path, Path]:
    TTS_DIR.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        p = TTS_DIR / f
        if not p.exists():
            urllib.request.urlretrieve(RELEASE + f, p)
    return TTS_DIR / FILES[0], TTS_DIR / FILES[1]


def word_times(text: str, duration: float, lead: float = 0.05, tail: float = 0.15):
    """Spread words over the spoken part of a clip, proportional to their length."""
    words = text.split()
    weights = [len(w) + 2 for w in words]
    span = max(0.1, duration - lead - tail)
    t, out = lead, []
    for w, k in zip(words, weights):
        d = span * k / sum(weights)
        out.append((w, t, t + d))
        t += d
    return out


def narrate(lines: list[Line], voice: str) -> list[Line]:
    """Takes of the designed narrator, made once and kept; `speed` does not apply, he has his own pace."""
    import json
    import subprocess
    import soundfile as sf
    import speak
    todo = list(dict.fromkeys(ln.text for ln in lines if not speak.take(voice, ln.text).with_suffix(".json").exists()))
    if todo:
        if not TTS_PYTHON.exists():
            raise SystemExit(f"no {TTS_PYTHON}: make the venv as described in speak.py")
        subprocess.run([str(TTS_PYTHON), str(HERE / "speak.py"), voice], input=json.dumps(todo), text=True, check=True)
    for ln in lines:
        p = speak.take(voice, ln.text)
        a, sr = sf.read(p, dtype="float32")
        assert sr == SR
        ln.audio = a * (0.09 / max(1e-6, float(np.sqrt(np.mean(a ** 2)))))      # every line equally loud
        ln.words = [tuple(w) for w in json.loads(p.with_suffix(".json").read_text())]
    return lines


def synthesize(lines: list[Line], voice: str = VOICE, speed: float = SPEED) -> list[Line]:
    if (HERE / "voices" / f"{voice}.wav").exists():
        return narrate(lines, voice)
    from kokoro_onnx import Kokoro
    model, voices = ensure_models()
    k = Kokoro(str(model), str(voices))
    for ln in lines:
        audio, sr = k.create(ln.text, voice=voice, speed=speed, lang="en-gb" if voice.startswith("b") else "en-us")
        assert sr == SR
        ln.audio = np.asarray(audio, dtype=np.float32)
        ln.words = word_times(ln.text, ln.duration)
    return lines


def chunks(words, max_words: int = 3):
    """Caption chunks of up to max_words words; a chunk ends early after punctuation."""
    out, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) == max_words or w[0][-1] in ".?!,:":
            out.append((" ".join(x[0] for x in cur), cur[0][1], cur[-1][2]))
            cur = []
    if cur:
        out.append((" ".join(x[0] for x in cur), cur[0][1], cur[-1][2]))
    return out


# ----------------------------------------------------------------------------- sound effects
def _env(n, attack, decay):
    t = np.arange(n) / SR
    return np.minimum(t / max(attack, 1e-4), 1.0) * np.exp(-t / decay)


def sfx_impact(seed=0) -> np.ndarray:
    """Cartoon punch: low thump + short noise crack. No gore, just a 'BAM'."""
    rnd = np.random.default_rng(seed)
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    thump = np.sin(2 * np.pi * (90 * t - 60 * t ** 2)) * _env(n, 0.003, 0.12)
    crack = rnd.standard_normal(n) * _env(n, 0.001, 0.025)
    return (0.9 * thump + 0.5 * crack).astype(np.float32)


def sfx_whoosh(dur=0.45, seed=1) -> np.ndarray:
    rnd = np.random.default_rng(seed)
    n = int(dur * SR)
    noise = rnd.standard_normal(n)
    # crude band-pass sweep: moving-average low-pass with a shrinking window
    out = np.empty(n)
    acc, win = 0.0, 40
    for i in range(n):
        w = int(win - 30 * i / n)
        acc += (noise[i] - acc) / max(w, 2)
        out[i] = acc
    env = np.sin(np.pi * np.arange(n) / n) ** 2
    return (out * env * 1.6).astype(np.float32)


def sfx_ding() -> np.ndarray:
    n = int(0.8 * SR)
    t = np.arange(n) / SR
    tone = sum(np.sin(2 * np.pi * f * t) / k for k, f in enumerate((880, 1320, 1760), 1))
    return (0.35 * tone * _env(n, 0.002, 0.25)).astype(np.float32)


def mix(total_s: float, events) -> np.ndarray:
    """events: (start seconds, mono float32 array, gain). Returns a normalized mono track."""
    out = np.zeros(int(total_s * SR) + SR, dtype=np.float32)
    for t0, clip, gain in events:
        i = int(t0 * SR)
        j = min(len(out), i + len(clip))
        out[i:j] += gain * clip[: j - i]
    peak = float(np.max(np.abs(out))) or 1.0
    return out / peak * 0.89


def write_wav(path: Path, audio: np.ndarray):
    import soundfile as sf
    sf.write(str(path), audio, SR)
