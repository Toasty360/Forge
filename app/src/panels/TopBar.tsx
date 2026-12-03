import React, { useEffect, useState } from 'react';
import { Cloud, FolderPlus, Play, Settings as SettingsIcon, Sparkles } from 'lucide-react';
import { useForge } from '../store/useForgeStore';

export const TopBar: React.FC = () => {
  const {
    canvas,
    templates,
    colab,
    saveState,
    savedAt,
    selectedNodeIds,
    renameProject,
    applyTemplate,
    runBatch,
    connectColab,
    disconnectColab,
    setHomeOpen,
    setSettingsOpen,
  } = useForge();

  const [editingName, setEditingName] = useState(false);
  const [nameDraft, setNameDraft] = useState('');
  const [colabOpen, setColabOpen] = useState(false);

  useEffect(() => {
    if (canvas) setNameDraft(canvas.project.name);
  }, [canvas]);

  const commitName = () => {
    setEditingName(false);
    if (canvas && nameDraft.trim() && nameDraft.trim() !== canvas.project.name) {
      void renameProject(nameDraft.trim());
    }
  };

  return (
    <header
      style={{
        height: 48,
        minHeight: 48,
        maxHeight: 48,
        background: 'var(--bg-panel)',
        borderBottom: '1px solid var(--border-default)',
        padding: '0 12px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 12,
        overflow: 'visible',
        position: 'relative',
        zIndex: 30,
      }}
    >
      {/* Left: Brand + Project name + Template picker */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: 14, letterSpacing: '-0.01em' }}>
          <span
            style={{
              width: 22,
              height: 22,
              borderRadius: 6,
              background: 'var(--accent)',
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: '#fff',
            }}
          >
            <Sparkles size={13} />
          </span>
          <span>Forge</span>
        </div>

        <div style={{ width: 1, height: 20, background: 'var(--border-default)' }} />

        {canvas ? (
          editingName ? (
            <input
              autoFocus
              value={nameDraft}
              onChange={(e) => setNameDraft(e.target.value)}
              onBlur={commitName}
              onKeyDown={(e) => {
                if (e.key === 'Enter') commitName();
                if (e.key === 'Escape') {
                  setNameDraft(canvas.project.name);
                  setEditingName(false);
                }
              }}
              style={{ width: 190, fontWeight: 600 }}
            />
          ) : (
            <button
              className="ghost"
              onClick={() => {
                setNameDraft(canvas.project.name);
                setEditingName(true);
              }}
              title="Click to rename project (renames project folder)"
              style={{ fontWeight: 600, padding: '4px 8px', maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
            >
              {canvas.project.name}
            </button>
          )
        ) : (
          <span style={{ color: 'var(--text-secondary)' }}>No project open</span>
        )}

        <button className="ghost" onClick={() => setHomeOpen(true)} title="New or switch project" style={{ padding: '4px 8px', fontSize: 12 }}>
          <FolderPlus size={14} />
          New project
        </button>

        {canvas && (
          <>
            <div style={{ width: 1, height: 20, background: 'var(--border-default)' }} />
            <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, color: 'var(--text-secondary)' }}>
              Template:
              <select
                value=""
                onChange={(e) => {
                  const id = e.target.value;
                  if (!id) return;
                  const mode = canvas.nodes.length === 0 ? 'replace' : 'append';
                  applyTemplate(id, mode);
                }}
                style={{ padding: '4px 8px', fontSize: 12 }}
              >
                <option value="">Insert template…</option>
                {templates.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name} ({t.default_executor === 'colab' ? 'Colab L4' : 'Mac'})
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
      </div>

      {/* Right: Colab status, Save state, Run selection, Settings */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        {/* Colab L4 indicator + popover */}
        <div style={{ position: 'relative' }}>
          <button
            onClick={() => setColabOpen((o) => !o)}
            style={{ fontSize: 12, padding: '4px 8px' }}
            title="Colab L4 runtime status"
          >
            <Cloud size={13} color={colab?.connected ? 'var(--success)' : 'var(--text-secondary)'} />
            <span>Colab: {colab?.runtime || 'L4'}</span>
            <span
              style={{
                width: 7,
                height: 7,
                borderRadius: 999,
                background: colab?.connected ? 'var(--success)' : colab?.installed ? 'var(--warning)' : 'var(--text-secondary)',
              }}
            />
          </button>

          {colabOpen && (
            <div
              onMouseLeave={() => setColabOpen(false)}
              style={{
                position: 'absolute',
                right: 0,
                top: 36,
                width: 300,
                background: 'var(--bg-panel)',
                border: '1px solid var(--border-default)',
                borderRadius: 8,
                padding: 12,
                boxShadow: '0 12px 32px rgba(0,0,0,0.6)',
                display: 'flex',
                flexDirection: 'column',
                gap: 8,
                zIndex: 60,
              }}
            >
              <div className="panel-heading">Colab L4 Session</div>
              <div style={{ fontSize: 12, display: 'grid', gridTemplateColumns: '110px 1fr', rowGap: 4 }}>
                <span style={{ color: 'var(--text-secondary)' }}>Status</span>
                <span>{colab?.connected ? 'Connected' : colab?.installed ? 'Disconnected' : 'Not installed'}</span>
                <span style={{ color: 'var(--text-secondary)' }}>Runtime</span>
                <span>{colab?.runtime || 'L4'} (24 GB VRAM)</span>
                <span style={{ color: 'var(--text-secondary)' }}>Session</span>
                <span>{colab?.session_warm ? 'Warm' : 'Cold'}</span>
                <span style={{ color: 'var(--text-secondary)' }}>Current job</span>
                <span className="mono">{colab?.current_job ?? '—'}</span>
                <span style={{ color: 'var(--text-secondary)' }}>Session jobs</span>
                <span>{colab?.session_job_count ?? 0}</span>
                <span style={{ color: 'var(--text-secondary)' }}>Units</span>
                <span style={{ color: 'var(--text-secondary)' }}>
                  {colab?.balance || 'balance not readable, track in Colab'}
                </span>
              </div>
              <div style={{ fontSize: 11, color: 'var(--text-secondary)', background: 'var(--bg-canvas)', padding: 8, borderRadius: 6 }}>
                Keep one Colab L4 session warm and batch 10–20 monsters in it rather than starting/stopping per asset.
              </div>
              <div style={{ display: 'flex', gap: 8 }}>
                {colab?.connected ? (
                  <button onClick={() => void disconnectColab()} style={{ flex: 1 }}>
                    Disconnect
                  </button>
                ) : (
                  <button className="primary" onClick={() => void connectColab()} style={{ flex: 1 }}>
                    Connect L4
                  </button>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Autosave indicator (spec 5.3: no manual Save button) */}
        <span className="mono" style={{ fontSize: 11, color: saveState === 'error' ? 'var(--error)' : 'var(--text-secondary)', minWidth: 110, textAlign: 'right' }}>
          {saveState === 'saving'
            ? 'Saving…'
            : saveState === 'error'
              ? 'Save failed'
              : savedAt
                ? `Saved ${savedAt}`
                : 'Ready'}
        </span>

        <button
          className="primary"
          disabled={selectedNodeIds.length === 0}
          onClick={() => void runBatch(selectedNodeIds)}
          title="Batch run selected nodes in topological order (Cmd+Enter)"
          style={{ padding: '5px 10px', fontSize: 12 }}
        >
          <Play size={12} />
          Run selection{selectedNodeIds.length > 0 ? ` (${selectedNodeIds.length})` : ''}
        </button>

        <button className="ghost" onClick={() => setSettingsOpen(true)} title="Settings" style={{ padding: 6 }}>
          <SettingsIcon size={15} />
        </button>
      </div>
    </header>
  );
};
