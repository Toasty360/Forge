import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from '@modelcontextprotocol/ext-apps';
import {
  Activity,
  FolderOpen,
  Loader2,
  PanelLeft,
  PanelRight,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
  Square,
  SlidersHorizontal,
  X,
  Zap,
} from 'lucide-react';
import { Viewport3D, type ViewportHandle } from './Viewport3D';
import { Inspector } from './Inspector';
import { AgyPanel } from './AgyPanel';
import { AutopilotPanel } from './AutopilotPanel';
import type {
  AgyModelInfo,
  AgyState,
  AnimLibraryEntry,
  AnimationsInventory,
  AssetDetail,
  AssetSummary,
  AuditReport,
  AutopilotRun,
  CameraPreset,
  ColabStatus,
  ComputeMode,
  EnvInfo,
  InspectorTab,
  JobDetail,
  JobSummary,
  JointsData,
  LiveAnimPreset,
  MeshStats,
  PlayableR15Clip,
  RigChain,
  RigKeyframe,
  RigTemplateId,
  RigToolMode,
  ShadingMode,
} from './types';

function extractStructured<T>(result: unknown): T | null {
  if (!result || typeof result !== 'object') return null;
  const r = result as { structuredContent?: T; structured_content?: T };
  return r.structuredContent ?? r.structured_content ?? null;
}

const IS_DESKTOP_HOST =
  typeof window !== 'undefined' &&
  (window.location.hostname === '127.0.0.1' || window.location.hostname === 'localhost') &&
  window.location.protocol.startsWith('http');

const IS_MACOS_WEBKIT =
  typeof window !== 'undefined' &&
  Boolean((window as unknown as { webkit?: { messageHandlers?: { forgeNative?: unknown } } }).webkit?.messageHandlers?.forgeNative);

export const StudioApp: React.FC = () => {
  const mode: 'desktop' | 'mcp' = IS_DESKTOP_HOST ? 'desktop' : 'mcp';
  const appRef = useRef<App | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const viewportRef = useRef<ViewportHandle | null>(null);
  const createFileRef = useRef<HTMLInputElement | null>(null);

  const [connected, setConnected] = useState(false);
  const [env, setEnv] = useState<EnvInfo | null>(null);
  const [assets, setAssets] = useState<AssetSummary[]>([]);
  const [animations, setAnimations] = useState<AnimationsInventory>({ anims: [], mixamo: [] });
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [agy, setAgy] = useState<AgyState>({
    available: false,
    conversationId: null,
    model: 'gemini-4-neon-high',
    busy: false,
    messages: [],
  });
  const [agyModels, setAgyModels] = useState<AgyModelInfo[]>([]);

  // Calm 3-zone layout state
  const [showSidebar, setShowSidebar] = useState(true);
  const [showRight, setShowRight] = useState(true);
  const [rightMode, setRightMode] = useState<'autopilot' | 'studio' | 'agy'>('studio');
  const [activityOpen, setActivityOpen] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);

  // Hybrid Mac + Colab Autopilot & 3DGenStudio Audit state
  const [autopilotRuns, setAutopilotRuns] = useState<AutopilotRun[]>([]);
  const [colabStatus, setColabStatus] = useState<ColabStatus | null>(null);
  const [auditReport, setAuditReport] = useState<AuditReport | null>(null);
  const [auditing, setAuditing] = useState(false);

  // Create Sheet state
  const [newName, setNewName] = useState('');
  const [newPrompt, setNewPrompt] = useState('');
  const [newKind, setNewKind] = useState<'monster' | 'prop' | 'image'>('monster');
  const [newHeight, setNewHeight] = useState('9');
  const [newPaint, setNewPaint] = useState(true);
  const [newCompute, setNewCompute] = useState<ComputeMode>('hybrid');
  const [newAutoRig, setNewAutoRig] = useState(true);
  const [newFile, setNewFile] = useState<File | null>(null);

  const [search, setSearch] = useState('');
  const [selectedAssetId, setSelectedAssetId] = useState<string>('');
  const selectedAssetIdRef = useRef<string>('');
  selectedAssetIdRef.current = selectedAssetId;
  const completedJobIdsRef = useRef<Set<string>>(new Set());
  const [assetDetail, setAssetDetail] = useState<AssetDetail | null>(null);
  const [selectedModel, setSelectedModel] = useState<string | null>(null);
  const [modelData, setModelData] = useState<ArrayBuffer | string | null>(null);
  const [modelLoading, setModelLoading] = useState(false);
  const [modelError, setModelError] = useState<string | null>(null);
  const [meshStats, setMeshStats] = useState<MeshStats | null>(null);

  const [joints, setJoints] = useState<JointsData | null>(null);
  const [selectedJoint, setSelectedJoint] = useState<string | null>(null);
  const [jointsDirty, setJointsDirty] = useState(false);
  const [savingJoints, setSavingJoints] = useState(false);

  // Visual Rigging & Animation Studio state
  const [rigTool, setRigTool] = useState<RigToolMode>('none');
  const [newJointName, setNewJointName] = useState('CustomBone');
  const [newJointParent, setNewJointParent] = useState('LowerTorso');
  const [draftChainPoints, setDraftChainPoints] = useState<[number, number, number][]>([]);
  const [draftChainMirror, setDraftChainMirror] = useState(false);
  const [pinBone, setPinBone] = useState('UpperTorso');
  const [pinRadius, setPinRadius] = useState(1.4);
  const [heatmapOn, setHeatmapOn] = useState(false);
  const [heatmapBone, setHeatmapBone] = useState<string | null>(null);
  const [liveAnimPreset, setLiveAnimPreset] = useState<LiveAnimPreset>('rest');
  const [activeLibraryClip, setActiveLibraryClip] = useState<PlayableR15Clip | null>(null);
  const [loadingClipId, setLoadingClipId] = useState<string | null>(null);
  const [armOffsetDeg, setArmOffsetDeg] = useState<number>(30);
  const [secondaryMotion, setSecondaryMotion] = useState(true);
  const [selectedPoseBone, setSelectedPoseBone] = useState<string | null>(null);
  const [customKeyframes, setCustomKeyframes] = useState<RigKeyframe[]>([]);

  const [activeTab, setActiveTab] = useState<InspectorTab>('inspect');
  const [imageCache, setImageCache] = useState<Record<string, string>>({});
  const [lightbox, setLightbox] = useState<{ title: string; url: string } | null>(null);

  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [selectedJobDetail, setSelectedJobDetail] = useState<JobDetail | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => {
      setToast((cur) => (cur === msg ? null : cur));
    }, 3000);
  }, []);

  const callMcp = useCallback(async <T,>(name: string, args: Record<string, unknown> = {}): Promise<T | null> => {
    const app = appRef.current;
    if (!app) return null;
    const res = await app.callServerTool({ name, arguments: args });
    if (res.isError) {
      const msg = res.content?.map((c) => ('text' in c ? c.text : '')).join('\n') || `${name} failed`;
      throw new Error(msg);
    }
    return extractStructured<T>(res);
  }, []);

  const postAction = useCallback(async <T,>(action: string, payload: Record<string, unknown> = {}): Promise<T> => {
    const resp = await fetch('/api/action', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, payload }),
    });
    const data = await resp.json();
    if (!resp.ok || data.ok === false) throw new Error(data.error || `${action} failed`);
    return data as T;
  }, []);

  const refreshState = useCallback(async () => {
    try {
      if (mode === 'desktop') {
        const resp = await fetch('/api/state');
        const data = await resp.json();
        setEnv(data.env);
        setAssets(data.assets);
        setAnimations(data.animations || { anims: [], mixamo: [] });
        setJobs(data.jobs);
        if (data.autopilotRuns) setAutopilotRuns(data.autopilotRuns);
        if (data.agy) setAgy(data.agy);
        setSelectedAssetId((cur) => cur || data.ui?.selectedAsset || data.assets[0]?.id || '');
      } else {
        const data = await callMcp<{
          env: EnvInfo;
          assets: AssetSummary[];
          animations?: AnimationsInventory;
          jobs: JobSummary[];
        }>('app_get_state');
        if (!data) return;
        setEnv(data.env);
        setAssets(data.assets);
        if (data.animations) setAnimations(data.animations);
        setJobs(data.jobs);
        setSelectedAssetId((cur) => cur || data.assets[0]?.id || '');
      }
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not refresh workspace');
    }
  }, [mode, callMcp, showToast]);

  const loadModel = useCallback(
    async (assetId: string, relPath: string) => {
      setSelectedModel(relPath);
      setModelLoading(true);
      setModelError(null);
      try {
        if (mode === 'desktop') {
          const url = `/api/model?asset_id=${encodeURIComponent(assetId)}&rel_path=${encodeURIComponent(relPath)}`;
          const resp = await fetch(url);
          if (!resp.ok) {
            const err = await resp.json().catch(() => ({}));
            throw new Error(err.error || 'Could not load 3D model');
          }
          const buf = await resp.arrayBuffer();
          setModelData(buf);
        } else {
          const res = await callMcp<{ base64: string }>('app_load_model', {
            asset_id: assetId,
            rel_path: relPath,
          });
          if (res?.base64) setModelData(res.base64);
        }
      } catch (err) {
        setModelData(null);
        setModelError(err instanceof Error ? err.message : 'Could not load 3D model');
      } finally {
        setModelLoading(false);
      }
    },
    [mode, callMcp],
  );

  const loadAsset = useCallback(
    async (assetId: string, overrideModel?: string) => {
      if (!assetId) return;
      setSelectedAssetId(assetId);
      setSelectedJoint(null);
      setJointsDirty(false);
      setRigTool('none');
      setDraftChainPoints([]);
      setHeatmapOn(false);
      setHeatmapBone(null);
      setLiveAnimPreset('rest');
      setSelectedPoseBone(null);
      setCustomKeyframes([]);
      setAuditReport(null);
      try {
        let detail: AssetDetail | null = null;
        if (mode === 'desktop') {
          const resp = await fetch(`/api/asset/${encodeURIComponent(assetId)}`);
          if (!resp.ok) throw new Error(`Asset ${assetId} not found`);
          detail = await resp.json();
        } else {
          detail = await callMcp<AssetDetail>('app_get_asset', { asset_id: assetId });
        }
        if (!detail) return;
        setAssetDetail(detail);
        setJoints(detail.joints);
        const targetModel = overrideModel || detail.models[0]?.relPath || null;
        if (targetModel) {
          await loadModel(assetId, targetModel);
        } else {
          setSelectedModel(null);
          setModelData(null);
          setModelError(null);
        }
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Could not open asset');
      }
    },
    [mode, callMcp, loadModel, showToast],
  );

  useEffect(() => {
    if (mode === 'desktop') {
      setConnected(true);
      void refreshState();
      fetch('/api/agy/models')
        .then((r) => r.json())
        .then((d) => {
          if (d.models) setAgyModels(d.models);
        })
        .catch(() => {});

      let closed = false;
      let retryMs = 1000;
      let retryTimer: ReturnType<typeof setTimeout> | null = null;

      const connectWs = () => {
        if (closed) return;
        const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const ws = new WebSocket(`${proto}//${window.location.host}/ws`);
        wsRef.current = ws;

        ws.onopen = () => {
          retryMs = 1000;
          setConnected(true);
        };

        ws.onclose = () => {
          if (closed) return;
          setConnected(false);
          retryTimer = setTimeout(() => {
            retryMs = Math.min(retryMs * 1.6, 8000);
            connectWs();
          }, retryMs);
        };

        ws.onmessage = (ev) => {
          try {
            const msg = JSON.parse(ev.data);
            if (msg.type === 'full_state' && msg.state) {
              setEnv(msg.state.env);
              setAssets(msg.state.assets);
              setAnimations(msg.state.animations || { anims: [], mixamo: [] });
              setJobs(msg.state.jobs);
              if (msg.state.autopilotRuns) setAutopilotRuns(msg.state.autopilotRuns);
              if (msg.state.agy) setAgy(msg.state.agy);
              // Seed already-completed jobs so we don't trigger spurious reloads on initial connect
              (msg.state.jobs || []).forEach((j: JobSummary) => {
                if (j.status === 'done' || j.status === 'failed' || j.status === 'cancelled') {
                  completedJobIdsRef.current.add(j.id);
                }
              });
            } else if (msg.type === 'jobs_update') {
              if (msg.jobs) {
                setJobs(msg.jobs);
                // Auto-reload current asset & newly produced model when a job finishes!
                const curAsset = selectedAssetIdRef.current;
                for (const j of msg.jobs as JobSummary[]) {
                  if (j.status === 'done' && !completedJobIdsRef.current.has(j.id)) {
                    completedJobIdsRef.current.add(j.id);
                    showToast(`Finished: ${j.label}`);
                    if (j.assetName === curAsset) {
                      void loadAsset(curAsset, j.outputModel || undefined);
                    }
                  } else if (j.status === 'failed' && !completedJobIdsRef.current.has(j.id)) {
                    completedJobIdsRef.current.add(j.id);
                    showToast(`Failed: ${j.label}`);
                  }
                }
              }
              if (msg.assets) setAssets(msg.assets);
            } else if (msg.type === 'autopilot_update') {
              if (msg.autopilotRuns) setAutopilotRuns(msg.autopilotRuns);
              if (msg.assets) setAssets(msg.assets);
              const run = msg.run as AutopilotRun | undefined;
              if (run && (run.status === 'done' || run.status === 'done_with_errors')) {
                const doneItem = run.items.find((i) => i.status === 'done');
                if (doneItem) {
                  showToast(`Autopilot finished: ${doneItem.name}`);
                  void loadAsset(doneItem.name, doneItem.outputModel || undefined);
                }
              }
            } else if (msg.type === 'import_updated') {
              setAssetDetail((prev) => (prev ? { ...prev, importFiles: msg.importFiles } : prev));
            } else if (msg.type === 'joints_updated') {
              setJoints(msg.joints);
              setJointsDirty(false);
            } else if (msg.type === 'agy_state' && msg.agy) {
              setAgy(msg.agy);
            } else if (msg.type === 'agy_delta') {
              setAgy((prev) => ({
                ...prev,
                messages: prev.messages.map((m) =>
                  m.id === msg.messageId ? { ...m, text: m.text + msg.delta } : m,
                ),
              }));
            } else if (msg.type === 'agy_tool') {
              setAgy((prev) => ({
                ...prev,
                messages: prev.messages.map((m) =>
                  m.id === msg.messageId ? { ...m, tools: msg.tools } : m,
                ),
              }));
            } else if (msg.type === 'capture_request') {
              const dataUrl = viewportRef.current?.capturePngDataUrl() || '';
              ws.send(JSON.stringify({ type: 'capture_response', reqId: msg.reqId, dataUrl }));
            } else if (msg.type === 'ui_command') {
              const a = msg.action as string;
              const p = msg.payload || {};
              if (a === 'select_asset' && p.assetId) void loadAsset(p.assetId);
              else if (a === 'select_model' && p.relPath) void loadModel(p.assetId || selectedAssetIdRef.current, p.relPath);
              else if (a === 'set_tab' && p.tab) {
                setActiveTab(p.tab as InspectorTab);
                setRightMode('studio');
              } else if (a === 'set_camera' && p.preset) viewportRef.current?.setCameraView(p.preset as CameraPreset);
              else if (a === 'set_shading' && p.mode) viewportRef.current?.setShadingMode(p.mode as ShadingMode);
              else if (a === 'toggle_grid') viewportRef.current?.setGridVisible(Boolean(p.value));
              else if (a === 'toggle_player_ref') viewportRef.current?.setPlayerRefVisible(Boolean(p.value));
              else if (a === 'toggle_skeleton') viewportRef.current?.setSkeletonVisible(Boolean(p.value));
              else if (a === 'toggle_mirror') viewportRef.current?.setMirrorSym(Boolean(p.value));
              else if (a === 'toggle_dock') setActivityOpen(Boolean(p.value));
              else if (a === 'toggle_agy') {
                setShowRight(true);
                setRightMode(Boolean(p.value) ? 'agy' : 'studio');
              } else if (a === 'select_joint') setSelectedJoint(p.joint ?? null);
              else if (a === 'anim_play') viewportRef.current?.setAnimPlaying(true);
              else if (a === 'anim_pause') viewportRef.current?.setAnimPlaying(false);
              else if (a === 'anim_select_clip' && p.clip) viewportRef.current?.setAnimClip(p.clip);
              else if (a === 'anim_speed' && p.speed) viewportRef.current?.setAnimSpeed(Number(p.speed));
            }
          } catch {
            // Ignore malformed ws frames
          }
        };
      };

      connectWs();

      (window as unknown as { __forgeSelectWorkspace?: (p: string) => void }).__forgeSelectWorkspace = (path: string) => {
        void postAction('set_workspace', { path }).then(() => void refreshState());
      };

      return () => {
        closed = true;
        if (retryTimer) clearTimeout(retryTimer);
        wsRef.current?.close();
      };
    }

    // Antigravity MCP App mode
    const app = new App({ name: 'Roblox Forge', version: '0.3.0' }, {});
    appRef.current = app;

    app.ontoolresult = (result) => {
      const sc = extractStructured<{
        env?: EnvInfo;
        assets?: AssetSummary[];
        animations?: AnimationsInventory;
        jobs?: JobSummary[];
        selectedAsset?: string;
      }>(result);
      if (!sc) return;
      if (sc.env) setEnv(sc.env);
      if (sc.assets) setAssets(sc.assets);
      if (sc.animations) setAnimations(sc.animations);
      if (sc.jobs) setJobs(sc.jobs);
      if (sc.selectedAsset) void loadAsset(sc.selectedAsset);
    };

    app.onhostcontextchanged = (ctx) => {
      if (ctx.theme) applyDocumentTheme(ctx.theme);
      if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
    };

    let alive = true;
    app
      .connect()
      .then(() => {
        if (!alive) return;
        setConnected(true);
        const ctx = app.getHostContext();
        if (ctx?.theme) applyDocumentTheme(ctx.theme);
        if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
        void refreshState();
      })
      .catch(() => {});

    return () => {
      alive = false;
    };
  }, [mode]);

  useEffect(() => {
    if (connected && selectedAssetId && assetDetail?.id !== selectedAssetId) {
      void loadAsset(selectedAssetId);
    }
  }, [connected, selectedAssetId, assetDetail?.id, loadAsset]);

  const handleStatsChange = useCallback(
    (s: MeshStats | null) => {
      setMeshStats(s);
      if (mode === 'desktop' && wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: 'mesh_stats', stats: s }));
      }
    },
    [mode],
  );

  const activeJobs = useMemo(
    () => jobs.filter((j) => j.status === 'running' || j.status === 'queued'),
    [jobs],
  );

  useEffect(() => {
    if (!connected || activeJobs.length === 0) return;
    const id = setInterval(async () => {
      try {
        if (mode === 'desktop') {
          if (selectedJobId) {
            const resp = await fetch(`/api/job/${selectedJobId}`);
            if (resp.ok) setSelectedJobDetail(await resp.json());
          }
        } else {
          const res = await callMcp<{ jobs: JobSummary[] }>('list_jobs');
          if (res?.jobs) setJobs(res.jobs);
          if (selectedJobId) {
            const det = await callMcp<JobDetail>('app_get_job_detail', { job_id: selectedJobId });
            if (det) setSelectedJobDetail(det);
          }
        }
      } catch {
        // Ignore transient poll errors
      }
    }, 1500);
    return () => clearInterval(id);
  }, [connected, activeJobs.length, mode, selectedJobId, callMcp]);

  const handleRequestImage = useCallback(
    async (relPath: string) => {
      if (!selectedAssetId) return;
      const key = `${selectedAssetId}/${relPath}`;
      if (imageCache[key]) return;
      try {
        if (mode === 'desktop') {
          const resp = await fetch(
            `/api/image?asset_id=${encodeURIComponent(selectedAssetId)}&rel_path=${encodeURIComponent(relPath)}`,
          );
          const data = await resp.json();
          if (data.dataUrl) setImageCache((prev) => ({ ...prev, [key]: data.dataUrl }));
        } else {
          const res = await callMcp<{ dataUrl: string }>('app_load_image', {
            asset_id: selectedAssetId,
            rel_path: relPath,
            max_dim: 1024,
          });
          if (res?.dataUrl) setImageCache((prev) => ({ ...prev, [key]: res.dataUrl }));
        }
      } catch {
        // Ignore
      }
    },
    [selectedAssetId, imageCache, mode, callMcp],
  );

  const handleSaveJoints = useCallback(
    async (mirrorLR: boolean) => {
      if (!selectedAssetId || !joints) return;
      setSavingJoints(true);
      try {
        if (mode === 'desktop') {
          const res = await postAction<{ joints: JointsData }>('save_joints', {
            assetId: selectedAssetId,
            joints,
            mirrorLR,
          });
          if (res.joints) setJoints(res.joints);
        } else {
          const res = await callMcp<{ joints: JointsData }>('app_save_joints', {
            asset_id: selectedAssetId,
            joints_json: JSON.stringify(joints),
            mirror_lr: mirrorLR,
          });
          if (res?.joints) setJoints(res.joints);
        }
        setJointsDirty(false);
        showToast('Saved R15 rig');
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Could not save rig');
      } finally {
        setSavingJoints(false);
      }
    },
    [selectedAssetId, joints, mode, postAction, callMcp, showToast],
  );

  const handleQueueJob = useCallback(
    async (stage: string, assetName: string, params: Record<string, unknown>) => {
      try {
        if (mode === 'desktop') {
          const res = await postAction<{ job: JobSummary; jobs: JobSummary[] }>('queue_job', {
            stage,
            assetName,
            params,
          });
          setJobs(res.jobs);
          setSelectedJobId(res.job.id);
          setActivityOpen(true);
          showToast(`Started ${res.job.label}`);
        } else {
          const res = await callMcp<{ job: JobSummary; jobs: JobSummary[] }>('queue_pipeline_job', {
            stage,
            asset_name: assetName,
            params_json: JSON.stringify(params),
          });
          if (res?.jobs) setJobs(res.jobs);
          if (res?.job) {
            setSelectedJobId(res.job.id);
            setActivityOpen(true);
            showToast(`Started ${res.job.label}`);
          }
        }
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Could not start job');
      }
    },
    [mode, postAction, callMcp, showToast],
  );

  const handleCancelJob = useCallback(
    async (jobId: string) => {
      try {
        if (mode === 'desktop') {
          const res = await postAction<{ jobs: JobSummary[] }>('cancel_job', { jobId });
          setJobs(res.jobs);
        } else {
          const res = await callMcp<{ jobs: JobSummary[] }>('cancel_job', { job_id: jobId });
          if (res?.jobs) setJobs(res.jobs);
        }
        showToast('Stopped task');
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Could not stop task');
      }
    },
    [mode, postAction, callMcp, showToast],
  );

  const handleSelectJob = useCallback(
    async (jobId: string) => {
      setSelectedJobId(jobId);
      try {
        if (mode === 'desktop') {
          const resp = await fetch(`/api/job/${jobId}`);
          if (resp.ok) setSelectedJobDetail(await resp.json());
        } else {
          const det = await callMcp<JobDetail>('app_get_job_detail', { job_id: jobId });
          if (det) setSelectedJobDetail(det);
        }
      } catch {
        // Ignore
      }
    },
    [mode, callMcp],
  );

  const handleStageImport = useCallback(
    async (relPath: string) => {
      if (!selectedAssetId) return;
      try {
        if (mode === 'desktop') {
          const res = await postAction<{ fileName: string; importFiles: AssetDetail['importFiles'] }>('stage_import', {
            assetId: selectedAssetId,
            relPath,
          });
          setAssetDetail((prev) => (prev ? { ...prev, importFiles: res.importFiles } : prev));
          showToast(`Staged ${res.fileName}`);
        } else {
          const res = await callMcp<{ fileName: string; importFiles: AssetDetail['importFiles'] }>(
            'stage_for_studio_import',
            { asset_id: selectedAssetId, rel_path: relPath },
          );
          if (res) {
            setAssetDetail((prev) => (prev ? { ...prev, importFiles: res.importFiles } : prev));
            showToast(`Staged ${res.fileName}`);
          }
        }
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Could not stage model');
      }
    },
    [selectedAssetId, mode, postAction, callMcp, showToast],
  );

  const handleClearImport = useCallback(async () => {
    try {
      if (mode === 'desktop') {
        const res = await postAction<{ importFiles: AssetDetail['importFiles'] }>('clear_import');
        setAssetDetail((prev) => (prev ? { ...prev, importFiles: res.importFiles } : prev));
      } else {
        const res = await callMcp<{ importFiles: AssetDetail['importFiles'] }>('app_clear_import');
        if (res) setAssetDetail((prev) => (prev ? { ...prev, importFiles: res.importFiles } : prev));
      }
      showToast('Cleared import folder');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not clear folder');
    }
  }, [mode, postAction, callMcp, showToast]);

  const handleInitTemplate = useCallback(
    async (template: RigTemplateId) => {
      if (!selectedAssetId) return;
      try {
        showToast(template === 'from_model' ? 'Extracting skeleton from model…' : `Creating ${template} template…`);
        const res = await postAction<{ joints: JointsData; jointCount: number }>('init_rig_template', {
          assetId: selectedAssetId,
          template,
          relPath: selectedModel,
        });
        setJoints(res.joints);
        setJointsDirty(false);
        setRigTool('joints');
        const firstName = Object.keys(res.joints.joints || {})[0] || null;
        setSelectedJoint(firstName);
        viewportRef.current?.setSkeletonVisible(true);
        showToast(`Loaded ${res.jointCount} joints — drag the 3D arrows to adjust!`);
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Could not initialize rig');
      }
    },
    [selectedAssetId, selectedModel, postAction, showToast],
  );

  const handleAddCustomJoint = useCallback(
    (rbPos: [number, number, number]) => {
      const base: JointsData = joints || { joints: {}, parts: {}, chains: [], rigidZones: [] };
      const existing = base.joints || {};
      const rawName = (newJointName.trim() || 'Bone').replace(/[^A-Za-z0-9_]/g, '_');
      let finalName = rawName;
      let idx = 2;
      while (existing[finalName]) {
        finalName = `${rawName}${idx++}`;
      }
      const parent = existing[newJointParent] || newJointParent === 'HumanoidRootPart'
        ? newJointParent
        : Object.keys(existing)[0] || 'HumanoidRootPart';
      const next: JointsData = {
        ...base,
        joints: {
          ...existing,
          [finalName]: { parent, pivot: rbPos },
        },
      };
      setJoints(next);
      setJointsDirty(true);
      setSelectedJoint(finalName);
      setRigTool('joints');
      showToast(`Added joint "${finalName}" under ${parent}`);
    },
    [joints, newJointName, newJointParent, showToast],
  );

  const handleDeleteJoint = useCallback(
    (name: string) => {
      if (!joints?.joints?.[name]) return;
      // Remove the joint AND any descendant joints cleanly
      const toRemove = new Set<string>([name]);
      let grew = true;
      while (grew) {
        grew = false;
        for (const [bn, entry] of Object.entries(joints.joints)) {
          if (!toRemove.has(bn) && toRemove.has(entry.parent)) {
            toRemove.add(bn);
            grew = true;
          }
        }
      }
      const nextMap: JointsData['joints'] = {};
      for (const [bn, entry] of Object.entries(joints.joints)) {
        if (!toRemove.has(bn)) nextMap[bn] = entry;
      }
      setJoints({ ...joints, joints: nextMap });
      setJointsDirty(true);
      setSelectedJoint(null);
      showToast(`Deleted ${toRemove.size} joint${toRemove.size > 1 ? 's' : ''} (${name})`);
    },
    [joints, showToast],
  );

  const handleSearchLibrary = useCallback(
    async (query: string, category: string) => {
      return await postAction<{ total: number; hfTotal: number; localTotal: number; items: AnimLibraryEntry[] }>(
        'search_anim_library',
        { query, category, limit: 80, offset: 0 },
      );
    },
    [postAction],
  );

  const handlePlayLibraryClip = useCallback(
    async (clipId: string) => {
      setLoadingClipId(clipId);
      try {
        const res = await postAction<{ clip: PlayableR15Clip }>('load_library_clip', { clipId });
        if (res.clip) {
          setActiveLibraryClip(res.clip);
          setLiveAnimPreset('library');
          if (rigTool === 'pose') setRigTool('none');
          viewportRef.current?.setAnimPlaying(true);
          showToast(`Playing: ${res.clip.name.replace(/_/g, ' ')}`);
        }
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Could not load animation clip');
      } finally {
        setLoadingClipId(null);
      }
    },
    [postAction, rigTool, showToast],
  );

  const handleExportLibraryClip = useCallback(
    async (clipId: string, outName: string, priority: string, armOffset: number) => {
      try {
        const res = await postAction<{ name: string; rbxmxPath: string }>('export_library_clip_rbxmx', {
          clipId,
          outName,
          priority,
          armOffsetDeg: armOffset,
        });
        showToast(`Exported assets/anims/${res.name}.rbxmx`);
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Could not export clip');
      }
    },
    [postAction, showToast],
  );

  const handleAddChainPoint = useCallback((rbPos: [number, number, number]) => {
    setDraftChainPoints((prev) => [...prev, rbPos]);
  }, []);

  const handleCommitChain = useCallback(
    (meta: Omit<RigChain, 'id' | 'points'>) => {
      if (!joints || draftChainPoints.length < 2) return;
      const newChain: RigChain = {
        ...meta,
        id: `ch_${Date.now().toString(36)}`,
        points: draftChainPoints,
      };
      setJoints({ ...joints, chains: [...(joints.chains || []), newChain] });
      setJointsDirty(true);
      setDraftChainPoints([]);
      setRigTool('joints');
      showToast(`Added chain "${newChain.name}" (${newChain.points.length - 1} bones)`);
    },
    [joints, draftChainPoints, showToast],
  );

  const handleAddRigidZone = useCallback(
    (rbPos: [number, number, number]) => {
      if (!joints) return;
      const nextZone = {
        id: `rz_${Date.now().toString(36)}`,
        name: `Pin_${pinBone}`,
        bone: pinBone,
        center: rbPos,
        radius: pinRadius,
      };
      setJoints({ ...joints, rigidZones: [...(joints.rigidZones || []), nextZone] });
      setJointsDirty(true);
      showToast(`Pinned rigid zone → ${pinBone}`);
    },
    [joints, pinBone, pinRadius, showToast],
  );

  const handleSaveAndBuildRig = useCallback(
    async (params: {
      src: string;
      weights: 'auto' | 'heat' | 'unirig' | 'distance';
      armSpread: number;
      lowerArms: boolean;
      smoothRepeats: number;
    }) => {
      if (!selectedAssetId || !joints) return;
      try {
        const nextJoints: JointsData = {
          ...joints,
          options: {
            ...(joints.options || {}),
            weights: params.weights,
            armSpread: params.armSpread,
            lowerArms: params.lowerArms,
            smoothRepeats: params.smoothRepeats,
          },
        };
        await postAction('save_joints', { assetId: selectedAssetId, joints: nextJoints, mirrorLR: false });
        setJoints(nextJoints);
        setJointsDirty(false);
        await handleQueueJob('rig', selectedAssetId, {
          src: params.src,
          weights: params.weights,
          armSpread: params.armSpread,
          lowerArms: params.lowerArms,
          smoothRepeats: params.smoothRepeats,
        });
        showToast('Building rig in Blender…');
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Could not build rig');
      }
    },
    [selectedAssetId, joints, postAction, handleQueueJob, showToast],
  );

  const handleToggleHeatmap = useCallback((on: boolean) => {
    setHeatmapOn(on);
    viewportRef.current?.setShadingMode(on ? 'weights' : 'lit');
  }, []);

  const handleAddKeyframe = useCallback(() => {
    const poses = viewportRef.current?.capturePose() || {};
    setCustomKeyframes((prev) => {
      const nextTime = prev.length === 0 ? 0 : Math.round((prev[prev.length - 1].time + 0.4) * 100) / 100;
      return [...prev, { id: `kf_${Date.now().toString(36)}`, time: nextTime, poses }];
    });
    showToast('Captured keyframe!');
  }, [showToast]);

  const handleExportCustomAnim = useCallback(
    async (clipName: string, priority: string) => {
      if (customKeyframes.length === 0) return;
      try {
        const res = await postAction<{ name: string; rbxmxPath: string }>('export_custom_anim', {
          assetId: selectedAssetId,
          clipName,
          priority,
          looped: true,
          boneParents: meshStats?.boneParents || {},
          keyframes: customKeyframes,
        });
        showToast(`Exported assets/anims/${res.name}.rbxmx`);
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Could not export animation');
      }
    },
    [customKeyframes, selectedAssetId, meshStats, postAction, showToast],
  );

  const handleUploadRef = useCallback(
    async (assetName: string, file: File) => {
      const fd = new FormData();
      fd.append('assetName', assetName);
      fd.append('file', file);
      const resp = await fetch('/api/upload-ref', { method: 'POST', body: fd });
      const data = await resp.json();
      if (!resp.ok || !data.ok) throw new Error(data.error || 'Import failed');
      await refreshState();
      await loadAsset(data.assetId);
      return data as { assetId: string; relPath: string };
    },
    [refreshState, loadAsset],
  );

  const handleSendAgy = useCallback(
    async (prompt: string, model?: string) => {
      if (mode === 'desktop') {
        setShowRight(true);
        setRightMode('agy');
        try {
          const resp = await fetch('/api/agy/send', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ prompt, model: model || agy.model }),
          });
          if (!resp.ok) {
            const d = await resp.json().catch(() => ({}));
            throw new Error(d.error || 'Could not reach AGY');
          }
        } catch (err) {
          showToast(err instanceof Error ? err.message : 'Could not reach AGY');
        }
        return;
      }
      const app = appRef.current;
      if (!app) return;
      try {
        await app.sendMessage({ role: 'user', content: [{ type: 'text', text: prompt }] });
        showToast('Sent to Antigravity chat');
      } catch {
        showToast('Open in Side Pane to message Antigravity');
      }
    },
    [mode, agy.model, showToast],
  );

  const handleSwitchWorkspace = useCallback(async () => {
    const wk = (window as unknown as { webkit?: { messageHandlers?: { forgeNative?: { postMessage: (m: unknown) => void } } } }).webkit;
    if (wk?.messageHandlers?.forgeNative) {
      wk.messageHandlers.forgeNative.postMessage({ action: 'pickWorkspace' });
      return;
    }
    const next = window.prompt('Roblox project folder path:', env?.workspace || '');
    if (!next || next === env?.workspace) return;
    try {
      if (mode === 'desktop') {
        await postAction('set_workspace', { path: next });
        await refreshState();
      } else {
        const res = await callMcp<{ env: EnvInfo; assets: AssetSummary[]; jobs: JobSummary[] }>('app_set_workspace', { path: next });
        if (res) {
          setEnv(res.env);
          setAssets(res.assets);
          setJobs(res.jobs);
          setSelectedAssetId(res.assets[0]?.id || '');
        }
      }
      showToast('Switched project');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Invalid folder');
    }
  }, [env?.workspace, mode, postAction, refreshState, callMcp, showToast]);

  const handleRunAudit = useCallback(
    async (preset: string) => {
      if (!selectedAssetId) return;
      setAuditing(true);
      try {
        const res = await postAction<{ report: AuditReport }>('inspect_mesh', {
          assetId: selectedAssetId,
          relPath: selectedModel,
          preset,
        });
        setAuditReport(res.report);
        showToast(
          `Audit: ${res.report.summary.pass} pass · ${res.report.summary.warn} warn · ${res.report.summary.fail} fail`,
        );
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Audit failed');
      } finally {
        setAuditing(false);
      }
    },
    [selectedAssetId, selectedModel, postAction, showToast],
  );

  const handleExtractShapeSkeleton = useCallback(async () => {
    if (!selectedAssetId) return;
    try {
      showToast('Extracting 3D Curve Skeleton (Mac CPU)…');
      const res = await postAction<{ joints: JointsData; jointCount: number }>('extract_shape_skeleton', {
        assetId: selectedAssetId,
        relPath: selectedModel,
        resolution: 96,
      });
      setJoints(res.joints);
      setJointsDirty(false);
      setRigTool('joints');
      viewportRef.current?.setSkeletonVisible(true);
      const chCount = (res.joints.chains || []).length;
      showToast(`Auto-extracted ${res.jointCount} joints + ${chCount} limb chains!`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Curve-skeleton extraction failed');
    }
  }, [selectedAssetId, selectedModel, postAction, showToast]);

  const handleRefreshColab = useCallback(
    async (force = false) => {
      if (mode !== 'desktop') return;
      try {
        const resp = await fetch(`/api/colab/status?force=${force ? '1' : '0'}`);
        if (resp.ok) setColabStatus(await resp.json());
      } catch {
        // Ignore
      }
    },
    [mode],
  );

  const handleStopColab = useCallback(async () => {
    try {
      await postAction('colab_stop', { session: 'forge_gpu' });
      showToast('Stopped Colab GPU session');
      void handleRefreshColab(true);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not stop Colab session');
    }
  }, [postAction, handleRefreshColab, showToast]);

  const handleStartAutopilot = useCallback(
    async (config: Record<string, unknown>) => {
      try {
        const res = await postAction<{ run: AutopilotRun; autopilotRuns: AutopilotRun[] }>('start_autopilot', config);
        setAutopilotRuns(res.autopilotRuns || [res.run]);
        setShowRight(true);
        setRightMode('autopilot');
        showToast(`Autopilot started (${res.run.items.length} asset${res.run.items.length > 1 ? 's' : ''})`);
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Could not start Autopilot');
      }
    },
    [postAction, showToast],
  );

  const handleCancelAutopilot = useCallback(
    async (runId: string) => {
      try {
        const res = await postAction<{ autopilotRuns: AutopilotRun[] }>('cancel_autopilot', { runId });
        if (res.autopilotRuns) setAutopilotRuns(res.autopilotRuns);
        showToast('Stopping Autopilot & Colab VM…');
      } catch (err) {
        showToast(err instanceof Error ? err.message : 'Could not stop Autopilot');
      }
    },
    [postAction, showToast],
  );

  const handleCreateSubmit = async () => {
    const cleanName = (newName.trim() || 'new_asset').replace(/[^a-zA-Z0-9_-]/g, '_');
    try {
      let uploadedPath: string | undefined;
      if (newFile && mode === 'desktop') {
        const up = await handleUploadRef(cleanName, newFile);
        uploadedPath = up.relPath;
      }
      if (newKind === 'image') {
        if (!newPrompt.trim()) throw new Error('Enter a short description first');
        await handleQueueJob('image_gen', cleanName, { prompt: newPrompt.trim() });
      } else {
        if (!uploadedPath && !newPrompt.trim()) throw new Error('Describe the asset or drop a reference image');
        // Route through full Hybrid Mac+Colab Autopilot when in desktop mode!
        if (mode === 'desktop') {
          await handleStartAutopilot({
            items: [
              {
                name: cleanName,
                prompt: uploadedPath ? '' : newPrompt.trim(),
                image: uploadedPath || '',
                kind: newKind === 'monster' ? 'character' : 'prop',
                height: Number(newHeight) || (newKind === 'monster' ? 9 : 5),
                tris: newKind === 'monster' ? 19000 : 10000,
              },
            ],
            computeMode: env?.hasColab ? newCompute : 'local',
            gpu: 'L4',
            autoStopColab: true,
            paint: newPaint,
            apose: newKind === 'monster',
            repair: true,
            autoRig: newKind === 'monster' && newAutoRig,
            rigMethod: env?.hasColab && newCompute !== 'local' ? 'unirig' : 'shape_skeleton',
            stageForImport: true,
          });
        } else {
          await handleQueueJob('gen3d', cleanName, {
            prompt: uploadedPath ? undefined : newPrompt.trim(),
            image: uploadedPath,
            height: Number(newHeight) || (newKind === 'monster' ? 9 : 5),
            tris: newKind === 'monster' ? 19000 : 8000,
            paint: newPaint,
            apose: newKind === 'monster',
          });
        }
      }
      setCreateOpen(false);
      setNewName('');
      setNewPrompt('');
      setNewFile(null);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Could not create asset');
    }
  };

  const filteredAssets = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return assets;
    return assets.filter((a) => a.name.toLowerCase().includes(q));
  }, [assets, search]);

  const dotStatus = (a: AssetSummary) => {
    if (a.stages.rigged) return 'rigged';
    if (a.stages.fitted) return 'fitted';
    if (a.stages.shape || a.stages.image) return 'draft';
    return '';
  };

  const selectedJobLogs =
    selectedJobDetail?.logs || jobs.find((j) => j.id === selectedJobId)?.logTail || jobs[0]?.logTail || [];

  return (
    <div className="app-frame">
      {toast && <div className="toast-pill">{toast}</div>}

      {/* ── Zone 1: Left Translucent Sidebar ── */}
      {showSidebar && (
        <aside className="sidebar">
          <div className={`sidebar-drag-bar ${IS_MACOS_WEBKIT ? '' : 'no-traffic'}`}>
            {!IS_MACOS_WEBKIT && (
              <span style={{ fontWeight: 600, fontSize: 13, letterSpacing: '-0.01em' }}>Roblox Forge</span>
            )}
            <button
              className="mac-btn ghost icon-only"
              style={{ WebkitAppRegion: 'no-drag' } as React.CSSProperties}
              onClick={() => setShowSidebar(false)}
              title="Hide sidebar"
            >
              <PanelLeft size={15} />
            </button>
          </div>

          <div className="sidebar-top-actions">
            <button className="btn-create" onClick={() => setCreateOpen(true)}>
              <Plus size={15} strokeWidth={2.2} /> New Asset
            </button>
            <div className="search-field">
              <Search size={13} />
              <input
                className="field-input"
                style={{ paddingLeft: 28 }}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search assets"
              />
            </div>
          </div>

          <div className="sidebar-section-label">Assets · {filteredAssets.length}</div>

          <div className="sidebar-list">
            {filteredAssets.map((a) => (
              <div
                key={a.id}
                className={`asset-item ${selectedAssetId === a.id ? 'active' : ''}`}
                onClick={() => {
                  void loadAsset(a.id);
                  if (mode === 'desktop') void postAction('select_asset', { assetId: a.id }).catch(() => {});
                }}
              >
                <div className="asset-item-left">
                  <span
                    className={`status-dot ${dotStatus(a)}`}
                    title={a.stages.rigged ? 'Rigged' : a.stages.fitted ? 'Optimized' : 'Draft'}
                  />
                  <span className="asset-item-title">{a.name}</span>
                </div>
              </div>
            ))}
          </div>

          <div className="sidebar-footer">
            <button className="workspace-btn" onClick={() => void handleSwitchWorkspace()} title={env?.workspace}>
              <FolderOpen size={14} />
              <span>{env?.workspaceName || 'Select Project'}</span>
            </button>
            <button className="mac-btn ghost icon-only" onClick={() => void refreshState()} title="Refresh">
              <RefreshCw size={13} />
            </button>
          </div>
        </aside>
      )}

      {/* ── Zone 2: Center Hero 3D Stage ── */}
      <Viewport3D
        ref={viewportRef}
        assetTitle={assetDetail?.name || selectedAssetId || 'Roblox Forge'}
        modelData={modelData}
        modelName={selectedModel}
        loading={modelLoading}
        error={modelError}
        joints={joints}
        selectedJoint={selectedJoint}
        onSelectJoint={setSelectedJoint}
        onUpdateJoints={(next) => {
          setJoints(next);
          setJointsDirty(true);
        }}
        onSaveJoints={(mirrorLR) => void handleSaveJoints(mirrorLR)}
        jointsDirty={jointsDirty}
        savingJoints={savingJoints}
        onStatsChange={handleStatsChange}
        rigTool={rigTool}
        draftChainPoints={draftChainPoints}
        draftChainMirror={draftChainMirror}
        onAddChainPoint={handleAddChainPoint}
        onAddRigidZone={handleAddRigidZone}
        onAddCustomJoint={handleAddCustomJoint}
        heatmapBone={heatmapBone}
        liveAnimPreset={liveAnimPreset}
        activeLibraryClip={activeLibraryClip}
        armOffsetDeg={armOffsetDeg}
        onAutoArmOffset={setArmOffsetDeg}
        secondaryMotion={secondaryMotion}
        customKeyframes={customKeyframes}
        selectedPoseBone={selectedPoseBone}
        onSelectPoseBone={setSelectedPoseBone}
        headerLeftExtra={
          !showSidebar ? (
            <button
              className="mac-btn ghost icon-only"
              style={{ marginLeft: IS_MACOS_WEBKIT ? 64 : 0 }}
              onClick={() => setShowSidebar(true)}
              title="Show sidebar"
            >
              <PanelLeft size={15} />
            </button>
          ) : undefined
        }
        headerRight={
          <>
            <div className="activity-anchor">
              <button
                className={`mac-btn ${activeJobs.length > 0 ? 'primary' : 'ghost'}`}
                style={{ height: 28, padding: activeJobs.length > 0 ? '0 10px' : '0 8px', borderRadius: 999 }}
                onClick={() => setActivityOpen((v) => !v)}
                title="Background tasks & logs"
              >
                {activeJobs.length > 0 ? (
                  <>
                    <Loader2 size={12} className="spin" />
                    <span style={{ fontSize: 11.5 }}>{activeJobs.length} running</span>
                  </>
                ) : (
                  <Activity size={14} />
                )}
              </button>

              {activityOpen && (
                <div className="activity-popover">
                  <div className="activity-header">
                    <span>Activity</span>
                    <button className="mac-btn ghost icon-only" style={{ width: 22, height: 22 }} onClick={() => setActivityOpen(false)}>
                      <X size={13} />
                    </button>
                  </div>
                  <div className="activity-list">
                    {jobs.length === 0 ? (
                      <div style={{ padding: 14, textAlign: 'center', color: 'var(--label-tertiary)', fontSize: 12 }}>
                        No recent tasks
                      </div>
                    ) : (
                      jobs.slice(0, 12).map((j) => (
                        <div
                          key={j.id}
                          className={`activity-row ${(selectedJobId || jobs[0]?.id) === j.id ? 'selected' : ''}`}
                          onClick={() => void handleSelectJob(j.id)}
                        >
                          <div style={{ minWidth: 0, flex: 1 }}>
                            <div style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', fontWeight: 500 }}>
                              {j.label}
                            </div>
                            <div style={{ fontSize: 11, color: 'var(--label-tertiary)' }}>
                              {j.status} {j.elapsedSec != null ? `· ${j.elapsedSec}s` : ''}
                            </div>
                          </div>
                          {(j.status === 'running' || j.status === 'queued') && (
                            <button
                              className="mac-btn danger icon-only"
                              style={{ width: 22, height: 22 }}
                              onClick={(e) => {
                                e.stopPropagation();
                                void handleCancelJob(j.id);
                              }}
                              title="Stop"
                            >
                              <Square size={9} />
                            </button>
                          )}
                        </div>
                      ))
                    )}
                  </div>
                  {selectedJobLogs.length > 0 && (
                    <div className="activity-logs">{selectedJobLogs.join('\n')}</div>
                  )}
                </div>
              )}
            </div>

            {!showRight && (
              <button className="mac-btn ghost icon-only" onClick={() => setShowRight(true)} title="Show AGY & Studio panel">
                <PanelRight size={15} />
              </button>
            )}
          </>
        }
      />

      {/* ── Zone 3: Right Antigravity-Style Pane (AGY | Studio) ── */}
      {showRight && (
        <aside className="right-column">
          <div className="right-header">
            {mode === 'desktop' ? (
              <div className="segmented">
                <button
                  className={`segmented-btn ${rightMode === 'autopilot' ? 'active' : ''}`}
                  style={{ padding: '0 9px' }}
                  onClick={() => setRightMode('autopilot')}
                >
                  <Zap size={12} /> Auto
                </button>
                <button
                  className={`segmented-btn ${rightMode === 'studio' ? 'active' : ''}`}
                  style={{ padding: '0 9px' }}
                  onClick={() => setRightMode('studio')}
                >
                  <SlidersHorizontal size={12} /> Studio
                </button>
                <button
                  className={`segmented-btn ${rightMode === 'agy' ? 'active' : ''}`}
                  style={{ padding: '0 9px' }}
                  onClick={() => setRightMode('agy')}
                >
                  <Sparkles size={12} /> AGY
                </button>
              </div>
            ) : (
              <span style={{ fontWeight: 600, fontSize: 13 }}>Studio</span>
            )}

            <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
              {mode === 'desktop' && rightMode === 'agy' && agy.messages.length > 0 && (
                <button
                  className="mac-btn ghost icon-only"
                  onClick={() => void fetch('/api/agy/reset', { method: 'POST' })}
                  title="New chat"
                >
                  <RotateCcw size={13} />
                </button>
              )}
              <button className="mac-btn ghost icon-only" onClick={() => setShowRight(false)} title="Hide panel">
                <PanelRight size={15} />
              </button>
            </div>
          </div>

          {mode === 'desktop' && rightMode === 'autopilot' ? (
            <AutopilotPanel
              env={env}
              colabStatus={colabStatus}
              runs={autopilotRuns}
              selectedAssetId={selectedAssetId}
              onRefreshColab={(force) => void handleRefreshColab(force)}
              onStopColab={() => void handleStopColab()}
              onStartAutopilot={handleStartAutopilot}
              onCancelAutopilot={handleCancelAutopilot}
              onOpenAsset={(aid) => {
                void loadAsset(aid);
                setRightMode('studio');
              }}
            />
          ) : mode === 'desktop' && rightMode === 'agy' ? (
            <AgyPanel
              agy={agy}
              models={agyModels}
              selectedAsset={selectedAssetId}
              onSend={(p, m) => void handleSendAgy(p, m)}
              onStop={() => void fetch('/api/agy/stop', { method: 'POST' })}
            />
          ) : (
            <Inspector
              mode={mode}
              env={env}
              asset={assetDetail}
              animations={animations}
              selectedModel={selectedModel}
              onSelectModel={(rel) => selectedAssetId && void loadModel(selectedAssetId, rel)}
              onLoadMixamoClip={(rel) => void loadAsset('__mixamo__', rel)}
              stats={meshStats}
              activeTab={activeTab}
              onTabChange={setActiveTab}
              imageCache={imageCache}
              onRequestImage={(rel) => void handleRequestImage(rel)}
              onOpenLightbox={(title, url) => setLightbox({ title, url })}
              onQueueJob={(stage, name, params) => void handleQueueJob(stage, name, params)}
              onStageImport={(rel) => void handleStageImport(rel)}
              onClearImport={() => void handleClearImport()}
              onUploadRef={mode === 'desktop' ? (name, f) => void handleUploadRef(name, f) : undefined}
              onToggleBones={(show) => viewportRef.current?.setSkeletonVisible(show)}
              onSendAgentPrompt={(p) => void handleSendAgy(p)}
              joints={joints}
              selectedJoint={selectedJoint}
              onSelectJoint={setSelectedJoint}
              onUpdateJoints={(next) => {
                setJoints(next);
                setJointsDirty(true);
              }}
              onInitTemplate={(tpl) => void handleInitTemplate(tpl)}
              onSaveAndBuildRig={(p) => void handleSaveAndBuildRig(p)}
              rigTool={rigTool}
              onSetRigTool={(t) => {
                setRigTool(t);
                if (t !== 'draw_chain') setDraftChainPoints([]);
                if (t === 'pose') setLiveAnimPreset('rest');
              }}
              newJointName={newJointName}
              onSetNewJointName={setNewJointName}
              newJointParent={newJointParent}
              onSetNewJointParent={setNewJointParent}
              onDeleteJoint={handleDeleteJoint}
              draftChainPoints={draftChainPoints}
              draftChainMirror={draftChainMirror}
              onSetDraftChainMirror={setDraftChainMirror}
              onUndoDraftPoint={() => setDraftChainPoints((prev) => prev.slice(0, -1))}
              onClearDraftPoints={() => setDraftChainPoints([])}
              onCommitChain={handleCommitChain}
              pinBone={pinBone}
              onSetPinBone={setPinBone}
              pinRadius={pinRadius}
              onSetPinRadius={setPinRadius}
              heatmapOn={heatmapOn}
              onToggleHeatmap={handleToggleHeatmap}
              heatmapBone={heatmapBone}
              onSelectHeatmapBone={setHeatmapBone}
              liveAnimPreset={liveAnimPreset}
              onSetLiveAnimPreset={setLiveAnimPreset}
              secondaryMotion={secondaryMotion}
              onSetSecondaryMotion={setSecondaryMotion}
              activeLibraryClip={activeLibraryClip}
              loadingClipId={loadingClipId}
              armOffsetDeg={armOffsetDeg}
              onSetArmOffsetDeg={setArmOffsetDeg}
              onSearchLibrary={handleSearchLibrary}
              onPlayLibraryClip={handlePlayLibraryClip}
              onExportLibraryClip={handleExportLibraryClip}
              selectedPoseBone={selectedPoseBone}
              onSelectPoseBone={setSelectedPoseBone}
              customKeyframes={customKeyframes}
              onAddKeyframe={handleAddKeyframe}
              onDeleteKeyframe={(id) => setCustomKeyframes((prev) => prev.filter((k) => k.id !== id))}
              onResetPose={() => viewportRef.current?.resetPose()}
              onExportCustomAnim={(name, prio) => void handleExportCustomAnim(name, prio)}
              auditReport={auditReport}
              auditing={auditing}
              onRunAudit={(preset) => void handleRunAudit(preset)}
              onExtractShapeSkeleton={() => void handleExtractShapeSkeleton()}
            />
          )}
        </aside>
      )}

      {/* ── Guided Create New Asset Sheet ── */}
      {createOpen && (
        <div className="sheet-backdrop" onClick={() => setCreateOpen(false)}>
          <div className="sheet-card" onClick={(e) => e.stopPropagation()}>
            <div className="sheet-header">
              <span className="sheet-title">New Asset</span>
              <button className="mac-btn ghost icon-only" onClick={() => setCreateOpen(false)}>
                <X size={15} />
              </button>
            </div>
            <div className="sheet-body">
              <div className="segmented" style={{ width: '100%' }}>
                <button
                  className={`segmented-btn ${newKind === 'monster' ? 'active' : ''}`}
                  style={{ flex: 1, justifyContent: 'center' }}
                  onClick={() => {
                    setNewKind('monster');
                    setNewHeight('9');
                  }}
                >
                  Character / Monster
                </button>
                <button
                  className={`segmented-btn ${newKind === 'prop' ? 'active' : ''}`}
                  style={{ flex: 1, justifyContent: 'center' }}
                  onClick={() => {
                    setNewKind('prop');
                    setNewHeight('5');
                  }}
                >
                  3D Prop
                </button>
                <button
                  className={`segmented-btn ${newKind === 'image' ? 'active' : ''}`}
                  style={{ flex: 1, justifyContent: 'center' }}
                  onClick={() => setNewKind('image')}
                >
                  Concept Image
                </button>
              </div>

              <div className="field-group">
                <label>Name</label>
                <input
                  className="field-input"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="e.g. swamp_warden"
                  autoFocus
                />
              </div>

              <div className="field-group">
                <label>Describe what you want</label>
                <textarea
                  className="field-input"
                  rows={3}
                  value={newPrompt}
                  onChange={(e) => setNewPrompt(e.target.value)}
                  placeholder={
                    newKind === 'monster'
                      ? 'Dark hooded lantern guardian in weathered robes, fully covered, symmetrical A-pose…'
                      : 'Weathered mossy stone shrine lantern with iron chains…'
                  }
                />
              </div>

              {mode === 'desktop' && newKind !== 'image' && (
                <>
                  <input
                    ref={createFileRef}
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    style={{ display: 'none' }}
                    onChange={(e) => setNewFile(e.target.files?.[0] || null)}
                  />
                  <div
                    className="drop-area"
                    onClick={() => createFileRef.current?.click()}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={(e) => {
                      e.preventDefault();
                      const f = e.dataTransfer.files?.[0];
                      if (f) setNewFile(f);
                    }}
                  >
                    {newFile ? `Selected image: ${newFile.name}` : 'Or drop a reference image here'}
                  </div>
                </>
              )}

              {newKind !== 'image' && (
                <>
                  <div className="row-2" style={{ alignItems: 'center' }}>
                    <div className="field-group">
                      <label>Height (studs)</label>
                      <input className="field-input" type="number" step="0.5" value={newHeight} onChange={(e) => setNewHeight(e.target.value)} />
                    </div>
                    <div className="field-group">
                      <label>Compute</label>
                      <select
                        className="field-input"
                        value={env?.hasColab ? newCompute : 'local'}
                        onChange={(e) => setNewCompute(e.target.value as ComputeMode)}
                        disabled={!env?.hasColab}
                      >
                        <option value="hybrid">Hybrid (Mac + Colab L4)</option>
                        <option value="local">Mac Only (Free, 0 CU)</option>
                      </select>
                    </div>
                  </div>
                  <div className="row-2">
                    <label className="toggle-line" style={{ fontSize: 11.5 }}>
                      <span>Paint PBR textures</span>
                      <input type="checkbox" checked={newPaint} onChange={(e) => setNewPaint(e.target.checked)} />
                    </label>
                    {newKind === 'monster' && (
                      <label className="toggle-line" style={{ fontSize: 11.5 }}>
                        <span>Auto-Rig &amp; Stage</span>
                        <input type="checkbox" checked={newAutoRig} onChange={(e) => setNewAutoRig(e.target.checked)} />
                      </label>
                    )}
                  </div>
                </>
              )}
            </div>
            <div className="sheet-footer">
              <button className="mac-btn ghost" onClick={() => setCreateOpen(false)}>Cancel</button>
              <button className="mac-btn primary" onClick={() => void handleCreateSubmit()}>
                Generate
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── Clean Image Lightbox ── */}
      {lightbox && (
        <div className="sheet-backdrop" onClick={() => setLightbox(null)}>
          <div className="sheet-card" style={{ width: 'auto', maxWidth: '88vw', maxHeight: '88vh' }} onClick={(e) => e.stopPropagation()}>
            <div className="sheet-header" style={{ padding: '12px 16px' }}>
              <span style={{ fontWeight: 600, fontSize: 13 }}>{lightbox.title}</span>
              <button className="mac-btn ghost icon-only" onClick={() => setLightbox(null)}>
                <X size={15} />
              </button>
            </div>
            <div style={{ padding: '0 14px 14px', display: 'grid', placeItems: 'center' }}>
              <img src={lightbox.url} alt={lightbox.title} style={{ maxWidth: '82vw', maxHeight: '76vh', borderRadius: 10 }} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
