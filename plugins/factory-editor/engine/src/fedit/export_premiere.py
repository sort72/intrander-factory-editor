"""The recipe as Final Cut Pro 7 XML (xmeml 4), which Premiere imports: cuts on the original files, the
sequence at the output size and each segment's fixed crop as Basic Motion scale and center. Zooms, word-by-word
captions and texts stay in the MP4; Premiere gets the SRT and the LUT next to this file."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path, PureWindowsPath
from urllib.parse import quote

from fedit.render import crop_box
from fedit.schemas import Recipe, Segment, Source


def path_url(path: str) -> str:
    """file://localhost/C:/Mis%20videos/a.mp4 (Windows) or file://localhost/Users/... (macOS)."""
    windows = PureWindowsPath(path)
    if windows.drive:
        text = windows.as_posix()
        return "file://localhost/" + quote(text, safe="/:")
    return "file://localhost" + quote(Path(path).as_posix(), safe="/")


NTSC_RATES = (23.976, 29.97, 59.94)


def _declared(fps: float) -> tuple[int, bool]:
    """The timebase and NTSC flag Premiere gets: a measured rate (a VFR phone at 29.98 or 30.02) snaps to the
    nearest standard one, NTSC only when it is closer to 23.976, 29.97 or 59.94 than to the round rate."""
    if not fps:
        return 30, False
    timebase = round(fps)
    ntsc = any(abs(fps - rate) < abs(fps - timebase) for rate in NTSC_RATES if round(rate) == timebase)
    return timebase, ntsc


def _rate(parent: ET.Element, fps: float) -> None:
    rate = ET.SubElement(parent, "rate")
    timebase, ntsc = _declared(fps)
    ET.SubElement(rate, "timebase").text = str(timebase)
    ET.SubElement(rate, "ntsc").text = "TRUE" if ntsc else "FALSE"


def _frames(seconds: float, fps: float) -> int:
    """Frames at the declared rate, the one Premiere counts them at."""
    timebase, ntsc = _declared(fps)
    return int(round(seconds * (timebase * 1000 / 1001 if ntsc else timebase)))


class _Builder:
    def __init__(self, recipe: Recipe, folder: str):
        self.recipe = recipe
        self.folder = folder
        self.defined: set[str] = set()
        self.seq_fps = recipe.output.fps

    def file(self, parent: ET.Element, source: Source) -> None:
        element = ET.SubElement(parent, "file", id=f"file-{source.id}")
        if source.id in self.defined:
            return
        self.defined.add(source.id)
        ET.SubElement(element, "name").text = Path(source.path).name
        full = (
            str(PureWindowsPath(self.folder) / source.path)
            if PureWindowsPath(self.folder).drive
            else str(Path(self.folder) / source.path)
        )
        ET.SubElement(element, "pathurl").text = path_url(full)
        fps = source.fps or self.seq_fps
        _rate(element, fps)
        ET.SubElement(element, "duration").text = str(_frames(source.duration, fps))
        media = ET.SubElement(element, "media")
        if source.kind == "video":
            video = ET.SubElement(media, "video")
            sample = ET.SubElement(video, "samplecharacteristics")
            ET.SubElement(sample, "width").text = str(source.width)
            ET.SubElement(sample, "height").text = str(source.height)
        audio = ET.SubElement(media, "audio")
        ET.SubElement(audio, "channelcount").text = "2"

    def motion(self, clip: ET.Element, segment: Segment, source: Source) -> None:
        out = self.recipe.output
        x, y, w, h = crop_box(source.width, source.height, out.width / out.height, segment.crop)
        # Fill the frame (exact, not the even-rounded crop size), times the segment's own zoom.
        scale = max(out.width / source.width, out.height / source.height) * segment.crop.scale * 100
        # Center: how far the crop's center sits from the source's center, in sequence pixels, as a fraction
        # of the sequence frame (positive moves the image right and down).
        dx = (source.width / 2 - (x + w / 2)) * scale / 100 / out.width
        dy = (source.height / 2 - (y + h / 2)) * scale / 100 / out.height
        filter_el = ET.SubElement(clip, "filter")
        effect = ET.SubElement(filter_el, "effect")
        ET.SubElement(effect, "name").text = "Basic Motion"
        ET.SubElement(effect, "effectid").text = "basic"
        ET.SubElement(effect, "effectcategory").text = "motion"
        ET.SubElement(effect, "effecttype").text = "motion"
        ET.SubElement(effect, "mediatype").text = "video"
        scale_el = ET.SubElement(effect, "parameter")
        ET.SubElement(scale_el, "parameterid").text = "scale"
        ET.SubElement(scale_el, "name").text = "Scale"
        ET.SubElement(scale_el, "valuemin").text = "0"
        ET.SubElement(scale_el, "valuemax").text = "1000"
        ET.SubElement(scale_el, "value").text = f"{scale:.2f}"
        center = ET.SubElement(effect, "parameter")
        ET.SubElement(center, "parameterid").text = "center"
        ET.SubElement(center, "name").text = "Center"
        value = ET.SubElement(center, "value")
        ET.SubElement(value, "horiz").text = f"{dx:.5f}"
        ET.SubElement(value, "vert").text = f"{dy:.5f}"

    def clip(
        self,
        track: ET.Element,
        index: int,
        source: Source,
        start: int,
        length: int,
        src_in: float,
        kind: str,
        segment: Segment | None,
    ) -> None:
        clip = ET.SubElement(track, "clipitem", id=f"{kind}-{index + 1}")
        ET.SubElement(clip, "name").text = Path(source.path).name
        ET.SubElement(clip, "enabled").text = "TRUE"
        fps = source.fps or self.seq_fps
        ET.SubElement(clip, "duration").text = str(_frames(source.duration, fps))
        _rate(clip, fps)
        first = _frames(src_in, fps)
        source_length = _frames(src_in + length / self.seq_fps, fps) - first
        ET.SubElement(clip, "start").text = str(start)
        ET.SubElement(clip, "end").text = str(start + length)
        ET.SubElement(clip, "in").text = str(first)
        ET.SubElement(clip, "out").text = str(first + source_length)
        self.file(clip, source)
        if kind == "video" and segment is not None:
            self.motion(clip, segment, source)
        if kind == "audio":
            ET.SubElement(ET.SubElement(clip, "sourcetrack"), "mediatype").text = "audio"

    def build(self) -> ET.Element:
        recipe, out = self.recipe, self.recipe.output
        root = ET.Element("xmeml", version="4")
        sequence = ET.SubElement(root, "sequence", id="sequence-1")
        ET.SubElement(sequence, "name").text = "Factory"
        _rate(sequence, out.fps)
        media = ET.SubElement(sequence, "media")
        video = ET.SubElement(media, "video")
        fmt = ET.SubElement(ET.SubElement(video, "format"), "samplecharacteristics")
        _rate(fmt, out.fps)
        ET.SubElement(fmt, "width").text = str(out.width)
        ET.SubElement(fmt, "height").text = str(out.height)
        ET.SubElement(fmt, "pixelaspectratio").text = "square"
        video_track = ET.SubElement(video, "track")
        audio_track = ET.SubElement(ET.SubElement(media, "audio"), "track")

        cursor = 0
        mic = recipe.source(recipe.audio.source_id) if recipe.audio.source_id else None
        for i, segment in enumerate(recipe.segments):
            source = recipe.source(segment.source_id)
            length = _frames(segment.duration(), self.seq_fps)
            self.clip(video_track, i, source, cursor, length, segment.in_, "video", segment)
            if mic is not None:
                self.clip(audio_track, i, mic, cursor, length, segment.in_ + source.offset - mic.offset, "audio", None)
            else:
                self.clip(audio_track, i, source, cursor, length, segment.in_, "audio", None)
            cursor += length
        ET.SubElement(sequence, "duration").text = str(cursor)
        return root


def build_xml(recipe: Recipe, folder: str) -> str:
    root = _Builder(recipe, folder).build()
    ET.indent(root)
    body = ET.tostring(root, encoding="unicode")
    return '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + body + "\n"


def export(recipe_path: Path) -> dict:
    import shutil

    from fedit.doctor import LUTS_DIR
    from fedit.export_srt import build_srt
    from fedit.render import load

    recipe_path = Path(recipe_path).resolve()
    folder = recipe_path.parent
    recipe = load(recipe_path)
    (folder / "premiere.xml").write_text(build_xml(recipe, str(folder)), encoding="utf-8")
    (folder / "subtitulos.srt").write_text(build_srt(recipe), encoding="utf-8")
    lut = f"{recipe.style.color.lut}.cube"
    shutil.copyfile(LUTS_DIR / lut, folder / lut)
    return {"premiere": "premiere.xml", "srt": "subtitulos.srt", "lut": lut}
