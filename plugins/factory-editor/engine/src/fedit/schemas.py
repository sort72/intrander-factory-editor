"""The style guide (what Factory serves) and the recipe (the only source of truth of an edit)."""

from __future__ import annotations

from collections import Counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from fedit.media import MediaInfo
from fedit.takes import FILLERS, TakesReport, normalize

Aspect = Literal["9:16", "16:9", "1:1", "4:5"]
SIZES: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
}
LUTS = ("neutral", "warm-soft", "cool-clean", "high-contrast", "film-fade", "bw")
FONTS = ("Montserrat", "Poppins", "Anton", "Bebas Neue", "Inter")
HexColor = Field(pattern=r"^#[0-9A-Fa-f]{6}$")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# ---------------------------------------------------------------- style guide v1


class Format(Strict):
    aspect: Aspect = "9:16"


class Pacing(Strict):
    max_pause_ms: int = Field(350, ge=150, le=1500)
    cut_fillers: bool = True
    avg_shot_seconds: float | None = Field(None, gt=0, le=60)


class Highlight(Strict):
    mode: Literal["none", "color", "box", "scale"] = "color"
    color: str = HexColor


class Captions(Strict):
    enabled: bool = True
    font: Literal["Montserrat", "Poppins", "Anton", "Bebas Neue", "Inter"] = "Montserrat"
    weight: Literal["regular", "bold", "black"] = "black"
    size: Literal["small", "medium", "large"] = "medium"
    position: Literal["top", "middle", "bottom"] = "bottom"
    uppercase: bool = True
    words_per_line: int = Field(3, ge=1, le=6)
    color: str = HexColor
    highlight: Highlight
    outline: bool = True
    emojis: bool = False


class Color(Strict):
    lut: Literal["neutral", "warm-soft", "cool-clean", "high-contrast", "film-fade", "bw"] = "neutral"
    intensity: float = Field(0.8, ge=0, le=1)
    notes: str = ""


class Zooms(Strict):
    frequency: Literal["none", "low", "medium", "high"] = "low"
    scale: float = Field(1.12, ge=1.0, le=1.4)
    on: Literal["emphasis", "sentence_start", "both"] = "emphasis"


class Texts(Strict):
    hook_title: bool = False
    notes: str = ""


class StyleGuide(Strict):
    version: Literal[1] = 1
    format: Format
    pacing: Pacing
    captions: Captions
    color: Color
    zooms: Zooms
    texts: Texts
    hook: str = ""
    notes: str = ""

    @classmethod
    def default(cls, aspect: str = "9:16") -> StyleGuide:
        return cls(
            format=Format(aspect=aspect),
            pacing=Pacing(),
            captions=Captions(color="#FFFFFF", highlight=Highlight(mode="color", color="#FFD400")),
            color=Color(),
            zooms=Zooms(),
            texts=Texts(),
        )


# ---------------------------------------------------------------- recipe v1


class Output(Strict):
    aspect: Aspect
    width: int
    height: int
    fps: Literal[24, 25, 30, 60] = 30


class Source(Strict):
    id: str
    path: str
    duration: float = Field(gt=0)
    offset: float = 0.0
    kind: Literal["video", "audio"] = "video"
    camera: str | None = None
    width: int = 0
    height: int = 0
    fps: float = 0.0


class AudioTrack(Strict):
    source_id: str | None = None
    normalize: bool = True


class Crop(Strict):
    cx: float = Field(0.5, ge=0, le=1)
    cy: float = Field(0.5, ge=0, le=1)
    scale: float = Field(1.0, ge=1.0, le=4.0)


class Segment(Strict):
    source_id: str
    in_: float = Field(alias="in", ge=0)
    out: float
    crop: Crop = Field(default_factory=Crop)

    @model_validator(mode="after")
    def _ordered(self) -> Segment:
        if self.out <= self.in_:
            raise ValueError(f"segment of {self.source_id}: out ({self.out}) must be after in ({self.in_})")
        return self

    def duration(self) -> float:
        return self.out - self.in_


class CaptionWord(Strict):
    text: str
    start: float
    end: float
    emphasis: bool = False


class CaptionLine(Strict):
    start: float
    end: float
    words: list[CaptionWord]


class Zoom(Strict):
    start: float
    end: float
    scale: float = Field(ge=1.0, le=1.6)


class OnScreenText(Strict):
    text: str
    start: float
    end: float
    position: Literal["top", "middle", "bottom"] = "top"


class Recipe(Strict):
    version: Literal[1] = 1
    style: StyleGuide
    output: Output
    sources: list[Source]
    audio: AudioTrack = Field(default_factory=AudioTrack)
    segments: list[Segment]
    captions: list[CaptionLine] = Field(default_factory=list)
    zooms: list[Zoom] = Field(default_factory=list)
    texts: list[OnScreenText] = Field(default_factory=list)

    @field_validator("segments")
    @classmethod
    def _not_empty(cls, segments: list[Segment]) -> list[Segment]:
        if not segments:
            raise ValueError("the recipe needs at least one segment")
        return segments

    @model_validator(mode="after")
    def _consistent(self) -> Recipe:
        sources = {s.id: s for s in self.sources}
        for segment in self.segments:
            source = sources.get(segment.source_id)
            if source is None:
                raise ValueError(f"segment points to unknown source {segment.source_id}")
            if segment.out > source.duration + 0.05:
                raise ValueError(
                    f"segment {segment.in_}-{segment.out} of {source.path} goes past the end ({source.duration})"
                )
        if self.audio.source_id is not None and self.audio.source_id not in sources:
            raise ValueError(f"audio points to unknown source {self.audio.source_id}")
        total = self.timeline_duration() + 0.05
        for name, spans in (("zoom", self.zooms), ("caption", self.captions), ("text", self.texts)):
            for span in spans:
                if span.start < 0 or span.end > total or span.end <= span.start:
                    raise ValueError(f"{name} {span.start}-{span.end} is outside the timeline (0-{total:.2f})")
        zooms = sorted(self.zooms, key=lambda z: z.start)
        for previous, current in zip(zooms, zooms[1:], strict=False):
            if current.start < previous.end:
                raise ValueError(f"zooms {previous.start}-{previous.end} and {current.start}-{current.end} overlap")
        return self

    def timeline_duration(self) -> float:
        return sum(s.duration() for s in self.segments)

    def source(self, source_id: str) -> Source:
        return next(s for s in self.sources if s.id == source_id)


# ---------------------------------------------------------------- first cut


def _source_id(index: int) -> str:
    letters = "abcdefghijklmnopqrstuvwxyz"
    return letters[index] if index < len(letters) else f"s{index}"


def _output_fps(media: list[MediaInfo]) -> int:
    rates = Counter(round(m.fps) for m in media if m.is_video and m.fps)
    common = rates.most_common(1)[0][0] if rates else 30
    return min((24, 25, 30, 60), key=lambda allowed: abs(allowed - common))


def recipe_init(
    media: list[MediaInfo],
    style: StyleGuide,
    report: TakesReport,
    padding: float = 0.05,
    offsets: dict[str, float] | None = None,
) -> Recipe:
    """A first cut Claude refines: the best take of each idea (in script order when there is a script,
    else in file order), each sentence trimmed of edge fillers, pauses between sentences removed."""
    offsets = offsets or {}
    ids = {m.path.name: _source_id(i) for i, m in enumerate(media)}
    durations = {m.path.name: m.duration for m in media}
    sources = [
        Source(
            id=ids[m.path.name],
            path=m.path.name,
            duration=m.duration,
            offset=offsets.get(m.path.name, 0.0),
            kind="video" if m.is_video else "audio",
            width=m.width,
            height=m.height,
            fps=round(m.fps, 3),
        )
        for m in media
    ]

    video_files = {m.path.name for m in media if m.is_video}
    # Sentences of an audio-only file (a separate mic) are never cut into the picture.
    report = TakesReport(
        sentences=[s for s in report.sentences if s.file in video_files],
        groups=report.groups,
        script_coverage=report.script_coverage,
        silences=report.silences,
    )
    by_id = {s.id: s for s in report.sentences}
    best_of = {}
    for group in report.groups:
        kept = [sid for sid in group.sentence_ids if sid in by_id]
        if kept:
            best = group.best if group.best in by_id else kept[-1]
            best_of.update({sid: best for sid in kept})
    if report.script_coverage:
        order = [
            best_of.get(sid, sid)
            for line in report.script_coverage
            for sid in [i for i in line["sentence_ids"] if i in by_id][:1]
        ]
    else:
        order = [s.id for s in report.sentences if best_of.get(s.id, s.id) == s.id]
    order = list(dict.fromkeys(order))

    segments: list[Segment] = []
    captions: list[CaptionLine] = []
    cursor = 0.0
    words_per_line = style.captions.words_per_line
    for sentence_id in order:
        sentence = by_id[sentence_id]
        kept = list(sentence.words)
        if style.pacing.cut_fillers:
            while kept and normalize(kept[0].text) in FILLERS:
                kept.pop(0)
            while kept and normalize(kept[-1].text) in FILLERS:
                kept.pop()
        if not kept:
            continue
        start = max(0.0, kept[0].start - padding)
        end = min(durations[sentence.file], kept[-1].end + padding)
        segments.append(Segment(source_id=ids[sentence.file], **{"in": round(start, 3)}, out=round(end, 3)))
        shift = cursor - start
        for i in range(0, len(kept), words_per_line):
            chunk = kept[i : i + words_per_line]
            line = [
                CaptionWord(text=w.text, start=round(w.start + shift, 3), end=round(w.end + shift, 3)) for w in chunk
            ]
            captions.append(CaptionLine(start=line[0].start, end=line[-1].end, words=line))
        cursor += end - start

    width, height = SIZES[style.format.aspect]
    mics = [ids[m.path.name] for m in media if not m.is_video]
    return Recipe(
        audio=AudioTrack(source_id=mics[0] if mics else None),
        style=style,
        output=Output(aspect=style.format.aspect, width=width, height=height, fps=_output_fps(media)),
        sources=sources,
        segments=segments,
        captions=captions,
    )
