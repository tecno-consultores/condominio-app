// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { ref } from 'vue';
import { apiClient } from '../services/apiClient';

export type CategoriaEventoUi =
  'HTTP_ERROR' | 'VUE_EXCEPTION' | 'UNHANDLED_REJECTION' | 'NAVIGATION' | 'INFO' | 'MANUAL_NOTE';

export interface UiEventoDiagnosticoItem {
  timestamp: string;
  categoria: CategoriaEventoUi;
  mensaje: string;
  ruta: string;
  status_code?: number | null;
  url?: string | null;
  latencia_ms?: number | null;
}

export interface UiEventoDiagnosticoResponse {
  registrado: boolean;
  total_en_buffer: number;
}

export const MAX_DIAGNOSTIC_RING_ITEMS = 500;
const MAX_DIAGNOSTIC_LATENCY_MS = 600_000;
const UI_EVENTS_ENDPOINT = '/api/sistema/diagnostico/ui-eventos';
const PREAUTH_TELEMETRY_EXCLUDED_PATHS: ReadonlySet<string> = new Set([
  '/login',
  '/register',
  '/recuperar-clave',
  '/espera-aprobacion',
]);

const uiDiagnosticBuffer = ref<UiEventoDiagnosticoItem[]>([]);
let listenersAttached = false;

function isNavigatorOffline(): boolean {
  return typeof navigator !== 'undefined' && navigator.onLine === false;
}

function normalizeStatusCode(raw: unknown): number | null {
  if (typeof raw !== 'number' || !Number.isInteger(raw) || raw < 0 || raw > 599) {
    return null;
  }
  return raw;
}

function normalizeLatencyMs(raw: unknown): number | null {
  if (typeof raw !== 'number' || !Number.isFinite(raw) || raw < 0) {
    return null;
  }
  return Math.min(raw, MAX_DIAGNOSTIC_LATENCY_MS);
}

function shouldPostTelemetry(
  statusCode?: number | null,
  urlStr?: string | null,
  routePath?: string,
): boolean {
  const isSilentStatus = statusCode === 0 || statusCode === 401;
  const isExcludedUrl = Boolean(
    urlStr && (urlStr.includes('/api/auth/') || urlStr.includes('/api/sistema/diagnostico/')),
  );
  const isPreAuthRoute = Boolean(routePath && PREAUTH_TELEMETRY_EXCLUDED_PATHS.has(routePath));
  return !isNavigatorOffline() && !isSilentStatus && !isExcludedUrl && !isPreAuthRoute;
}

export async function reportDiagnosticEventToBackend(
  entry: UiEventoDiagnosticoItem,
): Promise<UiEventoDiagnosticoResponse | null> {
  try {
    return await apiClient.post<UiEventoDiagnosticoResponse>(UI_EVENTS_ENDPOINT, entry);
  } catch {
    return null;
  }
}

function postTelemetrySilently(entry: UiEventoDiagnosticoItem): void {
  void reportDiagnosticEventToBackend(entry);
}

export function pushDiagnosticEvent(
  event: Omit<UiEventoDiagnosticoItem, 'timestamp' | 'ruta'> & { ruta?: string },
): UiEventoDiagnosticoItem {
  const currentRoute =
    event.ruta || (typeof window !== 'undefined' ? window.location.pathname : '/');
  const entry: UiEventoDiagnosticoItem = {
    timestamp: new Date().toISOString(),
    categoria: event.categoria,
    mensaje: String(event.mensaje || 'Evento de diagnóstico de interfaz').slice(0, 1000),
    ruta: currentRoute.slice(0, 255),
    status_code: normalizeStatusCode(event.status_code),
    url: event.url ? event.url.slice(0, 500) : null,
    latencia_ms: normalizeLatencyMs(event.latencia_ms),
  };
  uiDiagnosticBuffer.value = [entry, ...uiDiagnosticBuffer.value].slice(
    0,
    MAX_DIAGNOSTIC_RING_ITEMS,
  );
  return entry;
}

export function clearDiagnosticsBuffer(): void {
  uiDiagnosticBuffer.value = [];
}

export function recordNavigationDiagnostic(path: string): UiEventoDiagnosticoItem {
  return pushDiagnosticEvent({
    categoria: 'NAVIGATION',
    mensaje: `Navegación hacia ${path || '/'}`,
    ruta: path || '/',
  });
}

function extractErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message) {
    return err.message;
  }
  if (typeof err === 'string' && err.trim()) {
    return err;
  }
  return fallback;
}

export function captureVueAppError(err: unknown, info?: string): UiEventoDiagnosticoItem {
  const baseMessage = extractErrorMessage(err, 'Excepción inesperada en Vue 3');
  const fullMessage = info ? `${baseMessage} [${info}]` : baseMessage;
  const rawStatus = (err as { status?: number } | null)?.status ?? null;
  const entry = pushDiagnosticEvent({
    categoria: 'VUE_EXCEPTION',
    mensaje: fullMessage,
    status_code: rawStatus,
  });
  if (shouldPostTelemetry(entry.status_code, null, entry.ruta)) {
    postTelemetrySilently(entry);
  }
  return entry;
}

function handleApiDiagnosticCustomEvent(evt: Event): void {
  const custom = evt as CustomEvent<{
    ok: boolean;
    status?: number;
    latencyMs?: number;
    url?: string;
  }>;
  const detail = custom.detail;
  const urlStr = String(detail?.url || '');
  if (!detail || detail.ok || urlStr.includes(UI_EVENTS_ENDPOINT)) {
    return;
  }
  const statusCode = detail.status ?? 0;
  const entry = pushDiagnosticEvent({
    categoria: 'HTTP_ERROR',
    mensaje: `HTTP ${statusCode} en ${detail.url ?? '/api'}`,
    status_code: statusCode,
    url: detail.url ?? null,
    latencia_ms: detail.latencyMs ?? null,
  });
  if (shouldPostTelemetry(entry.status_code, urlStr, entry.ruta)) {
    postTelemetrySilently(entry);
  }
}

function handleWindowErrorEvent(evt: ErrorEvent): void {
  if (!evt?.message) {
    return;
  }
  const entry = pushDiagnosticEvent({
    categoria: 'VUE_EXCEPTION',
    mensaje: evt.message,
    url: evt.filename || null,
  });
  if (shouldPostTelemetry(null, evt.filename, entry.ruta)) {
    postTelemetrySilently(entry);
  }
}

function handleUnhandledRejectionEvent(evt: PromiseRejectionEvent): void {
  const reason = evt?.reason;
  const message = extractErrorMessage(reason, 'Promesa rechazada sin controlador');
  const rawStatus = (reason as { status?: number } | null)?.status ?? null;
  const entry = pushDiagnosticEvent({
    categoria: 'UNHANDLED_REJECTION',
    mensaje: message,
    status_code: rawStatus,
  });
  if (shouldPostTelemetry(entry.status_code, null, entry.ruta)) {
    postTelemetrySilently(entry);
  }
}

function attachGlobalDiagnosticListeners(): void {
  if (listenersAttached || typeof window === 'undefined') {
    return;
  }
  listenersAttached = true;
  window.addEventListener('condominio:api-diagnostic-event', handleApiDiagnosticCustomEvent);
  window.addEventListener('error', handleWindowErrorEvent);
  window.addEventListener('unhandledrejection', handleUnhandledRejectionEvent);
}

export function resetDiagnosticListenersForTest(): void {
  if (listenersAttached && typeof window !== 'undefined') {
    window.removeEventListener('condominio:api-diagnostic-event', handleApiDiagnosticCustomEvent);
    window.removeEventListener('error', handleWindowErrorEvent);
    window.removeEventListener('unhandledrejection', handleUnhandledRejectionEvent);
  }
  listenersAttached = false;
  clearDiagnosticsBuffer();
}

export function useDiagnosticsCollector() {
  attachGlobalDiagnosticListeners();

  return {
    uiDiagnosticBuffer,
    pushDiagnosticEvent,
    captureVueAppError,
    recordNavigationDiagnostic,
    reportDiagnosticEventToBackend,
    clearDiagnosticBuffer: clearDiagnosticsBuffer,
  };
}
