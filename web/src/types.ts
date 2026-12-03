export interface EnvInfo {
  workspace: string;
  workspaceName: string;
  pipelineRoot?: string;
  hasBlender: boolean;
  blenderPath: string;
  hasGen3d: boolean;
  hasFit: boolean;
  hasRig: boolean;
  hasWings: boolean;
  hasHy3d: boolean;
  hasMflux: boolean;
  hasMfluxEdit?: boolean;
  hasAgy?: boolean;
  hasColab?: boolean;
  hasMeshTools?: boolean;
  importCount: number;
}

export interface StageFlags {
  image: boolean;
  shape: boolean;
  paint: boolean;
  fitted: boolean;
  joints: boolean;
  rigged: boolean;
  staged: boolean;
}

export interface AssetSummary {
  id: string;
  name: string;
  category: 'generated' | 'props';
  modelCount: number;
  imageCount: number;
  defaultModel: string | null;
  defaultImage: string | null;
  hasJoints: boolean;
  stages: StageFlags;
  mtime: number;
}

export interface ModelFile {
  relPath: string;
  name: string;
  ext: string;
  sizeBytes: number;
  mtime: number;
}

export interface ImageFile {
  relPath: string;
  name: string;
  sizeBytes: number;
}

export interface JointEntry {
  parent: string;
  pivot: [number, number, number];
}

export interface PartEntry {
  center: [number, number, number];
}

export type ChainKind = 'tail' | 'neck' | 'spider' | 'cloth' | 'tendril' | 'tongue' | 'hair' | 'limb';

export interface RigChain {
  id: string;
  name: string;
  parent: string;
  kind: ChainKind;
  points: [number, number, number][];
  radius: number;
  isolate: boolean;
  mirrorLR: boolean;
}

export interface RigidZone {
  id: string;
  name: string;
  bone: string;
  center: [number, number, number];
  radius: number;
}

export interface RigOptions {
  weights?: 'auto' | 'heat' | 'unirig' | 'distance';
  armSpread?: number;
  lowerArms?: boolean;
  smoothRepeats?: number;
  mirrorLR?: boolean;
  unirigGlb?: string;
}

export interface JointsData {
  joints: Record<string, JointEntry>;
  parts?: Record<string, PartEntry>;
  chains?: RigChain[];
  rigidZones?: RigidZone[];
  options?: RigOptions;
  tail?: Record<string, unknown>;
}

export type RigTemplateId = 'from_model' | 'r15' | 'floater' | 'hopper' | 'spider' | 'custom';
export type RigToolMode = 'none' | 'joints' | 'add_joint' | 'draw_chain' | 'pin_zone' | 'pose';
export type LiveAnimPreset = 'rest' | 'idle' | 'walk' | 'run' | 'swipe' | 'hover' | 'hop' | 'custom' | 'library';

export interface AnimLibraryEntry {
  id: string;
  name: string;
  file: string;
  source: 'mixamo' | 'local';
  category: string;
  horror: boolean;
  frames: number;
  cached: boolean;
}

export interface PlayableR15Clip {
  clipId: string;
  name: string;
  source?: string;
  fps: number;
  frameCount?: number;
  duration: number;
  restPose?: 'tpose' | 'apose';
  bones: string[];
  frames: number[][][];
}

export interface RigKeyframe {
  id: string;
  time: number;
  poses: Record<string, [number, number, number]>;
}

export interface ImportFile {
  name: string;
  sizeBytes: number;
  mtime: number;
}

export interface AnimClipFile {
  relPath: string;
  name: string;
  ext?: string;
  folder?: string;
  sizeBytes: number;
  mtime: number;
}

export interface AnimationsInventory {
  anims: AnimClipFile[];
  mixamo: AnimClipFile[];
}

export interface AssetDetail {
  id: string;
  name: string;
  path: string;
  models: ModelFile[];
  images: ImageFile[];
  jointsPath: string | null;
  joints: JointsData | null;
  unirigGlb: string | null;
  importFiles: ImportFile[];
}

export interface JobSummary {
  id: string;
  stage: string;
  assetName: string;
  label: string;
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled';
  progress?: number;
  outputModel?: string | null;
  createdAt: number;
  startedAt: number | null;
  finishedAt: number | null;
  elapsedSec: number | null;
  returnCode: number | null;
  error: string | null;
  logTail: string[];
  logCount: number;
}

export interface JobDetail extends JobSummary {
  cmd: string[];
  params: Record<string, unknown>;
  logs: string[];
}

export interface MeshStats {
  triangles: number;
  vertices: number;
  meshes: number;
  materials: number;
  size: [number, number, number];
  minY: number;
  maxY: number;
  hasSkeleton: boolean;
  boneCount: number;
  boneNames?: string[];
  boneParents?: Record<string, string>;
  animationClips: string[];
}

export interface AgyToolActivity {
  stepIndex: number;
  name: string;
  state: string;
}

export interface AgyMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  tools?: AgyToolActivity[];
  status?: 'streaming' | 'done' | 'error';
  error?: string;
  durationSec?: number;
  ts: number;
}

export interface AgyState {
  available: boolean;
  conversationId: string | null;
  model: string;
  busy: boolean;
  messages: AgyMessage[];
}

export interface AgyModelInfo {
  id: string;
  label: string;
}

export type ShadingMode = 'lit' | 'clay' | 'wireframe' | 'backface' | 'weights';
export type CameraPreset = 'front' | 'back' | 'left' | 'right' | 'threeQuarter' | 'top' | 'fit';
export type InspectorTab = 'inspect' | 'image' | 'generate' | 'fit' | 'meshtools' | 'rig' | 'anim' | 'studio';
export type ComputeMode = 'hybrid' | 'local' | 'colab';

export interface AuditCheck {
  id: string;
  group: string;
  label: string;
  status: 'pass' | 'warn' | 'fail' | 'info';
  value: string;
  detail: string;
  fix: string | null;
}

export interface AuditReport {
  preset: string;
  file: string;
  checks: AuditCheck[];
  summary: { pass: number; warn: number; fail: number; info?: number };
  stats: Record<string, unknown>;
}

export interface ColabStatus {
  available: boolean;
  cliPath?: string;
  sessions: string[];
  sessionsRaw?: string;
  computeUnits: number | null;
  usageText?: string;
}

export interface AutopilotItemState {
  name: string;
  prompt: string;
  image: string;
  kind: 'character' | 'prop';
  height: number;
  tris: number;
  status: 'queued' | 'running' | 'done' | 'failed';
  stage: string;
  progress: number;
  outputModel: string | null;
  audit: { pass: number; warn: number; fail: number } | null;
  error: string | null;
}

export interface AutopilotRun {
  id: string;
  status: 'running' | 'cancelling' | 'done' | 'done_with_errors' | 'failed' | 'cancelled';
  computeMode: ComputeMode;
  gpu: string;
  autoStopColab: boolean;
  createdAt: number;
  finishedAt: number | null;
  currentStage: string;
  items: AutopilotItemState[];
  logs: string[];
}
