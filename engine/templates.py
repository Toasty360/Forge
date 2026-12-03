"""Starter graph templates (spec sections 6 & 8).

Templates are ordinary canvas JSON graphs with preset properties. Loading one
creates real, editable nodes and edges — never a locked pipeline.
"""
from __future__ import annotations

from typing import Any

from .nodes import get_spec


def _node(
	node_id: str,
	node_type: str,
	x: float,
	y: float,
	*,
	title: str | None = None,
	properties: dict[str, Any] | None = None,
) -> dict[str, Any]:
	spec = get_spec(node_type)
	merged = {**spec.defaults(), **(properties or {})}
	return {
		"id": node_id,
		"type": node_type,
		"title": title or spec.title,
		"position": {"x": x, "y": y},
		"properties": merged,
		"state": "idle",
		"history": [],
		"selected_history": -1,
		"comment": None,
		"group_id": None,
	}


def _edge(src: str, src_port: str, dst: str, dst_port: str) -> dict[str, str]:
	return {
		"id": f"e_{src}_{src_port}__{dst}_{dst_port}",
		"source": src,
		"source_port": src_port,
		"target": dst,
		"target_port": dst_port,
	}


def _monster_fast() -> dict[str, Any]:
	"""Spec 8.1: Monster Fast (Mac)."""
	dx = 340
	nodes = [
		_node("n1", "text_prompt", 0, 120, properties={"text": "Shadow hound monster, stylized dark fantasy, clean silhouette"}),
		_node("n2", "text_to_image", dx * 1, 120),
		_node("n3", "character_sheet", dx * 2, 120, properties={"pose": "a_pose", "executor": "mac"}),
		_node("n4", "cutout", dx * 3, 120, properties={"set_item": 0}),
		_node("n5", "image_to_3d", dx * 4, 120, properties={"executor": "mac", "quality": "standard"}),
		_node("n6", "texture_paint", dx * 5, 120, properties={"executor": "mac", "quality": "standard"}),
		_node("n7", "retopology", dx * 6, 120, properties={"target_faces": 10000}),
		_node("n8", "rig", dx * 7, 120, properties={"method": "skintokens", "fold_r15": False}),
		_node("n9", "export_roblox", dx * 8, 120),
	]
	edges = [
		_edge("n1", "text", "n2", "prompt"),
		_edge("n2", "image", "n3", "image"),
		_edge("n3", "views", "n4", "image"),
		_edge("n4", "image", "n5", "image"),
		_edge("n5", "model", "n6", "model"),
		_edge("n6", "model", "n7", "model"),
		_edge("n7", "model", "n8", "model"),
		_edge("n8", "rigged", "n9", "model"),
	]
	return {"nodes": nodes, "edges": edges, "groups": []}


def _monster_hq() -> dict[str, Any]:
	"""Spec 8.2: Monster HQ (Colab L4)."""
	dx = 340
	nodes = [
		_node("n1", "text_prompt", 0, 120, properties={"text": "Ancient shrine guardian beast with antlers and long tail"}),
		_node("n2", "text_to_image", dx * 1, 120),
		_node("n3", "character_sheet", dx * 2, 120, properties={"pose": "a_pose", "executor": "colab"}),
		_node("n4", "multi_view", dx * 3, 120, properties={"executor": "colab"}),
		_node("n5", "image_to_3d", dx * 4, 120, properties={"executor": "colab", "quality": "hq", "face_limit": 0}),
		_node("n6", "texture_paint", dx * 5, 120, properties={"executor": "colab", "quality": "hq", "pbr": True}),
		_node("n7", "auto_uv_bake", dx * 6, 120, properties={"texture_size": 2048}),
		_node("n8", "repair", dx * 7, 120),
		_node("n9", "rig", dx * 8, 120, properties={"method": "skintokens", "fold_r15": False}),
		_node("n10", "animate", dx * 9, 120, properties={"clip_source": "library", "clip": "idle", "loop": True}),
		_node("n11", "export_roblox", dx * 10, 120),
	]
	edges = [
		_edge("n1", "text", "n2", "prompt"),
		_edge("n2", "image", "n3", "image"),
		_edge("n3", "views", "n4", "image"),
		_edge("n4", "views", "n5", "image"),
		_edge("n5", "model", "n6", "model"),
		_edge("n6", "model", "n7", "model"),
		_edge("n7", "model", "n8", "model"),
		_edge("n8", "model", "n9", "model"),
		_edge("n9", "rigged", "n10", "rigged"),
		_edge("n10", "animated", "n11", "model"),
	]
	return {"nodes": nodes, "edges": edges, "groups": []}


def _prop() -> dict[str, Any]:
	"""Spec 8.3: Prop."""
	dx = 340
	nodes = [
		_node("n1", "image_upload", 0, 120),
		_node("n2", "cutout", dx * 1, 120),
		_node("n3", "image_to_3d", dx * 2, 120, properties={"executor": "mac", "quality": "standard"}),
		_node("n4", "texture_paint", dx * 3, 120, properties={"executor": "mac", "quality": "standard"}),
		_node("n5", "retopology", dx * 4, 120, properties={"target_faces": 5000}),
		_node("n6", "export_model", dx * 5, 20, properties={"format": "glb"}),
		_node("n7", "export_roblox", dx * 5, 260, properties={"static_prop": True, "include_animations": False}),
	]
	edges = [
		_edge("n1", "image", "n2", "image"),
		_edge("n2", "image", "n3", "image"),
		_edge("n3", "model", "n4", "model"),
		_edge("n4", "model", "n5", "model"),
		_edge("n5", "model", "n6", "model"),
		_edge("n5", "model", "n7", "model"),
	]
	return {"nodes": nodes, "edges": edges, "groups": []}


def _wings_parts() -> dict[str, Any]:
	"""Spec 8.4: Wings / Parts."""
	dx = 340
	nodes = [
		_node("n1", "image_upload", 0, 160),
		_node("n2", "props_extraction", dx * 1, 160, properties={"mode": "mark", "parts": ["left_wing", "right_wing"]}),
		_node("n3", "image_to_3d", dx * 2, 40, title="Part 1 — Image to 3D", properties={"executor": "mac", "quality": "standard", "set_item": 0}),
		_node("n4", "texture_paint", dx * 3, 40, title="Part 1 — Texture / Paint", properties={"executor": "mac", "quality": "standard"}),
		_node("n5", "rig", dx * 4, 40, title="Part 1 — Rig", properties={"method": "skintokens"}),
		_node("n6", "image_to_3d", dx * 2, 300, title="Part 2 — Image to 3D", properties={"executor": "mac", "quality": "standard", "set_item": 1}),
		_node("n7", "texture_paint", dx * 3, 300, title="Part 2 — Texture / Paint", properties={"executor": "mac", "quality": "standard"}),
		_node("n8", "rig", dx * 4, 300, title="Part 2 — Rig", properties={"method": "skintokens"}),
		_node("n9", "note", dx * 5, 40, title="Assembly Note", properties={"text": "Assemble parts in Blender, then Export Roblox", "tint": "yellow"}),
		_node("n10", "export_roblox", dx * 5, 240),
	]
	edges = [
		_edge("n1", "image", "n2", "image"),
		_edge("n2", "parts", "n3", "image"),
		_edge("n3", "model", "n4", "model"),
		_edge("n4", "model", "n5", "model"),
		_edge("n2", "parts", "n6", "image"),
		_edge("n6", "model", "n7", "model"),
		_edge("n7", "model", "n8", "model"),
		_edge("n5", "rigged", "n10", "model"),
	]
	return {"nodes": nodes, "edges": edges, "groups": []}


def _import_rig() -> dict[str, Any]:
	"""Spec 8.5: Import & Rig Existing."""
	dx = 340
	nodes = [
		_node("n1", "model_upload", 0, 140),
		_node("n2", "repair", dx * 1, 140),
		_node("n3", "retopology", dx * 2, 340, title="Retopology (optional)"),
		_node("n4", "note", dx * 2, 540, title="Optional Retopo", properties={"text": "Wire Retopology between Repair and Rig if the uploaded mesh is too dense.", "tint": "yellow"}),
		_node("n5", "rig", dx * 2, 140, properties={"method": "skintokens", "fold_r15": False}),
		_node("n6", "animate", dx * 3, 140, properties={"clip_source": "library", "clip": "idle", "loop": True}),
		_node("n7", "export_roblox", dx * 4, 140),
		_node("n8", "export_model", dx * 4, 340, title="Export Model (plain copy)"),
	]
	edges = [
		_edge("n1", "model", "n2", "model"),
		_edge("n2", "model", "n5", "model"),
		_edge("n5", "rigged", "n6", "rigged"),
		_edge("n6", "animated", "n7", "model"),
	]
	return {"nodes": nodes, "edges": edges, "groups": []}


TEMPLATES: list[dict[str, Any]] = [
	{
		"id": "monster_fast",
		"name": "Monster Fast",
		"description": "Quickest end-to-end monster on local Mac (~45s shape), using Colab only for SkinTokens rigging.",
		"default_executor": "mac",
		"outcomes": ["to_3d", "characters_props"],
		"builder": _monster_fast,
	},
	{
		"id": "monster_hq",
		"name": "Monster HQ",
		"description": "Best quality on Colab L4 (~3m shape + ~10m HQ paint). Batch 10–20 monsters in one warm Colab session.",
		"default_executor": "colab",
		"outcomes": ["to_3d", "characters_props"],
		"builder": _monster_hq,
	},
	{
		"id": "prop",
		"name": "Prop",
		"description": "Static props with no rigging: cutout, 3D, paint, retopology, and GLB + Roblox export.",
		"default_executor": "mac",
		"outcomes": ["to_3d"],
		"builder": _prop,
	},
	{
		"id": "wings_parts",
		"name": "Wings / Parts",
		"description": "Part-level generation and rigging for wings, tails, and extra limbs assembled in Blender.",
		"default_executor": "mac",
		"outcomes": ["characters_props"],
		"builder": _wings_parts,
	},
	{
		"id": "import_rig",
		"name": "Import & Rig Existing",
		"description": "Start from an existing GLB/FBX/OBJ: repair, SkinTokens rig, animate, and export to Roblox.",
		"default_executor": "colab",
		"outcomes": ["existing_model"],
		"builder": _import_rig,
	},
]

_BY_ID = {t["id"]: t for t in TEMPLATES}


def list_templates() -> list[dict[str, Any]]:
	out = []
	for t in TEMPLATES:
		graph = t["builder"]()
		out.append({
			"id": t["id"],
			"name": t["name"],
			"description": t["description"],
			"default_executor": t["default_executor"],
			"outcomes": t["outcomes"],
			"node_count": len(graph["nodes"]),
			"preview_nodes": [n["title"] for n in graph["nodes"][:6]],
			"graph": graph,
		})
	return out


def get_template_graph(template_id: str) -> dict[str, Any]:
	t = _BY_ID.get(template_id)
	if not t:
		raise KeyError(f"unknown template: {template_id}")
	return t["builder"]()
