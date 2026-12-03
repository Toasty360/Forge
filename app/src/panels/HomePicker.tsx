import React, { useState } from 'react';
import { FolderOpen, Plus, Sparkles, X } from 'lucide-react';
import { useForge } from '../store/useForgeStore';
import type { TemplateInfo } from '../types';

const OUTCOME_GROUPS: Array<{ key: string; title: string; ids: string[] }> = [
  { key: 'to_3d', title: 'To 3D', ids: ['monster_fast', 'monster_hq', 'prop'] },
  { key: 'characters_props', title: 'Characters and props', ids: ['monster_fast', 'monster_hq', 'wings_parts'] },
  { key: 'existing_model', title: 'Work on a model you already have', ids: ['import_rig'] },
];

export const HomePicker: React.FC = () => {
  const { homeOpen, setHomeOpen, canvas, templates, projects, createProject, openProject } = useForge();
  const [projectName, setProjectName] = useState('');
  const [busy, setBusy] = useState(false);

  if (!homeOpen) return null;

  const byId = Object.fromEntries(templates.map((t) => [t.id, t]));

  const startWith = async (tpl: TemplateInfo | null) => {
    setBusy(true);
    try {
      await createProject({
        name: projectName.trim() || undefined,
        templateId: tpl?.id ?? null,
        defaultExecutor: tpl?.default_executor ?? 'mac',
      });
      setProjectName('');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 100,
        background: 'rgba(10, 10, 12, 0.85)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 24,
      }}
      onMouseDown={() => canvas && setHomeOpen(false)}
    >
      <div
        onMouseDown={(e) => e.stopPropagation()}
        style={{
          width: 'min(960px, 100%)',
          maxHeight: '90vh',
          background: 'var(--bg-panel)',
          border: '1px solid var(--border-default)',
          borderRadius: 12,
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
          boxShadow: '0 24px 64px rgba(0,0,0,0.7)',
        }}
      >
        <div
          style={{
            padding: '14px 18px',
            borderBottom: '1px solid var(--border-default)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span
              style={{
                width: 24,
                height: 24,
                borderRadius: 6,
                background: 'var(--accent)',
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: '#fff',
              }}
            >
              <Sparkles size={14} />
            </span>
            <span style={{ fontWeight: 700, fontSize: 15 }}>New Project — Forge</span>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <input
              placeholder="Project name (optional)"
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              style={{ width: 220 }}
            />
            {canvas && (
              <button className="ghost" onClick={() => setHomeOpen(false)} style={{ padding: 4 }}>
                <X size={16} />
              </button>
            )}
          </div>
        </div>

        <div style={{ overflowY: 'auto', padding: 18, display: 'flex', flexDirection: 'column', gap: 18 }}>
          {projects.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div className="panel-heading">Recent Projects</div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {projects.slice(0, 6).map((p) => (
                  <button
                    key={p.project_id}
                    onClick={() => void openProject(p.project_id)}
                    style={{ padding: '6px 10px', fontSize: 12 }}
                  >
                    <FolderOpen size={13} color="var(--accent)" />
                    <span>{p.name}</span>
                    <span style={{ color: 'var(--text-secondary)', fontSize: 11 }}>({p.node_count} nodes)</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {OUTCOME_GROUPS.map((grp) => (
            <div key={grp.key} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div className="panel-heading">{grp.title}</div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 10 }}>
                {grp.ids.map((id) => {
                  const tpl = byId[id];
                  if (!tpl) return null;
                  return (
                    <button
                      key={`${grp.key}-${id}`}
                      disabled={busy}
                      onClick={() => void startWith(tpl)}
                      style={{
                        textAlign: 'left',
                        flexDirection: 'column',
                        alignItems: 'stretch',
                        justifyContent: 'space-between',
                        background: 'var(--bg-node)',
                        padding: 12,
                        borderRadius: 8,
                        gap: 8,
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                        <span style={{ fontWeight: 600, fontSize: 13 }}>{tpl.name}</span>
                        <span
                          style={{
                            fontSize: 10,
                            padding: '2px 6px',
                            borderRadius: 4,
                            background: 'var(--bg-canvas)',
                            color: tpl.default_executor === 'colab' ? 'var(--port-3d)' : 'var(--port-image)',
                          }}
                        >
                          {tpl.default_executor === 'colab' ? 'Colab L4' : 'Mac'}
                        </span>
                      </div>
                      <div style={{ fontSize: 12, color: 'var(--text-secondary)', fontWeight: 400 }}>
                        {tpl.description}
                      </div>
                      {/* Small graph preview */}
                      <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexWrap: 'wrap', marginTop: 2 }}>
                        {tpl.preview_nodes.map((label, i) => (
                          <React.Fragment key={i}>
                            <span
                              style={{
                                fontSize: 10,
                                padding: '2px 5px',
                                borderRadius: 4,
                                background: 'var(--bg-canvas)',
                                border: '1px solid var(--border-default)',
                                color: 'var(--text-secondary)',
                              }}
                            >
                              {label}
                            </span>
                            {i < tpl.preview_nodes.length - 1 && (
                              <span style={{ color: 'var(--text-secondary)', fontSize: 10 }}>→</span>
                            )}
                          </React.Fragment>
                        ))}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}

          {/* Blank canvas */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div className="panel-heading">Start from scratch</div>
            <button
              disabled={busy}
              onClick={() => void startWith(null)}
              style={{
                justifyContent: 'flex-start',
                padding: 12,
                background: 'var(--bg-node)',
                borderStyle: 'dashed',
                borderRadius: 8,
              }}
            >
              <Plus size={15} color="var(--accent)" />
              <div style={{ textAlign: 'left' }}>
                <div style={{ fontWeight: 600 }}>Blank canvas</div>
                <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>Empty project — press / or right-click to add nodes</div>
              </div>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
