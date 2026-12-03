import React from 'react';
import type { NodeProps } from '@xyflow/react';
import { StickyNote, Trash2 } from 'lucide-react';
import { useForge } from '../store/useForgeStore';
import type { CanvasNodeData } from '../types';

const TINTS: Record<string, { bg: string; header: string; border: string }> = {
  yellow: { bg: '#2c2718', header: '#3a321c', border: '#6b5b28' },
  grey: { bg: '#242426', header: '#2c2c2e', border: '#3a3a3c' },
  blue: { bg: '#182433', header: '#1f2f44', border: '#2f4d70' },
};

export const NoteNode: React.FC<NodeProps> = ({ data, selected }) => {
  const node = (data as { node: CanvasNodeData }).node;
  const { updateNodeProperty, removeNodes } = useForge();
  const tint = TINTS[String(node.properties.tint ?? 'yellow')] ?? TINTS.yellow;

  return (
    <div
      style={{
        width: 220,
        background: tint.bg,
        border: `1px solid ${selected ? 'var(--accent)' : tint.border}`,
        borderRadius: 'var(--radius-node)',
        boxShadow: '0 4px 14px rgba(0,0,0,0.3)',
      }}
    >
      <div
        style={{
          background: tint.header,
          borderTopLeftRadius: 9,
          borderTopRightRadius: 9,
          padding: '6px 10px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          borderBottom: `1px solid ${tint.border}`,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, fontWeight: 600 }}>
          <StickyNote size={13} color="var(--warning)" />
          <span>{node.title}</span>
        </div>
        <button
          className="ghost nodrag"
          style={{ padding: 2, color: 'var(--text-secondary)' }}
          onClick={() => removeNodes([node.id])}
          title="Delete note"
        >
          <Trash2 size={12} />
        </button>
      </div>
      <div style={{ padding: 8 }}>
        <textarea
          className="nodrag"
          rows={4}
          placeholder="Write a note..."
          value={String(node.properties.text ?? '')}
          onChange={(e) => updateNodeProperty(node.id, 'text', e.target.value)}
          style={{
            width: '100%',
            background: 'transparent',
            border: 'none',
            padding: 2,
            resize: 'vertical',
            fontSize: 12,
            color: 'var(--text-primary)',
          }}
        />
      </div>
    </div>
  );
};
