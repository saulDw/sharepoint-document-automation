"""Speech for a film with Qwen3-TTS (Apache 2.0): one take per scene, so that the melody runs on over the sentences, with real word times.

Needs its own venv: python3 -m venv V && V/bin/pip install qwen-tts soundfile. Run from wiewint/ (CPU: about 5 s of work per second of speech):
    V/bin/python longform/tools/speak.py thylacine [scene numbers]      # only scenes without a take are made

The voice was designed from a written description (it is nobody's voice): longform/voices/<name>.wav + .txt (what it says).
Whisper checks every take: a take whose words differ too much from the script is made again.
"""
import difflib
import json
import re
import sys
import zlib
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel
from transformers import pipeline

norm = lambda w: re.sub(r"[^a-z0-9]", "", w.lower())


def words(text, audio, sr, asr):
    """[(word of the script, start, end)] and how well the take matches the script (0-1)."""
    k = 16000 / sr
    a = np.interp(np.arange(0, len(audio) * k) / k, np.arange(len(audio)), audio).astype(np.float32)
    got = [(norm(c["text"]), c["timestamp"][0], c["timestamp"][1]) for c in asr({"raw": a, "sampling_rate": 16000}, return_timestamps="word")["chunks"]]
    want = text.split()
    m = difflib.SequenceMatcher(None, [norm(w) for w in want], [g[0] for g in got], autojunk=False)
    t = np.full(len(want), np.nan)
    for b in m.get_matching_blocks():
        for i in range(b.size):
            t[b.a + i] = got[b.b + i][1]
    ok = ~np.isnan(t)
    pos = np.cumsum([0] + [len(w) + 1 for w in want])                 # words that Whisper wrote differently (numbers): in between
    t = np.maximum.accumulate(np.interp(pos[:-1], np.r_[-1, pos[:-1][ok], pos[-1]], np.r_[0, t[ok], len(audio) / sr]))
    chars = difflib.SequenceMatcher(None, "".join(map(norm, want)), "".join(g[0] for g in got), autojunk=False).ratio()
    return [[w, float(a), float(b)] for w, a, b in zip(want, t, np.r_[t[1:], len(audio) / sr])], chars


def main(key, only):
    d = json.loads(Path(f"longform/{key}.json").read_text())
    name = d["voice"]
    out = Path(f"assets/longform/{key}/takes")
    out.mkdir(parents=True, exist_ok=True)
    tts = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-Base", device_map="cpu", dtype=torch.float32)
    ref = tts.create_voice_clone_prompt(ref_audio=f"longform/voices/{name}.wav", ref_text=Path(f"longform/voices/{name}.txt").read_text().strip())
    asr = pipeline("automatic-speech-recognition", "openai/whisper-base.en", device="cpu", chunk_length_s=30)
    for i, s in enumerate(d["scenes"]):
        f = out / f"{zlib.crc32((name + s['say']).encode()):08x}"
        if f.with_suffix(".json").exists() or (only and i not in only):
            continue
        best = None
        for seed in range(3):
            torch.manual_seed(100 + seed)
            w, sr = tts.generate_voice_clone(text=s["say"], language="English", voice_clone_prompt=ref)
            ws, r = words(s["say"], w[0], sr, asr)
            if best is None or r > best[0]:
                best = (r, w[0], sr, ws)
            if r > 0.9 or len(s["say"]) < 40:
                break
        sf.write(f.with_suffix(".wav"), best[1], best[2])
        f.with_suffix(".json").write_text(json.dumps(best[3]))
        print(i, f"{len(best[1]) / best[2]:.1f} s, match {best[0]:.2f}, takes {seed + 1}", s["say"][:50], flush=True)


if __name__ == "__main__":
    main(sys.argv[1], {int(x) for x in sys.argv[2:]})
