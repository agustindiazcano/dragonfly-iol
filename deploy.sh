#!/usr/bin/env bash
# Usage: ./deploy.sh  (reads optional .env from repo root; base infra provisioned via infra/terraform)
set -euo pipefail

if [ -f .env ]; then
  set -a
  # Strip CRLF if edited on Windows so Bash variable values have no trailing \r
  # shellcheck disable=SC1090
  source <(tr -d '\r' < .env)
  set +a
fi

: "${GCP_PROJECT_ID:=nasa-tango-horizon}"
: "${GCP_REGION:=us-central1}"
: "${VERTEX_LOCATION:=global}"
: "${SERVICE_NAME:=wiel}"
: "${CLOUD_RUN_SERVICE:=wiel-api}"
: "${CLOUD_SQL_INSTANCE:=wiel-pg}"
: "${DB_NAME:=wiel}"
: "${DB_USER:=wiel_app}"
: "${DB_PASSWORD_SECRET:=wiel-db-password}"
: "${SA_EMAIL:=${SERVICE_NAME}-sa@${GCP_PROJECT_ID}.iam.gserviceaccount.com}"

gcloud config set project "$GCP_PROJECT_ID" >/dev/null

CLOUD_SQL_CONNECTION="${GCP_PROJECT_ID}:${GCP_REGION}:${CLOUD_SQL_INSTANCE}"
IMAGE_URI="${GCP_REGION}-docker.pkg.dev/${GCP_PROJECT_ID}/${SERVICE_NAME}/${CLOUD_RUN_SERVICE}:latest"

SECRETS_LIST=("DB_PASSWORD=${DB_PASSWORD_SECRET}:latest")
SECRETS_LIST+=("JWT_SECRET=${SERVICE_NAME}-jwt-secret:latest")
# Clave de cifrado de los tokens de IOL guardados por usuario.
SECRETS_LIST+=("IOL_TOKEN_KEY=${SERVICE_NAME}-iol-token-key:latest")

# Email transaccional: solo se monta la contraseña SMTP si el secreto existe.
if gcloud secrets versions list "${SERVICE_NAME}-smtp-password" --project="$GCP_PROJECT_ID" --filter="state=ENABLED" --format="value(name)" 2>/dev/null | grep -q .; then
  SECRETS_LIST+=("SMTP_PASSWORD=${SERVICE_NAME}-smtp-password:latest")
fi

if gcloud secrets versions list "${SERVICE_NAME}-gemini-api-key" --project="$GCP_PROJECT_ID" --filter="state=ENABLED" --format="value(name)" 2>/dev/null | grep -q .; then
  SECRETS_LIST+=("GEMINI_API_KEY=${SERVICE_NAME}-gemini-api-key:latest")
fi

IFS=,
SECRETS_ARG="${SECRETS_LIST[*]}"
unset IFS

ENV_VARS="^|^GCP_PROJECT_ID=${GCP_PROJECT_ID}"
ENV_VARS+="|GCP_REGION=${GCP_REGION}"
ENV_VARS+="|VERTEX_LOCATION=${VERTEX_LOCATION}"
ENV_VARS+="|VERTEX_ENABLED=${VERTEX_ENABLED:-1}"
ENV_VARS+="|LLM_PROVIDER=${LLM_PROVIDER:-vertex}"
ENV_VARS+="|LLM_FAST_TIMEOUT_MS=${LLM_FAST_TIMEOUT_MS:-8000}"
ENV_VARS+="|LLM_DEFAULT_TIMEOUT_MS=${LLM_DEFAULT_TIMEOUT_MS:-20000}"
ENV_VARS+="|LLM_MAX_OUTPUT_TOKENS=${LLM_MAX_OUTPUT_TOKENS:-1500}"
ENV_VARS+="|VERTEX_MODEL_CARBON=${VERTEX_MODEL_CARBON:-google/gemini-4-carbon}"
ENV_VARS+="|VERTEX_MODEL_NEON=${VERTEX_MODEL_NEON:-google/gemini-4-neon}"
ENV_VARS+="|VERTEX_MODEL_HYDROGEN=${VERTEX_MODEL_HYDROGEN:-google/gemini-4-hydrogen}"
ENV_VARS+="|VERTEX_MODEL_LARGE=${VERTEX_MODEL_LARGE:-google/gemini-4-carbon}"
ENV_VARS+="|VERTEX_MODEL_MEDIUM=${VERTEX_MODEL_MEDIUM:-google/gemini-4-neon}"
ENV_VARS+="|VERTEX_MODEL_FAST=${VERTEX_MODEL_FAST:-google/gemini-4-hydrogen}"
ENV_VARS+="|GEMINI_BASE_URL=${GEMINI_BASE_URL:-https://generativelanguage.googleapis.com/v1beta/openai/}"
ENV_VARS+="|GEMINI_MODEL_CARBON=${GEMINI_MODEL_CARBON:-gemini-4-carbon}"
ENV_VARS+="|GEMINI_MODEL_NEON=${GEMINI_MODEL_NEON:-gemini-4-neon}"
ENV_VARS+="|GEMINI_MODEL_HYDROGEN=${GEMINI_MODEL_HYDROGEN:-gemini-4-hydrogen}"
ENV_VARS+="|VERTEX_LIVE_LOCATION=${VERTEX_LIVE_LOCATION:-us-central1}"
ENV_VARS+="|VERTEX_LIVE_MODEL=${VERTEX_LIVE_MODEL:-gemini-3.8-live}"
ENV_VARS+="|GEMINI_LIVE_MODEL=${GEMINI_LIVE_MODEL:-gemini-4-live}"
ENV_VARS+="|AI_VOICE_MAX_DURATION_SEC=${AI_VOICE_MAX_DURATION_SEC:-600}"
ENV_VARS+="|ALLOWED_ORIGINS=${ALLOWED_ORIGINS:-http://localhost:3000,http://127.0.0.1:3000,https://agustindiazcano.github.io}"
ENV_VARS+="|DB_HOST=/cloudsql/${CLOUD_SQL_CONNECTION}"
ENV_VARS+="|DB_NAME=${DB_NAME}"
ENV_VARS+="|DB_USER=${DB_USER}"
ENV_VARS+="|SMTP_HOST=${SMTP_HOST:-smtp.gmail.com}"
ENV_VARS+="|SMTP_PORT=${SMTP_PORT:-587}"
ENV_VARS+="|SMTP_USER=${SMTP_USER:-}"
ENV_VARS+="|SMTP_FROM=${SMTP_FROM:-${SMTP_USER:-}}"
# Bot en la nube (PAPER): service account del Scheduler autorizada para /internal/bot/tick.
# BOT_CLOUD_DISABLED=1 = apagado global (el tick no opera y /api/bot/start responde 503).
ENV_VARS+="|BOT_TICK_SA_EMAIL=${BOT_TICK_SA_EMAIL:-${SERVICE_NAME}-scheduler@${GCP_PROJECT_ID}.iam.gserviceaccount.com}"
ENV_VARS+="|BOT_CLOUD_DISABLED=${BOT_CLOUD_DISABLED:-0}"
ENV_VARS+="|PUBLIC_API_URL=${PUBLIC_API_URL:-https://wiel-api-yuhr7hkc7q-uc.a.run.app}"
ENV_VARS+="|PUBLIC_APP_URL=${PUBLIC_APP_URL:-https://agustindiazcano.github.io/dragonfly-iol/}"

echo "Building backend image: ${IMAGE_URI}"
gcloud builds submit \
  --project "$GCP_PROJECT_ID" \
  --tag "$IMAGE_URI" \
  --quiet \
  ./backend

echo "Deploying Cloud Run service: ${CLOUD_RUN_SERVICE} (Cloud SQL: ${CLOUD_SQL_CONNECTION})"
gcloud run deploy "$CLOUD_RUN_SERVICE" \
  --project "$GCP_PROJECT_ID" \
  --image "$IMAGE_URI" \
  --region "$GCP_REGION" \
  --service-account "$SA_EMAIL" \
  --add-cloudsql-instances "$CLOUD_SQL_CONNECTION" \
  --allow-unauthenticated \
  --min-instances 0 \
  --max-instances 2 \
  --cpu 1 \
  --memory 1Gi \
  --timeout 900 \
  --session-affinity \
  --quiet \
  --set-secrets "$SECRETS_ARG" \
  --set-env-vars "$ENV_VARS"

URL=$(gcloud run services describe "$CLOUD_RUN_SERVICE" --project "$GCP_PROJECT_ID" --region "$GCP_REGION" --format='value(status.url)' | tr -d '\r')
echo "Cloud Run service deployed at: $URL"
curl -fsS "$URL/health" && echo
