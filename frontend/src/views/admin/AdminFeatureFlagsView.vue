<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores) -->

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { useDualRefresh } from '../../composables/useDualRefresh';
import { useIdempotency } from '../../composables/useIdempotency';
import {
  DEFAULT_FEATURE_FLAGS,
  FEATURE_FLAG_CATALOG,
  useFeatureFlagsStore,
  type FeatureFlagsMap,
} from '../../stores/featureFlagsStore';

const featureFlagsStore = useFeatureFlagsStore();
const { currentKey, rotateKey } = useIdempotency();

const draftFlags = ref<FeatureFlagsMap>({ ...DEFAULT_FEATURE_FLAGS });
const timeoutAdminRaw = ref<string>('15');
const timeoutResidenteRaw = ref<string>('30');
const exigir2faPrivilegiados = ref<boolean>(false);
const validationError = ref<string | null>(null);
const successBanner = ref<string | null>(null);

function syncDraftFromStore(): void {
  draftFlags.value = { ...featureFlagsStore.funciones };
  timeoutAdminRaw.value = String(featureFlagsStore.timeoutInactividadAdminMin);
  timeoutResidenteRaw.value = String(featureFlagsStore.timeoutInactividadResidenteMin);
  exigir2faPrivilegiados.value = featureFlagsStore.exigir2faPrivilegiados;
}

const activeDraftCount = computed<number>(
  () => Object.values(draftFlags.value).filter((enabled) => enabled).length,
);

const { isRefreshing, triggerRefresh } = useDualRefresh(async () => {
  await featureFlagsStore.fetchConfig(true);
  syncDraftFromStore();
}, 60_000);

watch(
  () => featureFlagsStore.lastUpdatedAt,
  () => {
    syncDraftFromStore();
  },
);

onMounted(async () => {
  await featureFlagsStore.fetchConfig(true);
  syncDraftFromStore();
});

function parseTimeoutMinutes(rawValue: unknown): number | null {
  const cleaned = String(rawValue ?? '').trim();
  if (!/^\d+$/.test(cleaned)) {
    return null;
  }
  const parsed = Number.parseInt(cleaned, 10);
  if (!Number.isInteger(parsed) || parsed < 5 || parsed > 120) {
    return null;
  }
  return parsed;
}

async function handleSaveConfig(): Promise<void> {
  validationError.value = null;
  successBanner.value = null;

  const adminMin = parseTimeoutMinutes(timeoutAdminRaw.value);
  const residenteMin = parseTimeoutMinutes(timeoutResidenteRaw.value);

  if (adminMin === null || residenteMin === null) {
    validationError.value =
      'Los tiempos de inactividad deben ser números enteros entre 5 y 120 minutos.';
    return;
  }

  try {
    await featureFlagsStore.updateConfig(
      {
        funciones: { ...draftFlags.value },
        timeout_inactividad_admin_min: adminMin,
        timeout_inactividad_residente_min: residenteMin,
        exigir_2fa_privilegiados: exigir2faPrivilegiados.value,
      },
      currentKey.value,
    );
    rotateKey();
    syncDraftFromStore();
    successBanner.value =
      'Configuración guardada y sincronizada en vivo con todos los usuarios conectados.';
  } catch {
    // Error preservado en featureFlagsStore.errorMessage
  }
}
</script>

<template>
  <section id="admin-feature-flags-view" class="flags-view" aria-labelledby="flags-heading">
    <header class="flags-view__header">
      <div>
        <h1 id="flags-heading" class="flags-view__title">Módulos Opcionales y Seguridad</h1>
        <p class="flags-view__subtitle">
          Active o desactive los 9 módulos opcionales del condominio. Al apagar un módulo se oculta
          su interfaz y se bloquea su API (HTTP 403) conservando intactos todos los datos históricos
          en base de datos.
        </p>
      </div>
      <button
        id="btn-refresh-feature-flags"
        type="button"
        class="flags-btn flags-btn--secondary"
        :disabled="isRefreshing || featureFlagsStore.isLoading"
        @click="triggerRefresh"
      >
        {{ isRefreshing ? 'Actualizando...' : 'Refrescar' }}
      </button>
    </header>

    <div
      v-if="validationError || featureFlagsStore.errorMessage"
      id="flags-error-banner"
      class="flags-alert flags-alert--danger"
      role="alert"
    >
      {{ validationError || featureFlagsStore.errorMessage }}
    </div>

    <div
      v-if="successBanner"
      id="flags-success-banner"
      class="flags-alert flags-alert--success"
      role="status"
      aria-live="polite"
    >
      {{ successBanner }}
    </div>

    <form id="form-feature-flags" class="flags-form" @submit.prevent="handleSaveConfig">
      <fieldset class="flags-card">
        <legend class="flags-card__legend">
          Módulos Conmutables ({{ activeDraftCount }} / {{ FEATURE_FLAG_CATALOG.length }} activos)
        </legend>

        <div class="flags-grid">
          <label
            v-for="item in FEATURE_FLAG_CATALOG"
            :key="item.key"
            :for="`flag-${item.key}`"
            class="flag-row"
            :class="{ 'flag-row--off': !draftFlags[item.key] }"
          >
            <span class="flag-row__info">
              <strong class="flag-row__title">{{ item.label }}</strong>
              <span class="flag-row__desc">{{ item.description }}</span>
            </span>
            <span class="flag-row__control">
              <input
                :id="`flag-${item.key}`"
                v-model="draftFlags[item.key]"
                type="checkbox"
                role="switch"
                class="flag-row__checkbox"
                :aria-checked="draftFlags[item.key] ? 'true' : 'false'"
              />
              <span class="flag-row__state">
                {{ draftFlags[item.key] ? 'Activo' : 'Deshabilitado' }}
              </span>
            </span>
          </label>
        </div>
      </fieldset>

      <fieldset class="flags-card">
        <legend class="flags-card__legend">Políticas de Sesión y Autenticación 2FA</legend>

        <div class="policy-grid">
          <div class="policy-field">
            <label for="timeout-admin-min" class="policy-field__label">
              Timeout inactividad Administrador / Junta (minutos)
            </label>
            <input
              id="timeout-admin-min"
              v-model="timeoutAdminRaw"
              type="number"
              min="5"
              max="120"
              step="1"
              class="policy-field__input"
              required
            />
            <span class="policy-field__hint">Rango permitido: 5 a 120 minutos (defecto: 15).</span>
          </div>

          <div class="policy-field">
            <label for="timeout-residente-min" class="policy-field__label">
              Timeout inactividad Residentes / Conserje (minutos)
            </label>
            <input
              id="timeout-residente-min"
              v-model="timeoutResidenteRaw"
              type="number"
              min="5"
              max="120"
              step="1"
              class="policy-field__input"
              required
            />
            <span class="policy-field__hint">Rango permitido: 5 a 120 minutos (defecto: 30).</span>
          </div>
        </div>

        <label for="flag-exigir-2fa-priv" class="policy-toggle">
          <input
            id="flag-exigir-2fa-priv"
            v-model="exigir2faPrivilegiados"
            type="checkbox"
            role="switch"
            class="flag-row__checkbox"
            :aria-checked="exigir2faPrivilegiados ? 'true' : 'false'"
          />
          <span class="policy-toggle__text">
            <strong>Exigir 2FA TOTP obligatorio a roles privilegiados</strong>
            <span>
              Cuando está activo, los usuarios con rol ADMINISTRADOR o miembros de la Junta deberán
              enrolar un autenticador TOTP antes de operar.
            </span>
          </span>
        </label>
      </fieldset>

      <div class="flags-actions">
        <button
          id="btn-save-feature-flags"
          type="submit"
          class="flags-btn flags-btn--primary"
          :disabled="featureFlagsStore.isSaving"
        >
          {{ featureFlagsStore.isSaving ? 'Guardando...' : 'Guardar Configuración' }}
        </button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.flags-view {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
  container-type: inline-size;
}

.flags-view__header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 1rem;
}

.flags-view__title {
  margin: 0;
  font-size: clamp(1.35rem, 2.5vw, 1.75rem);
  color: var(--text-primary);
}

.flags-view__subtitle {
  margin: 0.35rem 0 0;
  max-inline-size: 62ch;
  color: var(--text-secondary);
  font-size: 0.925rem;
}

.flags-alert {
  padding: 0.75rem 1rem;
  border-radius: var(--radius-sm);
  font-size: 0.9rem;
  font-weight: 600;
}

.flags-alert--danger {
  background-color: var(--status-danger-bg);
  border: 1px solid var(--status-danger-border);
  color: var(--status-danger-text);
}

.flags-alert--success {
  background-color: var(--status-ok-bg);
  border: 1px solid var(--status-ok-border);
  color: var(--status-ok-text);
}

.flags-form {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.flags-card {
  margin: 0;
  padding: 1.25rem;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background-color: var(--surface-card);
  box-shadow: var(--shadow-card);
}

.flags-card__legend {
  padding-inline: 0.5rem;
  font-weight: 700;
  font-size: 1rem;
  color: var(--text-primary);
}

.flags-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(18rem, 1fr));
  gap: 0.75rem;
  margin-top: 0.5rem;
}

.flag-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  min-block-size: 4.5rem;
  padding: 0.875rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background-color: var(--surface-subtle);
  cursor: pointer;
}

.flag-row--off {
  border-color: var(--status-warn-border);
  background-color: var(--status-warn-bg);
}

.flag-row__info {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
}

.flag-row__title {
  font-size: 0.9375rem;
  color: var(--text-primary);
}

.flag-row__desc {
  font-size: 0.8125rem;
  color: var(--text-secondary);
}

.flag-row__control {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  gap: 0.25rem;
  flex-shrink: 0;
}

.flag-row__checkbox {
  inline-size: 1.5rem;
  block-size: 1.5rem;
  accent-color: var(--brand-accent);
  cursor: pointer;
}

.flag-row__state {
  font-size: 0.72rem;
  font-weight: 700;
  color: var(--text-secondary);
}

.policy-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(16rem, 1fr));
  gap: 1rem;
  margin-top: 0.5rem;
}

.policy-field {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}

.policy-field__label {
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--text-primary);
}

.policy-field__input {
  min-block-size: 2.75rem;
  padding: 0.5rem 0.75rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  background-color: var(--surface-canvas);
  color: var(--text-primary);
  font-size: 0.95rem;
}

.policy-field__hint {
  font-size: 0.78rem;
  color: var(--text-secondary);
}

.policy-toggle {
  display: flex;
  align-items: flex-start;
  gap: 0.75rem;
  margin-top: 1rem;
  padding: 0.875rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background-color: var(--surface-subtle);
  cursor: pointer;
}

.policy-toggle__text {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
  font-size: 0.875rem;
  color: var(--text-secondary);
}

.policy-toggle__text strong {
  color: var(--text-primary);
}

.flags-actions {
  display: flex;
  justify-content: flex-end;
}

.flags-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-block-size: 2.75rem;
  min-inline-size: 2.75rem;
  padding: 0.625rem 1.25rem;
  border-radius: var(--radius-sm);
  font-weight: 700;
  font-size: 0.9rem;
  cursor: pointer;
}

.flags-btn--primary {
  border: 1px solid var(--brand-600);
  background-color: var(--brand-600);
  color: var(--text-on-accent);
}

.flags-btn--secondary {
  border: 1px solid var(--border-control);
  background-color: var(--surface-card);
  color: var(--text-primary);
}

.flags-btn:disabled {
  opacity: 0.65;
  cursor: not-allowed;
}

@container (width < 520px) {
  .flags-grid,
  .policy-grid {
    grid-template-columns: 1fr;
  }

  .flags-actions .flags-btn {
    width: 100%;
  }
}
</style>
