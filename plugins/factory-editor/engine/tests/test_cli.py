import json

from fedit.cli import main


def test_a_bad_recipe_answers_json_not_a_traceback(tmp_path, capsys):
    bad = tmp_path / "receta.json"
    bad.write_text('{"segments": "no"}', encoding="utf-8")

    code = main(["render", str(bad)])

    answer = json.loads(capsys.readouterr().out)
    assert code == 2 and answer["ok"] is False and "receta" in answer["error"].lower()
