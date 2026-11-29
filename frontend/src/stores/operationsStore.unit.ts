import { createPinia, setActivePinia } from 'pinia';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient, ApiError } from '../services/apiClient';
import type { UsuarioPerfil } from './authStore';
import {
  useOperationsStore,
  type BitacoraActaDTO,
  type FotoVoceroDTO,
  type IncidenciaDTO,
  type TareaDiariaDTO,
  type UnidadDTO,
} from './operationsStore';
import * as storeErrors from './storeErrors';

vi.mock('./storeErrors', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./storeErrors')>();
  return {
    ...actual,
    resolveStoreError: vi.fn(actual.resolveStoreError),
  };
});

function resolveCheckingLoading<T>(store: { isLoading: boolean }, result: T): () => Promise<T> {
  return async () => {
    expect(store.isLoading).toBe(true);
    return result;
  };
}

function rejectCheckingLoading(store: { isLoading: boolean }, err: unknown): () => Promise<never> {
  return async () => {
    expect(store.isLoading).toBe(true);
    throw err;
  };
}

function buildUnidad(overrides: Partial<UnidadDTO> = {}): UnidadDTO {
  return {
    id: 10,
    identificador: 'Torre A-101',
    estructura_id: 2,
    ...overrides,
  };
}

function buildUsuario(overrides: Partial<UsuarioPerfil> = {}): UsuarioPerfil {
  return {
    id: 5,
    nombre: 'Pedro Fantasma',
    cedula: 'V-55',
    correo: 'pedro@test.com',
    telefono: '0414',
    es_activo: false,
    rol: 'FANTASMA',
    ...overrides,
  };
}

function buildIncidencia(overrides: Partial<IncidenciaDTO> = {}): IncidenciaDTO {
  return {
    id: 1,
    usuario_creador_id: 2,
    area: 'Ascensor',
    descripcion: 'Ruido en polea',
    url_foto: null,
    estado: 'ABIERTO',
    adhesiones_count: 1,
    ...overrides,
  };
}

function buildTarea(overrides: Partial<TareaDiariaDTO> = {}): TareaDiariaDTO {
  return {
    id: 100,
    plantilla_id: 1,
    incidencia_id: null,
    titulo: 'Purgar bomba',
    area: 'Cuarto de bombas',
    fecha: '2026-10-30',
    completada: false,
    url_evidencia: null,
    ...overrides,
  };
}

function buildFoto(overrides: Partial<FotoVoceroDTO> = {}): FotoVoceroDTO {
  return {
    id: 30,
    usuario_id: 4,
    periodo: '2026-10',
    area: 'Azotea',
    comentario: 'Manto revisado',
    url_foto: 'https://cdn.condominio.test/voceros/30.avif',
    ...overrides,
  };
}

function buildActa(overrides: Partial<BitacoraActaDTO> = {}): BitacoraActaDTO {
  return {
    id: 1,
    fecha: '2026-10-29',
    hora: '19:00',
    ubicacion: 'Salón',
    contenido: 'Aprobado presupuesto',
    autor_id: 1,
    ...overrides,
  };
}

describe('operationsStore — Patrón No Destructivo, Incidencias, Conserjería, Voceros y Administración', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.restoreAllMocks();
  });

  it('sincroniza datos administrativos y preserva caché con isStale=true ante fallos de red o ApiError', async () => {
    const store = useOperationsStore();
    vi.spyOn(apiClient, 'get')
      .mockResolvedValueOnce([{ id: 10, identificador: 'Torre A-101', estructura_id: 2 }])
      .mockResolvedValueOnce([
        {
          id: 5,
          nombre: 'Pedro Fantasma',
          cedula: 'V-55',
          correo: 'pedro@test.com',
          telefono: '0414',
          es_activo: false,
          rol: 'FANTASMA',
        },
      ]);

    await store.fetchAdminData();
    expect(store.data.unidades).toHaveLength(1);
    expect(store.data.usuariosPendientes).toHaveLength(1);
    expect(store.isStale).toBe(false);

    vi.spyOn(apiClient, 'get').mockRejectedValueOnce(new Error('Network down'));
    await store.fetchAdminData();
    expect(store.isStale).toBe(true);
    expect(store.data.unidades).toHaveLength(1);

    vi.spyOn(apiClient, 'get').mockRejectedValueOnce(new ApiError(503, 'Servicio ocupado'));
    await store.fetchAdminData();
    expect(store.errorMessage).toBe('Servicio ocupado');
  });

  it('genera estructura, activa usuario fantasma y asigna cargo de Junta', async () => {
    const store = useOperationsStore();
    store.data.usuariosPendientes = [
      {
        id: 7,
        nombre: 'Luis',
        cedula: 'V-77',
        correo: 'luis@test.com',
        telefono: '0414',
        es_activo: false,
        rol: 'FANTASMA',
      },
    ];

    vi.spyOn(apiClient, 'post').mockResolvedValueOnce({
      estructura_id: 3,
      nombre: 'Torre Norte',
      tipo: 'TORRE',
      unidades_creadas: 2,
      unidades: [
        { id: 11, identificador: 'N-1', estructura_id: 3 },
        { id: 12, identificador: 'N-2', estructura_id: 3 },
      ],
    });

    const gen = await store.generarEstructura(
      { nombre: 'Torre Norte', tipo: 'TORRE', identificadores: ['N-1', 'N-2'] },
      'idemp-est-1',
    );
    expect(gen.unidades_creadas).toBe(2);

    vi.spyOn(apiClient, 'put')
      .mockResolvedValueOnce({
        id: 7,
        nombre: 'Luis',
        cedula: 'V-77',
        correo: 'luis@test.com',
        telefono: '0414',
        es_activo: true,
        rol: 'PROPIETARIO',
      })
      .mockResolvedValueOnce({
        id: 7,
        nombre: 'Luis',
        cedula: 'V-77',
        correo: 'luis@test.com',
        telefono: '0414',
        es_activo: true,
        rol: 'TESORERO',
      });

    await store.asignarUsuarioFantasma(7, {
      unidad_id: 11,
      tipo_ocupante: 'PROPIETARIO',
      rol: 'PROPIETARIO',
    });
    expect(store.data.usuariosPendientes).toHaveLength(0);

    const junta = await store.asignarCargoJunta({ usuario_id: 7, cargo: 'TESORERO' });
    expect(junta.rol).toBe('TESORERO');
  });

  it('gestiona embudo de incidencias (listar, crear, adherir y ordenar por prioridad)', async () => {
    const store = useOperationsStore();
    vi.spyOn(apiClient, 'get').mockResolvedValueOnce([
      {
        id: 1,
        usuario_creador_id: 2,
        area: 'Ascensor',
        descripcion: 'Ruido en polea',
        url_foto: null,
        estado: 'ABIERTO',
        adhesiones_count: 2,
      },
    ]);

    await store.fetchIncidencias();
    expect(store.data.incidencias).toHaveLength(1);

    vi.spyOn(apiClient, 'post')
      .mockResolvedValueOnce({
        id: 2,
        usuario_creador_id: 3,
        area: 'Portón',
        descripcion: 'Control remoto no responde',
        url_foto: null,
        estado: 'ABIERTO',
        adhesiones_count: 1,
      })
      .mockResolvedValueOnce({
        id: 2,
        usuario_creador_id: 3,
        area: 'Portón',
        descripcion: 'Control remoto no responde',
        url_foto: null,
        estado: 'ABIERTO',
        adhesiones_count: 5,
      });

    await store.crearIncidencia(
      { area: 'Portón', descripcion: 'Control remoto no responde' },
      'idemp-inc-1',
    );
    expect(store.data.incidencias).toHaveLength(2);

    await store.adherirIncidencia(2);
    expect(store.data.incidencias[0]?.id).toBe(2);
    expect(store.data.incidencias[0]?.adhesiones_count).toBe(5);
  });

  it('gestiona tareas del conserje, galería de voceros (cuota 30 fotos) y bitácora del secretario', async () => {
    const store = useOperationsStore();
    vi.spyOn(apiClient, 'get')
      .mockResolvedValueOnce([
        {
          id: 100,
          plantilla_id: 1,
          incidencia_id: 2,
          titulo: 'Purgar bomba hidroneumática',
          area: 'Cuarto de bombas',
          fecha: '2026-10-30',
          completada: false,
          url_evidencia: null,
        },
      ])
      .mockResolvedValueOnce({
        periodo: '2026-10',
        fotos_usadas_mes: 29,
        limite_mensual: 30,
        fotos: [],
      })
      .mockResolvedValueOnce([
        {
          id: 1,
          fecha: '2026-10-29',
          hora: '19:00',
          ubicacion: 'Salón de usos múltiples',
          contenido: 'Aprobado presupuesto de impermeabilización.',
          autor_id: 1,
        },
      ]);

    await store.fetchTareasDiarias();
    await store.fetchGaleriaVoceros('2026-10');
    await store.fetchBitacora();

    expect(store.remainingPhotosThisMonth).toBe(1);
    expect(store.isPhotoQuotaExhausted).toBe(false);

    vi.spyOn(apiClient, 'put').mockResolvedValueOnce({
      ...store.data.tareasDiarias[0]!,
      completada: true,
    });
    await store.completarTareaDiaria(100);
    expect(store.data.tareasDiarias[0]?.completada).toBe(true);

    vi.spyOn(apiClient, 'post')
      .mockResolvedValueOnce({
        id: 30,
        usuario_id: 4,
        periodo: '2026-10',
        area: 'Azotea',
        comentario: 'Manto asfáltico revisado',
        url_foto: 'https://cdn.condominio.test/voceros/30.avif',
      })
      .mockResolvedValueOnce({
        id: 2,
        fecha: '2026-10-30',
        hora: '20:00',
        ubicacion: 'Conserjería',
        contenido: 'Entrega de llaves de cuarto eléctrico.',
        autor_id: 1,
      });

    await store.subirFotoVocero({
      periodo: '2026-10',
      area: 'Azotea',
      comentario: 'Manto asfáltico revisado',
      url_foto: 'https://cdn.condominio.test/voceros/30.avif',
    });
    expect(store.isPhotoQuotaExhausted).toBe(true);

    await store.crearActaBitacora({
      fecha: '2026-10-30',
      hora: '20:00',
      ubicacion: 'Conserjería',
      contenido: 'Entrega de llaves de cuarto eléctrico.',
    });
    expect(store.data.bitacora).toHaveLength(2);
  });

  it('maneja errores en lecturas y mutaciones de operaciones preservando estado no destructivo', async () => {
    const store = useOperationsStore();

    vi.spyOn(apiClient, 'get').mockResolvedValueOnce([
      { id: 10, identificador: 'Torre A-101', estructura_id: 2 },
    ]);
    const unidadesRes = await store.fetchUnidades();
    expect(unidadesRes).toHaveLength(1);
    expect(store.data.unidades[0]?.identificador).toBe('Torre A-101');

    // Fallos de red en GET sin caché previa NO activan isStale; con caché SÍ activan isStale
    store.resetState();
    vi.spyOn(apiClient, 'get').mockRejectedValue(new Error('Network down'));
    await store.fetchUnidades();
    expect(store.isStale).toBe(false);

    // Cargar caché para verificar isStale = true en GET posteriores
    store.data.incidencias = [
      {
        id: 1,
        usuario_creador_id: 1,
        area: 'Lobby',
        descripcion: 'Foco',
        url_foto: null,
        estado: 'ABIERTO',
        adhesiones_count: 1,
      },
    ];
    store.data.tareasDiarias = [
      {
        id: 1,
        plantilla_id: null,
        incidencia_id: null,
        titulo: 'Limpiar',
        area: 'PB',
        fecha: '2026-10-30',
        completada: false,
        url_evidencia: null,
      },
    ];
    store.data.galeriaVoceros.fotos = [
      {
        id: 1,
        usuario_id: 1,
        periodo: '2026-10',
        area: 'Azotea',
        comentario: 'Ok',
        url_foto: '/api/health',
      },
    ];
    store.data.bitacora = [
      { id: 1, fecha: '2026-10-30', hora: '09:00', ubicacion: 'PB', contenido: 'Ok', autor_id: 1 },
    ];

    vi.spyOn(apiClient, 'get')
      .mockRejectedValueOnce(new Error('Err inc'))
      .mockRejectedValueOnce(new ApiError(500, 'Err inc api'))
      .mockRejectedValueOnce(new Error('Err tareas'))
      .mockRejectedValueOnce(new ApiError(500, 'Err tareas api'))
      .mockRejectedValueOnce(new Error('Err galeria'))
      .mockRejectedValueOnce(new ApiError(500, 'Err galeria api'))
      .mockRejectedValueOnce(new Error('Err bitacora'))
      .mockRejectedValueOnce(new ApiError(500, 'Err bitacora api'));

    await store.fetchIncidencias();
    await store.fetchIncidencias();
    await store.fetchTareasDiarias();
    await store.fetchTareasDiarias();
    await store.fetchGaleriaVoceros();
    await store.fetchGaleriaVoceros();
    await store.fetchBitacora();
    await store.fetchBitacora();
    expect(store.isStale).toBe(true);

    // Rutas de tareas administrativas (plantillas, tarea diaria, generar diarias)
    vi.spyOn(apiClient, 'post')
      .mockResolvedValueOnce({
        id: 1,
        titulo: 'Revisar tanques',
        area: 'Azotea',
        frecuencia: 'DIARIA',
        activa: true,
      })
      .mockResolvedValueOnce({
        id: 200,
        plantilla_id: null,
        incidencia_id: null,
        titulo: 'Cambiar bombillo',
        area: 'PB',
        fecha: '2026-10-30',
        completada: false,
        url_evidencia: null,
      })
      .mockResolvedValueOnce({ tareas_generadas: 3 })
      .mockRejectedValueOnce(new ApiError(403, 'Sin permiso plantilla'))
      .mockRejectedValueOnce(new ApiError(400, 'Tarea inválida'))
      .mockRejectedValueOnce(new ApiError(403, 'Sin permiso generar'));

    const pt = await store.crearPlantillaTarea({ titulo: 'Revisar tanques', area: 'Azotea' });
    expect(pt.id).toBe(1);
    const td = await store.crearTareaDiaria({ titulo: 'Cambiar bombillo', area: 'PB' });
    expect(td.id).toBe(200);
    const genRes = await store.generarTareasDiarias('2026-10-30');
    expect(genRes.tareas_generadas).toBe(3);

    await expect(store.crearPlantillaTarea({ titulo: 'X', area: 'Y' })).rejects.toThrow();
    await expect(store.crearTareaDiaria({ titulo: 'X', area: 'Y' })).rejects.toThrow();
    await expect(store.generarTareasDiarias()).rejects.toThrow();
    expect(store.isStale).toBe(false);

    vi.spyOn(apiClient, 'post')
      .mockRejectedValueOnce(new ApiError(409, 'Estructura duplicada'))
      .mockRejectedValueOnce(new Error('Red estructura'))
      .mockRejectedValueOnce(new ApiError(409, 'Incidencia duplicada'))
      .mockRejectedValueOnce(new Error('Red incidencia'))
      .mockRejectedValueOnce(new ApiError(409, 'Ya te sumaste'))
      .mockRejectedValueOnce(new Error('Red adherir'))
      .mockRejectedValueOnce(new ApiError(429, 'Límite mensual de 30 fotografías alcanzado.'))
      .mockRejectedValueOnce(new Error('Red foto'))
      .mockRejectedValueOnce(new ApiError(400, 'Acta inválida'))
      .mockRejectedValueOnce(new Error('Red acta'));

    await expect(
      store.generarEstructura({ nombre: 'T', tipo: 'TORRE', identificadores: ['1'] }, 'k1'),
    ).rejects.toThrow();
    await expect(
      store.generarEstructura({ nombre: 'T', tipo: 'TORRE', identificadores: ['1'] }, 'k2'),
    ).rejects.toThrow();
    await expect(store.crearIncidencia({ area: 'A', descripcion: 'D' }, 'k3')).rejects.toThrow();
    await expect(store.crearIncidencia({ area: 'A', descripcion: 'D' }, 'k4')).rejects.toThrow();
    await expect(store.adherirIncidencia(1)).rejects.toThrow();
    await expect(store.adherirIncidencia(1)).rejects.toThrow();
    await expect(
      store.subirFotoVocero({
        periodo: '2026-10',
        area: 'A',
        comentario: 'C',
        url_foto: 'https://x.test/1.avif',
      }),
    ).rejects.toThrow();
    await expect(
      store.subirFotoVocero({
        periodo: '2026-10',
        area: 'A',
        comentario: 'C',
        url_foto: 'https://x.test/1.avif',
      }),
    ).rejects.toThrow();
    await expect(
      store.crearActaBitacora({
        fecha: '2026-10-30',
        hora: '10:00',
        ubicacion: 'U',
        contenido: 'C',
      }),
    ).rejects.toThrow();
    await expect(
      store.crearActaBitacora({
        fecha: '2026-10-30',
        hora: '10:00',
        ubicacion: 'U',
        contenido: 'C',
      }),
    ).rejects.toThrow();

    vi.spyOn(apiClient, 'put')
      .mockRejectedValueOnce(new ApiError(404, 'Usuario no existe'))
      .mockRejectedValueOnce(new Error('Red usuario'))
      .mockRejectedValueOnce(new ApiError(400, 'No es propietario'))
      .mockRejectedValueOnce(new Error('Red junta'))
      .mockRejectedValueOnce(new ApiError(404, 'Tarea no existe'))
      .mockRejectedValueOnce(new Error('Red tarea'));

    await expect(
      store.asignarUsuarioFantasma(99, {
        unidad_id: 1,
        tipo_ocupante: 'PROPIETARIO',
        rol: 'PROPIETARIO',
      }),
    ).rejects.toThrow();
    await expect(
      store.asignarUsuarioFantasma(99, {
        unidad_id: 1,
        tipo_ocupante: 'PROPIETARIO',
        rol: 'PROPIETARIO',
      }),
    ).rejects.toThrow();
    await expect(store.asignarCargoJunta({ usuario_id: 99, cargo: 'TESORERO' })).rejects.toThrow();
    await expect(store.asignarCargoJunta({ usuario_id: 99, cargo: 'TESORERO' })).rejects.toThrow();
    await expect(store.completarTareaDiaria(99)).rejects.toThrow();
    await expect(store.completarTareaDiaria(99)).rejects.toThrow();

    vi.spyOn(apiClient, 'put')
      .mockResolvedValueOnce({
        id: 1,
        identificador: 'Apto 1-A',
        estructura_id: 1,
        alicuota: '25.0000',
        cuota_fija_usd: '30.00',
      })
      .mockRejectedValueOnce(new ApiError(404, 'Unidad no existe'))
      .mockRejectedValueOnce(new Error('Red alícuota'));

    store.data.unidades = [{ id: 1, identificador: 'Apto 1-A', estructura_id: 1 }];
    const uUpd = await store.actualizarAlicuotaUnidad(
      1,
      { alicuota: '25.0000', cuota_fija_usd: '30.00' },
      'idemp-ali-1',
    );
    expect(uUpd.alicuota).toBe('25.0000');
    await expect(
      store.actualizarAlicuotaUnidad(999, { alicuota: '10.0000' }, 'idemp-ali-2'),
    ).rejects.toThrow();
    await expect(
      store.actualizarAlicuotaUnidad(999, { alicuota: '10.0000' }, 'idemp-ali-3'),
    ).rejects.toThrow();
  });

  it('mantiene isStale=false y limpia sesión ante ApiError 401 (Hito 17.2)', async () => {
    const { useAuthStore } = await import('./authStore');
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 6,
      nombre: 'Admin Ops',
      cedula: 'V-6',
      correo: 'ops@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'PRESIDENTE',
    });

    const store = useOperationsStore();
    vi.spyOn(apiClient, 'get').mockRejectedValue(new ApiError(401, 'Sesión revocada'));
    await store.fetchAdminData();
    expect(store.isStale).toBe(false);
    expect(authStore.isAuthenticated).toBe(false);
  });

  it('inicializa estado limpio con periodo YYYY-MM y resetState limpia isLoading e isStale', () => {
    const store = useOperationsStore();
    expect(store.data.unidades).toEqual([]);
    expect(store.data.usuariosPendientes).toEqual([]);
    expect(store.data.incidencias).toEqual([]);
    expect(store.data.tareasDiarias).toEqual([]);
    expect(store.data.galeriaVoceros.periodo).toMatch(/^\d{4}-\d{2}$/);
    expect(store.data.galeriaVoceros.fotos_usadas_mes).toBe(0);
    expect(store.data.galeriaVoceros.limite_mensual).toBe(30);
    expect(store.data.galeriaVoceros.fotos).toEqual([]);
    expect(store.data.bitacora).toEqual([]);
    expect(store.isLoading).toBe(false);
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBeNull();
    expect(store.lastUpdatedAt).toBeNull();

    store.data.unidades = [buildUnidad()];
    store.data.usuariosPendientes = [buildUsuario()];
    store.data.incidencias = [buildIncidencia()];
    store.data.tareasDiarias = [buildTarea()];
    store.data.galeriaVoceros.fotos = [buildFoto()];
    store.data.bitacora = [buildActa()];
    store.isLoading = true;
    store.isStale = true;
    store.errorMessage = 'err';
    store.lastUpdatedAt = 12345;

    store.resetState();
    expect(store.data.unidades).toEqual([]);
    expect(store.data.usuariosPendientes).toEqual([]);
    expect(store.data.incidencias).toEqual([]);
    expect(store.data.tareasDiarias).toEqual([]);
    expect(store.data.galeriaVoceros.periodo).toMatch(/^\d{4}-\d{2}$/);
    expect(store.data.galeriaVoceros.fotos).toEqual([]);
    expect(store.data.bitacora).toEqual([]);
    expect(store.isLoading).toBe(false);
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBeNull();
    expect(store.lastUpdatedAt).toBeNull();
  });

  it('verifica isLoading, endpoints, isStale y matriz de caché en fetchUnidades y fetchAdminData', async () => {
    const store = useOperationsStore();
    const getSpy = vi.spyOn(apiClient, 'get');

    store.isStale = true;
    getSpy.mockImplementationOnce(resolveCheckingLoading(store, [buildUnidad()]));
    await store.fetchUnidades();
    expect(getSpy).toHaveBeenLastCalledWith('/api/estructura/unidades');
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    getSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red unidades')));
    const cachedUnidades = await store.fetchUnidades();
    expect(cachedUnidades).toHaveLength(1);
    expect(store.isStale).toBe(true);
    expect(store.errorMessage).toBe('No se pudieron cargar las unidades del condominio.');
    expect(store.isLoading).toBe(false);

    getSpy.mockClear();
    store.isStale = true;
    getSpy
      .mockImplementationOnce(resolveCheckingLoading(store, [buildUnidad({ id: 2 })]))
      .mockImplementationOnce(resolveCheckingLoading(store, [buildUsuario({ id: 5 })]));
    await store.fetchAdminData();
    expect(getSpy).toHaveBeenCalledWith('/api/estructura/unidades');
    expect(getSpy).toHaveBeenCalledWith('/api/usuarios/pendientes');
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    store.resetState();
    getSpy
      .mockImplementationOnce(rejectCheckingLoading(store, new Error('Red admin')))
      .mockResolvedValueOnce([]);
    await store.fetchAdminData();
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBe(
      'No se pudo sincronizar el listado administrativo. Mostrando datos en caché.',
    );
    expect(store.isLoading).toBe(false);

    store.resetState();
    store.data.unidades = [buildUnidad()];
    getSpy.mockRejectedValueOnce(new Error('Red admin')).mockResolvedValueOnce([]);
    await store.fetchAdminData();
    expect(store.isStale).toBe(true);

    store.resetState();
    store.data.usuariosPendientes = [buildUsuario()];
    getSpy.mockRejectedValueOnce(new Error('Red admin')).mockResolvedValueOnce([]);
    await store.fetchAdminData();
    expect(store.isStale).toBe(true);
  });

  it('verifica endpoints, idempotencyKey, comparador de adhesiones y errores en estructura, junta e incidencias', async () => {
    const store = useOperationsStore();
    const getSpy = vi.spyOn(apiClient, 'get');
    const postSpy = vi.spyOn(apiClient, 'post');
    const putSpy = vi.spyOn(apiClient, 'put');

    store.data.unidades = [buildUnidad({ id: 1 })];
    store.isStale = true;
    const payloadEst = {
      nombre: 'Torre Norte',
      tipo: 'TORRE' as const,
      identificadores: ['N-1', 'N-2'],
    };
    const estructuraRes = {
      estructura_id: 3,
      nombre: 'Torre Norte',
      tipo: 'TORRE',
      unidades_creadas: 2,
      unidades: [buildUnidad({ id: 11 }), buildUnidad({ id: 12 })],
    };
    postSpy.mockImplementationOnce(resolveCheckingLoading(store, estructuraRes));
    await store.generarEstructura(payloadEst, 'idemp-est-1');
    expect(postSpy).toHaveBeenLastCalledWith('/api/estructura/generar', payloadEst, {
      idempotencyKey: 'idemp-est-1',
    });
    expect(store.data.unidades.map((u) => u.id)).toEqual([1, 11, 12]);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    const errEst = new Error('Red est');
    vi.mocked(storeErrors.resolveStoreError).mockClear();
    postSpy.mockImplementationOnce(rejectCheckingLoading(store, errEst));
    await expect(store.generarEstructura(payloadEst, 'idemp-est-err')).rejects.toThrow('Red est');
    expect(store.errorMessage).toBe('No se pudo generar la estructura física.');
    expect(store.isLoading).toBe(false);
    expect(storeErrors.resolveStoreError).toHaveBeenLastCalledWith(
      errEst,
      'No se pudo generar la estructura física.',
      {
        isGetOperation: false,
        hasCachedData: false,
      },
    );

    store.data.usuariosPendientes = [buildUsuario({ id: 7 }), buildUsuario({ id: 8 })];
    store.isStale = true;
    const payloadAsig = {
      unidad_id: 11,
      tipo_ocupante: 'PROPIETARIO' as const,
      rol: 'PROPIETARIO' as const,
    };
    const userAct = buildUsuario({ id: 7, es_activo: true, rol: 'PROPIETARIO' });
    putSpy.mockImplementationOnce(resolveCheckingLoading(store, userAct));
    await store.asignarUsuarioFantasma(7, payloadAsig, 'idemp-fant-1');
    expect(putSpy).toHaveBeenLastCalledWith('/api/usuarios/7/asignar', payloadAsig, {
      idempotencyKey: 'idemp-fant-1',
    });
    expect(store.data.usuariosPendientes.map((u) => u.id)).toEqual([8]);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    putSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red usr')));
    await expect(store.asignarUsuarioFantasma(7, payloadAsig, 'idemp-fant-err')).rejects.toThrow(
      'Red usr',
    );
    expect(store.errorMessage).toBe('No se pudo activar al usuario fantasma.');
    expect(store.isLoading).toBe(false);

    store.isStale = true;
    const payloadJunta = { usuario_id: 7, cargo: 'TESORERO' as const };
    const userTes = buildUsuario({ id: 7, es_activo: true, rol: 'TESORERO' });
    putSpy.mockImplementationOnce(resolveCheckingLoading(store, userTes));
    await store.asignarCargoJunta(payloadJunta, 'idemp-junta-1');
    expect(putSpy).toHaveBeenLastCalledWith('/api/junta/cargos', payloadJunta, {
      idempotencyKey: 'idemp-junta-1',
    });
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    putSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red junta')));
    await expect(store.asignarCargoJunta(payloadJunta, 'idemp-junta-err')).rejects.toThrow(
      'Red junta',
    );
    expect(store.errorMessage).toBe('No se pudo asignar el cargo en la Junta de Condominio.');
    expect(store.isLoading).toBe(false);

    store.isStale = true;
    getSpy.mockImplementationOnce(resolveCheckingLoading(store, [buildIncidencia({ id: 1 })]));
    await store.fetchIncidencias();
    expect(getSpy).toHaveBeenLastCalledWith('/api/incidencias/abiertas');
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    store.data.incidencias = [];
    getSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err inc')));
    await store.fetchIncidencias();
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBe(
      'No se pudo actualizar el embudo de incidencias. Mostrando caché local.',
    );

    store.data.incidencias = [buildIncidencia({ id: 1 })];
    getSpy.mockRejectedValueOnce(new Error('Err inc 2'));
    await store.fetchIncidencias();
    expect(store.isStale).toBe(true);
    expect(store.errorMessage).toBe(
      'No se pudo actualizar el embudo de incidencias. Mostrando caché local.',
    );

    store.isStale = true;
    const payloadInc = { area: 'Portón', descripcion: 'Control no responde' };
    postSpy.mockImplementationOnce(resolveCheckingLoading(store, buildIncidencia({ id: 2 })));
    await store.crearIncidencia(payloadInc, 'idemp-inc-1');
    expect(postSpy).toHaveBeenLastCalledWith('/api/incidencias/crear', payloadInc, {
      idempotencyKey: 'idemp-inc-1',
    });
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red inc')));
    await expect(store.crearIncidencia(payloadInc, 'idemp-inc-err')).rejects.toThrow('Red inc');
    expect(store.errorMessage).toBe('No se pudo crear el reporte de incidencia.');

    store.data.incidencias = [
      buildIncidencia({ id: 1, adhesiones_count: 10 }),
      buildIncidencia({ id: 3, adhesiones_count: 4 }),
      buildIncidencia({ id: 2, adhesiones_count: 2 }),
    ];
    store.isStale = true;
    postSpy.mockImplementationOnce(
      resolveCheckingLoading(store, buildIncidencia({ id: 2, adhesiones_count: 6 })),
    );
    const adhOpts = { idempotencyKey: 'idemp-adh-1' };
    await store.adherirIncidencia(2, 'idemp-adh-1');
    expect(postSpy).toHaveBeenLastCalledWith('/api/incidencias/2/adherir', {}, adhOpts);
    expect(
      store.data.incidencias.map((inc) => ({ id: inc.id, count: inc.adhesiones_count })),
    ).toEqual([
      { id: 1, count: 10 },
      { id: 2, count: 6 },
      { id: 3, count: 4 },
    ]);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red adh')));
    await expect(store.adherirIncidencia(2, 'idemp-adh-err')).rejects.toThrow('Red adh');
    expect(store.errorMessage).toBe('No fue posible sumarse a la incidencia.');
  });

  it('verifica endpoints, query strings, map de tareas y errores en tareas diarias y plantillas', async () => {
    const store = useOperationsStore();
    const getSpy = vi.spyOn(apiClient, 'get');
    const postSpy = vi.spyOn(apiClient, 'post');
    const putSpy = vi.spyOn(apiClient, 'put');

    store.isStale = true;
    getSpy.mockImplementationOnce(resolveCheckingLoading(store, [buildTarea({ id: 100 })]));
    await store.fetchTareasDiarias();
    expect(getSpy).toHaveBeenLastCalledWith('/api/tareas/diarias');
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    store.data.tareasDiarias = [];
    getSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err tareas')));
    await store.fetchTareasDiarias();
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBe(
      'No se pudo actualizar el checklist del conserje. Mostrando lista en caché.',
    );

    store.data.tareasDiarias = [buildTarea({ id: 100 })];
    getSpy.mockRejectedValueOnce(new Error('Err tareas 2'));
    await store.fetchTareasDiarias();
    expect(store.isStale).toBe(true);
    expect(store.errorMessage).toBe(
      'No se pudo actualizar el checklist del conserje. Mostrando lista en caché.',
    );

    store.isStale = true;
    const payloadPt = { titulo: 'Revisar tanques', area: 'Azotea' };
    const plantillaRes = { id: 1, ...payloadPt, frecuencia: 'DIARIA', activa: true };
    postSpy.mockImplementationOnce(resolveCheckingLoading(store, plantillaRes));
    await store.crearPlantillaTarea(payloadPt, 'idemp-pt-1');
    expect(postSpy).toHaveBeenLastCalledWith('/api/tareas/plantillas', payloadPt, {
      idempotencyKey: 'idemp-pt-1',
    });
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red pt')));
    await expect(store.crearPlantillaTarea(payloadPt, 'idemp-pt-err')).rejects.toThrow('Red pt');
    expect(store.errorMessage).toBe('No se pudo crear la plantilla recurrente de mantenimiento.');

    store.isStale = true;
    const payloadTd = { titulo: 'Cambiar bombillo', area: 'PB' };
    postSpy.mockImplementationOnce(
      resolveCheckingLoading(store, buildTarea({ id: 200, ...payloadTd })),
    );
    await store.crearTareaDiaria(payloadTd, 'idemp-td-1');
    expect(postSpy).toHaveBeenLastCalledWith('/api/tareas/diarias', payloadTd, {
      idempotencyKey: 'idemp-td-1',
    });
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red td')));
    await expect(store.crearTareaDiaria(payloadTd, 'idemp-td-err')).rejects.toThrow('Red td');
    expect(store.errorMessage).toBe('No se pudo asignar la tarea puntual.');
    expect(store.isLoading).toBe(false);

    store.isStale = true;
    const genOpts1 = { idempotencyKey: 'idemp-gen-1' };
    postSpy.mockImplementationOnce(resolveCheckingLoading(store, { tareas_generadas: 3 }));
    await store.generarTareasDiarias('2026-10-30', 'idemp-gen-1');
    expect(postSpy).toHaveBeenLastCalledWith(
      '/api/tareas/generar-diarias?fecha=2026-10-30',
      {},
      genOpts1,
    );
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    const genOpts2 = { idempotencyKey: 'idemp-gen-2' };
    postSpy.mockResolvedValueOnce({ tareas_generadas: 1 });
    await store.generarTareasDiarias(undefined, 'idemp-gen-2');
    expect(postSpy).toHaveBeenLastCalledWith('/api/tareas/generar-diarias', {}, genOpts2);

    postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red gen')));
    await expect(store.generarTareasDiarias(undefined, 'idemp-gen-err')).rejects.toThrow('Red gen');
    expect(store.errorMessage).toBe('No se pudieron generar las tareas diarias.');
    expect(store.isLoading).toBe(false);

    store.data.tareasDiarias = [
      buildTarea({ id: 100, completada: false }),
      buildTarea({ id: 101, completada: false }),
    ];
    store.isStale = true;
    const tareaCompRes = buildTarea({
      id: 100,
      completada: true,
      url_evidencia: 'https://cdn.test/ev.jpg',
    });
    const evBody = { url_evidencia: 'https://cdn.test/ev.jpg' };
    const compOpts = { idempotencyKey: 'idemp-comp-1' };
    putSpy.mockImplementationOnce(resolveCheckingLoading(store, tareaCompRes));
    await store.completarTareaDiaria(100, 'https://cdn.test/ev.jpg', 'idemp-comp-1');
    expect(putSpy).toHaveBeenLastCalledWith('/api/tareas/100/completar', evBody, compOpts);
    expect(store.data.tareasDiarias.map((t) => t.completada)).toEqual([true, false]);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    putSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red comp')));
    await expect(store.completarTareaDiaria(100, null, 'idemp-comp-err')).rejects.toThrow(
      'Red comp',
    );
    expect(store.errorMessage).toBe('No se pudo marcar la tarea como completada.');
  });

  it('verifica galería de voceros, bitácora, actualización de alícuotas y preservación 4xx', async () => {
    const store = useOperationsStore();
    const getSpy = vi.spyOn(apiClient, 'get');
    const postSpy = vi.spyOn(apiClient, 'post');
    const putSpy = vi.spyOn(apiClient, 'put');

    store.isStale = true;
    const galeriaRes = {
      periodo: '2026-10',
      fotos_usadas_mes: 1,
      limite_mensual: 30,
      fotos: [buildFoto()],
    };
    getSpy.mockImplementationOnce(resolveCheckingLoading(store, galeriaRes));
    await store.fetchGaleriaVoceros('2026-10');
    expect(getSpy).toHaveBeenLastCalledWith('/api/voceros/galeria?periodo=2026-10');
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    getSpy.mockResolvedValueOnce({
      periodo: '2026-10',
      fotos_usadas_mes: 0,
      limite_mensual: 30,
      fotos: [],
    });
    await store.fetchGaleriaVoceros();
    expect(getSpy).toHaveBeenLastCalledWith('/api/voceros/galeria');

    store.data.galeriaVoceros.fotos = [];
    getSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err gal')));
    await store.fetchGaleriaVoceros();
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBe(
      'No se pudo sincronizar la galería de voceros. Mostrando fotos en caché.',
    );
    expect(store.isLoading).toBe(false);

    store.data.galeriaVoceros.fotos = [buildFoto()];
    getSpy.mockRejectedValueOnce(new Error('Err gal 2'));
    await store.fetchGaleriaVoceros();
    expect(store.isStale).toBe(true);

    store.isStale = true;
    const payloadFoto = {
      periodo: '2026-10',
      area: 'Azotea',
      comentario: 'Ok',
      url_foto: 'https://cdn.test/1.avif',
    };
    postSpy.mockImplementationOnce(resolveCheckingLoading(store, buildFoto({ id: 30 })));
    await store.subirFotoVocero(payloadFoto, 'idemp-foto-1');
    expect(postSpy).toHaveBeenLastCalledWith('/api/voceros/fotos', payloadFoto, {
      idempotencyKey: 'idemp-foto-1',
    });
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red foto')));
    await expect(store.subirFotoVocero(payloadFoto, 'idemp-foto-err')).rejects.toThrow('Red foto');
    expect(store.errorMessage).toBe('No se pudo subir la fotografía de inspección.');

    store.isStale = true;
    getSpy.mockImplementationOnce(resolveCheckingLoading(store, [buildActa({ id: 1 })]));
    await store.fetchBitacora();
    expect(getSpy).toHaveBeenLastCalledWith('/api/bitacora/historial');
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    store.data.bitacora = [];
    getSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err bit')));
    await store.fetchBitacora();
    expect(store.isStale).toBe(false);
    expect(store.errorMessage).toBe(
      'No se pudo cargar el historial de la bitácora. Mostrando actas en caché.',
    );
    expect(store.isLoading).toBe(false);

    store.data.bitacora = [buildActa({ id: 1 })];
    getSpy.mockRejectedValueOnce(new Error('Err bit 2'));
    await store.fetchBitacora();
    expect(store.isStale).toBe(true);

    store.isStale = true;
    const payloadActa = {
      fecha: '2026-10-30',
      hora: '20:00',
      ubicacion: 'Conserjería',
      contenido: 'Entrega',
    };
    postSpy.mockImplementationOnce(resolveCheckingLoading(store, buildActa({ id: 2 })));
    await store.crearActaBitacora(payloadActa, 'idemp-acta-1');
    expect(postSpy).toHaveBeenLastCalledWith('/api/bitacora/acta', payloadActa, {
      idempotencyKey: 'idemp-acta-1',
    });
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red acta')));
    await expect(store.crearActaBitacora(payloadActa, 'idemp-acta-err')).rejects.toThrow(
      'Red acta',
    );
    expect(store.errorMessage).toBe('No se pudo registrar el acta en la bitácora.');
    expect(store.isLoading).toBe(false);

    const u1 = buildUnidad({ id: 1, identificador: 'Apto 1-A', alicuota: '10.0000' });
    const u2 = buildUnidad({ id: 2, identificador: 'Apto 1-B', alicuota: '15.0000' });
    const u1Upd = buildUnidad({
      id: 1,
      identificador: 'Apto 1-A',
      alicuota: '25.0000',
      cuota_fija_usd: '30.00',
    });
    store.data.unidades = [u1, u2];
    store.isStale = true;
    const payloadAli = { alicuota: '25.0000', cuota_fija_usd: '30.00' };
    const aliOpts = { idempotencyKey: 'idemp-ali-1' };
    putSpy.mockImplementationOnce(resolveCheckingLoading(store, u1Upd));
    await store.actualizarAlicuotaUnidad(1, payloadAli, 'idemp-ali-1');
    expect(putSpy).toHaveBeenLastCalledWith(
      '/api/estructura/unidades/1/alicuota',
      payloadAli,
      aliOpts,
    );
    expect(store.data.unidades).toEqual([u1Upd, u2]);
    expect(store.data.galeriaVoceros.limite_mensual).toBe(30);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    putSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red ali')));
    await expect(store.actualizarAlicuotaUnidad(1, payloadAli, 'idemp-ali-err')).rejects.toThrow(
      'Red ali',
    );
    expect(store.errorMessage).toBe('No se pudo actualizar la alícuota o cuota fija de la unidad.');
    expect(store.isLoading).toBe(false);

    getSpy.mockRejectedValueOnce(new ApiError(404, 'No encontrado'));
    const res404 = await store.fetchUnidades();
    expect(res404).toEqual([u1Upd, u2]);
    expect(store.isStale).toBe(false);
  });

  it('gestiona usuarios activos, reset temporal y CRUD completo de estacionamientos y maleteros', async () => {
    const store = useOperationsStore();
    const getSpy = vi.spyOn(apiClient, 'get');
    const postSpy = vi.spyOn(apiClient, 'post');
    const putSpy = vi.spyOn(apiClient, 'put');
    const delSpy = vi.spyOn(apiClient, 'delete');

    store.resetState();
    expect(store.data.puestosEstacionamiento).toEqual([]);
    expect(store.data.maleteros).toEqual([]);

    const activeUser = buildUsuario({
      id: 109,
      es_activo: true,
      rol: 'INQUILINO',
      debe_cambiar_password: false,
    });
    const otherUser = buildUsuario({
      id: 110,
      es_activo: true,
      rol: 'PROPIETARIO',
      debe_cambiar_password: false,
    });

    getSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err activos vacio')));
    await expect(store.fetchUsuariosActivos()).resolves.toEqual([]);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);
    expect(store.errorMessage).toBe('No se pudieron cargar los usuarios activos.');

    store.isStale = true;
    getSpy.mockImplementationOnce(resolveCheckingLoading(store, [activeUser, otherUser]));
    await expect(store.fetchUsuariosActivos()).resolves.toEqual([activeUser, otherUser]);
    expect(getSpy).toHaveBeenLastCalledWith('/api/usuarios/activos');
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    getSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err activos')));
    await expect(store.fetchUsuariosActivos()).resolves.toEqual([activeUser, otherUser]);
    expect(store.isStale).toBe(true);
    expect(store.isLoading).toBe(false);

    store.isStale = true;
    postSpy.mockImplementationOnce(
      resolveCheckingLoading(store, {
        usuario_id: 109,
        debe_cambiar_password: true,
        mensaje: 'Temporal asignada',
      }),
    );
    await store.resetPasswordTemporal(109, 'ClaveTemporal123!', 'idemp-tmp-1');
    expect(postSpy).toHaveBeenLastCalledWith(
      '/api/usuarios/109/reset-password-temporal',
      { password_temporal: 'ClaveTemporal123!' },
      { idempotencyKey: 'idemp-tmp-1' },
    );
    expect(store.data.usuariosActivos[0]?.debe_cambiar_password).toBe(true);
    expect(store.data.usuariosActivos[1]?.debe_cambiar_password).toBe(false);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('403 VP')));
    await expect(store.resetPasswordTemporal(104, 'ClaveTemporal123!')).rejects.toThrow('403 VP');
    expect(store.errorMessage).toBe('No se pudo asignar la contraseña temporal al usuario.');
    expect(store.isLoading).toBe(false);

    const parking = {
      id: 1,
      condominio_id: 1,
      unidad_id: 1,
      identificador_unidad: 'A-101',
      codigo: 'E-1',
      ubicacion: 'Sótano 1',
      tipo: 'TECHADO',
      alicuota_adicional: '0.5000',
      tarifa_fija_usd: '10.00',
      activo: true,
    };
    const storage = {
      id: 2,
      condominio_id: 1,
      unidad_id: 1,
      identificador_unidad: 'A-101',
      codigo: 'M-1',
      ubicacion: 'Mezanina',
      alicuota_adicional: '0.2500',
      tarifa_fija_usd: '5.00',
      activo: true,
    };

    getSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err comp vacio')));
    const emptyComp = await store.fetchComplementos();
    expect(getSpy).toHaveBeenLastCalledWith('/api/estructura/complementos');
    expect(emptyComp).toEqual({ puestos_estacionamiento: [], maleteros: [] });
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);
    expect(store.errorMessage).toBe('No se pudieron cargar los estacionamientos y maleteros.');

    store.data.maleteros = [storage];
    getSpy.mockRejectedValueOnce(new Error('Err comp solo maletero'));
    await store.fetchComplementos();
    expect(store.isStale).toBe(true);

    store.data.maleteros = [];
    store.isStale = true;
    getSpy.mockImplementationOnce(
      resolveCheckingLoading(store, { puestos_estacionamiento: [parking], maleteros: [storage] }),
    );
    await store.fetchComplementos(1);
    expect(getSpy).toHaveBeenLastCalledWith('/api/estructura/complementos?unidad_id=1');
    expect(store.data.puestosEstacionamiento).toEqual([parking]);
    expect(store.data.maleteros).toEqual([storage]);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    store.data.maleteros = [];
    getSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err comp')));
    const fallbackComp = await store.fetchComplementos();
    expect(fallbackComp.puestos_estacionamiento).toHaveLength(1);
    expect(store.isStale).toBe(true);
    expect(store.isLoading).toBe(false);
    store.data.maleteros = [storage];

    store.isStale = true;
    postSpy.mockImplementationOnce(
      resolveCheckingLoading(store, { ...parking, id: 3, codigo: 'E-2' }),
    );
    await store.crearPuestoEstacionamiento(
      { codigo: 'E-2', ubicacion: 'Sótano 2' },
      'idemp-park-create',
    );
    expect(postSpy).toHaveBeenLastCalledWith(
      '/api/estructura/estacionamientos',
      { codigo: 'E-2', ubicacion: 'Sótano 2' },
      { idempotencyKey: 'idemp-park-create' },
    );
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    store.isStale = true;
    putSpy.mockImplementationOnce(
      resolveCheckingLoading(store, { ...parking, tarifa_fija_usd: '12.00' }),
    );
    await store.actualizarPuestoEstacionamiento(1, { tarifa_fija_usd: '12.00' }, 'idemp-park-upd');
    expect(putSpy).toHaveBeenLastCalledWith(
      '/api/estructura/estacionamientos/1',
      { tarifa_fija_usd: '12.00' },
      { idempotencyKey: 'idemp-park-upd' },
    );
    expect(store.data.puestosEstacionamiento.find((p) => p.id === 1)?.tarifa_fija_usd).toBe(
      '12.00',
    );
    expect(store.data.puestosEstacionamiento.find((p) => p.id === 3)?.tarifa_fija_usd).toBe(
      '10.00',
    );
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    store.isStale = true;
    delSpy.mockImplementationOnce(
      resolveCheckingLoading(store, { deleted: true, id: 1, mensaje: 'Ok' }),
    );
    await store.eliminarPuestoEstacionamiento(1);
    expect(delSpy).toHaveBeenLastCalledWith('/api/estructura/estacionamientos/1');
    expect(store.data.puestosEstacionamiento.map((p) => p.id)).toEqual([3]);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err park')));
    await expect(
      store.crearPuestoEstacionamiento({ codigo: 'E-X', ubicacion: 'X' }),
    ).rejects.toThrow();
    expect(store.errorMessage).toBe('No se pudo registrar el puesto de estacionamiento.');
    expect(store.isLoading).toBe(false);

    putSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err park upd')));
    await expect(
      store.actualizarPuestoEstacionamiento(3, { tarifa_fija_usd: '1.00' }),
    ).rejects.toThrow();
    expect(store.errorMessage).toBe('No se pudo actualizar el puesto de estacionamiento.');
    expect(store.isLoading).toBe(false);

    delSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err park del')));
    await expect(store.eliminarPuestoEstacionamiento(3)).rejects.toThrow();
    expect(store.errorMessage).toBe('No se pudo eliminar el puesto de estacionamiento.');
    expect(store.isLoading).toBe(false);

    store.isStale = true;
    postSpy.mockImplementationOnce(
      resolveCheckingLoading(store, { ...storage, id: 4, codigo: 'M-2' }),
    );
    await store.crearMaletero({ codigo: 'M-2', ubicacion: 'PB' }, 'idemp-stor-create');
    expect(postSpy).toHaveBeenLastCalledWith(
      '/api/estructura/maleteros',
      { codigo: 'M-2', ubicacion: 'PB' },
      { idempotencyKey: 'idemp-stor-create' },
    );
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    store.isStale = true;
    putSpy.mockImplementationOnce(
      resolveCheckingLoading(store, { ...storage, tarifa_fija_usd: '7.50' }),
    );
    await store.actualizarMaletero(2, { tarifa_fija_usd: '7.50' }, 'idemp-stor-upd');
    expect(putSpy).toHaveBeenLastCalledWith(
      '/api/estructura/maleteros/2',
      { tarifa_fija_usd: '7.50' },
      { idempotencyKey: 'idemp-stor-upd' },
    );
    expect(store.data.maleteros.find((m) => m.id === 2)?.tarifa_fija_usd).toBe('7.50');
    expect(store.data.maleteros.find((m) => m.id === 4)?.tarifa_fija_usd).toBe('5.00');
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    store.isStale = true;
    delSpy.mockImplementationOnce(
      resolveCheckingLoading(store, { deleted: true, id: 2, mensaje: 'Ok' }),
    );
    await store.eliminarMaletero(2);
    expect(delSpy).toHaveBeenLastCalledWith('/api/estructura/maleteros/2');
    expect(store.data.maleteros.map((m) => m.id)).toEqual([4]);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err stor')));
    await expect(store.crearMaletero({ codigo: 'M-X', ubicacion: 'X' })).rejects.toThrow();
    expect(store.errorMessage).toBe('No se pudo registrar el maletero.');
    expect(store.isLoading).toBe(false);

    putSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err stor upd')));
    await expect(store.actualizarMaletero(4, { tarifa_fija_usd: '1.00' })).rejects.toThrow();
    expect(store.errorMessage).toBe('No se pudo actualizar el maletero.');
    expect(store.isLoading).toBe(false);

    delSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err stor del')));
    await expect(store.eliminarMaletero(4)).rejects.toThrow();
    expect(store.errorMessage).toBe('No se pudo eliminar el maletero.');
    expect(store.isLoading).toBe(false);
  });

  it('gestiona listado de estructuras y actualización de coordenadas GPS (Hito 28)', async () => {
    const store = useOperationsStore();
    const getSpy = vi.spyOn(apiClient, 'get');
    const putSpy = vi.spyOn(apiClient, 'put');

    getSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red est vacia')));
    await expect(store.fetchEstructuras()).resolves.toEqual([]);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);
    expect(store.errorMessage).toBe('No se pudo cargar el listado de estructuras.');

    const est = {
      id: 10,
      nombre: 'Torre Central',
      tipo: 'TORRE',
      latitud: '10.480600',
      longitud: '-66.903600',
      total_unidades: 6,
    };
    const est2 = {
      id: 11,
      nombre: 'Bloque Sur',
      tipo: 'BLOQUE',
      latitud: null,
      longitud: null,
      total_unidades: 2,
    };
    store.isStale = true;
    getSpy.mockImplementationOnce(resolveCheckingLoading(store, [est, est2]));
    const list = await store.fetchEstructuras();
    expect(getSpy).toHaveBeenCalledWith('/api/estructura/estructuras');
    expect(list).toEqual([est, est2]);
    expect(store.data.estructuras).toEqual([est, est2]);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    getSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Red est')));
    const fallback = await store.fetchEstructuras();
    expect(fallback).toEqual([est, est2]);
    expect(store.isStale).toBe(true);
    expect(store.isLoading).toBe(false);

    const updated = { ...est, latitud: '10.500000', longitud: '-66.910000' };
    store.isStale = true;
    putSpy.mockImplementationOnce(resolveCheckingLoading(store, updated));
    const saved = await store.actualizarCoordenadasEstructura(
      10,
      { latitud: '10.500000', longitud: '-66.910000' },
      'idemp-coords-1',
    );
    expect(putSpy).toHaveBeenCalledWith(
      '/api/estructura/10/coordenadas',
      { latitud: '10.500000', longitud: '-66.910000' },
      { idempotencyKey: 'idemp-coords-1' },
    );
    expect(saved.latitud).toBe('10.500000');
    expect(store.data.estructuras[0]?.latitud).toBe('10.500000');
    expect(store.data.estructuras[1]?.id).toBe(11);
    expect(store.data.estructuras[1]?.latitud).toBeNull();
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    putSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err coords')));
    await expect(
      store.actualizarCoordenadasEstructura(10, { latitud: null, longitud: null }),
    ).rejects.toThrow();
    expect(store.errorMessage).toBe('No se pudieron actualizar las coordenadas de la estructura.');
    expect(store.isLoading).toBe(false);
  });

  it('crea usuarios directos, descarga plantillas CSV e importa usuarios y unidades CSV (Hito 29)', async () => {
    const store = useOperationsStore();
    const postSpy = vi.spyOn(apiClient, 'post');
    const getSpy = vi.spyOn(apiClient, 'get');
    const originalFetch = globalThis.fetch;
    const createObjectUrlSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock-csv');
    const revokeObjectUrlSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined);
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => undefined);

    try {
      const createdUser = {
        id: 210,
        nombre: 'Elena Directa',
        cedula: 'V-22334455',
        correo: 'elena@condominio.test',
        telefono: '+584141112233',
        es_activo: true,
        rol: 'PROPIETARIO' as const,
        debe_cambiar_password: true,
        unidad_activa_id: 10,
        password_temporal_generada: 'ClaveTemp#2026',
      };
      store.isStale = true;
      postSpy.mockImplementationOnce(resolveCheckingLoading(store, createdUser));
      const userRes = await store.crearUsuarioDirecto(
        {
          nombre: 'Elena Directa',
          cedula: 'V-22334455',
          correo: 'elena@condominio.test',
          telefono: '+584141112233',
          rol: 'PROPIETARIO',
          unidad_id: 10,
          tipo_ocupante: 'PROPIETARIO',
          puede_votar_asamblea: true,
        },
        'idemp-user-direct',
      );
      expect(postSpy).toHaveBeenLastCalledWith(
        '/api/usuarios',
        expect.objectContaining({ cedula: 'V-22334455', rol: 'PROPIETARIO' }),
        { idempotencyKey: 'idemp-user-direct' },
      );
      expect(userRes.password_temporal_generada).toBe('ClaveTemp#2026');
      expect(store.data.usuariosActivos.some((u) => u.id === 210)).toBe(true);
      expect(store.isStale).toBe(false);
      expect(store.isLoading).toBe(false);

      postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err direct')));
      await expect(
        store.crearUsuarioDirecto({
          nombre: 'Fail',
          cedula: 'V-1',
          correo: 'fail@test.com',
          telefono: '+584140000000',
          rol: 'CONSERJE',
        }),
      ).rejects.toThrow();
      expect(store.errorMessage).toBe('No se pudo crear el usuario directamente.');
      expect(store.isLoading).toBe(false);

      const fetchMock = vi
        .fn()
        .mockResolvedValueOnce({
          ok: true,
          status: 200,
          text: async () => 'nombre,cedula,correo,telefono,rol\nAna,V-1,a@b.com,+58414,CONSERJE\n',
        })
        .mockResolvedValueOnce({
          ok: false,
          status: 403,
          text: async () => '',
        })
        .mockRejectedValueOnce(new Error('Red tpl usr'))
        .mockResolvedValueOnce({
          ok: true,
          status: 200,
          text: async () => 'estructura_nombre,estructura_tipo,identificador,alicuota\n',
        })
        .mockResolvedValueOnce({
          ok: false,
          status: 500,
          text: async () => '',
        })
        .mockRejectedValueOnce(new Error('Red tpl un'));
      globalThis.fetch = fetchMock as unknown as typeof fetch;

      const userTpl = await store.descargarPlantillaUsuariosCsv();
      expect(fetchMock).toHaveBeenNthCalledWith(1, '/api/usuarios/plantilla-csv', {
        method: 'GET',
        credentials: 'include',
        headers: { Accept: 'text/csv' },
      });
      expect(userTpl).toContain('nombre,cedula');
      expect(clickSpy).toHaveBeenCalledTimes(1);
      expect(createObjectUrlSpy).toHaveBeenCalledTimes(1);
      expect(revokeObjectUrlSpy).toHaveBeenCalledTimes(1);

      await expect(store.descargarPlantillaUsuariosCsv()).rejects.toThrow(
        'No se pudo descargar la plantilla CSV (403).',
      );
      await expect(store.descargarPlantillaUsuariosCsv()).rejects.toThrow('Red tpl usr');
      expect(store.errorMessage).toBe('No se pudo descargar la plantilla CSV de usuarios.');

      const unitTpl = await store.descargarPlantillaUnidadesCsv();
      expect(fetchMock).toHaveBeenNthCalledWith(4, '/api/estructura/unidades/plantilla-csv', {
        method: 'GET',
        credentials: 'include',
        headers: { Accept: 'text/csv' },
      });
      expect(unitTpl).toContain('estructura_nombre');

      await expect(store.descargarPlantillaUnidadesCsv()).rejects.toThrow(
        'No se pudo descargar la plantilla CSV (500).',
      );
      await expect(store.descargarPlantillaUnidadesCsv()).rejects.toThrow('Red tpl un');
      expect(store.errorMessage).toBe('No se pudo descargar la plantilla CSV de unidades.');

      const csvUsersFile = new File(['nombre,cedula\nAna,V-1\n'], 'usuarios.csv', {
        type: 'text/csv',
      });
      store.isStale = true;
      postSpy.mockImplementationOnce(
        resolveCheckingLoading(store, {
          total_filas: 1,
          creados: 1,
          errores: 0,
          resultados: [
            {
              fila: 2,
              identificador: 'V-1',
              estado: 'CREADO',
              detalle: 'Usuario creado.',
              usuario_id: 211,
              password_temporal_generada: 'Tmp#99887766',
            },
          ],
        }),
      );
      getSpy.mockClear();
      getSpy.mockResolvedValueOnce([createdUser]);
      const importUsersRes = await store.importarUsuariosCsv(csvUsersFile, 'idemp-csv-u');
      expect(importUsersRes.creados).toBe(1);
      expect(postSpy).toHaveBeenLastCalledWith('/api/usuarios/importar-csv', expect.any(FormData), {
        idempotencyKey: 'idemp-csv-u',
      });
      const sentUsersForm = postSpy.mock.calls.at(-1)?.[1] as FormData;
      expect(sentUsersForm.get('archivo')).toBe(csvUsersFile);
      expect(getSpy).toHaveBeenCalledWith('/api/usuarios/activos');
      expect(store.isStale).toBe(false);
      expect(store.isLoading).toBe(false);

      getSpy.mockClear();
      postSpy.mockResolvedValueOnce({
        total_filas: 1,
        creados: 0,
        errores: 1,
        resultados: [
          {
            fila: 2,
            identificador: 'V-1',
            estado: 'ERROR',
            detalle: 'Duplicado',
            usuario_id: null,
            password_temporal_generada: null,
          },
        ],
      });
      const importUsersZero = await store.importarUsuariosCsv(csvUsersFile);
      expect(importUsersZero.errores).toBe(1);
      expect(getSpy).not.toHaveBeenCalled();

      postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err csv users')));
      await expect(store.importarUsuariosCsv(csvUsersFile)).rejects.toThrow();
      expect(store.errorMessage).toBe('No se pudo importar el archivo CSV de usuarios.');
      expect(store.isLoading).toBe(false);

      const csvUnitsFile = new File(['estructura_nombre,estructura_tipo\n'], 'unidades.csv', {
        type: 'text/csv',
      });
      store.isStale = true;
      postSpy.mockImplementationOnce(
        resolveCheckingLoading(store, {
          total_filas: 1,
          creados: 1,
          actualizados: 0,
          omitidos: 0,
          errores: 0,
          estacionamientos_creados: 2,
          maleteros_creados: 0,
          resultados: [
            { fila: 2, identificador: 'A-101', estado: 'CREADO', detalle: 'Unidad creada.' },
          ],
        }),
      );
      getSpy.mockClear();
      getSpy
        .mockResolvedValueOnce([])
        .mockResolvedValueOnce([])
        .mockResolvedValueOnce({ puestos_estacionamiento: [], maleteros: [] });
      const importUnitsRes = await store.importarUnidadesCsv(csvUnitsFile, true, 'idemp-csv-un');
      expect(importUnitsRes.estacionamientos_creados).toBe(2);
      expect(postSpy).toHaveBeenLastCalledWith(
        '/api/estructura/unidades/importar-csv?actualizar_existentes=true',
        expect.any(FormData),
        { idempotencyKey: 'idemp-csv-un' },
      );
      const sentUnitsForm = postSpy.mock.calls.at(-1)?.[1] as FormData;
      expect(sentUnitsForm.get('archivo')).toBe(csvUnitsFile);
      expect(getSpy).toHaveBeenCalledWith('/api/estructura/estructuras');
      expect(getSpy).toHaveBeenCalledWith('/api/estructura/unidades');
      expect(getSpy).toHaveBeenCalledWith('/api/estructura/complementos');
      expect(store.isStale).toBe(false);
      expect(store.isLoading).toBe(false);

      // Actualizados > 0 + solo maleteros_creados > 0
      getSpy.mockClear();
      postSpy.mockResolvedValueOnce({
        total_filas: 1,
        creados: 0,
        actualizados: 1,
        omitidos: 0,
        errores: 0,
        estacionamientos_creados: 0,
        maleteros_creados: 1,
        resultados: [
          { fila: 2, identificador: 'A-101', estado: 'ACTUALIZADO', detalle: 'Actualizada.' },
        ],
      });
      getSpy
        .mockResolvedValueOnce([])
        .mockResolvedValueOnce([])
        .mockResolvedValueOnce({ puestos_estacionamiento: [], maleteros: [] });
      await store.importarUnidadesCsv(csvUnitsFile, true);
      expect(getSpy).toHaveBeenCalledWith('/api/estructura/complementos');

      // Creados > 0 sin complementos -> no llama fetchComplementos
      getSpy.mockClear();
      postSpy.mockResolvedValueOnce({
        total_filas: 1,
        creados: 1,
        actualizados: 0,
        omitidos: 0,
        errores: 0,
        estacionamientos_creados: 0,
        maleteros_creados: 0,
        resultados: [{ fila: 2, identificador: 'A-102', estado: 'CREADO', detalle: 'Creada.' }],
      });
      getSpy.mockResolvedValueOnce([]).mockResolvedValueOnce([]);
      await store.importarUnidadesCsv(csvUnitsFile, false);
      expect(getSpy).toHaveBeenCalledWith('/api/estructura/estructuras');
      expect(getSpy).toHaveBeenCalledWith('/api/estructura/unidades');
      expect(getSpy).not.toHaveBeenCalledWith('/api/estructura/complementos');

      // Omitido -> no refresca nada
      getSpy.mockClear();
      postSpy.mockResolvedValueOnce({
        total_filas: 1,
        creados: 0,
        actualizados: 0,
        omitidos: 1,
        errores: 0,
        estacionamientos_creados: 0,
        maleteros_creados: 0,
        resultados: [{ fila: 2, identificador: 'A-101', estado: 'OMITIDO', detalle: 'Ya existe.' }],
      });
      const importUnitsSkip = await store.importarUnidadesCsv(csvUnitsFile);
      expect(importUnitsSkip.omitidos).toBe(1);
      expect(getSpy).not.toHaveBeenCalled();
      expect(postSpy).toHaveBeenLastCalledWith(
        '/api/estructura/unidades/importar-csv?actualizar_existentes=false',
        expect.any(FormData),
        expect.objectContaining({ idempotencyKey: expect.any(String) }),
      );

      postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err csv units')));
      await expect(store.importarUnidadesCsv(csvUnitsFile, false)).rejects.toThrow();
      expect(store.errorMessage).toBe('No se pudo importar el archivo CSV de unidades.');
      expect(store.isLoading).toBe(false);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  it('resetUsuario2fa envía step-up opcional, actualiza totp_enabled local y maneja fallos (Hito 30)', async () => {
    const store = useOperationsStore();
    const postSpy = vi.spyOn(apiClient, 'post');
    store.data.usuariosActivos = [
      buildUsuario({ id: 51, es_activo: true, rol: 'PROPIETARIO', totp_enabled: true }),
      buildUsuario({ id: 52, es_activo: true, rol: 'TESORERO', totp_enabled: true }),
    ];
    store.isStale = true;

    postSpy.mockImplementationOnce(
      resolveCheckingLoading(store, { mensaje: '2FA restablecido correctamente.' }),
    );
    const res1 = await store.resetUsuario2fa(51, 'AdminPwd123!', ' 123456 ', 'idemp-r2fa-1');
    expect(res1.mensaje).toBe('2FA restablecido correctamente.');
    expect(postSpy).toHaveBeenLastCalledWith(
      '/api/usuarios/51/reset-2fa',
      { password_actual: 'AdminPwd123!', totp_code: '123456' },
      { idempotencyKey: 'idemp-r2fa-1' },
    );
    expect(store.data.usuariosActivos[0]?.totp_enabled).toBe(false);
    expect(store.data.usuariosActivos[1]?.totp_enabled).toBe(true);
    expect(store.isStale).toBe(false);
    expect(store.isLoading).toBe(false);

    // Sin totp_code
    postSpy.mockResolvedValueOnce({ mensaje: 'OK sin totp' });
    await store.resetUsuario2fa(52, 'AdminPwd123!');
    expect(postSpy).toHaveBeenLastCalledWith(
      '/api/usuarios/52/reset-2fa',
      { password_actual: 'AdminPwd123!' },
      expect.objectContaining({ idempotencyKey: expect.any(String) }),
    );
    expect(store.data.usuariosActivos[1]?.totp_enabled).toBe(false);

    postSpy.mockImplementationOnce(rejectCheckingLoading(store, new Error('Err 2fa')));
    await expect(store.resetUsuario2fa(51, 'AdminPwd123!')).rejects.toThrow('Err 2fa');
    expect(store.errorMessage).toBe('No se pudo restablecer la autenticación 2FA del usuario.');
    expect(store.isLoading).toBe(false);
  });
});
