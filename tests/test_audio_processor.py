import unittest
from types import SimpleNamespace
from unittest.mock import patch

import audioread

from utils.audio_processor import (
    DEMO_EVENTS,
    _midi_to_note_events,
    _read_audio_file,
    estimate_bpm,
    estimate_key_signature,
    transcribe_audio,
)


class AudioProcessorTests(unittest.TestCase):
    def test_estimates_tempo_from_note_onsets(self) -> None:
        events = [
            {"start": 0.0},
            {"start": 0.5},
            {"start": 1.0},
        ]

        self.assertEqual(estimate_bpm(events), 120.0)

    def test_bpm_histogram_rejects_syncopated_outlier_clusters(self) -> None:
        events = [
            {"start": 0.0},
            {"start": 0.5},
            {"start": 1.0},
            {"start": 1.5},
            {"start": 2.0},
            {"start": 3.7},
        ]

        self.assertEqual(estimate_bpm(events), 120.0)

    def test_bpm_is_rounded_to_a_common_integer_or_half_value(self) -> None:
        events = [
            {"start": 0.0},
            {"start": 60 / 156.2},
            {"start": 120 / 156.2},
            {"start": 180 / 156.2},
        ]

        self.assertEqual(estimate_bpm(events), 156.0)

    def test_estimates_transposed_key_from_processed_notes(self) -> None:
        transposed_events = [
            {**event, "pitch": event["pitch"] + 9}
            for event in DEMO_EVENTS
        ]

        self.assertEqual(estimate_key_signature(DEMO_EVENTS), "C")
        self.assertEqual(estimate_key_signature(transposed_events), "A")
        self.assertIsNone(estimate_key_signature(DEMO_EVENTS[:3]))

    def test_missing_optional_engine_returns_an_explicit_demo_notice(self) -> None:
        with patch(
            "utils.audio_processor._read_audio_file",
            side_effect=ImportError("basic_pitch unavailable"),
        ):
            events, bpm, source, notice = transcribe_audio("track.wav")

        self.assertEqual(len(events), 8)
        self.assertEqual(bpm, 120.0)
        self.assertEqual(source, "demo")
        self.assertIn("not the uploaded audio", notice)

    def test_audio_transcription_uses_bandpass_output_and_frequency_bounds(self) -> None:
        with (
            patch(
                "utils.stem_separator.isolate_melodic_stem",
                return_value=("filtered.wav", "band-pass filter (150-3500 Hz)"),
            ) as isolate,
            patch(
                "utils.audio_processor._read_audio_file",
                return_value=DEMO_EVENTS,
            ) as read_audio,
        ):
            events, _bpm, source, notice = transcribe_audio(
                "track.wav",
                enable_stem_separation=True,
                minimum_frequency=90.0,
                maximum_frequency=3200.0,
            )

        isolate.assert_called_once()
        read_audio.assert_called_once_with(
            "filtered.wav",
            90.0,
            3200.0,
            0.45,
            0.26,
            75.0,
        )
        self.assertEqual(len(events), len(DEMO_EVENTS))
        self.assertEqual(source, "transcribed")
        self.assertIn("not full stem separation", notice)

    def test_midi_extension_is_read_as_midi_even_with_stem_filter_selected(self) -> None:
        with patch(
            "utils.audio_processor._read_midi_file",
            return_value=DEMO_EVENTS,
        ) as read_midi, patch(
            "utils.stem_separator.isolate_melodic_stem"
        ) as isolate:
            _events, _bpm, source, notice = transcribe_audio(
                "track.midi",
                enable_stem_separation=True,
            )

        read_midi.assert_called_once_with("track.midi")
        isolate.assert_not_called()
        self.assertEqual(source, "transcribed")
        self.assertIn("not applied to MIDI", notice)

    def test_undecodable_audio_has_a_clear_error(self) -> None:
        with patch(
            "basic_pitch.inference.predict",
            side_effect=audioread.exceptions.NoBackendError(),
        ):
            with self.assertRaisesRegex(ValueError, "Could not decode this audio file"):
                _read_audio_file("unreadable.mp3", 80.0, 3500.0)

    def test_midi_note_values_are_normalized_to_python_primitives(self) -> None:
        class MidiPitch:
            def __int__(self) -> int:
                return 64

        midi_data = SimpleNamespace(
            instruments=[
                SimpleNamespace(
                    notes=[
                        SimpleNamespace(
                            pitch=MidiPitch(),
                            start=0,
                            end=0.5,
                            velocity=100,
                        )
                    ]
                )
            ]
        )

        note_events = _midi_to_note_events(midi_data)

        self.assertEqual(
            note_events,
            [{"pitch": 64, "start": 0.0, "duration": 0.5, "velocity": 100.0}],
        )
        self.assertIs(type(note_events[0]["pitch"]), int)
        self.assertIs(type(note_events[0]["start"]), float)

    def test_bpm_clusters_polyphonic_chord_jitter_and_returns_clean_tempo(self) -> None:
        events = [
            {"start": 0.01, "velocity": 92},
            {"start": 0.02, "velocity": 36},
            {"start": 0.44, "velocity": 63},
            {"start": 0.50, "velocity": 89},
            {"start": 0.99, "velocity": 67},
            {"start": 1.00, "velocity": 99},
            {"start": 1.50, "velocity": 92},
            {"start": 1.52, "velocity": 40},
            {"start": 2.00, "velocity": 101},
            {"start": 2.50, "velocity": 82},
            {"start": 3.00, "velocity": 99},
            {"start": 3.51, "velocity": 96},
        ]

        self.assertEqual(estimate_bpm(events), 120.0)

    def test_genre_style_presets_apply_when_thresholds_are_unset(self) -> None:
        calls = []

        def fake_read(
            _path,
            _min_freq,
            _max_freq,
            onset,
            frame,
            min_len,
        ):
            calls.append((onset, frame, min_len))
            return DEMO_EVENTS

        with patch("utils.audio_processor._read_audio_file", side_effect=fake_read):
            transcribe_audio("track.wav", genre_style="Pop/Rock")
            transcribe_audio("track.wav", genre_style="Studio")
            transcribe_audio("track.wav", genre_style="Classical")

        self.assertEqual(
            calls,
            [
                (0.42, 0.24, 70.0),
                (0.44, 0.25, 75.0),
                (0.45, 0.26, 75.0),
            ],
        )

    def test_filters_faint_raw_overtones_without_dropping_valid_notes(self) -> None:
        from utils.audio_processor import _filter_raw_audio_artifacts

        raw = [
            {"pitch": 69, "start": 1.0, "duration": 0.4, "velocity": 95.0},
            {"pitch": 88, "start": 1.01, "duration": 0.2, "velocity": 32.0},
            {"pitch": 69, "start": 2.0, "duration": 0.16, "velocity": 78.0},
            {"pitch": 55, "start": 2.3, "duration": 0.15, "velocity": 18.0},
        ]

        filtered = _filter_raw_audio_artifacts(raw)

        self.assertEqual([note["pitch"] for note in filtered], [69, 69])

    def test_sensitivity_presets_scale_transcription_thresholds(self) -> None:
        calls = []

        def fake_read(_path, _min_freq, _max_freq, onset, frame, min_len):
            calls.append((round(onset, 3), round(frame, 3), round(min_len, 1)))
            return DEMO_EVENTS

        with patch("utils.audio_processor._read_audio_file", side_effect=fake_read):
            transcribe_audio("track.wav", genre_style="Classical", sensitivity="simple")
            transcribe_audio("track.wav", genre_style="Classical", sensitivity="balanced")
            transcribe_audio("track.wav", genre_style="Classical", sensitivity="dense")

        self.assertGreater(calls[0][0], calls[1][0])
        self.assertGreater(calls[1][0], calls[2][0])
        self.assertGreater(calls[0][2], calls[2][2])


if __name__ == "__main__":
    unittest.main()
