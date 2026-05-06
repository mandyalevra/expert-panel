import { useState } from 'react';
import { AGENTS, AGENT_BY_ID, inferAgentId, type AgentId } from '../../data/agents';
import type { AgentResponse, ClaimEval } from '../../types';
import { Sticker } from '../Sticker';

interface Props {
  agentsActive: Record<AgentId, boolean>;
  responses: Partial<Record<AgentId, AgentResponse>>;
  claimEvals: ClaimEval[];
}

export function AgentResponses({ agentsActive, responses, claimEvals }: Props) {
  const ids = AGENTS.map((a) => a.id).filter((id) => agentsActive[id] && responses[id]);
  const [open, setOpen] = useState<Record<AgentId, boolean>>(
    Object.fromEntries(ids.map((id) => [id, true])) as Record<AgentId, boolean>
  );

  const evalsByAgent: Record<string, ClaimEval[]> = {};
  for (const ev of claimEvals) {
    const id = inferAgentId(ev.agent_name);
    (evalsByAgent[id] ||= []).push(ev);
  }

  return (
    <div>
      {ids.map((id) => {
        const meta = AGENT_BY_ID[id];
        const r = responses[id]!;
        const isOpen = open[id];
        const evals = evalsByAgent[id] || [];
        const evalByIdx: Record<number, ClaimEval> = {};
        evals.forEach((e) => (evalByIdx[e.claim_index] = e));
        const verifiedCount = evals.filter((e) => e.result.faithful).length;
        const totalEvaled = evals.length;

        return (
          <div key={id} className="agent-card">
            <div
              className="agent-card-head"
              onClick={() => setOpen((s) => ({ ...s, [id]: !s[id] }))}
            >
              <Sticker agent={meta} small />
              <div>
                <div className="agent-card-title">{meta.title}</div>
                <div className="agent-card-blurb">{meta.blurb}</div>
              </div>
              <div className="agent-card-meta">
                <span>{r.claims.length} claims</span>
                {totalEvaled > 0 && (
                  <span>
                    {Math.round((verifiedCount / totalEvaled) * 100)}% verified
                  </span>
                )}
                <span>{isOpen ? '▾' : '▸'}</span>
              </div>
            </div>

            {isOpen && (
              <div className="agent-card-body">
                <div className="perspective" style={{ borderLeftColor: `var(--${meta.color})` }}>
                  {r.perspective}
                </div>

                <div style={{ marginBottom: 16, fontFamily: 'var(--font-mono)', fontSize: 10, letterSpacing: '0.1em', textTransform: 'uppercase', color: 'var(--ink-3)' }}>
                  Key findings
                </div>
                <div className="findings">
                  {r.key_findings.map((f, i) => (
                    <div key={i} className="finding-chip">
                      <span className="num">{String(i + 1).padStart(2, '0')}</span>
                      <span>{f}</span>
                    </div>
                  ))}
                </div>

                <div style={{ marginBottom: 8, fontFamily: 'var(--font-mono)', fontSize: 10, letterSpacing: '0.1em', textTransform: 'uppercase', color: 'var(--ink-3)' }}>
                  Claims ({r.claims.length})
                </div>
                <div className="claims-table">
                  {r.claims.map((c, i) => (
                    <ClaimRow key={i} claim={c} evaluation={evalByIdx[i]} />
                  ))}
                </div>

                <div className="col-grid">
                  {r.areas_of_uncertainty.length > 0 && (
                    <div>
                      <h5>Uncertainty</h5>
                      <ul>
                        {r.areas_of_uncertainty.map((u, i) => (
                          <li key={i}>{u}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {r.recommended_questions.length > 0 && (
                    <div>
                      <h5>Recommended follow-ups</h5>
                      <ul>
                        {r.recommended_questions.map((q, i) => (
                          <li key={i}>{q}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function ClaimRow({ claim, evaluation }: { claim: any; evaluation: ClaimEval | undefined }) {
  const [open, setOpen] = useState(false);
  const isFaithful =
    evaluation ? evaluation.result.faithful :
    claim.faithful !== null ? claim.faithful : null;
  const mark = isFaithful === true ? '✓' : isFaithful === false ? '⚠' : '·';
  const markClass = isFaithful === true ? 'ok' : isFaithful === false ? 'warn' : '';
  return (
    <>
      <div className="claim-row" onClick={() => setOpen((o) => !o)}>
        <div className={`mark ${markClass}`}>{mark}</div>
        <div>{claim.claim_text}</div>
        <div className="conf">{claim.confidence}</div>
        <div style={{ color: 'var(--ink-3)' }}>{open ? '▾' : '▸'}</div>
      </div>
      {open && (
        <div className="claim-evidence">
          <div>
            <span className="label">Evidence</span>
            "{claim.evidence_quote}"
          </div>
          <div style={{ marginTop: 6 }}>
            <span className="label">Source</span>
            {claim.source}
          </div>
          {evaluation && evaluation.result.faithful === false && (
            <div style={{ marginTop: 8, color: 'var(--warn)' }}>
              <span className="label">Flag</span>
              {evaluation.result.reasoning}
            </div>
          )}
        </div>
      )}
    </>
  );
}
