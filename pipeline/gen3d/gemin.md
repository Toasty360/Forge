Run your pipeline in two separate passes—one for the empty-handed monster and one for the lantern—then connect them with Roblox physics.

### 1. Generate the Monster (Empty-Handed A-Pose)

Run `gen3d.py` with a prompt that strips out the tail, chains, and lantern so `auto_setup_avatar` can read the limbs cleanly:

```bash
python3 tools/gen3d/gen3d.py \
  --prompt "tall gaunt horror demon creature, two large curved dark ram horns, pale faceless head with circular toothy mouth, tattered dirty grey-white cloth cloak parted at the shoulders, long thin dark-stained arms and hooved legs, standing in a symmetrical A-pose with arms held out away from the body and legs apart, empty hands, no tail, no weapons, no chains, front view" \
  --name horn_monster --height 9 --tris 15000 --octree 384 --paint

```

* **Verification:** Open `assets/generated/horn_monster/prompt.png` first. If Z-Image still drew a tail, cloak covering the arms, or anything in the hands, re-run with a different `--seed` before letting Hunyuan3D finish. Once done, check `preview.png` to confirm clean arm/leg separation.

### 2. Generate the Lantern Separately

Generate the spiked metal censer/lantern as its own prop:

```bash
python3 tools/gen3d/gen3d.py \
  --prompt "rusted dark iron gothic hanging censer lantern, bell-shaped body with spiked bottom rim and a single metal loop on top, weathered matte metal, no chain" \
  --name censer_lantern --height 2 --tris 3000 --octree 384 --paint

```

* **Verification:** Check `assets/generated/censer_lantern/preview.png` to make sure the top loop is intact and no floating chain fragments generated.

### 3. Rig and Skin the Monster

1. Import `assets/generated/horn_monster/horn_monster.glb` into Roblox Studio via **3D Importer**.
2. Run your `auto_setup_avatar` (`setup_type: Development`) pass to export `assets/generated/horn_monster/joints.json`.
3. Skin the `.glb` mesh in Blender using your updated `rig.py`:

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b -P tools/gen3d/rig.py -- \
  assets/generated/horn_monster/horn_monster.glb \
  assets/generated/horn_monster/joints.json \
  assets/generated/horn_monster/horn_monster_skinned.glb \
  --preview assets/generated/horn_monster/rig.png

```

* **Verification:** Open `rig.png` and confirm the knees, elbows, and tattered cloak hem bend cleanly without detached spikes.

### 4. Attach the Swinging Lantern in Roblox Studio

1. Import `horn_monster_skinned.glb` and `censer_lantern.glb` into Workspace.
2. Select `censer_lantern` and set **`Anchored = false`**, **`CanCollide = false`**, and **`Massless = true`**.
3. Add an `Attachment` inside the monster's **`RightHand` Bone** (under the skinned `MeshPart`), and a second `Attachment` at the top loop of `censer_lantern`.
4. Insert a **`RopeConstraint`** connecting both attachments (`Length = 1.5`, `Visible = false`).
5. Insert a **`Beam`** connecting the same two attachments, apply a tiled chain texture from the Creator Store, and set **`FaceCamera = true`**.

* **Verification:** Run a Playtest and move the monster—the lantern should hang and swing naturally as the R15 walk animation moves the arm.