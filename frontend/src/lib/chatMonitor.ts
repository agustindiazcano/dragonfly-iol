const url = '/api/iol/monitor';
const alertKeys = { telegram: 'telegram', dots: 'dots', operaciones: 'trades', stops: 'stops' } as const;

function parseMonitor(text: string) {
  const q = text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[.!]+$/, '').trim().replace(/\s+/g, ' ')
    .replace(/^por favor,? /, '').replace(/,? por favor$/, '');
  if (/^(?:(?:apaga|pausa|detene)r? (?:el )?bot|cancela(?:r)? (?:las )?(?:operaciones|propuestas)(?: pendientes)? del bot)$/.test(q)) {
    return { action: 'pause' } as const;
  }
  if (/^(?:vende(?:r)?|cerra(?:r)?) (?:todo|todas las posiciones)(?: simuladas?| del bot| del simulador)?$/.test(q)) {
    return { action: 'close_all' } as const;
  }
  const match = /^(activar?|desactivar?) (?:las )?(?:alertas|notificaciones) (?:de |por |en )?(telegram|dots|operaciones|stops)$/.exec(q);
  if (!match) return null;
  const name = match[2] as keyof typeof alertKeys;
  return { action: 'alerts', name, key: alertKeys[name], enabled: match[1].startsWith('activa') } as const;
}

export function isMonitorAction(text: string): boolean {
  return parseMonitor(text) !== null;
}

export async function monitorAction(text: string, confirm: boolean): Promise<string> {
  const cmd = parseMonitor(text);
  if (!cmd) return 'No reconocí un comando del monitor.';
  if (process.env.NEXT_PUBLIC_BASE_PATH) return 'El monitor simulado solo está disponible en la terminal local de Wiel.';
  if (confirm !== true) {
    if (cmd.action === 'close_all') {
      return '¿Confirmás cerrar todas las posiciones simuladas al último precio registrado, aunque esté desactualizado? Se pausará el bot y se cancelarán sus propuestas. No se enviarán órdenes a IOL.';
    }
    if (cmd.action === 'pause') return '¿Confirmás pausar el bot y cancelar sus propuestas? Las posiciones simuladas seguirán abiertas con los stops automáticos pausados.';
    return `¿Confirmás ${cmd.enabled ? 'activar' : 'desactivar'} las alertas de ${cmd.name} del monitor local?`;
  }

  try {
    let payload: Record<string, unknown> = { action: cmd.action };
    if (cmd.action === 'close_all') payload.confirmed = true;
    if (cmd.action === 'alerts') {
      const state = await fetch(url, { cache: 'no-store' });
      if (!state.ok) return 'No pude consultar la configuración del monitor local.';
      const { alerts } = await state.json();
      if (typeof alerts?.[cmd.key] !== 'boolean') return 'Falta la configuración de alertas.';
      payload = { action: 'alerts', alerts: { ...alerts, [cmd.key]: cmd.enabled } };
    }
    const response = await fetch(url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (!response.ok) return typeof result.detail === 'string' ? result.detail : 'No se pudo aplicar el comando.';
    if (cmd.action === 'close_all') {
      return `Bot pausado y propuestas canceladas. Cerré ${result.closed} posiciones simuladas al último precio registrado. No se enviaron órdenes a IOL.`;
    }
    if (cmd.action === 'pause') return 'Bot pausado y propuestas canceladas. Las posiciones simuladas se conservan con los stops automáticos pausados.';
    const extra = cmd.enabled && cmd.key === 'dots' ? ' Dots usa el archivo local de avisos.' : '';
    return `Alertas de ${cmd.name} ${cmd.enabled ? 'activadas' : 'desactivadas'} en el monitor local.${extra}`;
  } catch {
    return 'No pude verificar el resultado. Revisá el monitor local antes de repetir el comando.';
  }
}
