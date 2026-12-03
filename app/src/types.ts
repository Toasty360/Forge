export type PortType = 'text' | 'image' | '3d' | 'video';
export type NodeState = 'idle' | 'queued' | 'running' | 'done' | 'error' | 'stale';
export type JobState = 'queued' | 'running' | 'done' | 'error' | 'cancelled';
export type ExecutorName = 'mac' | 'colab' | 'none';
export type DefaultExecutor = 'mac' | 'colab';
export type AssetKind = 'image' | 'mesh' | 'rigged_mesh' | 'animated_mesh' | 'file' | 'view_set';
export type NodeGroup = 'Input' | '2D' | '3D' | 'Forge' | 'Notes';

export const PORT_COLOURS: Record<PortType, string> = {
  text: '#bf5af2',
  image: '#64d2ff',
  '3d': '#ff9f0a',
  video: '#ff375f',
};

export interface PortSpec {
  name: string;
  label: string;
  type: PortType;
  optional: boolean;
  multi: boolean;
  max: number;
}

export interface PropOption {
  value: string | number;
  label: string;
  note?: string | null;
}

export interface ConditionSpec {
  props?: Record<string, unknown>;
  input_kind_in?: { port: string; kinds: string[] };
  input_kind_not_in?: { port: string; kinds: string[] };
}

export interface PropSpec {
  key: string;
  label: string;
  kind: 'text' | 'textarea' | 'select' | 'slider' | 'int' | 'number' | 'bool' | 'list' | 'button' | 'segmented';
  default: unknown;
  options?: PropOption[] | null;
  min?: number | null;
  max?: number | null;
  step?: number | null;
  help?: string | null;
  nullable?: boolean;
  enabled_when?: ConditionSpec | null;
  disabled_note?: string | null;
  disabled?: boolean;
  affects_output?: boolean;
  supports_handles?: boolean;
}

export interface NodeSpec {
  type: string;
  title: string;
  group: NodeGroup;
  category: 'input' | 'generation' | '3d' | 'note';
  description: string;
  inputs: PortSpec[];
  outputs: PortSpec[];
  executor: 'mac' | 'colab' | 'either' | 'none';
  executor_property?: string | null;
  executor_map?: { property: string; map: Record<string, 'mac' | 'colab'> } | null;
  runnable: boolean;
  resource: 'gpu' | 'light' | 'instant';
  output_kind: string;
  require_any?: string[] | null;
  properties: PropSpec[];
  recommend: Array<{ when: ConditionSpec; set: Record<string, unknown> }>;
  warnings: Array<{ when: ConditionSpec; text: string }>;
  run_label: string;
  width: number;
  default_properties: Record<string, unknown>;
}

export interface CanvasNodeData {
  id: string;
  type: string;
  title: string;
  position: { x: number; y: number };
  properties: Record<string, unknown>;
  state: NodeState;
  history: string[];
  selected_history: number;
  comment: string | null;
  group_id: string | null;
  error?: string | null;
  // Runtime-only UI hints (not relied upon across restarts)
  last_duration_s?: number | null;
  last_executor?: ExecutorName | null;
  progress?: number | null;
  stage?: string | null;
  active_job_id?: string | null;
}

export interface CanvasEdgeData {
  id: string;
  source: string;
  source_port: string;
  target: string;
  target_port: string;
}

export interface CanvasGroupData {
  id: string;
  title: string;
  node_ids: string[];
  collapsed: boolean;
}

export interface LibraryEntry {
  handle: string;
  kind: 'style' | 'character';
  description: string;
  reference_asset_ids: string[];
}

export interface ProjectInfo {
  id: string;
  name: string;
  created_at: string;
  default_executor: DefaultExecutor;
}

export interface CanvasDoc {
  schema_version: 1;
  project: ProjectInfo;
  nodes: CanvasNodeData[];
  edges: CanvasEdgeData[];
  groups: CanvasGroupData[];
  library: LibraryEntry[];
  viewport?: { x: number; y: number; zoom: number } | null;
}

export interface ProjectSummary {
  project_id: string;
  name: string;
  path: string;
  created_at: string;
  updated_at: string;
  node_count: number;
  asset_count: number;
}

export interface AssetRecord {
  asset_id: string;
  kind: AssetKind;
  path: string;
  thumb_path: string | null;
  produced_by_node: string | null;
  created_at: string;
  name: string;
  project_id: string;
  meta: Record<string, unknown>;
}

export interface TemplateInfo {
  id: string;
  name: string;
  description: string;
  default_executor: DefaultExecutor;
  outcomes: string[];
  node_count: number;
  preview_nodes: string[];
  graph: {
    nodes: CanvasNodeData[];
    edges: CanvasEdgeData[];
    groups: CanvasGroupData[];
  };
}

export interface JobRecord {
  job_id: string;
  project_id: string;
  node_id: string;
  node_type: string;
  title: string;
  executor: ExecutorName;
  state: JobState;
  batch_id: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  progress: number | null;
  stage: string | null;
  error: string | null;
  asset_id: string | null;
  log_path: string;
}

export interface JobDetail extends JobRecord {
  log_tail: string[];
}

export interface ColabStatus {
  installed: boolean;
  connected: boolean;
  runtime: string | null;
  session_warm: boolean;
  current_job: string | null;
  session_job_count: number;
  balance: string;
  message: string | null;
}

export interface Settings {
  default_executor: DefaultExecutor;
  colab_units_grant_date: string | null;
  colab_units_granted: number | null;
  export_format: 'glb' | 'fbx' | 'obj';
  export_folder: string;
}

export interface HealthResponse {
  status: string;
  version: string;
  pipeline_present: boolean;
}

export type JobWsEvent =
  | { type: 'queued'; job: JobRecord }
  | { type: 'progress'; job_id: string; project_id: string; node_id: string; percent: number | null; stage: string | null; executor?: ExecutorName }
  | { type: 'log'; job_id: string; project_id: string; node_id: string; line: string }
  | { type: 'done'; job_id: string; project_id: string; node_id: string; executor: ExecutorName; asset_id: string; asset: AssetRecord; started_at?: string; finished_at?: string }
  | { type: 'error'; job_id: string; project_id: string; node_id: string; message: string; log_tail: string[] }
  | { type: 'cancelled'; job_id: string; project_id: string; node_id: string; reason?: string };

export interface RunItemPayload {
  project_id: string;
  node_id: string;
  node_type: string;
  title?: string;
  properties: Record<string, unknown>;
  inputs: Record<string, string | Array<string | null> | null>;
  text_inputs: Record<string, string | string[]>;
  input_sources: Record<string, Array<string | null>>;
  references: string[];
  state?: NodeState;
}
