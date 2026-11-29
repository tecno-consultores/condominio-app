// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import { onBeforeUnmount, ref } from 'vue';
import { pushDiagnosticEvent } from './useDiagnosticsCollector';

export type WsEventTipo =
  | 'COMUNICADO'
  | 'PAGO'
  | 'PAQUETE'
  | 'PASE_QR'
  | 'CONSULTA'
  | 'INCIDENCIA'
  | 'SISTEMA'
  | 'CONFIGURACION_ACTUALIZADA';

export type RealtimeConnectionState = 'connected' | 'reconnecting' | 'polling' | 'disconnected';

export interface RealtimeNotificationEvent {
  tipo: WsEventTipo;
  condominio_id: number;
  unidad_id: number | null;
  titulo: string;
  detalle: string;
  timestamp: string;
}

export interface RealtimeNotificationsOptions {
  enabled?: () => boolean;
  wsUrl?: string;
  baseReconnectDelayMs?: number;
  maxReconnectDelayMs?: number;
  maxReconnectAttempts?: number;
  heartbeatIntervalMs?: number;
  onEvent?: (event: RealtimeNotificationEvent) => void;
}

export const VALID_WS_EVENT_TYPES: ReadonlySet<WsEventTipo> = new Set<WsEventTipo>([
  'COMUNICADO',
  'PAGO',
  'PAQUETE',
  'PASE_QR',
  'CONSULTA',
  'INCIDENCIA',
  'SISTEMA',
  'CONFIGURACION_ACTUALIZADA',
]);

export const TERMINAL_WS_CLOSE_CODES: ReadonlySet<number> = new Set<number>([1000, 4401, 4403]);

const DEFAULT_BASE_RECONNECT_MS = 400;
const DEFAULT_MAX_RECONNECT_MS = 15_000;
const DEFAULT_MAX_RECONNECT_ATTEMPTS = 8;
const DEFAULT_HEARTBEAT_MS = 25_000;
const MAX_RECENT_EVENTS = 20;

const EVENT_TYPE_LABELS: Record<WsEventTipo, string> = {
  COMUNICADO: 'Comunicado',
  PAGO: 'Pago',
  PAQUETE: 'Paquetería',
  PASE_QR: 'Acceso QR',
  CONSULTA: 'Consulta LPH',
  INCIDENCIA: 'Incidencia',
  SISTEMA: 'Sistema',
  CONFIGURACION_ACTUALIZADA: 'Configuración',
};

export function getEventTypeLabel(tipo: WsEventTipo): string {
  return EVENT_TYPE_LABELS[tipo];
}

export function buildRealtimeWsUrl(): string {
  if (typeof window === 'undefined') {
    return '';
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}/ws/notificaciones`;
}

export function computeBackoffDelayMs(attempt: number, baseMs: number, maxMs: number): number {
  const safeAttempt = Math.max(1, attempt);
  const exponential = baseMs * 2 ** (safeAttempt - 1);
  return Math.min(exponential, maxMs);
}

function isValidEventRecord(candidate: Record<string, unknown>): boolean {
  const tipo = candidate.tipo;
  if (typeof tipo !== 'string' || !VALID_WS_EVENT_TYPES.has(tipo as WsEventTipo)) {
    return false;
  }
  const unidadId = candidate.unidad_id;
  const validUnit = unidadId === null || typeof unidadId === 'number';
  return (
    typeof candidate.condominio_id === 'number' &&
    validUnit &&
    typeof candidate.titulo === 'string' &&
    typeof candidate.detalle === 'string' &&
    typeof candidate.timestamp === 'string'
  );
}

export function parseRealtimeNotification(raw: unknown): RealtimeNotificationEvent | null {
  if (typeof raw !== 'string') {
    return null;
  }
  const trimmed = raw.trim();
  if (!trimmed || trimmed === 'pong') {
    return null;
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return null;
  }
  const record = parsed as Record<string, unknown>;
  if (record.type === 'pong' || !isValidEventRecord(record)) {
    return null;
  }
  return {
    tipo: record.tipo as WsEventTipo,
    condominio_id: record.condominio_id as number,
    unidad_id: record.unidad_id as number | null,
    titulo: record.titulo as string,
    detalle: record.detalle as string,
    timestamp: record.timestamp as string,
  };
}

export function formatWsCloseMessage(code: number, reason: string): string {
  const trimmedReason = reason.trim();
  return trimmedReason
    ? `Desconexión anómala WebSocket (código ${code}: ${trimmedReason})`
    : `Desconexión anómala WebSocket (código ${code})`;
}

function recordWebSocketAnomaly(mensaje: string, url: string): void {
  pushDiagnosticEvent({
    categoria: 'HTTP_ERROR',
    mensaje,
    url,
  });
}

export function useRealtimeNotifications(options: RealtimeNotificationsOptions = {}) {
  const connectionState = ref<RealtimeConnectionState>('disconnected');
  const latestEvent = ref<RealtimeNotificationEvent | null>(null);
  const recentEvents = ref<RealtimeNotificationEvent[]>([]);
  const reconnectAttempts = ref(0);

  const isEnabled = options.enabled ?? (() => true);
  const baseDelayMs = options.baseReconnectDelayMs ?? DEFAULT_BASE_RECONNECT_MS;
  const maxDelayMs = options.maxReconnectDelayMs ?? DEFAULT_MAX_RECONNECT_MS;
  const maxAttempts = options.maxReconnectAttempts ?? DEFAULT_MAX_RECONNECT_ATTEMPTS;
  const heartbeatMs = options.heartbeatIntervalMs ?? DEFAULT_HEARTBEAT_MS;

  let socket: WebSocket | null = null;
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  let heartbeatTimer: ReturnType<typeof setInterval> | null = null;
  let manualDisconnect = false;
  let listenersAttached = false;

  function clearTimers(): void {
    if (reconnectTimer !== null) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (heartbeatTimer !== null) {
      clearInterval(heartbeatTimer);
      heartbeatTimer = null;
    }
  }

  function startHeartbeat(activeSocket: WebSocket): void {
    if (heartbeatTimer !== null) {
      clearInterval(heartbeatTimer);
    }
    heartbeatTimer = setInterval(() => {
      if (activeSocket.readyState === WebSocket.OPEN) {
        activeSocket.send('ping');
      }
    }, heartbeatMs);
  }

  function scheduleReconnect(): void {
    if (manualDisconnect || !isEnabled()) {
      connectionState.value = 'disconnected';
      return;
    }
    if (reconnectAttempts.value >= maxAttempts) {
      connectionState.value = 'polling';
      return;
    }
    reconnectAttempts.value += 1;
    connectionState.value = 'reconnecting';
    const delay = computeBackoffDelayMs(reconnectAttempts.value, baseDelayMs, maxDelayMs);
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null;
      connect();
    }, delay);
  }

  function handleMessage(event: MessageEvent): void {
    const parsed = parseRealtimeNotification(event.data);
    if (!parsed) {
      return;
    }
    latestEvent.value = parsed;
    recentEvents.value = [parsed, ...recentEvents.value].slice(0, MAX_RECENT_EVENTS);
    options.onEvent?.(parsed);
  }

  function handleClose(activeSocket: WebSocket, closeEvent: CloseEvent): void {
    if (socket !== activeSocket) {
      return;
    }
    socket = null;
    clearTimers();
    if (manualDisconnect || !isEnabled()) {
      connectionState.value = 'disconnected';
      return;
    }
    if (closeEvent.code !== 1000) {
      recordWebSocketAnomaly(
        formatWsCloseMessage(closeEvent.code, closeEvent.reason ?? ''),
        activeSocket.url,
      );
    }
    if (TERMINAL_WS_CLOSE_CODES.has(closeEvent.code)) {
      connectionState.value = 'polling';
      return;
    }
    scheduleReconnect();
  }

  function handleOffline(): void {
    clearTimers();
    if (socket) {
      const current = socket;
      socket = null;
      current.close(3000, 'offline');
    }
    if (isEnabled() && !manualDisconnect) {
      connectionState.value = 'polling';
    }
  }

  function handleOnline(): void {
    if (!manualDisconnect && isEnabled() && socket === null) {
      reconnectAttempts.value = 0;
      connect();
    }
  }

  function attachNetworkListeners(): void {
    if (listenersAttached || typeof window === 'undefined') {
      return;
    }
    window.addEventListener('offline', handleOffline);
    window.addEventListener('online', handleOnline);
    listenersAttached = true;
  }

  function detachNetworkListeners(): void {
    if (!listenersAttached || typeof window === 'undefined') {
      return;
    }
    window.removeEventListener('offline', handleOffline);
    window.removeEventListener('online', handleOnline);
    listenersAttached = false;
  }

  function connect(): void {
    if (!isEnabled()) {
      return;
    }
    if (typeof WebSocket === 'undefined') {
      connectionState.value = 'polling';
      return;
    }
    if (socket !== null && socket.readyState <= WebSocket.OPEN) {
      return;
    }
    const url = options.wsUrl ?? buildRealtimeWsUrl();
    if (!url) {
      connectionState.value = 'polling';
      return;
    }
    manualDisconnect = false;
    attachNetworkListeners();
    clearTimers();

    const ws = new WebSocket(url);
    socket = ws;

    ws.onopen = () => {
      if (socket !== ws) {
        return;
      }
      reconnectAttempts.value = 0;
      connectionState.value = 'connected';
      startHeartbeat(ws);
    };
    ws.onmessage = handleMessage;
    ws.onclose = (closeEvent) => handleClose(ws, closeEvent);
    ws.onerror = () => {
      if (socket !== ws || manualDisconnect || !isEnabled()) {
        return;
      }
      recordWebSocketAnomaly('Error de transporte en canal WebSocket en vivo', url);
    };
  }

  function disconnect(): void {
    manualDisconnect = true;
    clearTimers();
    detachNetworkListeners();
    if (socket) {
      const current = socket;
      socket = null;
      current.close(1000, 'Sesión finalizada');
    }
    connectionState.value = 'disconnected';
  }

  function dismissLatest(): void {
    latestEvent.value = null;
  }

  onBeforeUnmount(() => {
    disconnect();
  });

  return {
    connectionState,
    latestEvent,
    recentEvents,
    reconnectAttempts,
    connect,
    disconnect,
    dismissLatest,
  };
}
