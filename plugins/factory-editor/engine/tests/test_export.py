import xml.etree.ElementTree as ET

import pytest

from fedit.export_premiere import build_xml, path_url
from fedit.export_srt import build_srt
from fedit.schemas import Recipe, StyleGuide


def recipe(**changes) -> Recipe:
    data = {
        "style": StyleGuide.default("9:16").model_dump(),
        "output": {"aspect": "9:16", "width": 1080, "height": 1920, "fps": 30},
        "sources": [
            {"id": "a", "path": "Toma final ñ.mp4", "duration": 20, "width": 1920, "height": 1080, "fps": 29.97},
            {"id": "b", "path": "b.mp4", "duration": 20, "width": 1920, "height": 1080, "fps": 30},
        ],
        "segments": [
            {"source_id": "a", "in": 1.0, "out": 3.0, "crop": {"cx": 0.3, "cy": 0.5, "scale": 1.0}},
            {"source_id": "b", "in": 5.0, "out": 6.5},
        ],
        "captions": [
            {
                "start": 0.0,
                "end": 1.0,
                "words": [
                    {"text": "hola", "start": 0.0, "end": 0.4},
                    {"text": "a", "start": 0.5, "end": 0.6},
                    {"text": "todos", "start": 0.7, "end": 1.0},
                ],
            },
        ],
    }
    data.update(changes)
    return Recipe.model_validate(data)


def parse(recipe_obj, folder="C:/Mis videos") -> ET.Element:
    text = build_xml(recipe_obj, folder)
    assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>')
    return ET.fromstring(text.split("\n", 2)[2])


def video_clips(root):
    return root.findall("./sequence/media/video/track/clipitem")


def test_xml_has_one_clipitem_per_segment_with_frame_in_out():
    root = parse(recipe())
    clips = video_clips(root)

    assert len(clips) == 2
    assert [c.findtext("in") for c in clips] == ["30", "150"]
    assert [c.findtext("out") for c in clips] == ["90", "195"]
    assert [c.findtext("start") for c in clips] == ["0", "60"]
    assert [c.findtext("end") for c in clips] == ["60", "105"]


def test_xml_sequence_has_output_size():
    root = parse(recipe())
    sample = root.find("./sequence/media/video/format/samplecharacteristics")

    assert sample.findtext("width") == "1080" and sample.findtext("height") == "1920"


def test_xml_crop_becomes_basic_motion_scale_and_center():
    clip = video_clips(parse(recipe()))[0]
    params = {p.findtext("parameterid"): p for p in clip.findall("./filter/effect/parameter")}

    # A 1920×1080 source filling a 1080×1920 frame: scale 1920/1080 = 177.78 %.
    assert float(params["scale"].findtext("value")) == pytest.approx(177.78, abs=0.01)
    horiz = float(params["center"].find("value").findtext("horiz"))
    assert horiz > 0  # the face sits left of center, so the frame moves right


def test_xml_pathurl_is_percent_encoded_file_url():
    root = parse(recipe())
    urls = [f.findtext("pathurl") for f in root.iter("file") if f.findtext("pathurl")]

    assert "file://localhost/C:/Mis%20videos/Toma%20final%20%C3%B1.mp4" in urls
    assert path_url("/Users/edi/Videos/a b.mp4") == "file://localhost/Users/edi/Videos/a%20b.mp4"


def test_xml_reuses_file_definitions():
    two = recipe(segments=[{"source_id": "a", "in": 1, "out": 2}, {"source_id": "a", "in": 3, "out": 4}])
    files = list(parse(two).iter("file"))

    assert len([f for f in files if f.findtext("pathurl")]) == 1
    assert len(files) == 4  # one full definition and a reference from each video and audio clip


def test_xml_uses_ntsc_timebase_for_29_97():
    clip = video_clips(parse(recipe()))[0]

    assert clip.findtext("./file/rate/timebase") == "30"
    assert clip.findtext("./file/rate/ntsc") == "TRUE"


def test_xml_separate_mic_goes_on_its_own_audio_track():
    with_mic = recipe(
        sources=[
            {"id": "a", "path": "cam.mp4", "duration": 20, "width": 1920, "height": 1080, "fps": 30},
            {"id": "m", "path": "mic.wav", "duration": 20, "kind": "audio", "offset": 0.5},
        ],
        segments=[{"source_id": "a", "in": 1.0, "out": 3.0}],
        audio={"source_id": "m", "normalize": True},
    )
    tracks = parse(with_mic).findall("./sequence/media/audio/track")
    clip = tracks[0].find("clipitem")

    assert len(tracks) == 1
    assert clip.findtext("./file/name") == "mic.wav" or clip.find("file").get("id") == "file-m"
    assert clip.findtext("in") == "15"  # 1.0 s of the camera is 0.5 s of the mic


def test_srt_lines_follow_words_per_line():
    srt = build_srt(recipe())

    assert srt.startswith("1\n00:00:00,000 --> 00:00:01,000\nHOLA A TODOS\n")


def test_xml_frames_of_a_vfr_source_follow_the_declared_ntsc_rate():
    # A 30 fps phone measured at 29.98 is declared NTSC: its frames count at 30000/1001, or a late cut drifts.
    sources = [{"id": "a", "path": "a.mp4", "duration": 3000, "width": 1920, "height": 1080, "fps": 29.98}]
    segments = [{"source_id": "a", "in": 2400.0, "out": 2402.0}]
    clip = video_clips(parse(recipe(sources=sources, segments=segments)))[0]

    assert clip.findtext("./file/rate/ntsc") == "TRUE"
    assert int(clip.findtext("in")) == round(2400 * 30000 / 1001)


def test_xml_a_source_near_30_is_not_ntsc():
    sources = [{"id": "a", "path": "a.mp4", "duration": 30, "width": 1920, "height": 1080, "fps": 30.02}]
    segments = [{"source_id": "a", "in": 1.0, "out": 2.0}]
    clip = video_clips(parse(recipe(sources=sources, segments=segments)))[0]

    assert clip.findtext("./file/rate/ntsc") == "FALSE"
    assert int(clip.findtext("in")) == 30
