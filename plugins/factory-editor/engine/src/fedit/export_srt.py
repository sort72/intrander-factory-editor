"""The captions as SRT (Premiere and CapCut import it as a caption track)."""

from __future__ import annotations

from fedit.schemas import Recipe


def srt_time(seconds: float) -> str:
    millis = int(round(max(0.0, seconds) * 1000))
    hours, rest = divmod(millis, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def build_srt(recipe: Recipe) -> str:
    upper = recipe.style.captions.uppercase
    blocks = []
    for number, line in enumerate(recipe.captions, start=1):
        text = " ".join(w.text for w in line.words)
        blocks.append(f"{number}\n{srt_time(line.start)} --> {srt_time(line.end)}\n{text.upper() if upper else text}\n")
    return "\n".join(blocks)
