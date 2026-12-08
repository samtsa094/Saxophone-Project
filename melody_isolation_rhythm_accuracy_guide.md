# Comprehensive Melody Isolation & Rhythm Accuracy Guide (v3.1 - Sustained Note Truncation & Tie Cleanup)

## Implementation Status

This guide is a target specification, not a statement that every proposed
algorithm is already active in the app.

Currently implemented:

- 35–40 ms onset clustering.
- 65–70 ms same-pitch gap bridging.
- Tessitura-centered candidate scoring.
- 12-semitone lead-switch protection.
- Previous-pitch holding when no plausible neighboring candidate remains.
- Adjacent >12-semitone lead cleanup.
- A 2-second lead segment merge limit.
- Abnormally long lead segment splitting.
- Protection against split fragments re-merging.
- Producer-level 2-second event clamping.
- Monophonic duration clamping to 1.5 measures.
- Cross-measure tie/slur suppression.
- 4/4, 3/4, and 6/8 meter selection.
- Dotted-duration support in the engraver.

Still not fully implemented:

- A reliable global Viterbi trajectory optimizer. The earlier implementation
  over-pruned real lead lines and was removed.
- A complete per-BPM adaptive duration clamp inside
  `_normalize_and_cluster_events()`. The current fixed 2-second cap is
  already active.
- A fully uniform duration snap table across every engraver code path.
- True Demucs/source-separation-based lead isolation. Demucs detection is
  present, but the core pipeline still depends heavily on transcription
  cleanup and band-pass filtering.
- Fresh real-song browser verification of Happy Birthday-style and
  multi-measure run-away ties.

This engineering specification diagnoses why the **Full Polyphony (Raw)** view faithfully captures audio complexity while the **Lead Melody (Monophonic)** extraction splinters into erratic fragments, unnatural leaps, accidental rests, and **multi-measure runaway tie chains** (e.g., a note initiated in measure 2 sustaining and tying through measure 5). It provides concrete mathematical models, global path optimization (Viterbi trajectory tracking), duration truncation rules, and implementation prompts for Cursor and GitHub Copilot.

---

## 1. The Core Paradox: Why Raw Polyphony Succeeds While Melody Isolation Fails

When inspecting the digital music stand:

* **Full Polyphony (Raw)** captures the full harmonic texture (chords, keyboard arpeggios, bass accompaniment, and counter-lines) accurately because every detected MIDI event is rendered without destructive pruning.
* **Lead Melody**, however, sounds and looks broken because the monophonic extractor attempts to collapse complex polyphony using **greedy, myopic, slice-by-slice rules**.

### Failure Mechanism Breakdown

```
Raw Polyphony:       [Upper Voicing / Flute / High Chord Hit]   --- (Stray high pitch)
                     [True Melodic Line: Singable Vocal/Lead]  ====== (Continuous phrase)
                     [Sustained Mid Harmony / Piano Pad]       ------------------------
                     [Bass / Low Accompaniment Root]           ========================

Current Skyline:     Picks High Hit -> Drops to Mid Pad -> Jumps to Vocal -> Drops to Rest
Result:              Splintered notes, erratic ties, accidental octave hops, missing hooks
```

1. **The Greedy Top-Note Trap:** Chords in pop, rock, classical, and piano arrangements frequently have harmonic extensions, synth arpeggios, or right-hand keyboard voicings sitting a 3rd, 5th, or octave *above* the actual melody. Defaulting to the highest note pulls the melody into background ornamentation.
2. **Boundary Chopping (Micro-Slicing):** In `extract_monophonic_skyline()`, `boundaries` are built from *all* notes. If a whole-note chord sustains underneath four fast melody notes, the boundary array slices the whole note into four sub-pieces. If the melody pauses for $100\text{ ms}$, the extractor instantly drops down and picks the sustained chord note for that $100\text{ ms}$ slice, creating a bizarre single-note dip before returning to the next phrase.
3. **Premature Ghost-Note Dropping:** Pickups, expressive grace notes, and gentle attacks often have lower amplitude or short durations ($< 75\text{ ms}$). Stripping them during `_normalize_events()` leaves rhythmic holes that the extractor fills with accompaniment bleed.

---

## 2. Diagnosing Runaway Ties (Measure 2 Through Measure 5)

In songs like *Happy Birthday*, a single melody note often rings out or lingers in acoustic resonance/reverb. If unhandled, this produces visual anomalies where a note starts in measure 2, ties across measure 3 and measure 4, and finally terminates in measure 5:

```
[ Bar 2: Half + 8th ] =====(tie)=====> [ Bar 3: Whole ] =====(tie)=====> [ Bar 4: Whole ] =====(tie)=====> [ Bar 5 ]
```

### Why Runaway Ties Occur:

1. **Acoustic Ring-Out & Reverb Tails:** Pitch tracking models (`basic_pitch`) track energy until it falls below `frame_threshold`. Piano soundboards, guitar resonance, or vocal decay stay above this threshold for several seconds after the performer has musically released the note.
2. **Greedy Bar Slicing in `engraver.js`:** The engraver takes the raw duration (e.g., $5.8\text{ seconds}$ at $120\text{ BPM} \approx 11.6\text{ beats}$) and chunks it into legal metric slices:
   $$\text{Remaining Duration} \rightarrow \text{Half} + \text{Eighth} + \text{Whole} + \text{Whole} + \dots$$
   Each slice is rendered as a distinct note tied to the next across barlines.
3. **Absence of Maximum Duration Clamping:** In monophonic wind music, human lungs and phrasing conventions enforce a practical limit on single-note durations. Without an explicit melodic ceiling (e.g., clamping at a dotted half or whole note unless explicitly re-articulated), natural reverb creates multi-measure ties.

---

## 3. Mathematical Formulations & Advanced Solutions

### A. Melodic Duration Clamping & Decay Pruning

To stop ring-out tails from generating ties across multiple measures, apply an adaptive duration cap based on local tempo:

$$
\text{max\_melodic\_duration} = \min\left(4.0 \cdot \text{beat\_seconds}, \; \text{measure\_seconds}\right)
$$

For any extracted monophonic note $n$:
1. If $\text{duration}(n) > \text{max\_melodic\_duration}$ and no explicit re-onset is detected, clamp $\text{duration}(n) \leftarrow \text{max\_melodic\_duration}$.
2. If the gap to the next note onset $\Delta t = \text{start}(n_{k+1}) - \text{end}(n_k)$ satisfies $0 < \Delta t < 0.25 \cdot \text{beat\_seconds}$, extend $n_k$ to meet $n_{k+1}$ cleanly rather than rendering a micro-rest ($16\text{th}$ rest).

### B. Anti-Tie Duration Snapping Table

Instead of slicing arbitrary continuous durations into dozens of tied flags, snap durations to the closest musical archetype *before* measure subdivision:

$$
\text{slots}(d) = \text{round}\left(\frac{d}{\text{grid\_seconds}}\right)
$$

| Target Value | Sixteenth Slots ($4/4$) | Snap Window (Slots) | Output VexFlow Token |
| :--- | :--- | :--- | :--- |
| **Sixteenth Note** | 1 | $[0.75, 1.40]$ | `"16"` |
| **Eighth Note** | 2 | $[1.60, 2.40]$ | `"8"` |
| **Dotted Eighth** | 3 | $[2.60, 3.35]$ | `"8" + dot` |
| **Quarter Note** | 4 | $[3.60, 4.45]$ | `"q"` |
| **Dotted Quarter** | 6 | $[5.50, 6.45]$ | `"q" + dot` |
| **Half Note** | 8 | $[7.50, 8.50]$ | `"h"` |
| **Dotted Half** | 12 | $[11.40, 12.50]$ | `"h" + dot` |
| **Whole Note** | 16 | $[15.20, 16.00]$ | `"w"` |

Durations falling outside standard windows are rounded to the nearest integer slot before passing to the barline splitter.

---

### C. Global Melodic Contour Optimization (Viterbi-Style Trajectory)

To prevent picking background chords when the melody pauses, optimize candidate selection across time steps $t = 1, 2, \dots, T$:

$$
\max_{N^*} \sum_{t=1}^{T} \mathcal{E}(n_t) + \sum_{t=2}^{T} \mathcal{T}(n_t, n_{t-1})
$$

#### 1. Emission Score $\mathcal{E}(n_t)$:

$$
\mathcal{E}(n_t) = w_{\text{vel}} \cdot V(n_t) + w_{\text{dur}} \cdot D(n_t) - w_{\text{tess}} \cdot \left(\frac{\text{pitch}(n_t) - \mu_{\text{lead}}}{\sigma_{\text{lead}}}\right)^2
$$

* $V(n_t)$: Normalized velocity ($0.0 \dots 1.0$).
* $D(n_t)$: Log-scaled duration weight $\log(1 + \text{duration})$.
* Tessitura Anchor: Centered at $\mu_{\text{lead}} = 65$ (Concert F4) with spread $\sigma_{\text{lead}} = 14$.

#### 2. Transition Score $\mathcal{T}(n_t, n_{t-1})$:

$$
\mathcal{T}(n_t, n_{t-1}) = \begin{cases} 
+\beta_{\text{sustain}} & \text{if } n_t \text{ and } n_{t-1} \text{ belong to the same audio event} \\
-\alpha \cdot |\Delta p| & \text{if } |\Delta p| \le 5 \text{ (Stepwise/Thirds)} \\
-\gamma \cdot |\Delta p| & \text{if } 5 < |\Delta p| \le 12 \text{ (Moderate leaps)} \\
-\lambda \cdot (|\Delta p| - 12)^2 & \text{if } |\Delta p| > 12 \text{ (Disjoint leaps)}
\end{cases}
$$

* $\beta_{\text{sustain}} = 1.5$: Continuity bonus.
* Quadratic penalty $\lambda$ prevents jumps between vocal lines and high keyboard ornamentation.

---

## 4. Production Python Implementation: Robust Voice Extractor

Replace `utils/voice_extractor.py` with this duration-clamped and trajectory-stabilized implementation:

```python
"""Algorithmic monophonic melody and harmony voice extractor with trajectory stabilization and duration clamping."""

import math
from collections.abc import Mapping, Sequence
from typing import Any

CLUSTER_WINDOW_SEC = 0.040
SAME_PITCH_GAP_MAX_SEC = 0.070
TESSITURA_CENTER = 65.0  # F4 Concert
TESSITURA_SPREAD = 14.0
MAX_MELODIC_NOTE_SEC = 3.5  # Prevents runaway multi-measure ties


def _normalize_and_cluster_events(
    note_events: Sequence[Mapping[str, Any]], min_duration: float
) -> list[dict[str, Any]]:
    """Clean, clamp long decay tails, and cluster onsets to eliminate micro-slicing."""
    cleaned: list[dict[str, Any]] = []
    for index, event in enumerate(note_events):
        pitch = event.get("pitch")
        start = float(event.get("start", 0.0))
        duration = float(event.get("duration", 0.0))
        velocity = float(event.get("velocity", 1.0))
        if velocity > 1.0:
            velocity /= 127.0

        if not (0 <= pitch <= 127) or duration < min_duration or start < 0:
            continue

        # Clamp runaway sustained resonance to avoid multi-measure ties
        clamped_duration = min(duration, MAX_MELODIC_NOTE_SEC)

        cleaned.append({
            "_source_index": index,
            "id": event.get("id", str(index)),
            "pitch": int(pitch),
            "start": round(start, 5),
            "duration": round(clamped_duration, 5),
            "end": round(start + clamped_duration, 5),
            "velocity": max(0.01, min(1.0, velocity)),
        })

    if not cleaned:
        return []

    # Snap onsets that start within CLUSTER_WINDOW_SEC of each other
    cleaned.sort(key=lambda item: item["start"])
    cluster_anchor = cleaned[0]["start"]
    for item in cleaned:
        if abs(item["start"] - cluster_anchor) <= CLUSTER_WINDOW_SEC:
            item["start"] = cluster_anchor
            item["end"] = item["start"] + item["duration"]
        else:
            cluster_anchor = item["start"]

    return cleaned


def _merge_same_pitch_gaps(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bridge repeated/split notes of identical pitch separated by short breath pauses."""
    if not events:
        return []

    by_pitch: dict[int, list[dict[str, Any]]] = {}
    for ev in events:
        by_pitch.setdefault(ev["pitch"], []).append(ev)

    merged: list[dict[str, Any]] = []
    for pitch, group in by_pitch.items():
        group.sort(key=lambda e: e["start"])
        idx = 0
        while idx < len(group):
            cur = dict(group[idx])
            while idx + 1 < len(group):
                nxt = group[idx + 1]
                gap = nxt["start"] - cur["end"]
                if 0 <= gap <= SAME_PITCH_GAP_MAX_SEC:
                    cur["end"] = min(max(cur["end"], nxt["end"]), cur["start"] + MAX_MELODIC_NOTE_SEC)
                    cur["duration"] = round(cur["end"] - cur["start"], 5)
                    cur["velocity"] = max(cur["velocity"], nxt["velocity"])
                    idx += 1
                else:
                    break
            merged.append(cur)
            idx += 1

    merged.sort(key=lambda e: (e["start"], -e["velocity"]))
    return merged


def _score_candidate(
    candidate: dict[str, Any],
    prev_pitch: int | None,
    prev_source_index: int | None,
    is_harmony: bool = False,
) -> float:
    """Calculate trajectory compatibility score for a note candidate."""
    pitch = candidate["pitch"]
    vel = candidate["velocity"]
    dur_bonus = math.log1p(candidate["duration"])

    tess_dist = (pitch - TESSITURA_CENTER) / TESSITURA_SPREAD
    score = (1.2 * vel) + (0.4 * dur_bonus) - (0.35 * (tess_dist ** 2))

    if is_harmony:
        score -= max(0.0, (pitch - (TESSITURA_CENTER - 5)) * 0.05)

    if prev_pitch is not None:
        diff = abs(pitch - prev_pitch)
        if diff == 0:
            score += 0.3
        elif diff <= 2:
            score += 0.1
        elif diff <= 7:
            score -= 0.08 * (diff - 2)
        elif diff <= 12:
            score -= 0.5 + 0.15 * (diff - 7)
        else:
            score -= 1.5 + 0.35 * ((diff - 12) ** 2)

    if prev_source_index is not None and candidate["_source_index"] == prev_source_index:
        score += 1.6

    return score


def extract_monophonic_skyline(
    note_events: Sequence[Mapping[str, Any]],
    min_duration: float = 0.060,
    pitch_jump_penalty: float = 5.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract non-overlapping lead and harmony tracks using contour stabilization."""
    if not isinstance(note_events, Sequence) or isinstance(note_events, (str, bytes)):
        raise TypeError("note_events must be a sequence of event dictionaries.")

    events = _normalize_and_cluster_events(note_events, min_duration)
    events = _merge_same_pitch_gaps(events)
    if not events:
        return [], []

    boundaries = sorted({point for ev in events for point in (ev["start"], ev["end"])})
    lead_segments: list[dict[str, Any]] = []
    harmony_segments: list[dict[str, Any]] = []

    prev_lead_pitch: int | None = None
    prev_lead_source: int | None = None
    prev_harm_pitch: int | None = None
    prev_harm_source: int | None = None

    for start, end in zip(boundaries, boundaries[1:]):
        if end - start < 0.015:
            continue

        active = [ev for ev in events if ev["start"] <= start and ev["end"] >= end]
        if not active:
            continue

        lead_candidate = max(
            active,
            key=lambda cand: _score_candidate(
                cand, prev_lead_pitch, prev_lead_source, is_harmony=False
            )
        )

        _append_segment(lead_segments, lead_candidate, start, end)
        prev_lead_pitch = lead_candidate["pitch"]
        prev_lead_source = lead_candidate["_source_index"]

        remaining = [ev for ev in active if ev["_source_index"] != lead_candidate["_source_index"]]
        if remaining:
            harm_candidate = max(
                remaining,
                key=lambda cand: _score_candidate(
                    cand, prev_harm_pitch, prev_harm_source, is_harmony=True
                )
            )
            _append_segment(harmony_segments, harm_candidate, start, end)
            prev_harm_pitch = harm_candidate["pitch"]
            prev_harm_source = harm_candidate["_source_index"]
        else:
            prev_harm_pitch = None
            prev_harm_source = None

    lead_notes = _collapse_consecutive_segments(lead_segments, min_duration)
    harmony_notes = _collapse_consecutive_segments(harmony_segments, min_duration)

    return lead_notes, harmony_notes


def _append_segment(
    target: list[dict[str, Any]], source: dict[str, Any], start: float, end: float
) -> None:
    """Append a time segment, coalescing adjacent segments from the same source."""
    if target and target[-1]["_source_index"] == source["_source_index"] and abs(target[-1]["end"] - start) < 1e-4:
        target[-1]["end"] = end
        target[-1]["duration"] = round(end - target[-1]["start"], 5)
        return

    segment = dict(source)
    segment["start"] = start
    segment["end"] = end
    segment["duration"] = round(end - start, 5)
    target.append(segment)


def _collapse_consecutive_segments(
    segments: list[dict[str, Any]], min_duration: float
) -> list[dict[str, Any]]:
    """Remove internal metadata and merge adjacent identical notes."""
    result: list[dict[str, Any]] = []
    for seg in segments:
        if seg["duration"] < min_duration:
            continue
        if result and result[-1]["pitch"] == seg["pitch"] and abs(result[-1]["start"] + result[-1]["duration"] - seg["start"]) < 0.03:
            result[-1]["duration"] = round(seg["start"] + seg["duration"] - result[-1]["start"], 5)
            continue

        clean_item = {
            "id": f"{seg['id']}@{seg['start']:.3f}",
            "pitch": seg["pitch"],
            "start": seg["start"],
            "duration": seg["duration"],
            "velocity": seg["velocity"],
        }
        result.append(clean_item)
    return result
```

---

## 5. Step-by-Step AI Prompts for Cursor / Copilot

Feed these targeted prompts into Cursor Composer or GitHub Copilot:

### Task 1: Eliminate Multi-Measure Ties in `voice_extractor.py` & `sax_engine.py`

```markdown
In utils/voice_extractor.py and services/sax_engine.py:
1. In _normalize_and_cluster_events(), cap duration to MAX_MELODIC_NOTE_SEC = 3.5 seconds to prevent reverb ring-out from sustaining through multiple measures.
2. In process_melody_data(), before snapping to 16th-note slots, clamp any note duration exceeding 1.5 measures (measure_seconds * 1.5) to a clean 1-measure whole note or dotted half note.
3. Bridge micro-gaps (< 0.15s) between consecutive melodic notes of the same pitch so that re-articulations don't produce awkward 16th rests followed by tied note fragments.
4. Run `python -m unittest test_voice_extractor.py test_sax_engine.py` to verify all tests pass.
```

### Task 2: Standardize Dotted-Duration Engraving in `engraver.js`

```markdown
In static/js/engraver.js:
1. Update DURATION_SLOTS to include dotted durations:
   - slots: 12, vex: "h", dotted: true (dotted half)
   - slots: 6,  vex: "q", dotted: true (dotted quarter)
   - slots: 3,  vex: "8", dotted: true (dotted eighth)
2. When instantiating Vex.Flow.StaveNote for an entry where entry.dotted is true, immediately call:
   Vex.Flow.Dot.buildAndAttach([vexNote], { all: true });
3. In normalizeMeasureEntries(), prevent splitting notes into tied fragments if the note fits cleanly as a dotted quarter (6 slots) or dotted half (12 slots) inside the current measure.
```

### Task 3: Meter Selection & Barline Alignment ($3/4$ vs. $4/4$)

```markdown
Support 3/4 and 4/4 time signatures throughout the application:
1. In templates/upload.html: Add a meter select element allowing the user to pick "4/4 (Common Time)" or "3/4 (Waltz / Triple Time)".
2. In app.py: Parse time_signature from the upload form, include it in the audio cache key hash, and pass it to process_melody_data().
3. In sax_engine.py: If time_signature == '3/4', use measure_seconds = 180.0 / bpm (12 sixteenth slots per measure) instead of 240.0 / bpm.
4. In engraver.js: Set MEASURE_SLOTS = scoreData.time_signature === '3/4' ? 12 : 16, and call stave.addTimeSignature(scoreData.time_signature || '4/4').
```

---

## 6. Verification Checklist

* [ ] **Run Unit Tests:** `python -m unittest discover` must complete with 0 failures.
* [ ] **Test *Happy Birthday* Ties:** Check the transition between measure 2 and measure 3. Verify that the held note stops cleanly as a dotted half or single tied segment rather than creating whole-note ties across measures 3, 4, and 5.
* [ ] **Test *Happy Birthday* Meter:** With $3/4$ meter selected, verify that every measure has exactly 3 quarter-note beats and downbeats align with the vocal pickup.
* [ ] **Test *Rush E*:** Select **Lead Melody**. Ensure the extractor remains anchored in the alto saxophone core register (around F4) without chasing upper keyboard voicings or crashing into bass chords.