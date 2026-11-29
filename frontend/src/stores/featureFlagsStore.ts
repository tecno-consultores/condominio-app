// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { defineStore } from 'pinia';
import { computed, ref } from 'vue';
import { apiClient } from '../services/apiClient';
import { generateIdempotencyKey } from '../utils/security';
import { registerSessionResetter } from './authStore';
import { resolveStoreError } from './storeErrors';

export type FeatureFlagKey =
  | 'paqueteria_garita'
  | 'pases_visita_qr'
  | 'areas_sociales'
  | 'cartas_consulta'
  | 'galeria_voceros'
  | 'tareas_conserjeria'
  | 'bitacora_actas'
  | 'incidencias'
  | 'complementos_estacionamiento_maletero';

export type FeatureFlagsMap = Record<FeatureFlagKey, boolean>;

export interface FeatureFlagMetadata {
  key: FeatureFlagKey;
  label: string;
  description: string;
  group: 'ACCESOS' | 'COMUNIDAD' | 'OPERACIONES' | 'ESTRUCTURA';
}

export interface ConfiguracionCondominioDTO {
  condominio_id: number;
  funciones: FeatureFlagsMap;
  timeout_inactividad_admin_min: number;
  timeout_inactividad_residente_min: number;
  exigir_2fa_privilegiados: boolean;
  actualizado_en: string | null;
}

export interface ConfiguracionCondominioUpdateDTO {
  funciones: FeatureFlagsMap;
  timeout_inactividad_admin_min: number;
  timeout_inactividad_residente_min: number;
  exigir_2fa_privilegiados: boolean;
}

export const FEATURE_FLAG_CATALOG: readonly FeatureFlagMetadata[] = [
  {
    key: 'paqueteria_garita',
    label: 'Paquetería en Garita',
    description: 'Registro y entrega de encomiendas recibidas en conserjería.',
    group: 'ACCESOS',
  },
  {
    key: 'pases_visita_qr',
    label: 'Pases de Visita QR y Escáner',
    description: 'Generación de pases QR firmados y validación en garita.',
    group: 'ACCESOS',
  },
  {
    key: 'areas_sociales',
    label: 'Reserva de Áreas Sociales',
    description: 'Calendario de salones/áreas comunes, solvencia e inspección.',
    group: 'COMUNIDAD',
  },
  {
    key: 'cartas_consulta',
    label: 'Cartas Consulta (Art. 23 LPH)',
    description: 'Votaciones comunitarias ponderadas por alícuota con firma HMAC.',
    group: 'COMUNIDAD',
  },
  {
    key: 'galeria_voceros',
    label: 'Galería de Voceros',
    description: 'Publicación mensual de fotografías de inspección de áreas comunes.',
    group: 'COMUNIDAD',
  },
  {
    key: 'tareas_conserjeria',
    label: 'Tareas de Conserjería',
    description: 'Plantillas periódicas y checklist diario operativo.',
    group: 'OPERACIONES',
  },
  {
    key: 'bitacora_actas',
    label: 'Bitácora de Actas',
    description: 'Historial cronológico de minutas y actas de la Junta.',
    group: 'COMUNIDAD',
  },
  {
    key: 'incidencias',
    label: 'Embudo de Incidencias',
    description: 'Reporte vecinal de averías y adhesiones comunitarias.',
    group: 'OPERACIONES',
  },
  {
    key: 'complementos_estacionamiento_maletero',
    label: 'Estacionamientos y Maleteros',
    description: 'Gestión de puestos de estacionamiento y maleteros vinculados a unidades.',
    group: 'ESTRUCTURA',
  },
];

export const DEFAULT_FEATURE_FLAGS: FeatureFlagsMap = {
  paqueteria_garita: true,
  pases_visita_qr: true,
  areas_sociales: true,
  cartas_consulta: true,
  galeria_voceros: true,
  tareas_conserjeria: true,
  bitacora_actas: true,
  incidencias: true,
  complementos_estacionamiento_maletero: true,
};

export const DEFAULT_TIMEOUT_ADMIN_MIN = 15;
export const DEFAULT_TIMEOUT_RESIDENTE_MIN = 30;

function normalizeFeatureFlags(raw?: Partial<FeatureFlagsMap> | null): FeatureFlagsMap {
  const merged: FeatureFlagsMap = { ...DEFAULT_FEATURE_FLAGS };
  if (!raw) {
    return merged;
  }
  for (const item of FEATURE_FLAG_CATALOG) {
    if (typeof raw[item.key] === 'boolean') {
      merged[item.key] = raw[item.key] as boolean;
    }
  }
  return merged;
}

export const useFeatureFlagsStore = defineStore('featureFlags', () => {
  const funciones = ref<FeatureFlagsMap>({ ...DEFAULT_FEATURE_FLAGS });
  const timeoutInactividadAdminMin = ref<number>(DEFAULT_TIMEOUT_ADMIN_MIN);
  const timeoutInactividadResidenteMin = ref<number>(DEFAULT_TIMEOUT_RESIDENTE_MIN);
  const exigir2faPrivilegiados = ref<boolean>(false);
  const actualizadoEn = ref<string | null>(null);
  const isLoaded = ref<boolean>(false);
  const isLoading = ref<boolean>(false);
  const isSaving = ref<boolean>(false);
  const isStale = ref<boolean>(false);
  const errorMessage = ref<string | null>(null);
  const lastUpdatedAt = ref<number | null>(null);

  const enabledCount = computed<number>(
    () => Object.values(funciones.value).filter((active) => active).length,
  );

  function applyConfig(payload: ConfiguracionCondominioDTO): void {
    funciones.value = normalizeFeatureFlags(payload.funciones);
    timeoutInactividadAdminMin.value = payload.timeout_inactividad_admin_min;
    timeoutInactividadResidenteMin.value = payload.timeout_inactividad_residente_min;
    exigir2faPrivilegiados.value = Boolean(payload.exigir_2fa_privilegiados);
    actualizadoEn.value = payload.actualizado_en ?? null;
    isLoaded.value = true;
    isStale.value = false;
    errorMessage.value = null;
    lastUpdatedAt.value = Date.now();
  }

  function resetState(): void {
    funciones.value = { ...DEFAULT_FEATURE_FLAGS };
    timeoutInactividadAdminMin.value = DEFAULT_TIMEOUT_ADMIN_MIN;
    timeoutInactividadResidenteMin.value = DEFAULT_TIMEOUT_RESIDENTE_MIN;
    exigir2faPrivilegiados.value = false;
    actualizadoEn.value = null;
    isLoaded.value = false;
    isLoading.value = false;
    isSaving.value = false;
    isStale.value = false;
    errorMessage.value = null;
    lastUpdatedAt.value = null;
  }

  function isEnabled(key: FeatureFlagKey): boolean {
    return funciones.value[key] !== false;
  }

  async function fetchConfig(force = false): Promise<ConfiguracionCondominioDTO | null> {
    if (isLoaded.value && !force) {
      return {
        condominio_id: 1,
        funciones: { ...funciones.value },
        timeout_inactividad_admin_min: timeoutInactividadAdminMin.value,
        timeout_inactividad_residente_min: timeoutInactividadResidenteMin.value,
        exigir_2fa_privilegiados: exigir2faPrivilegiados.value,
        actualizado_en: actualizadoEn.value,
      };
    }
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const response = await apiClient.get<ConfiguracionCondominioDTO>(
        '/api/sistema/configuracion/funciones',
      );
      applyConfig(response);
      return response;
    } catch (error) {
      const parsed = await resolveStoreError(
        error,
        'No se pudo cargar la configuración de módulos del condominio.',
        { isGetOperation: true, hasCachedData: isLoaded.value },
      );
      isStale.value = parsed.isStale;
      errorMessage.value = parsed.message;
      return null;
    } finally {
      isLoading.value = false;
    }
  }

  async function updateConfig(
    payload: ConfiguracionCondominioUpdateDTO,
    idempotencyKey?: string,
  ): Promise<ConfiguracionCondominioDTO> {
    isSaving.value = true;
    errorMessage.value = null;
    try {
      const key = idempotencyKey || generateIdempotencyKey();
      const response = await apiClient.put<ConfiguracionCondominioDTO>(
        '/api/sistema/configuracion/funciones',
        payload,
        { idempotencyKey: key },
      );
      applyConfig(response);
      return response;
    } catch (error) {
      const parsed = await resolveStoreError(
        error,
        'No se pudo guardar la configuración de módulos del condominio.',
        { isGetOperation: false, hasCachedData: false },
      );
      isStale.value = false;
      errorMessage.value = parsed.message;
      throw error;
    } finally {
      isSaving.value = false;
    }
  }

  registerSessionResetter(resetState);

  return {
    funciones,
    timeoutInactividadAdminMin,
    timeoutInactividadResidenteMin,
    exigir2faPrivilegiados,
    actualizadoEn,
    isLoaded,
    isLoading,
    isSaving,
    isStale,
    errorMessage,
    lastUpdatedAt,
    enabledCount,
    isEnabled,
    applyConfig,
    resetState,
    fetchConfig,
    updateConfig,
  };
});
