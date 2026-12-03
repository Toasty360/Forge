import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { Plus, RefreshCw, Trash2, X } from 'lucide-react';
import { api, assetFileUrl } from '../api';
import { loadThreeObject } from './thumbRenderer';
import type { AssetRecord } from '../types';

export interface JointEntry {
  parent: string | null;
  pivot: [number, number, number];
}

interface Props {
  asset: AssetRecord;
  onReskinned: (newAsset: AssetRecord) => void;
  onClose: () => void;
}

export const JointEditorOverlay: React.FC<Props> = ({ asset, onReskinned, onClose }) => {
  const hostRef = useRef<HTMLDivElement>(null);
  const skelGroupRef = useRef<THREE.Group | null>(null);
  const [joints, setJoints] = useState<Record<string, JointEntry>>({});
  const [selectedJoint, setSelectedJoint] = useState<string | null>(null);
  const [newName, setNewName] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api
      .getAssetSkeleton(asset.asset_id)
      .then((res) => {
        const j = res.joints || {};
        setJoints(j);
        const first = Object.keys(j)[0] ?? null;
        setSelectedJoint(first);
      })
      .finally(() => setLoading(false));
  }, [asset.asset_id]);

  // Set up Three.js scene once for the mesh
  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    let disposed = false;

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(window.devicePixelRatio || 1);
    renderer.setSize(host.clientWidth || 800, host.clientHeight || 600);
    renderer.setClearColor(0x141414, 1);
    host.innerHTML = '';
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.add(new THREE.GridHelper(10, 10, 0x3a3a3c, 0x242426));
    scene.add(new THREE.AmbientLight(0xffffff, 0.8));
    const key = new THREE.DirectionalLight(0xffffff, 1.5);
    key.position.set(4, 6, 4);
    scene.add(key);

    const camera = new THREE.PerspectiveCamera(42, (host.clientWidth || 800) / Math.max(1, host.clientHeight || 600), 0.01, 200);
    camera.position.set(2.5, 2.0, 3.5);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;

    const skelGroup = new THREE.Group();
    skelGroupRef.current = skelGroup;
    scene.add(skelGroup);

    loadThreeObject(assetFileUrl(asset.asset_id), String(asset.meta?.format ?? 'glb')).then((obj) => {
      if (disposed) return;
      const box = new THREE.Box3().setFromObject(obj);
      const center = box.getCenter(new THREE.Vector3());
      const size = box.getSize(new THREE.Vector3());
      obj.position.set(-center.x, -box.min.y, -center.z);
      obj.traverse((ch) => {
        if (ch instanceof THREE.Mesh) {
          ch.material = new THREE.MeshStandardMaterial({
            color: 0x8e9299,
            transparent: true,
            opacity: 0.45,
            depthWrite: false,
          });
        }
      });
      scene.add(obj);
      const maxDim = Math.max(size.x, size.y, size.z, 1);
      camera.position.set(maxDim * 1.4, maxDim * 0.9, maxDim * 1.8);
      controls.target.set(0, size.y * 0.5, 0);
      controls.update();
    });

    const ro = new ResizeObserver(() => {
      const w = host.clientWidth || 1;
      const h = host.clientHeight || 1;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });
    ro.observe(host);

    let raf = 0;
    const tick = () => {
      raf = requestAnimationFrame(tick);
      controls.update();
      renderer.render(scene, camera);
    };
    raf = requestAnimationFrame(tick);

    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      controls.dispose();
      renderer.dispose();
    };
  }, [asset.asset_id, asset.meta]);

  // Rebuild skeleton spheres & bone lines whenever joints or selection change
  useEffect(() => {
    const grp = skelGroupRef.current;
    if (!grp) return;
    while (grp.children.length > 0) grp.remove(grp.children[0]);

    const sphereGeo = new THREE.SphereGeometry(0.06, 12, 12);
    for (const [name, entry] of Object.entries(joints)) {
      const isSel = name === selectedJoint;
      const mat = new THREE.MeshBasicMaterial({ color: isSel ? 0xff6b35 : 0x64d2ff });
      const sp = new THREE.Mesh(sphereGeo, mat);
      sp.position.set(entry.pivot[0], entry.pivot[1], entry.pivot[2]);
      grp.add(sp);

      if (entry.parent && joints[entry.parent]) {
        const p = joints[entry.parent].pivot;
        const pts = [new THREE.Vector3(p[0], p[1], p[2]), new THREE.Vector3(entry.pivot[0], entry.pivot[1], entry.pivot[2])];
        const lineGeo = new THREE.BufferGeometry().setFromPoints(pts);
        const lineMat = new THREE.LineBasicMaterial({ color: isSel ? 0xff6b35 : 0xff9f0a });
        grp.add(new THREE.Line(lineGeo, lineMat));
      }
    }
  }, [joints, selectedJoint]);

  const active = selectedJoint ? joints[selectedJoint] : null;

  const updatePivot = (axis: 0 | 1 | 2, val: number) => {
    if (!selectedJoint || !active) return;
    const nextPivot: [number, number, number] = [...active.pivot] as [number, number, number];
    nextPivot[axis] = val;
    setJoints((prev) => ({ ...prev, [selectedJoint]: { ...prev[selectedJoint], pivot: nextPivot } }));
  };

  const addJoint = () => {
    const clean = newName.trim().replace(/\s+/g, '_');
    if (!clean || joints[clean]) return;
    const parentPivot = active ? active.pivot : [0, 0.5, 0];
    setJoints((prev) => ({
      ...prev,
      [clean]: { parent: selectedJoint, pivot: [parentPivot[0], parentPivot[1] + 0.3, parentPivot[2]] },
    }));
    setSelectedJoint(clean);
    setNewName('');
  };

  const deleteJoint = (name: string) => {
    setJoints((prev) => {
      const next = { ...prev };
      const parentOfDeleted = next[name]?.parent ?? null;
      delete next[name];
      for (const k of Object.keys(next)) {
        if (next[k].parent === name) next[k] = { ...next[k], parent: parentOfDeleted };
      }
      return next;
    });
    if (selectedJoint === name) setSelectedJoint(null);
  };

  const handleReskin = async () => {
    setSaving(true);
    try {
      const rec = await api.reskinAsset(asset.asset_id, { joints });
      onReskinned(rec);
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 130, background: 'var(--bg-canvas)', display: 'flex', flexDirection: 'column' }}>
      <div style={{ height: 48, background: 'var(--bg-panel)', borderBottom: '1px solid var(--border-default)', padding: '0 16px', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <strong>Manual Joint Editor — {asset.name} ({Object.keys(joints).length} joints)</strong>
        <div style={{ display: 'flex', gap: 8 }}>
          <button className="primary" disabled={saving || loading} onClick={() => void handleReskin()}>
            <RefreshCw size={13} /> {saving ? 'Re-skinning…' : 'Re-skin'}
          </button>
          <button onClick={onClose}>
            <X size={14} /> Close (Esc)
          </button>
        </div>
      </div>

      <div style={{ flex: 1, display: 'flex', minHeight: 0 }}>
        <div style={{ width: 280, background: 'var(--bg-panel)', borderRight: '1px solid var(--border-default)', padding: 12, display: 'flex', flexDirection: 'column', gap: 10, overflowY: 'auto' }}>
          <div className="panel-heading">Joints</div>
          <div style={{ display: 'flex', gap: 4 }}>
            <input placeholder="New child joint name" value={newName} onChange={(e) => setNewName(e.target.value)} style={{ flex: 1 }} />
            <button onClick={addJoint}><Plus size={13} /></button>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 3, maxHeight: 260, overflowY: 'auto' }}>
            {Object.entries(joints).map(([name, entry]) => (
              <div
                key={name}
                onClick={() => setSelectedJoint(name)}
                style={{
                  padding: '5px 8px',
                  borderRadius: 6,
                  cursor: 'pointer',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  background: selectedJoint === name ? 'rgba(255,107,53,0.2)' : 'var(--bg-node)',
                  border: `1px solid ${selectedJoint === name ? 'var(--accent)' : 'transparent'}`,
                  fontSize: 12,
                }}
              >
                <div>
                  <div style={{ fontWeight: 600 }}>{name}</div>
                  <div style={{ fontSize: 10, color: 'var(--text-secondary)' }}>parent: {entry.parent ?? 'Root'}</div>
                </div>
                <button className="ghost danger" style={{ padding: 2 }} onClick={(e) => { e.stopPropagation(); deleteJoint(name); }}>
                  <Trash2 size={12} />
                </button>
              </div>
            ))}
          </div>

          {selectedJoint && active && (
            <div style={{ borderTop: '1px solid var(--border-default)', paddingTop: 10, display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div className="panel-heading">Edit {selectedJoint}</div>
              {(['X', 'Y', 'Z'] as const).map((axis, idx) => (
                <label key={axis} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                  <span className="mono">{axis}</span>
                  <input
                    type="number"
                    step={0.05}
                    value={Number(active.pivot[idx as 0 | 1 | 2].toFixed(3))}
                    onChange={(e) => updatePivot(idx as 0 | 1 | 2, Number(e.target.value))}
                    style={{ width: 140 }}
                  />
                </label>
              ))}
            </div>
          )}
        </div>

        <div ref={hostRef} style={{ flex: 1 }} />
      </div>
    </div>
  );
};
