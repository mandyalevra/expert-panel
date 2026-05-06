import { useState } from 'react';
import { AGENTS } from '../data/agents';
import type { Mode } from '../types';
import { Sticker } from './Sticker';

interface Props {
  mode: Mode;
  query: string;
  setQuery: (q: string) => void;
  fileNames: string[];
  onFilesAdded: (files: File[]) => Promise<void>;
  onRemoveFile: (index: number) => void;
  uploadStatus: { uploading: boolean; lastError: string | null };
  useLiveSearch: boolean;
  setUseLiveSearch: (v: boolean) => void;
  anonymize: boolean;
  setAnonymize: (v: boolean) => void;
  onSubmit: () => void;
  canSubmit: boolean;
}

const HEROES: Record<Mode, { h1: string; sub: string }> = {
  document: {
    h1: 'Upload. Then ask.',
    sub: 'Drop a PDF, Word doc, or text file. Each agent retrieves the most relevant excerpts and grounds every claim in a verbatim quote from the source.',
  },
  search: {
    h1: 'Live web. Five lenses.',
    sub: 'Live Perplexity searches feed every agent the same evidence. Every claim cites a specific URL. Sources visible.',
  },
};

const PROMPTS_BY_MODE: Record<Mode, string[]> = {
  document: [
    'What are the most acute risks in this document and how realistic are the proposed mitigations?',
    'Summarize the key consensus, disagreements, and uncertainties in this material.',
    'What follow-up questions should a senior decision-maker ask after reading this?',
    'Where is the evidence weakest and what would strengthen it?',
  ],
  search: [
    'What are the second-order effects of US GPU export controls on the global foundation model landscape?',
    'How realistic is the 2030 timeline to reduce US rare-earth dependency below 50%?',
    'What are the binding constraints on commercial SMR deployment in the next 5 years?',
    'Compare the three leading proposals for AI export-control reform.',
  ],
};

export function InputState(props: Props) {
  const { h1, sub } = HEROES[props.mode];
  const PROMPTS = PROMPTS_BY_MODE[props.mode];

  const handleFiles = async (filesList: FileList | null) => {
    if (!filesList || filesList.length === 0) return;
    const files = Array.from(filesList);
    await props.onFilesAdded(files);
  };

  return (
    <div>
      <div className="sticker-row">
        {AGENTS.map((a, i) => (
          <Sticker key={a.id} agent={a} delayMs={i * 80} />
        ))}
      </div>
      <h1 className="hero">{h1}</h1>
      <p className="hero-sub">{sub}</p>

      <div className="input-card">
        <div className="input-card-head">
          <span className="input-label">Your question</span>
          <span className="input-label">{props.query.length} chars</span>
        </div>
        <textarea
          placeholder="What would you like the panel to analyze?"
          value={props.query}
          onChange={(e) => props.setQuery(e.target.value)}
        />

        {props.mode === 'document' && (
          <div className={`upload-zone ${props.fileNames.length ? 'has-file' : ''}`}>
            <input
              type="file"
              id="file-input"
              accept=".pdf,.docx,.txt,.md"
              multiple
              onChange={(e) => {
                handleFiles(e.target.files);
                // Reset value so the same file can be re-added after removal
                (e.target as HTMLInputElement).value = '';
              }}
            />

            {props.fileNames.length === 0 ? (
              <div>
                {props.uploadStatus.uploading ? (
                  'Uploading…'
                ) : (
                  <>
                    Drop PDFs, Word docs, or text files here or{' '}
                    <label htmlFor="file-input">choose files</label>
                    <div style={{ marginTop: 6, color: 'var(--ink-3)', fontSize: 11 }}>
                      Add as many as you need — each agent retrieves the most relevant
                      excerpts across the whole corpus.
                    </div>
                  </>
                )}
              </div>
            ) : (
              <div style={{ textAlign: 'left' }}>
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    marginBottom: 8,
                  }}
                >
                  <strong style={{ color: 'var(--ink)' }}>
                    {props.fileNames.length} document{props.fileNames.length === 1 ? '' : 's'} loaded
                  </strong>
                  <label
                    htmlFor="file-input"
                    style={{
                      color: 'var(--accent)',
                      fontWeight: 500,
                      cursor: 'pointer',
                      fontSize: 12,
                    }}
                  >
                    + add more
                  </label>
                </div>
                <ul
                  style={{
                    listStyle: 'none',
                    margin: 0,
                    padding: 0,
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 4,
                  }}
                >
                  {props.fileNames.map((name, i) => (
                    <li
                      key={`${name}-${i}`}
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        padding: '6px 10px',
                        background: 'var(--bg-2)',
                        border: '1px solid var(--border)',
                        borderRadius: 6,
                        fontSize: 12,
                        fontFamily: 'var(--font-mono)',
                        color: 'var(--ink-2)',
                      }}
                    >
                      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {name}
                      </span>
                      <button
                        onClick={() => props.onRemoveFile(i)}
                        style={{
                          background: 'transparent',
                          border: 0,
                          color: 'var(--ink-3)',
                          cursor: 'pointer',
                          fontSize: 14,
                          padding: '0 4px',
                        }}
                        aria-label={`Remove ${name}`}
                        title={`Remove ${name}`}
                      >
                        ×
                      </button>
                    </li>
                  ))}
                </ul>
                {props.uploadStatus.uploading && (
                  <div style={{ marginTop: 8, fontSize: 11, color: 'var(--ink-3)' }}>
                    Uploading additional files…
                  </div>
                )}
                {props.uploadStatus.lastError && (
                  <div style={{ marginTop: 8, fontSize: 11, color: 'var(--bad)' }}>
                    {props.uploadStatus.lastError}
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {props.mode === 'document' && (
          <label
            className="checkbox-line"
            style={{ marginTop: 12 }}
            title="Replaces names with Expert_A, Expert_B, … and private orgs with Organization_A, Organization_B, … using a local spaCy pipeline. Public institutions (DOE, USGS, IAEA, etc.) are kept verbatim. Runs locally before any API call; the original-to-pseudonym mapping never leaves your machine."
          >
            <input
              type="checkbox"
              checked={props.anonymize}
              onChange={(e) => props.setAnonymize(e.target.checked)}
            />
            Anonymize interviewees & private orgs before sending to the model
          </label>
        )}

        {props.mode === 'search' && (
          <label className="checkbox-line" style={{ marginTop: 12 }}>
            <input
              type="checkbox"
              checked={props.useLiveSearch}
              onChange={(e) => props.setUseLiveSearch(e.target.checked)}
            />
            Live Perplexity search (recency: last 30 days)
          </label>
        )}

        <div className="input-card-foot">
          <div className="left">
            <button
              className="btn-ghost"
              onClick={() => props.setQuery(PROMPTS[0])}
            >
              Use sample question
            </button>
          </div>
          <button
            className="btn-primary"
            disabled={!props.canSubmit || props.uploadStatus.uploading}
            onClick={props.onSubmit}
          >
            Convene the Panel →
          </button>
        </div>
      </div>

      <div className="prompt-chips">
        <span className="label">Try:</span>
        {PROMPTS.map((p, i) => (
          <button key={i} className="chip" onClick={() => props.setQuery(p)}>
            {p.length > 60 ? p.slice(0, 60) + '…' : p}
          </button>
        ))}
      </div>
    </div>
  );
}
