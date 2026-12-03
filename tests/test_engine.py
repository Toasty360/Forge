"""End-to-end tests for the Forge v2 FastAPI engine, DAG executor, store, and templates."""
from __future__ import annotations

import io
import time
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from engine.main import create_app


def _make_png_bytes() -> bytes:
	im = Image.new("RGBA", (32, 32), (255, 107, 53, 255))
	buf = io.BytesIO()
	im.save(buf, "PNG")
	return buf.getvalue()


def test_health_nodes_templates(tmp_path: Path):
	client = TestClient(create_app(projects_dir=tmp_path))

	r = client.get("/health")
	assert r.status_code == 200
	data = r.json()
	assert data["status"] == "ok"
	assert data["pipeline_present"] is True

	nodes = client.get("/nodes").json()
	types = {n["type"] for n in nodes}
	expected = {
		"text_prompt", "image_upload", "model_upload",
		"text_to_image", "edit_image", "multi_view", "character_sheet",
		"re_angle", "cutout", "props_extraction", "prop_variations",
		"image_to_3d", "texture_paint", "retopology", "stylize_model",
		"auto_uv_bake", "repair",
		"rig", "animate", "export_model", "export_roblox", "note",
	}
	assert expected.issubset(types)

	# Rig defaults to SkinTokens on Colab with Fold to R15 off
	rig = next(n for n in nodes if n["type"] == "rig")
	assert rig["default_properties"]["method"] == "skintokens"
	assert rig["default_properties"]["fold_r15"] is False

	templates = client.get("/templates").json()
	assert {t["id"] for t in templates} == {"monster_fast", "monster_hq", "prop", "wings_parts", "import_rig"}


def test_project_autosave_rename_and_assets(tmp_path: Path):
	client = TestClient(create_app(projects_dir=tmp_path))

	created = client.post("/projects", json={"name": "Night Stalker", "template_id": "monster_fast"}).json()
	pid = created["project_id"]

	canvas = client.get(f"/projects/{pid}").json()
	assert canvas["project"]["name"] == "Night Stalker"
	assert len(canvas["nodes"]) == 9
	assert len(canvas["edges"]) == 8

	# Mutate position, title, comment, group, library and autosave
	canvas["nodes"][0]["position"] = {"x": 123, "y": 456}
	canvas["nodes"][0]["comment"] = "check silhouette"
	canvas["groups"] = [{"id": "g1", "title": "2D Prep", "node_ids": ["n1", "n2"], "collapsed": False}]
	canvas["library"] = [{"handle": "embermaw", "kind": "character", "description": "lava beast", "reference_asset_ids": []}]
	saved = client.put(f"/projects/{pid}/canvas", json=canvas)
	assert saved.status_code == 200
	assert "saved_at" in saved.json()

	# Reload and verify round-trip
	reloaded = client.get(f"/projects/{pid}").json()
	assert reloaded["nodes"][0]["position"] == {"x": 123.0, "y": 456.0}
	assert reloaded["nodes"][0]["comment"] == "check silhouette"
	assert reloaded["groups"][0]["title"] == "2D Prep"
	assert reloaded["library"][0]["handle"] == "embermaw"

	# Rename project -> renames folder on disk
	patched = client.patch(f"/projects/{pid}", json={"name": "Embermaw V2"}).json()
	assert patched["project"]["name"] == "Embermaw V2"
	assert (tmp_path / "embermaw-v2" / "canvas.json").is_file()

	# Import PNG asset + download file and thumb
	up = client.post(
		f"/projects/{pid}/assets/import",
		files={"file": ("ref.png", _make_png_bytes(), "image/png")},
		data={"node_id": "n1"},
	)
	assert up.status_code == 200
	rec = up.json()
	assert rec["kind"] == "image"
	assert client.get(f"/assets/{rec['asset_id']}/file").status_code == 200
	assert client.get(f"/assets/{rec['asset_id']}/thumb").status_code == 200


def test_dag_cycle_rejected_with_422(tmp_path: Path):
	client = TestClient(create_app(projects_dir=tmp_path))
	pid = client.post("/projects", json={"name": "Cycle Test"}).json()["project_id"]

	r = client.post("/jobs/run-batch", json={
		"project_id": pid,
		"items": [
			{"project_id": pid, "node_id": "a", "node_type": "repair"},
			{"project_id": pid, "node_id": "b", "node_type": "retopology"},
		],
		"edges": [
			{"source": "a", "source_port": "model", "target": "b", "target_port": "model"},
			{"source": "b", "source_port": "model", "target": "a", "target_port": "model"},
		],
	})
	assert r.status_code == 422
	body = r.json()
	assert "cycle" in body
	assert set(body["cycle"]) >= {"a", "b"}


def test_single_and_batch_execution_skip_done(tmp_path: Path, monkeypatch):
	monkeypatch.setenv("FORGE_STUB_MODE", "1")
	with TestClient(create_app(projects_dir=tmp_path)) as client:
		pid = client.post("/projects", json={"name": "Batch Test"}).json()["project_id"]

		# Run Text to Image -> Cutout -> Image to 3D in a batch
		r = client.post("/jobs/run-batch", json={
			"project_id": pid,
			"items": [
				{
					"project_id": pid,
					"node_id": "n2",
					"node_type": "text_to_image",
					"text_inputs": {"prompt": "horned shadow creature"},
					"state": "idle",
				},
				{
					"project_id": pid,
					"node_id": "n3",
					"node_type": "cutout",
					"state": "idle",
				},
				{
					"project_id": pid,
					"node_id": "n4",
					"node_type": "image_to_3d",
					"properties": {"executor": "mac", "quality": "standard"},
					"state": "idle",
				},
			],
			"edges": [
				{"source": "n2", "source_port": "image", "target": "n3", "target_port": "image"},
				{"source": "n3", "source_port": "image", "target": "n4", "target_port": "image"},
			],
		})
		assert r.status_code == 200, r.text
		batch = r.json()
		assert len(batch["job_ids"]) == 3

		# Wait for the 3 stub jobs to finish
		deadline = time.time() + 10.0
		last_id = batch["job_ids"][-1]
		detail = None
		while time.time() < deadline:
			detail = client.get(f"/jobs/{last_id}").json()
			if detail["state"] in ("done", "error", "cancelled"):
				break
			time.sleep(0.05)

		assert detail is not None
		assert detail["state"] == "done", detail
		assert detail["asset_id"]
		assert len(detail["log_tail"]) > 0
		assert Path(detail["log_path"]).is_file()

		# Verify GLB output is downloadable
		glb = client.get(f"/assets/{detail['asset_id']}/file")
		assert glb.status_code == 200
		assert glb.content[:4] == b"glTF"

		# Now run batch again where n2 is done (not stale) and n3 is stale -> n2 skipped, n3 runs
		n2_asset = client.get(f"/jobs/{batch['job_ids'][0]}").json()["asset_id"]
		r2 = client.post("/jobs/run-batch", json={
			"project_id": pid,
			"items": [
				{
					"project_id": pid,
					"node_id": "n2",
					"node_type": "text_to_image",
					"text_inputs": {"prompt": "horned shadow creature"},
					"state": "done",
				},
				{
					"project_id": pid,
					"node_id": "n3",
					"node_type": "cutout",
					"inputs": {"image": n2_asset},
					"state": "stale",
				},
			],
			"edges": [
				{"source": "n2", "source_port": "image", "target": "n3", "target_port": "image"},
			],
		})
		assert r2.status_code == 200
		b2 = r2.json()
		assert b2["skipped_node_ids"] == ["n2"]
		assert len(b2["job_ids"]) == 1


def test_job_cancellation(tmp_path: Path, monkeypatch):
	monkeypatch.setenv("FORGE_STUB_MODE", "1")
	with TestClient(create_app(projects_dir=tmp_path)) as client:
		pid = client.post("/projects", json={"name": "Cancel Test"}).json()["project_id"]
		r = client.post("/jobs/run-node", json={
			"project_id": pid,
			"node_id": "n2",
			"node_type": "text_to_image",
			"text_inputs": {"prompt": "forest spirit"},
		})
		assert r.status_code == 200
		jid = r.json()["job_id"]
		c = client.post(f"/jobs/{jid}/cancel")
		assert c.status_code == 200

		deadline = time.time() + 5.0
		detail = None
		while time.time() < deadline:
			detail = client.get(f"/jobs/{jid}").json()
			if detail["state"] in ("done", "error", "cancelled"):
				break
			time.sleep(0.05)
		assert detail is not None
		assert detail["state"] == "cancelled"


def test_colab_status_never_fabricates_units(tmp_path: Path):
	client = TestClient(create_app(projects_dir=tmp_path))
	st = client.get("/colab/status").json()
	assert st["balance"] == "balance not readable, track in Colab"
	assert st["runtime"] == "L4"


def _wait_job(client: TestClient, job_id: str, timeout: float = 45.0) -> dict:
	deadline = time.time() + timeout
	detail = {}
	while time.time() < deadline:
		detail = client.get(f"/jobs/{job_id}").json()
		if detail["state"] in ("done", "error", "cancelled"):
			return detail
		time.sleep(0.1)
	return detail


def test_real_mac_meshtools_rig_crawler_and_exports(tmp_path: Path, monkeypatch):
	"""Phase 2 & 3 real handler verification (no stub mode):
	- Real engine/meshtools repair on a tailed quadruped/creature GLB
	- Real curve_skeleton Rig without humanoid assertion (fold_r15 off vs on)
	- Crawler bypass directly to Animate (segment_mesh path)
	- Export Model (GLB -> exports/) and Export Roblox (FBX + RBXMX -> assets-import/)
	"""
	monkeypatch.delenv("FORGE_STUB_MODE", raising=False)
	import trimesh

	# Build a tailed creature mesh GLB
	body = trimesh.creation.icosphere(subdivisions=2, radius=0.5)
	tail = trimesh.creation.cone(radius=0.12, height=1.2, sections=10)
	tail.apply_translation([0.0, 0.0, -0.8])
	creature = trimesh.util.concatenate([body, tail])
	glb_bytes = creature.export(file_type="glb")

	with TestClient(create_app(projects_dir=tmp_path)) as client:
		pid = client.post("/projects", json={"name": "Real Pipeline Test"}).json()["project_id"]
		up = client.post(
			f"/projects/{pid}/assets/import",
			files={"file": ("tailed_crawler.glb", glb_bytes, "model/gltf-binary")},
			data={"node_id": "n1"},
		)
		assert up.status_code == 200
		mesh_aid = up.json()["asset_id"]

		# 1. Real Repair (engine/meshtools)
		r_rep = client.post("/jobs/run-node", json={
			"project_id": pid,
			"node_id": "n2",
			"node_type": "repair",
			"inputs": {"model": mesh_aid},
			"properties": {"fix_non_manifold": True, "fill_holes": True, "remove_loose": True, "flatten_base": True},
		})
		assert r_rep.status_code == 200
		rep_detail = _wait_job(client, r_rep.json()["job_id"])
		assert rep_detail["state"] == "done", rep_detail
		repaired_aid = rep_detail["asset_id"]

		# 2. Real Curve Skeleton Rig (fold_r15 = False -> full skeleton only, no humanoid assertion)
		r_rig = client.post("/jobs/run-node", json={
			"project_id": pid,
			"node_id": "n3",
			"node_type": "rig",
			"inputs": {"model": repaired_aid},
			"properties": {"method": "curve_skeleton", "fold_r15": False},
		})
		assert r_rig.status_code == 200
		rig_detail = _wait_job(client, r_rig.json()["job_id"])
		assert rig_detail["state"] == "done", rig_detail
		rigged_aid = rig_detail["asset_id"]

		# Skeleton endpoint works for manual joint editor
		skel = client.get(f"/assets/{rigged_aid}/skeleton")
		assert skel.status_code == 200
		assert "joints" in skel.json()

		# 3. Crawler bypass directly to Animate (unrigged mesh -> segment_mesh)
		r_anim = client.post("/jobs/run-node", json={
			"project_id": pid,
			"node_id": "n4",
			"node_type": "animate",
			"inputs": {"rigged": repaired_aid},
			"properties": {"clip_source": "library", "clip": "idle", "loop": True},
		})
		assert r_anim.status_code == 200
		anim_detail = _wait_job(client, r_anim.json()["job_id"])
		assert anim_detail["state"] == "done", anim_detail

		# 4. Export Model (GLB -> exports/)
		r_exp = client.post("/jobs/run-node", json={
			"project_id": pid,
			"node_id": "n5",
			"node_type": "export_model",
			"inputs": {"model": rigged_aid},
			"properties": {"format": "glb", "output_folder": "exports"},
		})
		assert r_exp.status_code == 200
		exp_detail = _wait_job(client, r_exp.json()["job_id"])
		assert exp_detail["state"] == "done", exp_detail
		assert list((tmp_path / "real-pipeline-test" / "exports").glob("*.glb"))

		# 5. Export Roblox (FBX + RBXMX -> assets-import/)
		r_rbx = client.post("/jobs/run-node", json={
			"project_id": pid,
			"node_id": "n6",
			"node_type": "export_roblox",
			"inputs": {"model": rigged_aid},
			"properties": {"scale": 1.0, "r15_folded": False, "include_animations": True},
		})
		assert r_rbx.status_code == 200
		rbx_detail = _wait_job(client, r_rbx.json()["job_id"])
		assert rbx_detail["state"] == "done", rbx_detail
		imp_dir = tmp_path / "real-pipeline-test" / "assets-import"
		assert list(imp_dir.glob("*.fbx"))
		assert list(imp_dir.glob("*.rbxmx"))
