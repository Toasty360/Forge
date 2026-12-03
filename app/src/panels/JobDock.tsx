import React, { useState } from 'react';
import { ChevronDown, ChevronUp, FileText, Square } from 'lucide-react';
import { useForge } from '../store/useForgeStore';

export const JobDock: React.FC = () => {
  const { engineOnline, health, jobs, jobOrder, colab, cancelJob, setLogJobId } = useForge();
  const [expanded, setExpanded] = useState(false);

  const orderedJobs = [...jobOrder].reverse().map((id) => jobs[id]).filter(Boolean);
  const runningCount = orderedJobs.filter((j) => j.state === 'running' || j.state === 'queued').length;

  return (
    <footer
      style={{
        background: 'var(--bg-panel)',
        borderTop: '1px solid var(--border-default)',
        display: 'flex',
        flexDirection: 'column',
        flexShrink: 0,
      }}
    >
      {/* 28 px collapsed status strip (spec section 3.2) */}
      <div
        onClick={() => setExpanded((e) => !e)}
        style={{
          height: 28,
          padding: '0 12px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          cursor: 'pointer',
          fontSize: 12,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span
              style={{
                width: 7,
                height: 7,
                borderRadius: 999,
                background: engineOnline ? 'var(--success)' : 'var(--error)',
              }}
            />
            Engine {engineOnline ? `v${health?.version ?? '2.0.0'}` : 'offline'}
          </span>
          <span style={{ color: 'var(--text-secondary)' }}>
            {runningCount > 0 ? `${runningCount} active job(s)` : `${orderedJobs.length} job(s)`}
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 12, color: 'var(--text-secondary)' }}>
          <span>Colab: {colab?.balance || 'balance not readable, track in Colab'}</span>
          {expanded ? <ChevronDown size={14} /> : <ChevronUp size={14} />}
        </div>
      </div>

      {/* Expanded 120 px job list */}
      {expanded && (
        <div
          style={{
            height: 132,
            borderTop: '1px solid var(--border-default)',
            overflowY: 'auto',
            padding: '6px 12px',
            display: 'flex',
            flexDirection: 'column',
            gap: 4,
          }}
        >
          {orderedJobs.length === 0 ? (
            <div style={{ color: 'var(--text-secondary)', fontSize: 12, padding: '12px 0' }}>
              No jobs run in this session yet.
            </div>
          ) : (
            orderedJobs.map((job) => {
              const pct = job.progress ?? (job.state === 'done' ? 100 : 0);
              const color =
                job.state === 'done'
                  ? 'var(--success)'
                  : job.state === 'error'
                    ? 'var(--error)'
                    : job.state === 'running'
                      ? 'var(--running)'
                      : 'var(--text-secondary)';
              return (
                <div
                  key={job.job_id}
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '170px 72px 1fr 90px auto',
                    alignItems: 'center',
                    gap: 10,
                    padding: '4px 8px',
                    background: 'var(--bg-node)',
                    borderRadius: 6,
                    fontSize: 12,
                  }}
                >
                  <span style={{ fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {job.title}
                  </span>
                  <span style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                    {job.executor === 'colab' ? 'Colab L4' : job.executor === 'mac' ? 'Mac' : 'Local'}
                  </span>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <div style={{ flex: 1, height: 6, background: 'var(--bg-canvas)', borderRadius: 3, overflow: 'hidden' }}>
                      <div style={{ width: `${pct}%`, height: '100%', background: color, transition: 'width 150ms ease' }} />
                    </div>
                    <span style={{ fontSize: 11, color, minWidth: 96, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {job.stage || job.state}
                    </span>
                  </div>
                  <span className="mono" style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                    {job.state}
                  </span>
                  <div style={{ display: 'flex', gap: 4 }}>
                    {(job.state === 'running' || job.state === 'queued') && (
                      <button
                        style={{ padding: '2px 6px', fontSize: 11 }}
                        onClick={() => void cancelJob(job.job_id)}
                      >
                        <Square size={10} /> Cancel
                      </button>
                    )}
                    <button
                      className="ghost"
                      style={{ padding: '2px 6px', fontSize: 11 }}
                      onClick={() => setLogJobId(job.job_id)}
                    >
                      <FileText size={11} /> Log
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      )}
    </footer>
  );
};
