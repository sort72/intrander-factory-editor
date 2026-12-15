from fedit.captions_ass import build_ass
from fedit.schemas import CaptionLine, CaptionWord, Recipe, StyleGuide


def recipe(**style_changes) -> Recipe:
    style = StyleGuide.default("9:16")
    captions = style.captions.model_validate({**style.captions.model_dump(), **style_changes})
    style = style.model_copy(update={"captions": captions})
    return Recipe(
        style=style,
        output={"aspect": "9:16", "width": 1080, "height": 1920, "fps": 30},
        sources=[{"id": "a", "path": "a.mp4", "duration": 10}],
        segments=[{"source_id": "a", "in": 0, "out": 5}],
        captions=[
            CaptionLine(
                start=0.0,
                end=1.5,
                words=[
                    CaptionWord(text="hola", start=0.0, end=0.4),
                    CaptionWord(text="a", start=0.5, end=0.6),
                    CaptionWord(text="todos", start=0.7, end=1.5),
                ],
            )
        ],
        texts=[{"text": "3 errores al vender", "start": 0.0, "end": 2.0, "position": "top"}],
    )


def dialogue_lines(ass: str) -> list[str]:
    return [line for line in ass.splitlines() if line.startswith("Dialogue:")]


def test_ass_highlights_the_spoken_word():
    ass = build_ass(recipe())
    lines = [line for line in dialogue_lines(ass) if ",Caption," in line]

    assert len(lines) == 3
    # #FFD400 in ASS order (BGR): 00D4FF
    assert "{\\c&H00D4FF&}TODOS" in lines[2]
    assert "{\\c&H00D4FF&}HOLA" in lines[0]
    assert "0:00:00.70" in lines[2]


def test_ass_without_highlight_writes_one_event_per_line():
    ass = build_ass(recipe(highlight={"mode": "none", "color": "#FFD400"}))

    lines = [line for line in dialogue_lines(ass) if ",Caption," in line]
    assert len(lines) == 1
    assert lines[0].endswith("HOLA A TODOS")


def test_ass_respects_lowercase_and_font():
    ass = build_ass(recipe(uppercase=False, font="Poppins", weight="black"))

    assert "Style: Caption,Poppins Black," in ass
    assert "hola" in ass


def test_ass_position_and_size_follow_the_style():
    top = build_ass(recipe(position="top", size="large"))
    bottom = build_ass(recipe(position="bottom", size="small"))

    top_style = next(line for line in top.splitlines() if line.startswith("Style: Caption,"))
    bottom_style = next(line for line in bottom.splitlines() if line.startswith("Style: Caption,"))
    assert top_style.split(",")[18] == "8"  # alignment: top center
    assert bottom_style.split(",")[18] == "2"
    assert int(top_style.split(",")[2]) > int(bottom_style.split(",")[2])


def test_ass_writes_on_screen_texts():
    ass = build_ass(recipe())

    assert any(",Text," in line and line.endswith("3 errores al vender") for line in dialogue_lines(ass))


def test_ass_disabled_captions_keep_texts():
    ass = build_ass(recipe(enabled=False))

    assert not [line for line in dialogue_lines(ass) if ",Caption," in line]
    assert [line for line in dialogue_lines(ass) if ",Text," in line]
