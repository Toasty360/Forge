---
name: roblox-forge
description: >-
  Drive the Roblox Forge Desktop App & MCP App to generate 2D concept art,
  A-pose redraws, cutouts, 3D shapes, PBR paint, Blender fit/decimate, R15
  rigging, wings mirroring, animations, and direct Roblox Studio import.
  Gives AGY programmatic control over every button, camera, shading mode, and
  viewport screenshot in Roblox Forge.
---

# Roblox Forge

Use the `roblox-forge_forge` MCP tools whenever the user wants to generate, inspect, paint, rig, animate, or export 3D Roblox assets—or when you are running inside **Roblox Forge.app**!

## Full UI Control (Desktop App Live Sync)

When **Roblox Forge.app** is running (`127.0.0.1:47821`), every tool below updates the live 3D studio immediately:

- `forge_get_live_state()` — Read current workspace, selected asset, loaded mesh, tri/stud stats, camera, shading, and jobs.
- `forge_ui_action(action, payload_json)` — Trigger ANY button in the app:
  - `select_asset` (`{"assetId": "..."}`), `select_model` (`{"relPath": "..."}`)
  - `set_tab` (`{"tab": "inspect"|"image"|"generate"|"fit"|"rig"|"anim"|"studio"}`)
  - `set_camera` (`{"preset": "front"|"back"|"left"|"right"|"threeQuarter"|"top"|"fit"}`)
  - `set_shading` (`{"mode": "lit"|"clay"|"wireframe"|"backface"}`)
  - `toggle_grid`, `toggle_player_ref`, `toggle_skeleton`, `toggle_mirror`, `toggle_dock`, `toggle_agy` (`{"value": true|false}`)
  - `select_joint` (`{"joint": "Head"}`), `set_joint_pivot` (`{"joint": "...", "pivot": [x,y,z], "mirrorLR": true}`)
  - `anim_play`, `anim_pause`, `anim_select_clip` (`{"clip": "..."}`), `anim_speed` (`{"speed": 1.0}`)
  - `set_workspace` (`{"path": "/abs/path/to/roblox/project"}`)
- `forge_capture_viewport(preset?, shading?)` — Moves the live 3D camera & shading mode, captures a PNG of the 3D viewport, and returns its file path so you can visually inspect front/back moderation, hands, or flipped normals via `read_file`/`view_file`!

## Pipeline Execution Tools (Self-Contained `RobloxForge/pipeline/`)

- `queue_pipeline_job(stage, asset_name, params_json)`:
  - **2D:** `image_gen`, `apose`, `cutout`, `compose_icons`, `wings_icons`, `brand_art`
  - **3D:** `shape`, `paint`, `gen3d`, `fit`, `preview_shape`, `wings`, `blender_props`
  - **Rig & Anim:** `rig`, `anim_to_rbxmx`
- `batch_pipeline_stage(stage, asset_names, params_json)` — Spellcast3D-style stage batching across multiple assets.
- `list_jobs()` / `cancel_job(job_id)` — Monitor or stop background jobs.
- `stage_for_studio_import(asset_id, rel_path)` — Copy mesh into `assets/import/` ready for `Roblox_Studio` MCP `open_cloud_invoke` + `insert_asset`.

## Roblox Guardrails

1. **Triangle cap:** Keep fitted meshes at `<= 19,000` triangles (Roblox cap is `20,000`).
2. **Moderation safety:** Always inspect **both `front` and `back`** views via `forge_capture_viewport` (or `preview.png`/`rig.png`) before uploading to Roblox. Ensure full coverage, no gore, nothing suggestive.
3. **Normals check:** Inspect mirrored wings in `shading="backface"` mode to confirm zero red flipped faces before uploading.
4. **Never run `rojo build -o`:** Always upload models via `open_cloud_invoke` + `insert_asset` and sync Luau via `rojo serve`.
