"""Captions and on-screen texts as an ASS file that ffmpeg (libass) burns into the video."""

from __future__ import annotations

from fedit.schemas import CaptionLine, Recipe

SIZE_FACTOR = {"small": 0.055, "medium": 0.075, "large": 0.095}
ALIGNMENT = {"bottom": 2, "middle": 5, "top": 8}
# The family name each font file declares, by weight.
FAMILY = {
    ("Montserrat", "regular"): ("Montserrat", 0),
    ("Montserrat", "bold"): ("Montserrat", -1),
    ("Montserrat", "black"): ("Montserrat Black", 0),
    ("Poppins", "regular"): ("Poppins", 0),
    ("Poppins", "bold"): ("Poppins", -1),
    ("Poppins", "black"): ("Poppins Black", 0),
    ("Inter", "regular"): ("Inter", 0),
    ("Inter", "bold"): ("Inter", -1),
    ("Inter", "black"): ("Inter", -1),
}


def ass_color(hex_color: str, alpha: int = 0) -> str:
    """#RRGGBB to ASS &HAABBGGRR."""
    value = hex_color.lstrip("#")
    r, g, b = value[0:2], value[2:4], value[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def inline_color(hex_color: str) -> str:
    value = hex_color.lstrip("#")
    return f"&H{value[4:6]}{value[2:4]}{value[0:2]}&".upper()


def timestamp(seconds: float) -> str:
    seconds = max(0.0, seconds)
    centis = int(round(seconds * 100))
    hours, rest = divmod(centis, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def _family(font: str, weight: str) -> tuple[str, int]:
    return FAMILY.get((font, weight), (font, -1 if weight != "regular" else 0))


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", " ")


def _line_events(line: CaptionLine, recipe: Recipe) -> list[str]:
    style = recipe.style.captions
    words = [_escape(w.text.upper() if style.uppercase else w.text) for w in line.words]
    base = inline_color(style.color)
    hl = inline_color(style.highlight.color)
    mode = style.highlight.mode

    def tagged(index: int) -> str:
        parts = []
        for i, word in enumerate(words):
            emphasized = line.words[i].emphasis
            if i == index and mode == "color":
                parts.append(f"{{\\c{hl}}}{word}{{\\c{base}}}")
            elif i == index and mode == "box":
                parts.append(f"{{\\3c{hl}\\bord14}}{word}{{\\3c&H000000&\\bord{4 if style.outline else 0}}}")
            elif i == index and mode == "scale":
                parts.append(f"{{\\fscx118\\fscy118}}{word}{{\\fscx100\\fscy100}}")
            elif emphasized:
                parts.append(f"{{\\c{hl}}}{word}{{\\c{base}}}")
            else:
                parts.append(word)
        return " ".join(parts)

    if mode == "none":
        return [f"Dialogue: 0,{timestamp(line.start)},{timestamp(line.end)},Caption,,0,0,0,,{tagged(-1)}"]
    events = []
    for i, word in enumerate(line.words):
        start = word.start if i else line.start
        end = line.words[i + 1].start if i + 1 < len(line.words) else line.end
        if end > start:
            events.append(f"Dialogue: 0,{timestamp(start)},{timestamp(end)},Caption,,0,0,0,,{tagged(i)}")
    return events


def build_ass(recipe: Recipe) -> str:
    width, height = recipe.output.width, recipe.output.height
    style = recipe.style.captions
    base = min(width, height)
    family, bold = _family(style.font, style.weight)
    size = round(base * SIZE_FACTOR[style.size])
    margin = round(height * (0.18 if style.position == "bottom" and height > width else 0.08))
    outline, shadow = (4, 0) if style.outline else (0, 2)
    text_family, _ = _family(style.font, "black")
    text_size = round(base * 0.065)

    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        f"Style: Caption,{family},{size},{ass_color(style.color)},{ass_color(style.highlight.color)},&H00000000,"
        f"&H80000000,{bold},0,0,0,100,100,0,0,1,{outline},{shadow},{ALIGNMENT[style.position]},60,60,{margin},1",
        f"Style: Text,{text_family},{text_size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H99000000,-1,0,0,0,100,100,0,0,3,"
        f"12,0,8,80,80,{round(height * 0.1)},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    events: list[str] = []
    if style.enabled:
        for line in recipe.captions:
            events += _line_events(line, recipe)
    for text in recipe.texts:
        tag = f"{{\\an{ALIGNMENT[text.position]}}}"
        events.append(
            f"Dialogue: 1,{timestamp(text.start)},{timestamp(text.end)},Text,,0,0,0,,{tag}{_escape(text.text)}"
        )
    return "\n".join(header + events) + "\n"
