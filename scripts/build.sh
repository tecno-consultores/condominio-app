#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
# Propósito: Compilación Multi-Arquitectura (amd64, arm64), Smoke Test no-root, Trivy Image y Publicación en Docker Hub.

LC_ALL=C
set -euo pipefail

CURRENT_EUID="${BUILD_EUID_OVERRIDE:-${EUID}}"
if [ "${CURRENT_EUID}" -eq 0 ]; then
  echo "❌ ERROR: NO debe ejecutar build.sh como root." >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${QA_REPO_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
cd "${REPO_ROOT}"

VERSION="$(awk -F'"' '/^version =/{print $2; exit}' "${REPO_ROOT}/backend/pyproject.toml")"
BACKEND_IMAGE="${BACKEND_IMAGE:-sinfallas/condominio-backend}"
FRONTEND_IMAGE="${FRONTEND_IMAGE:-sinfallas/condominio-frontend}"
DOCKER_PLATFORMS="${DOCKER_PLATFORMS:-linux/amd64,linux/arm64}"
BUILDER_NAME="${DOCKER_BUILDER_NAME:-condominio-builder}"
BINFMT_IMAGE="${BINFMT_IMAGE:-tonistiigi/binfmt:qemu-v9.2.2}"
TRIVY_IMAGE="${TRIVY_IMAGE:-aquasec/trivy@sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb}"
TRIVY_DB_REPOS="public.ecr.aws/aquasecurity/trivy-db:2,ghcr.io/aquasecurity/trivy-db:2,mirror.gcr.io/aquasec/trivy-db:2"
SMOKE_API_PORT="${SMOKE_API_PORT:-18000}"
SMOKE_UI_PORT="${SMOKE_UI_PORT:-18080}"
SMOKE_API_CONTAINER="condominio_build_smoke_api"
SMOKE_UI_CONTAINER="condominio_build_smoke_ui"
SKIP_VALIDATION=false
CHECK_VERSION_ONLY=false
NO_PUSH=false
TMP_SCAN_DIR=""

for arg in "$@"; do
  case "${arg}" in
    --skip-validation)
      SKIP_VALIDATION=true
      ;;
    --check-version-only)
      CHECK_VERSION_ONLY=true
      ;;
    --no-push)
      NO_PUSH=true
      ;;
    -h | --help)
      echo "Uso: ./scripts/build.sh [VERSION] [--skip-validation] [--check-version-only] [--no-push]"
      echo "Ejemplo: ./scripts/build.sh ${VERSION}"
      exit 0
      ;;
    -*)
      echo "❌ ERROR: Opción no reconocida en build.sh: ${arg}" >&2
      exit 1
      ;;
    *)
      VERSION="${arg}"
      ;;
  esac
done

validate_version_coherence() {
  local expected="$1"
  local root_pkg_ver py_ver vue_ver env_ver local_be_ver local_fe_ver prod_be_ver prod_fe_ver
  root_pkg_ver="$(awk -F'"' '/"version"[[:space:]]*:/{print $4; exit}' "${REPO_ROOT}/package.json")"
  py_ver="$(awk -F'"' '/^version =/{print $2; exit}' "${REPO_ROOT}/backend/pyproject.toml")"
  vue_ver="$(awk -F'"' '/"version"[[:space:]]*:/{print $4; exit}' "${REPO_ROOT}/frontend/package.json")"
  env_ver="$(awk -F'=' '/^[[:space:]]*CONDOMINIO_VERSION=/{print $2; exit}' "${REPO_ROOT}/.env.example" | tr -d "\"'[:space:]")"
  local_be_ver="$(sed -nE 's|.*image:[[:space:]]*condominio-app-backend:([^[:space:]]+).*|\1|p' "${REPO_ROOT}/docker-compose.yml" | head -n 1)"
  local_fe_ver="$(sed -nE 's|.*image:[[:space:]]*condominio-app-frontend:([^[:space:]]+).*|\1|p' "${REPO_ROOT}/docker-compose.yml" | head -n 1)"
  prod_be_ver="$(sed -nE 's|.*sinfallas/condominio-backend:\$\{CONDOMINIO_VERSION:-([^}]+)\}.*|\1|p' "${REPO_ROOT}/docker-compose.prod.yml" | head -n 1)"
  prod_fe_ver="$(sed -nE 's|.*sinfallas/condominio-frontend:\$\{CONDOMINIO_VERSION:-([^}]+)\}.*|\1|p' "${REPO_ROOT}/docker-compose.prod.yml" | head -n 1)"

  local mismatch=0
  local pair label val
  for pair in \
    "package.json:${root_pkg_ver}" \
    "backend/pyproject.toml:${py_ver}" \
    "frontend/package.json:${vue_ver}" \
    ".env.example:${env_ver}" \
    "docker-compose.yml(backend):${local_be_ver}" \
    "docker-compose.yml(frontend):${local_fe_ver}" \
    "docker-compose.prod.yml(backend):${prod_be_ver}" \
    "docker-compose.prod.yml(frontend):${prod_fe_ver}"; do
    label="${pair%%:*}"
    val="${pair#*:}"
    if [ "${val}" != "${expected}" ]; then
      echo "❌ [Versión] Incoherencia en ${label}: encontrado '${val}', esperado '${expected}'." >&2
      mismatch=1
    fi
  done
  if [ "${mismatch}" -ne 0 ]; then
    exit 1
  fi
  echo "✔ Coherencia de versión ${expected} verificada en manifiestos, .env.example y docker-compose*.yml."
}

validate_version_coherence "${VERSION}"
if [ "${CHECK_VERSION_ONLY}" = true ]; then
  exit 0
fi

MINOR_VERSION="${VERSION%.*}"
CURRENT_DATE="$(date -u +'%Y-%m-%dT%H:%M:%SZ')"

# shellcheck disable=SC2329
cleanup() {
  docker rm -f "${SMOKE_API_CONTAINER}" "${SMOKE_UI_CONTAINER}" >/dev/null 2>&1 || true
  docker buildx prune -af --builder="${BUILDER_NAME}" >/dev/null 2>&1 || true
  docker buildx rm "${BUILDER_NAME}" >/dev/null 2>&1 || true
  docker image rm "${BACKEND_IMAGE}:${VERSION}-scan" "${FRONTEND_IMAGE}:${VERSION}-scan" >/dev/null 2>&1 || true
  if [ -n "${TMP_SCAN_DIR}" ] && [ -d "${TMP_SCAN_DIR}" ]; then
    rm -rf "${TMP_SCAN_DIR}" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

run_smoke_validation() {
  local be_img="$1"
  local fe_img="$2"
  local be_uid fe_uid ephemeral_key api_health api_me ui_health

  echo "🧪 [Paso 3/5] Ejecutando Smoke Test QA-DOCKER-LOCK-01 y QA-HEALTH-01 (api + worker + frontend)..."
  be_uid="$(docker run --rm --restart=no --entrypoint id "${be_img}" -u)"
  fe_uid="$(docker run --rm --restart=no --entrypoint id "${fe_img}" -u)"
  if [ "${be_uid}" = "0" ] || [ "${fe_uid}" = "0" ]; then
    echo "❌ [Smoke] Se detectó ejecución como root (backend=${be_uid}, frontend=${fe_uid})." >&2
    exit 1
  fi

  docker run --rm --restart=no --entrypoint python "${be_img}" -c "import src.main, src.worker"
  ephemeral_key="$(openssl rand -hex 32)"
  docker run --rm --restart=no --read-only --tmpfs /tmp:size=64M,noexec,nosuid,nodev \
    -e CONTAINER_ROLE=worker \
    -e APP_ENV=production \
    -e "SECRET_KEY=${ephemeral_key}" \
    -e DATABASE_URL="sqlite+aiosqlite:////tmp/worker_smoke.db" \
    -e REDIS_URL="redis://127.0.0.1:6379/0" \
    --entrypoint sh "${be_img}" \
    -c "python -m src.worker --once && /usr/local/bin/docker-entrypoint.sh --healthcheck"

  docker run --rm --restart=no -d --name "${SMOKE_API_CONTAINER}" --read-only --tmpfs /tmp:size=64M,noexec,nosuid,nodev \
    -p "127.0.0.1:${SMOKE_API_PORT}:8000" \
    -e CONTAINER_ROLE=api \
    -e APP_ENV=production \
    -e "SECRET_KEY=${ephemeral_key}" \
    -e ALLOWED_ORIGINS="https://condominio.example.com" \
    -e DATABASE_URL="sqlite+aiosqlite:////tmp/api_smoke.db" \
    -e REDIS_URL="redis://127.0.0.1:6379/0" \
    "${be_img}" >/dev/null

  for _ in $(seq 1 30); do
    if curl -fsS "http://127.0.0.1:${SMOKE_API_PORT}/health" >/dev/null 2>&1; then
      break
    fi
    sleep 1
  done
  api_health="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${SMOKE_API_PORT}/health")"
  api_me="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${SMOKE_API_PORT}/api/auth/me")"

  docker run --rm --restart=no -d --name "${SMOKE_UI_CONTAINER}" --read-only --tmpfs /tmp:size=32M,noexec,nosuid,nodev \
    -p "127.0.0.1:${SMOKE_UI_PORT}:8080" \
    "${fe_img}" >/dev/null

  for _ in $(seq 1 20); do
    if curl -fsS "http://127.0.0.1:${SMOKE_UI_PORT}/nginx-health" >/dev/null 2>&1; then
      break
    fi
    sleep 1
  done
  ui_health="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${SMOKE_UI_PORT}/nginx-health")"
  docker rm -f "${SMOKE_API_CONTAINER}" "${SMOKE_UI_CONTAINER}" >/dev/null 2>&1 || true

  if [ "${api_health}" != "200" ] || [ "${api_me}" != "401" ] || [ "${ui_health}" != "200" ]; then
    echo "❌ [Smoke] Falló contrato HTTP (api_health=${api_health}, api_me=${api_me}, ui_health=${ui_health})." >&2
    exit 1
  fi
  echo "✔ Smoke Test superado (UIDs ${be_uid}/${fe_uid}, worker OK, /health=200, /api/auth/me=401, /nginx-health=200)."
}

echo "=============================================================================="
echo "  📦 Construcción Multi-Arquitectura Condominio App ${VERSION} (${DOCKER_PLATFORMS})"
echo "=============================================================================="

echo "[Paso 1/5] Preparando emuladores QEMU (binfmt) y builder Docker Buildx..."
docker run --privileged --rm "${BINFMT_IMAGE}" --install all
docker buildx rm "${BUILDER_NAME}" 2>/dev/null || true
docker buildx create --name "${BUILDER_NAME}" --driver docker-container --bootstrap --use

echo "[Paso 2/5] Pre-compilando Backend y Frontend multi-arquitectura (anti split-brain, sin push aún)..."
docker buildx build \
  --platform "${DOCKER_PLATFORMS}" \
  --build-arg "BUILD_DATE=${CURRENT_DATE}" \
  --build-arg "APP_VERSION=${VERSION}" \
  --builder="${BUILDER_NAME}" \
  -f backend/Dockerfile backend

docker buildx build \
  --platform "${DOCKER_PLATFORMS}" \
  --build-arg "BUILD_DATE=${CURRENT_DATE}" \
  --build-arg "APP_VERSION=${VERSION}" \
  --builder="${BUILDER_NAME}" \
  -f frontend/Dockerfile frontend

HOST_ARCH="${BUILD_HOST_ARCH_OVERRIDE:-$(uname -m)}"
case "${HOST_ARCH}" in
  aarch64 | arm64) DOCKER_HOST_PLATFORM="linux/arm64" ;;
  *) DOCKER_HOST_PLATFORM="linux/amd64" ;;
esac

echo "[Paso 3/5] Cargando imágenes nativas (${DOCKER_HOST_PLATFORM}) para Smoke Test y Trivy..."
docker buildx build \
  --platform "${DOCKER_HOST_PLATFORM}" \
  --build-arg "BUILD_DATE=${CURRENT_DATE}" \
  --build-arg "APP_VERSION=${VERSION}" \
  --load \
  -t "${BACKEND_IMAGE}:${VERSION}-scan" \
  --builder="${BUILDER_NAME}" \
  -f backend/Dockerfile backend

docker buildx build \
  --platform "${DOCKER_HOST_PLATFORM}" \
  --build-arg "BUILD_DATE=${CURRENT_DATE}" \
  --build-arg "APP_VERSION=${VERSION}" \
  --load \
  -t "${FRONTEND_IMAGE}:${VERSION}-scan" \
  --builder="${BUILDER_NAME}" \
  -f frontend/Dockerfile frontend

if [ "${SKIP_VALIDATION}" = false ]; then
  run_smoke_validation "${BACKEND_IMAGE}:${VERSION}-scan" "${FRONTEND_IMAGE}:${VERSION}-scan"
else
  echo "⚠️ [AVISO] Validación smoke local omitida (--skip-validation)."
fi

echo "[Paso 4/5] Escaneando imágenes construidas con Trivy image (HIGH/CRITICAL = 0)..."
TMP_SCAN_DIR="$(mktemp -d "${TMPDIR:-/tmp}/condominio_build_trivy.XXXXXX")"
TRIVY_CACHE_HOST_DIR="${QA11X_TRIVY_CACHE_DIR:-${XDG_CACHE_HOME:-${HOME:-/tmp}/.cache}/qa-11x-trivy}"
mkdir -p "${TRIVY_CACHE_HOST_DIR}"

for scan_img in "${BACKEND_IMAGE}:${VERSION}-scan" "${FRONTEND_IMAGE}:${VERSION}-scan"; do
  docker save "${scan_img}" -o "${TMP_SCAN_DIR}/image.tar"
  docker run --rm --restart=no --security-opt=no-new-privileges:true \
    -u "$(id -u):$(id -g)" -e HOME=/tmp -e TRIVY_CACHE_DIR=/tmp/trivy-cache \
    -v "${REPO_ROOT}:/app:ro" \
    -v "${TMP_SCAN_DIR}:/img-scan:ro" \
    -v "${TRIVY_CACHE_HOST_DIR}:/tmp/trivy-cache" \
    -w /app \
    "${TRIVY_IMAGE}" image --input /img-scan/image.tar --config .trivy.yaml --quiet --scanners vuln --ignore-unfixed --db-repository "${TRIVY_DB_REPOS}" --timeout 10m --severity HIGH,CRITICAL --exit-code 1
  rm -f "${TMP_SCAN_DIR}/image.tar"
done
echo "✔ Trivy image superado con 0 vulnerabilidades HIGH/CRITICAL fixables en Backend y Frontend."

if [ "${NO_PUSH}" = true ]; then
  echo "✔ Modo --no-push completado: imágenes validadas sin publicación remota."
  exit 0
fi

echo "[Paso 5/5] Publicando ${BACKEND_IMAGE} y ${FRONTEND_IMAGE} (${VERSION}, ${MINOR_VERSION}, latest)..."
docker buildx build \
  --platform "${DOCKER_PLATFORMS}" \
  --build-arg "BUILD_DATE=${CURRENT_DATE}" \
  --build-arg "APP_VERSION=${VERSION}" \
  --push \
  -t "${BACKEND_IMAGE}:${VERSION}" \
  -t "${BACKEND_IMAGE}:${MINOR_VERSION}" \
  -t "${BACKEND_IMAGE}:latest" \
  --builder="${BUILDER_NAME}" \
  -f backend/Dockerfile backend

docker buildx build \
  --platform "${DOCKER_PLATFORMS}" \
  --build-arg "BUILD_DATE=${CURRENT_DATE}" \
  --build-arg "APP_VERSION=${VERSION}" \
  --push \
  -t "${FRONTEND_IMAGE}:${VERSION}" \
  -t "${FRONTEND_IMAGE}:${MINOR_VERSION}" \
  -t "${FRONTEND_IMAGE}:latest" \
  --builder="${BUILDER_NAME}" \
  -f frontend/Dockerfile frontend

docker builder prune -f --filter "until=24h" 2>/dev/null || true
echo "🎉 Publicación multi-arquitectura exitosa de Condominio App ${VERSION} en Docker Hub (${DOCKER_PLATFORMS})."
