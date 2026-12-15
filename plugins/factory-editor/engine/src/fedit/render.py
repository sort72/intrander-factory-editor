"""The recipe to an MP4 with one ffmpeg run, and key frames for Claude to look at."""

from __future__ import annotations

import shutil
from pathlib import Path

from fedit.captions_ass import build_ass
from fedit.doctor import FONTS_DIR, LUTS_DIR, gpu
from fedit.luts import build_luts
from fedit.media import run_ffmpeg, work_dir
from fedit.schemas import Crop, Recipe, Segment

ZOOM_EASE = 0.15
SAMPLE_RATE = 48000


def load(recipe_path: Path) -> Recipe:
    return Recipe.model_validate_json(Path(recipe_path).read_text(encoding="utf-8"))


def crop_box(width: int, height: int, aspect: float, crop: Crop) -> tuple[int, int, int, int]:
    """The region (x, y, w, h) of a width×height frame with the output's aspect, around (cx, cy), zoomed by scale."""
    if width / height > aspect:
        h, w = height, height * aspect
    else:
        w, h = width, width / aspect
    w, h = w / crop.scale, h / crop.scale
    w, h = round(w / 2) * 2, round(h / 2) * 2
    x = min(max(crop.cx * width - w / 2, 0), width - w)
    y = min(max(crop.cy * height - h / 2, 0), height - h)
    return int(x), int(y), w, h


def _prepare_assets(folder: Path, recipe: Recipe) -> tuple[str, str]:
    """Copies fonts and the LUT into .fedit so the filter graph uses short relative paths (no drive colons,
    spaces or accents to escape)."""
    work = work_dir(folder)
    fonts = work / "fonts"
    fonts.mkdir(exist_ok=True)
    for font in FONTS_DIR.glob("*.ttf"):
        target = fonts / font.name
        if not target.exists():
            shutil.copyfile(font, target)
    luts = work / "luts"
    lut_name = f"{recipe.style.color.lut}.cube"
    source_lut = LUTS_DIR / lut_name
    if not source_lut.exists():
        build_luts(LUTS_DIR)
    luts.mkdir(exist_ok=True)
    shutil.copyfile(source_lut, luts / lut_name)
    (work / "captions.ass").write_text(build_ass(recipe), encoding="utf-8")
    return ".fedit/fonts", f".fedit/luts/{lut_name}"


def _zoom_expression(recipe: Recipe) -> str | None:
    if not recipe.zooms:
        return None
    terms = []
    for zoom in recipe.zooms:
        s, e, extra = zoom.start, zoom.end, zoom.scale - 1
        terms.append(
            f"between(it,{s:.3f},{e:.3f})*{extra:.4f}*min(1,(it-{s:.3f})/{ZOOM_EASE})*min(1,({e:.3f}-it)/{ZOOM_EASE})"
        )
    return "1+" + "+".join(terms)


def assign_inputs(recipe: Recipe) -> tuple[list[str], list[int], list[int]]:
    """The ffmpeg inputs (source ids, in order) and the input each segment's video and audio read from.

    Segments that move forward through a file share one input, decoded once. A segment that starts before the
    previous one from that input ended gets a new input: reading backwards from one input would make ffmpeg hold
    every decoded frame in between (gigabytes on a long VSL cut out of order).
    """
    paths: list[str] = []
    video_ends: dict[str, tuple[int, float]] = {}
    audio_ends: dict[str, tuple[int, float]] = {}
    video: list[int] = []
    audio: list[int] = []

    def take(trackers: dict[str, tuple[int, float]], source_id: str, start: float, end: float) -> int:
        current = trackers.get(source_id)
        if current is not None and start >= current[1] - 1e-3:
            index = current[0]
        else:
            index = len(paths)
            paths.append(source_id)
        trackers[source_id] = (index, end)
        return index

    for segment in recipe.segments:
        index = take(video_ends, segment.source_id, segment.in_, segment.out)
        video.append(index)
        audio_id = recipe.audio.source_id or segment.source_id
        if audio_id == segment.source_id:
            audio.append(index)
            continue
        start = segment.in_ + recipe.source(segment.source_id).offset - recipe.source(audio_id).offset
        audio.append(take(audio_ends, audio_id, start, start + segment.duration()))
    return paths, video, audio


def _segment_video(index: int, input_index: int, segment: Segment, recipe: Recipe, width: int, height: int) -> str:
    source = recipe.source(segment.source_id)
    out_aspect = recipe.output.width / recipe.output.height
    x, y, w, h = crop_box(source.width or width, source.height or height, out_aspect, segment.crop)
    return (
        f"[{input_index}:v]trim=start={segment.in_:.3f}:end={segment.out:.3f},setpts=PTS-STARTPTS,"
        f"fps={recipe.output.fps},crop={w}:{h}:{x}:{y},scale={width}:{height}:flags=lanczos,setsar=1,format=yuv420p[v{index}]"
    )


def _segment_audio(index: int, input_index: int, segment: Segment, recipe: Recipe, has_audio: dict[str, bool]) -> str:
    video_source = recipe.source(segment.source_id)
    duration = segment.duration()
    audio_id = recipe.audio.source_id or segment.source_id
    audio_source = recipe.source(audio_id)
    start = segment.in_ + video_source.offset - audio_source.offset
    tail = f"aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[a{index}]"
    if not has_audio.get(audio_id, False) or start <= -duration:
        return f"anullsrc=r={SAMPLE_RATE}:cl=stereo,atrim=duration={duration:.3f},{tail}"
    if start < 0:
        # The audio file starts inside the segment (after sync): silence first, then what it recorded.
        delay = round(-start * 1000)
        return (
            f"[{input_index}:a]atrim=start=0.000:duration={duration + start:.3f},asetpts=PTS-STARTPTS,"
            f"adelay={delay}:all=1,apad=whole_dur={duration:.3f},{tail}"
        )
    return f"[{input_index}:a]atrim=start={start:.3f}:duration={duration:.3f},asetpts=PTS-STARTPTS,{tail}"


def build_graph(
    recipe: Recipe,
    inputs: tuple[list[int], list[int]],
    has_audio: dict[str, bool],
    fonts: str,
    lut: str,
    width: int,
    height: int,
) -> str:
    video_inputs, audio_inputs = inputs
    chains = []
    for i, segment in enumerate(recipe.segments):
        chains.append(_segment_video(i, video_inputs[i], segment, recipe, width, height))
        chains.append(_segment_audio(i, audio_inputs[i], segment, recipe, has_audio))
    pairs = "".join(f"[v{i}][a{i}]" for i in range(len(recipe.segments)))
    chains.append(f"{pairs}concat=n={len(recipe.segments)}:v=1:a=1[vc][ac]")

    video = "[vc]"
    zoom = _zoom_expression(recipe)
    if zoom:
        chains.append(
            f"{video}zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={width}x{height}"
            f":fps={recipe.output.fps}[vz]"
        )
        video = "[vz]"
    intensity = recipe.style.color.intensity
    if recipe.style.color.lut != "neutral" and intensity > 0:
        chains.append(
            f"{video}split[vo][vl];[vl]lut3d=file={lut}:interp=tetrahedral[vg];"
            f"[vo][vg]blend=all_mode=normal:all_opacity={intensity:.2f}[vcol]"
        )
        video = "[vcol]"
    chains.append(f"{video}subtitles=filename=.fedit/captions.ass:fontsdir={fonts},format=yuv420p[vout]")
    audio = "[ac]"
    # loudnorm turns pure digital silence into NaN: only normalize when some audio exists.
    if recipe.audio.normalize and any(has_audio.values()):
        chains.append(f"{audio}loudnorm=I=-14:TP=-1.5:LRA=11,aresample={SAMPLE_RATE}[aout]")
    else:
        chains.append(f"{audio}anull[aout]")
    return ";\n".join(chains)


def render(recipe_path: Path, draft: bool = False) -> Path:
    recipe_path = Path(recipe_path).resolve()
    folder = recipe_path.parent
    recipe = load(recipe_path)
    fonts, lut = _prepare_assets(folder, recipe)

    from fedit.media import probe

    paths, video_inputs, audio_inputs = assign_inputs(recipe)
    has_audio = {source_id: probe(folder / recipe.source(source_id).path).has_audio for source_id in set(paths)}

    width, height = recipe.output.width, recipe.output.height
    if draft:
        width, height = width // 4 * 2, height // 4 * 2
    graph = build_graph(recipe, (video_inputs, audio_inputs), has_audio, fonts, lut, width, height)
    script = work_dir(folder) / "graph.txt"
    script.write_text(graph, encoding="utf-8")

    args = ["-y", "-loglevel", "error"]
    for source_id in paths:
        args += ["-i", recipe.source(source_id).path]
    args += ["-/filter_complex", ".fedit/graph.txt", "-map", "[vout]", "-map", "[aout]"]
    if draft:
        args += ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "28"]
    elif gpu() == "cuda" and _has_nvenc():
        args += ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "21", "-b:v", "0"]
    else:
        args += ["-c:v", "libx264", "-preset", "medium", "-crf", "20"]
    out_name = "borrador.mp4" if draft else "final.mp4"
    args += ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out_name]
    _run_in(folder, args)
    return folder / out_name


def _has_nvenc() -> bool:
    try:
        return "h264_nvenc" in run_ffmpeg(["-hide_banner", "-encoders"])
    except Exception:
        return False


def _run_in(folder: Path, args: list[str]) -> None:
    import os

    previous = Path.cwd()
    os.chdir(folder)
    try:
        run_ffmpeg(args)
    finally:
        os.chdir(previous)


def frames(recipe_path: Path, per_segment: int = 2) -> list[Path]:
    """Frames of each segment with its crop applied, small, for Claude to check the framing."""
    recipe_path = Path(recipe_path).resolve()
    folder = recipe_path.parent
    recipe = load(recipe_path)
    target = work_dir(folder) / "frames"
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir()
    out_aspect = recipe.output.width / recipe.output.height
    found = []
    sizes: dict[str, tuple[int, int]] = {}
    for i, segment in enumerate(recipe.segments):
        source = recipe.source(segment.source_id)
        if segment.source_id not in sizes:
            width, height = source.width, source.height
            if not width or not height:
                from fedit.media import probe

                info = probe(folder / source.path)
                width, height = info.width, info.height
            sizes[segment.source_id] = (width, height)
        x, y, w, h = crop_box(*sizes[segment.source_id], out_aspect, segment.crop)
        for n in range(per_segment):
            at = segment.in_ + segment.duration() * (n + 1) / (per_segment + 1)
            path = target / f"{i + 1:03d}-{n + 1}.jpg"
            run_ffmpeg(
                [
                    "-y",
                    "-loglevel",
                    "error",
                    "-ss",
                    f"{at:.3f}",
                    "-i",
                    str(folder / source.path),
                    "-frames:v",
                    "1",
                    "-vf",
                    f"crop={w}:{h}:{x}:{y},scale=-2:480",
                    "-q:v",
                    "4",
                    str(path),
                ]
            )
            found.append(path)
    return found
