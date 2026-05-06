import type { CalibrationStats, Synthesis } from '../../types';

interface Props {
  synthesis: Synthesis;
  stats: CalibrationStats | null;
}

function badgeClass(rate: number): string {
  if (rate >= 0.9) return 'green';
  if (rate >= 0.75) return 'amber';
  return 'red';
}

export function PanelSummary({ synthesis, stats }: Props) {
  const rate = stats?.overall_faithfulness_rate ?? null;
  const ratePct = rate !== null ? Math.round(rate * 100) : null;
  const totalClaims = stats?.total_claims ?? 0;
  const contradictions = stats?.total_contradictions ?? 0;

  return (
    <div>
      <div className="exec-card">
        {ratePct !== null && totalClaims > 0 && (
          <div className={`faithfulness-badge ${badgeClass(rate || 0)}`}>
            {ratePct}% verified
          </div>
        )}
        <div className="exec-tag">Executive summary</div>
        <p className="summary">{synthesis.executive_summary}</p>
        <div className="exec-stats">
          <span>
            <strong>{totalClaims || synthesis.consensus.length + synthesis.tensions.length + synthesis.uncertainties.length}</strong>
            {'  '}claims
          </span>
          <span><strong>{synthesis.consensus.length}</strong>  consensus</span>
          <span><strong>{contradictions}</strong>  contradictions</span>
          <span><strong>{synthesis.uncertainties.length}</strong>  uncertainties</span>
        </div>
      </div>

      <div className="summary-block agree">
        <h4><span className="icon">⊕</span> Where experts agree</h4>
        <ul>
          {synthesis.consensus.map((c, i) => <li key={i}>{c}</li>)}
        </ul>
      </div>

      {synthesis.tensions.length > 0 && (
        <div className="summary-block disagree">
          <h4><span className="icon">⊗</span> Where experts disagree</h4>
          <ul>
            {synthesis.tensions.map((c, i) => <li key={i}>{c}</li>)}
          </ul>
        </div>
      )}

      {synthesis.uncertainties.length > 0 && (
        <div className="summary-block uncertain">
          <h4><span className="icon">?</span> Key uncertainties</h4>
          <ul>
            {synthesis.uncertainties.map((c, i) => <li key={i}>{c}</li>)}
          </ul>
        </div>
      )}

      {synthesis.recommended_questions.length > 0 && (
        <div className="summary-block next">
          <h4><span className="icon">→</span> Recommended next questions</h4>
          <ul>
            {synthesis.recommended_questions.map((c, i) => <li key={i}>{c}</li>)}
          </ul>
        </div>
      )}
    </div>
  );
}
