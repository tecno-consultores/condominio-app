#!/usr/bin/env bats
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
# Suite BATS para certificar scripts/instalar-condominio.sh (no-root, modo local/remoto, RLS Día 0 y bootstrap).

REPO_ROOT="$(cd "$(dirname "${BATS_TEST_FILENAME}")/.." && pwd)"

setup() {
  load '/opt/bats-libs/bats-support/load.bash'
  load '/opt/bats-libs/bats-assert/load.bash'

  SANDBOX="${BATS_TEST_TMPDIR}/repo"
  REMOTE_DIR="${BATS_TEST_TMPDIR}/remote-install"
  MOCK_BIN="${BATS_TEST_TMPDIR}/bin"
  CALL_LOG="${BATS_TEST_TMPDIR}/calls.log"
  mkdir -p "${SANDBOX}/scripts" "${MOCK_BIN}"
  : >"${CALL_LOG}"

  cp "${REPO_ROOT}/.env.example" "${SANDBOX}/.env.example"
  cp "${REPO_ROOT}/docker-compose.prod.yml" "${SANDBOX}/docker-compose.prod.yml"
  cp "${REPO_ROOT}/docker-compose.yml" "${SANDBOX}/docker-compose.yml"

  cat >"${SANDBOX}/scripts/auditar-infra.sh" <<'EOF'
#!/usr/bin/env bash
if [ "${MOCK_AUDIT_FAIL:-0}" = "1" ]; then
  echo "Trivy HIGH finding" >&2
  exit 1
fi
echo "Trivy OK"
exit 0
EOF
  chmod +x "${SANDBOX}/scripts/auditar-infra.sh"

  cat >"${MOCK_BIN}/mock-groups" <<'EOF'
#!/usr/bin/env bash
echo "${MOCK_GROUPS_OUT:-sinfallas docker}"
EOF

  cat >"${MOCK_BIN}/docker" <<EOF
#!/usr/bin/env bash
printf 'docker %s\n' "\$*" >> "${CALL_LOG}"
if [ "\$1" = "compose" ] && [ "\$2" = "version" ]; then
  if [ "\${MOCK_COMPOSE_FAIL:-0}" = "1" ]; then
    exit 1
  fi
  echo "Docker Compose version v2.35.0"
  exit 0
fi
if [[ "\$*" == *"SELECT COUNT(*)"* ]]; then
  echo "\${MOCK_ADMIN_COUNT:-0}"
  exit 0
fi
exit 0
EOF

  cat >"${MOCK_BIN}/curl" <<EOF
#!/usr/bin/env bash
printf 'curl %s\n' "\$*" >> "${CALL_LOG}"
out_file=""
prev=""
for arg in "\$@"; do
  if [ "\${prev}" = "-o" ]; then
    out_file="\${arg}"
  fi
  prev="\${arg}"
done
if [ -n "\${out_file}" ]; then
  if [[ "\${out_file}" == *".env.example" ]]; then
    cp "${REPO_ROOT}/.env.example" "\${out_file}"
  else
    cp "${REPO_ROOT}/docker-compose.prod.yml" "\${out_file}"
  fi
  exit 0
fi
if [[ "\$*" == *"/nginx-health" ]] && [ "\${MOCK_NGINX_FAIL:-0}" = "1" ]; then
  exit 22
fi
if [[ "\$*" == *"/health" ]] && [ "\${MOCK_API_FAIL:-0}" = "1" ]; then
  exit 22
fi
echo "ok"
exit 0
EOF

  cat >"${MOCK_BIN}/openssl" <<'EOF'
#!/usr/bin/env bash
if [ "${3:-}" = "32" ]; then
  echo "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
else
  echo "abcdef0123456789abcdef0123456789abcdef0123456789"
fi
EOF

  chmod +x "${MOCK_BIN}/mock-groups" "${MOCK_BIN}/docker" "${MOCK_BIN}/curl" "${MOCK_BIN}/openssl"
}

@test "instalar-condominio.sh muestra ayuda y valida argumentos, root, grupo docker y compose" {
  run bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --help
  assert_success
  assert_output --partial "Uso: ./scripts/instalar-condominio.sh"

  run bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --install-dir
  assert_failure
  assert_output --partial "requiere una ruta destino"

  run bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --flag-desconocido
  assert_failure
  assert_output --partial "Opción no reconocida"

  run env INSTALL_EUID_OVERRIDE=0 bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive
  assert_failure
  assert_output --partial "NUNCA debe ejecutarse como root"

  run env INSTALL_GROUPS_CMD="${MOCK_BIN}/mock-groups" MOCK_GROUPS_OUT="sinfallas sudo" \
    bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive
  assert_failure
  assert_output --partial "no pertenece al grupo 'docker'"

  run env PATH="${MOCK_BIN}:${PATH}" INSTALL_GROUPS_CMD="${MOCK_BIN}/mock-groups" MOCK_COMPOSE_FAIL=1 \
    bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive
  assert_failure
  assert_output --partial "'docker compose' v2 no está disponible"
}

@test "instalar-condominio.sh despliega en modo local --non-interactive, genera .env seguro y migra antes de levantar api" {
  run env PATH="${MOCK_BIN}:${PATH}" \
    QA_REPO_ROOT="${SANDBOX}" \
    INSTALL_GROUPS_CMD="${MOCK_BIN}/mock-groups" \
    CONDOMINIO_PUBLIC_URL="https://condominio.demo.local" \
    BOOTSTRAP_ADMIN_CORREO="admin@demo.local" \
    BOOTSTRAP_ADMIN_PASSWORD="placeholder-admin-pass-1234" \
    bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive
  assert_success
  assert_output --partial "Instalación de Condominio App completada exitosamente"
  assert_output --partial "Cuenta ADMINISTRADOR Día 0 creada en modo no interactivo"

  [ -f "${SANDBOX}/.env" ]
  run stat -c '%a' "${SANDBOX}/.env"
  assert_output "600"

  run grep -Fq 'COOKIE_SECURE=true' "${SANDBOX}/.env"
  assert_success
  run grep -Fq 'ALLOWED_ORIGINS=https://condominio.demo.local' "${SANDBOX}/.env"
  assert_success
  run grep -Fq 'ALLOWED_HOSTS=condominio.demo.local,api,localhost,127.0.0.1' "${SANDBOX}/.env"
  assert_success
  run grep -Fq 'ADMIN_DATABASE_URL=postgresql+asyncpg://condominio_admin:abcdef0123456789abcdef0123456789abcdef0123456789@postgres:5432/condominio_db' "${SANDBOX}/.env"
  assert_success
  run grep -Fq 'DATABASE_URL=postgresql+asyncpg://condominio_app:abcdef0123456789abcdef0123456789abcdef0123456789@postgres:5432/condominio_db' "${SANDBOX}/.env"
  assert_success

  run cat "${CALL_LOG}"
  assert_output --partial "docker compose -f docker-compose.prod.yml pull"
  assert_output --partial "docker compose -f docker-compose.prod.yml up -d --wait --wait-timeout 90 postgres keydb minio"
  assert_output --partial "docker compose -f docker-compose.prod.yml run --rm -T --no-deps api alembic upgrade head"
  assert_output --partial "docker compose -f docker-compose.prod.yml up -d --wait --wait-timeout 90 api worker frontend"
  assert_output --partial "python -m src.bootstrap"
}

@test "instalar-condominio.sh conserva .env existente, soporta --local-build --skip-audit y detecta admin existente" {
  cp "${SANDBOX}/.env.example" "${SANDBOX}/.env"
  printf 'CUSTOM_MARKER=keep_me\n' >>"${SANDBOX}/.env"

  run env PATH="${MOCK_BIN}:${PATH}" \
    QA_REPO_ROOT="${SANDBOX}" \
    INSTALL_GROUPS_CMD="${MOCK_BIN}/mock-groups" \
    MOCK_ADMIN_COUNT=1 \
    bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive --local-build --skip-audit
  assert_success
  assert_output --partial "Conservando archivo .env"
  assert_output --partial "Auditoría Trivy local omitida"
  assert_output --partial "Ya existe al menos una cuenta ADMINISTRADOR"

  run grep -Fq 'CUSTOM_MARKER=keep_me' "${SANDBOX}/.env"
  assert_success
  run cat "${CALL_LOG}"
  assert_output --partial "docker compose -f docker-compose.yml build"
}

@test "instalar-condominio.sh soporta modo remoto standalone descargando manifiestos y HTTP con COOKIE_SECURE=false" {
  EMPTY_ROOT="${BATS_TEST_TMPDIR}/empty"
  mkdir -p "${EMPTY_ROOT}"

  run env PATH="${MOCK_BIN}:${PATH}" \
    QA_REPO_ROOT="${EMPTY_ROOT}" \
    INSTALL_GROUPS_CMD="${MOCK_BIN}/mock-groups" \
    CONDOMINIO_FRONTEND_PORT=9080 \
    CONDOMINIO_PUBLIC_URL="http://localhost:9080" \
    bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive --install-dir "${REMOTE_DIR}"
  assert_success
  assert_output --partial "Modo de instalación remota standalone detectado"
  assert_output --partial "Sin credenciales BOOTSTRAP_ADMIN_CORREO"
  [ -f "${REMOTE_DIR}/docker-compose.prod.yml" ]
  [ -f "${REMOTE_DIR}/.env" ]

  run grep -Fq 'COOKIE_SECURE=false' "${REMOTE_DIR}/.env"
  assert_success
  run grep -Fq 'FRONTEND_PORT=9080' "${REMOTE_DIR}/.env"
  assert_success
}

@test "instalar-condominio.sh soporta flujo interactivo completo (sobrescribir .env, elegir modo y bootstrap admin)" {
  cp "${SANDBOX}/.env.example" "${SANDBOX}/.env"

  run bash -c 'printf "s\n8080\nhttp://localhost:8080\n2\nS\nadmin@local.test\nAdmin Local\nV-12345678\n+584121112233\nplaceholder-clave-segura-1234\n" | \
    PATH="'"${MOCK_BIN}"':${PATH}" \
    QA_REPO_ROOT="'"${SANDBOX}"'" \
    INSTALL_GROUPS_CMD="'"${MOCK_BIN}"'/mock-groups" \
    CONDOMINIO_COOKIE_SECURE=false \
    bash "'"${REPO_ROOT}"'/scripts/instalar-condominio.sh" --skip-audit'
  assert_success
  assert_output --partial "se purgarán volúmenes previos"
  assert_output --partial "Cuenta ADMINISTRADOR Día 0 inicializada correctamente"

  run cat "${CALL_LOG}"
  assert_output --partial "down -v --remove-orphans"
  assert_output --partial "docker compose -f docker-compose.yml build"
  assert_output --partial "--correo admin@local.test"
}

@test "instalar-condominio.sh pospone bootstrap o falla ante clave corta, opcion invalida, auditoria y healthchecks" {
  run bash -c 'printf "8080\nhttp://localhost:8080\n1\nn\n" | \
    PATH="'"${MOCK_BIN}"':${PATH}" \
    QA_REPO_ROOT="'"${SANDBOX}"'" \
    INSTALL_GROUPS_CMD="'"${MOCK_BIN}"'/mock-groups" \
    bash "'"${REPO_ROOT}"'/scripts/instalar-condominio.sh" --skip-audit'
  assert_success
  assert_output --partial "pospuesta por el operador"

  rm -f "${SANDBOX}/.env"
  run bash -c 'printf "8080\nhttp://localhost:8080\n9\n" | \
    PATH="'"${MOCK_BIN}"':${PATH}" \
    QA_REPO_ROOT="'"${SANDBOX}"'" \
    INSTALL_GROUPS_CMD="'"${MOCK_BIN}"'/mock-groups" \
    bash "'"${REPO_ROOT}"'/scripts/instalar-condominio.sh" --skip-audit'
  assert_failure
  assert_output --partial "Opción de despliegue inválida"

  rm -f "${SANDBOX}/.env"
  run bash -c 'printf "8080\nhttp://localhost:8080\n1\nS\nadmin@local.test\nAdmin\nV-1\n+58\ncorta\n" | \
    PATH="'"${MOCK_BIN}"':${PATH}" \
    QA_REPO_ROOT="'"${SANDBOX}"'" \
    INSTALL_GROUPS_CMD="'"${MOCK_BIN}"'/mock-groups" \
    bash "'"${REPO_ROOT}"'/scripts/instalar-condominio.sh" --skip-audit'
  assert_failure
  assert_output --partial "al menos 12 caracteres"

  rm -f "${SANDBOX}/.env"
  run env PATH="${MOCK_BIN}:${PATH}" QA_REPO_ROOT="${SANDBOX}" INSTALL_GROUPS_CMD="${MOCK_BIN}/mock-groups" MOCK_AUDIT_FAIL=1 \
    bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive
  assert_failure
  assert_output --partial "Trivy IaC/FS reportó hallazgos bloqueantes"

  rm -f "${SANDBOX}/.env"
  run env PATH="${MOCK_BIN}:${PATH}" QA_REPO_ROOT="${SANDBOX}" INSTALL_GROUPS_CMD="${MOCK_BIN}/mock-groups" MOCK_NGINX_FAIL=1 \
    bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive --skip-audit
  assert_failure
  assert_output --partial "no respondió en /nginx-health"

  rm -f "${SANDBOX}/.env"
  run env PATH="${MOCK_BIN}:${PATH}" QA_REPO_ROOT="${SANDBOX}" INSTALL_GROUPS_CMD="${MOCK_BIN}/mock-groups" MOCK_API_FAIL=1 \
    bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive --skip-audit
  assert_failure
  assert_output --partial "no respondió en /health"
}

@test "instalar-condominio.sh cubre comando faltante, clave nueva en .env y directorio remoto sin escritura" {
  LIMITED_BIN="${BATS_TEST_TMPDIR}/limited-bin"
  mkdir -p "${LIMITED_BIN}"
  for tool in bash dirname grep; do
    ln -s "$(command -v "${tool}")" "${LIMITED_BIN}/${tool}"
  done
  ln -s "${MOCK_BIN}/docker" "${LIMITED_BIN}/docker"
  run env PATH="${LIMITED_BIN}" INSTALL_GROUPS_CMD="${MOCK_BIN}/mock-groups" \
    /bin/bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive
  assert_failure
  assert_output --partial "Comando requerido no encontrado"

  # Plantilla mínima sin METRICS_AUTH_TOKEN para ejercer append en set_env_var
  rm -f "${SANDBOX}/.env"
  grep -v '^METRICS_AUTH_TOKEN=' "${REPO_ROOT}/.env.example" >"${SANDBOX}/.env.example"
  run env PATH="${MOCK_BIN}:${PATH}" QA_REPO_ROOT="${SANDBOX}" INSTALL_GROUPS_CMD="${MOCK_BIN}/mock-groups" \
    bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive --skip-audit
  assert_success
  run grep -Eq '^METRICS_AUTH_TOKEN=[0-9a-f]{48}$' "${SANDBOX}/.env"
  assert_success

  # Directorio padre solo lectura en modo remoto: falla sin sudo y funciona con mock sudo
  RO_PARENT="${BATS_TEST_TMPDIR}/ro-parent"
  EMPTY_ROOT="${BATS_TEST_TMPDIR}/empty-ro"
  mkdir -p "${RO_PARENT}" "${EMPTY_ROOT}"
  chmod 555 "${RO_PARENT}"

  NO_SUDO_BIN="${BATS_TEST_TMPDIR}/no-sudo-bin"
  mkdir -p "${NO_SUDO_BIN}"
  for tool in bash cat chmod cp dirname grep id mkdir mv rm sed tr awk; do
    ln -s "$(command -v "${tool}")" "${NO_SUDO_BIN}/${tool}"
  done
  ln -s "${MOCK_BIN}/docker" "${NO_SUDO_BIN}/docker"
  ln -s "${MOCK_BIN}/curl" "${NO_SUDO_BIN}/curl"
  ln -s "${MOCK_BIN}/openssl" "${NO_SUDO_BIN}/openssl"

  run env PATH="${NO_SUDO_BIN}" QA_REPO_ROOT="${EMPTY_ROOT}" INSTALL_GROUPS_CMD="${MOCK_BIN}/mock-groups" \
    bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive --install-dir "${RO_PARENT}/app"
  assert_failure
  assert_output --partial "sin permisos de escritura ni 'sudo'"

  cat >"${MOCK_BIN}/sudo" <<EOF
#!/usr/bin/env bash
if [ "\$1" = "mkdir" ]; then
  chmod 755 "${RO_PARENT}"
  mkdir -p "\$3"
fi
exit 0
EOF
  chmod +x "${MOCK_BIN}/sudo"

  run env PATH="${MOCK_BIN}:${PATH}" QA_REPO_ROOT="${EMPTY_ROOT}" INSTALL_GROUPS_CMD="${MOCK_BIN}/mock-groups" \
    bash "${REPO_ROOT}/scripts/instalar-condominio.sh" --non-interactive --install-dir "${RO_PARENT}/app"
  assert_success
  assert_output --partial "Manifiestos descargados en ${RO_PARENT}/app"
}
