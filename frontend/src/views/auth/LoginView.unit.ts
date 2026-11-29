import { beforeEach, describe, expect, it, vi } from 'vitest';
import { mount, flushPromises } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import LoginView from './LoginView.vue';
import { useAuthStore } from '../../stores/authStore';

const pushMock = vi.fn();
let currentQuery: Record<string, string> = {};

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: pushMock }),
  useRoute: () => ({ query: currentQuery }),
}));

describe('LoginView.vue', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    pushMock.mockReset();
    currentQuery = {};
    HTMLDialogElement.prototype.showModal = vi.fn();
    HTMLDialogElement.prototype.close = vi.fn();
  });

  it('valida campos vacíos, alterna visibilidad de contraseña y sincroniza aria-invalid en blur/input', async () => {
    const wrapper = mount(LoginView, {
      global: {
        stubs: { 'router-link': { template: '<a><slot /></a>' } },
      },
    });

    await wrapper.find('#login-form').trigger('submit.prevent');
    expect(wrapper.find('.banner--error').text()).toContain('Por favor ingrese su correo');

    const passInput = wrapper.find('#login-password');
    expect(passInput.attributes('type')).toBe('password');
    await wrapper.find('#btn-toggle-password').trigger('click');
    expect(wrapper.find('#login-password').attributes('type')).toBe('text');

    const emailInput = wrapper.find('#login-correo');
    await emailInput.setValue('correo-invalido');
    await emailInput.trigger('blur');
    expect(emailInput.attributes('aria-invalid')).toBeDefined();
    await emailInput.setValue('vecino@condominio.test');
    await emailInput.trigger('input');
  });

  it('redirige a /dashboard para usuarios activos, a /espera-aprobacion para fantasmas y muestra error en 401', async () => {
    currentQuery = { redirect: '/incidencias' };
    const store = useAuthStore();
    const wrapper = mount(LoginView, {
      global: {
        stubs: { 'router-link': { template: '<a><slot /></a>' } },
      },
    });

    // 1. Login exitoso de usuario activo con redirect seguro
    vi.spyOn(store, 'login').mockResolvedValueOnce({
      id: 1,
      nombre: 'Residente Activo',
      cedula: 'V-1',
      correo: 'activo@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'PROPIETARIO',
    });

    await wrapper.find('#login-correo').setValue('activo@test.com');
    await wrapper.find('#login-password').setValue('Password123!');
    await wrapper.find('#login-form').trigger('submit.prevent');
    await flushPromises();
    expect(pushMock).toHaveBeenCalledWith('/incidencias');

    // 1b. Sin redirect seguro -> va a /dashboard
    currentQuery.redirect = 'https://evil.com';
    vi.spyOn(store, 'login').mockResolvedValueOnce({
      id: 1,
      nombre: 'Residente Activo',
      cedula: 'V-1',
      correo: 'activo@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'PROPIETARIO',
    });
    await wrapper.find('#login-form').trigger('submit.prevent');
    await flushPromises();
    expect(pushMock).toHaveBeenCalledWith('/dashboard');

    // 2. Login de Usuario Fantasma -> redirige a /espera-aprobacion
    vi.spyOn(store, 'login').mockResolvedValueOnce({
      id: 9,
      nombre: 'Fantasma',
      cedula: 'V-9',
      correo: 'fantasma@test.com',
      telefono: '0414',
      es_activo: false,
      rol: 'FANTASMA',
    });
    await wrapper.find('#login-form').trigger('submit.prevent');
    await flushPromises();
    expect(pushMock).toHaveBeenCalledWith('/espera-aprobacion');

    // 3. Fallo de credenciales -> muestra .banner--error
    store.errorMessage = 'Credenciales inválidas';
    vi.spyOn(store, 'login').mockRejectedValueOnce(new Error('Credenciales inválidas'));
    await wrapper.find('#login-form').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('.banner--error').text()).toContain('Credenciales inválidas');
  });

  it('abre y cierra el diálogo de ayuda contextual y preserva redirect seguro en #link-go-register', async () => {
    currentQuery = { redirect: '/consultas' };
    const wrapper = mount(LoginView, {
      global: {
        stubs: {
          'router-link': {
            props: ['to'],
            template: '<a :data-to="JSON.stringify(to)"><slot /></a>',
          },
        },
      },
    });

    expect(wrapper.find('#link-go-register').attributes('data-to')).toContain('/consultas');

    const btnHelp = wrapper.find('#btn-contextual-help');
    expect(btnHelp.exists()).toBe(true);
    expect(wrapper.find('#dialog-contextual-help').exists()).toBe(false);

    await btnHelp.trigger('click');
    expect(wrapper.find('#dialog-contextual-help').exists()).toBe(true);
    expect(wrapper.find('#help-screen-title').text()).toBe('Inicio de Sesión');

    await wrapper.find('#btn-close-help').trigger('click');
    expect(wrapper.find('#dialog-contextual-help').exists()).toBe(false);
    expect(wrapper.find('#link-forgot-password').exists()).toBe(true);

    // Usuario con debe_cambiar_password=true redirige a /cambiar-clave-obligatorio
    const store = useAuthStore();
    vi.spyOn(store, 'login').mockResolvedValueOnce({
      id: 2,
      nombre: 'Temporal',
      cedula: 'V-2',
      correo: 'temp@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'INQUILINO',
      debe_cambiar_password: true,
    });
    await wrapper.find('#login-correo').setValue('temp@test.com');
    await wrapper.find('#login-password').setValue('TempClave123!');
    await wrapper.find('#login-form').trigger('submit.prevent');
    await flushPromises();
    expect(pushMock).toHaveBeenCalledWith('/cambiar-clave-obligatorio');
  });

  it('muestra aviso ?reason=idle_timeout y completa flujos 2FA verify y enroll con códigos de respaldo (Hito 30)', async () => {
    currentQuery = { reason: 'idle_timeout' };
    const wrapper = mount(LoginView, {
      global: {
        stubs: { 'router-link': true },
      },
    });
    expect(wrapper.find('#login-idle-timeout-banner').exists()).toBe(true);
    expect(wrapper.find('#login-idle-timeout-banner').text()).toContain('inactividad');

    const store = useAuthStore();
    vi.spyOn(store, 'login').mockImplementationOnce(async () => {
      store.pendingMfaChallenge = {
        mode: 'enroll',
        challengeId: 'ch-enroll-view',
        totpSecret: 'FAKEBASE32MOCK77',
        otpauthUri: 'otpauth://totp/Condominio:p@test.com?secret=FAKEBASE32MOCK77',
        rol: 'PRESIDENTE',
        message: 'Debe activar 2FA',
      };
      return null;
    });

    await wrapper.find('#login-correo').setValue('pres@test.com');
    await wrapper.find('#login-password').setValue('ClaveSegura123!');
    await wrapper.find('#login-form').trigger('submit.prevent');
    await flushPromises();

    expect(wrapper.find('#form-login-2fa').exists()).toBe(true);
    expect(wrapper.find('#login-2fa-qr-svg').exists()).toBe(true);
    expect(wrapper.find('#login-2fa-manual-secret').text()).toBe('FAKEBASE32MOCK77');

    // Validación código corto
    await wrapper.find('#login-2fa-code').setValue('123');
    await wrapper.find('#form-login-2fa').trigger('submit.prevent');
    expect(wrapper.find('#login-error-banner').text()).toContain('6 dígitos');

    // Completar enrolamiento 2FA -> muestra códigos de recuperación antes de navegar
    vi.spyOn(store, 'verifyLogin2fa').mockImplementationOnce(async () => {
      store.pendingMfaChallenge = null;
      store.lastIssuedRecoveryCodes = ['AAAA-1111', 'BBBB-2222'];
      return {
        id: 5,
        nombre: 'Presidente',
        cedula: 'V-5',
        correo: 'pres@test.com',
        telefono: '+58414',
        es_activo: true,
        rol: 'PRESIDENTE',
        totp_enabled: true,
      };
    });
    await wrapper.find('#login-2fa-code').setValue('123456');
    await wrapper.find('#form-login-2fa').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#login-recovery-codes-panel').exists()).toBe(true);

    await wrapper.find('#btn-login-recovery-continue').trigger('click');
    await flushPromises();
    expect(pushMock).toHaveBeenCalledWith('/dashboard');

    // Modo verify (sin QR) + error en verifyLogin2fa + volver al inicio de sesión
    store.pendingMfaChallenge = {
      mode: 'verify',
      challengeId: 'ch-verify-view',
      totpSecret: null,
      otpauthUri: null,
      rol: 'PROPIETARIO',
      message: 'Ingrese código 2FA',
    };
    await flushPromises();
    expect(wrapper.find('#login-2fa-enroll-box').exists()).toBe(false);

    store.errorMessage = 'Código incorrecto';
    vi.spyOn(store, 'verifyLogin2fa').mockRejectedValueOnce(new Error('Código incorrecto'));
    await wrapper.find('#login-2fa-code').setValue('000000');
    await wrapper.find('#form-login-2fa').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#login-error-banner').text()).toContain('Código incorrecto');

    vi.spyOn(store, 'verifyLogin2fa').mockResolvedValueOnce({
      id: 7,
      nombre: 'Residente',
      cedula: 'V-7',
      correo: 'res@test.com',
      telefono: '+58412',
      es_activo: true,
      rol: 'PROPIETARIO',
    });
    await wrapper.find('#login-2fa-code').setValue('654321');
    await wrapper.find('#form-login-2fa').trigger('submit.prevent');
    await flushPromises();
    expect(pushMock).toHaveBeenCalledWith('/dashboard');

    store.pendingMfaChallenge = {
      mode: 'verify',
      challengeId: 'ch-back',
      totpSecret: null,
      otpauthUri: null,
      rol: 'PROPIETARIO',
      message: 'Volver',
    };
    await flushPromises();
    await wrapper.find('#btn-login-2fa-back').trigger('click');
    expect(store.pendingMfaChallenge).toBeNull();
    expect(wrapper.find('#login-form').exists()).toBe(true);
  });
});
