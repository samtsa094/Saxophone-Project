import os
import tempfile
import unittest

import numpy as np
import soundfile

from utils.stem_separator import isolate_melodic_stem


class StemSeparatorTests(unittest.TestCase):
    def test_fallback_writes_a_band_limited_wav(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            sample_rate = 8000
            time = np.arange(sample_rate // 4) / sample_rate
            audio_path = os.path.join(directory, "input.wav")
            soundfile.write(
                audio_path,
                np.sin(2 * np.pi * 100 * time) + np.sin(2 * np.pi * 500 * time),
                sample_rate,
            )

            output_path, method = isolate_melodic_stem(audio_path, directory)
            filtered, output_rate = soundfile.read(output_path)

            self.assertEqual(output_rate, sample_rate)
            self.assertTrue(os.path.exists(output_path))
            self.assertIn("band-pass filter", method)
            self.assertEqual(filtered.shape[0], sample_rate // 4)

    def test_stereo_center_focus_attenuates_hard_panned_accompaniment(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            sample_rate = 16000
            time = np.arange(sample_rate) / sample_rate
            centered_melody = 0.4 * np.sin(2 * np.pi * 660 * time)
            panned_guitar = 0.8 * np.sin(2 * np.pi * 220 * time)
            stereo = np.column_stack(
                [centered_melody + panned_guitar, centered_melody - panned_guitar]
            )
            audio_path = os.path.join(directory, "stereo.wav")
            soundfile.write(audio_path, stereo, sample_rate)

            output_path, method = isolate_melodic_stem(audio_path, directory)
            filtered, output_rate = soundfile.read(output_path)

            self.assertEqual(output_rate, sample_rate)
            self.assertTrue(os.path.exists(output_path))
            self.assertIn("center-focus", method)
            # Energy near 660 Hz should exceed the cancelled 220 Hz side component
            spectrum = np.abs(np.fft.rfft(filtered))
            freqs = np.fft.rfftfreq(len(filtered), 1.0 / sample_rate)
            melody_energy = spectrum[np.argmin(np.abs(freqs - 660))]
            side_energy = spectrum[np.argmin(np.abs(freqs - 220))]
            self.assertGreater(melody_energy, side_energy * 2.0)


if __name__ == "__main__":
    unittest.main()
