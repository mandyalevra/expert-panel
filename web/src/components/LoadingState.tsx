import { AGENTS, AGENT_BY_ID, type AgentId } from '../data/agents';
import type { AgentResponse, AgentStatus } from '../types';
import { Sticker } from './Sticker';

interface Props {
  agentsActive: Record<AgentId, boolean>;
  agentStatuses: Partial<Record<AgentId, AgentStatus>>;
  responses: Partial<Record<AgentId, AgentResponse>>;
  invokedAgents: AgentId[] | null;
}

const STATUS_LABEL: Record<AgentStatus, string> = {
  queued: 'queued',
  thinking: 'retrieving context',
  streaming: 'streaming',
  done: 'ready',
};

export function LoadingState({ agentsActive, agentStatuses, responses, invokedAgents }: Props) {
  // Once routing has happened, prefer the agents the backend actually invoked.
  // Until then, show the sidebar-active set as a placeholder.
  const ids = invokedAgents
    ? invokedAgents
    : AGENTS.map((a) => a.id).filter((id) => agentsActive[id]);
  const total = ids.length;
  const doneCount = ids.filter((id) => agentStatuses[id] === 'done').length;
  const pct = total === 0 ? 0 : Math.round((doneCount / total) * 100);

  return (
    <div>
      <div className="loading-bar">
        <div style={{ width: `${pct}%` }} />
      </div>
      <div className="agent-grid">
        {ids.map((id) => {
          const meta = AGENT_BY_ID[id];
          const status = agentStatuses[id] || 'queued';
          const response = responses[id];
          return (
            <div key={id} className="agent-col">
              <div className="agent-col-head">
                <Sticker agent={meta} small />
                <div className={`status-pill ${status}`}>
                  <span className="dot" />
                  {STATUS_LABEL[status]}
                </div>
              </div>
              {status === 'done' && response ? (
                <>
                  <div className="agent-summary">"{response.perspective}"</div>
                  <div className="agent-meta">
                    <span>{response.claims.length} claims</span>
                    <span>{response.key_findings.length} findings</span>
                  </div>
                </>
              ) : (
                <div className="agent-col-body">
                  {status === 'queued' && <p>queued…</p>}
                  {status === 'thinking' && <p>analyzing through {meta.name.toLowerCase()} lens…</p>}
                  {status === 'streaming' && (
                    <>
                      <p>extracting claims from context…</p>
                      <p>identifying confidence levels…</p>
                      <p>
                        <span style={{ borderRight: '2px solid currentColor', animation: 'pulse 0.8s infinite' }}>{' '}</span>
                      </p>
                    </>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
