"""Repo paths and external tool locations for the engine.

``engine/meshtools`` (copied verbatim from the old ``server/meshtools``) imports
``BLENDER_BIN`` from ``..workspace``; this module is that contract. Every tool path
is overridable by environment variable so nothing machine-specific is hardcoded.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parent.parent
PIPELINE_ROOT: Path = REPO_ROOT / "pipeline"
DEFAULT_PROJECTS_DIR: Path = Path(os.environ.get("FORGE_PROJECTS_DIR", str(REPO_ROOT / "projects")))

BLENDER_BIN: str = os.environ.get("BLENDER", "/Applications/Blender.app/Contents/MacOS/Blender")
HY3D_HOME: str = os.environ.get("HY3D_HOME", os.path.expanduser("~/Desktop/Projects/Hunyuan3D-Swift"))
MFLUX_BIN: str = os.environ.get("MFLUX", os.path.expanduser("~/.local/bin/mflux-generate-z-image-turbo"))
MFLUX_EDIT_BIN: str = os.environ.get("MFLUX_EDIT", os.path.expanduser("~/.local/bin/mflux-generate-flux2-edit"))
COLAB_BIN: str = os.environ.get("COLAB_BIN", os.path.expanduser("~/.local/bin/colab"))

# Sub-trees that must exist for the kept pipeline to count as present (spec section 11.1).
_PIPELINE_MARKERS = ("gen3d", "art", "anim", "blender", "clouds.py", "terrain.luau")


def pipeline_present() -> bool:
	return all((PIPELINE_ROOT / m).exists() for m in _PIPELINE_MARKERS)


def tool_available(path_or_name: str) -> bool:
	p = Path(path_or_name)
	if p.is_absolute():
		return p.exists() and os.access(p, os.X_OK)
	return shutil.which(path_or_name) is not None
