import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Search } from 'lucide-react';
import { PORT_COLOURS, type NodeGroup, type NodeSpec, type PortType } from '../types';

const GROUPS: NodeGroup[] = ['Input', '2D', '3D', 'Forge', 'Notes'];

export type AddMenuMode =
  | { kind: 'search'; screenX: number; screenY: number; flowPos: { x: number; y: number } }
  | { kind: 'context'; screenX: number; screenY: number; flowPos: { x: number; y: number } }
  | { kind: 'port'; screenX: number; screenY: number; sourceNodeId: string; sourcePort: string; portType: PortType };

interface Props {
  mode: AddMenuMode;
  specs: NodeSpec[];
  onPick: (nodeType: string) => void;
  onClose: () => void;
}

export const AddNodeMenu: React.FC<Props> = ({ mode, specs, onPick, onClose }) => {
  const [query, setQuery] = useState('');
  const [activeIdx, setActiveIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (mode.kind === 'search') {
      inputRef.current?.focus();
    }
  }, [mode]);

  const filtered = useMemo(() => {
    let list = specs;
    if (mode.kind === 'port') {
      list = list.filter((s) => s.inputs.some((p) => p.type === mode.portType));
    }
    const q = query.trim().toLowerCase();
    if (q) {
      list = list.filter(
        (s) =>
          s.title.toLowerCase().includes(q) ||
          s.type.toLowerCase().includes(q) ||
          s.group.toLowerCase().includes(q),
      );
    }
    return list;
  }, [mode, query, specs]);

  useEffect(() => {
    setActiveIdx(0);
  }, [query, mode]);

  const left = Math.min(mode.screenX, window.innerWidth - 280);
  const top = Math.min(mode.screenY, window.innerHeight - 360);

  return (
    <div
      style={{ position: 'fixed', inset: 0, zIndex: 90 }}
      onMouseDown={onClose}
    >
      <div
        onMouseDown={(e) => e.stopPropagation()}
        style={{
          position: 'fixed',
          left: Math.max(12, left),
          top: Math.max(56, top),
          width: 264,
          maxHeight: 380,
          background: 'var(--bg-panel)',
          border: '1px solid var(--border-default)',
          borderRadius: 8,
          boxShadow: '0 14px 36px rgba(0,0,0,0.65)',
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
        }}
      >
        {mode.kind === 'search' && (
          <div style={{ padding: 8, borderBottom: '1px solid var(--border-default)', display: 'flex', alignItems: 'center', gap: 6 }}>
            <Search size={14} color="var(--text-secondary)" />
            <input
              ref={inputRef}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Add node by name..."
              onKeyDown={(e) => {
                if (e.key === 'Escape') onClose();
                else if (e.key === 'ArrowDown') {
                  e.preventDefault();
                  setActiveIdx((i) => Math.min(filtered.length - 1, i + 1));
                } else if (e.key === 'ArrowUp') {
                  e.preventDefault();
                  setActiveIdx((i) => Math.max(0, i - 1));
                } else if (e.key === 'Enter' && filtered[activeIdx]) {
                  e.preventDefault();
                  onPick(filtered[activeIdx].type);
                }
              }}
              style={{ flex: 1, border: 'none', background: 'transparent', padding: 2 }}
            />
          </div>
        )}

        {mode.kind === 'port' && (
          <div
            style={{
              padding: '8px 10px',
              borderBottom: '1px solid var(--border-default)',
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              fontSize: 12,
              color: 'var(--text-secondary)',
            }}
          >
            <span
              style={{
                width: 8,
                height: 8,
                borderRadius: 999,
                background: PORT_COLOURS[mode.portType],
                display: 'inline-block',
              }}
            />
            Connect <strong style={{ color: 'var(--text-primary)' }}>{mode.portType}</strong> to…
          </div>
        )}

        <div style={{ overflowY: 'auto', padding: 6, display: 'flex', flexDirection: 'column', gap: 2 }}>
          {mode.kind === 'context' ? (
            GROUPS.map((grp) => {
              const items = filtered.filter((s) => s.group === grp);
              if (items.length === 0) return null;
              return (
                <div key={grp} style={{ marginBottom: 6 }}>
                  <div className="panel-heading" style={{ padding: '4px 8px' }}>
                    {grp}
                  </div>
                  {items.map((spec) => (
                    <button
                      key={spec.type}
                      className="ghost"
                      onClick={() => onPick(spec.type)}
                      style={{
                        width: '100%',
                        justifyContent: 'space-between',
                        padding: '5px 8px',
                        fontSize: 12,
                      }}
                    >
                      <span>{spec.title}</span>
                      <span style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                        {spec.executor === 'none' ? '' : spec.executor === 'colab' ? 'Colab' : spec.executor === 'either' ? 'Mac/Colab' : 'Mac'}
                      </span>
                    </button>
                  ))}
                </div>
              );
            })
          ) : filtered.length === 0 ? (
            <div style={{ padding: 12, color: 'var(--text-secondary)', fontSize: 12 }}>No matching nodes</div>
          ) : (
            filtered.map((spec, i) => (
              <button
                key={spec.type}
                className="ghost"
                onClick={() => onPick(spec.type)}
                style={{
                  width: '100%',
                  justifyContent: 'space-between',
                  padding: '6px 8px',
                  fontSize: 12,
                  background: i === activeIdx ? 'rgba(255, 107, 53, 0.18)' : undefined,
                  borderColor: i === activeIdx ? 'var(--accent)' : 'transparent',
                }}
              >
                <span>{spec.title}</span>
                <span style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{spec.group}</span>
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
