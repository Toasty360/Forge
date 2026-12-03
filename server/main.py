"""Roblox Forge — Unified MCP Server (drives both Antigravity MCP App AND live Desktop App).

When the native macOS Desktop App (server/desktop_app.py on 127.0.0.1:47821) is
running, MCP tool calls from AGY forward directly into its live Action Bus so
AGY has real-time control over EVERY button, camera, shading mode, joint gizmo,
animation player, viewport screenshot, and pipeline job in the Desktop App!
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import mcp.types as types
from mcp.server.mcpserver import MCPServer

from .autopilot import AutopilotRunner
from .colab_runner import ColabOrchestrator
from .jobs import JobManager
from .meshtools import inspect_mesh_file
from .workspace import REPO_ROOT, WorkspaceManager

APP_URI = "ui://roblox-forge/app.html"
DESKTOP_URL = os.environ.get("ROBLOX_FORGE_DESKTOP_URL", "http://127.0.0.1:47821")

PANE_META: dict[str, Any] = {
	"ui": {"resourceUri": APP_URI},
	"com.google.antigravity/ui": {
		"entrypoints": [
			{"type": "aux_pane", "title": "Roblox Forge"},
			{"type": "global", "title": "Roblox Forge"},
		]
	},
}

APP_ONLY_META: dict[str, Any] = {
	"ui": {"visibility": ["app"]},
}

DEFAULT_HTML_PATH = REPO_ROOT / "web" / "dist" / "index.html"


def _desktop_get(path: str, timeout: float = 2.0) -> dict[str, Any] | None:
	try:
		with urllib.request.urlopen(f"{DESKTOP_URL}{path}", timeout=timeout) as resp:
			return json.loads(resp.read().decode("utf-8"))
	except Exception:
		return None


def _desktop_action(action: str, payload: dict[str, Any] | None = None, timeout: float = 12.0) -> dict[str, Any] | None:
	body = json.dumps({"action": action, "payload": payload or {}}).encode("utf-8")
	req = urllib.request.Request(
		f"{DESKTOP_URL}/api/action",
		data=body,
		headers={"Content-Type": "application/json"},
		method="POST",
	)
	try:
		with urllib.request.urlopen(req, timeout=timeout) as resp:
			return json.loads(resp.read().decode("utf-8"))
	except urllib.error.HTTPError as err:
		try:
			detail = json.loads(err.read().decode("utf-8"))
			raise RuntimeError(detail.get("error", str(err)))
		except RuntimeError:
			raise
		except Exception:
			raise RuntimeError(str(err))
	except Exception:
		return None


def build_server(data_dir: Path) -> MCPServer:
	ws = WorkspaceManager(data_dir)
	colab = ColabOrchestrator()
	jobs = JobManager(ws, data_dir, colab=colab)
	autopilot = AutopilotRunner(ws, colab, data_dir)
	mcp = MCPServer("roblox-forge")

	@mcp.resource(
		APP_URI,
		name="Roblox Forge Studio",
		description="Interactive Blender-style 3D viewport, R15 rig editor, animation player, and pipeline studio for Roblox assets",
		mime_type="text/html;profile=mcp-app",
		meta={"ui": {"prefersBorder": False}},
	)
	def app_html() -> str:
		html_path = Path(os.environ.get("ROBLOX_FORGE_APP_HTML", str(DEFAULT_HTML_PATH)))
		if not html_path.exists():
			return (
				"<!doctype html><html><body style='font-family:system-ui;padding:24px;background:#141418;color:#eee'>"
				"<h2>Roblox Forge UI not built yet</h2>"
				f"<p>Expected bundle at <code>{html_path}</code>. Run <code>npm run build</code> in <code>web/</code>.</p>"
				"</body></html>"
			)
		return html_path.read_text(encoding="utf-8")

	# ── Main UI Entrypoint ──

	@mcp.tool(
		name="open_forge",
		title="Roblox Forge",
		description=(
			"Open or focus the Roblox Forge 3D asset studio (side pane or live Desktop App). "
			"Optionally select an asset and inspector tab ('inspect', 'image', 'generate', 'fit', 'rig', 'anim', 'studio')."
		),
		meta=PANE_META,
	)
	def open_forge(asset: str = "", tab: str = "inspect") -> types.CallToolResult:
		if asset:
			_desktop_action("select_asset", {"assetId": asset})
		if tab:
			_desktop_action("set_tab", {"tab": tab})

		desk = _desktop_get("/api/state")
		if desk:
			env, assets, job_list = desk["env"], desk["assets"], desk["jobs"]
		else:
			env, assets, job_list = ws.environment_info(), ws.list_assets(), jobs.list_jobs()

		selected = asset if any(a["id"] == asset for a in assets) else (assets[0]["id"] if assets else "")
		running = sum(1 for j in job_list if j["status"] in ("queued", "running"))
		summary = (
			f"Opened Roblox Forge for workspace '{env['workspaceName']}' "
			f"({len(assets)} assets, {running} active jobs"
			+ (f", focused on '{selected}'" if selected else "")
			+ ")."
		)
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=summary)],
			structured_content={
				"env": env,
				"assets": assets,
				"animations": ws.list_animations(),
				"jobs": job_list,
				"selectedAsset": selected,
				"activeTab": tab or "inspect",
			},
		)

	# ── Live Desktop UI Control (AGY has access to EVERY button in the app!) ──

	@mcp.tool(
		name="forge_ui_action",
		title="Control Roblox Forge UI Button",
		description=(
			"Programmatically trigger ANY button or UI control in the live Roblox Forge Desktop App! "
			"Supported actions & payloads: "
			"'select_asset' ({assetId}), 'select_model' ({assetId?, relPath}), "
			"'set_tab' ({tab: 'inspect'|'image'|'generate'|'fit'|'rig'|'anim'|'studio'}), "
			"'set_camera' ({preset: 'front'|'back'|'left'|'right'|'threeQuarter'|'top'|'fit'}), "
			"'set_shading' ({mode: 'lit'|'clay'|'wireframe'|'backface'}), "
			"'toggle_grid'|'toggle_player_ref'|'toggle_skeleton'|'toggle_mirror'|'toggle_dock'|'toggle_agy' ({value?: bool}), "
			"'select_joint' ({joint}), 'set_joint_pivot' ({assetId?, joint, pivot: [x,y,z], mirrorLR?: bool}), "
			"'anim_play'|'anim_pause'|'anim_select_clip' ({clip})|'anim_speed' ({speed}), "
			"'set_workspace' ({path})."
		),
	)
	def forge_ui_action(action: str, payload_json: str = "{}") -> types.CallToolResult:
		payload = json.loads(payload_json) if payload_json else {}
		res = _desktop_action(action, payload)
		if res is None:
			return types.CallToolResult(
				content=[types.TextContent(type="text", text=f"Desktop App is not running at {DESKTOP_URL}; could not dispatch UI action '{action}'.")],
				is_error=True,
			)
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=f"Executed UI action '{action}' -> {json.dumps(res)[:600]}")],
			structured_content=res,
		)

	@mcp.tool(
		name="forge_capture_viewport",
		title="Capture Live 3D Viewport Screenshot",
		description=(
			"Move the live Roblox Forge 3D camera to an optional preset ('front', 'back', 'left', 'right', 'threeQuarter', 'top') "
			"and shading mode ('lit', 'clay', 'wireframe', 'backface'), capture a PNG of the 3D WebGL viewport, "
			"and return its absolute file path so you can inspect it visually with read_file/view_file!"
		),
	)
	def forge_capture_viewport(preset: str = "", shading: str = "") -> types.CallToolResult:
		payload: dict[str, Any] = {}
		if preset:
			payload["preset"] = preset
		if shading:
			payload["shading"] = shading
		res = _desktop_action("capture_viewport", payload, timeout=15.0)
		if res is None:
			return types.CallToolResult(
				content=[types.TextContent(type="text", text=f"Desktop App is not running at {DESKTOP_URL}; cannot capture live 3D viewport.")],
				is_error=True,
			)
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=f"Captured 3D viewport PNG to: {res['path']} ({res['bytes']} bytes). Inspect it with view_file/read_file.")],
			structured_content=res,
		)

	@mcp.tool(
		name="forge_get_live_state",
		title="Get Live Desktop Studio State",
		description="Read the live Desktop App state: active workspace, selected asset, loaded mesh, mesh tri/stud stats, active tab, camera, animations, and jobs.",
	)
	def forge_get_live_state() -> types.CallToolResult:
		desk = _desktop_get("/api/state")
		if desk:
			ui = desk.get("ui", {})
			txt = (
				f"Desktop App LIVE | Workspace: {desk['env']['workspace']}\n"
				f"Selected Asset: {ui.get('selectedAsset')} | Model: {ui.get('selectedModel')}\n"
				f"Tab: {ui.get('activeTab')} | Camera: {ui.get('cameraPreset')} | Shading: {ui.get('shadingMode')}\n"
				f"Mesh Stats: {json.dumps(ui.get('meshStats'))}\n"
				f"Assets: {len(desk['assets'])} | Jobs: {len(desk['jobs'])} | Staged imports: {len(desk['importFiles'])}"
			)
			return types.CallToolResult(
				content=[types.TextContent(type="text", text=txt)],
				structured_content=desk,
			)
		env = ws.environment_info()
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=f"Desktop App offline. Headless workspace: {env['workspace']}")],
			structured_content={"env": env, "assets": ws.list_assets(), "jobs": jobs.list_jobs()},
		)

	# ── Shared Pipeline & Asset Tools (sync automatically to Desktop App when running) ──

	@mcp.tool(
		name="list_assets",
		title="List Roblox Pipeline Assets",
		description="List all 3D assets in assets/generated/, assets/props/, and assets/mixamo/ with pipeline stage badges.",
	)
	def list_assets() -> types.CallToolResult:
		desk = _desktop_get("/api/state")
		assets = desk["assets"] if desk else ws.list_assets()
		env = desk["env"] if desk else ws.environment_info()
		lines = [f"- {a['id']} ({a['modelCount']} models, {a['imageCount']} images, rigged={a['stages']['rigged']})" for a in assets[:50]]
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=f"Found {len(assets)} assets:\n" + "\n".join(lines))],
			structured_content={"assets": assets, "env": env, "animations": ws.list_animations()},
		)

	@mcp.tool(
		name="get_asset_details",
		title="Get Asset Details",
		description="Inspect files, models, preview images, and R15 joints.json for a specific asset folder.",
	)
	def get_asset_details(asset_id: str) -> types.CallToolResult:
		detail = _desktop_get(f"/api/asset/{asset_id}") or ws.get_asset_details(asset_id)
		models_txt = ", ".join(m["relPath"] for m in detail["models"]) or "none"
		imgs_txt = ", ".join(i["relPath"] for i in detail["images"]) or "none"
		joints_count = len(detail["joints"]["joints"]) if detail["joints"] and "joints" in detail["joints"] else 0
		text = (
			f"Asset '{asset_id}' at {detail['path']}\n"
			f"Models: {models_txt}\n"
			f"Images: {imgs_txt}\n"
			f"Joints: {joints_count} R15 joints"
		)
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=text)],
			structured_content=detail,
		)

	@mcp.tool(
		name="queue_pipeline_job",
		title="Queue Pipeline Job",
		description=(
			"Queue any stage of the RobloxForge pipeline (runs sequentially in background). "
			"2D stages: 'image_gen' ({prompt, steps?, seed?}), 'apose' ({image?, prompt?, seed?}), 'cutout' ({image?, model?}), "
			"'compose_icons', 'wings_icons', 'brand_art'. "
			"3D Local/Colab stages: 'shape' ({image?, steps?, octree?, seed?}), 'paint' ({src?, image?, hq?, tex?}), "
			"'colab_hy21' ({image?, gpu?: 'L4'|'A100'|'T4', shape?, paint?, hq?, faces?, autoStop?}), "
			"'colab_unirig' ({src?, gpu?, autoStop?}), "
			"'gen3d' ({prompt|image, height?, tris?, paint?, hq?, apose?, cutout?, seed?}), "
			"'fit' ({src?, tris?, height?, texsize?, bakeNormals?, protectJoints?}), 'preview_shape', 'wings' ({span?, tris?}). "
			"3DGenStudio Mesh Tools (100% local Mac): 'mesh_repair' ({src?, method?, preserveUv?, closeHoles?}), "
			"'mesh_retopo' ({src?, targetFaces?, watertight?, mirror?, chainUvBake?}), "
			"'mesh_autouv' ({src?, resolution?, useSegmentation?, partCount?}), "
			"'mesh_bake' ({src?, highSrc?, resolution?, samples?, maps?}), "
			"'mesh_flatten' ({src?, resolution?, samples?, lighting?: 'studio'|'soft'}), "
			"'mesh_collision' ({src?, method?: 'decomposition'|'convex_hull'|'box'|'sphere', maxHulls?}), "
			"'mesh_skeleton' ({src?, resolution?}), 'mesh_export_fbx' ({src?, preset?}). "
			"Rig/Anim stages: 'rig' ({src?, joints?, weights?: 'auto'|'heat'|'unirig'|'distance'}), 'anim_to_rbxmx' ({clip})."
		),
	)
	def queue_pipeline_job(
		stage: str,
		asset_name: str,
		params_json: str = "{}",
	) -> types.CallToolResult:
		params = json.loads(params_json) if params_json else {}
		desk = _desktop_action("queue_job", {"stage": stage, "assetName": asset_name, "params": params})
		if desk:
			job, jlist = desk["job"], desk["jobs"]
		else:
			job = jobs.enqueue(stage, asset_name, params)
			jlist = jobs.list_jobs()
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=f"Queued job {job['id']}: {job['label']} ({job['status']})")],
			structured_content={"job": job, "jobs": jlist},
		)

	@mcp.tool(
		name="batch_pipeline_stage",
		title="Batch Pipeline Stage",
		description="Spellcast3D-style stage batching: queue the same stage ('cutout', 'shape', 'paint', 'fit', 'rig', 'preview_shape') across multiple assets.",
	)
	def batch_pipeline_stage(
		stage: str,
		asset_names: list[str],
		params_json: str = "{}",
	) -> types.CallToolResult:
		params = json.loads(params_json) if params_json else {}
		desk = _desktop_action("batch_stage", {"stage": stage, "assetNames": asset_names, "params": params})
		if desk:
			created, jlist = desk["created"], desk["jobs"]
		else:
			created = jobs.enqueue_batch(stage, asset_names, params)
			jlist = jobs.list_jobs()
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=f"Queued {len(created)} '{stage}' jobs for: {', '.join(asset_names)}")],
			structured_content={"created": created, "jobs": jlist},
		)

	@mcp.tool(
		name="list_jobs",
		title="List Pipeline Jobs",
		description="Check status, elapsed time, and recent log lines of queued/running/completed Roblox Forge jobs.",
	)
	def list_jobs() -> types.CallToolResult:
		desk = _desktop_get("/api/state")
		jlist = desk["jobs"] if desk else jobs.list_jobs()
		lines = [f"- [{j['status']}] {j['id']} {j['label']} ({j['elapsedSec'] or 0}s)" for j in jlist[:20]]
		return types.CallToolResult(
			content=[types.TextContent(type="text", text="\n".join(lines) if lines else "No jobs yet.")],
			structured_content={"jobs": jlist},
		)

	@mcp.tool(
		name="cancel_job",
		title="Cancel Pipeline Job",
		description="Cancel a queued or running pipeline job by ID.",
	)
	def cancel_job(job_id: str) -> types.CallToolResult:
		desk = _desktop_action("cancel_job", {"jobId": job_id})
		if desk:
			j, jlist = desk["job"], desk["jobs"]
		else:
			j, jlist = jobs.cancel(job_id), jobs.list_jobs()
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=f"Job {job_id} -> {j['status']}")],
			structured_content={"job": j, "jobs": jlist},
		)

	@mcp.tool(
		name="stage_for_studio_import",
		title="Stage Asset for Studio Import",
		description="Copy a model (.fbx/.glb) into assets/import/ ready for Roblox Studio MCP open_cloud_invoke or File->Import.",
	)
	def stage_for_studio_import(asset_id: str, rel_path: str) -> types.CallToolResult:
		desk = _desktop_action("stage_import", {"assetId": asset_id, "relPath": rel_path})
		res = desk if desk else ws.stage_for_import(asset_id, rel_path)
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=f"Staged {res['fileName']} in assets/import/")],
			structured_content=res,
		)

	@mcp.tool(
		name="inspect_mesh_gameready",
		title="Game-Ready Mesh Audit (Roblox)",
		description="Run 3DGenStudio's Game-Ready audit (triangles, non-manifold edges, open edges, watertight, UVs, overlap, texel density, materials, ground pivot, Roblox 20k/1024px caps) on any asset mesh.",
	)
	def inspect_mesh_gameready(asset_id: str, rel_path: str = "", preset: str = "roblox") -> types.CallToolResult:
		desk = _desktop_action("inspect_mesh", {"assetId": asset_id, "relPath": rel_path or None, "preset": preset}, timeout=60.0)
		if desk and "report" in desk:
			report = desk["report"]
		else:
			mesh_path = ws.resolve_raw_model_path(asset_id, rel_path or None)
			report = inspect_mesh_file(mesh_path, preset=preset)
		s = report["summary"]
		lines = [f"Game-Ready Audit ({preset}) for {asset_id}/{report['file']}: {s['pass']} pass, {s['warn']} warn, {s['fail']} fail"]
		for chk in report["checks"]:
			if chk["status"] in ("fail", "warn"):
				lines.append(f"- [{chk['status'].upper()}] {chk['label']}: {chk['value']} (fix={chk['fix']}) — {chk['detail']}")
		return types.CallToolResult(
			content=[types.TextContent(type="text", text="\n".join(lines))],
			structured_content=report,
		)

	@mcp.tool(
		name="start_autopilot",
		title="Start Hybrid Mac+Colab Autopilot",
		description=(
			"Run full end-to-end automated 3D asset production (2D -> A-Pose -> Cutout -> Hybrid Colab/Mac 3D Shape+Paint "
			"-> Repair/Retopo -> Roblox Fit -> UniRig/Curve-Skeleton Rigging -> Game-Ready Audit -> Stage for Roblox Studio). "
			"config_json: {items: [{name, prompt?, image?, kind?: 'character'|'prop', height?}], computeMode?: 'hybrid'|'local'|'colab', "
			"gpu?: 'L4'|'A100'|'T4', autoStopColab?: true, paint?: true, paintHq?: false, apose?: true, repair?: true, "
			"retopo?: false, flattenAlbedo?: false, generateCollision?: false, autoRig?: true, rigMethod?: 'unirig'|'shape_skeleton', stageForImport?: true}."
		),
	)
	def start_autopilot(config_json: str) -> types.CallToolResult:
		cfg = json.loads(config_json)
		desk = _desktop_action("start_autopilot", cfg, timeout=20.0)
		run = desk["run"] if desk else autopilot.start(cfg)
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=f"Started Autopilot run {run['id']} ({len(run['items'])} assets, mode={run['computeMode']})")],
			structured_content=run,
		)

	@mcp.tool(
		name="colab_status",
		title="Check Colab GPU & Compute Units",
		description="Check active Google Colab CLI sessions and remaining compute units (no session is started).",
	)
	def colab_status(force: bool = False) -> types.CallToolResult:
		desk = _desktop_action("colab_status", {"force": force}, timeout=25.0)
		st = desk["colab"] if desk else colab.get_status(force=force)
		txt = f"Colab CLI: {'available' if st['available'] else 'missing'} | Units: {st.get('computeUnits')} | Active sessions: {len(st.get('sessions', []))}\n{st.get('usageText', '')}"
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=txt)],
			structured_content=st,
		)

	@mcp.tool(
		name="stop_colab_session",
		title="Stop Colab GPU Session",
		description="Immediately stop a running Colab GPU session to stop burning compute units.",
	)
	def stop_colab_session(session: str = "forge_gpu") -> types.CallToolResult:
		desk = _desktop_action("colab_stop", {"session": session}, timeout=45.0)
		res = desk if desk else colab.stop_session(session)
		return types.CallToolResult(
			content=[types.TextContent(type="text", text=f"Colab stop '{session}': ok={res.get('ok')} ({res.get('output', '')})")],
			structured_content=res,
		)

	# ── App-Only Tools (used when rendered inside Antigravity MCP App iframe) ──

	@mcp.tool(name="app_get_state", meta=APP_ONLY_META)
	def app_get_state() -> types.CallToolResult:
		return types.CallToolResult(
			content=[types.TextContent(type="text", text="ok")],
			structured_content={
				"env": ws.environment_info(),
				"assets": ws.list_assets(),
				"animations": ws.list_animations(),
				"jobs": jobs.list_jobs(),
				"importFiles": ws.list_import_files(),
			},
		)

	@mcp.tool(name="app_get_asset", meta=APP_ONLY_META)
	def app_get_asset(asset_id: str) -> types.CallToolResult:
		return types.CallToolResult(
			content=[types.TextContent(type="text", text="ok")],
			structured_content=ws.get_asset_details(asset_id),
		)

	@mcp.tool(name="app_load_model", meta=APP_ONLY_META)
	def app_load_model(asset_id: str, rel_path: str) -> types.CallToolResult:
		return types.CallToolResult(
			content=[types.TextContent(type="text", text="ok")],
			structured_content=ws.load_model_glb_base64(asset_id, rel_path),
		)

	@mcp.tool(name="app_load_image", meta=APP_ONLY_META)
	def app_load_image(asset_id: str, rel_path: str, max_dim: int = 1024) -> types.CallToolResult:
		return types.CallToolResult(
			content=[types.TextContent(type="text", text="ok")],
			structured_content=ws.load_image_data_url(asset_id, rel_path, max_dim=max_dim),
		)

	@mcp.tool(name="app_save_joints", meta=APP_ONLY_META)
	def app_save_joints(asset_id: str, joints_json: str, mirror_lr: bool = False) -> types.CallToolResult:
		data = json.loads(joints_json)
		desk = _desktop_action("save_joints", {"assetId": asset_id, "joints": data, "mirrorLR": mirror_lr})
		res = desk if desk else ws.save_joints(asset_id, data, mirror_lr=mirror_lr)
		return types.CallToolResult(
			content=[types.TextContent(type="text", text="ok")],
			structured_content=res,
		)

	@mcp.tool(name="app_set_workspace", meta=APP_ONLY_META)
	def app_set_workspace(path: str) -> types.CallToolResult:
		_desktop_action("set_workspace", {"path": path})
		env = ws.set_workspace(path)
		return types.CallToolResult(
			content=[types.TextContent(type="text", text="ok")],
			structured_content={
				"env": env,
				"assets": ws.list_assets(),
				"animations": ws.list_animations(),
				"jobs": jobs.list_jobs(),
				"importFiles": ws.list_import_files(),
			},
		)

	@mcp.tool(name="app_get_job_detail", meta=APP_ONLY_META)
	def app_get_job_detail(job_id: str) -> types.CallToolResult:
		desk = _desktop_get(f"/api/job/{job_id}")
		return types.CallToolResult(
			content=[types.TextContent(type="text", text="ok")],
			structured_content=desk if desk else jobs.get_job(job_id),
		)

	@mcp.tool(name="app_clear_import", meta=APP_ONLY_META)
	def app_clear_import() -> types.CallToolResult:
		desk = _desktop_action("clear_import")
		res = desk if desk else ws.clear_import_folder()
		return types.CallToolResult(
			content=[types.TextContent(type="text", text="ok")],
			structured_content=res,
		)

	return mcp


def main() -> None:
	parser = argparse.ArgumentParser(description="Roblox Forge MCP Server")
	parser.add_argument(
		"--data-dir",
		default=os.path.expanduser("~/.cache/roblox-forge"),
		help="Persistent data directory for state, job logs, and preview cache",
	)
	args = parser.parse_args()
	server = build_server(Path(args.data_dir))
	server.run(transport="stdio")


if __name__ == "__main__":
	main()
