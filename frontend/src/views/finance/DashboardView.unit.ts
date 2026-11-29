import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient, ApiError } from '../../services/apiClient';
import { useAuthStore } from '../../stores/authStore';
import { DEFAULT_FEATURE_FLAGS, useFeatureFlagsStore } from '../../stores/featureFlagsStore';
import { useFinanceStore } from '../../stores/financeStore';
import { useOperationsStore } from '../../stores/operationsStore';
import DashboardView from './DashboardView.vue';

const pushMock = vi.fn();

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: pushMock }),
  useRoute: () => ({ path: '/dashboard' }),
}));

describe('DashboardView.vue', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    pushMock.mockReset();
    vi.restoreAllMocks();
    vi.spyOn(apiClient, 'get').mockImplementation(async (url: string) => {
      if (url === '/api/finanzas/tasa') {
        return { id: 1, fecha: '2026-10-29', tasa_usd_ves: '36.50' };
      }
      if (url === '/api/finanzas/resumen') {
        return {
          deuda_total_usd: '50.00',
          total_egresos_usd: '200.00',
          gastos_por_categoria: { Vigilancia: '200.00' },
          estado_cobranza: [
            {
              recibo_id: 1,
              unidad_id: 1,
              periodo: '2026-10',
              estado: 'PENDIENTE',
              saldo_usd: '50.00',
            },
          ],
        };
      }
      if (url === '/api/comunicados/recientes') {
        return [{ id: 1, titulo: 'Aviso', contenido: 'Mantenimiento de ascensor' }];
      }
      if (url === '/api/estructura/unidades') {
        return [{ id: 1, identificador: 'Apto A-1', piso: 1, alicuota: '1.0000' }];
      }
      return [];
    });
  });

  it('muestra saludo personalizado, tasa BCV, pestañas ARIA, refresco manual y acciones rápidas', async () => {
    const authStore = useAuthStore();
    authStore.data = {
      id: 1,
      nombre: 'Ana Pérez',
      cedula: 'V-12345678',
      correo: 'ana@condominio.local',
      telefono: '04141234567',
      rol: 'PROPIETARIO',
      es_activo: true,
      unidad_activa_id: 1,
    };

    const wrapper = mount(DashboardView);
    expect(wrapper.text()).toContain('Hola, Ana Pérez');
    expect(wrapper.find('#dashboard-quick-actions').exists()).toBe(true);

    await flushPromises();
    expect(wrapper.find('#daily-rate-badge').text()).toContain('36.50 VES/USD');
    expect(wrapper.findComponent({ name: 'ClosingBanner' }).props('periodo')).toBe('2026-10');
    expect(wrapper.findComponent({ name: 'CollectionTrafficLight' }).props('ownUnitId')).toBe(1);
    expect(wrapper.findComponent({ name: 'CollectionTrafficLight' }).props('unitLabels')).toEqual({
      1: 'Apto A-1',
    });
    expect(wrapper.find('#hero-solvency-badge').text()).toContain('Saldo pendiente');
    await wrapper.find('#btn-hero-pagar').trigger('click');
    expect(pushMock).toHaveBeenCalledWith('/finanzas/reportar-pago');

    const tabCobranza = wrapper.find('#tab-cobranza');
    const tabGastos = wrapper.find('#tab-gastos');
    expect(tabCobranza.attributes('role')).toBe('tab');
    expect(tabCobranza.attributes('aria-selected')).toBe('true');

    await tabGastos.trigger('click');
    expect(tabGastos.attributes('aria-selected')).toBe('true');
    expect(wrapper.find('#expenses-donut-chart').exists()).toBe(true);

    await tabGastos.trigger('keydown', { key: 'ArrowLeft' });
    expect(tabCobranza.attributes('aria-selected')).toBe('true');
    expect(wrapper.find('#collection-traffic-light').exists()).toBe(true);

    await tabCobranza.trigger('keydown', { key: 'End' });
    expect(wrapper.find('#expenses-donut-chart').exists()).toBe(true);
    await tabGastos.trigger('keydown', { key: 'Home' });
    expect(wrapper.find('#collection-traffic-light').exists()).toBe(true);

    await wrapper.find('#btn-dual-refresh').trigger('click');
    await flushPromises();

    await wrapper.find('#qa-reportar-pago').trigger('click');
    expect(pushMock).toHaveBeenCalledWith('/finanzas/reportar-pago');

    await wrapper.find('#qa-solvencia').trigger('click');
    expect(pushMock).toHaveBeenCalledWith('/finanzas/solvencia');

    await wrapper.find('#qa-consultas').trigger('click');
    expect(pushMock).toHaveBeenCalledWith('/consultas');

    await wrapper.find('#qa-incidencias').trigger('click');
    expect(pushMock).toHaveBeenCalledWith('/incidencias');

    await wrapper.find('#fab-reportar-pago').trigger('click');
    expect(pushMock).toHaveBeenCalledWith('/finanzas/reportar-pago');
  });

  it('usa estado neutral cuando resumen es nulo y nunca afirma solvencia falsa', async () => {
    vi.spyOn(apiClient, 'get').mockRejectedValue(new Error('Offline'));
    const financeStore = useFinanceStore();
    financeStore.data.tasaActiva = null;
    financeStore.data.resumen = null;

    const wrapper = mount(DashboardView);
    await flushPromises();

    expect(wrapper.text()).toContain('Hola, Vecino');
    expect(wrapper.text()).toContain('Resumen financiero no disponible');
    expect(wrapper.text()).not.toContain('Solvente / Al día');
    expect(wrapper.find('#hero-solvency-badge').text()).toContain('Sin datos');
    expect(wrapper.find('#hero-solvency-badge').text()).not.toContain('✓');
    expect(wrapper.find('#daily-rate-badge').text()).toContain('Tasa BCV pendiente hoy');
    await wrapper.find('#btn-hero-refresh').trigger('click');
    await flushPromises();

    await wrapper.find('#tab-gastos').trigger('click');
    expect(wrapper.find('#expenses-donut-chart').exists()).toBe(true);
  });

  it('tolera tasa BCV 404 y muestra solvencia real cuando resumen tiene deuda cero', async () => {
    vi.spyOn(apiClient, 'get').mockImplementation(async (url: string) => {
      if (url === '/api/finanzas/tasa') {
        throw new ApiError(404, 'No hay tasa');
      }
      if (url === '/api/finanzas/resumen') {
        return {
          deuda_total_usd: '0.00',
          total_egresos_usd: '0.00',
          gastos_por_categoria: {},
          estado_cobranza: [],
        };
      }
      return [];
    });

    const wrapper = mount(DashboardView);
    await flushPromises();

    expect(wrapper.find('#daily-rate-badge').text()).toContain('Tasa BCV pendiente hoy');
    expect(wrapper.find('#hero-solvency-badge').text()).toContain('Al día');
    expect(wrapper.text()).toContain('Solvente / Al día');
    expect(wrapper.text()).toContain('Equivalente BCV: Pendiente tasa oficial');
    await wrapper.find('#btn-hero-solvencia').trigger('click');
    expect(pushMock).toHaveBeenCalledWith('/finanzas/solvencia');

    // Cambio reactivo de unidad activa dispara refresco financiero del dashboard
    const authStore = useAuthStore();
    const financeStore = useFinanceStore();
    authStore.setProfileForTesting({
      id: 1,
      nombre: 'Ana',
      cedula: 'V-1',
      correo: 'ana@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'PROPIETARIO',
      unidad_activa_id: 1,
    });
    await flushPromises();
    const dashSpy = vi.spyOn(financeStore, 'fetchDashboardData').mockResolvedValue();
    authStore.data = { ...authStore.data!, unidad_activa_id: 2 };
    await flushPromises();
    expect(dashSpy).toHaveBeenCalledOnce();
  });

  it('selecciona el recibo de la unidad activa y permite descargar o reenviar su PDF por correo', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 1,
      nombre: 'Ana Multi',
      cedula: 'V-1',
      correo: 'ana@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'PROPIETARIO',
      unidad_activa_id: 2,
    });

    vi.spyOn(apiClient, 'get').mockImplementation(async (url: string) => {
      if (url === '/api/finanzas/resumen') {
        return {
          deuda_total_usd: '50.00',
          total_egresos_usd: '100.00',
          gastos_por_categoria: {},
          estado_cobranza: [
            {
              recibo_id: 1,
              unidad_id: 1,
              periodo: '2026-10',
              estado: 'PENDIENTE',
              saldo_usd: '50.00',
            },
            {
              recibo_id: 2,
              unidad_id: 2,
              periodo: '2026-10',
              estado: 'PENDIENTE',
              saldo_usd: '50.00',
            },
          ],
        };
      }
      return [];
    });

    const financeStore = useFinanceStore();
    const downloadSpy = vi
      .spyOn(financeStore, 'descargarReciboPdf')
      .mockResolvedValue({ filename: 'recibo_2_PRELIMINAR.pdf', size: 128 });
    const resendSpy = vi.spyOn(financeStore, 'reenviarReciboPdf').mockResolvedValue({
      mensaje: 'Recibo encolado para envío por correo SMTP.',
      estado: 'ENCOLADO',
    });

    const wrapper = mount(DashboardView);
    await flushPromises();

    await wrapper.find('#btn-descargar-recibo-pdf').trigger('click');
    await flushPromises();
    expect(downloadSpy).toHaveBeenCalledWith(2);
    expect(wrapper.find('#pdf-action-feedback').text()).toContain('descargado');

    await wrapper.find('#btn-reenviar-recibo-pdf').trigger('click');
    await flushPromises();
    expect(resendSpy).toHaveBeenCalledWith(2);
    expect(wrapper.find('#pdf-action-feedback').text().toLowerCase()).toContain('correo');

    // Error al reenviar muestra #dashboard-error-banner
    resendSpy.mockImplementationOnce(async () => {
      financeStore.errorMessage = 'Fallo SMTP simulado';
      throw new ApiError(503, 'Fallo SMTP simulado');
    });
    await wrapper.find('#btn-reenviar-recibo-pdf').trigger('click');
    await flushPromises();
    expect(wrapper.find('#dashboard-error-banner').text()).toContain('Fallo SMTP simulado');

    // Error al descargar también se captura limpiamente
    downloadSpy.mockRejectedValueOnce(new ApiError(403, 'Sin acceso'));
    await wrapper.find('#btn-descargar-recibo-pdf').trigger('click');
    await flushPromises();

    // Si estado_cobranza queda vacío, no se renderizan los botones
    financeStore.data.resumen = {
      deuda_total_usd: '0.00',
      total_egresos_usd: '0.00',
      gastos_por_categoria: {},
      estado_cobranza: [],
    };
    await flushPromises();
    expect(wrapper.find('#btn-descargar-recibo-pdf').exists()).toBe(false);
    expect(wrapper.find('#btn-reenviar-recibo-pdf').exists()).toBe(false);
  });

  it('bloquea doble clic simultáneo en descarga y reenvío PDF del recibo activo', async () => {
    vi.spyOn(apiClient, 'get').mockImplementation(async (url: string) => {
      if (url === '/api/finanzas/resumen') {
        return {
          deuda_total_usd: '50.00',
          total_egresos_usd: '100.00',
          gastos_por_categoria: {},
          estado_cobranza: [
            {
              recibo_id: 2,
              unidad_id: 1,
              periodo: '2026-10',
              estado: 'PENDIENTE',
              saldo_usd: '50.00',
            },
          ],
        };
      }
      return [];
    });

    const financeStore = useFinanceStore();
    let resolveDownload!: (res: { filename: string; size: number }) => void;
    const downloadSpy = vi.spyOn(financeStore, 'descargarReciboPdf').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveDownload = resolve;
        }),
    );

    let resolveResend!: (res: { mensaje: string; estado: string }) => void;
    const resendSpy = vi.spyOn(financeStore, 'reenviarReciboPdf').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveResend = resolve;
        }),
    );

    const wrapper = mount(DashboardView);
    await flushPromises();

    const dlBtn = wrapper.find('#btn-descargar-recibo-pdf');
    await Promise.all([dlBtn.trigger('click'), dlBtn.trigger('click')]);
    expect(downloadSpy).toHaveBeenCalledTimes(1);
    resolveDownload({ filename: 'recibo_2.pdf', size: 120 });
    await flushPromises();

    const rsBtn = wrapper.find('#btn-reenviar-recibo-pdf');
    await Promise.all([rsBtn.trigger('click'), rsBtn.trigger('click')]);
    expect(resendSpy).toHaveBeenCalledTimes(1);
    resolveResend({ mensaje: 'Recibo enviado por correo.', estado: 'ENCOLADO' });
    await flushPromises();
  });

  it('oculta acciones rápidas de Cartas Consulta e Incidencias cuando sus feature flags están deshabilitados', async () => {
    const flagsStore = useFeatureFlagsStore();
    flagsStore.applyConfig({
      condominio_id: 1,
      funciones: {
        ...DEFAULT_FEATURE_FLAGS,
        cartas_consulta: false,
        incidencias: false,
      },
      timeout_inactividad_admin_min: 15,
      timeout_inactividad_residente_min: 30,
      exigir_2fa_privilegiados: false,
      actualizado_en: null,
    });

    const wrapper = mount(DashboardView);
    await flushPromises();

    expect(wrapper.find('#qa-reportar-pago').exists()).toBe(true);
    expect(wrapper.find('#qa-solvencia').exists()).toBe(true);
    expect(wrapper.find('#qa-consultas').exists()).toBe(false);
    expect(wrapper.find('#qa-incidencias').exists()).toBe(false);
  });

  it('no dispara peticiones fantasma en refreshDashboardData cuando clearSession limpia activeUnitId al cerrar sesión', async () => {
    const authStore = useAuthStore();
    const financeStore = useFinanceStore();
    const opsStore = useOperationsStore();
    authStore.setProfileForTesting({
      id: 77,
      nombre: 'Ana Logout',
      cedula: 'V-77777777',
      correo: 'ana.logout@condominio.test',
      telefono: '04147777777',
      es_activo: true,
      rol: 'PROPIETARIO',
      unidad_activa_id: 1,
    });
    const dashSpy = vi.spyOn(financeStore, 'fetchDashboardData').mockResolvedValue();
    const uniSpy = vi.spyOn(opsStore, 'fetchUnidades').mockResolvedValue([]);

    const wrapper = mount(DashboardView);
    await flushPromises();
    dashSpy.mockClear();
    uniSpy.mockClear();

    // Cambio de unidad con sesión activa SÍ refresca
    authStore.setProfileForTesting({ ...authStore.data!, unidad_activa_id: 2 });
    await flushPromises();
    expect(dashSpy).toHaveBeenCalledTimes(1);
    expect(uniSpy).toHaveBeenCalledTimes(1);

    // clearSession() cambia activeUnitId 2 -> null con sesión cerrada -> NO debe disparar peticiones
    dashSpy.mockClear();
    uniSpy.mockClear();
    authStore.clearSession();
    await flushPromises();
    expect(dashSpy).not.toHaveBeenCalled();
    expect(uniSpy).not.toHaveBeenCalled();
    wrapper.unmount();
  });
});
