// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createPinia, setActivePinia } from 'pinia';
import { apiClient, ApiError } from '../services/apiClient';
import { useAuthStore } from './authStore';
import {
  DEFAULT_FEATURE_FLAGS,
  FEATURE_FLAG_CATALOG,
  useFeatureFlagsStore,
  type ConfiguracionCondominioDTO,
} from './featureFlagsStore';

function buildConfigResponse(
  overrides: Partial<ConfiguracionCondominioDTO> = {},
): ConfiguracionCondominioDTO {
  return {
    condominio_id: 1,
    funciones: { ...DEFAULT_FEATURE_FLAGS },
    timeout_inactividad_admin_min: 15,
    timeout_inactividad_residente_min: 30,
    exigir_2fa_privilegiados: false,
    actualizado_en: '2026-11-28T12:00:00Z',
    ...overrides,
  };
}

describe('featureFlagsStore.ts (Feature Flags 9 módulos + Timeout + 2FA)', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it('inicia con los 9 módulos activos por defecto y expone el catálogo completo', () => {
    const store = useFeatureFlagsStore();
    expect(FEATURE_FLAG_CATALOG).toHaveLength(9);
    expect(store.enabledCount).toBe(9);
    expect(store.isLoaded).toBe(false);
    expect(store.timeoutInactividadAdminMin).toBe(15);
    expect(store.timeoutInactividadResidenteMin).toBe(30);
    expect(store.exigir2faPrivilegiados).toBe(false);
    expect(store.isEnabled('paqueteria_garita')).toBe(true);
    expect(store.isEnabled('complementos_estacionamiento_maletero')).toBe(true);
  });

  it('carga configuración desde API, reutiliza caché salvo force=true y normaliza flags parciales', async () => {
    const store = useFeatureFlagsStore();
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValueOnce(
      buildConfigResponse({
        funciones: {
          ...DEFAULT_FEATURE_FLAGS,
          paqueteria_garita: false,
          incidencias: false,
        },
        timeout_inactividad_admin_min: 12,
        timeout_inactividad_residente_min: 45,
        exigir_2fa_privilegiados: true,
        actualizado_en: null,
      }),
    );

    const first = await store.fetchConfig();
    expect(getSpy).toHaveBeenCalledTimes(1);
    expect(getSpy).toHaveBeenCalledWith('/api/sistema/configuracion/funciones');
    expect(first?.timeout_inactividad_admin_min).toBe(12);
    expect(first?.timeout_inactividad_residente_min).toBe(45);
    expect(first?.exigir_2fa_privilegiados).toBe(true);
    expect(store.isLoaded).toBe(true);
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBeNull();
    expect(store.lastUpdatedAt).not.toBeNull();
    expect(store.enabledCount).toBe(7);
    expect(store.isEnabled('paqueteria_garita')).toBe(false);
    expect(store.isEnabled('incidencias')).toBe(false);
    expect(store.isEnabled('areas_sociales')).toBe(true);
    expect(store.exigir2faPrivilegiados).toBe(true);
    expect(store.actualizadoEn).toBeNull();

    // Llamada sin force usa caché local y devuelve snapshot exacto
    const cached = await store.fetchConfig();
    expect(getSpy).toHaveBeenCalledTimes(1);
    expect(cached).toEqual({
      condominio_id: 1,
      funciones: { ...DEFAULT_FEATURE_FLAGS, paqueteria_garita: false, incidencias: false },
      timeout_inactividad_admin_min: 12,
      timeout_inactividad_residente_min: 45,
      exigir_2fa_privilegiados: true,
      actualizado_en: null,
    });

    // Llamada con force=true verifica isLoading en vuelo y normaliza flags no-booleanos
    let loadingInFlight = false;
    getSpy.mockImplementationOnce(async () => {
      loadingInFlight = store.isLoading;
      return buildConfigResponse({
        funciones: {
          paqueteria_garita: 'invalido' as unknown as boolean,
          incidencias: false,
        } as unknown as ConfiguracionCondominioDTO['funciones'],
      });
    });
    await store.fetchConfig(true);
    expect(loadingInFlight).toBe(true);
    expect(store.isLoading).toBe(false);
    expect(getSpy).toHaveBeenCalledTimes(2);
    expect(store.isEnabled('paqueteria_garita')).toBe(true);
    expect(store.isEnabled('incidencias')).toBe(false);
    expect(store.enabledCount).toBe(8);

    // Payload con funciones null cae limpiamente en DEFAULT_FEATURE_FLAGS
    store.applyConfig(
      buildConfigResponse({
        funciones: null as unknown as ConfiguracionCondominioDTO['funciones'],
      }),
    );
    expect(store.enabledCount).toBe(9);
  });

  it('maneja error de red/API en fetchConfig preservando mensaje y estado stale', async () => {
    const store = useFeatureFlagsStore();
    vi.spyOn(apiClient, 'get').mockRejectedValueOnce(new TypeError('Failed to fetch'));
    const resCold = await store.fetchConfig(true);
    expect(resCold).toBeNull();
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBe(
      'No se pudo cargar la configuración de módulos del condominio.',
    );

    store.applyConfig(buildConfigResponse());
    vi.spyOn(apiClient, 'get').mockRejectedValueOnce(new TypeError('Failed to fetch'));

    const res = await store.fetchConfig(true);
    expect(res).toBeNull();
    expect(store.isLoading).toBe(false);
    expect(store.isStale).toBe(true);
    expect(store.errorMessage).toBe(
      'No se pudo cargar la configuración de módulos del condominio.',
    );
  });

  it('guarda configuración con Idempotency-Key y propaga error ante 403/422 sin marcar stale', async () => {
    const store = useFeatureFlagsStore();
    const putSpy = vi.spyOn(apiClient, 'put').mockResolvedValueOnce(
      buildConfigResponse({
        funciones: { ...DEFAULT_FEATURE_FLAGS, cartas_consulta: false },
        timeout_inactividad_admin_min: 10,
        timeout_inactividad_residente_min: 25,
        exigir_2fa_privilegiados: true,
      }),
    );

    const saved = await store.updateConfig(
      {
        funciones: { ...DEFAULT_FEATURE_FLAGS, cartas_consulta: false },
        timeout_inactividad_admin_min: 10,
        timeout_inactividad_residente_min: 25,
        exigir_2fa_privilegiados: true,
      },
      'idem-config-1234',
    );
    expect(putSpy).toHaveBeenCalledWith(
      '/api/sistema/configuracion/funciones',
      expect.objectContaining({ timeout_inactividad_admin_min: 10 }),
      { idempotencyKey: 'idem-config-1234' },
    );
    expect(saved.funciones.cartas_consulta).toBe(false);
    expect(store.isEnabled('cartas_consulta')).toBe(false);
    expect(store.isSaving).toBe(false);

    // Sin idempotencyKey genera una automáticamente
    putSpy.mockResolvedValueOnce(buildConfigResponse());
    await store.updateConfig({
      funciones: { ...DEFAULT_FEATURE_FLAGS },
      timeout_inactividad_admin_min: 15,
      timeout_inactividad_residente_min: 30,
      exigir_2fa_privilegiados: false,
    });
    expect(putSpy).toHaveBeenCalledTimes(2);
    const secondOpts = putSpy.mock.calls[1]?.[2] as { idempotencyKey?: string } | undefined;
    expect(secondOpts?.idempotencyKey?.length).toBeGreaterThanOrEqual(8);

    // Error 403 propaga excepción sin marcar stale
    putSpy.mockRejectedValueOnce(new ApiError(403, 'Exclusivo ADMINISTRADOR'));
    await expect(
      store.updateConfig({
        funciones: { ...DEFAULT_FEATURE_FLAGS },
        timeout_inactividad_admin_min: 15,
        timeout_inactividad_residente_min: 30,
        exigir_2fa_privilegiados: false,
      }),
    ).rejects.toThrow('Exclusivo ADMINISTRADOR');
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBe('Exclusivo ADMINISTRADOR');
    expect(store.isSaving).toBe(false);
  });

  it('reinicia su estado automáticamente al limpiar la sesión en authStore', () => {
    const authStore = useAuthStore();
    const store = useFeatureFlagsStore();
    store.applyConfig(
      buildConfigResponse({
        funciones: { ...DEFAULT_FEATURE_FLAGS, incidencias: false },
        timeout_inactividad_admin_min: 8,
        exigir_2fa_privilegiados: true,
      }),
    );
    expect(store.isLoaded).toBe(true);
    expect(store.isEnabled('incidencias')).toBe(false);

    authStore.clearSession();
    expect(store.isLoaded).toBe(false);
    expect(store.isLoading).toBe(false);
    expect(store.isSaving).toBe(false);
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBeNull();
    expect(store.lastUpdatedAt).toBeNull();
    expect(store.actualizadoEn).toBeNull();
    expect(store.isEnabled('incidencias')).toBe(true);
    expect(store.timeoutInactividadAdminMin).toBe(15);
    expect(store.timeoutInactividadResidenteMin).toBe(30);
    expect(store.exigir2faPrivilegiados).toBe(false);
  });
});
