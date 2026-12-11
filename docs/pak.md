# Pak files

A pak is one file, `assets.pak`, that holds a game's assets compressed and (optionally) encrypted. Ship it instead of an `assets/` folder and nobody can copy your models, textures and levels by opening a folder.

## What this protects, and what it doesn't

Read this before relying on it.

- **A key built into the game** (the default, `thistle pak init`) keeps people from opening `assets.pak` with a tool or a double-click, and hides the file names. It does **not** stop someone who can run your game: the key is in the program, and a person with a debugger or a few hours can find it. Treat it as a lock on a door that's closed, not a safe.
- **A password the game gets at runtime** (`PakKey::from_password`) is real protection for as long as the player doesn't have the password. The pak's key is derived from it with Argon2id, so it is not in the file or the program. You get the password from your own server after whatever check you want (an account login, a purchase), and the game mounts the pak with it. A wrong password mounts nothing.
- **Neither stops a player who is allowed to see the assets from saving them once they're loaded** into memory or onto the GPU. That's true of every engine's pak system, Unreal's included.
- The file is checked as well as encrypted (XChaCha20-Poly1305): a damaged or tampered pak fails to load a file instead of giving you garbage. An unencrypted pak keeps BLAKE2b checksums.

## The workflow

1. Develop with loose files in `assets/`, as always. Nothing about paks gets in the way.
2. `thistle pak init` once: makes `pak.key` (and puts it in `.gitignore`). Back it up. The key is built into the game, so the game has to be built after the key exists.
3. `thistle build --release`, then `thistle pak`. This writes `assets.pak` next to the built game in `Builds/<platform>/<name>/` and removes the loose `assets/` copies there. Ship that folder.
4. The game opens it at start: new projects call `mount_default_paks(embedded_pak_key())` right after creating the `App`. With no pak next to it, the game just uses loose files, which is what a development run is. (`thistle migrate` adds that line to an older project.)

`thistle build` copies the loose assets next to the game again; if you build after packing, pack again before you zip it.

### Files that stay loose: `_DONOTPAK`

A file whose name ends in `_DONOTPAK` before the extension (`login_DONOTPAK.png`, `title_DONOTPAK.glb`) is never packed: `thistle pak` leaves it in the shipped `assets/` folder. Use it for what a player must see **before** the game has the password, such as a sign-in screen. The engine finds it the usual way, as `assets/login_DONOTPAK.png`.

### A password instead of the built-in key

```bash
thistle pak --password-env GAME_PAK_PASSWORD
```

(`--password` works too but shows up in the process list.) The game then has to be given the password:

```cpp
App app{{...}};
// ... after the player signs in and your server hands over the password:
std::string error;
if (!thistle::mount_pak("assets.pak", thistle::PakKey::from_password(password), &error)) {
    // wrong password, or the pak is damaged: `error` says which
}
```

Until it's mounted, the game can only see loose files, so everything before that point has to be `_DONOTPAK` or code. A game with a password pak doesn't need `pak.key` at all (`--password-env` wins over it).

Key derivation uses 64 MiB of memory and takes a moment on purpose; that is what makes guessing the password slow.

### Patches

```bash
thistle pak --patch 1 --only scenes/level.scene.json textures/rock.png
```

writes `patch1.pak` next to `assets.pak`. `mount_default_paks` mounts `assets.pak` and then `patch1.pak`, `patch2.pak`, ... in that order, and a file in a later pak replaces the same file in an earlier one. Patches are encrypted the same way as the base pak.

### The dedicated server

The server gets its own `assets.pak` in `Builds/<platform>/<name>/Server/`, packed by the same `thistle pak` from the same project `assets/`. It uses the same key as the game when there is a `pak.key`, and isn't encrypted otherwise (including with a password pak: the password is for players). The multiplayer template's server mounts it with `mount_default_paks(embedded_pak_key())`.

### Looking inside

```bash
thistle pak list            # the files in the built game's assets.pak
thistle pak verify          # decrypt and check every file
thistle pak unpack --out dir
```

They use `pak.key` unless you pass `--password-env`, `--key-file` or `--no-encryption`.

## In code

`mount_pak`, `unmount_pak`, `mount_default_paks`, `pak_files`, `pak_has`, `write_pak` and `unpack_pak` are in `thistle.hpp` (search "pak files"). Everything that loads an asset by path checks mounted paks first (newest first), then the disk: textures, fonts, the window icon, sounds and music, models (OBJ and glTF, including a glTF's separate texture files), `Scene3D` and `load_scene` files, tilemaps, `read_asset_text`. Paths are case-sensitive in a pak even on Windows, so `assets/Hero.png` must be asked for as `assets/Hero.png`. Save files, `server.json` and logs are not assets and stay on disk.

## What was run, and what wasn't

- `pak_smoketest` (also built against the headless server library) packs real files and checks: contents and file names not readable in the file; wrong password, no password and wrong key refused; a flipped bit caught, in encrypted and unencrypted paks; a damaged header refused; patches overriding the base pak; an `.obj` loading from a pak with the loose file gone; `unpack`. Linux only.
- Real run: a `thistle new --template fps` project, built, packed with `thistle pak`, loose assets deleted, started under Xvfb with a screenshot: the level and the HUD font came out of the encrypted pak. Linux/OpenGL.
- `cli_smoketest` checks `thistle pak init` and `thistle migrate`.
- **Not run:** Windows and macOS (the random-number code, `bcrypt` linking and the file handling compile there in CI but nothing exercised them with a pak), sounds and music from a pak (the code that serves them is built, but the machine had no audio device), and Android: paks are not supported there; the APK keeps its own asset system.
- Files are decrypted whole into memory when opened, so a streamed song costs its size in RAM while it plays, and a pak can't hold a file over 2 GB.
- Reading a pak isn't free: each file is decrypted and checked every time it's loaded. It has not been measured against loose files.
