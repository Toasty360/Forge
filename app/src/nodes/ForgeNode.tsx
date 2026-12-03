import React, { useMemo, useRef, useState } from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import {
  Box,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  Image as ImageIcon,
  MessageSquare,
  MoreHorizontal,
  Play,
  Plus,
  Scissors,
  Sparkles,
  Square,
  Upload,
  Wand2,
  Wrench,
} from 'lucide-react';
import { assetThumbUrl } from '../api';
import { getMissingInputs, getSelectedAssetId } from '../canvas/edges';
import { useForge } from '../store/useForgeStore';
import { PORT_COLOURS, type CanvasNodeData, type NodeSpec, type PortSpec } from '../types';

export interface ForgeNodeFlowData extends Record<string, unknown> {
  node: CanvasNodeData;
  onOpenPortMenu: (sourceNodeId: string, port: PortSpec, clientX: number, clientY: number) => void;
  onLocateAssetInGallery: (assetId: string) => void;
}

function iconForType(spec: NodeSpec | undefined) {
  if (!spec) return <Box size={14} />;
  if (spec.type === 'text_prompt') return <FileText size={14} color={PORT_COLOURS.text} />;
  if (spec.type === 'image_upload' || spec.type === 'model_upload') return <Upload size={14} color={spec.type === 'image_upload' ? PORT_COLOURS.image : PORT_COLOURS['3d']} />;
  if (spec.type === 'cutout' || spec.type === 'props_extraction') return <Scissors size={14} color={PORT_COLOURS.image} />;
  if (spec.type === 'export_model' || spec.type === 'export_roblox') return <Download size={14} color="var(--accent)" />;
  if (spec.type === 'repair' || spec.type === 'retopology' || spec.type === 'auto_uv_bake') return <Wrench size={14} color={PORT_COLOURS['3d']} />;
  if (spec.group === '2D') return <ImageIcon size={14} color={PORT_COLOURS.image} />;
  if (spec.group === '3D') return <Box size={14} color={PORT_COLOURS['3d']} />;
  if (spec.group === 'Forge') return <Wand2 size={14} color="var(--accent)" />;
  return <Sparkles size={14} />;
}

function borderStyleForState(state: CanvasNodeData['state']): React.CSSProperties {
  switch (state) {
    case 'queued':
      return { borderLeft: '3px dashed var(--running)' };
    case 'running':
      return { borderLeft: '3px solid var(--running)' };
    case 'done':
      return { borderLeft: '3px solid var(--success)' };
    case 'error':
      return { borderLeft: '3px solid var(--error)' };
    case 'stale':
      return { borderLeft: '3px solid var(--warning)' };
    default:
      return { borderLeft: '3px solid var(--border-default)' };
  }
}

function formatDuration(sec: number | null | undefined): string {
  if (!sec || sec < 1) return '<1s';
  if (sec < 60) return `${Math.round(sec)}s`;
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return `${m}m ${s}s`;
}

export const ForgeNode: React.FC<NodeProps> = ({ data, selected }) => {
  const flowData = data as ForgeNodeFlowData;
  const node = flowData.node;
  const {
    specs,
    canvas,
    assets,
    thumbVersions,
    renameNode,
    duplicateNode,
    removeNodes,
    updateNodeProperty,
    setSelectedHistory,
    runNode,
    cancelJob,
    importFileToNode,
    setViewer,
    setCommentNodeId,
  } = useForge();

  const spec = specs[node.type];
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState(node.title);
  const [menuOpen, setMenuOpen] = useState(false);
  const [hoveredPort, setHoveredPort] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const selectedAssetId = getSelectedAssetId(node);
  const asset = selectedAssetId ? assets[selectedAssetId] : undefined;

  const missingInputs = useMemo(() => {
    if (!canvas || !spec) return [];
    return getMissingInputs(node, spec, canvas.nodes, canvas.edges);
  }, [canvas, node, spec]);

  if (!spec) return null;

  const commitTitle = () => {
    setEditingTitle(false);
    if (titleDraft.trim() && titleDraft.trim() !== node.title) {
      renameNode(node.id, titleDraft.trim());
    } else {
      setTitleDraft(node.title);
    }
  };

  const execLabel = node.last_executor === 'colab' ? 'Colab L4' : 'Mac';
  let statusLine = 'Not run yet';
  if (node.state === 'queued') statusLine = 'Queued';
  else if (node.state === 'running') {
    const pct = node.progress != null ? `${Math.round(node.progress)}%` : '';
    statusLine = [pct, node.stage || 'Running', execLabel].filter(Boolean).join(' · ');
  } else if (node.state === 'done') {
    if (spec.runnable) {
      statusLine = `Done in ${formatDuration(node.last_duration_s)} · ${execLabel}`;
    } else {
      statusLine = asset ? asset.name : 'Ready';
    }
  } else if (node.state === 'error') {
    statusLine = (node.error || 'Error').split('\n')[0];
  } else if (node.state === 'stale') {
    statusLine = 'Input changed, output is stale';
  }

  const runBtnLabel =
    node.state === 'running'
      ? 'Cancel'
      : node.state === 'error'
        ? 'Retry'
        : node.state === 'done' || node.state === 'stale'
          ? 'Regenerate'
          : spec.run_label || 'Generate';

  const canRun = node.state !== 'queued' && (node.state === 'running' || missingInputs.length === 0);
  const runTooltip =
    node.state !== 'running' && missingInputs.length > 0
      ? `Missing input: ${missingInputs.join(', ')}`
      : undefined;

  const handlePreviewDoubleClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (node.type === 'text_prompt') {
      setViewer({ kind: 'text', nodeId: node.id });
    } else if (selectedAssetId) {
      setViewer({ kind: 'asset', assetId: selectedAssetId, nodeId: node.id });
    }
  };

  const maxRows = Math.max(spec.inputs.length, spec.outputs.length);

  return (
    <div
      style={{
        width: spec.width,
        background: 'var(--bg-node)',
        border: `1px solid ${selected ? 'var(--accent)' : 'var(--border-default)'}`,
        ...borderStyleForState(node.state),
        borderRadius: 'var(--radius-node)',
        boxShadow: selected ? '0 0 0 1px var(--accent)' : '0 4px 14px rgba(0,0,0,0.35)',
        position: 'relative',
      }}
    >
      {/* Header */}
      <div
        style={{
          background: 'var(--bg-nodeHeader)',
          borderTopRightRadius: 9,
          borderTopLeftRadius: 6,
          padding: '7px 10px',
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          borderBottom: '1px solid var(--border-default)',
        }}
      >
        <span style={{ display: 'flex', alignItems: 'center', flexShrink: 0 }}>{iconForType(spec)}</span>
        {editingTitle ? (
          <input
            autoFocus
            className="nodrag"
            value={titleDraft}
            onChange={(e) => setTitleDraft(e.target.value)}
            onBlur={commitTitle}
            onKeyDown={(e) => {
              if (e.key === 'Enter') commitTitle();
              if (e.key === 'Escape') {
                setTitleDraft(node.title);
                setEditingTitle(false);
              }
            }}
            style={{ flex: 1, padding: '1px 4px', fontSize: 13, fontWeight: 600 }}
          />
        ) : (
          <div
            onDoubleClick={(e) => {
              e.stopPropagation();
              setTitleDraft(node.title);
              setEditingTitle(true);
            }}
            style={{
              flex: 1,
              fontSize: 13,
              fontWeight: 600,
              color: 'var(--text-primary)',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
            title={node.title}
          >
            {node.title}
          </div>
        )}

        {node.comment && (
          <button
            className="ghost nodrag"
            title={node.comment}
            onClick={(e) => {
              e.stopPropagation();
              setCommentNodeId(node.id);
            }}
            style={{ padding: 2, color: 'var(--warning)' }}
          >
            <MessageSquare size={13} />
          </button>
        )}

        <div style={{ position: 'relative' }}>
          <button
            className="ghost nodrag"
            onClick={(e) => {
              e.stopPropagation();
              setMenuOpen((o) => !o);
            }}
            style={{ padding: 2, color: 'var(--text-secondary)' }}
            aria-label="Node menu"
          >
            <MoreHorizontal size={14} />
          </button>
          {menuOpen && (
            <div
              className="nodrag"
              onMouseLeave={() => setMenuOpen(false)}
              style={{
                position: 'absolute',
                right: 0,
                top: 24,
                zIndex: 40,
                width: 176,
                background: 'var(--bg-panel)',
                border: '1px solid var(--border-default)',
                borderRadius: 6,
                padding: 4,
                boxShadow: '0 8px 24px rgba(0,0,0,0.55)',
                display: 'flex',
                flexDirection: 'column',
                gap: 2,
              }}
            >
              <button
                className="ghost"
                style={{ justifyContent: 'flex-start', padding: '5px 8px' }}
                onClick={() => {
                  setMenuOpen(false);
                  setTitleDraft(node.title);
                  setEditingTitle(true);
                }}
              >
                Rename
              </button>
              <button
                className="ghost"
                style={{ justifyContent: 'flex-start', padding: '5px 8px' }}
                onClick={() => {
                  setMenuOpen(false);
                  duplicateNode(node.id);
                }}
              >
                Duplicate
              </button>
              <button
                className="ghost"
                style={{ justifyContent: 'flex-start', padding: '5px 8px' }}
                disabled={!selectedAssetId}
                onClick={() => {
                  setMenuOpen(false);
                  if (selectedAssetId) setViewer({ kind: 'asset', assetId: selectedAssetId, nodeId: node.id });
                }}
              >
                View history
              </button>
              <button
                className="ghost"
                style={{ justifyContent: 'flex-start', padding: '5px 8px' }}
                disabled={!selectedAssetId}
                onClick={() => {
                  setMenuOpen(false);
                  if (selectedAssetId) flowData.onLocateAssetInGallery(selectedAssetId);
                }}
              >
                Locate output in Gallery
              </button>
              <div style={{ height: 1, background: 'var(--border-default)', margin: '2px 0' }} />
              <button
                className="ghost danger"
                style={{ justifyContent: 'flex-start', padding: '5px 8px' }}
                onClick={() => {
                  setMenuOpen(false);
                  removeNodes([node.id]);
                }}
              >
                Delete node
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Ports + Content body */}
      <div style={{ padding: '8px 10px', display: 'flex', flexDirection: 'column', gap: 8 }}>
        {maxRows > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            {Array.from({ length: maxRows }).map((_, idx) => {
              const inp = spec.inputs[idx];
              const out = spec.outputs[idx];
              return (
                <div
                  key={idx}
                  style={{
                    position: 'relative',
                    height: 20,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    fontSize: 12,
                    color: 'var(--text-secondary)',
                  }}
                >
                  {inp ? (
                    <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                      <Handle
                        type="target"
                        position={Position.Left}
                        id={inp.name}
                        style={{
                          left: -16,
                          background: PORT_COLOURS[inp.type],
                        }}
                      />
                      <span>
                        {inp.label}
                        {inp.optional ? ' (opt)' : ''}
                      </span>
                    </div>
                  ) : (
                    <span />
                  )}

                  {out ? (
                    <div
                      style={{ display: 'flex', alignItems: 'center', gap: 4, position: 'relative' }}
                      onMouseEnter={() => setHoveredPort(out.name)}
                      onMouseLeave={() => setHoveredPort(null)}
                    >
                      <span>{out.label}</span>
                      <Handle
                        type="source"
                        position={Position.Right}
                        id={out.name}
                        style={{
                          right: -16,
                          background: PORT_COLOURS[out.type],
                        }}
                      />
                      {hoveredPort === out.name && (
                        <button
                          className="nodrag"
                          title={`Add node from ${out.label}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            flowData.onOpenPortMenu(node.id, out, e.clientX, e.clientY);
                          }}
                          style={{
                            position: 'absolute',
                            right: -34,
                            width: 18,
                            height: 18,
                            padding: 0,
                            borderRadius: 999,
                            background: PORT_COLOURS[out.type],
                            border: '1px solid var(--bg-node)',
                            color: '#141414',
                            zIndex: 10,
                          }}
                        >
                          <Plus size={12} strokeWidth={2.5} />
                        </button>
                      )}
                    </div>
                  ) : (
                    <span />
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* Preview / Content Area */}
        {node.type === 'text_prompt' ? (
          <textarea
            className="nodrag"
            rows={3}
            placeholder="Describe your monster or prop... (use @handle for Library)"
            value={String(node.properties.text ?? '')}
            onChange={(e) => updateNodeProperty(node.id, 'text', e.target.value)}
            onDoubleClick={handlePreviewDoubleClick}
            style={{ width: '100%', resize: 'vertical', minHeight: 56, fontSize: 12 }}
          />
        ) : node.type === 'image_upload' || node.type === 'model_upload' ? (
          <div
            className="nodrag"
            onDoubleClick={handlePreviewDoubleClick}
            style={{
              borderRadius: 'var(--radius-thumb)',
              border: '1px dashed var(--border-default)',
              background: 'var(--bg-canvas)',
              minHeight: 84,
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              gap: 6,
              overflow: 'hidden',
              cursor: 'pointer',
            }}
            onClick={() => !selectedAssetId && fileInputRef.current?.click()}
          >
            {selectedAssetId && asset?.thumb_path ? (
              <img
                src={assetThumbUrl(selectedAssetId, thumbVersions[selectedAssetId])}
                alt={asset.name}
                style={{ width: '100%', height: 112, objectFit: 'cover', display: 'block' }}
              />
            ) : (
              <>
                <Upload size={16} color="var(--text-secondary)" />
                <span style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                  {selectedAssetId ? asset?.name || 'Loaded' : node.type === 'image_upload' ? 'Drop or pick PNG / JPG' : 'Drop or pick GLB / FBX / OBJ'}
                </span>
              </>
            )}
            <input
              ref={fileInputRef}
              type="file"
              accept={node.type === 'image_upload' ? '.png,.jpg,.jpeg,.webp' : '.glb,.gltf,.fbx,.obj'}
              style={{ display: 'none' }}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void importFileToNode(node.id, f);
                e.target.value = '';
              }}
            />
          </div>
        ) : (
          <div
            onDoubleClick={handlePreviewDoubleClick}
            title={selectedAssetId ? 'Double-click to open fullscreen viewer' : undefined}
            style={{
              borderRadius: 'var(--radius-thumb)',
              background: 'var(--bg-canvas)',
              border: '1px solid var(--border-default)',
              height: selectedAssetId ? 118 : 52,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              overflow: 'hidden',
              position: 'relative',
              cursor: selectedAssetId ? 'zoom-in' : 'default',
            }}
          >
            {selectedAssetId && asset?.thumb_path ? (
              <img
                src={assetThumbUrl(selectedAssetId, thumbVersions[selectedAssetId])}
                alt={asset.name}
                style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
              />
            ) : selectedAssetId && asset ? (
              <div style={{ padding: 8, textAlign: 'center', fontSize: 11, color: 'var(--text-secondary)' }}>
                <div className="mono" style={{ color: 'var(--text-primary)' }}>{asset.name}</div>
                <div>{asset.kind === 'file' ? asset.path : 'Rendering preview…'}</div>
              </div>
            ) : (
              <span style={{ fontSize: 11, color: 'var(--text-secondary)' }}>No output yet</span>
            )}
          </div>
        )}
      </div>

      {/* Footer */}
      <div
        style={{
          padding: '6px 10px 8px',
          borderTop: '1px solid rgba(58,58,60,0.6)',
          display: 'flex',
          flexDirection: 'column',
          gap: 6,
        }}
      >
        <div
          style={{
            fontSize: 11,
            color:
              node.state === 'error'
                ? 'var(--error)'
                : node.state === 'stale'
                  ? 'var(--warning)'
                  : node.state === 'running'
                    ? 'var(--running)'
                    : 'var(--text-secondary)',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
          title={statusLine}
        >
          {statusLine}
        </div>

        {(spec.runnable || node.history.length > 0) && (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
            {spec.runnable ? (
              <button
                className={`nodrag ${node.state === 'running' ? '' : 'primary'}`}
                disabled={!canRun}
                title={runTooltip}
                onClick={(e) => {
                  e.stopPropagation();
                  if (node.state === 'running' && node.active_job_id) {
                    void cancelJob(node.active_job_id);
                  } else {
                    void runNode(node.id);
                  }
                }}
                style={{ padding: '4px 10px', fontSize: 12 }}
              >
                {node.state === 'running' ? <Square size={11} /> : <Play size={11} />}
                {runBtnLabel}
              </button>
            ) : (
              <span />
            )}

            {node.history.length > 0 && (
              <div className="nodrag" style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                <button
                  className="ghost"
                  style={{ padding: 2 }}
                  disabled={node.selected_history <= 0}
                  onClick={(e) => {
                    e.stopPropagation();
                    setSelectedHistory(node.id, node.selected_history - 1);
                  }}
                >
                  <ChevronLeft size={13} />
                </button>
                <span className="mono" style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                  {node.selected_history + 1}/{node.history.length}
                </span>
                <button
                  className="ghost"
                  style={{ padding: 2 }}
                  disabled={node.selected_history >= node.history.length - 1}
                  onClick={(e) => {
                    e.stopPropagation();
                    setSelectedHistory(node.id, node.selected_history + 1);
                  }}
                >
                  <ChevronRight size={13} />
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
