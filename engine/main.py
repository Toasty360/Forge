"""FastAPI sidecar entry point (spec section 10).

Listens on 127.0.0.1 only (never 0.0.0.0). Default development port is 47822.
"""
from __future__ import annotations

import argparse
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from . import __version__
from .colab import ColabManager
from .executor import CycleError, EventHub, Executor, ValidationError
from .nodes import registry_payload
from .schemas import (
	AssetRecord,
	Canvas,
	ColabStatus,
	JobDetail,
	JobRecord,
	ProjectCreate,
	ProjectPatch,
	ProjectSummary,
	RunBatchRequest,
	RunBatchResponse,
	RunItem,
	RunNodeResponse,
	SavedResponse,
	Settings,
)
from .store import Store, StoreError
from .templates import get_template_graph, list_templates
from .workspace import DEFAULT_PROJECTS_DIR, pipeline_present


def create_app(projects_dir: Path | None = None) -> FastAPI:
	store = Store(projects_dir or DEFAULT_PROJECTS_DIR)
	colab = ColabManager()
	hub = EventHub()
	executor = Executor(store, colab, hub)

	@asynccontextmanager
	async def lifespan(_app: FastAPI):
		yield

	app = FastAPI(title="Forge v2 Engine", version=__version__, lifespan=lifespan)
	app.state.store = store
	app.state.colab = colab
	app.state.executor = executor

	app.add_middleware(
		CORSMiddleware,
		allow_origins=[
			"http://localhost:5173",
			"http://127.0.0.1:5173",
			"http://localhost:1420",
			"http://127.0.0.1:1420",
			"tauri://localhost",
			"https://tauri.localhost",
		],
		allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
		allow_credentials=True,
		allow_methods=["*"],
		allow_headers=["*"],
	)

	@app.exception_handler(StoreError)
	async def _store_error(_req: Request, exc: StoreError) -> JSONResponse:
		return JSONResponse({"detail": str(exc)}, status_code=exc.status)

	@app.exception_handler(CycleError)
	async def _cycle_error(_req: Request, exc: CycleError) -> JSONResponse:
		return JSONResponse({"detail": str(exc), "cycle": exc.cycle}, status_code=422)

	@app.exception_handler(ValidationError)
	async def _validation_error(_req: Request, exc: ValidationError) -> JSONResponse:
		return JSONResponse({"detail": str(exc), "errors": exc.errors}, status_code=422)

	# ------------------------------------------------------------------ health & catalogue

	@app.get("/health")
	async def health() -> dict[str, Any]:
		return {
			"status": "ok",
			"version": __version__,
			"pipeline_present": pipeline_present(),
		}

	@app.get("/nodes")
	async def nodes() -> list[dict[str, Any]]:
		return registry_payload()

	@app.get("/templates")
	async def templates() -> list[dict[str, Any]]:
		return list_templates()

	# ------------------------------------------------------------------ projects

	@app.get("/projects", response_model=list[ProjectSummary])
	async def list_projects() -> list[ProjectSummary]:
		return store.list_projects()

	@app.post("/projects")
	async def create_project(body: ProjectCreate) -> dict[str, Any]:
		tpl = None
		if body.template_id:
			try:
				tpl = get_template_graph(body.template_id)
			except KeyError as e:
				raise HTTPException(status_code=404, detail=str(e)) from e
		pid, folder = store.create_project(body.name, body.default_executor, tpl)
		return {"project_id": pid, "path": str(folder)}

	@app.get("/projects/{project_id}", response_model=Canvas)
	async def load_project(project_id: str) -> Canvas:
		return store.load_canvas(project_id)

	@app.patch("/projects/{project_id}", response_model=Canvas)
	async def patch_project(project_id: str, body: ProjectPatch) -> Canvas:
		return store.patch_project(project_id, name=body.name, default_executor=body.default_executor)

	@app.delete("/projects/{project_id}")
	async def delete_project(project_id: str) -> dict[str, str]:
		store.delete_project(project_id)
		return {"status": "deleted"}

	@app.put("/projects/{project_id}/canvas", response_model=SavedResponse)
	async def save_canvas(project_id: str, canvas: Canvas) -> SavedResponse:
		saved_at = store.save_canvas(project_id, canvas)
		return SavedResponse(saved_at=saved_at)

	# ------------------------------------------------------------------ assets

	@app.get("/projects/{project_id}/assets", response_model=list[AssetRecord])
	async def list_assets(project_id: str) -> list[AssetRecord]:
		return store.list_assets(project_id)

	@app.post("/projects/{project_id}/assets/import", response_model=AssetRecord)
	async def import_asset(
		project_id: str,
		file: UploadFile = File(...),
		node_id: str | None = Form(default=None),
		library_handle: str | None = Form(default=None),
	) -> AssetRecord:
		data = await file.read()
		return store.import_file(
			project_id,
			file.filename or "upload.bin",
			data,
			node_id=node_id,
			library_handle=library_handle,
		)

	@app.get("/assets/{asset_id}/file")
	async def get_asset_file(
		asset_id: str,
		item: int | None = Query(default=None),
		variant: str | None = Query(default=None),
	) -> FileResponse:
		path = store.asset_file(asset_id, item=item, variant=variant)
		return FileResponse(path, filename=path.name)

	@app.get("/assets/{asset_id}/thumb")
	async def get_asset_thumb(asset_id: str) -> FileResponse:
		path = store.thumb_file(asset_id)
		return FileResponse(path, media_type="image/png")

	@app.put("/assets/{asset_id}/thumb", response_model=AssetRecord)
	async def upload_asset_thumb(asset_id: str, request: Request) -> AssetRecord:
		data = await request.body()
		if not data:
			raise HTTPException(status_code=400, detail="empty thumbnail payload")
		return store.set_thumb(asset_id, data)

	@app.delete("/assets/{asset_id}")
	async def delete_asset(asset_id: str) -> dict[str, str]:
		store.delete_asset(asset_id)
		return {"status": "deleted", "asset_id": asset_id}

	@app.get("/assets/{asset_id}/skeleton")
	async def get_asset_skeleton(asset_id: str) -> dict[str, Any]:
		import asyncio
		import json as _json
		from .meshtools.engine import extract_shape_skeleton_to_joints

		rec = store.get_asset(asset_id)
		jp = rec.meta.get("joints_path")
		if jp:
			full = store.resolve(rec.project_id, jp)
			if full.is_file():
				return _json.loads(full.read_text(encoding="utf-8"))
		mesh_path = store.asset_file(asset_id)
		data = await asyncio.to_thread(extract_shape_skeleton_to_joints, mesh_path, 48)
		return data

	@app.post("/assets/{asset_id}/reskin", response_model=AssetRecord)
	async def reskin_asset(asset_id: str, body: dict[str, Any]) -> AssetRecord:
		import asyncio
		import json as _json
		import shutil
		import subprocess
		from .store import AssetDraft
		from .workspace import BLENDER_BIN, PIPELINE_ROOT, tool_available

		rec = store.get_asset(asset_id)
		src_mesh = Path(rec.meta["source_mesh"]) if rec.meta.get("source_mesh") and Path(rec.meta["source_mesh"]).is_file() else store.asset_file(asset_id)
		new_id, adir = store.reserve_asset(rec.project_id)
		joints_path = adir / "joints.json"
		joints_path.write_text(_json.dumps(body, indent=2), encoding="utf-8")
		out_glb = adir / "reskinned.glb"

		if tool_available(BLENDER_BIN):
			def _run_rig() -> None:
				p = subprocess.run(
					[BLENDER_BIN, "-b", "-P", str(PIPELINE_ROOT / "gen3d" / "rig.py"), "--", str(src_mesh), str(joints_path), str(out_glb), "--weights", "heat"],
					stdout=subprocess.PIPE,
					stderr=subprocess.STDOUT,
					text=True,
					timeout=180,
				)
				if p.returncode != 0 or not out_glb.is_file():
					shutil.copyfile(src_mesh, out_glb)
			await asyncio.to_thread(_run_rig)
		else:
			shutil.copyfile(src_mesh, out_glb)

		draft = AssetDraft(
			kind="rigged_mesh",
			primary="reskinned.glb",
			name="reskinned.glb",
			meta={
				"format": "glb",
				"method": "manual_joint_edit",
				"bones": list((body.get("joints") or {}).keys()),
				"joints_path": f"assets/{new_id}/joints.json",
				"source_mesh": str(src_mesh),
			},
		)
		return store.commit_asset(rec.project_id, new_id, draft, rec.produced_by_node)

	@app.post("/system/reveal")
	async def reveal_in_finder(body: dict[str, str]) -> dict[str, str]:
		import subprocess
		import sys

		raw = body.get("path", "")
		if not raw:
			raise HTTPException(status_code=400, detail="missing path")
		target = Path(raw).resolve()
		if store.root != target and store.root not in target.parents:
			raise HTTPException(status_code=403, detail="path outside projects folder")
		if not target.exists():
			raise HTTPException(status_code=404, detail="file not found")
		if sys.platform == "darwin":
			subprocess.Popen(["open", "-R", str(target)])
		return {"status": "revealed", "path": str(target)}

	# ------------------------------------------------------------------ jobs

	@app.post("/jobs/run-node", response_model=RunNodeResponse)
	async def run_node(item: RunItem) -> RunNodeResponse:
		job_id = await executor.run_node(item)
		return RunNodeResponse(job_id=job_id)

	@app.post("/jobs/run-batch", response_model=RunBatchResponse)
	async def run_batch(req: RunBatchRequest) -> RunBatchResponse:
		batch_id, job_ids, skipped = await executor.run_batch(req)
		return RunBatchResponse(batch_id=batch_id, job_ids=job_ids, skipped_node_ids=skipped)

	@app.post("/jobs/{job_id}/cancel")
	async def cancel_job(job_id: str) -> dict[str, str]:
		status = await executor.cancel_job(job_id)
		return {"status": status}

	@app.get("/jobs", response_model=list[JobRecord])
	async def list_jobs(project_id: str | None = Query(default=None)) -> list[JobRecord]:
		return executor.list_jobs(project_id=project_id)

	@app.get("/jobs/{job_id}", response_model=JobDetail)
	async def get_job(job_id: str) -> JobDetail:
		return executor.get_job_detail(job_id)

	@app.websocket("/ws/jobs")
	async def ws_jobs(ws: WebSocket) -> None:
		await hub.connect(ws)
		try:
			while True:
				await ws.receive_text()
		except WebSocketDisconnect:
			await hub.disconnect(ws)
		except Exception:
			await hub.disconnect(ws)

	# ------------------------------------------------------------------ colab & settings

	@app.get("/colab/status", response_model=ColabStatus)
	async def colab_status() -> ColabStatus:
		return colab.status()

	@app.post("/colab/connect")
	async def colab_connect(runtime: str = Query(default="L4")) -> dict[str, Any]:
		st = colab.connect(runtime=runtime)
		return {"status": "connected" if st.connected else "not_installed", **st.model_dump(mode="json")}

	@app.post("/colab/disconnect")
	async def colab_disconnect() -> dict[str, Any]:
		st = colab.disconnect()
		return {"status": "disconnected", **st.model_dump(mode="json")}

	@app.get("/settings", response_model=Settings)
	async def get_settings() -> Settings:
		return store.load_settings()

	@app.put("/settings", response_model=Settings)
	async def put_settings(settings: Settings) -> Settings:
		return store.save_settings(settings)

	return app


app = create_app()


def main() -> None:
	ap = argparse.ArgumentParser(description="Forge v2 local FastAPI sidecar")
	ap.add_argument("--port", type=int, default=int(os.environ.get("FORGE_PORT", "47822")))
	ap.add_argument("--projects-dir", type=Path, default=DEFAULT_PROJECTS_DIR)
	args = ap.parse_args()
	application = create_app(projects_dir=args.projects_dir)
	# Strictly 127.0.0.1 only (spec section 10.1)
	uvicorn.run(application, host="127.0.0.1", port=args.port, log_level="info")


if __name__ == "__main__":
	main()
