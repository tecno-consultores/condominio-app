// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { apiClient, ApiError } from '../../services/apiClient';
import {
  DEFAULT_FEATURE_FLAGS,
  FEATURE_FLAG_CATALOG,
  type ConfiguracionCondominioDTO,
} from '../../stores/featureFlagsStore';
import AdminFeatureFlagsView from './AdminFeatureFlagsView.vue';

function buildConfig(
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

describe('AdminFeatureFlagsView.vue (Panel de 9 Feature Flags y Seguridad)', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it('carga y renderiza los 9 módulos, guarda cambios válidos y refresca manualmente', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue(buildConfig());
    const putSpy = vi.spyOn(apiClient, 'put').mockResolvedValue(
      buildConfig({
        funciones: { ...DEFAULT_FEATURE_FLAGS, paqueteria_garita: false },
        timeout_inactividad_admin_min: 10,
        timeout_inactividad_residente_min: 45,
        exigir_2fa_privilegiados: true,
      }),
    );

    const wrapper = mount(AdminFeatureFlagsView);
    await flushPromises();

    expect(getSpy).toHaveBeenCalledWith('/api/sistema/configuracion/funciones');
    for (const item of FEATURE_FLAG_CATALOG) {
      expect(wrapper.find(`#flag-${item.key}`).exists()).toBe(true);
    }

    await wrapper.find('#flag-paqueteria_garita').setValue(false);
    await wrapper.find('#timeout-admin-min').setValue(10);
    await wrapper.find('#timeout-residente-min').setValue(45);
    await wrapper.find('#flag-exigir-2fa-priv').setValue(true);

    await wrapper.find('#form-feature-flags').trigger('submit');
    await flushPromises();

    expect(putSpy).toHaveBeenCalledTimes(1);
    expect(wrapper.find('#flags-success-banner').exists()).toBe(true);
    expect(wrapper.find('#flags-success-banner').text()).toContain('Configuración guardada');

    await wrapper.find('#btn-refresh-feature-flags').trigger('click');
    await flushPromises();
    expect(getSpy.mock.calls.length).toBeGreaterThanOrEqual(2);
    wrapper.unmount();
  });

  it('rechaza timeouts fuera de rango [5..120] y muestra errores de API', async () => {
    vi.spyOn(apiClient, 'get').mockResolvedValue(buildConfig());
    const putSpy = vi
      .spyOn(apiClient, 'put')
      .mockRejectedValueOnce(new ApiError(403, 'Permisos insuficientes'));

    const wrapper = mount(AdminFeatureFlagsView);
    await flushPromises();

    await wrapper.find('#timeout-admin-min').setValue('3');
    await wrapper.find('#form-feature-flags').trigger('submit');
    await flushPromises();
    expect(putSpy).not.toHaveBeenCalled();
    expect(wrapper.find('#flags-error-banner').text()).toContain('entre 5 y 120');

    await wrapper.find('#timeout-admin-min').setValue('abc');
    await wrapper.find('#form-feature-flags').trigger('submit');
    await flushPromises();
    expect(putSpy).not.toHaveBeenCalled();

    await wrapper.find('#timeout-admin-min').setValue('20');
    await wrapper.find('#timeout-residente-min').setValue('35');
    await wrapper.find('#form-feature-flags').trigger('submit');
    await flushPromises();
    expect(putSpy).toHaveBeenCalledTimes(1);
    expect(wrapper.find('#flags-error-banner').text()).toContain('Permisos insuficientes');
    wrapper.unmount();
  });
});
