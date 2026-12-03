import React, { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { TransformControls } from 'three/examples/jsm/controls/TransformControls.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import {
  AlertCircle,
  Box,
  Loader2,
  MoreHorizontal,
  Pause,
  Play,
  Save,
} from 'lucide-react';
import type {
  CameraPreset,
  JointsData,
  LiveAnimPreset,
  MeshStats,
  PlayableR15Clip,
  RigKeyframe,
  RigToolMode,
  ShadingMode,
} from './types';
import {
  applyLiveMotion,
  buildWeightHeatmapMaterial,
  captureCurrentPoseDeg,
  estimateArmDroopDeg,
  resetBonesToRest,
} from './rigMotion';

export interface ViewportHandle {
  setCameraView: (preset: CameraPreset) => void;
  setShadingMode: (mode: ShadingMode) => void;
  setGridVisible: (v: boolean) => void;
  setPlayerRefVisible: (v: boolean) => void;
  setSkeletonVisible: (v: boolean) => void;
  setMirrorSym: (v: boolean) => void;
  setAnimPlaying: (v: boolean) => void;
  setAnimClip: (clipName: string) => void;
  setAnimSpeed: (speed: number) => void;
  capturePose: () => Record<string, [number, number, number]>;
  resetPose: () => void;
  capturePngDataUrl: () => string;
}

interface Viewport3DProps {
  assetTitle: string;
  modelData: ArrayBuffer | string | null;
  modelName: string | null;
  loading: boolean;
  error: string | null;
  joints: JointsData | null;
  selectedJoint: string | null;
  onSelectJoint: (name: string | null) => void;
  onUpdateJoints: (next: JointsData) => void;
  onSaveJoints: (mirrorLR: boolean) => void;
  jointsDirty: boolean;
  savingJoints: boolean;
  onStatsChange: (stats: MeshStats | null) => void;
  rigTool: RigToolMode;
  draftChainPoints: [number, number, number][];
  draftChainMirror: boolean;
  onAddChainPoint: (rbPos: [number, number, number]) => void;
  onAddRigidZone: (rbPos: [number, number, number]) => void;
  onAddCustomJoint: (rbPos: [number, number, number]) => void;
  heatmapBone: string | null;
  liveAnimPreset: LiveAnimPreset;
  activeLibraryClip: PlayableR15Clip | null;
  armOffsetDeg: number;
  onAutoArmOffset: (deg: number) => void;
  secondaryMotion: boolean;
  customKeyframes: RigKeyframe[];
  selectedPoseBone: string | null;
  onSelectPoseBone: (name: string | null) => void;
  headerRight?: React.ReactNode;
  headerLeftExtra?: React.ReactNode;
}

function robloxToThree(p: [number, number, number]): THREE.Vector3 {
  return new THREE.Vector3(-p[0], p[1], -p[2]);
}

function threeToRoblox(v: THREE.Vector3): [number, number, number] {
  return [
    Math.round(-v.x * 1000) / 1000,
    Math.round(v.y * 1000) / 1000,
    Math.round(-v.z * 1000) / 1000,
  ];
}

function toArrayBuffer(data: ArrayBuffer | string): ArrayBuffer {
  if (data instanceof ArrayBuffer) return data;
  const binary = atob(data);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes.buffer;
}

function buildPlayerReference(): THREE.Group {
  const g = new THREE.Group();
  g.name = 'RobloxPlayerRef';
  const mat = new THREE.MeshBasicMaterial({
    color: 0x0a84ff,
    wireframe: true,
    transparent: true,
    opacity: 0.28,
  });
  const solid = new THREE.MeshBasicMaterial({
    color: 0x0a84ff,
    transparent: true,
    opacity: 0.06,
    depthWrite: false,
  });

  const addPart = (w: number, h: number, d: number, x: number, y: number, z = 0) => {
    const geo = new THREE.BoxGeometry(w, h, d);
    const m1 = new THREE.Mesh(geo, solid);
    const m2 = new THREE.Mesh(geo, mat);
    m1.position.set(x, y, z);
    m2.position.set(x, y, z);
    g.add(m1, m2);
  };

  addPart(0.95, 2.0, 0.95, -0.5, 1.0);
  addPart(0.95, 2.0, 0.95, 0.5, 1.0);
  addPart(2.0, 2.0, 1.0, 0, 3.0);
  addPart(0.9, 2.0, 0.9, -1.5, 3.0);
  addPart(0.9, 2.0, 0.9, 1.5, 3.0);
  addPart(1.2, 1.2, 1.2, 0, 4.7);
  return g;
}

function disposeObject(obj: THREE.Object3D) {
  obj.traverse((child) => {
    const mesh = child as THREE.Mesh;
    if (mesh.geometry) mesh.geometry.dispose();
    if (mesh.material) {
      const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      mats.forEach((m) => m.dispose());
    }
  });
}

export const Viewport3D = forwardRef<ViewportHandle, Viewport3DProps>(
  (
    {
      assetTitle,
      modelData,
      modelName,
      loading,
      error,
      joints,
      selectedJoint,
      onSelectJoint,
      onUpdateJoints,
      onSaveJoints,
      jointsDirty,
      savingJoints,
      onStatsChange,
      rigTool,
      draftChainPoints,
      draftChainMirror,
      onAddChainPoint,
      onAddRigidZone,
      onAddCustomJoint,
      heatmapBone,
      liveAnimPreset,
      activeLibraryClip,
      armOffsetDeg,
      onAutoArmOffset,
      secondaryMotion,
      customKeyframes,
      selectedPoseBone,
      onSelectPoseBone,
      headerRight,
      headerLeftExtra,
    },
    ref,
  ) => {
    const containerRef = useRef<HTMLDivElement | null>(null);
    const [shading, setShading] = useState<ShadingMode>('lit');
    const [cameraPreset, setCameraPreset] = useState<CameraPreset>('threeQuarter');
    const [showGrid, setShowGrid] = useState(true);
    const [showPlayerRef, setShowPlayerRef] = useState(false); // Hidden by default for visual calm!
    const [showSkeleton, setShowSkeleton] = useState(false); // Progressive disclosure: toggle when rigging!
    const [mirrorSym, setMirrorSym] = useState(true);
    const [moreOpen, setMoreOpen] = useState(false);
    const [stats, setStats] = useState<MeshStats | null>(null);

    const [clips, setClips] = useState<THREE.AnimationClip[]>([]);
    const [activeClipName, setActiveClipName] = useState<string>('');
    const [animPlaying, setAnimPlaying] = useState(true);
    const [animSpeed, setAnimSpeed] = useState(1.0);
    const [animTime, setAnimTime] = useState(0);
    const [animDuration, setAnimDuration] = useState(0);

    const sceneRef = useRef<THREE.Scene | null>(null);
    const rendererRef = useRef<THREE.WebGLRenderer | null>(null);
    const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
    const controlsRef = useRef<OrbitControls | null>(null);
    const transformRef = useRef<TransformControls | null>(null);
    const gridRef = useRef<THREE.Group | null>(null);
    const playerRef = useRef<THREE.Group | null>(null);
    const modelRootRef = useRef<THREE.Group | null>(null);
    const originalMatsRef = useRef<Map<THREE.Mesh, THREE.Material | THREE.Material[]>>(new Map());
    const originalHadColorAttrRef = useRef<WeakSet<THREE.BufferGeometry>>(new WeakSet());
    const tempShadingMatsRef = useRef<THREE.Material[]>([]);
    const backfaceOverlayRef = useRef<THREE.Group | null>(null);
    const skelGroupRef = useRef<THREE.Group | null>(null);
    const jointsSubGroupRef = useRef<THREE.Group | null>(null);
    const overlaysSubGroupRef = useRef<THREE.Group | null>(null);
    const jointMeshesRef = useRef<Map<string, THREE.Mesh>>(new Map());
    const jointGeoRef = useRef<THREE.SphereGeometry | null>(null);
    const boneLinesRef = useRef<THREE.LineSegments | null>(null);
    const isDraggingJointRef = useRef<boolean>(false);
    const modelBoundsRef = useRef<THREE.Box3>(new THREE.Box3(new THREE.Vector3(-2, 0, -2), new THREE.Vector3(2, 6, 2)));

    const mixerRef = useRef<THREE.AnimationMixer | null>(null);
    const activeActionRef = useRef<THREE.AnimationAction | null>(null);
    const animPlayingRef = useRef(animPlaying);
    animPlayingRef.current = animPlaying;
    const animSpeedRef = useRef(animSpeed);
    animSpeedRef.current = animSpeed;

    const jointsRef = useRef<JointsData | null>(joints);
    jointsRef.current = joints;
    const selectedJointRef = useRef<string | null>(selectedJoint);
    selectedJointRef.current = selectedJoint;
    const mirrorSymRef = useRef<boolean>(mirrorSym);
    mirrorSymRef.current = mirrorSym;
    const onUpdateJointsRef = useRef(onUpdateJoints);
    onUpdateJointsRef.current = onUpdateJoints;
    const onSelectJointRef = useRef(onSelectJoint);
    onSelectJointRef.current = onSelectJoint;

    const rigToolRef = useRef<RigToolMode>(rigTool);
    rigToolRef.current = rigTool;
    const onAddChainPointRef = useRef(onAddChainPoint);
    onAddChainPointRef.current = onAddChainPoint;
    const onAddRigidZoneRef = useRef(onAddRigidZone);
    onAddRigidZoneRef.current = onAddRigidZone;
    const onAddCustomJointRef = useRef(onAddCustomJoint);
    onAddCustomJointRef.current = onAddCustomJoint;
    const onSelectPoseBoneRef = useRef(onSelectPoseBone);
    onSelectPoseBoneRef.current = onSelectPoseBone;
    const liveAnimPresetRef = useRef<LiveAnimPreset>(liveAnimPreset);
    liveAnimPresetRef.current = liveAnimPreset;
    const activeLibraryClipRef = useRef<PlayableR15Clip | null>(activeLibraryClip);
    activeLibraryClipRef.current = activeLibraryClip;
    const armOffsetDegRef = useRef<number>(armOffsetDeg);
    armOffsetDegRef.current = armOffsetDeg;
    const onAutoArmOffsetRef = useRef(onAutoArmOffset);
    onAutoArmOffsetRef.current = onAutoArmOffset;
    const secondaryMotionRef = useRef<boolean>(secondaryMotion);
    secondaryMotionRef.current = secondaryMotion;
    const customKeyframesRef = useRef<RigKeyframe[]>(customKeyframes);
    customKeyframesRef.current = customKeyframes;
    const heatmapBoneRef = useRef<string | null>(heatmapBone);
    heatmapBoneRef.current = heatmapBone;

    const liveBonesRef = useRef<Map<string, THREE.Bone>>(new Map());
    const restQuatsRef = useRef<Map<string, THREE.Quaternion>>(new Map());
    const restPosRef = useRef<Map<string, THREE.Vector3>>(new Map());
    const liveAnimClockRef = useRef<number>(0);

    // Auto-show skeleton markers when any rig editing tool is active
    useEffect(() => {
      if (
        selectedJoint ||
        rigTool === 'joints' ||
        rigTool === 'add_joint' ||
        rigTool === 'draw_chain' ||
        rigTool === 'pin_zone'
      ) {
        setShowSkeleton(true);
      }
    }, [selectedJoint, rigTool]);

    const setCameraView = (preset: CameraPreset) => {
      setCameraPreset(preset);
      const cam = cameraRef.current;
      const ctrl = controlsRef.current;
      if (!cam || !ctrl) return;
      const box = modelBoundsRef.current;
      const center = new THREE.Vector3();
      const size = new THREE.Vector3();
      box.getCenter(center);
      box.getSize(size);
      const maxDim = Math.max(size.x, size.y, size.z, 4);
      const dist = maxDim * 1.65;

      ctrl.target.copy(center);
      switch (preset) {
        case 'front':
          cam.position.set(center.x, center.y + maxDim * 0.06, center.z + dist);
          break;
        case 'back':
          cam.position.set(center.x, center.y + maxDim * 0.06, center.z - dist);
          break;
        case 'left':
          cam.position.set(center.x + dist, center.y + maxDim * 0.06, center.z);
          break;
        case 'right':
          cam.position.set(center.x - dist, center.y + maxDim * 0.06, center.z);
          break;
        case 'top':
          cam.position.set(center.x, center.y + dist * 1.15, center.z + 0.01);
          break;
        case 'threeQuarter':
        case 'fit':
        default:
          cam.position.set(center.x + dist * 0.62, center.y + dist * 0.3, center.z + dist * 0.88);
          break;
      }
      cam.lookAt(center);
      ctrl.update();
    };

    const selectClip = (name: string) => {
      const mixer = mixerRef.current;
      if (!mixer) return;
      const clip = clips.find((c) => c.name === name);
      if (!clip) return;
      mixer.stopAllAction();
      const action = mixer.clipAction(clip);
      action.reset().play();
      activeActionRef.current = action;
      setActiveClipName(clip.name);
      setAnimDuration(clip.duration);
      setAnimTime(0);
    };

    useImperativeHandle(ref, () => ({
      setCameraView,
      setShadingMode: (m) => setShading(m),
      setGridVisible: (v) => setShowGrid(v),
      setPlayerRefVisible: (v) => setShowPlayerRef(v),
      setSkeletonVisible: (v) => setShowSkeleton(v),
      setMirrorSym: (v) => setMirrorSym(v),
      setAnimPlaying: (v) => setAnimPlaying(v),
      setAnimClip: (c) => selectClip(c),
      setAnimSpeed: (s) => setAnimSpeed(s),
      capturePose: () => captureCurrentPoseDeg(liveBonesRef.current, restQuatsRef.current),
      resetPose: () => resetBonesToRest(liveBonesRef.current, restQuatsRef.current),
      capturePngDataUrl: () => {
        const renderer = rendererRef.current;
        const scene = sceneRef.current;
        const camera = cameraRef.current;
        if (!renderer || !scene || !camera) return '';
        renderer.render(scene, camera);
        return renderer.domElement.toDataURL('image/png');
      },
    }));

    const updateBoneLines = (jData: JointsData | null) => {
      const lines = boneLinesRef.current;
      if (!lines || !jData?.joints) return;
      const positions: number[] = [];
      for (const [, entry] of Object.entries(jData.joints)) {
        const parent = jData.joints[entry.parent];
        if (!parent) continue;
        const a = robloxToThree(parent.pivot);
        const b = robloxToThree(entry.pivot);
        positions.push(a.x, a.y, a.z, b.x, b.y, b.z);
      }
      lines.geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
      lines.geometry.computeBoundingSphere();
    };

    useEffect(() => {
      const container = containerRef.current;
      if (!container) return;

      const scene = new THREE.Scene();
      sceneRef.current = scene;

      const camera = new THREE.PerspectiveCamera(40, container.clientWidth / Math.max(1, container.clientHeight), 0.05, 500);
      camera.position.set(7, 6, 10);
      cameraRef.current = camera;

      const renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        preserveDrawingBuffer: true,
        powerPreference: 'high-performance',
      });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(container.clientWidth, container.clientHeight);
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.06;
      container.appendChild(renderer.domElement);
      rendererRef.current = renderer;

      // Clean soft Apple product-studio 3-point lighting
      scene.add(new THREE.HemisphereLight(0xf1f5f9, 0x1e2028, 1.15));
      const keyLight = new THREE.DirectionalLight(0xffffff, 1.65);
      keyLight.position.set(8, 15, 11);
      scene.add(keyLight);
      const fillLight = new THREE.DirectionalLight(0xcbd5e1, 0.95);
      fillLight.position.set(-10, 8, -9);
      scene.add(fillLight);
      const rimLight = new THREE.DirectionalLight(0xe2e8f0, 0.55);
      rimLight.position.set(0, 7, -13);
      scene.add(rimLight);

      // Subtle architectural floor grid (no noisy RGB axes)
      const gridGroup = new THREE.Group();
      const majorGrid = new THREE.GridHelper(28, 28, 0x333846, 0x1e212a);
      (majorGrid.material as THREE.Material).transparent = true;
      (majorGrid.material as THREE.Material).opacity = 0.45;
      gridGroup.add(majorGrid);
      scene.add(gridGroup);
      gridRef.current = gridGroup;

      const pRef = buildPlayerReference();
      pRef.position.set(-4.5, 0, 0);
      pRef.visible = false;
      scene.add(pRef);
      playerRef.current = pRef;

      const skelGroup = new THREE.Group();
      skelGroup.renderOrder = 20;
      skelGroup.visible = false;
      scene.add(skelGroup);
      skelGroupRef.current = skelGroup;

      const jointsSubGroup = new THREE.Group();
      skelGroup.add(jointsSubGroup);
      jointsSubGroupRef.current = jointsSubGroup;

      const overlaysSubGroup = new THREE.Group();
      skelGroup.add(overlaysSubGroup);
      overlaysSubGroupRef.current = overlaysSubGroup;

      const lineGeo = new THREE.BufferGeometry();
      const lineMat = new THREE.LineBasicMaterial({
        color: 0xffffff,
        depthTest: false,
        transparent: true,
        opacity: 0.72,
      });
      const boneLines = new THREE.LineSegments(lineGeo, lineMat);
      boneLines.renderOrder = 22;
      jointsSubGroup.add(boneLines);
      boneLinesRef.current = boneLines;

      const sharedJointGeo = new THREE.SphereGeometry(0.24, 16, 16);
      jointGeoRef.current = sharedJointGeo;

      const controls = new OrbitControls(camera, renderer.domElement);
      controls.enableDamping = true;
      controls.dampingFactor = 0.07;
      controls.target.set(0, 3, 0);
      controls.update();
      controlsRef.current = controls;

      const tc = new TransformControls(camera, renderer.domElement);
      tc.setMode('translate');
      tc.setSize(0.85);
      const tcHelper =
        typeof (tc as unknown as { getHelper?: () => THREE.Object3D }).getHelper === 'function'
          ? (tc as unknown as { getHelper: () => THREE.Object3D }).getHelper()
          : (tc as unknown as THREE.Object3D);
      tcHelper.renderOrder = 40;
      scene.add(tcHelper);
      transformRef.current = tc;

      tc.addEventListener('dragging-changed', (ev: { value: unknown }) => {
        const dragging = Boolean(ev.value);
        isDraggingJointRef.current = dragging;
        controls.enabled = !dragging;
      });

      tc.addEventListener('objectChange', () => {
        if (rigToolRef.current === 'pose') return;
        const jName = selectedJointRef.current;
        const curJoints = jointsRef.current;
        if (!jName || !curJoints?.joints?.[jName]) return;
        const mesh = jointMeshesRef.current.get(jName);
        if (!mesh || tc.object !== mesh) return;

        const rbPos = threeToRoblox(mesh.position);
        const nextJoints: JointsData = {
          ...curJoints,
          joints: {
            ...curJoints.joints,
            [jName]: { ...curJoints.joints[jName], pivot: rbPos },
          },
        };

        if (mirrorSymRef.current) {
          let oppName: string | null = null;
          if (jName.startsWith('Left')) oppName = 'Right' + jName.slice(4);
          else if (jName.startsWith('Right')) oppName = 'Left' + jName.slice(5);
          if (oppName && nextJoints.joints[oppName]) {
            const oppPivot: [number, number, number] = [-rbPos[0], rbPos[1], rbPos[2]];
            nextJoints.joints[oppName] = { ...nextJoints.joints[oppName], pivot: oppPivot };
            const oppMesh = jointMeshesRef.current.get(oppName);
            if (oppMesh) oppMesh.position.copy(robloxToThree(oppPivot));
          }
        }

        jointsRef.current = nextJoints;
        updateBoneLines(nextJoints);
        onUpdateJointsRef.current(nextJoints);
      });

      const raycaster = new THREE.Raycaster();
      const pointer = new THREE.Vector2();
      let downX = 0;
      let downY = 0;

      const onPointerDown = (e: PointerEvent) => {
        downX = e.clientX;
        downY = e.clientY;
        setMoreOpen(false);
      };
      const onPointerUp = (e: PointerEvent) => {
        if (isDraggingJointRef.current) return;
        if (Math.hypot(e.clientX - downX, e.clientY - downY) > 5) return;
        const rect = renderer.domElement.getBoundingClientRect();
        pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
        raycaster.setFromCamera(pointer, camera);

        const tool = rigToolRef.current;
        if ((tool === 'add_joint' || tool === 'draw_chain' || tool === 'pin_zone') && modelRootRef.current) {
          const meshes: THREE.Object3D[] = [];
          modelRootRef.current.traverse((o) => {
            if ((o as THREE.Mesh).isMesh) meshes.push(o);
          });
          const mHits = raycaster.intersectObjects(meshes, false);
          if (mHits.length > 0) {
            const hit = mHits[0];
            const pt = hit.point.clone();
            if ((tool === 'draw_chain' || tool === 'add_joint') && hit.face) {
              const worldNormal = hit.face.normal.clone().transformDirection(hit.object.matrixWorld).normalize();
              pt.addScaledVector(worldNormal, -0.18);
              if (tool === 'draw_chain') onAddChainPointRef.current(threeToRoblox(pt));
              else onAddCustomJointRef.current(threeToRoblox(pt));
            } else if (tool === 'pin_zone') {
              onAddRigidZoneRef.current(threeToRoblox(pt));
            }
          }
          return;
        }

        if (!skelGroup.visible || jointMeshesRef.current.size === 0) return;
        const hits = raycaster.intersectObjects(Array.from(jointMeshesRef.current.values()), false);
        if (hits.length > 0) {
          onSelectJointRef.current(hits[0].object.userData.jointName as string);
        }
      };

      renderer.domElement.addEventListener('pointerdown', onPointerDown);
      renderer.domElement.addEventListener('pointerup', onPointerUp);

      const onKeyDown = (e: KeyboardEvent) => {
        const tag = (e.target as HTMLElement)?.tagName;
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
        if (e.key === '1') setCameraView('front');
        else if (e.key === '2') setCameraView('back');
        else if (e.key === '3') setCameraView('right');
        else if (e.key === 'f' || e.key === 'F') setCameraView('fit');
        else if (e.key === 'w' || e.key === 'W') setShading((s) => (s === 'wireframe' ? 'lit' : 'wireframe'));
        else if (e.key === ' ') {
          if (mixerRef.current || liveBonesRef.current.size > 0) {
            e.preventDefault();
            setAnimPlaying((p) => !p);
          }
        } else if (e.key === 'Escape') {
          onSelectJointRef.current(null);
          setMoreOpen(false);
        }
      };
      window.addEventListener('keydown', onKeyDown);

      const ro = new ResizeObserver(() => {
        const w = container.clientWidth;
        const h = Math.max(1, container.clientHeight);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
        renderer.setSize(w, h);
      });
      ro.observe(container);

      const clock = new THREE.Clock();
      let tickCounter = 0;
      let rafId = 0;
      const animate = () => {
        rafId = requestAnimationFrame(animate);
        const dt = Math.min(clock.getDelta(), 0.05);
        if (mixerRef.current && animPlayingRef.current) {
          mixerRef.current.update(dt * animSpeedRef.current);
          tickCounter++;
          if (tickCounter % 4 === 0 && activeActionRef.current) {
            setAnimTime(activeActionRef.current.time);
          }
        } else if (
          liveBonesRef.current.size > 0 &&
          rigToolRef.current !== 'pose' &&
          (liveAnimPresetRef.current !== 'rest' || secondaryMotionRef.current)
        ) {
          if (animPlayingRef.current) {
            liveAnimClockRef.current += dt * animSpeedRef.current;
          }
          applyLiveMotion(
            liveBonesRef.current,
            restQuatsRef.current,
            liveAnimPresetRef.current,
            secondaryMotionRef.current,
            liveAnimClockRef.current,
            customKeyframesRef.current,
            activeLibraryClipRef.current,
            armOffsetDegRef.current,
            restPosRef.current,
          );
        }
        controls.update();
        renderer.render(scene, camera);
      };
      animate();

      return () => {
        cancelAnimationFrame(rafId);
        ro.disconnect();
        window.removeEventListener('keydown', onKeyDown);
        renderer.domElement.removeEventListener('pointerdown', onPointerDown);
        renderer.domElement.removeEventListener('pointerup', onPointerUp);
        tc.detach();
        tc.dispose();
        controls.dispose();
        renderer.dispose();
        if (renderer.domElement.parentNode === container) container.removeChild(renderer.domElement);
      };
    }, []);

    useEffect(() => {
      if (gridRef.current) gridRef.current.visible = showGrid;
    }, [showGrid]);
    useEffect(() => {
      if (playerRef.current) playerRef.current.visible = showPlayerRef;
    }, [showPlayerRef]);
    useEffect(() => {
      if (skelGroupRef.current) skelGroupRef.current.visible = showSkeleton;
      if (!showSkeleton && transformRef.current) transformRef.current.detach();
    }, [showSkeleton]);

    const disposeTempShadingMats = () => {
      tempShadingMatsRef.current.forEach((m) => m.dispose());
      tempShadingMatsRef.current = [];
    };

    const applyShadingMode = (mode: ShadingMode) => {
      const root = modelRootRef.current;
      const scene = sceneRef.current;
      if (!root || !scene) return;

      if (backfaceOverlayRef.current) {
        scene.remove(backfaceOverlayRef.current);
        backfaceOverlayRef.current.traverse((child) => {
          const m = child as THREE.Mesh;
          if (m.material) {
            const mats = Array.isArray(m.material) ? m.material : [m.material];
            mats.forEach((mt) => mt.dispose());
          }
        });
        backfaceOverlayRef.current = null;
      }

      // Restore original materials first before disposing previous temporary materials
      root.traverse((obj) => {
        if (!(obj as THREE.Mesh).isMesh) return;
        const mesh = obj as THREE.Mesh;
        const orig = originalMatsRef.current.get(mesh);
        if (orig) mesh.material = orig;
        if (mode !== 'weights' && mesh.geometry && !originalHadColorAttrRef.current.has(mesh.geometry)) {
          if (mesh.geometry.getAttribute('color')) {
            mesh.geometry.deleteAttribute('color');
          }
        }
      });
      disposeTempShadingMats();

      if (mode === 'lit') {
        root.traverse((obj) => {
          if (!(obj as THREE.Mesh).isMesh) return;
          const orig = originalMatsRef.current.get(obj as THREE.Mesh);
          if (!orig) return;
          const arr = Array.isArray(orig) ? orig : [orig];
          arr.forEach((m) => {
            if ('wireframe' in m) (m as THREE.MeshStandardMaterial).wireframe = false;
          });
        });
        return;
      }

      let clayMat: THREE.MeshStandardMaterial | null = null;
      const getClayMat = () => {
        if (!clayMat) {
          clayMat = new THREE.MeshStandardMaterial({ color: 0xc2c8d4, roughness: 0.7, metalness: 0.04 });
          tempShadingMatsRef.current.push(clayMat);
        }
        return clayMat;
      };
      let backCheckFrontMat: THREE.MeshStandardMaterial | null = null;
      let backCheckRedMat: THREE.MeshBasicMaterial | null = null;
      const overlayGroup = mode === 'backface' ? new THREE.Group() : null;
      if (mode === 'backface') {
        backCheckFrontMat = new THREE.MeshStandardMaterial({
          color: 0x64748b,
          roughness: 0.8,
          metalness: 0.0,
          side: THREE.FrontSide,
        });
        backCheckRedMat = new THREE.MeshBasicMaterial({ color: 0xff453a, side: THREE.BackSide });
        tempShadingMatsRef.current.push(backCheckFrontMat);
      }

      root.traverse((obj) => {
        if (!(obj as THREE.Mesh).isMesh) return;
        const mesh = obj as THREE.Mesh;
        const orig = originalMatsRef.current.get(mesh);
        if (!orig) return;

        if (mode === 'clay') {
          mesh.material = getClayMat();
        } else if (mode === 'wireframe') {
          const cloned = Array.isArray(orig) ? orig.map((m) => m.clone()) : orig.clone();
          const arr = Array.isArray(cloned) ? cloned : [cloned];
          arr.forEach((m) => {
            if ('wireframe' in m) (m as THREE.MeshStandardMaterial).wireframe = true;
            tempShadingMatsRef.current.push(m);
          });
          mesh.material = cloned;
        } else if (mode === 'weights') {
          if ((mesh as THREE.SkinnedMesh).isSkinnedMesh) {
            const hm = buildWeightHeatmapMaterial(mesh as THREE.SkinnedMesh, heatmapBoneRef.current);
            tempShadingMatsRef.current.push(hm);
            mesh.material = hm;
          } else {
            mesh.material = getClayMat();
          }
        } else if (mode === 'backface' && backCheckFrontMat && backCheckRedMat) {
          mesh.material = backCheckFrontMat;
          if (overlayGroup) {
            const dup = new THREE.Mesh(mesh.geometry, backCheckRedMat);
            mesh.updateWorldMatrix(true, false);
            dup.applyMatrix4(mesh.matrixWorld);
            overlayGroup.add(dup);
          }
        }
      });

      if (overlayGroup) {
        scene.add(overlayGroup);
        backfaceOverlayRef.current = overlayGroup;
      }
    };

    useEffect(() => {
      applyShadingMode(shading);
    }, [shading, heatmapBone]);

    // Reset bones to clean rest when user switches back to 'rest' with secondary motion off
    useEffect(() => {
      if (liveAnimPreset === 'rest' && !secondaryMotion && rigTool !== 'pose' && liveBonesRef.current.size > 0) {
        resetBonesToRest(liveBonesRef.current, restQuatsRef.current, restPosRef.current);
      }
    }, [liveAnimPreset, secondaryMotion, rigTool]);

    // Reset animation clock cleanly whenever a new library clip is selected
    useEffect(() => {
      liveAnimClockRef.current = 0;
    }, [activeLibraryClip?.clipId]);

    // Attach TransformControls in rotate mode when user is manually posing a bone
    useEffect(() => {
      const tc = transformRef.current;
      if (!tc) return;
      if (rigTool === 'pose' && selectedPoseBone) {
        const bone = liveBonesRef.current.get(selectedPoseBone);
        if (bone) {
          tc.setMode('rotate');
          tc.attach(bone);
          return;
        }
      }
      tc.setMode('translate');
      if (rigTool === 'pose') tc.detach();
    }, [rigTool, selectedPoseBone]);

    useEffect(() => {
      const scene = sceneRef.current;
      if (!scene) return;

      if (mixerRef.current) {
        mixerRef.current.stopAllAction();
        mixerRef.current = null;
        activeActionRef.current = null;
      }
      setClips([]);
      setActiveClipName('');
      setAnimTime(0);
      setAnimDuration(0);

      if (modelRootRef.current) {
        disposeTempShadingMats();
        scene.remove(modelRootRef.current);
        disposeObject(modelRootRef.current);
        modelRootRef.current = null;
        originalMatsRef.current.clear();
      }
      if (backfaceOverlayRef.current) {
        scene.remove(backfaceOverlayRef.current);
        disposeObject(backfaceOverlayRef.current);
        backfaceOverlayRef.current = null;
      }

      if (!modelData) {
        setStats(null);
        onStatsChange(null);
        return;
      }

      let cancelled = false;
      const loader = new GLTFLoader();
      const buf = toArrayBuffer(modelData);

      loader.parse(
        buf,
        '',
        (gltf) => {
          if (cancelled) return;
          const root = gltf.scene;
          scene.add(root);
          modelRootRef.current = root;

          let triangles = 0;
          let vertices = 0;
          let meshes = 0;
          const matSet = new Set<THREE.Material>();
          let hasSkeleton = false;
          let boneCount = 0;
          const boneMap = new Map<string, THREE.Bone>();
          const restMap = new Map<string, THREE.Quaternion>();
          const restPMap = new Map<string, THREE.Vector3>();
          const boneNames: string[] = [];
          const boneParents: Record<string, string> = {};

          root.traverse((obj) => {
            if ((obj as THREE.Bone).isBone) {
              const b = obj as THREE.Bone;
              boneCount++;
              if (!boneMap.has(b.name)) {
                boneMap.set(b.name, b);
                restMap.set(b.name, b.quaternion.clone());
                restPMap.set(b.name, b.position.clone());
                boneNames.push(b.name);
                if (b.parent && (b.parent as THREE.Bone).isBone) {
                  boneParents[b.name] = b.parent.name;
                }
              }
            }
            if ((obj as THREE.SkinnedMesh).isSkinnedMesh) hasSkeleton = true;
            if ((obj as THREE.Mesh).isMesh) {
              const m = obj as THREE.Mesh;
              meshes++;
              originalMatsRef.current.set(m, m.material);
              const mats = Array.isArray(m.material) ? m.material : [m.material];
              mats.forEach((mt) => matSet.add(mt));
              const geo = m.geometry;
              if (geo) {
                if (geo.getAttribute('color')) originalHadColorAttrRef.current.add(geo);
                const pos = geo.getAttribute('position');
                if (pos) vertices += pos.count;
                if (geo.index) triangles += Math.floor(geo.index.count / 3);
                else if (pos) triangles += Math.floor(pos.count / 3);
              }
            }
          });
          liveBonesRef.current = boneMap;
          restQuatsRef.current = restMap;
          restPosRef.current = restPMap;
          liveAnimClockRef.current = 0;
          root.updateMatrixWorld(true);
          onAutoArmOffsetRef.current(estimateArmDroopDeg(boneMap));

          const loadedClips = gltf.animations || [];
          if (loadedClips.length > 0) {
            const mixer = new THREE.AnimationMixer(root);
            mixerRef.current = mixer;
            setClips(loadedClips);
            const first = loadedClips[0];
            const action = mixer.clipAction(first);
            action.play();
            activeActionRef.current = action;
            setActiveClipName(first.name || 'Animation');
            setAnimDuration(first.duration);
            setAnimPlaying(true);
          }

          const box = new THREE.Box3().setFromObject(root);
          modelBoundsRef.current = box;
          const size = new THREE.Vector3();
          box.getSize(size);
          if (playerRef.current) playerRef.current.position.set(box.min.x - 2.4, 0, 0);

          const nextStats: MeshStats = {
            triangles,
            vertices,
            meshes,
            materials: matSet.size,
            size: [
              Math.round(size.x * 100) / 100,
              Math.round(size.y * 100) / 100,
              Math.round(size.z * 100) / 100,
            ],
            minY: Math.round(box.min.y * 100) / 100,
            maxY: Math.round(box.max.y * 100) / 100,
            hasSkeleton,
            boneCount,
            boneNames,
            boneParents,
            animationClips: loadedClips.map((c, idx) => c.name || `Clip ${idx + 1}`),
          };
          setStats(nextStats);
          onStatsChange(nextStats);
          applyShadingMode(shading);
          setCameraView('threeQuarter');
        },
        (err) => {
          if (!cancelled) console.error('GLB parse failed:', err);
        },
      );

      return () => {
        cancelled = true;
      };
    }, [modelData]);

    // ── 1. Persistent Joint Orbs & TransformControls (NEVER destroys dragged orbs!) ──
    useEffect(() => {
      const jointsGroup = jointsSubGroupRef.current;
      const tc = transformRef.current;
      const sharedGeo = jointGeoRef.current;
      if (!jointsGroup || !sharedGeo) return;

      const entries = joints?.joints || {};
      const desiredNames = new Set(Object.keys(entries));

      // Remove spheres only for joints that were deleted or swapped out
      for (const [name, mesh] of Array.from(jointMeshesRef.current.entries())) {
        if (!desiredNames.has(name)) {
          if (tc && tc.object === mesh) tc.detach();
          jointsGroup.remove(mesh);
          (mesh.material as THREE.Material).dispose();
          jointMeshesRef.current.delete(name);
        }
      }

      // Scale orb size gracefully to model height (never tiny on 10-stud monsters!)
      const bSize = new THREE.Vector3();
      modelBoundsRef.current.getSize(bSize);
      const baseScale = Math.max(0.75, Math.min(1.45, Math.max(bSize.y, 4) * 0.11));

      // Create missing orbs & update existing ones in-place without breaking active drag!
      for (const [name, entry] of Object.entries(entries)) {
        const isSelected = name === selectedJoint;
        const colorHex = isSelected
          ? 0xffffff
          : name.startsWith('Left')
            ? 0x0a84ff
            : name.startsWith('Right')
              ? 0xff9f0a
              : 0x30d158;

        let sphere = jointMeshesRef.current.get(name);
        if (!sphere) {
          const mat = new THREE.MeshBasicMaterial({
            color: colorHex,
            depthTest: false,
            transparent: true,
            opacity: isSelected ? 1.0 : 0.92,
          });
          sphere = new THREE.Mesh(sharedGeo, mat);
          sphere.renderOrder = 25;
          sphere.userData = { jointName: name };
          sphere.position.copy(robloxToThree(entry.pivot));
          jointsGroup.add(sphere);
          jointMeshesRef.current.set(name, sphere);
        } else {
          const mat = sphere.material as THREE.MeshBasicMaterial;
          mat.color.setHex(colorHex);
          mat.opacity = isSelected ? 1.0 : 0.92;
          // Do NOT overwrite the dragged orb's live position mid-drag!
          if (!isDraggingJointRef.current || name !== selectedJoint) {
            sphere.position.copy(robloxToThree(entry.pivot));
          }
        }
        sphere.scale.setScalar(isSelected ? baseScale * 1.38 : baseScale);
      }

      updateBoneLines(joints);

      // Attach TransformControls smoothly (only when target object actually changes!)
      if (tc && rigTool !== 'pose') {
        const selMesh = selectedJoint && showSkeleton ? jointMeshesRef.current.get(selectedJoint) || null : null;
        if (selMesh) {
          if (tc.object !== selMesh) {
            tc.setMode('translate');
            tc.attach(selMesh);
          }
        } else if (tc.object && !isDraggingJointRef.current) {
          tc.detach();
        }
      }
    }, [joints, selectedJoint, showSkeleton, rigTool, stats]);

    // ── 2. Separate Overlays (Chains, Draft Chain, Rigid Pin Zones) ──
    useEffect(() => {
      const overlaysGroup = overlaysSubGroupRef.current;
      if (!overlaysGroup) return;

      while (overlaysGroup.children.length > 0) {
        const c = overlaysGroup.children[0];
        overlaysGroup.remove(c);
        disposeObject(c);
      }
      if (!joints) return;

      const kindColor: Record<string, number> = {
        tail: 0x2dd4bf,
        neck: 0xc084fc,
        spider: 0xf59e0b,
        cloth: 0xf43f5e,
        tendril: 0x34d399,
        tongue: 0xfb7185,
        hair: 0x818cf8,
        limb: 0x38bdf8,
      };
      const chainSphereGeo = new THREE.SphereGeometry(0.16, 12, 12);
      const drawChainVisual = (pts: [number, number, number][], colHex: number, parentPivot?: [number, number, number]) => {
        if (pts.length === 0) return;
        const cMat = new THREE.MeshBasicMaterial({ color: colHex, depthTest: false, transparent: true, opacity: 0.95 });
        const linePts: THREE.Vector3[] = [];
        if (parentPivot) linePts.push(robloxToThree(parentPivot));
        pts.forEach((p) => {
          const v = robloxToThree(p);
          const s = new THREE.Mesh(chainSphereGeo, cMat);
          s.position.copy(v);
          s.renderOrder = 26;
          overlaysGroup.add(s);
          linePts.push(v);
        });
        if (linePts.length >= 2) {
          const g = new THREE.BufferGeometry().setFromPoints(linePts);
          const lm = new THREE.LineBasicMaterial({ color: colHex, depthTest: false, transparent: true, opacity: 0.9 });
          const ln = new THREE.Line(g, lm);
          ln.renderOrder = 24;
          overlaysGroup.add(ln);
        }
      };

      for (const ch of joints.chains || []) {
        const col = kindColor[ch.kind] || 0x2dd4bf;
        const pp = joints.joints?.[ch.parent]?.pivot;
        drawChainVisual(ch.points, col, pp);
        if (ch.mirrorLR) {
          const mirPts = ch.points.map((p): [number, number, number] => [-p[0], p[1], p[2]]);
          const mirParent = pp ? ([-pp[0], pp[1], pp[2]] as [number, number, number]) : undefined;
          drawChainVisual(mirPts, col, mirParent);
        }
      }

      if (draftChainPoints.length > 0) {
        drawChainVisual(draftChainPoints, 0x22d3ee);
        if (draftChainMirror) {
          drawChainVisual(draftChainPoints.map((p): [number, number, number] => [-p[0], p[1], p[2]]), 0x22d3ee);
        }
      }

      for (const rz of joints.rigidZones || []) {
        const r = Math.max(0.2, rz.radius || 1.0);
        const geo = new THREE.SphereGeometry(r, 16, 12);
        const wireMat = new THREE.MeshBasicMaterial({
          color: 0xff453a,
          wireframe: true,
          depthTest: false,
          transparent: true,
          opacity: 0.45,
        });
        const fillMat = new THREE.MeshBasicMaterial({
          color: 0xff453a,
          depthTest: false,
          depthWrite: false,
          transparent: true,
          opacity: 0.12,
        });
        const pos = robloxToThree(rz.center);
        const m1 = new THREE.Mesh(geo, wireMat);
        const m2 = new THREE.Mesh(geo, fillMat);
        m1.position.copy(pos);
        m2.position.copy(pos);
        m1.renderOrder = 23;
        m2.renderOrder = 22;
        overlaysGroup.add(m1, m2);
      }
    }, [joints?.chains, joints?.rigidZones, joints?.joints, draftChainPoints, draftChainMirror]);

    const handleScrub = (t: number) => {
      if (!mixerRef.current || !activeActionRef.current) return;
      setAnimPlaying(false);
      activeActionRef.current.time = t;
      mixerRef.current.update(0);
      setAnimTime(t);
    };

    const readinessText = !stats
      ? modelName || ''
      : stats.triangles <= 20000
        ? `Ready for Roblox · ${(stats.triangles / 1000).toFixed(1)}k tris · ${stats.size[1]} studs`
        : `Over Roblox limit · ${(stats.triangles / 1000).toFixed(1)}k / 20k tris`;

    const readinessClass = !stats
      ? ''
      : stats.triangles <= 20000
        ? 'readiness-ok'
        : 'readiness-bad';

    return (
      <div className="stage-column">
        {/* Quiet Unified Floating Stage Header */}
        <div className="stage-header">
          <div className="stage-header-left">
            {headerLeftExtra}
            <div className="stage-title-group">
              <div className="stage-title">{assetTitle || 'Roblox Forge'}</div>
              {readinessText && (
                <div className="stage-subtitle">
                  <span className={readinessClass}>{readinessText}</span>
                </div>
              )}
            </div>
          </div>
          <div className="stage-header-right">{headerRight}</div>
        </div>

        <div className="viewport-canvas-wrap" ref={containerRef}>
          {loading && (
            <div className="viewport-state-overlay dim">
              <Loader2 size={22} className="spin" color="#0a84ff" />
              <div style={{ fontSize: 12.5 }}>Loading {modelName || 'model'}…</div>
            </div>
          )}

          {!loading && error && (
            <div className="viewport-state-overlay">
              <AlertCircle size={24} color="#ff453a" />
              <div style={{ maxWidth: 320, color: '#ff6961', fontSize: 12.5 }}>{error}</div>
            </div>
          )}

          {!loading && !error && !modelData && (
            <div className="viewport-state-overlay">
              <Box size={28} strokeWidth={1.5} color="rgba(255,255,255,0.28)" />
              <div style={{ fontSize: 13.5, fontWeight: 500, color: 'var(--label-primary)' }}>No 3D preview yet</div>
              <div style={{ fontSize: 12, maxWidth: 280 }}>
                Select an asset on the left, create a new one, or ask AGY to generate a model for you.
              </div>
            </div>
          )}

          {/* Bottom Floating Controls (Clean Liquid Glass Capsule) */}
          <div className="stage-bottom-bar">
            {rigTool === 'add_joint' && (
              <div className="glass-pill" style={{ padding: '4px 12px', gap: 8, borderColor: 'rgba(48,209,88,0.5)' }}>
                <span style={{ fontSize: 12, color: '#86efac' }}>
                  Click directly on the 3D model to add a custom joint
                </span>
              </div>
            )}
            {rigTool === 'draw_chain' && (
              <div className="glass-pill" style={{ padding: '4px 12px', gap: 8, borderColor: 'rgba(34,211,238,0.45)' }}>
                <span style={{ fontSize: 12, color: '#67e8f9' }}>
                  Click directly on the 3D model to place chain points ({draftChainPoints.length} placed)
                </span>
              </div>
            )}
            {rigTool === 'pin_zone' && (
              <div className="glass-pill" style={{ padding: '4px 12px', gap: 8, borderColor: 'rgba(255,69,58,0.45)' }}>
                <span style={{ fontSize: 12, color: '#ff8a80' }}>
                  Click on the 3D model to drop a Rigid Pin Zone (protects shells / masks / hats)
                </span>
              </div>
            )}
            {rigTool === 'pose' && (
              <div className="glass-pill" style={{ padding: '4px 12px', gap: 8, borderColor: 'rgba(168,85,247,0.5)' }}>
                <span style={{ fontSize: 12, color: '#d8b4fe' }}>
                  Pose Mode{selectedPoseBone ? `: rotating ${selectedPoseBone}` : ' — pick a bone on the right to rotate'}
                </span>
              </div>
            )}
            {liveAnimPreset === 'library' && activeLibraryClip && (
              <div className="glass-pill" style={{ padding: '4px 12px', gap: 8, borderColor: 'rgba(10,132,255,0.45)' }}>
                <button
                  className="mac-btn ghost icon-only"
                  style={{ width: 22, height: 22 }}
                  onClick={() => setAnimPlaying((p) => !p)}
                  title={animPlaying ? 'Pause' : 'Play'}
                >
                  {animPlaying ? <Pause size={12} /> : <Play size={12} />}
                </button>
                <span style={{ fontSize: 12, color: '#93c5fd', fontWeight: 500 }}>
                  {activeLibraryClip.name.replace(/_/g, ' ')}
                </span>
                <select
                  className="field-input"
                  style={{ width: 58, height: 22, fontSize: 11, padding: '0 4px' }}
                  value={String(animSpeed)}
                  onChange={(e) => setAnimSpeed(Number(e.target.value))}
                >
                  <option value="0.5">0.5×</option>
                  <option value="0.75">0.75×</option>
                  <option value="1">1×</option>
                  <option value="1.5">1.5×</option>
                </select>
              </div>
            )}
            {jointsDirty && (
              <div className="glass-pill" style={{ padding: '4px 10px', gap: 10 }}>
                <span style={{ fontSize: 12, color: 'var(--label-primary)' }}>
                  {selectedJoint ? <>Editing <b>{selectedJoint}</b></> : 'Unsaved rig changes'}
                </span>
                <button
                  className="mac-btn primary"
                  style={{ height: 24, padding: '0 10px', borderRadius: 999, fontSize: 11.5 }}
                  disabled={savingJoints}
                  onClick={() => onSaveJoints(mirrorSym)}
                >
                  <Save size={11} /> {savingJoints ? 'Saving…' : 'Save Rig'}
                </button>
              </div>
            )}

            {clips.length > 0 && (
              <div className="anim-capsule">
                <button
                  className="mac-btn primary icon-only"
                  style={{ borderRadius: '50%', width: 26, height: 26 }}
                  onClick={() => setAnimPlaying((p) => !p)}
                  title="Play / Pause (Space)"
                >
                  {animPlaying ? <Pause size={11} /> : <Play size={11} />}
                </button>
                <select
                  className="model-select"
                  style={{ maxWidth: 120 }}
                  value={activeClipName}
                  onChange={(e) => selectClip(e.target.value)}
                >
                  {clips.map((c, idx) => (
                    <option key={idx} value={c.name || `Clip ${idx + 1}`}>
                      {c.name || `Clip ${idx + 1}`}
                    </option>
                  ))}
                </select>
                <input
                  type="range"
                  min={0}
                  max={Math.max(0.01, animDuration)}
                  step={0.01}
                  value={animTime % Math.max(0.01, animDuration)}
                  onChange={(e) => handleScrub(Number(e.target.value))}
                  style={{ flex: 1, accentColor: '#0a84ff' }}
                />
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--label-secondary)' }}>
                  {(animTime % Math.max(0.01, animDuration)).toFixed(1)}s
                </span>
              </div>
            )}

            {/* Main Single Glass Capsule */}
            <div className="glass-pill" style={{ position: 'relative' }}>
              <button className={`pill-btn ${cameraPreset === 'front' ? 'active' : ''}`} onClick={() => setCameraView('front')}>
                Front
              </button>
              <button className={`pill-btn ${cameraPreset === 'back' ? 'active' : ''}`} onClick={() => setCameraView('back')}>
                Back
              </button>
              <button className={`pill-btn ${cameraPreset === 'right' ? 'active' : ''}`} onClick={() => setCameraView('right')}>
                Side
              </button>
              <button className={`pill-btn ${cameraPreset === 'threeQuarter' ? 'active' : ''}`} onClick={() => setCameraView('threeQuarter')}>
                3/4
              </button>

              <span className="pill-divider" />

              <button className={`pill-btn ${shading === 'lit' ? 'active' : ''}`} onClick={() => setShading('lit')}>
                Solid
              </button>
              <button className={`pill-btn ${shading === 'wireframe' ? 'active' : ''}`} onClick={() => setShading('wireframe')}>
                Wire
              </button>
              <button
                className={`pill-btn ${shading === 'backface' ? 'active' : ''}`}
                onClick={() => setShading('backface')}
                title="Highlights inverted faces in red"
              >
                Normals
              </button>
              {stats?.hasSkeleton && (
                <button
                  className={`pill-btn ${shading === 'weights' ? 'active' : ''}`}
                  onClick={() => setShading(shading === 'weights' ? 'lit' : 'weights')}
                  title="Live skin weight heatmap (Blue=0%, Red=100%)"
                >
                  Weights
                </button>
              )}

              <span className="pill-divider" />

              <button
                className={`pill-btn ${moreOpen ? 'active' : ''}`}
                style={{ padding: '0 8px' }}
                onClick={() => setMoreOpen((v) => !v)}
                title="Display options"
              >
                <MoreHorizontal size={14} />
              </button>

              {moreOpen && (
                <div className="popover-menu">
                  <label className="popover-row">
                    <span>Clay shading</span>
                    <input
                      type="checkbox"
                      checked={shading === 'clay'}
                      onChange={(e) => setShading(e.target.checked ? 'clay' : 'lit')}
                    />
                  </label>
                  <label className="popover-row">
                    <span>Studio floor grid</span>
                    <input type="checkbox" checked={showGrid} onChange={(e) => setShowGrid(e.target.checked)} />
                  </label>
                  <label className="popover-row">
                    <span>Roblox player scale</span>
                    <input type="checkbox" checked={showPlayerRef} onChange={(e) => setShowPlayerRef(e.target.checked)} />
                  </label>
                  {joints && (
                    <>
                      <label className="popover-row">
                        <span>Show R15 joints</span>
                        <input type="checkbox" checked={showSkeleton} onChange={(e) => setShowSkeleton(e.target.checked)} />
                      </label>
                      <label className="popover-row">
                        <span>Mirror left &amp; right</span>
                        <input type="checkbox" checked={mirrorSym} onChange={(e) => setMirrorSym(e.target.checked)} />
                      </label>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  },
);
