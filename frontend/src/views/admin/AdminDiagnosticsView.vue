<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores) -->

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import EmptyStateCard from '../../components/common/EmptyStateCard.vue';
import SkeletonCard from '../../components/common/SkeletonCard.vue';
import { useDiagnosticsCollector } from '../../composables/useDiagnosticsCollector';
import { useDualRefresh } from '../../composables/useDualRefresh';
import { useIdempotency } from '../../composables/useIdempotency';
import {
  triggerBinaryBlobDownload,
  useDiagnosticsStore,
  type EstadoComponenteDiagnostico,
  type EstadoGlobalDiagnostico,
  type FormatoPaqueteDiagnostico,
} from '../../stores/diagnosticsStore';

type LogPreviewTab = 'api' | 'worker' | 'frontend';

const diagnosticsStore = useDiagnosticsStore();
const {
  uiDiagnosticBuffer,
  pushDiagnosticEvent,
  reportDiagnosticEventToBackend,
  clearDiagnosticBuffer,
} = useDiagnosticsCollector();
const { currentKey, rotateKey } = useIdempotency();

const bundleFormat = ref<FormatoPaqueteDiagnostico>('zip');
const logLinesInput = ref<string>('500');
const operatorNotes = ref<string>('');
const linesValidationError = ref<string | null>(null);
const downloadSuccessMessage = ref<string | null>(null);
const downloadErrorMessage = ref<string | null>(null);
const activeLogTab = ref<LogPreviewTab>('api');
const linesInputRef = ref<HTMLInputElement | null>(null);

const COMPONENT_BADGE_MAP: Record<
  EstadoComponenteDiagnostico,
  { symbol: string; label: string; modifier: string }
> = {
  healthy: { symbol: '●', label: 'Saludable', modifier: 'ok' },
  degraded: { symbol: '▲', label: 'Degradado', modifier: 'warn' },
  unhealthy: { symbol: '✕', label: 'Inaccesible', modifier: 'danger' },
  not_configured: { symbol: '○', label: 'No configurado', modifier: 'neutral' },
  not_detected: { symbol: '○', label: 'Sin latido', modifier: 'neutral' },
};

const GLOBAL_BADGE_MAP: Record<
  EstadoGlobalDiagnostico,
  { symbol: string; label: string; modifier: string }
> = {
  HEALTHY: { symbol: '●', label: 'Sistema Saludable', modifier: 'ok' },
  DEGRADED: { symbol: '▲', label: 'Operación Degradada', modifier: 'warn' },
  CRITICAL: { symbol: '✕', label: 'Falla Crítica', modifier: 'danger' },
};

const LOG_TABS: ReadonlyArray<{ id: LogPreviewTab; label: string }> = [
  { id: 'api', label: 'API FastAPI' },
  { id: 'worker', label: 'Worker Asíncrono' },
  { id: 'frontend', label: 'Frontend / Navegador' },
];

const globalBadge = computed(() => {
  const estado = diagnosticsStore.resumen?.estado_general;
  if (!estado) {
    return { symbol: '○', label: 'Sin datos', modifier: 'neutral' };
  }
  return GLOBAL_BADGE_MAP[estado];
});

function formatFrontendEventLine(ev: {
  timestamp?: unknown;
  categoria?: unknown;
  ruta?: unknown;
  mensaje?: unknown;
}): string {
  const ts = String(ev.timestamp ?? '');
  const cat = String(ev.categoria ?? 'INFO');
  const ruta = String(ev.ruta ?? '/');
  const msg = String(ev.mensaje ?? '');
  return `${ts} [${cat}] ${ruta}: ${msg}`;
}

const frontendServerEventKeys = computed<Set<string>>(() => {
  const serverEvents = diagnosticsStore.resumen?.eventos_frontend_recientes ?? [];
  return new Set(serverEvents.map((ev) => formatFrontendEventLine(ev)));
});

const uniqueLocalFrontendCount = computed<number>(() => {
  let unique = 0;
  for (const ev of uiDiagnosticBuffer.value) {
    if (!frontendServerEventKeys.value.has(formatFrontendEventLine(ev))) {
      unique += 1;
    }
  }
  return unique;
});

const totalFrontendEvents = computed(() => {
  const serverCount = diagnosticsStore.resumen?.conteo_eventos_frontend ?? 0;
  return serverCount + uniqueLocalFrontendCount.value;
});

const activeLogLines = computed<string[]>(() => {
  if (activeLogTab.value === 'api') {
    return diagnosticsStore.resumen?.logs_api_recientes ?? [];
  }
  if (activeLogTab.value === 'worker') {
    return diagnosticsStore.resumen?.logs_worker_recientes ?? [];
  }
  const localLines = uiDiagnosticBuffer.value.map((ev) => formatFrontendEventLine(ev));
  const serverLines = (diagnosticsStore.resumen?.eventos_frontend_recientes ?? []).map((ev) =>
    formatFrontendEventLine(ev),
  );
  return Array.from(new Set([...localLines, ...serverLines]));
});

function parseBoundedLines(rawValue: unknown): number | null {
  const clean = String(rawValue ?? '').trim();
  if (!/^\d+$/.test(clean)) {
    return null;
  }
  const parsed = Number.parseInt(clean, 10);
  if (parsed < 50 || parsed > 2000) {
    return null;
  }
  return parsed;
}

function validateLinesField(): number | null {
  const parsed = parseBoundedLines(logLinesInput.value);
  if (parsed === null) {
    linesValidationError.value =
      'Indique un número entero entre 50 y 2000 líneas por componente (valor recomendado: 500).';
    return null;
  }
  linesValidationError.value = null;
  return parsed;
}

function handleLinesInput(): void {
  if (linesValidationError.value && parseBoundedLines(logLinesInput.value) !== null) {
    linesValidationError.value = null;
  }
}

async function loadDiagnosticsData(): Promise<void> {
  const parsed = parseBoundedLines(logLinesInput.value) ?? 500;
  try {
    await diagnosticsStore.fetchResumen(parsed);
  } catch {
    // Error preservado en diagnosticsStore.errorMessage sin destruir estado previo
  }
}

const { isRefreshing, triggerRefresh } = useDualRefresh(loadDiagnosticsData);

function handleTabKeydown(event: KeyboardEvent, currentIdx: number): void {
  if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') {
    return;
  }
  event.preventDefault();
  const delta = event.key === 'ArrowRight' ? 1 : -1;
  const nextIdx = (currentIdx + delta + LOG_TABS.length) % LOG_TABS.length;
  activeLogTab.value = LOG_TABS[nextIdx].id;
  const nextBtn = document.getElementById(`tab-log-${LOG_TABS[nextIdx].id}`);
  nextBtn?.focus();
}

async function handleGenerateBundle(): Promise<void> {
  downloadSuccessMessage.value = null;
  downloadErrorMessage.value = null;

  const parsedLines = validateLinesField();
  if (parsedLines === null) {
    linesInputRef.value?.focus();
    return;
  }

  const trimmedNotes = operatorNotes.value.trim();
  if (trimmedNotes) {
    const manualItem = pushDiagnosticEvent({
      categoria: 'MANUAL_NOTE',
      mensaje: trimmedNotes,
      ruta: '/admin/diagnostico',
    });
    await reportDiagnosticEventToBackend(manualItem);
  }

  try {
    const result = await diagnosticsStore.generarPaqueteSoporte(
      {
        formato: bundleFormat.value,
        limite_lineas: parsedLines,
        notas_operador: trimmedNotes || null,
        eventos_frontend: uiDiagnosticBuffer.value.slice(0, parsedLines),
      },
      currentKey.value,
    );
    rotateKey();

    const downloaded = triggerBinaryBlobDownload(
      result.paquete_base64,
      result.filename,
      result.content_type,
    );
    if (!downloaded) {
      downloadErrorMessage.value = 'El paquete generado llegó vacío y no pudo descargarse.';
      return;
    }
    downloadSuccessMessage.value = `Paquete ${result.filename} generado y descargado (${result.secretos_redactados} secreto(s) sanitizado(s)).`;
  } catch {
    downloadErrorMessage.value =
      diagnosticsStore.errorMessage || 'No se pudo generar el paquete de diagnóstico.';
  }
}

function handleClearLocalBuffer(): void {
  clearDiagnosticBuffer();
  downloadSuccessMessage.value = 'Buffer local del navegador limpiado correctamente.';
}

watch([bundleFormat, logLinesInput, operatorNotes], () => {
  rotateKey();
});

onMounted(() => {
  void loadDiagnosticsData();
});
</script>

<template>
  <section class="diag-view" aria-labelledby="diag-heading">
    <header class="diag-view__header">
      <div>
        <h1 id="diag-heading" class="diag-view__title">Diagnóstico del Sistema y Logs</h1>
        <p class="diag-view__subtitle">
          Panel exclusivo para el rol técnico ADMINISTRADOR: monitoreo en vivo de componentes y
          descarga sanitizada de hasta 500+ líneas (INFO+) por componente.
        </p>
      </div>
      <div class="diag-view__header-actions">
        <span
          id="badge-estado-global"
          class="diag-badge"
          :class="`diag-badge--${globalBadge.modifier}`"
        >
          <span aria-hidden="true">{{ globalBadge.symbol }}</span>
          <span>{{ globalBadge.label }}</span>
        </span>
        <button
          id="btn-dual-refresh"
          type="button"
          class="dual-refresh-btn"
          :disabled="isRefreshing || diagnosticsStore.isLoading"
          @click="triggerRefresh"
        >
          <span aria-hidden="true">🔄</span>
          <span>{{ isRefreshing ? 'Actualizando...' : 'Refrescar' }}</span>
        </button>
      </div>
    </header>

    <div
      v-if="diagnosticsStore.errorMessage && !diagnosticsStore.isStale"
      id="diag-error-banner"
      class="diag-alert diag-alert--danger"
      role="alert"
    >
      {{ diagnosticsStore.errorMessage }}
    </div>

    <div
      v-if="downloadErrorMessage"
      id="diag-bundle-error"
      class="diag-alert diag-alert--danger"
      role="alert"
    >
      {{ downloadErrorMessage }}
    </div>

    <div
      v-if="downloadSuccessMessage"
      id="diag-bundle-success"
      class="diag-alert diag-alert--success"
      role="status"
      aria-live="polite"
    >
      {{ downloadSuccessMessage }}
    </div>

    <div class="diag-kpi-grid">
      <article class="diag-kpi-card">
        <span class="diag-kpi-card__label">Líneas API (INFO+)</span>
        <strong id="kpi-api-lines" class="diag-kpi-card__value tabular-num">
          {{ diagnosticsStore.resumen?.conteo_lineas_api ?? 0 }}
        </strong>
      </article>
      <article class="diag-kpi-card">
        <span class="diag-kpi-card__label">Líneas Worker (INFO+)</span>
        <strong id="kpi-worker-lines" class="diag-kpi-card__value tabular-num">
          {{ diagnosticsStore.resumen?.conteo_lineas_worker ?? 0 }}
        </strong>
      </article>
      <article class="diag-kpi-card">
        <span class="diag-kpi-card__label">Eventos Frontend (Local + KeyDB)</span>
        <strong id="kpi-frontend-events" class="diag-kpi-card__value tabular-num">
          {{ totalFrontendEvents }}
        </strong>
      </article>
      <article class="diag-kpi-card">
        <span class="diag-kpi-card__label">Versión / Entorno</span>
        <strong id="kpi-version-env" class="diag-kpi-card__value">
          v{{ diagnosticsStore.resumen?.version ?? '1.2.0' }} ·
          {{ diagnosticsStore.resumen?.entorno ?? '—' }}
        </strong>
      </article>
    </div>

    <div class="diag-card">
      <h2 id="components-table-caption" class="diag-card__title">
        Estado en Vivo de Componentes del Despliegue
      </h2>

      <SkeletonCard
        v-if="diagnosticsStore.isLoading && !diagnosticsStore.resumen"
        :lines="4"
        height="180px"
        label="Consultando sondas de componentes..."
      />

      <EmptyStateCard
        v-else-if="!diagnosticsStore.resumen || diagnosticsStore.resumen.componentes.length === 0"
        id="diag-components-empty"
        title="Sin sondas de componentes disponibles"
        description="Pulse Refrescar para ejecutar las sondas en vivo contra API, Worker, PostgreSQL 17, KeyDB, MinIO y Nginx."
        icon="doc"
      />

      <div
        v-else
        tabindex="0"
        role="region"
        aria-labelledby="components-table-caption"
        class="diag-table-wrapper"
      >
        <table id="table-components-status" class="diag-table">
          <caption class="visually-hidden">
            Estado en vivo de todos los componentes de infraestructura de Condominio App
          </caption>
          <thead>
            <tr>
              <th scope="col">Componente</th>
              <th scope="col">Estado</th>
              <th scope="col" class="diag-table__num">Latencia</th>
              <th scope="col" class="diag-table__num">Líneas / Eventos</th>
              <th scope="col">Detalle Técnico</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="comp in diagnosticsStore.resumen.componentes"
              :key="comp.componente"
              :data-testid="`component-row-${comp.componente}`"
            >
              <th scope="row">{{ comp.nombre }}</th>
              <td>
                <span
                  class="diag-badge"
                  :class="`diag-badge--${COMPONENT_BADGE_MAP[comp.estado].modifier}`"
                >
                  <span aria-hidden="true">{{ COMPONENT_BADGE_MAP[comp.estado].symbol }}</span>
                  <span>{{ COMPONENT_BADGE_MAP[comp.estado].label }}</span>
                </span>
              </td>
              <td class="diag-table__num tabular-num">
                {{ comp.latencia_ms !== null ? `${comp.latencia_ms} ms` : '—' }}
              </td>
              <td class="diag-table__num tabular-num">
                {{ comp.lineas_disponibles !== null ? comp.lineas_disponibles : '—' }}
              </td>
              <td>{{ comp.detalle }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="diag-card">
      <h2 id="bundle-form-heading" class="diag-card__title">
        Paquete de Soporte y Diagnóstico (1-Click)
      </h2>
      <p class="diag-card__desc">
        Empaqueta los logs recientes de API, Worker, navegador (Frontend) y estado de sondas
        PostgreSQL 17, KeyDB, MinIO y Nginx con redacción automática de contraseñas, tokens JWT y
        llaves.
      </p>

      <form
        id="form-support-bundle"
        class="diag-form"
        aria-labelledby="bundle-form-heading"
        novalidate
        @submit.prevent="handleGenerateBundle"
      >
        <fieldset class="diag-fieldset">
          <legend class="diag-legend">Formato del Archivo Comprimido</legend>
          <div class="diag-radio-group">
            <label for="radio-format-zip" class="diag-radio-option">
              <input
                id="radio-format-zip"
                v-model="bundleFormat"
                type="radio"
                name="bundle_format"
                value="zip"
              />
              <span>.zip (Estándar multiplataforma Windows / Linux / macOS)</span>
            </label>
            <label for="radio-format-targz" class="diag-radio-option">
              <input
                id="radio-format-targz"
                v-model="bundleFormat"
                type="radio"
                name="bundle_format"
                value="tar.gz"
              />
              <span>.tar.gz (Tarball comprimido Gzip Linux / Unix)</span>
            </label>
          </div>
        </fieldset>

        <div class="diag-field">
          <label for="input-bundle-lines" class="diag-label">
            Líneas de Log por Componente (INFO+)
          </label>
          <span id="bundle-lines-hint" class="diag-hint">
            Rango permitido: 50 a 2000 líneas por componente (recomendado: 500).
          </span>
          <input
            id="input-bundle-lines"
            ref="linesInputRef"
            v-model="logLinesInput"
            type="number"
            name="limite_lineas"
            inputmode="numeric"
            min="50"
            max="2000"
            step="50"
            class="diag-input"
            :aria-invalid="linesValidationError ? 'true' : undefined"
            :aria-describedby="
              linesValidationError ? 'bundle-lines-hint bundle-lines-error' : 'bundle-lines-hint'
            "
            @blur="validateLinesField"
            @input="handleLinesInput"
          />
          <p
            v-if="linesValidationError"
            id="bundle-lines-error"
            class="diag-field-error"
            role="alert"
          >
            {{ linesValidationError }}
          </p>
        </div>

        <div class="diag-field">
          <label for="textarea-operator-notes" class="diag-label">
            Notas del Administrador / Contexto de la Falla (Opcional)
          </label>
          <span id="operator-notes-hint" class="diag-hint">
            Describa brevemente el síntoma observado. No incluya contraseñas (se redactan
            automáticamente).
          </span>
          <textarea
            id="textarea-operator-notes"
            v-model="operatorNotes"
            name="notas_operador"
            rows="3"
            maxlength="2000"
            class="diag-textarea"
            aria-describedby="operator-notes-hint"
            placeholder="Ej. Demora al emitir recibos mensuales en Torre A..."
          ></textarea>
        </div>

        <div class="diag-form-actions">
          <button
            id="btn-download-support-bundle"
            type="submit"
            class="diag-btn-primary"
            :disabled="diagnosticsStore.isGeneratingBundle"
          >
            {{
              diagnosticsStore.isGeneratingBundle
                ? 'Empaquetando y sanitizando...'
                : `Descargar Paquete de Diagnóstico (.${bundleFormat})`
            }}
          </button>
          <button
            id="btn-clear-local-buffer"
            type="button"
            class="diag-btn-secondary"
            :disabled="uiDiagnosticBuffer.length === 0"
            @click="handleClearLocalBuffer"
          >
            Limpiar Buffer Local ({{ uiDiagnosticBuffer.length }})
          </button>
        </div>
      </form>

      <div
        v-if="diagnosticsStore.lastBundleResult"
        id="diag-bundle-summary"
        class="diag-summary-box"
        data-testid="bundle-summary"
      >
        <p><strong>Archivo descargado:</strong> {{ diagnosticsStore.lastBundleResult.filename }}</p>
        <p class="tabular-num">
          <strong>Tamaño:</strong> {{ diagnosticsStore.lastBundleResult.tamano_bytes }} bytes ·
          <strong>Secretos redactados:</strong>
          {{ diagnosticsStore.lastBundleResult.secretos_redactados }}
        </p>
        <p>
          <strong>Artefactos incluidos:</strong>
          {{ diagnosticsStore.lastBundleResult.archivos_incluidos.join(', ') }}
        </p>
      </div>
    </div>

    <div class="diag-card">
      <div class="diag-preview-header">
        <h2 id="log-preview-heading" class="diag-card__title">
          Vista Previa Sanitizada de Registros
        </h2>
        <div role="tablist" aria-labelledby="log-preview-heading" class="diag-tablist">
          <button
            v-for="(tab, idx) in LOG_TABS"
            :id="`tab-log-${tab.id}`"
            :key="tab.id"
            type="button"
            role="tab"
            class="diag-tab"
            :class="{ 'diag-tab--active': activeLogTab === tab.id }"
            :aria-selected="activeLogTab === tab.id"
            :tabindex="activeLogTab === tab.id ? 0 : -1"
            :aria-controls="`panel-log-${tab.id}`"
            @click="activeLogTab = tab.id"
            @keydown="handleTabKeydown($event, idx)"
          >
            {{ tab.label }}
          </button>
        </div>
      </div>

      <div
        :id="`panel-log-${activeLogTab}`"
        role="tabpanel"
        :aria-labelledby="`tab-log-${activeLogTab}`"
        class="diag-tabpanel"
      >
        <p v-if="activeLogLines.length === 0" id="diag-log-empty" class="diag-empty-log">
          Sin líneas recientes disponibles para este componente todavía.
        </p>
        <pre v-else id="diag-log-output" class="diag-log-pre">{{ activeLogLines.join('\n') }}</pre>
      </div>
    </div>
  </section>
</template>

<style scoped>
.diag-view {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.diag-view__header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 0.75rem;
}

.diag-view__header-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.625rem;
}

.diag-view__title {
  margin: 0;
  font-size: 1.4rem;
  font-weight: 800;
  color: var(--text-primary);
}

.diag-view__subtitle {
  margin: 0.25rem 0 0;
  font-size: 0.875rem;
  color: var(--text-secondary);
  max-inline-size: 68ch;
}

.diag-alert {
  padding: 0.75rem 1rem;
  border-radius: var(--radius-md);
  font-size: 0.875rem;
  font-weight: 600;
}

.diag-alert--danger {
  background-color: var(--status-danger-bg);
  border: 1px solid var(--status-danger-border);
  color: var(--status-danger-text);
}

.diag-alert--success {
  background-color: var(--status-ok-bg);
  border: 1px solid var(--status-ok-border);
  color: var(--status-ok-text);
}

.diag-kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr));
  gap: 0.75rem;
}

.diag-kpi-card {
  background-color: var(--surface-card);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  padding: 0.875rem 1rem;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.diag-kpi-card__label {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--text-secondary);
}

.diag-kpi-card__value {
  font-size: 1.25rem;
  font-weight: 800;
  color: var(--text-primary);
}

.diag-card {
  background-color: var(--surface-card);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  padding: 1.125rem;
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
}

.diag-card__title {
  margin: 0;
  font-size: 1.05rem;
  font-weight: 700;
  color: var(--text-primary);
}

.diag-card__desc {
  margin: 0;
  font-size: 0.875rem;
  color: var(--text-secondary);
}

.diag-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.25rem 0.625rem;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 700;
  white-space: nowrap;
}

.diag-badge--ok {
  background-color: var(--status-ok-bg);
  border: 1px solid var(--status-ok-border);
  color: var(--status-ok-text);
}

.diag-badge--warn {
  background-color: var(--status-warn-bg);
  border: 1px solid var(--status-warn-border);
  color: var(--status-warn-text);
}

.diag-badge--danger {
  background-color: var(--status-danger-bg);
  border: 1px solid var(--status-danger-border);
  color: var(--status-danger-text);
}

.diag-badge--neutral {
  background-color: var(--surface-subtle);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
}

.diag-table-wrapper {
  overflow-x: auto;
  max-inline-size: 100%;
  container-type: inline-size;
  border-radius: var(--radius-sm);
}

.diag-table-wrapper:focus-visible {
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}

.diag-table {
  inline-size: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 0.875rem;
  --label-2: 'Estado';
  --label-3: 'Latencia';
  --label-4: 'Líneas / Eventos';
  --label-5: 'Detalle Técnico';
}

.diag-table thead th {
  position: sticky;
  inset-block-start: 0;
  z-index: 1;
  background-color: var(--surface-subtle);
  color: var(--text-secondary);
  font-weight: 700;
  text-align: start;
  padding: 0.625rem 0.75rem;
  border-bottom: 1px solid var(--border-subtle);
}

.diag-table tbody th,
.diag-table tbody td {
  padding: 0.625rem 0.75rem;
  border-bottom: 1px solid var(--border-subtle);
  color: var(--text-primary);
  vertical-align: middle;
}

.diag-table tbody th {
  text-align: start;
  font-weight: 700;
}

.diag-table__num {
  text-align: end;
}

@container (width < 600px) {
  .diag-table,
  .diag-table thead,
  .diag-table tbody,
  .diag-table tr,
  .diag-table th,
  .diag-table td {
    display: block;
  }

  .diag-table thead {
    display: none;
  }

  .diag-table tbody tr {
    margin-block-end: 0.75rem;
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-sm);
    padding: 0.5rem;
    background-color: var(--surface-canvas);
  }

  .diag-table tbody th,
  .diag-table tbody td {
    border-bottom: none;
    padding: 0.35rem 0.25rem;
    text-align: start;
  }

  .diag-table tbody th {
    border-bottom: 1px solid var(--border-subtle);
    margin-block-end: 0.25rem;
  }

  .diag-table td:nth-child(2)::before {
    content: var(--label-2) ': ';
    font-weight: 700;
    color: var(--text-secondary);
  }

  .diag-table td:nth-child(3)::before {
    content: var(--label-3) ': ';
    font-weight: 700;
    color: var(--text-secondary);
  }

  .diag-table td:nth-child(4)::before {
    content: var(--label-4) ': ';
    font-weight: 700;
    color: var(--text-secondary);
  }

  .diag-table td:nth-child(5)::before {
    content: var(--label-5) ': ';
    font-weight: 700;
    color: var(--text-secondary);
  }
}

.diag-form {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.diag-fieldset {
  margin: 0;
  padding: 0.75rem 1rem;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
}

.diag-legend {
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--text-primary);
  padding: 0 0.25rem;
}

.diag-radio-group {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin-block-start: 0.5rem;
}

.diag-radio-option {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  min-block-size: 2.75rem;
  font-size: 0.9rem;
  color: var(--text-primary);
  cursor: pointer;
}

.diag-radio-option input[type='radio'] {
  accent-color: var(--brand-600);
  inline-size: 1.15rem;
  block-size: 1.15rem;
}

.diag-field {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
}

.diag-label {
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--text-primary);
}

.diag-hint {
  font-size: 0.8rem;
  color: var(--text-secondary);
}

.diag-input,
.diag-textarea {
  font: inherit;
  font-size: max(1rem, 1em);
  padding: 0.65rem 0.75rem;
  min-block-size: 3rem;
  border: 1px solid var(--border-control);
  border-radius: var(--radius-sm);
  background-color: var(--surface-canvas);
  color: var(--text-primary);
  box-sizing: border-box;
}

.diag-input:focus-visible,
.diag-textarea:focus-visible,
.diag-btn-primary:focus-visible,
.diag-btn-secondary:focus-visible,
.diag-tab:focus-visible {
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}

.diag-field-error {
  margin: 0;
  font-size: 0.82rem;
  font-weight: 600;
  color: var(--status-danger-text);
}

.diag-form-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
}

.diag-btn-primary,
.diag-btn-secondary {
  min-block-size: 3rem;
  padding: 0.65rem 1.1rem;
  border-radius: var(--radius-sm);
  font-size: 0.9rem;
  font-weight: 700;
  cursor: pointer;
}

.diag-btn-primary {
  border: 1px solid var(--brand-700);
  background-color: var(--brand-600);
  color: var(--text-on-accent);
}

.diag-btn-primary:disabled,
.diag-btn-secondary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.diag-btn-secondary {
  border: 1px solid var(--border-control);
  background-color: var(--surface-subtle);
  color: var(--text-primary);
}

.diag-summary-box {
  background-color: var(--surface-subtle);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  padding: 0.75rem 1rem;
  font-size: 0.85rem;
  color: var(--text-primary);
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.diag-summary-box p {
  margin: 0;
  overflow-wrap: anywhere;
}

.diag-preview-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 0.75rem;
}

.diag-tablist {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.diag-tab {
  min-block-size: 2.75rem;
  padding: 0.45rem 0.85rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background-color: var(--surface-subtle);
  color: var(--text-secondary);
  font-size: 0.85rem;
  font-weight: 700;
  cursor: pointer;
}

.diag-tab--active {
  border-color: var(--brand-600);
  background-color: var(--brand-600);
  color: var(--text-on-accent);
}

.diag-empty-log {
  margin: 0;
  font-size: 0.875rem;
  color: var(--text-secondary);
}

.diag-log-pre {
  margin: 0;
  padding: 0.875rem 1rem;
  border-radius: var(--radius-sm);
  background-color: var(--surface-code-bg);
  color: var(--surface-code-text);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 0.78rem;
  line-height: 1.5;
  max-block-size: 22rem;
  overflow: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.visually-hidden {
  position: absolute;
  clip-path: inset(50%);
  overflow: hidden;
  inline-size: 1px;
  block-size: 1px;
  margin: -1px;
  padding: 0;
  border: 0;
  white-space: nowrap;
}

@media (pointer: coarse) {
  .diag-input,
  .diag-btn-primary,
  .diag-btn-secondary {
    min-block-size: 3.25rem;
  }
}
</style>
