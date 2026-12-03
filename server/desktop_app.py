"""Roblox Forge Desktop Hub — Unified HTTP + WebSocket Action Bus + Embedded AGY.

Runs locally on 127.0.0.1:47821 inside Roblox Forge.app (or standalone browser).
Every UI button AND every AGY MCP tool routes through /api/action so AGY has
live programmatic control over every button, camera, shading mode, joint editor,
animation player, and pipeline stage!
"""
from __future__ import annotations

import argparse
import asyncio
import base64
from contextlib import asynccontextmanager
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from .agy_bridge import AgyBridge
from .anim_library import AnimationLibrary
from .autopilot import AutopilotRunner
from .colab_runner import ColabOrchestrator
from .jobs import JobManager
from .meshtools import extract_shape_skeleton_to_joints, inspect_mesh_file
from .workspace import REPO_ROOT, WorkspaceManager

SERVER_VERSION = "2.0.0"
DEFAULT_PORT = int(os.environ.get("ROBLOX_FORGE_PORT", "47821"))
DEFAULT_HTML = REPO_ROOT / "web" / "dist" / "index.html"


class DesktopHub:
	def __init__(self, data_dir: Path):
		self.data_dir = data_dir
		self.ws_mgr = WorkspaceManager(data_dir)
		self.loop: asyncio.AbstractEventLoop | None = None
		self.clients: set[WebSocket] = set()
		self._pending_captures: dict[str, asyncio.Future[str]] = {}

		# Live Studio UI state synchronized across UI <-> AGY MCP!
		assets = self.ws_mgr.list_assets()
		self.ui_state: dict[str, Any] = {
			"selectedAsset": assets[0]["id"] if assets else "",
			"selectedModel": assets[0]["defaultModel"] if assets else None,
			"activeTab": "inspect",
			"shadingMode": "lit",
			"cameraPreset": "threeQuarter",
			"showGrid": True,
			"showPlayerRef": True,
			"showSkeleton": True,
			"mirrorSym": True,
			"selectedJoint": None,
			"dockExpanded": False,
			"agyOpen": True,
			"animPlaying": True,
			"animClip": None,
			"animSpeed": 1.0,
			"meshStats": None,
		}

		self.colab = ColabOrchestrator()
		self.jobs = JobManager(self.ws_mgr, data_dir, on_update=self._on_jobs_changed, colab=self.colab)
		self.autopilot = AutopilotRunner(self.ws_mgr, self.colab, data_dir, on_update=self._on_autopilot_changed)
		self.anim_lib = AnimationLibrary(data_dir, lambda: self.ws_mgr.workspace)
		self.agy = AgyBridge(emit=self.broadcast)

	def _on_autopilot_changed(self, run_snap: dict[str, Any]) -> None:
		if self.loop and self.loop.is_running():
			asyncio.run_coroutine_threadsafe(
				self.broadcast({
					"type": "autopilot_update",
					"run": run_snap,
					"autopilotRuns": self.autopilot.list_runs(),
					"assets": self.ws_mgr.list_assets(),
				}),
				self.loop,
			)

	def _on_jobs_changed(self) -> None:
		if self.loop and self.loop.is_running():
			asyncio.run_coroutine_threadsafe(
				self.broadcast({
					"type": "jobs_update",
					"jobs": self.jobs.list_jobs(),
					"assets": self.ws_mgr.list_assets(),
				}),
				self.loop,
			)

	async def broadcast(self, payload: dict[str, Any]) -> None:
		dead: list[WebSocket] = []
		txt = json.dumps(payload)
		for client in list(self.clients):
			try:
				await client.send_text(txt)
			except Exception:
				dead.append(client)
		for d in dead:
			self.clients.discard(d)

	def full_state(self) -> dict[str, Any]:
		return {
			"mode": "desktop",
			"version": SERVER_VERSION,
			"env": self.ws_mgr.environment_info(),
			"assets": self.ws_mgr.list_assets(),
			"animations": self.ws_mgr.list_animations(),
			"jobs": self.jobs.list_jobs(),
			"autopilotRuns": self.autopilot.list_runs(),
			"importFiles": self.ws_mgr.list_import_files(),
			"ui": self.ui_state,
			"agy": self.agy.state_snapshot(),
		}

	async def execute_action(self, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
		payload = payload or {}

		# ── Viewport & UI Navigation Actions (every button in the app!) ──
		if action == "select_asset":
			asset_id = str(payload.get("assetId") or payload.get("asset_id") or "")
			detail = self.ws_mgr.get_asset_details(asset_id)
			self.ui_state["selectedAsset"] = asset_id
			self.ui_state["selectedModel"] = detail["models"][0]["relPath"] if detail["models"] else None
			self.ui_state["selectedJoint"] = None
			await self.broadcast({"type": "ui_command", "action": action, "payload": {"assetId": asset_id}, "ui": self.ui_state})
			return {"ok": True, "asset": detail, "ui": self.ui_state}

		if action == "select_model":
			rel_path = str(payload.get("relPath") or payload.get("rel_path") or "")
			if payload.get("assetId"):
				self.ui_state["selectedAsset"] = str(payload["assetId"])
			self.ui_state["selectedModel"] = rel_path
			await self.broadcast({"type": "ui_command", "action": action, "payload": {"assetId": self.ui_state["selectedAsset"], "relPath": rel_path}, "ui": self.ui_state})
			return {"ok": True, "ui": self.ui_state}

		if action == "set_tab":
			tab = str(payload.get("tab") or "inspect")
			self.ui_state["activeTab"] = tab
			await self.broadcast({"type": "ui_command", "action": action, "payload": {"tab": tab}, "ui": self.ui_state})
			return {"ok": True, "ui": self.ui_state}

		if action == "set_camera":
			preset = str(payload.get("preset") or "threeQuarter")
			self.ui_state["cameraPreset"] = preset
			await self.broadcast({"type": "ui_command", "action": action, "payload": {"preset": preset}, "ui": self.ui_state})
			return {"ok": True, "ui": self.ui_state}

		if action == "set_shading":
			mode = str(payload.get("mode") or "lit")
			self.ui_state["shadingMode"] = mode
			await self.broadcast({"type": "ui_command", "action": action, "payload": {"mode": mode}, "ui": self.ui_state})
			return {"ok": True, "ui": self.ui_state}

		if action in ("toggle_grid", "toggle_player_ref", "toggle_skeleton", "toggle_mirror", "toggle_dock", "toggle_agy"):
			key_map = {
				"toggle_grid": "showGrid",
				"toggle_player_ref": "showPlayerRef",
				"toggle_skeleton": "showSkeleton",
				"toggle_mirror": "mirrorSym",
				"toggle_dock": "dockExpanded",
				"toggle_agy": "agyOpen",
			}
			k = key_map[action]
			val = payload["value"] if "value" in payload else (not self.ui_state[k])
			self.ui_state[k] = bool(val)
			await self.broadcast({"type": "ui_command", "action": action, "payload": {"value": self.ui_state[k]}, "ui": self.ui_state})
			return {"ok": True, "ui": self.ui_state}

		if action == "select_joint":
			jname = payload.get("joint")
			self.ui_state["selectedJoint"] = jname
			await self.broadcast({"type": "ui_command", "action": action, "payload": {"joint": jname}, "ui": self.ui_state})
			return {"ok": True, "ui": self.ui_state}

		if action == "set_joint_pivot":
			asset_id = str(payload.get("assetId") or self.ui_state["selectedAsset"])
			jname = str(payload["joint"])
			pivot = [float(x) for x in payload["pivot"]]
			mirror = bool(payload.get("mirrorLR", True))
			det = self.ws_mgr.get_asset_details(asset_id)
			if not det["joints"] or jname not in det["joints"].get("joints", {}):
				raise ValueError(f"Joint '{jname}' not found in {asset_id}/joints.json")
			det["joints"]["joints"][jname]["pivot"] = pivot
			saved = self.ws_mgr.save_joints(asset_id, det["joints"], mirror_lr=mirror)
			await self.broadcast({"type": "joints_updated", "assetId": asset_id, "joints": saved["joints"]})
			return {"ok": True, **saved}

		if action == "save_joints":
			asset_id = str(payload.get("assetId") or self.ui_state["selectedAsset"])
			jdata = payload["joints"] if isinstance(payload["joints"], dict) else json.loads(payload["joints"])
			mirror = bool(payload.get("mirrorLR", False))
			saved = self.ws_mgr.save_joints(asset_id, jdata, mirror_lr=mirror)
			await self.broadcast({"type": "joints_updated", "assetId": asset_id, "joints": saved["joints"]})
			return {"ok": True, **saved}

		if action == "init_rig_template":
			asset_id = str(payload.get("assetId") or self.ui_state["selectedAsset"])
			template = str(payload.get("template") or "r15")
			rel_path = payload.get("relPath") or self.ui_state.get("selectedModel")
			saved = self.ws_mgr.init_rig_template(asset_id, template=template, rel_path=rel_path)
			await self.broadcast({"type": "joints_updated", "assetId": asset_id, "joints": saved["joints"]})
			return {"ok": True, **saved}

		if action == "export_custom_anim":
			clip_name = str(payload.get("clipName") or "custom_anim")
			keyframes = list(payload.get("keyframes") or [])
			bone_parents = payload.get("boneParents") or {}
			priority = str(payload.get("priority") or "Movement")
			looped = bool(payload.get("looped", True))
			res = self.ws_mgr.export_custom_anim(clip_name, keyframes, bone_parents=bone_parents, priority=priority, looped=looped)
			await self.broadcast({"type": "full_state", "state": self.full_state()})
			return {"ok": True, **res}

		if action == "search_anim_library":
			query = str(payload.get("query") or "")
			category = str(payload.get("category") or "all")
			limit = int(payload.get("limit") or 80)
			offset = int(payload.get("offset") or 0)
			res = await asyncio.to_thread(self.anim_lib.search, query, category, limit, offset)
			return {"ok": True, **res}

		if action == "load_library_clip":
			clip_id = str(payload.get("clipId") or "")
			clip = await asyncio.to_thread(self.anim_lib.load_clip, clip_id)
			return {"ok": True, "clip": clip}

		if action == "export_library_clip_rbxmx":
			clip_id = str(payload.get("clipId") or "")
			out_name = str(payload.get("outName") or "")
			priority = str(payload.get("priority") or "Movement")
			arm_offset = float(payload.get("armOffsetDeg") or 0.0)
			res = await asyncio.to_thread(self.anim_lib.export_to_rbxmx, clip_id, out_name, priority, arm_offset)
			await self.broadcast({"type": "full_state", "state": self.full_state()})
			return {"ok": True, **res}

		if action in ("anim_play", "anim_pause", "anim_seek", "anim_select_clip", "anim_speed"):
			if action == "anim_play":
				self.ui_state["animPlaying"] = True
			elif action == "anim_pause":
				self.ui_state["animPlaying"] = False
			elif action == "anim_select_clip":
				self.ui_state["animClip"] = payload.get("clip")
			elif action == "anim_speed":
				self.ui_state["animSpeed"] = float(payload.get("speed", 1.0))
			await self.broadcast({"type": "ui_command", "action": action, "payload": payload, "ui": self.ui_state})
			return {"ok": True, "ui": self.ui_state}

		if action == "report_mesh_stats":
			self.ui_state["meshStats"] = payload.get("stats")
			return {"ok": True}

		if action == "set_workspace":
			path = str(payload["path"])
			env = self.ws_mgr.set_workspace(path)
			assets = self.ws_mgr.list_assets()
			self.ui_state["selectedAsset"] = assets[0]["id"] if assets else ""
			self.ui_state["selectedModel"] = assets[0]["defaultModel"] if assets else None
			state = self.full_state()
			await self.broadcast({"type": "full_state", "state": state})
			return {"ok": True, "env": env, "assetCount": len(assets)}

		# ── Pipeline Stage Execution Actions ──
		if action == "queue_job":
			stage = str(payload["stage"])
			asset_name = str(payload.get("assetName") or payload.get("asset_name") or self.ui_state["selectedAsset"])
			params = payload.get("params") or {}
			if isinstance(params, str):
				params = json.loads(params)
			job = self.jobs.enqueue(stage, asset_name, params)
			self.ui_state["dockExpanded"] = True
			await self.broadcast({"type": "ui_command", "action": "toggle_dock", "payload": {"value": True}, "ui": self.ui_state})
			return {"ok": True, "job": job, "jobs": self.jobs.list_jobs()}

		if action == "batch_stage":
			stage = str(payload["stage"])
			names = list(payload["assetNames"])
			params = payload.get("params") or {}
			if isinstance(params, str):
				params = json.loads(params)
			created = self.jobs.enqueue_batch(stage, names, params)
			self.ui_state["dockExpanded"] = True
			await self.broadcast({"type": "ui_command", "action": "toggle_dock", "payload": {"value": True}, "ui": self.ui_state})
			return {"ok": True, "created": created, "jobs": self.jobs.list_jobs()}

		if action == "cancel_job":
			job = self.jobs.cancel(str(payload["jobId"]))
			return {"ok": True, "job": job, "jobs": self.jobs.list_jobs()}

		if action == "stage_import":
			asset_id = str(payload.get("assetId") or self.ui_state["selectedAsset"])
			rel_path = str(payload.get("relPath") or self.ui_state["selectedModel"] or "")
			res = self.ws_mgr.stage_for_import(asset_id, rel_path)
			await self.broadcast({"type": "import_updated", "importFiles": res["importFiles"]})
			return {"ok": True, **res}

		if action == "clear_import":
			res = self.ws_mgr.clear_import_folder()
			await self.broadcast({"type": "import_updated", "importFiles": res["importFiles"]})
			return {"ok": True, **res}

		if action == "capture_viewport":
			return await self.capture_viewport(preset=payload.get("preset"), shading=payload.get("shading"))

		# ── 3DGenStudio Mesh Tools, Hybrid Colab & Autopilot Actions ──
		if action == "inspect_mesh":
			asset_id = str(payload.get("assetId") or self.ui_state["selectedAsset"])
			rel_path = payload.get("relPath") or self.ui_state.get("selectedModel")
			preset = str(payload.get("preset") or "roblox")
			mesh_path = self.ws_mgr.resolve_raw_model_path(asset_id, rel_path)
			report = await asyncio.to_thread(inspect_mesh_file, mesh_path, preset)
			return {"ok": True, "assetId": asset_id, "relPath": rel_path, "report": report}

		if action == "extract_shape_skeleton":
			asset_id = str(payload.get("assetId") or self.ui_state["selectedAsset"])
			rel_path = payload.get("relPath") or self.ui_state.get("selectedModel")
			res_val = int(payload.get("resolution") or 96)
			mesh_path = self.ws_mgr.resolve_raw_model_path(asset_id, rel_path)
			skel_res = await asyncio.to_thread(extract_shape_skeleton_to_joints, mesh_path, res_val)
			saved = self.ws_mgr.save_joints(asset_id, skel_res["joints"], mirror_lr=False)
			await self.broadcast({"type": "joints_updated", "assetId": asset_id, "joints": saved["joints"]})
			return {"ok": True, **saved, "stats": skel_res["skeleton"].get("stats", {})}

		if action == "start_autopilot":
			run = self.autopilot.start(payload)
			return {"ok": True, "run": run, "autopilotRuns": self.autopilot.list_runs()}

		if action == "cancel_autopilot":
			run = self.autopilot.cancel(str(payload["runId"]))
			return {"ok": True, "run": run, "autopilotRuns": self.autopilot.list_runs()}

		if action == "colab_status":
			st = await asyncio.to_thread(self.colab.get_status, bool(payload.get("force", False)))
			return {"ok": True, "colab": st}

		if action == "colab_stop":
			sess = str(payload.get("session") or "forge_gpu")
			res = await asyncio.to_thread(self.colab.stop_session, sess)
			return {"ok": True, **res}

		raise ValueError(f"Unknown action: {action}")

	async def capture_viewport(self, preset: str | None = None, shading: str | None = None) -> dict[str, Any]:
		if not self.clients:
			raise RuntimeError("No live Desktop App viewport connected.")
		if preset:
			await self.execute_action("set_camera", {"preset": preset})
		if shading:
			await self.execute_action("set_shading", {"mode": shading})
		if preset or shading:
			await asyncio.sleep(0.25)

		req_id = uuid.uuid4().hex[:8]
		assert self.loop is not None
		fut: asyncio.Future[str] = self.loop.create_future()
		self._pending_captures[req_id] = fut
		await self.broadcast({"type": "capture_request", "reqId": req_id})
		try:
			data_url = await asyncio.wait_for(fut, timeout=8.0)
		finally:
			self._pending_captures.pop(req_id, None)

		_, b64 = data_url.split(",", 1)
		raw = base64.b64decode(b64)
		fname = f"viewport_{self.ui_state.get('selectedAsset') or 'scene'}_{preset or self.ui_state.get('cameraPreset')}_{int(time.time())}.png"
		out_path = self.ws_mgr.captures_dir / fname
		out_path.write_bytes(raw)
		return {"ok": True, "path": str(out_path), "bytes": len(raw)}


def create_app(data_dir: Path) -> Starlette:
	hub = DesktopHub(data_dir)

	@asynccontextmanager
	async def lifespan(_app: Starlette):
		hub.loop = asyncio.get_running_loop()
		yield

	async def index(_: Request) -> Response:
		html_path = Path(os.environ.get("ROBLOX_FORGE_APP_HTML", str(DEFAULT_HTML)))
		if not html_path.exists():
			return HTMLResponse("<h2>Run `npm run build` in web/ first.</h2>", status_code=500)
		return HTMLResponse(html_path.read_text(encoding="utf-8"))

	async def health(_: Request) -> JSONResponse:
		html_path = Path(os.environ.get("ROBLOX_FORGE_APP_HTML", str(DEFAULT_HTML)))
		return JSONResponse({
			"ok": True,
			"version": SERVER_VERSION,
			"pid": os.getpid(),
			"htmlMtime": int(html_path.stat().st_mtime) if html_path.exists() else 0,
			"clients": len(hub.clients),
			"workspace": str(hub.ws_mgr.workspace),
			"selectedAsset": hub.ui_state["selectedAsset"],
		})

	async def colab_status_route(req: Request) -> JSONResponse:
		force = req.query_params.get("force", "0") in ("1", "true", "yes")
		st = await asyncio.to_thread(hub.colab.get_status, force)
		return JSONResponse(st)

	async def get_state(_: Request) -> JSONResponse:
		return JSONResponse(hub.full_state())

	async def get_asset(req: Request) -> JSONResponse:
		try:
			return JSONResponse(hub.ws_mgr.get_asset_details(req.path_params["asset_id"]))
		except Exception as exc:
			return JSONResponse({"error": str(exc)}, status_code=404)

	async def get_model(req: Request) -> Response:
		asset_id = req.query_params.get("asset_id", "")
		rel_path = req.query_params.get("rel_path", "")
		try:
			target, converted = await asyncio.to_thread(hub.ws_mgr.resolve_glb_path, asset_id, rel_path)
			headers = {"X-Converted-From": converted} if converted else {}
			return FileResponse(str(target), media_type="model/gltf-binary", headers=headers)
		except Exception as exc:
			return JSONResponse({"error": str(exc)}, status_code=400)

	async def get_image(req: Request) -> JSONResponse:
		asset_id = req.query_params.get("asset_id", "")
		rel_path = req.query_params.get("rel_path", "")
		max_dim = int(req.query_params.get("max_dim", "1024"))
		try:
			data = await asyncio.to_thread(hub.ws_mgr.load_image_data_url, asset_id, rel_path, max_dim)
			return JSONResponse(data)
		except Exception as exc:
			return JSONResponse({"error": str(exc)}, status_code=404)

	async def get_job(req: Request) -> JSONResponse:
		try:
			return JSONResponse(hub.jobs.get_job(req.path_params["job_id"]))
		except Exception as exc:
			return JSONResponse({"error": str(exc)}, status_code=404)

	async def post_action(req: Request) -> JSONResponse:
		try:
			body = await req.json()
			action = str(body["action"])
			payload = body.get("payload") or {}
			res = await hub.execute_action(action, payload)
			return JSONResponse(res)
		except Exception as exc:
			return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

	async def upload_ref(req: Request) -> JSONResponse:
		try:
			form = await req.form()
			asset_name = str(form.get("assetName", "new_asset"))
			up = form["file"]
			raw = await up.read()  # type: ignore[union-attr]
			res = hub.ws_mgr.save_uploaded_ref(asset_name, getattr(up, "filename", "ref.png"), raw)
			await hub.broadcast({"type": "full_state", "state": hub.full_state()})
			return JSONResponse({"ok": True, **res})
		except Exception as exc:
			return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

	async def agy_models(_: Request) -> JSONResponse:
		models = await asyncio.to_thread(hub.agy.list_models)
		return JSONResponse({"models": models, "current": hub.agy.model})

	async def agy_send(req: Request) -> JSONResponse:
		body = await req.json()
		prompt = str(body.get("prompt", "")).strip()
		model = body.get("model")
		if not prompt:
			return JSONResponse({"error": "Empty prompt"}, status_code=400)
		ctx = {
			**hub.ui_state,
			"importFiles": [f["name"] for f in hub.ws_mgr.list_import_files()],
		}
		asyncio.create_task(hub.agy.send_prompt(prompt, str(hub.ws_mgr.workspace), ctx, model=model))
		return JSONResponse({"ok": True})

	async def agy_stop(_: Request) -> JSONResponse:
		await hub.agy.stop()
		return JSONResponse({"ok": True})

	async def agy_reset(_: Request) -> JSONResponse:
		state = await hub.agy.reset()
		return JSONResponse({"ok": True, "agy": state})

	async def ws_endpoint(ws: WebSocket) -> None:
		await ws.accept()
		hub.clients.add(ws)
		await ws.send_text(json.dumps({"type": "full_state", "state": hub.full_state()}))
		try:
			while True:
				raw = await ws.receive_text()
				msg = json.loads(raw)
				mtype = msg.get("type")
				if mtype == "capture_response":
					req_id = msg.get("reqId")
					fut = hub._pending_captures.get(req_id)
					if fut and not fut.done():
						fut.set_result(msg.get("dataUrl", ""))
				elif mtype == "mesh_stats":
					hub.ui_state["meshStats"] = msg.get("stats")
		except WebSocketDisconnect:
			pass
		finally:
			hub.clients.discard(ws)

	return Starlette(
		routes=[
			Route("/", index),
			Route("/api/health", health),
			Route("/api/colab/status", colab_status_route),
			Route("/api/state", get_state),
			Route("/api/asset/{asset_id:path}", get_asset),
			Route("/api/model", get_model),
			Route("/api/image", get_image),
			Route("/api/job/{job_id}", get_job),
			Route("/api/action", post_action, methods=["POST"]),
			Route("/api/upload-ref", upload_ref, methods=["POST"]),
			Route("/api/agy/models", agy_models),
			Route("/api/agy/send", agy_send, methods=["POST"]),
			Route("/api/agy/stop", agy_stop, methods=["POST"]),
			Route("/api/agy/reset", agy_reset, methods=["POST"]),
			WebSocketRoute("/ws", ws_endpoint),
		],
		lifespan=lifespan,
	)


def main() -> None:
	parser = argparse.ArgumentParser(description="Roblox Forge Desktop Server")
	parser.add_argument("--port", type=int, default=DEFAULT_PORT)
	parser.add_argument("--host", default="127.0.0.1")
	parser.add_argument("--data-dir", default=os.path.expanduser("~/.cache/roblox-forge"))
	args = parser.parse_args()
	app = create_app(Path(args.data_dir))
	uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
	main()
