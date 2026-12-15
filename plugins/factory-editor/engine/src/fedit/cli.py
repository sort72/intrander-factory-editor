"""The fedit command: one JSON object on stdout, messages on stderr."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from fedit import doctor as doctor_module
from fedit.media import FfmpegError, probe_folder

COMMANDS: dict[str, Callable[[argparse.Namespace], dict]] = {}


class UsageError(ValueError):
    """Bad input: exit code 2."""


def command(name: str):
    def register(handler: Callable[[argparse.Namespace], dict]):
        COMMANDS[name] = handler
        return handler

    return register


@command("doctor")
def _doctor(_: argparse.Namespace) -> dict:
    return doctor_module.doctor()


@command("setup")
def _setup(_: argparse.Namespace) -> dict:
    return doctor_module.setup()


@command("probe")
def _probe(args: argparse.Namespace) -> dict:
    return {"files": [info.to_dict() for info in probe_folder(Path(args.folder))]}


@command("transcribe")
def _transcribe(args: argparse.Namespace) -> dict:
    from fedit.transcribe import transcribe_folder

    transcripts = transcribe_folder(Path(args.folder), language=args.language)
    return {
        "files": [
            {"file": t.file, "words": len(t.words), "seconds": round(t.words[-1].end, 1) if t.words else 0}
            for t in transcripts
        ]
    }


@command("takes")
def _takes(args: argparse.Namespace) -> dict:
    from fedit.media import work_dir
    from fedit.takes import analyze
    from fedit.transcribe import load_transcripts

    folder = Path(args.folder)
    transcripts = load_transcripts(folder)
    if not transcripts:
        raise UsageError("No hay transcripciones: corre primero `fedit transcribe`.")
    script = Path(args.script).read_text(encoding="utf-8") if args.script else None
    report = analyze(transcripts, script, max_pause=args.max_pause)
    (work_dir(folder) / "takes.json").write_text(
        json.dumps(report.to_full_dict(), ensure_ascii=False), encoding="utf-8"
    )
    return report.to_dict()


def _load_style(value: str | None):
    from fedit.schemas import StyleGuide

    if not value:
        return StyleGuide.default("9:16")
    text = Path(value).read_text(encoding="utf-8")
    try:
        return StyleGuide.model_validate_json(text)
    except Exception as error:
        raise UsageError(f"Estilo inválido: {error}") from error


@command("recipe")
def _recipe(args: argparse.Namespace) -> dict:
    from pydantic import ValidationError

    from fedit.schemas import Recipe, recipe_init
    from fedit.takes import analyze
    from fedit.transcribe import load_transcripts

    if args.action == "validate":
        try:
            recipe = Recipe.model_validate_json(Path(args.target).read_text(encoding="utf-8"))
        except ValidationError as error:
            raise UsageError(str(error)) from error
        return {"valid": True, "duration": round(recipe.timeline_duration(), 2), "segments": len(recipe.segments)}

    folder = Path(args.target)
    style = _load_style(args.style)
    transcripts = load_transcripts(folder)
    if not transcripts:
        raise UsageError("No hay transcripciones: corre primero `fedit transcribe`.")
    script = Path(args.script).read_text(encoding="utf-8") if args.script else None
    report = analyze(transcripts, script, max_pause=style.pacing.max_pause_ms / 1000)
    sync_file = folder / ".fedit" / "sync.json"
    offsets = json.loads(sync_file.read_text(encoding="utf-8")).get("offsets", {}) if sync_file.exists() else {}
    recipe = recipe_init(probe_folder(folder), style, report, offsets=offsets)
    out = folder / args.out
    out.write_text(recipe.model_dump_json(by_alias=True, indent=2), encoding="utf-8")
    return {"recipe": str(out), "duration": round(recipe.timeline_duration(), 2), "segments": len(recipe.segments)}


@command("schema")
def _schema(args: argparse.Namespace) -> dict:
    from fedit.schemas import Recipe, StyleGuide

    target = Path(args.out)
    target.mkdir(parents=True, exist_ok=True)
    for name, model in (("style-guide.v1.json", StyleGuide), ("recipe.v1.json", Recipe)):
        schema = model.model_json_schema(by_alias=True)
        (target / name).write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"written": ["style-guide.v1.json", "recipe.v1.json"]}


@command("render")
def _render(args: argparse.Namespace) -> dict:
    from fedit.render import render

    out = render(Path(args.recipe), draft=args.draft)
    return {"video": str(out)}


@command("frames")
def _frames(args: argparse.Namespace) -> dict:
    from fedit.render import frames

    return {"frames": [str(p) for p in frames(Path(args.recipe), per_segment=args.per_segment)]}


@command("export")
def _export(args: argparse.Namespace) -> dict:
    from fedit.export_premiere import export

    return export(Path(args.recipe))


@command("sync")
def _sync(args: argparse.Namespace) -> dict:
    from fedit.sync import sync_folder

    return sync_folder(Path(args.folder), reference=args.reference)


@command("luts")
def _luts(_: argparse.Namespace) -> dict:
    from fedit.doctor import LUTS_DIR
    from fedit.luts import build_luts

    return {"luts": [p.name for p in build_luts(LUTS_DIR)]}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fedit", description="Factory editing engine")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="What this machine has")
    sub.add_parser("setup", help="Install what is missing")
    probe = sub.add_parser("probe", help="Media files of a folder")
    probe.add_argument("folder")
    transcribe = sub.add_parser("transcribe", help="Word-by-word transcripts, cached in .fedit/transcripts")
    transcribe.add_argument("folder")
    transcribe.add_argument("--language", default="es")
    takes = sub.add_parser("takes", help="Sentences, repeated takes, script coverage and silences")
    takes.add_argument("folder")
    takes.add_argument("--script", help="A text file with the approved script, one line per idea")
    takes.add_argument("--max-pause", type=float, default=0.35)
    recipe = sub.add_parser("recipe", help="init: first cut into receta.json; validate: check a recipe")
    recipe.add_argument("action", choices=["init", "validate"])
    recipe.add_argument("target", help="the folder (init) or the recipe file (validate)")
    recipe.add_argument("--style", help="a style guide JSON file (from Factory)")
    recipe.add_argument("--script", help="a text file with the approved script")
    recipe.add_argument("--out", default="receta.json")
    render = sub.add_parser("render", help="The recipe to final.mp4 (or borrador.mp4 with --draft)")
    render.add_argument("recipe")
    render.add_argument("--draft", action="store_true")
    frames = sub.add_parser("frames", help="Key frames of each segment with its crop, in .fedit/frames")
    frames.add_argument("recipe")
    frames.add_argument("--per-segment", type=int, default=2)
    export = sub.add_parser("export", help="premiere.xml, subtitulos.srt and the LUT next to the recipe")
    export.add_argument("recipe")
    sync = sub.add_parser("sync", help="Offsets of every file against a reference camera or mic, by audio")
    sync.add_argument("folder")
    sync.add_argument("--reference", required=True, help="the file the others are lined up to")
    sub.add_parser("luts", help="Rebuild the LUT files")
    schema = sub.add_parser("schema", help="Export the JSON schemas")
    schema.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "schemas"))
    return parser


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        result = COMMANDS[args.command](args)
    except UsageError as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 2
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc']) or 'receta'}: {item['msg']}" for item in error.errors()[:5]
        )
        print(json.dumps({"ok": False, "error": f"La receta no es válida: {problems}"}, ensure_ascii=False))
        return 2
    except (FfmpegError, FileNotFoundError, RuntimeError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, **result}, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
