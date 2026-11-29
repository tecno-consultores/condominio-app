<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Condominio App Contributors -->

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { RouterView, useRoute, useRouter } from 'vue-router';
import { useDiagnosticsCollector } from '../../composables/useDiagnosticsCollector';
import {
  resolveIdleTimeoutMinutes,
  useIdleSessionGuard,
} from '../../composables/useIdleSessionGuard';
import {
  getEventTypeLabel,
  useRealtimeNotifications,
  type RealtimeConnectionState,
  type RealtimeNotificationEvent,
} from '../../composables/useRealtimeNotifications';
import { useAccessAmenitiesStore } from '../../stores/accessAmenitiesStore';
import { useAuthStore } from '../../stores/authStore';
import { useDiagnosticsStore } from '../../stores/diagnosticsStore';
import { useFeatureFlagsStore, type FeatureFlagKey } from '../../stores/featureFlagsStore';
import { useFinanceStore } from '../../stores/financeStore';
import { useGovernanceStore } from '../../stores/governanceStore';
import { useOperationsStore } from '../../stores/operationsStore';
import BottomNavBar from './BottomNavBar.vue';
import ContextualHelpModal from './ContextualHelpModal.vue';
import MobileNavDrawer from './MobileNavDrawer.vue';
import SidebarNav from './SidebarNav.vue';
import StaleDataBanner from './StaleDataBanner.vue';
import ThemeToggleButton from './ThemeToggleButton.vue';

const authStore = useAuthStore();
const diagnosticsStore = useDiagnosticsStore();
const featureFlagsStore = useFeatureFlagsStore();
const financeStore = useFinanceStore();
const operationsStore = useOperationsStore();
const governanceStore = useGovernanceStore();
const accessAmenitiesStore = useAccessAmenitiesStore();
const route = useRoute();
const router = useRouter();

useDiagnosticsCollector();

const isHelpOpen = ref(false);
const isMobileMenuOpen = ref(false);
const isSwitchingUnit = ref(false);
const unitSwitchError = ref<string | null>(null);
const idleDialogRef = ref<HTMLDialogElement | null>(null);

const WS_BADGE_META: Record<RealtimeConnectionState, { glyph: string; label: string }> = {
  connected: { glyph: '●', label: 'En vivo' },
  reconnecting: { glyph: '◐', label: 'Reconectando...' },
  polling: { glyph: '↻', label: 'Modo polling' },
  disconnected: { glyph: '○', label: 'Desconectado' },
};

async function syncFeatureFlagsAndRedirectIfDisabled(): Promise<void> {
  await featureFlagsStore.fetchConfig(true);
  const currentFlag = route.meta?.featureFlag as FeatureFlagKey | undefined;
  if (currentFlag && !featureFlagsStore.isEnabled(currentFlag)) {
    authStore.setRbacNotice(
      'El módulo actual fue deshabilitado por el administrador del condominio.',
    );
    await router.push('/dashboard');
  }
}

function syncDomainStoreForEvent(event: RealtimeNotificationEvent): void {
  const refreshMap: Record<RealtimeNotificationEvent['tipo'], () => Promise<unknown>> = {
    COMUNICADO: () => financeStore.fetchDashboardData(),
    PAGO: () => financeStore.fetchDashboardData(),
    CONSULTA: () =>
      featureFlagsStore.isEnabled('cartas_consulta')
        ? governanceStore.fetchConsultas()
        : Promise.resolve(),
    INCIDENCIA: () =>
      featureFlagsStore.isEnabled('incidencias')
        ? operationsStore.fetchIncidencias()
        : Promise.resolve(),
    PAQUETE: () =>
      featureFlagsStore.isEnabled('paqueteria_garita')
        ? accessAmenitiesStore.fetchPaqueteria()
        : Promise.resolve(),
    PASE_QR: () =>
      featureFlagsStore.isEnabled('pases_visita_qr')
        ? accessAmenitiesStore.fetchMisPases()
        : Promise.resolve(),
    SISTEMA: () => Promise.resolve(),
    CONFIGURACION_ACTUALIZADA: () => syncFeatureFlagsAndRedirectIfDisabled(),
  };
  void refreshMap[event.tipo]().catch(() => undefined);
}

const canConnectRealtime = computed(() => authStore.isActiveUser && !authStore.mustChangePassword);

const {
  connectionState: wsConnectionState,
  latestEvent: latestWsEvent,
  connect: connectWs,
  disconnect: disconnectWs,
  dismissLatest: dismissWsEvent,
} = useRealtimeNotifications({
  enabled: () => canConnectRealtime.value,
  onEvent: syncDomainStoreForEvent,
});

watch(
  canConnectRealtime,
  (canConnect) => {
    if (canConnect) {
      connectWs();
    } else {
      dismissWsEvent();
      disconnectWs();
    }
  },
  { immediate: true },
);

const wsBadgeMeta = computed(() => WS_BADGE_META[wsConnectionState.value]);

const activeUnitIdentificador = computed<string>(() => {
  if (authStore.activeUnitSummary?.identificador) {
    return authStore.activeUnitSummary.identificador;
  }
  const unitId = authStore.activeUnitId;
  if (unitId === null) {
    return 'Sin unidad';
  }
  const match = operationsStore.data.unidades.find((u) => u.id === unitId);
  return match?.identificador ?? `Unidad #${unitId}`;
});

const anyStoreStale = computed(
  () =>
    authStore.isStale ||
    diagnosticsStore.isStale ||
    featureFlagsStore.isStale ||
    financeStore.isStale ||
    operationsStore.isStale ||
    governanceStore.isStale ||
    accessAmenitiesStore.isStale,
);

const staleBannerMessage = computed(
  () =>
    (authStore.isStale ? authStore.errorMessage : null) ??
    (diagnosticsStore.isStale ? diagnosticsStore.errorMessage : null) ??
    (featureFlagsStore.isStale ? featureFlagsStore.errorMessage : null) ??
    (financeStore.isStale ? financeStore.errorMessage : null) ??
    (operationsStore.isStale ? operationsStore.errorMessage : null) ??
    (governanceStore.isStale ? governanceStore.error : null) ??
    (accessAmenitiesStore.isStale ? accessAmenitiesStore.error : null) ??
    authStore.errorMessage,
);

const idleTimeoutMinutes = computed<number>(() =>
  resolveIdleTimeoutMinutes(
    authStore.userRole,
    featureFlagsStore.timeoutInactividadAdminMin,
    featureFlagsStore.timeoutInactividadResidenteMin,
  ),
);

function resetShellTransientState(): void {
  isMobileMenuOpen.value = false;
  dismissWsEvent();
  disconnectWs();
}

async function handleIdleTimeout(): Promise<void> {
  resetShellTransientState();
  if (authStore.isAuthenticated) {
    await authStore.logout();
  }
  if (route.path !== '/login') {
    await router.push({ path: '/login', query: { reason: 'idle_timeout' } });
  }
}

async function handleRemoteManualLogout(): Promise<void> {
  resetShellTransientState();
  if (authStore.isAuthenticated) {
    authStore.clearSession();
  }
  if (route.path !== '/login') {
    await router.push('/login');
  }
}

const {
  showWarning: isIdleWarningOpen,
  remainingSeconds: idleRemainingSeconds,
  isExtending: isIdleExtending,
  extendSession: handleExtendSession,
  notifyLogoutAcrossTabs,
} = useIdleSessionGuard({
  enabled: () => authStore.isActiveUser,
  timeoutMinutes: () => idleTimeoutMinutes.value,
  onKeepalive: () => authStore.keepaliveSession(),
  onTimeout: handleIdleTimeout,
  onRemoteLogout: handleRemoteManualLogout,
});

watch(isIdleWarningOpen, (open) => {
  const dlg = idleDialogRef.value;
  if (!dlg) {
    return;
  }
  if (open) {
    if (!dlg.open && typeof dlg.showModal === 'function') {
      dlg.showModal();
    }
  } else if (dlg.open && typeof dlg.close === 'function') {
    dlg.close();
  }
});

async function handleNavigate(to: string): Promise<void> {
  authStore.setRbacNotice(null);
  await router.push(to);
}

async function handleLogout(): Promise<void> {
  notifyLogoutAcrossTabs();
  resetShellTransientState();
  await authStore.logout();
  await router.push('/login');
}

async function handleChangeUnit(unidadId: number): Promise<void> {
  unitSwitchError.value = null;
  isSwitchingUnit.value = true;
  try {
    await authStore.switchActiveUnit(unidadId);
    const refreshTasks: Promise<unknown>[] = [financeStore.fetchDashboardData()];
    if (featureFlagsStore.isEnabled('pases_visita_qr')) {
      refreshTasks.push(accessAmenitiesStore.fetchMisPases());
    }
    if (featureFlagsStore.isEnabled('cartas_consulta')) {
      refreshTasks.push(governanceStore.fetchConsultas());
    }
    await Promise.allSettled(refreshTasks);
  } catch {
    unitSwitchError.value =
      authStore.errorMessage || 'No se pudo cambiar la unidad activa en este momento.';
  } finally {
    isSwitchingUnit.value = false;
  }
}
</script>

<template>
  <div id="app-shell" class="app-shell">
    <SidebarNav
      :user-name="authStore.data?.nombre || 'Residente'"
      :role="authStore.userRole"
      :current-path="route.path"
      :occupied-units="authStore.occupiedUnits"
      :active-unit-id="authStore.activeUnitId"
      :switching-unit="isSwitchingUnit"
      @navigate="handleNavigate"
      @logout="handleLogout"
      @change-unit="handleChangeUnit"
    />

    <main id="app-main-content" class="app-main">
      <div class="app-main__body">
        <header class="app-main__top-bar">
          <button
            id="btn-mobile-menu"
            type="button"
            class="mobile-top-trigger"
            aria-label="Abrir menú completo"
            :aria-expanded="isMobileMenuOpen ? 'true' : 'false'"
            aria-controls="mobile-nav-drawer"
            @click="isMobileMenuOpen = true"
          >
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              aria-hidden="true"
            >
              <path d="M4 6h16M4 12h16M4 18h16" />
            </svg>
            <span>Menú</span>
          </button>

          <div id="active-unit-badge" class="active-unit-badge" aria-live="polite">
            <span class="active-unit-badge__label">Unidad:</span>
            <strong class="active-unit-badge__value">{{ activeUnitIdentificador }}</strong>
          </div>

          <span
            id="ws-connection-badge"
            class="ws-connection-badge"
            :class="`ws-connection-badge--${wsConnectionState}`"
            :data-state="wsConnectionState"
            aria-live="polite"
          >
            <span aria-hidden="true">{{ wsBadgeMeta.glyph }}</span>
            <span>{{ wsBadgeMeta.label }}</span>
          </span>

          <div class="app-main__top-spacer"></div>

          <ThemeToggleButton button-id="btn-theme-toggle" />
          <button
            id="btn-contextual-help"
            type="button"
            class="contextual-help-trigger"
            aria-label="Abrir ayuda de esta pantalla"
            @click="isHelpOpen = true"
          >
            <span class="contextual-help-trigger__icon" aria-hidden="true">?</span>
            <span class="contextual-help-trigger__label">Ayuda</span>
          </button>
          <button
            id="btn-mobile-logout"
            type="button"
            class="mobile-logout-trigger"
            aria-label="Salir y cerrar sesión"
            @click="handleLogout"
          >
            Salir
          </button>
        </header>

        <div
          v-if="authStore.rbacNotice"
          id="rbac-notice-banner"
          class="rbac-notice-banner"
          role="status"
          aria-live="polite"
        >
          <span class="rbac-notice-banner__text">{{ authStore.rbacNotice }}</span>
          <button
            id="btn-dismiss-rbac-notice"
            type="button"
            class="rbac-notice-banner__close"
            aria-label="Entendido, cerrar aviso de permisos"
            @click="authStore.setRbacNotice(null)"
          >
            Entendido
          </button>
        </div>

        <div
          v-if="unitSwitchError"
          id="active-unit-error-banner"
          class="active-unit-error-banner"
          role="alert"
        >
          {{ unitSwitchError }}
        </div>

        <div
          v-if="latestWsEvent"
          id="realtime-toast-banner"
          data-testid="ws-notification-toast"
          class="ws-notification-toast"
          role="status"
          aria-live="polite"
        >
          <div class="ws-notification-toast__content">
            <span class="ws-notification-toast__badge">
              {{ getEventTypeLabel(latestWsEvent.tipo) }}
            </span>
            <strong class="ws-notification-toast__title">{{ latestWsEvent.titulo }}</strong>
            <span v-if="latestWsEvent.detalle" class="ws-notification-toast__detail">
              {{ latestWsEvent.detalle }}
            </span>
          </div>
          <button
            id="btn-dismiss-realtime-toast"
            data-testid="btn-dismiss-ws-toast"
            type="button"
            class="ws-notification-toast__close"
            aria-label="Cerrar notificación en vivo"
            @click="dismissWsEvent"
          >
            Cerrar
          </button>
        </div>

        <StaleDataBanner :is-stale="anyStoreStale" :message="staleBannerMessage" />
        <slot>
          <RouterView />
        </slot>
      </div>
    </main>

    <BottomNavBar
      :role="authStore.userRole"
      :current-path="route.path"
      @navigate="handleNavigate"
    />

    <MobileNavDrawer
      :open="isMobileMenuOpen"
      :user-name="authStore.data?.nombre || 'Residente'"
      :role="authStore.userRole"
      :current-path="route.path"
      :occupied-units="authStore.occupiedUnits"
      :active-unit-id="authStore.activeUnitId"
      :switching-unit="isSwitchingUnit"
      @close="isMobileMenuOpen = false"
      @navigate="handleNavigate"
      @logout="handleLogout"
      @change-unit="handleChangeUnit"
    />

    <ContextualHelpModal
      :open="isHelpOpen"
      :path="route.path"
      :role="authStore.userRole"
      @close="isHelpOpen = false"
    />

    <dialog
      id="dialog-idle-session-warning"
      ref="idleDialogRef"
      class="idle-dialog"
      closedby="none"
      aria-labelledby="idle-dialog-title"
      aria-describedby="idle-dialog-desc"
      @cancel.prevent
    >
      <div class="idle-dialog__card">
        <h2 id="idle-dialog-title" class="idle-dialog__title">
          Su sesión está por expirar por inactividad
        </h2>
        <p id="idle-dialog-desc" class="idle-dialog__desc">
          Por su seguridad, cerraremos la sesión automáticamente en
          <strong id="idle-countdown-seconds" class="tabular-num" aria-live="polite"
            >{{ idleRemainingSeconds }}s</strong
          >.
        </p>
        <div class="idle-dialog__actions">
          <button
            id="btn-idle-keepalive"
            type="button"
            class="idle-dialog__btn idle-dialog__btn--primary"
            autofocus
            :disabled="isIdleExtending"
            @click="handleExtendSession"
          >
            {{ isIdleExtending ? 'Renovando...' : 'Continuar sesión' }}
          </button>
          <button
            id="btn-idle-logout"
            type="button"
            class="idle-dialog__btn idle-dialog__btn--secondary"
            @click="handleLogout"
          >
            Cerrar sesión ahora
          </button>
        </div>
      </div>
    </dialog>
  </div>
</template>

<style scoped>
.app-shell {
  flex: 1 0 auto;
  display: flex;
  min-height: 0;
  background-color: var(--surface-canvas);
  color: var(--text-primary);
}

.app-main {
  flex: 1;
  min-inline-size: 0;
  display: flex;
  flex-direction: column;
  min-height: 0;
  container-type: inline-size;
  container-name: main-canvas;
  padding: clamp(0.75rem, 2vw, 1.5rem) clamp(1rem, 3vw, 2.5rem) 4rem;
}

.app-main__body {
  flex: 1;
  width: 100%;
  max-inline-size: 76rem;
  margin-inline: auto;
}

.app-main__top-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
}

.app-main__top-spacer {
  flex: 1;
}

.active-unit-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  min-block-size: 2.25rem;
  padding: 0.25rem 0.75rem;
  border-radius: var(--radius-pill);
  background-color: var(--brand-tint);
  border: 1px solid var(--border-subtle);
  color: var(--brand-accent);
  font-size: 0.8125rem;
}

.active-unit-badge__label {
  font-weight: 600;
}

.active-unit-badge__value {
  font-weight: 800;
}

.ws-connection-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  min-block-size: 2.25rem;
  padding: 0.25rem 0.75rem;
  border-radius: var(--radius-pill);
  font-size: 0.75rem;
  font-weight: 700;
  border: 1px solid var(--border-subtle);
}

.ws-connection-badge--connected {
  background-color: var(--status-ok-bg);
  border-color: var(--status-ok-border);
  color: var(--status-ok-text);
}

.ws-connection-badge--reconnecting,
.ws-connection-badge--polling {
  background-color: var(--status-warn-bg);
  border-color: var(--status-warn-border);
  color: var(--status-warn-text);
}

.ws-connection-badge--disconnected {
  background-color: var(--surface-subtle);
  border-color: var(--border-control);
  color: var(--text-secondary);
}

.ws-notification-toast {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.75rem;
  padding: 0.75rem 0.875rem;
  border-radius: var(--radius-sm);
  background-color: var(--status-info-bg);
  border: 1px solid var(--status-info-border);
  color: var(--status-info-text);
  font-size: 0.875rem;
}

.ws-notification-toast__content {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  min-inline-size: 0;
  flex: 1;
}

.ws-notification-toast__badge {
  display: inline-flex;
  align-items: center;
  padding: 0.125rem 0.5rem;
  border-radius: var(--radius-pill);
  background-color: var(--surface-card);
  border: 1px solid var(--status-info-border);
  color: var(--status-info-text);
  font-size: 0.75rem;
  font-weight: 700;
}

.ws-notification-toast__title {
  font-weight: 700;
}

.ws-notification-toast__detail {
  color: var(--text-primary);
}

.ws-notification-toast__close {
  padding: 0.375rem 0.75rem;
  min-block-size: 2.75rem;
  min-inline-size: 2.75rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--status-info-border);
  background-color: var(--surface-card);
  color: var(--status-info-text);
  font-size: 0.8125rem;
  font-weight: 700;
  cursor: pointer;
}

.active-unit-error-banner {
  margin-bottom: 0.75rem;
  padding: 0.625rem 0.875rem;
  border-radius: var(--radius-sm);
  background-color: var(--status-danger-bg);
  border: 1px solid var(--status-danger-border);
  color: var(--status-danger-text);
  font-size: 0.875rem;
  font-weight: 600;
}

.mobile-top-trigger,
.mobile-logout-trigger {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.375rem;
  min-block-size: 2.75rem;
  min-inline-size: 2.75rem;
  padding: 0.375rem 0.75rem;
  border-radius: var(--radius-sm);
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}

.mobile-top-trigger {
  border: 1px solid var(--border-control);
  background-color: var(--surface-card);
  color: var(--text-primary);
  box-shadow: var(--shadow-card);
}

.mobile-logout-trigger {
  border: 1px solid var(--status-danger-border);
  background-color: var(--status-danger-bg);
  color: var(--status-danger-text);
}

.contextual-help-trigger {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
  min-block-size: 2.75rem;
  padding: 0.375rem 0.75rem;
  border-radius: var(--radius-pill);
  background-color: var(--surface-card);
  border: 1px solid var(--border-control);
  color: var(--brand-accent);
  font-size: 0.8125rem;
  font-weight: 600;
  cursor: pointer;
  box-shadow: var(--shadow-card);
  transition:
    border-color 0.15s ease-in-out,
    box-shadow 0.15s ease-in-out;
}

.contextual-help-trigger:hover {
  background-color: var(--brand-tint);
  border-color: var(--brand-accent);
}

.contextual-help-trigger:focus-visible {
  outline: 2px solid var(--brand-accent);
  outline-offset: 2px;
}

.rbac-notice-banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.75rem;
  padding: 0.625rem 0.875rem;
  border-radius: var(--radius-sm);
  background-color: var(--status-warn-bg);
  border: 1px solid var(--status-warn-border);
  color: var(--status-warn-text);
  font-size: 0.875rem;
  font-weight: 600;
}

.rbac-notice-banner__close {
  padding: 0.375rem 0.75rem;
  min-block-size: 2.75rem;
  min-inline-size: 2.75rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--status-warn-border);
  background-color: var(--surface-card);
  color: var(--status-warn-text);
  font-size: 0.8125rem;
  font-weight: 700;
  cursor: pointer;
}

.contextual-help-trigger__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  inline-size: 1.25rem;
  block-size: 1.25rem;
  border-radius: 50%;
  background-color: var(--brand-tint);
  color: var(--brand-accent);
  font-size: 0.75rem;
  font-weight: 800;
}

.idle-dialog {
  padding: 0;
  border: none;
  background: transparent;
  max-inline-size: min(28rem, calc(100vw - 2rem));
  inline-size: 100%;
  margin: auto;
}

.idle-dialog:modal {
  overscroll-behavior: contain;
}

.idle-dialog::backdrop {
  background-color: oklch(15% 0.02 255 / 0.65);
  overflow: hidden;
  overscroll-behavior: contain;
}

.idle-dialog[open] {
  display: block;
}

.idle-dialog__card {
  background-color: var(--surface-card);
  border: 1px solid var(--border-subtle);
  border-block-start: 4px solid var(--status-warn-border);
  border-radius: var(--radius-lg);
  padding: 1.5rem;
  display: flex;
  flex-direction: column;
  gap: 0.9rem;
  color: var(--text-primary);
}

.idle-dialog__title {
  margin: 0;
  font-size: 1.1rem;
  font-weight: 800;
}

.idle-dialog__desc {
  margin: 0;
  font-size: 0.925rem;
  color: var(--text-secondary);
}

.idle-dialog__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  justify-content: flex-end;
}

.idle-dialog__btn {
  min-block-size: 2.75rem;
  padding: 0.55rem 1rem;
  border-radius: var(--radius-sm);
  font-size: 0.875rem;
  font-weight: 700;
  cursor: pointer;
}

.idle-dialog__btn--primary {
  border: none;
  background-color: var(--brand-600);
  color: var(--text-on-accent);
}

.idle-dialog__btn--secondary {
  border: 1px solid var(--border-control);
  background-color: var(--surface-subtle);
  color: var(--text-primary);
}

@media (min-width: 768px) {
  .app-main {
    padding: clamp(1rem, 2vw, 2rem) clamp(1.5rem, 3vw, 3rem) 6rem;
  }

  .mobile-top-trigger,
  .mobile-logout-trigger {
    display: none;
  }
}
</style>
