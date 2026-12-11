#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
# Propósito: Respaldo diario no destructivo de PostgreSQL 17 (pg_dump) y MinIO S3 (mc mirror)
# con cifrado opcional AES-256-PBKDF2, sumas SHA-256, verificación > 0 bytes y alerta >= 75% (APSC-DV-001090).

LC_ALL=C
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${QA_REPO_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
cd "${REPO_ROOT}"

mostrar_ayuda() {
  cat <<'EOF'
Uso: ./scripts/backup-diario.sh [opciones]

Genera respaldos comprimidos e íntegros (SHA-256, cifrado opcional AES-256-PBKDF2)
de PostgreSQL 17 y del almacenamiento de objetos MinIO S3 desde el despliegue
productivo docker-compose.yml.

Opciones:
  --backup-dir <ruta>       Directorio destino de respaldos (por defecto BACKUP_DIR o ./backups).
  --retention-days <días>   Días de retención antes de rotar archivos antiguos (por defecto 30).
  -q, --quiet               Suprime salida informativa estándar (mantiene alertas de disco/error).
  -h, --help                Muestra esta ayuda y finaliza.
EOF
}

QUIET=false
BACKUP_DIR_ARG=""
RETENTION_ARG=""

while [ "$#" -gt 0 ]; do
  case "$1" in
    -h | --help)
      mostrar_ayuda
      exit 0
      ;;
    -q | --quiet)
      QUIET=true
      shift
      ;;
    --backup-dir)
      [ "$#" -ge 2 ] || {
        echo "❌ --backup-dir requiere un argumento." >&2
        exit 1
      }
      BACKUP_DIR_ARG="$2"
      shift 2
      ;;
    --retention-days)
      [ "$#" -ge 2 ] || {
        echo "❌ --retention-days requiere un argumento." >&2
        exit 1
      }
      RETENTION_ARG="$2"
      shift 2
      ;;
    *)
      echo "❌ Opción desconocida: $1" >&2
      exit 1
      ;;
  esac
done

cargar_env_seguro() {
  local env_file="$1"
  [ -f "${env_file}" ] || return 0
  while IFS= read -r line || [ -n "${line}" ]; do
    line="${line%$'\r'}"
    case "${line}" in
      "" | \#*) continue ;;
    esac
    if [[ "${line}" =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
      local key="${BASH_REMATCH[1]}"
      local val="${BASH_REMATCH[2]}"
      val="${val#\"}"
      val="${val%\"}"
      val="${val#\'}"
      val="${val%\'}"
      if [ -z "${!key+x}" ]; then
        export "${key}=${val}"
      fi
    fi
  done <"${env_file}"
}

verificar_uso_disco() {
  local target_dir="$1"
  local uso_pct
  uso_pct=$(df -P "${target_dir}" 2>/dev/null | awk 'NR==2 {gsub("%", "", $5); print $5}')
  if [[ "${uso_pct:-0}" =~ ^[0-9]+$ ]] && [ "${uso_pct}" -ge 75 ]; then
    echo "⚠️ [APSC-DV-001090] Alerta de almacenamiento: el volumen de respaldos supera el ${uso_pct}% (>= 75%)." >&2
  fi
}

cifrar_y_firmar() {
  local archivo_origen="$1"
  local archivo_final="${archivo_origen}"
  if [ -n "${BACKUP_PASSPHRASE:-}" ]; then
    if ! command -v openssl >/dev/null 2>&1; then
      echo "❌ Se definió BACKUP_PASSPHRASE pero openssl no está disponible." >&2
      exit 1
    fi
    archivo_final="${archivo_origen}.enc"
    openssl enc -aes-256-cbc -pbkdf2 -iter 100000 -salt \
      -in "${archivo_origen}" -out "${archivo_final}" -pass env:BACKUP_PASSPHRASE
    rm -f -- "${archivo_origen}"
  fi
  if [ ! -s "${archivo_final}" ]; then
    echo "❌ Error crítico: el artefacto de respaldo '${archivo_final}' está vacío (0 bytes)." >&2
    exit 1
  fi
  sha256sum "${archivo_final}" >"${archivo_final}.sha256"
  if [ ! -s "${archivo_final}.sha256" ]; then
    echo "❌ Error crítico: no se pudo generar la suma SHA-256 para '${archivo_final}'." >&2
    exit 1
  fi
  printf '%s\n' "${archivo_final}"
}

cargar_env_seguro "${REPO_ROOT}/.env"

BACKUP_DIR="${BACKUP_DIR_ARG:-${BACKUP_DIR:-${REPO_ROOT}/backups}}"
RETENTION_DAYS="${RETENTION_ARG:-${BACKUP_RETENTION_DAYS:-30}}"
POSTGRES_USER="${POSTGRES_USER:-condominio_admin}"
POSTGRES_DB="${POSTGRES_DB:-condominio_db}"
MINIO_ROOT_USER="${MINIO_ROOT_USER:-}"
MINIO_ROOT_PASSWORD="${MINIO_ROOT_PASSWORD:-}"
MINIO_BUCKET="${MINIO_BUCKET:-condominio-media}"
MINIO_ENDPOINT="${MINIO_ENDPOINT:-minio:9000}"
MINIO_USE_SSL="${MINIO_USE_SSL:-false}"
COMPOSE_FILE="${COMPOSE_FILE:-${REPO_ROOT}/docker-compose.yml}"
MC_IMAGE="cgr.dev/chainguard/minio-client@sha256:e6fa3a97652e91c8608d9a870d9b080bc38bb28b91f7f7a0f1250455ec122b8d"
COMPOSE_PROJECT="${COMPOSE_PROJECT_NAME:-$(basename "${REPO_ROOT}")}"

if ! [[ "${RETENTION_DAYS}" =~ ^[0-9]+$ ]]; then
  echo "❌ BACKUP_RETENTION_DAYS debe ser un entero no negativo." >&2
  exit 1
fi

MINIO_HOST_PORT="${MINIO_ENDPOINT#http://}"
MINIO_HOST_PORT="${MINIO_HOST_PORT#https://}"
MINIO_HOST_PORT="${MINIO_HOST_PORT%/}"
[ -n "${MINIO_HOST_PORT}" ] || MINIO_HOST_PORT="minio:9000"

MINIO_SSL_LOWER="$(printf '%s' "${MINIO_USE_SSL}" | tr '[:upper:]' '[:lower:]')"
case "${MINIO_SSL_LOWER}" in
  true | 1 | yes | on) MINIO_SCHEME="https" ;;
  *) MINIO_SCHEME="http" ;;
esac

mkdir -p -- "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"
verificar_uso_disco "${BACKUP_DIR}"

FECHA="$(date +%Y%m%d_%H%M%S)"
PG_TMP_DUMP="${BACKUP_DIR}/.pg17_${FECHA}.dump.tmp"
PG_RAW="${BACKUP_DIR}/pg17_${FECHA}.dump.gz"
MINIO_STAGING="${BACKUP_DIR}/.staging_minio_${FECHA}"
MINIO_RAW="${BACKUP_DIR}/minio_${FECHA}.tar.gz"
BACKUP_COMPLETED_OK=0

# shellcheck disable=SC2329
cleanup_staging() {
  local rc=$?
  rm -rf -- "${MINIO_STAGING}" "${PG_TMP_DUMP}" 2>/dev/null || true
  if [ "${rc}" -ne 0 ] || [ "${BACKUP_COMPLETED_OK}" -ne 1 ]; then
    rm -f -- \
      "${PG_RAW}" "${PG_RAW}.enc" "${PG_RAW}.sha256" "${PG_RAW}.enc.sha256" \
      "${MINIO_RAW}" "${MINIO_RAW}.enc" "${MINIO_RAW}.sha256" "${MINIO_RAW}.enc.sha256" \
      2>/dev/null || true
  fi
}
trap cleanup_staging EXIT
trap 'exit 130' INT TERM

# 1. Respaldo lógico consistente PostgreSQL 17 con verificación estricta > 0 bytes
docker compose -f "${COMPOSE_FILE}" exec -T postgres \
  pg_dump -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" --format=custom --no-owner --no-acl >"${PG_TMP_DUMP}"
if [ ! -s "${PG_TMP_DUMP}" ]; then
  echo "❌ Error crítico: pg_dump generó una salida vacía (0 bytes)." >&2
  exit 1
fi
gzip -9 -c "${PG_TMP_DUMP}" >"${PG_RAW}"
rm -f -- "${PG_TMP_DUMP}"
PG_FINAL="$(cifrar_y_firmar "${PG_RAW}")"

# 2. Espejo e empaquetado del bucket MinIO S3 (fallo explícito sin || true y soporte MINIO_USE_SSL)
mkdir -p -- "${MINIO_STAGING}"
export MC_HOST_prod="${MINIO_SCHEME}://${MINIO_ROOT_USER}:${MINIO_ROOT_PASSWORD}@${MINIO_HOST_PORT}"
docker run --rm --network "${COMPOSE_PROJECT}_backend_net" \
  -v "${MINIO_STAGING}:/backup_out" \
  -e MC_HOST_prod \
  "${MC_IMAGE}" mirror --overwrite "prod/${MINIO_BUCKET}" /backup_out >/dev/null

tar -czf "${MINIO_RAW}" -C "${MINIO_STAGING}" .
MINIO_FINAL="$(cifrar_y_firmar "${MINIO_RAW}")"

# 3. Rotación por ventana de retención
find "${BACKUP_DIR}" -maxdepth 1 -type f \
  \( -name "pg17_*" -o -name "minio_*" \) \
  -mtime "+${RETENTION_DAYS}" -delete 2>/dev/null || true

BACKUP_COMPLETED_OK=1
if [ "${QUIET}" = false ]; then
  echo "✔ [Backup 11X] Respaldos generados: $(basename "${PG_FINAL}"), $(basename "${MINIO_FINAL}") (retención ${RETENTION_DAYS}d)."
fi
exit 0
