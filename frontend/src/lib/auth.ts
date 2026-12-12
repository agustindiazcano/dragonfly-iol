export type AuthUser = { id: string; email: string; verified?: boolean };
export type Session = { token: string; user: AuthUser };
export type StateKey = 'bot' | 'strategy' | 'preferences' | 'monitor' | 'chats';
export type CloudState = Partial<Record<StateKey, { value: Record<string, unknown>; updatedAt: string }>>;

const STORAGE_KEY = 'wiel.auth.v1';

// En Pages se llama directo a Cloud Run; en local, al backend de esta máquina.
export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ||
  `http://127.0.0.1:${Number(process.env.NEXT_PUBLIC_WIEL_PORT || 8000)}`;

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export function loadSession(): Session | null {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null');
    return typeof raw?.token === 'string' && typeof raw?.user?.id === 'string' ? raw : null;
  } catch {
    return null;
  }
}

export function saveSession(session: Session | null) {
  try {
    if (session) localStorage.setItem(STORAGE_KEY, JSON.stringify(session));
    else localStorage.removeItem(STORAGE_KEY);
  } catch { /* Navegación privada: la sesión dura solo esta pestaña */ }
}

export async function api<T>(path: string, init: RequestInit & { token?: string } = {}): Promise<T> {
  const { token, headers, ...rest } = init;
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...rest,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...headers,
      },
    });
  } catch {
    throw new ApiError(0, 'No se pudo conectar con el servidor.');
  }
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof body?.detail === 'string' ? body.detail : 'Error inesperado del servidor.';
    throw new ApiError(response.status, detail);
  }
  return body as T;
}

export const authenticate = (mode: 'login' | 'register', email: string, password: string) =>
  api<Session>(`/api/auth/${mode}`, { method: 'POST', body: JSON.stringify({ email, password }) });

export const fetchMe = (token: string) =>
  api<{ user: AuthUser; token?: string }>('/api/auth/me', { token });

export const sendVerification = (token: string) =>
  api<void>('/api/auth/send-verification', { method: 'POST', token });

export const verifyEmail = (token: string) =>
  api<void>('/api/auth/verify', { method: 'POST', body: JSON.stringify({ token }) });

export const forgotPassword = (email: string) =>
  api<void>('/api/auth/forgot', { method: 'POST', body: JSON.stringify({ email }) });

export const resetPassword = (token: string, password: string) =>
  api<void>('/api/auth/reset', { method: 'POST', body: JSON.stringify({ token, password }) });

export const deleteState = (token: string, key: StateKey) =>
  api<void>(`/api/user/state/${key}`, { method: 'DELETE', token });

/** Pide al backend la URL de IOL para autenticarse; el front redirige ahí. */
export const iolConnectStart = (token: string) =>
  api<{ url: string }>('/api/iol/connect/start', { method: 'POST', token });

export const iolConnection = (token: string) =>
  api<{ connected: boolean; connectedAt: string | null; accessMode: string | null }>('/api/iol/connection', { token });

export const iolDisconnect = (token: string) =>
  api<void>('/api/iol/connection', { method: 'DELETE', token });

export const fetchState = (token: string) => api<CloudState>('/api/user/state', { token });

export const putState = (token: string, key: StateKey, value: Record<string, unknown>) =>
  api<{ updatedAt: string }>(`/api/user/state/${key}`, {
    method: 'PUT', token, body: JSON.stringify({ value }),
  });
