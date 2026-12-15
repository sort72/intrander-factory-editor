import os

import pytest

from fedit import transcribe as module
from fedit.transcribe import FasterWhisper, MlxWhisper, Word, choose_backend, transcribe_folder


class FakeTranscriber:
    model = "fake-model"

    def __init__(self):
        self.calls = []

    def words(self, wav, language):
        self.calls.append((wav.name, language))
        return [Word("hola", 0.0, 0.4, 0.9), Word("mundo", 0.5, 0.9, 0.8)]


@pytest.fixture
def no_audio_extraction(monkeypatch):
    def fake_extract(source, target):
        target.write_bytes(b"wav")
        return target

    monkeypatch.setattr(module, "extract_wav", fake_extract)


def test_transcribe_writes_cache_and_reuses_it(tmp_path, no_audio_extraction):
    (tmp_path / "a.mp4").write_bytes(b"video")
    backend = FakeTranscriber()

    first = transcribe_folder(tmp_path, backend=backend)
    second = transcribe_folder(tmp_path, backend=backend)

    assert len(backend.calls) == 1
    assert (tmp_path / ".fedit" / "transcripts" / "a.mp4.json").exists()
    assert [w.text for w in second[0].words] == ["hola", "mundo"]
    assert first[0].sha == second[0].sha


def test_cache_invalidates_when_file_changes(tmp_path, no_audio_extraction):
    video = tmp_path / "a.mp4"
    video.write_bytes(b"video")
    backend = FakeTranscriber()
    transcribe_folder(tmp_path, backend=backend)

    video.write_bytes(b"another take")
    os.utime(video, (1_900_000_000, 1_900_000_000))
    transcribe_folder(tmp_path, backend=backend)

    assert len(backend.calls) == 2


def test_cache_invalidates_when_model_changes(tmp_path, no_audio_extraction):
    (tmp_path / "a.mp4").write_bytes(b"video")
    backend = FakeTranscriber()
    transcribe_folder(tmp_path, backend=backend)

    backend.model = "other-model"
    transcribe_folder(tmp_path, backend=backend)

    assert len(backend.calls) == 2


@pytest.mark.ffmpeg
def test_audio_is_extracted_as_16k_mono_wav(tmp_path, clip):
    from fedit.media import probe

    wav = module.extract_wav(clip(tmp_path / "a.mp4", seconds=1), tmp_path / "a.wav")
    info = probe(wav)

    assert info.has_audio
    import json
    import subprocess

    stream = json.loads(
        subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(wav)], capture_output=True, text=True
        ).stdout
    )["streams"][0]
    assert stream["sample_rate"] == "16000"
    assert stream["channels"] == 1


def test_backend_choice():
    cuda = choose_backend("cuda")
    mps = choose_backend("mps")
    cpu = choose_backend("cpu")

    assert isinstance(cuda, FasterWhisper) and cuda.device == "cuda" and cuda.model == "large-v3-turbo"
    assert isinstance(mps, MlxWhisper)
    assert isinstance(cpu, FasterWhisper) and cpu.device == "cpu" and cpu.compute_type == "int8"
    assert cpu.model == "medium"


def test_cuda_failure_falls_back_to_cpu(monkeypatch, tmp_path):
    created = []

    class FakeModel:
        def __init__(self, model, device, compute_type):
            created.append((model, device, compute_type))
            if device == "cuda":
                raise RuntimeError("cuDNN not found")

        def transcribe(self, *args, **kwargs):
            return iter([]), None

    import sys
    import types

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel))
    backend = choose_backend("cuda")

    import numpy as np
    from scipy.io import wavfile

    wavfile.write(tmp_path / "a.wav", 16000, np.zeros(1600, dtype=np.int16))
    assert backend.words(tmp_path / "a.wav", "es") == []
    assert created == [("large-v3-turbo", "cuda", "float16"), ("medium", "cpu", "int8")]
    assert backend.device == "cpu"
