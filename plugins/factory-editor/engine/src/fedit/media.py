"""Reading media files and running ffmpeg."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".mxf", ".webm"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac", ".flac"}
WORK_DIR = ".fedit"


class FfmpegError(RuntimeError):
    """ffmpeg or ffprobe failed; the message carries the end of its stderr."""


@dataclass(frozen=True)
class MediaInfo:
    path: Path
    duration: float
    width: int
    height: int
    fps: float
    vfr: bool
    has_audio: bool
    rotation: int

    @property
    def is_video(self) -> bool:
        return self.width > 0

    @property
    def fps_fraction(self) -> Fraction:
        return Fraction(self.fps).limit_denominator(1001)

    def to_dict(self) -> dict:
        return {
            "path": str(self.path),
            "duration": round(self.duration, 3),
            "width": self.width,
            "height": self.height,
            "fps": round(self.fps, 3),
            "vfr": self.vfr,
            "has_audio": self.has_audio,
            "rotation": self.rotation,
        }


def run_ffmpeg(args: list[str], binary: str = "ffmpeg") -> str:
    """Runs ffmpeg (or ffprobe) and returns stdout; raises FfmpegError on failure."""
    try:
        done = subprocess.run([binary, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError as error:
        raise FfmpegError(f"{binary} is not installed") from error
    if done.returncode != 0:
        tail = "\n".join(done.stderr.strip().splitlines()[-20:])
        raise FfmpegError(f"{binary} failed:\n{tail}")
    return done.stdout


def _rate(value: str | None) -> float:
    if not value or value in ("0/0", "0"):
        return 0.0
    return float(Fraction(value))


def probe(path: Path) -> MediaInfo:
    path = Path(path)
    data = json.loads(
        run_ffmpeg(["-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], binary="ffprobe")
    )
    streams = data.get("streams", [])
    video = next(
        (s for s in streams if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic") != 1),
        None,
    )
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(data.get("format", {}).get("duration") or (video or audio or {}).get("duration") or 0)

    width = height = rotation = 0
    fps = 0.0
    vfr = False
    if video:
        width, height = int(video.get("width", 0)), int(video.get("height", 0))
        rotation = _rotation(video)
        if rotation % 180 != 0:
            width, height = height, width
        real, average = _rate(video.get("r_frame_rate")), _rate(video.get("avg_frame_rate"))
        fps = average or real
        vfr = bool(real and average and abs(real - average) > 0.01)

    return MediaInfo(path, duration, width, height, fps, vfr, audio is not None, rotation)


def _rotation(stream: dict) -> int:
    for side in stream.get("side_data_list", []) or []:
        if "rotation" in side:
            return int(round(float(side["rotation"])))
    tag = (stream.get("tags") or {}).get("rotate")
    return int(tag) if tag else 0


def media_files(folder: Path) -> list[Path]:
    folder = Path(folder)
    found = []
    for path in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
        if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS | AUDIO_EXTENSIONS:
            found.append(path)
    return found


def probe_folder(folder: Path) -> list[MediaInfo]:
    """Every video and audio file of the folder (not its subfolders, so never .fedit/), by name."""
    return [probe(path) for path in media_files(folder)]


def work_dir(folder: Path) -> Path:
    path = Path(folder) / WORK_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path
