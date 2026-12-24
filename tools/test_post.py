#!/usr/bin/env python3
"""Checks World::post.antialias and World::post.render_scale end to end with the post_smoketest program (a rolled box,
so its edges slant), comparing screenshots. Linux under xvfb-run with Mesa's software OpenGL, like test_ssao.py.
  antialias: with it on, the slanted edge has in-between pixels; off, it has (almost) none, and the flat parts of the
    picture are the same either way.
  render_scale 0.5 and 2: the box is where it is at 1 (and fills the same part of the window), also when the world is
    drawn into a rectangle of the window: nothing outside the rectangle changes.
Usage: test_post.py <path to thistle_post_smoketest>"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_screenshot import check, read_png  # noqa: E402
import test_screenshot  # noqa: E402


def shoot(exe, tmp, name, **env_extra):
    runner = []
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        runner = ["xvfb-run", "-a", "-s", "-screen 0 640x480x24"]
    shot = Path(tmp) / (name + ".png")
    env = dict(os.environ, THISTLE_SCREENSHOT=str(shot), THISTLE_SCREENSHOT_FRAME="4", LIBGL_ALWAYS_SOFTWARE="1")
    env.update({k: str(v) for k, v in env_extra.items()})
    r = subprocess.run(runner + [exe], env=env, capture_output=True, text=True, timeout=90)
    out = r.stdout + r.stderr
    ok = r.returncode == 0 and "[error]" not in out and "validation" not in out.lower()
    check(ok, f"{name}: runs, writes a screenshot, no errors (exit {r.returncode})")
    if not ok:
        print(out)
        test_screenshot.failures += 1 if r.returncode == 0 else 0
        return None
    return read_png(shot)


def near(a, b, tol):
    return all(abs(x - y) <= tol for x, y in zip(a[:3], b[:3]))


def box_bounds(px, w, h, background, region=None):
    """Bounding box of everything that isn't the background colour, optionally only inside region (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = region or (0, 0, w, h)
    xs, ys = [], []
    for y in range(y0, y1):
        for x in range(x0, x1):
            if not near(px[y][x], background, 20):
                xs.append(x)
                ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def main() -> int:
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not shutil.which("xvfb-run"):
        print("no display and no xvfb-run: skipping")
        return 0
    exe = sys.argv[1]
    with tempfile.TemporaryDirectory() as tmp:
        off = shoot(exe, tmp, "aa_off")
        on = shoot(exe, tmp, "aa_on", THISTLE_AA=1)
        if off is None or on is None:
            return 1
        w, h, a = off
        _, _, b = on
        face, bg = a[h // 2][w // 2], a[3][3]
        check(not near(face, bg, 40), f"the box ({face}) and the background ({bg}) differ")

        def between(px):
            return sum(1 for y in range(h) for x in range(w) if not near(px[y][x], face, 8) and not near(px[y][x], bg, 8))
        n_off, n_on = between(a), between(b)
        check(n_off <= 6, f"antialias off: the slanted edge is hard, {n_off} in-between pixels")
        check(n_on >= 40 and n_on > 8 * max(n_off, 1), f"antialias on: the edge gets in-between pixels ({n_on})")
        # away from edges nothing changes: a pixel with a flat 7x7 neighbourhood is the same either way
        def flat(px, x, y):
            return all(near(px[y + dy][x + dx], px[y][x], 2) for dy in range(-3, 4) for dx in range(-3, 4))
        changed = sum(1 for y in range(3, h - 3) for x in range(3, w - 3) if flat(a, x, y) and not near(a[y][x], b[y][x], 2))
        check(changed == 0, f"antialias leaves the flat parts of the picture alone ({changed} pixels changed)")

        base = shoot(exe, tmp, "scale_1")
        if base is None:
            return 1
        _, _, p1 = base
        bg = p1[3][3]
        ref = box_bounds(p1, w, h, bg)
        check(ref is not None and ref[2] - ref[0] > 60, f"the box is on screen at scale 1 ({ref})")
        for scale in (0.5, 2):
            got = shoot(exe, tmp, f"scale_{scale}", THISTLE_SCALE=scale)
            if got is None:
                continue
            gw, gh, px = got
            check((gw, gh) == (w, h), f"scale {scale}: the picture is still the window's size ({gw}x{gh})")
            bounds = box_bounds(px, w, h, bg)
            check(bounds is not None and all(abs(p - q) <= 4 for p, q in zip(bounds, ref)),
                  f"scale {scale}: the box covers the same part of the window ({bounds} vs {ref})")
            soft = between(px)
            check(soft > 2 * max(between(p1), 1) if scale < 1 else px != p1,
                  f"scale {scale}: it took effect (the picture isn't the scale 1 one; in-between pixels {soft} vs {between(p1)})")
            check(near(px[h // 2][w // 2], p1[h // 2][w // 2], 14), f"scale {scale}: the box's colour is the same ({px[h // 2][w // 2]} vs {p1[h // 2][w // 2]})")

        part = shoot(exe, tmp, "partial_1", THISTLE_PARTIAL=1)
        if part is None:
            return 1
        _, _, q1 = part
        outside_colour = q1[5][5]
        region = (80, 60, 240, 180)
        ref = box_bounds(q1, w, h, q1[65][85], region)  # inside the rectangle, relative to its own background
        check(ref is not None, f"drawn into a rectangle of the window, the box is inside it ({ref})")
        for scale in (0.5, 2):
            got = shoot(exe, tmp, f"partial_{scale}", THISTLE_PARTIAL=1, THISTLE_SCALE=scale)
            if got is None:
                continue
            _, _, px = got
            outside = [(x, y) for y in range(h) for x in range(w) if not (80 <= x < 240 and 60 <= y < 180)]
            bad = sum(1 for x, y in outside if not near(px[y][x], q1[y][x], 2))
            check(bad == 0, f"partial viewport, scale {scale}: nothing outside the rectangle changes ({bad} pixels did)")
            bounds = box_bounds(px, w, h, px[65][85], region)
            check(bounds is not None and ref is not None and all(abs(p - q) <= 4 for p, q in zip(bounds, ref)),
                  f"partial viewport, scale {scale}: the box is where it is at scale 1 ({bounds} vs {ref})")
    print(f"{test_screenshot.failures} failures")
    return 1 if test_screenshot.failures else 0


if __name__ == "__main__":
    sys.exit(main())
