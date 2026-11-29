// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createPinia, setActivePinia } from 'pinia';
import { ApiError, apiClient } from '../services/apiClient';
import {
  clearDiagnosticsBuffer,
  pushDiagnosticEvent,
  useDiagnosticsCollector,
} from '../composables/useDiagnosticsCollector';
import { useAuthStore } from './authStore';
import {
  decodeBase64ToBytes,
  triggerBinaryBlobDownload,
  useDiagnosticsStore,
  type DiagnosticoPaqueteResponseDTO,
  type DiagnosticoResumenDTO,
} from './diagnosticsStore';

const MOCK_RESUMEN: DiagnosticoResumenDTO = {
  estado_general: 'HEALTHY',
  version: '1.3.0',
  entorno: 'production',
  condominio_id: 1,
  generado_en: '2026-11-28T14:00:00Z',
  limite_lineas: 500,
  componentes: [
    {
      componente: 'api',
      nombre: 'API FastAPI',
      estado: 'healthy',
      detectado: true,
      latencia_ms: 0,
      detalle: 'v1.2.0 · OK',
      lineas_disponibles: 42,
    },
  ],
  conteo_lineas_api: 42,
  conteo_lineas_worker: 10,
  conteo_eventos_frontend: 3,
  logs_api_recientes: ['2026-11-28 [INFO] api: ready'],
  logs_worker_recientes: ['2026-11-28 [INFO] worker: tick'],
  eventos_frontend_recientes: [],
};

const MOCK_BUNDLE: DiagnosticoPaqueteResponseDTO = {
  filename: 'condominio-soporte-diagnostico-20261128-140000.zip',
  formato: 'zip',
  content_type: 'application/zip',
  tamano_bytes: 4,
  secretos_redactados: 1,
  archivos_incluidos: ['metadata.json', 'backend/api_logs.log'],
  generado_en: '2026-11-28T14:00:00Z',
  paquete_base64: btoa('PK\x03\x04'),
};

describe('useDiagnosticsStore (diagnosticsStore.ts)', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    clearDiagnosticsBuffer();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    clearDiagnosticsBuffer();
    vi.restoreAllMocks();
  });

  it('consulta resumen acotando límites y aplica catch no destructivo (isStale)', async () => {
    const store = useDiagnosticsStore();
    expect(store.isLoading).toBe(false);
    expect(store.isGeneratingBundle).toBe(false);

    let loadingDuringGet = false;
    const getSpy = vi.spyOn(apiClient, 'get').mockImplementationOnce(async () => {
      loadingDuringGet = store.isLoading;
      return MOCK_RESUMEN;
    });

    const data = await store.fetchResumen(500);
    expect(loadingDuringGet).toBe(true);
    expect(store.isLoading).toBe(false);
    expect(data.version).toBe('1.3.0');
    expect(getSpy).toHaveBeenCalledWith('/api/sistema/diagnostico/resumen?lineas=500');
    expect(store.resumen?.conteo_lineas_api).toBe(42);
    expect(store.isStale).toBe(false);
    expect(store.lastUpdatedAt).not.toBeNull();

    // Acota límites inferior y superior
    getSpy.mockResolvedValueOnce(MOCK_RESUMEN);
    await store.fetchResumen(10);
    expect(getSpy).toHaveBeenLastCalledWith('/api/sistema/diagnostico/resumen?lineas=50');

    getSpy.mockResolvedValueOnce(MOCK_RESUMEN);
    await store.fetchResumen(9999);
    expect(getSpy).toHaveBeenLastCalledWith('/api/sistema/diagnostico/resumen?lineas=2000');

    // Fallo posterior preserva resumen previo y activa isStale=true
    getSpy.mockRejectedValueOnce(new ApiError(503, 'Servicio temporalmente no disponible'));
    await expect(store.fetchResumen()).rejects.toThrow();
    expect(store.isLoading).toBe(false);
    expect(store.isStale).toBe(true);
    expect(store.resumen?.version).toBe('1.3.0');
    expect(store.errorMessage).toBe('Servicio temporalmente no disponible');

    // Reset limpia completamente el estado y el buffer local de diagnóstico UI
    const { uiDiagnosticBuffer } = useDiagnosticsCollector();
    pushDiagnosticEvent({
      categoria: 'INFO',
      mensaje: 'Evento de sesión previa antes de reset',
      ruta: '/dashboard',
    });
    expect(uiDiagnosticBuffer.value).toHaveLength(1);
    store.isLoading = true;
    store.isGeneratingBundle = true;
    store.resetState();
    expect(store.resumen).toBeNull();
    expect(store.lastBundleResult).toBeNull();
    expect(store.isLoading).toBe(false);
    expect(store.isGeneratingBundle).toBe(false);
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBeNull();
    expect(store.lastUpdatedAt).toBeNull();
    expect(uiDiagnosticBuffer.value).toHaveLength(0);

    // Fallo genérico sin mensaje usa fallback en español y mantiene isStale=false sin caché
    getSpy.mockRejectedValueOnce(new Error(''));
    await expect(store.fetchResumen()).rejects.toThrow();
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBe('No se pudo consultar el diagnóstico de componentes.');

    // Verifica registro en registerSessionResetter (logout purga el store y uiDiagnosticBuffer)
    store.resumen = MOCK_RESUMEN;
    pushDiagnosticEvent({
      categoria: 'HTTP_ERROR',
      mensaje: 'Fallo 500 de sesión anterior',
      ruta: '/admin/diagnostico',
      status_code: 500,
    });
    expect(uiDiagnosticBuffer.value).toHaveLength(1);
    const authStore = useAuthStore();
    vi.spyOn(apiClient, 'post').mockResolvedValueOnce({});
    await authStore.logout();
    expect(store.resumen).toBeNull();
    expect(uiDiagnosticBuffer.value).toHaveLength(0);
  });

  it('genera paquete de soporte con y sin idempotencyKey y maneja errores', async () => {
    const store = useDiagnosticsStore();
    let generatingDuringPost = false;
    const postSpy = vi.spyOn(apiClient, 'post').mockImplementationOnce(async () => {
      generatingDuringPost = store.isGeneratingBundle;
      return MOCK_BUNDLE;
    });

    const res = await store.generarPaqueteSoporte(
      {
        formato: 'zip',
        limite_lineas: 500,
        notas_operador: 'Prueba',
        eventos_frontend: [],
      },
      'idemp-diag-1',
    );
    expect(generatingDuringPost).toBe(true);
    expect(store.isGeneratingBundle).toBe(false);
    expect(res.filename).toBe(MOCK_BUNDLE.filename);
    expect(store.lastBundleResult?.secretos_redactados).toBe(1);
    expect(postSpy).toHaveBeenCalledWith(
      '/api/sistema/diagnostico/paquete',
      expect.objectContaining({ formato: 'zip', limite_lineas: 500 }),
      { idempotencyKey: 'idemp-diag-1' },
    );

    postSpy.mockResolvedValueOnce(MOCK_BUNDLE);
    await store.generarPaqueteSoporte({
      formato: 'tar.gz',
      limite_lineas: 200,
      notas_operador: null,
      eventos_frontend: [],
    });
    expect(postSpy).toHaveBeenLastCalledWith(
      '/api/sistema/diagnostico/paquete',
      expect.objectContaining({ formato: 'tar.gz' }),
      {},
    );

    store.resumen = MOCK_RESUMEN;
    postSpy.mockRejectedValueOnce(new ApiError(403, 'Solo ADMINISTRADOR'));
    await expect(
      store.generarPaqueteSoporte({
        formato: 'zip',
        limite_lineas: 500,
        notas_operador: null,
        eventos_frontend: [],
      }),
    ).rejects.toThrow();
    expect(store.errorMessage).toBe('Solo ADMINISTRADOR');
    expect(store.isGeneratingBundle).toBe(false);
    expect(store.isStale).toBe(false);

    // Fallo genérico sin mensaje en mutación usa fallback en español
    postSpy.mockRejectedValueOnce(new Error(''));
    await expect(
      store.generarPaqueteSoporte({
        formato: 'zip',
        limite_lineas: 500,
        notas_operador: null,
        eventos_frontend: [],
      }),
    ).rejects.toThrow();
    expect(store.errorMessage).toBe('No se pudo generar el paquete de diagnóstico y logs.');
    expect(store.isStale).toBe(false);
  });

  it('decodifica base64 y dispara descarga Blob no vacía con limpieza de ObjectURL', () => {
    const bytes = decodeBase64ToBytes(btoa('ABCD'));
    expect(Array.from(bytes)).toEqual([65, 66, 67, 68]);

    expect(triggerBinaryBlobDownload('', 'vacio.zip', 'application/zip')).toBe(false);
    // Base64 solo espacios decodifica a 0 bytes y se rechaza de forma segura
    expect(triggerBinaryBlobDownload('   ', 'cerobytes.zip', 'application/zip')).toBe(false);

    let capturedBlob: Blob | null = null;
    const createUrlSpy = vi.spyOn(URL, 'createObjectURL').mockImplementation((obj) => {
      capturedBlob = obj as Blob;
      return 'blob:mock-url';
    });
    const revokeUrlSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined);
    let capturedLinkRel = '';
    let capturedLinkDownload = '';
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      capturedLinkRel = this.rel;
      capturedLinkDownload = this.download;
    });

    const ok = triggerBinaryBlobDownload(btoa('ZIPDATA'), 'soporte.zip', 'application/zip');
    expect(ok).toBe(true);
    expect(createUrlSpy).toHaveBeenCalledTimes(1);
    expect(capturedBlob).not.toBeNull();
    expect((capturedBlob as unknown as Blob).size).toBe(7);
    expect((capturedBlob as unknown as Blob).type).toBe('application/zip');
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(capturedLinkRel).toBe('noopener');
    expect(capturedLinkDownload).toBe('soporte.zip');
    expect(document.body.querySelector('a[download="soporte.zip"]')).toBeNull();
    expect(revokeUrlSpy).toHaveBeenCalledWith('blob:mock-url');
  });
});
