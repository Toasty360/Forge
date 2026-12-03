import React, { useEffect, useState } from 'react';
import { RotateCw, X, ZoomIn, ZoomOut } from 'lucide-react';
import { assetFileUrl } from '../api';
import { useForge } from '../store/useForgeStore';
import { ThreeViewport, type ViewMode } from './ThreeViewport';

const MODES: Array<{ key: ViewMode; label: string }> = [
  { key: 1, label: '1 Texture' },
  { key: 2, label: '2 Mesh' },
  { key: 3, label: '3 Normals' },
  { key: 4, label: '4 Wireframe' },
];

export const FullscreenViewer: React.FC = () => {
  const { viewer, setViewer, assets, canvas, updateNodeProperty } = useForge();
  const [mode, setMode] = useState<ViewMode>(1);
  const [turntable, setTurntable] = useState(false);
  const [zoom100, setZoom100] = useState(false);
  const [activeViewIdx, setActiveViewIdx] = useState(0);

  useEffect(() => {
    setActiveViewIdx(0);
    setZoom100(false);
  }, [viewer]);

  // Spec section 4.6 & 5.5: keys 1 to 4 switch 3D viewer modes
  useEffect(() => {
    if (!viewer || viewer.kind !== 'asset') return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === '1') setMode(1);
      else if (e.key === '2') setMode(2);
      else if (e.key === '3') setMode(3);
      else if (e.key === '4') setMode(4);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [viewer]);

  if (!viewer) return null;

  if (viewer.kind === 'text') {
    const node = canvas?.nodes.find((n) => n.id === viewer.nodeId);
    if (!node) return null;
    return (
      <div
        style={{
          position: 'fixed',
          inset: 0,
          zIndex: 120,
          background: 'rgba(10,10,12,0.8)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: 24,
        }}
        onMouseDown={() => setViewer(null)}
      >
        <div
          onMouseDown={(e) => e.stopPropagation()}
          style={{
            width: 560,
            background: 'var(--bg-panel)',
            border: '1px solid var(--border-default)',
            borderRadius: 10,
            padding: 16,
            display: 'flex',
            flexDirection: 'column',
            gap: 10,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <strong>{node.title}</strong>
            <button className="ghost" onClick={() => setViewer(null)}>
              <X size={15} />
            </button>
          </div>
          <textarea
            rows={10}
            value={String(node.properties.text ?? '')}
            onChange={(e) => updateNodeProperty(node.id, 'text', e.target.value)}
            style={{ width: '100%', fontSize: 13 }}
          />
        </div>
      </div>
    );
  }

  const asset = assets[viewer.assetId];
  if (!asset) return null;

  const is3d = asset.kind === 'mesh' || asset.kind === 'rigged_mesh' || asset.kind === 'animated_mesh';
  const isViewSet = asset.kind === 'view_set';
  const items = Array.isArray(asset.meta?.items) ? (asset.meta.items as string[]) : [];
  const labels = Array.isArray(asset.meta?.labels) ? (asset.meta.labels as string[]) : [];

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 120,
        background: 'var(--bg-canvas)',
        display: 'flex',
        flexDirection: 'column',
      }}
    >
      {/* Top toolbar */}
      <div
        style={{
          height: 48,
          background: 'var(--bg-panel)',
          borderBottom: '1px solid var(--border-default)',
          padding: '0 16px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <strong>{asset.name}</strong>
          <span className="mono" style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
            {asset.kind}
          </span>
        </div>

        {is3d ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{ display: 'flex', gap: 4 }}>
              {MODES.map((m) => (
                <button
                  key={m.key}
                  onClick={() => setMode(m.key)}
                  style={{
                    padding: '4px 10px',
                    fontSize: 12,
                    background: mode === m.key ? 'var(--accent)' : 'var(--bg-canvas)',
                    borderColor: mode === m.key ? 'var(--accent)' : 'var(--border-default)',
                    color: mode === m.key ? '#fff' : 'var(--text-primary)',
                  }}
                >
                  {m.label}
                </button>
              ))}
            </div>
            <button
              onClick={() => setTurntable((t) => !t)}
              style={{
                background: turntable ? 'var(--accent)' : 'var(--bg-canvas)',
                borderColor: turntable ? 'var(--accent)' : 'var(--border-default)',
                color: turntable ? '#fff' : 'var(--text-primary)',
              }}
            >
              <RotateCw size={13} /> Turntable (30°/s)
            </button>
          </div>
        ) : (
          <button onClick={() => setZoom100((z) => !z)}>
            {zoom100 ? <ZoomOut size={13} /> : <ZoomIn size={13} />}
            {zoom100 ? 'Fit to window' : '100% zoom'}
          </button>
        )}

        <button onClick={() => setViewer(null)}>
          <X size={14} /> Close (Esc)
        </button>
      </div>

      {/* Main content */}
      <div style={{ flex: 1, overflow: zoom100 ? 'auto' : 'hidden', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        {is3d ? (
          <ThreeViewport
            url={assetFileUrl(asset.asset_id)}
            formatHint={String(asset.meta?.format ?? 'glb')}
            mode={mode}
            turntable={turntable}
          />
        ) : (
          <img
            src={assetFileUrl(asset.asset_id, isViewSet ? { item: activeViewIdx } : undefined)}
            alt={asset.name}
            style={
              zoom100
                ? { maxWidth: 'none', maxHeight: 'none' }
                : { maxWidth: '94%', maxHeight: '94%', objectFit: 'contain' }
            }
          />
        )}
      </div>

      {/* Filmstrip for multi-view sets */}
      {isViewSet && items.length > 1 && (
        <div
          style={{
            height: 88,
            background: 'var(--bg-panel)',
            borderTop: '1px solid var(--border-default)',
            padding: '8px 16px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 10,
          }}
        >
          {items.map((_, idx) => (
            <button
              key={idx}
              onClick={() => setActiveViewIdx(idx)}
              style={{
                padding: 2,
                borderColor: activeViewIdx === idx ? 'var(--accent)' : 'var(--border-default)',
                flexDirection: 'column',
                gap: 2,
              }}
            >
              <img
                src={assetFileUrl(asset.asset_id, { item: idx })}
                alt=""
                style={{ width: 56, height: 56, objectFit: 'cover', borderRadius: 4 }}
              />
              <span style={{ fontSize: 10, color: 'var(--text-secondary)' }}>{labels[idx] ?? `View ${idx + 1}`}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
