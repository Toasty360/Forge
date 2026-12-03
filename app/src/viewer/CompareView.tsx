import React, { useState } from 'react';
import { X } from 'lucide-react';
import { assetFileUrl } from '../api';
import { useForge } from '../store/useForgeStore';
import { ThreeViewport, type ViewMode } from './ThreeViewport';

export const CompareView: React.FC = () => {
  const { compare, setCompare, assets, canvas } = useForge();
  const [mode, setMode] = useState<ViewMode>(1);

  if (!compare) return null;
  const node = canvas?.nodes.find((n) => n.id === compare.nodeId);
  const left = assets[compare.leftAssetId];
  const right = assets[compare.rightAssetId];
  if (!left || !right) return null;

  const is3d = left.kind === 'mesh' || left.kind === 'rigged_mesh' || left.kind === 'animated_mesh';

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
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <strong>Compare — {node?.title ?? 'History'}</strong>
          {node && node.history.length > 1 && (
            <>
              <select
                value={compare.leftAssetId}
                onChange={(e) => setCompare({ ...compare, leftAssetId: e.target.value })}
              >
                {node.history.map((aid, i) => (
                  <option key={aid} value={aid}>
                    Left: #{i + 1} ({assets[aid]?.name ?? aid})
                  </option>
                ))}
              </select>
              <select
                value={compare.rightAssetId}
                onChange={(e) => setCompare({ ...compare, rightAssetId: e.target.value })}
              >
                {node.history.map((aid, i) => (
                  <option key={aid} value={aid}>
                    Right: #{i + 1} ({assets[aid]?.name ?? aid})
                  </option>
                ))}
              </select>
            </>
          )}
        </div>

        {is3d && (
          <div style={{ display: 'flex', gap: 4 }}>
            {([1, 2, 3, 4] as ViewMode[]).map((m) => (
              <button
                key={m}
                onClick={() => setMode(m)}
                style={{
                  padding: '4px 8px',
                  fontSize: 12,
                  background: mode === m ? 'var(--accent)' : 'var(--bg-canvas)',
                  borderColor: mode === m ? 'var(--accent)' : 'var(--border-default)',
                }}
              >
                {m === 1 ? 'Texture' : m === 2 ? 'Mesh' : m === 3 ? 'Normals' : 'Wireframe'}
              </button>
            ))}
          </div>
        )}

        <button onClick={() => setCompare(null)}>
          <X size={14} /> Close (Esc)
        </button>
      </div>

      <div style={{ flex: 1, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 2, background: 'var(--border-default)' }}>
        {[left, right].map((a, idx) => (
          <div key={`${a.asset_id}-${idx}`} style={{ background: 'var(--bg-canvas)', position: 'relative', display: 'flex', alignItems: 'center', justifyContent: 'center', overflow: 'hidden' }}>
            {is3d ? (
              <ThreeViewport
                url={assetFileUrl(a.asset_id)}
                formatHint={String(a.meta?.format ?? 'glb')}
                mode={mode}
                turntable={false}
              />
            ) : (
              <img
                src={assetFileUrl(a.asset_id)}
                alt={a.name}
                style={{ maxWidth: '94%', maxHeight: '94%', objectFit: 'contain' }}
              />
            )}
            <div
              className="mono"
              style={{
                position: 'absolute',
                bottom: 10,
                left: 10,
                background: 'rgba(28,28,30,0.85)',
                padding: '4px 8px',
                borderRadius: 6,
                fontSize: 11,
              }}
            >
              {idx === 0 ? 'A' : 'B'}: {a.name}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
