"""Sentences, silences and repeated takes, so Claude can pick what to keep without reading every word."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field

import numpy as np
from rapidfuzz import fuzz, process

from fedit.transcribe import Transcript, Word

FILLERS = {"eh", "ehh", "em", "emm", "mm", "mmm", "este", "ah", "ehm", "pues"}
FILLER_BIGRAMS = {("o", "sea")}
SAME_TAKE = 80
SAME_TAKE_PARTIAL = 90
SCRIPT_MATCH = 75


@dataclass
class Sentence:
    id: str
    file: str
    start: float
    end: float
    text: str
    filler_ratio: float
    words: list[Word] = field(default_factory=list, repr=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "file": self.file,
            "start": round(self.start, 2),
            "end": round(self.end, 2),
            "text": self.text,
            "filler_ratio": round(self.filler_ratio, 2),
        }


@dataclass
class TakeGroup:
    id: str
    sentence_ids: list[str]
    best: str
    reason: str


@dataclass
class TakesReport:
    sentences: list[Sentence]
    groups: list[TakeGroup]
    script_coverage: list[dict]
    silences: dict[str, list[dict]]

    def to_dict(self) -> dict:
        """What Claude reads: sentences by file, no words, silences summed up."""
        files: dict[str, list[dict]] = {}
        for sentence in self.sentences:
            row = sentence.to_dict()
            del row["file"]
            if not row["filler_ratio"]:
                del row["filler_ratio"]
            files.setdefault(sentence.file, []).append(row)
        return {
            "files": files,
            "groups": [asdict(g) for g in self.groups],
            "script_coverage": self.script_coverage,
            "silences": {
                file: {"count": len(gaps), "seconds": round(sum(g["end"] - g["start"] for g in gaps), 1)}
                for file, gaps in self.silences.items()
            },
        }

    def to_full_dict(self) -> dict:
        """Everything, for .fedit/takes.json (the recipe's first cut reads it)."""
        return {
            "sentences": [s.to_dict() for s in self.sentences],
            "groups": [asdict(g) for g in self.groups],
            "script_coverage": self.script_coverage,
            "silences": self.silences,
        }


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


def filler_ratio(tokens: list[str]) -> float:
    if not tokens:
        return 0.0
    fillers, i = 0, 0
    while i < len(tokens):
        if i + 1 < len(tokens) and (tokens[i], tokens[i + 1]) in FILLER_BIGRAMS:
            fillers += 2
            i += 2
            continue
        fillers += tokens[i] in FILLERS
        i += 1
    return fillers / len(tokens)


def split_sentences(transcript: Transcript, max_pause: float, counter: list[int]) -> list[Sentence]:
    sentences: list[Sentence] = []
    current: list[Word] = []

    def close() -> None:
        if not current:
            return
        counter[0] += 1
        text = " ".join(w.text for w in current)
        tokens = normalize(text).split()
        sentences.append(
            Sentence(
                f"s{counter[0]}",
                transcript.file,
                current[0].start,
                current[-1].end,
                text,
                filler_ratio(tokens),
                list(current),
            )
        )
        current.clear()

    for word in transcript.words:
        if current and word.start - current[-1].end > max_pause:
            close()
        current.append(word)
        if word.text.rstrip().endswith((".", "?", "!", "…")):
            close()
    close()
    return sentences


def silences(transcript: Transcript, max_pause: float) -> list[dict]:
    gaps = []
    for previous, word in zip(transcript.words, transcript.words[1:], strict=False):
        if word.start - previous.end > max_pause:
            gaps.append({"start": round(previous.end, 2), "end": round(word.start, 2)})
    return gaps


def _groups(sentences: list[Sentence]) -> list[TakeGroup]:
    texts = [normalize(s.text) for s in sentences]
    parent = list(range(len(sentences)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    candidates = [i for i, t in enumerate(texts) if len(t.split()) >= 3]
    if len(candidates) > 1:
        chosen = [texts[i] for i in candidates]
        full = process.cdist(chosen, chosen, scorer=fuzz.ratio, score_cutoff=SAME_TAKE, workers=-1)
        partial = process.cdist(chosen, chosen, scorer=fuzz.partial_ratio, score_cutoff=SAME_TAKE_PARTIAL, workers=-1)
        lengths = np.array([len(t) for t in chosen])
        comparable = np.minimum.outer(lengths, lengths) >= 0.5 * np.maximum.outer(lengths, lengths)
        same = (full > 0) | ((partial > 0) & comparable)
        for a, b in np.argwhere(np.triu(same, 1)):
            parent[find(candidates[a])] = find(candidates[b])

    clusters: dict[int, list[int]] = {}
    for i in range(len(sentences)):
        clusters.setdefault(find(i), []).append(i)

    groups = []
    for members in clusters.values():
        if len(members) < 2:
            continue
        most = max(len(texts[i].split()) for i in members)
        complete = [i for i in members if len(texts[i].split()) >= 0.9 * most]
        # The cleanest complete take; among equals, the last one (speakers usually improve).
        best = min(complete, key=lambda i: (sentences[i].filler_ratio, -i))
        groups.append(
            TakeGroup(
                f"g{len(groups) + 1}",
                [sentences[i].id for i in members],
                sentences[best].id,
                "completa, con menos muletillas y la más reciente",
            )
        )
    return groups


def _coverage(script: str, sentences: list[Sentence]) -> list[dict]:
    lines = [line.strip() for line in script.splitlines() if line.strip()]
    texts = [normalize(s.text) for s in sentences]
    coverage = []
    for number, line in enumerate(lines, start=1):
        target = normalize(line)
        ids = [
            s.id
            for s, text in zip(sentences, texts, strict=True)
            if fuzz.ratio(target, text) >= SCRIPT_MATCH
            or (len(text) >= 0.5 * len(target) and fuzz.partial_ratio(target, text) >= SAME_TAKE_PARTIAL)
        ]
        coverage.append({"line": number, "text": line, "sentence_ids": ids})
    return coverage


def analyze(transcripts: list[Transcript], script: str | None, max_pause: float = 0.35) -> TakesReport:
    counter = [0]
    sentences = [s for t in transcripts for s in split_sentences(t, max_pause, counter)]
    return TakesReport(
        sentences=sentences,
        groups=_groups(sentences),
        script_coverage=_coverage(script, sentences) if script else [],
        silences={t.file: silences(t, max_pause) for t in transcripts},
    )
