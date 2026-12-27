#!/usr/bin/env python3
"""Checks the parts of the `thistle` CLI the Thistle Editor relies on:
`new` (with --template and --with) and `init`. Run by ctest as cli_smoketest;
standard library only, like the CLI. Makes projects in a temporary folder
and never builds them (that's what CI's template targets are for)."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

CLI = Path(__file__).resolve().parent / "thistle.py"
failures = 0


def check(cond: bool, what: str) -> None:
    global failures
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        failures += 1


def thistle(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    # No update check: it would ask the real engine repository's server on every call.
    return subprocess.run([sys.executable, str(CLI), *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env={**os.environ, "THISTLE_NO_UPDATE_CHECK": "1"})


def succeeded(r: subprocess.CompletedProcess, what: str) -> bool:
    check(r.returncode == 0, what)
    if r.returncode != 0:
        print("    its output:\n" + "\n".join("      " + l for l in (r.stdout + r.stderr).splitlines()))
    return r.returncode == 0


def engine_dir_of(project: Path) -> Path:
    """The engine folder a generated CMakeLists.txt points at."""
    for line in (project / "CMakeLists.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("set(THISTLE_DIR "):
            value = line.split('"')[1].replace("${CMAKE_CURRENT_SOURCE_DIR}", project.as_posix())
            return Path(value).resolve()
    return Path()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)

    # new: template and modules end up in thistle.json, and the template's files are there
    r = thistle("new", "mygame", "--at", str(root / "mygame"), "--template", "fps", "--with", "physics3d", "--with", "debug_ui", cwd=root)
    if not succeeded(r, "new --template fps --with physics3d --with debug_ui succeeds"):
        sys.exit(1)
    # (On Windows CI the temporary folder is on C: and the checkout on D:,
    # where there's no relative path: this checks the absolute one then.)
    check(engine_dir_of(root / "mygame") == CLI.parents[2].resolve(), "its CMakeLists.txt points THISTLE_DIR at this engine")
    project = json.loads((root / "mygame" / "thistle.json").read_text(encoding="utf-8"))
    check(project.get("template") == "fps", "thistle.json records the template")
    check(project.get("modules") == {"physics3d": True, "debug_ui": True}, "thistle.json has both modules on")
    check((root / "mygame" / "assets" / "scenes" / "level.scene.json").exists(), "the fps template's level is there")
    check((root / "mygame" / "assets" / "fonts" / "inter-regular.ttf").exists(), "and its font")

    r = thistle("new", "mp", "--at", str(root / "mp"), "--template", "multiplayer", cwd=root)
    check(r.returncode == 0 and (root / "mp" / "src" / "server.cpp").exists() and (root / "mp" / "src" / "shared.hpp").exists()
          and (root / "mp" / "assets" / "scenes" / "level.scene.json").exists(),
          "new --template multiplayer makes the game, src/server.cpp, src/shared.hpp and the level")
    check("thistle run --server" in r.stdout, "... and says to start the server first")

    r = thistle("new", "plain", "--at", str(root / "plain"), cwd=root)
    project = json.loads((root / "plain" / "thistle.json").read_text(encoding="utf-8"))
    check(r.returncode == 0 and project.get("template") == "blank" and "modules" not in project, "a plain new is blank, with no modules")
    cmake_text = (root / "plain" / "CMakeLists.txt").read_text(encoding="utf-8")
    check("thistle_stage(plain GAME)" in cmake_text and "thistle_stage(plain-server SERVER)" in cmake_text,
          "its CMakeLists.txt puts the game and the server in their staged folders (thistle_stage)")
    check("Builds/" in (root / "plain" / ".gitignore").read_text(encoding="utf-8").splitlines(), "its .gitignore leaves out Builds/")
    check("THISTLE_SERVER_ONLY" in (root / "plain" / "CMakeLists.txt").read_text(encoding="utf-8"),
          "its CMakeLists.txt can build a dedicated server (src/server.cpp)")
    r = thistle("build", "--server", cwd=root / "plain")
    check(r.returncode != 0 and "has no dedicated server" in r.stderr, "build --server without src/server.cpp says what's missing")

    # new: what it refuses
    check(thistle("new", "mygame", "--at", str(root / "mygame"), cwd=root).returncode != 0, "new refuses a folder that exists")
    check(thistle("new", "3d-game", "--at", str(root / "x1"), cwd=root).returncode != 0, "new refuses a name starting with a digit")
    check(thistle("new", "ok", "--at", str(root / "x2"), "--with", "nope", cwd=root).returncode != 0, "new refuses an unknown module")
    check(not (root / "x2").exists(), "and makes nothing when it refuses")

    # piped output is UTF-8 even where the locale's code page can't encode the
    # message's "—" (cp932 is what a Japanese Windows uses)
    r = subprocess.run([sys.executable, str(CLI), "new", "ok", "--at", str(root / "x3"), "--with", "nope"], cwd=root,
                       capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp932"})
    check(r.returncode == 1 and "no module called 'nope' —" in r.stderr.decode("utf-8", errors="replace"),
          "an error message comes out as UTF-8 under a cp932 locale")

    # The handover that ends `thistle run`: the "$ ..." line printed just
    # before it has to reach a pipe (the editor waits for it to know the game
    # started), and the program's exit code has to come back. With Python's
    # normal buffering: PYTHONUNBUFFERED, which some environments set, hid
    # the line being lost.
    handover = ("import runpy, sys\n"
                f"cli = runpy.run_path({str(CLI)!r})\n"
                "print('$ the game')\n"
                "cli['hand_over']([sys.executable, '-c', 'print(\"the game ran\"); raise SystemExit(3)'])\n")
    r = subprocess.run([sys.executable, "-c", handover], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={k: v for k, v in os.environ.items() if k != "PYTHONUNBUFFERED"})
    check(r.stdout.splitlines() == ["$ the game", "the game ran"], "the line printed before handing over comes out first, then the game's")
    check(r.returncode == 3, "and the game's exit code is the CLI's")

    # init: adds what's missing, keeps what's there
    old = root / "old thing!"
    (old / "src").mkdir(parents=True)
    (old / "assets").mkdir()
    (old / "src" / "main.cpp").write_text("keep me\n", encoding="utf-8")
    (old / "assets" / "data.txt").write_text("mine\n", encoding="utf-8")
    r = thistle("init", cwd=old)
    if not succeeded(r, "init succeeds in a folder that isn't a project"):
        sys.exit(1)
    check(engine_dir_of(old) == CLI.parents[2].resolve(), "and points THISTLE_DIR at this engine")
    project = json.loads((old / "thistle.json").read_text(encoding="utf-8"))
    check(project.get("name") == "old-thing", "the name comes from the folder, made valid ('old thing!' -> 'old-thing')")
    check((old / "src" / "main.cpp").read_text(encoding="utf-8") == "keep me\n", "an existing src/main.cpp is kept as it was")
    check((old / "assets" / "data.txt").read_text(encoding="utf-8") == "mine\n", "existing assets are untouched")
    for f in ("CMakeLists.txt", "src/version.hpp.in", "README.md", ".gitignore"):
        check((old / f).exists(), f"init added {f}")
    check("kept as they were: src/main.cpp" in r.stdout, "init says what it kept")
    check(thistle("init", cwd=old).returncode != 0, "a second init is refused")

    digits = root / "3d"
    digits.mkdir()
    r = thistle("init", cwd=digits)
    check(r.returncode == 0 and json.loads((digits / "thistle.json").read_text(encoding="utf-8")).get("name") == "game-3d",
          "a folder name starting with a digit becomes a valid name ('3d' -> 'game-3d')")

    named = root / "whatever"
    named.mkdir()
    r = thistle("init", "--name", "space-race", cwd=named)
    check(r.returncode == 0 and json.loads((named / "thistle.json").read_text(encoding="utf-8")).get("name") == "space-race", "init --name sets the name")

# thistle run must never pick a stale staged program over a fresh one in build/ (or the other way round).
import importlib.util
_spec = importlib.util.spec_from_file_location("thistle_cli_module", CLI)
cli = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cli)
with tempfile.TemporaryDirectory() as _tmp:
    _old, _new = Path(_tmp) / "old", Path(_tmp) / "new"
    _old.write_bytes(b"x")
    _new.write_bytes(b"x")
    os.utime(_old, (1_000_000, 1_000_000))
    os.utime(_new, (2_000_000, 2_000_000))
    check(cli._newest(_old, _new) == _new and cli._newest(_new, _old) == _new, "of two programs found, the more recently built one is the one that runs (either order)")
    check(cli._newest(None, _old) == _old and cli._newest(_old, None) == _old, "a lone program is the one that runs")
    check(cli._newest(None, None) is None, "none found stays none")

# A build folder made by another CMake is started over; one made by this CMake is left alone.
import shutil
with tempfile.TemporaryDirectory() as _tmp:
    _build = Path(_tmp) / "build"
    _build.mkdir()
    _cmake = shutil.which("cmake") or "/usr/bin/cmake"
    (_build / "CMakeCache.txt").write_text(f"CMAKE_COMMAND:INTERNAL={_cmake}\n", encoding="utf-8")
    if shutil.which("cmake"):
        cli._drop_foreign_cmake_cache(_build)
        check(_build.exists(), "a build folder made by the CMake on PATH is kept")
    (_build / "CMakeCache.txt").write_text("CMAKE_COMMAND:INTERNAL=/somewhere/else/cmake\n", encoding="utf-8")
    if shutil.which("cmake"):
        cli._drop_foreign_cmake_cache(_build)
        check(not _build.exists(), "a build folder made by a different CMake is removed so it's configured again")

# `thistle editor update` after the engine's history was rewritten (force-pushed).
def _git(cwd, *a):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=cwd, capture_output=True, text=True)
if shutil.which("git"):
    with tempfile.TemporaryDirectory() as _tmp:
        _origin, _clone = Path(_tmp) / "origin", Path(_tmp) / "clone"
        _origin.mkdir()
        _git(_origin, "init", "-q", "-b", "main")
        (_origin / "f.txt").write_text("one\n")
        _git(_origin, "add", "-A"); _git(_origin, "commit", "-q", "-m", "one")
        (_origin / "f.txt").write_text("two\n")
        _git(_origin, "commit", "-qam", "two")
        _git(Path(_tmp), "clone", "-q", str(_origin), str(_clone))
        _git(_origin, "reset", "-q", "--hard", "HEAD~1")  # rewrite: "two" is gone, "three" replaces it
        (_origin / "f.txt").write_text("three\n")
        _git(_origin, "commit", "-qam", "three")
        cli.ENGINE_ROOT = _clone
        cli._update_engine()
        check((_clone / "f.txt").read_text().strip() == "three", "update follows a force-pushed history instead of stopping at 'Not possible to fast-forward'")
        _git(_origin, "reset", "-q", "--hard", "HEAD~1")
        (_origin / "f.txt").write_text("four\n")
        _git(_origin, "commit", "-qam", "four")
        (_clone / "f.txt").write_text("my own edit\n")
        try:
            cli._update_engine()
            check(False, "update refuses to throw away a checkout's own changes")
        except SystemExit:
            check((_clone / "f.txt").read_text().strip() == "my own edit", "update refuses to throw away a checkout's own changes")

# pak init, and migrate: an older project (made here by taking a fresh one apart) is brought up to date
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    if not succeeded(thistle("new", "old", "--at", str(root / "old"), cwd=root), "new for the migrate checks"):
        sys.exit(1)
    old = root / "old"
    r = thistle("pak", "init", cwd=old)
    succeeded(r, "pak init succeeds")
    key = (old / "pak.key").read_text(encoding="utf-8").strip()
    check(len(key) == 64 and all(c in "0123456789abcdef" for c in key), "pak.key is 64 hex digits")
    check("pak.key" in (old / ".gitignore").read_text(encoding="utf-8").splitlines(), "pak.key is in .gitignore")
    r = thistle("pak", "init", cwd=old)
    check(r.returncode != 0 and (old / "pak.key").read_text(encoding="utf-8").strip() == key, "pak init won't replace a key without --force")
    r = thistle("pak", cwd=old)
    check(r.returncode != 0 and "thistle build --release" in r.stdout + r.stderr, "pak before a build says to build first")

    # make it look like a project from before paks
    cmake = old / "CMakeLists.txt"
    text = cmake.read_text(encoding="utf-8")
    start = text.index("# The key the shipped assets.pak")
    end = text.index("# Optional engine modules")
    text = text[:start] + text[end:]
    text = "\n".join(l for l in text.split("\n") if "THISTLE_PAK_DEFINES" not in l)
    cmake.write_text(text, encoding="utf-8")
    main = old / "src" / "main.cpp"
    main.write_text("\n".join(l for l in main.read_text(encoding="utf-8").split("\n") if "mount_default_paks" not in l), encoding="utf-8")
    (old / ".gitignore").write_text("build/\n", encoding="utf-8")
    proj = json.loads((old / "thistle.json").read_text(encoding="utf-8"))
    proj.pop("project_format", None)
    (old / "thistle.json").write_text(json.dumps(proj), encoding="utf-8")
    before = cmake.read_text(encoding="utf-8")

    r = thistle("migrate", "--dry-run", cwd=old)
    check(r.returncode == 0 and "would change" in r.stdout and cmake.read_text(encoding="utf-8") == before, "migrate --dry-run reports and changes nothing")
    r = thistle("migrate", cwd=old)
    succeeded(r, "migrate succeeds")
    check("THISTLE_PAK_DEFINES" in cmake.read_text(encoding="utf-8"), "migrate puts the key block back in CMakeLists.txt")
    check("target_compile_definitions(old PRIVATE ${THISTLE_PAK_DEFINES})" in cmake.read_text(encoding="utf-8"), "and defines it on the game")
    check("mount_default_paks(embedded_pak_key());" in main.read_text(encoding="utf-8"), "migrate adds the mount call to main.cpp")
    gitignore = (old / ".gitignore").read_text(encoding="utf-8").splitlines()
    check("pak.key" in gitignore and "Builds/" in gitignore, "and the .gitignore entries")
    check(json.loads((old / "thistle.json").read_text(encoding="utf-8")).get("project_format") == 2, "and records the project format")
    check(any((old / ".thistle-migrate-backup").rglob("CMakeLists.txt")), "the old CMakeLists.txt was backed up first")
    after = cmake.read_text(encoding="utf-8") + main.read_text(encoding="utf-8")
    r = thistle("migrate", cwd=old)
    check(r.returncode == 0 and "nothing to migrate" in r.stdout and cmake.read_text(encoding="utf-8") + main.read_text(encoding="utf-8") == after,
          "migrating again changes nothing")

    # a main.cpp the tool can't safely edit is reported, not guessed at
    main.write_text("#include <thistle.hpp>\nint main() { thistle::App app({.title = \"x\"}); app.run(); }\n", encoding="utf-8")
    r = thistle("migrate", cwd=old)
    check("by hand" in r.stdout and "mount_default_paks" in r.stdout, "an unusual main.cpp is reported with the line to add")

# the update check and `thistle update`
if shutil.which("git"):
    with tempfile.TemporaryDirectory() as _tmp:
        _origin, _clone = Path(_tmp) / "origin", Path(_tmp) / "clone"
        _origin.mkdir()
        _git(_origin, "init", "-q", "-b", "main")
        (_origin / "f.txt").write_text("one\n")
        _git(_origin, "add", "-A"); _git(_origin, "commit", "-q", "-m", "one")
        _git(Path(_tmp), "clone", "-q", str(_origin), str(_clone))
        cli.ENGINE_ROOT = _clone
        os.environ.pop("THISTLE_NO_UPDATE_CHECK", None)
        check(cli._engine_behind() == 0, "an engine that's current is 0 commits behind")
        (_origin / "f.txt").write_text("two\n")
        _git(_origin, "commit", "-qam", "two")
        (_origin / "f.txt").write_text("three\n")
        _git(_origin, "commit", "-qam", "three")
        check(cli._engine_behind() == 2, "two new commits upstream are noticed")
        os.environ["THISTLE_NO_UPDATE_CHECK"] = "1"
        check(cli._engine_behind() is None, "THISTLE_NO_UPDATE_CHECK turns the check off")
        del os.environ["THISTLE_NO_UPDATE_CHECK"]
        cli.cmd_update(None)
        check((_clone / "f.txt").read_text().strip() == "three" and cli._engine_behind() == 0, "update brings the engine up to date")
        cli.cmd_update(None)  # "already up to date" must not fail
        _git(_clone, "remote", "set-url", "origin", str(Path(_tmp) / "nowhere"))
        check(cli._engine_behind() is None, "an unreachable server gives no answer instead of an error")
        os.environ["THISTLE_NO_UPDATE_CHECK"] = "1"

# the terminal side: colour, help, typos, the progress bar and the menu
import io
import contextlib
import importlib
tui = importlib.import_module("tui")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    r = thistle(cwd=root)
    commands = set(cli.build_parser()._subparsers._group_actions[0].choices)
    listed = {name for _, items in cli.HELP_GROUPS for name, _ in items}
    check(r.returncode == 0 and "Examples" in r.stdout and "\033" not in r.stdout, "`thistle` with nothing piped prints the help, uncoloured")
    check(commands == listed, f"the help lists every command (missing {sorted(commands - listed)}, unknown {sorted(listed - commands)})")
    check(all(name in r.stdout for name in commands), "and prints each of them")
    r = thistle("bild", cwd=root)
    check(r.returncode == 2 and "Did you mean `build`?" in r.stderr, "a typo gets a suggestion")
    r = thistle("zzzzzz", cwd=root)
    check(r.returncode == 2 and "--help" in r.stderr and "Did you mean" not in r.stderr, "nonsense gets pointed at --help")

check(tui.parse_progress("[12/96] Building CXX object a/b.o") == (12 / 96, "Building CXX object a/b.o"), "a ninja progress line is understood")
check(tui.parse_progress("[ 45%] Linking CXX executable x") == (0.45, "Linking CXX executable x"), "and a make one")
check(tui.parse_progress("warning: something") is None, "and anything else isn't progress")
os.environ["NO_COLOR"] = "1"
check(tui.paint("x", "red") == "x", "NO_COLOR keeps text plain")
del os.environ["NO_COLOR"]
os.environ["THISTLE_COLOR"] = "1"
check(tui.paint("x", "red") == "\033[31mx\033[0m", "THISTLE_COLOR=1 turns colour on")
del os.environ["THISTLE_COLOR"]
check(tui.paint("x", "red") == "x", "and piped output is plain")
check(tui.suggest("moduls", ["modules", "enable"]) == "modules" and tui.suggest("qqq", ["modules"]) is None, "suggestions need to be close")

with tempfile.TemporaryDirectory() as tmp:
    log = Path(tmp) / "out" / "build.log"
    good = [sys.executable, "-c", "print('[1/2] Building a.o'); print('[2/2] Linking x')"]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = tui.run_condensed(good, "Building demo", log, force=True)
    check(code == 0 and "Building demo" in buf.getvalue() and "Linking x" in log.read_text(encoding="utf-8"), "a condensed build succeeds and keeps the output in a log")
    bad = [sys.executable, "-c", "import sys; print('[1/2] Building a.o'); print('a.cpp:3: error: boom'); sys.exit(3)"]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = tui.run_condensed(bad, "Building demo", log, force=True)
    check(code == 3 and "error: boom" in buf.getvalue() and str(log) in buf.getvalue(), "a failed one returns its exit code, shows the error, and says where the log is")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = tui.run_condensed(good, "Building demo", log, verbose=True)
    check(code == 0 and "[1/2] Building a.o" in buf.getvalue(), "--verbose shows the command's own output")

if os.name != "nt":
    import pty
    import select
    import time

    def on_a_terminal(argv, keys, cwd):
        pid, fd = pty.fork()
        if pid == 0:
            os.chdir(cwd)
            os.execvpe(argv[0], argv, dict(os.environ, TERM="xterm", THISTLE_NO_UPDATE_CHECK="1"))
        out = b""

        def drain(seconds):
            # Always keep reading: a terminal's buffer is small (macOS's is about a kilobyte), and a program writing to a
            # full one waits, so a test that only reads now and then deadlocks itself.
            nonlocal out
            end = time.time() + seconds
            while time.time() < end:
                if select.select([fd], [], [], 0.05)[0]:
                    try:
                        chunk = os.read(fd, 65536)
                    except OSError:
                        return False
                    if not chunk:
                        return False
                    out += chunk
            return True

        alive = drain(1.0)
        for key in keys:
            if not alive:
                break
            os.write(fd, key)
            alive = drain(0.3)
        deadline = time.time() + 8
        while alive and time.time() < deadline:
            alive = drain(0.2)
        import signal
        done, status = os.waitpid(pid, os.WNOHANG)
        if not done:  # it didn't leave by itself: that's a failure, but never a hang
            os.kill(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
            return -1, out.decode("utf-8", "replace")
        return os.waitstatus_to_exitcode(status), out.decode("utf-8", "replace")

    with tempfile.TemporaryDirectory() as tmp:
        code, out = on_a_terminal([sys.executable, str(CLI)], [b"\x1b[B", b"\x1b[A", b"q"], tmp)
        check(code == 0 and "What do you want to do?" in out and "New project" in out, "on a terminal, `thistle` shows the menu, and q leaves it")
        check(out.count("What do you want to do?") >= 3 and re.search(r"\033\[\d+A", out) is not None and "\033[36" in out, "arrow keys redraw it in place (cursor moved up), coloured")
        code, out = on_a_terminal([sys.executable, str(CLI)], [b"\x1b[B", b"\x1b[B", b"\x1b[B", b"\r"], tmp)
        check(code == 0 and "unknown command" not in out and "Examples" in out, "choosing Help from the menu prints the help")

if failures:
    print(f"{failures} check(s) failed")
    sys.exit(1)
print("all CLI checks passed")
