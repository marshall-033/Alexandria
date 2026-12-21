#!/usr/bin/env python3
"""Render alexandria-logo.svg to PNG for APK / favicon fallbacks."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SVG = ROOT / "frontend/public/alexandria-logo.svg"
OUTS = [
    ROOT / "frontend/public/alexandria-logo.png",
    ROOT / "frontend/android/app/src/main/assets/public/alexandria-logo.png",
]


def render_with_qlmanage(svg: Path, png: Path, size: int = 512) -> bool:
    tmp = png.with_suffix(".tmp.png")
    try:
        subprocess.run(
            ["qlmanage", "-t", "-s", str(size), "-o", str(tmp.parent), str(svg)],
            check=True,
            capture_output=True,
        )
        produced = tmp.parent / f"{svg.name}.png"
        if produced.exists():
            produced.replace(png)
            return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    return False


def main() -> int:
    if not SVG.exists():
        print(f"Missing {SVG}", file=sys.stderr)
        return 1
    ok = False
    for out in OUTS:
        out.parent.mkdir(parents=True, exist_ok=True)
        if render_with_qlmanage(SVG, out):
            ok = True
            print(f"Wrote {out}")
    if not ok:
        print("PNG render skipped — use alexandria-logo.svg in browser", file=sys.stderr)
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
