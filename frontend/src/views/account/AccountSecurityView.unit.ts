// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import AccountSecurityView from './AccountSecurityView.vue';
import { useAuthStore, type UsuarioPerfil } from '../../stores/authStore';
import { useFeatureFlagsStore } from '../../stores/featureFlagsStore';

const BASE_USER: UsuarioPerfil = {
  id: 10,
  nombre: 'Elena Residente',
  cedula: 'V-19000111',
  correo: 'elena@condo.test',
  telefono: '+584121112233',
  es_activo: true,
  rol: 'PROPIETARIO',
  totp_enabled: false,
  codigos_recuperacion_restantes: 0,
};

describe('AccountSecurityView.vue (/mi-cuenta — Hito 30)', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it('muestra nombre y cédula solo lectura, actualiza teléfono y soporta cambio de correo inmediato y por código SMTP', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({ ...BASE_USER });

    const updateProfileSpy = vi.spyOn(authStore, 'updateMyProfile').mockResolvedValue({
      ...BASE_USER,
      telefono: '+584149990000',
    });
    const reqEmailSpy = vi
      .spyOn(authStore, 'requestEmailChange')
      .mockResolvedValueOnce({
        estado: 'PENDIENTE_VERIFICACION',
        correo: 'elena.nueva@condo.test',
        mensaje: 'Código enviado al nuevo correo.',
      })
      .mockResolvedValueOnce({
        estado: 'ACTUALIZADO',
        correo: 'elena.directa@condo.test',
        mensaje: 'Correo actualizado.',
      });
    const confEmailSpy = vi.spyOn(authStore, 'confirmEmailChange').mockResolvedValue({
      estado: 'ACTUALIZADO',
      correo: 'elena.nueva@condo.test',
      mensaje: 'Nuevo correo verificado y actualizado.',
    });

    const wrapper = mount(AccountSecurityView);
    expect(wrapper.find('#account-readonly-nombre').text()).toBe('Elena Residente');
    expect(wrapper.find('#account-readonly-cedula').text()).toBe('V-19000111');

    // Validación de teléfono corto
    await wrapper.find('#input-account-telefono').setValue('123');
    await wrapper.find('#form-account-perfil').trigger('submit');
    expect(wrapper.find('#account-error-banner').text()).toContain('entre 5 y 30 caracteres');

    // Guardar teléfono válido
    await wrapper.find('#input-account-telefono').setValue('+584149990000');
    await wrapper.find('#form-account-perfil').trigger('submit');
    await flushPromises();
    expect(updateProfileSpy).toHaveBeenCalledWith('+584149990000');
    expect(wrapper.find('#account-success-banner').text()).toContain('actualizado correctamente');

    // Cambio de correo con confirmación SMTP
    await wrapper.find('#input-nuevo-correo').setValue('elena.nueva@condo.test');
    await wrapper.find('#input-correo-password').setValue('ClaveActual123!');
    await wrapper.find('#form-account-correo').trigger('submit');
    await flushPromises();
    expect(reqEmailSpy).toHaveBeenCalledWith(
      'elena.nueva@condo.test',
      'ClaveActual123!',
      undefined,
    );
    expect(wrapper.find('#form-confirm-account-correo').exists()).toBe(true);

    await wrapper.find('#input-email-verify-code').setValue('654321');
    await wrapper.find('#form-confirm-account-correo').trigger('submit');
    await flushPromises();
    expect(confEmailSpy).toHaveBeenCalledWith('654321');
    expect(wrapper.find('#form-confirm-account-correo').exists()).toBe(false);
    expect(wrapper.find('#account-success-banner').text()).toContain('verificado');

    // Cambio inmediato sin verificación SMTP
    await wrapper.find('#input-nuevo-correo').setValue('elena.directa@condo.test');
    await wrapper.find('#input-correo-password').setValue('ClaveActual123!');
    await wrapper.find('#form-account-correo').trigger('submit');
    await flushPromises();
    expect(wrapper.find('#account-success-banner').text()).toContain('Correo actualizado');
  });

  it('navega por teclado entre pestañas ARIA y valida cambio voluntario de contraseña', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({ ...BASE_USER, totp_enabled: true });
    const changePwdSpy = vi.spyOn(authStore, 'changeMyPassword').mockResolvedValue({
      mensaje: 'Contraseña actualizada exitosamente.',
      debe_cambiar_password: false,
    });

    const wrapper = mount(AccountSecurityView);
    await wrapper.find('#tab-cuenta-perfil').trigger('keydown', { key: 'ArrowRight' });
    expect(wrapper.find('#panel-cuenta-password').exists()).toBe(true);

    // Contraseñas no coinciden
    await wrapper.find('#input-pwd-actual').setValue('ClaveActual123!');
    await wrapper.find('#input-pwd-nueva').setValue('ClaveNueva123!');
    await wrapper.find('#input-pwd-confirmar').setValue('OtraClave123!');
    await wrapper.find('#form-account-password').trigger('submit');
    expect(wrapper.find('#account-error-banner').text()).toContain('no coincide');

    // Cambio exitoso con step-up 2FA
    await wrapper.find('#input-pwd-confirmar').setValue('ClaveNueva123!');
    await wrapper.find('#input-pwd-totp').setValue('123456');
    await wrapper.find('#form-account-password').trigger('submit');
    await flushPromises();
    expect(changePwdSpy).toHaveBeenCalledWith('ClaveActual123!', 'ClaveNueva123!', '123456');
    expect(wrapper.find('#account-success-banner').text()).toContain('actualizada exitosamente');

    // Navegación End/Home/ArrowLeft
    await wrapper.find('#tab-cuenta-password').trigger('keydown', { key: 'End' });
    expect(wrapper.find('#panel-cuenta-2fa').exists()).toBe(true);
    await wrapper.find('#tab-cuenta-2fa').trigger('keydown', { key: 'Home' });
    expect(wrapper.find('#panel-cuenta-perfil').exists()).toBe(true);
    await wrapper.find('#tab-cuenta-perfil').trigger('keydown', { key: 'ArrowLeft' });
    expect(wrapper.find('#panel-cuenta-2fa').exists()).toBe(true);
  });

  it('permite activar 2FA con QR SVG local, descargar 8 códigos de recuperación y desactivar 2FA respetando política', async () => {
    const authStore = useAuthStore();
    const featureFlagsStore = useFeatureFlagsStore();
    authStore.setProfileForTesting({ ...BASE_USER });

    const startSpy = vi.spyOn(authStore, 'start2faSetup').mockResolvedValue({
      secret_manual: 'FAKEBASE32MOCK77',
      otpauth_uri: 'otpauth://totp/Condominio:elena@condo.test?secret=FAKEBASE32MOCK77',
      expira_en_segundos: 600,
    });
    const confirmSpy = vi.spyOn(authStore, 'confirm2faSetup').mockImplementation(async () => {
      if (authStore.data) {
        authStore.data = {
          ...authStore.data,
          totp_enabled: true,
          codigos_recuperacion_restantes: 8,
        };
      }
      return {
        totp_enabled: true,
        codigos_recuperacion: ['AAAA-1111', 'BBBB-2222'],
        mensaje: 'Autenticación 2FA activada correctamente.',
      };
    });
    const disableSpy = vi.spyOn(authStore, 'disable2fa').mockImplementation(async () => {
      if (authStore.data) {
        authStore.data = {
          ...authStore.data,
          totp_enabled: false,
          codigos_recuperacion_restantes: 0,
        };
      }
      return { mensaje: 'Autenticación 2FA desactivada correctamente.' };
    });

    const createObjUrl = vi.fn(() => 'blob:recovery');
    const revokeObjUrl = vi.fn();
    const anchorClickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => undefined);
    vi.stubGlobal('URL', {
      ...URL,
      createObjectURL: createObjUrl,
      revokeObjectURL: revokeObjUrl,
    });

    const wrapper = mount(AccountSecurityView);
    await wrapper.find('#tab-cuenta-2fa').trigger('click');

    // Iniciar 2FA -> muestra QR SVG local y secreto manual
    await wrapper.find('#input-2fa-start-password').setValue('ClaveActual123!');
    await wrapper.find('#form-2fa-start').trigger('submit');
    await flushPromises();
    expect(startSpy).toHaveBeenCalledWith('ClaveActual123!');
    expect(wrapper.find('#totp-setup-qr-svg').exists()).toBe(true);
    expect(wrapper.find('#totp-manual-secret').text()).toBe('FAKEBASE32MOCK77');

    // Confirmar 2FA -> muestra 8 códigos de respaldo y permite descarga .txt
    await wrapper.find('#input-2fa-confirm-code').setValue('123456');
    await wrapper.find('#form-2fa-confirm').trigger('submit');
    await flushPromises();
    expect(confirmSpy).toHaveBeenCalledWith('123456');
    expect(wrapper.find('#totp-recovery-codes-box').exists()).toBe(true);
    expect(wrapper.find('#badge-account-2fa-status').text()).toBe('2FA TOTP Activo');

    await wrapper.find('#btn-download-recovery-codes').trigger('click');
    expect(createObjUrl).toHaveBeenCalledTimes(1);
    expect(anchorClickSpy).toHaveBeenCalledTimes(1);
    expect(revokeObjUrl).toHaveBeenCalledWith('blob:recovery');

    // Desactivar 2FA como propietario
    await wrapper.find('#input-2fa-disable-password').setValue('ClaveActual123!');
    await wrapper.find('#input-2fa-disable-code').setValue('654321');
    await wrapper.find('#form-2fa-disable').trigger('submit');
    await flushPromises();
    expect(disableSpy).toHaveBeenCalledWith('ClaveActual123!', '654321');
    expect(wrapper.find('#badge-account-2fa-status').text()).toBe('2FA Desactivado');

    // Bloqueo de política para rol privilegiado cuando exigir2faPrivilegiados=true
    authStore.setProfileForTesting({
      ...BASE_USER,
      rol: 'PRESIDENTE',
      totp_enabled: true,
      codigos_recuperacion_restantes: 8,
    });
    featureFlagsStore.exigir2faPrivilegiados = true;
    await flushPromises();
    expect(wrapper.find('#totp-policy-lock-notice').exists()).toBe(true);
    expect(wrapper.find('#form-2fa-disable').exists()).toBe(false);
  });

  it('cubre validaciones de formulario, errores de red, toggles de contraseña y cancelación de enrolamiento 2FA', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({ ...BASE_USER, totp_enabled: false });

    const wrapper = mount(AccountSecurityView);

    // Errores en perfil y correo
    vi.spyOn(authStore, 'updateMyProfile').mockRejectedValueOnce(new Error('err'));
    authStore.errorMessage = 'Fallo perfil';
    await wrapper.find('#input-account-telefono').setValue('+584121234567');
    await wrapper.find('#form-account-perfil').trigger('submit');
    await flushPromises();
    expect(wrapper.find('#account-error-banner').text()).toContain('Fallo perfil');

    // Validación vacía de correo
    await wrapper.find('#form-account-correo').trigger('submit');
    expect(wrapper.find('#account-error-banner').text()).toContain('Ingrese el nuevo correo');

    // Error al solicitar correo y confirmación inválida/fallida
    vi.spyOn(authStore, 'requestEmailChange')
      .mockRejectedValueOnce(new Error('err'))
      .mockResolvedValueOnce({
        estado: 'PENDIENTE_VERIFICACION',
        correo: 'pend@condo.test',
        mensaje: 'Enviado',
      });
    authStore.errorMessage = null;
    await wrapper.find('#input-nuevo-correo').setValue('pend@condo.test');
    await wrapper.find('#input-correo-password').setValue('ClaveActual123!');
    await wrapper.find('#form-account-correo').trigger('submit');
    await flushPromises();
    expect(wrapper.find('#account-error-banner').text()).toContain('No se pudo procesar');

    await wrapper.find('#input-correo-password').setValue('ClaveActual123!');
    await wrapper.find('#form-account-correo').trigger('submit');
    await flushPromises();
    await wrapper.find('#input-email-verify-code').setValue('12');
    await wrapper.find('#form-confirm-account-correo').trigger('submit');
    expect(wrapper.find('#account-error-banner').text()).toContain('6 dígitos');

    vi.spyOn(authStore, 'confirmEmailChange').mockRejectedValueOnce(new Error('err'));
    await wrapper.find('#input-email-verify-code').setValue('123456');
    await wrapper.find('#form-confirm-account-correo').trigger('submit');
    await flushPromises();
    expect(wrapper.find('#account-error-banner').text()).toContain(
      'Código de verificación inválido',
    );

    // Pestaña contraseña: toggles mostrar/ocultar, clave corta y error de API
    await wrapper.find('#tab-cuenta-password').trigger('click');
    const toggles = wrapper.findAll('.field__toggle');
    await toggles[0].trigger('click');
    await toggles[1].trigger('click');
    expect(wrapper.find('#input-pwd-actual').attributes('type')).toBe('text');
    expect(wrapper.find('#input-pwd-nueva').attributes('type')).toBe('text');

    await wrapper.find('#input-pwd-actual').setValue('ClaveActual123!');
    await wrapper.find('#input-pwd-nueva').setValue('123');
    await wrapper.find('#form-account-password').trigger('submit');
    expect(wrapper.find('#account-error-banner').text()).toContain('al menos 8 caracteres');

    vi.spyOn(authStore, 'changeMyPassword').mockRejectedValueOnce(new Error('err'));
    await wrapper.find('#input-pwd-nueva').setValue('ClaveNueva123!');
    await wrapper.find('#input-pwd-confirmar').setValue('ClaveNueva123!');
    await wrapper.find('#form-account-password').trigger('submit');
    await flushPromises();
    expect(wrapper.find('#account-error-banner').text()).toContain('No se pudo actualizar');

    // Pestaña 2FA: validación vacía, error al iniciar, cancelar setup, error al confirmar y error al desactivar
    await wrapper.find('#tab-cuenta-2fa').trigger('click');
    await wrapper.find('#form-2fa-start').trigger('submit');
    expect(wrapper.find('#account-error-banner').text()).toContain('Ingrese su contraseña actual');

    vi.spyOn(authStore, 'start2faSetup')
      .mockRejectedValueOnce(new Error('err'))
      .mockResolvedValueOnce({
        secret_manual: 'FAKEBASE32MOCK77',
        otpauth_uri: 'otpauth://totp/Condominio:e@t.com?secret=FAKEBASE32MOCK77',
        expira_en_segundos: 600,
      });
    await wrapper.find('#input-2fa-start-password').setValue('ClaveActual123!');
    await wrapper.find('#form-2fa-start').trigger('submit');
    await flushPromises();
    expect(wrapper.find('#account-error-banner').text()).toContain('No se pudo iniciar');

    await wrapper.find('#form-2fa-start').trigger('submit');
    await flushPromises();
    await wrapper.find('#input-2fa-confirm-code').setValue('12');
    await wrapper.find('#form-2fa-confirm').trigger('submit');
    expect(wrapper.find('#account-error-banner').text()).toContain('6 dígitos');

    vi.spyOn(authStore, 'confirm2faSetup').mockRejectedValueOnce(new Error('err'));
    await wrapper.find('#input-2fa-confirm-code').setValue('123456');
    await wrapper.find('#form-2fa-confirm').trigger('submit');
    await flushPromises();
    expect(wrapper.find('#account-error-banner').text()).toContain('inválido o expiró');

    await wrapper.find('#btn-cancel-2fa-setup').trigger('click');
    expect(wrapper.find('#form-2fa-start').exists()).toBe(true);

    // 2FA activo -> validación y error al desactivar
    authStore.setProfileForTesting({ ...BASE_USER, totp_enabled: true });
    await flushPromises();
    await wrapper.find('#form-2fa-disable').trigger('submit');
    expect(wrapper.find('#account-error-banner').text()).toContain('código TOTP o de recuperación');

    vi.spyOn(authStore, 'disable2fa').mockRejectedValueOnce(new Error('err'));
    await wrapper.find('#input-2fa-disable-password').setValue('ClaveActual123!');
    await wrapper.find('#input-2fa-disable-code').setValue('123456');
    await wrapper.find('#form-2fa-disable').trigger('submit');
    await flushPromises();
    expect(wrapper.find('#account-error-banner').text()).toContain('No se pudo desactivar');

    // Sincronización reactiva del teléfono cuando cambia authStore.data y renderizado con data=null
    authStore.setProfileForTesting({ ...BASE_USER, telefono: '+584241112233', totp_enabled: true });
    await flushPromises();
    await wrapper.find('#tab-cuenta-perfil').trigger('click');
    expect((wrapper.find('#input-account-telefono').element as HTMLInputElement).value).toBe(
      '+584241112233',
    );
    expect(wrapper.find('#input-correo-totp').exists()).toBe(true);

    authStore.setProfileForTesting(null);
    await flushPromises();
    expect(wrapper.find('#account-readonly-nombre').text()).toBe('—');
    expect(wrapper.find('#account-readonly-cedula').text()).toBe('—');
    expect(wrapper.find('#account-readonly-rol').text()).toBe('—');
  });
});
