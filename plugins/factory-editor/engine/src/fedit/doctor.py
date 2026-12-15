"""What the editor's machine has, and installing what is missing."""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
FONTS_DIR = PLUGIN_ROOT / "assets" / "fonts"
LUTS_DIR = PLUGIN_ROOT / "assets" / "luts"


def gpu() -> str:
    if sys.platform == "darwin" and platform.machine() == "arm64":
        return "mps"
    try:
        import ctranslate2  # type: ignore[import-not-found]

        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda"
    except Exception:
        pass
    if shutil.which("nvidia-smi"):
        try:
            done = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10)
            if done.returncode == 0 and "GPU" in done.stdout:
                return "cuda"
        except Exception:
            pass
    return "cpu"


def _has_libass() -> bool:
    try:
        done = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30)
    except (FileNotFoundError, OSError):
        return False
    return " subtitles " in done.stdout and " lut3d " in done.stdout


def doctor() -> dict:
    has_ffmpeg = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
    device = gpu()
    return {
        "ffmpeg": has_ffmpeg,
        "ffmpeg_has_libass": has_ffmpeg and _has_libass(),
        "gpu": device,
        "whisper_backend": "mlx-whisper" if device == "mps" else "faster-whisper",
        "fonts_dir": str(FONTS_DIR),
        "luts_dir": str(LUTS_DIR),
        "platform": sys.platform,
    }


def setup() -> dict:
    """Installs ffmpeg when missing (winget on Windows, Homebrew on macOS)."""
    report = doctor()
    done: list[str] = []
    if not report["ffmpeg"] or not report["ffmpeg_has_libass"]:
        if sys.platform == "win32":
            command = [
                "winget",
                "install",
                "--id",
                "Gyan.FFmpeg",
                "-e",
                "--accept-source-agreements",
                "--accept-package-agreements",
                "--silent",
            ]
        elif sys.platform == "darwin":
            command = ["brew", "install", "ffmpeg"]
        else:
            command = ["sudo", "apt-get", "install", "-y", "ffmpeg"]
        subprocess.run(command, check=False)
        done.append(" ".join(command))
    return {"ran": done, "after": doctor(), "note": "Reabre la terminal si ffmpeg aún no aparece."}
