# The `thistle` CLI

`tools/thistle-cli/thistle.py` — one file, standard library only, no dependencies to install. That's not a minimalism flex, it's the actual point: the thing this tool exists to fix is exactly the problem old Cocos2d tooling had — its project generator required Python 2, dead since January 2020 and gone from macOS entirely. If Python 3 runs at all, this has everything it needs.

## Installing

The CLI itself needs only Python 3 and Git. Building a game needs **CMake** (3.20 or newer) and a **C++20 compiler**:

- **Windows:** Visual Studio 2022, or its free Build Tools, with the "Desktop development with C++" workload. CMake from https://cmake.org/download/ or `winget install Kitware.CMake`. Visual Studio also bundles a CMake, but it's only on the `PATH` inside "Developer PowerShell for VS 2022".
- **macOS:** Xcode's command line tools (`xcode-select --install`) and `brew install cmake`.
- **Linux:** GCC or Clang, CMake, and the X11/OpenGL headers (on Debian/Ubuntu: `libgl1-mesa-dev libx11-dev libxi-dev libxcursor-dev libxrandr-dev`).

Without CMake, `thistle build` and `thistle run` stop and say what to install.

```bash
curl -fsSL https://raw.githubusercontent.com/StacikM/thistle/main/install.sh | bash
```

Clones the engine to `~/.thistle` (override with `THISTLE_HOME`) and symlinks `thistle.py` as `thistle` on your `PATH` (`~/.local/bin` by default, override with `THISTLE_BIN_DIR`). Re-running it later just does a `git pull` — that's the whole update mechanism, there's no separate "upgrade" command. Verified for real: a clean clone via this exact script, through `thistle new` → `thistle build`, produces a real linked binary — see `install.sh`'s own comment for why there's no prebuilt package instead.

If you'd rather not run someone else's install script blind (fair), do the two steps it does by hand:

```bash
git clone https://github.com/StacikM/thistle.git ~/.thistle
ln -s ~/.thistle/tools/thistle-cli/thistle.py ~/.local/bin/thistle   # anywhere on your PATH works
chmod +x ~/.thistle/tools/thistle-cli/thistle.py
```

Then it's `thistle new`/`thistle build`/`thistle run` from anywhere.

### Windows

In PowerShell:

```powershell
irm https://raw.githubusercontent.com/StacikM/thistle/main/install.ps1 | iex
```

It needs `git` and Python 3 on `PATH`. It actually runs each Python it finds (`python`, then `py -3`), because on a fresh Windows `python` can be the Microsoft Store stub, which is on `PATH` but only opens the Store. It clones or pulls the engine to `%USERPROFILE%\.thistle`, writes the same `thistle.bat` wrapper as `install.bat` (below) to `%USERPROFILE%\.local\bin`, and adds that folder to your user `PATH` in the registry. It keeps entries like `%USERPROFILE%\...` as they were instead of expanding them, and tells Explorer so new terminals see the change without signing out. Errors are thrown, never `exit`, because under `irm | iex` the script runs in your own session and `exit` would close the window.

What's been checked: the script was run under PowerShell 7.4 on Linux, through `Invoke-Expression` like the one-liner. That covered a fresh install, an update, a fake Store-stub `python` (it fell through to the next Python), and no `git` (a clear error, and the session stayed open). **Not yet run on Windows**, so the `PATH` change in the registry, the Explorer notification, Windows PowerShell 5.1 and the wrapper itself running under `cmd` are written but unverified.

Or from Command Prompt:

```bat
install.bat
```

Same defaults, same env var names (`THISTLE_HOME`, `THISTLE_BIN_DIR`), same idea — clone/pull to `%USERPROFILE%\.thistle`, then a `thistle` command on your `PATH` (`%USERPROFILE%\.local\bin` by default). It writes a one-line `thistle.bat` wrapper (`python "<engine>\tools\thistle-cli\thistle.py" %*`) instead of a symlink — creating a real symlink on Windows needs Developer Mode or an elevated prompt, and this needs neither. Requires `git` and `python` (or the `py` launcher) on `PATH`. Download `install.bat` from the repo and run it locally. Unlike `install.ps1` it doesn't change `PATH`: it prints the command to add the folder.

## What `new` actually generates

A complete, ordinary CMake project — nothing about it depends on the CLI continuing to exist. If you never touch this tool again after scaffolding, `cmake -S . -B build && cmake --build build` still works, because that's literally what `thistle build` runs under the hood. The CLI is a convenience layer over a real project, not a black box you're locked into.

```
mygame/
  CMakeLists.txt     # wired to the engine via THISTLE_DIR, calls thistle_bundle_assets()
  thistle.json        # {"name": "mygame", "version": "1.0.0"} (+ "modules" once you enable one)
  src/
    main.cpp           # starter: a moving circle + a rect, zero assets required
    version.hpp.in      # configure_file() template — becomes generated/version.hpp
  assets/               # empty; drop textures/audio/fonts here
  README.md
  .gitignore
```

`THISTLE_DIR` is written relative to the project, so the engine and the project can move together. When they're on different Windows drives (`C:` and `D:`) there's no relative path, and it's written absolute; this broke `new` and `init` there until CI's Windows runners (temporary folder on `C:`, checkout on `D:`) caught it. The CLI reads and writes its files as UTF-8, and its output is UTF-8 when it goes into a pipe (the Thistle Editor reads it that way), so a Windows locale such as Japanese doesn't change either.

The starter `main.cpp` deliberately draws shapes, not text — text needs a `.ttf` loaded via `load_font()` first, there's no built-in font, and a starter that silently renders a blank black window because nobody dropped a font in `assets/` yet is a real bug that shipped once during this feature's own testing (screenshotted, confirmed blank, fixed). The version instead shows up in the window title bar (`"mygame v1.0.0"`), which needs no font at all.

## What it looks like in a terminal

In a terminal the CLI is coloured and tidier; piped (the Thistle Editor and CI read it that way), or with `NO_COLOR` set, it prints the plain text it always did. Standard library only: the colour, bar and menu code is `tools/thistle-cli/tui.py`.

- **`thistle`** on its own opens a menu (arrow keys or `j`/`k` to move, Enter to choose, a number to jump, `q` to quit): inside a project, Run / Build / Pack assets / Update / Modules / Editor / Help; outside one, New project / Update / Editor / Help. Piped, it prints the help. `thistle --help` is the grouped, coloured list of commands with examples; `thistle <command> -h` is the command's own options. A mistyped command gets "Did you mean `build`?".
- **`thistle build`, `run`, `pak`, `editor install`** show one progress line (a bar and the step it's on, from ninja's or make's own counter; a spinner where the generator gives none) and keep everything cmake printed in `build/thistle-build.log`. A failure prints the last 40 lines and where the log is. `--verbose` (`-v`) shows cmake's own output instead.
- Symbols (`✓ ✗ ⚠`) fall back to ASCII on a terminal whose encoding can't print them. `THISTLE_PLAIN=1` turns the bar and menu off even on a terminal; `THISTLE_COLOR=1` forces colour on.

**Verified:** on Linux, under a pseudo-terminal (`cli_smoketest`: the menu draws, redraws on arrow keys, quits, and Help prints the help) and by running a real condensed build of a game project on one. **Not verified:** Windows terminals (the code that switches on colour in Windows consoles and reads arrow keys there, `msvcrt`, has only been compiled and run by CI in its non-terminal paths), macOS Terminal, and unusual terminals (tmux, the VS Code terminal).

## Commands

- **`thistle new <name> [--at PATH] [--template KIND]`** — scaffold a project. Default location is next to the engine (matching the existing convention every project in this repo already uses); `--at` overrides it. `--template` picks what it starts as:
  - `blank` (the default): a window and two shapes, the smallest 2D start.
  - `fps`: first person. Walk a level made in the Thistle Editor, shoot the targets, reach the exit. Mouse look, sprint, jump, a HUD.
  - `third-person`: a character behind an orbiting camera that pulls in instead of going through walls. Collect coins, ride a jump pad, reach the flag. Falling in the sea respawns you.
  - `voxel`: an endless textured block world, generated as you walk. Break, place and build with a hotbar, fly, a day/night cycle. The changed chunks are saved between runs, and a house made as a block object in the editor is stamped in at the start.
  - `multiplayer`: a game and its dedicated server. Players run around an arena and see each other; the server (`src/server.cpp`, no window) gives each a spawn point, checks their moves, and takes commands typed into it (`list`, `kick 2 being rude`, ...). The game opens on a connect screen that shows why a connection failed or ended. What they share is `src/shared.hpp`. See [dedicated-servers.md](dedicated-servers.md).

  The three 3D templates come with their level in `assets/scenes/` (open it with `thistle editor run`), a UI font in `assets/fonts/` (Inter, OFL, license included), and a README section on what the code reads from the level. Each is one `src/main.cpp` of 200–350 lines, meant to be read and changed. Every template sets `AppConfig::save_name` to the project name, so the version in the window title can change without moving the save data (see [platform-and-networking.md](platform-and-networking.md)).

  `--with MODULE` (repeatable) turns an optional engine module on from the start, the same as `thistle enable` afterwards: `thistle new mygame --template fps --with physics3d`. The template is recorded in `thistle.json` (`"template": "fps"`), which is how the Thistle Editor's project list shows what each project started as.

  The editor's New project form runs this command, so a project made there is the same as one made here.
- **`thistle run`** and **`thistle run --server`** look for the built programs in `Builds/<platform>/<name>/` (see [building.md](building.md#where-a-built-game-ends-up-thistle_stage)) and fall back to `build/`.
- **Build speed.** `thistle build` uses `ccache` or `sccache` if either is on your `PATH`, and Ninja on Linux/macOS if installed. Measured on 4 cores (Linux, Release, GCC): a game's first build took 72 s; after deleting `build/` and building again with ccache it took 37 s (the rest is CMake re-fetching the engine's dependencies). Windows (MSVC) and macOS were not timed. The cache only helps when the same folder paths are rebuilt, so it doesn't speed up the first build of a *new* project.
- **`thistle build-importer`** — builds the Rust importer (`tools/thistle-import`, needs cargo) that `import-unity` then uses on its own, about ten times faster on big projects. Optional: without it `import-unity` runs the Python one. See [unity-import.md](unity-import.md#a-faster-importer-in-rust).
- **`thistle import-unity <unity-project> [--out DIR] [--force]`** — converts a Unity project's scenes, prefabs, materials and assets into Thistle ones. See [unity-import.md](unity-import.md) for what carries over and what doesn't.
- **`thistle run --screenshot out.png [--screenshot-frame N]`** — builds and runs the game, saves one frame (default the 5th) as a PNG, and quits: exit code 0, or 3 with the reason if it couldn't. For checking rendering and layout from a script or an AI agent without anyone looking at a window. It's the engine reading `THISTLE_SCREENSHOT` / `THISTLE_SCREENSHOT_FRAME`, so a built game does it too, with no change to your code. See below for what's verified.
- **`thistle init [--name NAME]`** — makes the current folder a Thistle project. It adds what `thistle new` would have made (`thistle.json`, `CMakeLists.txt`, `src/main.cpp`, `src/version.hpp.in`, `README.md`, `.gitignore`, `assets/`), but only what's missing: a file that's already there is never overwritten, and it lists what it added and what it kept. The name defaults to the folder's, made valid (`My Game!` → `My-Game`). If the folder already had its own `CMakeLists.txt`, that one is kept, and it says how to add the engine to it. It refuses a folder that already has a `thistle.json`. The editor's "Make it a Thistle project" runs this.
- **`thistle build [--release] [--server]`** — configures on first run (creates `build/`), then just builds on every call after, on all CPU cores (`--parallel`: without it Make compiled one file at a time, and the first build, which compiles the engine, took several times longer). Debug by default.
- **Visual Studio (Windows):** `thistle build` configures with plain `cmake -S . -B build`, and on Windows CMake's default is the newest Visual Studio generator it knows, so the build folder gets a solution, `build\<name>.sln`, which `thistle build` prints the path of when it finishes. Open it in Visual Studio and build or debug there as usual. New projects set the game as the startup project and F5's working folder (otherwise Visual Studio starts on `ALL_BUILD`, which can't be run, and a game started from `build\` wouldn't find its `assets\`); a project made before this has two lines to add at the end of its `CMakeLists.txt`, shown in `tools/thistle-cli/templates/CMakeLists.txt.in`. **Visual Studio 2026 needs CMake 4.2 or newer** (its generator is "Visual Studio 18 2026"); with an older CMake that generator doesn't exist, and you can instead use Visual Studio's File > Open > Folder on the project, which reads `CMakeLists.txt` directly. To choose the generator yourself, configure once by hand (`cmake -S . -B build -G "Visual Studio 18 2026"`) and `thistle build` will keep using that `build/`. Not run on Windows or with VS 2026 by me: the `.sln` path comes from how CMake's default generator behaves, and the CLI change only prints a path it finds.
- **`thistle run [--release] [--server] [-- ARGS]`** — builds, then runs the resulting binary in its place (`exec`), with anything after `--` as its arguments. Finds it under whatever your platform's generator actually produced (`.app` bundle on macOS, `Debug/`/`Release/` subfolder on Windows' multi-config generator, a plain binary on Linux) so you never have to know that path yourself. It runs it from that folder, where the build copied `assets/` (the way a player's copy runs), so it works from anywhere inside the project, `src/` included. Windows has no real `exec` (Python's starts the program and exits at once, so a terminal got its prompt back while the game was still running, and the game's exit code was lost), so there it runs the game as a child, waits for it, and exits with the game's exit code.

  Just before starting the game it prints `$ <the game's path>`: the Thistle Editor's Build & run reads that line to know the build is done and the game is running. When its output goes into a pipe, the CLI writes it a line at a time and flushes before handing over. Before, Python held the line back and `exec` threw it away, so the editor kept saying "Building" while the game ran, and "The build failed" when it closed. Found on the owner's Windows 11 PC. It hadn't shown in the container these docs were tested in, because that environment sets `PYTHONUNBUFFERED=1`; `cli_smoketest` now checks the handover without it.
- **`--server`** (build and run) — a project's dedicated server: `src/server.cpp`, built as `<name>-server` on the headless engine (the `multiplayer` template has one; any project gets one by adding the file). `thistle build` builds it along with the game; `thistle build --server` builds only it, in `build-server/` with `-DTHISTLE_SERVER_ONLY=ON`, so it works on a machine with no graphics libraries. `thistle run --server -- --port 47001` builds it and runs it from its folder, where its `server.json`, `logs/` and save data go. A project without `src/server.cpp` is told so; one made by an older `thistle new` is told which lines its `CMakeLists.txt` needs. See [dedicated-servers.md](dedicated-servers.md).
- **`thistle version show`** / **`set X.Y.Z`** / **`bump major|minor|patch`** — reads/writes `thistle.json`. No network behavior of any kind — this is metadata, not an updater (see below).
- **`thistle modules`** / **`enable <module>`** / **`disable <module>`** — optional engine modules, big enough that a game has to ask for them. Right now: `physics3d` (Jolt rigid bodies and voxel destruction, see [physics3d.md](physics3d.md)) and `debug_ui` (Dear ImGui debug windows, see [ui-and-scenes.md](ui-and-scenes.md)). Switching writes `"modules": {...}` into `thistle.json`; the generated `CMakeLists.txt` reads it before adding the engine, and the `CONFIGURE_DEPENDS` line below makes the next build reconfigure by itself. Projects made by an older `thistle new` don't read modules — `enable` notices and prints the lines to add rather than editing your CMake for you.
- **`thistle pak init`** / **`thistle pak`** / **`thistle pak --patch N --only FILE...`** / **`thistle pak list|verify|unpack`** — pack the built game's assets into one encrypted `assets.pak`; see [pak.md](pak.md) for the workflow and, importantly, what it does and doesn't protect.
- **`thistle update`** — updates the engine (the checkout this `thistle` runs from) to the newest version: the same fast-forward, or reset when the history was rewritten and the checkout has no changes of its own, as `thistle editor update`, but without rebuilding the editor. It lists the commits that came in. Afterwards, `thistle migrate` brings a game project's files up to date, and `thistle editor install` rebuilds the editor.

  **The update check.** Every other `thistle` command first asks the engine's remote whether the checkout is behind and, if it is, prints `thistle: the engine is N commits behind. Run `thistle update`...` on stderr, then carries on. It's a `git fetch` that gives up after 4 seconds and says nothing if there's no network, the checkout isn't a git clone, or it has no upstream, so it never stops a command from running; it does add the fetch's time (usually well under a second) to each call. `THISTLE_NO_UPDATE_CHECK=1` turns it off. Checked against a local "remote" in `cli_smoketest` (behind by 0 and by 2, the opt-out, `update`, an unreachable server); not timed against GitHub.
- **`thistle migrate [--dry-run]`** — updates a project made by an older `thistle new` to what the current one makes: the `CMakeLists.txt` (optional-modules block, the `pak.key` block, the server lines when there's a `src/server.cpp`, `thistle_stage`), a `mount_default_paks(...)` line in `src/main.cpp` and `src/server.cpp`, `.gitignore` entries, and `"project_format"` in `thistle.json`. Every step looks for what it adds first, so a second run changes nothing; whatever it changes is copied to `.thistle-migrate-backup/<time>/` first. A file it can't safely edit by machine (a `main.cpp` that doesn't create its `App` on one line, say) is reported with the exact line to add. It does not touch your game code or assets, and it does not change the engine: `thistle editor update` pulls that. Checked by `cli_smoketest` on a project taken apart to look old, not on real old projects from the wild, so use `--dry-run` first and look at the backup if something surprises you.
- **`thistle editor install`** — builds `tools/thistle-editor` and puts a `thistle-editor` launcher on your `PATH` (same default/override as the `thistle` command itself: `~/.local/bin`, or `THISTLE_BIN_DIR`). A symlink on Unix, a one-line wrapper `.bat` on Windows (same reasoning as `install.bat` above).
- **`thistle editor update`** — `git pull --ff-only` on the engine checkout (the editor's source lives in the same repo, so this is the same update mechanism as the engine itself), then rebuilds and reinstalls.
- **`thistle editor run [project]`** — builds (if needed) and runs the editor in its place (on Windows, as a child it waits for, like `thistle run`), without touching your `PATH`. It edits the project folder you name, or else the project you're in (the nearest folder up with a `thistle.json`). The installed `thistle-editor` takes the same optional folder argument.

Unlike `new`/`build`/`run`/`version`, `thistle editor` doesn't need a `thistle.json` project in your current directory — it builds from the engine checkout itself, so it works from anywhere. Run outside any project, the editor works in its own folder.

## How the version actually gets into your code

`thistle.json` → `configure_file()` in `CMakeLists.txt` → `generated/version.hpp` → `#include <version.hpp>` → `GAME_VERSION` as a `const char*`. The generation happens at CMake *configure* time, not build time, which means editing `thistle.json` alone wouldn't normally be picked up by a plain `cmake --build` — this bit a real test run of this exact tool (bump to 1.1.1, rebuild, header still said 1.0.0). The fix is `set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "thistle.json")` in the generated `CMakeLists.txt`, which tells the build system to check that file's timestamp and reconfigure automatically before building if it changed. Already in the template; if you ever hand-write a similar "bake a value from a file into a header" pattern elsewhere, remember this line or you'll chase the same "why is it stale" confusion.

## `thistle_bundle_assets()` — the actual bug this tool's existence surfaced

Every generated project calls this once, in its `CMakeLists.txt`. It's not part of the CLI — it's a `function()` defined in the *engine's* top-level `CMakeLists.txt`, because before this existed, only the Apple half of "copy assets next to the built game" had ever been written anywhere in this project (Fling's own `CMakeLists.txt` has `MACOSX_PACKAGE_LOCATION` handling; Windows and Linux never got the equivalent). `thistle_bundle_assets(target assets_dir)` fixes that for good: Apple gets the existing bundle treatment, Windows/Linux get `assets/` copied next to the executable on every build. That used to be a post-build step, which only runs when the program is relinked: a level saved in the Thistle Editor never reached a game whose code hadn't changed. Found by editing a template's level in the editor and rebuilding; now any build copies what changed. On Apple, a file added to `assets/` after the project was configured (a level saved under a new name, a model the editor imported) makes the next build reconfigure and bundle it. Any project — including eventually Fling, if it's worth migrating — can call this one function instead of re-deriving per-platform bundling logic from scratch.

## What this deliberately doesn't do (yet)

No interactive prompts, no dependency/package management. It scaffolds a project (blank, or one of the three 3D game templates) and gets out of the way. If that shape stops fitting as more games get built on this engine, extend the templates — don't build a second, fancier tool before the first one has proven itself on a real project. (Editor integration exists now — `thistle editor install`/`update`/`run` — see above; that's the one thing this section used to list as deliberately missing.)


## Taking a screenshot

```bash
thistle run --screenshot shot.png                  # frame 5
thistle run --screenshot shot.png --screenshot-frame 60   # a game that loads for a second first
THISTLE_SCREENSHOT=shot.png ./mygame               # the same, on a built game
```

It still opens a window (briefly: it quits the moment the frame is saved), because the picture comes from the real framebuffer. On a Linux machine with no display, use a virtual one: `xvfb-run -a thistle run --screenshot shot.png` (with Mesa's software OpenGL, no GPU needed). The PNG is the window's size, opaque, 2D and 3D and the debug overlay as drawn.

### Several pictures in one run: `save_screenshot()`

`THISTLE_SCREENSHOT` saves one frame and quits, so a script that wants six views would launch the game six times. From inside the game, `save_screenshot(path)` saves a frame and keeps going:

```cpp
app.update([&](Frame f) {
    // ... draw the frame ...
    if (settled_frames == 20) save_screenshot("shots/lobby.png");   // written at the end of this frame
});
```

- It saves the **finished** frame the call is made in: 3D, 2D, the debug overlay and any post effect, all drawn by the same update callback. The file is written after the frame is complete, never from inside your callback (the 3D scene isn't drawn yet at that point, which is why this is an engine call and not something you can do yourself).
- Several calls in one frame are fine; each path gets that frame. Missing folders in the path are made.
- It returns `false` at once, and logs why once, on a backend that can't be read back (below). A read that fails later is logged and that request dropped; the game goes on.
- `THISTLE_SCREENSHOT` and `THISTLE_SCREENSHOT_FRAME` behave exactly as before (one frame, then exit).
- If the OS isn't drawing the window at all (minimized), no frame finishes and nothing is saved until it is.

**What's been verified:** Linux with OpenGL, under `xvfb-run` and Mesa's software renderer (`screenshot_smoketest`, ctest, runs a program that draws a lit 3D box and two 2D rectangles and checks the PNG's size, orientation and pixel colors; and a run that calls `save_screenshot()` on three frames and checks three differently-drawn PNGs, each showing its own frame, with the program running on until it quits itself). **Windows (Direct3D 11): written, compiles in CI, never run**: the code copies the swap chain's back buffer to a staging texture; try it and tell me. **macOS (Metal) and the rest: not supported**, and it says so and exits 3. A multisampled back buffer isn't supported either. The game runs from its own folder, so give a path you mean (`thistle run` makes a relative one absolute for you first).
