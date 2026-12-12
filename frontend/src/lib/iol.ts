/**
 * InvertirOnline (IOL) API v2 server-side client.
 * Activates automatically when IOL_USERNAME and IOL_PASSWORD are set in .env.local.
 */

interface IolTokenCache {
  accessToken: string;
  refreshToken: string;
  expiresAt: number;
}

export interface IolPanelTitulo {
  simbolo: string;
  descripcion?: string;
  puntas?: {
    cantidadCompra?: number;
    precioCompra?: number;
    precioVenta?: number;
    cantidadVenta?: number;
  };
  ultimoPrecio?: number;
  variacionPorcentual?: number;
  volumen?: number;
  cantidadOperaciones?: number;
  tipoOpcion?: string;
  precioEjercicio?: number;
  fechaVencimiento?: string;
  moneda?: string;
}

export interface IolCandle {
  fechaHora: string;
  apertura: number;
  maximo: number;
  minimo: number;
  ultimoPrecio: number;
  volumenNominal?: number;
}

let tokenCache: IolTokenCache | null = null;

export function isIolConfigured(): boolean {
  return Boolean(process.env.IOL_USERNAME && process.env.IOL_PASSWORD);
}

async function getIolToken(): Promise<string | null> {
  if (!isIolConfigured()) return null;

  const now = Date.now();
  if (tokenCache && now < tokenCache.expiresAt - 60_000) {
    return tokenCache.accessToken;
  }

  const body = new URLSearchParams();
  if (tokenCache?.refreshToken) {
    body.set('refresh_token', tokenCache.refreshToken);
    body.set('grant_type', 'refresh_token');
  } else {
    body.set('username', process.env.IOL_USERNAME!);
    body.set('password', process.env.IOL_PASSWORD!);
    body.set('grant_type', 'password');
  }

  try {
    const res = await fetch('https://api.invertironline.com/token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: body.toString(),
      cache: 'no-store',
    });

    if (!res.ok) {
      tokenCache = null;
      return null;
    }

    const data = (await res.json()) as {
      access_token: string;
      refresh_token: string;
      expires_in: number;
    };

    tokenCache = {
      accessToken: data.access_token,
      refreshToken: data.refresh_token,
      expiresAt: now + (data.expires_in || 900) * 1000,
    };
    return tokenCache.accessToken;
  } catch {
    tokenCache = null;
    return null;
  }
}

export async function fetchIolPanel(
  instrumento: string,
  panel: string,
  pais: 'argentina' | 'estados_Unidos'
): Promise<IolPanelTitulo[]> {
  const token = await getIolToken();
  if (!token) return [];

  try {
    const url = `https://api.invertironline.com/api/v2/Cotizaciones/${encodeURIComponent(
      instrumento
    )}/${encodeURIComponent(panel)}/${pais}`;
    const res = await fetch(url, {
      headers: { Authorization: `Bearer ${token}` },
      cache: 'no-store',
    });
    if (!res.ok) return [];
    const data = (await res.json()) as { titulos?: IolPanelTitulo[] };
    return Array.isArray(data.titulos) ? data.titulos : [];
  } catch {
    return [];
  }
}

export async function fetchIolHistory(
  mercado: 'bCBA' | 'nYSE' | 'nASDAQ',
  simbolo: string,
  fechaDesde: string,
  fechaHasta: string
): Promise<IolCandle[]> {
  const token = await getIolToken();
  if (!token) return [];

  try {
    const url = `https://api.invertironline.com/api/v2/${mercado}/Titulos/${encodeURIComponent(
      simbolo
    )}/Cotizacion/seriehistorica/${fechaDesde}/${fechaHasta}/ajustada`;
    const res = await fetch(url, {
      headers: { Authorization: `Bearer ${token}` },
      cache: 'no-store',
    });
    if (!res.ok) return [];
    const data = await res.json();
    return Array.isArray(data) ? (data as IolCandle[]) : [];
  } catch {
    return [];
  }
}
