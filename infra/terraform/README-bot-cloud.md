# Bot en la nube (Cloud Run + Cloud Scheduler) — guía de aplicación

**Estado: preparado, NO aplicado.** Todo es PAPER (simulado): el bot nunca envía órdenes a IOL, solo lee precios con la conexión de solo lectura de cada usuario. Una persona decide cuándo aplicarlo.

## Cómo funciona
`Cloud Scheduler` (cada minuto, lun-vie 10:00-17:59 hora de Buenos Aires) → `POST /internal/bot/tick` en Cloud Run con un token OIDC de la service account `wiel-scheduler`. El backend verifica el token (firma de Google, audiencia = URL del servicio, email = `BOT_TICK_SA_EMAIL`) y corre una iteración por usuario con el bot encendido, guardando todo en Cloud SQL (tablas `bot_cloud_*`, creadas solas al primer uso). Sin loop dentro del proceso: Cloud Run sigue en `min-instances 0`.

## Checklist de aplicación (en este orden)
| # | Quién | Acción | Comando |
|---|---|---|---|
| 1 | Persona | Revisar y mergear el PR. El workflow `deploy.yml` redespliega solo el backend con las variables nuevas (`BOT_TICK_SA_EMAIL`, `BOT_CLOUD_DISABLED=0`). Hasta el paso 3 nadie llama al tick: `/api/bot/start` ya guarda el estado pero no se opera. | merge en GitHub |
| 2 | Persona | Ver el plan de Terraform (no cambia nada) | `cd infra/terraform && terraform init && terraform plan -var enable_bot_scheduler=true -var bot_scheduler_paused=true` |
| 3 | Persona | Crear la service account y el job **en pausa** | `terraform apply -var enable_bot_scheduler=true -var bot_scheduler_paused=true` |
| 4 | Persona | Verificar que el backend reconoce la identidad: `BOT_TICK_SA_EMAIL` debe ser `wiel-scheduler@nasa-tango-horizon.iam.gserviceaccount.com` (ya lo fija `deploy.sh`). | `gcloud run services describe wiel-api --region us-central1 --format='value(spec.template.spec.containers[0].env)'` |
| 5 | Persona | Prueba manual de un tick con el job en pausa | `gcloud scheduler jobs run wiel-bot-tick --location us-central1` y mirar Logs (`jsonPayload.component="bot_cloud"`) |
| 6 | Persona | Reanudar el job | `terraform apply -var enable_bot_scheduler=true -var bot_scheduler_paused=false` (o `gcloud scheduler jobs resume wiel-bot-tick --location us-central1`) |
| 7 | Usuario | Con sesión iniciada, abrir `GET /api/bot/cloud-check`: debe dar `"ok": true`, `last_tick` reciente y `global_off: null`. | desde la web o `curl -H "Authorization: Bearer <JWT>" <URL>/api/bot/cloud-check` |

No hace falta crear secretos nuevos: la autenticación del tick es OIDC (sin secreto). Opcional, solo para pruebas manuales: secreto compartido `wiel-bot-tick-secret` en Secret Manager montado como `BOT_TICK_SECRET` (se envía en el header `X-Tick-Secret`). No lo crees si no lo necesitás: dejarlo sin configurar es lo más seguro.

Permisos: la service account `wiel-scheduler` no recibe roles de proyecto (el servicio es público y la app valida el token). La service account del backend (`wiel-sa`) no cambia.

## Apagado y rollback
| Qué | Cómo | Efecto |
|---|---|---|
| Apagar un usuario | `POST /api/bot/stop` (o el agente con `stop_bot`) | Ese bot deja de operar; las posiciones simuladas quedan como están. |
| Apagado global inmediato | `gcloud scheduler jobs pause wiel-bot-tick --location us-central1` | Nadie llama al tick. Se retoma con `resume`. |
| Apagado global por la app | `gcloud run services update wiel-api --region us-central1 --update-env-vars BOT_CLOUD_DISABLED=1` | El tick responde `apagado_global` y `/api/bot/start` da 503. |
| Apagado global por base | `INSERT INTO bot_cloud_config (key, value) VALUES ('global_off', '1');` (borrar la fila lo revierte) | Igual que arriba, sin redeploy. |
| Rollback completo | `terraform destroy -target=google_cloud_scheduler_job.bot_tick -target=google_service_account.bot_scheduler` y, si se quiere, revertir el PR | Vuelve a no haber ejecución en la nube. Las tablas `bot_cloud_*` pueden quedar. |
| Volver al 503 anterior en `/start` | variable `WIEL_BOT_CLOUD=0` en Cloud Run | Modo nube desactivado. |

Apagados automáticos por usuario: `errores_repetidos` (5 ticks seguidos con error), `max_drawdown` o `limite_de_riesgo` (cierra todo al último precio simulado y apaga). Quedan en `bot_cloud_audit` y en `GET /api/bot/status` (`cloud.stop_reason`).

## Costo mensual aproximado (verificar con la calculadora de GCP)
Supuestos: 8 h x ~21 días hábiles = ~10.000 ticks/mes, 10-20 s de CPU de 1 vCPU por tick con unos pocos usuarios.
| Concepto | Estimado |
|---|---|
| Cloud Scheduler (1 job; 3 gratis por cuenta) | USD 0 |
| Cloud Run por solicitud (~100.000-200.000 vCPU-s y ~1 GiB-s por tick; capa gratuita 180.000 vCPU-s y 360.000 GiB-s) | USD 0 a 3 |
| Cloud SQL (ya existe, `db-f1-micro`; tablas nuevas livianas) | sin costo adicional |
| Logs (líneas JSON, un par por tick) | USD 0 (bajo la capa gratuita) |
| **Total adicional** | **~USD 0-3 por mes** |

Alternativa descartada: Cloud Run con `--min-instances 1 --no-cpu-throttling` y un loop continuo. 1 vCPU + 1 GiB siempre encendidos = ~2,6 M s/mes: ~USD 45-60 por mes, todo el mes aunque el mercado esté cerrado, y un solo proceso con estado en memoria que se pierde si la instancia se recicla. El modo tick es ~20 veces más barato, y tolera reinicios porque el estado vive en Cloud SQL.
