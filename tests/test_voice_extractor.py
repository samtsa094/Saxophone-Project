import unittest

from utils.voice_extractor import (
    _clean_lead_outline,
    cluster_onsets,
    extract_monophonic_skyline,
)


def event(pitch: int, start: float, duration: float, velocity: float = 0.8) -> dict:
    return {
        "pitch": pitch,
        "start": start,
        "duration": duration,
        "velocity": velocity,
    }


class VoiceExtractorTests(unittest.TestCase):
    def test_skyline_selects_the_highest_note_and_returns_harmony(self) -> None:
        lead, harmony = extract_monophonic_skyline(
            [
                event(60, 0.0, 0.5),
                event(64, 0.0, 0.5),
            ]
        )

        self.assertEqual([note["pitch"] for note in lead], [64])
        self.assertEqual([note["pitch"] for note in harmony], [60])
        self.assertLessEqual(
            lead[0]["start"] + lead[0]["duration"],
            harmony[0]["start"] + harmony[0]["duration"],
        )

    def test_contour_check_avoids_a_large_octave_jump(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(50, 0.0, 0.2),
                event(76, 0.2, 0.3),
                event(54, 0.2, 0.3),
            ]
        )

        self.assertEqual([note["pitch"] for note in lead], [50, 54])

    def test_discards_ghost_notes_by_duration_and_dynamic_level(self) -> None:
        lead, harmony = extract_monophonic_skyline(
            [
                event(60, 0.0, 0.5),
                event(67, 0.0, 0.05),
                event(64, 0.0, 0.5, velocity=0.001),
            ]
        )

        self.assertEqual([note["pitch"] for note in lead], [60])
        self.assertEqual(harmony, [])

    def test_bridges_same_pitch_notes_across_micro_gaps(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(64, 0.0, 0.5),
                event(64, 0.54, 0.4),
            ]
        )

        self.assertEqual(len(lead), 1)
        self.assertEqual(lead[0]["pitch"], 64)
        self.assertAlmostEqual(lead[0]["duration"], 0.94)

    def test_clusters_nearly_simultaneous_onsets(self) -> None:
        clustered = cluster_onsets(
            [
                event(60, 0.000, 0.2),
                event(64, 0.025, 0.2),
                event(67, 0.040, 0.2),
                event(72, 1.000, 0.2),
            ]
        )

        self.assertAlmostEqual(clustered[0]["start"], 0.000)
        self.assertAlmostEqual(clustered[1]["start"], 0.000)
        self.assertAlmostEqual(clustered[2]["start"], 0.000)
        self.assertAlmostEqual(clustered[3]["start"], 1.000)

    def test_stays_with_active_contour_instead_of_one_slice_overtone(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(64, 0.0, 0.5),
                event(65, 0.1, 0.02),
                event(67, 0.1, 0.5),
            ]
        )

        pitches = [note["pitch"] for note in lead]
        self.assertIn(64, pitches)
        self.assertLess(pitches.count(67), 2)

    def test_lead_cleaner_prevents_adjacent_octave_splatter(self) -> None:
        cleaned = _clean_lead_outline(
            [
                {"pitch": 76, "start": 0.0, "duration": 0.5, "velocity": 0.8},
                {"pitch": 81, "start": 0.5, "duration": 0.5, "velocity": 0.8},
                {"pitch": 61, "start": 1.0, "duration": 0.5, "velocity": 0.8},
                {"pitch": 59, "start": 1.5, "duration": 0.5, "velocity": 0.8},
            ]
        )
        jumps = [
            abs(right["pitch"] - left["pitch"])
            for left, right in zip(cleaned, cleaned[1:])
        ]
        self.assertTrue(all(jump <= 12 for jump in jumps))

    def test_lead_cleaner_removes_abnormally_long_segments(self) -> None:
        cleaned = _clean_lead_outline(
            [
                {"pitch": 81, "start": 1.729, "duration": 7.875, "velocity": 0.8},
                {"pitch": 81, "start": 9.604, "duration": 0.384, "velocity": 0.8},
            ]
        )
        self.assertEqual(
            [note["pitch"] for note in cleaned],
            [81],
        )

    def test_extractor_clamps_raw_event_duration_before_voice_slicing(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(81, 1.729, 7.875),
                event(69, 9.604, 0.384),
            ]
        )

        self.assertTrue(all(note["duration"] <= 2.0 for note in lead))

    def test_lead_outline_suppresses_isolated_register_splatter(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(69, 0.0, 0.5),
                event(100, 0.5, 0.5),
                event(70, 1.0, 0.5),
            ]
        )

        self.assertTrue(all(abs(note["pitch"] - 69) <= 12 for note in lead))

    def test_viterbi_prefers_continuous_tessitura_over_bass_and_overtone(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(40, 0.0, 2.0, velocity=0.3),
                event(65, 0.0, 0.8, velocity=0.9),
                event(67, 0.8, 0.8, velocity=0.85),
                event(90, 0.0, 0.2, velocity=0.9),
            ]
        )

        pitches = [note["pitch"] for note in lead]
        self.assertIn(65, pitches)
        self.assertNotIn(40, pitches)
        self.assertNotIn(90, pitches)

    def test_global_path_keeps_contour_when_slicing_would_follow_an_overtone(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(64, 0.0, 0.9, velocity=0.8),
                event(65, 0.3, 0.3, velocity=0.95),
                event(67, 0.6, 0.6, velocity=0.85),
                event(88, 0.3, 0.05, velocity=1.0),
            ]
        )

        pitches = [note["pitch"] for note in lead]
        self.assertIn(64, pitches)
        self.assertIn(67, pitches)
        self.assertNotIn(88, pitches)

    def test_bridges_rearticulated_same_pitch_across_a_longer_breath_gap(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(64, 0.0, 0.5),
                event(64, 0.62, 0.4),
            ]
        )

        self.assertEqual(len(lead), 1)
        self.assertEqual(lead[0]["pitch"], 64)
        self.assertAlmostEqual(lead[0]["duration"], 1.02)

    def test_runaway_duration_is_not_preserved_as_a_lead_tie_chain(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(69, 0.0, 12.0),
                event(71, 12.0, 0.5),
            ]
        )

        self.assertTrue(all(note["duration"] <= 2.0 for note in lead))

    def test_viterbi_recovers_melody_after_bass_intro(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(48, 0.0, 2.0, velocity=0.6),
                event(67, 0.5, 0.4, velocity=0.9),
                event(69, 1.0, 0.4, velocity=0.9),
                event(71, 1.5, 0.4, velocity=0.9),
                event(72, 2.0, 0.5, velocity=0.9),
            ]
        )

        self.assertEqual([note["pitch"] for note in lead], [67, 69, 71, 72])

    def test_brief_bass_note_between_melody_notes_does_not_hijack_lead(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(69, 1.0, 0.38, velocity=0.75),
                event(69, 1.4, 0.36, velocity=0.72),
                event(48, 1.78, 0.21, velocity=0.78),
                event(48, 1.99, 0.47, velocity=0.61),
                event(69, 2.0, 0.19, velocity=0.62),
                event(69, 2.6, 0.39, velocity=0.64),
            ]
        )

        self.assertEqual([note["pitch"] for note in lead], [69, 69, 69, 69])
        self.assertAlmostEqual(lead[2]["start"], 1.99, places=2)

    def test_tracks_fast_high_register_melody_above_accompaniment(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(40, 0.0, 0.5, 0.75),
                event(64, 0.0, 0.5, 0.70),
                event(76, 0.0, 0.12, 0.80),
                event(80, 0.125, 0.12, 0.78),
                event(83, 0.25, 0.12, 0.78),
                event(88, 0.375, 0.12, 0.76),
                event(92, 0.50, 0.12, 0.76),
                event(95, 0.625, 0.12, 0.76),
                event(96, 0.75, 0.12, 0.78),
            ]
        )

        self.assertEqual(
            [note["pitch"] for note in lead],
            [76, 80, 83, 88, 92, 95, 96],
        )

    def test_rush_e_fast_leaps_not_trapped_by_louder_accompaniment(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(52, 0.0, 0.5, 0.85),
                event(64, 0.0, 0.5, 0.85),
                event(71, 0.0, 0.08, 0.72),
                event(84, 0.09, 0.08, 0.68),
                event(83, 0.18, 0.08, 0.68),
                event(81, 0.27, 0.08, 0.68),
                event(76, 0.36, 0.08, 0.68),
                event(75, 0.45, 0.08, 0.68),
                event(52, 0.5, 0.5, 0.85),
                event(64, 0.5, 0.5, 0.85),
                event(88, 0.54, 0.08, 0.65),
                event(75, 0.63, 0.08, 0.68),
                event(76, 0.72, 0.08, 0.68),
                event(88, 0.81, 0.08, 0.65),
            ]
        )

        self.assertEqual(
            [note["pitch"] for note in lead],
            [71, 84, 83, 81, 76, 75, 88, 75, 76, 88],
        )

    def test_jingle_bells_repeated_notes_are_not_merged_together(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(48, 0.0, 1.8, 0.4),
                event(60, 0.0, 1.8, 0.4),
                event(64, 0.0, 0.48, 0.7),
                event(64, 0.5, 0.48, 0.72),
                event(64, 1.0, 0.80, 0.8),
                event(64, 2.0, 0.38, 0.7),
                event(64, 2.5, 0.38, 0.72),
                event(64, 3.0, 0.80, 0.8),
            ]
        )

        self.assertEqual(
            [note["pitch"] for note in lead],
            [64, 64, 64, 64, 64, 64],
        )

    def test_top_chord_melody_beats_sustained_inner_accompaniment(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(60, 0.0, 0.5, 0.8),
                event(64, 0.0, 0.5, 0.8),
                event(67, 0.0, 0.5, 0.8),
                event(72, 0.0, 0.5, 0.85),
                event(60, 0.5, 0.5, 0.8),
                event(64, 0.5, 0.5, 0.8),
                event(67, 0.5, 0.5, 0.8),
                event(74, 0.5, 0.5, 0.85),
                event(60, 1.0, 0.5, 0.8),
                event(64, 1.0, 0.5, 0.8),
                event(67, 1.0, 0.5, 0.8),
                event(76, 1.0, 0.5, 0.85),
            ]
        )

        self.assertEqual([note["pitch"] for note in lead], [72, 74, 76])

    def test_breath_gaps_do_not_drop_into_stale_accompaniment_chords(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(53, 0.0, 2.0, 0.5),
                event(57, 0.0, 2.0, 0.5),
                event(60, 0.0, 2.0, 0.5),
                event(60, 0.0, 0.32, 0.85),
                event(60, 0.38, 0.32, 0.85),
                event(62, 0.76, 0.45, 0.9),
                event(60, 1.25, 0.45, 0.9),
                event(65, 1.75, 0.45, 0.9),
                event(64, 2.25, 1.2, 0.9),
            ]
        )

        self.assertEqual([note["pitch"] for note in lead], [60, 62, 60, 65, 64])

    def test_filters_weak_harmonic_overtone_ghosts(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(72, 0.0, 0.45, velocity=0.9),
                event(91, 0.01, 0.35, velocity=0.35),
                event(74, 0.5, 0.45, velocity=0.9),
                event(93, 0.5, 0.38, velocity=0.4),
            ]
        )

        self.assertEqual([note["pitch"] for note in lead], [72, 74])

    def test_preserves_legitimate_phrase_leap_across_rest(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(60, 0.0, 0.5, 0.8),
                event(62, 0.5, 0.5, 0.8),
                event(64, 1.0, 0.5, 0.8),
                event(79, 2.0, 0.5, 0.9),
                event(81, 2.5, 0.5, 0.9),
                event(79, 3.0, 0.5, 0.9),
            ]
        )

        self.assertEqual(
            [note["pitch"] for note in lead],
            [60, 62, 64, 79, 81, 79],
        )

    def test_suppresses_repeating_low_ostinato_during_melody_gaps(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(48, 0.0, 0.3, velocity=0.9),
                event(52, 0.35, 0.3, velocity=0.9),
                event(48, 0.7, 0.3, velocity=0.9),
                event(52, 1.05, 0.3, velocity=0.9),
                event(48, 1.4, 0.3, velocity=0.9),
                event(52, 1.75, 0.3, velocity=0.9),
                event(72, 0.0, 0.45, velocity=0.85),
                event(74, 0.7, 0.45, velocity=0.85),
                event(76, 1.4, 0.45, velocity=0.85),
            ],
            bpm=120.0,
        )

        self.assertEqual([note["pitch"] for note in lead], [72, 74, 76])

    def test_bpm_scales_onset_clustering_for_fast_tempo_runs(self) -> None:
        lead, _harmony = extract_monophonic_skyline(
            [
                event(64, 0.0, 0.07, velocity=0.85),
                event(67, 0.075, 0.07, velocity=0.85),
                event(71, 0.15, 0.07, velocity=0.85),
                event(76, 0.225, 0.15, velocity=0.88),
            ],
            bpm=180.0,
        )

        self.assertEqual([note["pitch"] for note in lead], [64, 67, 71, 76])


if __name__ == "__main__":
    unittest.main()
