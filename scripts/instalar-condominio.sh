#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
# Propósito: Asistente de Instalación Productiva No-Root para Condominio App v1.3.1 (Modo Local y Remoto curl|bash).

LC_ALL=C
set -euo pipefail

RAW_BASE_URL="${RAW_BASE_URL:-https://raw.githubusercontent.com/tecno-consultores/condominio-app/main}"
INSTALL_DIR="${CONDOMINIO_INSTALL_DIR:-/opt/condominio-app}"
NON_INTERACTIVE=false
SKIP_AUDIT=false
DEPLOY_MODE=""

SCRIPT_DIR="$(pwd)"
if [ -n "${BASH_SOURCE[0]:-}" ]; then
  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi
REPO_ROOT="${QA_REPO_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"

usage() {
  cat <<'EOF'
Uso: ./scripts/instalar-condominio.sh [OPCIONES]

Opciones:
  --non-interactive      Ejecuta sin preguntas interactivas usando valores de entorno o por defecto.
  --local-build          Compila y despliega con docker-compose.yml (fuentes locales) en lugar de Docker Hub.
  --skip-audit           Omite la auditoría Trivy IaC local (auditar-infra.sh).
  --install-dir <RUTA>   Directorio destino en modo remoto standalone (defecto: /opt/condominio-app).
  -h, --help             Muestra esta ayuda.
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --non-interactive)
      NON_INTERACTIVE=true
      shift
      ;;
    --local-build)
      DEPLOY_MODE="local"
      shift
      ;;
    --skip-audit)
      SKIP_AUDIT=true
      shift
      ;;
    --install-dir)
      if [ "$#" -lt 2 ] || [ -z "$2" ]; then
        echo "❌ [ERROR] --install-dir requiere una ruta destino." >&2
        exit 1
      fi
      INSTALL_DIR="$2"
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      echo "❌ [ERROR] Opción no reconocida: $1" >&2
      exit 1
      ;;
  esac
done

leer_entrada() {
  local _le_prompt="$1" _le_var="$2" _le_def="${3:-}" _le_ans=""
  if [ "${NON_INTERACTIVE}" = false ]; then
    if [ -c /dev/tty ] && { read -r -p "${_le_prompt}" _le_ans </dev/tty; } 2>/dev/null; then
      :
    else
      read -r _le_ans || true
    fi
  fi
  printf -v "${_le_var}" '%s' "${_le_ans:-${_le_def}}"
}

leer_secreto() {
  local _ls_prompt="$1" _ls_var="$2" _ls_ans=""
  if [ -c /dev/tty ] && { read -r -s -p "${_ls_prompt}" _ls_ans </dev/tty && printf '\n' >/dev/tty; } 2>/dev/null; then
    :
  else
    read -r _ls_ans || true
  fi
  printf -v "${_ls_var}" '%s' "${_ls_ans}"
}

read_env_var() {
  local key="$1" default_val="${2:-}" env_file="${3:-.env}" val=""
  if [ -f "${env_file}" ]; then
    val="$(awk -v k="${key}" -v sq="'" '{ gsub(/\r$/, ""); l=$0; sub(/^[[:space:]]+/, "", l); if (l ~ /^#/ || l == "") next; sub(/^export[[:space:]]+/, "", l); eq=index(l, "="); if (eq == 0) next; ck=substr(l, 1, eq-1); sub(/[[:space:]]+$/, "", ck); if (ck == k) { v=substr(l, eq+1); sub(/^[[:space:]]+/, "", v); sub(/[[:space:]]+$/, "", v); if (length(v) >= 2 && ((substr(v,1,1) == sq && substr(v,length(v),1) == sq) || (substr(v,1,1) == "\"" && substr(v,length(v),1) == "\""))) v=substr(v, 2, length(v)-2); found=v; ok=1 } } END { if (ok) print found }' "${env_file}")"
  fi
  printf '%s' "${val:-${default_val}}"
}

set_env_var() {
  local key="$1" val="$2" env_file="${3:-.env}"
  if grep -Eq "^[[:space:]]*${key}=" "${env_file}"; then
    (umask 077 && awk -v k="${key}" -v v="${val}" '$0 ~ ("^[[:space:]]*" k "=") { print k "=" v; next } { print }' "${env_file}" >"${env_file}.tmp" && mv "${env_file}.tmp" "${env_file}")
  else
    printf '\n%s=%s\n' "${key}" "${val}" >>"${env_file}"
  fi
}

extract_host_from_url() {
  local url="$1"
  local no_proto="${url#*://}"
  local host_port="${no_proto%%/*}"
  printf '%s' "${host_port%%:*}"
}

check_prerequisites() {
  local current_euid="${INSTALL_EUID_OVERRIDE:-${EUID}}"
  if [ "${current_euid}" -eq 0 ]; then
    echo "❌ [ERROR] Este script NUNCA debe ejecutarse como root." >&2
    echo "Ejecútalo con un usuario estándar perteneciente al grupo 'docker'." >&2
    exit 1
  fi

  local user_groups
  user_groups="$("${INSTALL_GROUPS_CMD:-groups}")"
  if ! printf '%s\n' "${user_groups}" | grep -qw docker; then
    echo "❌ [ERROR] Tu usuario actual no pertenece al grupo 'docker'." >&2
    echo "Agrega tu usuario con: sudo usermod -aG docker \$USER y reinicia sesión." >&2
    exit 1
  fi

  local cmd
  for cmd in docker openssl curl; do
    if ! command -v "${cmd}" >/dev/null 2>&1; then
      echo "❌ [ERROR] Comando requerido no encontrado en el host: ${cmd}" >&2
      exit 1
    fi
  done

  if ! docker compose version >/dev/null 2>&1; then
    echo "❌ [ERROR] El plugin 'docker compose' v2 no está disponible." >&2
    exit 1
  fi
  echo "✔ Prerrequisitos verificados (no-root, grupo docker, docker compose v2, openssl y curl)."
}

prepare_workspace() {
  IS_REMOTE=false
  if [ -f "${REPO_ROOT}/.env.example" ] && [ -f "${REPO_ROOT}/docker-compose.prod.yml" ]; then
    cd "${REPO_ROOT}"
    echo "✔ Modo local detectado en: ${REPO_ROOT}"
    return 0
  fi

  IS_REMOTE=true
  echo "🌐 Modo de instalación remota standalone detectado. Destino: ${INSTALL_DIR}"
  if [ ! -d "${INSTALL_DIR}" ]; then
    local parent_dir
    parent_dir="$(dirname "${INSTALL_DIR}")"
    if [ -w "${parent_dir}" ]; then
      mkdir -p "${INSTALL_DIR}"
    elif command -v sudo >/dev/null 2>&1; then
      sudo mkdir -p "${INSTALL_DIR}"
      sudo chown -R "$(id -u):$(id -g)" "${INSTALL_DIR}"
    else
      echo "❌ [ERROR] No se puede crear '${INSTALL_DIR}' sin permisos de escritura ni 'sudo'." >&2
      exit 1
    fi
  fi

  cd "${INSTALL_DIR}"
  echo "Descargando manifiestos oficiales desde GitHub (${RAW_BASE_URL})..."
  curl -fsSL "${RAW_BASE_URL}/.env.example" -o .env.example
  curl -fsSL "${RAW_BASE_URL}/docker-compose.prod.yml" -o docker-compose.prod.yml
  echo "✔ Manifiestos descargados en ${INSTALL_DIR}."
}

configure_env_and_secrets() {
  local generar_secretos=true
  local respuesta=""

  RECREAR_VOLUMENES=false
  if [ -f .env ]; then
    leer_entrada "⚠️ Ya existe '.env'. ¿Sobrescribir secretos y reiniciar base de datos? (s/N): " respuesta "N"
    if [[ "${respuesta}" =~ ^[sS]$ ]]; then
      cp .env.example .env
      RECREAR_VOLUMENES=true
      echo "✔ Archivo .env reiniciado desde plantilla; se purgarán volúmenes previos."
    else
      generar_secretos=false
      echo "✔ Conservando archivo .env y secretos existentes."
    fi
  else
    cp .env.example .env
    echo "✔ Archivo .env inicializado desde .env.example."
  fi

  if [ "${generar_secretos}" = true ]; then
    local default_port="${CONDOMINIO_FRONTEND_PORT:-8080}"
    local default_url="${CONDOMINIO_PUBLIC_URL:-http://localhost:${default_port}}"
    local frontend_port="" public_url="" cookie_secure="" public_host="" allowed_hosts=""

    leer_entrada "Puerto local del frontend Nginx [8080]: " frontend_port "${default_port}"
    leer_entrada "URL pública principal (CORS/Origin) [${default_url}]: " public_url "${default_url}"

    if [ -n "${CONDOMINIO_COOKIE_SECURE:-}" ]; then
      cookie_secure="${CONDOMINIO_COOKIE_SECURE}"
    elif [[ "${public_url}" == https://* ]]; then
      cookie_secure="true"
    else
      cookie_secure="false"
    fi

    public_host="$(extract_host_from_url "${public_url}")"
    allowed_hosts="${public_host},api,localhost,127.0.0.1"

    local pg_db pg_user pg_app_user
    pg_db="$(read_env_var "POSTGRES_DB" "condominio_db" ".env")"
    pg_user="$(read_env_var "POSTGRES_USER" "condominio_admin" ".env")"
    pg_app_user="$(read_env_var "POSTGRES_APP_USER" "condominio_app" ".env")"

    local secret_key metrics_token pg_pass pg_app_pass keydb_pass minio_pass
    secret_key="$(openssl rand -hex 32)"
    metrics_token="$(openssl rand -hex 24)"
    pg_pass="$(openssl rand -hex 24)"
    pg_app_pass="$(openssl rand -hex 24)"
    keydb_pass="$(openssl rand -hex 24)"
    minio_pass="$(openssl rand -hex 24)"

    set_env_var "APP_ENV" "production" ".env"
    set_env_var "SECRET_KEY" "${secret_key}" ".env"
    set_env_var "COOKIE_SECURE" "${cookie_secure}" ".env"
    set_env_var "CSRF_ENFORCE" "true" ".env"
    set_env_var "ALLOWED_ORIGINS" "${public_url}" ".env"
    set_env_var "ALLOWED_HOSTS" "${allowed_hosts}" ".env"
    set_env_var "METRICS_AUTH_TOKEN" "${metrics_token}" ".env"
    set_env_var "FRONTEND_PORT" "${frontend_port}" ".env"
    set_env_var "POSTGRES_PASSWORD" "${pg_pass}" ".env"
    set_env_var "POSTGRES_APP_PASSWORD" "${pg_app_pass}" ".env"
    set_env_var "ADMIN_DATABASE_URL" "postgresql+asyncpg://${pg_user}:${pg_pass}@postgres:5432/${pg_db}" ".env"
    set_env_var "DATABASE_URL" "postgresql+asyncpg://${pg_app_user}:${pg_app_pass}@postgres:5432/${pg_db}" ".env"
    set_env_var "KEYDB_PASSWORD" "${keydb_pass}" ".env"
    set_env_var "REDIS_URL" "redis://:${keydb_pass}@keydb:6379/0" ".env"
    set_env_var "MINIO_ROOT_PASSWORD" "${minio_pass}" ".env"
    echo "✔ Secretos criptográficos generados y URLs de PostgreSQL/KeyDB ensambladas en .env."
  fi

  chmod 600 .env
  echo "✔ Permisos 600 aplicados sobre .env."
}

run_optional_audit() {
  if [ "${SKIP_AUDIT}" = true ]; then
    echo "⚠️ Auditoría Trivy local omitida (--skip-audit)."
    return 0
  fi

  if [ -x "./scripts/auditar-infra.sh" ]; then
    echo "[4/6] Ejecutando auditoría de seguridad IaC (Trivy)..."
    if ! ./scripts/auditar-infra.sh; then
      echo "❌ [ERROR] La auditoría Trivy IaC/FS reportó hallazgos bloqueantes." >&2
      exit 1
    fi
    echo "✔ Auditoría Trivy IaC/FS superada."
  else
    echo "[4/6] Modo standalone sin scripts/auditar-infra.sh local; auditoría IaC omitida."
  fi
}

select_compose_file() {
  COMPOSE_FILE="docker-compose.prod.yml"
  if [ "${IS_REMOTE}" = true ]; then
    return 0
  fi

  if [ "${DEPLOY_MODE}" = "local" ]; then
    COMPOSE_FILE="docker-compose.yml"
    return 0
  fi

  local option="1"
  if [ "${NON_INTERACTIVE}" = false ]; then
    echo "Selecciona el modo de despliegue:"
    echo "  1) Producción Docker Hub (docker-compose.prod.yml — imágenes multi-arch oficiales)"
    echo "  2) Compilación Local (docker-compose.yml — build desde fuentes locales)"
    leer_entrada "Opción (1 o 2) [1]: " option "1"
  fi

  case "${option}" in
    1) COMPOSE_FILE="docker-compose.prod.yml" ;;
    2) COMPOSE_FILE="docker-compose.yml" ;;
    *)
      echo "❌ [ERROR] Opción de despliegue inválida: '${option}' (use 1 o 2)." >&2
      exit 1
      ;;
  esac
}

deploy_stack_day_zero() {
  if [ "${RECREAR_VOLUMENES}" = true ]; then
    echo "🧹 Purgando contenedores y volúmenes previos antes de regenerar la base de datos..."
    docker compose -f "${COMPOSE_FILE}" down -v --remove-orphans >/dev/null 2>&1 || true
  fi

  echo "[5/6] Preparando imágenes y levantando servicios base (postgres, keydb, minio)..."
  if [ "${COMPOSE_FILE}" = "docker-compose.prod.yml" ]; then
    docker compose -f "${COMPOSE_FILE}" pull
  else
    docker compose -f "${COMPOSE_FILE}" build
  fi

  docker compose -f "${COMPOSE_FILE}" up -d --wait --wait-timeout 90 postgres keydb minio

  echo "🗄️ Ejecutando migraciones Alembic 0001..0013 (creando esquema, RLS PG17 y rol runtime condominio_app)..."
  docker compose -f "${COMPOSE_FILE}" run --rm -T --no-deps api alembic upgrade head

  echo "🚀 Levantando servicios de aplicación (api, worker, frontend)..."
  docker compose -f "${COMPOSE_FILE}" up -d --wait --wait-timeout 90 api worker frontend

  local frontend_port
  frontend_port="$(read_env_var "FRONTEND_PORT" "8080" ".env")"
  if ! curl -fsS "http://127.0.0.1:${frontend_port}/nginx-health" >/dev/null; then
    echo "❌ [ERROR] El contenedor frontend no respondió en /nginx-health (puerto ${frontend_port})." >&2
    exit 1
  fi
  if ! curl -fsS "http://127.0.0.1:${frontend_port}/health" >/dev/null; then
    echo "❌ [ERROR] La API no respondió en /health a través del frontend (puerto ${frontend_port})." >&2
    exit 1
  fi
  docker compose -f "${COMPOSE_FILE}" exec -T worker python -m src.worker --check-health
  echo "✔ Salud verificada en postgres, keydb, minio, api, worker y frontend."
}

bootstrap_day_zero_admin() {
  echo "[6/6] Verificando cuenta técnica ADMINISTRADOR Día 0..."
  local admin_count
  admin_count="$(docker compose -f "${COMPOSE_FILE}" exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT COUNT(*) FROM usuarios WHERE rol = '\''ADMINISTRADOR'\''"' | tr -d '[:space:]')"
  if [ "${admin_count:-0}" -gt 0 ] 2>/dev/null; then
    echo "✔ Ya existe al menos una cuenta ADMINISTRADOR registrada (${admin_count})."
    return 0
  fi

  local condo_id admin_correo admin_nombre admin_cedula admin_tel admin_pass crear_adm=""
  condo_id="$(read_env_var "BOOTSTRAP_CONDOMINIO_ID" "1" ".env")"

  if [ "${NON_INTERACTIVE}" = true ]; then
    admin_correo="${BOOTSTRAP_ADMIN_CORREO:-}"
    admin_pass="${BOOTSTRAP_ADMIN_PASSWORD:-}"
    if [ -n "${admin_correo}" ] && [ -n "${admin_pass}" ]; then
      admin_nombre="${BOOTSTRAP_ADMIN_NOMBRE:-Administrador Técnico Día 0}"
      admin_cedula="${BOOTSTRAP_ADMIN_CEDULA:-V-00000001}"
      admin_tel="${BOOTSTRAP_ADMIN_TELEFONO:-+584120000000}"
      docker compose -f "${COMPOSE_FILE}" exec -T \
        -e "BOOTSTRAP_ADMIN_PASSWORD=${admin_pass}" \
        api python -m src.bootstrap \
        --condominio-id "${condo_id}" \
        --nombre "${admin_nombre}" \
        --cedula "${admin_cedula}" \
        --correo "${admin_correo}" \
        --telefono "${admin_tel}" \
        --rol ADMINISTRADOR
      echo "✔ Cuenta ADMINISTRADOR Día 0 creada en modo no interactivo."
    else
      echo "ℹ️ Sin credenciales BOOTSTRAP_ADMIN_CORREO/BOOTSTRAP_ADMIN_PASSWORD en modo no interactivo."
      echo "   Cree la cuenta Día 0 luego con:"
      echo "   docker compose -f ${COMPOSE_FILE} exec -e BOOTSTRAP_ADMIN_PASSWORD=\"CHANGE_ME_MIN_12\" api python -m src.bootstrap --condominio-id ${condo_id} --correo admin@ejemplo.local --rol ADMINISTRADOR"
    fi
    return 0
  fi

  leer_entrada "¿Deseas crear ahora la cuenta técnica ADMINISTRADOR Día 0? (S/n): " crear_adm "S"
  if [[ ! "${crear_adm}" =~ ^[sS]$ ]]; then
    echo "ℹ️ Creación del ADMINISTRADOR Día 0 pospuesta por el operador."
    return 0
  fi

  leer_entrada "Correo del ADMINISTRADOR: " admin_correo ""
  leer_entrada "Nombre completo [Administrador Técnico Día 0]: " admin_nombre "Administrador Técnico Día 0"
  leer_entrada "Cédula [V-00000001]: " admin_cedula "V-00000001"
  leer_entrada "Teléfono [+584120000000]: " admin_tel "+584120000000"
  leer_secreto "Contraseña (>= 12 caracteres): " admin_pass

  if [ -z "${admin_correo}" ] || [ "${#admin_pass}" -lt 12 ]; then
    echo "❌ [ERROR] Debe indicar un correo válido y contraseña de al menos 12 caracteres." >&2
    exit 1
  fi

  docker compose -f "${COMPOSE_FILE}" exec -T \
    -e "BOOTSTRAP_ADMIN_PASSWORD=${admin_pass}" \
    api python -m src.bootstrap \
    --condominio-id "${condo_id}" \
    --nombre "${admin_nombre}" \
    --cedula "${admin_cedula}" \
    --correo "${admin_correo}" \
    --telefono "${admin_tel}" \
    --rol ADMINISTRADOR
  echo "✔ Cuenta ADMINISTRADOR Día 0 inicializada correctamente."
}

main() {
  echo "=============================================================================="
  echo "     🏢 Asistente de Instalación Productiva No-Root — Condominio App v1.3.1   "
  echo "=============================================================================="

  echo "[1/6] Verificando prerrequisitos..."
  check_prerequisites

  echo "[2/6] Preparando directorio y manifiestos..."
  prepare_workspace

  echo "[3/6] Configurando archivo .env y secretos criptográficos..."
  configure_env_and_secrets

  run_optional_audit
  select_compose_file
  deploy_stack_day_zero
  bootstrap_day_zero_admin

  local frontend_port allowed_origins cookie_secure
  frontend_port="$(read_env_var "FRONTEND_PORT" "8080" ".env")"
  allowed_origins="$(read_env_var "ALLOWED_ORIGINS" "http://localhost:${frontend_port}" ".env")"
  cookie_secure="$(read_env_var "COOKIE_SECURE" "true" ".env")"

  echo "=============================================================================="
  echo "  🎉 Instalación de Condominio App completada exitosamente sin root."
  echo "  • Directorio:        $(pwd)"
  echo "  • Manifiesto activo: ${COMPOSE_FILE}"
  echo "  • Acceso local:      http://127.0.0.1:${frontend_port}"
  echo "  • Origen permitido:  ${allowed_origins} (COOKIE_SECURE=${cookie_secure})"
  echo "  • Estado servicios:  docker compose -f ${COMPOSE_FILE} ps"
  echo "=============================================================================="
}

main "$@"
