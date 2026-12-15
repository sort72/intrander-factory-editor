import json

import pytest

from fedit.sync import offset, sync_folder

pytestmark = pytest.mark.ffmpeg


def noise_clip(path, seconds=8.0, delay=0.0, seed=1, rate=48000):
    """Random noise bursts (a stand-in for speech), delayed by `delay` seconds with leading silence."""
    import numpy as np
    from scipy.io import wavfile

    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * rate)) / rate
    gate = np.where(np.mod(t, 1.3) < 0.6, 1.0, 0.05)
    noise = rng.normal(0, 0.3, t.size) * gate
    shift = int(delay * rate)
    if shift:
        noise = np.concatenate([np.zeros(shift), noise[:-shift]])
    wavfile.write(path, rate, (np.clip(noise, -1, 1) * 32767).astype(np.int16))
    return path


def test_offset_found_for_shifted_copy(tmp_path):
    reference = noise_clip(tmp_path / "camA.wav")
    other = noise_clip(tmp_path / "camB.wav", delay=1.37)

    result = offset(reference, other)

    # camB's audio is 1.37 s late: its time t is reference time t - 1.37, so it started 1.37 s earlier.
    assert result.offset == pytest.approx(-1.37, abs=0.01)
    assert result.confidence > 0.5


def test_low_confidence_for_unrelated_audio(tmp_path):
    reference = noise_clip(tmp_path / "a.wav", seed=1)
    other = noise_clip(tmp_path / "b.wav", seed=99)

    assert offset(reference, other).confidence < 0.3


def test_sync_folder_writes_offsets_and_flags_unsynced(tmp_path):
    noise_clip(tmp_path / "camA.wav")
    noise_clip(tmp_path / "camB.wav", delay=0.5)
    noise_clip(tmp_path / "otro.wav", seed=42)

    report = sync_folder(tmp_path, reference="camA.wav")

    saved = json.loads((tmp_path / ".fedit" / "sync.json").read_text())
    assert saved["offsets"]["camA.wav"] == 0.0
    assert saved["offsets"]["camB.wav"] == pytest.approx(-0.5, abs=0.01)
    assert "otro.wav" not in saved["offsets"]
    assert {f["file"]: f["synced"] for f in report["files"]}["otro.wav"] is False
