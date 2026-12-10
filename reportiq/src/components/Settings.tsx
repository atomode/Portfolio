import { useState } from 'react';
import { MODELS } from '../lib/claude.ts';

interface Props { apiKey: string; setApiKey: (k: string) => void; model: string; setModel: (m: string) => void; reset: () => void }

export function Settings({ apiKey, setApiKey, model, setModel, reset }: Props) {
  const [draft, setDraft] = useState(apiKey);
  return (
    <div className="stack narrow">
      <div className="card">
        <h3>Claude API</h3>
        <p className="muted small">Without a key ReportIQ runs in demo mode and a rule-based analyst writes the summaries. With a key, analyses stream from the Claude API. The key stays in this tab's sessionStorage and is sent only to <code>api.anthropic.com</code>; it is cleared when the tab closes. Use a key with a low spend limit: a production deployment would keep it on a server.</p>
        <label>API key
          <input type="password" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="sk-ant-…" autoComplete="off" />
        </label>
        <div className="row gap">
          <button className="primary" onClick={() => setApiKey(draft.trim())} disabled={draft.trim() === apiKey}>Save key</button>
          {apiKey && <button onClick={() => { setApiKey(''); setDraft(''); }}>Remove key</button>}
          <span className={`badge ${apiKey ? 'badge-ai' : 'badge-demo'}`}>{apiKey ? 'Claude connected' : 'Demo mode'}</span>
        </div>
        <label>Model
          <select value={model} onChange={(e) => setModel(e.target.value)}>{MODELS.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}</select>
        </label>
      </div>
      <div className="card">
        <h3>Demo data</h3>
        <p className="muted small">The dataset is generated in the browser from a fixed seed: 8 fictional employers, about 4,400 members and 97,000 claims from December 2024 to November 2026. Saved reports, schedules and the outbox live in localStorage.</p>
        <button className="ghost danger" onClick={reset}>Reset saved reports, schedules and outbox</button>
      </div>
    </div>
  );
}
