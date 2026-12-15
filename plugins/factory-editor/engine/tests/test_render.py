import json
import subprocess

import pytest

from fedit.media import probe
from fedit.render import crop_box, frames, render
from fedit.schemas import Crop, Recipe, StyleGuide

pytestmark = pytest.mark.ffmpeg


def write_recipe(folder, sources, segments, aspect="9:16", **extra):
    sizes = {"9:16": (1080, 1920), "16:9": (1920, 1080)}
    width, height = sizes[aspect]
    recipe = Recipe(
        style=StyleGuide.default(aspect),
        output={"aspect": aspect, "width": width, "height": height, "fps": 30},
        sources=sources,
        segments=segments,
        **extra,
    )
    path = folder / "receta.json"
    path.write_text(recipe.model_dump_json(by_alias=True), encoding="utf-8")
    return path


def source(info, sid="a"):
    return {
        "id": sid,
        "path": info.path.name,
        "duration": info.duration,
        "width": info.width,
        "height": info.height,
        "fps": info.fps,
    }


def stream_durations(path):
    data = json.loads(
        subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)], capture_output=True, text=True
        ).stdout
    )
    return {s["codec_type"]: float(s["duration"]) for s in data["streams"]}


def test_crop_box_fits_output_aspect_inside_landscape_source():
    x, y, w, h = crop_box(1920, 1080, 1080 / 1920, Crop(cx=0.5, cy=0.5, scale=1.0))

    assert (w, h) == (608, 1080)
    assert x == (1920 - 608) // 2 and y == 0


def test_crop_box_clamps_to_the_frame():
    x, _, w, _ = crop_box(1920, 1080, 1080 / 1920, Crop(cx=0.98, cy=0.5, scale=1.0))

    assert x + w <= 1920


def test_render_duration_matches_segments(tmp_path, clip):
    info = probe(clip(tmp_path / "a.mp4", seconds=6))
    recipe = write_recipe(
        tmp_path, [source(info)], [{"source_id": "a", "in": 0.5, "out": 2.0}, {"source_id": "a", "in": 3.0, "out": 5.0}]
    )

    out = render(recipe, draft=True)

    assert probe(out).duration == pytest.approx(3.5, abs=0.07)


def test_render_portrait_from_landscape_has_output_size(tmp_path, clip):
    info = probe(clip(tmp_path / "a.mp4", seconds=2))
    recipe = write_recipe(tmp_path, [source(info)], [{"source_id": "a", "in": 0, "out": 1.5}])

    out = probe(render(recipe))

    assert (out.width, out.height) == (1080, 1920)


def test_render_mixes_29_97_vfr_and_30_fps_without_drift(tmp_path, clip):
    a = probe(clip(tmp_path / "phone.mp4", seconds=4, fps="30000/1001"))
    b = probe(clip(tmp_path / "camera.mp4", seconds=4, fps="30"))
    recipe = write_recipe(
        tmp_path,
        [source(a, "a"), source(b, "b")],
        [
            {"source_id": "a", "in": 0, "out": 3.5},
            {"source_id": "b", "in": 0.2, "out": 3.9},
            {"source_id": "a", "in": 0.4, "out": 3.4},
        ],
        aspect="16:9",
    )

    durations = stream_durations(render(recipe, draft=True))

    assert abs(durations["video"] - durations["audio"]) < 0.05
    assert durations["video"] == pytest.approx(10.2, abs=0.1)


def test_render_path_with_spaces_and_accents(tmp_path, clip):
    folder = tmp_path / "Mis videos"
    info = probe(clip(folder / "Toma final ñ.mp4", seconds=2))
    recipe = write_recipe(
        folder,
        [source(info)],
        [{"source_id": "a", "in": 0, "out": 1.5}],
        captions=[{"start": 0, "end": 1, "words": [{"text": "canción", "start": 0, "end": 1}]}],
        zooms=[{"start": 0.2, "end": 1.0, "scale": 1.2}],
    )

    out = render(recipe, draft=True)

    assert out.exists() and probe(out).duration == pytest.approx(1.5, abs=0.07)


def test_render_without_audio_in_a_source_still_has_audio(tmp_path, clip):
    info = probe(clip(tmp_path / "mute.mp4", seconds=2, audio=False))
    recipe = write_recipe(tmp_path, [source(info)], [{"source_id": "a", "in": 0, "out": 1.5}])

    assert probe(render(recipe, draft=True)).has_audio


def test_frames_are_extracted_per_segment(tmp_path, clip):
    info = probe(clip(tmp_path / "a.mp4", seconds=4))
    recipe = write_recipe(
        tmp_path, [source(info)], [{"source_id": "a", "in": 0, "out": 1.5}, {"source_id": "a", "in": 2, "out": 3.5}]
    )

    found = frames(recipe, per_segment=2)

    assert len(found) == 4
    assert all(path.exists() and path.suffix == ".jpg" for path in found)
