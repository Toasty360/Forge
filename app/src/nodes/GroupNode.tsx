import React, { useState } from 'react';
import type { NodeProps } from '@xyflow/react';
import { ChevronDown, ChevronRight, Layers, Ungroup } from 'lucide-react';
import { useForge } from '../store/useForgeStore';
import type { CanvasGroupData } from '../types';

export interface GroupFlowData extends Record<string, unknown> {
  group: CanvasGroupData;
  width: number;
  height: number;
}

export const GroupNode: React.FC<NodeProps> = ({ data }) => {
  const { group, width, height } = data as GroupFlowData;
  const { toggleGroupCollapse, renameGroup, ungroup } = useForge();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(group.title);

  return (
    <div
      style={{
        width: group.collapsed ? 240 : width,
        height: group.collapsed ? 64 : height,
        background: group.collapsed ? 'var(--bg-node)' : 'rgba(44, 44, 46, 0.28)',
        border: '1px dashed var(--border-default)',
        borderRadius: 'var(--radius-node)',
        pointerEvents: 'none',
        position: 'relative',
      }}
    >
      <div
        className="nodrag"
        style={{
          pointerEvents: 'auto',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '6px 10px',
          background: 'rgba(28, 28, 30, 0.9)',
          borderBottom: group.collapsed ? 'none' : '1px solid var(--border-default)',
          borderRadius: group.collapsed ? 9 : '9px 9px 0 0',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <button
            className="ghost"
            style={{ padding: 2 }}
            onClick={() => toggleGroupCollapse(group.id)}
            title={group.collapsed ? 'Expand group' : 'Collapse group'}
          >
            {group.collapsed ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
          </button>
          <Layers size={13} color="var(--accent)" />
          {editing ? (
            <input
              autoFocus
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onBlur={() => {
                setEditing(false);
                renameGroup(group.id, draft);
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  setEditing(false);
                  renameGroup(group.id, draft);
                }
              }}
              style={{ padding: '1px 4px', width: 120 }}
            />
          ) : (
            <span
              onDoubleClick={() => {
                setDraft(group.title);
                setEditing(true);
              }}
              style={{ fontWeight: 600, fontSize: 12 }}
            >
              {group.title}
            </span>
          )}
          <span style={{ fontSize: 11, color: 'var(--text-secondary)' }}>({group.node_ids.length})</span>
        </div>
        <button
          className="ghost"
          style={{ padding: 2 }}
          title="Ungroup"
          onClick={() => ungroup(group.id)}
        >
          <Ungroup size={13} />
        </button>
      </div>
    </div>
  );
};
