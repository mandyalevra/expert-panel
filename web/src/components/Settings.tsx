import { useEffect, useState } from 'react';

const LS_ANTHROPIC = 'expertpanel.anthropicKey';
const LS_PERPLEXITY = 'expertpanel.perplexityKey';

export function loadKeys(): { anthropic: string; perplexity: string } {
  if (typeof window === 'undefined') return { anthropic: '', perplexity: '' };
  return {
    anthropic: localStorage.getItem(LS_ANTHROPIC) || '',
    perplexity: localStorage.getItem(LS_PERPLEXITY) || '',
  };
}

export function saveKeys(anthropic: string, perplexity: string) {
  if (anthropic) localStorage.setItem(LS_ANTHROPIC, anthropic);
  else localStorage.removeItem(LS_ANTHROPIC);
  if (perplexity) localStorage.setItem(LS_PERPLEXITY, perplexity);
  else localStorage.removeItem(LS_PERPLEXITY);
}

interface Props {
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}

export function Settings({ open, onClose, onSaved }: Props) {
  const [anthropic, setAnthropic] = useState('');
  const [perplexity, setPerplexity] = useState('');
  const [showAnth, setShowAnth] = useState(false);
  const [showPpl, setShowPpl] = useState(false);

  useEffect(() => {
    if (!open) return;
    const k = loadKeys();
    setAnthropic(k.anthropic);
    setPerplexity(k.perplexity);
  }, [open]);

  if (!open) return null;

  const handleSave = () => {
    saveKeys(anthropic.trim(), perplexity.trim());
    onSaved();
    onClose();
  };

  const handleClear = () => {
    setAnthropic('');
    setPerplexity('');
    saveKeys('', '');
    onSaved();
  };

  return (
    <div
      onClick={onClose}
      style={{
        position: 'fixed',
        inset: 0,
        background: 'rgba(0, 0, 0, 0.6)',
        backdropFilter: 'blur(4px)',
        display: 'grid',
        placeItems: 'center',
        zIndex: 100,
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--border-2)',
          borderRadius: 16,
          padding: 28,
          width: 'min(560px, 92vw)',
          boxShadow: 'var(--shadow-card)',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 18 }}>
          <div>
            <h2 style={{ margin: 0, fontSize: 20, fontWeight: 700 }}>Settings</h2>
            <p style={{ margin: '6px 0 0', color: 'var(--ink-3)', fontSize: 13 }}>
              Bring your own API keys for unlimited use. Stored in your browser only — never sent anywhere except the panel's API calls on your behalf.
            </p>
          </div>
          <button
            onClick={onClose}
            style={{ background: 'transparent', border: 0, color: 'var(--ink-3)', fontSize: 22, cursor: 'pointer' }}
            aria-label="Close"
          >
            ×
          </button>
        </div>

        <KeyField
          label="Anthropic API key"
          hint="Required for unlimited use. Get one at console.anthropic.com → Settings → API keys."
          value={anthropic}
          onChange={setAnthropic}
          show={showAnth}
          toggleShow={() => setShowAnth((s) => !s)}
          placeholder="sk-ant-api03-..."
        />

        <div style={{ height: 14 }} />

        <KeyField
          label="Perplexity API key (optional)"
          hint="Only needed for live search mode. Get one at perplexity.ai/account/api/keys."
          value={perplexity}
          onChange={setPerplexity}
          show={showPpl}
          toggleShow={() => setShowPpl((s) => !s)}
          placeholder="pplx-..."
        />

        <div
          style={{
            marginTop: 22,
            padding: 12,
            background: 'var(--bg-2)',
            border: '1px solid var(--border)',
            borderRadius: 8,
            fontSize: 12,
            color: 'var(--ink-3)',
            lineHeight: 1.5,
          }}
        >
          <strong style={{ color: 'var(--ink-2)' }}>Without your own key:</strong> you get a small daily free demo (rate-limited per IP). When that's used up, add your key here to keep going.
        </div>

        <div style={{ display: 'flex', gap: 10, marginTop: 20, justifyContent: 'flex-end' }}>
          <button className="btn-ghost" onClick={handleClear}>
            Clear keys
          </button>
          <button className="btn-ghost" onClick={onClose}>
            Cancel
          </button>
          <button className="btn-primary" onClick={handleSave}>
            Save
          </button>
        </div>
      </div>
    </div>
  );
}

interface FieldProps {
  label: string;
  hint: string;
  value: string;
  onChange: (v: string) => void;
  show: boolean;
  toggleShow: () => void;
  placeholder: string;
}

function KeyField({ label, hint, value, onChange, show, toggleShow, placeholder }: FieldProps) {
  return (
    <div>
      <label
        style={{
          display: 'block',
          fontFamily: 'var(--font-mono)',
          fontSize: 10,
          letterSpacing: '0.1em',
          textTransform: 'uppercase',
          color: 'var(--ink-3)',
          marginBottom: 6,
        }}
      >
        {label}
      </label>
      <div style={{ display: 'flex', gap: 8 }}>
        <input
          type={show ? 'text' : 'password'}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          style={{
            flex: 1,
            background: 'var(--bg-2)',
            border: '1px solid var(--border-2)',
            borderRadius: 8,
            padding: '10px 12px',
            color: 'var(--ink)',
            fontSize: 13,
            fontFamily: 'var(--font-mono)',
            outline: 'none',
          }}
        />
        <button
          type="button"
          onClick={toggleShow}
          className="btn-ghost"
          style={{ padding: '8px 12px', fontSize: 11 }}
        >
          {show ? 'Hide' : 'Show'}
        </button>
      </div>
      <p style={{ margin: '6px 2px 0', fontSize: 11, color: 'var(--ink-3)' }}>{hint}</p>
    </div>
  );
}
