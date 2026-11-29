import { defineStore } from 'pinia';
import { computed, ref } from 'vue';
import { apiClient, ApiError } from '../services/apiClient';
import { triggerCsvDownload } from '../utils/csvExport';
import { generateIdempotencyKey } from '../utils/security';
import { registerSessionResetter, type RolUsuario, type UsuarioPerfil } from './authStore';
import { resolveStoreError } from './storeErrors';

export type TipoEstructura = 'TORRE' | 'BLOQUE' | 'MANZANA' | 'CALLE';
export type TipoOcupante = 'PROPIETARIO' | 'INQUILINO';
export type EstadoIncidencia = 'ABIERTO' | 'EN_PROCESO' | 'CERRADO';
export type RolResidente = Exclude<RolUsuario, 'FANTASMA'>;
export type FrecuenciaTarea = 'DIARIA' | 'SEMANAL' | 'MENSUAL';
export type TipoPuestoEstacionamiento = 'TECHADO' | 'DESCUBIERTO' | 'MOTO' | 'VISITANTE';

export interface UsuarioDirectoCreateDTO {
  nombre: string;
  cedula: string;
  correo: string;
  telefono: string;
  rol: Exclude<RolResidente, 'ADMINISTRADOR'>;
  unidad_id?: number | null;
  tipo_ocupante?: TipoOcupante | null;
  puede_votar_asamblea?: boolean | null;
  password_temporal?: string | null;
}

export interface UsuarioDirectoCreateResponseDTO extends UsuarioPerfil {
  debe_cambiar_password: boolean;
  unidad_activa_id: number | null;
  password_temporal_generada: string;
}

export interface ResultadoFilaUsuarioCsvDTO {
  fila: number;
  identificador: string;
  estado: 'CREADO' | 'ERROR';
  detalle: string;
  usuario_id: number | null;
  password_temporal_generada: string | null;
}

export interface ImportacionUsuariosCsvResponseDTO {
  total_filas: number;
  creados: number;
  errores: number;
  resultados: ResultadoFilaUsuarioCsvDTO[];
}

export interface ResultadoFilaUnidadCsvDTO {
  fila: number;
  identificador: string;
  estado: 'CREADO' | 'ACTUALIZADO' | 'OMITIDO' | 'ERROR';
  detalle: string;
}

export interface ImportacionUnidadesCsvResponseDTO {
  total_filas: number;
  creados: number;
  actualizados: number;
  omitidos: number;
  errores: number;
  estacionamientos_creados: number;
  maleteros_creados: number;
  resultados: ResultadoFilaUnidadCsvDTO[];
}

export interface ComplementoFinancieroDTO {
  id: number;
  condominio_id: number;
  unidad_id: number | null;
  identificador_unidad?: string | null;
  codigo: string;
  ubicacion: string;
  tipo?: string | null;
  alicuota_adicional: string;
  tarifa_fija_usd: string | null;
  activo: boolean;
  created_at?: string;
}

export interface PuestoEstacionamientoCreateDTO {
  codigo: string;
  ubicacion: string;
  unidad_id?: number | null;
  tipo?: TipoPuestoEstacionamiento;
  alicuota_adicional?: string;
  tarifa_fija_usd?: string | null;
  activo?: boolean;
}

export interface PuestoEstacionamientoUpdateDTO {
  codigo?: string;
  ubicacion?: string;
  unidad_id?: number | null;
  tipo?: TipoPuestoEstacionamiento;
  alicuota_adicional?: string;
  tarifa_fija_usd?: string | null;
  activo?: boolean;
}

export interface MaleteroCreateDTO {
  codigo: string;
  ubicacion: string;
  unidad_id?: number | null;
  alicuota_adicional?: string;
  tarifa_fija_usd?: string | null;
  activo?: boolean;
}

export interface MaleteroUpdateDTO {
  codigo?: string;
  ubicacion?: string;
  unidad_id?: number | null;
  alicuota_adicional?: string;
  tarifa_fija_usd?: string | null;
  activo?: boolean;
}

export interface ComplementosEstructuraDTO {
  puestos_estacionamiento: ComplementoFinancieroDTO[];
  maleteros: ComplementoFinancieroDTO[];
}

export interface ComplementoEliminadoDTO {
  deleted: boolean;
  id: number;
  mensaje: string;
}

export interface TemporalPasswordResetDTO {
  usuario_id: number;
  debe_cambiar_password: boolean;
  mensaje: string;
}

export interface UnidadDTO {
  id: number;
  identificador: string;
  estructura_id: number;
  alicuota?: string;
  cuota_fija_usd?: string | null;
  credito_disponible_usd?: string;
}

export interface AlicuotaUpdateDTO {
  alicuota: string;
  cuota_fija_usd?: string | null;
}

export interface EstructuraGenerarRequestDTO {
  nombre: string;
  tipo: TipoEstructura;
  identificadores: string[];
  latitud?: string | null;
  longitud?: string | null;
}

export interface EstructuraGenerarResponseDTO {
  estructura_id: number;
  nombre: string;
  tipo: string;
  latitud?: string | null;
  longitud?: string | null;
  unidades_creadas: number;
  unidades: UnidadDTO[];
}

export interface EstructuraResumenDTO {
  id: number;
  nombre: string;
  tipo: string;
  latitud: string | null;
  longitud: string | null;
  total_unidades: number;
}

export interface EstructuraCoordenadasUpdateDTO {
  latitud: string | null;
  longitud: string | null;
}

export interface UsuarioAsignarRequestDTO {
  unidad_id: number;
  tipo_ocupante: TipoOcupante;
  rol: RolResidente;
  puede_votar_asamblea?: boolean | null;
}

export interface JuntaCargoRequestDTO {
  usuario_id: number;
  cargo: 'PRESIDENTE' | 'VICEPRESIDENTE' | 'TESORERO' | 'SECRETARIO' | 'VOCERO';
}

export interface IncidenciaDTO {
  id: number;
  usuario_creador_id: number;
  area: string;
  descripcion: string;
  url_foto: string | null;
  estado: EstadoIncidencia;
  adhesiones_count: number;
}

export interface IncidenciaCreateDTO {
  area: string;
  descripcion: string;
  url_foto?: string | null;
}

export interface PlantillaTareaCreateDTO {
  titulo: string;
  area: string;
  frecuencia?: FrecuenciaTarea;
}

export interface PlantillaTareaDTO {
  id: number;
  titulo: string;
  area: string;
  frecuencia: string;
  activa: boolean;
}

export interface TareaDiariaCreateDTO {
  titulo: string;
  area: string;
  fecha?: string | null;
  incidencia_id?: number | null;
}

export interface TareaDiariaDTO {
  id: number;
  plantilla_id: number | null;
  incidencia_id: number | null;
  titulo: string;
  area: string;
  fecha: string;
  completada: boolean;
  url_evidencia: string | null;
}

export interface FotoVoceroDTO {
  id: number;
  usuario_id: number;
  periodo: string;
  area: string;
  comentario: string;
  url_foto: string;
}

export interface FotoVoceroCreateDTO {
  periodo: string;
  area: string;
  comentario: string;
  url_foto: string;
}

export interface GaleriaVoceroDTO {
  periodo: string;
  fotos_usadas_mes: number;
  limite_mensual: number;
  fotos: FotoVoceroDTO[];
}

export interface BitacoraActaDTO {
  id: number;
  fecha: string;
  hora: string;
  ubicacion: string;
  contenido: string;
  autor_id: number;
}

export interface BitacoraActaCreateDTO {
  fecha: string;
  hora: string;
  ubicacion: string;
  contenido: string;
}

export interface OperationsStateData {
  estructuras: EstructuraResumenDTO[];
  unidades: UnidadDTO[];
  usuariosPendientes: UsuarioPerfil[];
  usuariosActivos: UsuarioPerfil[];
  puestosEstacionamiento: ComplementoFinancieroDTO[];
  maleteros: ComplementoFinancieroDTO[];
  incidencias: IncidenciaDTO[];
  tareasDiarias: TareaDiariaDTO[];
  galeriaVoceros: GaleriaVoceroDTO;
  bitacora: BitacoraActaDTO[];
}

function getCurrentPeriodIso(): string {
  return new Date().toISOString().slice(0, 7);
}

function createInitialOperationsData(): OperationsStateData {
  return {
    estructuras: [],
    unidades: [],
    usuariosPendientes: [],
    usuariosActivos: [],
    puestosEstacionamiento: [],
    maleteros: [],
    incidencias: [],
    tareasDiarias: [],
    galeriaVoceros: {
      periodo: getCurrentPeriodIso(),
      fotos_usadas_mes: 0,
      limite_mensual: 30,
      fotos: [],
    },
    bitacora: [],
  };
}

export const useOperationsStore = defineStore('operations', () => {
  const data = ref<OperationsStateData>(createInitialOperationsData());
  const isLoading = ref(false);
  const isStale = ref(false);
  const errorMessage = ref<string | null>(null);
  const lastUpdatedAt = ref<number | null>(null);

  const remainingPhotosThisMonth = computed(() =>
    Math.max(
      0,
      data.value.galeriaVoceros.limite_mensual - data.value.galeriaVoceros.fotos_usadas_mes,
    ),
  );
  const isPhotoQuotaExhausted = computed(() => remainingPhotosThisMonth.value === 0);

  function resetState(): void {
    data.value = createInitialOperationsData();
    isLoading.value = false;
    isStale.value = false;
    errorMessage.value = null;
    lastUpdatedAt.value = null;
  }

  registerSessionResetter(resetState);

  async function handleStoreError(
    error: unknown,
    fallbackMessage: string,
    isGetOperation = false,
    hasCachedData = false,
  ): Promise<void> {
    const res = await resolveStoreError(error, fallbackMessage, {
      isGetOperation,
      hasCachedData,
    });
    isStale.value = res.isStale;
    errorMessage.value = res.message;
  }

  async function fetchUnidades(): Promise<UnidadDTO[]> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const unidades = await apiClient.get<UnidadDTO[]>('/api/estructura/unidades');
      data.value = {
        ...data.value,
        unidades,
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return unidades;
    } catch (error) {
      await handleStoreError(
        error,
        'No se pudieron cargar las unidades del condominio.',
        true,
        data.value.unidades.length > 0,
      );
      return data.value.unidades;
    } finally {
      isLoading.value = false;
    }
  }

  async function fetchAdminData(): Promise<void> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const [unidades, pendientes] = await Promise.all([
        apiClient.get<UnidadDTO[]>('/api/estructura/unidades'),
        apiClient.get<UsuarioPerfil[]>('/api/usuarios/pendientes'),
      ]);
      data.value = {
        ...data.value,
        unidades,
        usuariosPendientes: pendientes,
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
    } catch (error) {
      await handleStoreError(
        error,
        'No se pudo sincronizar el listado administrativo. Mostrando datos en caché.',
        true,
        data.value.unidades.length > 0 || data.value.usuariosPendientes.length > 0,
      );
    } finally {
      isLoading.value = false;
    }
  }

  async function generarEstructura(
    payload: EstructuraGenerarRequestDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<EstructuraGenerarResponseDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const created = await apiClient.post<EstructuraGenerarResponseDTO>(
        '/api/estructura/generar',
        payload,
        { idempotencyKey },
      );
      data.value = {
        ...data.value,
        estructuras: [
          ...data.value.estructuras,
          {
            id: created.estructura_id,
            nombre: created.nombre,
            tipo: created.tipo,
            latitud: created.latitud ?? null,
            longitud: created.longitud ?? null,
            total_unidades: created.unidades_creadas,
          },
        ],
        unidades: [...data.value.unidades, ...created.unidades],
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return created;
    } catch (error) {
      await handleStoreError(error, 'No se pudo generar la estructura física.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function fetchEstructuras(): Promise<EstructuraResumenDTO[]> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const list = await apiClient.get<EstructuraResumenDTO[]>('/api/estructura/estructuras');
      data.value = {
        ...data.value,
        estructuras: list,
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return list;
    } catch (error) {
      await handleStoreError(
        error,
        'No se pudo cargar el listado de estructuras.',
        true,
        data.value.estructuras.length > 0 || isStale.value,
      );
      return data.value.estructuras;
    } finally {
      isLoading.value = false;
    }
  }

  async function actualizarCoordenadasEstructura(
    estructuraId: number,
    payload: EstructuraCoordenadasUpdateDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<EstructuraResumenDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const updated = await apiClient.put<EstructuraResumenDTO>(
        `/api/estructura/${estructuraId}/coordenadas`,
        payload,
        { idempotencyKey },
      );
      data.value = {
        ...data.value,
        estructuras: data.value.estructuras.map((item) =>
          item.id === estructuraId ? updated : item,
        ),
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return updated;
    } catch (error) {
      await handleStoreError(error, 'No se pudieron actualizar las coordenadas de la estructura.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function asignarUsuarioFantasma(
    usuarioId: number,
    payload: UsuarioAsignarRequestDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<UsuarioPerfil> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const activated = await apiClient.put<UsuarioPerfil>(
        `/api/usuarios/${usuarioId}/asignar`,
        payload,
        { idempotencyKey },
      );
      data.value = {
        ...data.value,
        usuariosPendientes: data.value.usuariosPendientes.filter((u) => u.id !== usuarioId),
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return activated;
    } catch (error) {
      await handleStoreError(error, 'No se pudo activar al usuario fantasma.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function asignarCargoJunta(
    payload: JuntaCargoRequestDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<UsuarioPerfil> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const updated = await apiClient.put<UsuarioPerfil>('/api/junta/cargos', payload, {
        idempotencyKey,
      });
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return updated;
    } catch (error) {
      await handleStoreError(error, 'No se pudo asignar el cargo en la Junta de Condominio.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function fetchIncidencias(): Promise<void> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const list = await apiClient.get<IncidenciaDTO[]>('/api/incidencias/abiertas');
      data.value = {
        ...data.value,
        incidencias: list,
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
    } catch (error) {
      await handleStoreError(
        error,
        'No se pudo actualizar el embudo de incidencias. Mostrando caché local.',
        true,
        data.value.incidencias.length > 0,
      );
    } finally {
      isLoading.value = false;
    }
  }

  async function crearIncidencia(
    payload: IncidenciaCreateDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<IncidenciaDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const created = await apiClient.post<IncidenciaDTO>('/api/incidencias/crear', payload, {
        idempotencyKey,
      });
      data.value = {
        ...data.value,
        incidencias: [created, ...data.value.incidencias],
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return created;
    } catch (error) {
      await handleStoreError(error, 'No se pudo crear el reporte de incidencia.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function adherirIncidencia(
    incidenciaId: number,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<IncidenciaDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const updated = await apiClient.post<IncidenciaDTO>(
        `/api/incidencias/${incidenciaId}/adherir`,
        {},
        { idempotencyKey },
      );
      data.value = {
        ...data.value,
        incidencias: data.value.incidencias
          .map((inc) => (inc.id === incidenciaId ? updated : inc))
          .sort((a, b) => b.adhesiones_count - a.adhesiones_count),
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return updated;
    } catch (error) {
      await handleStoreError(error, 'No fue posible sumarse a la incidencia.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function fetchTareasDiarias(): Promise<void> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const tareas = await apiClient.get<TareaDiariaDTO[]>('/api/tareas/diarias');
      data.value = {
        ...data.value,
        tareasDiarias: tareas,
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
    } catch (error) {
      await handleStoreError(
        error,
        'No se pudo actualizar el checklist del conserje. Mostrando lista en caché.',
        true,
        data.value.tareasDiarias.length > 0,
      );
    } finally {
      isLoading.value = false;
    }
  }

  async function crearPlantillaTarea(
    payload: PlantillaTareaCreateDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<PlantillaTareaDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const created = await apiClient.post<PlantillaTareaDTO>('/api/tareas/plantillas', payload, {
        idempotencyKey,
      });
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return created;
    } catch (error) {
      await handleStoreError(error, 'No se pudo crear la plantilla recurrente de mantenimiento.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function crearTareaDiaria(
    payload: TareaDiariaCreateDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<TareaDiariaDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const created = await apiClient.post<TareaDiariaDTO>('/api/tareas/diarias', payload, {
        idempotencyKey,
      });
      data.value = {
        ...data.value,
        tareasDiarias: [...data.value.tareasDiarias, created],
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return created;
    } catch (error) {
      await handleStoreError(error, 'No se pudo asignar la tarea puntual.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function generarTareasDiarias(
    fecha?: string,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<{ tareas_generadas: number }> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const generarSuffix = fecha ? `?fecha=${encodeURIComponent(fecha)}` : '';
      const result = await apiClient.post<{ tareas_generadas: number }>(
        `/api/tareas/generar-diarias${generarSuffix}`,
        {},
        { idempotencyKey },
      );
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return result;
    } catch (error) {
      await handleStoreError(error, 'No se pudieron generar las tareas diarias.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function completarTareaDiaria(
    tareaId: number,
    urlEvidencia: string | null = null,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<TareaDiariaDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const completed = await apiClient.put<TareaDiariaDTO>(
        `/api/tareas/${tareaId}/completar`,
        { url_evidencia: urlEvidencia },
        { idempotencyKey },
      );
      data.value = {
        ...data.value,
        tareasDiarias: data.value.tareasDiarias.map((t) => (t.id === tareaId ? completed : t)),
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return completed;
    } catch (error) {
      await handleStoreError(error, 'No se pudo marcar la tarea como completada.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function fetchGaleriaVoceros(periodo?: string): Promise<void> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const galeriaSuffix = periodo ? `?periodo=${encodeURIComponent(periodo)}` : '';
      const galeria = await apiClient.get<GaleriaVoceroDTO>(`/api/voceros/galeria${galeriaSuffix}`);
      data.value = {
        ...data.value,
        galeriaVoceros: galeria,
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
    } catch (error) {
      await handleStoreError(
        error,
        'No se pudo sincronizar la galería de voceros. Mostrando fotos en caché.',
        true,
        data.value.galeriaVoceros.fotos.length > 0,
      );
    } finally {
      isLoading.value = false;
    }
  }

  async function subirFotoVocero(
    payload: FotoVoceroCreateDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<FotoVoceroDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const created = await apiClient.post<FotoVoceroDTO>('/api/voceros/fotos', payload, {
        idempotencyKey,
      });
      data.value = {
        ...data.value,
        galeriaVoceros: {
          ...data.value.galeriaVoceros,
          fotos_usadas_mes: data.value.galeriaVoceros.fotos_usadas_mes + 1,
          fotos: [created, ...data.value.galeriaVoceros.fotos],
        },
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return created;
    } catch (error) {
      await handleStoreError(error, 'No se pudo subir la fotografía de inspección.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function fetchBitacora(): Promise<void> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const actas = await apiClient.get<BitacoraActaDTO[]>('/api/bitacora/historial');
      data.value = {
        ...data.value,
        bitacora: actas,
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
    } catch (error) {
      await handleStoreError(
        error,
        'No se pudo cargar el historial de la bitácora. Mostrando actas en caché.',
        true,
        data.value.bitacora.length > 0,
      );
    } finally {
      isLoading.value = false;
    }
  }

  async function crearActaBitacora(
    payload: BitacoraActaCreateDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<BitacoraActaDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const created = await apiClient.post<BitacoraActaDTO>('/api/bitacora/acta', payload, {
        idempotencyKey,
      });
      data.value = {
        ...data.value,
        bitacora: [created, ...data.value.bitacora],
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return created;
    } catch (error) {
      await handleStoreError(error, 'No se pudo registrar el acta en la bitácora.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function actualizarAlicuotaUnidad(
    unidadId: number,
    payload: AlicuotaUpdateDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<UnidadDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const updated = await apiClient.put<UnidadDTO>(
        `/api/estructura/unidades/${unidadId}/alicuota`,
        payload,
        { idempotencyKey },
      );
      data.value = {
        ...data.value,
        unidades: data.value.unidades.map((u) => (u.id === unidadId ? updated : u)),
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return updated;
    } catch (error) {
      await handleStoreError(error, 'No se pudo actualizar la alícuota o cuota fija de la unidad.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function fetchUsuariosActivos(): Promise<UsuarioPerfil[]> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const activos = await apiClient.get<UsuarioPerfil[]>('/api/usuarios/activos');
      data.value = {
        ...data.value,
        usuariosActivos: activos,
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return activos;
    } catch (error) {
      await handleStoreError(
        error,
        'No se pudieron cargar los usuarios activos.',
        true,
        data.value.usuariosActivos.length > 0,
      );
      return data.value.usuariosActivos;
    } finally {
      isLoading.value = false;
    }
  }

  async function resetPasswordTemporal(
    usuarioId: number,
    passwordTemporal: string,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<TemporalPasswordResetDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const res = await apiClient.post<TemporalPasswordResetDTO>(
        `/api/usuarios/${usuarioId}/reset-password-temporal`,
        { password_temporal: passwordTemporal },
        { idempotencyKey },
      );
      data.value = {
        ...data.value,
        usuariosActivos: data.value.usuariosActivos.map((u) =>
          u.id === usuarioId ? { ...u, debe_cambiar_password: true } : u,
        ),
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (error) {
      await handleStoreError(error, 'No se pudo asignar la contraseña temporal al usuario.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function fetchComplementos(unidadId?: number): Promise<ComplementosEstructuraDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const complementosSuffix = unidadId ? `?unidad_id=${unidadId}` : '';
      const res = await apiClient.get<ComplementosEstructuraDTO>(
        `/api/estructura/complementos${complementosSuffix}`,
      );
      data.value = {
        ...data.value,
        puestosEstacionamiento: res.puestos_estacionamiento,
        maleteros: res.maleteros,
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (error) {
      await handleStoreError(
        error,
        'No se pudieron cargar los estacionamientos y maleteros.',
        true,
        data.value.puestosEstacionamiento.length > 0 || data.value.maleteros.length > 0,
      );
      return {
        puestos_estacionamiento: data.value.puestosEstacionamiento,
        maleteros: data.value.maleteros,
      };
    } finally {
      isLoading.value = false;
    }
  }

  async function crearPuestoEstacionamiento(
    payload: PuestoEstacionamientoCreateDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<ComplementoFinancieroDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const created = await apiClient.post<ComplementoFinancieroDTO>(
        '/api/estructura/estacionamientos',
        payload,
        { idempotencyKey },
      );
      data.value = {
        ...data.value,
        puestosEstacionamiento: [...data.value.puestosEstacionamiento, created],
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return created;
    } catch (error) {
      await handleStoreError(error, 'No se pudo registrar el puesto de estacionamiento.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function actualizarPuestoEstacionamiento(
    puestoId: number,
    payload: PuestoEstacionamientoUpdateDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<ComplementoFinancieroDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const updated = await apiClient.put<ComplementoFinancieroDTO>(
        `/api/estructura/estacionamientos/${puestoId}`,
        payload,
        { idempotencyKey },
      );
      data.value = {
        ...data.value,
        puestosEstacionamiento: data.value.puestosEstacionamiento.map((item) =>
          item.id === puestoId ? updated : item,
        ),
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return updated;
    } catch (error) {
      await handleStoreError(error, 'No se pudo actualizar el puesto de estacionamiento.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function eliminarPuestoEstacionamiento(puestoId: number): Promise<ComplementoEliminadoDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const res = await apiClient.delete<ComplementoEliminadoDTO>(
        `/api/estructura/estacionamientos/${puestoId}`,
      );
      data.value = {
        ...data.value,
        puestosEstacionamiento: data.value.puestosEstacionamiento.filter(
          (item) => item.id !== puestoId,
        ),
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (error) {
      await handleStoreError(error, 'No se pudo eliminar el puesto de estacionamiento.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function crearMaletero(
    payload: MaleteroCreateDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<ComplementoFinancieroDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const created = await apiClient.post<ComplementoFinancieroDTO>(
        '/api/estructura/maleteros',
        payload,
        { idempotencyKey },
      );
      data.value = {
        ...data.value,
        maleteros: [...data.value.maleteros, created],
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return created;
    } catch (error) {
      await handleStoreError(error, 'No se pudo registrar el maletero.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function actualizarMaletero(
    maleteroId: number,
    payload: MaleteroUpdateDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<ComplementoFinancieroDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const updated = await apiClient.put<ComplementoFinancieroDTO>(
        `/api/estructura/maleteros/${maleteroId}`,
        payload,
        { idempotencyKey },
      );
      data.value = {
        ...data.value,
        maleteros: data.value.maleteros.map((item) => (item.id === maleteroId ? updated : item)),
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return updated;
    } catch (error) {
      await handleStoreError(error, 'No se pudo actualizar el maletero.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function eliminarMaletero(maleteroId: number): Promise<ComplementoEliminadoDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const res = await apiClient.delete<ComplementoEliminadoDTO>(
        `/api/estructura/maleteros/${maleteroId}`,
      );
      data.value = {
        ...data.value,
        maleteros: data.value.maleteros.filter((item) => item.id !== maleteroId),
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (error) {
      await handleStoreError(error, 'No se pudo eliminar el maletero.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function processCsvDownloadResponse(response: Response, filename: string): Promise<string> {
    if (!response.ok) {
      throw new ApiError(
        response.status,
        `No se pudo descargar la plantilla CSV (${response.status}).`,
      );
    }
    const text = await response.text();
    triggerCsvDownload(filename, text);
    return text;
  }

  async function crearUsuarioDirecto(
    payload: UsuarioDirectoCreateDTO,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<UsuarioDirectoCreateResponseDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const created = await apiClient.post<UsuarioDirectoCreateResponseDTO>(
        '/api/usuarios',
        payload,
        {
          idempotencyKey,
        },
      );
      data.value = {
        ...data.value,
        usuariosActivos: [...data.value.usuariosActivos, created],
      };
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return created;
    } catch (error) {
      await handleStoreError(error, 'No se pudo crear el usuario directamente.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function descargarPlantillaUsuariosCsv(): Promise<string> {
    errorMessage.value = null;
    try {
      const response = await fetch('/api/usuarios/plantilla-csv', {
        method: 'GET',
        credentials: 'include',
        headers: { Accept: 'text/csv' },
      });
      return await processCsvDownloadResponse(response, 'plantilla_usuarios.csv');
    } catch (error) {
      await handleStoreError(error, 'No se pudo descargar la plantilla CSV de usuarios.');
      throw error;
    }
  }

  async function importarUsuariosCsv(
    file: File,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<ImportacionUsuariosCsvResponseDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const form = new FormData();
      form.append('archivo', file);
      const res = await apiClient.post<ImportacionUsuariosCsvResponseDTO>(
        '/api/usuarios/importar-csv',
        form,
        { idempotencyKey },
      );
      if (res.creados > 0) {
        await fetchUsuariosActivos();
      }
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (error) {
      await handleStoreError(error, 'No se pudo importar el archivo CSV de usuarios.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function descargarPlantillaUnidadesCsv(): Promise<string> {
    errorMessage.value = null;
    try {
      const response = await fetch('/api/estructura/unidades/plantilla-csv', {
        method: 'GET',
        credentials: 'include',
        headers: { Accept: 'text/csv' },
      });
      return await processCsvDownloadResponse(response, 'plantilla_unidades.csv');
    } catch (error) {
      await handleStoreError(error, 'No se pudo descargar la plantilla CSV de unidades.');
      throw error;
    }
  }

  async function importarUnidadesCsv(
    file: File,
    actualizarExistentes = false,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<ImportacionUnidadesCsvResponseDTO> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const form = new FormData();
      form.append('archivo', file);
      const query = actualizarExistentes ? 'true' : 'false';
      const res = await apiClient.post<ImportacionUnidadesCsvResponseDTO>(
        `/api/estructura/unidades/importar-csv?actualizar_existentes=${query}`,
        form,
        { idempotencyKey },
      );
      if (res.creados > 0 || res.actualizados > 0) {
        const refreshTasks: Promise<unknown>[] = [fetchEstructuras(), fetchUnidades()];
        if (res.estacionamientos_creados > 0 || res.maleteros_creados > 0) {
          refreshTasks.push(fetchComplementos());
        }
        await Promise.allSettled(refreshTasks);
      }
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (error) {
      await handleStoreError(error, 'No se pudo importar el archivo CSV de unidades.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  async function resetUsuario2fa(
    usuarioId: number,
    passwordActual: string,
    totpCode?: string,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<{ mensaje: string }> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const payload: { password_actual: string; totp_code?: string } = {
        password_actual: passwordActual,
      };
      if (totpCode && totpCode.trim()) {
        payload.totp_code = totpCode.trim();
      }
      const res = await apiClient.post<{ mensaje: string }>(
        `/api/usuarios/${usuarioId}/reset-2fa`,
        payload,
        { idempotencyKey },
      );
      data.value.usuariosActivos = data.value.usuariosActivos.map((u) =>
        u.id === usuarioId ? { ...u, totp_enabled: false } : u,
      );
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (error) {
      await handleStoreError(error, 'No se pudo restablecer la autenticación 2FA del usuario.');
      throw error;
    } finally {
      isLoading.value = false;
    }
  }

  return {
    data,
    isLoading,
    isStale,
    errorMessage,
    lastUpdatedAt,
    remainingPhotosThisMonth,
    isPhotoQuotaExhausted,
    resetState,
    fetchUnidades,
    fetchEstructuras,
    fetchAdminData,
    generarEstructura,
    actualizarCoordenadasEstructura,
    asignarUsuarioFantasma,
    asignarCargoJunta,
    fetchIncidencias,
    crearIncidencia,
    adherirIncidencia,
    fetchTareasDiarias,
    crearPlantillaTarea,
    crearTareaDiaria,
    generarTareasDiarias,
    completarTareaDiaria,
    fetchGaleriaVoceros,
    subirFotoVocero,
    fetchBitacora,
    crearActaBitacora,
    actualizarAlicuotaUnidad,
    fetchUsuariosActivos,
    resetPasswordTemporal,
    fetchComplementos,
    crearPuestoEstacionamiento,
    actualizarPuestoEstacionamiento,
    eliminarPuestoEstacionamiento,
    crearMaletero,
    actualizarMaletero,
    eliminarMaletero,
    crearUsuarioDirecto,
    descargarPlantillaUsuariosCsv,
    importarUsuariosCsv,
    descargarPlantillaUnidadesCsv,
    importarUnidadesCsv,
    resetUsuario2fa,
  };
});
