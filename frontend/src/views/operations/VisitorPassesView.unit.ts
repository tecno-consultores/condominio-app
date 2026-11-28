import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import VisitorPassesView from './VisitorPassesView.vue';
import { useAccessAmenitiesStore } from '../../stores/accessAmenitiesStore';
import { useAuthStore } from '../../stores/authStore';
import { useOperationsStore } from '../../stores/operationsStore';

describe('VisitorPassesView.vue', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it('emite un pase QR firmado, permite copiar el token y revocar pases activos sin exponer JTI', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 2,
      nombre: 'Residente',
      cedula: 'V-2',
      correo: 'res@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'PROPIETARIO',
      unidad_activa_id: 1,
    });

    const opsStore = useOperationsStore();
    const unidadesList = [{ id: 1, identificador: 'PB-01', estructura_id: 1 }];
    opsStore.data.unidades = unidadesList;
    vi.spyOn(opsStore, 'fetchUnidades').mockResolvedValue(unidadesList);

    const store = useAccessAmenitiesStore();
    const fetchSpy = vi.spyOn(store, 'fetchMisPases').mockResolvedValue([]);
    vi.spyOn(store, 'crearPaseVisita').mockImplementation(async (payload) => {
      const nuevo = {
        id: 10,
        jti: '550e8400-e29b-41d4-a716-446655440000',
        unidad_id: payload.unidad_id,
        identificador_unidad: 'PB-01',
        creado_por_id: 2,
        nombre_visitante: payload.nombre_visitante,
        cedula_visitante: payload.cedula_visitante,
        placa_vehiculo: payload.placa_vehiculo ?? null,
        modalidad: payload.modalidad,
        valido_desde: '2026-10-30T10:00:00Z',
        valido_hasta: '2026-10-31T10:00:00Z',
        estado: 'ACTIVO' as const,
        usado_en: null,
        verificado_por_id: null,
        firma_hmac: 'f'.repeat(64),
        qr_token: 'b64claims.hmacsig',
      };
      store.pases = [nuevo];
      return nuevo;
    });
    vi.spyOn(store, 'revocarPaseVisita').mockImplementation(async () => {
      store.pases[0].estado = 'REVOCADO';
      return store.pases[0];
    });

    const writeTextMock = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, {
      clipboard: { writeText: writeTextMock },
    });

    const wrapper = mount(VisitorPassesView);
    await flushPromises();

    expect(wrapper.find('#passes-empty-state').exists()).toBe(true);
    expect(wrapper.find('#input-pase-unidad').text()).toContain('PB-01');

    // Intento con campos vacíos no dispara crearPaseVisita
    await wrapper.find('#form-crear-pase-qr').trigger('submit.prevent');
    expect(store.crearPaseVisita).not.toHaveBeenCalled();

    await wrapper.find('#input-pase-unidad').setValue('1');
    await wrapper.find('#select-pase-modalidad').setValue('UNICO_USO');
    await wrapper.find('#input-pase-horas').setValue('12');
    await wrapper.find('#input-pase-nombre').setValue('Carlos Mendoza');
    await wrapper.find('#input-pase-cedula').setValue('V-19888777');
    await wrapper.find('#input-pase-placa').setValue('AB123CD');
    await wrapper.find('#form-crear-pase-qr').trigger('submit.prevent');
    await flushPromises();

    expect(store.crearPaseVisita).toHaveBeenCalled();
    expect(wrapper.find('#passes-success-banner').text()).toContain('Carlos Mendoza');
    expect(wrapper.find('#passes-success-banner').text()).not.toContain('JTI:');
    expect(wrapper.find('#qr-pass-card-10').exists()).toBe(true);
    expect(wrapper.find('#qr-pass-card-10 svg').exists()).toBe(true);
    expect(wrapper.find('#qr-pass-svg-10 path').attributes('d')).toContain('M');

    const createObjectUrlSpy = vi.fn().mockReturnValue('blob:mock-qr-svg');
    const revokeObjectUrlSpy = vi.fn();
    vi.stubGlobal('URL', {
      createObjectURL: createObjectUrlSpy,
      revokeObjectURL: revokeObjectUrlSpy,
    });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {});

    await wrapper.find('#btn-download-qr-10').trigger('click');
    expect(createObjectUrlSpy).toHaveBeenCalledOnce();
    const blobArg = createObjectUrlSpy.mock.calls[0][0] as Blob;
    expect(blobArg.type).toContain('image/svg+xml');
    expect(clickSpy).toHaveBeenCalledOnce();
    expect(revokeObjectUrlSpy).toHaveBeenCalledWith('blob:mock-qr-svg');

    await wrapper.find('#btn-print-qr-10').trigger('click');
    expect(printSpy).toHaveBeenCalledOnce();

    vi.unstubAllGlobals();

    await wrapper.find('#btn-copy-qr-10').trigger('click');
    await flushPromises();
    expect(writeTextMock).toHaveBeenCalledWith('b64claims.hmacsig');
    expect(wrapper.find('#btn-copy-qr-10').text()).toBe('Token Copiado');

    await wrapper.find('#btn-revoke-qr-10').trigger('click');
    await flushPromises();
    expect(store.revocarPaseVisita).toHaveBeenCalledWith(10);
    expect(wrapper.find('#passes-success-banner').text()).toContain('Pase de visita revocado');
    expect(wrapper.find('#passes-success-banner').text()).not.toContain('Pase #10');

    await wrapper.find('#btn-dual-refresh').trigger('click');
    await flushPromises();
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });

  it('muestra banner de error cuando el store reporta un fallo', async () => {
    const opsStore = useOperationsStore();
    vi.spyOn(opsStore, 'fetchUnidades').mockResolvedValue([]);
    const store = useAccessAmenitiesStore();
    vi.spyOn(store, 'fetchMisPases').mockImplementation(async () => {
      store.error = 'No posee contrato activo en la unidad';
      return [];
    });

    const wrapper = mount(VisitorPassesView);
    await flushPromises();

    expect(wrapper.find('#passes-error-banner').text()).toContain('No posee contrato activo');
  });

  it('selecciona primera unidad si activeUnitId es null y valida horas de vigencia 1-72', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 1,
      nombre: 'Presidente',
      cedula: 'V-1',
      correo: 'pres@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'PRESIDENTE',
      unidad_activa_id: null,
    });
    const opsStore = useOperationsStore();
    vi.spyOn(opsStore, 'fetchUnidades').mockImplementation(async () => {
      opsStore.data.unidades = [{ id: 9, identificador: 'PH-1', estructura_id: 1 }];
      return opsStore.data.unidades;
    });
    const store = useAccessAmenitiesStore();
    vi.spyOn(store, 'fetchMisPases').mockResolvedValue([]);
    vi.spyOn(store, 'crearPaseVisita').mockRejectedValue(new Error('No debe enviarse'));

    const wrapper = mount(VisitorPassesView);
    await flushPromises();

    expect((wrapper.find('#input-pase-unidad').element as HTMLSelectElement).value).toBe('9');
    await wrapper.find('#input-pase-nombre').setValue('Visitante');
    await wrapper.find('#input-pase-cedula').setValue('V-10200300');
    await wrapper.find('#input-pase-horas').setValue('0');
    await wrapper.find('#form-crear-pase-qr').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('.alert--error').text()).toContain('entre 1 y 72 horas');

    await wrapper.find('#input-pase-horas').setValue('80');
    await wrapper.find('#form-crear-pase-qr').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('.alert--error').text()).toContain('entre 1 y 72 horas');

    // Cambio reactivo de unidad activa sincroniza #input-pase-unidad y refresca pases
    opsStore.data.unidades = [
      { id: 9, identificador: 'PH-1', estructura_id: 1 },
      { id: 10, identificador: 'PH-2', estructura_id: 1 },
    ];
    authStore.data = { ...authStore.data!, unidad_activa_id: 10 };
    await flushPromises();
    expect((wrapper.find('#input-pase-unidad').element as HTMLSelectElement).value).toBe('10');
    expect(store.fetchMisPases).toHaveBeenCalledTimes(2);
  });

  it('deshabilita botones y bloquea doble envío concurrente al emitir o revocar pases QR', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 2,
      nombre: 'Residente',
      cedula: 'V-2',
      correo: 'res@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'PROPIETARIO',
      unidad_activa_id: 1,
    });
    const opsStore = useOperationsStore();
    const units = [{ id: 1, identificador: 'PB-01', estructura_id: 1 }];
    opsStore.data.unidades = units;
    vi.spyOn(opsStore, 'fetchUnidades').mockResolvedValue(units);

    const store = useAccessAmenitiesStore();
    vi.spyOn(store, 'fetchMisPases').mockResolvedValue([]);

    const createdPass = {
      id: 20,
      jti: '550e8400-e29b-41d4-a716-446655440020',
      unidad_id: 1,
      identificador_unidad: 'PB-01',
      creado_por_id: 2,
      nombre_visitante: 'Visitante Doble',
      cedula_visitante: 'V-22333444',
      placa_vehiculo: null,
      modalidad: 'UNICO_USO' as const,
      valido_desde: '2026-11-24T10:00:00Z',
      valido_hasta: '2026-11-25T10:00:00Z',
      estado: 'ACTIVO' as const,
      usado_en: null,
      verificado_por_id: null,
      firma_hmac: 'a'.repeat(64),
      qr_token: 'b64.hmac',
    };

    let resolveCrear!: (pase: typeof createdPass) => void;
    const crearSpy = vi.spyOn(store, 'crearPaseVisita').mockImplementation(() => {
      store.isLoading = true;
      return new Promise((resolve) => {
        resolveCrear = (pase) => {
          store.pases = [pase];
          store.isLoading = false;
          resolve(pase);
        };
      });
    });

    let resolveRevocar!: (pase: typeof createdPass) => void;
    const revocarSpy = vi.spyOn(store, 'revocarPaseVisita').mockImplementation(() => {
      store.isLoading = true;
      return new Promise((resolve) => {
        resolveRevocar = (pase) => {
          store.pases = [{ ...pase, estado: 'REVOCADO' as const }];
          store.isLoading = false;
          resolve(store.pases[0]);
        };
      });
    });

    const wrapper = mount(VisitorPassesView);
    await flushPromises();

    await wrapper.find('#input-pase-nombre').setValue('Visitante Doble');
    await wrapper.find('#input-pase-cedula').setValue('V-22333444');
    const form = wrapper.find('#form-crear-pase-qr');
    await Promise.all([form.trigger('submit.prevent'), form.trigger('submit.prevent')]);
    await flushPromises();
    expect(crearSpy).toHaveBeenCalledTimes(1);
    expect((wrapper.find('#btn-submit-pase-qr').element as HTMLButtonElement).disabled).toBe(true);

    resolveCrear(createdPass);
    await flushPromises();

    const revokeBtn = wrapper.find('#btn-revoke-qr-20');
    await Promise.all([revokeBtn.trigger('click'), revokeBtn.trigger('click')]);
    await flushPromises();
    expect((revokeBtn.element as HTMLButtonElement).disabled).toBe(true);
    await revokeBtn.trigger('click');
    expect(revocarSpy).toHaveBeenCalledTimes(1);

    resolveRevocar(createdPass);
    await flushPromises();
    expect(wrapper.find('#btn-revoke-qr-20').exists()).toBe(false);
  });
});
