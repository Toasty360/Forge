import React, { useMemo } from 'react';
import { AlertTriangle, ChevronLeft, ChevronRight, Columns2, FolderOpen, Play, Square } from 'lucide-react';
import { api, assetThumbUrl } from '../api';
import { evaluateCondition, getInputAssetKinds, getMissingInputs, getSelectedAssetId } from '../canvas/edges';
import { useForge } from '../store/useForgeStore';
import type { PropSpec } from '../types';

interface Props {
  width: number;
}

export const PropertiesPanel: React.FC<Props> = ({ width }) => {
  const {
    canvas,
    specs,
    assets,
    thumbVersions,
    colab,
    selectedNodeIds,
    renameNode,
    updateNodeProperty,
    setSelectedHistory,
    runNode,
    cancelJob,
    updateProjectExecutor,
    setViewer,
    setCompare,
    setJointEditor,
    setMarkEditorNodeId,
    showToast,
  } = useForge();

  const node = useMemo(() => {
    if (!canvas || selectedNodeIds.length !== 1) return null;
    return canvas.nodes.find((n) => n.id === selectedNodeIds[0]) ?? null;
  }, [canvas, selectedNodeIds]);

  const spec = node ? specs[node.type] : undefined;

  const inputKinds = useMemo(() => {
    if (!canvas || !node) return {};
    return getInputAssetKinds(node, canvas.nodes, canvas.edges, assets);
  }, [assets, canvas, node]);

  const missingInputs = useMemo(() => {
    if (!canvas || !node || !spec) return [];
    return getMissingInputs(node, spec, canvas.nodes, canvas.edges);
  }, [canvas, node, spec]);

  if (!canvas) {
    return (
      <aside style={{ width, background: 'var(--bg-panel)', borderLeft: '1px solid var(--border-default)', padding: 12 }}>
        <div className="panel-heading">Properties</div>
      </aside>
    );
  }

  // No single node selected -> Project properties (spec section 3.2)
  if (!node || !spec) {
    const assetValues = Object.values(assets);
    const imgCount = assetValues.filter((a) => a.kind === 'image' || a.kind === 'view_set').length;
    const meshCount = assetValues.filter((a) => a.kind === 'mesh' || a.kind === 'rigged_mesh' || a.kind === 'animated_mesh').length;

    return (
      <aside
        style={{
          width,
          minWidth: 260,
          maxWidth: 380,
          background: 'var(--bg-panel)',
          borderLeft: '1px solid var(--border-default)',
          padding: 12,
          overflowY: 'auto',
          display: 'flex',
          flexDirection: 'column',
          gap: 14,
        }}
      >
        <div className="panel-heading">Project Properties</div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div>
            <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>Project name</div>
            <div style={{ fontWeight: 600 }}>{canvas.project.name}</div>
          </div>
          <div>
            <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>Created</div>
            <div className="mono" style={{ fontSize: 12 }}>{canvas.project.created_at}</div>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 6 }}>
            <div style={{ background: 'var(--bg-node)', padding: 8, borderRadius: 6, textAlign: 'center' }}>
              <div style={{ fontSize: 16, fontWeight: 600 }}>{canvas.nodes.length}</div>
              <div style={{ fontSize: 10, color: 'var(--text-secondary)' }}>Nodes</div>
            </div>
            <div style={{ background: 'var(--bg-node)', padding: 8, borderRadius: 6, textAlign: 'center' }}>
              <div style={{ fontSize: 16, fontWeight: 600 }}>{imgCount}</div>
              <div style={{ fontSize: 10, color: 'var(--text-secondary)' }}>Images</div>
            </div>
            <div style={{ background: 'var(--bg-node)', padding: 8, borderRadius: 6, textAlign: 'center' }}>
              <div style={{ fontSize: 16, fontWeight: 600 }}>{meshCount}</div>
              <div style={{ fontSize: 10, color: 'var(--text-secondary)' }}>3D</div>
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <label style={{ fontSize: 12, color: 'var(--text-secondary)' }}>Default executor</label>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4 }}>
              {(['mac', 'colab'] as const).map((ex) => (
                <button
                  key={ex}
                  onClick={() => void updateProjectExecutor(ex)}
                  style={{
                    background: canvas.project.default_executor === ex ? 'var(--accent)' : 'var(--bg-canvas)',
                    borderColor: canvas.project.default_executor === ex ? 'var(--accent)' : 'var(--border-default)',
                    color: canvas.project.default_executor === ex ? '#fff' : 'var(--text-primary)',
                  }}
                >
                  {ex === 'mac' ? 'Mac (M6)' : 'Colab L4'}
                </button>
              ))}
            </div>
          </div>

          <div style={{ background: 'var(--bg-node)', padding: 10, borderRadius: 6, border: '1px solid var(--border-default)' }}>
            <div className="panel-heading" style={{ marginBottom: 6 }}>Colab Session</div>
            <div style={{ fontSize: 12 }}>
              {colab?.connected ? `Connected · ${colab.runtime || 'L4'} (${colab.session_warm ? 'Warm' : 'Cold'})` : colab?.installed ? 'Disconnected' : 'CLI not installed'}
            </div>
            <div style={{ fontSize: 11, color: 'var(--text-secondary)', marginTop: 4 }}>
              {colab?.balance || 'balance not readable, track in Colab'}
            </div>
          </div>
        </div>
      </aside>
    );
  }

  const mergedProps = { ...spec.default_properties, ...node.properties };
  const activeWarnings = spec.warnings.filter((w) => evaluateCondition(w.when, mergedProps, inputKinds));
  const selectedAssetId = getSelectedAssetId(node);
  const selectedAsset = selectedAssetId ? assets[selectedAssetId] : undefined;

  const renderProp = (p: PropSpec) => {
    const enabled = !p.disabled && evaluateCondition(p.enabled_when, mergedProps, inputKinds);
    const val = mergedProps[p.key];

    return (
      <div key={p.key} style={{ display: 'flex', flexDirection: 'column', gap: 4, opacity: enabled ? 1 : 0.55 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <label style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{p.label}</label>
          {p.kind === 'slider' && <span className="mono" style={{ fontSize: 11 }}>{String(val ?? '')}</span>}
        </div>

        {p.kind === 'text' && (
          <input
            disabled={!enabled}
            value={String(val ?? '')}
            onChange={(e) => updateNodeProperty(node.id, p.key, e.target.value)}
          />
        )}

        {p.kind === 'textarea' && (
          <>
            <textarea
              disabled={!enabled}
              rows={3}
              value={String(val ?? '')}
              onChange={(e) => updateNodeProperty(node.id, p.key, e.target.value)}
            />
            {p.supports_handles && canvas.library.length > 0 && (
              <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                {canvas.library.map((entry) => (
                  <button
                    key={entry.handle}
                    className="mono"
                    style={{ padding: '2px 6px', fontSize: 10, color: 'var(--port-text)' }}
                    onClick={() => {
                      const cur = String(val ?? '');
                      const sep = cur && !cur.endsWith(' ') ? ' ' : '';
                      updateNodeProperty(node.id, p.key, `${cur}${sep}@${entry.handle}`);
                    }}
                  >
                    +@{entry.handle}
                  </button>
                ))}
              </div>
            )}
          </>
        )}

        {p.kind === 'select' && (
          <>
            <select
              disabled={!enabled}
              value={String(val ?? '')}
              onChange={(e) => updateNodeProperty(node.id, p.key, e.target.value)}
            >
              {(p.options ?? []).map((opt) => (
                <option key={String(opt.value)} value={String(opt.value)}>
                  {opt.label}
                </option>
              ))}
            </select>
            {(p.options ?? []).find((o) => String(o.value) === String(val))?.note && (
              <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                {(p.options ?? []).find((o) => String(o.value) === String(val))?.note}
              </div>
            )}
          </>
        )}

        {p.kind === 'segmented' && (
          <div style={{ display: 'flex', gap: 4 }}>
            {(p.options ?? []).map((opt) => {
              const active = String(val) === String(opt.value);
              return (
                <button
                  key={String(opt.value)}
                  disabled={!enabled}
                  onClick={() => updateNodeProperty(node.id, p.key, opt.value)}
                  style={{
                    flex: 1,
                    padding: '4px 6px',
                    fontSize: 11,
                    background: active ? 'var(--accent)' : 'var(--bg-canvas)',
                    borderColor: active ? 'var(--accent)' : 'var(--border-default)',
                    color: active ? '#fff' : 'var(--text-primary)',
                  }}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        )}

        {p.kind === 'slider' && (
          <input
            type="range"
            disabled={!enabled}
            min={p.min ?? 0}
            max={p.max ?? 1}
            step={p.step ?? 0.05}
            value={Number(val ?? p.default ?? 0)}
            onChange={(e) => updateNodeProperty(node.id, p.key, Number(e.target.value))}
            style={{ padding: 0 }}
          />
        )}

        {(p.kind === 'int' || p.kind === 'number') && (
          <input
            type="number"
            disabled={!enabled}
            min={p.min ?? undefined}
            max={p.max ?? undefined}
            step={p.step ?? (p.kind === 'int' ? 1 : 0.1)}
            value={val === null || val === undefined ? '' : Number(val)}
            placeholder={p.nullable ? 'Random' : undefined}
            onChange={(e) => {
              if (e.target.value === '' && p.nullable) {
                updateNodeProperty(node.id, p.key, null);
              } else {
                const n = Number(e.target.value);
                if (!Number.isNaN(n)) updateNodeProperty(node.id, p.key, p.kind === 'int' ? Math.round(n) : n);
              }
            }}
          />
        )}

        {p.kind === 'bool' && (
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: enabled ? 'pointer' : 'not-allowed' }}>
            <input
              type="checkbox"
              disabled={!enabled}
              checked={Boolean(val)}
              onChange={(e) => updateNodeProperty(node.id, p.key, e.target.checked)}
            />
            <span style={{ fontSize: 12 }}>{Boolean(val) ? 'Enabled' : 'Disabled'}</span>
          </label>
        )}

        {p.kind === 'list' && (
          <input
            disabled={!enabled}
            placeholder="Comma-separated parts (e.g. left_wing, right_wing)"
            value={Array.isArray(val) ? val.join(', ') : ''}
            onChange={(e) =>
              updateNodeProperty(
                node.id,
                p.key,
                e.target.value
                  .split(',')
                  .map((s) => s.trim())
                  .filter(Boolean),
              )
            }
          />
        )}

        {p.kind === 'button' && (
          <button
            disabled={!enabled}
            style={{ width: '100%' }}
            onClick={() => {
              if (p.key === 'joint_editor') {
                if (selectedAssetId) {
                  setJointEditor({ nodeId: node.id, assetId: selectedAssetId });
                } else {
                  showToast('Run Rig first to open the manual joint editor');
                }
              } else if (p.key === 'mark_editor') {
                setMarkEditorNodeId(node.id);
              }
            }}
          >
            {p.label}
          </button>
        )}

        {!enabled && p.disabled_note && (
          <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{p.disabled_note}</div>
        )}
        {enabled && p.help && <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{p.help}</div>}
      </div>
    );
  };

  return (
    <aside
      style={{
        width,
        minWidth: 260,
        maxWidth: 380,
        background: 'var(--bg-panel)',
        borderLeft: '1px solid var(--border-default)',
        padding: 12,
        overflowY: 'auto',
        display: 'flex',
        flexDirection: 'column',
        gap: 12,
      }}
    >
      <div className="panel-heading">Selected Node · {spec.group}</div>

      <input
        value={node.title}
        onChange={(e) => renameNode(node.id, e.target.value)}
        style={{ fontWeight: 600 }}
      />
      <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{spec.description}</div>

      {/* Warnings (e.g. HQ paint on 24 GB Mac swaps) */}
      {activeWarnings.map((w, i) => (
        <div
          key={i}
          style={{
            background: 'rgba(255, 214, 10, 0.12)',
            border: '1px solid var(--warning)',
            borderRadius: 6,
            padding: 8,
            display: 'flex',
            gap: 8,
            fontSize: 12,
            color: 'var(--warning)',
          }}
        >
          <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>{w.text}</span>
        </div>
      ))}

      {/* Properties */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {spec.properties.map(renderProp)}
      </div>

      {/* Actions: Generate, History, Compare */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8, paddingTop: 6, borderTop: '1px solid var(--border-default)' }}>
        {spec.runnable && (
          <button
            className={node.state === 'running' ? '' : 'primary'}
            disabled={node.state === 'queued' || (node.state !== 'running' && missingInputs.length > 0)}
            title={missingInputs.length > 0 ? `Missing input: ${missingInputs.join(', ')}` : undefined}
            onClick={() => {
              if (node.state === 'running' && node.active_job_id) void cancelJob(node.active_job_id);
              else void runNode(node.id);
            }}
            style={{ width: '100%', padding: '7px 12px' }}
          >
            {node.state === 'running' ? <Square size={13} /> : <Play size={13} />}
            {node.state === 'running' ? 'Cancel' : node.state === 'done' || node.state === 'stale' ? 'Regenerate' : spec.run_label}
          </button>
        )}

        {node.history.length > 0 && (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
              <button
                disabled={node.selected_history <= 0}
                onClick={() => setSelectedHistory(node.id, node.selected_history - 1)}
                style={{ padding: '4px 6px' }}
              >
                <ChevronLeft size={13} />
              </button>
              <span className="mono" style={{ fontSize: 12 }}>
                History {node.selected_history + 1}/{node.history.length}
              </span>
              <button
                disabled={node.selected_history >= node.history.length - 1}
                onClick={() => setSelectedHistory(node.id, node.selected_history + 1)}
                style={{ padding: '4px 6px' }}
              >
                <ChevronRight size={13} />
              </button>
            </div>

            <button
              disabled={node.history.length < 2}
              onClick={() => {
                const left = node.history[Math.max(0, node.selected_history - 1)];
                const right = node.history[node.selected_history] ?? node.history[node.history.length - 1];
                if (left && right) {
                  setCompare({ nodeId: node.id, leftAssetId: left, rightAssetId: right === left ? node.history[1] : right });
                }
              }}
              style={{ padding: '4px 8px', fontSize: 12 }}
            >
              <Columns2 size={13} /> Compare
            </button>
          </div>
        )}
      </div>

      {/* Output Preview */}
      {selectedAssetId && selectedAsset && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div className="panel-heading">Output</div>
          <div
            onDoubleClick={() => setViewer({ kind: 'asset', assetId: selectedAssetId, nodeId: node.id })}
            style={{
              background: 'var(--bg-canvas)',
              border: '1px solid var(--border-default)',
              borderRadius: 'var(--radius-thumb)',
              overflow: 'hidden',
              cursor: 'zoom-in',
            }}
          >
            {selectedAsset.thumb_path ? (
              <img
                src={assetThumbUrl(selectedAssetId, thumbVersions[selectedAssetId])}
                alt={selectedAsset.name}
                style={{ width: '100%', height: 160, objectFit: 'cover', display: 'block' }}
              />
            ) : (
              <div style={{ padding: 16, textAlign: 'center', fontSize: 12, color: 'var(--text-secondary)' }}>
                {selectedAsset.name}
              </div>
            )}
          </div>
          <div className="mono" style={{ fontSize: 11, color: 'var(--text-secondary)', wordBreak: 'break-all' }}>
            {selectedAsset.path}
          </div>
          {typeof selectedAsset.meta?.export_path === 'string' && (
            <button
              onClick={() => void api.revealInFinder(String(selectedAsset.meta.export_path))}
              style={{ width: '100%', fontSize: 12 }}
            >
              <FolderOpen size={13} /> Reveal in Finder
            </button>
          )}
        </div>
      )}
    </aside>
  );
};
