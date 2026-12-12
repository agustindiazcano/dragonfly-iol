export const dynamic = 'force-dynamic';

const BACKEND_URL = (
  process.env.WIEL_BACKEND_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  `http://127.0.0.1:${process.env.NEXT_PUBLIC_WIEL_PORT || 8000}`
).replace(/\/+$/, '');

const NO_STORE_HEADERS = {
  'Cache-Control': 'no-store',
};

export async function DELETE(
  request: Request,
  context: { params: Promise<{ sessionId: string }> }
) {
  const { sessionId } = await context.params;
  if (!sessionId) {
    return Response.json(
      { detail: 'Falta el identificador de sesión.' },
      { status: 400, headers: NO_STORE_HEADERS }
    );
  }

  const forwardHeaders: Record<string, string> = {};
  const userId = request.headers.get('x-wiel-user-id');
  if (userId) {
    forwardHeaders['X-Wiel-User-Id'] = userId;
  }

  const timeoutSignal = AbortSignal.timeout(10_000);
  const signal =
    typeof AbortSignal.any === 'function'
      ? AbortSignal.any([request.signal, timeoutSignal])
      : timeoutSignal;

  try {
    const upstream = await fetch(
      `${BACKEND_URL}/api/ai/sessions/${encodeURIComponent(sessionId)}`,
      {
        method: 'DELETE',
        headers: forwardHeaders,
        cache: 'no-store',
        signal,
      }
    );

    if (upstream.status === 204) {
      return new Response(null, { status: 204, headers: NO_STORE_HEADERS });
    }

    const contentType = upstream.headers.get('content-type') ?? '';
    if (contentType.includes('application/json')) {
      return Response.json(await upstream.json(), {
        status: upstream.status,
        headers: NO_STORE_HEADERS,
      });
    }

    const text = await upstream.text();
    return Response.json(
      { detail: text || `Error del servicio de IA (${upstream.status}).` },
      { status: upstream.status, headers: NO_STORE_HEADERS }
    );
  } catch {
    return Response.json(
      { detail: 'No se pudo conectar con el servicio de IA.' },
      { status: 503, headers: NO_STORE_HEADERS }
    );
  }
}
