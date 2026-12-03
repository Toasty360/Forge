"""Node registry: node type -> ports, properties, executor routing -> handler.

This module is the single source of truth for the node catalogue (spec section 7).
``GET /nodes`` serves :func:`registry_payload` and the frontend renders palettes,
ports and property forms from it, so a node type is defined in exactly one place.

Handlers: Phase 1 routes every runnable node to the placeholder handler in
``engine/placeholders.py``. Phases 2 and 3 replace entries in :data:`HANDLERS` with
real handlers that call ``pipeline/`` and ``engine/meshtools/`` *as they are*
(spec section 11.1): any calling-convention adaptation belongs in the handler.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Literal

from .schemas import RunItem

if TYPE_CHECKING:  # pragma: no cover
	from .executor import JobContext
	from .store import AssetDraft

Group = Literal["Input", "2D", "3D", "Forge", "Notes"]
Category = Literal["input", "generation", "3d", "note"]
ExecutorKind = Literal["mac", "colab", "either", "none"]
Resource = Literal["gpu", "light", "instant"]
OutputKind = Literal["image", "view_set", "mesh", "passthrough_mesh", "rigged_mesh", "animated_mesh", "file", "none"]

MULTI_MAX = 5
RIGGED_KINDS = ["rigged_mesh", "animated_mesh"]


@dataclass
class PortSpec:
	name: str
	label: str
	type: Literal["text", "image", "3d", "video"]
	optional: bool = False
	multi: bool = False
	max: int = 1

	def __post_init__(self) -> None:
		if self.multi and self.max == 1:
			self.max = MULTI_MAX


@dataclass
class Option:
	value: Any
	label: str
	note: str | None = None


@dataclass
class PropSpec:
	key: str
	label: str
	kind: Literal["text", "textarea", "select", "slider", "int", "number", "bool", "list", "button", "segmented"]
	default: Any = None
	options: list[Option] | None = None
	min: float | None = None
	max: float | None = None
	step: float | None = None
	help: str | None = None
	nullable: bool = False
	# A condition (see `Condition` below); the field renders disabled when it is false.
	enabled_when: dict[str, Any] | None = None
	disabled_note: str | None = None
	# Unconditionally disabled (feature lands in a later build phase); shows disabled_note.
	disabled: bool = False
	# Title/position/comment never affect output; every property does unless marked here.
	affects_output: bool = True
	supports_handles: bool = False  # @handle library insertion (spec section 5.6)


# Condition format, evaluated identically by the frontend:
#   {"props": {key: value | [values]}, "input_kind_in": {"port": p, "kinds": [...]},
#    "input_kind_not_in": {"port": p, "kinds": [...]}}
# All present clauses must hold. input_kind_* clauses are false when the port is empty.


@dataclass
class Rule:
	when: dict[str, Any]
	set: dict[str, Any]


@dataclass
class Warning_:
	when: dict[str, Any]
	text: str


@dataclass
class NodeSpec:
	type: str
	title: str
	group: Group
	category: Category
	description: str
	inputs: list[PortSpec] = field(default_factory=list)
	outputs: list[PortSpec] = field(default_factory=list)
	executor: ExecutorKind = "none"
	executor_property: str | None = None  # for "either": which property holds mac/colab
	executor_map: dict[str, Any] | None = None  # {"property": key, "map": {value: "mac"|"colab"}}
	runnable: bool = True
	resource: Resource = "light"
	output_kind: OutputKind = "none"
	require_any: list[str] | None = None  # at least one of these input ports must be fed
	properties: list[PropSpec] = field(default_factory=list)
	recommend: list[Rule] = field(default_factory=list)
	warnings: list[Warning_] = field(default_factory=list)
	run_label: str = "Generate"

	@property
	def width(self) -> int:
		return {"input": 220, "generation": 260, "3d": 280, "note": 220}[self.category]

	def defaults(self) -> dict[str, Any]:
		return {p.key: p.default for p in self.properties if p.kind != "button"}

	def input_port(self, name: str) -> PortSpec | None:
		return next((p for p in self.inputs if p.name == name), None)

	def output_port(self, name: str) -> PortSpec | None:
		return next((p for p in self.outputs if p.name == name), None)


# --------------------------------------------------------------------------- shared props

EXECUTOR_OPTIONS = [Option("mac", "Mac (local M6)"), Option("colab", "Colab L4")]


def _executor(default: str = "mac") -> PropSpec:
	return PropSpec("executor", "Executor", "segmented", default, EXECUTOR_OPTIONS)


def _set_item() -> PropSpec:
	return PropSpec(
		"set_item", "Set item", "int", 0, min=0, max=7, step=1,
		help="When the input is a view set or part group, which item to use (0 = first / front).",
	)


def _seed() -> PropSpec:
	return PropSpec("seed", "Seed", "int", None, nullable=True, min=0, help="Leave empty for a random seed.")


# --------------------------------------------------------------------------- catalogue

CATALOGUE: list[NodeSpec] = [
	# ---------------------------------------------------------------- Input
	NodeSpec(
		"text_prompt", "Text Prompt", "Input", "input",
		"Literal prompt text. Supports @handle library references.",
		outputs=[PortSpec("text", "text", "text")],
		runnable=False, resource="instant",
		properties=[PropSpec("text", "Text", "textarea", "", supports_handles=True)],
	),
	NodeSpec(
		"image_upload", "Image Upload", "Input", "input",
		"Imports a PNG / JPG into the project asset store.",
		outputs=[PortSpec("image", "image", "image")],
		runnable=False, resource="instant",
	),
	NodeSpec(
		"model_upload", "3D Upload", "Input", "input",
		"Imports a GLB / FBX / OBJ into the project asset store.",
		outputs=[PortSpec("model", "3D", "3d")],
		runnable=False, resource="instant",
	),
	# ---------------------------------------------------------------- 2D
	NodeSpec(
		"text_to_image", "Text to Image", "2D", "generation",
		"Z-Image Turbo image generation (pipeline/art).",
		inputs=[PortSpec("prompt", "text", "text")],
		outputs=[PortSpec("image", "image", "image")],
		executor="mac", resource="gpu", output_kind="image",
		properties=[
			PropSpec("prompt_override", "Prompt override", "textarea", "", supports_handles=True,
				help="Optional. Replaces the wired prompt when not empty."),
			PropSpec("aspect", "Aspect", "segmented", "square",
				[Option("square", "Square"), Option("portrait", "Portrait"), Option("landscape", "Landscape")]),
			_seed(),
		],
	),
	NodeSpec(
		"edit_image", "Edit Image", "2D", "generation",
		"Instruction-based image edit (pipeline/art edit / compose).",
		inputs=[PortSpec("image", "image", "image"), PortSpec("instruction", "instruction", "text", optional=True)],
		outputs=[PortSpec("image", "image", "image")],
		executor="mac", resource="gpu", output_kind="image",
		properties=[
			PropSpec("instruction", "Instruction", "textarea", "", supports_handles=True),
			PropSpec("strength", "Strength", "slider", 0.6, min=0.1, max=1.0, step=0.05),
			_set_item(),
		],
	),
	NodeSpec(
		"multi_view", "Multi-View", "2D", "generation",
		"Keeps the input as the front view and generates left, back and right views.",
		inputs=[PortSpec("image", "front view", "image", multi=True)],
		outputs=[PortSpec("views", "view set", "image")],
		executor="either", executor_property="executor", resource="gpu", output_kind="view_set",
		properties=[PropSpec("pose_lock", "Pose lock", "bool", True), _executor("mac")],
	),
	NodeSpec(
		"character_sheet", "Character Sheet", "2D", "generation",
		"Four views (front, left, back, right) in A-pose or T-pose. Preferred input for Image to 3D.",
		inputs=[
			PortSpec("image", "reference", "image", optional=True, multi=True),
			PortSpec("prompt", "text", "text", optional=True),
		],
		outputs=[PortSpec("views", "view set", "image")],
		executor="either", executor_property="executor", resource="gpu", output_kind="view_set",
		require_any=["image", "prompt"],
		properties=[
			PropSpec("pose", "Pose", "segmented", "a_pose", [Option("a_pose", "A-pose"), Option("t_pose", "T-pose")]),
			PropSpec("background", "Background", "select", "clean_white",
				[Option("clean_white", "Clean white"), Option("neutral_grey", "Neutral grey")]),
			_executor("mac"),
		],
	),
	NodeSpec(
		"re_angle", "Re-Angle", "2D", "generation",
		"Re-renders the subject from a new camera angle.",
		inputs=[PortSpec("image", "image", "image")],
		outputs=[PortSpec("image", "image", "image")],
		executor="mac", resource="gpu", output_kind="image",
		properties=[
			PropSpec("azimuth", "Azimuth", "slider", 0, min=-180, max=180, step=5),
			PropSpec("elevation", "Elevation", "slider", 0, min=-30, max=60, step=5),
			_set_item(),
		],
	),
	NodeSpec(
		"cutout", "Cutout", "2D", "generation",
		"Background removal to an alpha image (rembg).",
		inputs=[PortSpec("image", "image", "image")],
		outputs=[PortSpec("image", "image (alpha)", "image")],
		executor="mac", resource="light", output_kind="image",
		properties=[
			PropSpec("threshold", "Threshold", "slider", 0.5, min=0.0, max=1.0, step=0.01),
			PropSpec("feather", "Feather (px)", "slider", 2, min=0, max=8, step=1),
			_set_item(),
		],
	),
	NodeSpec(
		"props_extraction", "Props Extraction", "2D", "generation",
		"Extracts one image per part. Auto-detect or mark parts yourself.",
		inputs=[PortSpec("image", "image", "image", multi=True)],
		outputs=[PortSpec("parts", "parts", "image")],
		executor="mac", resource="light", output_kind="view_set",
		properties=[
			PropSpec("mode", "Mode", "segmented", "auto", [Option("auto", "Auto-detect"), Option("mark", "Mark yourself")]),
			PropSpec("sensitivity", "Sensitivity", "segmented", "standard",
				[Option("minimal", "Minimal"), Option("standard", "Standard"), Option("detailed", "Detailed")],
				enabled_when={"props": {"mode": "auto"}}),
			PropSpec("parts", "Parts", "list", [], help="Named part list. Rename or remove parts before extraction."),
			PropSpec("mark_editor", "Open mark editor", "button", None,
				enabled_when={"props": {"mode": "mark"}},
				disabled_note="Switch mode to 'Mark yourself' to draw part boxes on the input image."),
		],
	),
	NodeSpec(
		"prop_variations", "Prop Variations", "2D", "generation",
		"Variations of a prop image via batched edits.",
		inputs=[PortSpec("image", "image", "image")],
		outputs=[PortSpec("image", "image", "image")],
		executor="mac", resource="gpu", output_kind="image",
		properties=[
			PropSpec("count", "Count", "slider", 2, min=1, max=4, step=1),
			PropSpec("strength", "Variation strength", "slider", 0.5, min=0.0, max=1.0, step=0.05),
			_set_item(),
		],
	),
	# ---------------------------------------------------------------- 3D
	NodeSpec(
		"image_to_3d", "Image to 3D", "3D", "3d",
		"Hunyuan3D shape: MLX on the Mac, Hunyuan 2.1 CUDA on Colab for HQ.",
		inputs=[PortSpec("image", "image / view set", "image")],
		outputs=[PortSpec("model", "3D", "3d")],
		executor="either", executor_property="executor", resource="gpu", output_kind="mesh",
		properties=[
			_executor("mac"),
			PropSpec("quality", "Geometry quality", "segmented", "standard",
				[Option("draft", "Draft"), Option("standard", "Standard"),
				 Option("hq", "HQ", "Colab CUDA, 50 steps, octree 512")]),
			PropSpec("face_limit", "Face limit", "int", 0, min=0, step=500, help="0 = no limit."),
			_seed(),
			PropSpec("use_view_set", "Use full view set", "bool", True,
				help="When the input is a view set, use all views (preferred)."),
			_set_item(),
		],
		recommend=[
			Rule({"props": {"quality": "hq"}}, {"executor": "colab"}),
			Rule({"props": {"quality": ["draft", "standard"]}}, {"executor": "mac"}),
		],
	),
	NodeSpec(
		"texture_paint", "Texture / Paint", "3D", "3d",
		"Hunyuan paint to PBR textures. HQ paint runs on Colab.",
		inputs=[PortSpec("model", "3D", "3d"), PortSpec("reference", "reference", "image", optional=True)],
		outputs=[PortSpec("model", "3D", "3d")],
		executor="either", executor_property="executor", resource="gpu", output_kind="passthrough_mesh",
		properties=[
			_executor("mac"),
			PropSpec("quality", "Quality", "segmented", "standard",
				[Option("standard", "Standard paint"), Option("hq", "HQ paint")]),
			PropSpec("pbr", "PBR maps (metallic / roughness)", "bool", True),
		],
		recommend=[
			Rule({"props": {"quality": "hq"}}, {"executor": "colab"}),
			Rule({"props": {"quality": "standard"}}, {"executor": "mac"}),
		],
		warnings=[Warning_(
			{"props": {"quality": "hq", "executor": "mac"}},
			"HQ paint exceeds the 24 GB Mac (about 26.7 GB peak, ~356 s) and will swap. Colab L4 is recommended.",
		)],
	),
	NodeSpec(
		"retopology", "Retopology", "3D", "3d",
		"Quad-dominant retopology (engine/meshtools auto_retopo).",
		inputs=[PortSpec("model", "3D", "3d")],
		outputs=[PortSpec("model", "3D", "3d")],
		executor="mac", resource="light", output_kind="passthrough_mesh",
		properties=[
			PropSpec("target_faces", "Target face count", "int", 10000, min=100, step=500),
			PropSpec("preserve_uvs", "Preserve UVs", "bool", True),
			PropSpec("preserve_rig", "Preserve rig", "bool", True,
				enabled_when={"input_kind_in": {"port": "model", "kinds": RIGGED_KINDS}},
				disabled_note="Input has no rig."),
		],
	),
	NodeSpec(
		"stylize_model", "Stylize Model", "3D", "3d",
		"Re-texture with a style instruction.",
		inputs=[PortSpec("model", "3D", "3d"), PortSpec("style", "style", "text", optional=True)],
		outputs=[PortSpec("model", "3D", "3d")],
		executor="either", executor_property="executor", resource="gpu", output_kind="passthrough_mesh",
		properties=[
			PropSpec("style_prompt", "Style prompt", "textarea", "", supports_handles=True),
			PropSpec("strength", "Strength", "slider", 0.5, min=0.0, max=1.0, step=0.05),
			_executor("mac"),
		],
	),
	NodeSpec(
		"auto_uv_bake", "Auto-UV + Bake", "3D", "3d",
		"Automatic UVs and baked maps (engine/meshtools autouv + bake).",
		inputs=[PortSpec("model", "3D", "3d")],
		outputs=[PortSpec("model", "3D", "3d")],
		executor="mac", resource="light", output_kind="passthrough_mesh",
		properties=[
			PropSpec("uv_method", "UV method", "select", "auto", [Option("auto", "Auto")]),
			PropSpec("texture_size", "Texture size", "segmented", 2048,
				[Option(1024, "1024"), Option(2048, "2048"), Option(4096, "4096")]),
			PropSpec("bake_normal", "Bake normal map", "bool", True),
			PropSpec("bake_ao", "Bake AO map", "bool", True),
		],
	),
	NodeSpec(
		"repair", "Repair", "3D", "3d",
		"Mesh repair (engine/meshtools repair, flatten, collision).",
		inputs=[PortSpec("model", "3D", "3d")],
		outputs=[PortSpec("model", "3D", "3d")],
		executor="mac", resource="light", output_kind="passthrough_mesh",
		properties=[
			PropSpec("fix_non_manifold", "Fix non-manifold", "bool", True),
			PropSpec("fill_holes", "Fill holes", "bool", True),
			PropSpec("remove_loose", "Remove loose geometry", "bool", True),
			PropSpec("flatten_base", "Flatten base", "bool", False),
		],
	),
	# ---------------------------------------------------------------- Forge
	NodeSpec(
		"rig", "Rig", "Forge", "3d",
		"Skeleton plus skin weights. Monsters welcome: no biped assumption.",
		inputs=[PortSpec("model", "3D", "3d")],
		outputs=[PortSpec("rigged", "3D rigged", "3d")],
		executor="either",
		executor_map={"property": "method", "map": {"skintokens": "colab", "unirig": "colab", "curve_skeleton": "mac"}},
		resource="light", output_kind="rigged_mesh",
		properties=[
			PropSpec("method", "Method", "select", "skintokens", [
				Option("skintokens", "SkinTokens", "Default. Colab L4 only (needs an NVIDIA GPU with 14 GB+ VRAM)."),
				Option("unirig", "UniRig (legacy)", "Colab. Skeleton prediction then skinning; inspect before skinning."),
				Option("curve_skeleton", "Curve Skeleton (fallback)", "Mac. Geometric skeleton from engine/meshtools."),
			]),
			PropSpec("fold_r15", "Fold to R15", "bool", False,
				help="Adds an R15-folded output alongside the full skeleton. The full skeleton is always kept."),
			PropSpec("inspect_skeleton", "Inspect skeleton before skinning", "bool", True,
				enabled_when={"props": {"method": "unirig"}},
				disabled_note="Not applicable to this method."),
			PropSpec("joint_editor", "Open joint editor", "button", None,
				help="Opens the fullscreen viewer in skeleton edit mode to move, add, or delete joints and re-skin."),
		],
	),
	NodeSpec(
		"animate", "Animate", "Forge", "3d",
		"Applies a clip to a rigged model (pipeline/anim, Blender in the background).",
		inputs=[PortSpec("rigged", "3D rigged", "3d")],
		outputs=[PortSpec("animated", "3D animated", "3d")],
		executor="mac", resource="light", output_kind="animated_mesh",
		properties=[
			PropSpec("clip_source", "Clip source", "segmented", "library",
				[Option("library", "Library clip"), Option("mixamo", "Mixamo import"), Option("custom", "Custom keyframes")]),
			PropSpec("clip", "Clip", "select", "idle", [
				Option("idle", "Idle"), Option("walk", "Walk"), Option("run", "Run"),
				Option("attack", "Attack"), Option("fly", "Fly"), Option("slap", "Slap"),
			]),
			PropSpec("loop", "Loop", "bool", True),
			PropSpec("trim_start", "Trim start (frame)", "int", 0, min=0),
			PropSpec("trim_end", "Trim end (frame, 0 = clip end)", "int", 0, min=0),
		],
		warnings=[Warning_(
			{"input_kind_not_in": {"port": "rigged", "kinds": RIGGED_KINDS}},
			"Input is not rigged. That is fine for segmented crawlers (code animation path); otherwise wire a Rig node first.",
		)],
	),
	NodeSpec(
		"export_model", "Export Model", "Forge", "3d",
		"Writes GLB / FBX / OBJ to the project's exports/ folder.",
		inputs=[PortSpec("model", "3D", "3d")],
		executor="none", resource="light", output_kind="file", run_label="Export",
		properties=[
			PropSpec("format", "Format", "segmented", "glb",
				[Option("glb", "GLB"), Option("fbx", "FBX"), Option("obj", "OBJ")]),
			PropSpec("output_folder", "Output folder", "text", "exports",
				help="Relative to the project folder."),
			PropSpec("embed_textures", "Embed textures", "bool", True,
				enabled_when={"props": {"format": "glb"}}, disabled_note="GLB only."),
		],
	),
	NodeSpec(
		"export_roblox", "Export Roblox", "Forge", "3d",
		"Skinned FBX plus RBXMX, staged to the project's import folder.",
		inputs=[PortSpec("model", "3D rigged", "3d")],
		executor="mac", resource="light", output_kind="file", run_label="Export",
		properties=[
			PropSpec("scale", "Scale (studs per unit)", "number", 1.0, min=0.01, step=0.1,
				help="Old Forge convention: 1 Blender unit = 1 stud."),
			PropSpec("r15_folded", "R15 folded", "bool", False,
				help="Uses the Rig node's folded output when present, otherwise folds on export."),
			PropSpec("include_animations", "Include animations", "bool", True),
			PropSpec("static_prop", "Static prop (unrigged)", "bool", False,
				help="Acknowledge exporting an unrigged mesh as a static prop."),
		],
		warnings=[Warning_(
			{"props": {"static_prop": False}, "input_kind_not_in": {"port": "model", "kinds": RIGGED_KINDS}},
			"Input is not rigged. Tick 'Static prop' to export it as an unrigged static prop.",
		)],
	),
	# ---------------------------------------------------------------- Notes
	NodeSpec(
		"note", "Note", "Notes", "note",
		"Free text. Never runs.",
		runnable=False, resource="instant",
		properties=[
			PropSpec("text", "Text", "textarea", ""),
			PropSpec("tint", "Card tint", "segmented", "yellow",
				[Option("yellow", "Yellow"), Option("grey", "Grey"), Option("blue", "Blue")]),
		],
	),
]

REGISTRY: dict[str, NodeSpec] = {s.type: s for s in CATALOGUE}
GROUP_ORDER: list[str] = ["Input", "2D", "3D", "Forge", "Notes"]


def get_spec(node_type: str) -> NodeSpec:
	try:
		return REGISTRY[node_type]
	except KeyError:
		raise KeyError(f"unknown node type: {node_type}") from None


def registry_payload() -> list[dict[str, Any]]:
	out = []
	for s in CATALOGUE:
		d = asdict(s)
		d["width"] = s.width
		d["default_properties"] = s.defaults()
		out.append(d)
	return out


# --------------------------------------------------------------------------- routing


def resolve_executor(spec: NodeSpec, properties: dict[str, Any]) -> Literal["mac", "colab", "none"]:
	if spec.executor in ("mac", "colab", "none"):
		return spec.executor  # type: ignore[return-value]
	props = {**spec.defaults(), **properties}
	if spec.executor_map:
		value = props.get(spec.executor_map["property"])
		return spec.executor_map["map"].get(value, "colab")
	value = props.get(spec.executor_property or "executor", "mac")
	return "colab" if value == "colab" else "mac"


def resource_class(spec: NodeSpec, executor: str) -> str:
	"""Concurrency bucket (spec section 9): one Colab job, one GPU-heavy local job, two light."""
	if executor == "colab":
		return "colab"
	return "gpu" if spec.resource == "gpu" else "light"


def validate_run_item(spec: NodeSpec, item: RunItem, pending_ports: set[str] | None = None) -> list[str]:
	"""Returns human-readable problems; empty list means the item can run.

	``pending_ports`` are input ports that will be fed by an upstream job in the same batch.
	"""
	problems: list[str] = []
	if not spec.runnable:
		return [f"{spec.title} does not run"]
	pending = pending_ports or set()

	def fed(port: str) -> bool:
		if port in pending:
			return True
		p = spec.input_port(port)
		if p is None:
			return False
		if p.type == "text":
			v = item.text_inputs.get(port)
			vals = v if isinstance(v, list) else [v]
			return any(isinstance(x, str) and x.strip() for x in vals)
		v = item.inputs.get(port)
		vals = v if isinstance(v, list) else [v]
		return any(isinstance(x, str) and x for x in vals)

	for port in spec.inputs:
		if not port.optional and not fed(port.name):
			problems.append(f"missing input: {port.label}")
		v = item.inputs.get(port.name)
		if isinstance(v, list) and len(v) > port.max:
			problems.append(f"too many cables on {port.label} (max {port.max})")
	if spec.require_any and not any(fed(p) for p in spec.require_any):
		labels = " or ".join(spec.input_port(p).label for p in spec.require_any if spec.input_port(p))
		problems.append(f"missing input: {labels}")
	unknown = set(item.inputs) | set(item.text_inputs)
	unknown -= {p.name for p in spec.inputs}
	if unknown:
		problems.append(f"unknown input ports: {', '.join(sorted(unknown))}")
	return problems


# --------------------------------------------------------------------------- handlers

Handler = Callable[["JobContext"], Awaitable["AssetDraft"]]


def _build_handlers() -> dict[str, Handler]:
	import os
	if os.environ.get("FORGE_STUB_MODE") == "1":
		from .placeholders import placeholder_handler
		return {s.type: placeholder_handler for s in CATALOGUE if s.runnable}
	from .handlers import REAL_HANDLERS
	from .placeholders import placeholder_handler
	return {s.type: REAL_HANDLERS.get(s.type, placeholder_handler) for s in CATALOGUE if s.runnable}


def get_handler(node_type: str) -> Handler | None:
	import os
	if os.environ.get("FORGE_STUB_MODE") == "1":
		from .placeholders import placeholder_handler
		return placeholder_handler if node_type in REGISTRY and REGISTRY[node_type].runnable else None
	return HANDLERS.get(node_type)


HANDLERS: dict[str, Handler] = _build_handlers()
