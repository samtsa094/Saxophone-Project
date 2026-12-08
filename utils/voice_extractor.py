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


def _filter_harmonic_overtones(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop weak simultaneous octave/twelfth harmonic ghosts of louder notes."""
    filtered: list[dict[str, Any]] = []
    for candidate in events:
        cand_vel = _velocity_strength(candidate.get("velocity", 1.0), 0)
        is_harmonic_ghost = False
        for other in events:
            if other is candidate:
                continue
            interval = candidate["pitch"] - other["pitch"]
            if interval not in (12, 19, 24):
                continue
            if abs(candidate["start"] - other["start"]) > 0.055:
                continue
            other_vel = _velocity_strength(other.get("velocity", 1.0), 0)
            if (
                other_vel > 0
                and cand_vel < 0.35
                and cand_vel <= 0.42 * other_vel
                and candidate["duration"] <= other["duration"] + 0.12
            ):
                is_harmonic_ghost = True
                break
        if not is_harmonic_ghost:
            filtered.append(candidate)
    return filtered


def _mark_ostinato_accompaniment(events: list[dict[str, Any]]) -> None:
    """Flag repeated low/mid pedal pitches that recur beneath active higher notes."""
    by_pitch: dict[int, list[dict[str, Any]]] = {}
    for event in events:
        if event["pitch"] < 64:
            by_pitch.setdefault(event["pitch"], []).append(event)

    for pitch, group in by_pitch.items():
        if len(group) < 3:
            continue
        covered_count = 0
        for item in group:
            item_end = item["start"] + item["duration"]
            has_higher_melody = any(
                other is not item
                and other["pitch"] >= pitch + 4
                and other["start"] < item_end
                and (other["start"] + other["duration"]) > item["start"]
                for other in events
            )
            if has_higher_melody:
                covered_count += 1
        if covered_count >= max(2, len(group) // 2):
            for item in group:
                item["_is_ostinato"] = True


def _assign_local_register_anchors(events: list[dict[str, Any]]) -> None:
    """Estimate a smoothed local melodic register anchor around each event."""
    if not events:
        return
    for event in events:
        center = event["start"]
        nearby_pitches = sorted(
            other["pitch"]
            for other in events
            if abs(other["start"] - center) <= 2.0
            and other["pitch"] >= 52
            and _velocity_strength(other.get("velocity", 1.0), 0) >= 0.40
        )
        if not nearby_pitches:
            continue
        # Bias slightly toward the upper half of local pitches (melodic skyline).
        anchor_index = min(len(nearby_pitches) - 1, int(len(nearby_pitches) * 0.68))
        event["_local_anchor"] = float(nearby_pitches[anchor_index])


def _normalize_events(
    note_events: Sequence[Mapping[str, Any]],
    min_duration: float,
    bpm: float = 120.0,
) -> list[dict[str, Any]]:
    beat_scale = max(0.60, min(1.35, 120.0 / float(bpm))) if bpm > 0 else 1.0
    cluster_window = round(0.040 * beat_scale, 4)
    substantial_min_dur = max(0.080, min(0.17, 0.14 * beat_scale))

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

    events = cluster_onsets(events, cluster_window)
    events = _filter_harmonic_overtones(events)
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
            was_bridged = False
            while index + 1 < len(pitch_group):
                nxt = pitch_group[index + 1]
                gap = nxt["start"] - current_end
                combined_duration = max(current_end, nxt["start"] + nxt["duration"]) - current["start"]
                both_substantial = (
                    current["duration"] >= substantial_min_dur
                    and nxt["duration"] >= substantial_min_dur
                    and _velocity_strength(current["velocity"], 0) >= 0.35
                    and _velocity_strength(nxt["velocity"], 0) >= 0.35
                )
                is_micro_dropout = (0.025 < gap <= 0.055) or (0 <= gap <= 0.055 and not both_substantial)
                if not was_bridged and is_micro_dropout and combined_duration <= 2.0:
                    current_end = max(current_end, nxt["start"] + nxt["duration"])
                    current["duration"] = round(current_end - current["start"], 6)
                    current["velocity"] = max(current["velocity"], nxt["velocity"])
                    was_bridged = True
                    index += 1
                else:
                    break
            bridged.append(current)
            index += 1
    events = sorted(bridged, key=lambda event: (event["start"], -event["velocity"]))
    _mark_ostinato_accompaniment(events)
    _assign_local_register_anchors(events)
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


def _clean_lead_outline(
    notes: list[dict[str, Any]], substantial_min_dur: float = 0.14
) -> list[dict[str, Any]]:
    """Remove abnormal sustains, isolated splatter, and merge repeated fragments."""
    cleaned: list[dict[str, Any]] = []
    for note in notes:
        duration = float(note["duration"])
        if duration > 2.0:
            continue
        cleaned.append(dict(note))

    # Drop isolated extreme single-note register spikes (jumps > 17 st away and back).
    if len(cleaned) >= 3:
        despiked: list[dict[str, Any]] = [cleaned[0]]
        for index in range(1, len(cleaned) - 1):
            prev_pitch = despiked[-1]["pitch"]
            curr_pitch = cleaned[index]["pitch"]
            next_pitch = cleaned[index + 1]["pitch"]
            if (
                abs(curr_pitch - prev_pitch) > 17
                and abs(next_pitch - curr_pitch) > 17
                and abs(next_pitch - prev_pitch) <= 12
            ):
                continue
            despiked.append(cleaned[index])
        despiked.append(cleaned[-1])
        cleaned = despiked

    # Fold contiguous downward octave drops (< -12 st) or extreme upward spikes
    # (> 16 st) into the local melodic register without suppressing medium-to-high
    # upward melodic leaps or legitimate phrase transitions across rests.
    index = 1
    while index < len(cleaned):
        previous = cleaned[index - 1]
        current = cleaned[index]
        gap = current["start"] - (previous["start"] + previous["duration"])
        jump = current["pitch"] - previous["pitch"]
        should_fold = jump < -12 or jump > 16
        if gap < 0.25 and should_fold and 55 <= previous["pitch"] <= 84:
            candidate_shifts = sorted(
                (-36, -24, -12, 12, 24, 36),
                key=lambda shift: (abs(shift), abs(current["pitch"] + shift - previous["pitch"])),
            )
            chosen_shift = next(
                (
                    shift
                    for shift in candidate_shifts
                    if abs(current["pitch"] + shift - previous["pitch"]) <= 12
                    and 55 <= current["pitch"] + shift <= 84
                ),
                None,
            )
            if chosen_shift is not None:
                run_end = index
                while run_end + 1 < len(cleaned):
                    run_gap = cleaned[run_end + 1]["start"] - (
                        cleaned[run_end]["start"] + cleaned[run_end]["duration"]
                    )
                    run_step = abs(cleaned[run_end + 1]["pitch"] - cleaned[run_end]["pitch"])
                    if run_gap < 0.25 and run_step <= 12:
                        run_end += 1
                    else:
                        break
                all_in_range = all(
                    55 <= cleaned[pos]["pitch"] + chosen_shift <= 84
                    for pos in range(index, run_end + 1)
                )
                if all_in_range:
                    for pos in range(index, run_end + 1):
                        cleaned[pos]["pitch"] += chosen_shift
        index += 1

    merged: list[dict[str, Any]] = []
    last_was_merged = False
    for index, note in enumerate(cleaned):
        if merged and merged[-1]["pitch"] == note["pitch"]:
            gap = note["start"] - (merged[-1]["start"] + merged[-1]["duration"])
            combined_duration = note["start"] + note["duration"] - merged[-1]["start"]
            both_substantial = (
                merged[-1]["duration"] >= substantial_min_dur
                and note["duration"] >= substantial_min_dur
                and _velocity_strength(merged[-1]["velocity"], 0) >= 0.35
                and _velocity_strength(note["velocity"], 0) >= 0.35
            )
            has_following_repeat = (
                index + 1 < len(cleaned)
                and cleaned[index + 1]["pitch"] == note["pitch"]
                and (cleaned[index + 1]["start"] - (note["start"] + note["duration"])) <= 0.25
            )
            has_preceding_repeat = (
                len(merged) >= 2
                and merged[-2]["pitch"] == note["pitch"]
                and (merged[-1]["start"] - (merged[-2]["start"] + merged[-2]["duration"])) <= 0.25
            )
            is_dropout_gap = (
                (0.025 < gap <= 0.055)
                or (0.055 < gap <= 0.15 and not has_following_repeat and not has_preceding_repeat)
                or (0 <= gap <= 0.15 and not both_substantial)
            )
            if not last_was_merged and is_dropout_gap and combined_duration <= 2.0:
                merged[-1]["duration"] = round(combined_duration, 6)
                merged[-1]["velocity"] = max(
                    merged[-1]["velocity"],
                    note["velocity"],
                )
                last_was_merged = True
                continue
        merged.append(note)
        last_was_merged = False
    return merged


def _emission_score(event: dict[str, Any]) -> float:
    """Score how likely an event is to be the lead melody at one time slice."""
    velocity = _velocity_strength(event.get("velocity", 1.0), 0)
    pitch = event["pitch"]
    duration = float(event.get("duration", 0.0))

    if pitch < 55:
        register_score = 0.040 * (55 - 65.0) - 0.03 * (55 - pitch) ** 2
    elif pitch > 90:
        register_score = 0.040 * (90 - 65.0) - 0.035 * (pitch - 90) ** 2
    else:
        register_score = 0.040 * (pitch - 65.0)

    velocity_score = 1.5 * velocity - (1.5 if velocity < 0.15 else 0.0)
    duration_score = 0.08 * min(duration, 0.5) - (0.08 if duration < 0.07 else 0.0)
    ostinato_penalty = -0.25 if event.get("_is_ostinato") else 0.0
    local_anchor = event.get("_local_anchor")
    anchor_penalty = (
        -min(0.15, 0.008 * abs(pitch - local_anchor))
        if isinstance(local_anchor, Real)
        else 0.0
    )
    return velocity_score + register_score + duration_score + ostinato_penalty + anchor_penalty


def _transition_score(
    current: dict[str, Any] | None,
    previous_event: dict[str, Any] | None,
    previous_pitch: int | None,
    previous_end: float | None,
    slice_start: float,
    slice_duration: float,
    jump_scale: float = 1.0,
) -> float:
    """Score melodic continuity and attack freshness between slices."""
    if current is None:
        if previous_event is not None and previous_end is not None:
            if abs(slice_start - previous_end) < 1e-6:
                return 0.0
        return -0.25

    if (
        previous_event is not None
        and current["_source_index"] == previous_event["_source_index"]
    ):
        return 0.25 * min(slice_duration, 0.3)

    age = max(0.0, slice_start - current["start"])
    still_sounding = (
        previous_event is not None
        and (previous_event["start"] + previous_event["duration"]) > slice_start + 1e-6
    )
    if age <= 0.025:
        freshness = 0.0 if (still_sounding and current["pitch"] < previous_event["pitch"]) else 0.32
    elif age <= 0.055:
        freshness = 0.32 if previous_pitch is None or current["pitch"] >= previous_pitch else 0.0
    else:
        freshness = -0.90 * min(1.0, age / 0.20)
    interruption_penalty = 0.0
    if (
        still_sounding
        and current["pitch"] < previous_event["pitch"]
        and _velocity_strength(current.get("velocity", 1.0), 0)
        <= _velocity_strength(previous_event.get("velocity", 1.0), 0) - 0.08
    ):
        interruption_penalty = -0.35

    if previous_pitch is None:
        return freshness + interruption_penalty

    distance = abs(current["pitch"] - previous_pitch)
    if distance == 0:
        contour = 0.08
    elif distance <= 2:
        contour = 0.15
    elif distance <= 5:
        contour = 0.02
    elif distance <= 8:
        contour = -0.05
    elif distance <= 12:
        contour = -0.12 - 0.02 * (distance - 8)
    elif distance <= 16:
        contour = (-0.22 - 0.04 * (distance - 12)) * jump_scale
    else:
        contour = (-0.90 - 0.18 * min(distance - 16, 12)) * jump_scale

    if previous_end is not None and (slice_start - previous_end) >= 0.25:
        contour *= 0.5

    return contour + freshness + interruption_penalty


def _viterbi_lead_path(
    timeline: list[tuple[float, float, list[dict[str, Any]]]],
    jump_scale: float,
    allow_rests: bool,
) -> list[dict[str, Any] | None]:
    """Run global Viterbi dynamic programming over timeline slices."""
    if not timeline:
        return []

    dp_states: list[list[dict[str, Any] | None]] = []
    dp_scores: list[list[float]] = []
    dp_back: list[list[int]] = []
    dp_last_pitch: list[list[int | None]] = []
    dp_last_end: list[list[float | None]] = []

    for index, (start, end, active) in enumerate(timeline):
        slice_duration = end - start
        time_weight = min(1.5, slice_duration / 0.25)
        ranked = sorted(active, key=_emission_score, reverse=True)[:8]
        candidates: list[dict[str, Any] | None] = list(ranked)
        if allow_rests:
            has_fresh_in_range = any(
                (start - event["start"] <= 0.06) and (50 <= event["pitch"] <= 98)
                for event in ranked
            )
            if not has_fresh_in_range or slice_duration <= 0.055:
                candidates.append(None)

        scores: list[float] = []
        backs: list[int] = []
        last_pitches: list[int | None] = []
        last_ends: list[float | None] = []

        for candidate in candidates:
            emission = (
                -0.15 * time_weight
                if candidate is None
                else _emission_score(candidate) * time_weight
            )
            if index == 0:
                trans = _transition_score(
                    candidate, None, None, None, start, slice_duration, jump_scale
                )
                scores.append(emission + trans)
                backs.append(-1)
                last_pitches.append(None if candidate is None else candidate["pitch"])
                last_ends.append(None if candidate is None else end)
                continue

            best_score = float("-inf")
            best_prev_idx = 0
            best_pitch = None if candidate is None else candidate["pitch"]
            best_end = None if candidate is None else end

            for prev_idx, prev_candidate in enumerate(dp_states[index - 1]):
                prev_pitch = dp_last_pitch[index - 1][prev_idx]
                prev_end = dp_last_end[index - 1][prev_idx]
                rest_penalty = 0.0
                if (
                    candidate is None
                    and prev_candidate is not None
                    and any(
                        event["_source_index"] == prev_candidate["_source_index"]
                        for event in ranked
                    )
                ):
                    rest_penalty = -0.9
                total = (
                    dp_scores[index - 1][prev_idx]
                    + emission
                    + rest_penalty
                    + _transition_score(
                        candidate,
                        prev_candidate,
                        prev_pitch,
                        prev_end,
                        start,
                        slice_duration,
                        jump_scale,
                    )
                )
                if total > best_score:
                    best_score = total
                    best_prev_idx = prev_idx
                    if candidate is None:
                        best_pitch = prev_pitch
                        best_end = prev_end

            scores.append(best_score)
            backs.append(best_prev_idx)
            last_pitches.append(best_pitch)
            last_ends.append(best_end)

        dp_states.append(candidates)
        dp_scores.append(scores)
        dp_back.append(backs)
        dp_last_pitch.append(last_pitches)
        dp_last_end.append(last_ends)

    best_final = max(range(len(dp_scores[-1])), key=lambda idx: dp_scores[-1][idx])
    path: list[dict[str, Any] | None] = [None] * len(timeline)
    cursor = best_final
    for index in range(len(timeline) - 1, -1, -1):
        path[index] = dp_states[index][cursor]
        cursor = dp_back[index][cursor]
    return path


def _optimize_lead_path(
    timeline: list[tuple[float, float, list[dict[str, Any]]]],
    pitch_jump_penalty: float = 5.0,
) -> list[dict[str, Any] | None]:
    """Choose a globally optimal lead melody path across timeline slices."""
    if not timeline:
        return []
    jump_scale = pitch_jump_penalty / 5.0
    path = _viterbi_lead_path(timeline, jump_scale, allow_rests=True)
    if all(item is None for item in path):
        path = _viterbi_lead_path(timeline, jump_scale, allow_rests=False)
    return path


def extract_monophonic_skyline(
    note_events: Sequence[Mapping[str, Any]],
    min_duration: float = 0.060,
    pitch_jump_penalty: float = 5,
    bpm: float = 120.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract non-overlapping lead and secondary-harmony lines.

    Uses global Viterbi trajectory optimization across onset-clustered timeline
    slices to track the lead melody while suppressing bass bleed, sustained
    chord pads, ostinato accompaniment, and harmonic overtone ghosts.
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
    if (
        not isinstance(bpm, Real)
        or isinstance(bpm, bool)
        or not math.isfinite(bpm)
        or bpm <= 0
    ):
        raise ValueError("bpm must be positive.")

    beat_scale = max(0.60, min(1.35, 120.0 / float(bpm)))
    substantial_min_dur = max(0.080, min(0.17, 0.14 * beat_scale))
    events = _normalize_events(note_events, float(min_duration), float(bpm))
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
    previous_harmony_pitch = None
    previous_harmony_event = None
    timeline: list[tuple[float, float, list[dict[str, Any]]]] = []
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
        timeline.append((start, end, active))

    lead_path = _optimize_lead_path(timeline, float(pitch_jump_penalty))
    for (start, end, active), lead_event in zip(timeline, lead_path):
        if lead_event is None:
            if (
                previous_harmony_event is not None
                and any(
                    event["_source_index"] == previous_harmony_event["_source_index"]
                    for event in active
                )
            ):
                _append_segment(harmony, previous_harmony_event, start, end)
            else:
                previous_harmony_pitch = None
                previous_harmony_event = None
            continue
        segment_duration = end - start
        _append_segment(lead, lead_event, start, end)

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
            {
                key: value
                for key, value in event.items()
                if not key.startswith("_")
            }
            for event in lead
            if event["duration"] >= min_duration
        ],
        substantial_min_dur=substantial_min_dur,
    )
    return (
        cleaned_lead,
        [
            {
                key: value
                for key, value in event.items()
                if not key.startswith("_")
            }
            for event in harmony
            if event["duration"] >= min_duration
        ],
    )
