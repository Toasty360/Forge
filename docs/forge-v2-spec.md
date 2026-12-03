# Forge v2 — Lychee-style spec for AGY

Build brief for AGY: generate the Forge v2 codebase from this spec and update the Forge repo. Read every section as a requirement unless marked optional. Where this spec names a file, function, port type, shortcut, or endpoint, use that name exactly.

## 1. Purpose, scope, and non-goals

Forge v2 is a desktop replica of Lychee Studio's behaviour, scoped to one use case: Roblox monsters and props, from prompt or image in to rigged FBX / RBXMX out for Roblox Studio.

Lychee behaviour to replicate: an infinite node canvas, not a timeline, not a layer stack, not a linear wizard. Each node does one job. The user wires outputs to inputs. Nothing runs by itself. The user presses Generate on a node, or batch-runs a selection, and only then does work happen. Building, wiring, moving, and renaming a graph costs nothing. Cost is spent only when a generation runs, mapped here to local Mac time or Colab compute units.

Forge today is the opposite: a 3-zone studio with a sidebar asset list, a centre Three.js viewport, a right Inspector / Autopilot panel, tabs for 2D / 3D / Paint / Fit / Rig / Anim / RBX, and a linear Autopilot order (prompt/image, A-pose, cutout, shape, paint, fit, retopo, rig, anim, export). Forge v2 replaces that shell entirely. The Python pipeline underneath is kept.

In scope:

- Node canvas with typed ports, templates, gallery, library, history, and compare, as specified in sections 3 to 6.
- Node catalogue in section 7, including Forge-only Rig, Animate, and Export Roblox nodes that Lychee does not have.
- DAG executor, engine API, and on-disk asset store in sections 9 and 10.
- Local execution on a 24 GB M6 Mac mini and remote execution on Google Colab L4, per section 12.

Non-goals — do not build these:

- Video generation nodes beyond the port type definition. No Image to Video, no Extend Video in v2.
- 3D printing, STL slicing, or slicer integration.
- Product design, marketing, or image-only workflows unrelated to monsters and props.
- Real-time collaboration, named cursors, shared projects, share links, accounts, billing, or credits.
- Cloud sync. Projects are local files. No MCP server.
- Rewriting pipeline Python. See section 11.

Do not copy Lychee's branding, logo, name, or assets. Replicate behaviour and layout only. The product name remains Forge.

## 2. Stack and repo layout

### 2.1 Stack

| Layer | Choice | Notes |
| --- | --- | --- |
| Desktop shell | Tauri 2 | Native macOS .app, WKWebView, sidecar process management |
| Frontend | React + Vite + TypeScript | Single-page app inside Tauri |
| Canvas | xyflow (React Flow) | Nodes, edges, minimap, controls, background |
| 3D viewer | Three.js | Fullscreen and in-node preview, GLB / FBX loading |
| Engine | Python + FastAPI | Localhost sidecar, started and stopped by Tauri |
| Python env | uv | `uv sync` from `pyproject.toml`, `.venv` in repo |
| State | Canvas JSON file | Autosaved, one file per project, see section 10 |

No Electron. No Swift shell. No Next.js. No database server; the filesystem is the store.

### 2.2 Target repo layout

```text
forge-v2/  (repo root, replaces the old Forge shell in place)
  pipeline/            # COPIED VERBATIM from old Forge, see section 11
    gen3d/
    art/
    anim/
    blender/
    clouds.py
    terrain.luau
  engine/              # NEW: thin FastAPI sidecar
    main.py            # FastAPI app, lifespan, sidecar entry point
    nodes.py           # Node registry: node type -> handler -> pipeline call
    executor.py        # DAG executor, job queue, cancellation
    colab.py           # Colab L4 session management and remote dispatch
    store.py           # Project / asset filesystem store
    schemas.py         # Pydantic models for API and canvas JSON
    meshtools/         # COPIED VERBATIM from old server/meshtools/
  app/                 # NEW: Tauri desktop app
    package.json
    vite.config.ts
    src/
      main.tsx
      App.tsx
      canvas/          # xyflow setup, custom node components, edge rules
      nodes/           # One component per node type
      panels/          # TopBar, LeftPanel, PropertiesPanel, JobDock
      viewer/          # Three.js fullscreen viewer and compare view
      store/           # Frontend state, autosave, API client
      api.ts           # Typed client for engine REST + WebSocket
    src-tauri/
      tauri.conf.json
      src/main.rs      # Sidecar spawn, window setup
  projects/            # Default local projects folder (gitignored content)
  pyproject.toml       # Must include fastapi, uvicorn, starlette
  README.md
```

### 2.3 Repo update strategy

1. Start from the existing Forge repo at github.com/Toasty360/Forge.
2. Copy `pipeline/` and `server/meshtools/` into the new layout exactly as listed in section 11. Do not edit pipeline files in the same commit.
3. Delete the drop list in section 11 in a separate commit.
4. Scaffold `engine/` and `app/` fresh. Do not port old `web/` components.
5. First runnable milestone is Phase 1 in section 13, not the full catalogue.

## 3. Canvas layout

### 3.1 Wireframe

```text
+------------------------------------------------------------------------------+
| TopBar: [Forge] Project name (editable) | Template: [picker] | Colab: [L4] |
|         [Save state: Saved hh:mm:ss] [Run selection] [Settings]            |
+----------------+-------------------------------------------+-----------------+
| LeftPanel      | Canvas (xyflow)                           | PropertiesPanel |
| 240 px         |                                           | 300 px          |
|                |  +----------+        +----------+         |                 |
| Tabs:          |  | Text     | text   | Character|         | Selected node:  |
| [Gallery]      |  | Prompt   +------->| Sheet    |         |  name (editable)|
| [Library]      |  +----------+        +----+-----+         |                 |
| [Templates]    |                           | image         | Properties:     |
|                |                      +----v-----+         |  quality,       |
| Gallery:       |                      | Image to |         |  executor,      |
| filter chips   |                      | 3D       |         |  face limit...  |
| All/Images/3D  |                      +----+-----+         |                 |
| [thumb][thumb] |                           | 3D            | [Generate]      |
| [thumb][thumb] |                      +----v-----+         | [History < >]   |
|                |                      | Rig      |         | [Compare]       |
| Library:       |                      +----------+         |                 |
| Styles         |                                           | Output:         |
| Characters     |                              [Minimap]    |  preview thumb  |
+----------------+-------------------------------------------+                 |
| JobDock (collapsible, 120 px expanded): job rows with node name, executor, |
| progress bar, elapsed, [Cancel] [Log]; Colab units estimate; engine status |
+------------------------------------------------------------------------------+
```

### 3.2 Layout rules

- TopBar is fixed height 48 px, never scrolls. Project name is inline-editable and renames the project folder.
- LeftPanel is 240 px, resizable 200 to 320 px, with three tabs: Gallery, Library, Templates. Only one tab body is visible at a time.
- PropertiesPanel is 300 px, resizable 260 to 380 px. When no node is selected it shows project properties: name, created, asset counts, default executor, Colab session status.
- JobDock is collapsed to a 28 px status strip by default and expands upward. It never overlays the canvas.
- The canvas fills remaining space. Minimap sits bottom-right inside the canvas, above the JobDock strip.
- Fullscreen viewer and Compare view are overlays covering the whole window, dismissed with Esc.
- All panels use the dark theme in section 4. No light mode in v2.

## 4. Design system

### 4.1 Theme tokens

| Token | Value | Use |
| --- | --- | --- |
| `bg.canvas` | `#141414` | Canvas background |
| `bg.panel` | `#1c1c1e` | Left, right, top, dock surfaces |
| `bg.node` | `#242426` | Node card body |
| `bg.nodeHeader` | `#2c2c2e` | Node card header strip |
| `border.default` | `#3a3a3c` | Panel and node borders |
| `text.primary` | `#f5f5f7` | Headings, node titles |
| `text.secondary` | `#a1a1a6` | Labels, hints, timestamps |
| `accent` | `#ff6b35` | Generate button, selection, active tab |
| `success` | `#30d158` | Done state |
| `warning` | `#ffd60a` | Stale state |
| `error` | `#ff453a` | Error state |
| `running` | `#0a84ff` | Running state, progress bars |

Use CSS variables with exactly these token names in `app/src/theme.css`.

### 4.2 Typography and spacing

- UI font: system stack, `-apple-system, "SF Pro Text", Inter, sans-serif`. Mono font for logs, file names, and handles: `ui-monospace, "SF Mono", Menlo, monospace`.
- Base size 13 px. Node title 13 px semibold. Panel heading 12 px semibold uppercase, letter-spacing 0.04em, `text.secondary`. Body and property labels 13 px regular.
- Spacing scale: 4, 8, 12, 16, 24 px only. Panel padding 12 px. Node card padding 10 px. Gap between form rows 8 px.
- Corner radius: node cards 10 px, buttons and inputs 6 px, thumbnails 6 px, panels 0 px (edge to edge).

### 4.3 Port colours

Four port types exist. Video is defined for forward compatibility but no v2 node emits or consumes it except Note-adjacent placeholders; do not create video nodes.

| Port type | Colour | Hex | Carries |
| --- | --- | --- | --- |
| text | Violet | `#bf5af2` | Prompt text, descriptions |
| image | Teal | `#64d2ff` | PNG / JPG, single or multi-view set |
| 3d | Orange | `#ff9f0a` | GLB / FBX / OBJ mesh, with or without rig |
| video | Pink | `#ff375f` | Reserved, unused in v2 |

Port dots are 12 px circles on the node edge, filled with the port colour, with a 2 px `bg.node` ring. Edge cables are 2 px lines in the source port colour. An incompatible drop target shows no highlight and the cable snaps back on release.

### 4.4 Node card anatomy

```text
+--------------------------------------+
| [icon] Title (editable)      [menu]  |  header: type icon, editable title, overflow menu
+--------------------------------------+
| [input port] label                   |
|            preview / content area    |  image thumb  or  3D thumb  or  text excerpt
|                   label [output port]|
+--------------------------------------+
| status line: state + elapsed / error |
| [Generate]              [history < >]|  footer
+--------------------------------------+
```

- Card width is fixed per node category: input nodes 220 px, generation nodes 260 px, 3D nodes 280 px. Height is content-driven.
- Inputs are on the left edge, outputs on the right edge, vertically centred on their label row.
- The preview area shows the current history item: image thumbnail, rendered 3D thumbnail, or first 120 characters of text.
- Double-click the preview opens the fullscreen viewer (images and 3D) or a text editor popover (text).
- Overflow menu items: Rename, Duplicate, View history, Locate output in Gallery, Delete node. Delete is the only destructive item and is last, in `error` colour.

### 4.5 Node states

Every node is in exactly one state at a time. State is shown by a 3 px left border on the card, the status line text, and the footer button.

| State | Border | Status line | Generate button |
| --- | --- | --- | --- |
| idle | `border.default` | "Not run yet" | Enabled |
| queued | `running`, dashed | "Queued" | Disabled |
| running | `running` | Progress % + elapsed + executor | Shows Cancel |
| done | `success` | "Done in 1m 23s · Mac" or "· Colab L4" | Enabled, label "Regenerate" |
| error | `error` | First line of error, full log in JobDock | Enabled, label "Retry" |
| stale | `warning` | "Input changed, output is stale" | Enabled, label "Regenerate" |

A node becomes stale when any upstream node is regenerated, edited, rewired, or deleted. Staleness propagates downstream transitively. A stale node's existing output remains viewable and exportable until it is regenerated.

### 4.6 History, compare, and fullscreen viewer

- Each node keeps an ordered history of outputs. Every successful run appends one item; nothing is overwritten. History arrows in the footer step through items. The selected history index is stored in canvas JSON.
- Downstream nodes consume the currently selected history item of their upstream node, not automatically the latest.
- Compare: from the history menu, pick two items. Compare view shows them side by side for images, and side by side with independent orbit controls for 3D.
- Fullscreen viewer modes for 3D, toggled by a segmented control and by keys 1 to 4: 1 Texture (PBR materials), 2 Mesh (flat shaded, no textures), 3 Normals (normal-visualisation shader), 4 Wireframe (wireframe overlay on mesh). Orbit with drag, zoom with scroll, pan with right-drag. A turntable toggle auto-rotates at 30 degrees per second.
- Fullscreen viewer for images shows the image at fit-to-window with 100% zoom toggle, plus the multi-view set as a filmstrip when the asset is a view set.

## 5. Interaction spec

### 5.1 Adding nodes — four ways, all required

1. From a port: hover an output port, click the `+` affordance. A menu lists only node types that accept that port type as an input. Choosing one creates the node 80 px to the right, already wired.
2. By name with `/`: pressing `/` anywhere on the canvas opens a search palette. Typing filters node types by name. Enter creates the node at the palette position, or at canvas centre if opened without a position.
3. From the palette: right-click empty canvas opens a grouped palette — Input, 2D, 3D, Forge, Notes — matching the node catalogue groups in section 7. Choosing a type creates the node at the click point.
4. Drag and drop a file: dropping a `.png` / `.jpg` creates an Image Upload node with that file. Dropping a `.glb` / `.fbx` / `.obj` creates a 3D Upload node. Dropping a `.txt` creates a Text Prompt node with its contents. Multiple files create multiple nodes in a vertical stack.

### 5.2 Wiring rules

- Drag from an output port to an input port of the same type to connect. Drag from an input port backwards to an output port is also allowed.
- A type mismatch is refused: the cable does not connect, no error dialog appears, and the cable animates back. This is silent refusal, matching Lychee.
- An input port holds at most one cable, except Multi-View, Character Sheet, and Props Extraction reference inputs, which are marked multi and hold up to 5 cables.
- Connecting to an occupied single input replaces the existing cable.
- Click an edge to select it, Delete removes it. Removing or replacing a cable marks the downstream node stale.
- Self-connections and cycles are refused. The executor also validates acyclicity before any run.

### 5.3 Canvas behaviour

- Pan with space-drag or middle-drag. Zoom with pinch or Cmd+scroll, range 0.2 to 2.0. Double-click empty canvas zooms to fit the clicked region's nodes.
- Nodes snap to a 20 px grid only while Alt is held. No snap by default.
- Autosave: every change to nodes, edges, positions, titles, properties, or selected history index debounces 800 ms, then writes canvas JSON via the engine. TopBar shows "Saving…" then "Saved hh:mm:ss". There is no manual Save button and no save dialog.
- Undo and redo cover node add, delete, move, wire, unwire, rename, and property changes, 50 steps, Cmd+Z and Cmd+Shift+Z. Generation results are not undoable.

### 5.4 Running nodes

- Generate on a single node runs that node only. If its inputs are not ready (an upstream node has never run and has no output), Generate is disabled with a tooltip naming the missing input.
- Batch run: select nodes (rubber band or Cmd+click), then Cmd+Enter. The executor runs the selection in topological order, running upstream selected nodes first. Nodes in `done` state that are not stale are skipped. The JobDock shows the batch as one group.
- Group: Cmd+G groups selected nodes into a titled group box. Groups are visual only, they move together and can be collapsed to a summary card. Groups do not change execution.
- Auto-arrange: Shift+A lays out the whole graph left to right in topological layers, 80 px horizontal gap, 40 px vertical gap.
- Comments: press C with a node selected to attach a comment bubble to it. Comments are stored in canvas JSON, shown as a small badge, and opened on click. This is local annotation only, not collaboration.

### 5.5 Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `/` | Open add-node search |
| Cmd+Enter | Batch run selection, skipping done nodes |
| Cmd+G | Group selection |
| Shift+A | Auto-arrange graph |
| C | Add or open comment on selected node |
| Delete / Backspace | Delete selected node or edge |
| Cmd+Z / Cmd+Shift+Z | Undo / redo |
| Cmd+A | Select all nodes |
| Esc | Close overlay, palette, or viewer |
| 1 / 2 / 3 / 4 | Viewer mode: Texture / Mesh / Normals / Wireframe |
| Space+drag | Pan canvas |

### 5.6 Gallery, Library, and Templates panels

Gallery lists every asset produced or imported in the project. Filter chips: All, Images, 3D. Each item is a thumbnail with name and source node label. Right-click or hover action "Locate" pans and zooms the canvas to the node that produced the asset and selects it. Deleting from Gallery deletes the asset file and marks consuming nodes stale.

Library holds reusable Styles and Characters. Each entry has: an `@handle` (lowercase, no spaces, unique per project), a description up to 1500 characters, and up to 5 reference images. Typing `@handle` in any Text Prompt or generation node's prompt field inserts the entry and its reference images are passed as reference inputs to that run. Library entries are stored in the project folder and listed in canvas JSON by handle only.

Templates panel lists the starter graphs in section 8. Clicking one loads it into the current project after confirming replacement of an empty canvas only; on a non-empty canvas it appends the template's nodes offset to the right of existing nodes.

## 6. Home and templates picker

On first launch, and from TopBar "New project", the user sees a picker grouped by outcome, matching Lychee's home picker but scoped to this use case:

- To 3D: Monster Fast, Monster HQ, Prop.
- Characters and props: Monster Fast, Monster HQ, Wings / Parts.
- Work on a model you already have: Import & Rig Existing.
- Blank canvas.

Each picker card shows the template name, a one-line description, the executor it defaults to (Mac or Colab L4), and a small graph preview. Choosing a card creates the project and loads the template from section 8. Blank canvas creates an empty project.

## 7. Node catalogue

### 7.1 Catalogue table

Executor key: Mac = local M6, Colab = Colab L4, Either = property selects, None = no execution.

| Node | Group | Inputs | Outputs | Executor |
| --- | --- | --- | --- | --- |
| Text Prompt | Input | — | text | None |
| Image Upload | Input | — | image | None |
| 3D Upload | Input | — | 3d | None |
| Text to Image | 2D | text | image | Mac |
| Edit Image | 2D | image, text (opt) | image | Mac |
| Multi-View | 2D | image | image (view set) | Either |
| Character Sheet | 2D | image or text | image (view set) | Either |
| Re-Angle | 2D | image | image | Mac |
| Cutout | 2D | image | image (alpha) | Mac |
| Props Extraction | 2D | image | image (per part) | Mac |
| Prop Variations | 2D | image | image | Mac |
| Image to 3D | 3D | image (view set opt) | 3d | Either |
| Texture / Paint | 3D | 3d, image (opt) | 3d | Either |
| Retopology | 3D | 3d | 3d | Mac |
| Stylize Model | 3D | 3d, text (opt) | 3d | Either |
| Auto-UV + Bake | 3D | 3d | 3d | Mac |
| Repair | 3D | 3d | 3d | Mac |
| Rig | Forge | 3d | 3d (rigged) | Colab |
| Animate | Forge | 3d (rigged) | 3d (animated) | Mac |
| Export Model | Forge | 3d | file (GLB/FBX/OBJ) | None |
| Export Roblox | Forge | 3d (rigged) | file (FBX/RBXMX) | Mac |
| Note | Notes | — | — | None |

Note is the only node with no ports. It never runs, has no Generate button, and holds free text with a yellow-tinted card.

### 7.2 Per-node detail — Input and 2D nodes

**Text Prompt.** Inputs: none. Outputs: text. Properties: multiline text field (also edited inline on the card). Supports `@handle` library references. Backend: none, output is the literal text. Executor: None.

**Image Upload.** Inputs: none. Outputs: image. Properties: file picker, drag-drop target. Copies the file into the project asset store. Backend: `store.py` import. Executor: None.

**3D Upload.** Inputs: none. Outputs: 3d. Properties: file picker for GLB / FBX / OBJ. Copies into asset store and generates a thumbnail via Three.js offscreen render in the viewer module. Backend: `store.py` import. Executor: None.

**Text to Image.** Inputs: text. Outputs: image. Properties: prompt (from input, editable override), aspect (square, portrait, landscape), seed (optional integer). Backend: existing Forge image generation stage in `pipeline/art/` (Z-Image Turbo path as wired in old Forge). Executor: Mac.

**Edit Image.** Inputs: image, text (optional instruction). Outputs: image. Properties: instruction text, strength slider 0.1 to 1.0. Backend: `pipeline/art/` edit / compose stage. Executor: Mac.

**Multi-View.** Inputs: image (front view). Outputs: image view set. Keeps the input as front and generates left, back, and right views. Properties: pose lock toggle. Backend: `pipeline/art/` multi-view stage; if no dedicated stage exists, route through the Character Sheet stage with the front view fixed. Executor: Either, default Mac, Colab for HQ.

**Character Sheet.** Inputs: image or text. Outputs: image view set of four views (front, left, back, right) in A-pose or T-pose. Properties: pose (A-pose default, T-pose), background (clean white default). This is the preferred input for Image to 3D for creatures and characters. Backend: Forge `apose` redraw stage in `pipeline/gen3d/`, extended to emit all four views. Executor: Either, default Mac.

**Re-Angle.** Inputs: image. Outputs: image. Properties: azimuth slider -180 to 180, elevation slider -30 to 60. Backend: `pipeline/art/` re-angle stage if present, otherwise Edit Image with a generated angle instruction. Executor: Mac.

**Cutout.** Inputs: image. Outputs: image with alpha. Properties: threshold slider, feather 0 to 8 px. Backend: rembg stage in `pipeline/art/`. Executor: Mac.

**Props Extraction.** Inputs: image. Outputs: one image per extracted part, as a multi-output asset group. Two modes. Auto-detect: sensitivity choice Minimal, Standard, or Detailed, producing a named part list the user can rename or remove before extraction. Mark yourself: the user draws boxes or points on the image, names each mark, and can refine an outline with include and exclude strokes. Backend: `pipeline/art/` props / segmentation stage and `pipeline/blender/` props helpers where applicable. Executor: Mac.

**Prop Variations.** Inputs: image. Outputs: image. Properties: count 1 to 4, variation strength. Backend: `pipeline/art/` variation stage via Edit Image batching. Executor: Mac.

### 7.3 Per-node detail — 3D nodes

**Image to 3D.** Inputs: image, or image view set (preferred). Outputs: 3d (untextured or vertex-coloured mesh, GLB). Properties: executor (Mac MLX or Colab CUDA), geometry quality (Draft, Standard, HQ), face limit (integer, 0 = no limit), seed (optional). Backend: Mac path calls Hunyuan3D MLX in `pipeline/gen3d/gen3d.py`; Colab path calls `pipeline/gen3d/colab_gen.py` with Hunyuan 2.1 CUDA, 50 steps, octree 512 for HQ. Executor: Either, default Mac for Draft and Standard, Colab for HQ.

**Texture / Paint.** Inputs: 3d, image (optional reference). Outputs: 3d with PBR textures. Properties: executor, quality (Standard paint or HQ paint), PBR toggle (metallic / roughness maps on or off). Backend: Hunyuan paint stage in `pipeline/gen3d/`; Colab for HQ paint. Executor: Either, default Mac for Standard, Colab for HQ. Warn in the properties panel that HQ paint on the 24 GB Mac exceeds memory and swaps, and preselect Colab for HQ.

**Retopology.** Inputs: 3d. Outputs: 3d. Properties: target face count (integer), preserve UVs toggle, preserve rig toggle (disabled with a note if the input has no rig). Backend: `engine/meshtools/` retopo module. Executor: Mac.

**Stylize Model.** Inputs: 3d, text (optional style instruction). Outputs: 3d. Properties: style prompt, strength. Backend: re-texture via Texture / Paint with the style instruction, plus `pipeline/gen3d/` stylize helpers if present. Executor: Either.

**Auto-UV + Bake.** Inputs: 3d. Outputs: 3d with UVs and baked maps. Properties: UV method (auto), texture size (1024, 2048, 4096; default 2048), bake maps checkboxes (normal, AO). Backend: `engine/meshtools/` autouv and bake modules. Executor: Mac.

**Repair.** Inputs: 3d. Outputs: 3d. Properties: fix non-manifold toggle (on), fill holes toggle (on), remove loose geometry toggle (on), flatten base toggle (off). Backend: `engine/meshtools/` repair, flatten, and collision modules as toggled. Executor: Mac.

### 7.4 Per-node detail — Forge nodes

**Rig.** Inputs: 3d. Outputs: 3d rigged (skeleton plus skin weights, FBX or GLB). This is the most important node in the product. Lychee has no equivalent; rigging there happens later in Blender.

Properties:

- Method: SkinTokens (default), UniRig (legacy), Curve Skeleton (fallback), with a short note under each.
- Fold to R15: checkbox, off by default. When on, an additional R15-folded output is produced alongside the full skeleton output. Never fold by default and never discard the full skeleton.
- Inspect skeleton before skinning: checkbox, on by default for UniRig method, not applicable to SkinTokens.
- Manual joint editor: "Open joint editor" button, opens the fullscreen viewer in skeleton edit mode where joints can be moved, added, or deleted, then re-skinned.

Backend by method: SkinTokens calls the Colab rigging path in `pipeline/gen3d/colab_gen.py` / a new `colab_skintokens` entry in `engine/colab.py` driving the SkinTokens model on L4; UniRig calls `pipeline/gen3d/rig.py` and `pipeline/gen3d/colab_unirig.py`; R15 fold calls `pipeline/gen3d/unirig_r15.py`; Curve Skeleton calls `engine/meshtools/` skeleton module. Wings use `pipeline/gen3d/wings.py` when the mesh is a wing part. Executor: Colab for SkinTokens and UniRig, Mac for Curve Skeleton.

Monster requirements for Rig: do not assert a humanoid leg and arm pair. Do not require a biped. Tails, wings, extra limbs, and no-limb crawlers must not error at validation. For no-limb crawlers, Rig shows a warning that code animation via `segment_mesh` and the Crawler path in `pipeline/blender/` / `pipeline/anim/` is the recommended route, and the user can still proceed or skip Rig and wire the mesh directly to Animate.

**Animate.** Inputs: 3d rigged. Outputs: 3d animated. Properties: clip source (Library clip, Mixamo import, Custom keyframes), clip picker, loop toggle, trim start and end frames. Backend: `pipeline/anim/` including `extract_mixamo` for Mixamo clips and the crawler animation path for segmented crawlers. Executor: Mac, using Blender in the background via `pipeline/blender/`.

**Export Model.** Inputs: 3d. Outputs: file. Properties: format (GLB default, FBX, OBJ), output folder (default project `exports/`), embed textures toggle for GLB. Backend: engine store write, no pipeline call. Executor: None. Running it writes the file and shows its path in the status line, with a "Reveal in Finder" action.

**Export Roblox.** Inputs: 3d rigged (or unrigged for static props, with a warning). Outputs: FBX skinned plus RBXMX, staged to `assets/import/` inside the project. Properties: scale (studs per unit, default from old Forge behaviour), R15 folded checkbox (uses the Rig node's folded output if present, otherwise folds on export via `unirig_r15.py`), include animations checkbox. Backend: `pipeline/blender/to_rbxmx.py` and the fit stage in `pipeline/gen3d/fit.py`. Executor: Mac.

**Note.** No inputs, no outputs, never runs. Properties: text, card colour tint (yellow default, grey, blue). Text is edited inline.

## 8. Templates

Templates are saved canvas JSON graphs with preset properties. Loading a template creates real nodes and edges the user can edit, not a locked pipeline.

### 8.1 Monster Fast (Mac)

Flow: Text Prompt, Text to Image, Character Sheet (A-pose, Mac), Cutout on the front view, Image to 3D (Mac MLX, Standard), Texture / Paint (Mac, Standard), Retopology (target set in properties), Rig (SkinTokens, Colab — this one node stays on Colab even in the Fast template), Export Roblox.

Purpose: quickest end-to-end monster on local hardware, accepting Colab only for rigging. Expected shape time about 45 seconds locally.

### 8.2 Monster HQ (Colab L4)

Flow: Text Prompt, Text to Image, Character Sheet (Colab), Multi-View, Image to 3D (Colab CUDA, HQ, 50 steps, octree 512), Texture / Paint (Colab, HQ paint), Auto-UV + Bake (2048), Repair, Rig (SkinTokens, Colab), Animate (idle clip), Export Roblox.

Purpose: best quality. Expected Colab time about 3 minutes for shape plus about 10 minutes for final paint per monster. The template description must say to batch monsters in one warm Colab session.

### 8.3 Prop

Flow: Image Upload or Text to Image, Cutout, Image to 3D (Mac, Standard), Texture / Paint (Mac), Retopology, Export Model (GLB) and Export Roblox (static, unrigged warning acknowledged).

Purpose: static props with no rigging. No Rig or Animate nodes.

### 8.4 Wings / Parts

Flow: Image Upload, Props Extraction (mark mode), then per part: Image to 3D, Texture / Paint, Rig (per part), then a Note node reading "Assemble parts in Blender, then Export Roblox", and Export Roblox.

Purpose: part-level generation and rigging for wings, tails, and extra limbs that fail as a single mesh. Mirrors the part-level approach: generate parts separately, rig each part, assemble in Blender.

### 8.5 Import & Rig Existing

Flow: 3D Upload, Repair, Retopology (optional, starts disconnected with a Note explaining it), Rig (SkinTokens, Colab), Animate, Export Roblox. Also includes a disconnected Export Model node for a plain GLB / FBX copy.

Purpose: work on a model the user already has, with no generation nodes.

## 9. DAG executor spec

The executor in `engine/executor.py` replaces the old linear Autopilot completely. There is no fixed stage order anywhere in the new code.

- The graph must be a directed acyclic graph. Cycles are refused at wire time in the frontend and re-validated in the engine before any run. A validation failure returns HTTP 422 with the cycle's node ids.
- Single-node run: runs that node only, using the currently selected history items of its direct inputs.
- Batch run: topologically sorts the selected nodes, runs them in order, and passes each node's newly produced output (not a stale earlier history item) to downstream selected nodes in the same batch.
- Skip-done: in a batch run, a node in `done` state that is not stale is skipped and its current output is reused. A stale or error node is never skipped.
- Stale propagation: any regenerate, property change that affects output, rewire, history selection change, or upstream delete marks all transitive downstream nodes stale. Property changes that cannot affect output (title, position, comment) do not mark stale.
- Cancellation: each running job has a cancel endpoint. Cancelling a local job terminates its subprocess. Cancelling a Colab job sends an interrupt to the Colab session and marks the job cancelled; the Colab session itself stays warm for the next job.
- Retry: an error node retries with the same inputs and properties. No automatic retries.
- Progress: the engine emits WebSocket events per job — `queued`, `progress` (percent or stage string when percent is unknown), `log` (line), `done` (asset id), `error` (message plus log tail), `cancelled`. The frontend JobDock and the node status line are driven only by these events, never by polling.
- Concurrency: at most one Colab job at a time per Colab session, and at most one GPU-heavy local job (Image to 3D, Texture / Paint) at a time. Light local jobs (Cutout, Repair, Retopology) may run two at a time. The queue is FIFO within those limits.
- Job log: every job writes a log file into the project store (section 10). The JobDock Log action opens it. Logs are never deleted automatically.

## 10. Engine API contract and data model

### 10.1 Transport

The engine listens on `127.0.0.1` only, on a port chosen by Tauri at launch and passed to the frontend. Default port for development is `47822`. All requests are JSON except asset file download. No authentication on localhost, and the engine must not bind to `0.0.0.0`.

### 10.2 REST endpoints

| Method and path | Purpose | Key response fields |
| --- | --- | --- |
| `GET /health` | Liveness and version | `status`, `version`, `pipeline_present` |
| `GET /nodes` | Node registry for the frontend palette | Array of type, group, inputs, outputs, default properties |
| `POST /projects` | Create project | `project_id`, `path` |
| `GET /projects/{id}` | Load project | Project plus canvas JSON |
| `PUT /projects/{id}/canvas` | Autosave canvas | `saved_at` |
| `GET /projects/{id}/assets` | Gallery listing | Array of asset records |
| `POST /projects/{id}/assets/import` | Import image or 3D file | Asset record |
| `GET /assets/{asset_id}/file` | Download asset file | Binary file |
| `GET /assets/{asset_id}/thumb` | Thumbnail image | PNG |
| `POST /jobs/run-node` | Run one node | `job_id` |
| `POST /jobs/run-batch` | Batch run selected nodes | `job_ids` in execution order |
| `POST /jobs/{job_id}/cancel` | Cancel a job | `status` |
| `GET /jobs/{job_id}` | Job detail and log tail | `state`, `executor`, `log_tail` |
| `GET /colab/status` | Colab session and units estimate | `connected`, `runtime`, `session_warm` |
| `POST /colab/connect` | Start or warm a Colab L4 session | `status` |
| `POST /colab/disconnect` | End the Colab session | `status` |

Run request body for `run-node` and each item of `run-batch`:

```json
{
  "project_id": "string",
  "node_id": "string",
  "node_type": "image_to_3d",
  "properties": { "executor": "colab", "quality": "hq", "face_limit": 0 },
  "inputs": { "image": "asset_id_of_selected_history_item" }
}
```

Job states use the same vocabulary as node states: `queued`, `running`, `done`, `error`, `cancelled`.

WebSocket: `WS /ws/jobs` streams the events defined in section 9 for all jobs in the loaded project. Reconnect must resync by fetching `GET /projects/{id}` and open job details.

### 10.3 Canvas JSON schema (sketch)

```json
{
  "schema_version": 1,
  "project": {
    "id": "string",
    "name": "string",
    "created_at": "iso8601",
    "default_executor": "mac"
  },
  "nodes": [
    {
      "id": "string",
      "type": "character_sheet",
      "title": "Character Sheet",
      "position": { "x": 0, "y": 0 },
      "properties": { "pose": "a_pose" },
      "state": "done",
      "history": ["asset_id_1", "asset_id_2"],
      "selected_history": 1,
      "comment": "optional string or null",
      "group_id": "optional string or null"
    }
  ],
  "edges": [
    { "id": "string", "source": "node_id", "source_port": "image",
      "target": "node_id", "target_port": "image" }
  ],
  "groups": [
    { "id": "string", "title": "string", "node_ids": ["string"], "collapsed": false }
  ],
  "library": [
    { "handle": "embermaw", "kind": "character",
      "description": "up to 1500 chars", "reference_asset_ids": ["asset_id"] }
  ]
}
```

Asset record, stored as `assets.json` in the project folder and returned by the assets endpoints:

```json
{
  "asset_id": "string",
  "kind": "image | mesh | rigged_mesh | animated_mesh | file | view_set",
  "path": "assets/<asset_id>/model.glb",
  "thumb_path": "assets/<asset_id>/thumb.png",
  "produced_by_node": "node_id or null for imports",
  "created_at": "iso8601"
}
```

### 10.4 On-disk project layout

```text
projects/<project-name>/
  canvas.json
  assets.json
  assets/<asset_id>/        # one folder per asset: source file, thumb, metadata
  exports/                  # Export Model outputs
  assets-import/            # Export Roblox staging, mirrors assets/import/ naming
  logs/<job_id>.log
  library/                  # library reference images, by handle
```

### 10.5 Data model summary

- Project: id, name, timestamps, default executor, canvas. One project is one folder.
- Canvas: nodes, edges, groups, library, schema version.
- Node: id, type, title, position, properties, state, history of asset ids, selected history index, comment, group.
- Asset: id, kind, file paths, producing node, timestamp. Assets are immutable once written; a new run creates a new asset.
- Library entry: handle, kind (style or character), description, up to 5 reference assets.

## 11. Pipeline preservation

The pipeline Python files are the product. The shell is disposable. Follow this section exactly.

### 11.1 Keep — copy verbatim, do not rewrite

Copy these from the old Forge repo into the new layout with no changes to function signatures, CLI arguments, or behaviour:

- `pipeline/gen3d/` — all of it, including `gen3d`, `fit`, `rig`, `unirig_r15`, `wings`, `preview_shape`, `colab_gen`, `colab_setup`, `colab_unirig`
- `pipeline/art/` — all of it, including `compose`, `icons`
- `pipeline/anim/` — all of it, including `extract_mixamo`, `props`, `crawler`
- `pipeline/blender/` — all of it, including `to_rbxmx`
- `server/meshtools/` — all of it, including `repair`, `retopo`, `autouv`, `bake`, `collision`, `flatten`, `skeleton` — copied to the new location `engine/meshtools/`
- `pipeline/clouds.py`
- `terrain.luau` — keep at its existing location under `pipeline/`

Engine node handlers in `engine/nodes.py` call these modules and scripts as they are. If a handler needs a different calling convention, adapt in the handler, never by editing the pipeline file. Any pipeline change that proves unavoidable goes in its own commit, with the reason in the commit message, after Phase 2 is verified.

### 11.2 Drop — delete, do not port

- `web/` — the entire old web UI
- `macos/` — the Swift WKWebView wrapper and `build_app.sh` flow
- `server/desktop_app.py`
- `server/agy_bridge.py`
- `server/main.py` — the MCP server
- `plugin/`
- The Autopilot linear order, wherever it is encoded

Do not leave the dropped code in a `legacy/` folder. Git history is the archive.

### 11.3 Dependencies

The old repo's `pyproject.toml` did not list packages the old server imported. The new `pyproject.toml` must list at minimum: `fastapi`, `uvicorn`, `starlette`, plus every package the kept pipeline imports. `uv sync` on a clean checkout must produce a `.venv` that can import the engine and every pipeline entry point. Add a CI or script check that imports each pipeline module.

## 12. Hardware routing

Target machine: Mac mini, M6, 24 GB unified memory. Remote budget: 185 Google Colab compute units.

### 12.1 Local (Mac) routing and limits

Measured on this machine class in old Forge and carried forward as planning numbers:

| Job | Time | Peak memory | Route |
| --- | --- | --- | --- |
| Hunyuan MLX shape only | About 45 s | About 6.6 GB | Mac |
| Hunyuan paint, Standard | About 90 s | About 22 GB | Mac, tight |
| Hunyuan paint, HQ | About 356 s | About 26.7 GB, swaps | Colab, not Mac |

Rules:

- Shape-only generation starts around 6 GB and the full local shape-plus-paint path runs about 12 to 16 GB in general; treat 22 GB Standard paint as the local ceiling.
- HQ paint defaults to Colab in the UI. Selecting HQ paint with Mac executor shows a warning that it exceeds 24 GB and will swap.
- TRELLIS is not a v2 backend. Do not add it. Its Mac port peaks around 18 GB with CUDA-only texture baking, which does not fit this product.
- Blender background jobs, meshtools, rembg cutout, retopology, UV, and bake all run locally.

### 12.2 Colab L4 routing and budget

- Colab runtime: L4 (24 GB VRAM) is the default and the budgeted runtime. A100 is not the default.
- Jobs routed to Colab: Hunyuan 2.1 CUDA HQ shape (50 steps, octree 512), HQ paint, SkinTokens rigging, UniRig rigging.
- SkinTokens requires an NVIDIA GPU with at least 14 GB VRAM, so it cannot run on the M6. L4 satisfies this. Never offer a Mac executor for SkinTokens.
- Budget maths to show in Settings, not as a promise: at measured 2026 rates of roughly 1.5 to 1.7 units per hour for L4, 185 units is roughly 108 to 120 hours of L4. At roughly 5.3 to 5.4 units per hour for A100 40 GB, it is roughly 34 hours. Units expire after 90 days; show the purchase or grant date field in Settings so the user can track expiry, with no automatic claim about the exact expiry date.
- Batching rule, stated in the Monster HQ template and in the Colab panel: keep one Colab session warm and run 10 to 20 monsters in it. Do not start and stop a session per asset.
- The Colab panel shows: connection status, runtime type, warm or cold, current job, and a session job count. It does not show a fabricated remaining-units number; if the units balance cannot be read from Colab, show "balance not readable, track in Colab" instead of a guess.

## 13. Build order

Build in these phases. Do not start a phase until the previous phase's acceptance criteria pass.

### Phase 1 — Canvas shell with no real backends

Scope: Tauri app, xyflow canvas, all panels from section 3, design tokens from section 4, all interactions from section 5, node cards for the full catalogue with stub handlers that return a placeholder asset after a short delay, autosave, Gallery, templates loading.

Acceptance criteria:

- App launches as a macOS .app via Tauri and starts the engine sidecar; `/health` returns ok.
- All four add-node methods work. A type-mismatched cable is refused silently.
- Autosave survives quit and relaunch: positions, titles, properties, and history selection are restored.
- Cmd+Enter, Cmd+G, Shift+A, C, `/`, Delete, and undo / redo all work as specified.
- All five templates load and display their full node graphs.
- Fullscreen viewer opens for a stub 3D asset and switches Texture / Mesh / Normals / Wireframe with keys 1 to 4.

### Phase 2 — Engine wiring to real pipeline stages (Mac)

Scope: `engine/nodes.py` handlers for every Mac-executor node calling the kept pipeline; DAG executor with skip-done and stale propagation; JobDock driven by WebSocket events; asset store and thumbnails.

Acceptance criteria:

- Text Prompt to Text to Image to Cutout to Image to 3D (Mac MLX) produces a real GLB on the target Mac, with a log file per job.
- Editing an upstream property marks downstream nodes stale; batch run skips done, non-stale nodes and runs stale ones.
- Cancelling a running local job terminates it and leaves the node in a retryable state.
- Gallery Locate pans to the producing node for every asset kind.
- `uv sync` from a clean checkout imports the engine and all pipeline entry points with no missing-module errors.

### Phase 3 — Colab executor and Rig

Scope: `engine/colab.py`, Colab dispatch for HQ shape and HQ paint, SkinTokens rigging as the Rig default, UniRig legacy method, Curve Skeleton fallback, manual joint editor, Animate, Export Roblox.

Acceptance criteria:

- Monster HQ template runs end to end on Colab L4: shape, HQ paint, SkinTokens rig, FBX and RBXMX staged to the project import folder.
- Rig on a quadruped or tailed monster test mesh completes without a humanoid leg/arm assertion error, and the output skeleton contains tail bones when the test mesh has a tail.
- Rig with Fold to R15 off produces a full skeleton only; with it on, it produces full plus folded outputs.
- A crawler test mesh shows the code-animation warning in Rig and can bypass Rig to Animate via segmentation.
- Two monsters run back to back in one warm Colab session without reconnecting.

### Phase 4 — Polish and packaging

Scope: history compare view, Library `@handle` insertion end to end, group collapse, comments, error surfaces, Settings (default executor, Colab date field, export defaults), signed and notarized .app build, README with run instructions.

Acceptance criteria:

- Compare shows two history items side by side for both an image node and a 3D node.
- Typing a Library `@handle` in a prompt passes its reference images into that run, verifiable in the job log.
- The packaged .app installs and runs on a clean user account on the target Mac with no dev tools required beyond the bundled sidecar environment.
- README documents: prerequisites, `uv sync`, frontend dev command, Tauri dev command, Tauri build command, and where projects and logs live.

## 14. Verification checklist

For the verifier after AGY generates the code. Check each item against the running app and the repo, not against AGY's summary.

Repo and pipeline:

- [ ] `pipeline/` files are byte-identical to the old repo versions, except any separately committed, explained pipeline fix.
- [ ] `engine/meshtools/` matches old `server/meshtools/`.
- [ ] Drop list files are absent: no `web/`, no `macos/`, no `server/desktop_app.py`, no `server/agy_bridge.py`, no MCP `server/main.py`, no `plugin/`.
- [ ] No linear Autopilot order remains in engine or frontend code.
- [ ] `pyproject.toml` lists `fastapi`, `uvicorn`, and `starlette`; clean `uv sync` plus import check passes.

Canvas and design:

- [ ] Port colours match section 4.3 for all four types; mismatched wiring is refused.
- [ ] All six node states display as specified, including stale after an upstream edit.
- [ ] All shortcuts in section 5.5 work; autosave timestamp updates after a move.
- [ ] Viewer modes 1 to 4 render visibly differently on the same mesh.

Nodes and execution:

- [ ] Every node in the section 7.1 table exists in the `/` palette with the listed inputs and outputs.
- [ ] Rig defaults to SkinTokens on Colab, Fold to R15 is off by default, and no humanoid assertion blocks a monster mesh.
- [ ] HQ paint defaults to Colab and warns when forced to Mac.
- [ ] Batch run is topological and skips done, non-stale nodes; job events arrive over WebSocket with logs on disk.
- [ ] Export Roblox writes FBX and RBXMX to the project import staging folder; Export Model writes the chosen format to `exports/`.

Templates and data:

- [ ] All five templates load with the flows in section 8.
- [ ] Canvas JSON round-trips: save, quit, relaunch, and the graph, history selection, comments, groups, and library are intact.
- [ ] Gallery Locate and Library `@handle` both work on a template project.

## 15. Open decisions and risks

- SkinTokens integration surface: the engine assumes a Colab-callable SkinTokens entry point. If the available SkinTokens release exposes only a CLI or a Hugging Face Space, `engine/colab.py` must wrap that surface in the handler layer. Do not change the Rig node's interface to fit it.
- Character Sheet four-view output: old Forge's `apose` stage may emit a single redraw rather than four views. If so, Phase 2 includes extending the handler to compose four views, without changing the stage's existing single-view callers.
- Colab session mechanism: old Forge expected local `colab` and `agy` command-line tools. If those are absent on the target Mac, Colab nodes must report "not installed" from `/colab/status` rather than failing mid-job. The connection mechanism itself is an open decision for the user, not for AGY to invent.
- Tauri sidecar packaging of the Python environment is the main packaging risk. Phase 4 acceptance requires a clean-account run; a dev-only run does not count.
- Face limits and Roblox performance budgets are project choices left in node properties. No global polygon budget is imposed by this spec.
- Naming: keep the repo and product name as Forge. Do not rename anything to Lychee.
