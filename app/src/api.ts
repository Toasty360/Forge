/**
 * Typed REST + WebSocket client for the local Forge v2 Python engine sidecar.
 * Port is provided by Tauri (`window.__FORGE_ENGINE_PORT__` or `invoke('engine_port')`)
 * and defaults to 47822 in development (spec section 10.1).
 */
import type {
  AssetRecord,
  CanvasDoc,
  ColabStatus,
  DefaultExecutor,
  HealthResponse,
  JobDetail,
  JobRecord,
  JobWsEvent,
  NodeSpec,
  ProjectSummary,
  RunItemPayload,
  Settings,
  TemplateInfo,
} from './types';

declare global {
  interface Window {
    __FORGE_ENGINE_PORT__?: number;
    __TAURI_INTERNALS__?: unknown;
  }
}

let enginePort = 47822;

export async function resolveEnginePort(): Promise<number> {
  if (typeof window !== 'undefined' && window.__FORGE_ENGINE_PORT__) {
    enginePort = window.__FORGE_ENGINE_PORT__;
    return enginePort;
  }
  const params = new URLSearchParams(window.location.search);
  const qp = params.get('port');
  if (qp && /^\d+$/.test(qp)) {
    enginePort = Number(qp);
    return enginePort;
  }
  if (typeof window !== 'undefined' && window.__TAURI_INTERNALS__) {
    try {
      const { invoke } = await import('@tauri-apps/api/core');
      const port = await invoke<number>('engine_port');
      if (port) {
        enginePort = port;
        return enginePort;
      }
    } catch {
      // Fall back to default dev port 47822
    }
  }
  return enginePort;
}

export function getEngineBaseUrl(): string {
  return `http://127.0.0.1:${enginePort}`;
}

export function assetFileUrl(assetId: string, opts?: { item?: number; variant?: string }): string {
  const q = new URLSearchParams();
  if (opts?.item !== undefined) q.set('item', String(opts.item));
  if (opts?.variant) q.set('variant', opts.variant);
  const qs = q.toString();
  return `${getEngineBaseUrl()}/assets/${encodeURIComponent(assetId)}/file${qs ? `?${qs}` : ''}`;
}

export function assetThumbUrl(assetId: string, cacheBust?: string): string {
  return `${getEngineBaseUrl()}/assets/${encodeURIComponent(assetId)}/thumb${cacheBust ? `?v=${encodeURIComponent(cacheBust)}` : ''}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${getEngineBaseUrl()}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (data?.detail) detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<HealthResponse>('/health'),
  nodes: () => request<NodeSpec[]>('/nodes'),
  templates: () => request<TemplateInfo[]>('/templates'),

  listProjects: () => request<ProjectSummary[]>('/projects'),
  createProject: (body: { name?: string; template_id?: string | null; default_executor?: DefaultExecutor }) =>
    request<{ project_id: string; path: string }>('/projects', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  loadProject: (id: string) => request<CanvasDoc>(`/projects/${encodeURIComponent(id)}`),
  patchProject: (id: string, body: { name?: string; default_executor?: DefaultExecutor }) =>
    request<CanvasDoc>(`/projects/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  deleteProject: (id: string) =>
    request<{ status: string }>(`/projects/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  saveCanvas: (id: string, canvas: CanvasDoc) =>
    request<{ saved_at: string }>(`/projects/${encodeURIComponent(id)}/canvas`, {
      method: 'PUT',
      body: JSON.stringify(canvas),
    }),

  listAssets: (projectId: string) => request<AssetRecord[]>(`/projects/${encodeURIComponent(projectId)}/assets`),
  importAsset: async (projectId: string, file: File, opts?: { nodeId?: string; libraryHandle?: string }) => {
    const fd = new FormData();
    fd.append('file', file);
    if (opts?.nodeId) fd.append('node_id', opts.nodeId);
    if (opts?.libraryHandle) fd.append('library_handle', opts.libraryHandle);
    return request<AssetRecord>(`/projects/${encodeURIComponent(projectId)}/assets/import`, {
      method: 'POST',
      body: fd,
    });
  },
  uploadAssetThumb: async (assetId: string, blob: Blob) => {
    const res = await fetch(`${getEngineBaseUrl()}/assets/${encodeURIComponent(assetId)}/thumb`, {
      method: 'PUT',
      headers: { 'Content-Type': 'image/png' },
      body: blob,
    });
    if (!res.ok) throw new Error(`thumb upload failed: ${res.status}`);
    return (await res.json()) as AssetRecord;
  },
  deleteAsset: (assetId: string) =>
    request<{ status: string; asset_id: string }>(`/assets/${encodeURIComponent(assetId)}`, { method: 'DELETE' }),
  getAssetSkeleton: (assetId: string) =>
    request<{ joints: Record<string, { parent: string | null; pivot: [number, number, number] }> }>(
      `/assets/${encodeURIComponent(assetId)}/skeleton`,
    ),
  reskinAsset: (assetId: string, body: { joints: Record<string, { parent: string | null; pivot: [number, number, number] }> }) =>
    request<AssetRecord>(`/assets/${encodeURIComponent(assetId)}/reskin`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  revealInFinder: (path: string) =>
    request<{ status: string; path: string }>('/system/reveal', {
      method: 'POST',
      body: JSON.stringify({ path }),
    }),

  runNode: (item: RunItemPayload) =>
    request<{ job_id: string }>('/jobs/run-node', {
      method: 'POST',
      body: JSON.stringify(item),
    }),
  runBatch: (body: {
    project_id: string;
    items: RunItemPayload[];
    edges: Array<{ source: string; source_port: string; target: string; target_port: string }>;
  }) =>
    request<{ batch_id: string; job_ids: string[]; skipped_node_ids: string[] }>('/jobs/run-batch', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  cancelJob: (jobId: string) =>
    request<{ status: string }>(`/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' }),
  listJobs: (projectId?: string) =>
    request<JobRecord[]>(`/jobs${projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''}`),
  getJob: (jobId: string) => request<JobDetail>(`/jobs/${encodeURIComponent(jobId)}`),

  colabStatus: () => request<ColabStatus>('/colab/status'),
  colabConnect: (runtime = 'L4') =>
    request<ColabStatus & { status: string }>(`/colab/connect?runtime=${encodeURIComponent(runtime)}`, { method: 'POST' }),
  colabDisconnect: () =>
    request<ColabStatus & { status: string }>('/colab/disconnect', { method: 'POST' }),

  getSettings: () => request<Settings>('/settings'),
  putSettings: (settings: Settings) =>
    request<Settings>('/settings', { method: 'PUT', body: JSON.stringify(settings) }),
};

export function connectJobsSocket(
  onEvent: (ev: JobWsEvent) => void,
  onReconnect?: () => void,
): () => void {
  let ws: WebSocket | null = null;
  let closed = false;
  let hasConnectedOnce = false;
  let timer: number | null = null;

  const open = () => {
    if (closed) return;
    ws = new WebSocket(`ws://127.0.0.1:${enginePort}/ws/jobs`);
    ws.onopen = () => {
      if (hasConnectedOnce && onReconnect) onReconnect();
      hasConnectedOnce = true;
    };
    ws.onmessage = (msg) => {
      try {
        onEvent(JSON.parse(msg.data) as JobWsEvent);
      } catch {
        // ignore malformed frames
      }
    };
    ws.onclose = () => {
      if (!closed) {
        timer = window.setTimeout(open, 1200);
      }
    };
    ws.onerror = () => {
      ws?.close();
    };
  };

  open();
  return () => {
    closed = true;
    if (timer !== null) window.clearTimeout(timer);
    ws?.close();
  };
}
