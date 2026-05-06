import type { AgentMeta } from '../data/agents';

interface Props {
  agent: AgentMeta;
  active?: boolean;
  small?: boolean;
  delayMs?: number;
}

export function Sticker({ agent, active = true, small = false, delayMs }: Props) {
  const cls = ['sticker', agent.color];
  if (!active) cls.push('flat');
  if (small) cls.push('small');
  return (
    <div
      className={cls.join(' ')}
      style={delayMs !== undefined ? { animationDelay: `${delayMs}ms` } : undefined}
    >
      <span className="glyph">{agent.glyph}</span>
      <span>{agent.name}</span>
    </div>
  );
}
