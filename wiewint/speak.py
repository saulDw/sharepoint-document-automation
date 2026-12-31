"""The narrator of the videos: Qwen3-TTS (Apache 2.0) speaking with a voice designed from a written description (voices/<name>.wav; it is
nobody's voice; chosen by the user for the documentaries and the Shorts, 2026-12-31). Runs in its own venv, started by voice.synthesize():

    python3 -m venv /root/ttsenv && /root/ttsenv/bin/pip install qwen-tts soundfile
    /root/ttsenv/bin/python speak.py narrator_A < texts.json        # a JSON list of texts; takes that exist are skipped

Makes one take per text in assets/tts/takes/ (.wav + .json with the time of every word). Whisper checks every take: when its words differ
too much from the script, or it is far too long for the text, it is spoken again. CPU: about 5 s of work per second of speech.
"""
import difflib
import json
import re
import sys
import time
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TAKES = HERE / "assets" / "tts" / "takes"


def take(name: str, text: str) -> Path:
    return TAKES / f"{zlib.crc32((name + text).encode()):08x}.wav"


ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
        "nineteen").split()
TENS = "x x twenty thirty forty fifty sixty seventy eighty ninety".split()


def spell(n: int) -> str:
    """Whisper writes "45" where the script may say "forty-five": compare both as words, without spaces."""
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + (ONES[n % 10] if n % 10 else "")
    for k, name in ((10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= k:
            return spell(n // k) + name + (spell(n % k) if n % k else "")


def norm(w: str) -> str:
    w = re.sub(r"(?<=\d),(?=\d)", "", w.lower())
    return re.sub(r"[^a-z]", "", re.sub(r"\d{1,12}", lambda m: spell(int(m[0])), w))


def trim(a: np.ndarray, sr: int) -> np.ndarray:
    """Without the silence before and after the words (0.05 s and 0.15 s stay)."""
    n = sr // 100
    r = np.sqrt(np.mean(a[: len(a) // n * n].reshape(-1, n) ** 2, 1))
    on = np.nonzero(r > 0.03 * r.max())[0]
    return a[max(0, (on[0] - 5) * n): (on[-1] + 16) * n]


def align(text: str, audio: np.ndarray, sr: int, asr):
    """[(word of the script, start, end)] and how well the take matches the script (0-1)."""
    k = 16000 / sr
    a = np.interp(np.arange(0, len(audio) * k) / k, np.arange(len(audio)), audio).astype(np.float32)
    got = [(norm(c["text"]), c["timestamp"][0]) for c in asr({"raw": a, "sampling_rate": 16000}, return_timestamps="word")["chunks"]]
    want = text.split()
    m = difflib.SequenceMatcher(None, [norm(w) for w in want], [g[0] for g in got], autojunk=False)
    t = np.full(len(want), np.nan)
    for b in m.get_matching_blocks():
        for i in range(b.size):
            t[b.a + i] = got[b.b + i][1]
    ok = ~np.isnan(t)
    pos = np.cumsum([0] + [len(w) + 1 for w in want])                 # words that Whisper wrote differently (numbers): in between
    t = np.maximum.accumulate(np.interp(pos[:-1], np.r_[-1, pos[:-1][ok], pos[-1]], np.r_[0, t[ok], len(audio) / sr]))
    flat = [re.sub("hundredand", "hundred", "".join(x)) for x in (map(norm, want), (g[0] for g in got))]
    match = difflib.SequenceMatcher(None, *flat, autojunk=False).ratio()
    return [[w, float(x), float(y)] for w, x, y in zip(want, t, np.r_[t[1:], len(audio) / sr])], match


def main(name: str, texts: list[str]):
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel
    from transformers import pipeline
    TAKES.mkdir(parents=True, exist_ok=True)
    tts = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-Base", device_map="cpu", dtype=torch.float32)
    ref = tts.create_voice_clone_prompt(ref_audio=str(HERE / "voices" / f"{name}.wav"), ref_text=(HERE / "voices" / f"{name}.txt").read_text().strip())
    asr = pipeline("automatic-speech-recognition", "openai/whisper-base.en", device="cpu", chunk_length_s=30)
    for i, text in enumerate(texts):
        f, best, t0 = take(name, text), None, time.time()
        if f.with_suffix(".json").exists():
            continue
        longest = 1.5 + len(text) / 9                                 # seconds; normal speech is 12-16 characters a second
        for seed in range(4):
            torch.manual_seed(100 + seed)
            w, sr = tts.generate_voice_clone(text=text, language="English", voice_clone_prompt=ref, max_new_tokens=int(longest * 12.5 * 1.6) + 12)
            a = trim(np.asarray(w[0], np.float32), sr)
            ws, r = align(text, a, sr, asr)
            r -= 0.3 * (len(a) / sr > longest)
            if best is None or r > best[0]:
                best = (r, a, sr, ws)
            if r > 0.93 - 0.08 * bool(re.search(r"\d", text)):
                break
        sf.write(f, best[1], best[2])
        f.with_suffix(".json").write_text(json.dumps(best[3]))
        print(f"{i + 1}/{len(texts)} {len(best[1]) / best[2]:.1f} s in {time.time() - t0:.0f} s, match {best[0]:.2f}, takes {seed + 1}: {text[:60]}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], json.load(sys.stdin))
