"""The fedit command: one JSON object on stdout, messages on stderr."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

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
    return parser


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        result = COMMANDS[args.command](args)
    except UsageError as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 2
    except (FfmpegError, FileNotFoundError, RuntimeError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, **result}, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
