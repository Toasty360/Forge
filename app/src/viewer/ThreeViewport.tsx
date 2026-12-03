import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { loadThreeObject } from './thumbRenderer';

export type ViewMode = 1 | 2 | 3 | 4; // 1 Texture, 2 Mesh, 3 Normals, 4 Wireframe

interface Props {
  url: string;
  formatHint?: string;
  mode: ViewMode;
  turntable: boolean;
}

export const ThreeViewport: React.FC<Props> = ({ url, formatHint, mode, turntable }) => {
  const hostRef = useRef<HTMLDivElement>(null);
  const rootObjRef = useRef<THREE.Object3D | null>(null);
  const originalsRef = useRef<Map<THREE.Mesh, THREE.Material | THREE.Material[]>>(new Map());
  const wireOverlaysRef = useRef<THREE.LineSegments[]>([]);
  const turntableRef = useRef(turntable);
  turntableRef.current = turntable;

  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  const applyViewMode = (m: ViewMode) => {
    const root = rootObjRef.current;
    if (!root) return;

    // Remove previous wireframe overlays
    for (const seg of wireOverlaysRef.current) {
      seg.parent?.remove(seg);
      seg.geometry.dispose();
      (seg.material as THREE.Material).dispose();
    }
    wireOverlaysRef.current = [];

    const flatMat = new THREE.MeshStandardMaterial({
      color: 0xb8bbc2,
      roughness: 0.72,
      metalness: 0.05,
      flatShading: true,
    });
    const normalMat = new THREE.MeshNormalMaterial({ flatShading: false });

    root.traverse((child) => {
      if (!(child instanceof THREE.Mesh)) return;
      const orig = originalsRef.current.get(child);
      if (m === 1 && orig) {
        child.material = orig;
      } else if (m === 2) {
        child.material = flatMat;
      } else if (m === 3) {
        child.material = normalMat;
      } else if (m === 4) {
        child.material = flatMat;
        const wfGeom = new THREE.WireframeGeometry(child.geometry);
        const wfMat = new THREE.LineBasicMaterial({ color: 0xff6b35, transparent: true, opacity: 0.85 });
        const seg = new THREE.LineSegments(wfGeom, wfMat);
        child.add(seg);
        wireOverlaysRef.current.push(seg);
      }
    });
  };

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    let disposed = false;

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(window.devicePixelRatio || 1);
    renderer.setSize(host.clientWidth || 640, host.clientHeight || 480);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.setClearColor(0x141414, 1);
    host.innerHTML = '';
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.add(new THREE.GridHelper(12, 12, 0x3a3a3c, 0x242426));
    scene.add(new THREE.AmbientLight(0xffffff, 0.75));
    const key = new THREE.DirectionalLight(0xfff5e8, 1.8);
    key.position.set(4, 7, 5);
    scene.add(key);
    const fill = new THREE.DirectionalLight(0x64d2ff, 0.8);
    fill.position.set(-5, 3, -4);
    scene.add(fill);

    const camera = new THREE.PerspectiveCamera(42, (host.clientWidth || 640) / Math.max(1, host.clientHeight || 480), 0.01, 200);
    camera.position.set(2.4, 1.8, 3.2);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;

    const pivot = new THREE.Group();
    scene.add(pivot);

    setLoading(true);
    setErr(null);

    loadThreeObject(url, formatHint)
      .then((obj) => {
        if (disposed) return;
        const box = new THREE.Box3().setFromObject(obj);
        const center = box.getCenter(new THREE.Vector3());
        const size = box.getSize(new THREE.Vector3());
        const maxDim = Math.max(size.x, size.y, size.z, 0.001);
        obj.position.set(-center.x, -box.min.y, -center.z);

        originalsRef.current.clear();
        obj.traverse((ch) => {
          if (ch instanceof THREE.Mesh) {
            originalsRef.current.set(ch, ch.material);
          }
        });
        rootObjRef.current = obj;
        pivot.add(obj);

        const dist = maxDim * 2.1;
        camera.position.set(dist * 0.7, maxDim * 0.75, dist * 0.95);
        controls.target.set(0, size.y * 0.5, 0);
        controls.update();

        applyViewMode(mode);
        setLoading(false);
      })
      .catch((e) => {
        if (!disposed) {
          setErr(e instanceof Error ? e.message : 'Failed to load 3D model');
          setLoading(false);
        }
      });

    const ro = new ResizeObserver(() => {
      if (!host) return;
      const w = host.clientWidth || 1;
      const h = host.clientHeight || 1;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });
    ro.observe(host);

    let raf = 0;
    let lastTs = performance.now();
    const tick = (now: number) => {
      raf = requestAnimationFrame(tick);
      const dt = (now - lastTs) / 1000;
      lastTs = now;
      if (turntableRef.current) {
        // Spec section 4.6: turntable auto-rotates at 30 degrees per second
        pivot.rotation.y += (30 * Math.PI) / 180 * dt;
      }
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, formatHint]);

  useEffect(() => {
    applyViewMode(mode);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode]);

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%' }}>
      <div ref={hostRef} style={{ width: '100%', height: '100%' }} />
      {loading && (
        <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', pointerEvents: 'none', color: 'var(--text-secondary)' }}>
          Loading 3D mesh…
        </div>
      )}
      {err && (
        <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--error)' }}>
          {err}
        </div>
      )}
    </div>
  );
};
