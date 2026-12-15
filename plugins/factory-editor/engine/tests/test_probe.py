import subprocess

import pytest

from fedit.media import probe, probe_folder

pytestmark = pytest.mark.ffmpeg


def test_probe_reads_generated_clip(tmp_path, clip):
    info = probe(clip(tmp_path / "a.mp4", seconds=3))

    assert info.duration == pytest.approx(3.0, abs=0.05)
    assert (info.width, info.height) == (1920, 1080)
    assert info.fps == pytest.approx(30.0)
    assert info.has_audio is True


def test_probe_detects_rotation_as_portrait(tmp_path, clip):
    path = clip(tmp_path / "phone.mp4", seconds=1)
    rotated = tmp_path / "rotated.mp4"
    # A phone's portrait video: landscape frames plus a rotation tag.
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-display_rotation:v:0",
            "90",
            "-i",
            str(path),
            "-c",
            "copy",
            str(rotated),
        ],
        check=True,
    )

    info = probe(rotated)

    assert info.rotation in (90, -90, 270)
    assert (info.width, info.height) == (1080, 1920)


def test_probe_clip_without_audio(tmp_path, clip):
    info = probe(clip(tmp_path / "mute.mp4", seconds=1, audio=False))

    assert info.has_audio is False


def test_probe_folder_skips_work_dir_and_non_media(tmp_path, clip):
    clip(tmp_path / "b.mp4", seconds=1)
    clip(tmp_path / "a.mp4", seconds=1)
    clip(tmp_path / ".fedit" / "draft.mp4", seconds=1)
    (tmp_path / "notes.txt").write_text("hola")

    names = [info.path.name for info in probe_folder(tmp_path)]

    assert names == ["a.mp4", "b.mp4"]
