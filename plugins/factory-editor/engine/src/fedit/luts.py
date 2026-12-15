"""The six color looks, computed in code (no third-party LUT licenses)."""

from __future__ import annotations

from pathlib import Path

NAMES = ("neutral", "warm-soft", "cool-clean", "high-contrast", "film-fade", "bw")
SIZE = 33


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))


def _luma(r: float, g: float, b: float) -> float:
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _saturate(r: float, g: float, b: float, amount: float) -> tuple[float, float, float]:
    y = _luma(r, g, b)
    return y + (r - y) * amount, y + (g - y) * amount, y + (b - y) * amount


def _contrast(value: float, amount: float) -> float:
    # A soft S-curve around mid gray.
    return 0.5 + (value - 0.5) * amount


def transform(name: str, r: float, g: float, b: float) -> tuple[float, float, float]:
    if name == "neutral":
        out = (r, g, b)
    elif name == "warm-soft":
        r, g, b = r * 1.05 + 0.01, g * 1.01, b * 0.92
        out = tuple(_contrast(v, 0.95) for v in _saturate(r, g, b, 1.05))
    elif name == "cool-clean":
        r, g, b = r * 0.95, g * 1.0, b * 1.06 + 0.01
        out = tuple(_contrast(v, 1.05) for v in (r, g, b))
    elif name == "high-contrast":
        out = tuple(_contrast(v, 1.22) for v in _saturate(r, g, b, 1.15))
    elif name == "film-fade":
        r, g, b = _saturate(r, g, b, 0.85)
        out = (0.06 + r * 0.88 + 0.01, 0.06 + g * 0.88, 0.05 + b * 0.86)
    elif name == "bw":
        y = _contrast(_luma(r, g, b), 1.1)
        out = (y, y, y)
    else:
        raise ValueError(f"unknown LUT {name}")
    return tuple(_clamp(v) for v in out)  # type: ignore[return-value]


def build_luts(out_dir: Path) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    steps = [i / (SIZE - 1) for i in range(SIZE)]
    for name in NAMES:
        lines = [f'TITLE "{name}"', f"LUT_3D_SIZE {SIZE}", "DOMAIN_MIN 0 0 0", "DOMAIN_MAX 1 1 1"]
        # .cube order: red changes fastest, then green, then blue.
        for b in steps:
            for g in steps:
                for r in steps:
                    lines.append("{:.6f} {:.6f} {:.6f}".format(*transform(name, r, g, b)))
        path = out_dir / f"{name}.cube"
        path.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
        paths.append(path)
    return paths
