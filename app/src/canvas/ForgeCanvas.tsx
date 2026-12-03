import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  ReactFlow,
  useReactFlow,
  type Connection,
  type Edge,
  type Node,
  type NodeChange,
  type EdgeChange,
  type OnSelectionChangeParams,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { NODE_TYPES } from '../nodes/nodeRegistry';
import { useForge } from '../store/useForgeStore';
import { PORT_COLOURS, type PortSpec } from '../types';
import { AddNodeMenu, type AddMenuMode } from './AddNodeMenu';
import { canConnect, getPortType } from './edges';

interface Props {
  onLocateAssetInGallery: (assetId: string) => void;
}

export const ForgeCanvas: React.FC<Props> = ({ onLocateAssetInGallery }) => {
  const {
    canvas,
    specs,
    specList,
    selectedNodeIds,
    selectedEdgeIds,
    setSelectedNodeIds,
    setSelectedEdgeIds,
    addNode,
    addNodeFromPort,
    connectPorts,
    removeEdges,
    removeNodes,
    moveNodes,
    runBatch,
    groupSelection,
    autoArrange,
    undo,
    redo,
    setViewport,
    importFilesOnCanvas,
    locateRequest,
    viewer,
    setViewer,
    compare,
    setCompare,
    settingsOpen,
    setSettingsOpen,
    homeOpen,
    setHomeOpen,
    logJobId,
    setLogJobId,
    commentNodeId,
    setCommentNodeId,
  } = useForge();

  const rf = useReactFlow();
  const wrapperRef = useRef<HTMLDivElement>(null);
  const [menu, setMenu] = useState<AddMenuMode | null>(null);
  const [altDown, setAltDown] = useState(false);
  const [spaceDown, setSpaceDown] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const lastMouse = useRef<{ x: number; y: number }>({ x: 400, y: 300 });
  const dragPositions = useRef<Map<string, { x: number; y: number }>>(new Map());

  const handleOpenPortMenu = useCallback((sourceNodeId: string, port: PortSpec, clientX: number, clientY: number) => {
    setMenu({
      kind: 'port',
      screenX: clientX + 12,
      screenY: clientY - 12,
      sourceNodeId,
      sourcePort: port.name,
      portType: port.type,
    });
  }, []);

  // Build React Flow nodes (groups + visible nodes)
  const flowNodes: Node[] = useMemo(() => {
    if (!canvas) return [];
    const collapsedNodeIds = new Set<string>();
    const groupNodes: Node[] = [];

    for (const g of canvas.groups) {
      const members = canvas.nodes.filter((n) => g.node_ids.includes(n.id));
      if (members.length === 0) continue;
      if (g.collapsed) {
        members.forEach((m) => collapsedNodeIds.add(m.id));
      }
      const minX = Math.min(...members.map((m) => m.position.x)) - 24;
      const minY = Math.min(...members.map((m) => m.position.y)) - 44;
      const maxX = Math.max(...members.map((m) => m.position.x + (specs[m.type]?.width ?? 260))) + 24;
      const maxY = Math.max(...members.map((m) => m.position.y + 220)) + 24;
      groupNodes.push({
        id: g.id,
        type: 'group',
        position: { x: minX, y: minY },
        data: { group: g, width: Math.max(280, maxX - minX), height: Math.max(180, maxY - minY) },
        selectable: false,
        draggable: false,
        zIndex: -1,
      });
    }

    const regularNodes: Node[] = canvas.nodes
      .filter((n) => !collapsedNodeIds.has(n.id))
      .map((n) => ({
        id: n.id,
        type: n.type in NODE_TYPES ? n.type : 'text_prompt',
        position: n.position,
        selected: selectedNodeIds.includes(n.id),
        data: {
          node: n,
          onOpenPortMenu: handleOpenPortMenu,
          onLocateAssetInGallery,
        },
      }));

    return [...groupNodes, ...regularNodes];
  }, [canvas, handleOpenPortMenu, onLocateAssetInGallery, selectedNodeIds, specs]);

  const flowEdges: Edge[] = useMemo(() => {
    if (!canvas) return [];
    const hidden = new Set<string>();
    for (const g of canvas.groups) {
      if (g.collapsed) g.node_ids.forEach((id) => hidden.add(id));
    }
    return canvas.edges
      .filter((e) => !hidden.has(e.source) && !hidden.has(e.target))
      .map((e) => {
        const srcNode = canvas.nodes.find((n) => n.id === e.source);
        const portType = getPortType(srcNode, e.source_port, 'out', specs) ?? 'image';
        return {
          id: e.id,
          source: e.source,
          sourceHandle: e.source_port,
          target: e.target,
          targetHandle: e.target_port,
          selected: selectedEdgeIds.includes(e.id),
          style: { stroke: PORT_COLOURS[portType], strokeWidth: 2 },
        };
      });
  }, [canvas, selectedEdgeIds, specs]);

  // Locate node request from Gallery
  useEffect(() => {
    if (!locateRequest || !canvas) return;
    const node = canvas.nodes.find((n) => n.id === locateRequest.nodeId);
    if (!node) return;
    const w = specs[node.type]?.width ?? 260;
    rf.setCenter(node.position.x + w / 2, node.position.y + 90, { zoom: 1.0, duration: 350 });
  }, [locateRequest, canvas, rf, specs]);

  // Keyboard shortcuts (spec section 5.5)
  useEffect(() => {
    const isTypingTarget = (el: EventTarget | null) => {
      if (!(el instanceof HTMLElement)) return false;
      const tag = el.tagName;
      return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
    };

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Alt') setAltDown(true);
      if (e.code === 'Space' && !isTypingTarget(e.target)) {
        setSpaceDown(true);
      }

      if (e.key === 'Escape') {
        if (menu) setMenu(null);
        else if (viewer) setViewer(null);
        else if (compare) setCompare(null);
        else if (commentNodeId) setCommentNodeId(null);
        else if (logJobId) setLogJobId(null);
        else if (settingsOpen) setSettingsOpen(false);
        else if (homeOpen && canvas) setHomeOpen(false);
        return;
      }

      if (isTypingTarget(e.target)) return;

      const mod = e.metaKey || e.ctrlKey;

      if (e.key === '/' && !mod) {
        e.preventDefault();
        const rect = wrapperRef.current?.getBoundingClientRect();
        const sx = lastMouse.current.x || (rect ? rect.left + rect.width / 2 : window.innerWidth / 2);
        const sy = lastMouse.current.y || (rect ? rect.top + rect.height / 2 : window.innerHeight / 2);
        const flowPos = rf.screenToFlowPosition({ x: sx, y: sy });
        setMenu({ kind: 'search', screenX: sx, screenY: sy, flowPos });
        return;
      }

      if (mod && e.key === 'Enter') {
        e.preventDefault();
        if (selectedNodeIds.length > 0) void runBatch(selectedNodeIds);
        return;
      }

      if (mod && e.key.toLowerCase() === 'g') {
        e.preventDefault();
        groupSelection();
        return;
      }

      if (e.shiftKey && !mod && e.key.toLowerCase() === 'a') {
        e.preventDefault();
        autoArrange();
        return;
      }

      if (!mod && !e.shiftKey && e.key.toLowerCase() === 'c') {
        if (selectedNodeIds.length === 1) {
          e.preventDefault();
          setCommentNodeId(selectedNodeIds[0]);
        }
        return;
      }

      if (mod && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        if (e.shiftKey) redo();
        else undo();
        return;
      }

      if (mod && e.key.toLowerCase() === 'a') {
        e.preventDefault();
        if (canvas) setSelectedNodeIds(canvas.nodes.map((n) => n.id));
        return;
      }

      if (e.key === 'Delete' || e.key === 'Backspace') {
        if (selectedNodeIds.length > 0 || selectedEdgeIds.length > 0) {
          e.preventDefault();
          if (selectedEdgeIds.length > 0) removeEdges(selectedEdgeIds);
          if (selectedNodeIds.length > 0) removeNodes(selectedNodeIds);
        }
      }
    };

    const onKeyUp = (e: KeyboardEvent) => {
      if (e.key === 'Alt') setAltDown(false);
      if (e.code === 'Space') setSpaceDown(false);
    };

    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('keyup', onKeyUp);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('keyup', onKeyUp);
    };
  }, [
    autoArrange,
    canvas,
    commentNodeId,
    compare,
    groupSelection,
    homeOpen,
    logJobId,
    menu,
    redo,
    removeEdges,
    removeNodes,
    rf,
    runBatch,
    selectedEdgeIds,
    selectedNodeIds,
    setCommentNodeId,
    setCompare,
    setHomeOpen,
    setLogJobId,
    setSelectedNodeIds,
    setSettingsOpen,
    setViewer,
    settingsOpen,
    undo,
    viewer,
  ]);

  const onNodesChange = useCallback(
    (changes: NodeChange[]) => {
      const liveMoves: Array<{ id: string; position: { x: number; y: number } }> = [];
      let finishedDrag = false;
      for (const ch of changes) {
        if (ch.type === 'position' && ch.position) {
          dragPositions.current.set(ch.id, ch.position);
          liveMoves.push({ id: ch.id, position: ch.position });
          if (ch.dragging === false) finishedDrag = true;
        }
      }
      if (liveMoves.length > 0) {
        moveNodes(liveMoves, finishedDrag);
        if (finishedDrag) dragPositions.current.clear();
      }
    },
    [moveNodes],
  );

  const onEdgesChange = useCallback(
    (changes: EdgeChange[]) => {
      const removed = changes.filter((c) => c.type === 'remove').map((c) => c.id);
      if (removed.length > 0) removeEdges(removed);
    },
    [removeEdges],
  );

  const onSelectionChange = useCallback(
    ({ nodes, edges }: OnSelectionChangeParams) => {
      setSelectedNodeIds(nodes.filter((n) => n.type !== 'group').map((n) => n.id));
      setSelectedEdgeIds(edges.map((e) => e.id));
    },
    [setSelectedEdgeIds, setSelectedNodeIds],
  );

  const isValidConnection = useCallback(
    (conn: Edge | Connection) => {
      if (!canvas || !conn.source || !conn.target || !conn.sourceHandle || !conn.targetHandle) return false;
      return canConnect(canvas.nodes, canvas.edges, specs, conn.source, conn.sourceHandle, conn.target, conn.targetHandle);
    },
    [canvas, specs],
  );

  const onConnect = useCallback(
    (conn: Connection) => {
      if (!conn.source || !conn.target || !conn.sourceHandle || !conn.targetHandle) return;
      connectPorts(conn.source, conn.sourceHandle, conn.target, conn.targetHandle);
    },
    [connectPorts],
  );

  const onPaneContextMenu = useCallback(
    (e: MouseEvent | React.MouseEvent) => {
      e.preventDefault();
      const flowPos = rf.screenToFlowPosition({ x: e.clientX, y: e.clientY });
      setMenu({ kind: 'context', screenX: e.clientX, screenY: e.clientY, flowPos });
    },
    [rf],
  );

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragOver(false);
      const files = Array.from(e.dataTransfer.files);
      if (files.length === 0) return;
      const flowPos = rf.screenToFlowPosition({ x: e.clientX, y: e.clientY });
      void importFilesOnCanvas(files, flowPos);
    },
    [importFilesOnCanvas, rf],
  );

  return (
    <div
      ref={wrapperRef}
      style={{
        flex: 1,
        position: 'relative',
        height: '100%',
        outline: dragOver ? '2px dashed var(--accent)' : 'none',
        outlineOffset: -4,
      }}
      onMouseMove={(e) => {
        lastMouse.current = { x: e.clientX, y: e.clientY };
      }}
      onDragOver={(e) => {
        e.preventDefault();
        if (!dragOver) setDragOver(true);
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={onDrop}
    >
      <ReactFlow
        nodes={flowNodes}
        edges={flowEdges}
        nodeTypes={NODE_TYPES}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onSelectionChange={onSelectionChange}
        isValidConnection={isValidConnection}
        onConnect={onConnect}
        onPaneContextMenu={onPaneContextMenu}
        onDoubleClick={(e) => {
          if ((e.target as HTMLElement).classList.contains('react-flow__pane')) {
            rf.fitView({ padding: 0.2, duration: 300 });
          }
        }}
        onMoveEnd={(_e, vp) => setViewport(vp)}
        minZoom={0.2}
        maxZoom={2.0}
        snapToGrid={altDown}
        snapGrid={[20, 20]}
        panOnDrag={spaceDown ? [0, 1] : [1]}
        selectionOnDrag={!spaceDown}
        zoomOnDoubleClick={false}
        deleteKeyCode={null}
        fitView
        fitViewOptions={{ padding: 0.2 }}
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="#2c2c2e" />
        <Controls position="bottom-left" showInteractive={false} />
        <MiniMap
          position="bottom-right"
          nodeColor={(n) => {
            if (n.type === 'group') return 'rgba(255,255,255,0.08)';
            if (n.type === 'note') return '#6b5b28';
            return '#3a3a3c';
          }}
          maskColor="rgba(20, 20, 20, 0.72)"
        />
      </ReactFlow>

      {menu && (
        <AddNodeMenu
          mode={menu}
          specs={specList}
          onClose={() => setMenu(null)}
          onPick={(nodeType) => {
            if (menu.kind === 'port') {
              addNodeFromPort(menu.sourceNodeId, menu.sourcePort, nodeType);
            } else {
              addNode(nodeType, menu.flowPos);
            }
            setMenu(null);
          }}
        />
      )}
    </div>
  );
};
