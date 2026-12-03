import * as THREE from 'three';
import type { LiveAnimPreset, PlayableR15Clip, RigKeyframe } from './types';

const _euler = new THREE.Euler(0, 0, 0, 'XYZ');
const _qDelta = new THREE.Quaternion();
const _qA = new THREE.Quaternion();
const _qB = new THREE.Quaternion();
const _qArmFix = new THREE.Quaternion();
const _vA = new THREE.Vector3();
const _vB = new THREE.Vector3();

function setBoneRotDeg(
  bones: Map<string, THREE.Bone>,
  rest: Map<string, THREE.Quaternion>,
  name: string,
  rx: number,
  ry: number,
  rz: number,
) {
  const b = bones.get(name);
  const rq = rest.get(name);
  if (!b || !rq) return;
  _euler.set(THREE.MathUtils.degToRad(rx), THREE.MathUtils.degToRad(ry), THREE.MathUtils.degToRad(rz), 'XYZ');
  _qDelta.setFromEuler(_euler);
  b.quaternion.copy(rq).multiply(_qDelta);
}

/**
 * Reset every bone in the live rigged model back to its bind/rest quaternion (and rest position).
 */
export function resetBonesToRest(
  bones: Map<string, THREE.Bone>,
  rest: Map<string, THREE.Quaternion>,
  restPos?: Map<string, THREE.Vector3>,
) {
  bones.forEach((b, name) => {
    const rq = rest.get(name);
    if (rq) b.quaternion.copy(rq);
    if (restPos) {
      const rp = restPos.get(name);
      if (rp) b.position.copy(rp);
    }
  });
}

/**
 * Measure a character's natural A-pose arm droop angle (degrees below horizontal T-pose)
 * from its live skeleton so T-pose Mixamo clips don't push A-pose arms into the ribs!
 */
export function estimateArmDroopDeg(bones: Map<string, THREE.Bone>): number {
  const lUp = bones.get('LeftUpperArm');
  const lLo = bones.get('LeftLowerArm');
  if (!lUp || !lLo) return 0;
  lUp.getWorldPosition(_vA);
  lLo.getWorldPosition(_vB);
  const dx = _vB.x - _vA.x;
  const dy = _vB.y - _vA.y;
  const len = Math.hypot(dx, dy);
  if (len < 0.05) return 0;
  // Horizontal +X is 0 deg; pointing straight down -Y is 90 deg droop
  const deg = THREE.MathUtils.radToDeg(Math.atan2(-dy, Math.abs(dx)));
  return Math.max(0, Math.min(75, Math.round(deg)));
}

/**
 * Capture current bone rotations relative to rest pose as degrees [rx, ry, rz] (non-zero bones only).
 */
export function captureCurrentPoseDeg(
  bones: Map<string, THREE.Bone>,
  rest: Map<string, THREE.Quaternion>,
): Record<string, [number, number, number]> {
  const out: Record<string, [number, number, number]> = {};
  const invRest = new THREE.Quaternion();
  const rel = new THREE.Quaternion();
  const e = new THREE.Euler(0, 0, 0, 'XYZ');
  bones.forEach((b, name) => {
    if (name === 'HumanoidRootPart') return;
    const rq = rest.get(name);
    if (!rq) return;
    invRest.copy(rq).invert();
    rel.copy(invRest).multiply(b.quaternion);
    e.setFromQuaternion(rel, 'XYZ');
    const rx = Math.round(THREE.MathUtils.radToDeg(e.x) * 10) / 10;
    const ry = Math.round(THREE.MathUtils.radToDeg(e.y) * 10) / 10;
    const rz = Math.round(THREE.MathUtils.radToDeg(e.z) * 10) / 10;
    if (Math.abs(rx) > 0.3 || Math.abs(ry) > 0.3 || Math.abs(rz) > 0.3) {
      out[name] = [rx, ry, rz];
    }
  });
  return out;
}

/**
 * Convert Roblox CFrame quaternion [qx, qy, qz, qw] -> Three.js bone-local quaternion
 * via R_Y(180 deg) conjugation: (-qx, +qy, -qz, +qw).
 */
function robloxQuatToThree(vals: number[], out: THREE.Quaternion) {
  const off = vals.length >= 7 ? 3 : 0;
  out.set(-vals[off], vals[off + 1], -vals[off + 2], vals[off + 3]).normalize();
}

/**
 * Apply a PlayableR15Clip (Mixamo FBX extracted via extract_mixamo_r15.py OR local assets/anims/*.json)
 * at time `t` seconds onto ANY rigged Three.js character (including non-humanoid aliases like Kasa's LegUpper/Body!).
 */
function applyLibraryClip(
  bones: Map<string, THREE.Bone>,
  rest: Map<string, THREE.Quaternion>,
  restPos: Map<string, THREE.Vector3> | undefined,
  clip: PlayableR15Clip,
  t: number,
  armOffsetDeg: number,
) {
  const frames = clip.frames;
  const n = frames.length;
  if (n === 0) return;

  const fps = Math.max(clip.fps || 30, 1);
  const fFloat = (t * fps) % n;
  const i0 = Math.floor(fFloat);
  const i1 = (i0 + 1) % n;
  const alpha = fFloat - i0;

  const row0 = frames[i0];
  const row1 = frames[i1];
  const clipBones = clip.bones;

  const hasSingleLeg = !bones.has('LeftUpperLeg') && bones.has('LegUpper');
  const hasBodyOnly = !bones.has('LowerTorso') && !bones.has('UpperTorso') && bones.has('Body');

  for (let bi = 0; bi < clipBones.length; bi++) {
    const srcName = clipBones[bi];
    const v0 = row0[bi];
    const v1 = row1[bi];
    if (!v0 || !v1) continue;

    // Resolve target bone name (with graceful non-humanoid fallback aliases!)
    let targetName: string | null = bones.has(srcName) ? srcName : null;
    if (!targetName && hasSingleLeg) {
      if (srcName === 'LeftUpperLeg') targetName = 'LegUpper';
      else if (srcName === 'LeftLowerLeg') targetName = 'LegLower';
      else if (srcName === 'LeftFoot') targetName = 'Foot';
    }
    if (!targetName && hasBodyOnly && srcName === 'UpperTorso') {
      targetName = 'Body';
    }
    if (!targetName) continue;

    const b = bones.get(targetName);
    const rq = rest.get(targetName);
    if (!b || !rq) continue;

    robloxQuatToThree(v0, _qA);
    robloxQuatToThree(v1, _qB);
    _qA.slerp(_qB, alpha);

    // T-pose -> A-pose arm droop compensation (prevents arms clipping ribs on A-pose characters!)
    if (clip.restPose === 'tpose' && Math.abs(armOffsetDeg) > 0.5) {
      if (targetName === 'LeftUpperArm') {
        _euler.set(0, 0, THREE.MathUtils.degToRad(armOffsetDeg), 'XYZ');
        _qArmFix.setFromEuler(_euler);
        _qA.premultiply(_qArmFix);
      } else if (targetName === 'RightUpperArm') {
        _euler.set(0, 0, THREE.MathUtils.degToRad(-armOffsetDeg), 'XYZ');
        _qArmFix.setFromEuler(_euler);
        _qA.premultiply(_qArmFix);
      }
    }

    b.quaternion.copy(rq).multiply(_qA);

    // Apply subtle vertical hip bob on LowerTorso / Body if position channel is present
    if ((targetName === 'LowerTorso' || targetName === 'Body') && v0.length >= 7 && v1.length >= 7 && restPos) {
      const rp = restPos.get(targetName);
      if (rp) {
        const px = -(v0[0] + (v1[0] - v0[0]) * alpha);
        const py = v0[1] + (v1[1] - v0[1]) * alpha;
        const pz = -(v0[2] + (v1[2] - v0[2]) * alpha);
        b.position.set(rp.x + px * 0.45, rp.y + py * 0.55, rp.z + pz * 0.45);
      }
    }
  }
}

/**
 * Apply live 60 FPS preview motion (Mixamo/Local library clips + R15 presets + custom keyframes + secondary creature chains)
 * directly to a loaded Three.js SkinnedMesh's bones.
 */
export function applyLiveMotion(
  bones: Map<string, THREE.Bone>,
  rest: Map<string, THREE.Quaternion>,
  preset: LiveAnimPreset,
  secondaryOn: boolean,
  t: number,
  customKeyframes: RigKeyframe[] = [],
  libraryClip: PlayableR15Clip | null = null,
  armOffsetDeg = 0,
  restPos?: Map<string, THREE.Vector3>,
) {
  resetBonesToRest(bones, rest, restPos);
  if (preset === 'rest' && !secondaryOn) return;

  // 0) Real Mixamo / Local library clip playback!
  if (preset === 'library' && libraryClip) {
    applyLibraryClip(bones, rest, restPos, libraryClip, t, armOffsetDeg);
  } else if (preset === 'custom' && customKeyframes.length > 0) {
    // 1) Custom user-authored keyframe interpolation
    const sorted = [...customKeyframes].sort((a, b) => a.time - b.time);
    const total = Math.max(sorted[sorted.length - 1].time, 0.25);
    const lt = sorted.length === 1 ? 0 : t % total;
    let k0 = sorted[0];
    let k1 = sorted[sorted.length - 1];
    let alpha = 0;
    if (sorted.length > 1) {
      for (let i = 0; i < sorted.length - 1; i++) {
        if (lt >= sorted[i].time && lt <= sorted[i + 1].time) {
          k0 = sorted[i];
          k1 = sorted[i + 1];
          const span = Math.max(k1.time - k0.time, 0.001);
          alpha = (lt - k0.time) / span;
          alpha = alpha * alpha * (3 - 2 * alpha);
          break;
        }
      }
    }
    const boneSet = new Set([...Object.keys(k0.poses), ...Object.keys(k1.poses)]);
    boneSet.forEach((bname) => {
      const b = bones.get(bname);
      const rq = rest.get(bname);
      if (!b || !rq) return;
      const d0 = k0.poses[bname] || [0, 0, 0];
      const d1 = k1.poses[bname] || [0, 0, 0];
      _euler.set(THREE.MathUtils.degToRad(d0[0]), THREE.MathUtils.degToRad(d0[1]), THREE.MathUtils.degToRad(d0[2]), 'XYZ');
      _qA.setFromEuler(_euler);
      _euler.set(THREE.MathUtils.degToRad(d1[0]), THREE.MathUtils.degToRad(d1[1]), THREE.MathUtils.degToRad(d1[2]), 'XYZ');
      _qB.setFromEuler(_euler);
      _qA.slerp(_qB, alpha);
      b.quaternion.copy(rq).multiply(_qA);
    });
  } else if (preset === 'idle') {
    const b = Math.sin(t * 2.1);
    const sway = Math.sin(t * 1.15);
    setBoneRotDeg(bones, rest, 'UpperTorso', b * 3.5, sway * 3, 0);
    setBoneRotDeg(bones, rest, 'Body', b * 4, sway * 4, 0);
    setBoneRotDeg(bones, rest, 'Head', -b * 3, Math.sin(t * 0.8) * 10, sway * 3);
    setBoneRotDeg(bones, rest, 'LeftUpperArm', 4 + b * 3, 0, 4 + b * 2);
    setBoneRotDeg(bones, rest, 'RightUpperArm', 4 + b * 3, 0, -4 - b * 2);
    setBoneRotDeg(bones, rest, 'LeftLowerArm', -12 - b * 3, 0, 0);
    setBoneRotDeg(bones, rest, 'RightLowerArm', -12 - b * 3, 0, 0);
  } else if (preset === 'walk') {
    const ph = t * 4.4;
    const s = Math.sin(ph);
    const c = Math.cos(ph);
    setBoneRotDeg(bones, rest, 'LowerTorso', 4, s * 5, c * 2);
    setBoneRotDeg(bones, rest, 'UpperTorso', 5, -s * 7, -c * 2);
    setBoneRotDeg(bones, rest, 'Head', -4, s * 5, 0);
    setBoneRotDeg(bones, rest, 'LeftUpperLeg', -s * 28, 0, 0);
    setBoneRotDeg(bones, rest, 'LeftLowerLeg', Math.max(0, c) * 34 + 6, 0, 0);
    setBoneRotDeg(bones, rest, 'LeftFoot', -Math.max(0, c) * 14, 0, 0);
    setBoneRotDeg(bones, rest, 'RightUpperLeg', s * 28, 0, 0);
    setBoneRotDeg(bones, rest, 'RightLowerLeg', Math.max(0, -c) * 34 + 6, 0, 0);
    setBoneRotDeg(bones, rest, 'RightFoot', -Math.max(0, -c) * 14, 0, 0);
    setBoneRotDeg(bones, rest, 'LeftUpperArm', s * 26, 0, 6);
    setBoneRotDeg(bones, rest, 'LeftLowerArm', -18 - Math.max(0, -s) * 20, 0, 0);
    setBoneRotDeg(bones, rest, 'RightUpperArm', -s * 26, 0, -6);
    setBoneRotDeg(bones, rest, 'RightLowerArm', -18 - Math.max(0, s) * 20, 0, 0);
    // One-legged creatures fall back smoothly to a hop-stride on Walk!
    if (!bones.has('LeftUpperLeg') && bones.has('LegUpper')) {
      const hop = Math.abs(Math.sin(t * 3.8));
      const bend = (1 - hop) * 34;
      setBoneRotDeg(bones, rest, 'LegUpper', -bend * 0.85, 0, 0);
      setBoneRotDeg(bones, rest, 'LegLower', bend * 1.45, 0, 0);
      setBoneRotDeg(bones, rest, 'Foot', -bend * 0.55, 0, 0);
    }
  } else if (preset === 'run') {
    const ph = t * 7.8;
    const s = Math.sin(ph);
    const c = Math.cos(ph);
    setBoneRotDeg(bones, rest, 'LowerTorso', 12, s * 9, c * 4);
    setBoneRotDeg(bones, rest, 'UpperTorso', 12, -s * 12, -c * 4);
    setBoneRotDeg(bones, rest, 'Head', -14, s * 6, 0);
    setBoneRotDeg(bones, rest, 'LeftUpperLeg', -s * 44, 0, 0);
    setBoneRotDeg(bones, rest, 'LeftLowerLeg', Math.max(0, c) * 56 + 10, 0, 0);
    setBoneRotDeg(bones, rest, 'RightUpperLeg', s * 44, 0, 0);
    setBoneRotDeg(bones, rest, 'RightLowerLeg', Math.max(0, -c) * 56 + 10, 0, 0);
    setBoneRotDeg(bones, rest, 'LeftUpperArm', s * 42 - 14, 0, 10);
    setBoneRotDeg(bones, rest, 'LeftLowerArm', -46 - Math.max(0, -s) * 24, 0, 0);
    setBoneRotDeg(bones, rest, 'RightUpperArm', -s * 42 - 14, 0, -10);
    setBoneRotDeg(bones, rest, 'RightLowerArm', -46 - Math.max(0, s) * 24, 0, 0);
    if (!bones.has('LeftUpperLeg') && bones.has('LegUpper')) {
      const hop = Math.abs(Math.sin(t * 6.0));
      const bend = (1 - hop) * 44;
      setBoneRotDeg(bones, rest, 'LegUpper', -bend * 0.9, 0, 0);
      setBoneRotDeg(bones, rest, 'LegLower', bend * 1.6, 0, 0);
      setBoneRotDeg(bones, rest, 'Foot', -bend * 0.6, 0, 0);
    }
  } else if (preset === 'swipe') {
    const u = (t * 1.15) % 1;
    let swing = 0;
    let torsoYaw = 0;
    if (u < 0.35) {
      const k = u / 0.35;
      swing = -k * 65;
      torsoYaw = -k * 28;
    } else if (u < 0.62) {
      const k = (u - 0.35) / 0.27;
      swing = -65 + k * 145;
      torsoYaw = -28 + k * 66;
    } else {
      const k = (u - 0.62) / 0.38;
      swing = 80 * (1 - k);
      torsoYaw = 38 * (1 - k);
    }
    setBoneRotDeg(bones, rest, 'UpperTorso', 10, torsoYaw, 0);
    setBoneRotDeg(bones, rest, 'Body', 14 * Math.sin(u * Math.PI), torsoYaw, 0);
    setBoneRotDeg(bones, rest, 'RightUpperArm', -swing, -torsoYaw * 0.4, -22);
    setBoneRotDeg(bones, rest, 'RightLowerArm', -32 - Math.max(0, swing) * 0.3, 0, 0);
    setBoneRotDeg(bones, rest, 'LeftUpperArm', 18 + Math.sin(u * Math.PI) * 20, 0, 14);
    setBoneRotDeg(bones, rest, 'LeftLowerArm', -26, 0, 0);
  } else if (preset === 'hover') {
    const h = Math.sin(t * 2.4);
    const r = Math.cos(t * 1.7);
    setBoneRotDeg(bones, rest, 'LowerTorso', 6 + h * 4, 0, r * 5);
    setBoneRotDeg(bones, rest, 'UpperTorso', 4 - h * 3, r * 4, -r * 4);
    setBoneRotDeg(bones, rest, 'Body', 4 + h * 5, 0, r * 6);
    setBoneRotDeg(bones, rest, 'LanternTop', -h * 7, 0, -r * 8);
    setBoneRotDeg(bones, rest, 'LeftUpperArm', -16 + h * 8, 0, 14 + r * 5);
    setBoneRotDeg(bones, rest, 'RightUpperArm', -16 - h * 8, 0, -14 + r * 5);
    setBoneRotDeg(bones, rest, 'LeftUpperLeg', 12 + h * 5, 0, 0);
    setBoneRotDeg(bones, rest, 'RightUpperLeg', 16 - h * 5, 0, 0);
  } else if (preset === 'hop') {
    const hop = Math.abs(Math.sin(t * 4.0));
    const bend = (1 - hop) * 38;
    setBoneRotDeg(bones, rest, 'UpperTorso', bend * 0.35, 0, Math.sin(t * 4.0) * 6);
    setBoneRotDeg(bones, rest, 'LegUpper', -bend * 0.9, 0, 0);
    setBoneRotDeg(bones, rest, 'LegLower', bend * 1.55, 0, 0);
    setBoneRotDeg(bones, rest, 'Foot', -bend * 0.6, 0, 0);
    setBoneRotDeg(bones, rest, 'LeftUpperArm', -18 - hop * 22, 0, 14 + hop * 12);
    setBoneRotDeg(bones, rest, 'LeftLowerArm', -28, 0, 0);
    setBoneRotDeg(bones, rest, 'RightUpperArm', -18 - hop * 22, 0, -14 - hop * 12);
    setBoneRotDeg(bones, rest, 'RightLowerArm', -28, 0, 0);
  }

  // 2) Secondary creature chains (layered smoothly over Mixamo clips AND presets!)
  if (secondaryOn) {
    const fast = preset === 'run' || preset === 'swipe' ? 1.7 : preset === 'walk' || preset === 'hop' || preset === 'library' ? 1.25 : 0.75;
    const sw = t * 2.8 * fast;
    const trail = preset === 'run' ? 1.0 : preset === 'walk' || preset === 'hover' || preset === 'library' ? 0.55 : 0.18;

    for (let i = 1; i <= 12; i++) {
      const bn = `Tail${i}`;
      if (!bones.has(bn)) break;
      setBoneRotDeg(bones, rest, bn, 0, Math.sin(sw - i * 0.75) * (9 + i * 3.5), 0);
    }
    for (let i = 1; i <= 8; i++) {
      const bn = `Neck${i}`;
      if (!bones.has(bn)) break;
      const ph = sw * 0.85 - i * 0.85;
      setBoneRotDeg(bones, rest, bn, Math.cos(ph * 0.7) * 6, Math.sin(ph) * 11, Math.sin(ph * 0.5) * 5);
    }
    const spiderSpecs: [string, number, number][] = [
      ['SpiderL1', 1, 0], ['SpiderL2', 1, Math.PI], ['SpiderL3', 1, 0.5],
      ['SpiderR1', -1, Math.PI], ['SpiderR2', -1, 0], ['SpiderR3', -1, Math.PI + 0.5],
    ];
    for (const [pref, side, phase] of spiderSpecs) {
      if (!bones.has(`${pref}_1`)) continue;
      const ph = sw * 1.25 + phase;
      const yaw = Math.sin(ph) * 9 * side;
      const lift = Math.max(0, Math.cos(ph)) * 10 * side;
      setBoneRotDeg(bones, rest, `${pref}_1`, 0, yaw, lift);
      setBoneRotDeg(bones, rest, `${pref}_2`, 0, -yaw * 0.4, -lift * 0.5);
    }
    const w1 = Math.sin(sw * 1.15);
    const w2 = Math.sin(sw * 1.15 - 1.05);
    const ws = Math.cos(sw * 0.9);
    setBoneRotDeg(bones, rest, 'SkirtF1', -trail * 12 + w1 * 3, 0, ws * 2);
    setBoneRotDeg(bones, rest, 'SkirtF2', trail * 14 + w2 * 6, 0, ws * 3);
    setBoneRotDeg(bones, rest, 'SkirtB1', 5 + trail * 20 + w1 * 4, 0, ws * 2);
    setBoneRotDeg(bones, rest, 'SkirtB2', 4 + trail * 18 + w2 * 8, 0, -ws * 3);
    setBoneRotDeg(bones, rest, 'SkirtL1', trail * 10 + w1 * 3, 0, -(5 + trail * 9 + ws * 4));
    setBoneRotDeg(bones, rest, 'SkirtL2', trail * 9 + w2 * 5, 0, -(4 + trail * 7 - ws * 5));
    setBoneRotDeg(bones, rest, 'SkirtR1', trail * 10 - w1 * 3, 0, 5 + trail * 9 + ws * 4);
    setBoneRotDeg(bones, rest, 'SkirtR2', trail * 9 - w2 * 5, 0, 4 + trail * 7 - ws * 5);
    setBoneRotDeg(bones, rest, 'ObiL', -6 - trail * 8 + w1 * 7, w1 * 5, -(5 + trail * 8));
    setBoneRotDeg(bones, rest, 'ObiR', -6 - trail * 8 - w1 * 7, -w1 * 5, 5 + trail * 8);
    setBoneRotDeg(bones, rest, 'HairL', trail * 12 + w1 * 5, trail * 8, -(3 + ws * 6));
    setBoneRotDeg(bones, rest, 'HairR', trail * 12 - w1 * 5, -trail * 8, 3 + ws * 6);
    setBoneRotDeg(bones, rest, 'HairBack', 4 + trail * 16 + w1 * 6, ws * 4, 0);
    setBoneRotDeg(bones, rest, 'Tongue1', Math.sin(sw * 1.4) * 9, Math.sin(sw) * 14, 0);
    setBoneRotDeg(bones, rest, 'Tongue2', Math.sin(sw * 1.4 - 0.7) * 13, Math.cos(sw) * 18, 0);
    for (let i = 1; i <= 4; i++) {
      const bn = `Roots${i}`;
      if (!bones.has(bn)) break;
      setBoneRotDeg(bones, rest, bn, trail * (10 + i * 5) + Math.sin(sw - i * 0.75) * (6 + i * 3), 0, Math.cos(sw * 0.8 - i * 0.6) * (5 + i * 2.5));
    }
    setBoneRotDeg(bones, rest, 'RootBranchL', trail * 10, Math.sin(sw * 0.9) * 11, Math.cos(sw * 0.7) * 10);
    setBoneRotDeg(bones, rest, 'RootBranchR', trail * 10, -Math.sin(sw * 0.9 + 0.8) * 11, -Math.cos(sw * 0.7 + 0.8) * 10);
    bones.forEach((_, bn) => {
      const m = bn.match(/^([A-Za-z_]+?)(\d+)$/);
      if (!m) return;
      const pref = m[1];
      const idx = Number(m[2]);
      if (['Tail', 'Neck', 'Roots', 'Tongue', 'SkirtF', 'SkirtB', 'SkirtL', 'SkirtR', 'bone_'].includes(pref)) return;
      setBoneRotDeg(bones, rest, bn, trail * 6 + Math.sin(sw - idx * 0.7) * (7 + idx * 2.5), Math.cos(sw * 0.8 - idx * 0.6) * (6 + idx * 2), 0);
    });
  }
}

function heatColor(w: number, out: THREE.Color) {
  const v = Math.max(0, Math.min(1, w));
  if (v < 0.01) {
    out.setRGB(0.08, 0.11, 0.24);
  } else if (v < 0.25) {
    const k = v / 0.25;
    out.setRGB(0.08 * (1 - k), 0.15 + 0.75 * k, 0.35 + 0.65 * k);
  } else if (v < 0.5) {
    const k = (v - 0.25) / 0.25;
    out.setRGB(0.0, 0.9, 1.0 * (1 - k) + 0.15 * k);
  } else if (v < 0.75) {
    const k = (v - 0.5) / 0.25;
    out.setRGB(k, 0.92, 0.15 * (1 - k));
  } else {
    const k = (v - 0.75) / 0.25;
    out.setRGB(1.0, 0.92 * (1 - k) + 0.1 * k, 0.05);
  }
}

export function buildWeightHeatmapMaterial(mesh: THREE.SkinnedMesh, targetBoneName: string | null): THREE.Material {
  const geo = mesh.geometry;
  const pos = geo.getAttribute('position');
  const skinIdx = geo.getAttribute('skinIndex');
  const skinW = geo.getAttribute('skinWeight');
  const skel = mesh.skeleton;

  if (pos && skinIdx && skinW && skel) {
    const targetIdx = targetBoneName ? skel.bones.findIndex((b) => b.name === targetBoneName) : -1;
    const colors = new Float32Array(pos.count * 3);
    const col = new THREE.Color();
    for (let i = 0; i < pos.count; i++) {
      let w = 0;
      if (targetIdx >= 0) {
        for (let slot = 0; slot < 4; slot++) {
          const bi = skinIdx.getComponent(i, slot);
          if (bi === targetIdx) w += skinW.getComponent(i, slot);
        }
      } else {
        w = skinW.getComponent(i, 0) + skinW.getComponent(i, 1) + skinW.getComponent(i, 2) + skinW.getComponent(i, 3);
      }
      heatColor(w, col);
      colors[i * 3] = col.r;
      colors[i * 3 + 1] = col.g;
      colors[i * 3 + 2] = col.b;
    }
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  }
  return new THREE.MeshStandardMaterial({
    vertexColors: true,
    roughness: 0.65,
    metalness: 0.05,
  });
}
