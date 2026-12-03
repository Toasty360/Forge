# Forge v2

Desktop node-canvas studio for Roblox monsters and props: from prompt or image in to rigged FBX / RBXMX out for Roblox Studio.

Built with **Tauri 2 + React + xyflow + Three.js** on the frontend, a thin **FastAPI** localhost sidecar (`engine/`), and the kept Python 3D/rigging/Blender pipeline (`pipeline/` + `engine/meshtools/`). See [docs/forge-v2-spec.md](docs/forge-v2-spec.md) for the full specification.

## Screenshots

### Node Canvas (Monster Fast)
![Forge v2 Node Canvas](docs/screenshots/forge_canvas.png)

### Home & Templates Picker
![Forge v2 Home & Templates Picker](docs/screenshots/forge_home.png)

## Prerequisites

- macOS (Apple Silicon)
- [`uv`](https://docs.astral.sh/uv/) (Python 3.11+ managed automatically)
- Node.js 20+ & npm
- Rust (`cargo` / `rustc`) for Tauri 2
- Optional for Phase 2/3 real pipeline runs: Blender (`/Applications/Blender.app/Contents/MacOS/Blender` or `BLENDER`), Hunyuan3D-Swift (`HY3D_HOME`), `mflux` (`MFLUX`), and Colab CLI (`COLAB_BIN`).

## Setup

```bash
# 1. Sync Python engine + kept pipeline environment
uv sync

# 2. Verify all engine, meshtools, and pipeline imports
.venv/bin/python scripts/check_imports.py

# 3. Run engine tests
.venv/bin/pytest -v

# 4. Install frontend dependencies
cd app && npm install
```

## Run in Development

Start the engine sidecar and Vite frontend, or launch directly through Tauri (which spawns the Python sidecar automatically):

```bash
# Option A: Tauri desktop app (spawns engine sidecar automatically on 127.0.0.1)
cd app && npm run tauri dev

# Option B: Engine + frontend separately
uv run python -m engine.main --port 47822
cd app && npm run dev
```

## Build macOS `.app`

```bash
cd app && npm run tauri build
```

The native bundle is output to `app/src-tauri/target/release/bundle/macos/Forge.app`.

## Projects and Logs

Projects are stored locally under `projects/<project-name>/` (gitignored):

- `canvas.json` — autosaved graph, node properties, history selection, comments, groups, and library
- `assets.json` & `assets/<asset_id>/` — immutable generated/imported assets and thumbnails
- `exports/` — `Export Model` outputs (GLB / FBX / OBJ)
- `assets-import/` — `Export Roblox` staged outputs (FBX + RBXMX)
- `logs/<job_id>.log` — per-job execution logs (never deleted automatically)
- `library/<handle>/` — `@handle` style/character reference images

## Current Status

- **Phase 1 (Complete):** Tauri 2 desktop app + FastAPI sidecar (`127.0.0.1`), full 22-node catalogue, typed port wiring with silent mismatch & cycle refusal, all 4 add-node methods, undo/redo (50 steps), 800 ms autosave, all 5 templates, Gallery Locate, Library `@handle`, fullscreen Three.js viewer (modes 1–4 + 30°/s turntable), and side-by-side Compare view.
- **Phase 2 (Complete):** Real Mac pipeline handlers in `engine/handlers.py` calling `mflux` (Z-Image Turbo / FLUX.2 klein), `rembg` / macOS Vision cutout, Hunyuan3D-Swift MLX shape & paint, and `engine/meshtools/` (Repair, Auto-Retopo, Auto-UV + Bake) with subprocess cancellation and live WebSocket logs. Set `FORGE_STUB_MODE=1` to run with fast placeholder handlers.
- **Phase 3 (Complete):** Colab L4 warm-session orchestrator (`engine/colab.py`) for HQ shape, HQ paint, SkinTokens Rig (default), and UniRig (legacy); Mac Curve Skeleton fallback; zero humanoid assertions + crawler segmentation bypass; Manual Joint Editor (`GET /assets/{id}/skeleton`, `POST /assets/{id}/reskin`); Animate; Export Model (`exports/` + Reveal in Finder); and Export Roblox (`assets-import/` FBX + RBXMX).
- **Phase 4 (Complete):** Props Extraction Mark Editor, Settings modal with Colab L4/A100 budget math and 90-day grant date tracker, import check script (`scripts/check_imports.py`), and native macOS `Forge.app` Tauri 2 bundle.
