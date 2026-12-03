import React, { useState } from 'react';
import {
  AlertTriangle,
  Box,
  CheckCircle2,
  FileOutput,
  Grid,
  Layers,
  Loader2,
  ShieldCheck,
  Sparkles,
  Wrench,
  XCircle,
} from 'lucide-react';
import type { AssetDetail, AuditReport } from './types';

interface MeshToolsPanelProps {
  asset: AssetDetail;
  selectedModel: string | null;
  auditReport: AuditReport | null;
  auditing: boolean;
  onRunAudit: (preset: string) => void;
  onQueueJob: (stage: string, assetName: string, params: Record<string, unknown>) => void;
}

export const MeshToolsPanel: React.FC<MeshToolsPanelProps> = ({
  asset,
  selectedModel,
  auditReport,
  auditing,
  onRunAudit,
  onQueueJob,
}) => {
  const [preset, setPreset] = useState<'roblox' | 'roblox_prop' | 'general'>('roblox');
  const [retopoFaces, setRetopoFaces] = useState('12000');
  const [retopoWatertight, setRetopoWatertight] = useState(true);
  const [retopoChainBake, setRetopoChainBake] = useState(true);
  const [retopoMirror, setRetopoMirror] = useState<'off' | 'auto' | 'x'>('off');
  const [uvSmartSeg, setUvSmartSeg] = useState(false);
  const [flattenLight, setFlattenLight] = useState<'studio' | 'soft'>('studio');
  const [collisionHulls, setCollisionHulls] = useState('12');

  const src = selectedModel || asset.models[0]?.relPath || '';

  const triggerFix = (fix: string) => {
    if (!src) return;
    if (fix === 'repair') {
      onQueueJob('mesh_repair', asset.id, { src, preserveUv: true, closeHoles: true });
    } else if (fix === 'autoretopo') {
      onQueueJob('mesh_retopo', asset.id, {
        src,
        targetFaces: Number(retopoFaces) || 12000,
        watertight: true,
        chainUvBake: true,
      });
    } else if (fix === 'autouv') {
      onQueueJob('mesh_autouv', asset.id, { src, resolution: 1024, useSegmentation: uvSmartSeg });
    } else if (fix === 'optimize' || fix === 'fit' || fix === 'ground_pivot' || fix === 'centre_pivot') {
      onQueueJob('fit', asset.id, { src, tris: 19000, height: 9, texsize: 1024, bakeNormals: true });
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {/* ── Game-Ready Roblox Audit (from 3DGenStudio inspect.py) ── */}
      <div className="advanced-box">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
          <span style={{ fontSize: 12, fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            <ShieldCheck size={13} color="#30d158" /> Game-Ready Audit
          </span>
          <select
            className="field-input"
            style={{ width: 118, height: 24, fontSize: 11, padding: '0 6px' }}
            value={preset}
            onChange={(e) => setPreset(e.target.value as 'roblox' | 'roblox_prop' | 'general')}
          >
            <option value="roblox">Roblox (20k)</option>
            <option value="roblox_prop">Roblox Prop (10k)</option>
            <option value="general">General (50k)</option>
          </select>
        </div>

        <button
          className="mac-btn primary"
          style={{ width: '100%' }}
          disabled={!src || auditing}
          onClick={() => onRunAudit(preset)}
        >
          {auditing ? <Loader2 size={12} className="spin" /> : <ShieldCheck size={12} />}
          {auditing ? 'Auditing mesh…' : 'Run Game-Ready Check'}
        </button>

        {auditReport && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 4 }}>
            <div style={{ display: 'flex', gap: 6, fontSize: 11, fontFamily: 'var(--font-mono)' }}>
              <span style={{ color: '#30d158' }}>✓ {auditReport.summary.pass} pass</span>
              <span style={{ color: '#ff9f0a' }}>⚠ {auditReport.summary.warn} warn</span>
              <span style={{ color: '#ff453a' }}>✕ {auditReport.summary.fail} fail</span>
            </div>
            <div style={{ maxHeight: 195, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 4 }}>
              {auditReport.checks
                .filter((c) => c.status !== 'info')
                .sort((a, b) => {
                  const ord = { fail: 0, warn: 1, pass: 2, info: 3 };
                  return ord[a.status] - ord[b.status];
                })
                .map((chk) => (
                  <div
                    key={chk.id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 6,
                      padding: '4px 7px',
                      borderRadius: 7,
                      background:
                        chk.status === 'fail'
                          ? 'rgba(255,69,58,0.1)'
                          : chk.status === 'warn'
                            ? 'rgba(255,159,10,0.09)'
                            : 'rgba(255,255,255,0.03)',
                      fontSize: 11,
                    }}
                    title={chk.detail || chk.label}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                      {chk.status === 'pass' && <CheckCircle2 size={12} color="#30d158" style={{ flexShrink: 0 }} />}
                      {chk.status === 'warn' && <AlertTriangle size={12} color="#ff9f0a" style={{ flexShrink: 0 }} />}
                      {chk.status === 'fail' && <XCircle size={12} color="#ff453a" style={{ flexShrink: 0 }} />}
                      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {chk.label}: <b>{chk.value}</b>
                      </span>
                    </div>
                    {chk.fix && chk.status !== 'pass' && (
                      <button
                        className="mac-btn"
                        style={{ height: 21, padding: '0 7px', fontSize: 10, flexShrink: 0 }}
                        onClick={() => triggerFix(chk.fix!)}
                      >
                        Fix
                      </button>
                    )}
                  </div>
                ))}
            </div>
          </div>
        )}
      </div>

      {/* ── Local 3DGenStudio Topology & UV Tools (100% Free on Mac) ── */}
      <div className="row-2">
        <button
          className="mac-btn"
          disabled={!src}
          onClick={() => onQueueJob('mesh_repair', asset.id, { src, preserveUv: true, closeHoles: true })}
          title="Surgical UV-preserving fix for non-manifold edges, duplicates, winding, and holes"
        >
          <Wrench size={12} /> Repair Mesh
        </button>
        <button
          className="mac-btn"
          disabled={!src}
          onClick={() => onQueueJob('mesh_autouv', asset.id, { src, resolution: 1024, useSegmentation: uvSmartSeg })}
          title="LSCM/ARAP seam-hidden Auto UV unwrapping"
        >
          <Grid size={12} /> Auto UV
        </button>
      </div>

      <label className="toggle-line" style={{ fontSize: 11 }}>
        <span>Smart Segmentation seams on Auto UV</span>
        <input type="checkbox" checked={uvSmartSeg} onChange={(e) => setUvSmartSeg(e.target.checked)} />
      </label>

      {/* ── Watertight Auto Retopo + Auto UV + Bake ── */}
      <div className="advanced-box">
        <div style={{ fontSize: 11.5, fontWeight: 600, display: 'flex', alignItems: 'center', gap: 5 }}>
          <Sparkles size={12} color="#0a84ff" /> Watertight Auto Retopo
        </div>
        <div className="row-2">
          <div className="field-group">
            <label>Target faces</label>
            <input
              className="field-input"
              type="number"
              min={500}
              max={20000}
              step={1000}
              value={retopoFaces}
              onChange={(e) => setRetopoFaces(e.target.value)}
            />
          </div>
          <div className="field-group">
            <label>Symmetry</label>
            <select
              className="field-input"
              value={retopoMirror}
              onChange={(e) => setRetopoMirror(e.target.value as 'off' | 'auto' | 'x')}
            >
              <option value="off">Off</option>
              <option value="auto">Auto</option>
              <option value="x">Mirror X</option>
            </select>
          </div>
        </div>
        <div className="row-2">
          <label className="toggle-line" style={{ fontSize: 11 }}>
            <span>Watertight shell</span>
            <input type="checkbox" checked={retopoWatertight} onChange={(e) => setRetopoWatertight(e.target.checked)} />
          </label>
          <label className="toggle-line" style={{ fontSize: 11 }}>
            <span>+ UV &amp; PBR Bake</span>
            <input type="checkbox" checked={retopoChainBake} onChange={(e) => setRetopoChainBake(e.target.checked)} />
          </label>
        </div>
        <button
          className="mac-btn primary"
          style={{ width: '100%' }}
          disabled={!src}
          onClick={() =>
            onQueueJob('mesh_retopo', asset.id, {
              src,
              targetFaces: Math.min(Number(retopoFaces) || 12000, 20000),
              watertight: retopoWatertight,
              mirror: retopoMirror,
              chainUvBake: retopoChainBake,
            })
          }
        >
          Run Auto Retopo {retopoChainBake ? '+ UV + Bake' : ''}
        </button>
      </div>

      {/* ── Baking, Flatten Albedo, Collision & Engine FBX ── */}
      <div className="row-2">
        <button
          className="mac-btn"
          disabled={!src}
          onClick={() => onQueueJob('mesh_bake', asset.id, { src, resolution: 1024, samples: 8 })}
          title="Bake normal, AO, base color, roughness & metallic from high-poly source"
        >
          <Layers size={12} /> Bake High→Low
        </button>
        <button
          className="mac-btn"
          disabled={!src}
          onClick={() => onQueueJob('mesh_flatten', asset.id, { src, resolution: 1024, lighting: flattenLight })}
          title="Flatten PBR textures into one studio-lit albedo for mobile Roblox performance"
        >
          Flatten Albedo
        </button>
      </div>

      <div className="row-2">
        <select
          className="field-input"
          value={flattenLight}
          onChange={(e) => setFlattenLight(e.target.value as 'studio' | 'soft')}
          title="Flatten lighting preset"
        >
          <option value="studio">Flatten: Studio lit</option>
          <option value="soft">Flatten: Soft AO</option>
        </select>
        <div style={{ display: 'flex', gap: 4 }}>
          <input
            className="field-input"
            style={{ width: 46 }}
            type="number"
            min={2}
            max={32}
            value={collisionHulls}
            onChange={(e) => setCollisionHulls(e.target.value)}
            title="Max CoACD convex hulls"
          />
          <button
            className="mac-btn"
            style={{ flex: 1, padding: '0 8px' }}
            disabled={!src}
            onClick={() =>
              onQueueJob('mesh_collision', asset.id, {
                src,
                method: 'decomposition',
                maxHulls: Number(collisionHulls) || 12,
              })
            }
          >
            <Box size={11} /> Collider
          </button>
        </div>
      </div>

      <button
        className="mac-btn"
        style={{ width: '100%' }}
        disabled={!src}
        onClick={() => onQueueJob('mesh_export_fbx', asset.id, { src, preset: 'generic' })}
      >
        <FileOutput size={12} /> Export Validated Engine FBX
      </button>
    </div>
  );
};
