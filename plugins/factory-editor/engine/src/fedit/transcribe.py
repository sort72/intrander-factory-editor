"""Word-by-word transcription on the editor's machine, cached per file."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

from fedit.media import media_files, run_ffmpeg, work_dir


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float
    prob: float = 1.0


@dataclass
class Transcript:
    file: str
    language: str
    words: list[Word]
    sha: str

    def to_dict(self) -> dict:
        return {"file": self.file, "language": self.language, "sha": self.sha, "words": [asdict(w) for w in self.words]}

    @classmethod
    def from_dict(cls, data: dict) -> Transcript:
        return cls(data["file"], data["language"], [Word(**w) for w in data["words"]], data["sha"])


class Transcriber(Protocol):
    model: str

    def words(self, wav: Path, language: str) -> list[Word]: ...


class FasterWhisper:
    """faster-whisper (CTranslate2): CUDA on the Windows PC, int8 on a CPU."""

    def __init__(self, model: str, device: str, compute_type: str):
        self.model = model
        self.device = device
        self.compute_type = compute_type
        self._engine = None

    def words(self, wav: Path, language: str) -> list[Word]:
        if self._engine is None:
            add_cuda_dll_dirs()
            from faster_whisper import WhisperModel  # type: ignore[import-not-found]

            try:
                self._engine = WhisperModel(self.model, device=self.device, compute_type=self.compute_type)
            except Exception as error:
                if self.device != "cuda":
                    raise
                # CUDA libraries missing or a GPU too new for them: slower, but it works.
                import sys

                print(f"GPU no disponible ({error}); transcribo con el procesador.", file=sys.stderr)
                self.model, self.device, self.compute_type = "medium", "cpu", "int8"
                self._engine = WhisperModel(self.model, device=self.device, compute_type=self.compute_type)
        # Decoded here (16 kHz mono WAV from ffmpeg) so faster-whisper never needs PyAV.
        segments, _ = self._engine.transcribe(read_wav(wav), language=language, word_timestamps=True, vad_filter=True)
        found: list[Word] = []
        for segment in segments:
            for word in segment.words or []:
                text = word.word.strip()
                if text:
                    found.append(Word(text, round(word.start, 3), round(word.end, 3), round(word.probability, 3)))
        return found


class MlxWhisper:
    """mlx-whisper on Apple Silicon."""

    def __init__(self, model: str = "mlx-community/whisper-large-v3-turbo"):
        self.model = model

    def words(self, wav: Path, language: str) -> list[Word]:
        import mlx_whisper  # type: ignore[import-not-found]

        result = mlx_whisper.transcribe(str(wav), path_or_hf_repo=self.model, language=language, word_timestamps=True)
        found: list[Word] = []
        for segment in result.get("segments", []):
            for word in segment.get("words", []):
                text = str(word["word"]).strip()
                if text:
                    found.append(
                        Word(text, round(word["start"], 3), round(word["end"], 3), round(word.get("probability", 1), 3))
                    )
        return found


def add_cuda_dll_dirs() -> None:
    """On Windows the CUDA libraries come as pip wheels: their DLL folders must be on the search path."""
    import os
    import sys

    if sys.platform != "win32":
        return
    root = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    for folder in root.glob("*/bin"):
        os.add_dll_directory(str(folder))
        os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"


def choose_backend(gpu: str) -> Transcriber:
    if gpu == "cuda":
        return FasterWhisper("large-v3-turbo", "cuda", "float16")
    if gpu == "mps":
        return MlxWhisper()
    return FasterWhisper("medium", "cpu", "int8")


def read_wav(path: Path):
    """The WAV as float32 samples in [-1, 1]."""
    import numpy as np
    from scipy.io import wavfile

    _, samples = wavfile.read(str(path))
    if samples.dtype == np.int16:
        return samples.astype(np.float32) / 32768.0
    return samples.astype(np.float32)


def extract_wav(source: Path, target: Path) -> Path:
    """The audio as 16 kHz mono WAV, what Whisper reads."""
    run_ffmpeg(["-y", "-loglevel", "error", "-i", str(source), "-vn", "-ac", "1", "-ar", "16000", str(target)])
    return target


def _sha(path: Path, model: str) -> str:
    stat = path.stat()
    return hashlib.sha1(f"{stat.st_size}:{int(stat.st_mtime)}:{model}".encode()).hexdigest()[:16]


def transcribe_file(path: Path, language: str, backend: Transcriber) -> Transcript:
    folder = work_dir(path.parent) / "transcripts"
    folder.mkdir(exist_ok=True)
    cache = folder / f"{path.name}.json"
    sha = _sha(path, backend.model)
    if cache.exists():
        cached = Transcript.from_dict(json.loads(cache.read_text(encoding="utf-8")))
        if cached.sha == sha and cached.language == language:
            return cached
    wav = extract_wav(path, folder / f"{path.name}.wav")
    try:
        transcript = Transcript(path.name, language, backend.words(wav, language), sha)
    finally:
        wav.unlink(missing_ok=True)
    cache.write_text(json.dumps(transcript.to_dict(), ensure_ascii=False), encoding="utf-8")
    return transcript


def transcribe_folder(folder: Path, language: str = "es", backend: Transcriber | None = None) -> list[Transcript]:
    if backend is None:
        from fedit.doctor import gpu

        backend = choose_backend(gpu())
    return [transcribe_file(path, language, backend) for path in media_files(Path(folder))]


def load_transcripts(folder: Path) -> list[Transcript]:
    """The cached transcripts of the folder's files, in file order (after `fedit transcribe`)."""
    found = []
    for path in media_files(Path(folder)):
        cache = Path(folder) / ".fedit" / "transcripts" / f"{path.name}.json"
        if cache.exists():
            found.append(Transcript.from_dict(json.loads(cache.read_text(encoding="utf-8"))))
    return found
