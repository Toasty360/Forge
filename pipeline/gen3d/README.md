# gen3d: image → Roblox mesh (Hunyuan3D, local MLX)

```bash
python3 tools/gen3d/gen3d.py art/refs/thing.png --name thing --height 8          # grey mesh, ~1 min
python3 tools/gen3d/gen3d.py art/refs/thing.png --name thing --height 8 --paint  # + PBR texture, ~2.5 min
python3 tools/gen3d/gen3d.py --prompt "a weathered stone lantern" --name lantern --height 7  # no image: draws one first
```

`--prompt` draws the picture with Z-Image Turbo 4-bit (mflux, `uv tool install mflux`, 5.9 GB model) and adds "single object, 3/4 view, white background" itself. Check `prompt.png`; change `--seed` for another take.

Output in `assets/generated/<name>/`: `<name>.fbx` (import this), `preview.png` (front / 3/4 / side), `prompt.png` (with --prompt), `cut.png`, `shape.glb` (raw, 100k–400k tris).

Import: Studio → 3D Importer → the FBX. 1 unit = 1 stud, pivot at bottom centre, ≤ `--tris` triangles (default 5000, Roblox cap 20000). Then move it into `ServerStorage.Props` like the Blender props.

Options: `--tris N`, `--height studs`, `--seed N` (another take), `--steps N`, `--octree N` (256 default, higher = finer, slower), `--tex N` (paint texture size), `--no-cutout` (image already transparent).

## Measured (M6, 24 GB)

| step | time | peak memory |
|---|---|---|
| shape, 8 steps (default) | 45 s | 6.6 GB |
| shape, 30 steps | 106–127 s | 6.6 GB (no visible gain) |
| paint PBR (default: 8 steps, 384 views, no upscaler) | 90 s | 22 GB |
| paint PBR `--hq` (15 steps, 512 views, upscaler) | 356–365 s | 26.7 GB (swaps; close other apps) |
| picture (`--prompt`, 768–1024 px) | ~70–80 s each | 8.2 GB |

## Input images

**Hands fuse into blobs whenever they touch something in the picture** (a leg, a foot, a prop, the cloak). For monsters, use `--apose`: FLUX.2 klein 4B (mflux, Apache-2.0) first redraws the reference in the same style as a symmetrical A-pose with open, free hands, then that `apose.png` goes to Hunyuan. Check `apose.png`; change `--seed` for another take. Measured on `clawed`: 371 s including the one-time model download, 4.9 GB peak. Or ask for references already in that pose: full body, front view, arms out and down away from the body, hands open with fingers spread and touching nothing, legs apart, plain white background, no smoke/particles/props.

- One subject, plain background, whole object in frame. 3/4 view beats straight-on (flat backs otherwise).
- Concept sheets with several views: crop to one figure first.
- Background is removed with rembg `isnet-general-use` (via `uvx`, ~9 s, 2.5 GB; keeps thin props like chains that Vision and BiRefNet drop). `--cutout birefnet-general` for softer edges, `--cutout vision` for the old macOS Vision cut (`cutout.swift`). Check `cut.png` if the shape looks wrong.

## Engine

- `~/Desktop/Projects/Hunyuan3D-Swift` (ZimengXiong/Hunyuan3D-Swift, MLX-Swift). Override with `HY3D_HOME`.
- Shape: `weights/shape-large` = Hunyuan3D-2.0 turbo DiT (the 2.1 shape DiT has no public MLX port yet). Paint: `weights/paint-root` = Hunyuan3D-2.1 PBR UNet, symlinked into the layout `hy3d paint` expects from `weights/paint-large`.
- Rebuild: `swift build -c release` in that folder.
- Licence: Tencent Hunyuan 3D Community License: not valid in the EU, UK or South Korea; products over 1M monthly users need a separate Tencent licence. Read it before monetising.

## Colab (Hunyuan3D 2.1, CUDA, better quality)

`tools/gen3d/colab_hunyuan21.ipynb`, kept in Drive as `Colab Notebooks/TowerClimb gen3d.ipynb`: open it there, L4 or A100 runtime, Runtime → Run all, approve Drive and pick the pictures. It restores the setup from the Drive cache (below; builds and saves it on a run without one) and runs the repo's scripts from `MyDrive/towerclimb_colab_cache/tools` (copy `colab_setup.sh`, `colab_cache.sh`, `colab_gen.py` there again after changing them); zips also land in `MyDrive/towerclimb_colab_out`. It runs the 2.1 shape model (the Mac only has 2.0 turbo) at 50 steps / octree 512, cuts to `FACES` (19000) and paints PBR with the upscaler: drafts default to 512 px / 6 views, set `VIEWS = 9`, `VIEW_RES = 768` for a final (about twice the paint time). On an L4 (A100 is often unavailable) shape ~3 min, final paint ~10 min, ~2.3 compute units/hour. It downloads `<name>_colab.zip` (`cut.png`, `shape.glb` full-res, `low.obj`, `paint.obj` + `.mtl` + albedo/metallic/roughness JPGs).

```bash
unzip -o ~/Downloads/<name>_colab.zip -d assets/generated/<name>_hy21
/Applications/Blender.app/Contents/MacOS/Blender -b -P tools/gen3d/fit.py -- assets/generated/<name>_hy21/paint.obj assets/generated/<name>_hy21/fitted_hq.glb --tris 19000 --height <studs> --texsize 1024 --bake-from assets/generated/<name>_hy21/shape.glb --preview assets/generated/<name>_hy21/preview.png
```

Then rig as in "Skinned" step 3 with `fitted_hq.glb` (reuse the old `joints.json` if the pose and height match; check `rig.png`).

### Colab cache on Google Drive

`bash tools/gen3d/colab_build_cache.sh` (Mac terminal, once): creates an L4 session, mounts Drive (approve the
Google prompt), installs everything, runs Hunyuan and UniRig once so all weights download, saves it to
`MyDrive/towerclimb_colab_cache` (`colab_cache.sh save`) and stops the session (~30 min, ~1.2 compute units).
Later sessions: mount Drive, `bash colab_cache.sh restore`, then `colab_setup.sh` / `colab_unirig.sh` only redo
the quick pip installs. Batch generation: `colab_gen.py shape` for every `/content/in/*.png`, check the shapes,
then `colab_gen.py paint` (512 px / 6 views by default; `VIEWS=9 VIEW_RES=768` for finals).

### UniRig joints (skips Studio Auto Setup)

On the Colab VM: `tools/gen3d/colab_unirig.sh` (own Python 3.11 venv; Colab sets `UV_SYSTEM_PYTHON=true`, which would otherwise install into the system Python) rigs `/content/in.glb` to `/content/ur_out/rigged.glb`. Upload the exact fitted mesh you'll rig (same `--height`), or the weights won't line up. Then:

```bash
Blender -b -P tools/gen3d/rig.py -- fitted.glb rigged.glb <name>_skinned.fbx --weights heat --preview rig.png
```

`unirig_r15.py` folds UniRig's ~70 generic bones (fingers, toes, clavicles) into the 15 R15 parts. `--weights heat` keeps only UniRig's joints and uses Blender's heat weights; without it rig.py copies UniRig's own weights. rig.py prints a stretch figure for its test pose (share of edges stretched over 25% / 50%, worst ratio): on the Hunyuan 2.1 Scarecrow, Studio joints + heat 1.05% / 0.13% / x4.8, UniRig weights 2.65% / 0.67% / x15, UniRig joints + heat 0.93% / 0.08% / x2.6. Humanoids only for now.

## Monsters (rigged + animated)

1. Prompt for a symmetrical **A-pose**, arms and legs apart, e.g. `--prompt "... standing in a symmetrical A-pose with arms held out away from the body and legs apart, front view" --paint`.
2. Import the FBX into Workspace.
3. Studio MCP `auto_setup_avatar` (`setup_type: Development`) → R15 rig with AnimationConstraints in ~15 s (the MCP call times out but finishes; poll Workspace for `<name>_autosetup`).
4. Give it `IdleAnim` / `WalkAnim` / `RunAnim` attributes like `ServerStorage.Monsters.Tall`; it plays Roblox's R15 anims. Edit mode doesn't play them, so check walking in a playtest.

### Skinned (smooth bends, better than the auto-rig's 15 rigid pieces)

1. Rig the static import once with `auto_setup_avatar` (above; Platform mode also gives 15 rigid pieces, no bones) just to read its 15 joint pivots and part centres: run `tools/gen3d/joints.luau` (set `NAME` to the `<name>_autosetup` model) and save the printed JSON as `assets/generated/<name>/joints.json`. rig.py mirror-averages left/right joints (Auto Setup puts them slightly uneven).
2. High-detail mesh: `fit.py shape.glb low19k.glb --tris 19000`, then `hy3d paint low19k.glb <cut.png> -o paint_hq.glb --weights …/paint-root --model pbr --tex 2048` (full quality, ~6 min), then `fit.py paint_hq.glb fitted_hq.glb --tris 19000 --height <studs> --texsize 1024`.
3. `Blender -b -P tools/gen3d/rig.py -- fitted_hq.glb joints.json <name>_skinned.fbx --preview rig.png` → one mesh skinned to bones named like the R15 parts. `rig.png` shows a test pose. The painted `<name>.glb` from `gen3d.py --paint --tris 19000` works directly as the input. rig.py lowers the arms to hang 10° out from vertical and makes that the rest pose: Roblox animations rotate joints relative to the rest pose, so a T/A-pose rest walks with its arms held out.
   Optional `"tail"` in joints.json (`path` base→tip in Roblox coords, `keep`, `taper`, `radius`, `bones`): cuts the mesh `keep` studs along the path, tapers the end, adds bones `Tail1..N` that `client/MonsterAnim` sways. If Blender's heat weighting fails (thin cloaks), rig.py falls back to distance weights. Without Studio, joints can be read off gridded orthographic renders (see `assets/generated/horned_ref/joints.json`).
4. Import the FBX: rig.py also copies it to `assets/import/`, so in Studio do File → Import once, open that folder, select all (⌘A) and import them together. Empty the folder after importing. Roblox's R15 animations play on the bones. The imported model's pivot is turned 90° (its MeshPart's `PivotOffset`): set that to `CFrame.new()` before using `PivotTo`; `Monsters.luau` does this.

Non-humanoid monsters (spiders, crawlers) don't auto-rig: split with `segment_mesh` and animate in code like the Crawler.

## Wings (one shape, painted per pair)

All three pairs of wings (Crow, Angel, Hellfire) share one mesh: a single left wing made by Hunyuan 2.1 on
Colab, mirrored for the right. Image models draw a bird body between wings, so pictures go in as one wing:

1. Picture of a spread pair seen from behind (Z-Image Turbo, `assets/generated/wings/<name>.png`), cropped to
   the left wing (everything left of the body), background cut with rembg → `<name>_cut.png`.
2. Colab: `colab_gen.py shape <name>_wing` for one of them (the angel wing came out cleanest), copy its
   `low.obj` into the other pairs' `out/` folders, then `VIEWS=9 VIEW_RES=768 colab_gen.py paint` all of
   them: same mesh, each painted from its own picture.
3. `Blender -b -P tools/gen3d/wings.py -- paint.obj <name>_pair.glb --span <studs per wing> --preview p.png`:
   finds the wing's long axis (Hunyuan lays it out along Y or diagonally), trims the body scrap under the
   shoulder, puts the origin on the cut root, mirrors it into LeftWing/RightWing and exports one GLB.
   `tools/gen3d/preview_shape.py` renders a grey `low.obj` to check a shape before paying for paint.
   Roblox draws one side of each face: check the mirror is exact (no flipped faces) before uploading, or the
   right wing shows holes.
4. Upload the GLB (Open Cloud, Model), build `ServerStorage.GearModels.<Pair>Wings` (two MeshParts with
   `Side` and `Root` attributes, modelled facing +Z); server/Gear hangs them on Motor6Ds at the shoulders.
