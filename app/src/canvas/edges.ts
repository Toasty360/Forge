import type {
  AssetRecord,
  CanvasEdgeData,
  CanvasNodeData,
  ConditionSpec,
  LibraryEntry,
  NodeSpec,
  PortType,
} from '../types';

export function wouldCreateCycle(edges: CanvasEdgeData[], source: string, target: string): boolean {
  if (source === target) return true;
  const adj = new Map<string, string[]>();
  for (const e of edges) {
    const list = adj.get(e.source) ?? [];
    list.push(e.target);
    adj.set(e.source, list);
  }
  const visited = new Set<string>();
  const stack = [target];
  while (stack.length > 0) {
    const cur = stack.pop()!;
    if (cur === source) return true;
    if (visited.has(cur)) continue;
    visited.add(cur);
    for (const next of adj.get(cur) ?? []) {
      stack.push(next);
    }
  }
  return false;
}

export function getPortType(
  node: CanvasNodeData | undefined,
  portName: string,
  direction: 'in' | 'out',
  specs: Record<string, NodeSpec>,
): PortType | null {
  if (!node) return null;
  const spec = specs[node.type];
  if (!spec) return null;
  const list = direction === 'in' ? spec.inputs : spec.outputs;
  const found = list.find((p) => p.name === portName);
  return found ? found.type : null;
}

export function canConnect(
  nodes: CanvasNodeData[],
  edges: CanvasEdgeData[],
  specs: Record<string, NodeSpec>,
  sourceId: string,
  sourcePort: string,
  targetId: string,
  targetPort: string,
): boolean {
  if (!sourceId || !targetId || sourceId === targetId) return false;
  const srcNode = nodes.find((n) => n.id === sourceId);
  const dstNode = nodes.find((n) => n.id === targetId);
  if (!srcNode || !dstNode) return false;
  const srcSpec = specs[srcNode.type];
  const dstSpec = specs[dstNode.type];
  if (!srcSpec || !dstSpec) return false;

  const outPort = srcSpec.outputs.find((p) => p.name === sourcePort);
  const inPort = dstSpec.inputs.find((p) => p.name === targetPort);
  if (!outPort || !inPort) return false;

  // Strict port type match — silent refusal on mismatch (spec section 5.2)
  if (outPort.type !== inPort.type) return false;

  // Duplicate exact edge check
  if (edges.some((e) => e.source === sourceId && e.source_port === sourcePort && e.target === targetId && e.target_port === targetPort)) {
    return false;
  }

  // Multi-input max check (up to 5 cables)
  if (inPort.multi) {
    const count = edges.filter((e) => e.target === targetId && e.target_port === targetPort).length;
    if (count >= (inPort.max || 5)) return false;
  }

  // Cycle refusal
  if (wouldCreateCycle(edges, sourceId, targetId)) return false;

  return true;
}

export function getDownstreamNodeIds(edges: CanvasEdgeData[], startIds: string[]): Set<string> {
  const adj = new Map<string, string[]>();
  for (const e of edges) {
    const list = adj.get(e.source) ?? [];
    list.push(e.target);
    adj.set(e.source, list);
  }
  const visited = new Set<string>();
  const queue = [...startIds];
  while (queue.length > 0) {
    const cur = queue.shift()!;
    for (const nxt of adj.get(cur) ?? []) {
      if (!visited.has(nxt)) {
        visited.add(nxt);
        queue.push(nxt);
      }
    }
  }
  return visited;
}

export function getSelectedAssetId(node: CanvasNodeData | undefined): string | null {
  if (!node || !node.history.length) return null;
  const idx = node.selected_history >= 0 && node.selected_history < node.history.length
    ? node.selected_history
    : node.history.length - 1;
  return node.history[idx] ?? null;
}

export function getInputAssetKinds(
  node: CanvasNodeData,
  nodes: CanvasNodeData[],
  edges: CanvasEdgeData[],
  assets: Record<string, AssetRecord>,
): Record<string, string | null> {
  const kinds: Record<string, string | null> = {};
  for (const e of edges) {
    if (e.target !== node.id) continue;
    const src = nodes.find((n) => n.id === e.source);
    const aid = getSelectedAssetId(src);
    if (aid && assets[aid]) {
      kinds[e.target_port] = assets[aid].kind;
    }
  }
  return kinds;
}

export function evaluateCondition(
  cond: ConditionSpec | null | undefined,
  props: Record<string, unknown>,
  inputKinds: Record<string, string | null>,
): boolean {
  if (!cond) return true;
  if (cond.props) {
    for (const [k, expected] of Object.entries(cond.props)) {
      const actual = props[k];
      if (Array.isArray(expected)) {
        if (!expected.includes(actual)) return false;
      } else if (actual !== expected) {
        return false;
      }
    }
  }
  if (cond.input_kind_in) {
    const k = inputKinds[cond.input_kind_in.port];
    if (!k || !cond.input_kind_in.kinds.includes(k)) return false;
  }
  if (cond.input_kind_not_in) {
    const k = inputKinds[cond.input_kind_not_in.port];
    if (!k || cond.input_kind_not_in.kinds.includes(k)) return false;
  }
  return true;
}

export function getMissingInputs(
  node: CanvasNodeData,
  spec: NodeSpec | undefined,
  nodes: CanvasNodeData[],
  edges: CanvasEdgeData[],
): string[] {
  if (!spec || !spec.runnable) return [];
  const incoming = edges.filter((e) => e.target === node.id);

  const isPortReady = (portName: string): boolean => {
    const port = spec.inputs.find((p) => p.name === portName);
    if (!port) return false;
    const matching = incoming.filter((e) => e.target_port === portName);
    if (matching.length === 0) return false;
    return matching.some((e) => {
      const src = nodes.find((n) => n.id === e.source);
      if (!src) return false;
      if (port.type === 'text') {
        const txt = String(src.properties?.text ?? '').trim();
        return txt.length > 0;
      }
      return getSelectedAssetId(src) !== null;
    });
  };

  const missing: string[] = [];
  for (const port of spec.inputs) {
    if (!port.optional && !isPortReady(port.name)) {
      missing.push(port.label);
    }
  }
  if (spec.require_any && spec.require_any.length > 0) {
    const anyReady = spec.require_any.some((p) => isPortReady(p));
    if (!anyReady) {
      const labels = spec.require_any
        .map((p) => spec.inputs.find((sp) => sp.name === p)?.label ?? p)
        .join(' or ');
      missing.push(labels);
    }
  }
  return missing;
}

export function extractLibraryReferences(
  texts: string[],
  library: LibraryEntry[],
): string[] {
  const byHandle = new Map(library.map((e) => [e.handle.toLowerCase(), e]));
  const refs: string[] = [];
  const seen = new Set<string>();
  const re = /@([a-z0-9][a-z0-9_-]{0,47})\b/gi;
  for (const t of texts) {
    let m: RegExpExecArray | null;
    while ((m = re.exec(t)) !== null) {
      const entry = byHandle.get(m[1].toLowerCase());
      if (entry) {
        for (const aid of entry.reference_asset_ids) {
          if (!seen.has(aid)) {
            seen.add(aid);
            refs.push(aid);
          }
        }
      }
    }
  }
  return refs;
}
