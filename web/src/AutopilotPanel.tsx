import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  Cloud,
  Cpu,
  Loader2,
  Play,
  Power,
  RefreshCw,
  Square,
  XCircle,
  Zap,
} from 'lucide-react';
import type { AutopilotRun, ColabStatus, ComputeMode, EnvInfo } from './types';

interface AutopilotPanelProps {
  env: EnvInfo | null;
  colabStatus: ColabStatus | null;
  runs: AutopilotRun[];
  selectedAssetId: string;
  onRefreshColab: (force?: boolean) => void;
  onStopColab: () => void;
  onStartAutopilot: (config: Record<string, unknown>) => Promise<void>;
  onCancelAutopilot: (runId: string) => Promise<void>;
  onOpenAsset: (assetId: string) => void;
}

export const AutopilotPanel: React.FC<AutopilotPanelProps> = ({
  env,
  colabStatus,
  runs,
  selectedAssetId,
  onRefreshColab,
  onStopColab,
  onStartAutopilot,
  onCancelAutopilot,
  onOpenAsset,
}) => {
  const [computeMode, setComputeMode] = useState<ComputeMode>(env?.hasColab ? 'hybrid' : 'local');
  const [gpu, setGpu] = useState<'L4' | 'T4' | 'A100'>('L4');
  const [kind, setKind] = useState<'character' | 'prop'>('character');
  const [height, setHeight] = useState('9');
  const [batchText, setBatchText] = useState('');
  const [useSelectedAsset, setUseSelectedAsset] = useState(false);

  const [apose, setApose] = useState(true);
  const [paint, setPaint] = useState(true);
  const [paintHq, setPaintHq] = useState(false);
  const [repair, setRepair] = useState(true);
  const [retopo, setRetopo] = useState(false);
  const [autoRig, setAutoRig] = useState(true);
  const [rigMethod, setRigMethod] = useState<'unirig' | 'shape_skeleton'>('unirig');
  const [flattenAlbedo, setFlattenAlbedo] = useState(false);
  const [generateCollision, setGenerateCollision] = useState(false);
  const [autoStopColab, setAutoStopColab] = useState(true);
  const [stageForImport, setStageForImport] = useState(true);
  const [launching, setLaunching] = useState(false);

  useEffect(() => {
    onRefreshColab(false);
  }, []);

  const activeRun = runs.find((r) => r.status === 'running' || r.status === 'cancelling') || runs[0] || null;
  const isRunning = Boolean(activeRun && (activeRun.status === 'running' || activeRun.status === 'cancelling'));

  const parseBatchItems = () => {
    if (useSelectedAsset && selectedAssetId) {
      return [{ name: selectedAssetId, prompt: '', kind, height: Number(height) || (kind === 'character' ? 9 : 5) }];
    }
    const lines = batchText
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean);
    return lines.map((line, idx) => {
      const colon = line.indexOf(':');
      if (colon > 0 && colon < 32 && !line.slice(0, colon).includes(' ')) {
        const name = line.slice(0, colon).trim();
        const prompt = line.slice(colon + 1).trim();
        return { name, prompt, kind, height: Number(height) || (kind === 'character' ? 9 : 5) };
      }
      const slug = line
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '_')
        .replace(/^_|_$/g, '')
        .slice(0, 24) || `asset_${idx + 1}`;
      return { name: slug, prompt: line, kind, height: Number(height) || (kind === 'character' ? 9 : 5) };
    });
  };

  const handleLaunch = async () => {
    const items = parseBatchItems();
    if (items.length === 0) return;
    setLaunching(true);
    try {
      await onStartAutopilot({
        items,
        computeMode,
        gpu,
        autoStopColab,
        apose: kind === 'character' && apose,
        paint,
        paintHq,
        repair,
        retopo,
        autoRig: kind === 'character' && autoRig,
        rigMethod: computeMode === 'local' ? 'shape_skeleton' : rigMethod,
        flattenAlbedo,
        generateCollision,
        stageForImport,
      });
    } finally {
      setLaunching(false);
    }
  };

  const colabSessions = colabStatus?.sessions || [];

  return (
    <div className="studio-scroll">
      {/* ── Hybrid Hardware & Colab Compute Card ── */}
      <div className="advanced-box" style={{ gap: 8 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <span style={{ fontSize: 12, fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <Zap size={13} color="#ff9f0a" /> Hybrid Mac + Colab Engine
          </span>
          <button
            className="mac-btn ghost icon-only"
            style={{ width: 22, height: 22 }}
            onClick={() => onRefreshColab(true)}
            title="Refresh Colab units & sessions"
          >
            <RefreshCw size={11} />
          </button>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6, fontSize: 11 }}>
          <div style={{ padding: '6px 8px', borderRadius: 8, background: 'rgba(48,209,88,0.08)', border: '1px solid rgba(48,209,88,0.22)' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontWeight: 600, color: '#86efac' }}>
              <Cpu size={11} /> Mac (Free)
            </div>
            <div style={{ color: 'var(--label-secondary)', fontSize: 10.5, marginTop: 2 }}>
              2D · Cutout · Mesh Tools · Blender
            </div>
          </div>

          <div
            style={{
              padding: '6px 8px',
              borderRadius: 8,
              background: colabStatus?.available ? 'rgba(10,132,255,0.1)' : 'rgba(255,255,255,0.04)',
              border: `1px solid ${colabStatus?.available ? 'rgba(10,132,255,0.3)' : 'var(--separator)'}`,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontWeight: 600, color: colabStatus?.available ? '#93c5fd' : 'var(--label-secondary)' }}>
              <Cloud size={11} /> Colab GPU
            </div>
            <div style={{ color: 'var(--label-secondary)', fontSize: 10.5, marginTop: 2 }}>
              {colabStatus?.available
                ? colabStatus.computeUnits != null
                  ? `${colabStatus.computeUnits} units · ${colabSessions.length} active`
                  : `CLI Ready · ${colabSessions.length} active`
                : 'CLI not detected'}
            </div>
          </div>
        </div>

        {colabSessions.length > 0 && (
          <button
            className="mac-btn danger"
            style={{ width: '100%', height: 26, fontSize: 11 }}
            onClick={onStopColab}
          >
            <Power size={11} /> Stop Active Colab VM ({colabSessions.length})
          </button>
        )}

        <div className="segmented" style={{ width: '100%' }}>
          <button
            className={`segmented-btn ${computeMode === 'hybrid' ? 'active' : ''}`}
            style={{ flex: 1, justifyContent: 'center', fontSize: 11, padding: '0 4px' }}
            onClick={() => setComputeMode('hybrid')}
            disabled={!env?.hasColab}
            title="Mac handles 2D + Mesh Tools + Blender; Colab batches Hy2.1 3D + UniRig in 1 VM then auto-stops"
          >
            Hybrid
          </button>
          <button
            className={`segmented-btn ${computeMode === 'local' ? 'active' : ''}`}
            style={{ flex: 1, justifyContent: 'center', fontSize: 11, padding: '0 4px' }}
            onClick={() => setComputeMode('local')}
            title="100% free on Apple Silicon Mac (0 Colab units)"
          >
            Mac Only
          </button>
          <button
            className={`segmented-btn ${computeMode === 'colab' ? 'active' : ''}`}
            style={{ flex: 1, justifyContent: 'center', fontSize: 11, padding: '0 4px' }}
            onClick={() => setComputeMode('colab')}
            disabled={!env?.hasColab}
          >
            Colab GPU
          </button>
        </div>

        {computeMode !== 'local' && (
          <div className="row-2" style={{ alignItems: 'center' }}>
            <div className="field-group">
              <label>Colab GPU</label>
              <select className="field-input" value={gpu} onChange={(e) => setGpu(e.target.value as 'L4' | 'T4' | 'A100')}>
                <option value="L4">L4 (Best value ~2.3 CU/h)</option>
                <option value="T4">T4 (Budget)</option>
                <option value="A100">A100 (Fastest)</option>
              </select>
            </div>
            <label className="toggle-line" style={{ paddingTop: 16, fontSize: 11 }}>
              <span>Auto-stop VM</span>
              <input type="checkbox" checked={autoStopColab} onChange={(e) => setAutoStopColab(e.target.checked)} />
            </label>
          </div>
        )}
      </div>

      {/* ── Asset Queue Input ── */}
      <div className="advanced-box" style={{ gap: 8 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <span style={{ fontSize: 12, fontWeight: 600 }}>Assets to Automate</span>
          {selectedAssetId && !selectedAssetId.startsWith('__') && (
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 11, color: 'var(--label-secondary)', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={useSelectedAsset}
                onChange={(e) => setUseSelectedAsset(e.target.checked)}
              />
              Use "{selectedAssetId}"
            </label>
          )}
        </div>

        <div className="row-2">
          <div className="field-group">
            <label>Asset type</label>
            <select
              className="field-input"
              value={kind}
              onChange={(e) => {
                const k = e.target.value as 'character' | 'prop';
                setKind(k);
                setHeight(k === 'character' ? '9' : '5');
              }}
            >
              <option value="character">Character / Monster</option>
              <option value="prop">Static 3D Prop</option>
            </select>
          </div>
          <div className="field-group">
            <label>Height (studs)</label>
            <input className="field-input" type="number" step="0.5" value={height} onChange={(e) => setHeight(e.target.value)} />
          </div>
        </div>

        {!useSelectedAsset && (
          <div className="field-group">
            <label>One asset per line (optional `name: prompt`)</label>
            <textarea
              className="field-input"
              rows={4}
              value={batchText}
              onChange={(e) => setBatchText(e.target.value)}
              placeholder={
                kind === 'character'
                  ? 'swamp_warden: dark hooded swamp guardian in tattered mossy cloak\nstone_golem: cracked ancient obsidian golem with glowing runes'
                  : 'shrine_lantern: weathered mossy stone lantern with iron chains\ncursed_chest: ironbound wooden treasure chest'
              }
            />
          </div>
        )}

        {/* ── End-to-End Stage Toggles ── */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5, paddingTop: 2 }}>
          {kind === 'character' && (
            <label className="toggle-line" style={{ fontSize: 11.5 }}>
              <span>1. Auto A-Pose Redraw (Mac FLUX.2)</span>
              <input type="checkbox" checked={apose} onChange={(e) => setApose(e.target.checked)} />
            </label>
          )}
          <label className="toggle-line" style={{ fontSize: 11.5 }}>
            <span>2. PBR Textures ({computeMode === 'local' ? 'Mac MLX' : `Colab Hy2.1`})</span>
            <input type="checkbox" checked={paint} onChange={(e) => setPaint(e.target.checked)} />
          </label>
          {paint && computeMode !== 'local' && (
            <label className="toggle-line" style={{ fontSize: 11, paddingLeft: 12, color: 'var(--label-secondary)' }}>
              <span>HQ 9-view / 768px Colab Paint (~2× time)</span>
              <input type="checkbox" checked={paintHq} onChange={(e) => setPaintHq(e.target.checked)} />
            </label>
          )}
          <label className="toggle-line" style={{ fontSize: 11.5 }}>
            <span>3. UV-Preserving Topology Repair (Mac)</span>
            <input type="checkbox" checked={repair} onChange={(e) => setRepair(e.target.checked)} />
          </label>
          <label className="toggle-line" style={{ fontSize: 11.5 }}>
            <span>4. Full Watertight Auto-Retopo + Bake (Mac)</span>
            <input type="checkbox" checked={retopo} onChange={(e) => setRetopo(e.target.checked)} />
          </label>
          {kind === 'character' && (
            <>
              <label className="toggle-line" style={{ fontSize: 11.5 }}>
                <span>5. Auto-Rig to Roblox Skinned FBX</span>
                <input type="checkbox" checked={autoRig} onChange={(e) => setAutoRig(e.target.checked)} />
              </label>
              {autoRig && computeMode !== 'local' && (
                <select
                  className="field-input"
                  style={{ height: 26, fontSize: 11 }}
                  value={rigMethod}
                  onChange={(e) => setRigMethod(e.target.value as 'unirig' | 'shape_skeleton')}
                >
                  <option value="unirig">Rig via Colab UniRig (Best for Humanoids)</option>
                  <option value="shape_skeleton">Rig via Local Curve-Skeleton (Any Creature, 0 CU)</option>
                </select>
              )}
            </>
          )}
          <div className="row-2">
            <label className="toggle-line" style={{ fontSize: 11 }}>
              <span>Flatten Albedo</span>
              <input type="checkbox" checked={flattenAlbedo} onChange={(e) => setFlattenAlbedo(e.target.checked)} />
            </label>
            <label className="toggle-line" style={{ fontSize: 11 }}>
              <span>CoACD Collider</span>
              <input type="checkbox" checked={generateCollision} onChange={(e) => setGenerateCollision(e.target.checked)} />
            </label>
          </div>
          <label className="toggle-line" style={{ fontSize: 11.5 }}>
            <span>6. Game-Ready Audit + Stage in assets/import/</span>
            <input type="checkbox" checked={stageForImport} onChange={(e) => setStageForImport(e.target.checked)} />
          </label>
        </div>

        <button
          className="mac-btn primary"
          style={{ width: '100%', height: 34, marginTop: 4 }}
          disabled={isRunning || launching || (!useSelectedAsset && !batchText.trim())}
          onClick={() => void handleLaunch()}
        >
          {launching || isRunning ? <Loader2 size={13} className="spin" /> : <Play size={13} />}
          {isRunning ? 'Autopilot Running…' : `Launch Autopilot (${useSelectedAsset ? 1 : parseBatchItems().length || 0})`}
        </button>
      </div>

      {/* ── Live Autopilot Run Progress & Logs ── */}
      {activeRun && (
        <div className="advanced-box" style={{ gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: 12, fontWeight: 600, display: 'flex', alignItems: 'center', gap: 5 }}>
                {isRunning && <Loader2 size={12} className="spin" color="#0a84ff" />}
                {activeRun.status === 'done' && <CheckCircle2 size={12} color="#30d158" />}
                {(activeRun.status === 'failed' || activeRun.status === 'cancelled') && <XCircle size={12} color="#ff453a" />}
                <span>Run {activeRun.id}</span>
              </div>
              <div style={{ fontSize: 10.5, color: 'var(--label-secondary)' }}>{activeRun.currentStage}</div>
            </div>
            {isRunning && (
              <button
                className="mac-btn danger"
                style={{ height: 24, padding: '0 8px', fontSize: 11 }}
                onClick={() => void onCancelAutopilot(activeRun.id)}
              >
                <Square size={9} /> Stop
              </button>
            )}
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            {activeRun.items.map((it) => (
              <div
                key={it.name}
                style={{
                  padding: '6px 8px',
                  borderRadius: 8,
                  background: 'rgba(255,255,255,0.035)',
                  border: '1px solid var(--separator)',
                  cursor: it.status === 'done' ? 'pointer' : 'default',
                }}
                onClick={() => it.status === 'done' && onOpenAsset(it.name)}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 11.5 }}>
                  <b>{it.name}</b>
                  <span style={{ fontSize: 10.5, color: it.status === 'failed' ? '#ff6961' : it.status === 'done' ? '#30d158' : '#93c5fd' }}>
                    {it.stage} · {it.progress}%
                  </span>
                </div>
                <div style={{ height: 3, borderRadius: 2, background: 'rgba(255,255,255,0.08)', marginTop: 4, overflow: 'hidden' }}>
                  <div
                    style={{
                      width: `${it.progress}%`,
                      height: '100%',
                      background: it.status === 'failed' ? '#ff453a' : it.status === 'done' ? '#30d158' : '#0a84ff',
                      transition: 'width 200ms ease',
                    }}
                  />
                </div>
                {it.audit && (
                  <div style={{ fontSize: 10, color: 'var(--label-secondary)', marginTop: 3 }}>
                    Roblox Audit: {it.audit.pass} pass · {it.audit.warn} warn · {it.audit.fail} fail
                  </div>
                )}
                {it.error && <div style={{ fontSize: 10.5, color: '#ff6961', marginTop: 3 }}>{it.error}</div>}
              </div>
            ))}
          </div>

          {activeRun.logs.length > 0 && (
            <div className="activity-logs" style={{ maxHeight: 150, fontSize: 10.5 }}>
              {activeRun.logs.slice(-24).join('\n')}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
