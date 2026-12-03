import type { CanvasEdgeData, CanvasNodeData, NodeSpec } from '../types';

const H_GAP = 80; // spec section 5.4: 80 px horizontal gap
const V_GAP = 40; // spec section 5.4: 40 px vertical gap
const EST_NODE_HEIGHT = 210;

/**
 * Shift+A auto-arrange: lays out the graph left-to-right in topological layers
 * with 80 px horizontal gap and 40 px vertical gap.
 */
export function autoArrangeNodes(
  nodes: CanvasNodeData[],
  edges: CanvasEdgeData[],
  specs: Record<string, NodeSpec>,
): CanvasNodeData[] {
  if (nodes.length === 0) return nodes;

  const nodeIds = new Set(nodes.map((n) => n.id));
  const indeg = new Map<string, number>();
  const adj = new Map<string, string[]>();
  const layer = new Map<string, number>();

  for (const n of nodes) {
    indeg.set(n.id, 0);
    adj.set(n.id, []);
    layer.set(n.id, 0);
  }

  for (const e of edges) {
    if (nodeIds.has(e.source) && nodeIds.has(e.target) && e.source !== e.target) {
      adj.get(e.source)!.push(e.target);
      indeg.set(e.target, (indeg.get(e.target) ?? 0) + 1);
    }
  }

  // Kahn's topological layering
  const queue: string[] = [];
  for (const n of nodes) {
    if ((indeg.get(n.id) ?? 0) === 0) queue.push(n.id);
  }
  const visited = new Set<string>();
  while (queue.length > 0) {
    const u = queue.shift()!;
    visited.add(u);
    const lu = layer.get(u) ?? 0;
    for (const v of adj.get(u) ?? []) {
      layer.set(v, Math.max(layer.get(v) ?? 0, lu + 1));
      const d = (indeg.get(v) ?? 1) - 1;
      indeg.set(v, d);
      if (d === 0) queue.push(v);
    }
  }

  // Group nodes by layer
  const columns = new Map<number, CanvasNodeData[]>();
  for (const n of nodes) {
    const col = layer.get(n.id) ?? 0;
    const list = columns.get(col) ?? [];
    list.push(n);
    columns.set(col, list);
  }

  const sortedCols = Array.from(columns.keys()).sort((a, b) => a - b);
  const positions = new Map<string, { x: number; y: number }>();

  let curX = 40;
  for (const col of sortedCols) {
    const colNodes = columns.get(col)!;
    // Preserve relative vertical ordering from previous positions
    colNodes.sort((a, b) => a.position.y - b.position.y);
    let maxW = 240;
    let curY = 40;
    for (const n of colNodes) {
      const w = specs[n.type]?.width ?? 260;
      if (w > maxW) maxW = w;
      positions.set(n.id, { x: Math.round(curX), y: Math.round(curY) });
      curY += EST_NODE_HEIGHT + V_GAP;
    }
    curX += maxW + H_GAP;
  }

  return nodes.map((n) => {
    const pos = positions.get(n.id);
    return pos ? { ...n, position: pos } : n;
  });
}
