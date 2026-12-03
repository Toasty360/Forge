import React, { useState } from 'react';
import {
  Cloud,
  Flame,
  GitBranch,
  Move,
  Plus,
  PlusCircle,
  Shield,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Undo2,
  Wand2,
} from 'lucide-react';
import type {
  AssetDetail,
  ChainKind,
  JointsData,
  MeshStats,
  RigChain,
  RigTemplateId,
  RigToolMode,
  RigidZone,
} from './types';

interface RigStudioPanelProps {
  asset: AssetDetail;
  stats: MeshStats | null;
  selectedModel: string | null;
  joints: JointsData | null;
  selectedJoint: string | null;
  onSelectJoint: (name: string | null) => void;
  onUpdateJoints: (next: JointsData) => void;
  onInitTemplate: (template: RigTemplateId) => void;
  onSaveAndBuildRig: (params: {
    src: string;
    weights: 'auto' | 'heat' | 'unirig' | 'distance';
    armSpread: number;
    lowerArms: boolean;
    smoothRepeats: number;
  }) => void;
  rigTool: RigToolMode;
  onSetRigTool: (tool: RigToolMode) => void;
  newJointName: string;
  onSetNewJointName: (v: string) => void;
  newJointParent: string;
  onSetNewJointParent: (v: string) => void;
  onDeleteJoint: (name: string) => void;
  draftChainPoints: [number, number, number][];
  draftChainMirror: boolean;
  onSetDraftChainMirror: (v: boolean) => void;
  onUndoDraftPoint: () => void;
  onClearDraftPoints: () => void;
  onCommitChain: (chain: Omit<RigChain, 'id' | 'points'>) => void;
  pinBone: string;
  onSetPinBone: (b: string) => void;
  pinRadius: number;
  onSetPinRadius: (r: number) => void;
  heatmapOn: boolean;
  onToggleHeatmap: (on: boolean) => void;
  heatmapBone: string | null;
  onSelectHeatmapBone: (bone: string | null) => void;
  hasColab?: boolean;
  onExtractShapeSkeleton: () => void;
  onQueueJob: (stage: string, assetName: string, params: Record<string, unknown>) => void;
}

const CHAIN_KINDS: { value: ChainKind; label: string; defaultName: string }[] = [
  { value: 'tail', label: 'Tail', defaultName: 'Tail' },
  { value: 'neck', label: 'Snake Neck', defaultName: 'Neck' },
  { value: 'spider', label: 'Spider Leg', defaultName: 'Spider' },
  { value: 'cloth', label: 'Cloth / Skirt', defaultName: 'Skirt' },
  { value: 'tendril', label: 'Roots / Tendril', defaultName: 'Roots' },
  { value: 'tongue', label: 'Tongue', defaultName: 'Tongue' },
  { value: 'hair', label: 'Hair Strand', defaultName: 'Hair' },
  { value: 'limb', label: 'Custom Limb', defaultName: 'Limb' },
];

const TEMPLATES: { id: RigTemplateId; label: string }[] = [
  { id: 'from_model', label: 'From Model' },
  { id: 'r15', label: 'Humanoid R15' },
  { id: 'hopper', label: '1-Leg Hopper' },
  { id: 'floater', label: 'Floater' },
  { id: 'spider', label: 'Spider' },
  { id: 'custom', label: 'Blank Custom' },
];

export const RigStudioPanel: React.FC<RigStudioPanelProps> = ({
  asset,
  stats,
  selectedModel,
  joints,
  selectedJoint,
  onSelectJoint,
  onUpdateJoints,
  onInitTemplate,
  onSaveAndBuildRig,
  rigTool,
  onSetRigTool,
  newJointName,
  onSetNewJointName,
  newJointParent,
  onSetNewJointParent,
  onDeleteJoint,
  draftChainPoints,
  draftChainMirror,
  onSetDraftChainMirror,
  onUndoDraftPoint,
  onClearDraftPoints,
  onCommitChain,
  pinBone,
  onSetPinBone,
  pinRadius,
  onSetPinRadius,
  heatmapOn,
  onToggleHeatmap,
  heatmapBone,
  onSelectHeatmapBone,
  hasColab,
  onExtractShapeSkeleton,
  onQueueJob,
}) => {
  const [chainName, setChainName] = useState('Tail');
  const [chainKind, setChainKind] = useState<ChainKind>('tail');
  const [chainParent, setChainParent] = useState('LowerTorso');
  const [chainRadius, setChainRadius] = useState(1.1);
  const [chainIsolate, setChainIsolate] = useState(true);

  const [showTemplates, setShowTemplates] = useState(!joints);
  const [showBuildOpts, setShowBuildOpts] = useState(false);
  const [weightsMode, setWeightsMode] = useState<'auto' | 'heat' | 'unirig' | 'distance'>('auto');
  const [armSpread, setArmSpread] = useState(20);
  const [lowerArms, setLowerArms] = useState(false);
  const [smoothRepeats, setSmoothRepeats] = useState(2);
  const [showWingHelper, setShowWingHelper] = useState(false);
  const [wingSpan, setWingSpan] = useState('4.5');

  const jointNames = joints?.joints ? Object.keys(joints.joints) : [];
  const liveBoneNames = (stats?.boneNames || []).filter((b) => b !== 'HumanoidRootPart');
  const chains: RigChain[] = joints?.chains || [];
  const rigidZones: RigidZone[] = joints?.rigidZones || [];

  const defaultRigSrc =
    asset.models.find(
      (m) =>
        m.name.startsWith('fitted') ||
        m.name === 'painted.glb' ||
        m.name === 'paint.glb' ||
        m.name === `${asset.id}.glb`,
    )?.relPath ||
    selectedModel ||
    asset.models[0]?.relPath ||
    '';

  const handleRemoveChain = (id: string) => {
    if (!joints) return;
    onUpdateJoints({ ...joints, chains: chains.filter((c) => c.id !== id) });
  };

  const handleChainRadiusChange = (id: string, radius: number) => {
    if (!joints) return;
    onUpdateJoints({ ...joints, chains: chains.map((c) => (c.id === id ? { ...c, radius } : c)) });
  };

  const handleRemoveZone = (id: string) => {
    if (!joints) return;
    onUpdateJoints({ ...joints, rigidZones: rigidZones.filter((z) => z.id !== id) });
  };

  const handleZoneRadiusChange = (id: string, radius: number) => {
    if (!joints) return;
    onUpdateJoints({ ...joints, rigidZones: rigidZones.map((z) => (z.id === id ? { ...z, radius } : z)) });
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {/* ── 1. Always-Accessible Skeleton Template Picker (Humanoids + Non-Humanoids!) ── */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <span style={{ fontSize: 11.5, color: 'var(--label-secondary)' }}>
            {joints ? `${jointNames.length} joints loaded` : 'Choose a skeleton starter:'}
          </span>
          {joints && (
            <button
              className="disclosure-btn"
              style={{ fontSize: 11 }}
              onClick={() => setShowTemplates((v) => !v)}
            >
              {showTemplates ? 'Hide templates' : 'Switch template'}
            </button>
          )}
        </div>

        {(!joints || showTemplates) && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            <div className="row-2">
              <button
                className="mac-btn primary"
                style={{ fontSize: 11, height: 28 }}
                onClick={() => {
                  onExtractShapeSkeleton();
                  setShowTemplates(false);
                }}
                title="3DGenStudio Curve-Skeleton extractor: auto-detects limbs/tails for ANY creature or humanoid locally on Mac (0 Colab units)"
              >
                <Sparkles size={11} /> Auto Skeleton (Mac)
              </button>
              <button
                className="mac-btn"
                style={{ fontSize: 11, height: 28 }}
                disabled={!hasColab || !defaultRigSrc}
                onClick={() => {
                  onQueueJob('colab_unirig', asset.id, { src: defaultRigSrc, gpu: 'L4', autoStop: true });
                  setShowTemplates(false);
                }}
                title="Run UniRig neural skeleton + skin weights on Colab L4 (auto-stops VM)"
              >
                <Cloud size={11} /> Colab UniRig
              </button>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 5 }}>
              {TEMPLATES.map((tpl) => (
                <button
                  key={tpl.id}
                  className="mac-btn"
                  style={{ fontSize: 11, height: 27 }}
                  onClick={() => {
                    onInitTemplate(tpl.id);
                    setShowTemplates(false);
                  }}
                >
                  {tpl.id === 'from_model' && <Wand2 size={11} />} {tpl.label}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {joints && (
        <>
          {/* ── 2. Visual Rigging Mode Segmented Bar ── */}
          <div className="segmented" style={{ width: '100%' }}>
            <button
              className={`segmented-btn ${rigTool === 'joints' ? 'active' : ''}`}
              style={{ flex: 1, justifyContent: 'center', padding: '0 4px', fontSize: 10.5 }}
              onClick={() => onSetRigTool(rigTool === 'joints' ? 'none' : 'joints')}
              title="Click any orb and drag the 3D arrows to move joints"
            >
              <Move size={11} /> Drag
            </button>
            <button
              className={`segmented-btn ${rigTool === 'add_joint' ? 'active' : ''}`}
              style={{ flex: 1, justifyContent: 'center', padding: '0 4px', fontSize: 10.5 }}
              onClick={() => onSetRigTool(rigTool === 'add_joint' ? 'none' : 'add_joint')}
              title="Click directly on the 3D model to place a new custom bone"
            >
              <PlusCircle size={11} /> + Joint
            </button>
            <button
              className={`segmented-btn ${rigTool === 'draw_chain' ? 'active' : ''}`}
              style={{ flex: 1, justifyContent: 'center', padding: '0 4px', fontSize: 10.5 }}
              onClick={() => onSetRigTool(rigTool === 'draw_chain' ? 'none' : 'draw_chain')}
              title="Draw tails, snake necks, spider legs, cloth skirts, tongues"
            >
              <GitBranch size={11} /> + Chain
            </button>
            <button
              className={`segmented-btn ${rigTool === 'pin_zone' ? 'active' : ''}`}
              style={{ flex: 1, justifyContent: 'center', padding: '0 4px', fontSize: 10.5 }}
              onClick={() => onSetRigTool(rigTool === 'pin_zone' ? 'none' : 'pin_zone')}
              title="Lock rigid shells, masks, or hats to one bone"
            >
              <Shield size={11} /> Pin
            </button>
          </div>

          {/* ── Mode: Drag Orbs / Delete Joints ── */}
          {rigTool === 'joints' && (
            <div className="advanced-box">
              <div style={{ fontSize: 11.5, color: '#93c5fd', fontWeight: 500 }}>
                Click any orb in 3D (or pick below) and drag the red/green/blue arrows
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                <select
                  className="field-input"
                  style={{ flex: 1 }}
                  value={selectedJoint || ''}
                  onChange={(e) => onSelectJoint(e.target.value || null)}
                >
                  <option value="">Select joint to drag…</option>
                  {jointNames.map((n) => (
                    <option key={n} value={n}>
                      {n} ({joints.joints[n]?.parent || 'Root'})
                    </option>
                  ))}
                </select>
                <button
                  className="mac-btn danger icon-only"
                  disabled={!selectedJoint || jointNames.length <= 1}
                  onClick={() => selectedJoint && onDeleteJoint(selectedJoint)}
                  title="Delete selected joint (and its child joints)"
                >
                  <Trash2 size={12} />
                </button>
              </div>
              {selectedJoint && joints.joints[selectedJoint] && (
                <div style={{ fontSize: 10.5, color: 'var(--label-tertiary)' }}>
                  Pivot: [{joints.joints[selectedJoint].pivot.map((v) => v.toFixed(2)).join(', ')}] · Parent:{' '}
                  <b>{joints.joints[selectedJoint].parent}</b>
                </div>
              )}
            </div>
          )}

          {/* ── Mode: + Add Custom Joint (click directly on mesh!) ── */}
          {rigTool === 'add_joint' && (
            <div className="advanced-box">
              <div style={{ fontSize: 11.5, color: '#86efac', fontWeight: 500 }}>
                Click anywhere on the 3D model to add a bone
              </div>
              <div className="row-2">
                <div className="field-group">
                  <label>New bone name</label>
                  <input
                    className="field-input"
                    value={newJointName}
                    onChange={(e) => onSetNewJointName(e.target.value)}
                    placeholder="e.g. LegUpper, Jaw, WingL"
                  />
                </div>
                <div className="field-group">
                  <label>Parent bone</label>
                  <select
                    className="field-input"
                    value={newJointParent}
                    onChange={(e) => onSetNewJointParent(e.target.value)}
                  >
                    <option value="HumanoidRootPart">HumanoidRootPart</option>
                    {jointNames.map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            </div>
          )}

          {/* ── Mode: Draw Custom Moveable Chain ── */}
          {rigTool === 'draw_chain' && (
            <div className="advanced-box">
              <div style={{ fontSize: 11.5, color: '#67e8f9', fontWeight: 500 }}>
                Click points along the 3D model (root → tip)
              </div>
              <div className="row-2">
                <div className="field-group">
                  <label>Type</label>
                  <select
                    className="field-input"
                    value={chainKind}
                    onChange={(e) => {
                      const k = e.target.value as ChainKind;
                      setChainKind(k);
                      const def = CHAIN_KINDS.find((c) => c.value === k);
                      if (def) setChainName(def.defaultName);
                    }}
                  >
                    {CHAIN_KINDS.map((k) => (
                      <option key={k.value} value={k.value}>
                        {k.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field-group">
                  <label>Bone prefix</label>
                  <input className="field-input" value={chainName} onChange={(e) => setChainName(e.target.value)} />
                </div>
              </div>
              <div className="row-2">
                <div className="field-group">
                  <label>Attach to parent</label>
                  <select className="field-input" value={chainParent} onChange={(e) => setChainParent(e.target.value)}>
                    {(jointNames.length > 0 ? jointNames : ['LowerTorso', 'UpperTorso', 'Body']).map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field-group">
                  <label>Radius ({chainRadius.toFixed(1)})</label>
                  <input
                    type="range"
                    min={0.3}
                    max={2.6}
                    step={0.1}
                    value={chainRadius}
                    onChange={(e) => setChainRadius(Number(e.target.value))}
                  />
                </div>
              </div>
              <div className="row-2">
                <label className="toggle-line" style={{ fontSize: 11.5 }}>
                  <span>Isolate weights</span>
                  <input type="checkbox" checked={chainIsolate} onChange={(e) => setChainIsolate(e.target.checked)} />
                </label>
                <label className="toggle-line" style={{ fontSize: 11.5 }}>
                  <span>Mirror L/R</span>
                  <input
                    type="checkbox"
                    checked={draftChainMirror}
                    onChange={(e) => onSetDraftChainMirror(e.target.checked)}
                  />
                </label>
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                <button
                  className="mac-btn primary"
                  style={{ flex: 1 }}
                  disabled={draftChainPoints.length < 2}
                  onClick={() =>
                    onCommitChain({
                      name: chainName.trim() || 'Chain',
                      parent: chainParent,
                      kind: chainKind,
                      radius: chainRadius,
                      isolate: chainIsolate,
                      mirrorLR: draftChainMirror,
                    })
                  }
                >
                  <Plus size={12} /> Finish ({draftChainPoints.length} pts)
                </button>
                <button
                  className="mac-btn icon-only"
                  disabled={draftChainPoints.length === 0}
                  onClick={onUndoDraftPoint}
                  title="Undo last point"
                >
                  <Undo2 size={12} />
                </button>
                <button
                  className="mac-btn danger icon-only"
                  disabled={draftChainPoints.length === 0}
                  onClick={onClearDraftPoints}
                  title="Clear points"
                >
                  <Trash2 size={12} />
                </button>
              </div>
            </div>
          )}

          {/* ── Mode: Pin Rigid Zone ── */}
          {rigTool === 'pin_zone' && (
            <div className="advanced-box">
              <div style={{ fontSize: 11.5, color: '#ff8a80', fontWeight: 500 }}>
                Click on a shell, mask, or hat to lock it to one bone
              </div>
              <div className="row-2">
                <div className="field-group">
                  <label>Lock to bone</label>
                  <select className="field-input" value={pinBone} onChange={(e) => onSetPinBone(e.target.value)}>
                    {(jointNames.length > 0 ? jointNames : ['UpperTorso', 'Head', 'Body']).map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field-group">
                  <label>Radius ({pinRadius.toFixed(1)})</label>
                  <input
                    type="range"
                    min={0.4}
                    max={3.5}
                    step={0.1}
                    value={pinRadius}
                    onChange={(e) => onSetPinRadius(Number(e.target.value))}
                  />
                </div>
              </div>
            </div>
          )}

          {/* ── Summary of Marked Chains & Rigid Zones ── */}
          {(chains.length > 0 || rigidZones.length > 0) && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
              {chains.map((ch) => (
                <div
                  key={ch.id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 6,
                    padding: '5px 8px',
                    borderRadius: 8,
                    background: 'rgba(255,255,255,0.04)',
                    fontSize: 11.5,
                  }}
                >
                  <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    <b>{ch.name}</b> · {ch.points.length - 1} bones{ch.mirrorLR ? ' ×2' : ''}
                  </span>
                  <input
                    type="range"
                    min={0.3}
                    max={2.6}
                    step={0.1}
                    value={ch.radius}
                    onChange={(e) => handleChainRadiusChange(ch.id, Number(e.target.value))}
                    style={{ width: 58 }}
                    title={`Radius ${ch.radius}`}
                  />
                  <button
                    className="mac-btn ghost icon-only"
                    style={{ width: 22, height: 22 }}
                    onClick={() => handleRemoveChain(ch.id)}
                  >
                    <Trash2 size={11} />
                  </button>
                </div>
              ))}
              {rigidZones.map((rz) => (
                <div
                  key={rz.id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 6,
                    padding: '5px 8px',
                    borderRadius: 8,
                    background: 'rgba(255,69,58,0.09)',
                    fontSize: 11.5,
                  }}
                >
                  <Shield size={11} color="#ff6961" />
                  <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    Pin → <b>{rz.bone}</b>
                  </span>
                  <input
                    type="range"
                    min={0.4}
                    max={3.5}
                    step={0.1}
                    value={rz.radius}
                    onChange={(e) => handleZoneRadiusChange(rz.id, Number(e.target.value))}
                    style={{ width: 58 }}
                    title={`Radius ${rz.radius}`}
                  />
                  <button
                    className="mac-btn ghost icon-only"
                    style={{ width: 22, height: 22 }}
                    onClick={() => handleRemoveZone(rz.id)}
                  >
                    <Trash2 size={11} />
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* ── 3. Compile Rig into Blender (Zero Blender UI!) ── */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <button
              className="mac-btn primary"
              style={{ width: '100%' }}
              disabled={!defaultRigSrc}
              onClick={() =>
                onSaveAndBuildRig({
                  src: defaultRigSrc,
                  weights: weightsMode,
                  armSpread,
                  lowerArms,
                  smoothRepeats,
                })
              }
            >
              <Wand2 size={12} /> Build Rig in Blender
            </button>

            <button className="disclosure-btn" onClick={() => setShowBuildOpts((v) => !v)}>
              <SlidersHorizontal size={11} /> {showBuildOpts ? 'Hide rig options' : 'Weight & smoothing options'}
            </button>

            {showBuildOpts && (
              <div className="advanced-box">
                <div className="field-group">
                  <label>Skinning method</label>
                  <select
                    className="field-input"
                    value={weightsMode}
                    onChange={(e) => setWeightsMode(e.target.value as 'auto' | 'heat' | 'unirig' | 'distance')}
                  >
                    <option value="auto">Auto (UniRig if present, else Bone Heat)</option>
                    <option value="heat">Blender Bone Heat (cleanest default)</option>
                    <option value="distance">Smooth Distance (best for custom creatures)</option>
                    <option value="unirig">UniRig ML Weights</option>
                  </select>
                </div>
                <div className="row-2">
                  <div className="field-group">
                    <label>Arm spread ({armSpread}°)</label>
                    <input
                      type="range"
                      min={0}
                      max={40}
                      step={5}
                      value={armSpread}
                      onChange={(e) => setArmSpread(Number(e.target.value))}
                    />
                  </div>
                  <div className="field-group">
                    <label>Smooth ({smoothRepeats}×)</label>
                    <input
                      type="range"
                      min={0}
                      max={6}
                      step={1}
                      value={smoothRepeats}
                      onChange={(e) => setSmoothRepeats(Number(e.target.value))}
                    />
                  </div>
                </div>
                <label className="toggle-line" style={{ fontSize: 11.5 }}>
                  <span>Lower arms to A-pose</span>
                  <input type="checkbox" checked={lowerArms} onChange={(e) => setLowerArms(e.target.checked)} />
                </label>
              </div>
            )}
          </div>
        </>
      )}

      {/* ── 4. Live Skin Weight Heatmap Inspector ── */}
      {stats?.hasSkeleton && (
        <div style={{ borderTop: '1px solid var(--separator)', paddingTop: 10, display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span style={{ fontSize: 11.5, fontWeight: 600, display: 'flex', alignItems: 'center', gap: 5 }}>
              <Flame size={12} color="#ff9f0a" /> Weight Heatmap
            </span>
            <input type="checkbox" checked={heatmapOn} onChange={(e) => onToggleHeatmap(e.target.checked)} />
          </div>
          {heatmapOn && (
            <select
              className="field-input"
              value={heatmapBone || ''}
              onChange={(e) => onSelectHeatmapBone(e.target.value || null)}
            >
              <option value="">All bones coverage (green = OK)</option>
              {liveBoneNames.map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>
          )}
        </div>
      )}

      {/* Wings helper disclosure */}
      <button className="disclosure-btn" onClick={() => setShowWingHelper((v) => !v)}>
        <SlidersHorizontal size={11} /> {showWingHelper ? 'Hide wing helper' : 'Wing pair mirror helper'}
      </button>
      {showWingHelper && (
        <div className="advanced-box">
          <div className="field-group">
            <label>Wingspan (studs)</label>
            <input className="field-input" type="number" step="0.5" value={wingSpan} onChange={(e) => setWingSpan(e.target.value)} />
          </div>
          <button
            className="mac-btn"
            style={{ width: '100%' }}
            disabled={!selectedModel}
            onClick={() => selectedModel && onQueueJob('wings', asset.id, { src: selectedModel, span: Number(wingSpan) || 4.5 })}
          >
            Mirror Wing Pair
          </button>
        </div>
      )}
    </div>
  );
};
