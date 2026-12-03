// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import AdminDiagnosticsView from './AdminDiagnosticsView.vue';
import {
  pushDiagnosticEvent,
  resetDiagnosticListenersForTest,
} from '../../composables/useDiagnosticsCollector';
import * as diagnosticsStoreModule from '../../stores/diagnosticsStore';
import {
  useDiagnosticsStore,
  type DiagnosticoPaqueteResponseDTO,
  type DiagnosticoResumenDTO,
} from '../../stores/diagnosticsStore';
import { apiClient } from '../../services/apiClient';

const SAMPLE_RESUMEN: DiagnosticoResumenDTO = {
  estado_general: 'DEGRADED',
  version: '1.3.1',
  entorno: 'production',
  condominio_id: 1,
  generado_en: '2026-11-28T15:00:00Z',
  limite_lineas: 500,
  componentes: [
    {
      componente: 'api',
      nombre: 'API FastAPI',
      estado: 'healthy',
      detectado: true,
      latencia_ms: 0.2,
      detalle: 'v1.3.1 · OK',
      lineas_disponibles: 120,
    },
    {
      componente: 'worker',
      nombre: 'Worker Asíncrono (SMTP/AVIF/LPH)',
      estado: 'degraded',
      detectado: true,
      latencia_ms: null,
      detalle: 'Latido hace 120s · dlq=1',
      lineas_disponibles: 35,
    },
    {
      componente: 'postgres',
      nombre: 'Base de Datos (PostgreSQL 17)',
      estado: 'healthy',
      detectado: true,
      latencia_ms: 3.4,
      detalle: 'SELECT 1 OK',
      lineas_disponibles: null,
    },
    {
      componente: 'keydb',
      nombre: 'KeyDB (Caché, Pub/Sub y Colas)',
      estado: 'healthy',
      detectado: true,
      latencia_ms: 1.1,
      detalle: 'PING OK',
      lineas_disponibles: null,
    },
    {
      componente: 'minio',
      nombre: 'Almacenamiento MinIO S3',
      estado: 'not_configured',
      detectado: false,
      latencia_ms: null,
      detalle: 'MINIO_ENDPOINT no configurado',
      lineas_disponibles: null,
    },
    {
      componente: 'frontend_nginx',
      nombre: 'Frontend SPA / Nginx',
      estado: 'unhealthy',
      detectado: false,
      latencia_ms: 50.0,
      detalle: 'Sonda inaccesible',
      lineas_disponibles: 2,
    },
  ],
  conteo_lineas_api: 120,
  conteo_lineas_worker: 35,
  conteo_eventos_frontend: 2,
  logs_api_recientes: ['2026-11-28 [INFO] api: inicio OK'],
  logs_worker_recientes: ['2026-11-28 [INFO] worker: tick OK'],
  eventos_frontend_recientes: [
    {
      timestamp: '2026-11-28T14:55:00Z',
      categoria: 'HTTP_ERROR',
      ruta: '/dashboard',
      mensaje: 'HTTP 500 en /api/finanzas/resumen',
    },
  ],
};

const SAMPLE_BUNDLE: DiagnosticoPaqueteResponseDTO = {
  filename: 'condominio-soporte-diagnostico-20261128-150000.tar.gz',
  formato: 'tar.gz',
  content_type: 'application/gzip',
  tamano_bytes: 2048,
  secretos_redactados: 3,
  archivos_incluidos: [
    'metadata.json',
    'components/components_status.json',
    'backend/api_logs.log',
    'worker/worker_logs.log',
    'frontend/ui_logs.json',
  ],
  generado_en: '2026-11-28T15:00:00Z',
  paquete_base64: btoa('GZIPDATA'),
};

describe('AdminDiagnosticsView.vue (Exclusivo ADMINISTRADOR, sin SIEM, WCAG 2.2 AA)', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    resetDiagnosticListenersForTest();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    resetDiagnosticListenersForTest();
    vi.restoreAllMocks();
  });

  it('renderiza los 6 componentes, permite alternar tabs de logs por teclado y descarga .tar.gz sin SIEM', async () => {
    const store = useDiagnosticsStore();
    vi.spyOn(store, 'fetchResumen').mockImplementation(async () => {
      store.resumen = SAMPLE_RESUMEN;
      return SAMPLE_RESUMEN;
    });
    const bundleSpy = vi.spyOn(store, 'generarPaqueteSoporte').mockImplementation(async () => {
      store.lastBundleResult = SAMPLE_BUNDLE;
      return SAMPLE_BUNDLE;
    });
    const postUiSpy = vi
      .spyOn(apiClient, 'post')
      .mockResolvedValue({ registrado: true, total_en_buffer: 3 });
    const dlSpy = vi
      .spyOn(diagnosticsStoreModule, 'triggerBinaryBlobDownload')
      .mockReturnValue(true);

    pushDiagnosticEvent({
      categoria: 'INFO',
      mensaje: 'Evento local navegador',
      ruta: '/admin/diagnostico',
    });

    const wrapper = mount(AdminDiagnosticsView);
    await flushPromises();

    // No debe existir ningún conector SIEM en la vista
    expect(wrapper.text().toLowerCase()).not.toContain('siem');
    expect(wrapper.find('#badge-estado-global').text()).toContain('Operación Degradada');
    expect(wrapper.find('#kpi-api-lines').text()).toBe('120');
    expect(wrapper.find('#kpi-worker-lines').text()).toBe('35');
    expect(wrapper.find('#kpi-frontend-events').text()).toBe('3');
    expect(wrapper.findAll('#table-components-status tbody tr')).toHaveLength(6);

    // Vista previa de logs + navegación por teclado (ArrowRight, ArrowLeft, tecla ignorada) y click directo
    expect(wrapper.find('#diag-log-output').text()).toContain('api: inicio OK');
    await wrapper.find('#tab-log-api').trigger('keydown', { key: 'Enter' });
    expect(wrapper.find('#diag-log-output').text()).toContain('api: inicio OK');
    await wrapper.find('#tab-log-api').trigger('keydown', { key: 'ArrowRight' });
    expect(wrapper.find('#diag-log-output').text()).toContain('worker: tick OK');
    await wrapper.find('#tab-log-worker').trigger('keydown', { key: 'ArrowRight' });
    expect(wrapper.find('#diag-log-output').text()).toContain('Evento local navegador');
    expect(wrapper.find('#diag-log-output').text()).toContain('HTTP 500 en /api/finanzas/resumen');
    await wrapper.find('#tab-log-frontend').trigger('keydown', { key: 'ArrowLeft' });
    expect(wrapper.find('#diag-log-output').text()).toContain('worker: tick OK');
    await wrapper.find('#tab-log-api').trigger('click');
    expect(wrapper.find('#diag-log-output').text()).toContain('api: inicio OK');

    // Selecciona .tar.gz y luego alterna a .zip y de vuelta a .tar.gz
    await wrapper.find('#radio-format-targz').setValue();
    await wrapper.find('#radio-format-zip').setValue();
    await wrapper.find('#radio-format-targz').setValue();
    await wrapper.find('#textarea-operator-notes').setValue('Falla intermitente al emitir recibos');
    await wrapper.find('#form-support-bundle').trigger('submit');
    await flushPromises();

    expect(postUiSpy).toHaveBeenCalledWith(
      '/api/sistema/diagnostico/ui-eventos',
      expect.objectContaining({ categoria: 'MANUAL_NOTE' }),
    );
    expect(bundleSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        formato: 'tar.gz',
        limite_lineas: 500,
        notas_operador: 'Falla intermitente al emitir recibos',
      }),
      expect.any(String),
    );
    expect(dlSpy).toHaveBeenCalledWith(
      SAMPLE_BUNDLE.paquete_base64,
      SAMPLE_BUNDLE.filename,
      SAMPLE_BUNDLE.content_type,
    );
    expect(wrapper.find('#diag-bundle-success').text()).toContain('3 secreto(s) sanitizado(s)');
    expect(wrapper.find('#diag-bundle-summary').text()).toContain('worker/worker_logs.log');

    // Refrescar manual mediante botón dual-refresh
    await wrapper.find('#btn-dual-refresh').trigger('click');
    await flushPromises();
    expect(store.fetchResumen).toHaveBeenCalledTimes(2);

    // Limpiar buffer local
    await wrapper.find('#btn-clear-local-buffer').trigger('click');
    expect(wrapper.find('#diag-bundle-success').text()).toContain(
      'Buffer local del navegador limpiado',
    );
  });

  it('valida el rango de líneas (50..2000) con String(val).trim(), estados vacíos/carga y errores', async () => {
    const store = useDiagnosticsStore();
    vi.spyOn(store, 'fetchResumen').mockImplementationOnce(async () => {
      store.errorMessage = 'Fallo inicial del servidor';
      throw new Error('Fallo inicial');
    });
    vi.spyOn(store, 'generarPaqueteSoporte').mockRejectedValueOnce(new Error('Sin permisos'));

    const wrapper = mount(AdminDiagnosticsView);
    await flushPromises();

    expect(wrapper.find('#diag-components-empty').exists()).toBe(true);
    expect(wrapper.find('#diag-error-banner').text()).toContain('Fallo inicial del servidor');
    expect(wrapper.find('#diag-log-empty').exists()).toBe(true);

    // Entrada no numérica y superior a 2000 disparan validación
    await wrapper.find('#input-bundle-lines').setValue('abc');
    await wrapper.find('#input-bundle-lines').trigger('input');
    await wrapper.find('#input-bundle-lines').trigger('blur');
    expect(wrapper.find('#bundle-lines-error').exists()).toBe(true);

    await wrapper.find('#input-bundle-lines').setValue('5000');
    await wrapper.find('#input-bundle-lines').trigger('input');
    expect(wrapper.find('#bundle-lines-error').exists()).toBe(true);

    // Valor inferior a 50 bloquea envío y marca aria-invalid
    await wrapper.find('#input-bundle-lines').setValue('10');
    await wrapper.find('#input-bundle-lines').trigger('blur');
    expect(wrapper.find('#bundle-lines-error').exists()).toBe(true);
    expect(wrapper.find('#input-bundle-lines').attributes('aria-invalid')).toBe('true');

    // Refrescar con valor inválido cae de forma segura a 500 líneas
    const fallbackFetchSpy = vi.spyOn(store, 'fetchResumen').mockResolvedValueOnce({
      ...SAMPLE_RESUMEN,
      logs_api_recientes: [],
      logs_worker_recientes: [],
      eventos_frontend_recientes: [{}],
    });
    await wrapper.find('#btn-dual-refresh').trigger('click');
    await flushPromises();
    expect(fallbackFetchSpy).toHaveBeenCalledWith(500);

    await wrapper.find('#form-support-bundle').trigger('submit');
    await flushPromises();
    expect(store.generarPaqueteSoporte).not.toHaveBeenCalled();

    // Corregir valor limpia error en input y permite envío
    await wrapper.find('#input-bundle-lines').setValue('500');
    await wrapper.find('#input-bundle-lines').trigger('input');
    expect(wrapper.find('#bundle-lines-error').exists()).toBe(false);

    store.errorMessage = null;
    await wrapper.find('#form-support-bundle').trigger('submit');
    await flushPromises();
    expect(wrapper.find('#diag-bundle-error').text()).toContain(
      'No se pudo generar el paquete de diagnóstico.',
    );

    // Si el binario viene vacío muestra alerta de error
    vi.spyOn(store, 'generarPaqueteSoporte').mockResolvedValueOnce({
      ...SAMPLE_BUNDLE,
      paquete_base64: '',
    });
    vi.spyOn(diagnosticsStoreModule, 'triggerBinaryBlobDownload').mockReturnValue(false);
    await wrapper.find('#form-support-bundle').trigger('submit');
    await flushPromises();
    expect(wrapper.find('#diag-bundle-error').text()).toContain('llegó vacío');

    // Tab frontend con evento de servidor con propiedades omitidas usa fallbacks seguros
    store.resumen = {
      ...SAMPLE_RESUMEN,
      eventos_frontend_recientes: [{}],
    };
    await wrapper.find('#tab-log-frontend').trigger('click');
    expect(wrapper.find('#diag-log-output').text()).toContain('[INFO] /:');

    // Estados de carga: SkeletonCard y texto de botón empaquetando
    store.resumen = null;
    store.isLoading = true;
    store.isGeneratingBundle = true;
    await wrapper.vm.$nextTick();
    expect(wrapper.find('#btn-download-support-bundle').text()).toContain(
      'Empaquetando y sanitizando...',
    );
  });

  it('deduplica eventos frontend locales ya sincronizados en KeyDB y rota Idempotency-Key al editar', async () => {
    const store = useDiagnosticsStore();
    vi.spyOn(store, 'fetchResumen').mockImplementation(async () => {
      store.resumen = SAMPLE_RESUMEN;
      return SAMPLE_RESUMEN;
    });
    const bundleSpy = vi.spyOn(store, 'generarPaqueteSoporte').mockImplementation(async () => {
      store.lastBundleResult = SAMPLE_BUNDLE;
      return SAMPLE_BUNDLE;
    });
    vi.spyOn(diagnosticsStoreModule, 'triggerBinaryBlobDownload').mockReturnValue(true);

    // Simula un evento local idéntico al ya presente en SAMPLE_RESUMEN.eventos_frontend_recientes
    const dupEvent = pushDiagnosticEvent({
      categoria: 'HTTP_ERROR',
      mensaje: 'HTTP 500 en /api/finanzas/resumen',
      ruta: '/dashboard',
    });
    dupEvent.timestamp = '2026-11-28T14:55:00Z';

    const wrapper = mount(AdminDiagnosticsView);
    await flushPromises();

    // No debe doble-contar el evento duplicado en el KPI ni repetirlo en la vista previa
    expect(wrapper.find('#kpi-frontend-events').text()).toBe('2');
    await wrapper.find('#tab-log-frontend').trigger('click');
    const lines = wrapper.find('#diag-log-output').text().split('\n');
    expect(lines.filter((l) => l.includes('HTTP 500 en /api/finanzas/resumen'))).toHaveLength(1);

    // Cambiar formato o líneas rota el Idempotency-Key para evitar colisiones 409
    await wrapper.find('#form-support-bundle').trigger('submit');
    await flushPromises();
    const firstKey = bundleSpy.mock.calls[0]?.[1];
    await wrapper.find('#radio-format-targz').setValue();
    await wrapper.find('#form-support-bundle').trigger('submit');
    await flushPromises();
    const secondKey = bundleSpy.mock.calls[1]?.[1];
    expect(firstKey).toBeTruthy();
    expect(secondKey).toBeTruthy();
    expect(secondKey).not.toBe(firstKey);
  });
});
