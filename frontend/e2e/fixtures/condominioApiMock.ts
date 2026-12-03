// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import type { Page, Route } from '@playwright/test';

export type ProfileKey =
  | 'ADMINISTRADOR'
  | 'PROPIETARIO'
  | 'INQUILINO'
  | 'TESORERO'
  | 'PRESIDENTE'
  | 'VICEPRESIDENTE'
  | 'SECRETARIO'
  | 'VOCERO'
  | 'CONSERJE'
  | 'FANTASMA';

export interface UnidadOcupadaResumen {
  id: number;
  identificador: string;
  tipo: string;
  alicuota: string;
}

export interface MockUserProfile {
  id: number;
  nombre: string;
  cedula: string;
  correo: string;
  telefono: string;
  es_activo: boolean;
  rol: ProfileKey;
  debe_cambiar_password: boolean;
  unidad_activa_id: number | null;
  unidades_ocupadas: UnidadOcupadaResumen[];
}

export interface CondominioMockOptions {
  initialProfile?: ProfileKey | null;
  closingActive?: boolean;
  strictSolvencyBlock?: boolean;
  omitDailyRate?: boolean;
  omitResumen?: boolean;
  multiUnit?: boolean;
  occupiedUnits?: UnidadOcupadaResumen[];
  mustChangePassword?: boolean;
  validResetToken?: string;
  forceForgotPasswordStatus?: number | null;
  forcePdfErrorStatus?: 403 | 404 | 500 | null;
  forceResendErrorStatus?: 403 | 404 | 503 | null;
}

export interface PuestoComplementoState {
  id: number;
  condominio_id: number;
  unidad_id: number | null;
  identificador_unidad: string | null;
  codigo: string;
  ubicacion: string;
  tipo?: string;
  alicuota_adicional: string;
  tarifa_fija_usd: string;
  activo: boolean;
}

export interface CertificadoSolvenciaState {
  id: number;
  jti: string;
  folio: string;
  unidad_id: number;
  identificador_unidad: string;
  emitido_por_id: number;
  fecha_emision: string;
  fecha_vencimiento: string;
  deuda_verificada_usd: string;
  firma_hmac: string;
  qr_token: string;
}

interface PagoState {
  id: number;
  recibo_id: number;
  usuario_id: number;
  monto: string;
  moneda: string;
  monto_usd: string;
  tasa_cambio: string;
  metodo_pago: string;
  numero_referencia: string | null;
  url_comprobante: string | null;
  estado: string;
}

interface PaseState {
  id: number;
  jti: string;
  unidad_id: number;
  identificador_unidad: string;
  creado_por_id: number;
  nombre_visitante: string;
  cedula_visitante: string;
  placa_vehiculo: string | null;
  modalidad: string;
  valido_desde: string;
  valido_hasta: string;
  estado: string;
  usado_en: string | null;
  verificado_por_id: number | null;
  firma_hmac: string;
  qr_token: string;
}

interface ReservaState {
  id: number;
  area_id: number;
  nombre_area: string;
  unidad_id: number;
  identificador_unidad: string;
  solicitante_id: number;
  fecha_evento: string;
  motivo_evento: string;
  estado: string;
  tarea_inspeccion_id: number | null;
  observaciones_inspeccion: string | null;
  creado_en: string;
}

export interface CondominioMockState {
  currentUser: MockUserProfile | null;
  closingActive: boolean;
  strictSolvencyBlock: boolean;
  omitDailyRate: boolean;
  omitResumen: boolean;
  tasaUsdVes: string;
  capturedIdempotencyKeys: string[];
  comunicados: Array<{
    id: number;
    titulo: string;
    contenido: string;
    enlace_externo: string | null;
    activo: boolean;
  }>;
  unidades: Array<{
    id: number;
    identificador: string;
    estructura_id: number;
    alicuota: string;
    cuota_fija_usd: string | null;
    credito_disponible_usd: string;
  }>;
  recibos: Array<{
    recibo_id: number;
    unidad_id: number;
    periodo: string;
    monto_usd: string;
    estado: string;
    saldo_usd: string;
  }>;
  pagos: PagoState[];
  fondos: Array<{
    id: number;
    nombre: string;
    tipo: string;
    porcentaje_recargo: string;
    saldo_actual_usd: string;
    es_activo: boolean;
  }>;
  usuariosPendientes: MockUserProfile[];
  incidencias: Array<{
    id: number;
    usuario_creador_id: number;
    area: string;
    descripcion: string;
    url_foto: string | null;
    estado: string;
    adhesiones_count: number;
  }>;
  tareas: Array<{
    id: number;
    plantilla_id: number | null;
    incidencia_id: number | null;
    titulo: string;
    area: string;
    fecha: string;
    completada: boolean;
    url_evidencia: string | null;
  }>;
  fotosVoceros: Array<{
    id: number;
    usuario_id: number;
    periodo: string;
    area: string;
    comentario: string;
    url_foto: string;
  }>;
  bitacora: Array<{
    id: number;
    fecha: string;
    hora: string;
    ubicacion: string;
    contenido: string;
    autor_id: number;
  }>;
  consultas: Array<{
    id: number;
    titulo: string;
    descripcion_legal: string;
    tipo_consulta: string;
    regla_quorum: string;
    quorum_minimo_alicuota: string;
    participacion_alicuota: string;
    alicuota_aprobatoria: string;
    total_votos: number;
    fecha_apertura: string;
    fecha_cierre: string;
    estado: string;
    creada_por_id: number;
    acta_bitacora_id: number | null;
    ya_voto_usuario: boolean;
    mi_voto: Record<string, unknown> | null;
    opciones: Array<{
      id: number;
      etiqueta: string;
      es_opcion_aprobatoria: boolean;
      votos_cantidad: number;
      alicuota_acumulada: string;
    }>;
  }>;
  pases: PaseState[];
  paquetes: Array<{
    id: number;
    unidad_id: number;
    identificador_unidad: string;
    recibido_por_id: number;
    empresa_envio: string;
    descripcion: string;
    url_foto_evidencia: string | null;
    estado: string;
    fecha_recepcion: string;
    fecha_entrega: string | null;
    retirado_por_id: number | null;
  }>;
  areasSociales: Array<{
    id: number;
    nombre: string;
    aforo_maximo: number;
    costo_uso_usd: string;
    deposito_garantia_usd: string;
    requiere_solvencia_estricta: boolean;
    es_activa: boolean;
  }>;
  reservas: ReservaState[];
  nextId: number;
  validResetToken: string;
  forceForgotPasswordStatus: number | null;
  forcePdfErrorStatus: 403 | 404 | 500 | null;
  forceResendErrorStatus: 403 | 404 | 503 | null;
  multiUnitEnabled: boolean;
  resetTokens: Record<string, { email: string; used: boolean; expiresAt: number }>;
  temporalPasswordsByUserId: Record<number, { password: string; debe_cambiar_password: boolean }>;
  activeSessionsRevokedForUserIds: number[];
  diagnosticUiEvents: Array<Record<string, unknown>>;
  estacionamientos: PuestoComplementoState[];
  maleteros: PuestoComplementoState[];
  certificadosSolvencia: CertificadoSolvenciaState[];
  smtpDispatches: Array<{
    kind: 'forgot-password' | 'recibo-pdf' | 'solvencia-pdf';
    target: string;
    resourceId?: number;
  }>;
  pdfDownloads: Array<{ kind: 'recibo' | 'solvencia'; resourceId: number; estado: string }>;
  activeUnitIdHistory: number[];
  estructuras: Array<{
    id: number;
    nombre: string;
    tipo: string;
    latitud: string | null;
    longitud: string | null;
    total_unidades: number;
  }>;
  configuracionFunciones: {
    condominio_id: number;
    funciones: Record<string, boolean>;
    timeout_inactividad_admin_min: number;
    timeout_inactividad_residente_min: number;
    exigir_2fa_privilegiados: boolean;
    actualizado_en: string | null;
  };
}

const DEFAULT_UNIT_1: UnidadOcupadaResumen = {
  id: 1,
  identificador: 'A-101',
  tipo: 'PROPIETARIO',
  alicuota: '10.0000',
};

const DEFAULT_UNIT_2: UnidadOcupadaResumen = {
  id: 2,
  identificador: 'A-102',
  tipo: 'PROPIETARIO',
  alicuota: '10.0000',
};

const PROFILES: Record<ProfileKey, MockUserProfile> = {
  ADMINISTRADOR: {
    id: 100,
    nombre: 'Administrador Técnico Día 0',
    cedula: 'V-00000001',
    correo: 'admin@condominio.test',
    telefono: '0412-0000000',
    es_activo: true,
    rol: 'ADMINISTRADOR',
    debe_cambiar_password: false,
    unidad_activa_id: null,
    unidades_ocupadas: [],
  },
  PROPIETARIO: {
    id: 101,
    nombre: 'Ana Residente',
    cedula: 'V-11111111',
    correo: 'residente@condominio.test',
    telefono: '0414-0000001',
    es_activo: true,
    rol: 'PROPIETARIO',
    debe_cambiar_password: false,
    unidad_activa_id: 1,
    unidades_ocupadas: [{ ...DEFAULT_UNIT_1 }],
  },
  INQUILINO: {
    id: 109,
    nombre: 'Luis Inquilino',
    cedula: 'V-99999999',
    correo: 'inquilino@condominio.test',
    telefono: '0414-0000009',
    es_activo: true,
    rol: 'INQUILINO',
    debe_cambiar_password: false,
    unidad_activa_id: 1,
    unidades_ocupadas: [{ ...DEFAULT_UNIT_1, tipo: 'INQUILINO' }],
  },
  TESORERO: {
    id: 102,
    nombre: 'Carlos Tesorero',
    cedula: 'V-22222222',
    correo: 'tesorero@condominio.test',
    telefono: '0414-0000002',
    es_activo: true,
    rol: 'TESORERO',
    debe_cambiar_password: false,
    unidad_activa_id: 2,
    unidades_ocupadas: [{ ...DEFAULT_UNIT_2 }],
  },
  VICEPRESIDENTE: {
    id: 103,
    nombre: 'Elena Vicepresidente',
    cedula: 'V-33333333',
    correo: 'vicepresidente@condominio.test',
    telefono: '0414-0000003',
    es_activo: true,
    rol: 'VICEPRESIDENTE',
    debe_cambiar_password: false,
    unidad_activa_id: 1,
    unidades_ocupadas: [{ ...DEFAULT_UNIT_1 }],
  },
  PRESIDENTE: {
    id: 104,
    nombre: 'Mateo Presidente',
    cedula: 'V-44444444',
    correo: 'presidente@condominio.test',
    telefono: '0414-0000004',
    es_activo: true,
    rol: 'PRESIDENTE',
    debe_cambiar_password: false,
    unidad_activa_id: 1,
    unidades_ocupadas: [{ ...DEFAULT_UNIT_1 }],
  },
  SECRETARIO: {
    id: 105,
    nombre: 'Lucia Secretaria',
    cedula: 'V-55555555',
    correo: 'secretario@condominio.test',
    telefono: '0414-0000005',
    es_activo: true,
    rol: 'SECRETARIO',
    debe_cambiar_password: false,
    unidad_activa_id: 1,
    unidades_ocupadas: [{ ...DEFAULT_UNIT_1 }],
  },
  VOCERO: {
    id: 106,
    nombre: 'Diego Vocero',
    cedula: 'V-66666666',
    correo: 'vocero@condominio.test',
    telefono: '0414-0000006',
    es_activo: true,
    rol: 'VOCERO',
    debe_cambiar_password: false,
    unidad_activa_id: 1,
    unidades_ocupadas: [{ ...DEFAULT_UNIT_1 }],
  },
  CONSERJE: {
    id: 107,
    nombre: 'Pedro Conserje',
    cedula: 'V-77777777',
    correo: 'conserje@condominio.test',
    telefono: '0414-0000007',
    es_activo: true,
    rol: 'CONSERJE',
    debe_cambiar_password: false,
    unidad_activa_id: 1,
    unidades_ocupadas: [{ ...DEFAULT_UNIT_1 }],
  },
  FANTASMA: {
    id: 108,
    nombre: 'Sofia Fantasma',
    cedula: 'V-88888888',
    correo: 'fantasma@condominio.test',
    telefono: '0414-0000008',
    es_activo: false,
    rol: 'FANTASMA',
    debe_cambiar_password: false,
    unidad_activa_id: null,
    unidades_ocupadas: [],
  },
};

const ROLES_JUNTA_LPH: readonly ProfileKey[] = [
  'PRESIDENTE',
  'VICEPRESIDENTE',
  'TESORERO',
  'SECRETARIO',
  'VOCERO',
];
const ROLES_TESORERIA: readonly ProfileKey[] = ['TESORERO', 'PRESIDENTE'];
const ROLES_DIRECTIVA: readonly ProfileKey[] = ['ADMINISTRADOR', 'PRESIDENTE', 'VICEPRESIDENTE'];
const ROLES_TAREAS_DIARIAS: readonly ProfileKey[] = ['PRESIDENTE', 'VICEPRESIDENTE'];
const ROLES_ALICUOTA: readonly ProfileKey[] = [
  'ADMINISTRADOR',
  'PRESIDENTE',
  'VICEPRESIDENTE',
  'TESORERO',
];
const ROLES_DIAGNOSTICO: readonly ProfileKey[] = ['ADMINISTRADOR'];
const ROLES_GOBERNANZA: readonly ProfileKey[] = ['PRESIDENTE', 'SECRETARIO'];
const ROLES_CONSERJERIA: readonly ProfileKey[] = ['CONSERJE', 'PRESIDENTE', 'VICEPRESIDENTE'];
const ROLES_GARITA: readonly ProfileKey[] = ['CONSERJE', 'PRESIDENTE', 'VOCERO'];
const ROLES_PAQUETERIA: readonly ProfileKey[] = ['CONSERJE', 'PRESIDENTE'];
const ROLES_VOCERIA: readonly ProfileKey[] = ['VOCERO', 'PRESIDENTE'];
const ROLES_SECRETARIA: readonly ProfileKey[] = ['SECRETARIO', 'PRESIDENTE'];
const ROLES_GESTION_AREAS: readonly ProfileKey[] = ['ADMINISTRADOR', 'PRESIDENTE', 'TESORERO'];
const ROLES_INSPECCION_RESERVA: readonly ProfileKey[] = ['CONSERJE', 'PRESIDENTE', 'TESORERO'];
const ROLES_CANCELACION_JUNTA: readonly ProfileKey[] = [
  'PRESIDENTE',
  'VICEPRESIDENTE',
  'TESORERO',
  'SECRETARIO',
];

function resolveProfileByEmail(email: string): ProfileKey {
  const lower = email.toLowerCase();
  if (lower.startsWith('admin@') || lower.includes('administrador')) {
    return 'ADMINISTRADOR';
  }
  const keys: ProfileKey[] = [
    'TESORERO',
    'VICEPRESIDENTE',
    'PRESIDENTE',
    'SECRETARIO',
    'VOCERO',
    'CONSERJE',
    'INQUILINO',
    'FANTASMA',
  ];
  return keys.find((k) => lower.includes(k.toLowerCase())) ?? 'PROPIETARIO';
}

function cloneUserProfile(
  profile: MockUserProfile,
  options?: Pick<CondominioMockOptions, 'multiUnit' | 'occupiedUnits' | 'mustChangePassword'>,
): MockUserProfile {
  const clonedUnits = options?.occupiedUnits
    ? options.occupiedUnits.map((u) => ({ ...u }))
    : options?.multiUnit
      ? [{ ...DEFAULT_UNIT_1 }, { ...DEFAULT_UNIT_2 }]
      : profile.unidades_ocupadas.map((u) => ({ ...u }));
  const activeId =
    clonedUnits.length === 0
      ? null
      : clonedUnits.some((u) => u.id === profile.unidad_activa_id)
        ? profile.unidad_activa_id
        : clonedUnits[0]!.id;
  return {
    ...profile,
    debe_cambiar_password: options?.mustChangePassword ?? profile.debe_cambiar_password,
    unidad_activa_id: activeId,
    unidades_ocupadas: clonedUnits,
  };
}

function createInitialState(options: CondominioMockOptions): CondominioMockState {
  const initialUser = options.initialProfile
    ? cloneUserProfile(PROFILES[options.initialProfile], options)
    : null;
  const validResetToken = options.validResetToken ?? 'mock-reset-token-qa-11x';
  const multiUnitEnabled = Boolean(options.multiUnit);
  const initialRecibos = [
    {
      recibo_id: 1,
      unidad_id: 1,
      periodo: '2026-10',
      monto_usd: '50.00',
      estado: 'PENDIENTE',
      saldo_usd: '50.00',
    },
  ];
  if (multiUnitEnabled) {
    initialRecibos.push({
      recibo_id: 2,
      unidad_id: 2,
      periodo: '2026-10',
      monto_usd: '75.00',
      estado: 'PENDIENTE',
      saldo_usd: '75.00',
    });
  }
  return {
    currentUser: initialUser,
    closingActive: Boolean(options.closingActive),
    strictSolvencyBlock: Boolean(options.strictSolvencyBlock),
    omitDailyRate: Boolean(options.omitDailyRate),
    omitResumen: Boolean(options.omitResumen),
    tasaUsdVes: '45.50',
    capturedIdempotencyKeys: [],
    comunicados: [
      {
        id: 1,
        titulo: 'Mantenimiento Preventivo',
        contenido: 'Lavado de tanques este sabado.',
        enlace_externo: 'https://condominio.local/consultas',
        activo: true,
      },
    ],
    unidades: [
      {
        id: 1,
        identificador: 'A-101',
        estructura_id: 1,
        alicuota: '10.0000',
        cuota_fija_usd: null,
        credito_disponible_usd: '0.00',
      },
      {
        id: 2,
        identificador: 'A-102',
        estructura_id: 1,
        alicuota: '10.0000',
        cuota_fija_usd: null,
        credito_disponible_usd: '0.00',
      },
    ],
    recibos: initialRecibos,
    pagos: [
      {
        id: 1,
        recibo_id: 1,
        usuario_id: 101,
        monto: '1825.00',
        moneda: 'VES',
        monto_usd: '40.11',
        tasa_cambio: '45.50',
        metodo_pago: 'PAGO_MOVIL',
        numero_referencia: '99881122',
        url_comprobante: null,
        estado: 'EN_REVISION',
      },
    ],
    fondos: [
      {
        id: 1,
        nombre: 'Fondo de Reserva Legal',
        tipo: 'RESERVA_LEGAL',
        porcentaje_recargo: '10.00',
        saldo_actual_usd: '1250.00',
        es_activo: true,
      },
    ],
    usuariosPendientes: [{ ...PROFILES.FANTASMA, id: 501, nombre: 'Marcos Pendiente' }],
    incidencias: [
      {
        id: 1,
        usuario_creador_id: 101,
        area: 'Bombas de Agua',
        descripcion: 'Fuga menor en sello mecanico bomba auxiliar',
        url_foto: 's3://condominio-media/incidencias/1.avif',
        estado: 'ABIERTO',
        adhesiones_count: 3,
      },
    ],
    tareas: [
      {
        id: 1,
        plantilla_id: null,
        incidencia_id: 1,
        titulo: 'Inspeccionar presion de bomba auxiliar',
        area: 'Bombas de Agua',
        fecha: '2026-10-30',
        completada: false,
        url_evidencia: null,
      },
    ],
    fotosVoceros: [
      {
        id: 1,
        usuario_id: 106,
        periodo: '2026-10',
        area: 'Cuarto de Bombas',
        comentario: 'Valvulas lubricadas y sin humedad aparente',
        url_foto: 'https://cdn.condominio.local/voceros/bomba-1.avif',
      },
    ],
    bitacora: [
      {
        id: 1,
        fecha: '2026-10-15',
        hora: '19:00',
        ubicacion: 'Salon de Usos Multiples',
        contenido: 'Aprobacion de mantenimiento preventivo anual.',
        autor_id: 105,
      },
    ],
    consultas: [
      {
        id: 1,
        titulo: 'Aprobacion de Impermeabilizacion Azotea Torre A',
        descripcion_legal:
          'Contratacion de impermeabilizacion con manto asfaltico segun Art. 23 LPH.',
        tipo_consulta: 'CARTA_CONSULTA_1RA',
        regla_quorum: 'MAYORIA_SIMPLE',
        quorum_minimo_alicuota: '50.0100',
        participacion_alicuota: '42.0000',
        alicuota_aprobatoria: '42.0000',
        total_votos: 4,
        fecha_apertura: '2026-10-01T08:00:00Z',
        fecha_cierre: '2026-12-30T23:59:00Z',
        estado: 'ABIERTA',
        creada_por_id: 104,
        acta_bitacora_id: null,
        ya_voto_usuario: false,
        mi_voto: null,
        opciones: [
          {
            id: 11,
            etiqueta: 'Aprobar Presupuesto',
            es_opcion_aprobatoria: true,
            votos_cantidad: 4,
            alicuota_acumulada: '42.0000',
          },
          {
            id: 12,
            etiqueta: 'Rechazar y Solicitar Nueva Licitacion',
            es_opcion_aprobatoria: false,
            votos_cantidad: 0,
            alicuota_acumulada: '0.0000',
          },
        ],
      },
    ],
    pases: createInitialPases(multiUnitEnabled),
    paquetes: [
      {
        id: 1,
        unidad_id: 1,
        identificador_unidad: 'A-101',
        recibido_por_id: 107,
        empresa_envio: 'ZOOM',
        descripcion: 'Sobre certificado guia #90012',
        url_foto_evidencia: null,
        estado: 'EN_GARITA',
        fecha_recepcion: '2026-10-30T10:00:00Z',
        fecha_entrega: null,
        retirado_por_id: null,
      },
    ],
    areasSociales: [
      {
        id: 1,
        nombre: 'Salon de Fiestas Principal',
        aforo_maximo: 60,
        costo_uso_usd: '25.00',
        deposito_garantia_usd: '100.00',
        requiere_solvencia_estricta: true,
        es_activa: true,
      },
    ],
    reservas: [
      {
        id: 1,
        area_id: 1,
        nombre_area: 'Salon de Fiestas Principal',
        unidad_id: 1,
        identificador_unidad: 'A-101',
        solicitante_id: 101,
        fecha_evento: '2026-12-18',
        motivo_evento: 'Reunion Navidena Familiar',
        estado: 'CONFIRMADA',
        tarea_inspeccion_id: 10,
        observaciones_inspeccion: null,
        creado_en: '2026-10-30T09:00:00Z',
      },
    ],
    nextId: 600,
    validResetToken,
    forceForgotPasswordStatus: options.forceForgotPasswordStatus ?? null,
    forcePdfErrorStatus: options.forcePdfErrorStatus ?? null,
    forceResendErrorStatus: options.forceResendErrorStatus ?? null,
    multiUnitEnabled,
    resetTokens: {
      [validResetToken]: {
        email: 'residente@condominio.test',
        used: false,
        expiresAt: Date.now() + 900_000,
      },
    },
    temporalPasswordsByUserId: {},
    activeSessionsRevokedForUserIds: [],
    diagnosticUiEvents: [],
    estacionamientos: createInitialParking(multiUnitEnabled),
    maleteros: createInitialStorage(multiUnitEnabled),
    certificadosSolvencia: [
      {
        id: 1,
        jti: 'jti-solv-e2e-1',
        folio: 'SOLV-202610-0001-ABCD',
        unidad_id: 1,
        identificador_unidad: 'A-101',
        emitido_por_id: 101,
        fecha_emision: '2026-10-30T12:00:00Z',
        fecha_vencimiento: '2026-11-30',
        deuda_verificada_usd: '0.00',
        firma_hmac: 'hmac_sha256_solvencia_e2e_sig_001122',
        qr_token: 'SOLV-202610-0001-ABCD.hmac_sha256_mock_solvencia_sig_001122',
      },
    ],
    smtpDispatches: [],
    pdfDownloads: [],
    activeUnitIdHistory: [],
    estructuras: [
      {
        id: 1,
        nombre: 'Torre A',
        tipo: 'TORRE',
        latitud: '10.480600',
        longitud: '-66.903600',
        total_unidades: 2,
      },
    ],
    configuracionFunciones: {
      condominio_id: 1,
      funciones: {
        paqueteria_garita: true,
        pases_visita_qr: true,
        areas_sociales: true,
        cartas_consulta: true,
        galeria_voceros: true,
        tareas_conserjeria: true,
        bitacora_actas: true,
        incidencias: true,
        complementos_estacionamiento_maletero: true,
      },
      timeout_inactividad_admin_min: 15,
      timeout_inactividad_residente_min: 30,
      exigir_2fa_privilegiados: false,
      actualizado_en: '2026-11-28T12:00:00Z',
    },
  };
}

function createInitialPases(multiUnit: boolean): PaseState[] {
  const items: PaseState[] = [
    {
      id: 1,
      jti: 'jti-seed-0001-abcd',
      unidad_id: 1,
      identificador_unidad: 'A-101',
      creado_por_id: 101,
      nombre_visitante: 'Tecnico Fibra Seed',
      cedula_visitante: 'V-19000111',
      placa_vehiculo: 'AA111BB',
      modalidad: 'UNICO_USO',
      valido_desde: '2026-10-30T00:00:00Z',
      valido_hasta: '2026-12-31T23:59:00Z',
      estado: 'ACTIVO',
      usado_en: null,
      verificado_por_id: null,
      firma_hmac: 'hmac_valid_sig',
      qr_token: 'qr-seed-token-0001.hmac_valid_sig',
    },
  ];
  if (multiUnit) {
    items.push({
      id: 2,
      jti: 'jti-seed-0002-efgh',
      unidad_id: 2,
      identificador_unidad: 'A-102',
      creado_por_id: 101,
      nombre_visitante: 'Visitante Torre A102',
      cedula_visitante: 'V-19000222',
      placa_vehiculo: 'BB222CC',
      modalidad: 'UNICO_USO',
      valido_desde: '2026-10-30T00:00:00Z',
      valido_hasta: '2026-12-31T23:59:00Z',
      estado: 'ACTIVO',
      usado_en: null,
      verificado_por_id: null,
      firma_hmac: 'hmac_valid_sig_2',
      qr_token: 'qr-seed-token-0002.hmac_valid_sig_2',
    });
  }
  return items;
}

function createInitialParking(multiUnit: boolean): PuestoComplementoState[] {
  const items: PuestoComplementoState[] = [
    {
      id: 1,
      condominio_id: 1,
      unidad_id: 1,
      identificador_unidad: 'A-101',
      codigo: 'E-01',
      ubicacion: 'Sotano 1',
      tipo: 'TECHADO',
      alicuota_adicional: '0.0000',
      tarifa_fija_usd: '0.00',
      activo: true,
    },
  ];
  if (multiUnit) {
    items.push({
      id: 2,
      condominio_id: 1,
      unidad_id: 2,
      identificador_unidad: 'A-102',
      codigo: 'E-02',
      ubicacion: 'Sotano 2',
      tipo: 'DESCUBIERTO',
      alicuota_adicional: '0.5000',
      tarifa_fija_usd: '15.00',
      activo: true,
    });
  }
  return items;
}

function createInitialStorage(multiUnit: boolean): PuestoComplementoState[] {
  const items: PuestoComplementoState[] = [
    {
      id: 1,
      condominio_id: 1,
      unidad_id: 1,
      identificador_unidad: 'A-101',
      codigo: 'M-01',
      ubicacion: 'Nivel PB',
      alicuota_adicional: '0.0000',
      tarifa_fija_usd: '0.00',
      activo: true,
    },
  ];
  if (multiUnit) {
    items.push({
      id: 2,
      condominio_id: 1,
      unidad_id: 2,
      identificador_unidad: 'A-102',
      codigo: 'M-02',
      ubicacion: 'Sotano 2',
      alicuota_adicional: '0.2500',
      tarifa_fija_usd: '10.00',
      activo: true,
    });
  }
  return items;
}

interface HttpMockResponse {
  status: number;
  body: unknown;
  headers?: Record<string, string>;
  contentType?: string;
  rawTextBody?: string;
}

function jsonResp(
  status: number,
  body: unknown,
  headers?: Record<string, string>,
): HttpMockResponse {
  return { status, body, headers };
}

function buildMockPdfPayload(title: string, detail: string): string {
  const safeText = `${title} - ${detail}`.replace(/[()\\]/g, '');
  const stream = `BT /F1 12 Tf 40 740 Td (${safeText}) Tj ET`;
  return [
    '%PDF-1.4',
    '1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj',
    '2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj',
    '3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >> endobj',
    `4 0 obj << /Length ${stream.length} >> stream\n${stream}\nendstream endobj`,
    'trailer << /Root 1 0 R >>',
    '%%EOF\n',
  ].join('\n');
}

function pdfResp(filename: string, title: string, detail: string): HttpMockResponse {
  return {
    status: 200,
    body: null,
    contentType: 'application/pdf',
    headers: { 'content-disposition': `attachment; filename="${filename}"` },
    rawTextBody: buildMockPdfPayload(title, detail),
  };
}

function requireActive(state: CondominioMockState): HttpMockResponse | null {
  if (!state.currentUser) {
    return jsonResp(401, { detail: 'No autenticado' });
  }
  if (!state.currentUser.es_activo || state.currentUser.rol === 'FANTASMA') {
    return jsonResp(403, {
      detail: 'Cuenta pendiente de aprobación por la Junta de Condominio.',
    });
  }
  return null;
}

function withActive(
  state: CondominioMockState,
  handler: (user: MockUserProfile) => HttpMockResponse,
): HttpMockResponse {
  const activeError = requireActive(state);
  return activeError ?? handler(state.currentUser!);
}

function withRoles(
  state: CondominioMockState,
  allowed: readonly ProfileKey[],
  handler: (user: MockUserProfile) => HttpMockResponse,
): HttpMockResponse {
  const activeError = requireActive(state);
  if (activeError) return activeError;
  const user = state.currentUser!;
  if (!allowed.includes(user.rol)) {
    return jsonResp(403, { detail: 'No tiene permisos para ejecutar esta acción.' });
  }
  return handler(user);
}

function toPublicUserResponse(
  user: MockUserProfile,
): Omit<MockUserProfile, 'unidad_activa_id' | 'debe_cambiar_password' | 'unidades_ocupadas'> {
  return {
    id: user.id,
    nombre: user.nombre,
    cedula: user.cedula,
    correo: user.correo,
    telefono: user.telefono,
    es_activo: user.es_activo,
    rol: user.rol,
  };
}

function loginUser(body: Record<string, unknown>, state: CondominioMockState): HttpMockResponse {
  const email = String(body.username ?? body.correo ?? 'residente@condominio.test');
  const password = String(body.password ?? '');
  if (password === 'ClaveInvalida999' || password === 'PasswordErroneo123!') {
    return jsonResp(401, { detail: 'Credenciales inválidas' });
  }
  const baseProfile = PROFILES[resolveProfileByEmail(email)];
  const user = cloneUserProfile(baseProfile, {
    multiUnit: state.multiUnitEnabled && baseProfile.rol === 'PROPIETARIO',
  });
  const temporal = state.temporalPasswordsByUserId[user.id];
  if (temporal) {
    if (password !== temporal.password) {
      return jsonResp(401, { detail: 'Credenciales inválidas' });
    }
    user.debe_cambiar_password = temporal.debe_cambiar_password;
  }
  state.currentUser = user;
  return jsonResp(
    200,
    {
      message: 'Login exitoso',
      rol: user.rol,
      debe_cambiar_password: user.debe_cambiar_password,
      csrf_token: 'csrf-e2e-token',
    },
    { 'x-csrf-token': 'csrf-e2e-token' },
  );
}

function registerUser(body: Record<string, unknown>, state: CondominioMockState): HttpMockResponse {
  const created: MockUserProfile = {
    id: ++state.nextId,
    nombre: String(body.nombre ?? 'Nuevo Residente'),
    cedula: String(body.cedula ?? 'V-99999999'),
    correo: String(body.correo ?? 'nuevo@condominio.test'),
    telefono: String(body.telefono ?? '0414-0000099'),
    es_activo: false,
    rol: 'FANTASMA',
    debe_cambiar_password: false,
    unidad_activa_id: null,
    unidades_ocupadas: [],
  };
  state.usuariosPendientes.push(created);
  state.currentUser = created;
  return jsonResp(201, toPublicUserResponse(created), { 'x-csrf-token': 'csrf-e2e-token' });
}

function handleForgotPassword(
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  const correo = String(body.correo ?? '').trim();
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(correo)) {
    return jsonResp(422, { detail: 'Debe ingresar un correo electrónico válido.' });
  }
  if (state.forceForgotPasswordStatus) {
    return jsonResp(state.forceForgotPasswordStatus, {
      detail: 'Servicio de correo SMTP temporalmente no disponible.',
    });
  }
  const knownUsers = state.currentUser
    ? [...Object.values(PROFILES), state.currentUser]
    : Object.values(PROFILES);
  const activeMatch = knownUsers.find(
    (p) => p.es_activo && p.correo.toLowerCase() === correo.toLowerCase(),
  );
  if (activeMatch) {
    state.smtpDispatches.push({ kind: 'forgot-password', target: activeMatch.correo });
    state.resetTokens[state.validResetToken] = {
      email: activeMatch.correo,
      used: false,
      expiresAt: Date.now() + 900_000,
    };
  }
  return jsonResp(200, {
    mensaje:
      'Si el correo electrónico se encuentra registrado, recibirás instrucciones para restablecer tu contraseña.',
  });
}

function handleResetPassword(
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  const token = String(body.token ?? '').trim();
  const nuevaPassword = String(body.nueva_password ?? '');
  if (nuevaPassword.length < 8 || nuevaPassword.length > 128) {
    return jsonResp(422, { detail: 'La contraseña debe tener entre 8 y 128 caracteres.' });
  }
  const tokenEntry = state.resetTokens[token];
  if (!tokenEntry || tokenEntry.used || tokenEntry.expiresAt < Date.now()) {
    return jsonResp(400, { detail: 'Token de recuperación inválido, expirado o ya utilizado.' });
  }
  tokenEntry.used = true;
  const target = Object.values(PROFILES).find(
    (p) => p.correo.toLowerCase() === tokenEntry.email.toLowerCase(),
  );
  if (target) {
    delete state.temporalPasswordsByUserId[target.id];
    state.activeSessionsRevokedForUserIds.push(target.id);
  }
  state.currentUser = null;
  return jsonResp(200, {
    mensaje: 'Contraseña restablecida exitosamente. Inicia sesión con tu nueva clave.',
  });
}

function handleChangePassword(
  user: MockUserProfile,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  const actual = String(body.password_actual ?? '');
  const nueva = String(body.nueva_password ?? '');
  if (nueva.length < 8 || nueva.length > 128 || nueva === actual) {
    return jsonResp(422, {
      detail:
        'La nueva contraseña debe tener entre 8 y 128 caracteres y ser diferente a la actual.',
    });
  }
  const temporal = state.temporalPasswordsByUserId[user.id];
  const isWrongActual =
    actual === 'ClaveInvalida999' ||
    actual === 'PasswordErroneo123!' ||
    (temporal !== undefined && actual !== temporal.password);
  if (isWrongActual) {
    return jsonResp(401, { detail: 'La contraseña actual es incorrecta.' });
  }
  user.debe_cambiar_password = false;
  delete state.temporalPasswordsByUserId[user.id];
  return jsonResp(200, {
    ...user,
    mensaje: 'Contraseña actualizada correctamente.',
  });
}

function handleSwitchActiveUnit(
  user: MockUserProfile,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  const unidadId = Number(body.unidad_id);
  if (!Number.isInteger(unidadId) || unidadId <= 0) {
    return jsonResp(422, { detail: 'El identificador de unidad debe ser un entero positivo.' });
  }
  if (!state.unidades.some((u) => u.id === unidadId)) {
    return jsonResp(404, { detail: 'Unidad residencial no encontrada.' });
  }
  if (!user.unidades_ocupadas.some((u) => u.id === unidadId)) {
    return jsonResp(403, {
      detail: 'No posee contrato de ocupación vigente para la unidad seleccionada.',
    });
  }
  user.unidad_activa_id = unidadId;
  state.activeUnitIdHistory.push(unidadId);
  return jsonResp(200, user);
}

function handleHito30AccountRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/auth/keepalive' && method === 'POST') {
    return withActive(state, (user) => {
      const isAdmin = [
        'ADMINISTRADOR',
        'PRESIDENTE',
        'VICEPRESIDENTE',
        'TESORERO',
        'SECRETARIO',
        'VOCERO',
      ].includes(user.rol);
      const timeoutMin = isAdmin
        ? state.configuracionFunciones.timeout_inactividad_admin_min
        : state.configuracionFunciones.timeout_inactividad_residente_min;
      return jsonResp(200, {
        activo: true,
        timeout_inactividad_min: timeoutMin,
        expira_en_segundos: timeoutMin * 60,
      });
    });
  }
  if (path === '/api/auth/me/perfil' && method === 'PUT') {
    return withActive(state, (user) => {
      user.telefono = String(body.telefono ?? user.telefono);
      return jsonResp(200, user);
    });
  }
  if (path === '/api/auth/me/password' && method === 'PUT') {
    return withActive(state, (user) => handleChangePassword(user, body, state));
  }
  if (path === '/api/auth/me/correo' && method === 'PUT') {
    return withActive(state, (user) => {
      const nuevo = String(body.nuevo_correo ?? '')
        .trim()
        .toLowerCase();
      if (nuevo) {
        user.correo = nuevo;
      }
      return jsonResp(200, {
        estado: 'ACTUALIZADO',
        correo: user.correo,
        mensaje: 'Correo electrónico actualizado y sesión rotada correctamente.',
      });
    });
  }
  if (path === '/api/auth/me/correo/confirmar' && method === 'POST') {
    return withActive(state, (user) =>
      jsonResp(200, {
        estado: 'ACTUALIZADO',
        correo: user.correo,
        mensaje: 'Nuevo correo verificado y actualizado correctamente.',
      }),
    );
  }
  return handleHito30TotpRoute(method, path, state);
}

function handleHito30TotpRoute(
  method: string,
  path: string,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/auth/2fa/iniciar' && method === 'POST') {
    return withActive(state, (user) =>
      jsonResp(200, {
        secret_manual: 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP',
        otpauth_uri: `otpauth://totp/Condominio%20App:${encodeURIComponent(user.correo)}?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP&issuer=Condominio%20App&algorithm=SHA1&digits=6&period=30`,
        expira_en_segundos: 600,
      }),
    );
  }
  if (path === '/api/auth/2fa/confirmar' && method === 'POST') {
    return withActive(state, () =>
      jsonResp(200, {
        totp_enabled: true,
        codigos_recuperacion: [
          'AAAA-1111',
          'BBBB-2222',
          'CCCC-3333',
          'DDDD-4444',
          'EEEE-5555',
          'FFFF-6666',
          'GGGG-7777',
          'HHHH-8888',
        ],
        mensaje: 'Autenticación 2FA activada correctamente.',
      }),
    );
  }
  if (path === '/api/auth/2fa/desactivar' && method === 'POST') {
    return withActive(state, () =>
      jsonResp(200, { mensaje: 'Autenticación 2FA desactivada correctamente.' }),
    );
  }
  if (path === '/api/auth/login/2fa' && method === 'POST') {
    state.currentUser = cloneUserProfile(PROFILES.PROPIETARIO);
    return jsonResp(200, {
      message: 'Login 2FA exitoso',
      rol: 'PROPIETARIO',
      csrf_token: 'csrf-e2e-token',
    });
  }
  return null;
}

function handlePhase8AuthRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/auth/forgot-password' && method === 'POST') {
    return handleForgotPassword(body, state);
  }
  if (path === '/api/auth/reset-password' && method === 'POST') {
    return handleResetPassword(body, state);
  }
  if (path === '/api/auth/change-password' && method === 'POST') {
    return withActive(state, (user) => handleChangePassword(user, body, state));
  }
  if (path === '/api/auth/unidad-activa' && method === 'PUT') {
    return withActive(state, (user) => handleSwitchActiveUnit(user, body, state));
  }
  return handleHito30AccountRoute(method, path, body, state);
}

function handleAuthRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/auth/me' && method === 'GET') {
    return state.currentUser
      ? jsonResp(200, state.currentUser)
      : jsonResp(401, { detail: 'No autenticado' });
  }
  if (path === '/api/auth/login' && method === 'POST') return loginUser(body, state);
  if (path === '/api/auth/register' && method === 'POST') return registerUser(body, state);
  if (path === '/api/auth/logout' && method === 'POST') {
    state.currentUser = null;
    return jsonResp(200, { message: 'Sesión cerrada exitosamente.' });
  }
  return handlePhase8AuthRoute(method, path, body, state);
}

function handleComunicadosRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/comunicados/recientes' && method === 'GET') {
    return withActive(state, () => jsonResp(200, state.comunicados));
  }
  if (path === '/api/comunicados' && method === 'POST') {
    return withRoles(state, ROLES_SECRETARIA, () => {
      const created = {
        id: ++state.nextId,
        titulo: String(body.titulo ?? 'Comunicado'),
        contenido: String(body.contenido ?? ''),
        enlace_externo: (body.enlace_externo as string | null) ?? null,
        activo: true,
      };
      state.comunicados.unshift(created);
      return jsonResp(201, created);
    });
  }
  return null;
}

function getDailyRateResponse(state: CondominioMockState): HttpMockResponse {
  if (state.omitDailyRate) {
    return jsonResp(404, { detail: 'No hay tasa BCV registrada para hoy.' });
  }
  return jsonResp(200, { fecha: '2026-10-30', tasa_usd_ves: state.tasaUsdVes });
}

function getFinanceSummaryResponse(
  user: MockUserProfile,
  state: CondominioMockState,
): HttpMockResponse {
  if (state.omitResumen) {
    return jsonResp(503, { detail: 'Resumen financiero temporalmente no disponible.' });
  }
  const activeUnitId = user.unidad_activa_id ?? 1;
  const activeRecibo = state.recibos.find((r) => r.unidad_id === activeUnitId) ?? state.recibos[0];
  const parkingForUnit = state.estacionamientos.filter((e) => e.unidad_id === activeUnitId);
  const storageForUnit = state.maleteros.filter((m) => m.unidad_id === activeUnitId);
  const extraCharges = [...parkingForUnit, ...storageForUnit].reduce(
    (sum, item) => sum + Number(item.tarifa_fija_usd),
    0,
  );
  const baseDeuda = Number(activeRecibo?.saldo_usd ?? '0.00');
  const deudaTotal = (baseDeuda + extraCharges).toFixed(2);
  const filteredCobranza =
    user.unidades_ocupadas.length > 1
      ? state.recibos.filter((r) => r.unidad_id === activeUnitId)
      : state.recibos;
  return jsonResp(200, {
    deuda_total_usd: deudaTotal,
    total_egresos_usd: '450.00',
    gastos_por_categoria: { 'Bombas de Agua': '250.00', Vigilancia: '200.00' },
    estado_cobranza: filteredCobranza,
    complementos_activos: {
      estacionamientos: parkingForUnit,
      maleteros: storageForUnit,
    },
  });
}

function handleFinanceCore(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/finanzas/tasa' && method === 'GET') {
    return withActive(state, () => getDailyRateResponse(state));
  }
  if (path === '/api/finanzas/tasa' && method === 'POST') {
    return withRoles(state, ROLES_TESORERIA, () => {
      state.tasaUsdVes = String(body.tasa_usd_ves ?? state.tasaUsdVes);
      return jsonResp(201, {
        fecha: String(body.fecha ?? '2026-10-30'),
        tasa_usd_ves: state.tasaUsdVes,
      });
    });
  }
  if (path === '/api/finanzas/resumen' && method === 'GET') {
    return withActive(state, (user) => getFinanceSummaryResponse(user, state));
  }
  if (path === '/api/finanzas/egresos' && method === 'POST') {
    return withRoles(state, ROLES_TESORERIA, () =>
      jsonResp(201, { id: ++state.nextId, monto_usd: String(body.monto ?? '50.00') }),
    );
  }
  if (path === '/api/finanzas/cierre-mensual' && method === 'POST') {
    return withRoles(state, ROLES_TESORERIA, () => {
      state.closingActive = true;
      return jsonResp(200, {
        periodo: String(body.periodo ?? '2026-10'),
        estado: 'CERRADO',
      });
    });
  }
  return null;
}

function resolveUpdatedPago(pagoId: number, action: string, state: CondominioMockState): PagoState {
  const existing = state.pagos.find((p) => p.id === pagoId);
  state.pagos = state.pagos.filter((p) => p.id !== pagoId);
  const base: PagoState = existing ?? {
    id: pagoId,
    recibo_id: 1,
    usuario_id: 101,
    monto: '50.00',
    moneda: 'USD',
    monto_usd: '50.00',
    tasa_cambio: state.tasaUsdVes,
    metodo_pago: 'PAGO_MOVIL',
    numero_referencia: '123456',
    url_comprobante: null,
    estado: 'EN_REVISION',
  };
  return { ...base, estado: action === 'aprobar' ? 'APROBADO' : 'RECHAZADO' };
}

function reportPayment(
  user: MockUserProfile,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  if (state.closingActive) {
    return jsonResp(409, { detail: 'Periodo contable bloqueado por Candado Contable.' });
  }
  const monto = String(body.monto ?? '50.00');
  const moneda = String(body.moneda ?? 'USD');
  const pago: PagoState = {
    id: ++state.nextId,
    recibo_id: Number(body.recibo_id ?? 1),
    usuario_id: user.id,
    monto,
    moneda,
    monto_usd: moneda === 'USD' ? monto : '40.00',
    tasa_cambio: state.tasaUsdVes,
    metodo_pago: String(body.metodo_pago ?? 'PAGO_MOVIL'),
    numero_referencia: (body.numero_referencia as string | null) ?? null,
    url_comprobante: (body.url_comprobante as string | null) ?? null,
    estado: 'EN_REVISION',
  };
  state.pagos.push(pago);
  return jsonResp(201, pago);
}

function mutatePaymentStatus(
  pagoId: number,
  action: string,
  state: CondominioMockState,
): HttpMockResponse {
  const updated = resolveUpdatedPago(pagoId, action, state);
  if (action === 'aprobar' && state.recibos[0]) {
    state.recibos[0].estado = 'PAGADO';
    state.recibos[0].saldo_usd = '0.00';
  }
  return jsonResp(200, updated);
}

function handlePagosRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/pagos/revision' && method === 'GET') {
    return withRoles(state, ROLES_TESORERIA, () => jsonResp(200, state.pagos));
  }
  if (path === '/api/pagos/reportar' && method === 'POST') {
    return withActive(state, (user) => reportPayment(user, body, state));
  }
  const pagoMatch = /^\/api\/pagos\/(\d+)\/(aprobar|rechazar)$/.exec(path);
  if (pagoMatch && method === 'PUT') {
    return withRoles(state, ROLES_TESORERIA, () =>
      mutatePaymentStatus(Number(pagoMatch[1]), pagoMatch[2]!, state),
    );
  }
  return null;
}

function handleFondosRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/finanzas/fondos' && method === 'GET') {
    return withActive(state, () => jsonResp(200, state.fondos));
  }
  if (path === '/api/finanzas/fondos' && method === 'POST') {
    return withRoles(state, ROLES_TESORERIA, () => {
      const created = {
        id: ++state.nextId,
        nombre: String(body.nombre ?? 'Fondo Especial'),
        tipo: String(body.tipo ?? 'ESPECIAL'),
        porcentaje_recargo: String(body.porcentaje_recargo ?? '5.00'),
        saldo_actual_usd: '0.00',
        es_activo: true,
      };
      state.fondos.push(created);
      return jsonResp(201, created);
    });
  }
  return null;
}

function buildComplementItemsForReceipt(
  reciboId: number,
  unidadId: number,
  state: CondominioMockState,
): {
  items: Array<{
    id: number;
    recibo_id: number;
    tipo_item: string;
    descripcion: string;
    monto_usd: string;
  }>;
  extraTotal: number;
  estacionamientos: PuestoComplementoState[];
  maleteros: PuestoComplementoState[];
} {
  const estacionamientos = state.estacionamientos.filter((e) => e.unidad_id === unidadId);
  const maleteros = state.maleteros.filter((m) => m.unidad_id === unidadId);
  const items: Array<{
    id: number;
    recibo_id: number;
    tipo_item: string;
    descripcion: string;
    monto_usd: string;
  }> = [];
  let nextItemId = 10;
  let extraTotal = 0;
  for (const est of estacionamientos) {
    const fee = Number(est.tarifa_fija_usd);
    if (fee > 0) {
      extraTotal += fee;
      items.push({
        id: nextItemId++,
        recibo_id: reciboId,
        tipo_item: 'ESTACIONAMIENTO',
        descripcion: `Estacionamiento ${est.codigo} (${est.ubicacion})`,
        monto_usd: fee.toFixed(2),
      });
    }
  }
  for (const mal of maleteros) {
    const fee = Number(mal.tarifa_fija_usd);
    if (fee > 0) {
      extraTotal += fee;
      items.push({
        id: nextItemId++,
        recibo_id: reciboId,
        tipo_item: 'MALETERO',
        descripcion: `Maletero ${mal.codigo} (${mal.ubicacion})`,
        monto_usd: fee.toFixed(2),
      });
    }
  }
  return { items, extraTotal, estacionamientos, maleteros };
}

function buildReciboDesglose(reciboId: number, state: CondominioMockState): HttpMockResponse {
  const recibo = state.recibos.find((r) => r.recibo_id === reciboId) ?? state.recibos[0];
  const unidadId = recibo?.unidad_id ?? 1;
  const ident = state.unidades.find((u) => u.id === unidadId)?.identificador ?? 'A-101';
  const comp = buildComplementItemsForReceipt(reciboId, unidadId, state);
  const baseMonto = Number(recibo?.monto_usd ?? '50.00');
  const montoTotal = (baseMonto + comp.extraTotal).toFixed(2);
  const saldoPendiente = (Math.max(0, baseMonto - 5) + comp.extraTotal).toFixed(2);
  return jsonResp(200, {
    recibo_id: reciboId,
    unidad_id: unidadId,
    identificador_unidad: ident,
    alicuota_aplicada: '10.0000',
    periodo: recibo?.periodo ?? '2026-10',
    monto_usd: montoTotal,
    monto_pagado_usd: '5.00',
    saldo_pendiente_usd: saldoPendiente,
    credito_descontado_usd: '5.00',
    estado: recibo?.estado ?? 'PENDIENTE',
    bloqueado: state.closingActive,
    estacionamientos: comp.estacionamientos,
    maleteros: comp.maleteros,
    items: [
      {
        id: 1,
        recibo_id: reciboId,
        tipo_item: 'GASTO_COMUN',
        descripcion: 'Mantenimiento Bombas',
        monto_usd: (baseMonto + 5).toFixed(2),
      },
      {
        id: 2,
        recibo_id: reciboId,
        tipo_item: 'ABONO_CREDITO_PREVIO',
        descripcion: 'Saldo previo',
        monto_usd: '-5.00',
      },
      ...comp.items,
    ],
  });
}

function emitSolvencyCertificate(
  uid: number,
  user: MockUserProfile,
  state: CondominioMockState,
): HttpMockResponse {
  const ident = state.unidades.find((u) => u.id === uid)?.identificador ?? 'A-101';
  const folio = `SOLV-202610-000${uid}-ABCD`;
  const firma = 'hmac_sha256_solvencia_e2e_sig_001122';
  const estacionamientos = state.estacionamientos.filter((e) => e.unidad_id === uid);
  const maleteros = state.maleteros.filter((m) => m.unidad_id === uid);
  const cert: CertificadoSolvenciaState = {
    id: ++state.nextId,
    jti: `jti-solv-e2e-${uid}`,
    folio,
    unidad_id: uid,
    identificador_unidad: ident,
    emitido_por_id: user.id,
    fecha_emision: '2026-10-30T12:00:00Z',
    fecha_vencimiento: '2026-11-30',
    deuda_verificada_usd: '0.00',
    firma_hmac: firma,
    qr_token: `${folio}.${firma}`,
  };
  state.certificadosSolvencia.push(cert);
  return jsonResp(201, {
    ...cert,
    estacionamientos,
    maleteros,
  });
}

function canAccessUnitResource(user: MockUserProfile, unidadId: number): boolean {
  if (ROLES_TESORERIA.includes(user.rol)) return true;
  if (user.unidad_activa_id === unidadId) return true;
  return user.unidades_ocupadas.some((u) => u.id === unidadId);
}

function downloadReciboPdf(
  reciboId: number,
  user: MockUserProfile,
  state: CondominioMockState,
): HttpMockResponse {
  if (state.forcePdfErrorStatus) {
    return jsonResp(state.forcePdfErrorStatus, { detail: 'No se pudo generar el PDF del recibo.' });
  }
  const recibo = state.recibos.find((r) => r.recibo_id === reciboId);
  if (!recibo) {
    return jsonResp(404, { detail: 'Recibo no encontrado.' });
  }
  if (!canAccessUnitResource(user, recibo.unidad_id)) {
    return jsonResp(403, { detail: 'No tiene permisos para descargar este recibo.' });
  }
  const estado = state.closingActive ? 'OFICIAL' : 'PRELIMINAR';
  state.pdfDownloads.push({ kind: 'recibo', resourceId: reciboId, estado });
  return pdfResp(
    `recibo_${reciboId}_${estado}.pdf`,
    `RECIBO ${estado} #${reciboId}`,
    `Unidad ${recibo.unidad_id} Periodo ${recibo.periodo} Monto ${recibo.monto_usd} USD`,
  );
}

function downloadSolvenciaPdf(
  certId: number,
  user: MockUserProfile,
  state: CondominioMockState,
): HttpMockResponse {
  if (state.forcePdfErrorStatus) {
    return jsonResp(state.forcePdfErrorStatus, {
      detail: 'No se pudo generar el PDF de solvencia.',
    });
  }
  const cert = state.certificadosSolvencia.find((c) => c.id === certId);
  if (!cert) {
    return jsonResp(404, { detail: 'Certificado de solvencia no encontrado.' });
  }
  if (!canAccessUnitResource(user, cert.unidad_id)) {
    return jsonResp(403, { detail: 'No tiene permisos para descargar este certificado.' });
  }
  state.pdfDownloads.push({ kind: 'solvencia', resourceId: certId, estado: 'SOLVENCIA' });
  return pdfResp(
    `solvencia_${cert.folio}.pdf`,
    `SOLVENCIA ${cert.folio}`,
    `Unidad ${cert.identificador_unidad} Deuda ${cert.deuda_verificada_usd} USD`,
  );
}

function resendPdfDocument(
  kind: 'recibo-pdf' | 'solvencia-pdf',
  resourceId: number,
  user: MockUserProfile,
  state: CondominioMockState,
): HttpMockResponse {
  if (state.forceResendErrorStatus) {
    return jsonResp(state.forceResendErrorStatus, {
      detail: 'Error al encolar el envío SMTP del documento.',
    });
  }
  const unidadId =
    kind === 'recibo-pdf'
      ? state.recibos.find((r) => r.recibo_id === resourceId)?.unidad_id
      : state.certificadosSolvencia.find((c) => c.id === resourceId)?.unidad_id;
  if (unidadId === undefined) {
    return jsonResp(404, { detail: 'Documento no encontrado para reenvío.' });
  }
  if (!canAccessUnitResource(user, unidadId)) {
    return jsonResp(403, { detail: 'No tiene permisos para reenviar este documento.' });
  }
  state.smtpDispatches.push({ kind, target: user.correo, resourceId });
  return jsonResp(200, {
    mensaje: 'Documento PDF encolado para envío por correo SMTP.',
    estado: 'ENCOLADO',
  });
}

function handleBillingPdfAndResend(
  method: string,
  path: string,
  state: CondominioMockState,
): HttpMockResponse | null {
  const reciboPdfMatch = /^\/api\/finanzas\/recibos\/(\d+)\/pdf$/.exec(path);
  if (reciboPdfMatch && method === 'GET') {
    return withActive(state, (user) => downloadReciboPdf(Number(reciboPdfMatch[1]), user, state));
  }
  const reciboResendMatch = /^\/api\/finanzas\/recibos\/(\d+)\/reenviar-pdf$/.exec(path);
  if (reciboResendMatch && method === 'POST') {
    return withActive(state, (user) =>
      resendPdfDocument('recibo-pdf', Number(reciboResendMatch[1]), user, state),
    );
  }
  const solvPdfMatch = /^\/api\/finanzas\/solvencia\/(\d+)\/pdf$/.exec(path);
  if (solvPdfMatch && method === 'GET') {
    return withActive(state, (user) => downloadSolvenciaPdf(Number(solvPdfMatch[1]), user, state));
  }
  const solvResendMatch = /^\/api\/finanzas\/solvencia\/(\d+)\/reenviar-pdf$/.exec(path);
  if (solvResendMatch && method === 'POST') {
    return withActive(state, (user) =>
      resendPdfDocument('solvencia-pdf', Number(solvResendMatch[1]), user, state),
    );
  }
  return null;
}

function handleBillingAndSolvency(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  const pdfOrResend = handleBillingPdfAndResend(method, path, state);
  if (pdfOrResend) return pdfOrResend;
  if (path === '/api/finanzas/facturar-periodo' && method === 'POST') {
    return withRoles(state, ROLES_TESORERIA, () =>
      jsonResp(201, {
        periodo: String(body.periodo ?? '2026-10'),
        modalidad: String(body.modalidad ?? 'ALICUOTA'),
        recibos_emitidos: state.unidades.length,
        total_egresos_comunes_usd: '100.00',
        recargo_fondo_reserva_usd: '10.00',
        cuota_extraordinaria_total_usd: '0.00',
        total_facturado_bruto_usd: '110.00',
        total_credito_descontado_usd: '10.00',
        total_facturado_neto_usd: '100.00',
        superavit_conciliado_fondo_usd: '0.00',
      }),
    );
  }
  const desgloseMatch = /^\/api\/finanzas\/recibos\/(\d+)\/desglose$/.exec(path);
  if (desgloseMatch && method === 'GET') {
    return withActive(state, () => buildReciboDesglose(Number(desgloseMatch[1]), state));
  }
  const solvEmitMatch = /^\/api\/finanzas\/solvencia\/(\d+)$/.exec(path);
  if (solvEmitMatch && method === 'POST') {
    return withActive(state, (user) =>
      emitSolvencyCertificate(Number(solvEmitMatch[1]), user, state),
    );
  }
  const solvVerifMatch = /^\/api\/finanzas\/solvencia\/verificar\/([^/]+)$/.exec(path);
  if (solvVerifMatch && method === 'GET') {
    return jsonResp(200, {
      valido: true,
      jti: 'jti-solv-e2e-1',
      folio: solvVerifMatch[1],
      unidad_id: 1,
      identificador_unidad: 'A-101',
      fecha_vencimiento: '2026-11-30',
      vigente: true,
      deuda_verificada_usd: '0.00',
      firma_hmac: 'hmac_sha256_solvencia_e2e_sig_001122',
    });
  }
  return null;
}

function generateStructureUnits(
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  const ids = Array.isArray(body.identificadores) ? (body.identificadores as string[]) : ['B-101'];
  const createdUnits = ids.map((identificador) => ({
    id: ++state.nextId,
    identificador,
    estructura_id: 2,
    alicuota: '10.0000',
    cuota_fija_usd: null,
    credito_disponible_usd: '0.00',
  }));
  state.unidades.push(...createdUnits);
  return jsonResp(201, {
    estructura_id: 2,
    nombre: String(body.nombre ?? 'Torre B'),
    tipo: String(body.tipo ?? 'TORRE'),
    unidades_creadas: createdUnits.length,
    unidades: createdUnits,
  });
}

function assignPendingUser(
  uid: number,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  const pending = state.usuariosPendientes.find((u) => u.id === uid) ?? PROFILES.FANTASMA;
  state.usuariosPendientes = state.usuariosPendientes.filter((u) => u.id !== uid);
  return jsonResp(200, {
    ...toPublicUserResponse(pending),
    id: uid,
    es_activo: true,
    rol: String(body.rol ?? 'PROPIETARIO') as ProfileKey,
  });
}

function listUnitsByRole(state: CondominioMockState): HttpMockResponse {
  const user = state.currentUser;
  const isActiveJunta = Boolean(user && user.es_activo && ROLES_JUNTA_LPH.includes(user.rol));
  if (isActiveJunta) {
    return jsonResp(200, state.unidades);
  }
  return jsonResp(
    200,
    state.unidades.map((u) => ({
      id: u.id,
      identificador: u.identificador,
      estructura_id: u.estructura_id,
    })),
  );
}

function validateComplementFields(body: Record<string, unknown>): string | null {
  const codigo = String(body.codigo ?? '').trim();
  const alicuota = Number(body.alicuota_adicional ?? 0);
  const tarifa = Number(body.tarifa_fija_usd ?? 0);
  if (!codigo || Number.isNaN(alicuota) || Number.isNaN(tarifa) || alicuota < 0 || tarifa < 0) {
    return 'El código es obligatorio y los montos/alícuotas deben ser >= 0.';
  }
  return null;
}

function createComplementItem(
  list: PuestoComplementoState[],
  isParking: boolean,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  const validationErr = validateComplementFields(body);
  if (validationErr) return jsonResp(422, { detail: validationErr });
  const codigo = String(body.codigo ?? '').trim();
  if (list.some((item) => item.codigo.toLowerCase() === codigo.toLowerCase())) {
    return jsonResp(409, { detail: `Ya existe un complemento con código ${codigo}.` });
  }
  const unidadId = body.unidad_id ? Number(body.unidad_id) : null;
  const unit = unidadId ? state.unidades.find((u) => u.id === unidadId) : undefined;
  if (unidadId !== null && !unit) {
    return jsonResp(404, { detail: 'Unidad asociada no encontrada.' });
  }
  const created: PuestoComplementoState = {
    id: ++state.nextId,
    condominio_id: 1,
    unidad_id: unidadId,
    identificador_unidad: unit?.identificador ?? null,
    codigo,
    ubicacion: String(body.ubicacion ?? 'Sotano 1'),
    ...(isParking ? { tipo: String(body.tipo ?? 'TECHADO') } : {}),
    alicuota_adicional: Number(body.alicuota_adicional ?? 0).toFixed(4),
    tarifa_fija_usd: Number(body.tarifa_fija_usd ?? 0).toFixed(2),
    activo: true,
  };
  list.push(created);
  return jsonResp(201, created);
}

function updateComplementItem(
  list: PuestoComplementoState[],
  itemId: number,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  const existing = list.find((item) => item.id === itemId);
  if (!existing) return jsonResp(404, { detail: 'Complemento no encontrado.' });
  const merged = {
    codigo: body.codigo ?? existing.codigo,
    alicuota_adicional: body.alicuota_adicional ?? existing.alicuota_adicional,
    tarifa_fija_usd: body.tarifa_fija_usd ?? existing.tarifa_fija_usd,
  };
  const validationErr = validateComplementFields(merged);
  if (validationErr) return jsonResp(422, { detail: validationErr });
  const newCodigo = String(merged.codigo).trim();
  if (list.some((i) => i.id !== itemId && i.codigo.toLowerCase() === newCodigo.toLowerCase())) {
    return jsonResp(409, { detail: `Código duplicado: ${newCodigo}` });
  }
  const unidadId =
    body.unidad_id === undefined
      ? existing.unidad_id
      : body.unidad_id
        ? Number(body.unidad_id)
        : null;
  const unit = unidadId !== null ? state.unidades.find((u) => u.id === unidadId) : undefined;
  if (unidadId !== null && !unit) {
    return jsonResp(404, { detail: 'Unidad asociada no encontrada.' });
  }
  existing.codigo = newCodigo;
  existing.ubicacion = String(body.ubicacion ?? existing.ubicacion);
  existing.unidad_id = unidadId;
  existing.identificador_unidad = unit?.identificador ?? null;
  existing.alicuota_adicional = Number(merged.alicuota_adicional).toFixed(4);
  existing.tarifa_fija_usd = Number(merged.tarifa_fija_usd).toFixed(2);
  return jsonResp(200, existing);
}

function deleteComplementItem(list: PuestoComplementoState[], itemId: number): HttpMockResponse {
  const idx = list.findIndex((item) => item.id === itemId);
  if (idx < 0) return jsonResp(404, { detail: 'Complemento no encontrado.' });
  list.splice(idx, 1);
  return jsonResp(200, { deleted: true, id: itemId });
}

function handleComplementosRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
  searchParams?: URLSearchParams,
): HttpMockResponse | null {
  if (path === '/api/estructura/complementos' && method === 'GET') {
    return withActive(state, () => {
      const uidRaw = searchParams?.get('unidad_id');
      const uid = uidRaw ? Number(uidRaw) : null;
      const filterFn = (i: PuestoComplementoState): boolean => uid === null || i.unidad_id === uid;
      return jsonResp(200, {
        puestos_estacionamiento: state.estacionamientos.filter(filterFn),
        maleteros: state.maleteros.filter(filterFn),
      });
    });
  }
  if (path === '/api/estructura/estacionamientos' && method === 'POST') {
    return withRoles(state, ROLES_DIRECTIVA, () =>
      createComplementItem(state.estacionamientos, true, body, state),
    );
  }
  if (path === '/api/estructura/maleteros' && method === 'POST') {
    return withRoles(state, ROLES_DIRECTIVA, () =>
      createComplementItem(state.maleteros, false, body, state),
    );
  }
  const itemMatch = /^\/api\/estructura\/(estacionamientos|maleteros)\/(\d+)$/.exec(path);
  if (!itemMatch) return null;
  const list = itemMatch[1] === 'estacionamientos' ? state.estacionamientos : state.maleteros;
  const itemId = Number(itemMatch[2]);
  if (method === 'PUT') {
    return withRoles(state, ROLES_DIRECTIVA, () => updateComplementItem(list, itemId, body, state));
  }
  if (method === 'DELETE') {
    return withRoles(state, ROLES_DIRECTIVA, () => deleteComplementItem(list, itemId));
  }
  return null;
}

function handleStructureRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
  searchParams?: URLSearchParams,
): HttpMockResponse | null {
  const complementResp = handleComplementosRoute(method, path, body, state, searchParams);
  if (complementResp) return complementResp;
  if (path === '/api/estructura/unidades' && method === 'GET') {
    return listUnitsByRole(state);
  }
  if (path === '/api/estructura/unidades/plantilla-csv' && method === 'GET') {
    return withRoles(state, ROLES_DIRECTIVA, () => ({
      status: 200,
      contentType: 'text/csv; charset=utf-8',
      rawTextBody:
        'estructura_nombre,estructura_tipo,identificador,alicuota,cuota_fija_usd,estacionamiento_codigos,estacionamiento_ubicacion,estacionamiento_tipo,estacionamiento_alicuota,estacionamiento_tarifa_usd,maletero_codigo\nTorre Norte,TORRE,A-101,5.0000,45.00,E-01|E-02,Sotano 1,TECHADO,0.2500,5.00,M-01\n',
      body: null,
    }));
  }
  if (path === '/api/estructura/unidades/importar-csv' && method === 'POST') {
    return withRoles(state, ROLES_DIRECTIVA, () =>
      jsonResp(200, {
        total_filas: 1,
        creados: 1,
        actualizados: 0,
        omitidos: 0,
        errores: 0,
        estacionamientos_creados: 1,
        maleteros_creados: 1,
        resultados: [
          {
            fila: 2,
            identificador: 'CSV-101',
            estado: 'CREADO',
            detalle: 'Unidad creado en Torre CSV.',
          },
        ],
      }),
    );
  }
  if (path === '/api/estructura/estructuras' && method === 'GET') {
    return withRoles(state, ROLES_DIRECTIVA, () => jsonResp(200, state.estructuras));
  }
  const coordsMatch = /^\/api\/estructura\/(\d+)\/coordenadas$/.exec(path);
  if (coordsMatch && method === 'PUT') {
    return withRoles(state, ROLES_DIRECTIVA, () => {
      const target = state.estructuras.find((e) => e.id === Number(coordsMatch[1]));
      if (!target) {
        return jsonResp(404, { detail: 'Estructura no encontrada.' });
      }
      target.latitud = body.latitud === null ? null : String(body.latitud);
      target.longitud = body.longitud === null ? null : String(body.longitud);
      return jsonResp(200, target);
    });
  }
  if (path === '/api/estructura/generar' && method === 'POST') {
    return withRoles(state, ROLES_DIRECTIVA, () => generateStructureUnits(body, state));
  }
  const alicuotaMatch = /^\/api\/estructura\/unidades\/(\d+)\/alicuota$/.exec(path);
  if (alicuotaMatch && method === 'PUT') {
    return withRoles(state, ROLES_ALICUOTA, () => {
      const unit =
        state.unidades.find((u) => u.id === Number(alicuotaMatch[1])) ?? state.unidades[0]!;
      unit.alicuota = String(body.alicuota ?? unit.alicuota);
      return jsonResp(200, unit);
    });
  }
  return null;
}

function assignTemporalPassword(
  targetId: number,
  actor: MockUserProfile,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  const pwd = String(body.password_temporal ?? '');
  if (pwd.length < 8 || pwd.length > 128) {
    return jsonResp(422, { detail: 'La contraseña temporal debe tener entre 8 y 128 caracteres.' });
  }
  const allUsers = [...Object.values(PROFILES), ...state.usuariosPendientes];
  const target = allUsers.find((u) => u.id === targetId);
  if (!target) {
    return jsonResp(404, { detail: 'Usuario no encontrado.' });
  }
  if (actor.rol === 'VICEPRESIDENTE' && target.rol === 'PRESIDENTE') {
    return jsonResp(403, {
      detail: 'Un Vicepresidente no puede asignar clave temporal al Presidente.',
    });
  }
  state.temporalPasswordsByUserId[targetId] = { password: pwd, debe_cambiar_password: true };
  state.activeSessionsRevokedForUserIds.push(targetId);
  return jsonResp(200, {
    usuario_id: targetId,
    debe_cambiar_password: true,
    mensaje: 'Contraseña temporal asignada y sesiones activas revocadas.',
  });
}

function handleHito29UsersRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/usuarios' && method === 'POST') {
    return withRoles(state, ROLES_DIRECTIVA, () =>
      jsonResp(201, {
        id: ++state.nextId,
        nombre: String(body.nombre ?? 'Usuario Directo'),
        cedula: String(body.cedula ?? 'V-29998877'),
        correo: String(body.correo ?? 'directo@condominio.test'),
        telefono: String(body.telefono ?? '+584141112233'),
        es_activo: true,
        rol: String(body.rol ?? 'PROPIETARIO'),
        debe_cambiar_password: true,
        unidad_activa_id: body.unidad_id ? Number(body.unidad_id) : null,
        password_temporal_generada: String(body.password_temporal ?? 'ClaveGen#2026A'),
      }),
    );
  }
  if (path === '/api/usuarios/plantilla-csv' && method === 'GET') {
    return withRoles(state, ROLES_DIRECTIVA, () => ({
      status: 200,
      contentType: 'text/csv; charset=utf-8',
      rawTextBody:
        'nombre,cedula,correo,telefono,rol,unidad_identificador,tipo_ocupante,puede_votar_asamblea,password_temporal\nAna Propietaria,V-12345678,ana.propietaria@condominio.test,+584141234567,PROPIETARIO,A-101,PROPIETARIO,true,\n',
      body: null,
    }));
  }
  if (path === '/api/usuarios/importar-csv' && method === 'POST') {
    return withRoles(state, ROLES_DIRECTIVA, () =>
      jsonResp(200, {
        total_filas: 1,
        creados: 1,
        errores: 0,
        resultados: [
          {
            fila: 2,
            identificador: 'csv.user@condominio.test',
            estado: 'CREADO',
            detalle: 'Usuario activado con rol PROPIETARIO.',
            usuario_id: ++state.nextId,
            password_temporal_generada: 'ClaveCsv#2026A',
          },
        ],
      }),
    );
  }
  return null;
}

function handleAdminRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
  searchParams?: URLSearchParams,
): HttpMockResponse | null {
  const structureResp = handleStructureRoute(method, path, body, state, searchParams);
  if (structureResp) return structureResp;
  const hito29Resp = handleHito29UsersRoute(method, path, body, state);
  if (hito29Resp) return hito29Resp;
  if ((path === '/api/usuarios' || path === '/api/usuarios/activos') && method === 'GET') {
    return withRoles(state, ROLES_DIRECTIVA, () =>
      jsonResp(
        200,
        Object.values(PROFILES)
          .filter((u) => u.es_activo && u.rol !== 'ADMINISTRADOR')
          .map(toPublicUserResponse),
      ),
    );
  }
  if (path === '/api/usuarios/pendientes' && method === 'GET') {
    return withRoles(state, ROLES_DIRECTIVA, () =>
      jsonResp(200, state.usuariosPendientes.map(toPublicUserResponse)),
    );
  }
  const reset2faMatch = /^\/api\/usuarios\/(\d+)\/reset-2fa$/.exec(path);
  if (reset2faMatch && method === 'POST') {
    return withRoles(state, ['ADMINISTRADOR', 'PRESIDENTE'], () =>
      jsonResp(200, { mensaje: 'Autenticación 2FA restablecida y sesiones activas revocadas.' }),
    );
  }
  const tempResetMatch = /^\/api\/usuarios\/(\d+)\/reset-password-temporal$/.exec(path);
  if (tempResetMatch && method === 'POST') {
    return withRoles(state, ROLES_DIRECTIVA, (user) =>
      assignTemporalPassword(Number(tempResetMatch[1]), user, body, state),
    );
  }
  const asignarMatch = /^\/api\/usuarios\/(\d+)\/asignar$/.exec(path);
  if (asignarMatch && method === 'PUT') {
    return withRoles(state, ROLES_DIRECTIVA, () =>
      assignPendingUser(Number(asignarMatch[1]), body, state),
    );
  }
  if (path === '/api/junta/cargos' && method === 'PUT') {
    return withRoles(state, ['ADMINISTRADOR', 'PRESIDENTE'], () =>
      jsonResp(200, {
        ...toPublicUserResponse(PROFILES.PROPIETARIO),
        id: Number(body.usuario_id ?? 101),
        rol: String(body.cargo ?? 'TESORERO'),
      }),
    );
  }
  return null;
}

function handleDiagnosticsRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
  searchParams: URLSearchParams,
): HttpMockResponse | null {
  if (path === '/api/sistema/configuracion/funciones' && method === 'GET') {
    return withActive(state, () => jsonResp(200, state.configuracionFunciones));
  }
  if (path === '/api/sistema/configuracion/funciones' && method === 'PUT') {
    return withRoles(state, ROLES_DIAGNOSTICO, () => {
      const incomingFlags = (body.funciones as Record<string, boolean> | undefined) ?? {};
      state.configuracionFunciones = {
        condominio_id: 1,
        funciones: { ...state.configuracionFunciones.funciones, ...incomingFlags },
        timeout_inactividad_admin_min: Number(body.timeout_inactividad_admin_min ?? 15),
        timeout_inactividad_residente_min: Number(body.timeout_inactividad_residente_min ?? 30),
        exigir_2fa_privilegiados: Boolean(body.exigir_2fa_privilegiados),
        actualizado_en: new Date().toISOString(),
      };
      return jsonResp(200, state.configuracionFunciones);
    });
  }
  if (path === '/api/sistema/diagnostico/ui-eventos' && method === 'POST') {
    return withActive(state, (user) => {
      state.diagnosticUiEvents.unshift({
        ...body,
        reportado_por: user.correo,
        rol_origen: user.rol,
      });
      state.diagnosticUiEvents = state.diagnosticUiEvents.slice(0, 500);
      return jsonResp(200, {
        registrado: true,
        total_en_buffer: state.diagnosticUiEvents.length,
      });
    });
  }
  if (path === '/api/sistema/diagnostico/resumen' && method === 'GET') {
    return withRoles(state, ROLES_DIAGNOSTICO, () => {
      const limite = Math.max(50, Math.min(2000, Number(searchParams.get('lineas') ?? 500)));
      return jsonResp(200, {
        estado_general: 'HEALTHY',
        version: '1.3.1',
        entorno: 'e2e_mock',
        condominio_id: 1,
        generado_en: '2026-11-28T15:00:00Z',
        limite_lineas: limite,
        componentes: [
          {
            componente: 'api',
            nombre: 'API FastAPI',
            estado: 'healthy',
            detectado: true,
            latencia_ms: 0.3,
            detalle: 'v1.3.1 · Python 3.13 · e2e_mock',
            lineas_disponibles: 18,
          },
          {
            componente: 'worker',
            nombre: 'Worker Asíncrono (SMTP/AVIF/LPH)',
            estado: 'healthy',
            detectado: true,
            latencia_ms: null,
            detalle: 'Latido hace 3s · tareas_ok=True · colas=0 · dlq=0.',
            lineas_disponibles: 12,
          },
          {
            componente: 'postgres',
            nombre: 'Base de Datos (PostgreSQL 17)',
            estado: 'healthy',
            detectado: true,
            latencia_ms: 1.9,
            detalle: 'Motor activo (postgresql) respondió SELECT 1 correctamente.',
            lineas_disponibles: null,
          },
          {
            componente: 'keydb',
            nombre: 'KeyDB (Caché, Pub/Sub y Colas)',
            estado: 'healthy',
            detectado: true,
            latencia_ms: 0.8,
            detalle: 'PING respondido correctamente por KeyDB.',
            lineas_disponibles: null,
          },
          {
            componente: 'minio',
            nombre: 'Almacenamiento MinIO S3',
            estado: 'healthy',
            detectado: true,
            latencia_ms: 2.1,
            detalle: 'Sonda HTTP 200 OK.',
            lineas_disponibles: null,
          },
          {
            componente: 'frontend_nginx',
            nombre: 'Frontend SPA / Nginx',
            estado: 'healthy',
            detectado: true,
            latencia_ms: 0.6,
            detalle: 'Sonda HTTP 200 OK.',
            lineas_disponibles: state.diagnosticUiEvents.length,
          },
        ],
        conteo_lineas_api: 18,
        conteo_lineas_worker: 12,
        conteo_eventos_frontend: state.diagnosticUiEvents.length,
        logs_api_recientes: [
          '2026-11-28T15:00:00Z [INFO] condominio.diagnostico: Colector circular INFO+ de API inicializado.',
        ],
        logs_worker_recientes: [
          '2026-11-28T15:00:01Z [INFO] condominio.worker: Supervisor QA-HEALTH-01 saludable.',
        ],
        eventos_frontend_recientes: state.diagnosticUiEvents.slice(0, 50),
      });
    });
  }
  if (path === '/api/sistema/diagnostico/paquete' && method === 'POST') {
    return withRoles(state, ROLES_DIAGNOSTICO, () => {
      const formato = body.formato === 'tar.gz' ? 'tar.gz' : 'zip';
      const contentType = formato === 'tar.gz' ? 'application/gzip' : 'application/zip';
      const payloadBase64 = btoa('PK\x03\x04E2E-CONDOMINIO-BUNDLE');
      return jsonResp(200, {
        filename: `condominio-soporte-diagnostico-20261128-150000.${formato}`,
        formato,
        content_type: contentType,
        tamano_bytes: 25,
        secretos_redactados: 2,
        archivos_incluidos: [
          'metadata.json',
          'components/components_status.json',
          'backend/api_logs.log',
          'worker/worker_logs.log',
          'frontend/ui_logs.json',
        ],
        generado_en: '2026-11-28T15:00:00Z',
        paquete_base64: payloadBase64,
      });
    });
  }
  return null;
}

function handleIncidenciasRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/incidencias/abiertas' && method === 'GET') {
    return withActive(state, () => jsonResp(200, state.incidencias));
  }
  if (path === '/api/incidencias/crear' && method === 'POST') {
    return withActive(state, (user) => {
      const created = {
        id: ++state.nextId,
        usuario_creador_id: user.id,
        area: String(body.area ?? 'Bombas de Agua'),
        descripcion: String(body.descripcion ?? 'Falla reportada'),
        url_foto: (body.url_foto as string | null) ?? null,
        estado: 'ABIERTO',
        adhesiones_count: 1,
      };
      state.incidencias.unshift(created);
      return jsonResp(201, created);
    });
  }
  const adherirMatch = /^\/api\/incidencias\/(\d+)\/adherir$/.exec(path);
  if (adherirMatch && method === 'POST') {
    return withActive(state, () => {
      const id = Number(adherirMatch[1]);
      const item = state.incidencias.find((i) => i.id === id) ?? state.incidencias[0]!;
      item.adhesiones_count += 1;
      return jsonResp(200, item);
    });
  }
  return null;
}

function handleTareasRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/tareas/diarias' && method === 'GET') {
    return withActive(state, () => jsonResp(200, state.tareas));
  }
  if (path === '/api/tareas/plantillas' && method === 'POST') {
    return withRoles(state, ROLES_DIRECTIVA, () =>
      jsonResp(201, {
        id: ++state.nextId,
        titulo: String(body.titulo ?? 'Rutina de mantenimiento'),
        area: String(body.area ?? 'General'),
        frecuencia: String(body.frecuencia ?? 'DIARIA'),
        activa: true,
      }),
    );
  }
  if (path === '/api/tareas/diarias' && method === 'POST') {
    return withRoles(state, ROLES_TAREAS_DIARIAS, () => {
      const created = {
        id: ++state.nextId,
        plantilla_id: null,
        incidencia_id: (body.incidencia_id as number | null) ?? null,
        titulo: String(body.titulo ?? 'Tarea puntual'),
        area: String(body.area ?? 'General'),
        fecha: '2026-10-30',
        completada: false,
        url_evidencia: null,
      };
      state.tareas.push(created);
      return jsonResp(201, created);
    });
  }
  if (path === '/api/tareas/generar-diarias' && method === 'POST') {
    return withRoles(state, ROLES_TAREAS_DIARIAS, () => jsonResp(200, { tareas_generadas: 1 }));
  }
  const tareaMatch = /^\/api\/tareas\/(\d+)\/completar$/.exec(path);
  if (tareaMatch && method === 'PUT') {
    return withRoles(state, ROLES_CONSERJERIA, () => {
      const tarea = state.tareas.find((t) => t.id === Number(tareaMatch[1])) ?? state.tareas[0]!;
      tarea.completada = true;
      return jsonResp(200, tarea);
    });
  }
  return null;
}

function handleVocerosRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/voceros/galeria' && method === 'GET') {
    return withActive(state, () =>
      jsonResp(200, {
        periodo: '2026-10',
        fotos_usadas_mes: state.fotosVoceros.length,
        limite_mensual: 30,
        fotos: state.fotosVoceros,
      }),
    );
  }
  if (path === '/api/voceros/fotos' && method === 'POST') {
    return withRoles(state, ROLES_VOCERIA, (user) => {
      const foto = {
        id: ++state.nextId,
        usuario_id: user.id,
        periodo: String(body.periodo ?? '2026-10'),
        area: String(body.area ?? 'Cuarto de Bombas'),
        comentario: String(body.comentario ?? 'Sin novedades'),
        url_foto: String(body.url_foto ?? 'https://cdn.condominio.local/voceros/ok.avif'),
      };
      state.fotosVoceros.unshift(foto);
      return jsonResp(201, foto);
    });
  }
  return null;
}

function handleBitacoraRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/bitacora/historial' && method === 'GET') {
    return withActive(state, () => jsonResp(200, state.bitacora));
  }
  if (path === '/api/bitacora/acta' && method === 'POST') {
    return withRoles(state, ROLES_SECRETARIA, (user) => {
      const acta = {
        id: ++state.nextId,
        fecha: String(body.fecha ?? '2026-10-30'),
        hora: String(body.hora ?? '19:30'),
        ubicacion: String(body.ubicacion ?? 'Salon Social'),
        contenido: String(body.contenido ?? 'Acuerdo registrado'),
        autor_id: user.id,
      };
      state.bitacora.unshift(acta);
      return jsonResp(201, acta);
    });
  }
  return null;
}

function handleEvidenciasRoute(
  method: string,
  path: string,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/evidencias/subir' && method === 'POST') {
    return withActive(state, () =>
      jsonResp(202, {
        url: '/api/evidencias/comprobantes/mock.webp',
        mime_origen: 'image/png',
        formato_destino: 'webp',
        bytes_recibidos: 1024,
        estado: 'ENCOLADO',
      }),
    );
  }
  return null;
}

function handleTareasVocerosBitacoraRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  return (
    handleEvidenciasRoute(method, path, state) ??
    handleTareasRoute(method, path, body, state) ??
    handleVocerosRoute(method, path, body, state) ??
    handleBitacoraRoute(method, path, body, state)
  );
}

function castConsultationVote(
  consultaId: number,
  user: MockUserProfile,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  if (user.rol === 'INQUILINO') {
    return jsonResp(403, {
      detail:
        'Solo el propietario titular o un representante con poder registrado puede votar en Cartas Consulta.',
    });
  }
  const consulta = state.consultas.find((c) => c.id === consultaId) ?? state.consultas[0]!;
  const option =
    consulta.opciones.find((o) => o.id === Number(body.opcion_id)) ?? consulta.opciones[0]!;
  option.votos_cantidad += 1;
  option.alicuota_acumulada = '52.0000';
  consulta.total_votos += 1;
  consulta.participacion_alicuota = '52.0000';
  consulta.ya_voto_usuario = true;

  const unidadId = Number(body.unidad_id ?? user.unidad_activa_id ?? 1);
  const ident = state.unidades.find((u) => u.id === unidadId)?.identificador ?? 'A-101';
  const votoId = ++state.nextId;
  const fechaVoto = '2026-10-30T14:00:00Z';
  const jti = `jti-voto-e2e-${votoId}`;
  const firma = 'hmac_sha256_voto_emitido_e2e_009911';

  consulta.mi_voto = {
    voto_id: votoId,
    jti,
    unidad_id: unidadId,
    identificador_unidad: ident,
    opcion_id: option.id,
    opcion_etiqueta: option.etiqueta,
    alicuota_capturada: '10.0000',
    fecha_voto: fechaVoto,
    firma_hmac: firma,
  };

  return jsonResp(201, {
    voto_id: votoId,
    jti,
    consulta_id: consulta.id,
    titulo_consulta: consulta.titulo,
    unidad_id: unidadId,
    identificador_unidad: ident,
    usuario_id: user.id,
    opcion_id: option.id,
    opcion_etiqueta: option.etiqueta,
    alicuota_capturada: '10.0000',
    participacion_total_alicuota: consulta.participacion_alicuota,
    quorum_minimo_alicuota: consulta.quorum_minimo_alicuota,
    fecha_voto: fechaVoto,
    ip_hash: 'e2e_ip_hash_001',
    firma_hmac: firma,
    mensaje_verificacion: 'Voto ponderado registrado en urna inmutable.',
  });
}

function closeConsultation(consultaId: number, state: CondominioMockState): HttpMockResponse {
  const consulta = state.consultas.find((c) => c.id === consultaId) ?? state.consultas[0]!;
  consulta.estado = 'CERRADA_APROBADA';
  consulta.acta_bitacora_id = 301;
  return jsonResp(200, {
    consulta_id: consulta.id,
    titulo: consulta.titulo,
    estado: consulta.estado,
    regla_quorum: consulta.regla_quorum,
    quorum_minimo_alicuota: consulta.quorum_minimo_alicuota,
    participacion_alicuota: consulta.participacion_alicuota,
    alicuota_aprobatoria: consulta.alicuota_aprobatoria,
    total_votos: consulta.total_votos,
    acta_bitacora_id: 301,
    hash_global_escrutinio: 'sha256_escrutinio_e2e_001',
  });
}

function handleGovernanceRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/consultas' && method === 'GET') {
    return withActive(state, () => jsonResp(200, state.consultas));
  }
  const detailMatch = /^\/api\/consultas\/(\d+)$/.exec(path);
  if (detailMatch && method === 'GET') {
    return withActive(state, () => {
      const id = Number(detailMatch[1]);
      return jsonResp(200, state.consultas.find((c) => c.id === id) ?? state.consultas[0]);
    });
  }
  if (path === '/api/consultas' && method === 'POST') {
    return withRoles(state, ROLES_GOBERNANZA, (user) => {
      const created = {
        ...state.consultas[0]!,
        id: ++state.nextId,
        titulo: String(body.titulo ?? 'Nueva Carta Consulta'),
        estado: 'ABIERTA',
        participacion_alicuota: '0.0000',
        alicuota_aprobatoria: '0.0000',
        total_votos: 0,
        creada_por_id: user.id,
        ya_voto_usuario: false,
        mi_voto: null,
        acta_bitacora_id: null,
      };
      state.consultas.unshift(created);
      return jsonResp(201, created);
    });
  }
  const voteMatch = /^\/api\/consultas\/(\d+)\/votar$/.exec(path);
  if (voteMatch && method === 'POST') {
    return withActive(state, (user) =>
      castConsultationVote(Number(voteMatch[1]), user, body, state),
    );
  }
  const closeMatch = /^\/api\/consultas\/(\d+)\/cerrar$/.exec(path);
  if (closeMatch && method === 'POST') {
    return withRoles(state, ROLES_GOBERNANZA, () =>
      closeConsultation(Number(closeMatch[1]), state),
    );
  }
  return null;
}

function createVisitorPass(
  user: MockUserProfile,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  const id = ++state.nextId;
  const unidadId = Number(body.unidad_id ?? user.unidad_activa_id ?? 1);
  const ident = state.unidades.find((u) => u.id === unidadId)?.identificador ?? 'A-101';
  const firma = 'hmac_sha256_sig';
  const pase: PaseState = {
    id,
    jti: `jti-e2e-${id}`,
    unidad_id: unidadId,
    identificador_unidad: ident,
    creado_por_id: user.id,
    nombre_visitante: String(body.nombre_visitante ?? 'Visitante'),
    cedula_visitante: String(body.cedula_visitante ?? 'V-20000000'),
    placa_vehiculo: (body.placa_vehiculo as string | null) ?? null,
    modalidad: String(body.modalidad ?? 'UNICO_USO'),
    valido_desde: '2026-10-30T00:00:00Z',
    valido_hasta: '2026-12-31T23:59:00Z',
    estado: 'ACTIVO',
    usado_en: null,
    verificado_por_id: null,
    firma_hmac: firma,
    qr_token: `qr-e2e-${id}.${firma}`,
  };
  state.pases.unshift(pase);
  return jsonResp(201, pase);
}

function verifyVisitorQr(
  user: MockUserProfile,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  const pase = state.pases.find((p) => p.qr_token === String(body.qr_token ?? ''));
  if (!pase || pase.estado !== 'ACTIVO') {
    return jsonResp(409, { detail: 'Pase QR invalido, revocado o ya quemado (Anti-Replay).' });
  }
  const usadoEn = '2026-10-30T15:30:00Z';
  if (pase.modalidad === 'UNICO_USO') {
    pase.estado = 'USADO';
    pase.usado_en = usadoEn;
    pase.verificado_por_id = user.id;
  }
  return jsonResp(200, {
    autorizado: true,
    pase_id: pase.id,
    jti: pase.jti,
    unidad_id: pase.unidad_id,
    identificador_unidad: pase.identificador_unidad,
    nombre_visitante: pase.nombre_visitante,
    cedula_visitante: pase.cedula_visitante,
    placa_vehiculo: pase.placa_vehiculo,
    modalidad: pase.modalidad,
    estado: pase.estado,
    usado_en: usadoEn,
    verificado_por_id: user.id,
    mensaje: 'Ingreso autorizado en garita con proteccion Anti-Replay.',
  });
}

function handlePassesRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/accesos/pases/mios' && method === 'GET') {
    return withActive(state, (user) => {
      const items =
        user.unidades_ocupadas.length > 1
          ? state.pases.filter((p) => p.unidad_id === user.unidad_activa_id)
          : state.pases;
      return jsonResp(200, items);
    });
  }
  if (path === '/api/accesos/pases' && method === 'POST') {
    return withActive(state, (user) => createVisitorPass(user, body, state));
  }
  const revMatch = /^\/api\/accesos\/pases\/(\d+)$/.exec(path);
  if (revMatch && method === 'DELETE') {
    return withActive(state, () => {
      const pase = state.pases.find((p) => p.id === Number(revMatch[1])) ?? state.pases[0]!;
      pase.estado = 'REVOCADO';
      return jsonResp(200, pase);
    });
  }
  if (path === '/api/accesos/verificar-qr' && method === 'POST') {
    return withRoles(state, ROLES_GARITA, (user) => verifyVisitorQr(user, body, state));
  }
  return null;
}

function listParcelsForUser(user: MockUserProfile, state: CondominioMockState): HttpMockResponse {
  if (ROLES_PAQUETERIA.includes(user.rol)) {
    return jsonResp(200, state.paquetes);
  }
  return jsonResp(
    200,
    state.paquetes.filter((p) => p.unidad_id === user.unidad_activa_id),
  );
}

function deliverParcel(
  paqueteId: number,
  user: MockUserProfile,
  state: CondominioMockState,
): HttpMockResponse {
  const paq = state.paquetes.find((p) => p.id === paqueteId) ?? state.paquetes[0]!;
  if (!ROLES_PAQUETERIA.includes(user.rol) && paq.unidad_id !== user.unidad_activa_id) {
    return jsonResp(403, {
      detail:
        'Solo el conserje o el residente de la unidad destinataria pueden confirmar la entrega.',
    });
  }
  paq.estado = 'ENTREGADO';
  paq.fecha_entrega = '2026-10-30T16:00:00Z';
  paq.retirado_por_id = user.id;
  return jsonResp(200, paq);
}

function handleParcelsRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/paqueteria' && method === 'GET') {
    return withActive(state, (user) => listParcelsForUser(user, state));
  }
  if (path === '/api/paqueteria/registrar' && method === 'POST') {
    return withRoles(state, ROLES_PAQUETERIA, (user) => {
      const unidadId = Number(body.unidad_id ?? 1);
      const ident = state.unidades.find((u) => u.id === unidadId)?.identificador ?? 'A-101';
      const created = {
        id: ++state.nextId,
        unidad_id: unidadId,
        identificador_unidad: ident,
        recibido_por_id: user.id,
        empresa_envio: String(body.empresa_envio ?? 'ZOOM'),
        descripcion: String(body.descripcion ?? 'Paquete registrado'),
        url_foto_evidencia: (body.url_foto_evidencia as string | null) ?? null,
        estado: 'EN_GARITA',
        fecha_recepcion: '2026-10-30T10:00:00Z',
        fecha_entrega: null,
        retirado_por_id: null,
      };
      state.paquetes.unshift(created);
      return jsonResp(201, created);
    });
  }
  const pacMatch = /^\/api\/paqueteria\/(\d+)\/entregar$/.exec(path);
  if (pacMatch && method === 'PUT') {
    return withActive(state, (user) => deliverParcel(Number(pacMatch[1]), user, state));
  }
  return null;
}

function handleAmenitiesRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/reservas/areas' && method === 'GET') {
    return withActive(state, () => jsonResp(200, state.areasSociales));
  }
  if (path === '/api/reservas/areas' && method === 'POST') {
    return withRoles(state, ROLES_GESTION_AREAS, () => {
      const area = {
        id: ++state.nextId,
        nombre: String(body.nombre ?? 'Parrillera Norte'),
        aforo_maximo: Number(body.aforo_maximo ?? 30),
        costo_uso_usd: String(body.costo_uso_usd ?? '25.00'),
        deposito_garantia_usd: String(body.deposito_garantia_usd ?? '100.00'),
        requiere_solvencia_estricta: Boolean(body.requiere_solvencia_estricta ?? true),
        es_activa: true,
      };
      state.areasSociales.push(area);
      return jsonResp(201, area);
    });
  }
  return null;
}

function requestReservation(
  user: MockUserProfile,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  if (state.strictSolvencyBlock) {
    return jsonResp(403, {
      detail: 'Reserva bloqueada: la unidad debe estar solvente ($0.00 USD) para esta area.',
    });
  }
  const area =
    state.areasSociales.find((a) => a.id === Number(body.area_id)) ?? state.areasSociales[0]!;
  const unidadId = Number(body.unidad_id ?? user.unidad_activa_id ?? 1);
  const ident = state.unidades.find((u) => u.id === unidadId)?.identificador ?? 'A-101';
  const created: ReservaState = {
    id: ++state.nextId,
    area_id: area.id,
    nombre_area: area.nombre,
    unidad_id: unidadId,
    identificador_unidad: ident,
    solicitante_id: user.id,
    fecha_evento: String(body.fecha_evento ?? '2026-12-20'),
    motivo_evento: String(body.motivo_evento ?? 'Evento familiar'),
    estado: 'CONFIRMADA',
    tarea_inspeccion_id: 88,
    observaciones_inspeccion: null,
    creado_en: '2026-10-30T12:00:00Z',
  };
  state.reservas.unshift(created);
  return jsonResp(201, created);
}

function mutateReservation(
  id: number,
  action: string,
  user: MockUserProfile,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse {
  const reserva = state.reservas.find((r) => r.id === id) ?? state.reservas[0]!;
  if (action === 'cancelar') {
    if (!ROLES_CANCELACION_JUNTA.includes(user.rol) && reserva.solicitante_id !== user.id) {
      return jsonResp(403, { detail: 'No tiene permisos para cancelar esta reserva.' });
    }
    reserva.estado = 'CANCELADA';
    return jsonResp(200, reserva);
  }
  if (!ROLES_INSPECCION_RESERVA.includes(user.rol)) {
    return jsonResp(403, { detail: 'No tiene permisos para ejecutar esta acción.' });
  }
  reserva.estado = String(body.estado ?? 'FINALIZADA_SIN_DANOS');
  reserva.observaciones_inspeccion = String(body.observaciones_inspeccion ?? 'Sin novedades');
  return jsonResp(200, reserva);
}

function handleReservasRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
): HttpMockResponse | null {
  if (path === '/api/reservas' && method === 'GET') {
    return withActive(state, () => jsonResp(200, state.reservas));
  }
  if (path === '/api/reservas/solicitar' && method === 'POST') {
    return withActive(state, (user) => requestReservation(user, body, state));
  }
  const resMatch = /^\/api\/reservas\/(\d+)\/(inspeccionar|cancelar)$/.exec(path);
  if (resMatch && method === 'PUT') {
    return withActive(state, (user) =>
      mutateReservation(Number(resMatch[1]), resMatch[2]!, user, body, state),
    );
  }
  return null;
}

function dispatchMockRoute(
  method: string,
  path: string,
  body: Record<string, unknown>,
  state: CondominioMockState,
  searchParams: URLSearchParams,
): HttpMockResponse {
  const handlers = [
    handleAuthRoute,
    handleComunicadosRoute,
    handleFinanceCore,
    handlePagosRoute,
    handleFondosRoute,
    handleBillingAndSolvency,
    handleAdminRoute,
    handleDiagnosticsRoute,
    handleIncidenciasRoute,
    handleTareasVocerosBitacoraRoute,
    handleGovernanceRoute,
    handlePassesRoute,
    handleParcelsRoute,
    handleAmenitiesRoute,
    handleReservasRoute,
  ];
  for (const handler of handlers) {
    const response = handler(method, path, body, state, searchParams);
    if (response) return response;
  }
  return jsonResp(404, { detail: `Ruta no simulada en fixture: ${method} ${path}` });
}

function parseRequestBody(route: Route): Record<string, unknown> {
  let raw: string | null = null;
  try {
    raw = route.request().postData();
  } catch {
    return {};
  }
  if (!raw) return {};
  try {
    return JSON.parse(raw) as Record<string, unknown>;
  } catch {
    const params = new URLSearchParams(raw);
    return Object.fromEntries(params.entries());
  }
}

const TRANSPARENT_TILE_SVG =
  '<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"></svg>';

export async function installCondominioApiMock(
  page: Page,
  options: CondominioMockOptions = {},
): Promise<CondominioMockState> {
  await page.unroute('**/api/**');
  await page.unroute('https://*.tile.openstreetmap.org/**');
  await page.unroute('https://tile.openstreetmap.org/**');
  const state = createInitialState(options);
  await page.route('https://*.tile.openstreetmap.org/**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'image/svg+xml',
      body: TRANSPARENT_TILE_SVG,
    });
  });
  await page.route('https://tile.openstreetmap.org/**', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'image/svg+xml',
      body: TRANSPARENT_TILE_SVG,
    });
  });
  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const idempKey = request.headers()['idempotency-key'];
    if (idempKey) {
      state.capturedIdempotencyKeys.push(idempKey);
    }
    const body = parseRequestBody(route);
    const result = dispatchMockRoute(request.method(), url.pathname, body, state, url.searchParams);
    await route.fulfill({
      status: result.status,
      contentType: result.contentType ?? 'application/json',
      headers: result.headers,
      body: result.rawTextBody ?? JSON.stringify(result.body),
    });
  });
  return state;
}
