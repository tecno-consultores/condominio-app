#!/usr/bin/env bats
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
# Suite BATS para scripts/generar-sbom-cyclonedx.sh y scripts/auditar-infra.sh.

REPO_ROOT="$(cd "$(dirname "${BATS_TEST_FILENAME}")/.." && pwd)"

setup() {
  load '/opt/bats-libs/bats-support/load.bash'
  load '/opt/bats-libs/bats-assert/load.bash'

  SANDBOX="${BATS_TEST_TMPDIR}/repo"
  MOCK_BIN="${BATS_TEST_TMPDIR}/bin"
  CACHE_DIR="${BATS_TEST_TMPDIR}/cache"
  mkdir -p "${SANDBOX}" "${MOCK_BIN}" "${CACHE_DIR}"
  touch "${SANDBOX}/docker-compose.yml"

  cat >"${MOCK_BIN}/docker" <<'EOF'
#!/usr/bin/env bash
if [ "${MOCK_TRIVY_FAIL_CONFIG:-0}" = "1" ] && [[ "$*" == *" config ."* ]]; then
  echo "HIGH misconfig" >&2
  exit 1
fi
if [ "${MOCK_TRIVY_FAIL_FS:-0}" = "1" ] && [[ "$*" == *" fs ."* ]]; then
  echo "CRITICAL CVE" >&2
  exit 1
fi
out_path=""
prev=""
for arg in "$@"; do
  if [ "${prev}" = "--output" ]; then
    out_path="${arg}"
  fi
  prev="${arg}"
done
if [ -n "${out_path}" ]; then
  host_dir=""
  for arg in "$@"; do
    case "${arg}" in
      *:/workspace) host_dir="${arg%:/workspace}" ;;
    esac
  done
  rel="${out_path#/workspace/}"
  if [ "${MOCK_SBOM_EMPTY:-0}" != "1" ]; then
    mkdir -p "${host_dir}/$(dirname "${rel}")"
    printf '{"bomFormat":"CycloneDX"}\n' >"${host_dir}/${rel}"
  fi
fi
exit 0
EOF
  chmod +x "${MOCK_BIN}/docker"
}

@test "generar-sbom-cyclonedx.sh muestra ayuda y rechaza rutas invalidas" {
  run env QA_REPO_ROOT="${SANDBOX}" bash "${REPO_ROOT}/scripts/generar-sbom-cyclonedx.sh" --help
  assert_success
  assert_output --partial "artifacts/sbom/sbom.cyclonedx.json"

  run env QA_REPO_ROOT="${SANDBOX}" bash "${REPO_ROOT}/scripts/generar-sbom-cyclonedx.sh" "/tmp/fuera.json"
  assert_failure
  assert_output --partial "debe ser relativa"

  run env QA_REPO_ROOT="${SANDBOX}" bash "${REPO_ROOT}/scripts/generar-sbom-cyclonedx.sh" "../escape.json"
  assert_failure
}

@test "generar-sbom-cyclonedx.sh genera sbom en artifacts" {
  run env QA_REPO_ROOT="${SANDBOX}" PATH="${MOCK_BIN}:${PATH}" \
    bash "${REPO_ROOT}/scripts/generar-sbom-cyclonedx.sh"
  assert_success
  assert_output --partial "Generado exitosamente en: artifacts/sbom/sbom.cyclonedx.json"
  [ -s "${SANDBOX}/artifacts/sbom/sbom.cyclonedx.json" ]
}

@test "generar-sbom-cyclonedx.sh falla ante salida vacia" {
  run env QA_REPO_ROOT="${SANDBOX}" MOCK_SBOM_EMPTY=1 PATH="${MOCK_BIN}:${PATH}" \
    bash "${REPO_ROOT}/scripts/generar-sbom-cyclonedx.sh" "artifacts/sbom/empty.json"
  assert_failure
  assert_output --partial "está vacío o no fue generado"
}

@test "auditar-infra.sh muestra ayuda, cache SHA-256, force y fallos IaC/FS" {
  run env QA_REPO_ROOT="${SANDBOX}" bash "${REPO_ROOT}/scripts/auditar-infra.sh" --help
  assert_success
  assert_output --partial "Uso: ./scripts/auditar-infra.sh"

  run env QA_REPO_ROOT="${SANDBOX}" QA_CACHE_DIR="${CACHE_DIR}" PATH="${MOCK_BIN}:${PATH}" \
    bash "${REPO_ROOT}/scripts/auditar-infra.sh"
  assert_success
  assert_output --partial "verificados sin hallazgos."

  # Segunda corrida usa caché SHA-256 sin invocar Trivy
  run env QA_REPO_ROOT="${SANDBOX}" QA_CACHE_DIR="${CACHE_DIR}" MOCK_TRIVY_FAIL_CONFIG=1 PATH="${MOCK_BIN}:${PATH}" \
    bash "${REPO_ROOT}/scripts/auditar-infra.sh"
  assert_success
  assert_output --partial "(caché SHA-256)"

  run env QA_REPO_ROOT="${SANDBOX}" QA_CACHE_DIR="${CACHE_DIR}" MOCK_TRIVY_FAIL_CONFIG=1 PATH="${MOCK_BIN}:${PATH}" \
    bash "${REPO_ROOT}/scripts/auditar-infra.sh" --force
  assert_failure
  assert_output --partial "Misconfiguraciones HIGH/CRITICAL"

  run env QA_REPO_ROOT="${SANDBOX}" QA_CACHE_DIR="${CACHE_DIR}" MOCK_TRIVY_FAIL_FS=1 PATH="${MOCK_BIN}:${PATH}" \
    bash "${REPO_ROOT}/scripts/auditar-infra.sh" --force
  assert_failure
  assert_output --partial "Vulnerabilidades HIGH/CRITICAL"
}
