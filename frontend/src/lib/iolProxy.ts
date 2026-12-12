const headers = { 'Cache-Control': 'no-store' };

export async function proxyIol(request: Request) {
  const host = request.headers.get('host') ?? '';
  if (process.env.NODE_ENV !== 'development' || !/^(localhost|127\.0\.0\.1)(:\d+)?$/.test(host)) {
    return Response.json({ detail: 'La cuenta IOL está disponible solo en la terminal local.' }, { status: 403, headers });
  }

  const port = Number(process.env.NEXT_PUBLIC_WIEL_PORT || 8000);
  const url = new URL(request.url);
  const endpoint = url.pathname.split('/').pop();
  if (!endpoint || !['quotes', 'history', 'portfolio', 'activities', 'monitor', 'stops', 'status', 'orders'].includes(endpoint)) {
    return new Response(null, {status: 404});
  }
  const post = request.method === 'POST';
  const origin = request.headers.get('origin') ?? '';
  if (post && (!['monitor', 'orders'].includes(endpoint) || origin !== 'http://' + host ||
      !request.headers.get('content-type')?.startsWith('application/json'))) {
    return new Response(null, {status: 403});
  }
  const query = new URLSearchParams();
  for (const key of ['country', 'symbol', 'timeframe', 'progressive', 'order_id']) {
    const value = url.searchParams.get(key);
    if (value) query.set(key, value);
  }
  try {
    const upstream = await fetch(`http://127.0.0.1:${port}/${endpoint}?${query}`, {
      method: post ? 'POST' : 'GET',
      ...(post && {headers: {'Content-Type':'application/json', Origin:origin,
        ...(endpoint === 'orders' && {Authorization: request.headers.get('authorization') ?? ''})}, body:await request.text()}),
      cache: 'no-store',
      signal: AbortSignal.timeout(40_000),
    });
    return Response.json(await upstream.json(), { status: upstream.status, headers });
  } catch {
    return Response.json({ detail: 'No se pudo conectar con el backend de IOL.' }, { status: 503, headers });
  }
}
