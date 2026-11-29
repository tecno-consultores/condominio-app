import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import AdminGhostUsersView from './AdminGhostUsersView.vue';
import { useOperationsStore } from '../../stores/operationsStore';

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useRoute: () => ({ path: '/admin/usuarios' }),
}));

describe('AdminGhostUsersView.vue — Bandeja de Usuarios Fantasma Pendientes', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it('lista usuarios fantasma pendientes, deshabilita voto asamblea para INQUILINO y activa cuenta', async () => {
    const store = useOperationsStore();
    const fetchSpy = vi.spyOn(store, 'fetchAdminData').mockResolvedValue();
    vi.spyOn(store, 'fetchUsuariosActivos').mockResolvedValue([]);
    store.data.unidades = [
      { id: 1, identificador: 'Apto 1-A', estructura_id: 1 },
      { id: 2, identificador: 'Apto 1-B', estructura_id: 1 },
    ];
    store.data.usuariosPendientes = [
      {
        id: 18,
        nombre: 'Sofía Rojas',
        cedula: 'V-18000111',
        correo: 'sofia@test.com',
        telefono: '0414-0001111',
        es_activo: false,
        rol: 'FANTASMA',
      },
    ];
    const assignSpy = vi.spyOn(store, 'asignarUsuarioFantasma').mockResolvedValue({
      id: 18,
      nombre: 'Sofía Rojas',
      cedula: 'V-18000111',
      correo: 'sofia@test.com',
      telefono: '0414-0001111',
      es_activo: true,
      rol: 'INQUILINO',
    });

    const wrapper = mount(AdminGhostUsersView);
    await flushPromises();

    await wrapper.find('#select-unit-18').setValue('2');
    await wrapper.find('#select-ocupante-18').setValue('INQUILINO');
    const voteCheckbox = wrapper.find('#check-votar-18');
    expect((voteCheckbox.element as HTMLInputElement).disabled).toBe(true);
    expect((voteCheckbox.element as HTMLInputElement).checked).toBe(false);

    await wrapper.find('#btn-activate-user-18').trigger('click');
    await flushPromises();

    expect(assignSpy).toHaveBeenCalledWith(18, {
      unidad_id: 2,
      tipo_ocupante: 'INQUILINO',
      rol: 'INQUILINO',
      puede_votar_asamblea: false,
    });
    expect(wrapper.find('#ghost-success-banner').text()).toContain('Sofía Rojas');

    // Cambiar de nuevo a PROPIETARIO habilita voto y rol VOCERO
    await wrapper.find('#select-ocupante-18').setValue('PROPIETARIO');
    expect((voteCheckbox.element as HTMLInputElement).disabled).toBe(false);
    await wrapper.find('#select-rol-18').setValue('VOCERO');
    await wrapper.find('#btn-dual-refresh').trigger('click');
    await flushPromises();
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });

  it('muestra estado vacío, banner de caché/error real y maneja error en asignación', async () => {
    const store = useOperationsStore();
    vi.spyOn(store, 'fetchAdminData').mockResolvedValue();
    vi.spyOn(store, 'fetchUsuariosActivos').mockResolvedValue([]);
    store.isStale = true;
    store.errorMessage = 'Caché de usuarios fantasma activa';
    store.data.unidades = [];
    store.data.usuariosPendientes = [];

    const wrapper = mount(AdminGhostUsersView);
    await flushPromises();
    expect(wrapper.find('#ghost-stale-banner').text()).toContain('Caché de usuarios fantasma');
    expect(wrapper.find('#ghost-empty-state').exists()).toBe(true);

    store.data.usuariosPendientes = [
      {
        id: 19,
        nombre: 'Pedro',
        cedula: 'V-19',
        correo: 'p@test.com',
        telefono: '0414',
        es_activo: false,
        rol: 'FANTASMA',
      },
    ];
    vi.spyOn(store, 'asignarUsuarioFantasma').mockImplementation(async () => {
      store.isStale = false;
      store.errorMessage = 'Permiso denegado';
      throw new Error('403');
    });
    await flushPromises();
    await wrapper.find('#btn-activate-user-19').trigger('click');
    await flushPromises();
    expect(wrapper.find('#ghost-error-banner').text()).toContain('Permiso denegado');
    expect(wrapper.find('#ghost-success-banner').exists()).toBe(false);
  });

  it('permite asignar contraseña temporal a usuarios activos y valida longitud mínima/errores RBAC', async () => {
    const store = useOperationsStore();
    vi.spyOn(store, 'fetchAdminData').mockResolvedValue();
    vi.spyOn(store, 'fetchUsuariosActivos').mockResolvedValue([]);
    store.data.usuariosActivos = [
      {
        id: 109,
        nombre: 'Luis Inquilino',
        cedula: 'V-99999999',
        correo: 'inquilino@condominio.test',
        telefono: '0414-0000009',
        es_activo: true,
        rol: 'INQUILINO',
      },
      {
        id: 104,
        nombre: 'Mateo Presidente',
        cedula: 'V-44444444',
        correo: 'presidente@condominio.test',
        telefono: '0414-0000004',
        es_activo: true,
        rol: 'PRESIDENTE',
      },
    ];
    const resetSpy = vi
      .spyOn(store, 'resetPasswordTemporal')
      .mockResolvedValueOnce({
        usuario_id: 109,
        debe_cambiar_password: true,
        mensaje: 'Contraseña temporal asignada.',
      })
      .mockImplementationOnce(async () => {
        store.errorMessage = 'Un Vicepresidente no puede asignar clave temporal al Presidente.';
        throw new Error('403');
      });

    const wrapper = mount(AdminGhostUsersView);
    await flushPromises();

    await wrapper.find('#tab-usuarios-activos').trigger('click');
    await flushPromises();

    const trigger109 = wrapper.find('#btn-temp-reset-109');
    expect(trigger109.attributes('data-testid')).toBe('btn-temp-reset-109');
    expect(trigger109.text()).toBe('Clave de acceso provisional');
    expect(trigger109.text()).not.toMatch(/temporal|restablecer clave|asignar|confirmar/i);

    await trigger109.trigger('click');
    await trigger109.trigger('click');
    await trigger109.trigger('click');
    await wrapper.find('#input-temp-password-109').setValue('123');
    await wrapper.find('#btn-confirm-temp-reset-109').trigger('click');
    expect(resetSpy).not.toHaveBeenCalled();
    expect(wrapper.find('#temp-reset-error-banner').text()).toContain('entre 8 y 128');

    await wrapper.find('#input-temp-password-109').setValue('ClaveSeguraTemp123!');
    await wrapper.find('#btn-confirm-temp-reset-109').trigger('click');
    await flushPromises();
    expect(resetSpy).toHaveBeenCalledWith(109, 'ClaveSeguraTemp123!', expect.any(String));
    expect(wrapper.find('#temp-reset-success-banner').text()).toContain('temporal');

    await wrapper.find('#btn-temp-reset-104').trigger('click');
    await wrapper.find('#input-temp-password-104').setValue('ClaveSeguraTemp123!');
    await wrapper.find('#btn-confirm-temp-reset-104').trigger('click');
    await flushPromises();
    expect(wrapper.find('#temp-reset-error-banner').text()).toContain('Presidente');
  });

  it('soporta pestañas con teclado, alta directa de usuarios e importación masiva CSV con credenciales de un solo uso (Hito 29)', async () => {
    const store = useOperationsStore();
    vi.spyOn(store, 'fetchAdminData').mockResolvedValue();
    vi.spyOn(store, 'fetchUsuariosActivos').mockResolvedValue([]);
    store.data.unidades = [{ id: 10, identificador: 'A-101', estructura_id: 1 }];
    const createSpy = vi.spyOn(store, 'crearUsuarioDirecto').mockResolvedValueOnce({
      id: 301,
      nombre: 'Carlos Directo',
      cedula: 'V-30111222',
      correo: 'carlos@condominio.test',
      telefono: '+584141112233',
      es_activo: true,
      rol: 'PROPIETARIO',
      debe_cambiar_password: true,
      unidad_activa_id: 10,
      password_temporal_generada: 'ClaveGen#2026A',
    });
    const tplSpy = vi
      .spyOn(store, 'descargarPlantillaUsuariosCsv')
      .mockResolvedValue('nombre,cedula\n');
    const importSpy = vi.spyOn(store, 'importarUsuariosCsv').mockResolvedValueOnce({
      total_filas: 2,
      creados: 1,
      errores: 1,
      resultados: [
        {
          fila: 2,
          identificador: 'ana@condominio.test',
          estado: 'CREADO',
          detalle: 'Usuario activado con rol PROPIETARIO.',
          usuario_id: 302,
          password_temporal_generada: 'TmpBatch#2026!',
        },
        {
          fila: 3,
          identificador: 'dup@condominio.test',
          estado: 'ERROR',
          detalle: 'Correo duplicado.',
          usuario_id: null,
          password_temporal_generada: null,
        },
      ],
    });
    const urlSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:once');
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined);
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => undefined);

    const wrapper = mount(AdminGhostUsersView);
    await flushPromises();

    // Navegación por teclado entre las 4 pestañas
    await wrapper.find('#tab-usuarios-pendientes').trigger('keydown', { key: 'ArrowRight' });
    await flushPromises();
    expect(wrapper.find('#panel-usuarios-crear').exists()).toBe(true);
    await wrapper.find('#tab-usuarios-crear').trigger('keydown', { key: 'End' });
    await flushPromises();
    expect(wrapper.find('#panel-usuarios-activos').exists()).toBe(true);
    expect(wrapper.find('#active-users-empty-state').exists()).toBe(true);
    await wrapper.find('#tab-usuarios-activos').trigger('keydown', { key: 'ArrowLeft' });
    await flushPromises();
    expect(wrapper.find('#panel-usuarios-csv').exists()).toBe(true);
    await wrapper.find('#tab-usuarios-csv').trigger('keydown', { key: 'Home' });
    await flushPromises();
    expect(wrapper.find('#panel-usuarios-pendientes').exists()).toBe(true);
    await wrapper.find('#tab-usuarios-pendientes').trigger('keydown', { key: 'Enter' });

    // Pestaña Crear Usuario: validaciones + alta directa + descarga única
    await wrapper.find('#tab-usuarios-crear').trigger('click');
    await flushPromises();

    await wrapper.find('#form-crear-usuario-directo').trigger('submit.prevent');
    expect(wrapper.find('#direct-user-error').text()).toContain('Complete nombre');

    await wrapper.find('#input-direct-nombre').setValue('Carlos Directo');
    await wrapper.find('#input-direct-cedula').setValue('V-30111222');
    await wrapper.find('#input-direct-correo').setValue('carlos@condominio.test');
    await wrapper.find('#input-direct-telefono').setValue('+584141112233');
    await wrapper.find('#select-direct-rol').setValue('CONSERJE');
    await wrapper.find('#select-direct-rol').setValue('INQUILINO');
    await wrapper.find('#select-direct-rol').setValue('PROPIETARIO');
    await wrapper.find('#select-direct-unidad').setValue('10');
    await wrapper.find('#select-direct-ocupante').setValue('INQUILINO');
    await wrapper.find('#select-direct-ocupante').setValue('PROPIETARIO');
    await wrapper.find('#input-direct-password').setValue('corta');
    await wrapper.find('#form-crear-usuario-directo').trigger('submit.prevent');
    expect(wrapper.find('#direct-user-error').text()).toContain('entre 12 y 128');

    await wrapper.find('#input-direct-password').setValue('ClaveManual#2026');
    await wrapper.find('#form-crear-usuario-directo').trigger('submit.prevent');
    await flushPromises();
    expect(createSpy).toHaveBeenCalledOnce();
    expect(wrapper.find('#direct-user-password-code').text()).toBe('ClaveGen#2026A');

    await wrapper.find('#btn-download-direct-credencial').trigger('click');
    expect(urlSpy).toHaveBeenCalled();
    expect(clickSpy).toHaveBeenCalled();
    expect(wrapper.find('#direct-user-password-banner').exists()).toBe(false);

    // Error al crear usuario directo (con errorMessage y con fallback vacío)
    createSpy.mockRejectedValueOnce(new Error('409'));
    store.errorMessage = 'Correo duplicado';
    await wrapper.find('#input-direct-nombre').setValue('Duplicado');
    await wrapper.find('#input-direct-cedula').setValue('V-30111222');
    await wrapper.find('#input-direct-correo').setValue('carlos@condominio.test');
    await wrapper.find('#input-direct-telefono').setValue('+584141112233');
    await wrapper.find('#select-direct-unidad').setValue('10');
    await wrapper.find('#select-direct-ocupante').setValue('INQUILINO');
    await wrapper.find('#form-crear-usuario-directo').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#direct-user-error').text()).toContain('Correo duplicado');

    createSpy.mockRejectedValueOnce(new Error('500'));
    store.errorMessage = null;
    await wrapper.find('#form-crear-usuario-directo').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#direct-user-error').text()).toContain('No se pudo crear el usuario');

    // Pestaña Importar CSV: plantilla + tamaño > 2MB + vacío + preview + import + descarga única
    await wrapper.find('#tab-usuarios-csv').trigger('click');
    await flushPromises();

    await wrapper.find('#btn-download-usuarios-plantilla').trigger('click');
    await flushPromises();
    expect(tplSpy).toHaveBeenCalledOnce();

    tplSpy.mockRejectedValueOnce(new Error('tpl err'));
    store.errorMessage = 'Error plantilla';
    await wrapper.find('#btn-download-usuarios-plantilla').trigger('click');
    await flushPromises();
    expect(wrapper.find('#csv-usuarios-error').text()).toContain('Error plantilla');

    tplSpy.mockRejectedValueOnce(new Error('tpl err 2'));
    store.errorMessage = null;
    await wrapper.find('#btn-download-usuarios-plantilla').trigger('click');
    await flushPromises();
    expect(wrapper.find('#csv-usuarios-error').text()).toContain('No se pudo descargar');

    const fileInput = wrapper.find('#input-csv-usuarios').element as HTMLInputElement;
    Object.defineProperty(fileInput, 'files', { value: [], configurable: true });
    await wrapper.find('#input-csv-usuarios').trigger('change');
    await flushPromises();

    const oversized = new File([new Uint8Array(2 * 1024 * 1024 + 1)], 'grande.csv', {
      type: 'text/csv',
    });
    Object.defineProperty(fileInput, 'files', { value: [oversized], configurable: true });
    await wrapper.find('#input-csv-usuarios').trigger('change');
    await flushPromises();
    expect(wrapper.find('#csv-usuarios-error').text()).toContain('2 MB');

    const validCsv = new File(
      [
        'nombre,cedula,correo,telefono,rol\nAna,V-1,ana@condominio.test,+584141112233,PROPIETARIO\n',
      ],
      'usuarios.csv',
      { type: 'text/csv' },
    );
    Object.defineProperty(validCsv, 'text', {
      value: async () =>
        'nombre,cedula,correo,telefono,rol\nAna,V-1,ana@condominio.test,+584141112233,PROPIETARIO\n',
    });
    Object.defineProperty(fileInput, 'files', { value: [validCsv], configurable: true });
    await wrapper.find('#input-csv-usuarios').trigger('change');
    await flushPromises();
    expect(wrapper.find('#csv-usuarios-preview').text()).toContain('ana@condominio.test');

    await wrapper.find('#btn-submit-csv-usuarios').trigger('click');
    await flushPromises();
    expect(importSpy).toHaveBeenCalledOnce();
    expect(wrapper.find('#csv-usuarios-results').text()).toContain('CREADO');
    expect(wrapper.find('#csv-usuarios-results').text()).toContain('ERROR');
    expect(wrapper.find('#btn-download-credenciales-csv').exists()).toBe(true);

    await wrapper.find('#btn-download-credenciales-csv').trigger('click');
    await flushPromises();
    expect(wrapper.find('#btn-download-credenciales-csv').exists()).toBe(false);

    importSpy.mockRejectedValueOnce(new Error('err import'));
    store.errorMessage = 'Error CSV';
    await wrapper.find('#btn-submit-csv-usuarios').trigger('click');
    await flushPromises();
    expect(wrapper.find('#csv-usuarios-error').text()).toContain('Error CSV');

    importSpy.mockRejectedValueOnce(new Error('err import 2'));
    store.errorMessage = null;
    await wrapper.find('#btn-submit-csv-usuarios').trigger('click');
    await flushPromises();
    expect(wrapper.find('#csv-usuarios-error').text()).toContain('No se pudo procesar');

    // Hito 30: Reset asistido de 2FA desde Usuarios Activos (oculto para ADMINISTRADOR objetivo)
    const { useAuthStore } = await import('../../stores/authStore');
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 1,
      nombre: 'Admin',
      cedula: 'V-1',
      correo: 'admin@test.com',
      telefono: '+58414',
      es_activo: true,
      rol: 'ADMINISTRADOR',
      totp_enabled: true,
    });
    store.data.usuariosActivos = [
      {
        id: 20,
        nombre: 'Residente 2FA',
        cedula: 'V-20',
        correo: 'res2fa@test.com',
        telefono: '+58412',
        es_activo: true,
        rol: 'PROPIETARIO',
        totp_enabled: true,
      },
      {
        id: 1,
        nombre: 'Admin',
        cedula: 'V-1',
        correo: 'admin@test.com',
        telefono: '+58414',
        es_activo: true,
        rol: 'ADMINISTRADOR',
        totp_enabled: true,
      },
    ];
    const reset2faSpy = vi
      .spyOn(store, 'resetUsuario2fa')
      .mockResolvedValueOnce({ mensaje: '2FA restablecida.' });

    await wrapper.find('#tab-usuarios-activos').trigger('click');
    await flushPromises();
    expect(wrapper.find('#badge-user-2fa-20').text()).toBe('2FA activo');
    expect(wrapper.find('#btn-reset-2fa-20').exists()).toBe(true);
    expect(wrapper.find('#btn-reset-2fa-1').exists()).toBe(false);

    await wrapper.find('#btn-reset-2fa-20').trigger('click');
    await wrapper.find('#input-reset2fa-password-20').setValue('123');
    await wrapper.find('#btn-confirm-reset-2fa-20').trigger('click');
    expect(wrapper.find('#temp-reset-error-banner').text()).toContain('mínimo 8 caracteres');

    await wrapper.find('#input-reset2fa-password-20').setValue('AdminClave123!');
    await wrapper.find('#input-reset2fa-totp-20').setValue('123456');
    await wrapper.find('#btn-confirm-reset-2fa-20').trigger('click');
    await flushPromises();
    expect(reset2faSpy).toHaveBeenCalledWith(20, 'AdminClave123!', '123456', expect.any(String));
    expect(wrapper.find('#temp-reset-success-banner').text()).toContain('2FA restablecida');

    // Error al restablecer 2FA (con y sin store.errorMessage) y toggle de apertura/cierre
    await wrapper.find('#btn-reset-2fa-20').trigger('click');
    await wrapper.find('#btn-reset-2fa-20').trigger('click');
    expect(wrapper.find('#input-reset2fa-password-20').exists()).toBe(false);

    await wrapper.find('#btn-reset-2fa-20').trigger('click');
    reset2faSpy.mockRejectedValueOnce(new Error('err r2fa'));
    store.errorMessage = 'Sin permisos 2FA';
    await wrapper.find('#input-reset2fa-password-20').setValue('AdminClave123!');
    await wrapper.find('#btn-confirm-reset-2fa-20').trigger('click');
    await flushPromises();
    expect(wrapper.find('#temp-reset-error-banner').text()).toContain('Sin permisos 2FA');

    reset2faSpy.mockRejectedValueOnce(new Error('err r2fa 2'));
    store.errorMessage = null;
    await wrapper.find('#btn-confirm-reset-2fa-20').trigger('click');
    await flushPromises();
    expect(wrapper.find('#temp-reset-error-banner').text()).toContain('No se pudo restablecer');

    wrapper.unmount();
  });
});
