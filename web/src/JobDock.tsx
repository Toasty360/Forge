import React from 'react';
import { ChevronDown, ChevronUp, Loader2, Square, Terminal } from 'lucide-react';
import type { JobDetail, JobSummary } from './types';

interface JobDockProps {
  jobs: JobSummary[];
  expanded: boolean;
  onToggle: () => void;
  selectedJobId: string | null;
  selectedJobDetail: JobDetail | null;
  onSelectJob: (id: string) => void;
  onCancelJob: (id: string) => void;
}

export const JobDock: React.FC<JobDockProps> = ({
  jobs,
  expanded,
  onToggle,
  selectedJobId,
  selectedJobDetail,
  onSelectJob,
  onCancelJob,
}) => {
  const activeCount = jobs.filter((j) => j.status === 'running' || j.status === 'queued').length;
  const activeJob = jobs.find((j) => j.status === 'running');
  const displayLogs = selectedJobDetail?.logs || jobs.find((j) => j.id === selectedJobId)?.logTail || [];

  return (
    <div className={`job-dock ${expanded ? 'expanded' : 'collapsed'}`}>
      <div className="job-dock-header" onClick={onToggle}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
          <Terminal size={13} color="#9aa1ae" />
          <span style={{ fontWeight: 600, fontSize: 11 }}>Pipeline Queue</span>
          {activeCount > 0 ? (
            <span className="job-badge running" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
              <Loader2 size={10} className="spin" /> {activeCount} active
            </span>
          ) : (
            <span style={{ color: 'var(--rf-text-dim)', fontSize: 11 }}>
              {jobs.length} total
            </span>
          )}
          {activeJob && (
            <span style={{ color: 'var(--rf-text-muted)', fontSize: 11 }}>
              — {activeJob.label} ({activeJob.elapsedSec ?? 0}s)
            </span>
          )}
        </div>
        <div style={{ color: 'var(--rf-text-muted)' }}>
          {expanded ? <ChevronDown size={14} /> : <ChevronUp size={14} />}
        </div>
      </div>

      {expanded && (
        <div className="job-dock-body">
          <div className="job-list">
            {jobs.length === 0 ? (
              <div style={{ padding: 10, color: 'var(--rf-text-dim)', fontSize: 11 }}>
                No pipeline jobs yet. Queue a gen3d, fit, rig, or batch stage from the right panel.
              </div>
            ) : (
              jobs.map((job) => (
                <div
                  key={job.id}
                  className={`job-item ${selectedJobId === job.id ? 'selected' : ''}`}
                  onClick={() => onSelectJob(job.id)}
                >
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div
                      style={{
                        whiteSpace: 'nowrap',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        fontWeight: 550,
                      }}
                    >
                      {job.label}
                    </div>
                    <div style={{ fontSize: 10, color: 'var(--rf-text-dim)' }}>
                      #{job.id} {job.elapsedSec != null ? `· ${job.elapsedSec}s` : ''}
                    </div>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                    <span className={`job-badge ${job.status}`}>{job.status}</span>
                    {(job.status === 'running' || job.status === 'queued') && (
                      <button
                        className="icon-btn compact danger"
                        style={{ width: 20, height: 20 }}
                        title="Cancel job"
                        onClick={(e) => {
                          e.stopPropagation();
                          onCancelJob(job.id);
                        }}
                      >
                        <Square size={9} />
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="job-logs">
            {displayLogs.length > 0
              ? displayLogs.join('\n')
              : 'Select a job on the left to inspect its live Blender / Hunyuan3D / mflux output.'}
          </div>
        </div>
      )}
    </div>
  );
};
