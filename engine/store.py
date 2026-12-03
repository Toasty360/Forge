"""Project / asset filesystem store (spec section 10.4). The filesystem is the database.

Layout per project::

    projects/<project-folder>/
      canvas.json
      assets.json
      assets/<asset_id>/        source file, thumb.png, extra items
      exports/                  Export Model outputs
      assets-import/            Export Roblox staging
      logs/<job_id>.log
      library/<handle>/         library reference images

All JSON writes are atomic (write temp + ``os.replace``). Assets are immutable once
committed; a new run always creates a new asset.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import tempfile
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from PIL import Image

from .schemas import (
	AssetKind,
	AssetRecord,
	Canvas,
	ProjectInfo,
	ProjectSummary,
	Settings,
)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
MODEL_EXTS = {".glb", ".gltf", ".fbx", ".obj"}
TEXT_EXTS = {".txt"}
THUMB_SIZE = 256
SUBDIRS = ("assets", "exports", "assets-import", "logs", "library")


class StoreError(Exception):
	"""Raised for client-correctable store problems (maps to HTTP 4xx)."""

	def __init__(self, message: str, status: int = 400):
		super().__init__(message)
		self.status = status


def now_iso() -> str:
	return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str, nbytes: int = 6) -> str:
	return f"{prefix}_{secrets.token_hex(nbytes)}"


def slugify(name: str) -> str:
	s = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
	return s[:60] or "project"


def atomic_write_json(path: Path, data: Any) -> None:
	path.parent.mkdir(parents=True, exist_ok=True)
	fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
	try:
		with os.fdopen(fd, "w", encoding="utf-8") as f:
			json.dump(data, f, indent=2, ensure_ascii=False)
			f.write("\n")
			f.flush()
			os.fsync(f.fileno())
		os.replace(tmp, path)
	except BaseException:
		Path(tmp).unlink(missing_ok=True)
		raise


def _read_json(path: Path, default: Any) -> Any:
	try:
		return json.loads(path.read_text(encoding="utf-8"))
	except FileNotFoundError:
		return default


def kind_for_extension(ext: str) -> AssetKind:
	ext = ext.lower()
	if ext in IMAGE_EXTS:
		return "image"
	if ext in MODEL_EXTS:
		return "mesh"
	raise StoreError(f"unsupported file type: {ext or '(none)'}", 415)


def make_image_thumb(src: Path, dst: Path) -> None:
	with Image.open(src) as im:
		im = im.convert("RGBA")
		im.thumbnail((THUMB_SIZE, THUMB_SIZE), Image.Resampling.LANCZOS)
		im.save(dst, "PNG")


def make_montage_thumb(items: list[Path], dst: Path) -> None:
	cell = THUMB_SIZE // 2
	sheet = Image.new("RGBA", (THUMB_SIZE, THUMB_SIZE), (0, 0, 0, 0))
	for i, p in enumerate(items[:4]):
		with Image.open(p) as im:
			im = im.convert("RGBA")
			im.thumbnail((cell, cell), Image.Resampling.LANCZOS)
			x = (i % 2) * cell + (cell - im.width) // 2
			y = (i // 2) * cell + (cell - im.height) // 2
			sheet.alpha_composite(im, (x, y))
	sheet.save(dst, "PNG")


@dataclass
class AssetDraft:
	"""What a handler produces. Files already live in the reserved asset dir.

	``primary`` is a filename inside the asset dir, or a project-relative path when
	``project_relative`` is true (exports). ``items`` are filenames of view-set members.
	"""

	kind: AssetKind
	primary: str
	name: str = ""
	items: list[str] = field(default_factory=list)
	meta: dict[str, Any] = field(default_factory=dict)
	project_relative: bool = False


class Store:
	def __init__(self, root: Path):
		self.root = root.resolve()
		self.root.mkdir(parents=True, exist_ok=True)
		self._lock = threading.RLock()
		self._folders: dict[str, Path] = {}  # project_id -> folder
		self._asset_index: dict[str, str] = {}  # asset_id -> project_id
		self.rescan()

	# ------------------------------------------------------------------ index

	def rescan(self) -> None:
		with self._lock:
			self._folders.clear()
			self._asset_index.clear()
			for canvas_path in sorted(self.root.glob("*/canvas.json")):
				try:
					data = json.loads(canvas_path.read_text(encoding="utf-8"))
					pid = data["project"]["id"]
				except (OSError, ValueError, KeyError, TypeError):
					continue
				self._folders[pid] = canvas_path.parent
				for rec in _read_json(canvas_path.parent / "assets.json", []):
					if isinstance(rec, dict) and "asset_id" in rec:
						self._asset_index[rec["asset_id"]] = pid

	def folder(self, project_id: str) -> Path:
		with self._lock:
			folder = self._folders.get(project_id)
			if folder is None or not (folder / "canvas.json").exists():
				self.rescan()
				folder = self._folders.get(project_id)
			if folder is None:
				raise StoreError(f"project not found: {project_id}", 404)
			return folder

	# ------------------------------------------------------------------ projects

	def _unique_folder(self, name: str, exclude: Path | None = None) -> Path:
		base = slugify(name)
		candidate = self.root / base
		n = 2
		while candidate.exists() and candidate != exclude:
			candidate = self.root / f"{base}-{n}"
			n += 1
		return candidate

	def create_project(self, name: str | None, default_executor: str = "mac", template: dict | None = None) -> tuple[str, Path]:
		with self._lock:
			name = (name or "").strip() or self._default_name()
			folder = self._unique_folder(name)
			folder.mkdir(parents=True)
			for sub in SUBDIRS:
				(folder / sub).mkdir()
			pid = new_id("p", 5)
			info = ProjectInfo(id=pid, name=name, created_at=now_iso(), default_executor=default_executor)  # type: ignore[arg-type]
			body: dict[str, Any] = {"nodes": [], "edges": [], "groups": [], "library": []}
			if template:
				body.update({k: template.get(k, []) for k in ("nodes", "edges", "groups")})
			canvas = Canvas(project=info, **body)
			atomic_write_json(folder / "canvas.json", canvas.model_dump(mode="json"))
			atomic_write_json(folder / "assets.json", [])
			self._folders[pid] = folder
			return pid, folder

	def _default_name(self) -> str:
		existing = {self.read_canvas_raw(pid)["project"]["name"] for pid in list(self._folders)}
		n = 1
		while f"Untitled {n}" in existing:
			n += 1
		return f"Untitled {n}"

	def list_projects(self) -> list[ProjectSummary]:
		with self._lock:
			self.rescan()
			out = []
			for pid, folder in self._folders.items():
				canvas = self.read_canvas_raw(pid)
				stat = (folder / "canvas.json").stat()
				out.append(ProjectSummary(
					project_id=pid,
					name=canvas["project"]["name"],
					path=str(folder),
					created_at=canvas["project"]["created_at"],
					updated_at=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(timespec="seconds"),
					node_count=len(canvas.get("nodes", [])),
					asset_count=len(self.list_assets(pid)),
				))
			out.sort(key=lambda s: s.updated_at, reverse=True)
			return out

	def read_canvas_raw(self, project_id: str) -> dict[str, Any]:
		return json.loads((self.folder(project_id) / "canvas.json").read_text(encoding="utf-8"))

	def load_canvas(self, project_id: str) -> Canvas:
		return Canvas.model_validate(self.read_canvas_raw(project_id))

	def save_canvas(self, project_id: str, canvas: Canvas) -> str:
		"""Autosave. Project identity (id, name, created_at) stays engine-owned."""
		with self._lock:
			stored = self.load_canvas(project_id).project
			canvas.project = ProjectInfo(
				id=stored.id, name=stored.name, created_at=stored.created_at,
				default_executor=canvas.project.default_executor,
			)
			atomic_write_json(self.folder(project_id) / "canvas.json", canvas.model_dump(mode="json"))
			return now_iso()

	def patch_project(self, project_id: str, name: str | None = None, default_executor: str | None = None) -> Canvas:
		with self._lock:
			folder = self.folder(project_id)
			canvas = self.load_canvas(project_id)
			if default_executor:
				canvas.project.default_executor = default_executor  # type: ignore[assignment]
			if name is not None and name.strip() and name.strip() != canvas.project.name:
				name = name.strip()
				target = self._unique_folder(name, exclude=folder)
				if target != folder:
					folder.rename(target)
					self._folders[project_id] = target
					folder = target
				canvas.project.name = name
			atomic_write_json(folder / "canvas.json", canvas.model_dump(mode="json"))
			return canvas

	def delete_project(self, project_id: str) -> None:
		with self._lock:
			folder = self.folder(project_id)
			for rec in self.list_assets(project_id):
				self._asset_index.pop(rec.asset_id, None)
			shutil.rmtree(folder)
			self._folders.pop(project_id, None)

	# ------------------------------------------------------------------ assets

	def list_assets(self, project_id: str) -> list[AssetRecord]:
		raw = _read_json(self.folder(project_id) / "assets.json", [])
		return [AssetRecord.model_validate(r) for r in raw]

	def _write_assets(self, project_id: str, records: Iterable[AssetRecord]) -> None:
		atomic_write_json(self.folder(project_id) / "assets.json", [r.model_dump(mode="json") for r in records])

	def project_of_asset(self, asset_id: str) -> str:
		with self._lock:
			pid = self._asset_index.get(asset_id)
			if pid is None:
				self.rescan()
				pid = self._asset_index.get(asset_id)
			if pid is None:
				raise StoreError(f"asset not found: {asset_id}", 404)
			return pid

	def get_asset(self, asset_id: str) -> AssetRecord:
		pid = self.project_of_asset(asset_id)
		for rec in self.list_assets(pid):
			if rec.asset_id == asset_id:
				return rec
		raise StoreError(f"asset not found: {asset_id}", 404)

	def resolve(self, project_id: str, rel: str) -> Path:
		folder = self.folder(project_id).resolve()
		path = (folder / rel).resolve()
		if folder != path and folder not in path.parents:
			raise StoreError("path escapes project folder", 400)
		return path

	def asset_file(self, asset_id: str, item: int | None = None, variant: str | None = None) -> Path:
		rec = self.get_asset(asset_id)
		rel = rec.path
		if variant is not None:
			rel = rec.meta.get("variants", {}).get(variant) or _raise(StoreError(f"no variant {variant!r}", 404))
		elif item is not None:
			items = rec.meta.get("items") or []
			if not 0 <= item < len(items):
				raise StoreError(f"item {item} out of range", 404)
			rel = items[item]
		path = self.resolve(rec.project_id, rel)
		if not path.is_file():
			raise StoreError("asset file missing on disk", 410)
		return path

	def thumb_file(self, asset_id: str) -> Path:
		rec = self.get_asset(asset_id)
		if not rec.thumb_path:
			raise StoreError("no thumbnail yet", 404)
		path = self.resolve(rec.project_id, rec.thumb_path)
		if not path.is_file():
			raise StoreError("no thumbnail yet", 404)
		return path

	def reserve_asset(self, project_id: str) -> tuple[str, Path]:
		asset_id = new_id("a")
		d = self.folder(project_id) / "assets" / asset_id
		d.mkdir(parents=True)
		return asset_id, d

	def discard_reserved(self, project_id: str, asset_id: str) -> None:
		d = self.folder(project_id) / "assets" / asset_id
		shutil.rmtree(d, ignore_errors=True)

	def commit_asset(self, project_id: str, asset_id: str, draft: AssetDraft, produced_by_node: str | None) -> AssetRecord:
		folder = self.folder(project_id)
		adir = folder / "assets" / asset_id
		rel_dir = f"assets/{asset_id}"
		path = draft.primary if draft.project_relative else f"{rel_dir}/{draft.primary}"
		meta = dict(draft.meta)
		if draft.items:
			meta["items"] = [f"{rel_dir}/{n}" for n in draft.items]
		if not self.resolve(project_id, path).is_file():
			raise StoreError(f"handler did not write {path}", 500)
		thumb_rel: str | None = None
		thumb = adir / "thumb.png"
		try:
			if draft.kind == "view_set" and draft.items:
				make_montage_thumb([adir / n for n in draft.items], thumb)
				thumb_rel = f"{rel_dir}/thumb.png"
			elif draft.kind == "image":
				make_image_thumb(self.resolve(project_id, path), thumb)
				thumb_rel = f"{rel_dir}/thumb.png"
		except OSError:
			thumb_rel = None
		rec = AssetRecord(
			asset_id=asset_id, kind=draft.kind, path=path, thumb_path=thumb_rel,
			produced_by_node=produced_by_node, created_at=now_iso(),
			name=draft.name or Path(path).name, project_id=project_id, meta=meta,
		)
		with self._lock:
			records = self.list_assets(project_id)
			records.append(rec)
			self._write_assets(project_id, records)
			self._asset_index[asset_id] = project_id
		return rec

	def import_file(
		self, project_id: str, filename: str, data: bytes,
		node_id: str | None = None, library_handle: str | None = None,
	) -> AssetRecord:
		ext = Path(filename).suffix.lower()
		kind = kind_for_extension(ext)
		if library_handle is not None and kind != "image":
			raise StoreError("library references must be images", 415)
		safe_name = re.sub(r"[^A-Za-z0-9._\-]+", "_", Path(filename).name) or f"file{ext}"
		asset_id, adir = self.reserve_asset(project_id)
		try:
			if library_handle is not None:
				# Library reference images live under library/<handle>/ (spec section 10.4).
				lib_dir = self.folder(project_id) / "library" / library_handle
				lib_dir.mkdir(parents=True, exist_ok=True)
				target = lib_dir / f"{asset_id}{ext}"
				target.write_bytes(data)
				written = target
				primary = target.relative_to(self.folder(project_id)).as_posix()
				draft = AssetDraft(kind=kind, primary=primary, name=Path(filename).name, project_relative=True,
					meta={"library_handle": library_handle, "source": "import"})
			else:
				written = adir / safe_name
				written.write_bytes(data)
				draft = AssetDraft(kind=kind, primary=safe_name, name=Path(filename).name,
					meta={"source": "import", "format": ext.lstrip(".")})
			if kind == "image":
				with Image.open(written) as im:
					im.verify()
			return self.commit_asset(project_id, asset_id, draft, node_id)
		except StoreError:
			self.discard_reserved(project_id, asset_id)
			raise
		except (OSError, Image.UnidentifiedImageError) as e:
			self.discard_reserved(project_id, asset_id)
			raise StoreError(f"could not import {filename}: {e}", 422) from e

	def set_thumb(self, asset_id: str, png: bytes) -> AssetRecord:
		pid = self.project_of_asset(asset_id)
		with self._lock:
			records = self.list_assets(pid)
			for i, rec in enumerate(records):
				if rec.asset_id == asset_id:
					d = self.folder(pid) / "assets" / asset_id
					d.mkdir(parents=True, exist_ok=True)
					tmp = d / "thumb.png.tmp"
					tmp.write_bytes(png)
					with Image.open(tmp) as im:
						im.verify()
					os.replace(tmp, d / "thumb.png")
					records[i] = rec.model_copy(update={"thumb_path": f"assets/{asset_id}/thumb.png"})
					self._write_assets(pid, records)
					return records[i]
		raise StoreError(f"asset not found: {asset_id}", 404)

	def delete_asset(self, asset_id: str) -> AssetRecord:
		pid = self.project_of_asset(asset_id)
		with self._lock:
			records = self.list_assets(pid)
			keep = [r for r in records if r.asset_id != asset_id]
			gone = next(r for r in records if r.asset_id == asset_id)
			self._write_assets(pid, keep)
			self._asset_index.pop(asset_id, None)
		folder = self.folder(pid)
		shutil.rmtree(folder / "assets" / asset_id, ignore_errors=True)
		if not gone.path.startswith(f"assets/{asset_id}/"):
			try:
				self.resolve(pid, gone.path).unlink(missing_ok=True)
			except StoreError:
				pass
		return gone

	# ------------------------------------------------------------------ logs / settings

	def log_path(self, project_id: str, job_id: str) -> Path:
		p = self.folder(project_id) / "logs" / f"{job_id}.log"
		p.parent.mkdir(parents=True, exist_ok=True)
		return p

	@property
	def settings_path(self) -> Path:
		return self.root / "settings.json"

	def load_settings(self) -> Settings:
		return Settings.model_validate(_read_json(self.settings_path, {}))

	def save_settings(self, settings: Settings) -> Settings:
		atomic_write_json(self.settings_path, settings.model_dump(mode="json"))
		return settings


def _raise(exc: Exception):
	raise exc
