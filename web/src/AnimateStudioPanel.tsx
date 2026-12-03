import React, { useEffect, useState } from 'react';
import {
  Download,
  Film,
  Loader2,
  Play,
  Plus,
  RotateCcw,
  Search,
  Sparkles,
  Square,
  Trash2,
} from 'lucide-react';
import type {
  AnimLibraryEntry,
  AssetDetail,
  LiveAnimPreset,
  MeshStats,
  PlayableR15Clip,
  RigKeyframe,
  RigToolMode,
} from './types';

interface AnimateStudioPanelProps {
  asset: AssetDetail;
  stats: MeshStats | null;
  selectedModel: string | null;
  onSelectModel: (relPath: string) => void;
  liveAnimPreset: LiveAnimPreset;
  onSetLiveAnimPreset: (preset: LiveAnimPreset) => void;
  secondaryMotion: boolean;
  onSetSecondaryMotion: (v: boolean) => void;
  activeLibraryClip: PlayableR15Clip | null;
  loadingClipId: string | null;
  armOffsetDeg: number;
  onSetArmOffsetDeg: (deg: number) => void;
  onSearchLibrary: (query: string, category: string) => Promise<{ total: number; hfTotal: number; localTotal: number; items: AnimLibraryEntry[] }>;
  onPlayLibraryClip: (clipId: string) => Promise<void>;
  onExportLibraryClip: (clipId: string, outName: string, priority: string, armOffsetDeg: number) => Promise<void>;
  rigTool: RigToolMode;
  onSetRigTool: (tool: RigToolMode) => void;
  selectedPoseBone: string | null;
  onSelectPoseBone: (bone: string | null) => void;
  customKeyframes: RigKeyframe[];
  onAddKeyframe: () => void;
  onDeleteKeyframe: (id: string) => void;
  onResetPose: () => void;
  onExportCustomAnim: (clipName: string, priority: string) => void;
}

const CATEGORIES: { id: string; label: string }[] = [
  { id: 'horror', label: 'Horror' },
  { id: 'walk', label: 'Walk' },
  { id: 'run', label: 'Run' },
  { id: 'idle', label: 'Idle' },
  { id: 'attack', label: 'Attack' },
  { id: 'crawl', label: 'Crawl' },
  { id: 'jump', label: 'Jump' },
  { id: 'death', label: 'Death' },
  { id: 'local', label: 'Local' },
  { id: 'all', label: 'All' },
];

const CREATURE_PRESETS: { id: LiveAnimPreset; label: string }[] = [
  { id: 'rest', label: 'Rest' },
  { id: 'idle', label: 'Idle' },
  { id: 'walk', label: 'Walk' },
  { id: 'run', label: 'Run' },
  { id: 'swipe', label: 'Swipe' },
  { id: 'hover', label: 'Hover' },
  { id: 'hop', label: 'Hop (1-Leg)' },
];

export const AnimateStudioPanel: React.FC<AnimateStudioPanelProps> = ({
  asset,
  stats,
  selectedModel,
  onSelectModel,
  liveAnimPreset,
  onSetLiveAnimPreset,
  secondaryMotion,
  onSetSecondaryMotion,
  activeLibraryClip,
  loadingClipId,
  armOffsetDeg,
  onSetArmOffsetDeg,
  onSearchLibrary,
  onPlayLibraryClip,
  onExportLibraryClip,
  rigTool,
  onSetRigTool,
  selectedPoseBone,
  onSelectPoseBone,
  customKeyframes,
  onAddKeyframe,
  onDeleteKeyframe,
  onResetPose,
  onExportCustomAnim,
}) => {
  const [subTab, setSubTab] = useState<'mixamo' | 'creature' | 'pose'>('mixamo');
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('horror');
  const [libItems, setLibItems] = useState<AnimLibraryEntry[]>([]);
  const [libTotal, setLibTotal] = useState(0);
  const [hfTotal, setHfTotal] = useState(0);
  const [libLoading, setLibLoading] = useState(false);

  const [exportPriority, setExportPriority] = useState('Movement');
  const [exportName, setExportName] = useState('');
  const [exporting, setExporting] = useState(false);

  const [poseClipName, setPoseClipName] = useState(`${asset.id}_custom`);
  const [posePriority, setPosePriority] = useState('Movement');

  useEffect(() => {
    setPoseClipName(`${asset.id}_custom`);
  }, [asset.id]);

  useEffect(() => {
    if (activeLibraryClip) {
      setExportName(`${asset.id}_${activeLibraryClip.name}`);
    }
  }, [activeLibraryClip?.clipId, asset.id]);

  // Fetch filtered Mixamo + Local library whenever query or category changes
  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(async () => {
      setLibLoading(true);
      try {
        const res = await onSearchLibrary(query, category);
        if (!cancelled) {
          setLibItems(res.items || []);
          setLibTotal(res.total || 0);
          setHfTotal(res.hfTotal || 0);
        }
      } catch {
        if (!cancelled) setLibItems([]);
      } finally {
        if (!cancelled) setLibLoading(false);
      }
    }, query ? 180 : 0);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [query, category, onSearchLibrary]);

  const riggedCandidate = asset.models.find(
    (m) =>
      m.relPath !== selectedModel &&
      (m.name.toLowerCase().includes('rigged') ||
        m.name.toLowerCase().includes('skinned') ||
        m.ext === 'fbx'),
  );

  const liveBoneNames = (stats?.boneNames || []).filter((b) => b !== 'HumanoidRootPart');

  if (!stats?.hasSkeleton) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <div
          className="advanced-box"
          style={{ borderColor: 'rgba(255,159,10,0.35)', background: 'rgba(255,159,10,0.08)' }}
        >
          <div style={{ fontSize: 12, fontWeight: 500, color: '#ffd60a' }}>
            Current file has no skeleton ({selectedModel?.split('/').pop() || 'none'})
          </div>
          <div style={{ fontSize: 11.5, color: 'var(--label-secondary)' }}>
            Animations need a rigged model. Load the rigged FBX below or build a rig in Step 4.
          </div>
          {riggedCandidate && (
            <button
              className="mac-btn primary"
              style={{ width: '100%' }}
              onClick={() => onSelectModel(riggedCandidate.relPath)}
            >
              <Play size={12} /> Load Rigged Model ({riggedCandidate.name})
            </button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {/* Sub-mode switcher: Mixamo Library | Creature Motions | Pose Maker */}
      <div className="segmented" style={{ width: '100%' }}>
        <button
          className={`segmented-btn ${subTab === 'mixamo' ? 'active' : ''}`}
          style={{ flex: 1, justifyContent: 'center', fontSize: 11, padding: '0 6px' }}
          onClick={() => {
            setSubTab('mixamo');
            if (rigTool === 'pose') onSetRigTool('none');
          }}
        >
          <Film size={11} /> Mixamo ({hfTotal > 0 ? hfTotal : '2.4k'})
        </button>
        <button
          className={`segmented-btn ${subTab === 'creature' ? 'active' : ''}`}
          style={{ flex: 1, justifyContent: 'center', fontSize: 11, padding: '0 6px' }}
          onClick={() => {
            setSubTab('creature');
            if (rigTool === 'pose') onSetRigTool('none');
          }}
        >
          <Sparkles size={11} /> Creature
        </button>
        <button
          className={`segmented-btn ${subTab === 'pose' ? 'active' : ''}`}
          style={{ flex: 1, justifyContent: 'center', fontSize: 11, padding: '0 6px' }}
          onClick={() => {
            setSubTab('pose');
            onSetRigTool('pose');
          }}
        >
          <Plus size={11} /> Pose Maker
        </button>
      </div>

      {/* ── SUB-TAB 1: Mixamo 2,446-Clip Library ── */}
      {subTab === 'mixamo' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {/* Search box */}
          <div style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
            <Search
              size={12}
              style={{ position: 'absolute', left: 9, color: 'var(--label-tertiary)', pointerEvents: 'none' }}
            />
            <input
              className="field-input"
              style={{ paddingLeft: 26, width: '100%' }}
              placeholder="Search 2,446 Mixamo clips (zombie, crawl, slash, float…)"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>

          {/* Category chips */}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
            {CATEGORIES.map((c) => (
              <button
                key={c.id}
                className={`mac-btn ${category === c.id ? 'primary' : ''}`}
                style={{ height: 22, padding: '0 8px', fontSize: 10.5, borderRadius: 999 }}
                onClick={() => setCategory(c.id)}
              >
                {c.label}
              </button>
            ))}
          </div>

          {/* Active playing clip bar + A-pose slider + Export .rbxmx */}
          {activeLibraryClip && liveAnimPreset === 'library' && (
            <div className="advanced-box" style={{ borderColor: 'rgba(10,132,255,0.4)', background: 'rgba(10,132,255,0.08)' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: 12, fontWeight: 600, color: '#93c5fd', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {activeLibraryClip.name.replace(/_/g, ' ')}
                  </div>
                  <div style={{ fontSize: 10.5, color: 'var(--label-tertiary)' }}>
                    {activeLibraryClip.frames.length} frames · {activeLibraryClip.fps} fps · {activeLibraryClip.duration}s
                  </div>
                </div>
                <button
                  className="mac-btn"
                  style={{ height: 24, padding: '0 8px', fontSize: 11 }}
                  onClick={() => onSetLiveAnimPreset('rest')}
                >
                  <Square size={10} /> Stop
                </button>
              </div>

              {activeLibraryClip.restPose === 'tpose' && (
                <div className="field-group" style={{ marginTop: 4 }}>
                  <label>A-Pose Arm Lift Fix ({armOffsetDeg}°)</label>
                  <input
                    type="range"
                    min={0}
                    max={65}
                    step={1}
                    value={armOffsetDeg}
                    onChange={(e) => onSetArmOffsetDeg(Number(e.target.value))}
                  />
                </div>
              )}

              <div className="row-2" style={{ marginTop: 4 }}>
                <input
                  className="field-input"
                  value={exportName}
                  onChange={(e) => setExportName(e.target.value)}
                  placeholder="Clip name"
                />
                <select
                  className="field-input"
                  value={exportPriority}
                  onChange={(e) => setExportPriority(e.target.value)}
                >
                  <option value="Idle">Idle</option>
                  <option value="Movement">Movement</option>
                  <option value="Action">Action</option>
                </select>
              </div>

              <button
                className="mac-btn primary"
                style={{ width: '100%' }}
                disabled={exporting}
                onClick={async () => {
                  setExporting(true);
                  try {
                    await onExportLibraryClip(
                      activeLibraryClip.clipId,
                      exportName || activeLibraryClip.name,
                      exportPriority,
                      armOffsetDeg,
                    );
                  } finally {
                    setExporting(false);
                  }
                }}
              >
                {exporting ? <Loader2 size={12} className="spin" /> : <Download size={12} />} Export to Roblox (.rbxmx)
              </button>
            </div>
          )}

          {/* Secondary creature motion overlay toggle */}
          <label className="toggle-line" style={{ fontSize: 11.5 }}>
            <span>Layer creature chains (tail / cloth / spider / tongue)</span>
            <input type="checkbox" checked={secondaryMotion} onChange={(e) => onSetSecondaryMotion(e.target.checked)} />
          </label>

          {/* Clip list */}
          <div style={{ fontSize: 10.5, color: 'var(--label-tertiary)', display: 'flex', justifyContent: 'space-between' }}>
            <span>{libLoading ? 'Searching…' : `${libTotal} matching clips`}</span>
            <span>Click any clip to animate live</span>
          </div>
          <div
            style={{
              maxHeight: 245,
              overflowY: 'auto',
              display: 'flex',
              flexDirection: 'column',
              gap: 3,
              paddingRight: 2,
            }}
          >
            {libItems.map((item) => {
              const isPlaying = liveAnimPreset === 'library' && activeLibraryClip?.clipId === item.id;
              const isLoading = loadingClipId === item.id;
              return (
                <button
                  key={item.id}
                  className={`mac-btn ${isPlaying ? 'primary' : ''}`}
                  style={{
                    justifyContent: 'space-between',
                    height: 29,
                    padding: '0 8px',
                    fontSize: 11.5,
                    textAlign: 'left',
                  }}
                  disabled={Boolean(loadingClipId)}
                  onClick={() => void onPlayLibraryClip(item.id)}
                >
                  <span style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0, overflow: 'hidden' }}>
                    {isLoading ? (
                      <Loader2 size={11} className="spin" />
                    ) : (
                      <Play size={10} />
                    )}
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {item.name}
                    </span>
                  </span>
                  <span
                    style={{
                      fontSize: 9.5,
                      opacity: 0.72,
                      flexShrink: 0,
                      marginLeft: 6,
                      textTransform: 'uppercase',
                    }}
                  >
                    {item.source === 'local' ? 'local' : item.cached ? 'cached' : item.category}
                  </span>
                </button>
              );
            })}
            {!libLoading && libItems.length === 0 && (
              <div style={{ fontSize: 11.5, color: 'var(--label-tertiary)', textAlign: 'center', padding: 14 }}>
                No clips matched "{query}". Try "zombie", "walk", "run", "idle", "slash", or "crawl".
              </div>
            )}
          </div>
        </div>
      )}

      {/* ── SUB-TAB 2: Non-Humanoid / Creature Procedural Motions ── */}
      {subTab === 'creature' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div style={{ fontSize: 11.5, color: 'var(--label-secondary)' }}>
            Works on humanoids AND non-humanoids (one-legged Kasa, floating Chochin, Jorogumo spiders, tails &amp; cloth):
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
            {CREATURE_PRESETS.map((p) => (
              <button
                key={p.id}
                className={`mac-btn ${liveAnimPreset === p.id ? 'primary' : ''}`}
                style={{ height: 27, padding: '0 10px', fontSize: 11.5 }}
                onClick={() => onSetLiveAnimPreset(p.id)}
              >
                {p.label}
              </button>
            ))}
          </div>
          <label className="toggle-line" style={{ fontSize: 11.5 }}>
            <span>Animate tails / snake neck / spider legs / cloth / tongue</span>
            <input type="checkbox" checked={secondaryMotion} onChange={(e) => onSetSecondaryMotion(e.target.checked)} />
          </label>
          <div style={{ fontSize: 11, color: 'var(--label-tertiary)' }}>
            Active bones ({liveBoneNames.length}): {liveBoneNames.slice(0, 10).join(', ')}
            {liveBoneNames.length > 10 ? ` +${liveBoneNames.length - 10} more` : ''}
          </div>
        </div>
      )}

      {/* ── SUB-TAB 3: Custom Pose & Keyframe Recorder ── */}
      {subTab === 'pose' && (
        <div className="advanced-box">
          <div style={{ fontSize: 11.5, color: '#d8b4fe', fontWeight: 500 }}>
            Pick any bone to rotate in 3D, record keyframes, and export for Roblox Studio
          </div>
          <div className="field-group">
            <label>Bone to rotate ({liveBoneNames.length})</label>
            <select
              className="field-input"
              value={selectedPoseBone || ''}
              onChange={(e) => {
                onSetRigTool('pose');
                onSelectPoseBone(e.target.value || null);
              }}
            >
              <option value="">Choose a bone…</option>
              {liveBoneNames.map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>
          </div>
          <div className="row-2">
            <button className="mac-btn primary" onClick={onAddKeyframe}>
              <Plus size={12} /> Keyframe ({customKeyframes.length})
            </button>
            <button className="mac-btn" onClick={onResetPose}>
              <RotateCcw size={12} /> Reset Pose
            </button>
          </div>
          {customKeyframes.length > 0 && (
            <>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                {customKeyframes.map((kf, idx) => (
                  <div
                    key={kf.id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      fontSize: 11,
                      padding: '3px 6px',
                      borderRadius: 6,
                      background: 'rgba(255,255,255,0.04)',
                    }}
                  >
                    <span>
                      Key #{idx + 1} · {kf.time.toFixed(2)}s ({Object.keys(kf.poses).length} bones)
                    </span>
                    <button
                      className="mac-btn ghost icon-only"
                      style={{ width: 20, height: 20 }}
                      onClick={() => onDeleteKeyframe(kf.id)}
                    >
                      <Trash2 size={10} />
                    </button>
                  </div>
                ))}
              </div>
              <button
                className={`mac-btn ${liveAnimPreset === 'custom' ? 'primary' : ''}`}
                style={{ width: '100%' }}
                onClick={() => {
                  onSetRigTool('none');
                  onSetLiveAnimPreset(liveAnimPreset === 'custom' ? 'rest' : 'custom');
                }}
              >
                <Play size={12} /> {liveAnimPreset === 'custom' ? 'Stop Loop' : 'Play Keyframe Loop'}
              </button>
              <div className="row-2">
                <input
                  className="field-input"
                  value={poseClipName}
                  onChange={(e) => setPoseClipName(e.target.value)}
                  placeholder="Clip name"
                />
                <select className="field-input" value={posePriority} onChange={(e) => setPosePriority(e.target.value)}>
                  <option value="Idle">Idle</option>
                  <option value="Movement">Movement</option>
                  <option value="Action">Action</option>
                </select>
              </div>
              <button
                className="mac-btn primary"
                style={{ width: '100%' }}
                onClick={() => onExportCustomAnim(poseClipName, posePriority)}
              >
                <Download size={12} /> Export to Roblox (.rbxmx)
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
};
