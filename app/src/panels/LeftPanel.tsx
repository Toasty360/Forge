import React, { useMemo, useRef, useState } from 'react';
import { Box, Crosshair, Image as ImageIcon, Plus, Trash2, Upload } from 'lucide-react';
import { assetThumbUrl } from '../api';
import { useForge } from '../store/useForgeStore';
import type { LibraryEntry } from '../types';

type Tab = 'gallery' | 'library' | 'templates';
type GalleryFilter = 'all' | 'images' | '3d';

interface Props {
  width: number;
  activeTab: Tab;
  setActiveTab: (t: Tab) => void;
  highlightedAssetId: string | null;
}

export const LeftPanel: React.FC<Props> = ({ width, activeTab, setActiveTab, highlightedAssetId }) => {
  const {
    canvas,
    assets,
    thumbVersions,
    templates,
    locateNode,
    deleteAsset,
    setViewer,
    applyTemplate,
    upsertLibraryEntry,
    deleteLibraryEntry,
    importLibraryRef,
    showToast,
  } = useForge();

  const [filter, setFilter] = useState<GalleryFilter>('all');
  const [newHandle, setNewHandle] = useState('');
  const [newKind, setNewKind] = useState<'character' | 'style'>('character');
  const [newDesc, setNewDesc] = useState('');
  const [addingLib, setAddingLib] = useState(false);
  const libFileRef = useRef<HTMLInputElement>(null);
  const [uploadTargetHandle, setUploadTargetHandle] = useState<string | null>(null);

  const nodeTitleById = useMemo(() => {
    const map: Record<string, string> = {};
    for (const n of canvas?.nodes ?? []) map[n.id] = n.title;
    return map;
  }, [canvas]);

  const galleryAssets = useMemo(() => {
    const list = Object.values(assets)
      .filter((a) => !a.meta?.library_handle)
      .sort((a, b) => b.created_at.localeCompare(a.created_at));
    if (filter === 'images') return list.filter((a) => a.kind === 'image' || a.kind === 'view_set');
    if (filter === '3d') return list.filter((a) => a.kind === 'mesh' || a.kind === 'rigged_mesh' || a.kind === 'animated_mesh');
    return list;
  }, [assets, filter]);

  const handleAddLibrary = () => {
    const clean = newHandle.trim().toLowerCase().replace(/^@/, '').replace(/[^a-z0-9_-]/g, '');
    if (!clean) {
      showToast('Handle must be lowercase letters, numbers, - or _');
      return;
    }
    if (canvas?.library.some((e) => e.handle === clean)) {
      showToast(`@${clean} already exists in this project`);
      return;
    }
    const entry: LibraryEntry = {
      handle: clean,
      kind: newKind,
      description: newDesc.slice(0, 1500),
      reference_asset_ids: [],
    };
    upsertLibraryEntry(entry);
    setNewHandle('');
    setNewDesc('');
    setAddingLib(false);
  };

  return (
    <aside
      style={{
        width,
        minWidth: 200,
        maxWidth: 320,
        background: 'var(--bg-panel)',
        borderRight: '1px solid var(--border-default)',
        display: 'flex',
        flexDirection: 'column',
        height: '100%',
        overflow: 'hidden',
      }}
    >
      {/* Tabs */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', borderBottom: '1px solid var(--border-default)' }}>
        {(['gallery', 'library', 'templates'] as Tab[]).map((t) => (
          <button
            key={t}
            className="ghost"
            onClick={() => setActiveTab(t)}
            style={{
              borderRadius: 0,
              padding: '9px 4px',
              fontSize: 12,
              fontWeight: activeTab === t ? 600 : 400,
              color: activeTab === t ? 'var(--text-primary)' : 'var(--text-secondary)',
              borderBottom: activeTab === t ? '2px solid var(--accent)' : '2px solid transparent',
              textTransform: 'capitalize',
            }}
          >
            {t}
          </button>
        ))}
      </div>

      {/* Body */}
      <div style={{ flex: 1, overflowY: 'auto', padding: 12 }}>
        {activeTab === 'gallery' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div style={{ display: 'flex', gap: 4 }}>
              {(['all', 'images', '3d'] as GalleryFilter[]).map((f) => (
                <button
                  key={f}
                  onClick={() => setFilter(f)}
                  style={{
                    flex: 1,
                    padding: '4px 6px',
                    fontSize: 11,
                    background: filter === f ? 'var(--accent)' : 'var(--bg-canvas)',
                    borderColor: filter === f ? 'var(--accent)' : 'var(--border-default)',
                    color: filter === f ? '#fff' : 'var(--text-secondary)',
                    textTransform: f === '3d' ? 'uppercase' : 'capitalize',
                  }}
                >
                  {f}
                </button>
              ))}
            </div>

            {galleryAssets.length === 0 ? (
              <div style={{ fontSize: 12, color: 'var(--text-secondary)', padding: '16px 4px', textAlign: 'center' }}>
                No assets yet. Run a node or drop an image / 3D file onto the canvas.
              </div>
            ) : (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                {galleryAssets.map((a) => {
                  const is3d = a.kind === 'mesh' || a.kind === 'rigged_mesh' || a.kind === 'animated_mesh';
                  const hl = highlightedAssetId === a.asset_id;
                  return (
                    <div
                      key={a.asset_id}
                      onDoubleClick={() => setViewer({ kind: 'asset', assetId: a.asset_id, nodeId: a.produced_by_node ?? undefined })}
                      onContextMenu={(e) => {
                        e.preventDefault();
                        if (a.produced_by_node) locateNode(a.produced_by_node);
                      }}
                      style={{
                        background: 'var(--bg-node)',
                        border: `1px solid ${hl ? 'var(--accent)' : 'var(--border-default)'}`,
                        borderRadius: 'var(--radius-thumb)',
                        overflow: 'hidden',
                        display: 'flex',
                        flexDirection: 'column',
                      }}
                    >
                      <div style={{ height: 78, background: 'var(--bg-canvas)', position: 'relative', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                        {a.thumb_path ? (
                          <img
                            src={assetThumbUrl(a.asset_id, thumbVersions[a.asset_id])}
                            alt={a.name}
                            style={{ width: '100%', height: '100%', objectFit: 'cover' }}
                          />
                        ) : is3d ? (
                          <Box size={22} color="var(--port-3d)" />
                        ) : (
                          <ImageIcon size={22} color="var(--port-image)" />
                        )}
                      </div>
                      <div style={{ padding: '6px 6px 4px', display: 'flex', flexDirection: 'column', gap: 2 }}>
                        <div style={{ fontSize: 11, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={a.name}>
                          {a.name}
                        </div>
                        <div style={{ fontSize: 10, color: 'var(--text-secondary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {a.produced_by_node ? nodeTitleById[a.produced_by_node] ?? a.produced_by_node : 'Imported'}
                        </div>
                        <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 2 }}>
                          <button
                            className="ghost"
                            disabled={!a.produced_by_node}
                            onClick={() => a.produced_by_node && locateNode(a.produced_by_node)}
                            title="Locate producing node on canvas"
                            style={{ padding: '2px 4px', fontSize: 10, color: 'var(--text-secondary)' }}
                          >
                            <Crosshair size={11} /> Locate
                          </button>
                          <button
                            className="ghost danger"
                            onClick={() => void deleteAsset(a.asset_id)}
                            title="Delete asset"
                            style={{ padding: 2 }}
                          >
                            <Trash2 size={11} />
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {activeTab === 'library' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span className="panel-heading">Styles &amp; Characters</span>
              <button onClick={() => setAddingLib((v) => !v)} style={{ padding: '3px 7px', fontSize: 11 }}>
                <Plus size={12} /> Add
              </button>
            </div>

            {addingLib && (
              <div style={{ background: 'var(--bg-node)', border: '1px solid var(--border-default)', borderRadius: 6, padding: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
                <input
                  placeholder="@handle (e.g. embermaw)"
                  value={newHandle}
                  onChange={(e) => setNewHandle(e.target.value)}
                />
                <select value={newKind} onChange={(e) => setNewKind(e.target.value as 'character' | 'style')}>
                  <option value="character">Character</option>
                  <option value="style">Style</option>
                </select>
                <textarea
                  rows={3}
                  maxLength={1500}
                  placeholder="Description (up to 1500 chars)"
                  value={newDesc}
                  onChange={(e) => setNewDesc(e.target.value)}
                />
                <div style={{ display: 'flex', gap: 6 }}>
                  <button className="primary" style={{ flex: 1 }} onClick={handleAddLibrary}>
                    Save
                  </button>
                  <button onClick={() => setAddingLib(false)}>Cancel</button>
                </div>
              </div>
            )}

            {(['character', 'style'] as const).map((kind) => {
              const entries = (canvas?.library ?? []).filter((e) => e.kind === kind);
              return (
                <div key={kind} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  <div className="panel-heading">{kind === 'character' ? 'Characters' : 'Styles'}</div>
                  {entries.length === 0 ? (
                    <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>None yet</div>
                  ) : (
                    entries.map((entry) => (
                      <div
                        key={entry.handle}
                        style={{
                          background: 'var(--bg-node)',
                          border: '1px solid var(--border-default)',
                          borderRadius: 6,
                          padding: 8,
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 6,
                        }}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                          <span className="mono" style={{ color: 'var(--port-text)', fontWeight: 600 }}>
                            @{entry.handle}
                          </span>
                          <button className="ghost danger" style={{ padding: 2 }} onClick={() => deleteLibraryEntry(entry.handle)}>
                            <Trash2 size={12} />
                          </button>
                        </div>
                        {entry.description && (
                          <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{entry.description}</div>
                        )}
                        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', alignItems: 'center' }}>
                          {entry.reference_asset_ids.map((aid) => (
                            <img
                              key={aid}
                              src={assetThumbUrl(aid)}
                              alt=""
                              style={{ width: 32, height: 32, borderRadius: 4, objectFit: 'cover', border: '1px solid var(--border-default)' }}
                            />
                          ))}
                          {entry.reference_asset_ids.length < 5 && (
                            <button
                              className="ghost"
                              style={{ padding: '2px 6px', fontSize: 11 }}
                              onClick={() => {
                                setUploadTargetHandle(entry.handle);
                                libFileRef.current?.click();
                              }}
                            >
                              <Upload size={11} /> Ref ({entry.reference_asset_ids.length}/5)
                            </button>
                          )}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              );
            })}

            <input
              ref={libFileRef}
              type="file"
              accept=".png,.jpg,.jpeg,.webp"
              style={{ display: 'none' }}
              onChange={async (e) => {
                const file = e.target.files?.[0];
                if (file && uploadTargetHandle && canvas) {
                  const rec = await importLibraryRef(uploadTargetHandle, file);
                  const entry = canvas.library.find((x) => x.handle === uploadTargetHandle);
                  if (rec && entry && entry.reference_asset_ids.length < 5) {
                    upsertLibraryEntry({
                      ...entry,
                      reference_asset_ids: [...entry.reference_asset_ids, rec.asset_id],
                    });
                  }
                }
                e.target.value = '';
              }}
            />
          </div>
        )}

        {activeTab === 'templates' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div className="panel-heading">Starter Graphs</div>
            {templates.map((tpl) => (
              <div
                key={tpl.id}
                onClick={() => {
                  if (!canvas) return;
                  const mode = canvas.nodes.length === 0 ? 'replace' : 'append';
                  applyTemplate(tpl.id, mode);
                }}
                style={{
                  background: 'var(--bg-node)',
                  border: '1px solid var(--border-default)',
                  borderRadius: 8,
                  padding: 10,
                  cursor: 'pointer',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 4,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                  <span style={{ fontWeight: 600 }}>{tpl.name}</span>
                  <span style={{ fontSize: 10, color: 'var(--text-secondary)', padding: '1px 6px', borderRadius: 4, background: 'var(--bg-canvas)' }}>
                    {tpl.default_executor === 'colab' ? 'Colab L4' : 'Mac'}
                  </span>
                </div>
                <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{tpl.description}</div>
                <div style={{ fontSize: 10, color: 'var(--text-secondary)', marginTop: 2 }}>
                  {tpl.node_count} nodes · {canvas && canvas.nodes.length > 0 ? 'Click to append' : 'Click to load'}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </aside>
  );
};
