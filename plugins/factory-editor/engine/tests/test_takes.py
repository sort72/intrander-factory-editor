import json

from fedit.takes import analyze
from fedit.transcribe import Transcript, Word


def words(text: str, start: float = 0.0, gap: float = 0.05, length: float = 0.3) -> list[Word]:
    found, t = [], start
    for token in text.split():
        found.append(Word(token, round(t, 3), round(t + length, 3)))
        t += length + gap
    return found


def transcript(file: str, *parts: tuple[str, float]) -> Transcript:
    all_words: list[Word] = []
    for text, start in parts:
        all_words += words(text, start)
    return Transcript(file, "es", all_words, "sha")


def test_sentences_split_on_pauses_and_punctuation():
    t = transcript("a.mp4", ("hola a todos.", 0.0), ("hoy hablamos de ventas", 1.2), ("y de pauta", 5.0))

    report = analyze([t], None, max_pause=0.35)

    assert [s.text for s in report.sentences] == ["hola a todos.", "hoy hablamos de ventas", "y de pauta"]
    assert report.sentences[0].file == "a.mp4"
    assert report.sentences[1].start == 1.2


def test_repeated_takes_group_by_similarity():
    t1 = transcript("a.mp4", ("hoy te voy a contar el secreto", 0.0), ("eh hoy te voy a contar el", 4.0))
    t2 = transcript("b.mp4", ("hoy te voy a contar el secreto.", 0.0))

    report = analyze([t1, t2], None)

    assert len(report.groups) == 1
    group = report.groups[0]
    assert len(group.sentence_ids) == 3
    best = next(s for s in report.sentences if s.id == group.best)
    assert best.file == "b.mp4"


def test_script_coverage_maps_lines_to_sentences():
    t = transcript("a.mp4", ("el primer paso es mostrar el problema", 0.0), ("luego das la solución", 4.0))
    script = "El primer paso es mostrar el problema.\nLuego das la solución.\nY cierras con una invitación."

    report = analyze([t], script)

    coverage = report.script_coverage
    assert [len(line["sentence_ids"]) for line in coverage] == [1, 1, 0]
    assert coverage[2]["text"] == "Y cierras con una invitación."


def test_fillers_detected():
    t = transcript("a.mp4", ("eh este o sea mmm vendemos", 0.0))

    report = analyze([t], None)

    assert report.sentences[0].filler_ratio > 0.5


def test_silences_reported_per_file():
    t = transcript("a.mp4", ("hola", 0.0), ("chao", 3.0))

    report = analyze([t], None)

    assert report.silences["a.mp4"] == [{"start": 0.3, "end": 3.0}]


def test_report_of_long_vsl_is_compact():
    import random

    vocabulary = (
        "vender pauta cliente oferta precio valor problema historia resultado método curso dinero tiempo".split()
    )
    rng = random.Random(7)
    parts = [(" ".join(rng.choice(vocabulary) for _ in range(8)), i * 4.0) for i in range(2400)]
    t = transcript("vsl.mp4", *parts)

    payload = json.dumps(analyze([t], None).to_dict())

    assert len(payload.encode()) < 400_000
    assert '"words"' not in payload
