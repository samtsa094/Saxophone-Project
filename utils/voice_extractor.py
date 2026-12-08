"""Polyphonic note cleanup and monophonic melody-line extraction."""

import math
from collections.abc import Mapping, Sequence
from numbers import Real
from typing import Any


def _velocity_strength(value: Any, index: int) -> float:
    if (
        not isinstance(value, Real)
        or isinstance(value, bool)
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError(f"Note event {index} velocity must be a finite nonnegative number.")
    return float(value) / 127.0 if value > 1 else float(value)


def cluster_onsets(
    note_events: Sequence[dict[str, Any]], window: float = 0.040
) -> list[dict[str, Any]]:
    """Align nearly simultaneous note attacks while preserving event data."""
    if (
        not isinstance(window, Real)
        or isinstance(window, bool)
        or not math.isfinite(window)
        or window < 0
    ):
        raise ValueError("window must be nonnegative.")

    clustered = [dict(event) for event in note_events]
    clustered.sort(key=lambda event: float(event["start"]))
    if not clustered:
        return clustered
    anchor = float(clustered[0]["start"])
    for event in clustered:
        if abs(float(event["start"]) - anchor) <= window:
            event["start"] = round(anchor, 6)
        else:
            anchor = float(event["start"])
            event["start"] = round(anchor, 6)
    return clustered


def _normalize_events(
    note_events: Sequence[Mapping[str, Any]], min_duration: float
) -> list[dict[str, Any]]:
    strengths = []
    for index, event in enumerate(note_events):
        if not isinstance(event, Mapping):
            raise TypeError(f"Note event {index} must be a mapping.")
        strengths.append(_velocity_strength(event.get("velocity", 1.0), index))
    velocity_threshold = 0.03
    events: list[dict[str, Any]] = []

    for index, event in enumerate(note_events):
        pitch = event.get("pitch")
        start = event.get("start")
        end = event.get("end")
        duration = event.get("duration")
        if (
            not isinstance(pitch, int)
            or isinstance(pitch, bool)
            or not 0 <= pitch <= 127
        ):
            raise ValueError(f"Note event {index} pitch must be a MIDI integer.")
        if not isinstance(start, Real) or isinstance(start, bool) or not math.isfinite(start):
            raise ValueError(f"Note event {index} start must be finite.")
        start = float(start)
        if end is not None:
            if not isinstance(end, Real) or isinstance(end, bool) or not math.isfinite(end):
                raise ValueError(f"Note event {index} end must be finite.")
            duration = float(end) - start
        elif (
            not isinstance(duration, Real)
            or isinstance(duration, bool)
            or not math.isfinite(duration)
        ):
            raise ValueError(f"Note event {index} duration must be finite.")
        else:
            duration = float(duration)
        if start < 0 or duration <= 0:
            raise ValueError(f"Note event {index} must have positive timing.")
        duration = min(duration, 2.0)

        strength = strengths[index]
        if duration < min_duration or strength < velocity_threshold:
            continue
        normalized = dict(event)
        normalized.update(
            {
                "_source_index": index,
                "start": start,
                "duration": duration,
                "velocity": float(event.get("velocity", 1.0)),
            }
        )
        events.append(normalized)

    events = cluster_onsets(events, 0.040)
    events.sort(key=lambda event: (event["start"], event["pitch"]))
    by_pitch: dict[int, list[dict[str, Any]]] = {}
    for event in events:
        by_pitch.setdefault(event["pitch"], []).append(event)
    bridged: list[dict[str, Any]] = []
    for pitch_group in by_pitch.values():
        pitch_group.sort(key=lambda event: event["start"])
        index = 0
        while index < len(pitch_group):
            current = dict(pitch_group[index])
            current_end = current["start"] + current["duration"]
            while index + 1 < len(pitch_group):
                nxt = pitch_group[index + 1]
                gap = nxt["start"] - current_end
                if 0 <= gap <= 0.070:
                    current_end = max(current_end, nxt["start"] + nxt["duration"])
                    current["duration"] = round(current_end - current["start"], 6)
                    current["velocity"] = max(current["velocity"], nxt["velocity"])
                    index += 1
                else:
                    break
            bridged.append(current)
            index += 1
    events = sorted(bridged, key=lambda event: (event["start"], -event["velocity"]))
    return events


def _choose_voice(
    candidates: list[dict[str, Any]],
    previous_pitch: int | None,
    pitch_jump_penalty: float,
    current_event: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if previous_pitch is None:
        return max(
            candidates,
            key=lambda event: (
                1.2 * _velocity_strength(event.get("velocity", 1.0), 0)
                + 0.4 * math.log1p(float(event.get("duration", 0.0)))
                - 0.35
                * (
                    (event["pitch"] - 65.0)
                    / 14.0
                ) ** 2
            ),
        )

    closer_candidates = [
        event for event in candidates
        if abs(event["pitch"] - previous_pitch) <= 12
    ]
    if closer_candidates:
        candidates = closer_candidates
    else:
        held = dict(candidates[0])
        held["pitch"] = previous_pitch
        return held

    def score(event: dict[str, Any]) -> float:
        distance = abs(event["pitch"] - previous_pitch)
        if distance == 0:
            distance_penalty = -0.3
        elif distance <= 2:
            distance_penalty = -0.1
        elif distance <= 7:
            distance_penalty = 0.08 * (distance - 2)
        elif distance <= 12:
            distance_penalty = 0.5 + 0.15 * (distance - 7)
        else:
            distance_penalty = 1.5 + 0.3 * ((distance - 12) ** 2)
        normalized_velocity = _velocity_strength(event.get("velocity", 1.0), 0)
        tessitura_distance = (event["pitch"] - 65.0) / 14.0
        tessitura_penalty = 0.35 * (tessitura_distance ** 2)
        duration_bonus = 0.4 * math.log1p(float(event.get("duration", 0.0)))
        inertia = 0.0
        if (
            current_event is not None
            and event["_source_index"] == current_event["_source_index"]
            and distance <= 7
        ):
            inertia = 1.6
        if normalized_velocity < 0.15:
            return -100.0
        return (
            1.2 * normalized_velocity
            + duration_bonus
            - 0.8 * distance_penalty
            - tessitura_penalty
            + inertia
        )

    return max(candidates, key=score)


def _append_segment(
    output: list[dict[str, Any]],
    source: dict[str, Any],
    start: float,
    end: float,
) -> None:
    if output and (
        output[-1]["_source_index"] == source["_source_index"]
        and float(output[-1].get("duration", 0.0)) < 2.0
        and abs(output[-1]["start"] + output[-1]["duration"] - start) < 1e-6
    ):
        output[-1]["duration"] = round(end - output[-1]["start"], 6)
        return
    segment = dict(source)
    segment["start"] = round(start, 6)
    segment["duration"] = round(end - start, 6)
    source_id = source.get("id", source["_source_index"])
    segment["id"] = f"{source_id}@{start:.6f}"
    output.append(segment)


def _clean_lead_outline(notes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove isolated register splatter and merge repeated contour fragments."""
    cleaned: list[dict[str, Any]] = []
    for note in notes:
        duration = float(note["duration"])
        if duration > 2.0:
            continue
        cleaned.append(dict(note))
    for index in range(1, len(cleaned)):
        previous_pitch = cleaned[index - 1]["pitch"]
        current_pitch = cleaned[index]["pitch"]
        if abs(current_pitch - previous_pitch) > 12:
            cleaned[index]["pitch"] = previous_pitch

    merged: list[dict[str, Any]] = []
    for note in cleaned:
        if (
            merged
            and merged[-1]["pitch"] == note["pitch"]
            and abs(
                merged[-1]["start"] + merged[-1]["duration"] - note["start"]
            ) <= 0.12
        ):
            merged[-1]["duration"] = round(
                note["start"] + note["duration"] - merged[-1]["start"],
                6,
            )
            merged[-1]["velocity"] = max(
                merged[-1]["velocity"],
                note["velocity"],
            )
        else:
            merged.append(note)
    return merged


def extract_monophonic_skyline(
    note_events: Sequence[Mapping[str, Any]],
    min_duration: float = 0.060,
    pitch_jump_penalty: float = 5,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract non-overlapping lead and secondary-harmony lines.

    The highest active note is the default lead. When it leaps by more than an
    octave from the previous lead and a note remains within four semitones, the
    closer-contour note is preferred instead.
    """
    if not isinstance(note_events, Sequence) or isinstance(note_events, (str, bytes)):
        raise TypeError("note_events must be a sequence of event dictionaries.")
    if (
        not isinstance(min_duration, Real)
        or isinstance(min_duration, bool)
        or not math.isfinite(min_duration)
        or min_duration <= 0
    ):
        raise ValueError("min_duration must be positive.")
    if (
        not isinstance(pitch_jump_penalty, Real)
        or isinstance(pitch_jump_penalty, bool)
        or not math.isfinite(pitch_jump_penalty)
        or pitch_jump_penalty < 0
    ):
        raise ValueError("pitch_jump_penalty must be nonnegative.")

    events = _normalize_events(note_events, float(min_duration))
    if not events:
        return [], []

    boundaries = sorted(
        {
            point
            for event in events
            for point in (event["start"], event["start"] + event["duration"])
        }
    )
    lead: list[dict[str, Any]] = []
    harmony: list[dict[str, Any]] = []
    previous_lead_pitch = None
    previous_harmony_pitch = None
    previous_lead_event = None
    previous_harmony_event = None

    for start, end in zip(boundaries, boundaries[1:]):
        if end <= start:
            continue
        midpoint = (start + end) / 2
        active = [
            event for event in events
            if event["start"] < midpoint < event["start"] + event["duration"]
        ]
        if not active:
            continue

        segment_duration = end - start
        lead_event = previous_lead_event
        if (
            lead_event is not None
            and not any(
                event["_source_index"] == lead_event["_source_index"]
                for event in active
            )
        ):
            lead_event = None
        if lead_event is None or segment_duration >= min_duration:
            lead_event = _choose_voice(
                active,
                previous_lead_pitch,
                float(pitch_jump_penalty),
                previous_lead_event,
            )
        _append_segment(lead, lead_event, start, end)
        previous_lead_pitch = lead_event["pitch"]
        previous_lead_event = lead_event

        secondary = [
            event for event in active
            if event["pitch"] != lead_event["pitch"]
        ]
        if secondary:
            harmony_event = previous_harmony_event
            if (
                harmony_event is not None
                and not any(
                    event["_source_index"] == harmony_event["_source_index"]
                    for event in secondary
                )
            ):
                harmony_event = None
            if (
                harmony_event is None
                or segment_duration >= min_duration
            ):
                harmony_event = _choose_voice(
                    secondary,
                    previous_harmony_pitch,
                    float(pitch_jump_penalty),
                    previous_harmony_event,
                )
            _append_segment(harmony, harmony_event, start, end)
            previous_harmony_pitch = harmony_event["pitch"]
            previous_harmony_event = harmony_event
        else:
            previous_harmony_pitch = None
            previous_harmony_event = None

    cleaned_lead = _clean_lead_outline(
        [
            {key: value for key, value in event.items() if key != "_source_index"}
            for event in lead
            if event["duration"] >= min_duration
        ]
    )
    return (
        cleaned_lead,
        [
            {key: value for key, value in event.items() if key != "_source_index"}
            for event in harmony
            if event["duration"] >= min_duration
        ],
    )
