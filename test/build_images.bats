#!/usr/bin/env bats
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
# Suite BATS para certificar scripts/build.sh, etiquetas OCI, .env.example y READMEs Docker Hub.

REPO_ROOT="$(cd "$(dirname "${BATS_TEST_FILENAME}")/.." && pwd)"

setup() {
  load '/opt/bats-libs/bats-support/load.bash'
  load '/opt/bats-libs/bats-assert/load.bash'

  MOCK_BIN="${BATS_TEST_TMPDIR}/bin"
  CALL_LOG="${BATS_TEST_TMPDIR}/docker.log"
  STATE_DIR="${BATS_TEST_TMPDIR}/state"
  CACHE_DIR="${BATS_TEST_TMPDIR}/trivy-cache"
  mkdir -p "${MOCK_BIN}" "${STATE_DIR}" "${CACHE_DIR}"
  : >"${CALL_LOG}"

  cat >"${MOCK_BIN}/docker" <<EOF
#!/usr/bin/env bash
printf 'docker %s\n' "\$*" >> "${CALL_LOG}"
if [[ "\$*" == *"--entrypoint id"* ]]; then
  if [[ "\$*" == *"condominio-backend"* ]]; then
    echo "\${MOCK_BACKEND_UID:-10001}"
  else
    echo "\${MOCK_FRONTEND_UID:-101}"
  fi
  exit 0
fi
if [[ "\$*" == *" image --input "* ]]; then
  if [ "\${MOCK_TRIVY_FAIL:-0}" = "1" ]; then
    echo "CRITICAL CVE DETECTED" >&2
    exit 1
  fi
  exit 0
fi
if [[ "\$*" == "save "* ]]; then
  out_file=""
  prev=""
  for arg in "\$@"; do
    if [ "\${prev}" = "-o" ]; then
      out_file="\${arg}"
    fi
    prev="\${arg}"
  done
  if [ -n "\${out_file}" ]; then
    printf 'fake-tar' >"\${out_file}"
  fi
  exit 0
fi
exit 0
EOF

  cat >"${MOCK_BIN}/curl" <<EOF
#!/usr/bin/env bash
if [[ "\$*" == *"-fsS"* ]]; then
  if [[ "\$*" == *"/health" ]] && [ ! -f "${STATE_DIR}/api_ready" ]; then
    touch "${STATE_DIR}/api_ready"
    exit 7
  fi
  if [[ "\$*" == *"/nginx-health" ]] && [ ! -f "${STATE_DIR}/ui_ready" ]; then
    touch "${STATE_DIR}/ui_ready"
    exit 7
  fi
  echo "ok"
  exit 0
fi
if [[ "\$*" == *"/api/auth/me"* ]]; then
  printf '%s' "\${MOCK_API_ME_CODE:-401}"
  exit 0
fi
if [[ "\$*" == *"/nginx-health"* ]]; then
  printf '%s' "\${MOCK_UI_HEALTH_CODE:-200}"
  exit 0
fi
printf '%s' "\${MOCK_API_HEALTH_CODE:-200}"
EOF

  cat >"${MOCK_BIN}/openssl" <<'EOF'
#!/usr/bin/env bash
echo "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
EOF

  cat >"${MOCK_BIN}/sleep" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF

  chmod +x "${MOCK_BIN}/docker" "${MOCK_BIN}/curl" "${MOCK_BIN}/openssl" "${MOCK_BIN}/sleep"
}

@test "build.sh rechaza root, muestra ayuda y rechaza opciones invalidas" {
  run env BUILD_EUID_OVERRIDE=0 bash "${REPO_ROOT}/scripts/build.sh" --help
  assert_failure
  assert_output --partial "NO debe ejecutar build.sh como root"

  run bash "${REPO_ROOT}/scripts/build.sh" --help
  assert_success
  assert_output --partial "Uso: ./scripts/build.sh"

  run bash "${REPO_ROOT}/scripts/build.sh" --opcion-invalida
  assert_failure
  assert_output --partial "Opción no reconocida"
}

@test "build.sh verifica coherencia de version y falla ante desalineacion" {
  run bash "${REPO_ROOT}/scripts/build.sh" --check-version-only
  assert_success
  assert_output --partial "Coherencia de versión 1.3.1 verificada"

  run bash "${REPO_ROOT}/scripts/build.sh" 9.9.9 --check-version-only
  assert_failure
  assert_output --partial "Incoherencia en"
}

@test "build.sh ejecuta flujo completo --no-push con smoke test y Trivy en arm64" {
  run env PATH="${MOCK_BIN}:${PATH}" \
    BUILD_HOST_ARCH_OVERRIDE=aarch64 \
    QA11X_TRIVY_CACHE_DIR="${CACHE_DIR}" \
    bash "${REPO_ROOT}/scripts/build.sh" 1.3.1 --no-push
  assert_success
  assert_output --partial "Smoke Test superado"
  assert_output --partial "Trivy image superado"
  assert_output --partial "Modo --no-push completado"

  run cat "${CALL_LOG}"
  assert_output --partial "--platform linux/amd64,linux/arm64"
  assert_output --partial "--platform linux/arm64"
  assert_output --partial "sinfallas/condominio-backend:1.3.1-scan"
  assert_output --partial "sinfallas/condominio-frontend:1.3.1-scan"
  refute_output --partial "--push"
}

@test "build.sh publica tags version, menor y latest con --skip-validation" {
  run env PATH="${MOCK_BIN}:${PATH}" \
    BUILD_HOST_ARCH_OVERRIDE=x86_64 \
    QA11X_TRIVY_CACHE_DIR="${CACHE_DIR}" \
    bash "${REPO_ROOT}/scripts/build.sh" --skip-validation
  assert_success
  assert_output --partial "Validación smoke local omitida"
  assert_output --partial "Publicación multi-arquitectura exitosa"

  run cat "${CALL_LOG}"
  assert_output --partial "-t sinfallas/condominio-backend:1.3.1 -t sinfallas/condominio-backend:1.3 -t sinfallas/condominio-backend:latest"
  assert_output --partial "-t sinfallas/condominio-frontend:1.3.1 -t sinfallas/condominio-frontend:1.3 -t sinfallas/condominio-frontend:latest"
}

@test "build.sh aborta publicacion si smoke detecta UID root, HTTP invalido o Trivy falla" {
  run env PATH="${MOCK_BIN}:${PATH}" \
    MOCK_BACKEND_UID=0 \
    QA11X_TRIVY_CACHE_DIR="${CACHE_DIR}" \
    bash "${REPO_ROOT}/scripts/build.sh" --no-push
  assert_failure
  assert_output --partial "ejecución como root"

  run env PATH="${MOCK_BIN}:${PATH}" \
    MOCK_API_ME_CODE=200 \
    QA11X_TRIVY_CACHE_DIR="${CACHE_DIR}" \
    bash "${REPO_ROOT}/scripts/build.sh" --no-push
  assert_failure
  assert_output --partial "Falló contrato HTTP"

  run env PATH="${MOCK_BIN}:${PATH}" \
    MOCK_TRIVY_FAIL=1 \
    QA11X_TRIVY_CACHE_DIR="${CACHE_DIR}" \
    bash "${REPO_ROOT}/scripts/build.sh" --skip-validation
  assert_failure
  refute_output --partial "Publicación multi-arquitectura exitosa"
}

@test "Dockerfiles declaran etiquetas OCI y existen READMEs dedicados para Docker Hub" {
  for df in "${REPO_ROOT}/backend/Dockerfile" "${REPO_ROOT}/frontend/Dockerfile"; do
    run grep -Fq 'ARG BUILD_DATE=' "${df}"
    assert_success
    run grep -Fq 'org.opencontainers.image.created=' "${df}"
    assert_success
  done

  [ -s "${REPO_ROOT}/docs/dockerhub/README.condominio-backend.md" ]
  [ -s "${REPO_ROOT}/docs/dockerhub/README.condominio-frontend.md" ]
}
