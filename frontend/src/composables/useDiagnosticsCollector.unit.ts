// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../services/apiClient';
import {
  captureVueAppError,
  clearDiagnosticsBuffer,
  MAX_DIAGNOSTIC_RING_ITEMS,
  pushDiagnosticEvent,
  recordNavigationDiagnostic,
  reportDiagnosticEventToBackend,
  resetDiagnosticListenersForTest,
  useDiagnosticsCollector,
} from './useDiagnosticsCollector';

describe('useDiagnosticsCollector.ts (Ring Buffer 500 eventos INFO+ y telemetría silenciosa)', () => {
  beforeEach(() => {
    resetDiagnosticListenersForTest();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    resetDiagnosticListenersForTest();
    vi.restoreAllMocks();
  });

  it('mantiene un ring buffer acotado a 500 eventos, registra navegación y permite limpiar', () => {
    const { uiDiagnosticBuffer, clearDiagnosticBuffer } = useDiagnosticsCollector();
    expect(MAX_DIAGNOSTIC_RING_ITEMS).toBe(500);

    for (let i = 0; i < 510; i += 1) {
      pushDiagnosticEvent({
        categoria: 'INFO',
        mensaje: `evento-${i}`,
        ruta: '/dashboard',
        url: `/api/item/${i}`,
        latencia_ms: i,
      });
    }
    expect(uiDiagnosticBuffer.value).toHaveLength(500);
    expect(uiDiagnosticBuffer.value[0].mensaje).toBe('evento-509');
    expect(uiDiagnosticBuffer.value[0].url).toBe('/api/item/509');

    const navEv = recordNavigationDiagnostic('/admin/diagnostico');
    expect(navEv.categoria).toBe('NAVIGATION');
    expect(navEv.ruta).toBe('/admin/diagnostico');
    expect(navEv.mensaje).toContain('/admin/diagnostico');

    const fallbackNav = recordNavigationDiagnostic('');
    expect(fallbackNav.ruta).toBe('/');
    expect(fallbackNav.mensaje).toBe('Navegación hacia /');

    const fallbackMsg = pushDiagnosticEvent({ categoria: 'INFO', mensaje: '' });
    expect(fallbackMsg.mensaje).toBe('Evento de diagnóstico de interfaz');
    expect(fallbackMsg.url).toBeNull();
    expect(fallbackMsg.status_code).toBeNull();
    expect(fallbackMsg.latencia_ms).toBeNull();

    // Verifica truncamiento exacto de mensaje (1000), ruta (255) y url (500)
    const longEv = pushDiagnosticEvent({
      categoria: 'INFO',
      mensaje: 'm'.repeat(1200),
      ruta: `/${'r'.repeat(300)}`,
      url: `https://host.test/${'u'.repeat(600)}`,
    });
    expect(longEv.mensaje).toHaveLength(1000);
    expect(longEv.ruta).toHaveLength(255);
    expect(longEv.url).toHaveLength(500);

    clearDiagnosticBuffer();
    expect(uiDiagnosticBuffer.value).toHaveLength(0);
    clearDiagnosticsBuffer();
    expect(uiDiagnosticBuffer.value).toHaveLength(0);
  });

  it('captura excepciones Vue y reporta silenciosamente a /api/sistema/diagnostico/ui-eventos', async () => {
    const postSpy = vi
      .spyOn(apiClient, 'post')
      .mockResolvedValue({ registrado: true, total_en_buffer: 1 });

    const errEv = captureVueAppError(new Error('Fallo de render'), 'setup');
    expect(errEv.categoria).toBe('VUE_EXCEPTION');
    expect(errEv.mensaje).toBe('Fallo de render [setup]');
    expect(postSpy).toHaveBeenCalledWith(
      '/api/sistema/diagnostico/ui-eventos',
      expect.objectContaining({
        categoria: 'VUE_EXCEPTION',
        mensaje: 'Fallo de render [setup]',
      }),
    );

    const strEv = captureVueAppError('Error textual');
    expect(strEv.mensaje).toBe('Error textual');

    // Cadena solo espacios o Error sin mensaje caen al texto por defecto
    const blankStrEv = captureVueAppError('   ');
    expect(blankStrEv.mensaje).toBe('Excepción inesperada en Vue 3');
    const emptyErrEv = captureVueAppError(new Error(''));
    expect(emptyErrEv.mensaje).toBe('Excepción inesperada en Vue 3');

    const unknownEv = captureVueAppError({ status: 401 });
    expect(unknownEv.mensaje).toBe('Excepción inesperada en Vue 3');
    expect(unknownEv.status_code).toBe(401);
    // 401 no se reporta al backend para evitar loops de autenticación
    expect(postSpy).toHaveBeenCalledTimes(4);

    // Verifica que resetDiagnosticListenersForTest desmonta los listeners globales reales
    useDiagnosticsCollector();
    resetDiagnosticListenersForTest();
    window.dispatchEvent(
      new CustomEvent('condominio:api-diagnostic-event', {
        detail: { ok: false, status: 500, url: '/api/despues-reset' },
      }),
    );
    expect(postSpy).toHaveBeenCalledTimes(4);

    postSpy.mockRejectedValueOnce(new Error('network fail'));
    const failedResp = await reportDiagnosticEventToBackend(errEv);
    expect(failedResp).toBeNull();
  });

  it('escucha eventos globales de API, window.error y unhandledrejection evitando bucles infinitos', () => {
    const postSpy = vi
      .spyOn(apiClient, 'post')
      .mockResolvedValue({ registrado: true, total_en_buffer: 2 });

    const { uiDiagnosticBuffer } = useDiagnosticsCollector();
    // Llamada idempotente no duplica listeners
    useDiagnosticsCollector();

    // Error HTTP 500 en ruta operativa se registra y se envía
    window.dispatchEvent(
      new CustomEvent('condominio:api-diagnostic-event', {
        detail: { ok: false, status: 500, url: '/api/finanzas/resumen', latencyMs: 85 },
      }),
    );
    expect(uiDiagnosticBuffer.value[0]).toMatchObject({
      categoria: 'HTTP_ERROR',
      status_code: 500,
      url: '/api/finanzas/resumen',
      latencia_ms: 85,
    });
    expect(postSpy).toHaveBeenCalledTimes(1);

    // Error en /api/auth/ se guarda en buffer local pero NO se reenvía al backend
    window.dispatchEvent(
      new CustomEvent('condominio:api-diagnostic-event', {
        detail: { ok: false, status: 403, url: '/api/auth/login', latencyMs: 20 },
      }),
    );
    expect(uiDiagnosticBuffer.value[0].url).toBe('/api/auth/login');
    expect(postSpy).toHaveBeenCalledTimes(1);

    // Error en /api/sistema/diagnostico/ui-eventos o ok:true se ignora completamente
    window.dispatchEvent(
      new CustomEvent('condominio:api-diagnostic-event', {
        detail: { ok: false, status: 500, url: '/api/sistema/diagnostico/ui-eventos' },
      }),
    );
    window.dispatchEvent(
      new CustomEvent('condominio:api-diagnostic-event', {
        detail: { ok: true, status: 200, url: '/api/finanzas/resumen' },
      }),
    );
    expect(postSpy).toHaveBeenCalledTimes(1);

    // window error event
    window.dispatchEvent(
      new ErrorEvent('error', { message: 'Uncaught ReferenceError', filename: 'app.js' }),
    );
    expect(uiDiagnosticBuffer.value[0]).toMatchObject({
      categoria: 'VUE_EXCEPTION',
      mensaje: 'Uncaught ReferenceError',
      url: 'app.js',
    });
    expect(postSpy).toHaveBeenCalledTimes(2);

    // window error sin mensaje se ignora
    window.dispatchEvent(new ErrorEvent('error', { message: '' }));
    expect(postSpy).toHaveBeenCalledTimes(2);

    // unhandledrejection event (con Error y con objeto genérico)
    const rejEvent = new Event('unhandledrejection') as PromiseRejectionEvent;
    Object.defineProperty(rejEvent, 'reason', { value: new Error('Promise boom') });
    window.dispatchEvent(rejEvent);
    expect(uiDiagnosticBuffer.value[0]).toMatchObject({
      categoria: 'UNHANDLED_REJECTION',
      mensaje: 'Promise boom',
    });
    expect(postSpy).toHaveBeenCalledTimes(3);

    const rejZero = new Event('unhandledrejection') as PromiseRejectionEvent;
    Object.defineProperty(rejZero, 'reason', { value: { status: 0 } });
    window.dispatchEvent(rejZero);
    expect(uiDiagnosticBuffer.value[0].mensaje).toBe('Promesa rechazada sin controlador');
    // status 0 no dispara telemetría de red
    expect(postSpy).toHaveBeenCalledTimes(3);
  });

  it('no envía telemetría cuando navigator.onLine es false y tolera eventos con campos ausentes', () => {
    const postSpy = vi
      .spyOn(apiClient, 'post')
      .mockResolvedValue({ registrado: true, total_en_buffer: 1 });
    const { uiDiagnosticBuffer } = useDiagnosticsCollector();

    // Evento custom sin detail se ignora sin lanzar error
    window.dispatchEvent(new CustomEvent('condominio:api-diagnostic-event', { detail: null }));
    expect(uiDiagnosticBuffer.value).toHaveLength(0);

    // Evento custom con campos opcionales ausentes usa valores por defecto y status 0 no envía POST
    window.dispatchEvent(
      new CustomEvent('condominio:api-diagnostic-event', {
        detail: { ok: false },
      }),
    );
    expect(uiDiagnosticBuffer.value[0]).toMatchObject({
      categoria: 'HTTP_ERROR',
      mensaje: 'HTTP 0 en /api',
      status_code: 0,
      url: null,
      latencia_ms: null,
    });
    expect(postSpy).not.toHaveBeenCalled();

    // Evento en /api/sistema/diagnostico/resumen queda local pero no se reenvía al backend
    window.dispatchEvent(
      new CustomEvent('condominio:api-diagnostic-event', {
        detail: { ok: false, status: 500, url: '/api/sistema/diagnostico/resumen' },
      }),
    );
    expect(uiDiagnosticBuffer.value[0].url).toBe('/api/sistema/diagnostico/resumen');
    expect(postSpy).not.toHaveBeenCalled();

    // Error de ventana sin filename (fallback url: null) con modo offline activo
    const onlineSpy = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);
    window.dispatchEvent(
      new ErrorEvent('error', { message: 'Offline window error', filename: '' }),
    );
    expect(uiDiagnosticBuffer.value[0]).toMatchObject({
      categoria: 'VUE_EXCEPTION',
      mensaje: 'Offline window error',
      url: null,
    });

    captureVueAppError(new Error('Offline crash'));
    expect(postSpy).not.toHaveBeenCalled();

    onlineSpy.mockRestore();
  });
});
