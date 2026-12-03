# Roblox Forge — Native macOS Desktop App & Antigravity MCP Studio

A self-contained, Blender-inspired 3D asset studio for Roblox pipelines with **embedded AGY** (using your authenticated Antigravity Pro CLI — no API key needed) and full live programmatic control over **every button, camera, shading mode, joint gizmo, animation clip, and pipeline stage**.

## What's Inside

- **`pipeline/`** — All migrated headless Roblox pipeline tools (`gen3d/`, `art/`, `anim/`, `blender/`, `clouds.py`, `terrain.luau`), decoupled from any single game via `ROBLOX_PROJECT_ROOT`.
- **`server/`** — Dual-mode Python backend:
  - `desktop_app.py`: Local HTTP + WebSocket Action Bus (`127.0.0.1:47821`) powering `Roblox Forge.app`.
  - `agy_bridge.py`: Embedded streaming `~/.local/bin/agy` session (`--output-format stream-json --mode auto`).
  - `main.py`: Antigravity MCP server (`roblox-forge_forge`) that drives the live Desktop App's buttons (`forge_ui_action`, `forge_capture_viewport`) AND works as an Antigravity side-pane MCP App.
- **`web/`** — Vite + React + Three.js 3D viewport (1-stud grid, 5.5-stud R15 scale ref, PBR/Clay/Wire/Backface Normals, interactive 3D R15 joint editor with L↔R symmetry, skeletal `AnimationMixer` timeline player, 2D/3D/Paint/Fit/Rig/Anim/RBX tabs, Spellcast3D-style stage batch queue, and embedded AGY Copilot drawer).
- **`macos/`** — Native Swift 6 AppKit/WKWebView desktop app (`build/Roblox Forge.app`) + Hardened Runtime signing & notarization script.

## Launch the Desktop App

```bash
open "build/Roblox Forge.app"
```

## Rebuild or Notarize

```bash
# Rebuild Web UI + macOS Roblox Forge.app
bash macos/build_app.sh

# Sign with Developer ID + Apple Notarize + Staple (auto-detects cert & notarytool profile)
bash macos/notarize.sh
```
