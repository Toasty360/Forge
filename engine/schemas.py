"""Pydantic models for the engine REST API and the canvas JSON (spec section 10)."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PortType = Literal["text", "image", "3d", "video"]
NodeState = Literal["idle", "queued", "running", "done", "error", "stale"]
JobState = Literal["queued", "running", "done", "error", "cancelled"]
ExecutorName = Literal["mac", "colab", "none"]
DefaultExecutor = Literal["mac", "colab"]
AssetKind = Literal["image", "mesh", "rigged_mesh", "animated_mesh", "file", "view_set"]

SCHEMA_VERSION = 1
HANDLE_PATTERN = r"^[a-z0-9][a-z0-9_\-]{0,47}$"


# --------------------------------------------------------------------------- canvas


class Position(BaseModel):
	x: float = 0.0
	y: float = 0.0


class CanvasNode(BaseModel):
	# Unknown keys are preserved so newer frontends round-trip through older engines.
	model_config = ConfigDict(extra="allow")

	id: str
	type: str
	title: str
	position: Position = Field(default_factory=Position)
	properties: dict[str, Any] = Field(default_factory=dict)
	state: NodeState = "idle"
	history: list[str] = Field(default_factory=list)
	selected_history: int = -1
	comment: str | None = None
	group_id: str | None = None
	error: str | None = None


class CanvasEdge(BaseModel):
	model_config = ConfigDict(extra="allow")

	id: str
	source: str
	source_port: str
	target: str
	target_port: str


class CanvasGroup(BaseModel):
	model_config = ConfigDict(extra="allow")

	id: str
	title: str
	node_ids: list[str] = Field(default_factory=list)
	collapsed: bool = False


class LibraryEntry(BaseModel):
	handle: str = Field(pattern=HANDLE_PATTERN)
	kind: Literal["style", "character"]
	description: str = Field(default="", max_length=1500)
	reference_asset_ids: list[str] = Field(default_factory=list, max_length=5)


class ProjectInfo(BaseModel):
	id: str
	name: str
	created_at: str
	default_executor: DefaultExecutor = "mac"


class Viewport(BaseModel):
	x: float = 0.0
	y: float = 0.0
	zoom: float = 1.0


class Canvas(BaseModel):
	model_config = ConfigDict(extra="allow")

	schema_version: Literal[1] = SCHEMA_VERSION
	project: ProjectInfo
	nodes: list[CanvasNode] = Field(default_factory=list)
	edges: list[CanvasEdge] = Field(default_factory=list)
	groups: list[CanvasGroup] = Field(default_factory=list)
	library: list[LibraryEntry] = Field(default_factory=list)
	viewport: Viewport | None = None


# --------------------------------------------------------------------------- assets


class AssetRecord(BaseModel):
	asset_id: str
	kind: AssetKind
	path: str  # relative to the project folder
	thumb_path: str | None = None
	produced_by_node: str | None = None
	created_at: str
	name: str = ""
	project_id: str = ""
	# items: list of relative paths for view sets; variants: e.g. {"r15": "..."}; set_role; format.
	meta: dict[str, Any] = Field(default_factory=dict)


# --------------------------------------------------------------------------- projects


class ProjectCreate(BaseModel):
	name: str | None = None
	template_id: str | None = None
	default_executor: DefaultExecutor = "mac"


class ProjectPatch(BaseModel):
	name: str | None = Field(default=None, min_length=1, max_length=80)
	default_executor: DefaultExecutor | None = None


class ProjectSummary(BaseModel):
	project_id: str
	name: str
	path: str
	created_at: str
	updated_at: str
	node_count: int = 0
	asset_count: int = 0


class SavedResponse(BaseModel):
	saved_at: str


# --------------------------------------------------------------------------- jobs

InputValue = str | list[str | None] | None


class RunItem(BaseModel):
	"""One node run. ``inputs`` maps port -> asset id of the upstream's selected history item.

	``text_inputs`` carries literal text for text ports (Text Prompt output is its text, not
	an asset). ``input_sources`` maps port -> upstream node ids aligned with ``inputs`` so a
	batch run can substitute freshly produced outputs (spec section 9).
	"""

	project_id: str
	node_id: str
	node_type: str
	title: str | None = None
	properties: dict[str, Any] = Field(default_factory=dict)
	inputs: dict[str, InputValue] = Field(default_factory=dict)
	text_inputs: dict[str, str | list[str]] = Field(default_factory=dict)
	input_sources: dict[str, list[str | None]] = Field(default_factory=dict)
	references: list[str] = Field(default_factory=list)
	state: NodeState | None = None


class BatchEdge(BaseModel):
	source: str
	source_port: str
	target: str
	target_port: str


class RunBatchRequest(BaseModel):
	project_id: str
	items: list[RunItem]
	edges: list[BatchEdge] = Field(default_factory=list)


class RunNodeResponse(BaseModel):
	job_id: str


class RunBatchResponse(BaseModel):
	batch_id: str
	job_ids: list[str]
	skipped_node_ids: list[str] = Field(default_factory=list)


class JobRecord(BaseModel):
	job_id: str
	project_id: str
	node_id: str
	node_type: str
	title: str
	executor: ExecutorName
	state: JobState
	batch_id: str | None = None
	created_at: str
	started_at: str | None = None
	finished_at: str | None = None
	progress: float | None = None
	stage: str | None = None
	error: str | None = None
	asset_id: str | None = None
	log_path: str


class JobDetail(JobRecord):
	log_tail: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- settings / colab


class Settings(BaseModel):
	default_executor: DefaultExecutor = "mac"
	colab_units_grant_date: str | None = None  # user-entered purchase / grant date (ISO date)
	colab_units_granted: float | None = 185.0
	export_format: Literal["glb", "fbx", "obj"] = "glb"
	export_folder: str = "exports"


class ColabStatus(BaseModel):
	installed: bool
	connected: bool
	runtime: str | None = None
	session_warm: bool = False
	current_job: str | None = None
	session_job_count: int = 0
	balance: str = "balance not readable, track in Colab"
	message: str | None = None
