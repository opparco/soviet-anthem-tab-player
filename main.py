"""Soviet anthem guitar tab player.

Renders the capo-3 chord/melody arrangement to a WAV file using
Karplus-Strong plucked-string synthesis.

Usage:
    uv run main.py                          # all phrases once, 60 BPM
    uv run main.py --phrases 7 --loop 4     # loop phrase 7 four times
    uv run main.py --phrases 1-4 --bpm 46   # phrases 1..4, slow tempo
    uv run main.py --song --bpm 76          # full song form (3 repeats + ending)
    uv run main.py --tab Soviet_Anthem.txt  # render the original standard-tuning tab
"""

from __future__ import annotations

import argparse
from pathlib import Path
import wave

import numpy as np

SR = 44100

# Open-string MIDI notes with capo on 3rd fret (E A D G B e -> +3 semitones).
# Index: 0 = high e, 1 = B, 2 = G, 3 = D, 4 = A, 5 = low E.
BASE_MIDI = [67, 62, 58, 53, 48, 43]

# Standard tuning for ASCII tab input (top line high e, bottom line low E).
STANDARD_MIDI = [64, 59, 55, 50, 45, 40]

# Rhythmic layout for Soviet_Anthem.txt, matched against the official score
# (4/4, quarter = 76) and the 1977 instrumental recording. The fanfare block
# holds one chord for 3.5 beats; the eighth-note pickup that follows is the
# first attack of the next block. Blocks 2-8 are one pickup + two 4/4 bars
# (8 beats; block 5 adds a half-beat walkup into the chorus). Block 9 spans
# three bars, and block 10 ends with the coda, whose final chord rings
# through the last 4 beats.
ANTHEM_TAB_BLOCK_BEATS = [3.5, 8.0, 8.0, 8.0, 8.5, 8.0, 8.0, 8.0, 12.0, 16.0]

# Attack grids for Soviet_Anthem.txt. Each inner list maps the sorted attack
# columns in that tab block to beat positions within the block. Offsets at
# .25/.75 are the score's dotted-eighth + sixteenth figures; two equal beats
# mean those columns are one rolled chord.
ANTHEM_TAB_ATTACK_BEATS = [
    [0.0],
    [0.0, 0.5, 1.5, 2.25, 2.5, 3.5, 4.0, 4.5, 5.5, 6.25, 6.5, 7.5],
    [0.0, 0.5, 1.5, 2.0, 2.5, 3.5, 4.0, 4.5, 5.5, 6.0, 6.5, 7.0, 7.5],
    [0.0, 0.5, 1.5, 2.25, 2.5, 3.5, 4.0, 4.5, 5.5, 6.25, 6.5, 7.5],
    [0.0, 0.5, 1.5, 2.0, 2.5, 3.5, 4.0, 4.5, 5.5, 6.25, 6.5, 7.0, 7.5, 8.0],
    [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5],
    [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5],
    [0.0, 0.5, 1.0, 1.5, 1.75, 2.0, 2.5, 3.0, 3.5, 3.75, 4.0, 4.5, 5.0, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5],
    [0.0, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5, 8.0, 10.0, 10.5, 11.0, 11.5],
    [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 5.5, 6.0, 7.0, 7.75, 8.0, 10.0, 11.0, 12.0],
]

# Optional standard-tuning chord backing for Soviet_Anthem.txt as
# (absolute beat, chord) events. Derived from the tab's own bass notes; this
# is intentionally separate from the tab notes so it can be adjusted by ear
# without changing the melody/fingering source.
ANTHEM_TAB_CHORDS = [
    (0.0, "C"), (4.0, "G"), (6.0, "Bm"), (8.0, "C"), (10.0, "G"),
    (12.0, "Am"), (14.0, "Am/G"), (16.0, "C"), (18.0, "D7"),
    (20.0, "G"), (22.0, "D"), (24.0, "Em"), (26.0, "Bm"),
    (28.0, "C"), (30.0, "G"), (32.0, "A7"), (34.0, "D7"),
    (36.0, "G"), (40.0, "D"), (44.0, "Em"), (48.0, "Bm"),
    (52.0, "C"), (60.0, "Am"), (64.0, "G"), (66.0, "Em"),
    (68.0, "Bm"), (70.0, "Em"), (72.0, "Em"), (76.0, "C"),
    (78.0, "G/B"), (80.0, "D"), (83.0, "D7"), (84.0, "G"),
]

CHORD_VOICINGS = {
    # string index: 0 = high e, 5 = low E
    "A7": [(0, 0), (1, 2), (2, 0), (3, 2), (4, 0)],
    "Am": [(0, 0), (1, 1), (2, 2), (3, 2), (4, 0)],
    "Am/G": [(0, 0), (1, 1), (2, 2), (3, 2), (5, 3)],
    "Bm": [(0, 2), (1, 3), (2, 4), (3, 4), (4, 2)],
    "C": [(0, 0), (1, 1), (2, 0), (3, 2), (4, 3)],
    "D": [(0, 2), (1, 3), (2, 2), (3, 0)],
    "D7": [(0, 2), (1, 1), (2, 2), (3, 0)],
    "Em": [(0, 0), (1, 0), (2, 0), (3, 2), (4, 2), (5, 0)],
    "G": [(0, 3), (1, 0), (2, 0), (3, 0), (4, 2), (5, 3)],
    "G/B": [(0, 3), (1, 0), (2, 0), (3, 0), (4, 2)],
}

# Measures per phrase.
MEASURES = [5, 4, 4, 4, 4, 4, 4, 4, 4, 4, 5]

# Chord per measure, taken from the tab headers at their actual column
# positions. "NC" = pickup measure with no chord; None = no chord marked
# (previous chord continues). Note phrase 1 has 5 measures and its first
# measure (the pickup) carries no chord symbol.
CHORDS = [
    ["NC", "C", "Em", "F", "C"],          # 1
    ["Dm", "D/C", None, "G"],             # 2
    ["C", "G", "Am", "Em"],               # 3
    ["F", "C", "D7", "G"],                # 4
    ["C", "G", None, None],               # 5
    ["Am", "Em", None, None],             # 6
    ["F", None, None, None],              # 7
    ["Dm", "G", "C", None],               # 8
    ["Dm", "E", "Am", None],              # 9
    ["F", "C", "D7", "G"],                # 10
    ["F", "C", "G", None, "C"],           # 11
]

NAMES = [
    "冒頭", "下降ライン", "主題の展開", "前半の締め", "経過句", "短調の応答",
    "Fの反復句", "サビへの接続", "Eへの転回", "終結句(3回反復)", "エンディング",
]

# Note events per phrase: (measure, beat, string, fret).
# Beats are 0-based quarter notes; .5 = eighth-note offbeat.
PHRASES = [
    # 1. Intro: C Em F C
    [(0, 3, 2, 0), (1, 0, 1, 1), (1, 0, 4, 3), (1, 2, 2, 0), (1, 3.5, 2, 2),
     (2, 0, 1, 0), (2, 0, 5, 0), (2, 2, 3, 2), (2, 3, 3, 2),
     (3, 0, 2, 2), (3, 0, 5, 1), (3, 2, 2, 0), (3, 3.5, 3, 3),
     (4, 0, 2, 0), (4, 0, 4, 3), (4, 2, 4, 3), (4, 3, 4, 3)],
    # 2. Dm D/C G
    [(0, 0, 0, 1), (0, 0, 1, 3), (0, 0, 2, 2), (0, 0, 3, 0), (0, 2, 3, 0), (0, 3, 3, 2),
     (1, 0, 3, 3), (1, 0, 4, 3), (1, 2, 3, 3), (1, 3, 2, 0),
     (2, 0, 2, 2), (2, 0, 4, 3), (2, 2, 1, 0), (2, 3, 1, 1),
     (3, 0, 1, 3), (3, 0, 5, 3), (3, 3, 2, 0)],
    # 3. C G Am Em
    [(0, 0, 0, 0), (0, 0, 4, 3), (0, 2, 1, 3), (0, 3.5, 1, 1),
     (1, 0, 1, 3), (1, 0, 5, 3), (1, 2, 1, 0), (1, 3, 2, 0),
     (2, 0, 1, 1), (2, 0, 4, 0), (2, 2, 1, 0), (2, 3.5, 2, 2),
     (3, 0, 1, 0), (3, 0, 5, 0), (3, 2, 3, 2), (3, 3, 3, 2)],
    # 4. F C D7 G
    [(0, 0, 2, 2), (0, 0, 5, 1), (0, 2, 2, 0), (0, 3, 3, 3),
     (1, 0, 2, 0), (1, 0, 4, 3), (1, 2, 4, 3), (1, 3, 4, 3),
     (2, 0, 1, 1), (2, 0, 3, 0), (2, 2, 1, 0), (2, 3.5, 2, 2),
     (3, 0, 2, 0), (3, 0, 5, 3)],
    # 5. C G transition
    [(0, 0, 0, 0), (0, 0, 4, 3),
     (1, 0, 1, 3), (1, 0, 5, 3), (1, 1, 1, 1), (1, 2, 1, 0), (1, 3, 1, 1),
     (2, 0, 1, 3), (2, 0, 5, 3), (2, 2, 1, 0), (2, 3, 2, 0),
     (3, 0, 2, 0), (3, 1, 2, 2), (3, 2, 1, 0)],
    # 6. Am Em
    [(0, 0, 1, 1), (0, 0, 4, 0),
     (1, 0, 1, 0), (1, 0, 5, 0), (1, 1, 2, 2), (1, 2, 2, 0), (1, 3, 2, 2),
     (2, 0, 1, 0), (2, 3, 3, 2),
     (3, 0, 3, 2)],
    # 7. F barre figure
    [(0, 0, 1, 1), (0, 0, 5, 1), (0, 2, 2, 2), (0, 3.5, 1, 0),
     (1, 0, 1, 1), (1, 2, 2, 2), (1, 3.5, 1, 0),
     (2, 0, 1, 1), (2, 2, 2, 2), (2, 3, 1, 1),
     (3, 0, 0, 1), (3, 0, 5, 1)],
    # 8. Dm G C
    [(0, 0, 0, 1), (0, 0, 3, 0),
     (1, 0, 0, 0), (1, 0, 4, 3), (1, 0, 5, 3), (1, 1, 1, 3), (1, 2, 1, 1), (1, 3, 1, 3),
     (2, 0, 0, 0), (2, 0, 4, 3), (2, 3, 1, 1),
     (3, 0, 1, 1)],
    # 9. Dm E Am
    [(0, 0, 1, 3), (0, 0, 3, 0),
     (1, 0, 1, 1), (1, 1, 1, 0), (1, 2, 2, 2), (1, 3, 1, 0),
     (2, 0, 1, 1), (2, 0, 4, 0), (2, 3, 2, 2),
     (3, 0, 2, 2)],
    # 10. F C D7 G (played 3 times in the full form)
    [(0, 0, 1, 1), (0, 0, 5, 1), (0, 2, 1, 0), (0, 3, 2, 2),
     (1, 0, 2, 0), (1, 0, 4, 3), (1, 2, 4, 3), (1, 3.5, 4, 3),
     (2, 0, 1, 1), (2, 0, 3, 0), (2, 2, 1, 0), (2, 3, 2, 2),
     (3, 0, 2, 0), (3, 0, 5, 3), (3, 3, 2, 0)],
    # 11. Ending: F C G ... C
    [(0, 0, 1, 1), (0, 0, 5, 1), (0, 2, 1, 0), (0, 3, 2, 2),
     (1, 0, 2, 0), (1, 0, 4, 3), (1, 2, 4, 3), (1, 3.5, 4, 3),
     (2, 0, 2, 0), (2, 0, 5, 3),
     (3, 0, 2, 2), (3, 2, 1, 0),
     (4, 0, 1, 1), (4, 0, 4, 3)],
]

_buf_cache: dict[int, np.ndarray] = {}


def karplus_strong(midi: int, seconds: float = 1.5, decay: float = 0.996) -> np.ndarray:
    """Synthesize a plucked string via the Karplus-Strong algorithm."""
    if midi in _buf_cache:
        return _buf_cache[midi]
    freq = 440.0 * 2.0 ** ((midi - 69) / 12.0)
    period = round(SR / freq)
    n = int(SR * seconds)
    rng = np.random.default_rng(midi)  # deterministic per note
    out = np.zeros(n, dtype=np.float64)
    out[: period + 1] = rng.uniform(-1.0, 1.0, period + 1)
    for i in range(period + 1, n):
        out[i] = decay * 0.5 * (out[i - period] + out[i - period - 1])
    _buf_cache[midi] = out
    return out


def click(accent: bool) -> np.ndarray:
    """Short metronome tick."""
    dur = 0.05
    t = np.arange(int(SR * dur)) / SR
    freq = 1568.0 if accent else 1047.0
    env = np.exp(-t * 90.0)
    return np.sin(2 * np.pi * freq * t) * env * (0.20 if accent else 0.12)


def render(phrase_indices: list[int], bpm: int, with_click: bool,
           count_in: bool, loops: int) -> np.ndarray:
    spb = 60.0 / bpm  # seconds per beat

    # Flatten the phrase sequence into (beat, string, midi) events.
    events: list[tuple[float, int, int]] = []
    offset = 0.0
    for pi in phrase_indices:
        for meas, beat, string, fret in PHRASES[pi]:
            events.append((offset + meas * 4 + beat, string, BASE_MIDI[string] + fret))
        offset += MEASURES[pi] * 4
    total_beats = offset

    lead = 4.0 if count_in else 0.0
    loop_len = total_beats * spb
    total_sec = lead * spb + loop_len * loops + 2.0  # tail for ring-out
    mix = np.zeros(int(SR * total_sec), dtype=np.float64)

    def add(sig: np.ndarray, t: float) -> None:
        i = int(t * SR)
        j = min(i + len(sig), len(mix))
        mix[i:j] += sig[: j - i]

    if count_in:
        for b in range(4):
            add(click(b == 0), b * spb)

    events.sort(key=lambda e: (e[0], -e[1]))  # low strings first for strum
    for lp in range(loops):
        base = lead * spb + lp * loop_len
        prev_beat, k = -1.0, 0
        for beat, string, midi in events:
            k = 0 if beat != prev_beat else k + 1
            prev_beat = beat
            vol = 0.32 if string >= 3 else 0.45
            add(karplus_strong(midi) * vol, base + beat * spb + k * 0.013)
        if with_click:
            for b in range(int(total_beats)):
                add(click(b % 4 == 0), base + b * spb)

    peak = np.max(np.abs(mix))
    if peak > 0:
        mix *= 0.85 / peak
    return mix


def parse_tab_blocks(path: str) -> list[list[str]]:
    """Extract six-line ASCII tab blocks from a text file."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        stripped = line.strip()
        is_tab_line = bool(stripped) and "-" in stripped
        if is_tab_line:
            current.append(line.rstrip())
            if len(current) == 6:
                blocks.append(current)
                current = []
        elif current:
            current = []
    return blocks


def parse_fret_token(line: str, col: int) -> tuple[int, int] | None:
    """Return (fret, token_length) for a fret number starting at col."""
    if col > 0 and line[col - 1].isdigit():
        return None
    if not line[col].isdigit():
        return None
    end = col + 1
    while end < len(line) and line[end].isdigit():
        end += 1
    return int(line[col:end]), end - col


def tab_events(path: str, columns_per_beat: float,
               rhythm: str) -> tuple[list[tuple[float, int, int]], float]:
    """Convert ASCII tab columns into (beat, string, midi) events.

    The source file has no explicit rhythm notation, so horizontal spacing is
    interpreted as proportional time. columns_per_beat controls that scale.
    """
    if rhythm == "proportional" and columns_per_beat <= 0:
        raise SystemExit("--tab-columns-per-beat must be greater than zero")

    events: list[tuple[float, int, int]] = []
    offset = 0.0
    blocks = parse_tab_blocks(path)
    if rhythm == "anthem" and len(blocks) != len(ANTHEM_TAB_BLOCK_BEATS):
        raise SystemExit(f"--tab-rhythm anthem expects {len(ANTHEM_TAB_BLOCK_BEATS)} "
                         f"tab blocks, found {len(blocks)}")

    for block_index, block in enumerate(blocks):
        width = max(len(line) for line in block)
        beat_by_col: dict[int, float] | None = None
        if rhythm == "anthem":
            attack_cols = sorted({
                col
                for line in block
                for col, ch in enumerate(line)
                if ch.isdigit() and not (col > 0 and line[col - 1].isdigit())
            })
            attack_beats = ANTHEM_TAB_ATTACK_BEATS[block_index]
            if len(attack_cols) != len(attack_beats):
                raise SystemExit(f"tab block {block_index + 1}: {len(attack_cols)} attack columns "
                                 f"but {len(attack_beats)} grid beats")
            beat_by_col = dict(zip(attack_cols, attack_beats))
            block_beats = ANTHEM_TAB_BLOCK_BEATS[block_index]
        else:
            block_beats = width / columns_per_beat
        for string, line in enumerate(block):
            col = 0
            while col < len(line):
                token = parse_fret_token(line, col)
                if token is None:
                    col += 1
                    continue
                fret, size = token
                local_beat = beat_by_col[col] if beat_by_col is not None else col / width * block_beats
                beat = offset + local_beat
                events.append((beat, string, STANDARD_MIDI[string] + fret))
                col += size
        offset += block_beats
    return events, offset


def print_tab_grid(path: str) -> None:
    blocks = parse_tab_blocks(path)
    if len(blocks) != len(ANTHEM_TAB_ATTACK_BEATS):
        raise SystemExit(f"expected {len(ANTHEM_TAB_ATTACK_BEATS)} tab blocks, found {len(blocks)}")
    for block_index, block in enumerate(blocks):
        attack_cols = sorted({
            col
            for line in block
            for col, ch in enumerate(line)
            if ch.isdigit() and not (col > 0 and line[col - 1].isdigit())
        })
        attack_beats = ANTHEM_TAB_ATTACK_BEATS[block_index]
        pairs = ", ".join(f"{col}->{beat:g}" for col, beat in zip(attack_cols, attack_beats))
        print(f"{block_index + 1:>2}. {pairs}")


def anthem_tab_chord_events() -> list[tuple[float, str]]:
    total_beats = sum(ANTHEM_TAB_BLOCK_BEATS)
    for beat, chord in ANTHEM_TAB_CHORDS:
        if chord not in CHORD_VOICINGS:
            raise SystemExit(f"no voicing defined for chord {chord!r}")
        if not 0 <= beat < total_beats:
            raise SystemExit(f"chord beat {beat:g} outside the tab ({total_beats:g} beats)")
    return list(ANTHEM_TAB_CHORDS)


def print_anthem_tab_chords() -> None:
    for beat, chord in ANTHEM_TAB_CHORDS:
        print(f"beat {beat:>4g}  bar {int(beat // 4) + 1:>2}  {chord}")


def render_events(events: list[tuple[float, int, int]], total_beats: float, bpm: int,
                  with_click: bool, count_in: bool, loops: int,
                  chord_events: list[tuple[float, str]] | None = None) -> np.ndarray:
    spb = 60.0 / bpm
    lead = 4.0 if count_in else 0.0
    loop_len = total_beats * spb
    total_sec = lead * spb + loop_len * loops + 2.0
    mix = np.zeros(int(SR * total_sec), dtype=np.float64)

    def add(sig: np.ndarray, t: float) -> None:
        i = int(t * SR)
        j = min(i + len(sig), len(mix))
        mix[i:j] += sig[: j - i]

    if count_in:
        for b in range(4):
            add(click(b == 0), b * spb)

    events.sort(key=lambda e: (e[0], -e[1]))
    for lp in range(loops):
        base = lead * spb + lp * loop_len
        prev_beat, k = -1.0, 0
        for beat, string, midi in events:
            k = 0 if beat != prev_beat else k + 1
            prev_beat = beat
            vol = 0.32 if string >= 3 else 0.45
            add(karplus_strong(midi) * vol, base + beat * spb + k * 0.013)
        for beat, chord in chord_events or []:
            voicing = CHORD_VOICINGS[chord]
            for k, (string, fret) in enumerate(sorted(voicing, reverse=True)):
                midi = STANDARD_MIDI[string] + fret
                add(karplus_strong(midi) * 0.12, base + beat * spb + k * 0.012)
        if with_click:
            for b in range(int(total_beats) + 1):
                add(click(b % 4 == 0), base + b * spb)

    peak = np.max(np.abs(mix))
    if peak > 0:
        mix *= 0.85 / peak
    return mix


def write_wav(path: str, signal: np.ndarray) -> None:
    pcm = (np.clip(signal, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def parse_phrases(spec: str) -> list[int]:
    """'7' -> [6]; '1-4' -> [0,1,2,3]; '1,3,5' -> [0,2,4] (1-based input)."""
    result: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            lo, hi = part.split("-")
            result.extend(range(int(lo) - 1, int(hi)))
        else:
            result.append(int(part) - 1)
    for i in result:
        if not 0 <= i < len(PHRASES):
            raise SystemExit(f"phrase out of range: {i + 1}")
    return result


def chord_line(pi: int) -> str:
    """Chord chart for one phrase. Unmarked measures show the sustained
    chord in parentheses; the pickup measure shows N.C. (no chord)."""
    cells: list[str] = []
    prev: str | None = None
    for c in CHORDS[pi]:
        if c == "NC":
            cells.append("N.C.")
        elif c is None:
            cells.append(f"({prev})" if prev else "-")
        else:
            cells.append(c)
            prev = c
    return " | ".join(cells)


def print_chords(indices: list[int]) -> None:
    width = max(len(NAMES[i]) for i in indices)
    for i in indices:
        print(f"{i + 1:>2}. {NAMES[i]:<{width}}  "
              f"[{MEASURES[i]}小節]  {chord_line(i)}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Render the anthem tab to WAV.")
    ap.add_argument("--bpm", type=int, default=60)
    ap.add_argument("--phrases", default="1-11",
                    help="e.g. '7', '1-4', '1,3,5' (default: 1-11)")
    ap.add_argument("--loop", type=int, default=1, help="repeat count")
    ap.add_argument("--song", action="store_true",
                    help="full song form: (1-10) x2, then 1-9 + ending 11")
    ap.add_argument("--tab", default="",
                    help="render an ASCII tab file in standard tuning, e.g. Soviet_Anthem.txt")
    ap.add_argument("--tab-rhythm", choices=["anthem", "proportional"], default="anthem",
                    help="rhythm interpretation for --tab (default: anthem)")
    ap.add_argument("--tab-grid", action="store_true",
                    help="print the anthem tab attack grid and exit")
    ap.add_argument("--tab-chords", action="store_true",
                    help="add measure-level chord strums to --tab playback")
    ap.add_argument("--tab-chord-chart", action="store_true",
                    help="print the Soviet_Anthem.txt chord chart and exit")
    ap.add_argument("--tab-columns-per-beat", type=float, default=4.0,
                    help="horizontal spacing scale for --tab-rhythm proportional (default: 4.0)")
    ap.add_argument("--chords", action="store_true",
                    help="print the chord chart per phrase and exit (no WAV)")
    ap.add_argument("--no-click", action="store_true")
    ap.add_argument("--no-count-in", action="store_true")
    ap.add_argument("-o", "--out", default="")
    args = ap.parse_args()

    if args.tab_grid:
        print_tab_grid(args.tab or "Soviet_Anthem.txt")
        return

    if args.tab_chord_chart:
        print_anthem_tab_chords()
        return

    if args.tab:
        events, total_beats = tab_events(args.tab, args.tab_columns_per_beat, args.tab_rhythm)
        if not events:
            raise SystemExit(f"no tab notes found in {args.tab}")
        label = Path(args.tab).stem
        out = args.out or f"anthem_{label}_{args.bpm}bpm.wav"
        chord_events = anthem_tab_chord_events() if args.tab_chords else None
        signal = render_events(events, total_beats, args.bpm,
                               not args.no_click, not args.no_count_in, args.loop,
                               chord_events)
        write_wav(out, signal)
        print(f"wrote {out} ({len(events)} tab notes, {total_beats * args.loop:.1f} beats "
              f"at {args.bpm} BPM, {len(signal) / SR:.1f}s)")
        return

    if args.chords:
        print_chords(parse_phrases(args.phrases))
        return

    if args.song:
        # Full form: repeat 3 times; on the 3rd pass the closing phrase (10)
        # is replaced by the ending (11).
        seq = list(range(10)) + list(range(10)) + list(range(9)) + [10]
        label = "song"
    else:
        seq = parse_phrases(args.phrases)
        label = f"p{args.phrases.replace(',', '_').replace('-', 'to')}"

    out = args.out or f"anthem_{label}_{args.bpm}bpm.wav"
    signal = render(seq, args.bpm, not args.no_click, not args.no_count_in, args.loop)
    write_wav(out, signal)
    beats = sum(MEASURES[i] * 4 for i in seq) * args.loop
    print(f"wrote {out} ({beats} beats at {args.bpm} BPM, {len(signal) / SR:.1f}s)")


if __name__ == "__main__":
    main()
