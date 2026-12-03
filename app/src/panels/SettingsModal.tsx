import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { useForge } from '../store/useForgeStore';
import type { Settings } from '../types';

export const SettingsModal: React.FC = () => {
  const { settingsOpen, setSettingsOpen, settings, saveSettings } = useForge();
  const [draft, setDraft] = useState<Settings>(settings);

  useEffect(() => {
    setDraft(settings);
  }, [settings, settingsOpen]);

  if (!settingsOpen) return null;

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 100,
        background: 'rgba(10, 10, 12, 0.78)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 24,
      }}
      onMouseDown={() => setSettingsOpen(false)}
    >
      <div
        onMouseDown={(e) => e.stopPropagation()}
        style={{
          width: 480,
          background: 'var(--bg-panel)',
          border: '1px solid var(--border-default)',
          borderRadius: 10,
          overflow: 'hidden',
          boxShadow: '0 20px 56px rgba(0,0,0,0.7)',
        }}
      >
        <div
          style={{
            padding: '12px 16px',
            borderBottom: '1px solid var(--border-default)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <span style={{ fontWeight: 600 }}>Settings</span>
          <button className="ghost" style={{ padding: 4 }} onClick={() => setSettingsOpen(false)}>
            <X size={15} />
          </button>
        </div>

        <div style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <label style={{ fontSize: 12, color: 'var(--text-secondary)' }}>Default Executor</label>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
              {(['mac', 'colab'] as const).map((ex) => (
                <button
                  key={ex}
                  onClick={() => setDraft({ ...draft, default_executor: ex })}
                  style={{
                    background: draft.default_executor === ex ? 'var(--accent)' : 'var(--bg-canvas)',
                    borderColor: draft.default_executor === ex ? 'var(--accent)' : 'var(--border-default)',
                    color: draft.default_executor === ex ? '#fff' : 'var(--text-primary)',
                  }}
                >
                  {ex === 'mac' ? 'Mac (local M6)' : 'Colab L4'}
                </button>
              ))}
            </div>
          </div>

          <div style={{ background: 'var(--bg-node)', border: '1px solid var(--border-default)', borderRadius: 8, padding: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div className="panel-heading">Colab L4 Budget Reference</div>
            <div style={{ fontSize: 12, color: 'var(--text-secondary)', lineHeight: 1.5 }}>
              Planning reference only (not a live balance): at ~1.5–1.7 units/hr for <strong>L4 (24 GB)</strong>, 185 units is roughly <strong>108–120 hours</strong>. At ~5.3–5.4 units/hr for A100 40 GB, it is roughly 34 hours. Units expire after 90 days.
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <label style={{ fontSize: 11, color: 'var(--text-secondary)' }}>Units purchase / grant date</label>
                <input
                  type="date"
                  value={draft.colab_units_grant_date ?? ''}
                  onChange={(e) => setDraft({ ...draft, colab_units_grant_date: e.target.value || null })}
                />
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <label style={{ fontSize: 11, color: 'var(--text-secondary)' }}>Units granted (reference)</label>
                <input
                  type="number"
                  value={draft.colab_units_granted ?? ''}
                  onChange={(e) => setDraft({ ...draft, colab_units_granted: e.target.value ? Number(e.target.value) : null })}
                />
              </div>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <label style={{ fontSize: 12, color: 'var(--text-secondary)' }}>Default Export Format</label>
              <select
                value={draft.export_format}
                onChange={(e) => setDraft({ ...draft, export_format: e.target.value as 'glb' | 'fbx' | 'obj' })}
              >
                <option value="glb">GLB</option>
                <option value="fbx">FBX</option>
                <option value="obj">OBJ</option>
              </select>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <label style={{ fontSize: 12, color: 'var(--text-secondary)' }}>Default Export Folder</label>
              <input
                value={draft.export_folder}
                onChange={(e) => setDraft({ ...draft, export_folder: e.target.value })}
              />
            </div>
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, paddingTop: 6 }}>
            <button onClick={() => setSettingsOpen(false)}>Cancel</button>
            <button
              className="primary"
              onClick={async () => {
                await saveSettings(draft);
                setSettingsOpen(false);
              }}
            >
              Save Settings
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
