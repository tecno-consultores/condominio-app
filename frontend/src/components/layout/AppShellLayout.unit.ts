// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import AppShellLayout from './AppShellLayout.vue';
import { useAuthStore } from '../../stores/authStore';
import { useAccessAmenitiesStore } from '../../stores/accessAmenitiesStore';
import { DEFAULT_FEATURE_FLAGS, useFeatureFlagsStore } from '../../stores/featureFlagsStore';
import { useFinanceStore } from '../../stores/financeStore';
import { useGovernanceStore } from '../../stores/governanceStore';
import { useOperationsStore } from '../../stores/operationsStore';
import * as apiClient from '../../services/apiClient';
import { IDLE_STORAGE_SYNC_KEY } from '../../composables/useIdleSessionGuard';

const pushMock = vi.fn();

vi.mock('vue-router', () => ({
  RouterView: { template: '<div id="default-router-view-stub">Router Child</div>' },
  useRoute: () => ({ path: '/dashboard' }),
  useRouter: () => ({ push: pushMock }),
}));

describe('AppShellLayout.vue (Anti-JSDOM Geometry & Navigation)', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    pushMock.mockReset();
    HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) {
      this.setAttribute('open', '');
    });
    HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
      this.removeAttribute('open');
    });
  });

  it('renderiza SidebarNav, main in-flow con AppFooter, BottomNavBar, cajón móvil y botón de cierre móvil', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 3,
      nombre: 'Elena Torres',
      cedula: 'V-11223344',
      correo: 'elena@test.com',
      telefono: '04141112233',
      es_activo: true,
      rol: 'PROPIETARIO',
    });

    const wrapper = mount(AppShellLayout, {
      slots: {
        default: '<div id="slot-content">Contenido Principal</div>',
      },
    });

    expect(wrapper.find('#app-main-content').exists()).toBe(true);
    expect(wrapper.find('.app-main__body').exists()).toBe(true);
    expect(wrapper.find('#slot-content').text()).toBe('Contenido Principal');
    expect(wrapper.find('#mobile-bottom-nav').exists()).toBe(true);
    expect(wrapper.find('#desktop-sidebar').exists()).toBe(true);
    expect(wrapper.find('#btn-mobile-menu').exists()).toBe(true);
    expect(wrapper.find('#btn-mobile-logout').exists()).toBe(true);

    // Botón de menú móvil abre cajón completo y navega
    expect(wrapper.find('#mobile-nav-drawer').exists()).toBe(false);
    await wrapper.find('#btn-mobile-menu').trigger('click');
    await flushPromises();
    expect(wrapper.find('#mobile-nav-drawer').exists()).toBe(true);
    await wrapper.find('#drawer-side-consultas').trigger('click');
    expect(pushMock).toHaveBeenCalledWith('/consultas');
    await flushPromises();
    expect(wrapper.find('#mobile-nav-drawer').exists()).toBe(false);

    // Botón de tema y ayuda contextual universal
    expect(wrapper.find('#btn-theme-toggle').exists()).toBe(true);
    const btnHelp = wrapper.find('#btn-contextual-help');
    expect(btnHelp.exists()).toBe(true);
    expect(wrapper.find('#dialog-contextual-help').exists()).toBe(false);

    await btnHelp.trigger('click');
    expect(wrapper.find('#dialog-contextual-help').exists()).toBe(true);
    expect(wrapper.find('#help-screen-title').text()).toContain('Tu Hogar Hoy');

    await wrapper.find('#btn-close-help').trigger('click');
    expect(wrapper.find('#dialog-contextual-help').exists()).toBe(false);

    // Navegación
    await wrapper.find('#nav-pagar').trigger('click');
    expect(pushMock).toHaveBeenCalledWith('/finanzas/reportar-pago');

    // Logout móvil directo
    vi.spyOn(apiClient, 'apiRequest').mockResolvedValue({ message: 'ok' });
    await wrapper.find('#btn-mobile-logout').trigger('click');
    await flushPromises();
    expect(authStore.isAuthenticated).toBe(false);
    expect(pushMock).toHaveBeenCalledWith('/login');

    // Render con fallback <RouterView /> cuando no se pasa slot explícito
    const wrapperRouter = mount(AppShellLayout);
    expect(wrapperRouter.find('#default-router-view-stub').text()).toBe('Router Child');

    // Logout lateral
    authStore.setProfileForTesting({
      id: 3,
      nombre: 'Elena Torres',
      cedula: 'V-11223344',
      correo: 'elena@test.com',
      telefono: '04141112233',
      es_activo: true,
      rol: 'PROPIETARIO',
    });
    await wrapperRouter.find('#btn-sidebar-logout').trigger('click');
    await flushPromises();
    expect(authStore.isAuthenticated).toBe(false);
  });

  it('refleja isStale de stores de dominio en StaleDataBanner y permite descartar rbacNotice (Hito 17.2)', async () => {
    const authStore = useAuthStore();
    const financeStore = useFinanceStore();
    const governanceStore = useGovernanceStore();

    authStore.setRbacNotice('No posee permisos para acceder a la sección solicitada.');
    financeStore.isStale = true;
    financeStore.errorMessage = 'Finanzas en caché local.';

    const wrapper = mount(AppShellLayout, {
      slots: { default: '<div>Ok</div>' },
    });

    expect(wrapper.find('#rbac-notice-banner').text()).toContain('No posee permisos');
    expect(wrapper.find('#stale-data-banner').exists()).toBe(true);
    expect(wrapper.find('#stale-data-banner').text()).toContain('Finanzas en caché local.');

    await wrapper.find('#btn-dismiss-rbac-notice').trigger('click');
    expect(wrapper.find('#rbac-notice-banner').exists()).toBe(false);

    financeStore.isStale = false;
    governanceStore.isStale = true;
    governanceStore.error = 'Consultas offline';
    await wrapper.vm.$nextTick();
    expect(wrapper.find('#stale-data-banner').text()).toContain('Consultas offline');

    const opsStore = useOperationsStore();
    const accStore = useAccessAmenitiesStore();
    governanceStore.isStale = false;
    opsStore.isStale = true;
    opsStore.errorMessage = 'Incidencias offline';
    await wrapper.vm.$nextTick();
    expect(wrapper.find('#stale-data-banner').text()).toContain('Incidencias offline');

    opsStore.isStale = false;
    accStore.isStale = true;
    accStore.error = null;
    await wrapper.vm.$nextTick();
    expect(wrapper.find('#stale-data-banner').exists()).toBe(true);
  });

  it('muestra #active-unit-badge, refresca stores al cambiar unidad y muestra #active-unit-error-banner si falla', async () => {
    const authStore = useAuthStore();
    const financeStore = useFinanceStore();
    const accStore = useAccessAmenitiesStore();
    const govStore = useGovernanceStore();

    authStore.setProfileForTesting({
      id: 101,
      nombre: 'Ana Multi',
      cedula: 'V-11111111',
      correo: 'ana@condominio.test',
      telefono: '04140000001',
      es_activo: true,
      rol: 'PROPIETARIO',
      unidad_activa_id: 1,
      unidades_ocupadas: [
        { id: 1, identificador: 'A-101', tipo: 'PROPIETARIO', alicuota: '10.0000' },
        { id: 2, identificador: 'A-102', tipo: 'PROPIETARIO', alicuota: '10.0000' },
      ],
    });

    const switchSpy = vi
      .spyOn(authStore, 'switchActiveUnit')
      .mockImplementationOnce(async (uid) => {
        if (authStore.data) {
          authStore.data = { ...authStore.data, unidad_activa_id: uid };
        }
        return authStore.data!;
      })
      .mockImplementationOnce(async () => {
        authStore.errorMessage = 'Fallo de servidor al cambiar unidad';
        throw new Error('500');
      });
    const finSpy = vi.spyOn(financeStore, 'fetchDashboardData').mockResolvedValue();
    const passSpy = vi.spyOn(accStore, 'fetchMisPases').mockResolvedValue([]);
    const govSpy = vi.spyOn(govStore, 'fetchConsultas').mockResolvedValue([]);

    const wrapper = mount(AppShellLayout, {
      slots: { default: '<div>Ok</div>' },
    });

    expect(wrapper.find('#active-unit-badge').text()).toContain('A-101');
    await wrapper.find('#desktop-unit-selector').setValue('2');
    await flushPromises();

    expect(switchSpy).toHaveBeenCalledWith(2);
    expect(finSpy).toHaveBeenCalledOnce();
    expect(passSpy).toHaveBeenCalledOnce();
    expect(govSpy).toHaveBeenCalledOnce();
    expect(wrapper.find('#active-unit-badge').text()).toContain('A-102');

    // Fallo en segundo intento conserva A-102 y muestra #active-unit-error-banner
    await wrapper.find('#desktop-unit-selector').setValue('1');
    await flushPromises();
    expect(wrapper.find('#active-unit-error-banner').text()).toContain('Fallo de servidor');
    expect(wrapper.find('#active-unit-badge').text()).toContain('A-102');

    // Respaldo de etiqueta desde operationsStore.data.unidades o Unidad #ID cuando falta activeUnitSummary
    const opsStore = useOperationsStore();
    opsStore.data.unidades = [{ id: 5, identificador: 'B-505', estructura_id: 1 }];
    authStore.setProfileForTesting({
      ...authStore.data!,
      unidad_activa_id: 5,
      unidades_ocupadas: [],
    });
    await flushPromises();
    expect(wrapper.find('#active-unit-badge').text()).toContain('B-505');

    authStore.setProfileForTesting({
      ...authStore.data!,
      unidad_activa_id: 99,
      unidades_ocupadas: [],
    });
    await flushPromises();
    expect(wrapper.find('#active-unit-badge').text()).toContain('Unidad #99');
  });

  it('renderiza #desktop-sidebar antes de #app-main-content en orden semántico y evita colisión de /unidad/i con #select-estacionamiento-unidad', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 1,
      nombre: 'Presidencia',
      cedula: 'V-1',
      correo: 'presidente@condominio.test',
      telefono: '04140000001',
      es_activo: true,
      rol: 'PRESIDENTE',
      unidad_activa_id: 1,
      unidades_ocupadas: [
        { id: 1, identificador: 'A-101', tipo: 'PROPIETARIO', alicuota: '10.0000' },
      ],
    });

    const wrapper = mount(AppShellLayout, {
      slots: {
        default:
          '<form><label for="select-estacionamiento-unidad">Unidad Vinculada</label><select id="select-estacionamiento-unidad"><option value="1">A-101</option></select></form>',
      },
    });
    await wrapper.find('#btn-mobile-menu').trigger('click');
    await flushPromises();

    const sidebarEl = wrapper.find('#desktop-sidebar').element;
    const mainEl = wrapper.find('#app-main-content').element;
    const desktopSelect = wrapper.find('#desktop-sidebar [data-testid="unit-selector"]');
    const mobileSelect = wrapper.find('#mobile-nav-drawer [data-testid="unit-selector"]');

    expect(
      Boolean(sidebarEl.compareDocumentPosition(mainEl) & Node.DOCUMENT_POSITION_FOLLOWING),
    ).toBe(true);
    expect(desktopSelect.exists()).toBe(true);
    expect(desktopSelect.attributes('id')).toBe('desktop-unit-selector');
    expect(desktopSelect.attributes('aria-label')).toBe('Inmueble activo');
    expect(desktopSelect.attributes('aria-label')).not.toMatch(/unidad/i);
    expect(mobileSelect.exists()).toBe(true);
    expect(mobileSelect.attributes('id')).toBe('mobile-unit-selector');
    expect(mobileSelect.attributes('aria-label')).toBe('Inmueble activo');
    expect(mobileSelect.attributes('aria-label')).not.toMatch(/unidad/i);
  });

  it('conecta WebSocket en vivo, renderiza #ws-connection-badge y #realtime-toast-banner, refresca stores y cierra toast (Hito 26)', async () => {
    const originalWs = globalThis.WebSocket;
    class ShellFakeWs {
      static readonly CONNECTING = 0;
      static readonly OPEN = 1;
      static readonly CLOSING = 2;
      static readonly CLOSED = 3;
      static instances: ShellFakeWs[] = [];
      readyState = ShellFakeWs.CONNECTING;
      onopen: ((e: Event) => void) | null = null;
      onmessage: ((e: MessageEvent) => void) | null = null;
      onclose: ((e: CloseEvent) => void) | null = null;
      onerror: ((e: Event) => void) | null = null;
      constructor(public readonly url: string) {
        ShellFakeWs.instances.push(this);
      }
      send(): void {
        // noop
      }
      close(): void {
        this.readyState = ShellFakeWs.CLOSED;
      }
    }
    vi.stubGlobal('WebSocket', ShellFakeWs as unknown as typeof WebSocket);
    try {
      const authStore = useAuthStore();
      const financeStore = useFinanceStore();
      const opsStore = useOperationsStore();
      const govStore = useGovernanceStore();
      const accStore = useAccessAmenitiesStore();

      const finSpy = vi.spyOn(financeStore, 'fetchDashboardData').mockResolvedValue();
      const opsSpy = vi.spyOn(opsStore, 'fetchIncidencias').mockResolvedValue();
      const govSpy = vi.spyOn(govStore, 'fetchConsultas').mockResolvedValue([]);
      const pkgSpy = vi.spyOn(accStore, 'fetchPaqueteria').mockResolvedValue([]);
      const qrSpy = vi.spyOn(accStore, 'fetchMisPases').mockResolvedValue([]);

      authStore.setProfileForTesting({
        id: 101,
        nombre: 'Ana Viva',
        cedula: 'V-11111111',
        correo: 'ana@condominio.test',
        telefono: '04140000001',
        es_activo: true,
        rol: 'PROPIETARIO',
        unidad_activa_id: 1,
      });

      const wrapper = mount(AppShellLayout, { slots: { default: '<div>Ok</div>' } });
      expect(ShellFakeWs.instances).toHaveLength(1);
      const ws = ShellFakeWs.instances[0]!;
      ws.readyState = ShellFakeWs.OPEN;
      ws.onopen?.(new Event('open'));
      await flushPromises();

      const badge = wrapper.find('#ws-connection-badge');
      expect(badge.exists()).toBe(true);
      expect(badge.attributes('data-state')).toBe('connected');
      expect(badge.text()).toContain('En vivo');

      const emitEvt = (tipo: string, titulo: string) => {
        ws.onmessage?.({
          data: JSON.stringify({
            tipo,
            condominio_id: 1,
            unidad_id: 1,
            titulo,
            detalle: `Detalle ${tipo}`,
            timestamp: '2026-11-27T18:00:00Z',
          }),
        } as MessageEvent);
      };

      emitEvt('COMUNICADO', 'Corte programado');
      await flushPromises();
      expect(wrapper.find('#realtime-toast-banner').text()).toContain('Corte programado');
      expect(finSpy).toHaveBeenCalledTimes(1);

      emitEvt('PAGO', 'Pago aprobado');
      emitEvt('CONSULTA', 'Nueva consulta');
      emitEvt('INCIDENCIA', 'Fuga reportada');
      emitEvt('PAQUETE', 'Caja MRW');
      emitEvt('PASE_QR', 'Visitante');
      emitEvt('SISTEMA', 'Aviso sistema');
      await flushPromises();

      expect(finSpy).toHaveBeenCalledTimes(2);
      expect(govSpy).toHaveBeenCalledTimes(1);
      expect(opsSpy).toHaveBeenCalledTimes(1);
      expect(pkgSpy).toHaveBeenCalledTimes(1);
      expect(qrSpy).toHaveBeenCalledTimes(1);

      await wrapper.find('#btn-dismiss-realtime-toast').trigger('click');
      expect(wrapper.find('#realtime-toast-banner').exists()).toBe(false);
      wrapper.unmount();
    } finally {
      vi.stubGlobal('WebSocket', originalWs);
    }
  });

  it('no abre WebSocket mientras debe_cambiar_password=true y conecta solo al completar rotación de clave', async () => {
    const originalWs = globalThis.WebSocket;
    class GuardedFakeWs {
      static readonly CONNECTING = 0;
      static readonly OPEN = 1;
      static readonly CLOSING = 2;
      static readonly CLOSED = 3;
      static instances: GuardedFakeWs[] = [];
      readyState = GuardedFakeWs.CONNECTING;
      onopen: ((e: Event) => void) | null = null;
      onmessage: ((e: MessageEvent) => void) | null = null;
      onclose: ((e: CloseEvent) => void) | null = null;
      onerror: ((e: Event) => void) | null = null;
      constructor(public readonly url: string) {
        GuardedFakeWs.instances.push(this);
      }
      send(): void {
        // noop
      }
      close(): void {
        this.readyState = GuardedFakeWs.CLOSED;
      }
    }
    vi.stubGlobal('WebSocket', GuardedFakeWs as unknown as typeof WebSocket);
    try {
      const authStore = useAuthStore();
      authStore.setProfileForTesting({
        id: 202,
        nombre: 'Luis Temporal',
        cedula: 'V-22222222',
        correo: 'luis.temp@condominio.test',
        telefono: '04140000202',
        es_activo: true,
        rol: 'PRESIDENTE',
        debe_cambiar_password: true,
        unidad_activa_id: 1,
      });

      const wrapper = mount(AppShellLayout, { slots: { default: '<div>Ok</div>' } });
      await flushPromises();
      expect(GuardedFakeWs.instances).toHaveLength(0);
      expect(wrapper.find('#ws-connection-badge').attributes('data-state')).toBe('disconnected');

      // Al completar cambio de clave, habilita conexión WS en vivo
      authStore.setProfileForTesting({
        ...authStore.data!,
        debe_cambiar_password: false,
      });
      await flushPromises();
      expect(GuardedFakeWs.instances).toHaveLength(1);
      const ws = GuardedFakeWs.instances[0]!;
      ws.readyState = GuardedFakeWs.OPEN;
      ws.onopen?.(new Event('open'));
      ws.onmessage?.({
        data: JSON.stringify({
          tipo: 'SISTEMA',
          condominio_id: 1,
          unidad_id: null,
          titulo: 'Aviso activo',
          detalle: 'Conectado tras rotación',
          timestamp: '2026-11-28T00:00:00Z',
        }),
      } as MessageEvent);
      await flushPromises();
      expect(wrapper.find('#realtime-toast-banner').text()).toContain('Aviso activo');

      // Si vuelve a marcarse debe_cambiar_password=true, cierra WS y descarta notificación
      authStore.setProfileForTesting({
        ...authStore.data!,
        debe_cambiar_password: true,
      });
      await flushPromises();
      expect(ws.readyState).toBe(GuardedFakeWs.CLOSED);
      expect(wrapper.find('#realtime-toast-banner').exists()).toBe(false);
      expect(wrapper.find('#ws-connection-badge').attributes('data-state')).toBe('disconnected');
      wrapper.unmount();
    } finally {
      vi.stubGlobal('WebSocket', originalWs);
    }
  });

  it('omite refrescos de módulos deshabilitados al cambiar unidad o recibir eventos WS', async () => {
    const originalWs = globalThis.WebSocket;
    class DisabledFlagWs {
      static readonly CONNECTING = 0;
      static readonly OPEN = 1;
      static readonly CLOSING = 2;
      static readonly CLOSED = 3;
      static instances: DisabledFlagWs[] = [];
      readyState = DisabledFlagWs.OPEN;
      onopen: ((e: Event) => void) | null = null;
      onmessage: ((e: MessageEvent) => void) | null = null;
      onclose: ((e: CloseEvent) => void) | null = null;
      onerror: ((e: Event) => void) | null = null;
      constructor(public readonly url: string) {
        DisabledFlagWs.instances.push(this);
      }
      send(): void {
        // noop
      }
      close(): void {
        this.readyState = DisabledFlagWs.CLOSED;
      }
    }
    vi.stubGlobal('WebSocket', DisabledFlagWs as unknown as typeof WebSocket);
    try {
      const authStore = useAuthStore();
      const flagsStore = useFeatureFlagsStore();
      const financeStore = useFinanceStore();
      const accStore = useAccessAmenitiesStore();
      const govStore = useGovernanceStore();
      const opsStore = useOperationsStore();

      flagsStore.applyConfig({
        condominio_id: 1,
        funciones: {
          ...DEFAULT_FEATURE_FLAGS,
          pases_visita_qr: false,
          paqueteria_garita: false,
          cartas_consulta: false,
          incidencias: false,
        },
        timeout_inactividad_admin_min: 15,
        timeout_inactividad_residente_min: 30,
        exigir_2fa_privilegiados: false,
        actualizado_en: null,
      });

      authStore.setProfileForTesting({
        id: 301,
        nombre: 'Carlos Multi',
        cedula: 'V-33333333',
        correo: 'carlos.multi@condominio.test',
        telefono: '04140000301',
        es_activo: true,
        rol: 'PROPIETARIO',
        unidad_activa_id: 1,
        unidades_ocupadas: [
          { id: 1, identificador: 'A-101', tipo: 'PROPIETARIO', alicuota: '10.0000' },
          { id: 2, identificador: 'A-102', tipo: 'PROPIETARIO', alicuota: '10.0000' },
        ],
      });

      vi.spyOn(authStore, 'switchActiveUnit').mockResolvedValue(authStore.data!);
      const finSpy = vi.spyOn(financeStore, 'fetchDashboardData').mockResolvedValue();
      const passSpy = vi.spyOn(accStore, 'fetchMisPases').mockResolvedValue([]);
      const pkgSpy = vi.spyOn(accStore, 'fetchPaqueteria').mockResolvedValue([]);
      const govSpy = vi.spyOn(govStore, 'fetchConsultas').mockResolvedValue([]);
      const incSpy = vi.spyOn(opsStore, 'fetchIncidencias').mockResolvedValue();

      const wrapper = mount(AppShellLayout, { slots: { default: '<div>Ok</div>' } });
      await wrapper.find('#desktop-unit-selector').setValue('2');
      await flushPromises();

      const ws = DisabledFlagWs.instances[0]!;
      for (const tipo of ['CONSULTA', 'INCIDENCIA', 'PAQUETE', 'PASE_QR']) {
        ws.onmessage?.({
          data: JSON.stringify({
            tipo,
            condominio_id: 1,
            unidad_id: null,
            titulo: `Evento ${tipo}`,
            detalle: 'Módulo apagado',
            timestamp: '2026-11-28T00:00:00Z',
          }),
        } as MessageEvent);
      }
      await flushPromises();

      expect(finSpy).toHaveBeenCalledOnce();
      expect(passSpy).not.toHaveBeenCalled();
      expect(pkgSpy).not.toHaveBeenCalled();
      expect(govSpy).not.toHaveBeenCalled();
      expect(incSpy).not.toHaveBeenCalled();
      wrapper.unmount();
    } finally {
      vi.stubGlobal('WebSocket', originalWs);
    }
  });

  it('abre diálogo nativo #dialog-idle-session-warning al acercarse el vencimiento, extiende con keepalive y cierra sesión por timeout (Hito 30)', async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-11-29T12:00:00Z'));
    try {
      const authStore = useAuthStore();
      const flagsStore = useFeatureFlagsStore();
      flagsStore.timeoutInactividadResidenteMin = 5;
      authStore.setProfileForTesting({
        id: 401,
        nombre: 'Lucia Idle',
        cedula: 'V-44444444',
        correo: 'lucia.idle@condominio.test',
        telefono: '04140000401',
        es_activo: true,
        rol: 'PROPIETARIO',
        unidad_activa_id: 1,
        unidades_ocupadas: [],
      });

      const keepaliveSpy = vi.spyOn(authStore, 'keepaliveSession').mockResolvedValue({
        activo: true,
        timeout_inactividad_min: 5,
        expira_en_segundos: 300,
      });
      const logoutSpy = vi.spyOn(authStore, 'logout').mockResolvedValue();

      const wrapper = mount(AppShellLayout, { slots: { default: '<div>Ok</div>' } });
      const dlgEl = wrapper.find('#dialog-idle-session-warning').element as HTMLDialogElement;
      const showModalMock = vi.fn(() => {
        dlgEl.setAttribute('open', '');
      });
      const closeMock = vi.fn(() => {
        dlgEl.removeAttribute('open');
      });
      Object.defineProperty(dlgEl, 'showModal', { value: showModalMock, configurable: true });
      Object.defineProperty(dlgEl, 'close', { value: closeMock, configurable: true });

      // Avanzar 4 min -> abre modal con showModal()
      vi.advanceTimersByTime(4 * 60 * 1000);
      await flushPromises();
      expect(showModalMock).toHaveBeenCalledTimes(1);
      expect(wrapper.find('#idle-countdown-seconds').text()).toBe('60s');

      // Pulsar "Continuar sesión" -> invoca keepalive y cierra modal
      await wrapper.find('#btn-idle-keepalive').trigger('click');
      await flushPromises();
      expect(keepaliveSpy).toHaveBeenCalledTimes(1);
      expect(closeMock).toHaveBeenCalledTimes(1);

      // Dejar expirar completamente -> logout + redirect con ?reason=idle_timeout
      vi.advanceTimersByTime(5 * 60 * 1000);
      await flushPromises();
      expect(logoutSpy).toHaveBeenCalledTimes(1);
      expect(pushMock).toHaveBeenCalledWith({ path: '/login', query: { reason: 'idle_timeout' } });

      wrapper.unmount();
    } finally {
      vi.useRealTimers();
    }
  });

  it('distingue logout manual remoto (/login limpio sin aviso) frente a idle_timeout remoto (/login?reason=idle_timeout)', async () => {
    const authStore = useAuthStore();
    const logoutSpy = vi.spyOn(authStore, 'logout').mockImplementation(async () => {
      authStore.clearSession();
    });
    const clearSpy = vi.spyOn(authStore, 'clearSession');

    authStore.setProfileForTesting({
      id: 402,
      nombre: 'Pedro Multitab',
      cedula: 'V-44444445',
      correo: 'pedro.tab@condominio.test',
      telefono: '04140000402',
      es_activo: true,
      rol: 'PROPIETARIO',
      unidad_activa_id: 1,
      unidades_ocupadas: [],
    });

    const wrapperManual = mount(AppShellLayout, { slots: { default: '<div>Tab B</div>' } });
    window.dispatchEvent(
      new StorageEvent('storage', {
        key: IDLE_STORAGE_SYNC_KEY,
        newValue: JSON.stringify({ type: 'logout', ts: Date.now() }),
      }),
    );
    await flushPromises();
    expect(clearSpy).toHaveBeenCalledTimes(1);
    expect(logoutSpy).not.toHaveBeenCalled();
    expect(authStore.isAuthenticated).toBe(false);
    expect(pushMock).toHaveBeenCalledWith('/login');
    wrapperManual.unmount();

    // Segundo escenario: evento remoto 'idle_timeout' redirige con ?reason=idle_timeout
    pushMock.mockReset();
    logoutSpy.mockClear();
    clearSpy.mockClear();
    authStore.setProfileForTesting({
      id: 403,
      nombre: 'Maria IdleTab',
      cedula: 'V-44444446',
      correo: 'maria.tab@condominio.test',
      telefono: '04140000403',
      es_activo: true,
      rol: 'PROPIETARIO',
      unidad_activa_id: 1,
      unidades_ocupadas: [],
    });

    const wrapperIdle = mount(AppShellLayout, { slots: { default: '<div>Tab C</div>' } });
    window.dispatchEvent(
      new StorageEvent('storage', {
        key: IDLE_STORAGE_SYNC_KEY,
        newValue: JSON.stringify({ type: 'idle_timeout', ts: Date.now() }),
      }),
    );
    await flushPromises();
    expect(logoutSpy).toHaveBeenCalledTimes(1);
    expect(pushMock).toHaveBeenCalledWith({ path: '/login', query: { reason: 'idle_timeout' } });
    wrapperIdle.unmount();
  });
});
