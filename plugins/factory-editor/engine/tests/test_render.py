import json
import subprocess

import pytest

from fedit.media import probe
from fedit.render import _segment_audio, assign_inputs, crop_box, frames, render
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


def _recipe(segments, audio=None):
    return Recipe.model_validate(
        {
            "style": StyleGuide.default("9:16").model_dump(),
            "output": {"aspect": "9:16", "width": 1080, "height": 1920, "fps": 30},
            "sources": [
                {"id": "a", "path": "a.mp4", "duration": 600, "width": 1920, "height": 1080, "fps": 30},
                {"id": "mic", "path": "mic.wav", "duration": 600},
            ],
            "segments": segments,
            "audio": audio or {},
        }
    )


def test_segments_in_source_order_share_one_input():
    recipe = _recipe([{"source_id": "a", "in": 0, "out": 2}, {"source_id": "a", "in": 5, "out": 7}])

    paths, video, audio = assign_inputs(recipe)

    assert paths == ["a"] and video == [0, 0] and audio == [0, 0]


def test_a_segment_that_goes_back_in_the_file_opens_its_own_input():
    # Going back would make ffmpeg hold every decoded frame in between: a new input seeks instead.
    recipe = _recipe([{"source_id": "a", "in": 100, "out": 102}, {"source_id": "a", "in": 0, "out": 2}])

    paths, video, audio = assign_inputs(recipe)

    assert paths == ["a", "a"] and video == [0, 1] and audio == [0, 1]


def test_a_separate_mic_gets_its_own_inputs_by_its_own_order():
    recipe = _recipe(
        [{"source_id": "a", "in": 100, "out": 102}, {"source_id": "a", "in": 0, "out": 2}], audio={"source_id": "mic"}
    )

    paths, video, audio = assign_inputs(recipe)

    assert paths == ["a", "mic", "a", "mic"] and video == [0, 2] and audio == [1, 3]


def test_render_segments_out_of_order_has_their_duration(tmp_path, clip):
    info = probe(clip(tmp_path / "a.mp4", seconds=6))
    path = write_recipe(
        tmp_path, [source(info)], [{"source_id": "a", "in": 4, "out": 5}, {"source_id": "a", "in": 0.5, "out": 1.5}]
    )

    durations = stream_durations(render(path, draft=True))

    assert abs(durations["video"] - 2.0) < 0.1 and abs(durations["audio"] - 2.0) < 0.1


def test_audio_that_starts_before_its_file_is_padded_not_silenced():
    # After sync the mic may start 0.5 s after the camera: the first half second is silence, the rest is heard.
    recipe = _recipe([{"source_id": "a", "in": 0, "out": 2}], audio={"source_id": "mic"}).model_copy(deep=True)
    recipe.source("mic").offset = 0.5

    chain = _segment_audio(0, 1, recipe.segments[0], recipe, {"a": True, "mic": True})

    assert chain.startswith("[1:a]atrim=start=0.000:duration=1.500")
    assert "adelay=500:all=1" in chain and "apad=whole_dur=2.000" in chain


def test_frames_work_when_the_recipe_lacks_the_source_size(tmp_path, clip):
    info = probe(clip(tmp_path / "a.mp4", seconds=3))
    unsized = {**source(info), "width": 0, "height": 0}
    path = write_recipe(tmp_path, [unsized], [{"source_id": "a", "in": 0, "out": 2}])

    assert len(frames(path, per_segment=1)) == 1
