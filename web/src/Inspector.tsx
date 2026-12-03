import React, { useEffect, useRef, useState } from 'react';
import {
  Check,
  ChevronDown,
  ChevronRight,
  Cloud,
  SlidersHorizontal,
  Trash2,
  Upload,
} from 'lucide-react';
import { RigStudioPanel } from './RigStudioPanel';
import { AnimateStudioPanel } from './AnimateStudioPanel';
import { MeshToolsPanel } from './MeshToolsPanel';
import type {
  AnimLibraryEntry,
  AnimationsInventory,
  AssetDetail,
  AuditReport,
  EnvInfo,
  InspectorTab,
  JointsData,
  LiveAnimPreset,
  MeshStats,
  PlayableR15Clip,
  RigChain,
  RigKeyframe,
  RigTemplateId,
  RigToolMode,
} from './types';

interface InspectorProps {
  mode: 'desktop' | 'mcp';
  env: EnvInfo | null;
  asset: AssetDetail | null;
  animations: AnimationsInventory;
  selectedModel: string | null;
  onSelectModel: (relPath: string) => void;
  onLoadMixamoClip: (relPath: string) => void;
  stats: MeshStats | null;
  activeTab: InspectorTab;
  onTabChange: (tab: InspectorTab) => void;
  imageCache: Record<string, string>;
  onRequestImage: (relPath: string) => void;
  onOpenLightbox: (title: string, dataUrl: string) => void;
  onQueueJob: (stage: string, assetName: string, params: Record<string, unknown>) => void;
  onStageImport: (relPath: string) => void;
  onClearImport: () => void;
  onUploadRef?: (assetName: string, file: File) => void;
  onToggleBones: (show: boolean) => void;
  onSendAgentPrompt: (prompt: string) => void;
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
  selectedPoseBone: string | null;
  onSelectPoseBone: (bone: string | null) => void;
  customKeyframes: RigKeyframe[];
  onAddKeyframe: () => void;
  onDeleteKeyframe: (id: string) => void;
  onResetPose: () => void;
  onExportCustomAnim: (clipName: string, priority: string) => void;
  auditReport: AuditReport | null;
  auditing: boolean;
  onRunAudit: (preset: string) => void;
  onExtractShapeSkeleton: () => void;
}

type StepKey = 'concept' | 'mesh' | 'meshtools' | 'optimize' | 'rig' | 'animate' | 'export';

const TAB_TO_STEP: Record<InspectorTab, StepKey> = {
  inspect: 'meshtools',
  image: 'concept',
  generate: 'mesh',
  meshtools: 'meshtools',
  fit: 'optimize',
  rig: 'rig',
  anim: 'animate',
  studio: 'export',
};

export const Inspector: React.FC<InspectorProps> = ({
  mode,
  env,
  asset,
  animations,
  selectedModel,
  onSelectModel,
  onLoadMixamoClip,
  stats,
  activeTab,
  onTabChange,
  imageCache,
  onRequestImage,
  onOpenLightbox,
  onQueueJob,
  onStageImport,
  onClearImport,
  onUploadRef,
  onSendAgentPrompt,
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
  selectedPoseBone,
  onSelectPoseBone,
  customKeyframes,
  onAddKeyframe,
  onDeleteKeyframe,
  onResetPose,
  onExportCustomAnim,
  auditReport,
  auditing,
  onRunAudit,
  onExtractShapeSkeleton,
}) => {
  const [openStep, setOpenStep] = useState<StepKey | null>('meshtools');
  const [showAdvOptimize, setShowAdvOptimize] = useState(false);
  const [showMoreTools, setShowMoreTools] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Guided controls (sensible Roblox defaults)
  const [paintHq, setPaintHq] = useState(false);
  const [fitSrc, setFitSrc] = useState('');
  const [fitHeight, setFitHeight] = useState('9');
  const [fitTris, setFitTris] = useState('19000');
  const [fitTexSize, setFitTexSize] = useState('1024');
  const [fitBake, setFitBake] = useState(true);
  const [fitProtectJoints, setFitProtectJoints] = useState(true);

  useEffect(() => {
    const mapped = TAB_TO_STEP[activeTab];
    if (mapped) setOpenStep(mapped);
  }, [activeTab]);

  useEffect(() => {
    if (!asset) return;
    const fitCand =
      asset.models.find((m) => m.name === 'paint.obj' || m.name === 'paint.glb' || m.name === 'shape.glb')
        ?.relPath || asset.models[0]?.relPath || '';
    setFitSrc(fitCand);

    asset.images.slice(0, 6).forEach((img) => {
      const key = `${asset.id}/${img.relPath}`;
      if (!imageCache[key]) onRequestImage(img.relPath);
    });
  }, [asset?.id]);

  if (!asset) {
    return (
      <div className="studio-scroll">
        <div style={{ padding: 24, textAlign: 'center', color: 'var(--label-secondary)' }}>
          Select an asset on the left to inspect or run pipeline steps.
        </div>
      </div>
    );
  }

  const hasImage = asset.images.length > 0;
  const hasMesh = asset.models.length > 0;
  const isOptimized = stats ? stats.triangles <= 20000 : asset.models.some((m) => m.name.startsWith('fitted'));
  const isRigged =
    Boolean(stats?.hasSkeleton) ||
    asset.models.some((m) => m.name.toLowerCase().includes('skinned') || m.name.toLowerCase().includes('rigged')) ||
    Boolean(asset.joints);
  const isStaged = asset.importFiles.length > 0;

  const toggle = (k: StepKey) => {
    setOpenStep((cur) => (cur === k ? null : k));
    const rev: Record<StepKey, InspectorTab> = {
      concept: 'image',
      mesh: 'generate',
      meshtools: 'meshtools',
      optimize: 'fit',
      rig: 'rig',
      animate: 'anim',
      export: 'studio',
    };
    onTabChange(rev[k]);
  };

  return (
    <div className="studio-scroll">
      {/* ── Step 1: Concept Art ── */}
      <div className={`step-card ${openStep === 'concept' ? 'open' : ''}`}>
        <button className="step-header" onClick={() => toggle('concept')}>
          <div className="step-header-left">
            <span className={`step-num ${hasImage ? 'done' : ''}`}>{hasImage ? <Check size={12} /> : '1'}</span>
            <div>
              <div className="step-title">Concept</div>
              <div className="step-hint">{hasImage ? `${asset.images.length} images` : 'Add or clean reference art'}</div>
            </div>
          </div>
          {openStep === 'concept' ? <ChevronDown size={14} color="rgba(255,255,255,0.4)" /> : <ChevronRight size={14} color="rgba(255,255,255,0.4)" />}
        </button>

        {openStep === 'concept' && (
          <div className="step-body">
            {asset.images.length > 0 && (
              <div className="thumb-strip">
                {asset.images.slice(0, 6).map((img) => {
                  const url = imageCache[`${asset.id}/${img.relPath}`];
                  return (
                    <button
                      key={img.relPath}
                      className="thumb-tile"
                      onClick={() => (url ? onOpenLightbox(img.relPath, url) : onRequestImage(img.relPath))}
                      title={img.relPath}
                    >
                      {url ? (
                        <img src={url} alt={img.name} />
                      ) : (
                        <div style={{ height: 64, display: 'grid', placeItems: 'center', fontSize: 10, color: 'var(--label-tertiary)' }}>
                          {img.name}
                        </div>
                      )}
                    </button>
                  );
                })}
              </div>
            )}

            <div className="row-2">
              <button className="mac-btn" onClick={() => onQueueJob('apose', asset.id, {})}>
                Make A-Pose
              </button>
              <button className="mac-btn" onClick={() => onQueueJob('cutout', asset.id, { model: 'isnet-general-use' })}>
                Remove BG
              </button>
            </div>

            {mode === 'desktop' && onUploadRef && (
              <>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  style={{ display: 'none' }}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) onUploadRef(asset.id, f);
                    e.target.value = '';
                  }}
                />
                <div
                  className="drop-area"
                  onClick={() => fileInputRef.current?.click()}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault();
                    const f = e.dataTransfer.files?.[0];
                    if (f) onUploadRef(asset.id, f);
                  }}
                >
                  Drop a new image here or click to replace reference
                </div>
              </>
            )}
          </div>
        )}
      </div>

      {/* ── Step 2: 3D Model & Paint ── */}
      <div className={`step-card ${openStep === 'mesh' ? 'open' : ''}`}>
        <button className="step-header" onClick={() => toggle('mesh')}>
          <div className="step-header-left">
            <span className={`step-num ${hasMesh ? 'done' : ''}`}>{hasMesh ? <Check size={12} /> : '2'}</span>
            <div>
              <div className="step-title">3D Model &amp; Texture</div>
              <div className="step-hint">{selectedModel ? selectedModel.split('/').pop() : 'Sculpt & paint in 3D'}</div>
            </div>
          </div>
          {openStep === 'mesh' ? <ChevronDown size={14} color="rgba(255,255,255,0.4)" /> : <ChevronRight size={14} color="rgba(255,255,255,0.4)" />}
        </button>

        {openStep === 'mesh' && (
          <div className="step-body">
            {asset.models.length > 0 && (
              <div className="field-group">
                <label>Version in viewport</label>
                <select className="field-input" value={selectedModel || ''} onChange={(e) => onSelectModel(e.target.value)}>
                  {asset.models.map((m) => (
                    <option key={m.relPath} value={m.relPath}>
                      {m.relPath} ({(m.sizeBytes / (1024 * 1024)).toFixed(1)} MB)
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="row-2">
              <button className="mac-btn" onClick={() => onQueueJob('shape', asset.id, { steps: 8, octree: 384 })}>
                Sculpt (Mac)
              </button>
              <button className="mac-btn" onClick={() => onQueueJob('paint', asset.id, { hq: paintHq, tex: 2048 })}>
                Paint (Mac)
              </button>
            </div>

            {env?.hasColab && (
              <button
                className="mac-btn primary"
                style={{ width: '100%' }}
                onClick={() =>
                  onQueueJob('colab_hy21', asset.id, {
                    gpu: 'L4',
                    shape: true,
                    paint: true,
                    hq: paintHq,
                    faces: 19000,
                    autoStop: true,
                  })
                }
              >
                <Cloud size={12} /> Colab L4 Hunyuan3D 2.1 ({paintHq ? 'HQ 9-View' : 'Fast 6-View'})
              </button>
            )}

            <label className="toggle-line">
              <span>High-res paint (Colab 768px/9v · Mac 27 GB)</span>
              <input type="checkbox" checked={paintHq} onChange={(e) => setPaintHq(e.target.checked)} />
            </label>
          </div>
        )}
      </div>

      {/* ── Step 3: Mesh Tools & Game-Ready Audit (3DGenStudio Local Engine) ── */}
      <div className={`step-card ${openStep === 'meshtools' ? 'open' : ''}`}>
        <button className="step-header" onClick={() => toggle('meshtools')}>
          <div className="step-header-left">
            <span className={`step-num ${auditReport && auditReport.summary.fail === 0 ? 'done' : ''}`}>
              {auditReport && auditReport.summary.fail === 0 ? <Check size={12} /> : '3'}
            </span>
            <div>
              <div className="step-title">Mesh Tools &amp; Game-Ready</div>
              <div className="step-hint">
                {auditReport
                  ? `${auditReport.summary.pass} pass · ${auditReport.summary.warn} warn · ${auditReport.summary.fail} fail`
                  : 'Repair, Retopo, Auto UV, Bake, Collider'}
              </div>
            </div>
          </div>
          {openStep === 'meshtools' ? <ChevronDown size={14} color="rgba(255,255,255,0.4)" /> : <ChevronRight size={14} color="rgba(255,255,255,0.4)" />}
        </button>

        {openStep === 'meshtools' && (
          <div className="step-body">
            <MeshToolsPanel
              asset={asset}
              selectedModel={selectedModel}
              auditReport={auditReport}
              auditing={auditing}
              onRunAudit={onRunAudit}
              onQueueJob={onQueueJob}
            />
          </div>
        )}
      </div>

      {/* ── Step 4: Optimize & Fit for Roblox ── */}
      <div className={`step-card ${openStep === 'optimize' ? 'open' : ''}`}>
        <button className="step-header" onClick={() => toggle('optimize')}>
          <div className="step-header-left">
            <span className={`step-num ${isOptimized ? 'done' : ''}`}>{isOptimized ? <Check size={12} /> : '4'}</span>
            <div>
              <div className="step-title">Optimize for Roblox</div>
              <div className="step-hint">
                {stats ? `${(stats.triangles / 1000).toFixed(1)}k tris · ${stats.size[1]} studs` : 'Scale & cap under 20k tris'}
              </div>
            </div>
          </div>
          {openStep === 'optimize' ? <ChevronDown size={14} color="rgba(255,255,255,0.4)" /> : <ChevronRight size={14} color="rgba(255,255,255,0.4)" />}
        </button>

        {openStep === 'optimize' && (
          <div className="step-body">
            <div className="field-group">
              <label>Target height (Roblox studs)</label>
              <input className="field-input" type="number" step="0.5" value={fitHeight} onChange={(e) => setFitHeight(e.target.value)} />
            </div>

            <button
              className="mac-btn primary"
              style={{ width: '100%' }}
              disabled={!fitSrc}
              onClick={() =>
                onQueueJob('fit', asset.id, {
                  src: fitSrc,
                  tris: Math.min(Number(fitTris) || 19000, 20000),
                  height: Number(fitHeight) || 9,
                  texsize: Number(fitTexSize) || 1024,
                  bakeNormals: fitBake,
                  protectJoints: fitProtectJoints,
                })
              }
            >
              Optimize Mesh
            </button>

            <button className="disclosure-btn" onClick={() => setShowAdvOptimize((v) => !v)}>
              <SlidersHorizontal size={11} /> {showAdvOptimize ? 'Hide advanced' : 'Advanced options'}
            </button>

            {showAdvOptimize && (
              <div className="advanced-box">
                <div className="field-group">
                  <label>Source file</label>
                  <select className="field-input" value={fitSrc} onChange={(e) => setFitSrc(e.target.value)}>
                    {asset.models.map((m) => (
                      <option key={m.relPath} value={m.relPath}>{m.relPath}</option>
                    ))}
                  </select>
                </div>
                <div className="row-2">
                  <div className="field-group">
                    <label>Max triangles</label>
                    <input className="field-input" type="number" max={20000} step={500} value={fitTris} onChange={(e) => setFitTris(e.target.value)} />
                  </div>
                  <div className="field-group">
                    <label>Texture cap</label>
                    <select className="field-input" value={fitTexSize} onChange={(e) => setFitTexSize(e.target.value)}>
                      <option value="1024">1024 px</option>
                      <option value="512">512 px</option>
                    </select>
                  </div>
                </div>
                <label className="toggle-line">
                  <span>Bake normals from high-poly</span>
                  <input type="checkbox" checked={fitBake} onChange={(e) => setFitBake(e.target.checked)} />
                </label>
                <label className="toggle-line">
                  <span>Protect limb joints during decimation</span>
                  <input type="checkbox" checked={fitProtectJoints} onChange={(e) => setFitProtectJoints(e.target.checked)} />
                </label>
              </div>
            )}
          </div>
        )}
      </div>

      {/* ── Step 5: Visual Rig Studio ── */}
      <div className={`step-card ${openStep === 'rig' ? 'open' : ''}`}>
        <button className="step-header" onClick={() => toggle('rig')}>
          <div className="step-header-left">
            <span className={`step-num ${isRigged ? 'done' : ''}`}>{isRigged ? <Check size={12} /> : '5'}</span>
            <div>
              <div className="step-title">Rig Studio</div>
              <div className="step-hint">
                {joints
                  ? `${Object.keys(joints.joints || {}).length} joints · drag orbs, add bones & chains`
                  : stats?.hasSkeleton
                    ? `${stats.boneCount} live bones · click to edit`
                    : 'Auto Skeleton, Colab UniRig & Templates'}
              </div>
            </div>
          </div>
          {openStep === 'rig' ? <ChevronDown size={14} color="rgba(255,255,255,0.4)" /> : <ChevronRight size={14} color="rgba(255,255,255,0.4)" />}
        </button>

        {openStep === 'rig' && (
          <div className="step-body">
            <RigStudioPanel
              asset={asset}
              stats={stats}
              selectedModel={selectedModel}
              joints={joints}
              selectedJoint={selectedJoint}
              onSelectJoint={onSelectJoint}
              onUpdateJoints={onUpdateJoints}
              onInitTemplate={onInitTemplate}
              onSaveAndBuildRig={onSaveAndBuildRig}
              rigTool={rigTool}
              onSetRigTool={onSetRigTool}
              newJointName={newJointName}
              onSetNewJointName={onSetNewJointName}
              newJointParent={newJointParent}
              onSetNewJointParent={onSetNewJointParent}
              onDeleteJoint={onDeleteJoint}
              draftChainPoints={draftChainPoints}
              draftChainMirror={draftChainMirror}
              onSetDraftChainMirror={onSetDraftChainMirror}
              onUndoDraftPoint={onUndoDraftPoint}
              onClearDraftPoints={onClearDraftPoints}
              onCommitChain={onCommitChain}
              pinBone={pinBone}
              onSetPinBone={onSetPinBone}
              pinRadius={pinRadius}
              onSetPinRadius={onSetPinRadius}
              heatmapOn={heatmapOn}
              onToggleHeatmap={onToggleHeatmap}
              heatmapBone={heatmapBone}
              onSelectHeatmapBone={onSelectHeatmapBone}
              hasColab={env?.hasColab}
              onExtractShapeSkeleton={onExtractShapeSkeleton}
              onQueueJob={onQueueJob}
            />
          </div>
        )}
      </div>

      {/* ── Step 6: Animate & Mixamo Library ── */}
      <div className={`step-card ${openStep === 'animate' ? 'open' : ''}`}>
        <button className="step-header" onClick={() => toggle('animate')}>
          <div className="step-header-left">
            <span className={`step-num ${liveAnimPreset !== 'rest' ? 'done' : ''}`}>
              {liveAnimPreset !== 'rest' ? <Check size={12} /> : '6'}
            </span>
            <div>
              <div className="step-title">Animate &amp; Mixamo Library</div>
              <div className="step-hint">
                {activeLibraryClip && liveAnimPreset === 'library'
                  ? `Playing: ${activeLibraryClip.name.replace(/_/g, ' ')}`
                  : stats?.hasSkeleton
                    ? `2,446 Mixamo clips + creature motions`
                    : 'Load a rigged model to animate'}
              </div>
            </div>
          </div>
          {openStep === 'animate' ? <ChevronDown size={14} color="rgba(255,255,255,0.4)" /> : <ChevronRight size={14} color="rgba(255,255,255,0.4)" />}
        </button>

        {openStep === 'animate' && (
          <div className="step-body">
            <AnimateStudioPanel
              asset={asset}
              stats={stats}
              selectedModel={selectedModel}
              onSelectModel={onSelectModel}
              liveAnimPreset={liveAnimPreset}
              onSetLiveAnimPreset={onSetLiveAnimPreset}
              secondaryMotion={secondaryMotion}
              onSetSecondaryMotion={onSetSecondaryMotion}
              activeLibraryClip={activeLibraryClip}
              loadingClipId={loadingClipId}
              armOffsetDeg={armOffsetDeg}
              onSetArmOffsetDeg={onSetArmOffsetDeg}
              onSearchLibrary={onSearchLibrary}
              onPlayLibraryClip={onPlayLibraryClip}
              onExportLibraryClip={onExportLibraryClip}
              rigTool={rigTool}
              onSetRigTool={onSetRigTool}
              selectedPoseBone={selectedPoseBone}
              onSelectPoseBone={onSelectPoseBone}
              customKeyframes={customKeyframes}
              onAddKeyframe={onAddKeyframe}
              onDeleteKeyframe={onDeleteKeyframe}
              onResetPose={onResetPose}
              onExportCustomAnim={onExportCustomAnim}
            />
          </div>
        )}
      </div>

      {/* ── Step 7: Send to Roblox ── */}
      <div className={`step-card ${openStep === 'export' ? 'open' : ''}`}>
        <button className="step-header" onClick={() => toggle('export')}>
          <div className="step-header-left">
            <span className={`step-num ${isStaged ? 'done' : ''}`}>{isStaged ? <Check size={12} /> : '7'}</span>
            <div>
              <div className="step-title">Send to Roblox Studio</div>
              <div className="step-hint">
                {isStaged ? `${asset.importFiles.length} staged for upload` : 'Check safety & upload'}
              </div>
            </div>
          </div>
          {openStep === 'export' ? <ChevronDown size={14} color="rgba(255,255,255,0.4)" /> : <ChevronRight size={14} color="rgba(255,255,255,0.4)" />}
        </button>

        {openStep === 'export' && (
          <div className="step-body">
            <button
              className="mac-btn primary"
              style={{ width: '100%' }}
              disabled={!selectedModel}
              onClick={() => {
                if (!selectedModel) return;
                onStageImport(selectedModel);
                onSendAgentPrompt(
                  `I staged "${selectedModel}" from "${asset.id}" into assets/import/. First run inspect_mesh_gameready and check Front/Back views for Roblox safety, then guide or upload it into Roblox Studio and verify PivotOffset.`,
                );
              }}
            >
              <Upload size={13} /> Upload to Roblox Studio
            </button>

            <div className="row-2">
              <button className="mac-btn" disabled={!selectedModel} onClick={() => selectedModel && onStageImport(selectedModel)}>
                Stage Only
              </button>
              <button className="mac-btn danger" disabled={asset.importFiles.length === 0} onClick={onClearImport}>
                <Trash2 size={12} /> Clear ({asset.importFiles.length})
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Quiet disclosure for secondary project utilities (icons, brand, Blender props) */}
      <div style={{ padding: '4px 4px 12px' }}>
        <button className="disclosure-btn" onClick={() => setShowMoreTools((v) => !v)}>
          <SlidersHorizontal size={11} /> {showMoreTools ? 'Hide project utilities' : 'Project utilities (icons & props)'}
        </button>
        {showMoreTools && (
          <div className="advanced-box" style={{ marginTop: 8 }}>
            <button className="mac-btn" onClick={() => onQueueJob('compose_icons', 'art', {})}>
              Build HUD &amp; Store Icons
            </button>
            <button className="mac-btn" onClick={() => onQueueJob('wings_icons', 'wings', {})}>
              Render Wings Icons
            </button>
            <button className="mac-btn" onClick={() => onQueueJob('brand_art', 'brand', {})}>
              Generate Brand Artwork
            </button>
            <button className="mac-btn" onClick={() => onQueueJob('blender_props', '__props__', { script: 'props.py' })}>
              Rebuild Blender Props
            </button>
          </div>
        )}
      </div>
    </div>
  );
};
