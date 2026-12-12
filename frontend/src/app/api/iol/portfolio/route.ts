const headers = { 'Cache-Control': 'no-store' };

export async function GET(request: Request) {
  const host = request.headers.get('host') ?? '';
  if (process.env.NODE_ENV !== 'development' || !/^(localhost|127\.0\.0\.1)(:\d+)?$/.test(host)) {
    return Response.json({ detail: 'La cuenta IOL está disponible solo en la terminal local.' }, { status: 403, headers });
  }

  const country = new URL(request.url).searchParams.get('country') ?? 'argentina';
  if (country !== 'argentina' && country !== 'estados_Unidos') {
    return Response.json({ detail: 'País no válido.' }, { status: 400, headers });
  }

  try {
    const upstream = await fetch(`http://127.0.0.1:8000/portfolio?country=${country}`, {
      cache: 'no-store',
      signal: AbortSignal.timeout(15_000),
    });
    return Response.json(await upstream.json(), { status: upstream.status, headers });
  } catch {
    return Response.json({ detail: 'No se pudo conectar con el backend de IOL.' }, { status: 503, headers });
  }
}
