import React, { useRef, useState } from 'react';
import { Trash2, X } from 'lucide-react';
import { assetFileUrl } from '../api';

export interface MarkBox {
  name: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

interface Props {
  imageAssetId: string;
  initialMarks: MarkBox[];
  onSave: (marks: MarkBox[]) => void;
  onClose: () => void;
}

export const MarkEditorOverlay: React.FC<Props> = ({ imageAssetId, initialMarks, onSave, onClose }) => {
  const [marks, setMarks] = useState<MarkBox[]>(initialMarks);
  const [drawing, setDrawing] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  const imgBoxRef = useRef<HTMLDivElement>(null);

  const relCoords = (e: React.MouseEvent) => {
    const r = imgBoxRef.current!.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)),
      y: Math.max(0, Math.min(1, (e.clientY - r.top) / r.height)),
    };
  };

  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 130, background: 'rgba(10,10,12,0.88)', display: 'flex', flexDirection: 'column' }}>
      <div style={{ height: 48, background: 'var(--bg-panel)', borderBottom: '1px solid var(--border-default)', padding: '0 16px', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <strong>Props Extraction — Mark Parts Yourself (drag boxes on the image)</strong>
        <div style={{ display: 'flex', gap: 8 }}>
          <button className="primary" onClick={() => { onSave(marks); onClose(); }}>
            Save Marks ({marks.length})
          </button>
          <button onClick={onClose}>
            <X size={14} /> Cancel
          </button>
        </div>
      </div>

      <div style={{ flex: 1, display: 'flex', minHeight: 0 }}>
        <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 24 }}>
          <div
            ref={imgBoxRef}
            onMouseDown={(e) => {
              const p = relCoords(e);
              setDrawing({ x0: p.x, y0: p.y, x1: p.x, y1: p.y });
            }}
            onMouseMove={(e) => {
              if (!drawing) return;
              const p = relCoords(e);
              setDrawing({ ...drawing, x1: p.x, y1: p.y });
            }}
            onMouseUp={() => {
              if (!drawing) return;
              const x = Math.min(drawing.x0, drawing.x1);
              const y = Math.min(drawing.y0, drawing.y1);
              const w = Math.abs(drawing.x1 - drawing.x0);
              const h = Math.abs(drawing.y1 - drawing.y0);
              setDrawing(null);
              if (w > 0.03 && h > 0.03) {
                setMarks((prev) => [...prev, { name: `part_${prev.length + 1}`, x, y, w, h }]);
              }
            }}
            style={{ position: 'relative', display: 'inline-block', cursor: 'crosshair', maxHeight: '78vh' }}
          >
            <img src={assetFileUrl(imageAssetId)} alt="" draggable={false} style={{ maxHeight: '78vh', maxWidth: '65vw', display: 'block', borderRadius: 6 }} />
            {marks.map((m, i) => (
              <div
                key={i}
                style={{
                  position: 'absolute',
                  left: `${m.x * 100}%`,
                  top: `${m.y * 100}%`,
                  width: `${m.w * 100}%`,
                  height: `${m.h * 100}%`,
                  border: '2px solid var(--accent)',
                  background: 'rgba(255,107,53,0.16)',
                  pointerEvents: 'none',
                }}
              >
                <span style={{ background: 'var(--accent)', color: '#fff', fontSize: 10, padding: '1px 4px' }}>{m.name}</span>
              </div>
            ))}
            {drawing && (
              <div
                style={{
                  position: 'absolute',
                  left: `${Math.min(drawing.x0, drawing.x1) * 100}%`,
                  top: `${Math.min(drawing.y0, drawing.y1) * 100}%`,
                  width: `${Math.abs(drawing.x1 - drawing.x0) * 100}%`,
                  height: `${Math.abs(drawing.y1 - drawing.y0) * 100}%`,
                  border: '2px dashed #64d2ff',
                  pointerEvents: 'none',
                }}
              />
            )}
          </div>
        </div>

        <div style={{ width: 260, background: 'var(--bg-panel)', borderLeft: '1px solid var(--border-default)', padding: 12, display: 'flex', flexDirection: 'column', gap: 8, overflowY: 'auto' }}>
          <div className="panel-heading">Marked Parts</div>
          {marks.length === 0 && <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>Drag on the image to add a part box.</div>}
          {marks.map((m, i) => (
            <div key={i} style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              <input
                value={m.name}
                onChange={(e) => setMarks((prev) => prev.map((x, idx) => (idx === i ? { ...x, name: e.target.value } : x)))}
                style={{ flex: 1 }}
              />
              <button className="ghost danger" style={{ padding: 4 }} onClick={() => setMarks((prev) => prev.filter((_, idx) => idx !== i))}>
                <Trash2 size={13} />
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
