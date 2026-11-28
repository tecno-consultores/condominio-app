// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ForceChangePasswordView from './ForceChangePasswordView.vue';
import { useAuthStore } from '../../stores/authStore';

const pushMock = vi.fn();

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: pushMock }),
  useRoute: () => ({ path: '/cambiar-clave-obligatorio' }),
}));

describe('ForceChangePasswordView.vue', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    pushMock.mockReset();
    HTMLDialogElement.prototype.showModal = vi.fn();
    HTMLDialogElement.prototype.close = vi.fn();
  });

  it('valida entradas, conserva sesión ante clave actual errónea y redirige a /dashboard al cambiar', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 1,
      nombre: 'Luis',
      cedula: 'V-1',
      correo: 'luis@condominio.test',
      telefono: '0414',
      es_activo: true,
      rol: 'INQUILINO',
      debe_cambiar_password: true,
    });

    const changeSpy = vi
      .spyOn(authStore, 'changePassword')
      .mockRejectedValueOnce(new Error('401'))
      .mockResolvedValueOnce({ mensaje: 'Actualizada', debe_cambiar_password: false });

    const wrapper = mount(ForceChangePasswordView);

    // Validación cliente: vacía, corta, igual
    await wrapper.find('#form-change-password').trigger('submit.prevent');
    expect(wrapper.find('#change-password-error-banner').text()).toContain('contraseña actual');
    expect(changeSpy).not.toHaveBeenCalled();

    await wrapper.find('#input-current-password').setValue('Temp1234!');
    await wrapper.find('#input-new-password').setValue('abc');
    await wrapper.find('#form-change-password').trigger('submit.prevent');
    expect(wrapper.find('#change-password-error-banner').text()).toContain('entre 8 y 128');

    await wrapper.find('#input-new-password').setValue('Temp1234!');
    await wrapper.find('#form-change-password').trigger('submit.prevent');
    expect(wrapper.find('#change-password-error-banner').text()).toContain('diferente');

    // Error 401/400 en servidor preserva sesión y muestra banner
    authStore.errorMessage = 'La contraseña actual es incorrecta.';
    await wrapper.find('#input-current-password').setValue('PasswordErroneo123!');
    await wrapper.find('#input-new-password').setValue('ClaveNuevaSegura2026!');
    await wrapper.find('#form-change-password').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#change-password-error-banner').text()).toContain('incorrecta');
    expect(authStore.isAuthenticated).toBe(true);
    expect(pushMock).not.toHaveBeenCalled();

    // Éxito -> /dashboard
    await wrapper.find('#input-current-password').setValue('ClaveSeguraTemp123!');
    await wrapper.find('#form-change-password').trigger('submit.prevent');
    await flushPromises();
    expect(changeSpy).toHaveBeenCalledWith(
      'ClaveSeguraTemp123!',
      'ClaveNuevaSegura2026!',
      expect.any(String),
    );
    expect(pushMock).toHaveBeenCalledWith('/dashboard');
  });

  it('permite cerrar sesión (#btn-logout) y abrir ayuda contextual', async () => {
    const authStore = useAuthStore();
    const logoutSpy = vi.spyOn(authStore, 'logout').mockResolvedValue();

    const wrapper = mount(ForceChangePasswordView);

    await wrapper.find('#btn-contextual-help').trigger('click');
    expect(wrapper.find('#dialog-contextual-help').exists()).toBe(true);
    await wrapper.find('#btn-close-help').trigger('click');
    expect(wrapper.find('#dialog-contextual-help').exists()).toBe(false);

    await wrapper.find('#btn-logout').trigger('click');
    await flushPromises();
    expect(logoutSpy).toHaveBeenCalledOnce();
    expect(pushMock).toHaveBeenCalledWith('/login');
  });

  it('ubica #btn-change-password-submit antes de #btn-theme-toggle en orden DOM sin colisión con /cambiar|actualizar|guardar/i', () => {
    const wrapper = mount(ForceChangePasswordView);
    const submitBtn = wrapper.find('#btn-change-password-submit');
    const themeBtn = wrapper.find('#btn-theme-toggle');

    expect(submitBtn.exists()).toBe(true);
    expect(themeBtn.exists()).toBe(true);
    expect(themeBtn.attributes('aria-label')).toBe('Cambiar a modo oscuro');
    expect(
      Boolean(
        submitBtn.element.compareDocumentPosition(themeBtn.element) &
        Node.DOCUMENT_POSITION_FOLLOWING,
      ),
    ).toBe(true);

    const buttons = wrapper.findAll('button');
    const submitIdx = buttons.findIndex((b) => b.attributes('id') === 'btn-change-password-submit');
    expect(submitIdx).toBe(0);

    const firstMatching = buttons.find((b) =>
      /cambiar|actualizar|guardar/i.test(`${b.attributes('aria-label') ?? ''} ${b.text()}`),
    );
    expect(firstMatching?.attributes('id')).toBe('btn-change-password-submit');
  });
});
