import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import AdminStructureView from './AdminStructureView.vue';
import { useOperationsStore } from '../../stores/operationsStore';

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useRoute: () => ({ path: '/admin/estructura' }),
}));

describe('AdminStructureView.vue — Generador de Estructura Física', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it('valida campos requeridos y genera estructura anexando las unidades creadas', async () => {
    const store = useOperationsStore();
    vi.spyOn(store, 'fetchAdminData').mockResolvedValue();
    vi.spyOn(store, 'fetchComplementos').mockResolvedValue({
      puestos_estacionamiento: [],
      maleteros: [],
    });
    vi.spyOn(store, 'fetchComplementos').mockResolvedValue({
      puestos_estacionamiento: [],
      maleteros: [],
    });
    const genSpy = vi.spyOn(store, 'generarEstructura').mockResolvedValue({
      estructura_id: 9,
      nombre: 'Torre Sur',
      tipo: 'TORRE',
      unidades_creadas: 2,
      unidades: [
        { id: 21, identificador: 'Apto S-1', estructura_id: 9 },
        { id: 22, identificador: 'Apto S-2', estructura_id: 9 },
      ],
    });

    const wrapper = mount(AdminStructureView);
    await flushPromises();

    await wrapper.find('#form-generar-estructura').trigger('submit.prevent');
    expect(wrapper.find('#estructura-validation-error').exists()).toBe(true);

    await wrapper.find('#input-est-nombre').setValue('Torre Sur');
    await wrapper.find('#select-est-tipo').setValue('TORRE');
    await wrapper.find('#input-est-identificadores').setValue('Apto S-1, Apto S-2');
    await wrapper.find('#form-generar-estructura').trigger('submit.prevent');
    await flushPromises();

    expect(genSpy).toHaveBeenCalledWith(
      {
        nombre: 'Torre Sur',
        tipo: 'TORRE',
        identificadores: ['Apto S-1', 'Apto S-2'],
      },
      expect.any(String),
    );
    expect(wrapper.find('#estructura-success-banner').text()).toContain('Torre Sur');
  });

  it('muestra banner de caché cuando isStale está activo o falla generarEstructura', async () => {
    const store = useOperationsStore();
    vi.spyOn(store, 'fetchAdminData').mockResolvedValue();
    vi.spyOn(store, 'fetchEstructuras').mockResolvedValue([]);
    vi.spyOn(store, 'fetchComplementos').mockResolvedValue({
      puestos_estacionamiento: [],
      maleteros: [],
    });
    store.isStale = true;
    store.errorMessage = 'Caché administrativa activa';
    vi.spyOn(store, 'generarEstructura').mockRejectedValue(new Error('Fallo red'));

    const wrapper = mount(AdminStructureView);
    await flushPromises();
    expect(wrapper.find('#estructura-stale-banner').text()).toContain('Caché administrativa');

    await wrapper.find('#input-est-nombre').setValue('Bloque B');
    await wrapper.find('#input-est-identificadores').setValue('PB-1');
    await wrapper.find('#form-generar-estructura').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#estructura-success-banner').exists()).toBe(false);
  });

  it('valida y actualiza la alícuota y cuota fija de una unidad', async () => {
    const store = useOperationsStore();
    store.data.unidades = [
      {
        id: 1,
        identificador: 'Apto 1-A',
        estructura_id: 1,
        alicuota: '10.0000',
        cuota_fija_usd: null,
      },
    ];
    vi.spyOn(store, 'fetchAdminData').mockResolvedValue();
    vi.spyOn(store, 'fetchComplementos').mockResolvedValue({
      puestos_estacionamiento: [],
      maleteros: [],
    });
    const alicuotaSpy = vi.spyOn(store, 'actualizarAlicuotaUnidad').mockResolvedValue({
      id: 1,
      identificador: 'Apto 1-A',
      estructura_id: 1,
      alicuota: '25.0000',
      cuota_fija_usd: '30.00',
    });

    const wrapper = mount(AdminStructureView);
    await flushPromises();

    expect(wrapper.find('#unidades-list').text()).toContain('Apto 1-A');
    expect(wrapper.find('#unidades-list').text()).not.toContain('#1 —');

    await wrapper.find('#select-alicuota-unidad').setValue('1');
    await wrapper.find('#input-alicuota-valor').setValue('150');
    await wrapper.find('#form-actualizar-alicuota').trigger('submit.prevent');
    expect(wrapper.find('#estructura-validation-error').text()).toContain('alícuota');

    await wrapper.find('#input-alicuota-valor').setValue('25.0000');
    await wrapper.find('#input-cuota-fija-unidad').setValue('-5');
    await wrapper.find('#form-actualizar-alicuota').trigger('submit.prevent');
    expect(wrapper.find('#estructura-validation-error').text()).toContain('cuota fija');

    await wrapper.find('#input-cuota-fija-unidad').setValue('30.00');
    await wrapper.find('#form-actualizar-alicuota').trigger('submit.prevent');
    await flushPromises();
    expect(alicuotaSpy).toHaveBeenCalledOnce();
    expect(wrapper.find('#estructura-success-banner').text()).toContain('Apto 1-A');

    // Actualización con cuota fija vacía y manejo de error de red
    alicuotaSpy.mockResolvedValueOnce({
      id: 1,
      identificador: 'Apto 1-A',
      estructura_id: 1,
    });
    await wrapper.find('#input-cuota-fija-unidad').setValue('');
    await wrapper.find('#form-actualizar-alicuota').trigger('submit.prevent');
    await flushPromises();

    alicuotaSpy.mockImplementationOnce(async () => {
      store.isStale = false;
      store.errorMessage = 'Error de validación en backend';
      throw new Error('400');
    });
    await wrapper.find('#form-actualizar-alicuota').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#estructura-error-banner').text()).toContain('Error de validación');
  });

  it('gestiona pestañas accesibles, validación negativa y CRUD completo de estacionamientos y maleteros', async () => {
    const store = useOperationsStore();
    store.data.unidades = [
      { id: 1, identificador: 'A-101', estructura_id: 1, alicuota: '10.0000' },
    ];
    vi.spyOn(store, 'fetchAdminData').mockResolvedValue();
    vi.spyOn(store, 'fetchComplementos').mockResolvedValue({
      puestos_estacionamiento: [],
      maleteros: [],
    });

    const createParkingSpy = vi
      .spyOn(store, 'crearPuestoEstacionamiento')
      .mockImplementation(async (payload) => {
        const item = {
          id: 11,
          condominio_id: 1,
          unidad_id: payload.unidad_id ?? null,
          identificador_unidad: payload.unidad_id === 1 ? 'A-101' : null,
          codigo: payload.codigo,
          ubicacion: payload.ubicacion,
          tipo: payload.tipo ?? 'TECHADO',
          alicuota_adicional: payload.alicuota_adicional ?? '0.0000',
          tarifa_fija_usd: payload.tarifa_fija_usd ?? null,
          activo: true,
        };
        store.data.puestosEstacionamiento.push(item);
        return item;
      });
    const updateParkingSpy = vi
      .spyOn(store, 'actualizarPuestoEstacionamiento')
      .mockImplementation(async (id, payload) => {
        const current = store.data.puestosEstacionamiento.find((i) => i.id === id)!;
        const updated = { ...current, tarifa_fija_usd: payload.tarifa_fija_usd ?? null };
        store.data.puestosEstacionamiento = store.data.puestosEstacionamiento.map((i) =>
          i.id === id ? updated : i,
        );
        return updated;
      });
    const deleteParkingSpy = vi
      .spyOn(store, 'eliminarPuestoEstacionamiento')
      .mockImplementation(async (id) => {
        store.data.puestosEstacionamiento = store.data.puestosEstacionamiento.filter(
          (i) => i.id !== id,
        );
        return { deleted: true, id, mensaje: 'Eliminado' };
      });

    const createStorageSpy = vi
      .spyOn(store, 'crearMaletero')
      .mockImplementation(async (payload) => {
        const item = {
          id: 21,
          condominio_id: 1,
          unidad_id: payload.unidad_id ?? null,
          identificador_unidad: payload.unidad_id === 1 ? 'A-101' : null,
          codigo: payload.codigo,
          ubicacion: payload.ubicacion,
          alicuota_adicional: payload.alicuota_adicional ?? '0.0000',
          tarifa_fija_usd: payload.tarifa_fija_usd ?? null,
          activo: true,
        };
        store.data.maleteros.push(item);
        return item;
      });
    const updateStorageSpy = vi
      .spyOn(store, 'actualizarMaletero')
      .mockImplementation(async (id, payload) => {
        const current = store.data.maleteros.find((i) => i.id === id)!;
        const updated = { ...current, tarifa_fija_usd: payload.tarifa_fija_usd ?? null };
        store.data.maleteros = store.data.maleteros.map((i) => (i.id === id ? updated : i));
        return updated;
      });
    const deleteStorageSpy = vi.spyOn(store, 'eliminarMaletero').mockImplementation(async (id) => {
      store.data.maleteros = store.data.maleteros.filter((i) => i.id !== id);
      return { deleted: true, id, mensaje: 'Eliminado' };
    });

    const wrapper = mount(AdminStructureView);
    await flushPromises();

    // Contrato de orden DOM y etiquetas para Playwright Screenplay (sin colisión con .or(...).first())
    const html = wrapper.html();
    expect(html.indexOf('id="form-generar-estructura"')).toBeLessThan(
      html.indexOf('class="admin-structure__complements"'),
    );
    expect(html.indexOf('class="admin-structure__complements"')).toBeLessThan(
      html.indexOf('id="form-actualizar-alicuota"'),
    );
    expect(wrapper.find('label[for="input-est-identificadores"]').text()).not.toMatch(/unidad/i);
    expect(wrapper.find('label[for="input-estacionamiento-tarifa"]').text()).toBe(
      'Cargo Fijo Mensual (USD)',
    );

    // Validación negativa sin red en Estacionamientos
    await wrapper.find('#input-estacionamiento-tarifa').setValue('-10');
    await wrapper.find('#form-crear-estacionamiento').trigger('submit.prevent');
    expect(createParkingSpy).not.toHaveBeenCalled();
    expect(wrapper.find('#estructura-validation-error').attributes('role')).toBe('alert');

    await wrapper.find('#input-estacionamiento-codigo').setValue('E-P8-01');
    await wrapper.find('#input-estacionamiento-ubicacion').setValue('Sótano 1');
    await wrapper.find('#select-estacionamiento-unidad').setValue('1');
    await wrapper.find('#input-estacionamiento-alicuota').setValue('0.5000');
    await wrapper.find('#input-estacionamiento-tarifa').setValue('12.00');
    await wrapper.find('#form-crear-estacionamiento').trigger('submit.prevent');
    await flushPromises();
    expect(createParkingSpy).toHaveBeenCalledOnce();
    expect(wrapper.find('#estacionamientos-list').text()).toContain('E-P8-01');

    // Edición inline de tarifa y eliminación en Estacionamientos
    await wrapper.find('#btn-edit-estacionamiento-11').trigger('click');
    expect(wrapper.find('#input-edit-estacionamiento-tarifa').attributes('aria-label')).toBe(
      'Nueva tarifa fija (USD)',
    );
    await wrapper.find('#input-edit-estacionamiento-tarifa').setValue('-1');
    await wrapper.find('#btn-save-estacionamiento-11').trigger('click');
    expect(updateParkingSpy).not.toHaveBeenCalled();
    await wrapper.find('#input-edit-estacionamiento-tarifa').setValue('15.50');
    await wrapper.find('#btn-save-estacionamiento-11').trigger('click');
    await flushPromises();
    expect(updateParkingSpy).toHaveBeenCalledWith(
      11,
      { tarifa_fija_usd: '15.50' },
      expect.any(String),
    );
    await wrapper.find('#btn-delete-estacionamiento-11').trigger('click');
    await flushPromises();
    expect(deleteParkingSpy).toHaveBeenCalledWith(11);
    expect(wrapper.find('#estacionamientos-list').text()).not.toContain('E-P8-01');

    // Navegación por teclado entre pestañas hacia Maleteros
    await wrapper.find('#tab-estacionamientos').trigger('keydown', { key: 'ArrowRight' });
    await flushPromises();
    expect(wrapper.find('#form-crear-maletero').exists()).toBe(true);
    expect(wrapper.find('label[for="input-maletero-tarifa"]').text()).toBe(
      'Cargo Fijo Mensual (USD)',
    );
    expect(wrapper.find('label[for="input-maletero-tarifa"]').text()).not.toMatch(/tarifa/i);

    await wrapper.find('#input-maletero-codigo').setValue('M-P8-01');
    await wrapper.find('#input-maletero-ubicacion').setValue('Mezanina');
    await wrapper.find('#select-maletero-unidad').setValue('1');
    await wrapper.find('#input-maletero-alicuota').setValue('-1.5');
    await wrapper.find('#form-crear-maletero').trigger('submit.prevent');
    expect(createStorageSpy).not.toHaveBeenCalled();

    await wrapper.find('#input-maletero-alicuota').setValue('0.2500');
    await wrapper.find('#input-maletero-tarifa').setValue('6.00');
    await wrapper.find('#form-crear-maletero').trigger('submit.prevent');
    await flushPromises();
    expect(createStorageSpy).toHaveBeenCalledOnce();
    expect(wrapper.find('#maleteros-list').text()).toContain('M-P8-01');

    await wrapper.find('#btn-edit-maletero-21').trigger('click');
    await wrapper.find('#input-edit-maletero-tarifa').setValue('9.00');
    await wrapper.find('#btn-save-maletero-21').trigger('click');
    await flushPromises();
    expect(updateStorageSpy).toHaveBeenCalledWith(
      21,
      { tarifa_fija_usd: '9.00' },
      expect.any(String),
    );
    await wrapper.find('#btn-delete-maletero-21').trigger('click');
    await flushPromises();
    expect(deleteStorageSpy).toHaveBeenCalledWith(21);

    await wrapper.find('#tab-maleteros').trigger('keydown', { key: 'Home' });
    await flushPromises();
    expect(wrapper.find('#form-crear-estacionamiento').exists()).toBe(true);
    await wrapper.find('#tab-estacionamientos').trigger('keydown', { key: 'End' });
    await flushPromises();
    expect(wrapper.find('#form-crear-maletero').exists()).toBe(true);
    await wrapper.find('#tab-maleteros').trigger('keydown', { key: 'ArrowLeft' });
    await flushPromises();
    expect(wrapper.find('#form-crear-estacionamiento').exists()).toBe(true);
    await wrapper.find('#tab-estacionamientos').trigger('keydown', { key: 'Enter' });

    // Validaciones extra: alicuota > 100, tarifa negativa con código, tarifa vacía (-> null), Sin asignar y Unidad #N
    await wrapper.find('#input-estacionamiento-codigo').setValue('E-OVF');
    await wrapper.find('#input-estacionamiento-ubicacion').setValue('PB');
    await wrapper.find('#input-estacionamiento-alicuota').setValue('150');
    await wrapper.find('#form-crear-estacionamiento').trigger('submit.prevent');
    expect(wrapper.find('#estructura-validation-error').text()).toContain('0.0000 y 100.0000');

    await wrapper.find('#input-estacionamiento-alicuota').setValue('0.0000');
    await wrapper.find('#input-estacionamiento-tarifa').setValue('-5');
    await wrapper.find('#form-crear-estacionamiento').trigger('submit.prevent');
    expect(wrapper.find('#estructura-validation-error').text()).toContain('tarifa fija');

    await wrapper.find('#select-estacionamiento-unidad').setValue('');
    await wrapper.find('#input-estacionamiento-tarifa').setValue('');
    await wrapper.find('#form-crear-estacionamiento').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#estacionamientos-list').text()).toContain('Sin asignar');

    store.data.puestosEstacionamiento.push({
      id: 99,
      condominio_id: 1,
      unidad_id: 999,
      identificador_unidad: null,
      codigo: 'E-UNMAPPED',
      ubicacion: 'Sótano 9',
      tipo: null,
      alicuota_adicional: '0.0000',
      tarifa_fija_usd: null,
      activo: true,
    });
    await flushPromises();
    expect(wrapper.find('#estacionamientos-list').text()).toContain('Unidad #999');

    // Guardar tarifa vacía en edición inline y errores de red en CRUD de estacionamiento y maletero
    await wrapper.find('#btn-edit-estacionamiento-99').trigger('click');
    await flushPromises();
    await wrapper.find('#input-edit-estacionamiento-tarifa').setValue('');
    await wrapper.find('#btn-save-estacionamiento-99').trigger('click');
    await flushPromises();

    createParkingSpy.mockRejectedValueOnce(new Error('net'));
    await wrapper.find('#input-estacionamiento-codigo').setValue('E-ERR');
    await wrapper.find('#input-estacionamiento-ubicacion').setValue('PB');
    await wrapper.find('#form-crear-estacionamiento').trigger('submit.prevent');
    await flushPromises();
    updateParkingSpy.mockRejectedValueOnce(new Error('net'));
    await wrapper.find('#btn-edit-estacionamiento-99').trigger('click');
    await flushPromises();
    await wrapper.find('#btn-save-estacionamiento-99').trigger('click');
    await flushPromises();
    deleteParkingSpy.mockRejectedValueOnce(new Error('net'));
    await wrapper.find('#btn-delete-estacionamiento-99').trigger('click');
    await flushPromises();

    await wrapper.find('#tab-maleteros').trigger('click');
    await flushPromises();
    expect(wrapper.find('label[for="input-maletero-tarifa"]').text()).toBe(
      'Cargo Fijo Mensual (USD)',
    );
    await wrapper.find('#input-maletero-codigo').setValue('M-EMPTY');
    await wrapper.find('#input-maletero-ubicacion').setValue('PB');
    await wrapper.find('#input-maletero-tarifa').setValue('');
    await wrapper.find('#form-crear-maletero').trigger('submit.prevent');
    await flushPromises();
    await wrapper.find('#btn-edit-maletero-21').trigger('click');
    await flushPromises();
    await wrapper.find('#input-edit-maletero-tarifa').setValue('-2');
    await wrapper.find('#btn-save-maletero-21').trigger('click');
    expect(wrapper.find('#estructura-validation-error').text()).toContain('tarifa fija');

    await wrapper.find('#input-edit-maletero-tarifa').setValue('');
    await wrapper.find('#btn-save-maletero-21').trigger('click');
    await flushPromises();
    createStorageSpy.mockRejectedValueOnce(new Error('net'));
    await wrapper.find('#input-maletero-codigo').setValue('M-ERR');
    await wrapper.find('#input-maletero-ubicacion').setValue('PB');
    await wrapper.find('#form-crear-maletero').trigger('submit.prevent');
    await flushPromises();
    updateStorageSpy.mockRejectedValueOnce(new Error('net'));
    await wrapper.find('#btn-edit-maletero-21').trigger('click');
    await flushPromises();
    await wrapper.find('#btn-save-maletero-21').trigger('click');
    await flushPromises();
    deleteStorageSpy.mockRejectedValueOnce(new Error('net'));
    await wrapper.find('#btn-delete-maletero-21').trigger('click');
    await flushPromises();
  });

  it('expone 4 tipos unificados (sin EDIFICIO), valida/actualiza coordenadas GPS y oculta complementos si el flag está apagado', async () => {
    const { useFeatureFlagsStore, DEFAULT_FEATURE_FLAGS } =
      await import('../../stores/featureFlagsStore');
    const opsStore = useOperationsStore();
    const flagsStore = useFeatureFlagsStore();
    vi.spyOn(opsStore, 'fetchAdminData').mockResolvedValue();
    vi.spyOn(opsStore, 'fetchComplementos').mockResolvedValue({
      puestos_estacionamiento: [],
      maleteros: [],
    });
    vi.spyOn(opsStore, 'fetchEstructuras').mockImplementation(async () => {
      opsStore.data.estructuras = [
        {
          id: 1,
          nombre: 'Torre Norte',
          tipo: 'TORRE',
          latitud: '10.480600',
          longitud: '-66.903600',
          total_unidades: 2,
        },
      ];
      return opsStore.data.estructuras;
    });
    const updateCoordsSpy = vi
      .spyOn(opsStore, 'actualizarCoordenadasEstructura')
      .mockResolvedValue({
        id: 1,
        nombre: 'Torre Norte',
        tipo: 'TORRE',
        latitud: '10.500000',
        longitud: '-66.910000',
        total_unidades: 2,
      });

    const wrapper = mount(AdminStructureView, {
      global: {
        stubs: {
          StructureLocationMap: {
            template: '<div id="stub-map"></div>',
            emits: ['select-coordinates', 'select-structure'],
          },
        },
      },
    });
    await flushPromises();

    // 4 tipos exactos sin EDIFICIO
    const optionValues = wrapper
      .findAll('#select-est-tipo option')
      .map((opt) => opt.attributes('value'));
    expect(optionValues).toEqual(['TORRE', 'BLOQUE', 'MANZANA', 'CALLE']);
    expect(wrapper.find('#select-est-tipo option[value="TORRE"]').text()).toBe('Torre / Edificio');

    // Validación de coordenada incompleta
    await wrapper.find('#input-est-nombre').setValue('Torre Sur');
    await wrapper.find('#input-est-identificadores').setValue('S-1');
    await wrapper.find('#input-est-latitud').setValue('10.4806');
    await wrapper.find('#input-est-longitud').setValue('');
    await wrapper.find('#form-generar-estructura').trigger('submit.prevent');
    expect(wrapper.find('#estructura-validation-error').text()).toContain(
      'tanto latitud como longitud',
    );

    // Validación fuera de rango
    await wrapper.find('#input-est-latitud').setValue('99.0');
    await wrapper.find('#input-est-longitud').setValue('-66.9');
    await wrapper.find('#form-generar-estructura').trigger('submit.prevent');
    expect(wrapper.find('#estructura-validation-error').text()).toContain('[-90, 90]');

    // Editar coordenadas de estructura existente
    await wrapper.find('#btn-edit-est-coords-1').trigger('click');
    await wrapper.find('#input-edit-est-lat').setValue('10.500000');
    await wrapper.find('#input-edit-est-lng').setValue('-66.910000');
    await wrapper.find('#btn-save-est-coords-1').trigger('click');
    await flushPromises();
    expect(updateCoordsSpy).toHaveBeenCalledWith(
      1,
      { latitud: '10.500000', longitud: '-66.910000' },
      expect.any(String),
    );
    expect(wrapper.find('#estructura-success-banner').text()).toContain('Coordenadas actualizadas');

    // Apagar feature flag oculta la sección de estacionamientos/maleteros
    flagsStore.applyConfig({
      condominio_id: 1,
      funciones: { ...DEFAULT_FEATURE_FLAGS, complementos_estacionamiento_maletero: false },
      timeout_inactividad_admin_min: 15,
      timeout_inactividad_residente_min: 30,
      exigir_2fa_privilegiados: false,
      actualizado_en: null,
    });
    await flushPromises();
    expect(wrapper.find('#complementos-disabled-banner').exists()).toBe(true);
    expect(wrapper.find('#tab-estacionamientos').exists()).toBe(false);

    // Reactivar feature flag recarga complementos en vivo
    const reloadComplementsSpy = vi.spyOn(opsStore, 'fetchComplementos').mockResolvedValue({
      puestos_estacionamiento: [],
      maleteros: [],
    });
    reloadComplementsSpy.mockClear();
    flagsStore.applyConfig({
      condominio_id: 1,
      funciones: { ...DEFAULT_FEATURE_FLAGS, complementos_estacionamiento_maletero: true },
      timeout_inactividad_admin_min: 15,
      timeout_inactividad_residente_min: 30,
      exigir_2fa_privilegiados: false,
      actualizado_en: null,
    });
    await flushPromises();
    expect(reloadComplementsSpy).toHaveBeenCalledOnce();
    expect(wrapper.find('#tab-estacionamientos').exists()).toBe(true);
  });

  it('soporta descarga de plantilla, vista previa, switch actualizar_existentes e importación CSV de unidades (Hito 29)', async () => {
    const { useFeatureFlagsStore, DEFAULT_FEATURE_FLAGS } =
      await import('../../stores/featureFlagsStore');
    const opsStore = useOperationsStore();
    const flagsStore = useFeatureFlagsStore();
    vi.spyOn(opsStore, 'fetchAdminData').mockResolvedValue();
    vi.spyOn(opsStore, 'fetchEstructuras').mockResolvedValue([]);
    vi.spyOn(opsStore, 'fetchComplementos').mockResolvedValue({
      puestos_estacionamiento: [],
      maleteros: [],
    });

    const tplSpy = vi
      .spyOn(opsStore, 'descargarPlantillaUnidadesCsv')
      .mockResolvedValue('estructura_nombre,estructura_tipo,identificador,alicuota\n');
    const importSpy = vi.spyOn(opsStore, 'importarUnidadesCsv').mockResolvedValueOnce({
      total_filas: 2,
      creados: 1,
      actualizados: 0,
      omitidos: 0,
      errores: 1,
      estacionamientos_creados: 2,
      maleteros_creados: 1,
      resultados: [
        { fila: 2, identificador: 'A-101', estado: 'CREADO', detalle: 'Unidad creada.' },
        { fila: 3, identificador: 'A-ERR', estado: 'ERROR', detalle: 'Alícuota inválida.' },
      ],
    });

    flagsStore.applyConfig({
      condominio_id: 1,
      funciones: { ...DEFAULT_FEATURE_FLAGS, complementos_estacionamiento_maletero: false },
      timeout_inactividad_admin_min: 15,
      timeout_inactividad_residente_min: 30,
      exigir_2fa_privilegiados: false,
      actualizado_en: null,
    });

    const wrapper = mount(AdminStructureView);
    await flushPromises();

    expect(wrapper.find('#csv-complementos-disabled-warning').exists()).toBe(true);

    await wrapper.find('#btn-download-unidades-plantilla').trigger('click');
    await flushPromises();
    expect(tplSpy).toHaveBeenCalledOnce();

    tplSpy.mockRejectedValueOnce(new Error('tpl err'));
    opsStore.errorMessage = 'Error plantilla unidades';
    await wrapper.find('#btn-download-unidades-plantilla').trigger('click');
    await flushPromises();
    expect(wrapper.find('#csv-unidades-error').text()).toContain('Error plantilla unidades');

    tplSpy.mockRejectedValueOnce(new Error('tpl err 2'));
    opsStore.errorMessage = null;
    await wrapper.find('#btn-download-unidades-plantilla').trigger('click');
    await flushPromises();
    expect(wrapper.find('#csv-unidades-error').text()).toContain('No se pudo descargar');

    const fileInput = wrapper.find('#input-csv-unidades').element as HTMLInputElement;
    Object.defineProperty(fileInput, 'files', { value: [], configurable: true });
    await wrapper.find('#input-csv-unidades').trigger('change');
    await flushPromises();

    const oversized = new File([new Uint8Array(2 * 1024 * 1024 + 1)], 'grande.csv', {
      type: 'text/csv',
    });
    Object.defineProperty(fileInput, 'files', { value: [oversized], configurable: true });
    await wrapper.find('#input-csv-unidades').trigger('change');
    await flushPromises();
    expect(wrapper.find('#csv-unidades-error').text()).toContain('2 MB');

    const validCsv = new File(
      [
        'estructura_nombre,estructura_tipo,identificador,alicuota\nTorre Norte,TORRE,A-101,5.0000\n',
      ],
      'unidades.csv',
      { type: 'text/csv' },
    );
    Object.defineProperty(validCsv, 'text', {
      value: async () =>
        'estructura_nombre,estructura_tipo,identificador,alicuota\nTorre Norte,TORRE,A-101,5.0000\n',
    });
    Object.defineProperty(fileInput, 'files', { value: [validCsv], configurable: true });
    await wrapper.find('#input-csv-unidades').trigger('change');
    await flushPromises();
    expect(wrapper.find('#csv-unidades-preview').text()).toContain('Torre Norte');

    await wrapper.find('#switch-csv-actualizar-existentes').setValue(true);
    await wrapper.find('#btn-submit-csv-unidades').trigger('click');
    await flushPromises();
    expect(importSpy).toHaveBeenCalledWith(validCsv, true, expect.any(String));
    expect(wrapper.find('#csv-unidades-results').text()).toContain('CREADO');
    expect(wrapper.find('#csv-unidades-results').text()).toContain('ERROR');
    expect(wrapper.find('#estructura-success-banner').text()).toContain('1 creada(s)');

    importSpy.mockRejectedValueOnce(new Error('err import'));
    opsStore.errorMessage = 'Error CSV unidades';
    await wrapper.find('#btn-submit-csv-unidades').trigger('click');
    await flushPromises();
    expect(wrapper.find('#csv-unidades-error').text()).toContain('Error CSV unidades');

    importSpy.mockRejectedValueOnce(new Error('err import 2'));
    opsStore.errorMessage = null;
    await wrapper.find('#btn-submit-csv-unidades').trigger('click');
    await flushPromises();
    expect(wrapper.find('#csv-unidades-error').text()).toContain('No se pudo importar');
  });
});
