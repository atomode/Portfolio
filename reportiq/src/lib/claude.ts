// Claude API call for AI-generated analysis.
//
// This is a static front-end, so the key the user types is used directly from the
// browser (kept in sessionStorage, sent only to api.anthropic.com). That is fine
// for a personal demo; a production deployment would call Claude from a backend
// so the key never reaches the client. See README "Security notes".

export const DEFAULT_MODEL = 'claude-opus-5-5';
export const MODELS = [
  { id: 'claude-opus-5-5', label: 'Claude Opus 5.5 (default)' },
  { id: 'claude-sonnet-5-5', label: 'Claude Sonnet 5.5 (faster, cheaper)' },
  { id: 'claude-haiku-5-5', label: 'Claude Haiku 5.5 (cheapest)' },
];

export interface AnalyzeOptions {
  apiKey: string;
  model: string;
  system: string;
  prompt: string;
  onText: (delta: string) => void;
  signal?: AbortSignal;
}

export async function analyzeWithClaude(o: AnalyzeOptions): Promise<string> {
  // Loaded on demand so demo-mode visitors never download the SDK.
  const { default: Anthropic } = await import('@anthropic-ai/sdk');
  const client = new Anthropic({ apiKey: o.apiKey, dangerouslyAllowBrowser: true });
  const stream = client.beta.messages.stream(
    {
      model: o.model,
      max_tokens: 16000,
      thinking: { type: 'adaptive' },
      output_config: { effort: 'medium' },
      // Server-side fallback: if a request is declined, the API retries on a
      // fallback model chosen by refusal category instead of failing outright.
      betas: ['server-side-fallback-2026-07-01'],
      fallbacks: 'default',
      system: o.system,
      messages: [{ role: 'user', content: o.prompt }],
    },
    { signal: o.signal },
  );
  stream.on('text', (t) => o.onText(t));
  const msg = await stream.finalMessage();
  if (msg.stop_reason === 'refusal') {
    throw new Error('Claude declined to analyze this report. Try a different report or the demo analysis.');
  }
  return msg.content.map((b) => (b.type === 'text' ? b.text : '')).join('');
}

export async function describeError(e: unknown): Promise<string> {
  const { default: Anthropic } = await import('@anthropic-ai/sdk');
  if (e instanceof Anthropic.AuthenticationError) return 'The API key was rejected. Check it in Settings.';
  if (e instanceof Anthropic.RateLimitError) return 'Rate limited by the Claude API. Wait a moment and try again.';
  if (e instanceof Anthropic.APIConnectionError) return 'Could not reach the Claude API (network or CORS problem).';
  if (e instanceof Anthropic.APIError) return `Claude API error ${e.status ?? ''}: ${e.message}`;
  return e instanceof Error ? e.message : String(e);
}
