import { useEffect, useRef, useState } from 'react';
import { AGENTS, inferAgentId, type AgentId } from './data/agents';
import {
  LimitReachedError,
  previewRoute,
  streamPanel,
  uploadFile,
  type LimitReachedDetail,
} from './api';
import type {
  AgentResponse,
  AgentStatus,
  CalibrationStats,
  ClaimEval,
  Contradiction,
  Mode,
  PanelState,
  ReadingLevel,
  RoutingDecision,
  Synthesis,
} from './types';
import { Sidebar } from './components/Sidebar';
import { InputState } from './components/InputState';
import { RoutingCard } from './components/RoutingCard';
import { LoadingState } from './components/LoadingState';
import { Settings, loadKeys } from './components/Settings';
import { PanelSummary } from './components/tabs/PanelSummary';
import { AgentResponses } from './components/tabs/AgentResponses';
import { SourcesView } from './components/tabs/SourcesView';
import { EvalDashboard } from './components/tabs/EvalDashboard';

const ALL_ON: Record<AgentId, boolean> = {
  engineer: true,
  finance: true,
  policy: true,
  academia: true,
  tech: true,
};

export default function App() {
  // Inputs
  const [mode, setMode] = useState<Mode>('document');
  const [query, setQuery] = useState('');
  const [level, setLevel] = useState<ReadingLevel>('briefing');
  const [agentsActive, setAgentsActive] = useState<Record<AgentId, boolean>>({ ...ALL_ON });
  const [useLiveSearch, setUseLiveSearch] = useState(true);
  const [anonymize, setAnonymize] = useState(false);
  const [anonymizationSummary, setAnonymizationSummary] = useState<{
    persons_remapped: number;
    orgs_remapped: number;
    preserved_count: number;
  } | null>(null);
  const [fileTokens, setFileTokens] = useState<string[]>([]);
  const [fileNames, setFileNames] = useState<string[]>([]);

  // Pipeline state
  const [stage, setStage] = useState<PanelState['stage']>('input');
  const [routing, setRouting] = useState<RoutingDecision | null>(null);
  const [agentStatuses, setAgentStatuses] = useState<Partial<Record<AgentId, AgentStatus>>>({});
  const [responses, setResponses] = useState<Partial<Record<AgentId, AgentResponse>>>({});
  const [synthesis, setSynthesis] = useState<Synthesis | null>(null);
  const [evalStats, setEvalStats] = useState<CalibrationStats | null>(null);
  const [contradictions, setContradictions] = useState<Contradiction[]>([]);
  const [claimEvals, setClaimEvals] = useState<ClaimEval[]>([]);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [tab, setTab] = useState<'summary' | 'agents' | 'sources' | 'eval'>('summary');
  const [searchBlocks, setSearchBlocks] = useState<Array<{ query: string; answer: string; citations: string[] }> | null>(null);
  const [invokedAgents, setInvokedAgents] = useState<AgentId[] | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [keys, setKeys] = useState<{ anthropic: string; perplexity: string }>({ anthropic: '', perplexity: '' });
  const [limitDetail, setLimitDetail] = useState<LimitReachedDetail | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    setKeys(loadKeys());
  }, []);

  const refreshKeys = () => setKeys(loadKeys());

  const toggleAgent = (id: AgentId) => {
    const next = { ...agentsActive, [id]: !agentsActive[id] };
    if (Object.values(next).filter(Boolean).length < 2) return;
    setAgentsActive(next);
  };

  const [uploadStatus, setUploadStatus] = useState<{ uploading: boolean; lastError: string | null }>({
    uploading: false,
    lastError: null,
  });

  const handleFilesAdded = async (files: File[]) => {
    setUploadStatus({ uploading: true, lastError: null });
    const newTokens: string[] = [];
    const newNames: string[] = [];
    let lastError: string | null = null;
    // Sequentially so the user sees per-file failures, not Promise.all "all-or-nothing"
    for (const f of files) {
      try {
        const { token, filename } = await uploadFile(f);
        newTokens.push(token);
        newNames.push(filename);
      } catch (e: any) {
        lastError = `${f.name}: ${e?.message || 'upload failed'}`;
      }
    }
    setFileTokens((prev) => [...prev, ...newTokens]);
    setFileNames((prev) => [...prev, ...newNames]);
    setUploadStatus({ uploading: false, lastError });
  };

  const handleRemoveFile = (index: number) => {
    setFileTokens((prev) => prev.filter((_, i) => i !== index));
    setFileNames((prev) => prev.filter((_, i) => i !== index));
  };

  const reset = () => {
    abortRef.current?.abort();
    setStage('input');
    setRouting(null);
    setAgentStatuses({});
    setResponses({});
    setSynthesis(null);
    setEvalStats(null);
    setContradictions([]);
    setClaimEvals([]);
    setErrorMessage(null);
    setSearchBlocks(null);
    setInvokedAgents(null);
    setLimitDetail(null);
    setAnonymizationSummary(null);
    setTab('summary');
  };

  const submit = async () => {
    setStage('routing');
    setErrorMessage(null);
    setSearchBlocks(null);
    setLimitDetail(null);

    const activeIds = AGENTS.map((a) => a.id).filter((id) => agentsActive[id]);

    // Show routing card for ~700ms via the preview endpoint, then start the stream.
    let preview: RoutingDecision | null = null;
    try {
      preview = await previewRoute(
        query || `[${mode} mode] ${fileNames[0] || ''}`,
        keys.anthropic || undefined,
      );
      setRouting(preview);
    } catch (e) {
      // streaming itself will produce a routing event too — keep going
    }

    const ac = new AbortController();
    abortRef.current = ac;

    setStage('loading');
    const initStatuses: Partial<Record<AgentId, AgentStatus>> = {};
    activeIds.forEach((id) => (initStatuses[id] = 'queued'));
    setAgentStatuses(initStatuses);

    try {
      for await (const evt of streamPanel(
        {
          mode,
          query,
          agents_active: activeIds,
          file_tokens: fileTokens,
          use_live_search: useLiveSearch,
          anonymize: mode === 'document' ? anonymize : false,
          ...(keys.anthropic ? { anthropic_api_key: keys.anthropic } : {}),
          ...(keys.perplexity ? { perplexity_api_key: keys.perplexity } : {}),
        },
        ac.signal,
      )) {
        if (evt.event === 'routing') {
          setRouting(evt.data);
          // Compute the actual invoked set: router's choice ∩ user-active toggles.
          // This is the same logic as the backend's _filter_active.
          const wired: AgentId[] = ['engineer', 'finance', 'policy', 'academia', 'tech'];
          let invoked: AgentId[] = (evt.data.agents_to_invoke || [])
            .filter((id: string): id is AgentId => wired.includes(id as AgentId))
            .filter((id: AgentId) => agentsActive[id]);
          if (invoked.length < 2) {
            const padding: AgentId[] = wired.filter((id) => agentsActive[id] && !invoked.includes(id));
            invoked = [...invoked, ...padding].slice(0, Math.max(2, invoked.length));
          }
          setInvokedAgents(invoked);
          // Reset statuses to queued for exactly the invoked set.
          const initStatuses: Partial<Record<AgentId, AgentStatus>> = {};
          invoked.forEach((id: AgentId) => (initStatuses[id] = 'queued'));
          setAgentStatuses(initStatuses);
        } else if (evt.event === 'search_results') {
          setSearchBlocks(evt.data.blocks);
        } else if (evt.event === 'anonymized') {
          setAnonymizationSummary({
            persons_remapped: evt.data.persons_remapped ?? 0,
            orgs_remapped: evt.data.orgs_remapped ?? 0,
            preserved_count: evt.data.preserved_count ?? 0,
          });
        } else if (evt.event === 'agent_start') {
          const id = evt.data.agent as AgentId;
          setAgentStatuses((s) => ({ ...s, [id]: 'thinking' }));
        } else if (evt.event === 'agent_done') {
          const id = evt.data.agent as AgentId;
          setAgentStatuses((s) => ({ ...s, [id]: 'done' }));
          setResponses((r) => ({ ...r, [id]: evt.data.response }));
        } else if (evt.event === 'synthesis') {
          setSynthesis(evt.data.synthesis);
          // Transition to results IMMEDIATELY — the user can start reading the
          // panel summary while the eval pass continues in the background.
          // The eval event will fill in faithfulness % and contradictions when ready.
          setStage('results');
        } else if (evt.event === 'eval') {
          setEvalStats(evt.data.stats);
          setContradictions(evt.data.contradictions || []);
          setClaimEvals(evt.data.claim_evals || []);
        } else if (evt.event === 'complete') {
          // Already transitioned on synthesis; complete just means stream closed.
        } else if (evt.event === 'error') {
          setErrorMessage(evt.data.message || 'unknown error');
          setStage('error');
        }
      }
    } catch (e: any) {
      if (e?.name === 'AbortError') return;
      if (e instanceof LimitReachedError) {
        setLimitDetail(e.detail);
        setStage('error');
        return;
      }
      setErrorMessage(e?.message || String(e));
      setStage('error');
    }
  };

  const canSubmit = (() => {
    if (mode === 'search') return query.trim().length > 0;
    if (mode === 'document') return fileTokens.length > 0;
    return false;
  })();

  return (
    <div className="app">
      <Sidebar
        mode={mode}
        setMode={(m) => {
          reset();
          setMode(m);
          setFileTokens([]);
          setFileNames([]);
        }}
        agentsActive={agentsActive}
        toggleAgent={toggleAgent}
        useLiveSearch={useLiveSearch}
        setUseLiveSearch={setUseLiveSearch}
      />

      <main className="main">
        <div className="main-inner">
          {stage === 'input' && (
            <InputState
              mode={mode}
              query={query}
              setQuery={setQuery}
              fileNames={fileNames}
              onFilesAdded={handleFilesAdded}
              onRemoveFile={handleRemoveFile}
              uploadStatus={uploadStatus}
              useLiveSearch={useLiveSearch}
              setUseLiveSearch={setUseLiveSearch}
              anonymize={anonymize}
              setAnonymize={setAnonymize}
              onSubmit={submit}
              canSubmit={canSubmit}
            />
          )}

          {(stage === 'routing' || stage === 'loading') && (
            <div>
              <div className="results-header">
                <div style={{ flex: 1 }}>
                  <div className="results-q-label">analyzing</div>
                  <div className="results-q">"{query || fileNames.join(', ')}"</div>
                </div>
                <button className="results-back" onClick={reset}>← New question</button>
              </div>
              {anonymizationSummary && (
                <AnonymizationBanner summary={anonymizationSummary} />
              )}
              {routing && <RoutingCard routing={routing} agentsActive={agentsActive} />}
              {stage === 'loading' && (
                <LoadingState
                  agentsActive={agentsActive}
                  agentStatuses={agentStatuses}
                  responses={responses}
                  invokedAgents={invokedAgents}
                />
              )}
            </div>
          )}

          {stage === 'results' && synthesis && (
            <ResultsView
              query={query || fileNames.join(', ')}
              synthesis={synthesis}
              responses={responses}
              agentsActive={agentsActive}
              evalStats={evalStats}
              contradictions={contradictions}
              claimEvals={claimEvals}
              searchBlocks={searchBlocks}
              evalPending={!evalStats}
              anonymizationSummary={anonymizationSummary}
              tab={tab}
              setTab={setTab}
              onBack={reset}
            />
          )}

          {stage === 'error' && limitDetail && (
            <LimitReachedView
              detail={limitDetail}
              hasKey={!!keys.anthropic}
              onAddKey={() => setSettingsOpen(true)}
              onBack={reset}
            />
          )}

          {stage === 'error' && !limitDetail && (
            <div style={{ padding: 32 }}>
              <h2 style={{ color: 'var(--bad)', marginTop: 0 }}>Error</h2>
              <pre style={{ background: 'var(--surface)', padding: 16, borderRadius: 8, color: 'var(--ink-2)', whiteSpace: 'pre-wrap' }}>
                {errorMessage}
              </pre>
              <button className="btn-ghost" onClick={reset}>← Try again</button>
            </div>
          )}
        </div>

        {/* Floating settings button — bottom-right of viewport */}
        <button
          onClick={() => setSettingsOpen(true)}
          title={keys.anthropic ? 'Your API key is set — click to manage' : 'Add your API key for unlimited use'}
          style={{
            position: 'fixed',
            bottom: 22,
            right: 22,
            width: 44,
            height: 44,
            borderRadius: 22,
            background: keys.anthropic ? 'var(--good)' : 'var(--surface-2)',
            border: '1px solid var(--border-2)',
            color: keys.anthropic ? 'var(--mint-ink)' : 'var(--ink-2)',
            fontSize: 18,
            cursor: 'pointer',
            boxShadow: 'var(--shadow-card)',
            zIndex: 50,
          }}
          aria-label="Settings"
        >
          ⚙
        </button>
      </main>

      <Settings
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={refreshKeys}
      />
    </div>
  );
}

interface LimitReachedProps {
  detail: LimitReachedDetail;
  hasKey: boolean;
  onAddKey: () => void;
  onBack: () => void;
}

function LimitReachedView({ detail, hasKey, onAddKey, onBack }: LimitReachedProps) {
  return (
    <div style={{ padding: 32, maxWidth: 640 }}>
      <div
        style={{
          fontFamily: 'var(--font-mono)',
          fontSize: 11,
          letterSpacing: '0.12em',
          textTransform: 'uppercase',
          color: 'var(--warn)',
          marginBottom: 12,
        }}
      >
        Demo limit reached
      </div>
      <h2 style={{ marginTop: 0, fontSize: 24, fontWeight: 700, lineHeight: 1.3 }}>
        {detail.reason === 'ip_cap'
          ? "You've used today's free demo runs."
          : detail.reason === 'global_cap'
          ? "Today's shared demo budget is used up."
          : 'Demo mode is currently disabled.'}
      </h2>
      <p style={{ color: 'var(--ink-2)', fontSize: 14, lineHeight: 1.6 }}>{detail.message}</p>

      <div
        style={{
          margin: '20px 0',
          padding: 14,
          background: 'var(--surface)',
          border: '1px solid var(--border)',
          borderRadius: 10,
          fontSize: 13,
          color: 'var(--ink-2)',
          lineHeight: 1.6,
        }}
      >
        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10, letterSpacing: '0.1em', textTransform: 'uppercase', color: 'var(--ink-3)', marginBottom: 6 }}>
          Today's usage
        </div>
        {detail.reason === 'ip_cap' && (
          <div>This IP: <strong>{detail.ip_runs_today}/{detail.ip_cap}</strong> demo runs used today.</div>
        )}
        {detail.reason === 'global_cap' && (
          <div>Global: <strong>{detail.global_runs_today}/{detail.global_cap}</strong> demo runs used today.</div>
        )}
      </div>

      {!hasKey ? (
        <div style={{ marginTop: 18 }}>
          <p style={{ color: 'var(--ink-2)', fontSize: 13, lineHeight: 1.6 }}>
            Add your own Anthropic API key for unlimited use. Your key is stored only in this browser.{' '}
            <a
              href="https://console.anthropic.com/settings/keys"
              target="_blank"
              rel="noopener noreferrer"
              style={{ color: 'var(--accent)' }}
            >
              Get a key here
            </a>{' '}
            (free to sign up; pay-as-you-go pricing).
          </p>
          <div style={{ marginTop: 16, display: 'flex', gap: 10 }}>
            <button className="btn-primary" onClick={onAddKey}>
              Add my API key
            </button>
            <button className="btn-ghost" onClick={onBack}>
              ← Back
            </button>
          </div>
        </div>
      ) : (
        <div style={{ marginTop: 18 }}>
          <p style={{ color: 'var(--warn)', fontSize: 13, lineHeight: 1.6 }}>
            Your saved key didn't pass through — verify it in settings and try again.
          </p>
          <div style={{ marginTop: 16, display: 'flex', gap: 10 }}>
            <button className="btn-primary" onClick={onAddKey}>
              Open settings
            </button>
            <button className="btn-ghost" onClick={onBack}>
              ← Back
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

interface AnonymizationSummary {
  persons_remapped: number;
  orgs_remapped: number;
  preserved_count: number;
}

function AnonymizationBanner({ summary }: { summary: AnonymizationSummary }) {
  return (
    <div
      style={{
        margin: '12px 0',
        padding: '10px 14px',
        background: 'var(--surface)',
        border: '1px solid var(--border)',
        borderRadius: 8,
        fontSize: 12,
        color: 'var(--ink-2)',
        display: 'flex',
        alignItems: 'center',
        gap: 10,
      }}
      title="The original-to-pseudonym mapping never leaves your machine."
    >
      <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--good)', letterSpacing: '0.08em', textTransform: 'uppercase', fontSize: 10 }}>
        Anonymized locally
      </span>
      <span>
        {summary.persons_remapped} {summary.persons_remapped === 1 ? 'person' : 'persons'} →
        {' '}Expert_A, Expert_B, …
        {' · '}
        {summary.orgs_remapped} private {summary.orgs_remapped === 1 ? 'org' : 'orgs'} → Organization_A, …
        {summary.preserved_count > 0 && (
          <>
            {' · '}
            {summary.preserved_count} public {summary.preserved_count === 1 ? 'institution' : 'institutions'} preserved
          </>
        )}
      </span>
    </div>
  );
}

interface ResultsProps {
  query: string;
  synthesis: Synthesis;
  responses: Partial<Record<AgentId, AgentResponse>>;
  agentsActive: Record<AgentId, boolean>;
  evalStats: CalibrationStats | null;
  contradictions: Contradiction[];
  claimEvals: ClaimEval[];
  searchBlocks: Array<{ query: string; answer: string; citations: string[] }> | null;
  evalPending: boolean;
  anonymizationSummary: AnonymizationSummary | null;
  tab: 'summary' | 'agents' | 'sources' | 'eval';
  setTab: (t: 'summary' | 'agents' | 'sources' | 'eval') => void;
  onBack: () => void;
}

function ResultsView(p: ResultsProps) {
  const totalClaims = Object.values(p.responses).reduce(
    (s, r) => s + (r?.claims.length || 0),
    0,
  );
  const tabs = [
    { id: 'summary' as const, label: 'Panel Summary', count: null as number | null },
    {
      id: 'agents' as const,
      label: 'Agent Responses',
      count: AGENTS.filter((a) => p.agentsActive[a.id] && p.responses[a.id]).length,
    },
    { id: 'sources' as const, label: 'Sources', count: totalClaims },
    {
      id: 'eval' as const,
      label: 'Eval Dashboard',
      count: p.contradictions.length || (p.evalStats?.flagged_claims.length || null),
    },
  ];

  return (
    <div>
      <div className="results-header">
        <div style={{ flex: 1 }}>
          <div className="results-q-label">analyzing</div>
          <div className="results-q">"{p.query}"</div>
        </div>
        {p.evalPending && (
          <div
            className="status-pill streaming"
            style={{ marginRight: 12, padding: '6px 10px', background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 6 }}
            title="The faithfulness check is running on each claim — results fill in below as it completes"
          >
            <span className="dot" />
            Eval running
          </div>
        )}
        <button className="results-back" onClick={p.onBack}>← New question</button>
      </div>

      {p.anonymizationSummary && (
        <AnonymizationBanner summary={p.anonymizationSummary} />
      )}

      <div className="tabs-bar">
        {tabs.map((t) => (
          <button
            key={t.id}
            className={`tab ${p.tab === t.id ? 'active' : ''}`}
            onClick={() => p.setTab(t.id)}
          >
            {t.label}
            {t.count !== null && t.count > 0 && <span className="tab-count">{t.count}</span>}
          </button>
        ))}
      </div>

      {p.tab === 'summary' && <PanelSummary synthesis={p.synthesis} stats={p.evalStats} />}
      {p.tab === 'agents' && (
        <AgentResponses
          agentsActive={p.agentsActive}
          responses={p.responses}
          claimEvals={p.claimEvals}
        />
      )}
      {p.tab === 'sources' && (
        <SourcesView
          agentsActive={p.agentsActive}
          responses={p.responses}
          searchBlocks={p.searchBlocks}
        />
      )}
      {p.tab === 'eval' && (
        <EvalDashboard
          stats={p.evalStats}
          contradictions={p.contradictions}
          evalPending={p.evalPending}
        />
      )}
    </div>
  );
}
