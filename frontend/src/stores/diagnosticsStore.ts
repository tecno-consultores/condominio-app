// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { ref } from 'vue';
import { defineStore } from 'pinia';
import { apiClient } from '../services/apiClient';
import { registerSessionResetter } from './authStore';
import { resolveStoreError } from './storeErrors';
import {
  clearDiagnosticsBuffer,
  type UiEventoDiagnosticoItem,
} from '../composables/useDiagnosticsCollector';

export type FormatoPaqueteDiagnostico = 'zip' | 'tar.gz';
export type EstadoComponenteDiagnostico =
  'healthy' | 'degraded' | 'unhealthy' | 'not_configured' | 'not_detected';
export type EstadoGlobalDiagnostico = 'HEALTHY' | 'DEGRADED' | 'CRITICAL';

export interface ComponenteSaludDTO {
  componente: string;
  nombre: string;
  estado: EstadoComponenteDiagnostico;
  detectado: boolean;
  latencia_ms: number | null;
  detalle: string;
  lineas_disponibles: number | null;
}

export interface DiagnosticoResumenDTO {
  estado_general: EstadoGlobalDiagnostico;
  version: string;
  entorno: string;
  condominio_id: number;
  generado_en: string;
  limite_lineas: number;
  componentes: ComponenteSaludDTO[];
  conteo_lineas_api: number;
  conteo_lineas_worker: number;
  conteo_eventos_frontend: number;
  logs_api_recientes: string[];
  logs_worker_recientes: string[];
  eventos_frontend_recientes: Array<Record<string, unknown>>;
}

export interface DiagnosticoPaqueteRequestDTO {
  formato: FormatoPaqueteDiagnostico;
  limite_lineas: number;
  notas_operador: string | null;
  eventos_frontend: UiEventoDiagnosticoItem[];
}

export interface DiagnosticoPaqueteResponseDTO {
  filename: string;
  formato: FormatoPaqueteDiagnostico;
  content_type: string;
  tamano_bytes: number;
  secretos_redactados: number;
  archivos_incluidos: string[];
  generado_en: string;
  paquete_base64: string;
}

export function decodeBase64ToBytes(base64Data: string): Uint8Array {
  const binary = atob(base64Data);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

export function triggerBinaryBlobDownload(
  base64Data: string,
  filename: string,
  contentType: string,
): boolean {
  if (typeof window === 'undefined' || typeof document === 'undefined' || !base64Data) {
    return false;
  }
  const bytes = decodeBase64ToBytes(base64Data);
  if (bytes.byteLength === 0) {
    return false;
  }
  const blob = new Blob([bytes.buffer as ArrayBuffer], { type: contentType });
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = objectUrl;
  link.download = filename;
  link.rel = 'noopener';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(objectUrl);
  return true;
}

export const useDiagnosticsStore = defineStore('diagnostics', () => {
  const resumen = ref<DiagnosticoResumenDTO | null>(null);
  const lastBundleResult = ref<DiagnosticoPaqueteResponseDTO | null>(null);
  const isLoading = ref<boolean>(false);
  const isGeneratingBundle = ref<boolean>(false);
  const isStale = ref<boolean>(false);
  const errorMessage = ref<string | null>(null);
  const lastUpdatedAt = ref<number | null>(null);

  function resetState(): void {
    resumen.value = null;
    lastBundleResult.value = null;
    isLoading.value = false;
    isGeneratingBundle.value = false;
    isStale.value = false;
    errorMessage.value = null;
    lastUpdatedAt.value = null;
    clearDiagnosticsBuffer();
  }

  registerSessionResetter(resetState);

  async function fetchResumen(limiteLineas = 500): Promise<DiagnosticoResumenDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    const bounded = Math.max(50, Math.min(2000, Math.trunc(limiteLineas)));
    try {
      const data = await apiClient.get<DiagnosticoResumenDTO>(
        `/api/sistema/diagnostico/resumen?lineas=${bounded}`,
      );
      resumen.value = data;
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return data;
    } catch (err: unknown) {
      const resolved = await resolveStoreError(
        err,
        'No se pudo consultar el diagnóstico de componentes.',
        { isGetOperation: true, hasCachedData: resumen.value !== null },
      );
      isStale.value = resolved.isStale;
      errorMessage.value = resolved.message;
      throw err;
    } finally {
      isLoading.value = false;
    }
  }

  async function generarPaqueteSoporte(
    payload: DiagnosticoPaqueteRequestDTO,
    idempotencyKey?: string,
  ): Promise<DiagnosticoPaqueteResponseDTO> {
    isGeneratingBundle.value = true;
    errorMessage.value = null;
    try {
      const result = await apiClient.post<DiagnosticoPaqueteResponseDTO>(
        '/api/sistema/diagnostico/paquete',
        payload,
        idempotencyKey ? { idempotencyKey } : {},
      );
      lastBundleResult.value = result;
      return result;
    } catch (err: unknown) {
      const resolved = await resolveStoreError(
        err,
        'No se pudo generar el paquete de diagnóstico y logs.',
        { isGetOperation: false, hasCachedData: resumen.value !== null },
      );
      errorMessage.value = resolved.message;
      throw err;
    } finally {
      isGeneratingBundle.value = false;
    }
  }

  return {
    resumen,
    lastBundleResult,
    isLoading,
    isGeneratingBundle,
    isStale,
    errorMessage,
    lastUpdatedAt,
    resetState,
    fetchResumen,
    generarPaqueteSoporte,
  };
});
