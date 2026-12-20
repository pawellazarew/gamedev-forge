# sculta-kit

Build procedural hard-surface assets with [Sculta](https://github.com/wrong-nebula/sculta) and merge rigid assemblies with Blender. The tool preserves triangle geometry and materials. The build report counts scene instances and material primitives.

## Install

Use Python 3, `curl`, and Blender 5.x. Run these commands from `gamedev-forge`:

```bash
python3 sculta-kit/install_sculta.py
python3 sculta-kit/sculta_kit.py doctor
```

The installer downloads Sculta 0.4.7 and `sculta-mcp` from the official release. It verifies a pinned SHA-256 for each supported macOS or Linux architecture. The binaries go to `~/.local/bin` by default. It refuses to overwrite different binaries. Use `--prefix` to install elsewhere. Set `SCULTA_BIN` and `BLENDER_APP` to absolute executable paths to override tool discovery. The CLI works without MCP or an AI service.

## Build

Create a `.sculta` source. Run `sculta spec` to read the language reference. For independent motion, put each rigid assembly in its own named top-level group. Set the pivot when you create the group. For example:

```text
body = box(1.2,0.8,0.4) | bevel(all,0.035) | group("Chassis",pivot=(0,0,0))
wheel = cyl(0.35,0.18,axis=x) | move(0.7,0,0.35) | group("Wheel_R",pivot=(0.7,0,0.35))
```

Build the model into a new or empty directory:

```bash
python3 sculta-kit/sculta_kit.py build rover.sculta --out build/rover \
  --mode rigid --max-triangles 8000 --max-meshes 8
```

- `--mode static` merges the entire scene into one mesh at the world origin.
- `--mode rigid` makes one mesh per named scene root. Each root retains its pivot and transform. Group independently animated parts at the root level.
- `--max-triangles`, `--max-meshes`, and `--max-primitives` fail the build when a specified budget is exceeded. A primitive is a triangle group with one material. It can require a separate draw call per render pass. Three.js GLTFLoader can create separate Mesh children for material primitives. For parts with the same PBR finish, use one white material and vertex colors (`vcolor`) in Sculta. Require `--max-primitives 1` for a single-draw static model.
- `--mars-pack` also creates the Mars First Rain `fleet.bin` format (see below).

The `optimize` command accepts an existing GLB instead of a `.sculta` source:

```bash
python3 sculta-kit/sculta_kit.py optimize raw.glb --out build/ready --mode static \
  --max-triangles 2000 --max-meshes 1
```

Use a new output directory for each build. The tool stages all files and only publishes the directory after validation passes. The source remains available for edits.

## Output

| File | Purpose |
|---|---|
| `model.raw.glb` | Strict original geometry before merging |
| `model.glb` | Portable merged GLB (+Y up, metres) |
| `preview.png` | Sculta four-view preview (build only) |
| `report.json` | Before/after triangles, mesh nodes, primitives, bytes, bounds and pivots |
| `model.mars.bin` | Optional Mars First Rain binary |

Use the merged GLB in Three.js, Godot, or a Unity GLB importer. Inspect the result in the game camera. Compare primitive counts and browser draw calls with the previous asset. Merging instances can increase the GLB byte size. The tool preserves polygon detail and does not decimate or create texture atlases.

## Mars First Rain

Supply `--mars-pack` for assets consumed through the game's `signal/fleet.js` decoder. The binary stores the same compressed vertex layout and PBR fields as `fleet.bin`. It is a standalone model pack with named assemblies. Decode it with the existing fleet decoder and map group names to the game pivots. For wheels, the local X axis is the roll axis. Sculta's upstream geometry is Z up. Mars consumes Y up, +Z forward. Author the rover nose toward -Y in Sculta.

Each rigid part uses one material in the game shader and one indexed draw per pass. Use named material colors for the Mars pack. Source vertex colors are unsupported and cause a validation error. The pack supports untextured, opaque, single-sided PBR materials, 16-bit indices, millimetre positions within ±32.767 m per pivot, and at most 256 palette entries. The game uses base color for emission. Read `mars.emission_approximations` in the report for materials with a different source emission color. Ambient occlusion is set to full visibility in the pack. Check the in-game appearance under the actual lighting.

## Limits and checks

The tool expects one scene of triangle geometry. Use a separate rigging workflow for skins, morph targets, animation clips and nested animated hierarchies. `rigid` merges all descendants of one scene root. The optimizer checks that the triangle count and world-space bounds survive merging. Budgets are checked against the portable GLB. The optional Mars pack is also checked against the original triangle count. A failed stage leaves no published artifact directory.

Only build trusted local source scripts and GLB files. Sculta is an external GPL-3.0 program installed separately. The repository distributes the build scripts, not the Sculta binaries.

## Tests

```bash
python3 -m unittest discover -s sculta-kit/tests -v
```

The unit tests run without Sculta or Blender. Integration tests run when both executables are available. They check shared instances, rigid pivots, static mode, and failure on budgets.
