#!/usr/bin/env python3
"""Checks World::post.ssao end to end: runs the ssao_smoketest program with ambient occlusion off and on, and compares
the two screenshots. Where the box meets the floor must come out darker with it on, and the far, flat floor and the
sky must not change. Linux under xvfb-run with Mesa's software OpenGL, like test_screenshot.py.
Usage: test_ssao.py <path to thistle_ssao_smoketest>"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_screenshot import check, read_png  # noqa: E402
import test_screenshot  # noqa: E402


def shoot(exe, tmp, name, ssao):
    runner = []
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        runner = ["xvfb-run", "-a", "-s", "-screen 0 640x480x24"]
    shot = Path(tmp) / name
    env = dict(os.environ, THISTLE_SCREENSHOT=str(shot), THISTLE_SCREENSHOT_FRAME="4", LIBGL_ALWAYS_SOFTWARE="1")
    if ssao:
        env["THISTLE_SSAO"] = "1"
    r = subprocess.run(runner + [exe], env=env, capture_output=True, text=True, timeout=90)
    check(r.returncode == 0, f"{name}: runs and writes a screenshot (exit {r.returncode})")
    if r.returncode != 0 or "[error]" in r.stdout + r.stderr or "validation" in (r.stdout + r.stderr).lower():
        print(r.stdout + r.stderr)
        test_screenshot.failures += 1
        return None
    return read_png(shot)


def luma(p):
    return 0.2126 * p[0] + 0.7152 * p[1] + 0.0722 * p[2]


def main() -> int:
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not shutil.which("xvfb-run"):
        print("no display and no xvfb-run: skipping")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        off = shoot(sys.argv[1], tmp, "off.png", False)
        on = shoot(sys.argv[1], tmp, "on.png", True)
        if off is None or on is None:
            return 1
        w, h, a = off
        _, _, b = on
        diffs = [(luma(a[y][x]) - luma(b[y][x]), x, y) for y in range(h) for x in range(w)]
        darkest = max(diffs)
        check(darkest[0] > 15, f"somewhere gets clearly darker with ssao on (by {darkest[0]:.0f} of 255, at {darkest[1]},{darkest[2]})")
        far = [d for d, x, y in diffs if y < h // 8]
        check(all(abs(d) < 3 for d in far), "the top of the picture (sky and far floor) doesn't change")
        brighter = max(-d for d, _, _ in diffs)
        check(brighter < 8, f"nothing gets brighter (at most {brighter:.0f})")
    print(f"{test_screenshot.failures} failures")
    return 1 if test_screenshot.failures else 0


if __name__ == "__main__":
    sys.exit(main())
