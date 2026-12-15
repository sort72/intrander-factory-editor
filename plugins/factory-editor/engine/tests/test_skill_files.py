import re
from pathlib import Path

from fedit.cli import build_parser

SKILL_DIR = Path(__file__).resolve().parents[2] / "skills" / "editar"


def subcommands() -> set[str]:
    parser = build_parser()
    action = next(a for a in parser._actions if a.dest == "command")
    return set(action.choices)


def test_skill_frontmatter_names_the_skill():
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    front = text.split("---")[1]

    assert re.search(r"^name: editar$", front, re.M)
    assert re.search(r"^description: .{40,}", front, re.M)


def test_every_fedit_command_the_playbook_names_exists():
    named = set(re.findall(r"fedit ([a-z]+)", (SKILL_DIR / "playbook.md").read_text(encoding="utf-8")))

    assert named, "the playbook names no command"
    assert named <= subcommands()


def test_playbook_has_a_version_line():
    first = (SKILL_DIR / "playbook.md").read_text(encoding="utf-8").splitlines()[0]

    assert re.fullmatch(r"version: \d+", first)
