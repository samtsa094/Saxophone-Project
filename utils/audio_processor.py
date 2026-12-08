"""Audio transcription adapter with an explicit offline demo fallback."""

import logging
import math
import os
from collections.abc import Mapping
from statistics import median
from typing import Any


LOGGER = logging.getLogger(__name__)
MIDI_EXTENSIONS = {".mid", ".midi"}
MAJOR_PROFILE = (
    6.35, 2.23, 3.48, 2.33, 4.38, 4.09,
    2.52, 5.19, 2.39, 3.66, 2.29, 2.88,
)
MINOR_PROFILE = (
    6.33, 2.68, 3.52, 5.38, 2.60, 3.53,
    2.54, 4.75, 3.98, 2.69, 3.34, 3.17,
)
MAJOR_KEY_NAMES = {
    0: "C",
    1: "Db",
    2: "D",
    3: "Eb",
    4: "E",
    5: "F",
    6: "F#",
    7: "G",
    8: "Ab",
    9: "A",
    10: "Bb",
    11: "B",
}
DEMO_EVENTS = [
    {"pitch": 60, "start": 0.0, "duration": 0.5, "velocity": 0.8},
    {"pitch": 62, "start": 0.5, "duration": 0.5, "velocity": 0.8},
    {"pitch": 64, "start": 1.0, "duration": 0.5, "velocity": 0.8},
    {"pitch": 67, "start": 1.5, "duration": 0.75, "velocity": 0.8},
    {"pitch": 69, "start": 2.25, "duration": 0.5, "velocity": 0.8},
    {"pitch": 67, "start": 2.75, "duration": 0.5, "velocity": 0.8},
    {"pitch": 64, "start": 3.25, "duration": 0.5, "velocity": 0.8},
    {"pitch": 60, "start": 3.75, "duration": 1.0, "velocity": 0.8},
]


def estimate_key_signature(note_events: list[dict[str, Any]]) -> str | None:
    """Estimate a major-key signature from pitch classes when evidence permits."""
    if len(note_events) < 4:
        return None

    pitch_classes = [0.0] * 12
    for event in note_events:
        pitch_classes[event["pitch"] % 12] += max(
            0.01,
            float(event.get("duration", 1.0))
            * float(event.get("velocity", 1.0)),
        )
    if sum(value > 0 for value in pitch_classes) < 4:
        return None

    observed_mean = sum(pitch_classes) / 12
    observed = [value - observed_mean for value in pitch_classes]
    correlations: list[tuple[float, int]] = []
    best_relative_major = None

    for profile, is_minor in ((MAJOR_PROFILE, False), (MINOR_PROFILE, True)):
        for tonic in range(12):
            expected = [
                profile[(pitch_class - tonic) % 12]
                for pitch_class in range(12)
            ]
            expected_mean = sum(expected) / 12
            centered = [value - expected_mean for value in expected]
            numerator = sum(
                left * right for left, right in zip(observed, centered)
            )
            denominator = math.sqrt(
                sum(value * value for value in observed)
                * sum(value * value for value in centered)
            )
            correlation = numerator / denominator if denominator else 0.0
            relative_major = (tonic + 3) % 12 if is_minor else tonic
            correlations.append((correlation, relative_major))

    correlations.sort(reverse=True)
    best_correlation, best_relative_major = correlations[0]
    runner_up_correlation = max(
        correlation
        for correlation, tonic in correlations[1:]
        if tonic != best_relative_major
    )
    if (
        best_correlation < 0.45
        or best_correlation - runner_up_correlation < 0.08
    ):
        return None
    return MAJOR_KEY_NAMES[best_relative_major]


def _midi_to_note_events(midi_data: Any) -> list[dict[str, Any]]:
    return [
        {
            "pitch": int(note.pitch),
            "start": float(note.start),
            "duration": float(note.end - note.start),
            "velocity": float(note.velocity),
        }
        for instrument in midi_data.instruments
        for note in instrument.notes
    ]


def _read_midi_file(audio_path: str) -> list[dict[str, Any]]:
    import pretty_midi

    return _midi_to_note_events(pretty_midi.PrettyMIDI(audio_path))


def _filter_raw_audio_artifacts(
    note_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Drop ultra-faint noise and weak simultaneous harmonic overtones."""
    filtered: list[dict[str, Any]] = []
    for candidate in note_events:
        vel = float(candidate.get("velocity", 0.0))
        norm_vel = vel / 127.0 if vel > 1.0 else vel
        if norm_vel < 0.16:
            continue
        is_harmonic_ghost = False
        for other in note_events:
            if other is candidate:
                continue
            interval = candidate["pitch"] - other["pitch"]
            if interval not in (12, 19, 24):
                continue
            if abs(candidate["start"] - other["start"]) > 0.055:
                continue
            other_vel = float(other.get("velocity", 0.0))
            other_norm = other_vel / 127.0 if other_vel > 1.0 else other_vel
            if (
                other_norm > 0
                and norm_vel <= 0.38 * other_norm
                and norm_vel < 0.26
                and candidate["duration"] <= other["duration"] + 0.12
            ):
                is_harmonic_ghost = True
                break
        if not is_harmonic_ghost:
            filtered.append(candidate)
    return filtered


def _read_audio_file(
    audio_path: str,
    minimum_frequency: float,
    maximum_frequency: float,
    onset_threshold: float = 0.5,
    frame_threshold: float = 0.3,
    minimum_note_length: float = 127.7,
) -> list[dict[str, Any]]:
    import audioread
    import numpy as np
    import soundfile
    from basic_pitch.constants import AUDIO_SAMPLE_RATE, FFT_HOP
    from basic_pitch.inference import predict
    from basic_pitch.note_creation import MIDI_OFFSET, model_output_to_notes

    try:
        model_output, midi_data, _ = predict(
            audio_path,
            onset_threshold=onset_threshold,
            frame_threshold=frame_threshold,
            minimum_note_length=minimum_note_length,
            minimum_frequency=minimum_frequency,
            maximum_frequency=maximum_frequency,
        )
    except (audioread.exceptions.NoBackendError, soundfile.LibsndfileError) as error:
        raise ValueError(
            "Could not decode this audio file. Check that it is valid and "
            "uncorrupted. If it still fails, install FFmpeg or convert it to WAV."
        ) from error

    if (
        isinstance(model_output, Mapping)
        and "onset" in model_output
        and "note" in model_output
        and "contour" in model_output
    ):
        weighted_onsets = np.array(model_output["onset"], dtype=float, copy=True)
        bass_end = max(0, 55 - MIDI_OFFSET)
        mid_start = max(0, 64 - MIDI_OFFSET)
        high_start = max(0, 72 - MIDI_OFFSET)
        weighted_onsets[:, :bass_end] *= 0.90
        weighted_onsets[:, mid_start:high_start] = np.clip(
            weighted_onsets[:, mid_start:high_start] * 1.08, 0.0, 1.0
        )
        weighted_onsets[:, high_start:] = np.clip(
            weighted_onsets[:, high_start:] * 1.18, 0.0, 1.0
        )
        min_note_len_frames = int(
            np.round(minimum_note_length / 1000.0 * (AUDIO_SAMPLE_RATE / FFT_HOP))
        )
        midi_data, _ = model_output_to_notes(
            {
                "note": model_output["note"],
                "onset": weighted_onsets,
                "contour": model_output["contour"],
            },
            onset_thresh=onset_threshold,
            frame_thresh=frame_threshold,
            min_note_len=min_note_len_frames,
            min_freq=minimum_frequency,
            max_freq=maximum_frequency,
            melodia_trick=True,
        )

    return _filter_raw_audio_artifacts(_midi_to_note_events(midi_data))


def _cluster_onset_weights(
    note_events: list[dict[str, Any]], window: float = 0.045
) -> list[tuple[float, float]]:
    """Collapse simultaneous polyphonic attacks into (onset, weight) pairs."""
    pairs = sorted(
        (
            float(event["start"]),
            max(0.1, min(1.0, float(event.get("velocity", 1.0)) / 127.0 if float(event.get("velocity", 1.0)) > 1 else float(event.get("velocity", 1.0)))),
        )
        for event in note_events
    )
    if not pairs:
        return []
    clustered: list[tuple[float, float]] = [pairs[0]]
    for start, weight in pairs[1:]:
        anchor, anchor_weight = clustered[-1]
        if start - anchor <= window:
            clustered[-1] = (anchor, max(anchor_weight, weight))
        else:
            clustered.append((start, weight))
    return clustered


def _fold_bpm(raw_bpm: float) -> float:
    bpm = raw_bpm
    while bpm < 40:
        bpm *= 2
    while bpm > 240:
        bpm /= 2
    return round(bpm * 2.0) / 2.0


def _score_bpm_candidate(
    bpm: float, clustered_onsets: list[tuple[float, float]]
) -> float:
    beat_sec = 60.0 / bpm
    score = 0.0
    for onset, weight in clustered_onsets:
        beat_dist = abs(onset - round(onset / beat_sec) * beat_sec)
        score += weight * math.exp(-0.5 * (beat_dist / 0.035) ** 2)
    # Prefer standard musical tempos (65-175 BPM) over half/double-time multiples.
    if 65.0 <= bpm <= 175.0:
        score += 0.35 * len(clustered_onsets)
    elif bpm < 60.0 or bpm > 180.0:
        score -= 0.35 * len(clustered_onsets)
    return score


def estimate_bpm(
    note_events: list[dict[str, Any]], default_bpm: float = 120.0
) -> float:
    clustered = _cluster_onset_weights(note_events)
    if len(clustered) < 2:
        return default_bpm

    onsets = [start for start, _weight in clustered]
    all_intervals = [
        current - previous
        for previous, current in zip(onsets, onsets[1:])
        if current > previous
    ]
    if not all_intervals:
        return default_bpm

    intervals = [interval for interval in all_intervals if interval >= 0.12]
    if not intervals:
        intervals = all_intervals

    normalized_intervals = sorted(round(interval, 3) for interval in intervals)
    clusters: list[list[float]] = []
    for interval in normalized_intervals:
        matching = next(
            (
                cluster
                for cluster in clusters
                if abs(interval - median(cluster)) <= max(0.04, median(cluster) * 0.08)
            ),
            None,
        )
        if matching is None:
            clusters.append([interval])
        else:
            matching.append(interval)

    ranked_clusters = sorted(
        clusters,
        key=lambda cluster: (len(cluster), -median(cluster)),
        reverse=True,
    )
    candidates: set[float] = set()
    for cluster in ranked_clusters[:3]:
        base = _fold_bpm(60.0 / median(cluster))
        candidates.add(base)
        if base * 2.0 <= 180.0:
            candidates.add(round(base * 2.0 * 2.0) / 2.0)
        if base / 2.0 >= 60.0:
            candidates.add(round((base / 2.0) * 2.0) / 2.0)

    best_bpm = max(
        sorted(candidates),
        key=lambda candidate: _score_bpm_candidate(candidate, clustered),
    )
    return round(best_bpm, 1)


def transcribe_audio(
    audio_path: str,
    default_bpm: float = 120.0,
    enable_stem_separation: bool = False,
    minimum_frequency: float = 80.0,
    maximum_frequency: float = 3500.0,
    genre_style: str = "Classical",
    onset_threshold: float | None = None,
    frame_threshold: float | None = None,
    minimum_note_length: float | None = None,
    sensitivity: str = "balanced",
) -> tuple[list[dict[str, Any]], float, str, str | None]:
    """Return raw note events, estimated tempo, source, and an optional notice."""
    if not 0 < minimum_frequency < maximum_frequency:
        raise ValueError("Frequency bounds must satisfy 0 < minimum < maximum.")
    extension = os.path.splitext(audio_path)[1].lower()
    transcription_path = audio_path
    notices: list[str] = []
    if enable_stem_separation and extension not in MIDI_EXTENSIONS:
        from utils.stem_separator import isolate_melodic_stem

        transcription_path, method = isolate_melodic_stem(
            audio_path, os.path.dirname(audio_path) or os.getcwd()
        )
        notices.append(f"Audio pre-filtering used {method}; it is not full stem separation.")
    elif enable_stem_separation:
        notices.append("Stem isolation is not applied to MIDI uploads.")

    try:
        try:
            if extension in MIDI_EXTENSIONS:
                raw_events = _read_midi_file(audio_path)
            else:
                if genre_style == "Pop/Rock":
                    base_onset, base_frame, base_len = 0.42, 0.24, 70.0
                elif genre_style == "Studio":
                    base_onset, base_frame, base_len = 0.44, 0.25, 75.0
                else:
                    base_onset, base_frame, base_len = 0.45, 0.26, 75.0

                if sensitivity == "simple":
                    base_onset = min(0.75, round(base_onset + 0.05, 3))
                    base_frame = min(0.55, round(base_frame + 0.03, 3))
                    base_len = base_len + 20.0
                elif sensitivity == "dense":
                    base_onset = max(0.25, round(base_onset - 0.04, 3))
                    base_frame = max(0.18, round(base_frame - 0.02, 3))
                    base_len = max(60.0, base_len - 10.0)

                onset_threshold = onset_threshold if onset_threshold is not None else base_onset
                frame_threshold = frame_threshold if frame_threshold is not None else base_frame
                minimum_note_length = minimum_note_length if minimum_note_length is not None else base_len
                raw_events = _read_audio_file(
                    transcription_path,
                    minimum_frequency,
                    maximum_frequency,
                    onset_threshold,
                    frame_threshold,
                    minimum_note_length,
                )
        except ImportError as error:
            LOGGER.info("Optional transcription dependency unavailable: %s", error)
            return (
                [dict(event) for event in DEMO_EVENTS],
                default_bpm,
                "demo",
                " ".join(
                    [
                        "Transcription dependencies are unavailable; this is a demo score, not the uploaded audio.",
                        *notices,
                    ]
                ),
            )

        if not raw_events:
            raise ValueError("No note events were found in the uploaded audio.")

        notice = " ".join(notices) or None
        return raw_events, estimate_bpm(raw_events, default_bpm), "transcribed", notice
    finally:
        if transcription_path != audio_path and os.path.exists(transcription_path):
            os.remove(transcription_path)
