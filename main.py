"""Soviet anthem guitar tab player.

Renders the standard-tuning ASCII tab in Soviet_Anthem.txt to a WAV file
using Karplus-Strong plucked-string synthesis. The rhythm grid is matched
to the official score (4/4, quarter = 76) and the 1977 recording.

Usage:
    uv run main.py                       # render the tab at 76 BPM
    uv run main.py --bpm 60 --loop 2     # slower, played twice
    uv run main.py --key 1               # transpose up a semitone (capo 1)
    uv run main.py --tab-chords          # add strummed chord backing
    uv run main.py --tab-retab           # print a rhythm-accurate retab
"""

from __future__ import annotations

import argparse
from pathlib import Path
import wave

import numpy as np

SR = 44100

# Standard tuning (top line high e, bottom line low E).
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


def tab_events(path: str) -> tuple[list[tuple[float, int, int]], float]:
    """Convert ASCII tab columns into (beat, string, midi) events using the
    anthem attack grids."""
    events: list[tuple[float, int, int]] = []
    offset = 0.0
    blocks = parse_tab_blocks(path)
    if len(blocks) != len(ANTHEM_TAB_BLOCK_BEATS):
        raise SystemExit(f"expected {len(ANTHEM_TAB_BLOCK_BEATS)} tab blocks, "
                         f"found {len(blocks)}")

    for block_index, block in enumerate(blocks):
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
        for string, line in enumerate(block):
            col = 0
            while col < len(line):
                token = parse_fret_token(line, col)
                if token is None:
                    col += 1
                    continue
                fret, size = token
                events.append((offset + beat_by_col[col], string, STANDARD_MIDI[string] + fret))
                col += size
        offset += ANTHEM_TAB_BLOCK_BEATS[block_index]
    return events, offset


def anthem_tab_chord_events() -> list[tuple[float, str]]:
    total_beats = sum(ANTHEM_TAB_BLOCK_BEATS)
    for beat, chord in ANTHEM_TAB_CHORDS:
        if chord not in CHORD_VOICINGS:
            raise SystemExit(f"no voicing defined for chord {chord!r}")
        if not 0 <= beat < total_beats:
            raise SystemExit(f"chord beat {beat:g} outside the tab ({total_beats:g} beats)")
    return list(ANTHEM_TAB_CHORDS)


STRING_LABELS = "eBGDAE"


def retab_text(path: str, bars_per_line: int = 2) -> str:
    """Re-typeset the tab on a rhythm-accurate grid: one cell per sixteenth
    note (2 chars wide), so a beat is 8 chars and a 4/4 bar is 32. Dotted
    figures become visible as column positions instead of guesswork."""
    cells_per_beat, cell_w = 4, 2
    bar_w = 4 * cells_per_beat * cell_w

    events, total_beats = tab_events(path)
    n_bars = int(np.ceil(total_beats / 4))
    grid = [[["-"] * bar_w for _ in range(6)] for _ in range(n_bars)]
    for beat, string, midi in events:
        cell = beat * cells_per_beat
        if abs(cell - round(cell)) > 1e-6:
            raise SystemExit(f"beat {beat:g} does not sit on the sixteenth grid")
        bar, pos = divmod(int(round(cell)), 4 * cells_per_beat)
        fret = str(midi - STANDARD_MIDI[string])
        for k, ch in enumerate(fret):
            grid[bar][string][pos * cell_w + k] = ch

    chord_row = [[" "] * bar_w for _ in range(n_bars)]
    for beat, chord in ANTHEM_TAB_CHORDS:
        bar, pos = divmod(int(round(beat * cells_per_beat)), 4 * cells_per_beat)
        for k, ch in enumerate(chord):
            chord_row[bar][pos * cell_w + k] = ch

    ruler = [" "] * bar_w
    for q in range(4):
        ruler[q * cells_per_beat * cell_w] = str(q + 1)
        ruler[(q * cells_per_beat + 2) * cell_w] = "+"

    out = [f"{Path(path).stem} (retab: 4/4, 1 cell = 16th, quarter = 76)"]
    for first in range(0, n_bars, bars_per_line):
        bars = range(first, min(first + bars_per_line, n_bars))
        out.append("")
        out.append("  " + " ".join("".join(chord_row[b]) for b in bars))
        out.append("  " + " ".join("".join(ruler) for b in bars))
        for s in range(6):
            end = "|" if bars[-1] < n_bars - 1 else "||"
            out.append(STRING_LABELS[s] + "|" + "|".join("".join(grid[b][s]) for b in bars) + end)
    return "\n".join(out)


def export_web(path: str, out_path: str) -> None:
    """Write docs/data.js: the tab as JSON for the GitHub Pages UI, so the
    web page shares this file's parsing and rhythm grid instead of
    reimplementing them."""
    import json

    events, total_beats = tab_events(path)
    events.sort()
    # visual note length: until the next attack on the same string (capped)
    dur = [2.0] * len(events)
    last_by_string: dict[int, int] = {}
    for i, (beat, string, midi) in enumerate(events):
        if string in last_by_string:
            j = last_by_string[string]
            dur[j] = min(max(beat - events[j][0], 0.25), 4.0)
        last_by_string[string] = i
    for string, j in last_by_string.items():
        dur[j] = min(4.0, total_beats - events[j][0] + 2)

    data = {
        "total": total_beats,
        "bpm": 76,
        "events": [
            {"beat": b, "string": s, "fret": midi - STANDARD_MIDI[s],
             "midi": midi, "dur": round(dur[i], 3)}
            for i, (b, s, midi) in enumerate(events)
        ],
        "chords": [
            {"beat": b, "name": c,
             "midis": [STANDARD_MIDI[s] + f
                       for s, f in sorted(CHORD_VOICINGS[c], reverse=True)]}
            for b, c in anthem_tab_chord_events()
        ],
        "blocks": [],
        "retab": retab_text(path),
    }
    offset = 0.0
    for block_beats in ANTHEM_TAB_BLOCK_BEATS:
        data["blocks"].append({"start": offset, "beats": block_beats})
        offset += block_beats
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text("const ANTHEM_DATA = " + json.dumps(data) + ";\n",
                              encoding="utf-8")
    print(f"wrote {out_path} ({len(data['events'])} notes, {total_beats:g} beats)")


def render_events(events: list[tuple[float, int, int]], total_beats: float, bpm: int,
                  with_click: bool, count_in: bool, loops: int,
                  chord_events: list[tuple[float, str]] | None = None,
                  key: int = 0) -> np.ndarray:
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

    events.sort(key=lambda e: (e[0], -e[1]))  # low strings first for strum
    for lp in range(loops):
        base = lead * spb + lp * loop_len
        prev_beat, k = -1.0, 0
        for beat, string, midi in events:
            k = 0 if beat != prev_beat else k + 1
            prev_beat = beat
            vol = 0.32 if string >= 3 else 0.45
            add(karplus_strong(midi + key) * vol, base + beat * spb + k * 0.013)
        for beat, chord in chord_events or []:
            voicing = CHORD_VOICINGS[chord]
            for k, (string, fret) in enumerate(sorted(voicing, reverse=True)):
                midi = STANDARD_MIDI[string] + fret + key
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


def main() -> None:
    ap = argparse.ArgumentParser(description="Render the anthem tab to WAV.")
    ap.add_argument("--tab", default="Soviet_Anthem.txt",
                    help="ASCII tab file in standard tuning (default: Soviet_Anthem.txt)")
    ap.add_argument("--bpm", type=int, default=76)
    ap.add_argument("--key", type=int, default=0,
                    help="transpose in semitones, e.g. 1 = half step up / capo 1 (default: 0)")
    ap.add_argument("--loop", type=int, default=1, help="repeat count")
    ap.add_argument("--tab-chords", action="store_true",
                    help="add strummed chord backing to the playback")
    ap.add_argument("--tab-retab", action="store_true",
                    help="print the tab re-typeset on a rhythm-accurate 16th grid and exit")
    ap.add_argument("--export-web", action="store_true",
                    help="write docs/data.js for the GitHub Pages UI and exit")
    ap.add_argument("--no-click", action="store_true")
    ap.add_argument("--no-count-in", action="store_true")
    ap.add_argument("-o", "--out", default="")
    args = ap.parse_args()

    if args.tab_retab:
        print(retab_text(args.tab))
        return

    if args.export_web:
        export_web(args.tab, args.out or "docs/data.js")
        return

    events, total_beats = tab_events(args.tab)
    if not events:
        raise SystemExit(f"no tab notes found in {args.tab}")
    label = Path(args.tab).stem
    key_tag = f"_key{args.key:+d}" if args.key else ""
    out = args.out or f"anthem_{label}_{args.bpm}bpm{key_tag}.wav"
    chord_events = anthem_tab_chord_events() if args.tab_chords else None
    signal = render_events(events, total_beats, args.bpm,
                           not args.no_click, not args.no_count_in, args.loop,
                           chord_events, args.key)
    write_wav(out, signal)
    print(f"wrote {out} ({len(events)} tab notes, {total_beats * args.loop:.1f} beats "
          f"at {args.bpm} BPM, {len(signal) / SR:.1f}s)")


if __name__ == "__main__":
    main()
