#!/usr/bin/env python3
"""thistle — a tiny CLI for Thistle engine projects.

Standard library only, on purpose: the whole point of this tool is that
starting a project shouldn't require fighting a package manager or (as with
old Cocos2d tooling) an end-of-life Python 2 install. If this runs at all,
it has everything it needs.

Commands:
    thistle new <name> [--at PATH] [--template KIND] [--with MODULE]...
                                     create a new project
    thistle init [--name NAME]       make the current folder a project (overwrites nothing)
    thistle build [--release] [--server]   configure + build the project in cwd
    thistle run [--release] [--server] [-- ARGS]
                                     build, then run the game (or its server)
    thistle version show             print the current version
    thistle version set X.Y.Z        set an exact version
    thistle version bump PART        bump major/minor/patch by one
    thistle modules                  list the optional engine modules, and which are on
    thistle enable MODULE            turn one on for this project (e.g. physics3d)
    thistle disable MODULE           turn it back off
    thistle pak init                 make this project's pak key (pak.key; never commit it)
    thistle pak [--password-env VAR] pack the built game's assets into assets.pak next to it
    thistle pak --patch N --only FILE...   a patch pak that replaces single files of assets.pak
    thistle pak list|verify|unpack   look inside, check, or open a pak
    thistle migrate [--dry-run]      bring an older project up to what `thistle new` makes now
    thistle update                   update the engine (this checkout) to the newest version
    thistle editor install           build tools/thistle-editor, put `thistle-editor` on PATH
    thistle editor update            pull the latest engine source, then rebuild+reinstall the editor
    thistle editor run               build (if needed) and run the editor without installing it
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tui  # noqa: E402  (colour, progress and menus; see tui.py)

# tools/thistle-cli/thistle.py -> engine root is two directories up.
ENGINE_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = Path(__file__).resolve().parent / "templates"

VALID_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
VALID_SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def die(msg: str) -> "None":
    print(f"thistle: {tui.paint('error:', 'red', 'bold', stream=sys.stderr)} {msg}", file=sys.stderr)
    sys.exit(1)


def find_project_root(start: Path, required: bool = True):
    p = start.resolve()
    for candidate in (p, *p.parents):
        if (candidate / "thistle.json").exists():
            return candidate
    if not required:
        return None
    die("not inside a thistle project (no thistle.json here or in a parent directory)")


def read_project(root: Path) -> dict:
    try:
        return json.loads((root / "thistle.json").read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        die(f"thistle.json is not valid JSON: {e}")


def write_project(root: Path, data: dict) -> None:
    (root / "thistle.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


MISSING_TOOL_HINTS = {
    "cmake": "Thistle builds games with CMake. Install it from https://cmake.org/download/ "
             "(Windows: `winget install Kitware.CMake`, macOS: `brew install cmake`, Linux: your "
             "package manager), then open a new terminal. On Windows you also need Visual Studio's "
             "C++ compiler: the \"Desktop development with C++\" workload of Visual Studio 2022 or 2026, or their Build Tools.",
    "git": "Install Git from https://git-scm.com/downloads, then open a new terminal.",
}


def run(cmd: list) -> None:
    print("$ " + " ".join(str(c) for c in cmd))
    try:
        result = subprocess.run(cmd)
    except FileNotFoundError:
        # Without this, a missing tool is a Python traceback.
        die(f"`{cmd[0]}` isn't installed, or isn't on your PATH. " + MISSING_TOOL_HINTS.get(cmd[0], ""))
    if result.returncode != 0:
        sys.exit(result.returncode)


def run_build(cmd: list, label: str, log_dir: Path, verbose: bool = False) -> None:
    """Like run(), for the long cmake steps: on a terminal it shows a progress bar and keeps the output in a log file
    (printing the end of it if the step fails); piped, or with --verbose, it's run() exactly."""
    if verbose or not tui.interactive():
        run(cmd)
        return
    try:
        code = tui.run_condensed(cmd, label, log_dir / "thistle-build.log")
    except FileNotFoundError:
        die(f"`{cmd[0]}` isn't installed, or isn't on your PATH. " + MISSING_TOOL_HINTS.get(cmd[0], ""))
    if code != 0:
        sys.exit(code)


def hand_over(argv: list) -> None:
    """Runs argv[0] (the game, the editor) in place of this process, the way
    `thistle run` ends. What's printed so far is flushed first: exec drops
    whatever is still buffered, and the Thistle Editor reads the "$ ..." line
    just before this to know the game has started. Windows has no real exec
    (os.execv starts the program and ends Python at once: a terminal got its
    prompt back while the game was still running, and its exit code was
    lost), so there the program runs as a child and its exit code is ours."""
    sys.stdout.flush()
    sys.stderr.flush()
    if os.name != "nt":
        os.execv(argv[0], argv)
    try:
        code = subprocess.call(argv)
    except KeyboardInterrupt:  # Ctrl+C reached the game too
        code = 130
    if code > 0x7FFFFFFF:  # an NTSTATUS like 0xC0000005 (a crash), as the int sys.exit takes
        code -= 1 << 32
    sys.exit(code)


# --- new ---------------------------------------------------------------

def engine_dir_for(project: Path) -> str:
    """Where the engine is, as the project's CMakeLists.txt should say it:
    relative to the project, so the pair can move together, unless they're
    on different Windows drives (C: and D:), where there's no relative path."""
    try:
        rel = os.path.relpath(ENGINE_ROOT, project).replace("\\", "/")
        return "${CMAKE_CURRENT_SOURCE_DIR}/" + rel
    except ValueError:
        return ENGINE_ROOT.as_posix()


def render(template_name: str, **subs: str) -> str:
    text = (TEMPLATES / template_name).read_text(encoding="utf-8")
    for key, value in subs.items():
        text = text.replace("{{" + key + "}}", value)
    return text


# `thistle new --template <kind>`: a starter game. "blank" is the 2D one in
# templates/ itself; the others each have a folder under templates/ with a
# main.cpp.in, an about.md for the README, and an assets/ folder (levels
# made with the Thistle Editor) that's copied as is.
TEMPLATE_KINDS = {
    "blank": "a window and two shapes: the smallest 2D start",
    "fps": "first person: walk an editor-made level, shoot the targets, reach the exit",
    "third-person": "a character behind an orbiting camera: collect coins, reach the flag",
    "voxel": "an endless Minecraft-style block world: break, place, build, saved between runs",
    "multiplayer": "players in an editor-made arena, with a dedicated server (src/server.cpp)",
}


def cmd_new(args) -> None:
    name = args.name
    kind = args.template
    if not VALID_NAME.match(name):
        die(f"'{name}' isn't a valid project name — use letters, numbers, - and _, starting with a letter")
    for m in args.modules:
        if m not in MODULES:
            die(f"no module called '{m}' — `thistle modules` lists them")

    dest = Path(args.at).resolve() if args.at else (ENGINE_ROOT.parent / name)
    if dest.exists():
        die(f"{dest} already exists")

    engine_dir = engine_dir_for(dest)

    dest.mkdir(parents=True)
    (dest / "src").mkdir()
    (dest / "assets").mkdir()

    (dest / "CMakeLists.txt").write_text(render("CMakeLists.txt.in", name=name, engine_dir=engine_dir), encoding="utf-8")
    main_template = "main.cpp.in" if kind == "blank" else f"{kind}/main.cpp.in"
    (dest / "src" / "main.cpp").write_text(render(main_template, name=name), encoding="utf-8")
    (dest / "src" / "version.hpp.in").write_text((TEMPLATES / "version.hpp.in").read_text(encoding="utf-8"), encoding="utf-8")
    for extra in ("server.cpp", "shared.hpp"): # the multiplayer template's server, and what it shares with the game
        if kind != "blank" and (TEMPLATES / kind / (extra + ".in")).exists():
            (dest / "src" / extra).write_text(render(f"{kind}/{extra}.in", name=name), encoding="utf-8")
    about = "" if kind == "blank" else render(f"{kind}/about.md", name=name)
    (dest / "README.md").write_text(render("README.md.in", name=name, about=about), encoding="utf-8")
    if kind != "blank":
        shutil.copytree(TEMPLATES / kind / "assets", dest / "assets", dirs_exist_ok=True)
        # The 3D templates draw a HUD, and text needs a font: the same one
        # the Thistle Editor uses (Inter, OFL), with its license.
        fonts = dest / "assets" / "fonts"
        fonts.mkdir(parents=True, exist_ok=True)
        editor_assets = ENGINE_ROOT / "tools" / "thistle-editor" / "editor_assets"
        for f in ("inter-regular.ttf", "inter-OFL-LICENSE.txt"):
            shutil.copy2(editor_assets / f, fonts / f)
    (dest / ".gitignore").write_text("build/\nbuild-server/\nBuilds/\n.DS_Store\n", encoding="utf-8")
    project = {"name": name, "version": "1.0.0", "template": kind}
    if args.modules:
        project["modules"] = {m: True for m in args.modules}
    write_project(dest, project)

    print(f"created {dest}" + ("" if kind == "blank" else f" ({kind} template)")
          + ("" if not args.modules else f", with {', '.join(args.modules)}"))
    print("next:")
    print(f"  cd {dest}")
    if (dest / "src" / "server.cpp").exists():
        print("  thistle run --server      (the server: leave it running)")
        print("  thistle run               (in another terminal: a player; start as many as you like)")
    else:
        print("  thistle run")


def cmd_init(args) -> None:
    """Turns the current folder into a Thistle project: adds what `thistle
    new` would have made, but never overwrites a file that's already there."""
    dest = Path.cwd().resolve()
    if (dest / "thistle.json").exists():
        die(f"{dest} is already a Thistle project (it has a thistle.json)")
    name = args.name
    if not name:
        # The folder's name, made valid: "My Game!" -> "My-Game".
        name = re.sub(r"[^A-Za-z0-9_-]+", "-", dest.name).strip("-_")
        if not name or not name[0].isalpha():
            name = "game-" + name if name else "game"
    if not VALID_NAME.match(name):
        die(f"'{name}' isn't a valid project name — use letters, numbers, - and _, starting with a letter")

    engine_dir = engine_dir_for(dest)
    added, kept = [], []

    def add(rel: str, text: str) -> None:
        path = dest / rel
        if path.exists():
            kept.append(rel)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        added.append(rel)

    add("CMakeLists.txt", render("CMakeLists.txt.in", name=name, engine_dir=engine_dir))
    add("src/main.cpp", render("main.cpp.in", name=name))
    add("src/version.hpp.in", (TEMPLATES / "version.hpp.in").read_text(encoding="utf-8"))
    add("README.md", render("README.md.in", name=name, about=""))
    add(".gitignore", "build/\nbuild-server/\nBuilds/\n.DS_Store\n")
    if not (dest / "assets").exists():
        (dest / "assets").mkdir()
        added.append("assets/")
    write_project(dest, {"name": name, "version": "1.0.0", "template": "blank"})
    added.append("thistle.json")

    print(f"made {dest} a Thistle project called '{name}'")
    print("added: " + ", ".join(added))
    if kept:
        print("kept as they were: " + ", ".join(kept))
    if "CMakeLists.txt" in kept:
        print("note: your own CMakeLists.txt was kept, so `thistle build` builds whatever it describes. To use the")
        print("engine from it, see docs/building.md (add_subdirectory + target_link_libraries(... thistle)).")


# --- build / run ---------------------------------------------------------

def _config_name(args) -> str:
    return "Release" if args.release else "Debug"


# The lines a project made by an older `thistle new` needs for a server
# program (the current template has them).
SERVER_CMAKE_LINES = """if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/src/server.cpp")
    add_executable(NAME-server src/server.cpp)
    target_link_libraries(NAME-server PRIVATE thistle_server)
    target_include_directories(NAME-server PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/generated")
    thistle_bundle_assets(NAME-server "${CMAKE_CURRENT_SOURCE_DIR}/assets")
endif()
if(THISTLE_SERVER_ONLY)
    return()
endif()"""


def _check_server(root: Path, name: str) -> None:
    if not (root / "src" / "server.cpp").exists():
        die("this project has no dedicated server: that's src/server.cpp (see docs/dedicated-servers.md "
            "in the engine, or start from `thistle new mygame --template multiplayer`)")
    if "THISTLE_SERVER_ONLY" not in (root / "CMakeLists.txt").read_text(encoding="utf-8", errors="replace"):
        die("this project's CMakeLists.txt is from an older `thistle new` and doesn't build a server yet. "
            "Add these lines before its add_executable():\n\n" + SERVER_CMAKE_LINES.replace("NAME", name))


def _configure_speedups() -> list:
    # A rebuilt-from-scratch build folder (deleting build/, switching Debug/Release, a CI clone) recompiles the whole
    # engine, ~30 s on 4 cores. A compiler cache makes that near-instant when the same sources were built before.
    flags = []
    cache = shutil.which("ccache") or shutil.which("sccache")
    if cache:
        flags += [f"-DCMAKE_C_COMPILER_LAUNCHER={cache}", f"-DCMAKE_CXX_COMPILER_LAUNCHER={cache}"]
    if os.name != "nt" and shutil.which("ninja"):
        flags += ["-G", "Ninja"]
    return flags


def cmd_build(args) -> None:
    root = find_project_root(Path.cwd())
    config = _config_name(args)
    if getattr(args, "server", False):
        # Only the server, in a build of its own: the engine without window,
        # graphics or audio, so this works where no graphics libraries are
        # installed (a VPS, a Docker image).
        name = read_project(root)["name"]
        _check_server(root, name)
        build_dir = root / "build-server"
        _drop_foreign_cmake_cache(build_dir)
        if not (build_dir / "CMakeCache.txt").exists():
            run_build(["cmake", "-S", str(root), "-B", str(build_dir), f"-DCMAKE_BUILD_TYPE={config}", "-DTHISTLE_SERVER_ONLY=ON", *_configure_speedups()],
                      "Configuring server", build_dir, getattr(args, "verbose", False))
        run_build(["cmake", "--build", str(build_dir), "--config", config, "--parallel", str(os.cpu_count() or 2),
                   "--target", f"{name}-server"], "Building server", build_dir, getattr(args, "verbose", False))
        return
    build_dir = root / "build"
    _drop_foreign_cmake_cache(build_dir)
    if not (build_dir / "CMakeCache.txt").exists():
        run_build(["cmake", "-S", str(root), "-B", str(build_dir), f"-DCMAKE_BUILD_TYPE={config}", *_configure_speedups()],
                  "Configuring", build_dir, getattr(args, "verbose", False))
    # All cores: without it Make builds one file at a time, and the first
    # build (the whole engine) takes many times longer than it needs to.
    run_build(["cmake", "--build", str(build_dir), "--config", config, "--parallel", str(os.cpu_count() or 2)],
              f"Building {read_project(root)['name']} ({config})", build_dir, getattr(args, "verbose", False))
    # On Windows CMake's default is a Visual Studio generator, so the build
    # folder holds a .sln; say where, because nothing else does.
    solutions = sorted(build_dir.glob("*.sln"))
    if solutions:
        print(f"Visual Studio solution: {solutions[0]}")


def _find_executable(build_dir: Path, name: str, config: str) -> "Path | None":
    candidates = [
        build_dir / f"{name}.app" / "Contents" / "MacOS" / name,  # macOS .app bundle
        build_dir / config / f"{name}.exe",                        # Windows (multi-config generator)
        build_dir / config / name,                                  # Xcode/VS single-target, non-bundle
        build_dir / f"{name}.exe",                                  # Windows (single-config generator)
        build_dir / name,                                            # Linux / macOS single-config
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def _staged_root(root: Path, proj: dict) -> Path:
    """Where thistle_stage() (in the engine's CMake) puts a built game: Builds/<platform>/<name>/, with the
    server in Server/ and test programs in Dev/. Projects made before that was added don't use it."""
    platform = "Windows" if os.name == "nt" else "macOS" if sys.platform == "darwin" else "Linux"
    return root / "Builds" / platform / proj["name"]


def _newest(*found: "Path | None") -> "Path | None":
    """Of the programs found, the one built most recently. A project that used thistle_stage and later stopped has an old
    program left in Builds/; running it instead of the fresh one in build/ would silently run stale code."""
    existing = [p for p in found if p]
    return max(existing, key=lambda p: p.stat().st_mtime) if existing else None


def cmd_run(args) -> None:
    cmd_build(args)
    root = find_project_root(Path.cwd())
    proj = read_project(root)
    rest = args.args[1:] if args.args[:1] == ["--"] else args.args
    if args.server:
        exe = _newest(_find_executable(_staged_root(root, proj) / "Server", proj["name"] + "-server", _config_name(args)),
                      _find_executable(root / "build-server", proj["name"] + "-server", _config_name(args)))
        if not exe:
            die("built, but couldn't find the server's executable — check the build output above")
        print("$ " + " ".join([str(exe)] + rest))
        # Its own folder, like the game: its assets/ are there, and so are
        # server.json, logs/ and its save data.
        os.chdir(exe.parent)
        hand_over([str(exe)] + rest)
    exe = _newest(_find_executable(_staged_root(root, proj), proj["name"], _config_name(args)),
                  _find_executable(root / "build", proj["name"], _config_name(args)))
    if not exe:
        die("built, but couldn't find the executable to run — check the build output above")
    if args.screenshot:
        # The game runs from its own folder (below), so the file has to be named from here, now.
        os.environ["THISTLE_SCREENSHOT"] = str(Path(args.screenshot).resolve())
        os.environ["THISTLE_SCREENSHOT_FRAME"] = str(args.screenshot_frame)
        print(f"(taking a screenshot after frame {args.screenshot_frame}: {os.environ['THISTLE_SCREENSHOT']})")
    print("$ " + " ".join([str(exe)] + rest))
    # Run it from its own folder, where the build put its assets/ (as a
    # player's copy runs), not from wherever this was typed: from src/ the
    # game would find no assets at all. (On macOS the engine moves into the
    # app bundle's Resources itself.)
    os.chdir(exe.parent)
    hand_over([str(exe)] + rest)


# --- editor --------------------------------------------------------------
# `thistle editor` operates on the engine checkout itself (ENGINE_ROOT), not
# a scaffolded game project — so, unlike new/build/run/version, it works
# from any directory, not just inside a project with a thistle.json.

def _editor_dir() -> Path:
    return ENGINE_ROOT / "tools" / "thistle-editor"


def _default_bin_dir() -> Path:
    # Same default (and same env var) install.sh/install.bat use for the
    # `thistle` command itself, so a launcher installed here lands somewhere
    # already on PATH for anyone who installed thistle the normal way.
    env = os.environ.get("THISTLE_BIN_DIR")
    return Path(env) if env else Path.home() / ".local" / "bin"


def _drop_foreign_cmake_cache(build_dir: Path) -> None:
    """A build folder configured by one CMake can't be rebuilt by another (a Visual Studio's bundled CMake, then a
    winget-installed newer one): CMake mixes the two's modules and fails with errors like 'No preprocessor test for
    "PellesC"'. build/ is only generated files, so when the CMake on PATH isn't the one that made it, start it over."""
    cache = build_dir / "CMakeCache.txt"
    current = shutil.which("cmake")
    if not cache.exists() or not current:
        return
    made_by = ""
    for line in cache.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("CMAKE_COMMAND:"):
            made_by = line.split("=", 1)[1].strip()
            break
    if not made_by:
        return
    same = lambda a, b: os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    if not same(made_by, current):
        print(f"{build_dir} was made by a different CMake ({made_by}); starting it over with {current}")
        shutil.rmtree(build_dir, ignore_errors=True)


def _update_engine() -> None:
    """Brings the engine checkout up to date. A plain fast-forward pull when it can; if the history was rewritten
    upstream (a force-push) that fails, and a checkout with no changes of its own is reset to match it instead."""
    pull = subprocess.run(["git", "-C", str(ENGINE_ROOT), "pull", "--ff-only"])
    if pull.returncode == 0:
        return
    dirty = subprocess.run(["git", "-C", str(ENGINE_ROOT), "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True)
    if dirty.returncode != 0 or dirty.stdout.strip():
        die(f"couldn't fast-forward {ENGINE_ROOT}, and it has changes of its own, so it wasn't reset. Look at it with "
            f"`git -C {ENGINE_ROOT} status`.")
    print("history on the server was rewritten: resetting the engine checkout to match it")
    run(["git", "-C", str(ENGINE_ROOT), "fetch", "origin"])
    run(["git", "-C", str(ENGINE_ROOT), "reset", "--hard", "@{u}"])


def _build_editor() -> Path:
    editor_dir = _editor_dir()
    build_dir = editor_dir / "build"
    _drop_foreign_cmake_cache(build_dir)
    if not (build_dir / "CMakeCache.txt").exists():
        run_build(["cmake", "-S", str(editor_dir), "-B", str(build_dir)], "Configuring the editor", build_dir)
    run_build(["cmake", "--build", str(build_dir), "--parallel", str(os.cpu_count() or 2)], "Building the editor", build_dir)
    # "Debug" matches what a multi-config generator (Visual Studio, Xcode)
    # produces when no --config is passed to the build step above.
    exe = _find_executable(build_dir, "thistle_editor", "Debug")
    if not exe:
        die("built, but couldn't find thistle_editor's executable — check the build output above")
    return exe


def _install_launcher(bin_dir: Path, name: str, target: Path) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        # No symlinks on Windows without Developer Mode or an elevated
        # prompt — a one-line wrapper needs neither. It calls the real
        # binary by absolute path, so it stays correct across rebuilds (the
        # build output path doesn't change, only its contents do).
        path = bin_dir / f"{name}.bat"
        path.write_text(f'@echo off\n"{target}" %*\n')
    else:
        path = bin_dir / name
        if path.exists() or path.is_symlink():
            path.unlink()
        path.symlink_to(target)
        path.chmod(0o755)
    return path


def _print_path_hint(bin_dir: Path, command: str) -> None:
    if str(bin_dir) in os.environ.get("PATH", "").split(os.pathsep):
        print(f"Try: {command}")
    else:
        print(f"{bin_dir} isn't on your PATH yet — add it the same way install.sh/install.bat told you to when")
        print(f"you installed `thistle` itself, then: {command}")


def cmd_editor(args) -> None:
    if args.editor_cmd == "update":
        _update_engine()

    if args.editor_cmd == "run":
        exe = _build_editor()
        # The editor edits one game's assets/ and scenes/: the folder given,
        # else the project we're in, else (outside any project) its own folder.
        folder = Path(args.project).resolve() if args.project else find_project_root(Path.cwd(), required=False)
        argv = [str(exe)] + ([str(folder)] if folder else [])
        print("$ " + " ".join(argv))
        hand_over(argv)

    # install, or update falling through to reinstall with the fresh build
    exe = _build_editor()
    bin_dir = _default_bin_dir()
    launcher = _install_launcher(bin_dir, "thistle-editor", exe)
    print(f"==> Editor built: {exe}")
    print(f"==> Launcher:     {launcher}")
    print()
    _print_path_hint(bin_dir, "thistle-editor")


# --- version ---------------------------------------------------------------

def _rust_importer() -> "Path | None":
    """The built thistle-import program (tools/thistle-import), if there is one: THISTLE_IMPORT_BIN, then the cargo output
    folder in the engine checkout, then PATH. It's an optional accelerator; the Python importer is always there."""
    env = os.environ.get("THISTLE_IMPORT_BIN")
    if env and Path(env).is_file():
        return Path(env)
    exe = "thistle-import.exe" if os.name == "nt" else "thistle-import"
    built = ENGINE_ROOT / "tools" / "thistle-import" / "target" / "release" / exe
    if built.is_file():
        return built
    found = shutil.which("thistle-import")
    return Path(found) if found else None


def cmd_build_importer(args) -> None:
    cargo = shutil.which("cargo")
    if not cargo:
        die("cargo (Rust) isn't installed: get it from https://rustup.rs, or just keep using the Python importer, which needs nothing")
    manifest = ENGINE_ROOT / "tools" / "thistle-import" / "Cargo.toml"
    print("$ cargo build --release --manifest-path " + str(manifest))
    sys.exit(subprocess.run([cargo, "build", "--release", "--manifest-path", str(manifest)]).returncode)


def cmd_import_unity(args) -> None:
    rust = None if args.python else _rust_importer()
    if rust:
        # The same arguments, the same files and report, about ten times faster on big projects.
        cmd = [str(rust), str(Path(args.unity_project).resolve())]
        if args.out:
            cmd += ["--out", str(Path(args.out).resolve())]
        if args.force:
            cmd.append("--force")
        for scene in args.scene:
            cmd += ["--scene", scene]
        cmd += ["--ambient-scale", str(args.ambient_scale), "--light-scale", str(args.light_scale), "--sun-scale", str(args.sun_scale)]
        if args.blender:
            cmd += ["--blender", args.blender]
        if args.no_fbx:
            cmd.append("--no-fbx")
        print("(using the Rust importer, " + str(rust) + ")")
        sys.stdout.flush()
        sys.exit(subprocess.run(cmd).returncode)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from unity_import import import_unity
    out = Path(args.out).resolve() if args.out else Path.cwd()
    sys.exit(import_unity(Path(args.unity_project).resolve(), out, args.force, scenes=args.scene,
                          ambient_scale=args.ambient_scale, light_scale=args.light_scale, sun_scale=args.sun_scale,
                          blender=args.blender or "", convert_fbx=not args.no_fbx))


def cmd_version(args) -> None:
    root = find_project_root(Path.cwd())
    proj = read_project(root)

    if args.version_cmd == "show":
        print(proj["version"])
        return

    if args.version_cmd == "set":
        if not VALID_SEMVER.match(args.value):
            die(f"'{args.value}' doesn't look like a version — expected X.Y.Z (e.g. 1.2.0)")
        proj["version"] = args.value
    else:  # bump
        major, minor, patch = (int(x) for x in proj["version"].split("."))
        if args.part == "major":
            major, minor, patch = major + 1, 0, 0
        elif args.part == "minor":
            minor, patch = minor + 1, 0
        else:
            patch += 1
        proj["version"] = f"{major}.{minor}.{patch}"

    write_project(root, proj)
    print(proj["version"])


# --- optional engine modules ---------------------------------------------------
# Big engine features a game has to ask for. Each is a CMake option in the
# engine that the project's CMakeLists.txt sets from thistle.json's
# "modules" object before adding the engine (see templates/CMakeLists.txt.in).

MODULES = {
    "physics3d": ("THISTLE_PHYSICS3D",
                  "3D rigid-body physics on Jolt Physics: three::Physics3D (adds a few minutes to the first build)"),
    "debug_ui": ("THISTLE_DEBUG_UI",
                 "Dear ImGui debug windows: #include <imgui.h> in your game, debug_stats_window()"),
}


def _project_reads_module(root: Path, option: str) -> bool:
    try:
        return option in (root / "CMakeLists.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def cmd_modules(args) -> None:
    root = find_project_root(Path.cwd())
    enabled = read_project(root).get("modules", {})
    tui.table([(tui.paint("on ", "green", "bold") if enabled.get(name) else tui.paint("off", "dim"), name, description)
               for name, (_, description) in MODULES.items()])


def _set_module(args, on: bool) -> None:
    if args.module not in MODULES:
        die(f"no module called '{args.module}' — `thistle modules` lists them")
    root = find_project_root(Path.cwd())
    proj = read_project(root)
    modules = proj.setdefault("modules", {})
    if bool(modules.get(args.module)) == on:
        print(f"{args.module} is already {'on' if on else 'off'}")
        return
    modules[args.module] = on
    write_project(root, proj)
    print(f"{args.module} is now {'on' if on else 'off'}; the next `thistle build` picks it up")
    option = MODULES[args.module][0]
    if not _project_reads_module(root, option):
        # Projects made before modules existed don't read them from
        # thistle.json. Say how to fix it rather than editing their CMake.
        print(f"warning: this project's CMakeLists.txt doesn't read modules from thistle.json yet (it was made by an", file=sys.stderr)
        print(f"older `thistle new`), so this won't take effect. Add these lines before its add_subdirectory(...):", file=sys.stderr)
        print(f'  file(READ "${{CMAKE_CURRENT_SOURCE_DIR}}/thistle.json" _project_json)', file=sys.stderr)
        print(f'  string(JSON {option} ERROR_VARIABLE _no_module GET "${{_project_json}}" modules {args.module})', file=sys.stderr)
        print(f"  if(_no_module)\n      set({option} OFF)\n  endif()", file=sys.stderr)


def cmd_enable(args) -> None:
    _set_module(args, True)


def cmd_disable(args) -> None:
    _set_module(args, False)


# --- pak -------------------------------------------------------------------
# Assets ship as one pak next to the game instead of as loose files (docs/pak.md). The packing itself is
# thistle_pak, a small C++ program built from the engine's own sources, so the format has one implementation.

PAK_KEY_FILE = "pak.key"


def _pak_tool() -> Path:
    build_dir = ENGINE_ROOT / "tools" / "thistle-pak" / "build"
    _drop_foreign_cmake_cache(build_dir)
    if not (build_dir / "CMakeCache.txt").exists():
        run_build(["cmake", "-S", str(ENGINE_ROOT), "-B", str(build_dir), "-DCMAKE_BUILD_TYPE=Release",
                   "-DTHISTLE_SERVER_ONLY=ON", "-DTHISTLE_BUILD_SMOKETEST=OFF", *_configure_speedups()],
                  "Configuring the pak tool", build_dir)
    run_build(["cmake", "--build", str(build_dir), "--config", "Release", "--parallel", str(os.cpu_count() or 2),
               "--target", "thistle_pak"], "Building the pak tool", build_dir)
    exe = _find_executable(build_dir, "thistle_pak", "Release")
    if not exe:
        die("built thistle_pak but couldn't find it — check the build output above")
    return exe


def _ensure_gitignored(root: Path, *entries: str) -> None:
    path = root / ".gitignore"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    have = {line.strip() for line in text.splitlines()}
    missing = [e for e in entries if e not in have]
    if missing:
        if text and not text.endswith("\n"):
            text += "\n"
        path.write_text(text + "\n".join(missing) + "\n", encoding="utf-8")


def _pak_init(root: Path, force: bool) -> None:
    import secrets
    key_path = root / PAK_KEY_FILE
    if key_path.exists() and not force:
        die(f"{PAK_KEY_FILE} already exists. Replacing it makes every pak built with the old key unreadable by a "
            "game built with the new one; if that's what you want, run this again with --force")
    key_path.write_text(secrets.token_hex(32) + "\n", encoding="utf-8")
    _ensure_gitignored(root, PAK_KEY_FILE)
    proj = read_project(root)
    proj["pak"] = True
    write_project(root, proj)
    print(f"made {PAK_KEY_FILE} and added it to .gitignore")
    print("next: `thistle build --release`, then `thistle pak`. The key is built into the game, so it has to exist before")
    print("the build; back it up, because without it you can't rebuild a game that opens paks you've already shipped.")
    print("This keeps people from opening assets.pak with a tool or double-click. It does not stop someone who runs the")
    print("game from getting the key out of it: for assets that must not leak, use a password the game gets from your")
    print("server (docs/pak.md).")


def _loose_after_pack(folder: Path) -> int:
    """Deletes everything in `folder` except _DONOTPAK files, then empty folders. Returns how many files stayed."""
    kept = 0
    for p in sorted(folder.rglob("*"), reverse=True):
        if p.is_file():
            if p.stem.endswith("_DONOTPAK"):
                kept += 1
            else:
                p.unlink()
        elif p.is_dir() and not any(p.iterdir()):
            p.rmdir()
    return kept


def _pak_key_args(args, root: Path, allow_project_key: bool = True) -> list:
    if getattr(args, "no_encryption", False):
        return ["--none"]
    if getattr(args, "password", None):
        return ["--password", args.password]
    if getattr(args, "password_env", None):
        return ["--password-env", args.password_env]
    if getattr(args, "key_file", None):
        return ["--key-file", str(Path(args.key_file).resolve())]
    if allow_project_key and (root / PAK_KEY_FILE).exists():
        return ["--key-file", str(root / PAK_KEY_FILE)]
    return ["--none"]


def _pak_target(args, root: Path, proj: dict) -> Path:
    if getattr(args, "file", None):
        return Path(args.file).resolve()
    return _staged_root(root, proj) / "assets.pak"


def cmd_pak(args) -> None:
    root = find_project_root(Path.cwd())
    proj = read_project(root)
    action = args.pak_cmd or "pack"
    if action == "init":
        _pak_init(root, args.force)
        return
    if action in ("list", "verify", "unpack"):
        target = _pak_target(args, root, proj)
        if not target.exists():
            die(f"{target} doesn't exist (name the pak: thistle pak {action} FILE)")
        cmd = [str(_pak_tool()), action, str(target), *_pak_key_args(args, root)]
        if action == "unpack":
            cmd += ["--out", args.out]
        run(cmd)
        return

    # pack
    stage = _staged_root(root, proj)
    assets = root / "assets"
    if not assets.is_dir():
        die("this project has no assets/ folder to pack")
    exe = _newest(_find_executable(stage, proj["name"], "Release"))
    if not exe:
        die(f"no built game in {stage}. Run `thistle build --release` first: the pak goes next to the game, and the game "
            "has to be built after pak.key exists, because that's when the key goes into it")
    key_args = _pak_key_args(args, root)
    if key_args[0] == "--key-file" and not getattr(args, "key_file", None) and exe.stat().st_mtime < (root / PAK_KEY_FILE).stat().st_mtime:
        die(f"{exe.name} was built before {PAK_KEY_FILE} was made or changed, so it doesn't have the key and couldn't open "
            "this pak. Run `thistle build --release` again, then `thistle pak`")
    tool = str(_pak_tool())

    if args.patch:
        if not args.only:
            die("--patch needs --only FILE... : the files (under assets/) this patch replaces or adds")
        with __import__("tempfile").TemporaryDirectory() as tmp:
            for f in args.only:
                src = (root / f) if (root / f).exists() else (assets / f)
                if not src.is_file():
                    die(f"{f}: no such file under the project or its assets/")
                rel = src.resolve().relative_to(root.resolve())
                if rel.parts[0] != "assets":
                    die(f"{f} isn't under assets/")
                dst = Path(tmp) / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            run([tool, "pack", "--root", tmp, "--out", str(stage / f"patch{args.patch}.pak"), *key_args])
        print(f"patch{args.patch}.pak goes next to assets.pak; files in it win over the same files in assets.pak, "
              "and a later patch wins over an earlier one")
        return

    run([tool, "pack", "--root", str(root), "--out", str(stage / "assets.pak"), *key_args])
    kept = _loose_after_pack(stage / "assets") if (stage / "assets").is_dir() else 0
    print(f"{stage / 'assets.pak'} is what ships. The loose assets/ copies next to the game were removed"
          + (f", except {kept} _DONOTPAK file(s)" if kept else "") + "; your project's own assets/ is untouched.")
    # The dedicated server gets a pak of its own, in its own folder. It's the same assets, with the same key, since the
    # server is built with it too; a password pak is the player's business, so the server's is left unencrypted.
    server_dir = stage / "Server"
    if server_dir.is_dir() and (root / "src" / "server.cpp").exists():
        server_key = key_args if key_args[0] == "--key-file" else ["--none"]
        run([tool, "pack", "--root", str(root), "--out", str(server_dir / "assets.pak"), *server_key])
        if (server_dir / "assets").is_dir():
            _loose_after_pack(server_dir / "assets")
    print("note: the next `thistle build` copies loose assets/ next to the game again (they lose to the pak, but ship")
    print("only the pak). Build, then pack, then zip the folder.")


# --- migrate ---------------------------------------------------------------
# Brings a project made by an older `thistle new` up to what the current one makes. Every step looks for what it
# adds first, so running it twice changes nothing the second time; what it changes is copied to
# .thistle-migrate-backup/ first. A file it can't safely edit by machine (your own code in an unusual shape) is
# reported with the exact lines to add, never guessed at.

PROJECT_FORMAT = 2

_PAK_CMAKE_BLOCK = """# The key the shipped assets.pak is encrypted with, when `thistle pak init` made one (pak.key, which stays out of git).
# It's baked into the program (THISTLE_PAK_KEY_HEX, read by thistle::embedded_pak_key()): that keeps people from
# opening the pak by double-clicking it, nothing more. docs/pak.md says what is and isn't protected.
set(THISTLE_PAK_DEFINES "")
if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/pak.key")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/pak.key")
    file(STRINGS "${CMAKE_CURRENT_SOURCE_DIR}/pak.key" _thistle_pak_key LIMIT_COUNT 1)
    set(THISTLE_PAK_DEFINES "THISTLE_PAK_KEY_HEX=\\"${_thistle_pak_key}\\"")
endif()

"""

_MODULES_CMAKE_BLOCK = """# Optional engine modules (`thistle modules`; `thistle enable physics3d`), read before the engine is added.
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/thistle.json")
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/thistle.json" THISTLE_PROJECT_JSON)
string(JSON THISTLE_PHYSICS3D ERROR_VARIABLE _thistle_no_physics3d GET "${THISTLE_PROJECT_JSON}" modules physics3d)
if(_thistle_no_physics3d)
    set(THISTLE_PHYSICS3D OFF)
endif()
string(JSON THISTLE_DEBUG_UI ERROR_VARIABLE _thistle_no_debug_ui GET "${THISTLE_PROJECT_JSON}" modules debug_ui)
if(_thistle_no_debug_ui)
    set(THISTLE_DEBUG_UI OFF)
endif()

"""


def _first_line_index(lines: list, pattern: str) -> int:
    rx = re.compile(pattern)
    for i, line in enumerate(lines):
        if rx.search(line):
            return i
    return -1


def _migrate_cmake(text: str, name: str, has_server_cpp: bool):
    """Returns (new text, what changed, what the user must do by hand)."""
    changed, manual = [], []
    lines = text.split("\n")

    if "THISTLE_PHYSICS3D" not in text:
        i = _first_line_index(lines, r"^\s*add_subdirectory\(")
        if i >= 0:
            lines[i:i] = _MODULES_CMAKE_BLOCK.rstrip("\n").split("\n") + [""]
            changed.append("CMakeLists.txt: reads the optional modules from thistle.json")
        else:
            manual.append("CMakeLists.txt: no add_subdirectory(engine) found, so the modules block (see docs/modules.md) wasn't added")

    if "THISTLE_PAK_DEFINES" not in "\n".join(lines):
        i = _first_line_index(lines, r"^\s*add_subdirectory\(")
        if i >= 0:
            lines[i:i] = _PAK_CMAKE_BLOCK.rstrip("\n").split("\n") + [""]
            changed.append("CMakeLists.txt: bakes pak.key into the game when there is one")
            link_rx = re.compile(r"^(\s*)target_link_libraries\((\S+)\s+PRIVATE\s+(thistle|thistle_server)\)\s*$")
            out = []
            for line in lines:
                out.append(line)
                m = link_rx.match(line)
                if m:
                    out.append(f"{m.group(1)}target_compile_definitions({m.group(2)} PRIVATE ${{THISTLE_PAK_DEFINES}})")
            lines = out
        else:
            manual.append("CMakeLists.txt: add the pak.key block from the engine's templates/CMakeLists.txt.in")

    joined = "\n".join(lines)
    if has_server_cpp and "THISTLE_SERVER_ONLY" not in joined:
        i = _first_line_index(lines, rf"^\s*add_executable\({re.escape(name)}[\s)]")
        if i >= 0:
            lines[i:i] = SERVER_CMAKE_LINES.replace("NAME", name).split("\n") + [""]
            changed.append("CMakeLists.txt: builds src/server.cpp as a dedicated server")
        else:
            manual.append("CMakeLists.txt: add the server lines before your game's add_executable():\n" + SERVER_CMAKE_LINES.replace("NAME", name))
    joined = "\n".join(lines)
    if "thistle_stage(" not in joined:
        i = _first_line_index(lines, rf"^\s*thistle_bundle_assets\({re.escape(name)}\s")
        if i >= 0:
            lines.insert(i + 1, f"thistle_stage({name} GAME)")
            changed.append("CMakeLists.txt: puts the built game in Builds/<platform>/" + name + "/")
        else:
            manual.append(f"CMakeLists.txt: add `thistle_stage({name} GAME)` after thistle_bundle_assets() to get the Builds/ folder")
    return "\n".join(lines), changed, manual


def _migrate_source(text: str, ctor: str, label: str):
    """Adds the mount call after the line that constructs the App (or DedicatedServer)."""
    if "mount_default_paks" in text:
        return text, [], []
    rx = re.compile(rf"^(\s*)(?:thistle::)?{ctor}\s+\w+\s*[\{{(].*[\}})];\s*$", re.M)
    m = rx.search(text)
    prefix = "" if re.search(r"using\s+namespace\s+thistle\s*;", text) else "thistle::"
    call = f"mount_default_paks({prefix}embedded_pak_key());" if prefix == "" else f"thistle::mount_default_paks(thistle::embedded_pak_key());"
    if not m:
        return text, [], [f"{label}: right after you create the {ctor}, add: {call}"]
    comment = " // the shipped assets.pak, if there is one; loose files otherwise"
    new = text[:m.end()] + "\n" + m.group(1) + call + comment + text[m.end():]
    return new, [f"{label}: opens assets.pak at start"], []


def cmd_migrate(args) -> None:
    root = find_project_root(Path.cwd())
    proj = read_project(root)
    name = proj["name"]
    changes, manual = [], []
    edits = {}  # path -> new text

    cmake = root / "CMakeLists.txt"
    if cmake.exists():
        old = cmake.read_text(encoding="utf-8")
        new, c, m = _migrate_cmake(old, name, (root / "src" / "server.cpp").exists())
        changes += c
        manual += m
        if new != old:
            edits[cmake] = new
    else:
        manual.append("no CMakeLists.txt: `thistle init` makes one")

    for rel, ctor in (("src/main.cpp", "App"), ("src/server.cpp", "DedicatedServer")):
        path = root / rel
        if path.exists():
            old = path.read_text(encoding="utf-8")
            new, c, m = _migrate_source(old, ctor, rel)
            changes += c
            manual += m
            if new != old:
                edits[path] = new

    gi = root / ".gitignore"
    gi_old = gi.read_text(encoding="utf-8") if gi.exists() else ""
    wanted = ["build/", "build-server/", "Builds/", PAK_KEY_FILE, ".thistle-migrate-backup/"]
    gi_have = {line.strip() for line in gi_old.splitlines()}
    gi_missing = [w for w in wanted if w not in gi_have]
    if gi_missing:
        changes.append(".gitignore: adds " + ", ".join(gi_missing))
        edits[gi] = gi_old + ("" if not gi_old or gi_old.endswith("\n") else "\n") + "\n".join(gi_missing) + "\n"

    if proj.get("project_format") != PROJECT_FORMAT:
        changes.append(f"thistle.json: project_format {PROJECT_FORMAT}")

    engine_dir = re.search(r'set\(THISTLE_DIR\s+"([^"]+)"', cmake.read_text(encoding="utf-8")) if cmake.exists() else None
    if engine_dir:
        resolved = engine_dir.group(1).replace("${CMAKE_CURRENT_SOURCE_DIR}", str(root))
        if not (Path(resolved) / "CMakeLists.txt").exists():
            manual.append(f"CMakeLists.txt: THISTLE_DIR points at {engine_dir.group(1)}, where there's no engine. Pass "
                          "-DTHISTLE_DIR=<engine folder> or fix the line (`thistle` here lives in " + str(ENGINE_ROOT) + ")")

    if not changes and not manual:
        print("nothing to migrate: this project is already current")
        return
    for c in changes:
        print(tui.paint("would change" if args.dry_run else "changed", "green", "bold") + " " + c)
    for m in manual:
        print(tui.paint("by hand", "yellow", "bold") + " " + m)
    if args.dry_run:
        print("(dry run: nothing was written)")
        return
    if edits:
        backup = root / ".thistle-migrate-backup" / __import__("time").strftime("%Y%m%d-%H%M%S")
        for path, new in edits.items():
            if path.exists():
                dst = backup / path.relative_to(root)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dst)
            path.write_text(new, encoding="utf-8")
        print(f"the files it changed were copied to {backup} first")
    if proj.get("project_format") != PROJECT_FORMAT:
        proj["project_format"] = PROJECT_FORMAT
        write_project(root, proj)
    print("next: `thistle build` to check it still builds")


# --- update ----------------------------------------------------------------

def _git_out(*args: str, timeout: float = 10) -> "str | None":
    try:
        r = subprocess.run(["git", "-C", str(ENGINE_ROOT), *args], capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def _engine_behind() -> "int | None":
    """How many commits the engine checkout is behind the branch it follows, or None when that can't be told: not a git
    checkout, no network, a slow server (it gives up after 4 seconds), or THISTLE_NO_UPDATE_CHECK is set."""
    if os.environ.get("THISTLE_NO_UPDATE_CHECK") or not (ENGINE_ROOT / ".git").exists():
        return None
    upstream = _git_out("rev-parse", "--abbrev-ref", "@{u}", timeout=5)
    if not upstream or "/" not in upstream:
        return None
    remote, _, branch = upstream.partition("/")
    if _git_out("fetch", "--quiet", remote, branch, timeout=4) is None:
        return None
    count = _git_out("rev-list", "--count", "HEAD..FETCH_HEAD", timeout=5)
    return int(count) if count and count.isdigit() else None


def _tell_if_behind() -> None:
    behind = _engine_behind()
    if behind:
        print(tui.paint("thistle:", "yellow", "bold", stream=sys.stderr)
              + f" the engine is {behind} commit{'s' if behind != 1 else ''} behind. Run "
              + tui.paint("`thistle update`", "bold", stream=sys.stderr)
              + " to get them (THISTLE_NO_UPDATE_CHECK=1 turns this check off).", file=sys.stderr)


def cmd_update(args) -> None:
    before = _git_out("rev-parse", "HEAD")
    _update_engine()
    after = _git_out("rev-parse", "HEAD")
    if before == after:
        tui.ok("the engine is already up to date")
        return
    tui.ok(f"updated the engine at {ENGINE_ROOT}")
    log = _git_out("log", "--oneline", "-n", "15", f"{before}..{after}") if before else None
    if log:
        print("what's new:\n" + "\n".join("  " + line for line in log.splitlines()))
    print("next: in a game project, `thistle migrate` brings its files up to date, and `thistle editor install` rebuilds the editor.")


# --- main --------------------------------------------------------------


# --- help, typos and the menu ------------------------------------------------------

HELP_GROUPS = [
    ("Projects", [("new", "create a project (blank, fps, third-person, voxel, multiplayer)"),
                  ("init", "make the current folder a project"),
                  ("migrate", "bring an older project up to what `new` makes now"),
                  ("import-unity", "convert a Unity project"),
                  ("build-importer", "build the faster Rust Unity importer")]),
    ("Build and ship", [("build", "build the game (--release, --server, --verbose)"),
                        ("run", "build, then run it (--server for the dedicated server)"),
                        ("pak", "pack the built game's assets into an encrypted assets.pak")]),
    ("The project", [("version", "show, set or bump the version"),
                     ("modules", "list the optional engine modules"),
                     ("enable", "turn a module on (physics3d, debug_ui)"),
                     ("disable", "turn a module off")]),
    ("The engine", [("update", "update the engine to the newest version"),
                    ("editor", "install, update or run the Thistle Editor")]),
]
HELP_EXAMPLES = ["thistle new mygame -t fps", "thistle run --release", "thistle pak init && thistle build --release && thistle pak",
                 "thistle migrate --dry-run"]


def print_help() -> None:
    tui.heading("thistle: the Thistle engine's project tool")
    print(tui.paint("usage:", "dim") + " thistle <command> [options]      " + tui.paint("thistle <command> -h", "dim") + " for a command's options\n")
    width = max(len(name) for _, items in HELP_GROUPS for name, _ in items)
    for group, items in HELP_GROUPS:
        tui.heading(group)
        tui.table([(tui.paint(name, "cyan", "bold") + " " * (width - len(name)), desc) for name, desc in items])
        print()
    tui.heading("Examples")
    for example in HELP_EXAMPLES:
        print("  " + tui.paint("$", "dim") + " " + example)
    print("\n" + tui.paint("Run `thistle` with no command in a terminal for a menu.", "dim"))


def _menu_argv() -> "list | None":
    """The menu `thistle` shows by itself in a terminal. Returns the command line to run, or None to quit."""
    root = find_project_root(Path.cwd(), required=False)
    name = read_project(root)["name"] if root else None
    tui.heading("thistle" + (f"  {tui.paint('·', 'dim')}  {name}" if name else ""))
    if name:
        options = [("Run", "build and play the game"), ("Build", "build it (debug or release)"),
                   ("Pack assets", "make assets.pak for the built game"), ("Update", "update the engine"),
                   ("Modules", "list the optional engine modules"), ("Editor", "open the Thistle Editor"),
                   ("Help", "all commands"), ("Quit", "")]
    else:
        options = [("New project", "make a game"), ("Update", "update the engine"), ("Editor", "open the Thistle Editor"),
                   ("Help", "all commands"), ("Quit", "")]
    pick = tui.choose("What do you want to do?", options)
    if pick is None:
        return None
    label = options[pick][0]
    if label == "Run":
        mode = tui.choose("Run which build?", [("Debug", "fast to build, slower to run"), ("Release", "optimised")])
        return None if mode is None else ["run"] + (["--release"] if mode == 1 else [])
    if label == "Build":
        mode = tui.choose("Build which?", [("Debug", "fast to build, slower to run"), ("Release", "optimised")])
        return None if mode is None else ["build"] + (["--release"] if mode == 1 else [])
    if label == "Pack assets":
        return ["pak"]
    if label == "Update":
        return ["update"]
    if label == "Modules":
        return ["modules"]
    if label == "Editor":
        return ["editor", "run"]
    if label == "Help":
        return ["--help"]
    if label == "New project":
        title = tui.ask("Project name")
        if not title:
            return None
        kinds = list(TEMPLATE_KINDS.items())
        kind = tui.choose("Start from", [(k, v) for k, v in kinds])
        return None if kind is None else ["new", title, "-t", kinds[kind][0]]
    return None


def build_parser() -> "argparse.ArgumentParser":
    parser = argparse.ArgumentParser(prog="thistle", description="Thistle engine project tool")
    sub = parser.add_subparsers(dest="command", required=True)

    p_new = sub.add_parser("new", help="create a new project")
    p_new.add_argument("name")
    p_new.add_argument("--at", help="where to create it (default: next to the engine)")
    p_new.add_argument("--template", "-t", choices=list(TEMPLATE_KINDS), default="blank",
                       help="what to start from: " + "; ".join(f"{k}: {v}" for k, v in TEMPLATE_KINDS.items()))
    p_new.add_argument("--with", dest="modules", action="append", default=[], metavar="MODULE",
                       help="turn an optional engine module on from the start (repeatable): " + ", ".join(MODULES))
    p_new.set_defaults(func=cmd_new)

    p_init = sub.add_parser("init", help="make the current folder a Thistle project (adds what's missing, overwrites nothing)")
    p_init.add_argument("--name", help="the project's name (default: the folder's name)")
    p_init.set_defaults(func=cmd_init)

    p_unity = sub.add_parser("import-unity", help="convert a Unity project's scenes, prefabs, materials and assets (see docs/unity-import.md)")
    p_unity.add_argument("unity_project", help="the Unity project folder (the one with Assets/ in it)")
    p_unity.add_argument("--out", help="the Thistle project to write into (default: the current folder)")
    p_unity.add_argument("--force", action="store_true", help="overwrite files that already exist")
    p_unity.add_argument("--scene", action="append", default=[], metavar="NAME",
                         help="convert only this scene (its file name without .unity, or its path) and the files it uses; repeatable. Default: every scene")
    p_unity.add_argument("--ambient-scale", type=float, default=0.4, help="multiply Unity's ambient intensity by this (default 0.4)")
    p_unity.add_argument("--light-scale", type=float, default=0.28, help="multiply point and spot light intensities by this (default 0.28)")
    p_unity.add_argument("--sun-scale", type=float, default=1.0, help="multiply the directional light's intensity by this (default 1.0)")
    p_unity.add_argument("--blender", metavar="PATH", help="the Blender (or FBX2glTF) to convert .fbx models with; default: FBX2glTF or blender on PATH, or a standard Blender install")
    p_unity.add_argument("--no-fbx", action="store_true", help="don't convert .fbx models (just list them)")
    p_unity.add_argument("--python", action="store_true", help="use the Python importer even if the faster Rust one (thistle build-importer) is built")
    p_unity.set_defaults(func=cmd_import_unity)

    sub.add_parser("build-importer", help="build the Rust importer (needs cargo): thistle import-unity then uses it, about ten times faster").set_defaults(func=cmd_build_importer)

    p_build = sub.add_parser("build", help="configure + build the project in the current directory")
    p_build.add_argument("--release", action="store_true")
    p_build.add_argument("--verbose", "-v", action="store_true", help="show cmake's and the compiler's own output instead of a progress bar")
    p_build.add_argument("--server", action="store_true",
                         help="only the dedicated server (src/server.cpp), in build-server/, with no graphics")
    p_build.set_defaults(func=cmd_build)

    p_run = sub.add_parser("run", help="build (if needed), then run the result")
    p_run.add_argument("--release", action="store_true")
    p_run.add_argument("--verbose", "-v", action="store_true", help="show the build's own output instead of a progress bar")
    p_run.add_argument("--server", action="store_true",
                       help="build and run the dedicated server instead; what follows -- goes to it (--port 47001)")
    p_run.add_argument("--screenshot", metavar="FILE.png",
                       help="run the game, save one frame as a PNG, and quit (exit code 0, or 3 if it couldn't): for checking rendering and layout without looking")
    p_run.add_argument("--screenshot-frame", type=int, default=5, metavar="N",
                       help="which frame to save (default 5: assets and layout have settled; raise it for games that load for a while)")
    p_run.add_argument("args", nargs=argparse.REMAINDER, help=argparse.SUPPRESS)
    p_run.set_defaults(func=cmd_run)

    p_version = sub.add_parser("version", help="show or change the project's version")
    vsub = p_version.add_subparsers(dest="version_cmd", required=True)
    vsub.add_parser("show").set_defaults(func=cmd_version)
    p_set = vsub.add_parser("set")
    p_set.add_argument("value")
    p_set.set_defaults(func=cmd_version)
    p_bump = vsub.add_parser("bump")
    p_bump.add_argument("part", choices=["major", "minor", "patch"])
    p_bump.set_defaults(func=cmd_version)

    sub.add_parser("modules", help="list the optional engine modules, and which are on").set_defaults(func=cmd_modules)
    p_enable = sub.add_parser("enable", help="turn an optional engine module on (e.g. physics3d)")
    p_enable.add_argument("module")
    p_enable.set_defaults(func=cmd_enable)
    p_disable = sub.add_parser("disable", help="turn an optional engine module off")
    p_disable.add_argument("module")
    p_disable.set_defaults(func=cmd_disable)

    p_pak = sub.add_parser("pak", help="pack the built game's assets into an encrypted assets.pak (see docs/pak.md)")
    p_pak.set_defaults(func=cmd_pak, pak_cmd=None)
    def _pak_opts(p, files=False):
        p.add_argument("--password", help="encrypt with a password the game must be given at runtime (visible to other programs on this machine: prefer --password-env)")
        p.add_argument("--password-env", metavar="VAR", help="the password is in this environment variable")
        p.add_argument("--key-file", metavar="FILE", help="use this key file instead of pak.key")
        p.add_argument("--no-encryption", action="store_true", help="compress and checksum only")
        if files:
            p.add_argument("file", nargs="?", help="the pak (default: the built game's assets.pak)")
    _pak_opts(p_pak)
    p_pak.add_argument("--patch", type=int, metavar="N", help="make patchN.pak instead of assets.pak: it overrides single files (needs --only)")
    p_pak.add_argument("--only", nargs="+", metavar="FILE", help="with --patch: the files, under assets/, that go in the patch")
    psub = p_pak.add_subparsers(dest="pak_cmd")
    p_pinit = psub.add_parser("init", help="make pak.key, the key built into the game, and add it to .gitignore")
    p_pinit.add_argument("--force", action="store_true", help="replace an existing pak.key")
    for action, text in (("list", "list the files in a pak"), ("verify", "decrypt and check every file in a pak"), ("unpack", "write a pak's files to a folder")):
        pp = psub.add_parser(action, help=text)
        _pak_opts(pp, files=True)
        if action == "unpack":
            pp.add_argument("--out", required=True, metavar="DIR")

    p_migrate = sub.add_parser("migrate", help="update an older project's CMakeLists.txt, main.cpp and .gitignore to what `thistle new` makes now")
    p_migrate.add_argument("--dry-run", action="store_true", help="say what would change, change nothing")
    p_migrate.set_defaults(func=cmd_migrate)

    sub.add_parser("update", help="update the engine (this checkout) to the newest version").set_defaults(func=cmd_update)

    p_editor = sub.add_parser("editor", help="install/update/run the Thistle Editor (tools/thistle-editor)")
    esub = p_editor.add_subparsers(dest="editor_cmd", required=True)
    esub.add_parser("install", help="build the editor and put `thistle-editor` on your PATH").set_defaults(func=cmd_editor)
    esub.add_parser("update", help="pull the latest engine source, then rebuild+reinstall the editor").set_defaults(func=cmd_editor)
    p_erun = esub.add_parser("run", help="build (if needed) and run the editor without installing it")
    p_erun.add_argument("project", nargs="?", default=None,
                        help="the game folder to edit (default: the project you're in; its assets/ and scenes/ are what the editor shows)")
    p_erun.set_defaults(func=cmd_editor)
    return parser


def main() -> None:
    # Output into a pipe (the Thistle Editor reads it that way) is UTF-8 on
    # every OS. Otherwise Windows uses the locale's code page, and some of
    # those (Japanese, for one) can't encode the "—" in these messages. And
    # it goes out a line at a time: Python otherwise holds it back, so a
    # "$ cmake ..." line came out after cmake's own output, not before it.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

    parser = build_parser()
    argv = sys.argv[1:]
    commands = set(parser._subparsers._group_actions[0].choices)
    if not argv:
        if not tui.interactive():
            print_help()
            return
        argv = _menu_argv()
        if argv is None:
            return
    if argv[0] in ("-h", "--help"):
        print_help()
        return
    if not argv[0].startswith("-") and argv[0] not in commands:
        close = tui.suggest(argv[0], commands)
        print(f"thistle: unknown command '{argv[0]}'" + (f". Did you mean `{close}`?" if close else ". `thistle --help` lists the commands."),
              file=sys.stderr)
        sys.exit(2)
    args = parser.parse_args(argv)
    if args.func not in (cmd_update,) and not (args.command == "editor" and getattr(args, "editor_cmd", "") == "update"):
        _tell_if_behind()
    args.func(args)


if __name__ == "__main__":
    main()
