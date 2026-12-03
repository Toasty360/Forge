import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { api, connectJobsSocket, resolveEnginePort } from '../api';
import {
  canConnect,
  evaluateCondition,
  extractLibraryReferences,
  getDownstreamNodeIds,
  getInputAssetKinds,
  getSelectedAssetId,
} from '../canvas/edges';
import { autoArrangeNodes } from '../canvas/layout';
import { scheduleMeshThumbnail } from '../viewer/thumbRenderer';
import type {
  AssetRecord,
  CanvasDoc,
  CanvasEdgeData,
  CanvasGroupData,
  CanvasNodeData,
  ColabStatus,
  DefaultExecutor,
  HealthResponse,
  JobRecord,
  JobWsEvent,
  LibraryEntry,
  NodeSpec,
  ProjectSummary,
  RunItemPayload,
  Settings,
  TemplateInfo,
} from '../types';

const LAST_PROJECT_KEY = 'forge_v2_last_project_id';
const UNDO_LIMIT = 50;

interface UndoSnapshot {
  nodes: CanvasNodeData[];
  edges: CanvasEdgeData[];
  groups: CanvasGroupData[];
}

export type ViewerOverlay =
  | { kind: 'asset'; assetId: string; nodeId?: string }
  | { kind: 'text'; nodeId: string }
  | null;

export interface CompareOverlay {
  nodeId: string;
  leftAssetId: string;
  rightAssetId: string;
}

export interface ForgeContextValue {
  ready: boolean;
  engineOnline: boolean;
  health: HealthResponse | null;
  specs: Record<string, NodeSpec>;
  specList: NodeSpec[];
  templates: TemplateInfo[];
  projects: ProjectSummary[];
  settings: Settings;
  colab: ColabStatus | null;

  canvas: CanvasDoc | null;
  assets: Record<string, AssetRecord>;
  thumbVersions: Record<string, string>;
  jobs: Record<string, JobRecord>;
  jobOrder: string[];
  jobLogs: Record<string, string[]>;

  selectedNodeIds: string[];
  selectedEdgeIds: string[];
  setSelectedNodeIds: (ids: string[]) => void;
  setSelectedEdgeIds: (ids: string[]) => void;

  saveState: 'idle' | 'saving' | 'saved' | 'error';
  savedAt: string | null;
  canUndo: boolean;
  canRedo: boolean;
  undo: () => void;
  redo: () => void;

  // Project lifecycle
  createProject: (opts: { name?: string; templateId?: string | null; defaultExecutor?: DefaultExecutor }) => Promise<void>;
  openProject: (projectId: string) => Promise<void>;
  renameProject: (name: string) => Promise<void>;
  updateProjectExecutor: (executor: DefaultExecutor) => Promise<void>;
  applyTemplate: (templateId: string, mode: 'replace' | 'append') => void;

  // Graph mutations
  addNode: (type: string, position: { x: number; y: number }, extra?: Partial<CanvasNodeData>) => CanvasNodeData | null;
  addNodeFromPort: (sourceNodeId: string, sourcePort: string, targetType: string) => CanvasNodeData | null;
  connectPorts: (source: string, sourcePort: string, target: string, targetPort: string) => boolean;
  removeEdges: (edgeIds: string[]) => void;
  removeNodes: (nodeIds: string[]) => void;
  duplicateNode: (nodeId: string) => void;
  moveNodes: (updates: Array<{ id: string; position: { x: number; y: number } }>, recordUndo: boolean) => void;
  renameNode: (nodeId: string, title: string) => void;
  updateNodeProperty: (nodeId: string, key: string, value: unknown) => void;
  setSelectedHistory: (nodeId: string, index: number) => void;
  setNodeComment: (nodeId: string, comment: string | null) => void;
  groupSelection: () => void;
  toggleGroupCollapse: (groupId: string) => void;
  renameGroup: (groupId: string, title: string) => void;
  ungroup: (groupId: string) => void;
  autoArrange: () => void;
  setViewport: (vp: { x: number; y: number; zoom: number }) => void;

  // Files / Gallery / Library
  importFilesOnCanvas: (files: File[], dropPos: { x: number; y: number }) => Promise<void>;
  importFileToNode: (nodeId: string, file: File) => Promise<void>;
  deleteAsset: (assetId: string) => Promise<void>;
  upsertLibraryEntry: (entry: LibraryEntry) => void;
  deleteLibraryEntry: (handle: string) => void;
  importLibraryRef: (handle: string, file: File) => Promise<AssetRecord | null>;
  appendNodeAsset: (nodeId: string, rec: AssetRecord) => void;

  // Execution
  runNode: (nodeId: string) => Promise<void>;
  runBatch: (nodeIds: string[]) => Promise<void>;
  cancelJob: (jobId: string) => Promise<void>;

  // Colab & Settings
  connectColab: () => Promise<void>;
  disconnectColab: () => Promise<void>;
  saveSettings: (s: Settings) => Promise<void>;

  // Overlays & navigation
  viewer: ViewerOverlay;
  setViewer: (v: ViewerOverlay) => void;
  compare: CompareOverlay | null;
  setCompare: (c: CompareOverlay | null) => void;
  homeOpen: boolean;
  setHomeOpen: (open: boolean) => void;
  settingsOpen: boolean;
  setSettingsOpen: (open: boolean) => void;
  logJobId: string | null;
  setLogJobId: (id: string | null) => void;
  commentNodeId: string | null;
  setCommentNodeId: (id: string | null) => void;
  jointEditor: { nodeId: string; assetId: string } | null;
  setJointEditor: (v: { nodeId: string; assetId: string } | null) => void;
  markEditorNodeId: string | null;
  setMarkEditorNodeId: (id: string | null) => void;
  locateRequest: { nodeId: string; nonce: number } | null;
  locateNode: (nodeId: string) => void;
  toast: string | null;
  showToast: (msg: string) => void;
}

const ForgeContext = createContext<ForgeContextValue | null>(null);

function makeId(prefix: string): string {
  return `${prefix}_${Math.random().toString(36).slice(2, 10)}`;
}

function formatTime(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toTimeString().slice(0, 8);
  } catch {
    return new Date().toTimeString().slice(0, 8);
  }
}

function cloneSnap(doc: CanvasDoc): UndoSnapshot {
  return {
    nodes: JSON.parse(JSON.stringify(doc.nodes)),
    edges: JSON.parse(JSON.stringify(doc.edges)),
    groups: JSON.parse(JSON.stringify(doc.groups)),
  };
}

function markDownstreamStale(
  nodes: CanvasNodeData[],
  edges: CanvasEdgeData[],
  changedIds: string[],
): CanvasNodeData[] {
  const downstream = getDownstreamNodeIds(edges, changedIds);
  if (downstream.size === 0) return nodes;
  return nodes.map((n) => (downstream.has(n.id) && n.state === 'done' ? { ...n, state: 'stale' } : n));
}

export const ForgeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [ready, setReady] = useState(false);
  const [engineOnline, setEngineOnline] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [specList, setSpecList] = useState<NodeSpec[]>([]);
  const [templates, setTemplates] = useState<TemplateInfo[]>([]);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [settings, setSettings] = useState<Settings>({
    default_executor: 'mac',
    colab_units_grant_date: null,
    colab_units_granted: 185,
    export_format: 'glb',
    export_folder: 'exports',
  });
  const [colab, setColab] = useState<ColabStatus | null>(null);

  const [canvas, setCanvas] = useState<CanvasDoc | null>(null);
  const [assets, setAssets] = useState<Record<string, AssetRecord>>({});
  const [thumbVersions, setThumbVersions] = useState<Record<string, string>>({});
  const [jobs, setJobs] = useState<Record<string, JobRecord>>({});
  const [jobOrder, setJobOrder] = useState<string[]>([]);
  const [jobLogs, setJobLogs] = useState<Record<string, string[]>>({});

  const [selectedNodeIds, setSelectedNodeIds] = useState<string[]>([]);
  const [selectedEdgeIds, setSelectedEdgeIds] = useState<string[]>([]);

  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
  const [savedAt, setSavedAt] = useState<string | null>(null);

  const [undoStack, setUndoStack] = useState<UndoSnapshot[]>([]);
  const [redoStack, setRedoStack] = useState<UndoSnapshot[]>([]);

  const [viewer, setViewer] = useState<ViewerOverlay>(null);
  const [compare, setCompare] = useState<CompareOverlay | null>(null);
  const [homeOpen, setHomeOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [logJobId, setLogJobId] = useState<string | null>(null);
  const [commentNodeId, setCommentNodeId] = useState<string | null>(null);
  const [jointEditor, setJointEditor] = useState<{ nodeId: string; assetId: string } | null>(null);
  const [markEditorNodeId, setMarkEditorNodeId] = useState<string | null>(null);
  const [locateRequest, setLocateRequest] = useState<{ nodeId: string; nonce: number } | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const canvasRef = useRef<CanvasDoc | null>(null);
  canvasRef.current = canvas;
  const specs = useMemo(() => Object.fromEntries(specList.map((s) => [s.type, s])), [specList]);
  const specsRef = useRef(specs);
  specsRef.current = specs;
  const assetsRef = useRef(assets);
  assetsRef.current = assets;

  const autosaveTimer = useRef<number | null>(null);
  const toastTimer = useRef<number | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 3200);
  }, []);

  const scheduleAutosave = useCallback((doc: CanvasDoc) => {
    setSaveState('saving');
    if (autosaveTimer.current) window.clearTimeout(autosaveTimer.current);
    autosaveTimer.current = window.setTimeout(async () => {
      const latest = canvasRef.current;
      if (!latest || latest.project.id !== doc.project.id) return;
      try {
        const res = await api.saveCanvas(latest.project.id, latest);
        setSaveState('saved');
        setSavedAt(formatTime(res.saved_at));
      } catch {
        setSaveState('error');
      }
    }, 800);
  }, []);

  const commitCanvas = useCallback(
    (updater: (prev: CanvasDoc) => CanvasDoc, opts?: { undoable?: boolean; autosave?: boolean }) => {
      const undoable = opts?.undoable ?? true;
      const autosave = opts?.autosave ?? true;
      setCanvas((prev) => {
        if (!prev) return prev;
        if (undoable) {
          const snap = cloneSnap(prev);
          setUndoStack((s) => [...s.slice(-(UNDO_LIMIT - 1)), snap]);
          setRedoStack([]);
        }
        const next = updater(prev);
        if (autosave) scheduleAutosave(next);
        return next;
      });
    },
    [scheduleAutosave],
  );

  const ensureThumbnails = useCallback((recs: AssetRecord[]) => {
    for (const rec of recs) {
      if ((rec.kind === 'mesh' || rec.kind === 'rigged_mesh' || rec.kind === 'animated_mesh') && !rec.thumb_path) {
        scheduleMeshThumbnail(rec.asset_id, String(rec.meta?.format ?? 'glb'), () => {
          setAssets((prev) => {
            const cur = prev[rec.asset_id];
            if (!cur) return prev;
            return { ...prev, [rec.asset_id]: { ...cur, thumb_path: `assets/${rec.asset_id}/thumb.png` } };
          });
          setThumbVersions((v) => ({ ...v, [rec.asset_id]: String(Date.now()) }));
        });
      }
    }
  }, []);

  const openProject = useCallback(
    async (projectId: string) => {
      const [doc, assetList, jobList] = await Promise.all([
        api.loadProject(projectId),
        api.listAssets(projectId),
        api.listJobs(projectId),
      ]);
      setCanvas(doc);
      const aMap: Record<string, AssetRecord> = {};
      for (const a of assetList) aMap[a.asset_id] = a;
      setAssets(aMap);
      ensureThumbnails(assetList);

      const jMap: Record<string, JobRecord> = {};
      const jOrd: string[] = [];
      for (const j of jobList) {
        jMap[j.job_id] = j;
        jOrd.push(j.job_id);
      }
      setJobs(jMap);
      setJobOrder(jOrd);
      setUndoStack([]);
      setRedoStack([]);
      setSelectedNodeIds([]);
      setSelectedEdgeIds([]);
      setSaveState('saved');
      setSavedAt(formatTime(new Date().toISOString()));
      setHomeOpen(false);
      localStorage.setItem(LAST_PROJECT_KEY, projectId);
    },
    [ensureThumbnails],
  );

  // Initial bootstrap: resolve port, wait for /health, load catalogue & last project
  useEffect(() => {
    let cancelled = false;
    (async () => {
      await resolveEnginePort();
      let h: HealthResponse | null = null;
      for (let i = 0; i < 40; i++) {
        try {
          h = await api.health();
          break;
        } catch {
          await new Promise((r) => setTimeout(r, 250));
        }
      }
      if (cancelled) return;
      if (!h) {
        setEngineOnline(false);
        setReady(true);
        return;
      }
      setHealth(h);
      setEngineOnline(true);

      const [nodeSpecs, tplList, projList, cfg, colabSt] = await Promise.all([
        api.nodes(),
        api.templates(),
        api.listProjects(),
        api.getSettings(),
        api.colabStatus(),
      ]);
      if (cancelled) return;
      setSpecList(nodeSpecs);
      setTemplates(tplList);
      setProjects(projList);
      setSettings(cfg);
      setColab(colabSt);

      const lastId = localStorage.getItem(LAST_PROJECT_KEY);
      if (lastId && projList.some((p) => p.project_id === lastId)) {
        await openProject(lastId);
      } else {
        setHomeOpen(true);
      }
      setReady(true);
    })();
    return () => {
      cancelled = true;
    };
  }, [openProject]);

  // WebSocket stream for job events (spec section 9 & 10.2)
  useEffect(() => {
    if (!engineOnline) return;
    const disconnect = connectJobsSocket(
      (ev: JobWsEvent) => {
        if (ev.type === 'queued') {
          const j = ev.job;
          setJobs((prev) => ({ ...prev, [j.job_id]: j }));
          setJobOrder((prev) => (prev.includes(j.job_id) ? prev : [...prev, j.job_id]));
          setCanvas((prev) => {
            if (!prev || prev.project.id !== j.project_id) return prev;
            return {
              ...prev,
              nodes: prev.nodes.map((n) =>
                n.id === j.node_id ? { ...n, state: 'queued', active_job_id: j.job_id, error: null } : n,
              ),
            };
          });
          return;
        }

        if (ev.type === 'progress') {
          setJobs((prev) => {
            const cur = prev[ev.job_id];
            if (!cur) return prev;
            return {
              ...prev,
              [ev.job_id]: {
                ...cur,
                state: 'running',
                progress: ev.percent ?? cur.progress,
                stage: ev.stage ?? cur.stage,
              },
            };
          });
          setCanvas((prev) => {
            if (!prev || prev.project.id !== ev.project_id) return prev;
            return {
              ...prev,
              nodes: prev.nodes.map((n) =>
                n.id === ev.node_id
                  ? {
                      ...n,
                      state: 'running',
                      active_job_id: ev.job_id,
                      progress: ev.percent,
                      stage: ev.stage,
                      last_executor: ev.executor ?? n.last_executor,
                    }
                  : n,
              ),
            };
          });
          return;
        }

        if (ev.type === 'log') {
          setJobLogs((prev) => ({
            ...prev,
            [ev.job_id]: [...(prev[ev.job_id] ?? []).slice(-300), ev.line],
          }));
          return;
        }

        if (ev.type === 'done') {
          const rec = ev.asset;
          setAssets((prev) => ({ ...prev, [rec.asset_id]: rec }));
          ensureThumbnails([rec]);
          let dur: number | null = null;
          if (ev.started_at && ev.finished_at) {
            dur = Math.max(0.1, (new Date(ev.finished_at).getTime() - new Date(ev.started_at).getTime()) / 1000);
          }
          setJobs((prev) => {
            const cur = prev[ev.job_id];
            if (!cur) return prev;
            return { ...prev, [ev.job_id]: { ...cur, state: 'done', progress: 100, stage: 'Done', asset_id: ev.asset_id } };
          });
          // Generation results are NOT undoable (spec section 5.3)
          setCanvas((prev) => {
            if (!prev || prev.project.id !== ev.project_id) return prev;
            const updatedNodes = prev.nodes.map((n) => {
              if (n.id !== ev.node_id) return n;
              const nextHist = [...n.history, ev.asset_id];
              return {
                ...n,
                state: 'done' as const,
                history: nextHist,
                selected_history: nextHist.length - 1,
                error: null,
                progress: 100,
                stage: 'Done',
                active_job_id: null,
                last_duration_s: dur,
                last_executor: ev.executor,
              };
            });
            const propagated = markDownstreamStale(updatedNodes, prev.edges, [ev.node_id]);
            const nextDoc = { ...prev, nodes: propagated };
            scheduleAutosave(nextDoc);
            return nextDoc;
          });
          api.colabStatus().then(setColab).catch(() => {});
          return;
        }

        if (ev.type === 'error') {
          setJobs((prev) => {
            const cur = prev[ev.job_id];
            if (!cur) return prev;
            return { ...prev, [ev.job_id]: { ...cur, state: 'error', error: ev.message } };
          });
          setCanvas((prev) => {
            if (!prev || prev.project.id !== ev.project_id) return prev;
            const nextDoc = {
              ...prev,
              nodes: prev.nodes.map((n) =>
                n.id === ev.node_id ? { ...n, state: 'error' as const, error: ev.message, active_job_id: null } : n,
              ),
            };
            scheduleAutosave(nextDoc);
            return nextDoc;
          });
          return;
        }

        if (ev.type === 'cancelled') {
          setJobs((prev) => {
            const cur = prev[ev.job_id];
            if (!cur) return prev;
            return { ...prev, [ev.job_id]: { ...cur, state: 'cancelled', error: ev.reason ?? 'Cancelled' } };
          });
          setCanvas((prev) => {
            if (!prev || prev.project.id !== ev.project_id) return prev;
            const nextDoc = {
              ...prev,
              nodes: prev.nodes.map((n) =>
                n.id === ev.node_id
                  ? {
                      ...n,
                      state: n.history.length > 0 ? ('stale' as const) : ('idle' as const),
                      error: null,
                      active_job_id: null,
                    }
                  : n,
              ),
            };
            scheduleAutosave(nextDoc);
            return nextDoc;
          });
        }
      },
      () => {
        // Resync on reconnect (spec section 10.2)
        const cur = canvasRef.current;
        if (cur) {
          openProject(cur.project.id).catch(() => {});
        }
      },
    );
    return disconnect;
  }, [engineOnline, ensureThumbnails, openProject, scheduleAutosave]);

  const undo = useCallback(() => {
    setUndoStack((stack) => {
      if (stack.length === 0) return stack;
      const snap = stack[stack.length - 1];
      setCanvas((prev) => {
        if (!prev) return prev;
        setRedoStack((r) => [...r.slice(-(UNDO_LIMIT - 1)), cloneSnap(prev)]);
        const next = { ...prev, nodes: snap.nodes, edges: snap.edges, groups: snap.groups };
        scheduleAutosave(next);
        return next;
      });
      return stack.slice(0, -1);
    });
  }, [scheduleAutosave]);

  const redo = useCallback(() => {
    setRedoStack((stack) => {
      if (stack.length === 0) return stack;
      const snap = stack[stack.length - 1];
      setCanvas((prev) => {
        if (!prev) return prev;
        setUndoStack((u) => [...u.slice(-(UNDO_LIMIT - 1)), cloneSnap(prev)]);
        const next = { ...prev, nodes: snap.nodes, edges: snap.edges, groups: snap.groups };
        scheduleAutosave(next);
        return next;
      });
      return stack.slice(0, -1);
    });
  }, [scheduleAutosave]);

  // ---------------------------------------------------------------- project actions

  const createProject = useCallback(
    async (opts: { name?: string; templateId?: string | null; defaultExecutor?: DefaultExecutor }) => {
      const res = await api.createProject({
        name: opts.name,
        template_id: opts.templateId ?? null,
        default_executor: opts.defaultExecutor ?? settings.default_executor,
      });
      const list = await api.listProjects();
      setProjects(list);
      await openProject(res.project_id);
    },
    [openProject, settings.default_executor],
  );

  const renameProject = useCallback(async (name: string) => {
    const cur = canvasRef.current;
    if (!cur || !name.trim()) return;
    const updated = await api.patchProject(cur.project.id, { name: name.trim() });
    setCanvas((prev) => (prev ? { ...prev, project: updated.project } : prev));
    api.listProjects().then(setProjects).catch(() => {});
  }, []);

  const updateProjectExecutor = useCallback(async (executor: DefaultExecutor) => {
    const cur = canvasRef.current;
    if (!cur) return;
    const updated = await api.patchProject(cur.project.id, { default_executor: executor });
    setCanvas((prev) => (prev ? { ...prev, project: updated.project } : prev));
  }, []);

  const applyTemplate = useCallback(
    (templateId: string, mode: 'replace' | 'append') => {
      const tpl = templates.find((t) => t.id === templateId);
      if (!tpl) return;
      commitCanvas((prev) => {
        const prefix = `${makeId('t')}_`;
        let offsetX = 0;
        if (mode === 'append' && prev.nodes.length > 0) {
          offsetX = Math.max(...prev.nodes.map((n) => n.position.x + (specsRef.current[n.type]?.width ?? 260))) + 120;
        }
        const newNodes = tpl.graph.nodes.map((n) => ({
          ...JSON.parse(JSON.stringify(n)),
          id: `${prefix}${n.id}`,
          position: { x: n.position.x + offsetX, y: n.position.y },
        }));
        const newEdges = tpl.graph.edges.map((e) => ({
          ...e,
          id: `${prefix}${e.id}`,
          source: `${prefix}${e.source}`,
          target: `${prefix}${e.target}`,
        }));
        return {
          ...prev,
          nodes: mode === 'replace' ? newNodes : [...prev.nodes, ...newNodes],
          edges: mode === 'replace' ? newEdges : [...prev.edges, ...newEdges],
          groups: mode === 'replace' ? [] : prev.groups,
        };
      });
      showToast(`Loaded template: ${tpl.name}`);
    },
    [commitCanvas, showToast, templates],
  );

  // ---------------------------------------------------------------- graph mutations

  const addNode = useCallback(
    (type: string, position: { x: number; y: number }, extra?: Partial<CanvasNodeData>): CanvasNodeData | null => {
      const spec = specsRef.current[type];
      if (!spec) return null;
      const node: CanvasNodeData = {
        id: makeId('n'),
        type,
        title: spec.title,
        position: { x: Math.round(position.x), y: Math.round(position.y) },
        properties: { ...spec.default_properties },
        state: 'idle',
        history: [],
        selected_history: -1,
        comment: null,
        group_id: null,
        ...extra,
      };
      commitCanvas((prev) => ({ ...prev, nodes: [...prev.nodes, node] }));
      setSelectedNodeIds([node.id]);
      return node;
    },
    [commitCanvas],
  );

  const addNodeFromPort = useCallback(
    (sourceNodeId: string, sourcePort: string, targetType: string): CanvasNodeData | null => {
      const cur = canvasRef.current;
      if (!cur) return null;
      const src = cur.nodes.find((n) => n.id === sourceNodeId);
      const srcSpec = src ? specsRef.current[src.type] : undefined;
      const dstSpec = specsRef.current[targetType];
      if (!src || !srcSpec || !dstSpec) return null;
      const outPort = srcSpec.outputs.find((p) => p.name === sourcePort);
      if (!outPort) return null;
      const inPort = dstSpec.inputs.find((p) => p.type === outPort.type);
      if (!inPort) return null;

      const node: CanvasNodeData = {
        id: makeId('n'),
        type: targetType,
        title: dstSpec.title,
        position: { x: Math.round(src.position.x + srcSpec.width + 80), y: Math.round(src.position.y) },
        properties: { ...dstSpec.default_properties },
        state: 'idle',
        history: [],
        selected_history: -1,
        comment: null,
        group_id: null,
      };
      const edge: CanvasEdgeData = {
        id: makeId('e'),
        source: sourceNodeId,
        source_port: sourcePort,
        target: node.id,
        target_port: inPort.name,
      };
      commitCanvas((prev) => ({
        ...prev,
        nodes: [...prev.nodes, node],
        edges: [...prev.edges, edge],
      }));
      setSelectedNodeIds([node.id]);
      return node;
    },
    [commitCanvas],
  );

  const connectPorts = useCallback(
    (source: string, sourcePort: string, target: string, targetPort: string): boolean => {
      const cur = canvasRef.current;
      if (!cur) return false;
      if (!canConnect(cur.nodes, cur.edges, specsRef.current, source, sourcePort, target, targetPort)) {
        return false; // silent refusal (spec section 5.2)
      }
      const dstNode = cur.nodes.find((n) => n.id === target);
      const dstSpec = dstNode ? specsRef.current[dstNode.type] : undefined;
      const inPort = dstSpec?.inputs.find((p) => p.name === targetPort);

      commitCanvas((prev) => {
        // Connecting to an occupied single input replaces the existing cable
        let nextEdges = prev.edges;
        if (inPort && !inPort.multi) {
          nextEdges = nextEdges.filter((e) => !(e.target === target && e.target_port === targetPort));
        }
        const edge: CanvasEdgeData = {
          id: makeId('e'),
          source,
          source_port: sourcePort,
          target,
          target_port: targetPort,
        };
        const updatedEdges = [...nextEdges, edge];
        const nextNodes = markDownstreamStale(prev.nodes, updatedEdges, [source]);
        return { ...prev, nodes: nextNodes, edges: updatedEdges };
      });
      return true;
    },
    [commitCanvas],
  );

  const removeEdges = useCallback(
    (edgeIds: string[]) => {
      if (edgeIds.length === 0) return;
      const idSet = new Set(edgeIds);
      commitCanvas((prev) => {
        const removed = prev.edges.filter((e) => idSet.has(e.id));
        const remaining = prev.edges.filter((e) => !idSet.has(e.id));
        const affected = removed.map((e) => e.target);
        const nodesWithDirect = prev.nodes.map((n) =>
          affected.includes(n.id) && n.state === 'done' ? { ...n, state: 'stale' as const } : n,
        );
        const propagated = markDownstreamStale(nodesWithDirect, remaining, affected);
        return { ...prev, nodes: propagated, edges: remaining };
      });
      setSelectedEdgeIds((s) => s.filter((id) => !idSet.has(id)));
    },
    [commitCanvas],
  );

  const removeNodes = useCallback(
    (nodeIds: string[]) => {
      if (nodeIds.length === 0) return;
      const idSet = new Set(nodeIds);
      commitCanvas((prev) => {
        const downstream = getDownstreamNodeIds(prev.edges, nodeIds);
        const remainingNodes = prev.nodes
          .filter((n) => !idSet.has(n.id))
          .map((n) => (downstream.has(n.id) && n.state === 'done' ? { ...n, state: 'stale' as const } : n));
        const remainingEdges = prev.edges.filter((e) => !idSet.has(e.source) && !idSet.has(e.target));
        const remainingGroups = prev.groups
          .map((g) => ({ ...g, node_ids: g.node_ids.filter((nid) => !idSet.has(nid)) }))
          .filter((g) => g.node_ids.length > 0);
        return { ...prev, nodes: remainingNodes, edges: remainingEdges, groups: remainingGroups };
      });
      setSelectedNodeIds((s) => s.filter((id) => !idSet.has(id)));
    },
    [commitCanvas],
  );

  const duplicateNode = useCallback(
    (nodeId: string) => {
      const cur = canvasRef.current;
      const orig = cur?.nodes.find((n) => n.id === nodeId);
      if (!orig) return;
      const copy: CanvasNodeData = {
        ...JSON.parse(JSON.stringify(orig)),
        id: makeId('n'),
        title: `${orig.title} copy`,
        position: { x: orig.position.x + 40, y: orig.position.y + 40 },
        state: 'idle',
        history: [],
        selected_history: -1,
        group_id: null,
      };
      commitCanvas((prev) => ({ ...prev, nodes: [...prev.nodes, copy] }));
      setSelectedNodeIds([copy.id]);
    },
    [commitCanvas],
  );

  const moveNodes = useCallback(
    (updates: Array<{ id: string; position: { x: number; y: number } }>, recordUndo: boolean) => {
      const map = new Map(updates.map((u) => [u.id, u.position]));
      commitCanvas(
        (prev) => ({
          ...prev,
          nodes: prev.nodes.map((n) => {
            const pos = map.get(n.id);
            return pos ? { ...n, position: { x: Math.round(pos.x), y: Math.round(pos.y) } } : n;
          }),
        }),
        { undoable: recordUndo, autosave: true },
      );
    },
    [commitCanvas],
  );

  const renameNode = useCallback(
    (nodeId: string, title: string) => {
      // Title does NOT affect output -> never marks downstream stale (spec section 9)
      commitCanvas((prev) => ({
        ...prev,
        nodes: prev.nodes.map((n) => (n.id === nodeId ? { ...n, title: title.trim() || n.title } : n)),
      }));
    },
    [commitCanvas],
  );

  const updateNodeProperty = useCallback(
    (nodeId: string, key: string, value: unknown) => {
      commitCanvas((prev) => {
        const target = prev.nodes.find((n) => n.id === nodeId);
        if (!target) return prev;
        const spec = specsRef.current[target.type];
        const propSpec = spec?.properties.find((p) => p.key === key);
        const affects = propSpec?.affects_output !== false;

        let nextProps = { ...target.properties, [key]: value };
        // Apply recommendation rules (e.g., quality=hq -> preselect executor=colab)
        if (spec?.recommend && key !== 'executor') {
          const inKinds = getInputAssetKinds(target, prev.nodes, prev.edges, assetsRef.current);
          for (const rule of spec.recommend) {
            if (evaluateCondition(rule.when, nextProps, inKinds)) {
              nextProps = { ...nextProps, ...rule.set };
            }
          }
        }

        let nextNodes = prev.nodes.map((n) => {
          if (n.id !== nodeId) return n;
          return {
            ...n,
            properties: nextProps,
            state: affects && n.state === 'done' && spec?.runnable ? ('stale' as const) : n.state,
          };
        });
        if (affects) {
          nextNodes = markDownstreamStale(nextNodes, prev.edges, [nodeId]);
        }
        return { ...prev, nodes: nextNodes };
      });
    },
    [commitCanvas],
  );

  const setSelectedHistory = useCallback(
    (nodeId: string, index: number) => {
      commitCanvas(
        (prev) => {
          const nextNodes = prev.nodes.map((n) => {
            if (n.id !== nodeId) return n;
            const clamped = Math.max(0, Math.min(index, n.history.length - 1));
            return { ...n, selected_history: clamped };
          });
          // Downstream nodes consume the currently selected history item -> mark them stale
          return { ...prev, nodes: markDownstreamStale(nextNodes, prev.edges, [nodeId]) };
        },
        { undoable: false, autosave: true },
      );
    },
    [commitCanvas],
  );

  const setNodeComment = useCallback(
    (nodeId: string, comment: string | null) => {
      const cleaned = comment && comment.trim() ? comment.trim() : null;
      commitCanvas((prev) => ({
        ...prev,
        nodes: prev.nodes.map((n) => (n.id === nodeId ? { ...n, comment: cleaned } : n)),
      }));
    },
    [commitCanvas],
  );

  const groupSelection = useCallback(() => {
    if (selectedNodeIds.length === 0) return;
    const gid = makeId('g');
    commitCanvas((prev) => ({
      ...prev,
      groups: [...prev.groups, { id: gid, title: `Group ${prev.groups.length + 1}`, node_ids: [...selectedNodeIds], collapsed: false }],
      nodes: prev.nodes.map((n) => (selectedNodeIds.includes(n.id) ? { ...n, group_id: gid } : n)),
    }));
  }, [commitCanvas, selectedNodeIds]);

  const toggleGroupCollapse = useCallback(
    (groupId: string) => {
      commitCanvas((prev) => ({
        ...prev,
        groups: prev.groups.map((g) => (g.id === groupId ? { ...g, collapsed: !g.collapsed } : g)),
      }));
    },
    [commitCanvas],
  );

  const renameGroup = useCallback(
    (groupId: string, title: string) => {
      commitCanvas((prev) => ({
        ...prev,
        groups: prev.groups.map((g) => (g.id === groupId ? { ...g, title: title.trim() || g.title } : g)),
      }));
    },
    [commitCanvas],
  );

  const ungroup = useCallback(
    (groupId: string) => {
      commitCanvas((prev) => ({
        ...prev,
        groups: prev.groups.filter((g) => g.id !== groupId),
        nodes: prev.nodes.map((n) => (n.group_id === groupId ? { ...n, group_id: null } : n)),
      }));
    },
    [commitCanvas],
  );

  const autoArrange = useCallback(() => {
    commitCanvas((prev) => ({
      ...prev,
      nodes: autoArrangeNodes(prev.nodes, prev.edges, specsRef.current),
    }));
  }, [commitCanvas]);

  const setViewport = useCallback(
    (vp: { x: number; y: number; zoom: number }) => {
      commitCanvas((prev) => ({ ...prev, viewport: vp }), { undoable: false, autosave: true });
    },
    [commitCanvas],
  );

  // ---------------------------------------------------------------- file imports, Gallery, Library

  const importFilesOnCanvas = useCallback(
    async (files: File[], dropPos: { x: number; y: number }) => {
      const cur = canvasRef.current;
      if (!cur) return;
      let offsetY = 0;
      for (const file of files) {
        const ext = (file.name.split('.').pop() || '').toLowerCase();
        const pos = { x: dropPos.x, y: dropPos.y + offsetY };
        offsetY += 230;
        if (ext === 'txt') {
          const text = await file.text();
          addNode('text_prompt', pos, {
            title: file.name.replace(/\.txt$/i, ''),
            properties: { text },
          });
        } else if (['png', 'jpg', 'jpeg', 'webp'].includes(ext)) {
          const node = addNode('image_upload', pos, { title: file.name });
          if (node) {
            const rec = await api.importAsset(cur.project.id, file, { nodeId: node.id });
            setAssets((prev) => ({ ...prev, [rec.asset_id]: rec }));
            commitCanvas(
              (prev) => ({
                ...prev,
                nodes: prev.nodes.map((n) =>
                  n.id === node.id ? { ...n, state: 'done', history: [rec.asset_id], selected_history: 0 } : n,
                ),
              }),
              { undoable: false, autosave: true },
            );
          }
        } else if (['glb', 'gltf', 'fbx', 'obj'].includes(ext)) {
          const node = addNode('model_upload', pos, { title: file.name });
          if (node) {
            const rec = await api.importAsset(cur.project.id, file, { nodeId: node.id });
            setAssets((prev) => ({ ...prev, [rec.asset_id]: rec }));
            ensureThumbnails([rec]);
            commitCanvas(
              (prev) => ({
                ...prev,
                nodes: prev.nodes.map((n) =>
                  n.id === node.id ? { ...n, state: 'done', history: [rec.asset_id], selected_history: 0 } : n,
                ),
              }),
              { undoable: false, autosave: true },
            );
          }
        } else {
          showToast(`Unsupported file: ${file.name}`);
        }
      }
    },
    [addNode, commitCanvas, ensureThumbnails, showToast],
  );

  const importFileToNode = useCallback(
    async (nodeId: string, file: File) => {
      const cur = canvasRef.current;
      if (!cur) return;
      const rec = await api.importAsset(cur.project.id, file, { nodeId });
      setAssets((prev) => ({ ...prev, [rec.asset_id]: rec }));
      ensureThumbnails([rec]);
      commitCanvas(
        (prev) => {
          const nextNodes = prev.nodes.map((n) => {
            if (n.id !== nodeId) return n;
            const hist = [...n.history, rec.asset_id];
            return { ...n, state: 'done' as const, history: hist, selected_history: hist.length - 1 };
          });
          return { ...prev, nodes: markDownstreamStale(nextNodes, prev.edges, [nodeId]) };
        },
        { undoable: false, autosave: true },
      );
    },
    [commitCanvas, ensureThumbnails],
  );

  const deleteAsset = useCallback(
    async (assetId: string) => {
      await api.deleteAsset(assetId);
      setAssets((prev) => {
        const next = { ...prev };
        delete next[assetId];
        return next;
      });
      commitCanvas(
        (prev) => {
          const touched: string[] = [];
          const nextNodes = prev.nodes.map((n) => {
            if (!n.history.includes(assetId)) return n;
            touched.push(n.id);
            const hist = n.history.filter((id) => id !== assetId);
            return {
              ...n,
              history: hist,
              selected_history: Math.min(n.selected_history, hist.length - 1),
              state: hist.length === 0 ? ('idle' as const) : n.state,
            };
          });
          return { ...prev, nodes: markDownstreamStale(nextNodes, prev.edges, touched) };
        },
        { undoable: false, autosave: true },
      );
    },
    [commitCanvas],
  );

  const upsertLibraryEntry = useCallback(
    (entry: LibraryEntry) => {
      commitCanvas(
        (prev) => {
          const exists = prev.library.some((e) => e.handle === entry.handle);
          const lib = exists
            ? prev.library.map((e) => (e.handle === entry.handle ? entry : e))
            : [...prev.library, entry];
          return { ...prev, library: lib };
        },
        { undoable: false, autosave: true },
      );
    },
    [commitCanvas],
  );

  const deleteLibraryEntry = useCallback(
    (handle: string) => {
      commitCanvas(
        (prev) => ({ ...prev, library: prev.library.filter((e) => e.handle !== handle) }),
        { undoable: false, autosave: true },
      );
    },
    [commitCanvas],
  );

  const importLibraryRef = useCallback(async (handle: string, file: File): Promise<AssetRecord | null> => {
    const cur = canvasRef.current;
    if (!cur) return null;
    const rec = await api.importAsset(cur.project.id, file, { libraryHandle: handle });
    setAssets((prev) => ({ ...prev, [rec.asset_id]: rec }));
    return rec;
  }, []);

  const appendNodeAsset = useCallback(
    (nodeId: string, rec: AssetRecord) => {
      setAssets((prev) => ({ ...prev, [rec.asset_id]: rec }));
      ensureThumbnails([rec]);
      commitCanvas(
        (prev) => {
          const nextNodes = prev.nodes.map((n) => {
            if (n.id !== nodeId) return n;
            const hist = [...n.history, rec.asset_id];
            return { ...n, state: 'done' as const, history: hist, selected_history: hist.length - 1 };
          });
          return { ...prev, nodes: markDownstreamStale(nextNodes, prev.edges, [nodeId]) };
        },
        { undoable: false, autosave: true },
      );
    },
    [commitCanvas, ensureThumbnails],
  );

  // ---------------------------------------------------------------- execution

  const buildRunItem = useCallback((doc: CanvasDoc, node: CanvasNodeData): RunItemPayload => {
    const spec = specsRef.current[node.type];
    const inputs: Record<string, string | Array<string | null> | null> = {};
    const textInputs: Record<string, string | string[]> = {};
    const inputSources: Record<string, Array<string | null>> = {};
    const promptTexts: string[] = [];

    for (const val of Object.values(node.properties)) {
      if (typeof val === 'string' && val.includes('@')) promptTexts.push(val);
    }

    if (spec) {
      for (const port of spec.inputs) {
        const incoming = doc.edges.filter((e) => e.target === node.id && e.target_port === port.name);
        if (incoming.length === 0) continue;
        if (port.type === 'text') {
          const texts = incoming.map((e) => {
            const src = doc.nodes.find((n) => n.id === e.source);
            return String(src?.properties?.text ?? '');
          });
          promptTexts.push(...texts);
          textInputs[port.name] = port.multi ? texts : texts[0];
        } else {
          const aids = incoming.map((e) => {
            const src = doc.nodes.find((n) => n.id === e.source);
            return getSelectedAssetId(src);
          });
          const srcs = incoming.map((e) => e.source);
          inputs[port.name] = port.multi ? aids : aids[0];
          inputSources[port.name] = srcs;
        }
      }
    }

    const references = extractLibraryReferences(promptTexts, doc.library);

    return {
      project_id: doc.project.id,
      node_id: node.id,
      node_type: node.type,
      title: node.title,
      properties: node.properties,
      inputs,
      text_inputs: textInputs,
      input_sources: inputSources,
      references,
      state: node.state,
    };
  }, []);

  const runNode = useCallback(
    async (nodeId: string) => {
      const cur = canvasRef.current;
      if (!cur) return;
      const node = cur.nodes.find((n) => n.id === nodeId);
      if (!node) return;
      try {
        await api.runNode(buildRunItem(cur, node));
      } catch (e) {
        showToast(e instanceof Error ? e.message : 'Run failed');
      }
    },
    [buildRunItem, showToast],
  );

  const runBatch = useCallback(
    async (nodeIds: string[]) => {
      const cur = canvasRef.current;
      if (!cur || nodeIds.length === 0) return;
      const idSet = new Set(nodeIds);
      const items = cur.nodes.filter((n) => idSet.has(n.id)).map((n) => buildRunItem(cur, n));
      const edges = cur.edges
        .filter((e) => idSet.has(e.source) && idSet.has(e.target))
        .map(({ source, source_port, target, target_port }) => ({ source, source_port, target, target_port }));
      try {
        const res = await api.runBatch({ project_id: cur.project.id, items, edges });
        if (res.job_ids.length === 0) {
          showToast('All selected nodes are already done and up to date');
        } else if (res.skipped_node_ids.length > 0) {
          showToast(`Running ${res.job_ids.length} node(s), skipped ${res.skipped_node_ids.length} done`);
        }
      } catch (e) {
        showToast(e instanceof Error ? e.message : 'Batch run failed');
      }
    },
    [buildRunItem, showToast],
  );

  const cancelJob = useCallback(async (jobId: string) => {
    try {
      await api.cancelJob(jobId);
    } catch {
      // ignore
    }
  }, []);

  // ---------------------------------------------------------------- Colab & Settings

  const connectColab = useCallback(async () => {
    const st = await api.colabConnect('L4');
    setColab(st);
    if (!st.installed) showToast('Colab CLI not installed on this Mac');
  }, [showToast]);

  const disconnectColab = useCallback(async () => {
    const st = await api.colabDisconnect();
    setColab(st);
  }, []);

  const saveSettings = useCallback(
    async (s: Settings) => {
      const saved = await api.putSettings(s);
      setSettings(saved);
      showToast('Settings saved');
    },
    [showToast],
  );

  const locateNode = useCallback((nodeId: string) => {
    setSelectedNodeIds([nodeId]);
    setLocateRequest({ nodeId, nonce: Date.now() });
  }, []);

  const value: ForgeContextValue = {
    ready,
    engineOnline,
    health,
    specs,
    specList,
    templates,
    projects,
    settings,
    colab,
    canvas,
    assets,
    thumbVersions,
    jobs,
    jobOrder,
    jobLogs,
    selectedNodeIds,
    selectedEdgeIds,
    setSelectedNodeIds,
    setSelectedEdgeIds,
    saveState,
    savedAt,
    canUndo: undoStack.length > 0,
    canRedo: redoStack.length > 0,
    undo,
    redo,
    createProject,
    openProject,
    renameProject,
    updateProjectExecutor,
    applyTemplate,
    addNode,
    addNodeFromPort,
    connectPorts,
    removeEdges,
    removeNodes,
    duplicateNode,
    moveNodes,
    renameNode,
    updateNodeProperty,
    setSelectedHistory,
    setNodeComment,
    groupSelection,
    toggleGroupCollapse,
    renameGroup,
    ungroup,
    autoArrange,
    setViewport,
    importFilesOnCanvas,
    importFileToNode,
    deleteAsset,
    upsertLibraryEntry,
    deleteLibraryEntry,
    importLibraryRef,
    appendNodeAsset,
    runNode,
    runBatch,
    cancelJob,
    connectColab,
    disconnectColab,
    saveSettings,
    viewer,
    setViewer,
    compare,
    setCompare,
    homeOpen,
    setHomeOpen,
    settingsOpen,
    setSettingsOpen,
    logJobId,
    setLogJobId,
    commentNodeId,
    setCommentNodeId,
    jointEditor,
    setJointEditor,
    markEditorNodeId,
    setMarkEditorNodeId,
    locateRequest,
    locateNode,
    toast,
    showToast,
  };

  return React.createElement(ForgeContext.Provider, { value }, children);
};

export function useForge(): ForgeContextValue {
  const ctx = useContext(ForgeContext);
  if (!ctx) throw new Error('useForge must be used inside ForgeProvider');
  return ctx;
}
