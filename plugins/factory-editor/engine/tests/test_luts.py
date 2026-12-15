import pytest

from fedit.luts import NAMES, build_luts, transform


def test_luts_are_valid_cube_files(tmp_path):
    paths = build_luts(tmp_path)

    assert sorted(p.stem for p in paths) == sorted(NAMES)
    for path in paths:
        lines = path.read_text().splitlines()
        assert "LUT_3D_SIZE 33" in lines
        rows = [line for line in lines if line and line[0].isdigit()]
        assert len(rows) == 33**3
        assert all(0.0 <= float(v) <= 1.0 for v in rows[-1].split())


def test_neutral_is_identity():
    assert transform("neutral", 0.2, 0.5, 0.9) == pytest.approx((0.2, 0.5, 0.9))


def test_bw_has_no_color_and_warm_is_warmer():
    r, g, b = transform("bw", 0.8, 0.3, 0.1)
    assert r == pytest.approx(g) == pytest.approx(b)

    wr, _, wb = transform("warm-soft", 0.5, 0.5, 0.5)
    assert wr > wb
