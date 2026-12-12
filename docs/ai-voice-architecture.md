# Arquitectura de Voz e IA en Tiempo Real (Gemini Live API & Vertex AI)

> Auditoría técnica sobre el worktree `feat/gemini-ai-voice` (`nasa-tango-horizon`) — Diciembre 2026.

---

## 1. Resumen Ejecutivo y Hallazgos Críticos

La arquitectura actual combina:
- **Chat por texto (SSE)** vía endpoint OpenAI-compatible de Vertex AI (`backend/app/llm/vertex.py`, `backend/app/ai/chat.py`) usando la familia **Gemini 4** (`google/gemini-4-carbon`, `google/gemini-4-neon`, `google/gemini-4-hydrogen`).
- **Voz bidireccional en tiempo real (WebSocket)** vía proxy FastAPI (`backend/app/ai/live.py`) hacia **Gemini Live API** (`BidiGenerateContent`), con ejecución de herramientas server-side y fallback opcional a Gemini Developer API.

Durante la auditoría contra la documentación oficial vigente de Google Cloud Vertex AI y Gemini API se detectaron **4 bloqueantes críticos en el código actual** que impiden que la voz funcione en producción tal como está configurada:

1. **Modelo Vertex Live por defecto apagado (`live.py:45`)**: `DEFAULT_VERTEX_LIVE_MODEL = "gemini-live-2.5-flash-preview"` fue **deprecado y dado de baja el 9 de diciembre de 2025**. Las conexiones con este ID fallarán. Además, su sucesor GA `gemini-live-2.5-flash-native-audio` tiene fecha de retiro el **13 de diciembre de 2026**. El modelo GA vigente recomendado es **`gemini-4-live`** (lanzado el 2 de diciembre de 2026).
2. **Enrutamiento regional forzado incompatible con Gemini 4 Live (`live.py:284-285`)**: `live.py` convierte `vertex_location == "global"` en `"us-central1"` y apunta a `wss://us-central1-aiplatform.googleapis.com/...`. Sin embargo, **`gemini-4-live` en Vertex AI requiere `location="global"`** (`wss://aiplatform.googleapis.com/...`); enviarlo a `us-central1` produce errores `404` / cierre WebSocket `1008`.
3. **URL incorrecta en fallback Gemini Developer API (`live.py:316-318`)**: `live.py` usa `google.ai.generativelanguage.v1beta.BidiGenerateContentService/BidiGenerateContent`, pero el servicio oficial es **`google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent`** (con punto, no barra).
4. **Desalineación en `deploy.sh` / Cloud Run (`main.tf`, `deploy.sh`, `live.py`)**:
   - `main.tf` y `deploy.sh` fijan `timeout = 300s`, pero `live.py:472` define `ai_voice_max_duration_sec = 600` (Cloud Run cortará el WebSocket a los 5 minutos).
   - `deploy.sh` omite `--session-affinity` (sí presente en `main.tf`), omite `ALLOWED_ORIGINS` (sobrescribiendo variables de entorno y bloqueando el WebSocket en producción con código `1008`), y omite variables `VERTEX_LIVE_MODEL` / `GEMINI_LIVE_MODEL`.

---

## 2. Modelos Verificados y Recomendados

### 2.1. Modelos de Chat (OpenAI-Compatible)

Configurados en `backend/app/config.py`, `backend/app/llm/vertex.py`, `infra/terraform/main.tf` y `deploy.sh`.

| Tier interno | Vertex AI (`endpoints/openapi`) | Gemini Developer API (`v1beta/openai/`) | Estado (Dic 2026) | Uso recomendado en Wiel |
| :--- | :--- | :--- | :--- | :--- |
| `carbon` / `large` | `google/gemini-4-carbon` | `gemini-4-carbon` | **Vigente (GA)** | Análisis profundo, razonamiento complejo multi-paso |
| `neon` / `medium` | `google/gemini-4-neon` | `gemini-4-neon` | **Vigente (GA)** | Tier por defecto de chat (`ChatRequest.tier = "neon"`), balance costo/calidad |
| `hydrogen` / `fast` | `google/gemini-4-hydrogen` | `gemini-4-hydrogen` | **Vigente (GA)** | Tareas rápidas de baja latencia y alto volumen |
| Fallback estable anterior | `google/gemini-2.5-pro` / `google/gemini-2.5-flash` | `gemini-2.5-pro` / `gemini-2.5-flash` | **Vigente (GA)** | Alternativa si el proyecto GCP no tuviera cuota/acceso habilitado a Gemini 4 |

**Observaciones sobre la configuración actual de chat:**
- Los IDs `google/gemini-4-carbon`, `google/gemini-4-neon` y `google/gemini-4-hydrogen` son **válidos y oficiales** en Vertex AI bajo `location="global"` (`https://aiplatform.googleapis.com/v1beta1/projects/{project}/locations/global/endpoints/openapi` o `/v1/`).
- En `vertex.py:83` y `chat.py:396`, se envía `extra_body={"reasoning_effort": "low"}`; esto es compatible con el endpoint OpenAI de Vertex AI y Gemini Developer API, mapeando al parámetro `thinking_level` de Gemini 4.
- Tener en cuenta que `config.py` usa `/v1beta1/.../endpoints/openapi`, mientras que la documentación actual también expone `/v1/.../endpoints/openapi` (ambas rutas operan en `global`).

### 2.2. Modelos de Voz en Tiempo Real (Gemini Live API)

| Proveedor | Configurado actualmente en `live.py` | Estado actual | Modelo oficial recomendado |
| :--- | :--- | :--- | :--- |
| **Vertex AI Live** | `gemini-live-2.5-flash-preview` | **APAGADO (09-dic-2025)** — No funcional | **`gemini-4-live`** (`projects/{PROJECT_ID}/locations/global/publishers/google/models/gemini-4-live`) |
| **Vertex AI Live (GA 2.5)** | *(no usado)* | **Retiro programado: 13-dic-2026** | No usar en desarrollos nuevos; migrar a `gemini-4-live` |
| **Gemini Developer API Live** | `gemini-2.5-flash-native-audio-preview-09-2025` | **Deprecado** (cierre: 31-mar-2027) | **`models/gemini-4-live`** (o `models/gemini-2.5-flash-native-audio-preview-12-2025` como puente temporal hasta 31-mar-2027) |

**Capacidades clave de `gemini-4-live` (GA 02-dic-2026):**
- Latencia típica hasta el primer byte de audio de **~0.39 s**.
- Ventana de contexto de **128K tokens** optimizada para streaming bidireccional.
- Soporte para `thinking_level` configurable, detección nativa de interrupciones (*barge-in*), transcripción simultánea de entrada/salida y catálogo ampliado de voces preconstruidas.
- Las 6 voces habilitadas en `live.py:40` (`Aoede`, `Kore`, `Puck`, `Charon`, `Fenrir`, `Zephyr`) siguen siendo válidas dentro del catálogo oficial de voces preconstruidas (`prebuiltVoiceConfig.voiceName`).

---

## 3. Protocolo WebSocket: Vertex AI Live vs. Gemini Developer API

### 3.1. Comparativa de Conexión y Autenticación

| Aspecto | Vertex AI Live (Primario) | Gemini Developer API Live (Fallback) |
| :--- | :--- | :--- |
| **URL WebSocket (`gemini-4-live`)** | `wss://aiplatform.googleapis.com/ws/google.cloud.aiplatform.v1beta1.LlmBidiService/BidiGenerateContent` *(o `v1`)* | `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key={GEMINI_API_KEY}` |
| **URL con token efímero (opcional cliente)** | No aplica (usar proxy backend con ADC) | `wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContentConstrained?access_token={TOKEN}` |
| **Ubicación (`location`)** | **`global` obligatorio** para `gemini-4-live` *(regional `us-central1` era solo para 2.5)* | Global (sin parámetro de región) |
| **Autenticación** | Header HTTP `Authorization: Bearer <OAuth2 ADC Token>` con scope `cloud-platform` | Query param `?key=...` (backend) o `?access_token=...` (token efímero) |
| **Formato de `setup.model`** | `projects/{PROJECT_ID}/locations/global/publishers/google/models/gemini-4-live` | `models/gemini-4-live` |

### 3.2. Flujo de Mensajes del Protocolo (`BidiGenerateContent`)

#### A. Handshake inicial (`setup` -> `setupComplete`)
El **primer mensaje obligatorio** tras abrir el WebSocket debe ser `setup`. El cliente/proxy debe esperar `setupComplete` del servidor antes de enviar audio o texto:

```json
{
  "setup": {
    "model": "projects/nasa-tango-horizon/locations/global/publishers/google/models/gemini-4-live",
    "generationConfig": {
      "responseModalities": ["AUDIO"],
      "speechConfig": {
        "voiceConfig": {
          "prebuiltVoiceConfig": {
            "voiceName": "Aoede"
          }
        }
      }
    },
    "systemInstruction": {
      "parts": [{ "text": "..." }]
    },
    "inputAudioTranscription": {},
    "outputAudioTranscription": {},
    "tools": [
      {
        "functionDeclarations": []
      }
    ],
    "contextWindowCompression": {
      "slidingWindow": {}
    },
    "sessionResumption": {}
  }
}
```

> Nota: `live.py:170-198` ya envía correctamente `generationConfig.responseModalities`, `speechConfig.voiceConfig.prebuiltVoiceConfig.voiceName`, `systemInstruction`, `inputAudioTranscription: {}`, `outputAudioTranscription: {}` y `tools`. Falta incorporar `contextWindowCompression` y `sessionResumption` para sesiones largas.

#### B. Entrada en tiempo real (`realtimeInput` y `clientContent`)
- **Audio de micrófono (PCM 16 kHz):** PCM crudo 16-bit Little-Endian mono, codificado en Base64:
  ```json
  {
    "realtimeInput": {
      "audio": {
        "mimeType": "audio/pcm;rate=16000",
        "data": "<BASE64_PCM_16KHZ>"
      }
    }
  }
  ```
  *(Nota: `mediaChunks` está deprecado; `live.py:538-543` usa correctamente el campo `audio` vigente.)*
- **Control manual de turno/VAD o fin de audio:** `{"realtimeInput": {"activityStart": {}}}` / `{"realtimeInput": {"activityEnd": {}}}` o `{"realtimeInput": {"audioStreamEnd": true}}`.
- **Texto discreto en sesión viva (`clientContent`):**
  ```json
  {
    "clientContent": {
      "turns": [{ "role": "user", "parts": [{ "text": "..." }] }],
      "turnComplete": true
    }
  }
  ```

#### C. Respuestas del servidor (`serverContent`)
- **Audio de salida (PCM 24 kHz):** llega en `serverContent.modelTurn.parts[].inlineData` con `mimeType: "audio/pcm;rate=24000"` y `data` en Base64 (PCM 16-bit LE).
- **Interrupción (*barge-in*):** `serverContent.interrupted: true`. El cliente debe vaciar de inmediato su cola de reproducción de audio.
- **Transcripciones en vivo:** `serverContent.inputTranscription.text` (usuario) y `serverContent.outputTranscription.text` (modelo).
- **Fin de turno:** `serverContent.turnComplete: true`.
- **Aviso de cierre inminente:** `goAway` (emitido ~50–60 s antes de alcanzar el límite de vida de la conexión WebSocket).

#### D. Ejecución de herramientas (`toolCall` -> `toolResponse`)
Live API **no** ejecuta herramientas automáticamente. Cuando el modelo emite:
```json
{
  "toolCall": {
    "functionCalls": [
      { "id": "call_123", "name": "get_market_snapshot", "args": { "symbol": "GGAL" } }
    ]
  }
}
```
El backend debe ejecutar la función localmente y responder conservando exactamente el `id`:
```json
{
  "toolResponse": {
    "functionResponses": [
      { "id": "call_123", "name": "get_market_snapshot", "response": { "price": 1234.5 } }
    ]
  }
}
```
*(Implementado correctamente en `live.py:679-724`.)*

---

## 4. Auditoría de Infraestructura GCP: IAM, Cloud Run, Terraform y Empaquetado

### 4.1. Permisos IAM (`infra/terraform/main.tf`)

- **Service Account de ejecución (`wiel-sa@nasa-tango-horizon.iam.gserviceaccount.com`)**:
  - `roles/aiplatform.user`: otorga permiso `aiplatform.endpoints.predict` necesario tanto para `/endpoints/openapi` como para `LlmBidiService/BidiGenerateContent` sin API keys estáticas (ADC keyless). **Correcto y de mínimo privilegio.**
  - `roles/cloudsql.client`, `roles/logging.logWriter`, `roles/monitoring.metricWriter`, `roles/secretmanager.secretAccessor` sobre `wiel-db-password` y `wiel-gemini-api-key`: **adecuado**.
- **Service Account de CI/CD (`wiel-cd@nasa-tango-horizon.iam.gserviceaccount.com`)**:
  - Autenticación OIDC sin llaves mediante Workload Identity Federation (`.github/workflows/deploy.yml` -> pool `wiel-github-pool`, restringido a `agustindiazcano/dragonfly-iol`).
  - Cuenta con `roles/run.admin`, `roles/cloudbuild.builds.editor`, `roles/artifactregistry.writer`, `roles/iam.serviceAccountUser` sobre `wiel-sa`. **Correcto.**
- **APIs habilitadas (`main.tf:2-13`)**: incluye `aiplatform.googleapis.com`, `run.googleapis.com`, `secretmanager.googleapis.com`, `sqladmin.googleapis.com`, `iamcredentials.googleapis.com`, `sts.googleapis.com`. **Completo.**

### 4.2. Cloud Run, WebSockets y Despliegue (`main.tf` vs `deploy.sh`)

| Parámetro | `infra/terraform/main.tf` | `deploy.sh` | Impacto y Recomendación |
| :--- | :--- | :--- | :--- |
| **WebSocket timeout** | `timeout = "300s"` | `--timeout 300` | Cloud Run corta cualquier WebSocket al cumplir 300s, contradiciendo `ai_voice_max_duration_sec = 600` (`live.py:472`). Subir a **`900s` o `3600s`** (máximo de Cloud Run) o ajustar `ai_voice_max_duration_sec` por debajo del timeout de Cloud Run. |
| **Session Affinity** | `session_affinity = true` | **Ausente** | `deploy.sh` no pasa `--session-affinity`. Al reconectar un WebSocket o alternar chat/voz con estado en memoria (`sessions.py`), las peticiones pueden caer en otra instancia. Agregar `--session-affinity` a `deploy.sh`. |
| **`min_instance_count`** | `0` | `--min-instances 0` | En `0` hay *cold start* en la primera conexión WebSocket y el historial en memoria (`_sessions`) se pierde al escalar a cero. En producción con voz activa se recomienda `min_instance_count = 1` (o migrar sesiones a PostgreSQL/Redis). |
| **CORS / Origin** | `ALLOWED_ORIGINS` inyectado desde `var.allowed_origins` | **Ausente en `ENV_VARS`** | `--set-env-vars` en `deploy.sh` **no incluye `ALLOWED_ORIGINS`**. En producción queda el default `http://localhost:3000,http://localhost:8080`, por lo que `live.py:404` rechazará conexiones del frontend desplegado (`1008 Origen no autorizado`). Además, `live.py:71-75` busca `settings.environment` / `settings.env`, atributos inexistentes en `config.py`. |
| **Variables Live** | Sin `VERTEX_LIVE_MODEL` ni `GEMINI_LIVE_MODEL` | **Ausentes** | Externalizar `VERTEX_LIVE_MODEL=gemini-4-live`, `VERTEX_LIVE_LOCATION=global` y `GEMINI_LIVE_MODEL=gemini-4-live` en `config.py`, `main.tf` y `deploy.sh`. |
| **Concurrencia / Workers** | `1 vCPU`, `1 GiB` | `1 vCPU`, `1 GiB` | Suficiente para demo/MVP. Dado que Cloud Run cobra la instancia como activa mientras el WebSocket esté abierto, controlar el máximo de sesiones simultáneas y cerrar sockets ociosos. |

### 4.3. Contenedor y Dependencias (`backend/Dockerfile`, `backend/requirements.txt`)

- `Dockerfile` ejecuta `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}` (1 solo worker, compatible con `_sessions` en memoria por contenedor).
- `requirements.txt` depende de `uvicorn[standard]>=0.34,<1`, que instala `websockets` de forma transitiva, pero **`websockets` no está declarado explícitamente** en `requirements.txt` aunque `backend/app/ai/live.py:15` lo importa directamente (`import websockets`). Se recomienda agregar `websockets>=13,<16` explícitamente en `requirements.txt`.
- Para entornos futuros con `google-genai` SDK oficial, no está instalado actualmente en `requirements.txt` (hoy el backend usa `openai` + `websockets` directo + `google-auth`).

---

## 5. Estimación de Costos

### 5.1. Gemini Live API (`gemini-4-live`)

| Modalidad | Tarifa oficial | Equivalente aproximado |
| :--- | :--- | :--- |
| **Audio entrada (usuario)** | $3.00 / 1M tokens | ~$0.005 / min (~25–32 tokens/s) |
| **Audio salida (asistente)** | $12.00 / 1M tokens | ~$0.018 / min |
| **Texto entrada / salida (incl. thinking)** | $0.75 / $4.50 por 1M tokens | Variable según prompt, tools y transcripciones |
| **Imagen / Video entrada** | $1.00 / 1M tokens | — (solo si se habilita video) |

> **Advertencia de facturación acumulativa:** En Gemini Live API, en cada nuevo turno se **re-procesa y re-factura el historial acumulado en la ventana de contexto de la sesión** (audio/texto de turnos previos + system prompt + declaraciones de herramientas). Una conversación continua de voz de 5 minutos suele costar entre **$0.12 y $0.25 USD** dependiendo de la densidad de diálogo y cantidad de llamadas a herramientas; activar `contextWindowCompression` acota este crecimiento.

### 5.2. Chat de Texto (Gemini 4 en Vertex AI `global`)

| Modelo | Input (1M tokens) | Output (1M tokens) | Cache Read (1M tokens) |
| :--- | :--- | :--- | :--- |
| `google/gemini-4-carbon` | $4.00 | $20.00 | $0.20 |
| `google/gemini-4-neon` | $3.00 | $15.00 | $0.15 |
| `google/gemini-4-hydrogen` | $1.50 | $7.50 | $0.075 |

*(Los endpoints regionales tienen un recargo aproximado del +10% respecto a `global`.)*

### 5.3. Infraestructura Cloud Run / Cloud SQL (`us-central1`)

- **Cloud Run (`1 vCPU`, `1 GiB`)**: facturado por instancia activa (redondeado a 100 ms). Cada WebSocket abierto mantiene la instancia activa sin throttling durante la sesión. Con `min_instances = 0` el costo en reposo es $0; con `min_instances = 1` permanente ronda ~$25–$45 USD/mes según asignación de CPU.
- **Cloud SQL (`db-f1-micro`, 10 GB PD-SSD, Zonal)**: ~$9–$12 USD/mes de base mientras la instancia esté encendida.

---

## 6. Limitaciones Identificadas

1. **Límites de sesión de Gemini Live API**:
   - **Duración de conexión WebSocket**: límite duro de **~10 minutos** por socket (el servidor envía `goAway` ~50–60 s antes). Sin `sessionResumption` implementado, la conversación se corta al llegar a 10 minutos.
   - **Ventana de contexto**: 128K tokens (~15 minutos de solo audio) sin `contextWindowCompression`. Actualmente `live.py` no configura ni `contextWindowCompression` ni `sessionResumption`.
2. **Audio no persistido**:
   - El proxy `live.py` reenvía frames PCM sin almacenarlos en GCS ni PostgreSQL; solo persiste transcripciones de texto en `sessions.py`. No hay auditoría de audio ni reproducción posterior.
3. **Sesiones volátiles en memoria (`backend/app/ai/sessions.py`)**:
   - `_sessions` y `_rate_limit_buckets` viven en un diccionario en RAM del proceso Python (TTL 1800s). Aunque `main.tf` aprovisiona Cloud SQL PostgreSQL (`db.py`), el módulo `ai` aún no persiste sesiones ni métricas en la base de datos. Con `max_instance_count = 2` o reinicios de Cloud Run, el contexto compartido texto↔voz se pierde.
4. **Latencia de doble salto (Browser ↔ Cloud Run `us-central1` ↔ Vertex AI `global`)**:
   - El proxy backend en Cloud Run protege las credenciales ADC y ejecuta herramientas IOL/mercado del lado servidor, pero añade un salto WebSocket adicional y cold starts si `min_instance_count = 0`.
5. **Validación de entorno en `live.py:71-75`**:
   - `_is_origin_allowed` intenta leer `settings.environment` / `settings.env`, que no existen en `Settings` (`config.py`), por lo que siempre asume `"dev"` y permite `localhost:3000`/`127.0.0.1:3000` incluso en Cloud Run (`K_SERVICE` presente).

---

## 7. Estado del Entorno Local y Bloqueos de Credenciales/Permisos

Verificación ejecutada sobre la máquina de trabajo actual (sin exponer valores ni secretos):

| Comprobación | Resultado | Detalle |
| :--- | :--- | :--- |
| `%APPDATA%\gcloud\application_default_credentials.json` | **No existe** (`False`) | No hay credenciales ADC locales configuradas |
| Variable `GOOGLE_APPLICATION_CREDENTIALS` | **No definida** (`False`) | Sin Service Account JSON local |
| `gcloud` CLI | **No instalado** | No se encontró en `PATH` ni en rutas estándar de Google Cloud SDK en Windows |
| Entorno Python (`google-auth`, `.venv`, `.env`) | **No inicializado** | Sin `.venv` ni `.env` en el worktree; `google-auth` no está en el Python global |

**Bloqueo resultante:**
- **No fue posible consultar en vivo** la disponibilidad efectiva de modelos, cuotas ni permisos IAM del proyecto `nasa-tango-horizon` desde este entorno local.
- Para destrabar pruebas locales contra Vertex AI o fallback Gemini API se requiere:
  1. Instalar Google Cloud SDK y autenticar ADC: `gcloud auth application-default login` (con un usuario con `roles/aiplatform.user` en `nasa-tango-horizon`), **o**
  2. Configurar `GEMINI_API_KEY` en `.env` (tras corregir la URL WebSocket de Gemini Developer API en `live.py:317` y actualizar el modelo Live a `gemini-4-live`).
