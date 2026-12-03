#!/usr/bin/env python3
"""Verify that the engine, meshtools, and all kept non-Blender/non-Colab pipeline modules import cleanly.

Spec section 11.3:
  `uv sync` on a clean checkout must produce a `.venv` that can import the engine
  and every pipeline entry point. Add a CI or script check that imports each pipeline module.
"""
from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Modules that require Blender (`bpy`) or Colab CUDA (`torch` / `hy3dshape`) are
# syntax-checked via AST because those runtimes live outside `.venv`.
RUNTIME_EXTERNAL = {"bpy", "bmesh", "mathutils", "torch", "hy3dshape", "textureGenPipeline", "torchvision_fix"}

ENGINE_MODULES = [
	"engine",
	"engine.workspace",
	"engine.schemas",
	"engine.nodes",
	"engine.store",
	"engine.placeholders",
	"engine.colab",
	"engine.templates",
	"engine.executor",
	"engine.main",
	"engine.meshtools",
	"engine.meshtools.config",
	"engine.meshtools.schemas",
	"engine.meshtools.meshio",
	"engine.meshtools.engine",
	"engine.meshtools.services.repair",
	"engine.meshtools.services.auto_retopo",
	"engine.meshtools.services.auto_uv",
	"engine.meshtools.services.collision",
	"engine.meshtools.services.inspect",
	"engine.meshtools.services.segment",
	"engine.meshtools.services.shape_skeleton",
]


def _top_imports(py_path: Path) -> set[str]:
	tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
	out: set[str] = set()
	for node in ast.walk(tree):
		if isinstance(node, ast.Import):
			for alias in node.names:
				out.add(alias.name.split(".")[0])
		elif isinstance(node, ast.ImportFrom) and node.module:
			out.add(node.module.split(".")[0])
	return out


def main() -> int:
	failed: list[str] = []

	for mod in ENGINE_MODULES:
		try:
			importlib.import_module(mod)
			print(f"OK   import {mod}")
		except Exception as exc:
			print(f"FAIL import {mod}: {exc}")
			failed.append(f"{mod}: {exc}")

	for py_path in sorted((ROOT / "pipeline").rglob("*.py")):
		rel = py_path.relative_to(ROOT)
		try:
			imports = _top_imports(py_path)
		except SyntaxError as exc:
			print(f"FAIL syntax {rel}: {exc}")
			failed.append(f"{rel}: {exc}")
			continue

		ext = imports & RUNTIME_EXTERNAL
		if ext:
			print(f"OK   ast-ok {rel} (external runtime: {', '.join(sorted(ext))})")
			continue

		# Check all third-party/stdlib imports are importable without running top-level CLI scripts
		missing = []
		for name in sorted(imports):
			if name in ("unirig_r15",):
				continue
			try:
				importlib.import_module(name)
			except Exception as exc:
				missing.append(f"{name} ({exc})")
		if missing:
			print(f"FAIL deps   {rel}: {', '.join(missing)}")
			failed.append(f"{rel}: {', '.join(missing)}")
		else:
			print(f"OK   deps   {rel}")

	if failed:
		print(f"\n{len(failed)} check(s) failed.")
		return 1
	print("\nAll engine, meshtools, and pipeline checks passed.")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
