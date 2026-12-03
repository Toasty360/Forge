/**
 * Offscreen Three.js thumbnail generator for 3D assets (GLB/FBX/OBJ).
 * Renders a 256x256 PNG and uploads it to PUT /assets/{id}/thumb so node cards
 * and Gallery show real 3D thumbnails.
 */
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { FBXLoader } from 'three/examples/jsm/loaders/FBXLoader.js';
import { OBJLoader } from 'three/examples/jsm/loaders/OBJLoader.js';
import { api, assetFileUrl } from '../api';

const inflight = new Set<string>();
const queue: Array<() => Promise<void>> = [];
let running = false;

async function drain() {
  if (running) return;
  running = true;
  while (queue.length > 0) {
    const fn = queue.shift()!;
    try {
      await fn();
    } catch {
      // ignore individual thumb failures
    }
  }
  running = false;
}

export async function loadThreeObject(url: string, formatHint?: string): Promise<THREE.Object3D> {
  const ext = (formatHint || url.split('?')[0].split('.').pop() || 'glb').toLowerCase();
  if (ext === 'fbx') {
    const loader = new FBXLoader();
    return await loader.loadAsync(url);
  }
  if (ext === 'obj') {
    const loader = new OBJLoader();
    return await loader.loadAsync(url);
  }
  const loader = new GLTFLoader();
  const gltf = await loader.loadAsync(url);
  return gltf.scene;
}

export function scheduleMeshThumbnail(
  assetId: string,
  formatHint: string | undefined,
  onDone: () => void,
): void {
  if (inflight.has(assetId)) return;
  inflight.add(assetId);
  queue.push(async () => {
    const canvas = document.createElement('canvas');
    canvas.width = 256;
    canvas.height = 256;
    let renderer: THREE.WebGLRenderer | null = null;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
      renderer.setSize(256, 256, false);
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.setClearColor(0x1c1c1e, 1);

      const scene = new THREE.Scene();
      scene.add(new THREE.AmbientLight(0xffffff, 0.8));
      const key = new THREE.DirectionalLight(0xfff4e6, 1.8);
      key.position.set(3, 5, 4);
      scene.add(key);
      const rim = new THREE.DirectionalLight(0x64d2ff, 0.9);
      rim.position.set(-4, 2, -3);
      scene.add(rim);

      const obj = await loadThreeObject(assetFileUrl(assetId), formatHint);
      const box = new THREE.Box3().setFromObject(obj);
      const center = box.getCenter(new THREE.Vector3());
      const size = box.getSize(new THREE.Vector3());
      const maxDim = Math.max(size.x, size.y, size.z, 0.001);
      obj.position.sub(center);
      scene.add(obj);

      const camera = new THREE.PerspectiveCamera(40, 1, 0.01, 100);
      const dist = maxDim * 1.9;
      camera.position.set(dist * 0.65, dist * 0.45, dist * 0.95);
      camera.lookAt(0, 0, 0);

      renderer.render(scene, camera);
      const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/png'));
      if (blob) {
        await api.uploadAssetThumb(assetId, blob);
        onDone();
      }
    } finally {
      renderer?.dispose();
    }
  });
  void drain();
}
