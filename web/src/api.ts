// API helpers — fetch + manual SSE consumption (we POST so we can't use EventSource).

import type { Mode, RoutingDecision } from './types';

export async function previewRoute(
  query: string,
  anthropicKey?: string,
): Promise<RoutingDecision> {
  const res = await fetch('/api/route', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      query,
      ...(anthropicKey ? { anthropic_api_key: anthropicKey } : {}),
    }),
  });
  if (!res.ok) throw new Error(`route preview failed: ${res.status}`);
  return res.json();
}

export interface LimitReachedDetail {
  type: 'limit_reached';
  reason: 'ip_cap' | 'global_cap' | 'demo_disabled';
  ip_runs_today: number;
  ip_cap: number;
  global_runs_today: number;
  global_cap: number;
  message: string;
}

export class LimitReachedError extends Error {
  detail: LimitReachedDetail;
  constructor(detail: LimitReachedDetail) {
    super(detail.message);
    this.name = 'LimitReachedError';
    this.detail = detail;
  }
}

export async function uploadFile(file: File): Promise<{ token: string; filename: string; size_bytes: number }> {
  const fd = new FormData();
  fd.append('file', file);
  const res = await fetch('/api/upload', { method: 'POST', body: fd });
  if (!res.ok) throw new Error(`upload failed: ${res.status}`);
  return res.json();
}

export interface PanelStreamRequest {
  mode: Mode;
  query: string;
  agents_active?: string[];
  use_live_search?: boolean;
  file_tokens?: string[];
  categories?: string[];
  anonymize?: boolean;
  anthropic_api_key?: string;
  perplexity_api_key?: string;
}

export interface SSEEvent {
  event: string;
  data: any;
}

/**
 * Stream SSE events from a POST request.
 *
 * The browser's native EventSource only supports GET, so we read the
 * fetch body chunk-by-chunk and parse the `event:`/`data:` text format
 * ourselves.
 */
export async function* streamPanel(req: PanelStreamRequest, signal?: AbortSignal): AsyncGenerator<SSEEvent> {
  const res = await fetch('/api/panel/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
    signal,
  });
  if (!res.ok || !res.body) {
    const text = await res.text().catch(() => '');
    if (res.status === 429) {
      try {
        const parsed = JSON.parse(text);
        const detail = parsed?.detail;
        if (detail && detail.type === 'limit_reached') {
          throw new LimitReachedError(detail as LimitReachedDetail);
        }
      } catch (e) {
        if (e instanceof LimitReachedError) throw e;
      }
    }
    throw new Error(`panel stream failed: ${res.status} ${text}`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep;
    while ((sep = findEventSeparator(buffer))) {
      const block = buffer.slice(0, sep.idx);
      buffer = buffer.slice(sep.idx + sep.len);
      const evt = parseSSE(block);
      if (evt) yield evt;
    }
  }
  if (buffer.trim()) {
    const evt = parseSSE(buffer);
    if (evt) yield evt;
  }
}

// SSE spec allows \r, \n, or \r\n line endings; events are separated by
// two consecutive line endings. sse-starlette uses \r\n\r\n.
function findEventSeparator(s: string): { idx: number; len: number } | null {
  let best: { idx: number; len: number } | null = null;
  for (const sep of ['\r\n\r\n', '\n\n', '\r\r']) {
    const i = s.indexOf(sep);
    if (i >= 0 && (best === null || i < best.idx)) {
      best = { idx: i, len: sep.length };
    }
  }
  return best;
}

function parseSSE(block: string): SSEEvent | null {
  let event = 'message';
  const dataLines: string[] = [];
  for (const raw of block.split('\n')) {
    const line = raw.trimEnd();
    if (!line || line.startsWith(':')) continue; // blank or comment (sse-starlette pings)
    if (line.startsWith('event:')) {
      event = line.slice(6).trim();
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trim());
    }
  }
  if (dataLines.length === 0) return null;
  const dataStr = dataLines.join('\n');
  try {
    return { event, data: JSON.parse(dataStr) };
  } catch {
    return { event, data: dataStr };
  }
}
