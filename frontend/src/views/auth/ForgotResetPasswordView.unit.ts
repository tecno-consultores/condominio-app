// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ForgotResetPasswordView from './ForgotResetPasswordView.vue';
import { useAuthStore } from '../../stores/authStore';

describe('ForgotResetPasswordView.vue', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    HTMLDialogElement.prototype.showModal = vi.fn();
    HTMLDialogElement.prototype.close = vi.fn();
  });

  it('valida correo localmente sin red y muestra banner uniforme de recuperación exitosa', async () => {
    const authStore = useAuthStore();
    const forgotSpy = vi
      .spyOn(authStore, 'forgotPassword')
      .mockResolvedValueOnce('Instrucciones enviadas.')
      .mockResolvedValueOnce(
        'Si el correo electrónico se encuentra registrado, recibirás instrucciones para restablecer tu contraseña.',
      );

    const wrapper = mount(ForgotResetPasswordView, {
      global: {
        stubs: { 'router-link': { template: '<a><slot /></a>' } },
      },
    });

    await wrapper.find('#input-forgot-email').setValue('correo-invalido');
    await wrapper.find('#form-forgot-password').trigger('submit.prevent');
    expect(forgotSpy).not.toHaveBeenCalled();
    expect(wrapper.find('#forgot-error-banner').text()).toContain('correo electrónico válido');

    await wrapper.find('#input-forgot-email').setValue('propietario@condominio.test');
    await wrapper.find('#form-forgot-password').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#forgot-success-banner').text()).toContain('Si el correo');

    await wrapper.find('#form-forgot-password').trigger('submit.prevent');
    await flushPromises();

    expect(forgotSpy).toHaveBeenCalledWith('propietario@condominio.test');
    expect(wrapper.find('#forgot-success-banner').text()).toContain('Si el correo');
    expect(wrapper.find('#forgot-success-banner').text()).toContain('correo');

    // Error SMTP 503
    authStore.errorMessage = 'Servicio SMTP no disponible';
    forgotSpy.mockRejectedValueOnce(new Error('503'));
    await wrapper.find('#form-forgot-password').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#forgot-error-banner').text()).toContain('Servicio SMTP no disponible');
  });

  it('valida token/clave débil localmente, restablece con éxito (#reset-success-banner) y maneja ayuda', async () => {
    const authStore = useAuthStore();
    const resetSpy = vi
      .spyOn(authStore, 'resetPassword')
      .mockResolvedValueOnce('Contraseña actualizada exitosamente.')
      .mockResolvedValueOnce('Contraseña restablecida.');

    const wrapper = mount(ForgotResetPasswordView, {
      global: {
        stubs: { 'router-link': { template: '<a><slot /></a>' } },
      },
    });

    await wrapper.find('#input-reset-token').setValue('123');
    await wrapper.find('#input-reset-password').setValue('ClaveSegura2026!');
    await wrapper.find('#form-reset-password').trigger('submit.prevent');
    expect(resetSpy).not.toHaveBeenCalled();
    expect(wrapper.find('#reset-error-banner').text()).toContain('token de recuperación válido');

    await wrapper.find('#input-reset-token').setValue('fake-qa-reset-token-f2-123456');
    await wrapper.find('#input-reset-password').setValue('Corta1!');
    await wrapper.find('#form-reset-password').trigger('submit.prevent');
    expect(resetSpy).not.toHaveBeenCalled();
    expect(wrapper.find('#reset-error-banner').text()).toContain('entre 8 y 128 caracteres');

    await wrapper.find('#input-reset-password').setValue('ClaveSeguraNueva2026!');
    await wrapper.find('#form-reset-password').trigger('submit.prevent');
    await flushPromises();

    expect(resetSpy).toHaveBeenCalledWith('fake-qa-reset-token-f2-123456', 'ClaveSeguraNueva2026!');
    expect(wrapper.find('#reset-success-banner').text()).toContain('actualizada');

    await wrapper.find('#input-reset-token').setValue('fake-qa-reset-token-f2-123456');
    await wrapper.find('#input-reset-password').setValue('ClaveSeguraNueva2026!');
    await wrapper.find('#form-reset-password').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#reset-success-banner').text()).toContain('actualizada');

    // Error de token expirado
    authStore.errorMessage = 'Token expirado';
    resetSpy.mockRejectedValueOnce(new Error('400'));
    await wrapper.find('#input-reset-token').setValue('fake-qa-expired-token-00000000');
    await wrapper.find('#input-reset-password').setValue('ClaveSeguraNueva2026!');
    await wrapper.find('#form-reset-password').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#reset-error-banner').text()).toContain('Token expirado');

    // Ayuda contextual
    await wrapper.find('#btn-contextual-help').trigger('click');
    expect(wrapper.find('#dialog-contextual-help').exists()).toBe(true);
    await wrapper.find('#btn-close-help').trigger('click');
    expect(wrapper.find('#dialog-contextual-help').exists()).toBe(false);
  });
});
