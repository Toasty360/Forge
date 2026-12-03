import React, { useRef, useState } from 'react';
import { ReactFlowProvider } from '@xyflow/react';
import { ForgeCanvas } from './canvas/ForgeCanvas';
import { HomePicker } from './panels/HomePicker';
import { JobDock } from './panels/JobDock';
import { LeftPanel } from './panels/LeftPanel';
import { CommentModal, JobLogModal } from './panels/Overlays';
import { PropertiesPanel } from './panels/PropertiesPanel';
import { SettingsModal } from './panels/SettingsModal';
import { TopBar } from './panels/TopBar';
import { ForgeProvider, useForge } from './store/useForgeStore';
import { CompareView } from './viewer/CompareView';
import { FullscreenViewer } from './viewer/FullscreenViewer';

const ForgeShell: React.FC = () => {
  const { ready, engineOnline, toast } = useForge();
  const [leftWidth, setLeftWidth] = useState(240);
  const [rightWidth, setRightWidth] = useState(300);
  const [leftTab, setLeftTab] = useState<'gallery' | 'library' | 'templates'>('gallery');
  const [highlightedAssetId, setHighlightedAssetId] = useState<string | null>(null);
  const dragging = useRef<'left' | 'right' | null>(null);

  const startResize = (side: 'left' | 'right') => (e: React.MouseEvent) => {
    e.preventDefault();
    dragging.current = side;
    const onMove = (ev: MouseEvent) => {
      if (dragging.current === 'left') {
        setLeftWidth(Math.max(200, Math.min(320, ev.clientX)));
      } else if (dragging.current === 'right') {
        setRightWidth(Math.max(260, Math.min(380, window.innerWidth - ev.clientX)));
      }
    };
    const onUp = () => {
      dragging.current = null;
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };

  if (!ready) {
    return (
      <div style={{ width: '100%', height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-secondary)' }}>
        Connecting to Forge engine…
      </div>
    );
  }

  if (!engineOnline) {
    return (
      <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 10 }}>
        <strong style={{ color: 'var(--error)' }}>Forge engine sidecar is not running</strong>
        <span className="mono" style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
          Start it with: uv run python -m engine.main --port 47822
        </span>
      </div>
    );
  }

  return (
    <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
      <TopBar />

      <div style={{ flex: 1, display: 'flex', minHeight: 0, overflow: 'hidden' }}>
        <LeftPanel
          width={leftWidth}
          activeTab={leftTab}
          setActiveTab={setLeftTab}
          highlightedAssetId={highlightedAssetId}
        />
        <div
          onMouseDown={startResize('left')}
          style={{ width: 4, cursor: 'col-resize', background: 'transparent', flexShrink: 0 }}
        />

        <ReactFlowProvider>
          <ForgeCanvas
            onLocateAssetInGallery={(aid) => {
              setLeftTab('gallery');
              setHighlightedAssetId(aid);
              window.setTimeout(() => setHighlightedAssetId(null), 2500);
            }}
          />
        </ReactFlowProvider>

        <div
          onMouseDown={startResize('right')}
          style={{ width: 4, cursor: 'col-resize', background: 'transparent', flexShrink: 0 }}
        />
        <PropertiesPanel width={rightWidth} />
      </div>

      <JobDock />

      <HomePicker />
      <SettingsModal />
      <FullscreenViewer />
      <CompareView />
      <JobLogModal />
      <CommentModal />

      {toast && (
        <div
          style={{
            position: 'fixed',
            bottom: 44,
            left: '50%',
            transform: 'translateX(-50%)',
            zIndex: 200,
            background: 'var(--bg-nodeHeader)',
            border: '1px solid var(--border-default)',
            borderRadius: 8,
            padding: '8px 14px',
            boxShadow: '0 10px 28px rgba(0,0,0,0.6)',
            fontSize: 12,
          }}
        >
          {toast}
        </div>
      )}
    </div>
  );
};

export const App: React.FC = () => (
  <ForgeProvider>
    <ForgeShell />
  </ForgeProvider>
);

export default App;
