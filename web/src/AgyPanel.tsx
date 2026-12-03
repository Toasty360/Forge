import React, { useEffect, useRef, useState } from 'react';
import { ArrowRight, ArrowUp, Loader2, Square, Wrench } from 'lucide-react';
import type { AgyModelInfo, AgyState } from './types';

interface AgyPanelProps {
  agy: AgyState;
  models: AgyModelInfo[];
  selectedAsset: string;
  onSend: (prompt: string, model: string) => void;
  onStop: () => void;
}

export const AgyPanel: React.FC<AgyPanelProps> = ({
  agy,
  models,
  selectedAsset,
  onSend,
  onStop,
}) => {
  const [input, setInput] = useState('');
  const [model, setModel] = useState(agy.model || 'gemini-4-neon-high');
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (agy.model) setModel(agy.model);
  }, [agy.model]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [agy.messages]);

  const submit = () => {
    const txt = input.trim();
    if (!txt || agy.busy) return;
    setInput('');
    onSend(txt, model);
  };

  const assetLabel = selectedAsset || 'this asset';

  const starters = [
    {
      title: `Check "${assetLabel}" for Roblox safety`,
      prompt: `Capture the front and back views of "${assetLabel}" using forge_capture_viewport, inspect both images visually for Roblox moderation safety (fully covered, no gore, nothing suggestive), check Normals mode for flipped faces, and tell me if it is ready for Roblox.`,
    },
    {
      title: `Optimize & rig "${assetLabel}"`,
      prompt: `Optimize "${assetLabel}" under 19,000 triangles for Roblox and rig it with R15 heat weights, then let me know when the job finishes.`,
    },
    {
      title: `Upload "${assetLabel}" to Roblox Studio`,
      prompt: `Stage the best fitted or skinned model of "${assetLabel}" into assets/import/, upload it to Roblox via open_cloud_invoke, insert it into Roblox Studio, verify its PivotOffset, and return the asset ID.`,
    },
  ];

  return (
    <div className="agy-body">
      <div className="agy-thread">
        {agy.messages.length === 0 ? (
          <div className="agy-welcome">
            <div>
              <div className="agy-welcome-title">What would you like to build?</div>
              <div className="agy-welcome-sub" style={{ marginTop: 6 }}>
                Ask AGY in plain English. It can generate concept art, sculpt and paint 3D models, inspect front and back angles, rig R15 bones, and upload directly to Roblox Studio.
              </div>
            </div>

            <div className="starter-list">
              {starters.map((s) => (
                <button
                  key={s.title}
                  className="starter-card"
                  disabled={agy.busy || !agy.available}
                  onClick={() => onSend(s.prompt, model)}
                >
                  <span>{s.title}</span>
                  <ArrowRight size={13} color="rgba(255,255,255,0.4)" />
                </button>
              ))}
            </div>
          </div>
        ) : (
          agy.messages.map((msg) => (
            <div key={msg.id} className={`msg-bubble ${msg.role}`}>
              {msg.tools && msg.tools.length > 0 && (
                <div className="tool-pills">
                  {msg.tools.map((t, i) => (
                    <span key={i} className={`tool-pill ${t.state === 'ACTIVE' ? 'active' : ''}`}>
                      {t.state === 'ACTIVE' ? <Loader2 size={10} className="spin" /> : <Wrench size={10} />}
                      {t.name}
                    </span>
                  ))}
                </div>
              )}
              <div className="msg-content">
                {msg.text || (msg.status === 'streaming' ? 'Thinking…' : '')}
              </div>
            </div>
          ))
        )}
        <div ref={endRef} />
      </div>

      <div className="agy-input-area">
        <div className="composer-box">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                submit();
              }
            }}
            placeholder="Ask AGY to create, paint, rig, or send to Roblox…"
          />
          <div className="composer-footer">
            <select
              className="model-select"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              title="Choose model"
            >
              {(models.length > 0
                ? models
                : [
                    { id: 'gemini-4-neon-high', label: 'Gemini 4 Neon (High)' },
                    { id: 'gemini-4-carbon-medium', label: 'Gemini 4 Carbon' },
                    { id: 'claude-sonnet-5-5-high', label: 'Claude Sonnet 5.5' },
                  ]
              ).map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>

            {agy.busy ? (
              <button className="mac-btn danger" style={{ height: 28, padding: '0 10px' }} onClick={onStop}>
                <Square size={10} /> Stop
              </button>
            ) : (
              <button
                className="mac-btn primary icon-only"
                style={{ borderRadius: '50%' }}
                disabled={!input.trim() || !agy.available}
                onClick={submit}
                title="Send message"
              >
                <ArrowUp size={14} />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
