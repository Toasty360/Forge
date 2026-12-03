import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { api } from '../api';
import { useForge } from '../store/useForgeStore';

export const JobLogModal: React.FC = () => {
  const { logJobId, setLogJobId, jobs, jobLogs } = useForge();
  const [diskLines, setDiskLines] = useState<string[]>([]);

  useEffect(() => {
    if (!logJobId) return;
    api
      .getJob(logJobId)
      .then((detail) => setDiskLines(detail.log_tail))
      .catch(() => setDiskLines([]));
  }, [logJobId]);

  if (!logJobId) return null;
  const job = jobs[logJobId];
  const live = jobLogs[logJobId] ?? [];
  const lines = live.length >= diskLines.length ? live : diskLines;

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 110,
        background: 'rgba(10,10,12,0.75)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 24,
      }}
      onMouseDown={() => setLogJobId(null)}
    >
      <div
        onMouseDown={(e) => e.stopPropagation()}
        style={{
          width: 'min(760px, 100%)',
          maxHeight: '80vh',
          background: 'var(--bg-panel)',
          border: '1px solid var(--border-default)',
          borderRadius: 10,
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            padding: '10px 14px',
            borderBottom: '1px solid var(--border-default)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div>
            <strong>Job Log — {job?.title ?? logJobId}</strong>
            <div className="mono" style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
              {job?.log_path ?? ''}
            </div>
          </div>
          <button className="ghost" onClick={() => setLogJobId(null)}>
            <X size={15} />
          </button>
        </div>
        <pre
          className="mono"
          style={{
            margin: 0,
            padding: 12,
            flex: 1,
            overflow: 'auto',
            background: 'var(--bg-canvas)',
            fontSize: 12,
            lineHeight: 1.5,
            userSelect: 'text',
            whiteSpace: 'pre-wrap',
          }}
        >
          {lines.length > 0 ? lines.join('\n') : '(no log lines yet)'}
        </pre>
      </div>
    </div>
  );
};

export const CommentModal: React.FC = () => {
  const { commentNodeId, setCommentNodeId, canvas, setNodeComment } = useForge();
  const node = canvas?.nodes.find((n) => n.id === commentNodeId);
  const [draft, setDraft] = useState('');

  useEffect(() => {
    setDraft(node?.comment ?? '');
  }, [node?.id, node?.comment]);

  if (!commentNodeId || !node) return null;

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 110,
        background: 'rgba(10,10,12,0.65)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
      }}
      onMouseDown={() => setCommentNodeId(null)}
    >
      <div
        onMouseDown={(e) => e.stopPropagation()}
        style={{
          width: 400,
          background: 'var(--bg-panel)',
          border: '1px solid var(--border-default)',
          borderRadius: 10,
          padding: 14,
          display: 'flex',
          flexDirection: 'column',
          gap: 10,
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <strong>Comment — {node.title}</strong>
          <button className="ghost" style={{ padding: 2 }} onClick={() => setCommentNodeId(null)}>
            <X size={14} />
          </button>
        </div>
        <textarea
          autoFocus
          rows={4}
          placeholder="Add a local annotation to this node…"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        <div style={{ display: 'flex', justifyContent: 'space-between' }}>
          <button
            className="ghost danger"
            onClick={() => {
              setNodeComment(node.id, null);
              setCommentNodeId(null);
            }}
          >
            Remove
          </button>
          <div style={{ display: 'flex', gap: 6 }}>
            <button onClick={() => setCommentNodeId(null)}>Cancel</button>
            <button
              className="primary"
              onClick={() => {
                setNodeComment(node.id, draft);
                setCommentNodeId(null);
              }}
            >
              Save
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
