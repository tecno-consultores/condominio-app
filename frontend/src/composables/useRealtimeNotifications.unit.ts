// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import { defineComponent, h } from 'vue';
import { mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { clearDiagnosticsBuffer, useDiagnosticsCollector } from './useDiagnosticsCollector';
import {
  buildRealtimeWsUrl,
  computeBackoffDelayMs,
  formatWsCloseMessage,
  getEventTypeLabel,
  parseRealtimeNotification,
  useRealtimeNotifications,
  type RealtimeNotificationEvent,
} from './useRealtimeNotifications';

class FakeWebSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;

  static instances: FakeWebSocket[] = [];

  readyState = FakeWebSocket.CONNECTING;
  readonly url: string;
  sent: string[] = [];
  closeCalls: Array<{ code?: number; reason?: string }> = [];

  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeWebSocket.instances.push(this);
  }

  send(data: string): void {
    this.sent.push(data);
  }

  close(code?: number, reason?: string): void {
    this.closeCalls.push({ code, reason });
    this.readyState = FakeWebSocket.CLOSED;
  }

  triggerOpen(): void {
    this.readyState = FakeWebSocket.OPEN;
    this.onopen?.(new Event('open'));
  }

  triggerMessage(data: unknown): void {
    this.onmessage?.({ data } as MessageEvent);
  }

  triggerClose(code: number, reason = ''): void {
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.({ code, reason } as CloseEvent);
  }

  triggerError(): void {
    this.onerror?.(new Event('error'));
  }
}

function mountComposable(options: Parameters<typeof useRealtimeNotifications>[0] = {}) {
  let api!: ReturnType<typeof useRealtimeNotifications>;
  const Host = defineComponent({
    setup() {
      api = useRealtimeNotifications(options);
      return () => h('div');
    },
  });
  const wrapper = mount(Host);
  return { wrapper, api };
}

describe('useRealtimeNotifications composable (Hito 26)', () => {
  const OriginalWebSocket = globalThis.WebSocket;

  beforeEach(() => {
    vi.useFakeTimers();
    clearDiagnosticsBuffer();
    FakeWebSocket.instances = [];
    vi.stubGlobal('WebSocket', FakeWebSocket as unknown as typeof WebSocket);
  });

  afterEach(() => {
    vi.useRealTimers();
    clearDiagnosticsBuffer();
    vi.stubGlobal('WebSocket', OriginalWebSocket);
    vi.restoreAllMocks();
  });

  it('construye URL ws/wss, calcula backoff exponencial y traduce etiquetas de tipo', () => {
    expect(buildRealtimeWsUrl()).toMatch(/^ws:\/\/.+\/ws\/notificaciones$/);
    const originalLocation = window.location;
    vi.stubGlobal('location', { protocol: 'https:', host: 'condo.example.com' });
    expect(buildRealtimeWsUrl()).toBe('wss://condo.example.com/ws/notificaciones');
    vi.stubGlobal('location', originalLocation);
    expect(computeBackoffDelayMs(0, 400, 15_000)).toBe(400);
    expect(computeBackoffDelayMs(1, 400, 15_000)).toBe(400);
    expect(computeBackoffDelayMs(2, 400, 15_000)).toBe(800);
    expect(computeBackoffDelayMs(3, 400, 15_000)).toBe(1600);
    expect(computeBackoffDelayMs(10, 400, 15_000)).toBe(15_000);

    expect(getEventTypeLabel('COMUNICADO')).toBe('Comunicado');
    expect(getEventTypeLabel('PAGO')).toBe('Pago');
    expect(getEventTypeLabel('PAQUETE')).toBe('Paquetería');
    expect(getEventTypeLabel('PASE_QR')).toBe('Acceso QR');
    expect(getEventTypeLabel('CONSULTA')).toBe('Consulta LPH');
    expect(getEventTypeLabel('INCIDENCIA')).toBe('Incidencia');
    expect(getEventTypeLabel('SISTEMA')).toBe('Sistema');
    expect(getEventTypeLabel('CONFIGURACION_ACTUALIZADA')).toBe('Configuración');
  });

  it('valida y parsea tramas JSON ignorando pong, basura o campos inválidos', () => {
    expect(parseRealtimeNotification(123)).toBeNull();
    expect(parseRealtimeNotification('   ')).toBeNull();
    expect(parseRealtimeNotification('pong')).toBeNull();
    expect(parseRealtimeNotification('{bad-json')).toBeNull();
    expect(parseRealtimeNotification('["array"]')).toBeNull();
    expect(parseRealtimeNotification('null')).toBeNull();
    expect(parseRealtimeNotification(JSON.stringify({ type: 'pong' }))).toBeNull();
    expect(
      parseRealtimeNotification(
        JSON.stringify({
          tipo: 'OTRO',
          condominio_id: 1,
          unidad_id: null,
          titulo: 'x',
          detalle: 'y',
          timestamp: '2026-11-27T00:00:00Z',
        }),
      ),
    ).toBeNull();
    expect(
      parseRealtimeNotification(
        JSON.stringify({
          tipo: 'PAGO',
          condominio_id: '1',
          unidad_id: 2,
          titulo: 'x',
          detalle: 'y',
          timestamp: '2026-11-27T00:00:00Z',
        }),
      ),
    ).toBeNull();
    expect(
      parseRealtimeNotification(
        JSON.stringify({
          tipo: 'PAGO',
          condominio_id: 1,
          unidad_id: '2',
          titulo: 'x',
          detalle: 'y',
          timestamp: '2026-11-27T00:00:00Z',
        }),
      ),
    ).toBeNull();

    const valid: RealtimeNotificationEvent = {
      tipo: 'PAQUETE',
      condominio_id: 1,
      unidad_id: 2,
      titulo: 'Paquete MRW',
      detalle: 'Caja en garita',
      timestamp: '2026-11-27T18:00:00Z',
    };
    expect(parseRealtimeNotification(JSON.stringify(valid))).toEqual(valid);
  });

  it('conecta, envía heartbeat ping, procesa eventos acotados a 20 y permite descartar toast', () => {
    const received: RealtimeNotificationEvent[] = [];
    const { wrapper, api } = mountComposable({
      wsUrl: 'ws://localhost:8080/ws/notificaciones',
      heartbeatIntervalMs: 5000,
      onEvent: (evt) => received.push(evt),
    });

    api.connect();
    // Segunda llamada mientras conecta no duplica socket
    api.connect();
    expect(FakeWebSocket.instances).toHaveLength(1);

    const ws = FakeWebSocket.instances[0]!;
    ws.triggerOpen();
    expect(api.connectionState.value).toBe('connected');
    expect(api.reconnectAttempts.value).toBe(0);

    vi.advanceTimersByTime(5000);
    expect(ws.sent).toEqual(['ping']);

    // Ignora tramas inválidas y pong
    ws.triggerMessage('pong');
    ws.triggerMessage('{malformed');
    expect(api.latestEvent.value).toBeNull();

    for (let i = 1; i <= 22; i += 1) {
      ws.triggerMessage(
        JSON.stringify({
          tipo: 'COMUNICADO',
          condominio_id: 1,
          unidad_id: null,
          titulo: `Aviso ${i}`,
          detalle: `Detalle ${i}`,
          timestamp: '2026-11-27T18:00:00Z',
        }),
      );
    }
    expect(api.latestEvent.value?.titulo).toBe('Aviso 22');
    expect(api.recentEvents.value).toHaveLength(20);
    expect(received).toHaveLength(22);

    api.dismissLatest();
    expect(api.latestEvent.value).toBeNull();

    wrapper.unmount();
    expect(ws.closeCalls).toEqual([{ code: 1000, reason: 'Sesión finalizada' }]);
    expect(api.connectionState.value).toBe('disconnected');
  });

  it('degrada a polling ante códigos terminales 4401/4403 y aplica backoff hasta maxReconnectAttempts', () => {
    const { wrapper, api } = mountComposable({
      wsUrl: 'ws://localhost:8080/ws/notificaciones',
      baseReconnectDelayMs: 200,
      maxReconnectDelayMs: 1000,
      maxReconnectAttempts: 2,
    });

    api.connect();
    const ws1 = FakeWebSocket.instances[0]!;
    ws1.triggerError();
    ws1.triggerClose(4403, 'Origen WebSocket no autorizado');
    expect(api.connectionState.value).toBe('polling');
    vi.advanceTimersByTime(5000);
    expect(FakeWebSocket.instances).toHaveLength(1);

    // Reconexión transitoria con backoff exponencial hasta agotar intentos
    api.connect();
    const ws2 = FakeWebSocket.instances[1]!;
    ws2.triggerOpen();
    ws2.triggerClose(1012, 'Reinicio');
    expect(api.connectionState.value).toBe('reconnecting');
    expect(api.reconnectAttempts.value).toBe(1);

    vi.advanceTimersByTime(199);
    expect(FakeWebSocket.instances).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(FakeWebSocket.instances).toHaveLength(3);

    const ws3 = FakeWebSocket.instances[2]!;
    ws3.triggerClose(1006, 'Corte 2');
    expect(api.reconnectAttempts.value).toBe(2);
    vi.advanceTimersByTime(400);
    expect(FakeWebSocket.instances).toHaveLength(4);

    // Al superar maxReconnectAttempts=2 degrada a modo polling
    const ws4 = FakeWebSocket.instances[3]!;
    ws4.triggerClose(1006, 'Corte 3');
    expect(api.connectionState.value).toBe('polling');
    vi.advanceTimersByTime(5000);
    expect(FakeWebSocket.instances).toHaveLength(4);

    // Código 4401 degrada inmediatamente sin reconectar
    api.connect();
    const ws5 = FakeWebSocket.instances[4]!;
    ws5.triggerClose(4401, 'Sesión revocada');
    expect(api.connectionState.value).toBe('polling');

    wrapper.unmount();
  });

  it('reacciona a eventos offline/online del navegador y respeta enabled=false o sin WebSocket', () => {
    let active = false;
    const { wrapper, api } = mountComposable({
      enabled: () => active,
      wsUrl: 'ws://localhost:8080/ws/notificaciones',
    });

    api.connect();
    expect(FakeWebSocket.instances).toHaveLength(0);

    active = true;
    api.connect();
    expect(FakeWebSocket.instances).toHaveLength(1);
    const ws1 = FakeWebSocket.instances[0]!;
    ws1.triggerOpen();

    window.dispatchEvent(new Event('offline'));
    expect(api.connectionState.value).toBe('polling');
    expect(ws1.closeCalls[0]?.code).toBe(3000);

    window.dispatchEvent(new Event('online'));
    expect(FakeWebSocket.instances).toHaveLength(2);
    const ws2 = FakeWebSocket.instances[1]!;

    // Si enabled pasa a false antes de cerrarse, pasa a disconnected sin reconectar
    active = false;
    ws2.triggerClose(1006, 'Cerrado tras logout');
    expect(api.connectionState.value).toBe('disconnected');

    wrapper.unmount();

    // Sin soporte WebSocket global -> degrada a polling
    vi.stubGlobal('WebSocket', undefined);
    const fallback = mountComposable({ wsUrl: 'ws://localhost:8080/ws/notificaciones' });
    fallback.api.connect();
    expect(fallback.api.connectionState.value).toBe('polling');
    fallback.wrapper.unmount();

    // URL vacía -> degrada a polling
    vi.stubGlobal('WebSocket', FakeWebSocket as unknown as typeof WebSocket);
    const emptyUrl = mountComposable({ wsUrl: '' });
    emptyUrl.api.connect();
    expect(emptyUrl.api.connectionState.value).toBe('polling');
    emptyUrl.wrapper.unmount();
  });

  it('registra en useDiagnosticsCollector errores onerror y desconexiones anómalas omitiendo cierres normales o manuales', () => {
    const { uiDiagnosticBuffer } = useDiagnosticsCollector();
    expect(formatWsCloseMessage(4403, '  Origen inválido  ')).toBe(
      'Desconexión anómala WebSocket (código 4403: Origen inválido)',
    );
    expect(formatWsCloseMessage(1006, '   ')).toBe('Desconexión anómala WebSocket (código 1006)');

    let enabled = true;
    const wsUrl = 'ws://localhost:8080/ws/notificaciones';
    const { wrapper, api } = mountComposable({
      enabled: () => enabled,
      wsUrl,
      baseReconnectDelayMs: 500,
      maxReconnectAttempts: 3,
    });

    api.connect();
    const ws1 = FakeWebSocket.instances[0]!;
    ws1.triggerError();
    expect(uiDiagnosticBuffer.value).toHaveLength(1);
    expect(uiDiagnosticBuffer.value[0]).toMatchObject({
      categoria: 'HTTP_ERROR',
      mensaje: 'Error de transporte en canal WebSocket en vivo',
      url: wsUrl,
      status_code: null,
    });

    ws1.triggerClose(4403, 'Origen WebSocket no autorizado');
    expect(uiDiagnosticBuffer.value).toHaveLength(2);
    expect(uiDiagnosticBuffer.value[0]).toMatchObject({
      categoria: 'HTTP_ERROR',
      mensaje: 'Desconexión anómala WebSocket (código 4403: Origen WebSocket no autorizado)',
      url: wsUrl,
      status_code: null,
    });

    // Evento onerror sobre socket obsoleto (ya cerrado/reemplazado) NO contamina buffer
    ws1.triggerError();
    expect(uiDiagnosticBuffer.value).toHaveLength(2);

    // Desconexión anómala sin reason (1006) se registra sin dos puntos colgantes
    api.connect();
    const ws2 = FakeWebSocket.instances[1]!;
    ws2.triggerClose(1006);
    expect(uiDiagnosticBuffer.value).toHaveLength(3);
    expect(uiDiagnosticBuffer.value[0]).toMatchObject({
      categoria: 'HTTP_ERROR',
      mensaje: 'Desconexión anómala WebSocket (código 1006)',
      url: wsUrl,
      status_code: null,
    });

    // Cierre normal 1000 NO se registra como anomalía
    vi.advanceTimersByTime(500);
    const ws3 = FakeWebSocket.instances[2]!;
    ws3.triggerClose(1000, 'Cierre ordenado');
    expect(uiDiagnosticBuffer.value).toHaveLength(3);
    expect(api.connectionState.value).toBe('polling');

    // Desconexión cuando enabled=false NO registra error en onerror ni en onclose
    api.connect();
    const ws4 = FakeWebSocket.instances[3]!;
    enabled = false;
    ws4.triggerError();
    ws4.triggerClose(1006, 'Logout simultáneo');
    expect(uiDiagnosticBuffer.value).toHaveLength(3);

    // Desconexión manual disconnect() NO registra anomalía y desacopla listeners/timers
    enabled = true;
    api.connect();
    const ws5 = FakeWebSocket.instances[4]!;
    ws5.triggerOpen();
    // connect() mientras el socket ya está OPEN no abre segunda conexión
    api.connect();
    expect(FakeWebSocket.instances).toHaveLength(5);

    // Simula cierre transitorio con reconexión pendiente y cancela con disconnect()
    ws5.triggerClose(1006, undefined as unknown as string);
    expect(uiDiagnosticBuffer.value).toHaveLength(4);
    expect(uiDiagnosticBuffer.value[0].mensaje).toBe('Desconexión anómala WebSocket (código 1006)');
    expect(api.connectionState.value).toBe('reconnecting');

    api.disconnect();
    vi.advanceTimersByTime(5000);
    // Reconnect timer fue cancelado por clearTimers()
    expect(FakeWebSocket.instances).toHaveLength(5);

    // Listeners online/offline fueron removidos por detachNetworkListeners()
    const removeSpy = vi.spyOn(window, 'removeEventListener');
    window.dispatchEvent(new Event('online'));
    expect(FakeWebSocket.instances).toHaveLength(5);
    ws5.triggerOpen();
    expect(api.connectionState.value).toBe('disconnected');
    ws5.triggerError();
    ws5.triggerClose(1006, 'Cerrado localmente');
    expect(uiDiagnosticBuffer.value).toHaveLength(4);

    // Reconectar y desconectar de nuevo confirma remoción y re-adjunto de online/offline
    api.connect();
    const ws6 = FakeWebSocket.instances[5]!;
    ws6.triggerOpen();
    // Si offline ocurre después de reconectar tras disconnect(), listeners estaban activos
    window.dispatchEvent(new Event('offline'));
    expect(api.connectionState.value).toBe('polling');
    window.dispatchEvent(new Event('online'));
    expect(FakeWebSocket.instances).toHaveLength(7);
    const ws7 = FakeWebSocket.instances[6]!;
    // Si socket está en CLOSING, connect() abre una conexión nueva
    ws7.readyState = FakeWebSocket.CLOSING;
    api.connect();
    expect(FakeWebSocket.instances).toHaveLength(8);
    const ws8 = FakeWebSocket.instances[7]!;
    // connect() manual mientras hay reconnectTimer pendiente cancela el timer previo (clearTimers)
    ws8.triggerClose(1006, 'caída');
    expect(api.connectionState.value).toBe('reconnecting');
    api.connect();
    expect(FakeWebSocket.instances).toHaveLength(9);
    const ws9 = FakeWebSocket.instances[8]!;
    ws9.triggerOpen();
    vi.advanceTimersByTime(5000);
    expect(FakeWebSocket.instances).toHaveLength(9);

    // Segunda llamada a disconnect() sin listeners activos no vuelve a llamar removeEventListener
    api.disconnect();
    expect(removeSpy).toHaveBeenCalledWith('offline', expect.any(Function));
    expect(removeSpy).toHaveBeenCalledWith('online', expect.any(Function));
    const removeCallsAfterFirst = removeSpy.mock.calls.length;
    api.disconnect();
    expect(removeSpy).toHaveBeenCalledTimes(removeCallsAfterFirst);
    ws9.triggerOpen();
    expect(api.connectionState.value).toBe('disconnected');

    // Validar parseo estricto de titulo/detalle/timestamp no-string
    for (const invalidField of [
      { titulo: 123, detalle: 'ok', timestamp: '2026-11-28T00:00:00Z' },
      { titulo: 'ok', detalle: null, timestamp: '2026-11-28T00:00:00Z' },
      { titulo: 'ok', detalle: 'ok', timestamp: 999 },
    ]) {
      expect(
        parseRealtimeNotification(
          JSON.stringify({
            tipo: 'PAGO',
            condominio_id: 1,
            unidad_id: null,
            ...invalidField,
          }),
        ),
      ).toBeNull();
    }

    wrapper.unmount();
  });
});
