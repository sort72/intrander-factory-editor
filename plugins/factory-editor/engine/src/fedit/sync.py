"""Lining up two cameras or a separate mic by their audio (cross-correlation)."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import signal

from fedit.media import FfmpegError, media_files, work_dir

RATE = 8000
WINDOW_SECONDS = 300
MIN_CONFIDENCE = 0.3


@dataclass(frozen=True)
class SyncResult:
    offset: float
    confidence: float


def _samples(path: Path) -> np.ndarray:
    done = subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-i",
            str(path),
            "-t",
            str(WINDOW_SECONDS),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(RATE),
            "-af",
            "highpass=f=200,lowpass=f=3000",
            "-f",
            "s16le",
            "-",
        ],
        capture_output=True,
    )
    if done.returncode != 0:
        raise FfmpegError(f"ffmpeg could not read the audio of {path.name}")
    data = np.frombuffer(done.stdout, dtype=np.int16).astype(np.float64)
    return data - data.mean() if data.size else data


def offset(reference: Path, other: Path) -> SyncResult:
    """The offset of `other` against `reference`: reference time = other's time + offset."""
    a, b = _samples(Path(reference)), _samples(Path(other))
    if a.size == 0 or b.size == 0:
        return SyncResult(0.0, 0.0)
    correlation = signal.correlate(a, b, mode="full", method="fft")
    lags = signal.correlation_lags(a.size, b.size, mode="full")
    peak = int(np.argmax(correlation))
    norm = np.sqrt(np.sum(a * a) * np.sum(b * b))
    confidence = float(correlation[peak] / norm) if norm else 0.0
    return SyncResult(round(float(lags[peak]) / RATE, 3), round(confidence, 3))


def sync_folder(folder: Path, reference: str) -> dict:
    folder = Path(folder)
    reference_path = folder / reference
    if not reference_path.exists():
        raise FileNotFoundError(f"No existe {reference}")
    offsets: dict[str, float] = {reference: 0.0}
    files = []
    for path in media_files(folder):
        if path.name == reference:
            continue
        result = offset(reference_path, path)
        synced = result.confidence >= MIN_CONFIDENCE
        if synced:
            offsets[path.name] = result.offset
        files.append({"file": path.name, "offset": result.offset, "confidence": result.confidence, "synced": synced})
    (work_dir(folder) / "sync.json").write_text(
        json.dumps({"reference": reference, "offsets": offsets}), encoding="utf-8"
    )
    return {"reference": reference, "files": files}
