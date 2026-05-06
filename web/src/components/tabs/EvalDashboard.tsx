import { AGENTS, inferAgentId, type AgentId } from '../../data/agents';
import type { CalibrationStats, Contradiction } from '../../types';

interface Props {
  stats: CalibrationStats | null;
  contradictions: Contradiction[];
  evalPending?: boolean;
}

function badgeClass(rate: number) {
  if (rate >= 0.9) return '';
  if (rate >= 0.75) return 'amber';
  return 'red';
}

export function EvalDashboard({ stats, contradictions, evalPending }: Props) {
  if (!stats) {
    if (evalPending) {
      return (
        <div style={{ color: 'var(--ink-3)', padding: '20px 0' }}>
          Eval is still running — faithfulness check on each claim plus a cross-agent contradiction scan. Results will appear here when complete.
        </div>
      );
    }
    return (
      <div style={{ color: 'var(--ink-3)', padding: '20px 0' }}>
        Faithfulness eval was not run for this mode (no source document or live search to ground claims against).
        Contradiction count: {contradictions.length}.
        {contradictions.length > 0 && (
          <ContradictionsList contradictions={contradictions} />
        )}
      </div>
    );
  }
  if (stats.total_claims === 0) {
    return (
      <div style={{ color: 'var(--ink-3)', padding: '20px 0' }}>
        No claims were extracted to evaluate. Contradiction count: {stats.total_contradictions}.
        {contradictions.length > 0 && (
          <ContradictionsList contradictions={contradictions} />
        )}
      </div>
    );
  }

  const ratePct = Math.round(stats.overall_faithfulness_rate * 100);
  const colorMap: Record<AgentId, string> = {
    engineer: 'var(--peach)',
    finance: 'var(--mint)',
    policy: 'var(--lavender)',
    academia: 'var(--butter)',
    tech: 'var(--rose)',
  };

  return (
    <div>
      <div className={`eval-headline ${badgeClass(stats.overall_faithfulness_rate)}`}>
        {ratePct}%
      </div>
      <div className="eval-sub">
        Overall faithfulness — {stats.faithful_count} of {stats.total_claims} claims verified against source.
      </div>

      <h6 style={{ fontFamily: 'var(--font-mono)', fontSize: 11, letterSpacing: '0.1em', textTransform: 'uppercase', color: 'var(--ink-3)' }}>
        Faithfulness by agent
      </h6>
      <div style={{ marginBottom: 28 }}>
        {Object.entries(stats.by_agent).map(([name, b]) => {
          const id = inferAgentId(name);
          const pct = Math.round(b.rate * 100);
          return (
            <div key={name} className="bar-row">
              <span style={{ color: 'var(--ink-2)' }}>{AGENTS.find((a) => a.id === id)?.title || name}</span>
              <div className="bar-track">
                <div className="bar-fill" style={{ width: `${pct}%`, background: colorMap[id] }} />
              </div>
              <span className="mono" style={{ fontSize: 12, color: 'var(--ink-3)', textAlign: 'right' }}>
                {b.faithful}/{b.claims}
              </span>
            </div>
          );
        })}
      </div>

      {Object.keys(stats.by_stated_confidence).length > 0 && (
        <>
          <h6 style={{ fontFamily: 'var(--font-mono)', fontSize: 11, letterSpacing: '0.1em', textTransform: 'uppercase', color: 'var(--ink-3)' }}>
            Calibration — stated confidence vs actual faithfulness
          </h6>
          <table className="calibration-table">
            <thead>
              <tr>
                <th>Stated confidence</th>
                <th>Claims</th>
                <th>Faithful</th>
                <th>Rate</th>
              </tr>
            </thead>
            <tbody>
              {(['high', 'medium', 'low'] as const).map((level) => {
                const b = stats.by_stated_confidence[level];
                if (!b) return null;
                return (
                  <tr key={level}>
                    <td style={{ textTransform: 'capitalize' }}>{level}</td>
                    <td>{b.claims}</td>
                    <td>{b.faithful}</td>
                    <td>{Math.round(b.rate * 100)}%</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </>
      )}

      <ContradictionsList contradictions={contradictions} />

      {stats.flagged_claims.length > 0 && (
        <>
          <h6 style={{ marginTop: 28, fontFamily: 'var(--font-mono)', fontSize: 11, letterSpacing: '0.1em', textTransform: 'uppercase', color: 'var(--ink-3)' }}>
            Flagged claims ({stats.flagged_claims.length})
          </h6>
          {stats.flagged_claims.map((fc, i) => (
            <div key={i} className="summary-block disagree" style={{ marginBottom: 8 }}>
              <h4>
                <span className="tag amber">{fc.stated_confidence}</span>
                <span style={{ marginLeft: 8 }}>{fc.agent}</span>
              </h4>
              <div style={{ fontSize: 13, color: 'var(--ink)', marginBottom: 6 }}>{fc.claim}</div>
              <div style={{ fontSize: 12, color: 'var(--warn)' }}>{fc.reasoning}</div>
            </div>
          ))}
        </>
      )}
    </div>
  );
}

function ContradictionsList({ contradictions }: { contradictions: Contradiction[] }) {
  if (contradictions.length === 0) return null;
  return (
    <>
      <h6 style={{ marginTop: 28, fontFamily: 'var(--font-mono)', fontSize: 11, letterSpacing: '0.1em', textTransform: 'uppercase', color: 'var(--ink-3)' }}>
        Contradictions detected ({contradictions.length})
      </h6>
      {contradictions.map((c, i) => (
        <div key={i} className="contradiction-row">
          <span className={`sev-dot ${c.severity}`} />
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, textTransform: 'uppercase', color: 'var(--ink-3)' }}>
            {c.severity}
          </span>
          <div>
            <div>{c.contradiction}</div>
            <div style={{ fontSize: 11, color: 'var(--ink-3)', marginTop: 4 }}>
              {c.agent_a} vs {c.agent_b}
            </div>
          </div>
        </div>
      ))}
    </>
  );
}
