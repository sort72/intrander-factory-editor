import shutil
import subprocess
from pathlib import Path

import pytest


def make_clip(
    path: Path,
    seconds: float = 3.0,
    size: str = "1920x1080",
    fps: str = "30",
    audio: bool = True,
    extra: list[str] | None = None,
) -> Path:
    """Generates a test clip with ffmpeg's lavfi sources."""
    path.parent.mkdir(parents=True, exist_ok=True)
    args = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"testsrc2=size={size}:rate={fps}:duration={seconds}",
    ]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    args += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    if audio:
        args += ["-c:a", "aac", "-shortest"]
    args += extra or []
    args.append(str(path))
    subprocess.run(args, check=True)
    return path


@pytest.fixture
def clip():
    return make_clip


def pytest_collection_modifyitems(config, items):
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return
    skip = pytest.mark.skip(reason="ffmpeg is not installed")
    for item in items:
        if "ffmpeg" in item.keywords:
            item.add_marker(skip)
