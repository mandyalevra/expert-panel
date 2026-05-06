import { AGENTS, AGENT_BY_ID, type AgentId } from '../data/agents';
import type { RoutingDecision } from '../types';
import { Sticker } from './Sticker';

interface Props {
  routing: RoutingDecision;
  agentsActive: Record<AgentId, boolean>;
}

export function RoutingCard({ routing, agentsActive }: Props) {
  const wired = AGENTS.map((a) => a.id);
  const invokedActive = (routing.agents_to_invoke || [])
    .filter((id): id is AgentId => wired.includes(id as AgentId))
    .filter((id) => agentsActive[id]);
  const invokedToShow = invokedActive.length >= 2 ? invokedActive : wired.filter((id) => agentsActive[id]).slice(0, 2);

  return (
    <div className="routing-card">
      <div className="routing-row">
        <span className="key">Mode</span>
        <span style={{ color: 'var(--accent)', fontFamily: 'var(--font-mono)', textTransform: 'uppercase', fontSize: 11 }}>
          {routing.input_mode}
        </span>
        <span className="key" style={{ marginLeft: 12 }}>Domain</span>
        <span>{routing.domain}</span>
      </div>
      <div className="routing-q">"{routing.primary_question}"</div>
      <div className="routing-row">
        <span className="key">Convening</span>
        <div className="routing-stickers">
          {invokedToShow.map((id) => (
            <Sticker key={id} agent={AGENT_BY_ID[id]} small />
          ))}
        </div>
      </div>
    </div>
  );
}
