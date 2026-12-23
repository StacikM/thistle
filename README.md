<div align="center">

<img src="site/assets/favicon.svg" alt="Thistle logo" width="128">

# Thistle

**A small, simple, cross-platform C++ game engine for 2D and 3D games — built almost entirely by an AI, and held to a "did you actually run it?" bar the whole way.**

[![CI](https://img.shields.io/github/actions/workflow/status/StacikM/thistle/ci.yml?branch=main&label=CI&logo=github)](https://github.com/StacikM/thistle/actions/workflows/ci.yml)
[![platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-5865F2)](#platforms-whats-actually-been-verified)
[![made with](https://img.shields.io/badge/made%20with-C%2B%2B20-00599C?logo=cplusplus&logoColor=white)](include/thistle.hpp)
[![license](https://img.shields.io/github/license/StacikM/thistle?color=0a7bbb)](LICENSE)
[![stars](https://img.shields.io/github/stars/StacikM/thistle?style=flat&logo=github&color=f28c2e)](https://github.com/StacikM/thistle/stargazers)
[![docs](https://img.shields.io/badge/docs-thistle.stacik.dev-6bbf59)](https://thistle.stacik.dev/)

</div>

<p align="center">
  <img src="site/assets/forest.jpg" alt="forest_demo: 10,000 instanced trees with sun shadows and fog" width="32%">
  <img src="site/assets/voxel.jpg" alt="An endless block world from the voxel template" width="32%">
  <img src="site/assets/editor.png" alt="The Thistle Editor, a 3D level editor drawn with the engine itself" width="32%">
</p>

**macOS / Linux:**

```bash
curl -fsSL https://raw.githubusercontent.com/StacikM/thistle/main/install.sh | bash
thistle new mygame --template fps && cd mygame && thistle run
```

**Windows (PowerShell):**

```powershell
irm https://raw.githubusercontent.com/StacikM/thistle/main/install.ps1 | iex
thistle new mygame --template fps; cd mygame; thistle run
```

Two commands, and you're walking around a playable first-person game whose whole source is one ~200-line `main.cpp` you can read in a sitting.

---

## Contents

- [Why this exists](#why-this-exists)
- [What it looks like](#what-it-looks-like)
- [Features](#features)
- [Platforms: what's actually been verified](#platforms-whats-actually-been-verified)
- [Install](#install)
- [Your first game](#your-first-game)
- [The `thistle` CLI](#the-thistle-cli)
- [Templates](#templates)
- [Thistle Editor](#thistle-editor)
- [Learning it](#learning-it)
- [Documentation](#documentation)
- [Using the engine without the CLI](#using-the-engine-without-the-cli)
- [Building and testing the engine itself](#building-and-testing-the-engine-itself)
- [Repository layout](#repository-layout)
- [What Thistle is not](#what-thistle-is-not)
- [Built by AI, on purpose](#built-by-ai-on-purpose)
- [Contributing](#contributing)
- [Credits](#credits)
- [License](#license)

---

## Why this exists

Thistle is an explicit experiment: **can an AI build something a beginner can actually pick up and use** — not just something technically impressive?

Existing engines in this space have a real reputation for the opposite. Cocos2d alone shipped three incompatible codebases under one name (Cocos2d-x, Cocos2d-js, Cocos Creator), and its old project-generator CLI required Python 2 — dead since January 2020, and gone from macOS entirely. The bar this project is trying to clear isn't "does it render a triangle," it's **"would a beginner's first hour with this be spent making something, or fighting the tooling?"**

That's why:

- **There's one header.** `#include <thistle.hpp>` and you have the whole engine. There's exactly one file of API to ever look at.
- **There's one callback.** Your game is a lambda that runs every frame. You draw a rectangle, it's drawn. No scene tree you're forced into, no render passes to manage.
- **The CLI has no dependencies.** It's one Python 3 file using only the standard library. If Python 3 runs, the tool runs.
- **Generated projects are plain CMake.** Nothing about your game depends on the CLI continuing to exist.
- **The docs tell you what doesn't work.** Every doc in [`docs/`](docs/) says which of its claims were seen working on real hardware and which only compile.

## What it looks like

**2D** — a whole program:

```cpp
#include <thistle.hpp>
using namespace thistle;

int main() {
    App app{{.title = "My Game", .width = 1280, .height = 720}};

    app.update([&](Frame f) {
        f.clear(rgb(0.05f, 0.05f, 0.08f));
        f.rect({100, 100}, {200, 80}, rgb(0.3f, 0.6f, 0.9f));
        f.text("hello", {110, 120}, {.size = 32, .color = white});  // needs a font: load_font("assets/font.ttf")
    });

    return app.run();
}
```

`Frame f` is your entire interface to the world that frame — input, drawing, time. If you're used to retained-mode engines this will feel wrong for about ten minutes, and then you'll stop thinking about it. State lives in whatever you capture into the lambda, or in an `App::scene` if you want named screens with enter/exit hooks.

**3D** — same idea, `thistle::three`:

```cpp
#include <thistle.hpp>
using namespace thistle;
using namespace thistle::three;

int main() {
    App app{{.title = "My 3D Game", .width = 1280, .height = 720}};

    World world;                                        // sun, sky, fog: settings that stay
    Camera camera;
    FlyCamera fly;                                      // click to capture the mouse, WASD to fly
    const Model duck = load_model("assets/Duck.glb");   // any .glb / .obj

    app.update([&](Frame f) {
        fly.update(camera, f);
        world.box({0, -0.05f, 0}, {20, 0.1f, 20}, rgb(0.4f, 0.6f, 0.35f));  // ground
        world.draw(duck, {0, 0, 0});
        world.sphere({3, 1, 0}, 0.5f, coral);
        world.render(f, camera);                        // draw it all, once
    });
    return app.run();
}
```

Right-handed, +Y up, 1 unit = 1 meter, angles in radians — the same conventions as glTF and OpenGL. See [docs/3d.md](docs/3d.md).

## Features

| Area | What you get | Docs |
|---|---|---|
| **2D drawing** | Shapes, sprites, sprite sheets and animation, 9-slice, text, camera with zoom/shake, blend modes, post-processing | [drawing.md](docs/drawing.md) |
| **3D renderer** (`thistle::three`) | Lit renderer, metallic-roughness PBR for glTF, opt-in HDR bloom/tonemapping, sun shadows, point and spot lights, sky and fog, instancing, LOD and CPU occlusion culling | [3d.md](docs/3d.md) |
| **Models** | glTF / GLB and OBJ + MTL | [3d.md](docs/3d.md) |
| **Animation** | Skeletal animation from glTF, crossfades, attaching things to joints, skeletons built in code | [animation.md](docs/animation.md) |
| **Block worlds** | Minecraft- or Teardown-style voxels, textured or flat-colored, endless generated worlds, saving, MagicaVoxel import | [voxels.md](docs/voxels.md) |
| **Terrain & particles** | Heightmap terrain, particles and billboards | [3d.md](docs/3d.md) |
| **Characters** | Built-in character controller (walls, slopes, steps, jumping) plus first-person, fly and orbit cameras | [3d.md](docs/3d.md) |
| **2D physics** | Box2D: bodies, sensors, raycasts, moving platforms | [physics.md](docs/physics.md) |
| **3D physics** *(opt-in)* | Jolt rigid bodies and Teardown-style voxel destruction | [physics3d.md](docs/physics3d.md) |
| **UI & scenes** | Immediate-mode widgets, `Menu`, anchors, a `Node` scene graph, tilemaps, `App::scene` | [ui-and-scenes.md](docs/ui-and-scenes.md) |
| **Debug UI** *(opt-in)* | Dear ImGui windows for tuning and stats | [ui-and-scenes.md](docs/ui-and-scenes.md) |
| **Input** | Keyboard, mouse, touch, gamepad | [input-and-audio.md](docs/input-and-audio.md) |
| **Audio** | miniaudio: sound effects, music, 3D positional sound | [input-and-audio.md](docs/input-and-audio.md) |
| **Networking** | Async HTTP, plus a Mirror-flavored realtime layer (synced fields, Commands, ClientRpcs) over TCP, and multiplayer block worlds | [networking.md](docs/networking.md) |
| **Dedicated servers** | A headless engine (`thistle_server`) that builds on a bare VPS, with a console, `server.json` settings, logs, passwords, max players and a clean stop that saves | [dedicated-servers.md](docs/dedicated-servers.md) |
| **Save data & platform** | Save files, clipboard, haptics, text input, logging, platform queries | [platform-and-networking.md](docs/platform-and-networking.md) |
| **3D levels** | Levels made in the Thistle Editor, loaded with `three::Scene3D`: spawn points, triggers, properties, physics bodies | [scene3d.md](docs/scene3d.md) |
| **In-app purchases** | StoreKit (iOS / macOS) | [iap.md](docs/iap.md) |
| **Crash handler** | A local report file and a native popup on every crash. No telemetry, ever | [crash-handler.md](docs/crash-handler.md) |
| **Screenshots from code** | `THISTLE_SCREENSHOT=out.png` or `save_screenshot()` — look at a frame without a person at the screen | [cli.md](docs/cli.md#taking-a-screenshot) |
| **Unity import** | `thistle import-unity`: scenes, prefabs, materials and assets | [unity-import.md](docs/unity-import.md) |

There's also the older "minor 3D" mode on `Frame` (`camera3d`, `cube`, `sphere3d`, `mesh3d`…), layered on the 2D renderer with one fixed light. It still works; new 3D games should use `thistle::three`.

**Built on other people's good work:** [sokol](https://github.com/floooh/sokol) (window and GPU), [Box2D](https://github.com/erincatto/box2d), [Jolt Physics](https://github.com/jrouwe/JoltPhysics), [cgltf](https://github.com/jkuhlmann/cgltf), [miniaudio](https://github.com/mackron/miniaudio), [fontstash](https://github.com/memononen/fontstash), [stb](https://github.com/nothings/stb), [Dear ImGui](https://github.com/ocornut/imgui) and [nlohmann/json](https://github.com/nlohmann/json).

## Platforms: what's actually been verified

"Compiles" and "works" are different words in this repo. This table keeps them apart.

| Platform | Graphics backend | Status |
|---|---|---|
| **macOS** | Metal | 2D engine, StoreKit and the CLI have had the most real use here — the engine was written on a Mac. The 3D templates and the editor were run by the owner on a MacBook (M2) and reported working; the 3D demos and post-processing haven't been run there. |
| **Windows** | D3D11 | The 3D demos, the 3D templates and the editor were run by the owner on Windows 11 with an RTX 4070 Super and reported working. |
| **Linux** | OpenGL (GLCore) | Every 3D feature was run and screenshotted under Xvfb with Mesa's software renderer (llvmpipe) — not a GPU driver. |
| **iOS** | Metal | Supported by the engine (only a Mac can build for it). Not built in CI, and 3D hasn't been run on an iPhone or iPad. See [building.md](docs/building.md). |
| **Android** | GLES3 | Builds, links and packages into a real APK with no Gradle. **2D rendering has been tested on a Samsung Galaxy Tab S6 Lite** (SM-P615, Android 13, 1200×2000); the owner played a 2D game on it with text and sound; textures and 3D on a device are not verified — see [android.md](docs/android.md). |
| **Web** | GLES3 | In principle. Nobody has tried it. |

CI builds the engine, the examples, the editor and the templates on real **macOS, Windows and Linux** runners on every push — with the optional modules off and on — and runs the headless test suites. CI has no GPU, so anything visual is still checked by a person (or by a screenshot) on real hardware. [docs/3d.md](docs/3d.md#whats-been-verified) has the full list of what's been checked where.

### Which OS should I develop on?

- **Making a 2D game:** macOS is the most-used, but all three desktop OSes are supported and tested in CI.
- **Making a 3D game:** Windows or macOS — the 3D templates and the editor have been run on a real GPU on both (D3D11 and Metal). Windows has had more of it: the demos were run there too.
- **Shipping to iOS:** you need a Mac.

## Install

### What you need

The CLI itself only needs **Python 3** and **Git**. Building a game also needs **CMake 3.20+** and a **C++20 compiler**:

| OS | Compiler & tools |
|---|---|
| **Windows** | Visual Studio 2022 (or its free Build Tools) with "Desktop development with C++", and CMake (`winget install Kitware.CMake`) |
| **macOS** | `xcode-select --install` and `brew install cmake` |
| **Linux** | GCC or Clang, CMake, and the X11/OpenGL headers — on Debian/Ubuntu: `libgl1-mesa-dev libx11-dev libxi-dev libxcursor-dev libxrandr-dev` |

Without CMake, `thistle build` and `thistle run` stop and tell you what to install.

### macOS / Linux

```bash
curl -fsSL https://raw.githubusercontent.com/StacikM/thistle/main/install.sh | bash
```

This clones the engine to `~/.thistle` and links `thistle` into `~/.local/bin` (override with `THISTLE_HOME` and `THISTLE_BIN_DIR`). Re-running it does a `git pull` — that's the whole update mechanism.

Rather not pipe a script into bash? Fair. It does exactly this:

```bash
git clone https://github.com/StacikM/thistle.git ~/.thistle
ln -s ~/.thistle/tools/thistle-cli/thistle.py ~/.local/bin/thistle
chmod +x ~/.thistle/tools/thistle-cli/thistle.py
```

### Windows

In PowerShell:

```powershell
irm https://raw.githubusercontent.com/StacikM/thistle/main/install.ps1 | iex
```

It clones the engine to `%USERPROFILE%\.thistle`, writes a small `thistle.bat` wrapper to `%USERPROFILE%\.local\bin` (no symlink, so no Developer Mode or admin prompt needed), and adds that folder to your user `PATH`. Same `THISTLE_HOME` / `THISTLE_BIN_DIR` overrides as the Mac/Linux script. Running it again updates.

Rather read it first? Download [`install.ps1`](install.ps1) and run `.\install.ps1`, or use [`install.bat`](install.bat) from Command Prompt, which does the same but prints the `PATH` command for you to run instead of changing `PATH` itself.

## Your first game

```bash
thistle new mygame        # a window and two shapes, zero assets needed
cd mygame
thistle run               # builds (first time compiles the engine), then runs
```

What you get is an ordinary CMake project:

```
mygame/
  CMakeLists.txt      # wired to the engine, bundles assets/ next to the game
  thistle.json        # name, version, template, enabled modules
  src/
    main.cpp          # your game
    version.hpp.in    # becomes generated/version.hpp (GAME_VERSION)
  assets/             # textures, sounds, fonts, levels
  README.md
  .gitignore
```

Open `src/main.cpp`, change something, `thistle run` again. On Windows, the build folder also contains a Visual Studio solution (`build\mygame.sln`) with the game already set as the startup project, so F5 works.

> **Text needs a font.** There's no built-in font — drop a `.ttf` in `assets/` and call `load_font()`. The 3D templates come with one (Inter).

## The `thistle` CLI

| Command | What it does |
|---|---|
| `thistle new <name> [--template KIND] [--with MODULE]` | Scaffold a new project |
| `thistle init` | Make the current folder a Thistle project (never overwrites files) |
| `thistle build [--release] [--server]` | Configure on first run, then build on all cores. Uses ccache/sccache and Ninja if installed |
| `thistle run [--release] [--server] [-- ARGS]` | Build, then run the game from its folder |
| `thistle run --screenshot out.png` | Run, save one frame as a PNG, quit — for scripts and AI agents |
| `thistle version show` / `set X.Y.Z` / `bump major\|minor\|patch` | Manage the version baked into your game |
| `thistle modules` / `enable` / `disable <module>` | Toggle optional modules: `physics3d` (Jolt), `debug_ui` (Dear ImGui) |
| `thistle editor install` / `update` / `run` | Build, update or run the Thistle Editor |
| `thistle import-unity <project>` | Convert a Unity project's scenes, prefabs, materials and assets |
| `thistle build-importer` | Build the optional Rust Unity importer (~10× faster on big projects) |

Full reference: [docs/cli.md](docs/cli.md).

## Templates

`thistle new mygame --template <kind>` gives you a complete, playable game to start from. Each 3D one is a single `src/main.cpp` of 200–350 lines, written to be read and changed, with its level in `assets/scenes/` so you can open it in the editor.

| Template | What it is |
|---|---|
| `blank` *(default)* | A window and two shapes. The smallest 2D start. |
| `fps` | First person: walk a level made in the editor, shoot the targets, reach the exit. Mouse look, sprint, jump, a HUD. |
| `third-person` | A character behind an orbiting camera that pulls in instead of clipping through walls. Collect coins, ride a jump pad, reach the flag. |
| `voxel` | An endless textured block world generated as you walk. Break, place and build with a hotbar, fly, day/night cycle, saved chunks. |
| `multiplayer` | A game *and* its dedicated server. Players see each other in an arena; the server hands out spawn points, checks moves, and takes typed commands (`list`, `kick 2 being rude`). |

## Thistle Editor

A 3D level editor for `thistle::three`, drawn with the engine's own 2D API (not ImGui) and rendering your level with the same renderer your game uses — what you see is what the game draws.

- Place models, shapes, lights, trigger volumes and spawn points with move / rotate / scale gizmos
- Group things, make prefabs, and give objects properties your game reads
- Paint block objects (voxels) with brushes and a box tool
- Drop models and MagicaVoxel files onto the window to import them
- Set the sun, sky and fog — with undo for everything
- A projects screen: recent projects, New project (the templates, as a form), Open folder
- **Build & run** your game from inside the editor

Levels save as `.scene.json` in your game's `assets/scenes/`; the game loads them with `three::Scene3D` ([docs/scene3d.md](docs/scene3d.md)).

```bash
thistle editor run       # build (if needed) and run it on the project you're in
thistle editor install   # put `thistle-editor` on your PATH
thistle editor update    # pull the latest engine, rebuild, reinstall
```

See [tools/thistle-editor/README.md](tools/thistle-editor/README.md) for how to use it and exactly what's been tested.

## Learning it

[**docs/learn-by-example.md**](docs/learn-by-example.md) is the place to start. It's **nineteen small runnable programs** in learning order — window, coordinates, delta time, input, entities, sprites, collision, tiles, physics, camera, UI, scenes, audio, saving, juice, levels, debugging — and **ten recipes** for common game pieces: a top-down shooter, Asteroids-style flight, health and damage, timers, an enemy state machine, wave spawning, a dialogue box, drag-and-drop inventory, Sokoban with undo, and touch controls.

Every one is a complete file that builds as part of the repo, so they can't quietly rot:

```bash
cmake -S . -B build -DTHISTLE_BUILD_DOC_EXAMPLES=ON
cmake --build build --target doc_examples
cd build && ./doc_guide_01_hello
```

Coming from GDevelop? [docs/from-gdevelop.md](docs/from-gdevelop.md) translates events, objects, behaviors, layers and variables into Thistle terms.

## Documentation

All of it lives in [`docs/`](docs/) (and at [thistle.stacik.dev](https://thistle.stacik.dev/), a website built from the same files by [`site/build.py`](site/build.py)). Each doc is written for the person about to use the feature, and ends with what has and hasn't been verified.

| Getting started | Engine | Tools & platforms |
|---|---|---|
| [Docs index](docs/README.md) | [Drawing](docs/drawing.md) | [CLI](docs/cli.md) |
| [Learn by example](docs/learn-by-example.md) | [UI & scenes](docs/ui-and-scenes.md) | [Building](docs/building.md) |
| [From GDevelop](docs/from-gdevelop.md) | [Input & audio](docs/input-and-audio.md) | [Unity import](docs/unity-import.md) |
| | [Physics (2D)](docs/physics.md) | [Android](docs/android.md) |
| | [3D](docs/3d.md) | [In-app purchases](docs/iap.md) |
| | [Voxels](docs/voxels.md) | [Crash handler](docs/crash-handler.md) |
| | [Animation](docs/animation.md) | [Dedicated servers](docs/dedicated-servers.md) |
| | [3D levels (Scene3D)](docs/scene3d.md) | |
| | [Physics (3D)](docs/physics3d.md) | |
| | [Networking](docs/networking.md) | |
| | [Platform & save data](docs/platform-and-networking.md) | |

## Using the engine without the CLI

The engine is a CMake library target, not a package. Vendor the source and add it as a subdirectory:

```cmake
cmake_minimum_required(VERSION 3.20)
project(mygame LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_subdirectory(../thistle ${CMAKE_BINARY_DIR}/thistle)

add_executable(mygame src/main.cpp)
target_link_libraries(mygame PRIVATE thistle)
thistle_bundle_assets(mygame ${CMAKE_SOURCE_DIR}/assets)   # copy assets/ next to the game
```

There's no `find_package(Thistle)`, no prebuilt binaries and no package-manager entry — on purpose. Useful CMake options:

| Option | Default | What it does |
|---|---|---|
| `THISTLE_PHYSICS3D` | `OFF` | Build `three::Physics3D` on Jolt |
| `THISTLE_DEBUG_UI` | `OFF` | Build the Dear ImGui debug UI |
| `THISTLE_SERVER_ONLY` | `OFF` | Build only `thistle_server`, the headless engine for dedicated servers |
| `THISTLE_DEBUG` | `OFF` | The in-app debug log overlay |
| `THISTLE_BUILD_SMOKETEST` | `OFF` | Build the example programs, templates and headless tests |
| `THISTLE_BUILD_DOC_EXAMPLES` | `OFF` | Build the programs shown in `docs/` |

[docs/building.md](docs/building.md) has the whole per-platform story, including the MinGW/MSVC gotchas that were already found and fixed.

## Building and testing the engine itself

```bash
cmake -S . -B build -DTHISTLE_BUILD_SMOKETEST=ON
cmake --build build
ctest --test-dir build --output-on-failure
```

`ctest` runs the headless suites — networking, scene save/load, UI anchors, 2D and 3D math, Box2D and Jolt physics, collision, meshes, models, voxels, the character controller, particles, terrain, 3D audio, multiplayer voxels, animation, editor levels, the CLI, dedicated servers and voxel destruction. These are real assertions, not "did it not crash." On Linux, `screenshot_smoketest` also renders a frame under `xvfb-run` and checks the PNG.

The programs in `examples/` are smoketests and demos, not sample games — each exists to prove one specific thing works. Worth running yourself: `forest_demo`, `terrain_demo`, `voxel_demo`, `endless_demo`, `animation_demo`, `physics_demo`, `post_demo` and `model_viewer`.

## Repository layout

```
include/thistle.hpp        the entire public API — one header, on purpose
src/                       the engine: thistle.cpp (2D + core), three_*.cpp (3D), net/save/log,
                           platform glue, and the headless server build
src/shaders/               3D shaders (.glsl) and their generated, committed .glsl.h
examples/                  smoketests and demos (plus examples/android/, a Gradle-free APK build)
docs/                      one Markdown file per feature area; docs/examples/ holds the guide programs
tools/thistle-cli/         the `thistle` CLI and the project templates
tools/thistle-editor/      the Thistle Editor
tools/thistle-import/      the optional Rust Unity importer
site/                      the documentation website builder
install.sh, install.bat    the installers
```

## What Thistle is not

Know this before you invest a week in it:

- **It is not Unreal.** It's not even close. Lighting is classic — a sun with shadows, point and spot lights, sky-colored ambient. PBR applies to materials that ask for it and to glTF models. There are no environment reflections, no global illumination and no material editor.
- **The editor places things and paints blocks.** It doesn't script, animate or build a game for you.
- **The 3D renderer hasn't been run on a phone or the web yet**, and on a Mac only the templates and the editor have been.
- **Android is only verified for 2D rendering**, on one tablet (Galaxy Tab S6 Lite, Android 13); 3D and textures on a device haven't been checked, and the web build is untested.
- **In-app purchases are StoreKit only** (iOS / macOS) — read [iap.md](docs/iap.md)'s verification section before you assume a purchase has ever gone through.
- **The networking layer is TCP client/server** with a deliberately limited scope — read [networking.md](docs/networking.md)'s scope section before you plan a game around it.

## Built by AI, on purpose

Almost every line here (~99%) was written by Claude, Anthropic's AI — directed and verified at every step by a human who tested on real hardware, actually ran things instead of assuming they worked, and pushed back whenever something was hand-wavy.

That's not a disclaimer tucked at the bottom of the page. It's the premise of the project: this is what an AI building real infrastructure looks like when it's held to a real "does it actually work" bar instead of "does it look plausible." Some of the bugs this caught are written up in the docs — a character sinking through blocks at high frame rates on a real GPU, a template that rendered a blank window because it had no font, a build step that never copied new levels, CLI output lost in a pipe on Windows. Judge the code on that basis, and check [`docs/`](docs/) for the places where that bar hasn't been fully cleared yet.

## Contributing

Read [AGENTS.md](AGENTS.md) first — it covers the repo layout, the conventions, and the one rule that matters most here: **don't claim something works unless you actually ran it.** If you can only prove it compiles, say exactly that, in the PR and in the doc.

Bug reports and "this doc is wrong" issues are very welcome. If a doc contradicts the code, the code is right and the doc is a bug.

## Credits

Thistle stands on [sokol](https://github.com/floooh/sokol) by Andre Weissflog, [Box2D](https://github.com/erincatto/box2d) by Erin Catto, [Jolt Physics](https://github.com/jrouwe/JoltPhysics) by Jorrit Rouwe, [miniaudio](https://github.com/mackron/miniaudio) by David Reid, [cgltf](https://github.com/jkuhlmann/cgltf) by Johannes Kuhlmann, [fontstash](https://github.com/memononen/fontstash) by Mikko Mononen, [stb](https://github.com/nothings/stb) by Sean Barrett, [Dear ImGui](https://github.com/ocornut/imgui) by Omar Cornut and [nlohmann/json](https://github.com/nlohmann/json) by Niels Lohmann. The 3D templates use the [Inter](https://rsms.me/inter/) font (SIL OFL).

## License

MIT — see [LICENSE](LICENSE).
