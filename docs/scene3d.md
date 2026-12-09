# 3D levels (`three::Scene3D`)

A level made in the [Thistle Editor](../tools/thistle-editor/README.md), or in code. It's a list of named things. Each is a model, a built-in shape, a block object (voxels), a light, a trigger volume, a spawn point or an empty (a group), with a transform relative to its parent. Plus the environment: sun, sky, fog, ambient light. The editor saves one as `assets/scenes/<name>.scene.json`, and your game loads it.

```cpp
using namespace thistle::three;

Scene3D level;
level.load("assets/scenes/level1.scene.json");

const int start = level.find("player_start");
if (start >= 0) player.position = level.world_transform(start).position;

app.update([&](Frame f) {
    level.draw(world);          // models, shapes and lights, plus sun/sky/fog
    world.render(f, camera);
});
```

`draw()` goes every frame, like every other `World` call. It draws the models, shapes and block objects, adds the lights, and (unless you pass `environment = false`) sets `world.sun`, `world.sky`, `world.fog` and `world.ambient` from the file. A cube-map skybox isn't part of the file, so one you put on `world.sky.skybox` stays.

Triggers, spawn points and empties don't draw. They're there for your game to read.

## Reading a level

`level.entities` is a plain vector of `SceneEntity`: `name`, `kind`, `parent` (an index, -1 at the top), `transform` (relative to the parent), `model` (a path), `color`, light settings, `properties`, and for block objects, `voxels`.

- **Where something is**: `world_transform(i)` goes through its parents. `transform` alone is relative to the parent, and it's only the same thing for entities at the top.
- **Finding things**: `find("name")` (the first one with that name, or -1), `children(i)` (`children(-1)` gives the top-level ones), or just loop over `entities` and look at `kind`.
- **Properties** are free-form string pairs set in the editor's Inspector: `e.property("health", "100")` returns the value, or the fallback if it isn't set. Parse numbers yourself (`std::stof`). The editor attaches no meaning to them. They're how a level says "this door goes to level 2" or "this crate has 20 hp".
- **Triggers**: `level.inside(i, point)` says whether a point is inside the entity's box, rotation and parents' scale included. That's the whole trigger API. Check your player against the triggers every frame, and track whether they were already inside if you want "on enter".

```cpp
bool was_in_exit = false;
// every frame:
const int exit = level.find("exit");
const bool in_exit = exit >= 0 && level.inside(exit, player.position);
if (in_exit && !was_in_exit) load_next_level(level.entities[exit].property("goes_to"));
was_in_exit = in_exit;
```

- **Block objects** (`Kind::Voxels`): `e.voxels` is a `std::shared_ptr<VoxelWorld>` with the blocks. It's a real world: `raycast()` it, edit it with `set()`, sync it with `VoxelSync`. Its grid's corner (block 0,0,0) is at the entity's position and it turns with the entity's rotation, through its parents; scale doesn't apply (the size is `voxel_size`). Copies of a `SceneEntity` or a `Scene3D` share these worlds; `e.voxels->copy()` makes a separate one.
- **Walking on it**: `level.add_colliders(solid)` fills a `CollisionWorld` for the built-in `CharacterController` (no physics library needed).

```cpp
CollisionWorld solid;
level.add_colliders(solid);
// every frame:
player.update(solid, look.move_input(f), f.key_pressed(Key::Space), f.dt);
```

  What becomes solid:
  - Shapes and models, by their triangles, turned and scaled as placed. Planes are one-sided floors.
  - Block objects, as their live voxel worlds. Breaking a block opens the gap at once. They collide as if unturned: the built-in collision treats grids as axis-aligned, and a turned one logs a warning.
  - Not lights, triggers, spawn points or empties, and not anything with the property `solid` = `false` (decoration, pickups, a sea you should fall into).
  - The property **`collider`** picks how a model collides: `mesh` (the default: its triangles, exactly), `box` (one box around the whole model: far cheaper to walk on than a dense mesh, but a statue's arms stick out of it) or `none` (the same as `solid` = `false`). Anything else logs and uses the mesh.

  It returns the collision ids it added. The level's voxel worlds must outlive the `CollisionWorld`. The `fps`, `third-person` and `voxel` templates (`thistle new --template ...`) are complete games built this way.
- **Physics**: a level doesn't make rigid bodies by itself, because only your game knows what should fall and what's decoration. With `Physics3D` (see [physics3d.md](physics3d.md)), the usual start is to make the shapes solid:

```cpp
for (int i = 0; i < (int)level.entities.size(); ++i) {
    const SceneEntity& e = level.entities[i];
    const Transform t = level.world_transform(i);
    if (e.kind == SceneEntity::Kind::Box || e.kind == SceneEntity::Kind::Plane) {
        BodySettings b;
        b.collider = Collider::box(e.kind == SceneEntity::Kind::Plane ? vec3{t.scale.x, 0.02f, t.scale.z} : t.scale);
        b.type = BodyType::Static;
        b.position = t.position;
        b.rotation = t.rotation;
        physics.add(b);
    } else if (e.kind == SceneEntity::Kind::Model) {
        physics.add_static(level.model(i), t);   // its triangles, exactly
    }
}
```

Block objects are a `VoxelWorld` each (`e.voxels`), so they go into physics like any block world, colliders following every edit: `physics.add_static(*e.voxels)`. Or hand one to `VoxelDestruction` and blow it up. Build the physics after `load()`, which puts each world where its entity is. If you move one yourself later, call `level.place_voxels()`.

`model(i)` is the loaded model of a `Kind::Model` entity. `local_bounds(i)` is its unrotated box before the transform: the model's own for models, a unit box for shapes and triggers, a person-sized box for spawns.

## Building or changing one in code

It's all plain data, so games can make levels too, or change one after loading it: `add(entity)` returns the new index, `remove(i)` also removes everything under it (and indices after it shift down; `remove({i, j, k})` removes several at once, which removing them one by one wouldn't get right), `set_parent(child, parent)` keeps it where it is in the world (and refuses to put something under its own child), and `set_world_transform(i, t)` places something in world space whatever its parent. `save(path)` writes the file.

## Shapes and sizes

Shapes are unit-sized and scaled by the transform, the same as `World::box()` and friends: a box is 1×1×1, a sphere is 1 across, a cylinder and a cone are 1 across and 1 tall, a plane is 1×1, and a **wedge** is a 1 m cube cut into a ramp. All are centered on their position. A wedge is full height at its +Z end and comes to an edge at -Z (the sloped face looks up and toward -Z); turn it to point the ramp where you want. A `scale` of (4, 2, 6) makes a ramp 4 wide, 2 high at the top and 6 long. It's also `World::wedge()` and `wedge_mesh()`. So a `scale` of (4, 1, 2) on a box makes a 4×1×2 box, and on a plane a 4×2 floor.

## The file

JSON, written with sorted keys and two-space indents so it diffs well in git:

```json
{
  "thistle_scene": 1,
  "environment": {
    "ambient": 0.55,
    "sun": {"direction": [..], "color": [..], "intensity": 1, "shadows": true, "shadow_distance": .., "shadow_strength": ..},
    "sky": {"top": [..], "horizon": [..], "ground": [..], "sun_disc": true, "visible": true},
    "fog": {"enabled": false, "start": 30, "end": 150, "color": [..], "match_sky": true}
  },
  "entities": [
    {"name": "crate", "kind": "box", "parent": -1,
     "position": [0, 0.5, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1], "color": [0.75, 0.6, 0.45, 1],
     "properties": [["hp", "20"]]}
  ]
}
```

- `kind` is one of `empty`, `model`, `box`, `sphere`, `cylinder`, `cone`, `plane`, `point_light`, `spot_light`, `trigger`, `spawn`, `voxels`, `wedge`. Anything else reads as `empty`.
- Models and shapes can add `"texture"` and `"normal_texture"` (image paths, like `model`), `"metallic"` and `"roughness"` (0 to 1: they turn on physically based shading, see [3d.md](3d.md#pbr-materials-post-processing-lod-occlusion-culling)) and `"uv_scale"` (`[x, y]`: how many times the texture repeats across a face). None of them is written unless it's set, so a file that doesn't use them is unchanged. Any of them draws the entity with its own material: on a model that replaces every part's material, so leave them off a model that has textures of its own.
- Block objects add `"blocks"`: `VoxelWorld::serialize()` (block types, blocks, block size; run-length compressed) in base64. Measured: the editor's 75-block example with 13 block types is 1.2 KB of text, and a 448-block MagicaVoxel tree is 1.1 KB. Size grows with how varied the blocks are more than with how many there are. With a texture atlas, they also add `"atlas"` (an image path) and `"atlas_tile"` (its tile size in pixels). Damaged block data loads as an empty object, with a warning, and the rest of the scene still loads.
- `rotation` is a quaternion (x, y, z, w). `spot_angle` is in radians, half the cone's opening.
- Models add `"model": "assets/ship.glb"`, lights add `intensity` and `range`, spot lights add `spot_angle`. Properties are a list of pairs, so their order is kept.
- `parent` is an index into `entities`. On load, a parent that's missing, or that would make a loop, is set to -1 instead of trusted, so a hand-edited file can't hang anything.
- Loading and re-saving without changes gives the identical file.

### Prefabs

An entity with `"prefab": "assets/prefabs/door.prefab.json"` (and no other look; leave its kind `empty`) is an *instance*: it stands for everything in that file, placed under it. The prefab file is an ordinary scene file (only its `entities` are used; its sun, sky and fog are ignored), so you can build one in the editor and open it like any scene. The instance keeps its own transform and `properties`; the contents come from the file, so editing the prefab changes every instance the next time a scene loads. A prefab may hold instances of other prefabs (up to 8 deep; a prefab that contains itself stops there with a warning). A missing prefab file logs a warning and leaves an empty instance.

In memory, an instance's contents are real entities with `from_prefab = true`, parented under the instance and placed after every real entity. `to_json()` leaves them out (the file names the prefab instead), `add()` inserts real entities before them, and `expand_prefabs()` rebuilds them from the files (after adding an instance, or after a prefab file changed). Block objects inside a prefab are copied per instance, so one instance's blocks changing doesn't change another's. Properties on an instance are on its root only: a game that wants a door's `locked` reads it from the instance, not from the parts. Overrides beyond transform and properties (a different color for one instance, say) aren't supported.

## Things to know

- **Paths are relative to the working directory**, like every other file in Thistle: the editor writes `assets/...` and the game runs with its `assets/` folder beside it.
- **`to_json(false)`** leaves blocks out. It's quick, and meant for comparing (the editor uses it to see whether an edit changed anything). It doesn't load back with blocks.
- **Models are loaded once per path and shared** by every scene in the program. They're never unloaded (the editor reloads the scene on every undo, so re-loading them would be slow). For a game with a few levels, that's fine. With hundreds of distinct models across levels, they all stay in memory.
- **`world_transform` walks up the parents each call.** Levels have hundreds of things, not millions, so that's cheap, but cache it for anything that doesn't move.

## What's been verified

- **Prefabs** (`scene3d_smoketest`): contents follow the real entities and are marked; adding a real entity goes before them; each instance's parts sit where that instance is; an instance's bounds are the box around what it holds; saving writes only the real entities and the prefab's path (not its contents), and loading expands them again; an instance keeps its own properties; editing the prefab file changes the next load; removing an instance takes its contents; a prefab inside a prefab expands; two instances don't share blocks; a self-containing prefab stops expanding; a missing file doesn't crash.

- **Per-entity materials, wedges and the `collider` property** (`scene3d_smoketest`, `mesh3d_smoketest`): the new fields and the wedge kind round-trip byte for byte, and an entity that sets none of them writes none of the keys; the wedge mesh is a closed, outward-wound mesh with the right volume and slope normal; a character walks up a wedge ramp onto a platform and stands at the right height; `collider = box` makes a ray that misses a dense sphere's curve land on its bounding box, and `none` adds nothing. **Not checked:** how a textured entity *looks* (the test draws it without error; nobody has looked at it), and the Thistle Editor has no controls for any of it (it loads and draws them, and a wedge has a name and color there).
- **A known gap in the character controller, found while testing the wedge:** a character that walks up a ramp whose high end is a bare vertical wall (nothing to step onto) and keeps pushing into that wall can sink through the slope. Ramps that lead onto something, which is what ramps are for, work. It's old code this change didn't touch; it needs its own look.

- **`scene3d_smoketest`** (ctest, headless) checks:
  - world transforms through a rotated, scaled parent, against hand-computed positions
  - `set_world_transform` and `set_parent` keeping things in place
  - refusing a parent loop
  - `remove()` taking children along and renumbering the rest
  - properties
  - the JSON round trip being byte-identical
  - repairing a file with bad parents
  - `inside()` on a turned trigger under a scaled parent, with points just inside and just outside each face
  - removing several at once: a parent listed after its own child, and another after both
  - block objects:
    - blocks, block types, block size and the atlas setting round-trip through the file byte for byte
    - `place_voxels()` puts the grid at the entity's world position through a turned parent, and `load()` does it too
    - `local_bounds()` follows edits
    - damaged block data loads as an empty object
    - `VoxelWorld::copy()` is separate from the original
    - `set_block_type()` changes a type (and ignores air and unknown ids)
  - `add_colliders()`: a floor, a wall turned 45° (a ray stops exactly at its turned face), a decoration with `solid` = `false` that doesn't block, a light that isn't added, and a block object a character dropped over lands on
  - `draw()` applying the environment
  - `to_euler()`, which the editor uses to show rotations as angles
- The three 3D templates were played under Xvfb:
  - **fps:** shooting a target, the exit refusing while one is left, then finishing.
  - **third-person:** coins collected, the jump pad's throw landing on its marker, the goal, falling into the sea.
  - **voxel:** a new world with the house stamped in, then an edit surviving a quit and relaunch.
- The three templates and the editor were also run by the owner on Windows 11 with an NVIDIA RTX 4070 Super (D3D11), and on a MacBook (M2, Metal), and reported working on both.
- The editor was used to make, save and reopen scenes under Xvfb. The saved files were checked value by value (see the editor's README for exactly what was clicked).
- Editor to game, end to end (Xvfb): the three template levels open in the editor with their hierarchy, settings and the voxel template's house as a block object. In the fps template's level a target was deleted in the editor and saved (the file compared equal to the original apart from that entity), then `thistle run`, typed in the game's `src/` folder, rebuilt and started the game, whose HUD counted 7 targets instead of 8. That test is what found the asset copy not reaching an unchanged game on Windows/Linux (see [cli.md](cli.md)). Nobody has yet built a level from nothing in the editor and played it.
