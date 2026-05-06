import { AGENTS, AGENT_BY_ID, inferAgentId, type AgentId } from '../../data/agents';
import type { AgentResponse } from '../../types';
import { Sticker } from '../Sticker';

interface Props {
  agentsActive: Record<AgentId, boolean>;
  responses: Partial<Record<AgentId, AgentResponse>>;
  searchBlocks: Array<{ query: string; answer: string; citations: string[] }> | null;
}

function tierFor(source: string): { tier: string; cls: string } {
  const s = source.toLowerCase();
  if (s.startsWith('http')) return { tier: 'Web', cls: 'web' };
  if (s.startsWith('excerpt')) return { tier: 'Primary', cls: 'primary' };
  if (s.includes('general')) return { tier: 'General', cls: 'general' };
  return { tier: 'Other', cls: 'general' };
}

export function SourcesView({ agentsActive, responses, searchBlocks }: Props) {
  const ids = AGENTS.map((a) => a.id).filter((id) => agentsActive[id] && responses[id]);

  return (
    <div>
      <div style={{ marginBottom: 18, fontSize: 12, color: 'var(--ink-3)', display: 'flex', gap: 16 }}>
        <span><span className="tier primary">Primary</span> Quoted from a provided document</span>
        <span><span className="tier web">Web</span> Live search citation (URL)</span>
        <span><span className="tier general">General</span> Agent's general knowledge</span>
      </div>

      {searchBlocks && searchBlocks.length > 0 && (
        <div className="sources-group" style={{ marginBottom: 18 }}>
          <div className="sources-group-head">
            <strong>Live search results</strong>
            <span style={{ color: 'var(--ink-3)', fontSize: 12, marginLeft: 'auto' }}>
              {searchBlocks.flatMap((b) => b.citations).length} citations
            </span>
          </div>
          {searchBlocks.flatMap((b, bi) =>
            b.citations.map((url, ci) => (
              <div key={`${bi}-${ci}`} className="source-row">
                <span className="tier web">Web</span>
                <span className="source-row-claim" style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--ink-3)' }}>
                  {b.query.slice(0, 60)}{b.query.length > 60 ? '…' : ''}
                </span>
                <SourceCell source={url} />
              </div>
            ))
          )}
        </div>
      )}

      {ids.map((id) => {
        const meta = AGENT_BY_ID[id];
        const r = responses[id]!;
        return (
          <div key={id} className="sources-group">
            <div className="sources-group-head">
              <Sticker agent={meta} small />
              <span style={{ fontWeight: 600 }}>{meta.title}</span>
              <span style={{ color: 'var(--ink-3)', fontSize: 12, marginLeft: 'auto' }}>
                {r.claims.length} claims
              </span>
            </div>
            {r.claims.map((c, i) => {
              const { tier, cls } = tierFor(c.source);
              return (
                <div key={i} className="source-row">
                  <span className={`tier ${cls}`}>{tier}</span>
                  <span className="source-row-claim">{c.claim_text}</span>
                  <SourceCell source={c.source} />
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}

function SourceCell({ source }: { source: string }) {
  const isUrl = /^https?:\/\//i.test(source);
  if (isUrl) {
    let host = source;
    try {
      host = new URL(source).hostname.replace(/^www\./, '');
    } catch {
      // keep raw source as fallback
    }
    return (
      <a
        href={source}
        target="_blank"
        rel="noopener noreferrer"
        title={source}
        className="source-row-link"
      >
        {host} ↗
      </a>
    );
  }
  return <span className="source-row-meta">{source}</span>;
}
