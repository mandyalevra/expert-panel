// Agent metadata from the design handoff. Order matches the sticker row.
export type AgentId = 'engineer' | 'finance' | 'policy' | 'academia' | 'tech';
export type StickerColor = 'peach' | 'mint' | 'lavender' | 'butter' | 'rose';

export interface AgentMeta {
  id: AgentId;
  name: string;
  title: string;
  glyph: string;
  color: StickerColor;
  blurb: string;
}

export const AGENTS: AgentMeta[] = [
  {
    id: 'engineer',
    name: 'Engineer',
    title: 'Senior Technical Systems',
    glyph: '◐',
    color: 'peach',
    blurb: 'How things actually work, where they break, and what the technology can and cannot do.',
  },
  {
    id: 'finance',
    name: 'Finance',
    title: 'Investment & Economics',
    glyph: '$',
    color: 'mint',
    blurb: 'Markets, capital, unit economics, who wins and who loses.',
  },
  {
    id: 'policy',
    name: 'Policy',
    title: 'Government & Regulatory',
    glyph: '§',
    color: 'lavender',
    blurb: 'Regulations, legislation, compliance, intervention tradeoffs.',
  },
  {
    id: 'academia',
    name: 'Academia',
    title: 'Research & Evidence',
    glyph: '∆',
    color: 'butter',
    blurb: 'Peer-reviewed evidence, what is well-established versus contested.',
  },
  {
    id: 'tech',
    name: 'Tech',
    title: 'Industry & Strategy',
    glyph: '◇',
    color: 'rose',
    blurb: 'Competitive landscape, named players, adoption curves, ecosystem.',
  },
];

export const AGENT_BY_ID: Record<AgentId, AgentMeta> = Object.fromEntries(
  AGENTS.map((a) => [a.id, a])
) as Record<AgentId, AgentMeta>;

// Map response.agent_name strings the backend emits back to our AgentId.
// Backend names vary because each LLM call can produce minor name drift.
const NAME_TOKENS: Record<AgentId, string[]> = {
  engineer: ['engineer', 'technical', 'systems'],
  finance: ['finance', 'investment', 'analyst', 'economist', 'economic'],
  policy: ['policy', 'regulatory', 'government'],
  academia: ['academia', 'research', 'scientist', 'evidence'],
  tech: ['tech', 'strategist', 'industry'],
};

export function inferAgentId(name: string): AgentId {
  const lower = name.toLowerCase();
  let best: { id: AgentId; score: number } = { id: 'engineer', score: -1 };
  for (const [id, tokens] of Object.entries(NAME_TOKENS) as [AgentId, string[]][]) {
    const score = tokens.reduce((s, t) => (lower.includes(t) ? s + 1 : s), 0);
    if (score > best.score) best = { id, score };
  }
  return best.id;
}
