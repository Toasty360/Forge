"""Runtime configuration for RobloxForge local Mesh Tools (ported from 3DGenStudio)."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from ..workspace import BLENDER_BIN

MAX_UPLOAD_BYTES: int = 512 * 1024 * 1024
CONVERT_TIMEOUT_S: int = int(os.environ.get("MESHTOOLS_CONVERT_TIMEOUT", "600"))
THUMBNAIL_TIMEOUT_S: int = int(os.environ.get("MESHTOOLS_THUMBNAIL_TIMEOUT", "180"))
BAKE_TIMEOUT_S: int = int(os.environ.get("MESHTOOLS_BAKE_TIMEOUT", "1800"))

WORK_DIR: Path = Path(
	os.environ.get(
		"MESHTOOLS_WORK_DIR",
		str(Path.home() / ".cache" / "roblox-forge" / "meshtools_work"),
	)
)
WORK_DIR.mkdir(parents=True, exist_ok=True)
