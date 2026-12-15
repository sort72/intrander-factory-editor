import pytest
from pydantic import ValidationError

from fedit.media import MediaInfo
from fedit.schemas import Recipe, StyleGuide, recipe_init
from fedit.takes import analyze
from fedit.transcribe import Transcript, Word


def guide(**changes) -> StyleGuide:
    return StyleGuide.default("9:16").model_copy(update=changes)


def media(name: str, duration: float, width: int = 1920, height: int = 1080) -> MediaInfo:
    from pathlib import Path

    return MediaInfo(Path(name), duration, width, height, 30.0, False, True, 0)


def words(text: str, start: float, step: float = 0.35) -> list[Word]:
    return [
        Word(token, round(start + i * step, 3), round(start + i * step + 0.3, 3))
        for i, token in enumerate(text.split())
    ]


def test_style_guide_rejects_unknown_lut():
    data = StyleGuide.default("9:16").model_dump()
    data["color"]["lut"] = "teal-orange"

    with pytest.raises(ValidationError):
        StyleGuide.model_validate(data)


def test_style_guide_default_is_valid_json_round_trip():
    original = StyleGuide.default("16:9")

    assert StyleGuide.model_validate_json(original.model_dump_json()) == original
    assert original.format.aspect == "16:9"


def test_recipe_rejects_segment_past_source_end(tmp_path):
    with pytest.raises(ValidationError, match="past the end"):
        Recipe.model_validate(
            {
                "style": StyleGuide.default("9:16").model_dump(),
                "output": {"aspect": "9:16", "width": 1080, "height": 1920, "fps": 30},
                "sources": [{"id": "a", "path": "a.mp4", "duration": 5.0}],
                "segments": [{"source_id": "a", "in": 4.0, "out": 6.0}],
            }
        )


def test_recipe_rejects_overlapping_zooms():
    with pytest.raises(ValidationError, match="overlap"):
        Recipe.model_validate(
            {
                "style": StyleGuide.default("9:16").model_dump(),
                "output": {"aspect": "9:16", "width": 1080, "height": 1920, "fps": 30},
                "sources": [{"id": "a", "path": "a.mp4", "duration": 10.0}],
                "segments": [{"source_id": "a", "in": 0.0, "out": 8.0}],
                "zooms": [{"start": 1.0, "end": 3.0, "scale": 1.2}, {"start": 2.0, "end": 4.0, "scale": 1.1}],
            }
        )


def test_recipe_init_keeps_best_takes_in_script_order():
    a = Transcript(
        "a.mp4", "es", words("luego das la solución.", 0.0) + words("primero muestras el problema.", 3.0), "x"
    )
    b = Transcript("b.mp4", "es", words("primero muestras el problema.", 0.0), "x")
    script = "Primero muestras el problema.\nLuego das la solución."
    report = analyze([a, b], script)

    recipe = recipe_init([media("a.mp4", 6.0), media("b.mp4", 2.0)], guide(), report)

    assert [(s.source_id, s.in_) for s in recipe.segments] == [("b", 0.0), ("a", 0.0)]


def test_recipe_init_drops_long_pauses_and_edge_fillers():
    a = Transcript("a.mp4", "es", words("eh hola a todos", 0.0) + words("hoy vendemos más", 4.0), "x")
    report = analyze([a], None, max_pause=0.35)

    recipe = recipe_init([media("a.mp4", 6.0)], guide(), report)

    assert len(recipe.segments) == 2
    assert recipe.segments[0].in_ == pytest.approx(0.35 - 0.05)
    assert recipe.segments[1].in_ == pytest.approx(4.0 - 0.05)
    assert recipe.timeline_duration() < 4.0


def test_caption_times_follow_the_cuts():
    # A segment from 9.0 s of the source lands at timeline 4.0: a word at 10.2 s shows at 5.2 s.
    first = words("uno dos tres cuatro cinco", 0.0, step=0.8)
    second = [Word("hola", 9.0, 9.3), Word("mundo", 10.2, 10.5)]
    a = Transcript("a.mp4", "es", first + second, "x")
    report = analyze([a], None, max_pause=1.0)

    recipe = recipe_init([media("a.mp4", 12.0)], guide(), report, padding=0.0)

    times = {w.text: w.start for line in recipe.captions for w in line.words}
    assert recipe.segments[1].in_ == pytest.approx(9.0)
    assert times["mundo"] == pytest.approx(recipe.segments[0].duration() + 1.2)


def test_recipe_init_centers_landscape_for_portrait_output():
    a = Transcript("a.mp4", "es", words("hola a todos", 0.0), "x")

    recipe = recipe_init([media("a.mp4", 3.0)], guide(), analyze([a], None))

    assert recipe.output.width == 1080 and recipe.output.height == 1920
    assert recipe.segments[0].crop.cx == 0.5


def test_recipe_init_uses_an_audio_only_file_as_the_mic_not_as_segments():
    cam = Transcript("cam.mp4", "es", words("hola a todos", 0.0), "x")
    mic = Transcript("mic.wav", "es", words("hola a todos", 0.5), "x")
    report = analyze([cam, mic], None)

    recipe = recipe_init([media("cam.mp4", 3.0), media("mic.wav", 3.5, width=0, height=0)], guide(), report)

    assert {s.source_id for s in recipe.segments} == {"a"}
    assert recipe.audio.source_id == "b"
