export type AiModality = 'text' | 'voice';

export type VoiceState =
  | 'idle'
  | 'connecting'
  | 'listening'
  | 'processing'
  | 'speaking'
  | 'error';

export type VoiceName =
  | 'Aoede'
  | 'Kore'
  | 'Puck'
  | 'Charon'
  | 'Fenrir'
  | 'Zephyr';

export interface AiChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  modality?: AiModality;
  toolsUsed?: string[];
  isStreaming?: boolean;
  createdAt?: string;
  isError?: boolean;
}

export interface AiStatusResponse {
  provider: string;
  chatModel: string;
  liveModel: string;
  voices: VoiceName[];
  maxDurationSec: number;
}

export interface AiIdentity {
  userId: string;
  sessionId: string;
}

export interface StreamAiChatParams {
  message: string;
  localRequest?: boolean;
  history?: { role: "user" | "assistant"; content: string }[];
  sessionId: string;
  userId?: string;
  tier?: string;
  selectedSymbol?: string | null;
  portfolioAuthorized?: boolean;
  frontendContext?: Record<string, unknown>;
}

export interface AiMetaPayload {
  session_id?: string;
  sessionId?: string;
  model?: string;
  tier?: string;
  provider?: string;
  [key: string]: unknown;
}

export interface AiDonePayload {
  corrected_text?: string;
  text?: string;
  content?: string;
  tools_used?: string[];
  toolsUsed?: string[];
  session_id?: string;
  [key: string]: unknown;
}

export interface StreamAiChatCallbacks {
  onMeta?: (meta: AiMetaPayload) => void;
  onDelta?: (text: string) => void;
  onToolCall?: (name: string) => void;
  onToolResult?: (name: string, status: string) => void;
  onDone?: (payload: AiDonePayload) => void;
  onError?: (detail: string) => void;
}

const USER_ID_STORAGE_KEY = 'wiel_ai_user_id';
const SESSION_ID_STORAGE_KEY = 'wiel_ai_session_id';

const VALID_VOICES: ReadonlySet<VoiceName> = new Set<VoiceName>([
  'Aoede',
  'Kore',
  'Puck',
  'Charon',
  'Fenrir',
  'Zephyr',
]);

function generateId(prefix: string): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}_${crypto.randomUUID()}`;
  }
  const rand = Math.random().toString(36).slice(2, 10);
  return `${prefix}_${Date.now().toString(36)}_${rand}`;
}

export function getOrCreateAiIdentity(): AiIdentity {
  if (typeof window === 'undefined') {
    return {
      userId: generateId('usr'),
      sessionId: generateId('ses'),
    };
  }

  try {
    let userId = window.sessionStorage.getItem(USER_ID_STORAGE_KEY);
    if (!userId) {
      userId = generateId('usr');
      window.sessionStorage.setItem(USER_ID_STORAGE_KEY, userId);
    }

    let sessionId = window.sessionStorage.getItem(SESSION_ID_STORAGE_KEY);
    if (!sessionId) {
      sessionId = generateId('ses');
      window.sessionStorage.setItem(SESSION_ID_STORAGE_KEY, sessionId);
    }

    return { userId, sessionId };
  } catch {
    return {
      userId: generateId('usr'),
      sessionId: generateId('ses'),
    };
  }
}

export function resetAiSession(nextSessionId = generateId('ses')): AiIdentity {
  if (typeof window === 'undefined') {
    return {
      userId: generateId('usr'),
      sessionId: nextSessionId,
    };
  }

  try {
    let userId = window.sessionStorage.getItem(USER_ID_STORAGE_KEY);
    if (!userId) {
      userId = generateId('usr');
      window.sessionStorage.setItem(USER_ID_STORAGE_KEY, userId);
    }
    window.sessionStorage.setItem(SESSION_ID_STORAGE_KEY, nextSessionId);
    return { userId, sessionId: nextSessionId };
  } catch {
    return {
      userId: generateId('usr'),
      sessionId: nextSessionId,
    };
  }
}

// Pages no ejecuta los proxies de Next. El servidor local sigue usando el mismo origen.
const aiBase = process.env.NEXT_PUBLIC_BASE_PATH
  ? (process.env.NEXT_PUBLIC_API_URL ?? '').replace(/\/+$/, '')
  : '';

export function getBackendWsUrl(): string {
  const rawBase =
    process.env.NEXT_PUBLIC_API_URL?.trim() ||
    `http://127.0.0.1:${process.env.NEXT_PUBLIC_WIEL_PORT || 8000}`;

  const normalized = rawBase.replace(/\/+$/, '');
  const wsBase = normalized.startsWith('ws://') || normalized.startsWith('wss://')
    ? normalized
    : normalized.replace(/^http(s?):\/\//i, 'ws$1://');

  return `${wsBase}/api/ai/live`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function parseSseJson(rawData: string): unknown {
  if (!rawData) return {};
  try {
    return JSON.parse(rawData) as unknown;
  } catch {
    return { text: rawData };
  }
}

function dispatchSseEvent(
  eventName: string,
  rawData: string,
  callbacks: StreamAiChatCallbacks
): void {
  const parsed = parseSseJson(rawData);
  const record = isRecord(parsed) ? parsed : { text: String(parsed) };
  const resolvedEvent =
    eventName === 'message' && typeof record.type === 'string' ? record.type : eventName;

  switch (resolvedEvent) {
    case 'meta': {
      callbacks.onMeta?.(record as AiMetaPayload);
      break;
    }
    case 'delta':
    case 'token':
    case 'chunk': {
      const text =
        typeof record.text === 'string'
          ? record.text
          : typeof record.delta === 'string'
            ? record.delta
            : typeof record.content === 'string'
              ? record.content
              : '';
      if (text.length > 0) {
        callbacks.onDelta?.(text);
      }
      break;
    }
    case 'tool_call': {
      const name =
        typeof record.name === 'string'
          ? record.name
          : typeof record.tool === 'string'
            ? record.tool
            : 'tool';
      callbacks.onToolCall?.(name);
      break;
    }
    case 'tool_result': {
      const name =
        typeof record.name === 'string'
          ? record.name
          : typeof record.tool === 'string'
            ? record.tool
            : 'tool';
      const status = typeof record.status === 'string' ? record.status : 'ok';
      callbacks.onToolResult?.(name, status);
      break;
    }
    case 'done': {
      callbacks.onDone?.(record as AiDonePayload);
      break;
    }
    case 'error': {
      const detail =
        typeof record.detail === 'string'
          ? record.detail
          : typeof record.error === 'string'
            ? record.error
            : typeof record.message === 'string'
              ? record.message
              : 'Ocurrió un error al procesar tu consulta.';
      callbacks.onError?.(detail);
      break;
    }
    default: {
      if (typeof record.text === 'string' && record.text.length > 0) {
        callbacks.onDelta?.(record.text);
      }
      break;
    }
  }
}

function processSseBlock(block: string, callbacks: StreamAiChatCallbacks): void {
  const lines = block.split('\n');
  let eventName = 'message';
  const dataLines: string[] = [];

  for (const line of lines) {
    if (!line || line.startsWith(':')) {
      continue;
    }
    if (line.startsWith('event:')) {
      eventName = line.slice(6).trim() || 'message';
    } else if (line.startsWith('data:')) {
      const raw = line.slice(5);
      dataLines.push(raw.startsWith(' ') ? raw.slice(1) : raw);
    }
  }

  if (dataLines.length === 0) return;
  const rawData = dataLines.join('\n');
  if (rawData === '[DONE]') return;

  dispatchSseEvent(eventName, rawData, callbacks);
}

async function extractErrorDetail(response: Response): Promise<string> {
  try {
    const contentType = response.headers.get('content-type') ?? '';
    if (contentType.includes('application/json')) {
      const data = (await response.json()) as unknown;
      if (isRecord(data)) {
        if (typeof data.detail === 'string' && data.detail) return data.detail;
        if (typeof data.error === 'string' && data.error) return data.error;
        if (typeof data.message === 'string' && data.message) return data.message;
      }
    }
    const text = (await response.text()).trim();
    if (text) return text;
  } catch {
    // Fallback to HTTP status message
  }
  return `Error del servidor (${response.status}).`;
}

export async function streamAiChat(
  params: StreamAiChatParams,
  callbacks: StreamAiChatCallbacks,
  signal?: AbortSignal
): Promise<void> {
  if (signal?.aborted) return;

  const userId = params.userId || getOrCreateAiIdentity().userId;

  let response: Response;
  try {
    response = await fetch(`${aiBase}/api/ai/chat`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        'X-Wiel-User-Id': userId,
      },
      body: JSON.stringify({
        message: params.message,
        session_id: params.sessionId,
        tier: params.tier ?? 'flash',
        local_request: params.localRequest,
        history: params.history,
        selected_symbol: params.selectedSymbol ?? null,
        portfolio_authorized: Boolean(params.portfolioAuthorized),
        frontend_context: params.frontendContext ?? {},
      }),
      cache: 'no-store',
      signal,
    });
  } catch (err) {
    if (signal?.aborted || (err instanceof Error && err.name === 'AbortError')) {
      return;
    }
    callbacks.onError?.(
      err instanceof Error ? err.message : 'No se pudo conectar con el asistente.'
    );
    return;
  }

  if (!response.ok) {
    if (signal?.aborted) return;
    const detail = await extractErrorDetail(response);
    callbacks.onError?.(detail);
    return;
  }

  if (!response.body) {
    callbacks.onError?.('El servidor no devolvió un stream SSE válido.');
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  try {
    while (true) {
      if (signal?.aborted) break;

      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      buffer = buffer.replace(/\r\n/g, '\n');

      let separatorIndex = buffer.indexOf('\n\n');
      while (separatorIndex !== -1) {
        const block = buffer.slice(0, separatorIndex);
        buffer = buffer.slice(separatorIndex + 2);
        if (block.trim().length > 0) {
          processSseBlock(block, callbacks);
        }
        separatorIndex = buffer.indexOf('\n\n');
      }
    }

    buffer += decoder.decode();
    buffer = buffer.replace(/\r\n/g, '\n');
    if (!signal?.aborted && buffer.trim().length > 0) {
      for (const block of buffer.split('\n\n')) {
        if (block.trim().length > 0) {
          processSseBlock(block, callbacks);
        }
      }
    }
  } catch (err) {
    if (signal?.aborted || (err instanceof Error && err.name === 'AbortError')) {
      return;
    }
    callbacks.onError?.(
      err instanceof Error ? err.message : 'Se interrumpió la respuesta del asistente.'
    );
  } finally {
    try {
      reader.releaseLock();
    } catch {
      // Reader already released
    }
  }
}

export async function fetchAiStatus(signal?: AbortSignal): Promise<AiStatusResponse> {
  const response = await fetch(`${aiBase}/api/ai/status`, {
    method: 'GET',
    cache: 'no-store',
    signal,
  });

  if (!response.ok) {
    throw new Error(await extractErrorDetail(response));
  }

  const raw = (await response.json()) as Record<string, unknown>;
  const rawVoices = Array.isArray(raw.voices) ? raw.voices : [];
  const voices = rawVoices.filter(
    (v): v is VoiceName => typeof v === 'string' && VALID_VOICES.has(v as VoiceName)
  );

  return {
    provider: typeof raw.provider === 'string' ? raw.provider : 'vertex',
    chatModel:
      typeof raw.chatModel === 'string'
        ? raw.chatModel
        : typeof raw.chat_model === 'string'
          ? raw.chat_model
          : '',
    liveModel:
      typeof raw.liveModel === 'string'
        ? raw.liveModel
        : typeof raw.live_model === 'string'
          ? raw.live_model
          : '',
    voices: voices.length > 0 ? voices : ['Aoede', 'Kore', 'Puck', 'Charon', 'Fenrir', 'Zephyr'],
    maxDurationSec:
      typeof raw.maxDurationSec === 'number'
        ? raw.maxDurationSec
        : typeof raw.max_duration_sec === 'number'
          ? raw.max_duration_sec
          : 300,
  };
}

export async function clearAiSession(sessionId: string, userId: string): Promise<void> {
  const response = await fetch(`${aiBase}/api/ai/sessions/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
    headers: {
      'X-Wiel-User-Id': userId,
    },
    cache: 'no-store',
  });

  if (!response.ok && response.status !== 404) {
    throw new Error(await extractErrorDetail(response));
  }
}
