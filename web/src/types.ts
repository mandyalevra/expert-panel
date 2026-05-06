// Mirrors the backend schemas (agents/base.py + evals/*).
import type { AgentId } from './data/agents';

export type Mode = 'document' | 'search';
export type ReadingLevel = 'expert' | 'briefing' | 'plain';
export type AgentStatus = 'queued' | 'thinking' | 'streaming' | 'done';

export interface Claim {
  claim_text: string;
  evidence_quote: string;
  source: string;
  confidence: 'high' | 'medium' | 'low';
  faithful: boolean | null;
}

export interface AgentResponse {
  agent_name: string;
  perspective: string;
  key_findings: string[];
  claims: Claim[];
  areas_of_uncertainty: string[];
  recommended_questions: string[];
}

export interface RoutingDecision {
  input_mode: string;
  agents_to_invoke: string[];
  primary_question: string;
  search_queries: string[];
  domain: string;
}

export interface Synthesis {
  executive_summary: string;
  consensus: string[];
  tensions: string[];
  blind_spots?: string[];
  uncertainties: string[];
  recommended_questions: string[];
}

export interface ClaimEval {
  agent_name: string;
  claim_index: number;
  claim_text: string;
  stated_confidence: string;
  source: string;
  evidence_quote: string;
  result: { faithful: boolean; reasoning: string; confidence: number };
}

export interface Contradiction {
  agent_a: string;
  claim_a: string;
  agent_b: string;
  claim_b: string;
  contradiction: string;
  severity: 'high' | 'medium' | 'low';
}

export interface CalibrationStats {
  total_claims: number;
  faithful_count: number;
  overall_faithfulness_rate: number;
  by_agent: Record<string, { claims: number; faithful: number; rate: number }>;
  by_stated_confidence: Record<string, { claims: number; faithful: number; rate: number }>;
  flagged_claims: Array<{
    agent: string;
    claim: string;
    stated_confidence: string;
    source: string;
    reasoning: string;
    judge_confidence: number;
  }>;
  contradiction_count_by_severity: Record<string, number>;
  total_contradictions: number;
}

export interface PanelState {
  // Inputs
  mode: Mode;
  query: string;
  level: ReadingLevel;
  agentsActive: Record<AgentId, boolean>;
  detail: 'Brief' | 'Standard' | 'Deep';
  anonymize: boolean;
  useLiveSearch: boolean;
  fileTokens: string[];
  fileNames: string[];

  // Pipeline state
  stage: 'input' | 'routing' | 'loading' | 'results' | 'error';
  routing: RoutingDecision | null;
  agentStatuses: Partial<Record<AgentId, AgentStatus>>;
  responses: Partial<Record<AgentId, AgentResponse>>;
  synthesis: Synthesis | null;
  evalStats: CalibrationStats | null;
  contradictions: Contradiction[];
  claimEvals: ClaimEval[];
  errorMessage: string | null;
  documentMeta: { chars: number; chunks: number; filename: string } | null;
  searchBlocks: Array<{ query: string; answer: string; citations: string[] }> | null;
}
