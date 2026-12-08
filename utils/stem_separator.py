"""Lightweight melodic-band pre-filtering for uploaded audio."""

import os
import importlib.util
import uuid


def isolate_melodic_stem(
    audio_path: str, output_dir: str
) -> tuple[str, str]:
    """Write a band-limited WAV and return its path and processing method.

    Demucs is an optional heavyweight dependency and is not required for local
    use. This fallback reduces low-frequency bass/drum energy and high cymbal
    noise; it does not perform true source separation.
    """
    if importlib.util.find_spec("demucs") is not None:
        try:
            import subprocess
            import sys

            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "demucs",
                    "--two-stems",
                    "vocals",
                    "-n",
                    "htdemucs",
                    "-o",
                    output_dir,
                    audio_path,
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            stem_name = os.path.splitext(os.path.basename(audio_path))[0]
            candidate = os.path.join(output_dir, "htdemucs", stem_name, "vocals.wav")
            if os.path.isfile(candidate):
                return candidate, "Demucs htdemucs vocals stem"
        except (subprocess.SubprocessError, OSError):
            pass

    import librosa
    import numpy as np
    import soundfile
    from scipy.signal import butter, sosfilt, sosfiltfilt

    audio, sample_rate = librosa.load(audio_path, sr=None, mono=False)
    high_cutoff = min(3500.0, sample_rate * 0.49)
    if high_cutoff <= 150:
        raise ValueError("Audio sample rate is too low for melodic filtering.")

    used_center_focus = False
    if audio.ndim == 2 and audio.shape[0] == 2 and audio.shape[1] >= 2048:
        left, right = audio[0], audio[1]
        if not np.allclose(left, right, atol=1e-4):
            mid = 0.5 * (left + right)
            side = 0.5 * (left - right)
            mid_stft = librosa.stft(mid)
            side_stft = librosa.stft(side)
            mid_power = np.abs(mid_stft) ** 2
            side_power = np.abs(side_stft) ** 2
            center_ratio = mid_power / (mid_power + side_power + 1e-10)
            mask = np.clip(0.25 + 0.75 * center_ratio, 0.25, 1.0)
            audio = librosa.istft(mid_stft * mask, length=audio.shape[1])
            used_center_focus = True

    sos = butter(
        4,
        (150.0, high_cutoff),
        btype="bandpass",
        fs=sample_rate,
        output="sos",
    )
    try:
        filtered = sosfiltfilt(sos, audio, axis=-1)
    except ValueError:
        filtered = sosfilt(sos, audio, axis=-1)

    if filtered.shape[-1] >= 4096:
        filtered = librosa.effects.harmonic(filtered, margin=1.5)

    if not np.isfinite(filtered).all():
        raise ValueError("Audio filtering produced non-finite samples.")

    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, f"stem-{uuid.uuid4().hex}.wav")
    soundfile.write(
        output_path,
        filtered.T if filtered.ndim == 2 else filtered,
        sample_rate,
    )
    method = (
        "center-focus + harmonic + band-pass filter (150-3500 Hz)"
        if used_center_focus
        else "harmonic + band-pass filter (150-3500 Hz)"
    )
    return output_path, method
