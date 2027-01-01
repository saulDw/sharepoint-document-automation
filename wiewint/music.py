#!/usr/bin/env python3
"""Background music: well-known public-domain pieces in our own arrangements, played by a software orchestra.

The notes are written out below, a MIDI file is made from them and FluidSynth plays it with a free sound font
(`apt-get install -y fluidsynth musescore-general-soundfont`; MuseScore General / FluidR3, MIT licence). The composers
died more than 70 years ago and the recording is ours, so no music licence is needed.

    python3 music.py                # every piece as a wav in out/music/
    bed(total, piece)               # a bed of `total` seconds at voice.SR, loudness-normalised
    pick(kind, key)                 # a fixed piece for a video when nothing is chosen

Notation: "E5:1.5" = note:beats, "r:1" = rest, "C4+E4+G4:2" = chord.
"""
from __future__ import annotations

import struct
import subprocess
import sys
import tempfile
import zlib
from functools import lru_cache
from pathlib import Path

import numpy as np

import voice

HERE = Path(__file__).parent
FONTS = ("/usr/share/sounds/sf3/MuseScore_General_Full.sf3", "/usr/share/sounds/sf3/MuseScore_General.sf3",
         "/usr/share/sounds/sf2/FluidR3_GM.sf2")
STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
# General MIDI programs
PIANO, CELESTA, GLOCK, MUSICBOX, VIBES, MARIMBA, HARP, PIZZ, STRINGS, CHOIR, CELLO, VIOLIN = \
    0, 8, 9, 10, 11, 12, 46, 45, 48, 52, 42, 40
HORN, BRASS, OBOE, CLARINET, BASSOON, FLUTE, BASS, GUITAR, TREMOLO, TIMPANI, PAD = 60, 61, 68, 71, 70, 73, 32, 24, 44, 47, 89


def midi(name: str) -> int:
    n, acc = STEP[name[0]], name[1:-1]
    return n + acc.count("#") - acc.count("b") + 12 * (int(name[-1]) + 1)


def parse(line: str) -> list[tuple[float, float, int]]:
    """(start, length, pitch) in beats."""
    t, out = 0.0, []
    for tok in line.replace("|", " ").split():
        names, d = tok.rsplit(":", 1)
        d = float(d)
        if names != "r":
            out += [(t, d, midi(x)) for x in names.split("+")]
        t += d
    return out


def length(line: str) -> float:
    return sum(float(t.rsplit(":", 1)[1]) for t in line.replace("|", " ").split())


def chords(prog: str, pattern: str) -> str:
    """Accompaniment: "Bm:4 G:2 ..." spelled as notes ("B2 F#3 D4") per chord, played with a pattern of
    indexes: "0:1 12:1" = bass one beat, then the upper notes one beat (repeated for the length of the chord)."""
    out = []
    for tok in prog.replace("|", " ").split():
        names, d = tok.rsplit(":", 1)
        notes, left, pat, i = names.split(","), float(d), pattern.split(), 0
        while left > 1e-6:
            idx, dd = pat[i % len(pat)].split(":")
            dd = min(float(dd), left)
            out.append(("r" if idx == "r" else "+".join(notes[int(c)] for c in idx if int(c) < len(notes)) or "r") + f":{dd}")
            left, i = left - dd, i + 1
    return " ".join(out)


# ----------------------------------------------------------------------------- the pieces
def _king():
    a = "B3:.5 C#4:.5 D4:.5 E4:.5 F#4:.5 D4:.5 F#4:1 | F4:.5 C#4:.5 F4:1 E4:.5 C4:.5 E4:1 |"
    a1 = a + "B3:.5 C#4:.5 D4:.5 E4:.5 F#4:.5 D4:.5 F#4:.5 B4:.5 | A4:.5 F#4:.5 D4:.5 F#4:.5 A4:2 |"
    b = "F#4:.5 G#4:.5 A#4:.5 B4:.5 C#5:.5 A#4:.5 C#5:1 | D5:.5 A#4:.5 D5:1 C#5:.5 A#4:.5 C#5:1 |"
    b1 = b + "F#4:.5 G#4:.5 A#4:.5 B4:.5 C#5:.5 A#4:.5 C#5:1 | D5:.5 A#4:.5 D5:1 C#5:2 |"
    bass = "B2:1 F#3:1 " * 7 + "D3:1 A2:1 " + "F#2:1 C#3:1 " * 8
    return dict(bpm=126, mel=a1 + b1, bass=bass, lead=[PIZZ, BASSOON, STRINGS], low=[PIZZ, BASS, CELLO], perc="hat", build=True)


def _cancan():
    a = ("D5:2 | E5:.5 G5:.5 F#5:.5 E5:.5 | A5:1 A5:1 | A5:.5 B5:.5 F#5:.5 G5:.5 | E5:1 E5:1 | E5:.5 G5:.5 F#5:.5 E5:.5 |"
         "D5:.5 D6:.5 C#6:.5 B5:.5 | A5:.5 G5:.5 F#5:.5 E5:.5 |")
    end = a.rsplit("| A5:.5", 1)[0] + "| A5:.5 E5:.5 F#5:.5 E5:.5 |"
    D, A = "D3,A3,D4,F#4", "A2,G3,C#4,E4"
    return dict(bpm=132, mel=a + end, bass=chords(f"{D}:2 {A}:2 {D}:2 {D}:2 {A}:2 {A}:2 {D}:2 {A}:2 " * 2, "0:.5 123:.5"),
                lead=[PIZZ, CLARINET, FLUTE], low=[PIZZ, GUITAR, PIZZ], perc="light")


def _turkish():
    q = ".25"
    a = (f"B4:{q} A4:{q} G#4:{q} A4:{q} | C5:.5 r:.5 D5:{q} C5:{q} B4:{q} C5:{q} | E5:.5 r:.5 F5:{q} E5:{q} D#5:{q} E5:{q} |"
         f"B5:{q} A5:{q} G#5:{q} A5:{q} B5:{q} A5:{q} G#5:{q} A5:{q} | C6:1 A5:.5 C6:.5 |"
         "B5:.5 A5:.5 G5:.5 A5:.5 | B5:.5 A5:.5 G5:.5 A5:.5 | B5:.5 A5:.5 G5:.5 F#5:.5 | E5:1 ")
    Am, Em, B = "A3,C4,E4", "E3,B3,E4", "B2,F#3,D#4"
    bass = "r:1 " + chords(f"{Am}:8 {Em}:2 {Em}:2 {Em}:1 {B}:1 {Em}:1", "0:.5 12:.5 12:.5 12:.5")
    return dict(bpm=118, mel=a, bass=bass, lead=[PIANO, MARIMBA, CLARINET], low=[PIANO, PIZZ, PIZZ], perc="light")


def _toreador():
    a = ("C5:1 D5:.75 C5:.25 A4:1 A4:1 | A4:.75 G4:.25 A4:.75 Bb4:.25 A4:2 | Bb4:1 G4:.75 C5:.25 A4:2 | F4:1 D4:.75 G4:.25 C4:2 |")
    F, Bb, C, Dm = "F3,A3,C4", "Bb2,F3,D4", "C3,G3,E4", "D3,A3,F4"
    return dict(bpm=112, mel=a * 2, bass=chords((f"{F}:4 {F}:4 {C}:2 {F}:2 {Dm}:1 {Bb}:1 {C}:2 ") * 2, "0:.5 12:.5"),
                lead=[PIZZ, HORN, CLARINET], low=[PIZZ, PIZZ, BASSOON], perc="march")


def _ode():
    a = "F#4:1 F#4:1 G4:1 A4:1 | A4:1 G4:1 F#4:1 E4:1 | D4:1 D4:1 E4:1 F#4:1 |"
    m = a + " F#4:1.5 E4:.5 E4:2 |" + a + " E4:1.5 D4:.5 D4:2 |"
    b = ("E4:1 E4:1 F#4:1 D4:1 | E4:1 F#4:.5 G4:.5 F#4:1 D4:1 | E4:1 F#4:.5 G4:.5 F#4:1 E4:1 | D4:1 E4:1 A3:2 |")
    D, A, G = "D3,A3,D4", "A2,E3,C#4", "G2,D3,B3"
    p = f"{D}:4 {A}:4 {D}:4 {A}:4 {D}:4 {A}:4 {D}:4 {A}:2 {D}:2 {A}:4 {A}:4 {A}:4 {G}:2 {A}:2 {D}:4 {A}:4 {D}:4 {A}:2 {D}:2"
    return dict(bpm=104, mel=m + b + a + " E4:1.5 D4:.5 D4:2 |", bass=chords(p, "0:1 12:1"), lead=[MARIMBA, CLARINET, STRINGS],
                low=[PIZZ, HARP, PIZZ], perc="soft", up=12)


def _elise():
    h = "E5:.25 D#5:.25 | E5:.25 D#5:.25 E5:.25 B4:.25 D5:.25 C5:.25 | A4:.5 r:.25 C4:.25 E4:.25 A4:.25 |"
    e1 = h + "B4:.5 r:.25 E4:.25 G#4:.25 B4:.25 | C5:.5 r:.25 E4:.25 "
    e2 = h + "B4:.5 r:.25 E4:.25 C5:.25 B4:.25 | A4:1 "
    lh = ("r:.5 r:1.5 A2:.25 E3:.25 A3:.25 r:.75 E2:.25 E3:.25 G#3:.25 r:.75 A2:.25 E3:.25 A3:.25 r:.25 " +
          "r:.5 r:1.5 A2:.25 E3:.25 A3:.25 r:.75 E2:.25 E3:.25 G#3:.25 r:.75 A2:.25 E3:.25 A3:.25 r:.25 ")
    return dict(bpm=66, mel=e1 + e2, bass=lh, lead=[PIANO, MUSICBOX, VIBES], low=[PIANO, HARP, HARP], perc=None)


def _moonlight():
    def t(*n):
        return " ".join(f"{x}:.33333333" for x in n) + " "
    a = t("G#3", "C#4", "E4")
    up = (a * 8 + t("A3", "C#4", "E4") * 2 + t("A3", "D4", "F#4") * 2 +
          t("G#3", "C4", "F#4") + a + t("G#3", "C#4", "D#4") + t("F#3", "C4", "D#4") +
          t("E3", "G#3", "C#4") + a * 3 + t("G#3", "D#4", "F#4") * 4 + a * 2 + t("A3", "C#4", "F#4") * 2 +
          t("G#3", "B3", "E4") * 2 + t("A3", "B3", "D#4") * 2 + t("G#3", "B3", "E4") * 4)
    mel = "r:16 r:3 G#4:.75 G#4:.25 | G#4:3 G#4:.75 G#4:.25 | G#4:2 A4:2 | G#4:2 F#4:1 B4:1 | E4:4 "
    low = "C#2+C#3:4 B1+B2:4 A1+A2:2 F#1+F#2:2 G#1+G#2:4 C#2+C#3:4 C2+C3:4 C#2+C#3:2 F#1+F#2:2 B1+B2:4 E2+E3:4 "
    return dict(bpm=56, mel=mel, bass=up, third=low, lead=[PIANO, CELLO, OBOE], low=[PIANO, PIANO, HARP], perc=None, up3=PIANO)


def _gymno():
    m = ("r:12 r:1 F#5:1 A5:1 | G5:1 F#5:1 C#5:1 | B4:1 C#5:1 D5:1 | A4:3 | F#4:12 | r:1 F#5:1 A5:1 | G5:1 F#5:1 C#5:1 |"
         "B4:1 C#5:1 D5:1 | A4:3 | C#5:3 | F#5:3 | E4:6 ")
    lh = " ".join(["G2:1 B3+D4+F#4:2 D2:1 A3+C#4+F#4:2"] * 10)
    return dict(bpm=76, mel=m, bass=lh, lead=[PIANO, FLUTE, OBOE], low=[PIANO, HARP, PIANO], perc=None)


def _swan():
    a = ("F#5:2 B4:.5 C#5:.5 D5:.5 E5:.5 | F#5:1.5 D5:.5 F#5:1.5 D5:.5 | F#5:1.5 B4:.5 D5:.5 B4:.5 G4:.5 D5:.5 | B4:2.5 E5:.5 D5:.5 C#5:.5 |")
    b = a.rsplit("| B4:2.5", 1)[0] + "| B4:4 "
    p = "B2,F#3,B3,D4:4 B2,F#3,B3,D4:4 G2,D3,B3,D4:4 B2,F#3,B3,D4:2 E2,B2,G3,B3:2 "
    return dict(bpm=78, mel=a + b, bass=chords(p * 2, "0:.5 1:.5 2:.5 3:.5 2:.5 3:.5 2:.5 1:.5"),
                lead=[OBOE, CELLO, STRINGS], low=[HARP, HARP, HARP], perc=None, wash=True)


def _morning():
    a = ("B5:.5 G#5:.5 F#5:.5 E5:.5 F#5:.5 G#5:.5 | B5:.5 G#5:.5 F#5:.5 E5:.5 F#5:.25 G#5:.25 F#5:.25 G#5:.25 |"
         "B5:.5 G#5:.5 B5:.5 C#6:.5 G#5:.5 C#6:.5 | B5:.5 G#5:.5 F#5:.5 E5:1.5 |")
    p = "E2,B3,E4,G#4:3 E2,B3,E4,G#4:3 C#3,G#3,C#4,E4:3 E2,B3,E4,G#4:3 "
    return dict(bpm=74, mel=a * 2, bass=chords(p * 2, "0:.5 1:.5 2:.5 3:.5 2:.5 1:.5"), lead=[FLUTE, OBOE, CLARINET],
                low=[HARP, HARP, HARP], perc=None, wash=True)


def _sugar():
    a = ("r:.5 G5:.25 E5:.25 G5:.5 F#5:.5 | D#5:.5 E5:.5 D5:.25 D5:.25 D5:.5 | C#5:.25 C#5:.25 C#5:.5 C5:.25 C5:.25 C5:.5 |"
         "B4:.25 E5:.25 C5:.25 E5:.25 B4:1 |")
    lh = "E3:.5 B3+G4:.5 " * 4 + "A#2:.5 E3+G3:.5 A2:.5 E3+F#3:.5 B2:.5 F#3+A3:.5 E3:.5 B3:.5 "
    return dict(bpm=84, mel=a * 2, bass=lh * 2, lead=[CELESTA, GLOCK, MUSICBOX], low=[PIZZ, PIZZ, PIZZ], perc=None, up=12)


def _spring():
    a = "E5:.5 | G#5:.5 G#5:.5 G#5:.5 F#5:.25 E5:.25 | B5:1.5 B5:.25 A5:.25 | G#5:.5 G#5:.5 G#5:.5 F#5:.25 E5:.25 | B5:1.5 B5:.25 A5:.25 |"
    b = "G#5:.25 A5:.25 B5:.5 A5:.5 G#5:.5 | F#5:1.5 "
    E, B = "E3,G#3,B3", "B2,F#3,D#4"
    return dict(bpm=92, mel=a + b, bass="r:.5 " + chords(f"{E}:8 {E}:2 {B}:1.5", "0:.5 12:.5"),
                lead=[PIZZ, VIOLIN, FLUTE], low=[PIZZ, HARP, PIZZ], perc="soft")


def _canon():
    m = ("F#5:2 E5:2 D5:2 C#5:2 B4:2 A4:2 B4:2 C#5:2 | D5:2 C#5:2 B4:2 A4:2 G4:2 F#4:2 G4:2 E4:2 |"
         "D4:1 F#4:1 A4:1 G4:1 F#4:1 D4:1 F#4:1 E4:1 D4:1 B3:1 D4:1 A4:1 G4:1 B4:1 A4:1 G4:1 |")
    p = "D3,F#3,A3:2 A2,E3,C#4:2 B2,F#3,D4:2 F#2,C#3,A3:2 G2,D3,B3:2 D3,F#3,A3:2 G2,D3,B3:2 A2,E3,C#4:2 "
    return dict(bpm=96, mel=m, bass=chords(p * 3, "0:.5 1:.5 2:.5 1:.5"), lead=[STRINGS, FLUTE, VIBES], low=[HARP, GUITAR, HARP],
                perc="soft")


def _prelude():
    bars = ["C4 E4 G4 C5 E5", "C4 D4 A4 D5 F5", "B3 D4 G4 D5 F5", "C4 E4 G4 C5 E5", "C4 E4 A4 E5 A5", "C4 D4 F#4 A4 D5", "B3 D4 G4 D5 G5",
            "B3 C4 E4 G4 C5", "A3 C4 E4 G4 C5", "D3 A3 D4 F#4 C5", "G3 B3 D4 G4 B4", "G3 Bb3 E4 G4 C#5", "F3 A3 D4 A4 D5",
            "F3 Ab3 D4 F4 B4", "E3 G3 C4 G4 C5", "E3 F3 A3 C4 F4", "D3 F3 A3 C4 F4", "G2 D3 G3 B3 F4", "C3 E3 G3 C4 E4"]
    up = low = ""
    for b in bars:
        n = b.split()
        up += ("r:.5 " + " ".join(f"{x}:.25" for x in n[2:] + n[2:]) + " ") * 2
        low += f"{n[0]}:.25 {n[1]}:1.75 " * 2
    return dict(bpm=66, mel=up, bass=low, lead=[PIANO, HARP, GUITAR], low=[PIANO, HARP, CELLO], perc=None)


def _greensleeves():
    a = ("A4:1 | C5:2 D5:1 E5:1.5 F5:.5 E5:1 | D5:2 B4:1 G4:1.5 A4:.5 B4:1 | C5:2 A4:1 A4:1.5 G#4:.5 A4:1 | B4:2 G#4:1 E4:2 A4:1 |"
         "C5:2 D5:1 E5:1.5 F5:.5 E5:1 | D5:2 B4:1 G4:1.5 A4:.5 B4:1 | C5:1.5 B4:.5 A4:1 G#4:1.5 F#4:.5 G#4:1 | A4:6 |")
    c = ("G5:3 G5:1.5 F#5:.5 E5:1 | D5:2 B4:1 G4:1.5 A4:.5 B4:1 | C5:2 A4:1 A4:1.5 G#4:.5 A4:1 | B4:2 G#4:1 E4:3 |"
         "G5:3 G5:1.5 F#5:.5 E5:1 | D5:2 B4:1 G4:1.5 A4:.5 B4:1 | C5:1.5 B4:.5 A4:1 G#4:1.5 F#4:.5 G#4:1 | A4:5 ")
    Am, G, E, C = "A2,E3,A3,C4", "G2,D3,G3,B3", "E2,B2,E3,G#3", "C3,G3,C4,E4"
    v = f"{Am}:6 {G}:6 {Am}:6 {E}:6 {Am}:6 {G}:6 {Am}:3 {E}:3 {Am}:6 "
    w = f"{C}:6 {G}:6 {Am}:6 {E}:6 {C}:6 {G}:6 {Am}:3 {E}:3 {Am}:5 "
    return dict(bpm=126, mel=a + c, bass="r:1 " + chords(v + w, "0:1 1:1 2:1 3:1 2:1 1:1"), lead=[GUITAR, FLUTE, CELLO],
                low=[GUITAR, HARP, HARP], perc=None)


def _dies():
    a = "F4:1 E4:1 F4:1 D4:1 E4:1 C4:1 D4:1 D4:3 | F4:1 F4:1 G4:1 F4:1 E4:1 D4:1 C4:1 E4:1 F4:1 E4:1 D4:1 D4:3 |"
    p = "D2,A2,F3:4 C2,G2,E3:2 D2,A2,F3:4 F2,C3,A3:3 G2,D3,Bb3:1 C2,G2,E3:4 A1,E2,C#3:2 D2,A2,F3:4 "
    return dict(bpm=62, mel=a, bass=chords(p, "012:2"), lead=[CHOIR, CELLO, HORN], low=[STRINGS, TREMOLO, STRINGS], perc=None)


PIECES = {"mountain_king": _king, "can_can": _cancan, "turkish_march": _turkish, "toreador": _toreador, "ode_to_joy": _ode,
          "fur_elise": _elise, "moonlight": _moonlight, "gymnopedie": _gymno, "swan_lake": _swan, "morning_mood": _morning,
          "sugar_plum": _sugar, "spring": _spring, "canon": _canon, "bach_prelude": _prelude, "greensleeves": _greensleeves,
          "dies_irae": _dies}
CREDIT = {"mountain_king": "Grieg, In the Hall of the Mountain King", "can_can": "Offenbach, Can-can (Orpheus in the Underworld)",
          "turkish_march": "Mozart, Rondo alla turca", "toreador": "Bizet, Toreador March (Carmen)", "ode_to_joy": "Beethoven, Ode to Joy",
          "fur_elise": "Beethoven, Fuer Elise", "moonlight": "Beethoven, Moonlight Sonata", "gymnopedie": "Satie, Gymnopedie No. 1",
          "swan_lake": "Tchaikovsky, Swan Lake", "morning_mood": "Grieg, Morning Mood",
          "sugar_plum": "Tchaikovsky, Dance of the Sugar Plum Fairy", "spring": "Vivaldi, Spring", "canon": "Pachelbel, Canon in D",
          "bach_prelude": "Bach, Prelude in C major", "greensleeves": "Greensleeves (traditional)", "dies_irae": "Dies irae (traditional)"}
# Never use "bach_prelude" in a video: Procol Harum's "Repent Walpurgis" (1967) quotes it, and YouTube's Content ID takes ours for
# that song and blocks the video worldwide (2027-01-01, clip_hummingbird_day). It stays in PIECES only so that old scripts still load.
BLOCKED = {"bach_prelude"}
KINDS = {"fight": ["mountain_king", "toreador", "turkish_march", "swan_lake", "can_can"],
         "ranking": ["can_can", "spring", "ode_to_joy", "turkish_march", "canon"],
         "quiz": ["sugar_plum", "turkish_march", "fur_elise", "can_can", "spring", "mountain_king"],
         "mystery": ["swan_lake", "greensleeves", "moonlight", "mountain_king", "sugar_plum", "fur_elise"],
         "hope": ["morning_mood", "gymnopedie", "canon", "spring", "ode_to_joy"]}


def pick(kind: str, key: str) -> str:
    """The same video (mp4 name without .mp4) always gets the same piece; music_plan.json, made from the queue, goes first."""
    p = HERE / "music_plan.json"
    if p.exists():
        import json
        plan = json.loads(p.read_text())
        if key in plan:
            return plan[key]
    return KINDS[kind][zlib.crc32(key.encode()) % len(KINDS[kind])]


# ----------------------------------------------------------------------------- playing them
def _vlq(n: int) -> bytes:
    out = [n & 127]
    while n := n >> 7:
        out.append(n & 127 | 128)
    return bytes(reversed(out))


def _track(events) -> bytes:
    data, last = b"", 0
    for t, _, msg in sorted(events, key=lambda e: (e[0], e[1])):
        data += _vlq(t - last) + msg
        last = t
    data += b"\0\xff\x2f\0"
    return b"MTrk" + struct.pack(">I", len(data)) + data


def _perc(kind: str | None, beats: float, loop: int):
    """(beat, drum, velocity): light percussion, never a hammering kick."""
    if kind is None or (kind != "march" and loop == 0):
        return []
    out = []
    for i in range(int(beats)):
        if kind in ("light", "hat"):
            out += [(i + .5, 42, 34), (i, 70, 30)] + ([(i, 36, 44)] if i % 4 == 0 else [])
        elif kind == "march":
            out += [(i, 38, 30 if i % 2 else 22), (i + .5, 38, 16), (i + .75, 38, 18)] + ([(i, 36, 40)] if i % 4 == 0 else [])
        elif kind == "soft":
            out += [(i + .5, 70, 30), (i, 70, 20)]
    return out


def write_midi(piece: str, seconds: float, path: Path) -> None:
    p, tpq = PIECES[piece](), 480
    beats = max(length(p["mel"]), length(p["bass"]))
    ev = {0: [], 1: [], 2: [], 3: [], 9: []}
    rng = np.random.default_rng(5)

    def note(ch, t, d, n, v):
        a = int(t * tpq) + int(rng.integers(0, 9))                  # a human never plays exactly on the grid
        v = int(np.clip(v + rng.integers(-5, 6), 8, 120))
        ev[ch].append((a, 1, bytes([0x90 | ch, n, v])))
        ev[ch].append((a + max(40, int(d * tpq * .95)), 0, bytes([0x80 | ch, n, 0])))

    loops, t0, tempo, meta, sec = 0, 0.0, p["bpm"], [], 0.0
    while sec < seconds:
        bpm = tempo * (1 + .05 * min(loops, 5)) if p.get("build") else tempo      # the Mountain King speeds up
        at = int(t0 * tpq)
        meta.append((at, 0, b"\xff\x51\x03" + int(60e6 / bpm).to_bytes(3, "big")))
        k = loops % 3                                                 # every round other instruments
        ev[0].append((at, 0, bytes([0xC0, p["lead"][k]])))
        ev[1].append((at, 0, bytes([0xC1, p["low"][k]])))
        up = p.get("up", 0) * (k != 2)
        for t, d, n in parse(p["mel"]):
            note(0, t0 + t, d, n + up, 74 + (6 if t % 2 < .01 else 0))
        for t, d, n in parse(p["bass"]):
            note(1, t0 + t, d, n, 50)
        if "third" in p:
            ev[2].append((at, 0, bytes([0xC2, p["up3"]])))
            for t, d, n in parse(p["third"]):
                note(2, t0 + t, d, n, 48)
        if p.get("wash") and loops:                                   # soft strings under the later rounds
            ev[3].append((at, 0, bytes([0xC3, STRINGS])))
            for t, d, n in parse(p["bass"]):
                if t % 2 < .01:
                    note(3, t0 + t, 2, n + 12, 30)
        for t, drum, v in _perc(p.get("perc"), beats, loops):
            note(9, t0 + t, .1, drum, v)
        t0, sec, loops = t0 + beats, sec + beats * 60 / bpm, loops + 1
    tracks = [_track(meta)] + [_track(e) for e in ev.values() if e]
    path.write_bytes(b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), tpq) + b"".join(tracks))


@lru_cache(maxsize=4)
def play(piece: str, seconds: float) -> np.ndarray:
    """Mono at voice.SR, about -20 dBFS RMS."""
    import soundfile as sf
    font = next((f for f in FONTS if Path(f).exists()), None)
    if font is None:
        raise SystemExit("no sound font: apt-get install -y fluidsynth musescore-general-soundfont")
    with tempfile.TemporaryDirectory() as d:
        m, w = Path(d) / "m.mid", Path(d) / "m.wav"
        write_midi(piece, seconds, m)
        subprocess.run(["fluidsynth", "-ni", "-q", "-g", "0.6", "-r", "48000", "-F", str(w), font, str(m)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        x, sr = sf.read(w, dtype="float32")
    from scipy.signal import resample_poly
    x = resample_poly(x.mean(1), voice.SR, sr).astype(np.float32)
    n = int(seconds * voice.SR)
    x = np.pad(x, (0, max(0, n - len(x))))[:n]
    return x * (0.1 / max(1e-6, float(np.sqrt(np.mean(x ** 2)))))


def bed(total: float, piece: str) -> np.ndarray:
    x = play(piece, round(float(total), 2)).copy()
    k = min(len(x), int(1.2 * voice.SR))
    if k:
        x[-k:] *= np.linspace(1, 0, k)
    return x


def soften(x: np.ndarray) -> np.ndarray:
    """Room for the voice: less in the speech range (1-4 kHz), nothing sharp above it, no single loud notes; RMS 0.1 again."""
    X, f = np.fft.rfft(x), np.fft.rfftfreq(len(x), 1 / voice.SR)
    dip = 1 - 0.55 * np.exp(-(np.log2(np.maximum(f, 1) / 2000) / 1.1) ** 2)
    y = np.fft.irfft(X * dip / np.sqrt(1 + (f / 4500) ** 4), len(x)).astype(np.float32)
    y /= max(1e-6, float(np.sqrt(np.mean(y ** 2))))
    y = np.tanh(y / 2) * 2
    return y * (0.1 / max(1e-6, float(np.sqrt(np.mean(y ** 2)))))


def speech_level(track: np.ndarray) -> float:
    """RMS of the loud (spoken) parts: the 0.1 s windows within 15 dB of the loudest ones."""
    n = int(0.1 * voice.SR)
    r = np.sqrt(np.mean(track[: len(track) // n * n].reshape(-1, n) ** 2, 1))
    top = float(np.percentile(r, 95))
    return float(np.sqrt(np.mean(r[r > top * 0.18] ** 2))) if top > 0 else 0.1


def under(track: np.ndarray, piece, below: float = 27, gap: float = 21) -> np.ndarray:
    """Put a piece (its name, or a finished bed) softly under a track of voice and effects: `below` dB under the voice while
    somebody speaks, `gap` dB in the pauses. The user found 13 dB far too loud (2026-12-31)."""
    k = int(0.5 * voice.SR)
    env = np.convolve(np.abs(track), np.ones(k, np.float32) / k, "same")
    talk = np.clip(env / max(1e-6, 0.25 * float(np.percentile(env, 95))), 0, 1)
    talk = np.convolve(talk, np.ones(k, np.float32) / k, "same")
    b = bed(len(track) / voice.SR - 1, piece) if isinstance(piece, str) else piece      # every mixer adds one spare second
    b = soften(np.pad(b, (0, max(0, len(track) - len(b))))[:len(track)])
    gain = 10 ** (-(gap + (below - gap) * talk) / 20) * speech_level(track) / 0.1
    out = track + b * gain
    return (out / max(1.0, float(np.abs(out).max()) / 0.95)).astype(np.float32)


if __name__ == "__main__":
    import soundfile as sf
    out = HERE / "out" / "music"
    out.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[1:] or PIECES:
        sf.write(out / f"{name}.wav", bed(40, name), voice.SR)
        print(name, CREDIT[name])
