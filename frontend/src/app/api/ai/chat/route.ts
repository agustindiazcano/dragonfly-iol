export const dynamic = 'force-dynamic';

const BACKEND_URL = (
  process.env.WIEL_BACKEND_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  `http://127.0.0.1:${process.env.NEXT_PUBLIC_WIEL_PORT || 8000}`
).replace(/\/+$/, '');

const NO_CACHE_HEADERS = {
  'Cache-Control': 'no-cache, no-store',
};

export async function POST(request: Request) {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return Response.json(
      { detail: 'El cuerpo de la solicitud debe ser JSON válido.' },
      { status: 400, headers: NO_CACHE_HEADERS }
    );
  }

  const forwardHeaders: Record<string, string> = {
    'Content-Type': 'application/json',
    Accept: 'text/event-stream',
  };
  const userId = request.headers.get('x-wiel-user-id');
  if (userId) {
    forwardHeaders['X-Wiel-User-Id'] = userId;
  }

  try {
    const upstream = await fetch(`${BACKEND_URL}/api/ai/chat`, {
      method: 'POST',
      headers: forwardHeaders,
      body: JSON.stringify(body),
      cache: 'no-store',
      signal: request.signal,
    });

    if (!upstream.ok) {
      const contentType = upstream.headers.get('content-type') ?? '';
      if (contentType.includes('application/json')) {
        const errorJson = await upstream.json();
        return Response.json(errorJson, {
          status: upstream.status,
          headers: NO_CACHE_HEADERS,
        });
      }
      const errorText = await upstream.text();
      return Response.json(
        { detail: errorText || `Error del servicio de IA (${upstream.status}).` },
        { status: upstream.status, headers: NO_CACHE_HEADERS }
      );
    }

    if (!upstream.body) {
      return Response.json(
        { detail: 'El backend de IA no devolvió un stream SSE.' },
        { status: 503, headers: NO_CACHE_HEADERS }
      );
    }

    return new Response(upstream.body, {
      status: 200,
      headers: {
        'Content-Type': 'text/event-stream; charset=utf-8',
        'Cache-Control': 'no-cache, no-store',
        Connection: 'keep-alive',
        'X-Accel-Buffering': 'no',
      },
    });
  } catch (err) {
    if (request.signal.aborted || (err instanceof Error && err.name === 'AbortError')) {
      return new Response(null, { status: 499, headers: NO_CACHE_HEADERS });
    }
    return Response.json(
      { detail: 'No se pudo conectar con el servicio de IA.' },
      { status: 503, headers: NO_CACHE_HEADERS }
    );
  }
}
