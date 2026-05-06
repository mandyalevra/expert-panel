import { AGENTS, type AgentId } from '../data/agents';
import type { Mode } from '../types';
import { Sticker } from './Sticker';

interface Props {
  mode: Mode;
  setMode: (m: Mode) => void;
  agentsActive: Record<AgentId, boolean>;
  toggleAgent: (id: AgentId) => void;
  useLiveSearch: boolean;
  setUseLiveSearch: (v: boolean) => void;
}

const MODES: { id: Mode; label: string; glyph: string }[] = [
  { id: 'document', label: 'Upload a document', glyph: '+' },
  { id: 'search', label: 'Use live search', glyph: '∿' },
];

export function Sidebar(props: Props) {
  const activeCount = Object.values(props.agentsActive).filter(Boolean).length;

  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-glyphs">
          <span>◐</span>
          <span>$</span>
          <span>§</span>
        </div>
        <div className="brand-name">The Expert Panel</div>
        <div className="brand-version">multi-agent briefing v0.4</div>
      </div>

      <div className="sidebar-section">
        <h6>Mode</h6>
        {MODES.map((m) => (
          <div key={m.id}>
            <button
              className={`mode-row ${props.mode === m.id ? 'active' : ''}`}
              onClick={() => props.setMode(m.id)}
            >
              <span className="mode-glyph">{m.glyph}</span>
              <span>{m.label}</span>
            </button>
            {props.mode === m.id && m.id === 'search' && (
              <div className="mode-extra">Live search enabled</div>
            )}
          </div>
        ))}
      </div>

      <div className="sidebar-section">
        <h6>Panel ({activeCount}/5)</h6>
        {AGENTS.map((a) => {
          const on = props.agentsActive[a.id];
          const wouldDropBelowMin = on && activeCount <= 2;
          return (
            <button
              key={a.id}
              className={`agent-toggle ${on ? 'on' : ''}`}
              disabled={wouldDropBelowMin}
              onClick={() => props.toggleAgent(a.id)}
              title={wouldDropBelowMin ? 'minimum 2 agents required' : ''}
            >
              <Sticker agent={a} active={on} small />
              <span className="status">{on ? 'on' : 'off'}</span>
            </button>
          );
        })}
      </div>

      <div className="sidebar-footer">
        faithfulness eval: on
        <br />
        contradiction check: on
        <br />
        retrieval k: 10
      </div>
    </aside>
  );
}
