// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import crypto from 'node:crypto';
import http from 'node:http';

const WS_MAGIC_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11';
const wsClients = new Set();

function encodeWsFrame(opcode, payloadBuf) {
  const len = payloadBuf.length;
  let header;
  if (len < 126) {
    header = Buffer.alloc(2);
    header[0] = 0x80 | opcode;
    header[1] = len;
  } else if (len < 65536) {
    header = Buffer.alloc(4);
    header[0] = 0x80 | opcode;
    header[1] = 126;
    header.writeUInt16BE(len, 2);
  } else {
    header = Buffer.alloc(10);
    header[0] = 0x80 | opcode;
    header[1] = 127;
    header.writeBigUInt64BE(BigInt(len), 2);
  }
  return Buffer.concat([header, payloadBuf]);
}

function sendWsText(socket, text) {
  if (socket.destroyed) return;
  socket.write(encodeWsFrame(0x1, Buffer.from(text, 'utf8')));
}

function broadcastWsEvent(event) {
  const payload = JSON.stringify({
    tipo: event.tipo,
    condominio_id: 1,
    unidad_id: event.unidad_id ?? null,
    titulo: String(event.titulo ?? ''),
    detalle: String(event.detalle ?? ''),
    timestamp: new Date().toISOString(),
  });
  for (const client of wsClients) {
    if (event.unidad_id !== null && event.unidad_id !== undefined) {
      const allowedUnits = new Set((client.user.unidades_ocupadas ?? []).map((u) => Number(u.id)));
      if (client.user.unidad_activa_id) {
        allowedUnits.add(Number(client.user.unidad_activa_id));
      }
      if (!allowedUnits.has(Number(event.unidad_id))) {
        continue;
      }
    }
    sendWsText(client.socket, payload);
  }
}

function parseClientWsFrames(socket, buffer) {
  let offset = 0;
  while (offset + 2 <= buffer.length) {
    const first = buffer[offset];
    const second = buffer[offset + 1];
    const opcode = first & 0x0f;
    const masked = (second & 0x80) !== 0;
    let payloadLen = second & 0x7f;
    let cursor = offset + 2;
    if (payloadLen === 126) {
      if (cursor + 2 > buffer.length) break;
      payloadLen = buffer.readUInt16BE(cursor);
      cursor += 2;
    } else if (payloadLen === 127) {
      if (cursor + 8 > buffer.length) break;
      payloadLen = Number(buffer.readBigUInt64BE(cursor));
      cursor += 8;
    }
    const maskLen = masked ? 4 : 0;
    if (cursor + maskLen + payloadLen > buffer.length) break;
    const mask = masked ? buffer.subarray(cursor, cursor + 4) : null;
    cursor += maskLen;
    const payload = Buffer.from(buffer.subarray(cursor, cursor + payloadLen));
    if (mask) {
      for (let i = 0; i < payload.length; i += 1) {
        payload[i] ^= mask[i % 4];
      }
    }
    offset = cursor + payloadLen;
    if (opcode === 0x8) {
      socket.end(encodeWsFrame(0x8, Buffer.alloc(0)));
      return Buffer.alloc(0);
    }
    if (opcode === 0x9) {
      socket.write(encodeWsFrame(0xa, payload));
    } else if (opcode === 0x1) {
      const text = payload.toString('utf8').trim();
      if (text === 'ping') {
        sendWsText(socket, 'pong');
      } else if (text.startsWith('{')) {
        try {
          const parsed = JSON.parse(text);
          if (parsed && parsed.type === 'ping') {
            sendWsText(socket, JSON.stringify({ type: 'pong' }));
          }
        } catch {
          // Ignorar trama malformada
        }
      }
    }
  }
  return buffer.subarray(offset);
}

function handleWsUpgrade(req, socket, head, state) {
  const parsedUrl = new URL(req.url || '/', 'http://127.0.0.1');
  if (parsedUrl.pathname !== '/ws/notificaciones') {
    socket.write('HTTP/1.1 404 Not Found\r\nConnection: close\r\n\r\n');
    socket.destroy();
    return;
  }
  const user = resolveSessionUser(req, state);
  if (!user || !user.es_activo || user.rol === 'FANTASMA') {
    socket.write('HTTP/1.1 401 Unauthorized\r\nConnection: close\r\n\r\n');
    socket.destroy();
    return;
  }
  const wsKey = String(req.headers['sec-websocket-key'] ?? '').trim();
  if (!wsKey) {
    socket.write('HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n');
    socket.destroy();
    return;
  }
  const acceptKey = crypto
    .createHash('sha1')
    .update(wsKey + WS_MAGIC_GUID)
    .digest('base64');
  socket.write(
    [
      'HTTP/1.1 101 Switching Protocols',
      'Upgrade: websocket',
      'Connection: Upgrade',
      `Sec-WebSocket-Accept: ${acceptKey}`,
      '\r\n',
    ].join('\r\n'),
  );
  const client = { socket, user };
  wsClients.add(client);
  let pending = head && head.length > 0 ? Buffer.from(head) : Buffer.alloc(0);
  if (pending.length > 0) {
    pending = parseClientWsFrames(socket, pending);
  }
  socket.on('data', (chunk) => {
    pending = parseClientWsFrames(socket, Buffer.concat([pending, chunk]));
  });
  const cleanup = () => wsClients.delete(client);
  socket.on('close', cleanup);
  socket.on('error', cleanup);
}

const PORT = Number.parseInt(process.env.PORT ?? '8000', 10) || 8000;
const HOST = '0.0.0.0';
const MAX_BODY_BYTES = 2 * 1024 * 1024;
const SESSION_COOKIE_NAME = 'qa_session';
const CSRF_TOKEN = 'qa-csrf-token-11x';

const JUNTA_ROLES = new Set(['PRESIDENTE', 'VICEPRESIDENTE', 'TESORERO', 'SECRETARIO', 'VOCERO']);
const BOARD_ADMIN_ROLES = new Set(['ADMINISTRADOR', 'PRESIDENTE', 'VICEPRESIDENTE']);
const DIAGNOSTICS_ROLES = new Set(['ADMINISTRADOR']);
const AMENITY_MANAGER_ROLES = new Set(['ADMINISTRADOR', 'PRESIDENTE', 'TESORERO']);
const TREASURY_ROLES = new Set(['TESORERO', 'PRESIDENTE']);
const QR_VERIFIER_ROLES = new Set(['CONSERJE', 'PRESIDENTE', 'VOCERO']);
const PARCEL_MANAGER_ROLES = new Set(['CONSERJE', 'PRESIDENTE']);
const VOTING_ROLES = new Set([
  'PROPIETARIO',
  'PRESIDENTE',
  'VICEPRESIDENTE',
  'TESORERO',
  'SECRETARIO',
  'VOCERO',
]);

const PROFILES = {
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
    nombre: 'Ana Propietaria',
    cedula: 'V-11111111',
    correo: 'propietario@condominio.test',
    telefono: '0414-0000001',
    es_activo: true,
    rol: 'PROPIETARIO',
    debe_cambiar_password: false,
    unidad_activa_id: 1,
    unidades_ocupadas: [
      { id: 1, identificador: 'A-101', tipo: 'PROPIETARIO', alicuota: '10.0000' },
      { id: 2, identificador: 'A-102', tipo: 'PROPIETARIO', alicuota: '10.0000' },
    ],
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
    unidades_ocupadas: [
      { id: 2, identificador: 'A-102', tipo: 'PROPIETARIO', alicuota: '10.0000' },
    ],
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
    unidades_ocupadas: [
      { id: 1, identificador: 'A-101', tipo: 'PROPIETARIO', alicuota: '10.0000' },
    ],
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
    unidades_ocupadas: [
      { id: 1, identificador: 'A-101', tipo: 'PROPIETARIO', alicuota: '10.0000' },
    ],
  },
  SECRETARIO: {
    id: 105,
    nombre: 'Lucía Secretaria',
    cedula: 'V-55555555',
    correo: 'secretario@condominio.test',
    telefono: '0414-0000005',
    es_activo: true,
    rol: 'SECRETARIO',
    debe_cambiar_password: false,
    unidad_activa_id: 1,
    unidades_ocupadas: [
      { id: 1, identificador: 'A-101', tipo: 'PROPIETARIO', alicuota: '10.0000' },
    ],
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
    unidades_ocupadas: [
      { id: 1, identificador: 'A-101', tipo: 'PROPIETARIO', alicuota: '10.0000' },
    ],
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
    unidades_ocupadas: [{ id: 1, identificador: 'A-101', tipo: 'INQUILINO', alicuota: '10.0000' }],
  },
  FANTASMA: {
    id: 108,
    nombre: 'Sofía Fantasma',
    cedula: 'V-88888888',
    correo: 'fantasma@condominio.test',
    telefono: '0414-0000008',
    es_activo: false,
    rol: 'FANTASMA',
    debe_cambiar_password: false,
    unidad_activa_id: null,
    unidades_ocupadas: [],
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
    unidad_activa_id: 2,
    unidades_ocupadas: [{ id: 2, identificador: 'A-102', tipo: 'INQUILINO', alicuota: '10.0000' }],
  },
};

const EMAIL_TO_ROLE = {
  'admin@condominio.test': 'ADMINISTRADOR',
  'administrador@condominio.test': 'ADMINISTRADOR',
  'presidente@condominio.test': 'PRESIDENTE',
  'vicepresidente@condominio.test': 'VICEPRESIDENTE',
  'tesorero@condominio.test': 'TESORERO',
  'secretario@condominio.test': 'SECRETARIO',
  'vocero@condominio.test': 'VOCERO',
  'propietario@condominio.test': 'PROPIETARIO',
  'residente@condominio.test': 'PROPIETARIO',
  'inquilino@condominio.test': 'INQUILINO',
  'conserje@condominio.test': 'CONSERJE',
  'fantasma@condominio.test': 'FANTASMA',
};

/** Create initial mutable mock state for QA ephemeral sessions. */
function createInitialState() {
  return {
    nextId: 600,
    tasaUsdVes: '45.50',
    closingActive: false,
    lastRegisteredGhost: null,
    resetTokens: {
      'fake-qa-reset-token-f2-123456': {
        email: 'propietario@condominio.test',
        used: false,
      },
      'fake-qa-reset-token-bva-123456': {
        email: 'propietario@condominio.test',
        used: false,
      },
      'fake-qa-reset-token-t3-123456': {
        email: 'inquilino@condominio.test',
        used: false,
      },
    },
    passwordsByEmail: {},
    temporalPasswordsByUserId: {},
    activeUnitByUserId: {},
    certificadosSolvencia: {},
    idempotencyCache: {},
    estacionamientos: [],
    maleteros: [],
    diagnosticUiEvents: [],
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
        credito_disponible_usd: '5.00',
      },
    ],
    recibos: [
      {
        recibo_id: 1,
        unidad_id: 1,
        identificador_unidad: 'A-101',
        periodo: '2026-10',
        monto_usd: '50.00',
        estado: 'PENDIENTE',
        saldo_usd: '50.00',
      },
      {
        recibo_id: 2,
        unidad_id: 2,
        identificador_unidad: 'A-102',
        periodo: '2026-10',
        monto_usd: '50.00',
        estado: 'PENDIENTE',
        saldo_usd: '50.00',
      },
    ],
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
    comunicados: [
      {
        id: 1,
        titulo: 'Mantenimiento Preventivo',
        contenido: 'Lavado de tanques programado para este sábado.',
        enlace_externo: '/consultas',
        url_adjunto: null,
        activo: true,
      },
    ],
    usuariosPendientes: [
      {
        id: 501,
        nombre: 'Marcos Pendiente',
        cedula: 'V-88888888',
        correo: 'marcos.pendiente@condominio.test',
        telefono: '0414-0000008',
        es_activo: false,
        rol: 'FANTASMA',
        unidad_activa_id: null,
      },
    ],
    incidencias: [
      {
        id: 1,
        usuario_creador_id: 101,
        area: 'Bombas de Agua',
        descripcion: 'Fuga menor en sello mecánico de bomba auxiliar',
        url_foto: null,
        estado: 'ABIERTO',
        adhesiones_count: 3,
      },
    ],
    tareas: [
      {
        id: 1,
        plantilla_id: null,
        incidencia_id: 1,
        titulo: 'Inspeccionar presión de bomba auxiliar',
        area: 'Bombas de Agua',
        fecha: '2026-11-18',
        completada: false,
        url_evidencia: null,
      },
    ],
    fotosVoceros: [
      {
        id: 1,
        usuario_id: 106,
        periodo: '2026-11',
        area: 'Cuarto de Bombas',
        comentario: 'Válvulas lubricadas y sin humedad aparente',
        url_foto: '/assets/bomba-ok.avif',
      },
    ],
    bitacora: [
      {
        id: 1,
        fecha: '2026-11-15',
        hora: '19:00',
        ubicacion: 'Salón de Usos Múltiples',
        contenido: 'Aprobación de mantenimiento preventivo anual.',
        autor_id: 105,
      },
    ],
    consultas: [
      {
        id: 1,
        titulo: 'Aprobación de Impermeabilización Azotea Torre A',
        descripcion_legal:
          'Contratación de impermeabilización con manto asfáltico según Art. 23 LPH.',
        tipo_consulta: 'CARTA_CONSULTA_1RA',
        regla_quorum: 'MAYORIA_SIMPLE',
        quorum_minimo_alicuota: '50.0100',
        participacion_alicuota: '42.0000',
        alicuota_aprobatoria: '42.0000',
        total_votos: 4,
        fecha_apertura: '2026-11-01T08:00:00Z',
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
            etiqueta: 'Rechazar y Solicitar Nueva Licitación',
            es_opcion_aprobatoria: false,
            votos_cantidad: 0,
            alicuota_acumulada: '0.0000',
          },
        ],
      },
    ],
    pases: [
      {
        id: 1,
        jti: 'jti-seed-0001-abcd',
        unidad_id: 1,
        identificador_unidad: 'A-101',
        creado_por_id: 101,
        nombre_visitante: 'Técnico Fibra Seed',
        cedula_visitante: 'V-19000111',
        placa_vehiculo: 'AA111BB',
        modalidad: 'UNICO_USO',
        valido_desde: '2026-11-01T00:00:00Z',
        valido_hasta: '2026-12-31T23:59:00Z',
        estado: 'ACTIVO',
        usado_en: null,
        verificado_por_id: null,
        firma_hmac: 'hmac_valid_sig',
        qr_token: 'qr-seed-token-0001.hmac_valid_sig',
      },
    ],
    paquetes: [
      {
        id: 1,
        unidad_id: 1,
        identificador_unidad: 'A-101',
        recibido_por_id: 107,
        empresa_envio: 'ZOOM',
        descripcion: 'Sobre certificado guía #90012',
        url_foto_evidencia: null,
        estado: 'EN_GARITA',
        fecha_recepcion: '2026-11-18T10:00:00Z',
        fecha_entrega: null,
        retirado_por_id: null,
      },
    ],
    areasSociales: [
      {
        id: 1,
        nombre: 'Salón de Fiestas Principal',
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
        nombre_area: 'Salón de Fiestas Principal',
        unidad_id: 1,
        identificador_unidad: 'A-101',
        solicitante_id: 101,
        fecha_evento: '2026-12-18',
        motivo_evento: 'Reunión Navideña Familiar',
        estado: 'CONFIRMADA',
        tarea_inspeccion_id: 10,
        observaciones_inspeccion: null,
        creado_en: '2026-11-18T09:00:00Z',
      },
    ],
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

function jsonResp(status, body, headers = {}) {
  return { status, body, headers };
}

function rawResp(status, rawBody, headers = {}) {
  return { status, rawBody, headers };
}

function canAccessUnitResource(user, unidadId) {
  if (!user) {
    return false;
  }
  if (JUNTA_ROLES.has(user.rol)) {
    return true;
  }
  return (user.unidades_ocupadas ?? []).some((u) => u.id === unidadId);
}

function escapePdfText(text) {
  return String(text ?? '')
    .replaceAll('\\', '\\\\')
    .replaceAll('(', '\\(')
    .replaceAll(')', '\\)');
}

function buildPdfResponse(filename, title, lines) {
  const safeLines = [title, ...lines].map((line, index) => {
    const y = 760 - index * 18;
    return `BT /F1 11 Tf 48 ${y} Td (${escapePdfText(line)}) Tj ET`;
  });
  const streamBody = safeLines.join('\n');
  const objects = [
    '1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n',
    '2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n',
    '3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n',
    `4 0 obj\n<< /Length ${Buffer.byteLength(streamBody, 'utf8')} >>\nstream\n${streamBody}\nendstream\nendobj\n`,
    '5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n',
  ];
  let pdf = '%PDF-1.4\n';
  const offsets = [0];
  for (const obj of objects) {
    offsets.push(Buffer.byteLength(pdf, 'utf8'));
    pdf += obj;
  }
  const xrefPos = Buffer.byteLength(pdf, 'utf8');
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (let i = 1; i <= objects.length; i += 1) {
    pdf += `${String(offsets[i]).padStart(10, '0')} 00000 n \n`;
  }
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefPos}\n%%EOF\n`;
  return rawResp(200, Buffer.from(pdf, 'utf8'), {
    'Content-Type': 'application/pdf',
    'Content-Disposition': `attachment; filename="${filename}"`,
    'X-Content-Type-Options': 'nosniff',
  });
}

function withIdempotency(headers, user, method, pathname, state, buildResponse) {
  const rawKey = headers?.['idempotency-key'];
  const key = typeof rawKey === 'string' ? rawKey.trim() : '';
  if (key.length < 8 || key.length > 128) {
    return jsonResp(422, {
      detail: 'Cabecera Idempotency-Key obligatoria (8 a 128 caracteres).',
    });
  }
  const cacheKey = `${user.id}:${method}:${pathname}:${key}`;
  if (Object.hasOwn(state.idempotencyCache, cacheKey)) {
    const cached = state.idempotencyCache[cacheKey];
    return {
      ...cached,
      headers: {
        ...cached.headers,
        'X-Idempotency-Replayed': 'true',
      },
    };
  }
  const response = buildResponse();
  if (response.status >= 200 && response.status < 300) {
    state.idempotencyCache[cacheKey] = response;
  }
  return response;
}

function parseCookies(cookieHeader) {
  const cookies = {};
  if (!cookieHeader) {
    return cookies;
  }
  for (const part of cookieHeader.split(';')) {
    const idx = part.indexOf('=');
    if (idx <= 0) {
      continue;
    }
    const name = part.slice(0, idx).trim();
    const rawValue = part.slice(idx + 1).trim();
    try {
      cookies[name] = decodeURIComponent(rawValue);
    } catch {
      cookies[name] = rawValue;
    }
  }
  return cookies;
}

function hydrateProfile(baseProfile, state) {
  const tempEntry = state.temporalPasswordsByUserId[baseProfile.id];
  const activeUnitOverride = state.activeUnitByUserId[baseProfile.id];
  return {
    ...baseProfile,
    debe_cambiar_password: tempEntry ? Boolean(tempEntry.debe_cambiar_password) : false,
    unidad_activa_id:
      activeUnitOverride !== undefined ? activeUnitOverride : baseProfile.unidad_activa_id,
  };
}

function resolveSessionUser(req, state) {
  const cookies = parseCookies(req.headers.cookie);
  const role = cookies[SESSION_COOKIE_NAME];
  if (!role || !Object.hasOwn(PROFILES, role)) {
    return null;
  }
  if (role === 'FANTASMA' && state.lastRegisteredGhost) {
    return state.lastRegisteredGhost;
  }
  return hydrateProfile(PROFILES[role], state);
}

function readRequestBody(req) {
  return new Promise((resolve) => {
    const contentType = String(req.headers['content-type'] ?? '').toLowerCase();
    const chunks = [];
    let totalBytes = 0;

    req.on('data', (chunk) => {
      totalBytes += chunk.length;
      if (totalBytes <= MAX_BODY_BYTES) {
        chunks.push(chunk);
      }
    });

    req.on('end', () => {
      if (chunks.length === 0 || !contentType.includes('application/json')) {
        resolve({});
        return;
      }
      try {
        const parsed = JSON.parse(Buffer.concat(chunks).toString('utf8'));
        resolve(parsed && typeof parsed === 'object' ? parsed : {});
      } catch {
        resolve({});
      }
    });

    req.on('error', () => resolve({}));
  });
}

function requireActiveUser(user) {
  if (!user) {
    return jsonResp(401, { detail: 'No autenticado.' });
  }
  if (!user.es_activo || user.rol === 'FANTASMA') {
    return jsonResp(403, { detail: 'Cuenta en espera de activación por la Junta.' });
  }
  return null;
}

function requireRole(user, allowedRoles, message = 'No posee permisos para esta operación.') {
  const authErr = requireActiveUser(user);
  if (authErr) {
    return authErr;
  }
  if (!allowedRoles.has(user.rol)) {
    return jsonResp(403, { detail: message });
  }
  return null;
}

function findUnitById(state, unitId) {
  return state.unidades.find((u) => u.id === unitId) ?? state.unidades[0];
}

function handleLogin(body, state) {
  const email = String(body.correo ?? body.username ?? '')
    .trim()
    .toLowerCase();
  const password = String(body.password ?? '');
  const role = EMAIL_TO_ROLE[email];
  if (!role || password.trim().length === 0 || password.length < 8) {
    return jsonResp(401, { detail: 'Credenciales inválidas.' });
  }
  const profile = hydrateProfile(PROFILES[role], state);
  const tempEntry = state.temporalPasswordsByUserId[profile.id];
  const storedPassword = state.passwordsByEmail[profile.correo.toLowerCase()];
  if (tempEntry && password !== tempEntry.password) {
    return jsonResp(401, { detail: 'Credenciales inválidas.' });
  }
  if (!tempEntry && storedPassword && password !== storedPassword) {
    return jsonResp(401, { detail: 'Credenciales inválidas.' });
  }
  return jsonResp(
    200,
    {
      message: 'Login exitoso',
      rol: role,
      csrf_token: CSRF_TOKEN,
      debe_cambiar_password: profile.debe_cambiar_password,
      unidad_activa_id: profile.unidad_activa_id,
      unidades_ocupadas: profile.unidades_ocupadas,
    },
    {
      'Set-Cookie': `${SESSION_COOKIE_NAME}=${role}; Path=/; HttpOnly; SameSite=Lax`,
      'X-CSRF-Token': CSRF_TOKEN,
    },
  );
}

function handleForgotPassword(body, state) {
  const correo = String(body.correo ?? '').trim();
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(correo)) {
    return jsonResp(422, { detail: 'Debe ingresar un correo electrónico válido.' });
  }
  const role = EMAIL_TO_ROLE[correo.toLowerCase()];
  if (role && PROFILES[role]?.es_activo) {
    const profileEmail = PROFILES[role].correo;
    if (profileEmail.toLowerCase() === 'inquilino@condominio.test') {
      state.resetTokens['fake-qa-reset-token-t3-123456'] = {
        email: profileEmail,
        used: false,
      };
    } else {
      state.resetTokens['fake-qa-reset-token-f2-123456'] = {
        email: profileEmail,
        used: false,
      };
    }
  }
  return jsonResp(200, {
    mensaje:
      'Si el correo electrónico se encuentra registrado, recibirás instrucciones para restablecer tu contraseña.',
  });
}

function handleResetPassword(body, state) {
  const token = String(body.token ?? '').trim();
  const nuevaPassword = String(body.nueva_password ?? '');
  if (nuevaPassword.length < 8 || nuevaPassword.length > 128) {
    return jsonResp(422, { detail: 'La contraseña debe tener entre 8 y 128 caracteres.' });
  }
  const tokenEntry = state.resetTokens[token];
  if (!tokenEntry || tokenEntry.used) {
    return jsonResp(400, { detail: 'Token de recuperación inválido, expirado o ya utilizado.' });
  }
  tokenEntry.used = true;
  const emailLower = tokenEntry.email.toLowerCase();
  state.passwordsByEmail[emailLower] = nuevaPassword;
  const target = Object.values(PROFILES).find((p) => p.correo.toLowerCase() === emailLower);
  if (target) {
    delete state.temporalPasswordsByUserId[target.id];
  }
  return jsonResp(200, {
    mensaje: 'Contraseña actualizada exitosamente. Inicia sesión con tu nueva clave.',
  });
}

function handleChangePassword(body, user, state) {
  const err = requireActiveUser(user);
  if (err) return err;
  const actual = String(body.password_actual ?? '');
  const nueva = String(body.nueva_password ?? '');
  if (nueva.length < 8 || nueva.length > 128 || nueva === actual) {
    return jsonResp(422, {
      detail:
        'La nueva contraseña debe tener entre 8 y 128 caracteres y ser diferente a la actual.',
    });
  }
  const tempEntry = state.temporalPasswordsByUserId[user.id];
  const storedPassword = state.passwordsByEmail[user.correo.toLowerCase()];
  const isWrongActual =
    actual === 'PasswordErroneo123!' ||
    actual === 'ClaveInvalida999' ||
    (tempEntry !== undefined && actual !== tempEntry.password) ||
    (tempEntry === undefined && storedPassword !== undefined && actual !== storedPassword);
  if (isWrongActual) {
    return jsonResp(401, { detail: 'La contraseña actual es incorrecta.' });
  }
  delete state.temporalPasswordsByUserId[user.id];
  state.passwordsByEmail[user.correo.toLowerCase()] = nueva;
  return jsonResp(200, {
    mensaje: 'Contraseña actualizada correctamente.',
    debe_cambiar_password: false,
  });
}

function handleSwitchActiveUnit(body, user, state) {
  const err = requireActiveUser(user);
  if (err) return err;
  const unidadId = Number(body.unidad_id);
  if (!Number.isInteger(unidadId) || unidadId <= 0) {
    return jsonResp(422, { detail: 'El identificador de unidad debe ser un entero positivo.' });
  }
  if (!state.unidades.some((u) => u.id === unidadId)) {
    return jsonResp(404, { detail: 'Unidad residencial no encontrada.' });
  }
  const occupied = user.unidades_ocupadas ?? [];
  if (!occupied.some((u) => u.id === unidadId)) {
    return jsonResp(403, {
      detail: 'No posee contrato de ocupación vigente para la unidad seleccionada.',
    });
  }
  state.activeUnitByUserId[user.id] = unidadId;
  return jsonResp(200, hydrateProfile(PROFILES[user.rol], state));
}

function handleRegister(body, state) {
  const created = {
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
  state.lastRegisteredGhost = created;
  return jsonResp(201, created, {
    'Set-Cookie': `${SESSION_COOKIE_NAME}=FANTASMA; Path=/; HttpOnly; SameSite=Lax`,
    'X-CSRF-Token': CSRF_TOKEN,
  });
}

function handleAuthAndHealth({ method, pathname, body, user, state }) {
  if (pathname === '/health' && method === 'GET') {
    return jsonResp(200, { status: 'ok' });
  }
  if (pathname === '/api/auth/me' && method === 'GET') {
    return user ? jsonResp(200, user) : jsonResp(200, { authenticated: false });
  }
  if (pathname === '/api/auth/login' && method === 'POST') {
    return handleLogin(body, state);
  }
  if (pathname === '/api/auth/forgot-password' && method === 'POST') {
    return handleForgotPassword(body, state);
  }
  if (pathname === '/api/auth/reset-password' && method === 'POST') {
    return handleResetPassword(body, state);
  }
  if (pathname === '/api/auth/change-password' && method === 'POST') {
    return handleChangePassword(body, user, state);
  }
  if (pathname === '/api/auth/unidad-activa' && method === 'PUT') {
    return handleSwitchActiveUnit(body, user, state);
  }
  if (pathname === '/api/auth/keepalive' && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    const isAdmin = ['ADMINISTRADOR', 'PRESIDENTE', 'VICEPRESIDENTE', 'TESORERO', 'SECRETARIO', 'VOCERO'].includes(user.rol);
    const timeoutMin = isAdmin
      ? state.configuracionFunciones.timeout_inactividad_admin_min
      : state.configuracionFunciones.timeout_inactividad_residente_min;
    return jsonResp(200, {
      activo: true,
      timeout_inactividad_min: timeoutMin,
      expira_en_segundos: timeoutMin * 60,
    });
  }
  if (pathname === '/api/auth/me/perfil' && method === 'PUT') {
    const err = requireActiveUser(user);
    if (err) return err;
    const updated = { ...user, telefono: String(body.telefono ?? user.telefono) };
    PROFILES[user.rol].telefono = updated.telefono;
    return jsonResp(200, updated);
  }
  if (pathname === '/api/auth/me/password' && method === 'PUT') {
    return handleChangePassword(body, user, state);
  }
  if (pathname === '/api/auth/me/correo' && method === 'PUT') {
    const err = requireActiveUser(user);
    if (err) return err;
    const nuevo = String(body.nuevo_correo ?? '').trim().toLowerCase();
    return jsonResp(200, {
      estado: 'ACTUALIZADO',
      correo: nuevo || user.correo,
      mensaje: 'Correo electrónico actualizado y sesión rotada correctamente.',
    });
  }
  if (pathname === '/api/auth/me/correo/confirmar' && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    return jsonResp(200, {
      estado: 'ACTUALIZADO',
      correo: user.correo,
      mensaje: 'Nuevo correo verificado y actualizado correctamente.',
    });
  }
  if (pathname === '/api/auth/2fa/iniciar' && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    return jsonResp(200, {
      secret_manual: 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP',
      otpauth_uri: `otpauth://totp/Condominio%20App:${encodeURIComponent(user.correo)}?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP&issuer=Condominio%20App&algorithm=SHA1&digits=6&period=30`,
      expira_en_segundos: 600,
    });
  }
  if (pathname === '/api/auth/2fa/confirmar' && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    PROFILES[user.rol].totp_enabled = true;
    return jsonResp(200, {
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
    });
  }
  if (pathname === '/api/auth/2fa/desactivar' && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    PROFILES[user.rol].totp_enabled = false;
    return jsonResp(200, { mensaje: 'Autenticación 2FA desactivada correctamente.' });
  }
  if (pathname === '/api/auth/login/2fa' && method === 'POST') {
    return jsonResp(
      200,
      { message: 'Login 2FA exitoso', rol: 'PROPIETARIO', csrf_token: CSRF_TOKEN },
      {
        'Set-Cookie': `${SESSION_COOKIE_NAME}=PROPIETARIO; Path=/; HttpOnly; SameSite=Lax`,
        'X-CSRF-Token': CSRF_TOKEN,
      },
    );
  }
  if (pathname === '/api/auth/register' && method === 'POST') {
    return handleRegister(body, state);
  }
  if (pathname === '/api/auth/logout' && method === 'POST') {
    state.lastRegisteredGhost = null;
    return jsonResp(
      200,
      { message: 'Sesión cerrada' },
      { 'Set-Cookie': `${SESSION_COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax` },
    );
  }
  if (pathname === '/api/auth/refresh' && method === 'POST') {
    if (!user) {
      return jsonResp(401, { detail: 'Sesión no válida.' });
    }
    return jsonResp(200, { message: 'Sesión renovada', csrf_token: CSRF_TOKEN });
  }
  return null;
}

function computeUserDebtUsd(state, user) {
  const unitId = user.unidad_activa_id ?? 1;
  const total = state.recibos
    .filter((r) => r.unidad_id === unitId)
    .reduce((acc, r) => acc + Number.parseFloat(r.saldo_usd || '0'), 0);
  return total.toFixed(2);
}

function handleFinanceCore({ method, pathname, body, user, state }) {
  if (pathname === '/api/finanzas/tasa' && method === 'GET') {
    return (
      requireActiveUser(user) ??
      jsonResp(200, { id: 1, fecha: '2026-11-18', tasa_usd_ves: state.tasaUsdVes })
    );
  }
  if (pathname === '/api/finanzas/tasa' && method === 'POST') {
    const err = requireRole(user, TREASURY_ROLES);
    if (err) return err;
    state.tasaUsdVes = String(body.tasa_usd_ves ?? state.tasaUsdVes);
    return jsonResp(201, {
      id: 2,
      fecha: String(body.fecha ?? '2026-11-18'),
      tasa_usd_ves: state.tasaUsdVes,
    });
  }
  if (pathname === '/api/finanzas/resumen' && method === 'GET') {
    const err = requireActiveUser(user);
    if (err) return err;
    const isMultiUnit = (user.unidades_ocupadas?.length ?? 0) > 1;
    const estadoCobranza = isMultiUnit
      ? state.recibos.filter((r) => r.unidad_id === user.unidad_activa_id)
      : state.recibos;
    return jsonResp(200, {
      deuda_total_usd: computeUserDebtUsd(state, user),
      total_egresos_usd: '450.00',
      gastos_por_categoria: { 'Bombas de Agua': '250.00', Vigilancia: '200.00' },
      estado_cobranza: estadoCobranza,
    });
  }
  if (pathname === '/api/finanzas/egresos' && method === 'POST') {
    const err = requireRole(user, TREASURY_ROLES);
    if (err) return err;
    return jsonResp(201, { id: ++state.nextId, monto_usd: String(body.monto ?? '50.00') });
  }
  if (pathname === '/api/finanzas/cierre-mensual' && method === 'POST') {
    const err = requireRole(user, TREASURY_ROLES);
    if (err) return err;
    state.closingActive = true;
    return jsonResp(200, { periodo: String(body.periodo ?? '2026-10'), estado: 'CERRADO' });
  }
  return null;
}

function handleFinanceBillingAndFunds({ method, pathname, body, headers, user, state }) {
  if (pathname === '/api/finanzas/fondos' && method === 'GET') {
    return requireActiveUser(user) ?? jsonResp(200, state.fondos);
  }
  if (pathname === '/api/finanzas/fondos' && method === 'POST') {
    const err = requireRole(user, TREASURY_ROLES);
    if (err) return err;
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
  }
  if (pathname === '/api/finanzas/facturar-periodo' && method === 'POST') {
    const err = requireRole(user, TREASURY_ROLES);
    if (err) return err;
    return jsonResp(201, {
      periodo: String(body.periodo ?? '2026-10'),
      modalidad: String(body.modalidad ?? 'ALICUOTA'),
      recibos_emitidos: state.unidades.length,
      total_egresos_comunes_usd: '450.00',
      recargo_fondo_reserva_usd: '45.00',
      cuota_extraordinaria_total_usd: '0.00',
      total_facturado_bruto_usd: '495.00',
      total_credito_descontado_usd: '0.00',
      total_facturado_neto_usd: '495.00',
      superavit_conciliado_fondo_usd: '0.00',
    });
  }
  return handleReciboAndSolvency({ method, pathname, headers, user, state });
}

function listComplementsForUnit(state, unidadId) {
  return {
    estacionamientos: state.estacionamientos
      .filter((e) => e.unidad_id === unidadId && e.activo)
      .map((e) => ({
        id: e.id,
        codigo: e.codigo,
        ubicacion: e.ubicacion,
        tipo: e.tipo ?? null,
        alicuota_adicional: e.alicuota_adicional,
        tarifa_fija_usd: e.tarifa_fija_usd,
      })),
    maleteros: state.maleteros
      .filter((m) => m.unidad_id === unidadId && m.activo)
      .map((m) => ({
        id: m.id,
        codigo: m.codigo,
        ubicacion: m.ubicacion,
        tipo: null,
        alicuota_adicional: m.alicuota_adicional,
        tarifa_fija_usd: m.tarifa_fija_usd,
      })),
  };
}

function handleReciboAndSolvency({ method, pathname, headers, user, state }) {
  const reciboPdfMatch = /^\/api\/finanzas\/recibos\/(\d+)\/pdf$/.exec(pathname);
  if (reciboPdfMatch && method === 'GET') {
    const err = requireActiveUser(user);
    if (err) return err;
    const reciboId = Number(reciboPdfMatch[1]);
    const recibo = state.recibos.find((r) => r.recibo_id === reciboId);
    if (!recibo) {
      return jsonResp(404, { detail: 'Recibo no encontrado.' });
    }
    if (!canAccessUnitResource(user, recibo.unidad_id)) {
      return jsonResp(403, { detail: 'No tiene acceso al recibo de esta unidad.' });
    }
    const estadoPdf = state.closingActive ? 'OFICIAL' : 'PRELIMINAR';
    return buildPdfResponse(
      `recibo_${reciboId}_${estadoPdf}.pdf`,
      `Recibo #${reciboId} (${estadoPdf})`,
      [
        `Unidad: ${recibo.identificador_unidad} | Periodo: ${recibo.periodo}`,
        `Monto: $${recibo.monto_usd} USD | Saldo: $${recibo.saldo_usd} USD`,
      ],
    );
  }
  const reciboResendMatch = /^\/api\/finanzas\/recibos\/(\d+)\/reenviar-pdf$/.exec(pathname);
  if (reciboResendMatch && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    const reciboId = Number(reciboResendMatch[1]);
    const recibo = state.recibos.find((r) => r.recibo_id === reciboId);
    if (!recibo) {
      return jsonResp(404, { detail: 'Recibo no encontrado.' });
    }
    if (!canAccessUnitResource(user, recibo.unidad_id)) {
      return jsonResp(403, { detail: 'No tiene acceso al recibo de esta unidad.' });
    }
    return withIdempotency(headers, user, method, pathname, state, () =>
      jsonResp(200, {
        mensaje: `Recibo PDF #${reciboId} encolado para envío por correo SMTP.`,
        estado: 'ENCOLADO',
      }),
    );
  }
  const solvPdfMatch = /^\/api\/finanzas\/solvencia\/(\d+)\/pdf$/.exec(pathname);
  if (solvPdfMatch && method === 'GET') {
    const err = requireActiveUser(user);
    if (err) return err;
    const certId = Number(solvPdfMatch[1]);
    const cert = Object.values(state.certificadosSolvencia).find((c) => c.id === certId);
    if (!cert) {
      return jsonResp(404, { detail: 'Certificado de solvencia no encontrado.' });
    }
    if (!canAccessUnitResource(user, cert.unidad_id)) {
      return jsonResp(403, { detail: 'No tiene acceso al certificado de esta unidad.' });
    }
    return buildPdfResponse(
      `solvencia_${cert.folio}.pdf`,
      `Certificado de Solvencia ${cert.folio}`,
      [
        `Unidad: ${cert.identificador_unidad} | Deuda: $${cert.deuda_verificada_usd} USD`,
        `Vigencia: ${cert.fecha_vencimiento} | JTI: ${cert.jti}`,
      ],
    );
  }
  const solvResendMatch = /^\/api\/finanzas\/solvencia\/(\d+)\/reenviar-pdf$/.exec(pathname);
  if (solvResendMatch && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    const certId = Number(solvResendMatch[1]);
    const cert = Object.values(state.certificadosSolvencia).find((c) => c.id === certId);
    if (!cert) {
      return jsonResp(404, { detail: 'Certificado de solvencia no encontrado.' });
    }
    if (!canAccessUnitResource(user, cert.unidad_id)) {
      return jsonResp(403, { detail: 'No tiene acceso al certificado de esta unidad.' });
    }
    return withIdempotency(headers, user, method, pathname, state, () =>
      jsonResp(200, {
        mensaje: `Certificado de solvencia ${cert.folio} PDF encolado para envío por correo SMTP.`,
        estado: 'ENCOLADO',
      }),
    );
  }
  const desgloseMatch = /^\/api\/finanzas\/recibos\/(\d+)\/desglose$/.exec(pathname);
  if (desgloseMatch && method === 'GET') {
    const err = requireActiveUser(user);
    if (err) return err;
    const reciboId = Number(desgloseMatch[1]);
    const recibo = state.recibos.find((r) => r.recibo_id === reciboId) ?? state.recibos[0];
    const unitId = recibo?.unidad_id ?? 1;
    const unit = findUnitById(state, unitId);
    const complements = listComplementsForUnit(state, unitId);
    return jsonResp(200, {
      recibo_id: reciboId,
      unidad_id: unitId,
      identificador_unidad: unit.identificador,
      alicuota_aplicada: unit.alicuota ?? '10.0000',
      periodo: recibo?.periodo ?? '2026-10',
      monto_usd: recibo?.monto_usd ?? '50.00',
      monto_pagado_usd: '0.00',
      saldo_pendiente_usd: recibo?.saldo_usd ?? '50.00',
      credito_descontado_usd: '0.00',
      estado: recibo?.estado ?? 'PENDIENTE',
      bloqueado: state.closingActive,
      items: [
        {
          id: 1,
          tipo_item: 'GASTO_COMUN',
          descripcion: 'Mantenimiento Bombas',
          monto_usd: '50.00',
        },
      ],
      ...complements,
    });
  }
  const solvEmitMatch = /^\/api\/finanzas\/solvencia\/(\d+)$/.exec(pathname);
  if (solvEmitMatch && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    const uid = Number(solvEmitMatch[1]);
    const unit = findUnitById(state, uid);
    const complements = listComplementsForUnit(state, uid);
    const cert = {
      id: ++state.nextId,
      jti: `jti-solv-${uid}`,
      folio: `SOLV-202611-000${uid}-ABCD`,
      unidad_id: uid,
      identificador_unidad: unit.identificador,
      emitido_por_id: user.id,
      fecha_emision: '2026-11-18',
      fecha_vencimiento: '2026-12-18',
      deuda_verificada_usd: '0.00',
      firma_hmac: 'hmac_sha256_solvencia_qa_11x',
      qr_token: `SOLV-202611-000${uid}-ABCD.hmac_sha256_solvencia_qa_11x`,
      ...complements,
    };
    state.certificadosSolvencia[cert.folio] = cert;
    return jsonResp(201, cert);
  }
  const solvVerifMatch = /^\/api\/finanzas\/solvencia\/verificar\/([^/]+)$/.exec(pathname);
  if (solvVerifMatch && method === 'GET') {
    const folio = decodeURIComponent(solvVerifMatch[1]);
    const cert = state.certificadosSolvencia[folio];
    const targetUnitId = cert?.unidad_id ?? 1;
    const targetUnit = findUnitById(state, targetUnitId);
    const complements = listComplementsForUnit(state, targetUnitId);
    return jsonResp(200, {
      valido: true,
      jti: cert?.jti ?? `jti-solv-${targetUnitId}`,
      folio,
      unidad_id: targetUnitId,
      identificador_unidad: cert?.identificador_unidad ?? targetUnit.identificador,
      fecha_vencimiento: cert?.fecha_vencimiento ?? '2026-12-18',
      vigente: true,
      deuda_verificada_usd: cert?.deuda_verificada_usd ?? '0.00',
      firma_hmac: cert?.firma_hmac ?? 'hmac_sha256_solvencia_qa_11x',
      ...complements,
    });
  }
  return null;
}

function reportPaymentAction(body, user, state) {
  const err = requireActiveUser(user);
  if (err) return err;
  if (state.closingActive) {
    return jsonResp(409, { detail: 'Periodo contable bloqueado por Candado Contable.' });
  }
  const monto = String(body.monto ?? '50.00');
  const moneda = String(body.moneda ?? 'USD');
  const rate = Number.parseFloat(state.tasaUsdVes) || 45.5;
  const montoUsd = moneda === 'USD' ? monto : (Number.parseFloat(monto) / rate).toFixed(2);
  const pago = {
    id: ++state.nextId,
    recibo_id: Number(body.recibo_id ?? 1),
    usuario_id: user.id,
    monto,
    moneda,
    monto_usd: montoUsd,
    tasa_cambio: state.tasaUsdVes,
    metodo_pago: String(body.metodo_pago ?? 'PAGO_MOVIL'),
    numero_referencia: body.numero_referencia ?? null,
    url_comprobante: body.url_comprobante ?? null,
    estado: 'EN_REVISION',
  };
  state.pagos.push(pago);
  return jsonResp(201, pago);
}

function mutatePaymentAction(pagoId, action, user, state) {
  const err = requireRole(user, TREASURY_ROLES);
  if (err) return err;
  const target = state.pagos.find((p) => p.id === pagoId);
  if (!target) {
    return jsonResp(404, { detail: 'Pago no encontrado.' });
  }
  target.estado = action === 'aprobar' ? 'APROBADO' : 'RECHAZADO';
  const recibo = state.recibos.find((r) => r.recibo_id === target.recibo_id);
  if (action === 'aprobar' && recibo) {
    recibo.estado = 'PAGADO';
    recibo.saldo_usd = '0.00';
  }
  broadcastWsEvent({
    tipo: 'PAGO',
    unidad_id: recibo?.unidad_id ?? 1,
    titulo: action === 'aprobar' ? `Pago #${target.id} aprobado` : `Pago #${target.id} rechazado`,
    detalle: `Estado actualizado: ${target.estado}`,
  });
  return jsonResp(200, target);
}

function handlePagosRoutes({ method, pathname, body, user, state }) {
  if (pathname === '/api/pagos/revision' && method === 'GET') {
    const err = requireRole(user, TREASURY_ROLES);
    return (
      err ??
      jsonResp(
        200,
        state.pagos.filter((p) => p.estado === 'EN_REVISION'),
      )
    );
  }
  if (pathname === '/api/pagos/reportar' && method === 'POST') {
    return reportPaymentAction(body, user, state);
  }
  const pagoMatch = /^\/api\/pagos\/(\d+)\/(aprobar|rechazar)$/.exec(pathname);
  if (pagoMatch && method === 'PUT') {
    return mutatePaymentAction(Number(pagoMatch[1]), pagoMatch[2], user, state);
  }
  return null;
}

function handleIncidentsRoutes({ method, pathname, body, user, state }) {
  if (pathname === '/api/incidencias/abiertas' && method === 'GET') {
    return requireActiveUser(user) ?? jsonResp(200, state.incidencias);
  }
  if (pathname === '/api/incidencias/crear' && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    const created = {
      id: ++state.nextId,
      usuario_creador_id: user.id,
      area: String(body.area ?? 'General'),
      descripcion: String(body.descripcion ?? 'Falla reportada'),
      url_foto: body.url_foto ?? null,
      estado: 'ABIERTO',
      adhesiones_count: 1,
    };
    state.incidencias.unshift(created);
    broadcastWsEvent({
      tipo: 'INCIDENCIA',
      unidad_id: null,
      titulo: `Nueva incidencia: ${created.area}`,
      detalle: created.descripcion,
    });
    return jsonResp(201, created);
  }
  const adherirMatch = /^\/api\/incidencias\/(\d+)\/adherir$/.exec(pathname);
  if (adherirMatch && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    const item =
      state.incidencias.find((i) => i.id === Number(adherirMatch[1])) ?? state.incidencias[0];
    item.adhesiones_count += 1;
    return jsonResp(200, item);
  }
  return null;
}

function handleTasksRoutes({ method, pathname, body, user, state }) {
  if (pathname === '/api/tareas/diarias' && method === 'GET') {
    return requireActiveUser(user) ?? jsonResp(200, state.tareas);
  }
  if (pathname === '/api/tareas/plantillas' && method === 'POST') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    return (
      err ??
      jsonResp(201, {
        id: ++state.nextId,
        titulo: String(body.titulo ?? 'Rutina de mantenimiento'),
        area: String(body.area ?? 'General'),
        frecuencia: String(body.frecuencia ?? 'DIARIA'),
        activa: true,
      })
    );
  }
  if (pathname === '/api/tareas/generar-diarias' && method === 'POST') {
    const err = requireRole(user, JUNTA_ROLES);
    return err ?? jsonResp(200, { tareas_generadas: 1 });
  }
  if (pathname === '/api/tareas/diarias' && method === 'POST') {
    const err = requireRole(user, JUNTA_ROLES);
    if (err) return err;
    const created = {
      id: ++state.nextId,
      plantilla_id: null,
      incidencia_id: body.incidencia_id ?? null,
      titulo: String(body.titulo ?? 'Tarea puntual'),
      area: String(body.area ?? 'General'),
      fecha: String(body.fecha ?? '2026-11-18'),
      completada: false,
      url_evidencia: null,
    };
    state.tareas.push(created);
    return jsonResp(201, created);
  }
  const tareaMatch = /^\/api\/tareas\/(\d+)\/completar$/.exec(pathname);
  if (tareaMatch && method === 'PUT') {
    const err = requireRole(user, QR_VERIFIER_ROLES);
    if (err) return err;
    const tarea = state.tareas.find((t) => t.id === Number(tareaMatch[1])) ?? state.tareas[0];
    tarea.completada = true;
    tarea.url_evidencia = body.url_evidencia ?? null;
    return jsonResp(200, tarea);
  }
  return null;
}

function handleCommunityAndMedia({ method, pathname, body, user, state }) {
  if (pathname === '/api/comunicados/recientes' && method === 'GET') {
    return requireActiveUser(user) ?? jsonResp(200, state.comunicados);
  }
  if (pathname === '/api/comunicados' && method === 'POST') {
    const err = requireRole(user, JUNTA_ROLES);
    if (err) return err;
    const created = {
      id: ++state.nextId,
      titulo: String(body.titulo ?? 'Comunicado'),
      contenido: String(body.contenido ?? ''),
      enlace_externo: body.enlace_externo ?? null,
      url_adjunto: null,
      activo: true,
    };
    state.comunicados.unshift(created);
    broadcastWsEvent({
      tipo: 'COMUNICADO',
      unidad_id: null,
      titulo: created.titulo,
      detalle: created.contenido,
    });
    return jsonResp(201, created);
  }
  if (pathname === '/api/voceros/galeria' && method === 'GET') {
    const err = requireActiveUser(user);
    if (err) return err;
    return jsonResp(200, {
      periodo: '2026-11',
      fotos_usadas_mes: state.fotosVoceros.length,
      limite_mensual: 30,
      fotos: state.fotosVoceros,
    });
  }
  if (pathname === '/api/voceros/fotos' && method === 'POST') {
    const err = requireRole(user, new Set(['VOCERO', 'PRESIDENTE', 'VICEPRESIDENTE']));
    if (err) return err;
    const foto = {
      id: ++state.nextId,
      usuario_id: user.id,
      periodo: String(body.periodo ?? '2026-11'),
      area: String(body.area ?? 'General'),
      comentario: String(body.comentario ?? 'Inspección'),
      url_foto: String(body.url_foto ?? '/assets/voceros-ok.avif'),
    };
    state.fotosVoceros.unshift(foto);
    return jsonResp(201, foto);
  }
  if (pathname === '/api/bitacora/historial' && method === 'GET') {
    return requireActiveUser(user) ?? jsonResp(200, state.bitacora);
  }
  if (pathname === '/api/bitacora/acta' && method === 'POST') {
    const err = requireRole(user, JUNTA_ROLES);
    if (err) return err;
    const acta = {
      id: ++state.nextId,
      fecha: String(body.fecha ?? '2026-11-18'),
      hora: String(body.hora ?? '19:30'),
      ubicacion: String(body.ubicacion ?? 'Salón Social'),
      contenido: String(body.contenido ?? 'Acta asentada'),
      autor_id: user.id,
    };
    state.bitacora.unshift(acta);
    return jsonResp(201, acta);
  }
  if (pathname === '/api/evidencias/subir' && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    return jsonResp(202, {
      url: '/api/evidencias/comprobantes/mock.webp',
      mime_origen: 'image/png',
      formato_destino: 'webp',
      bytes_recibidos: 1024,
      estado: 'ENCOLADO',
    });
  }
  return null;
}

function castVoteOnConsultation(consultaId, body, user, state) {
  const err = requireRole(user, VOTING_ROLES, 'Solo propietarios y miembros activos pueden votar.');
  if (err) return err;
  const consulta = state.consultas.find((c) => c.id === consultaId);
  if (!consulta) return jsonResp(404, { detail: 'Consulta no encontrada.' });
  if (consulta.estado !== 'ABIERTA')
    return jsonResp(409, { detail: 'La consulta no se encuentra abierta.' });

  const option =
    consulta.opciones.find((o) => o.id === Number(body.opcion_id)) ?? consulta.opciones[0];
  const unit = findUnitById(state, Number(body.unidad_id ?? user.unidad_activa_id ?? 1));
  option.votos_cantidad += 1;
  option.alicuota_acumulada = '52.0000';
  consulta.total_votos += 1;
  consulta.participacion_alicuota = '52.0000';
  consulta.alicuota_aprobatoria = '52.0000';
  consulta.ya_voto_usuario = true;

  const recibo = {
    voto_id: ++state.nextId,
    jti: `jti-voto-${state.nextId}`,
    consulta_id: consulta.id,
    titulo_consulta: consulta.titulo,
    unidad_id: unit.id,
    identificador_unidad: unit.identificador,
    usuario_id: user.id,
    opcion_id: option.id,
    opcion_etiqueta: option.etiqueta,
    alicuota_capturada: unit.alicuota,
    participacion_total_alicuota: consulta.participacion_alicuota,
    quorum_minimo_alicuota: consulta.quorum_minimo_alicuota,
    fecha_voto: new Date().toISOString(),
    ip_hash: 'sha256_qa_mock_ip_hash',
    firma_hmac: 'hmac_sha256_voto_emitido_qa_11x',
    mensaje_verificacion: 'Voto ponderado registrado en urna inmutable.',
  };
  consulta.mi_voto = recibo;
  return jsonResp(201, recibo);
}

function handleGovernanceRoutes({ method, pathname, body, user, state }) {
  if (pathname === '/api/consultas' && method === 'GET') {
    return requireActiveUser(user) ?? jsonResp(200, state.consultas);
  }
  if (pathname === '/api/consultas' && method === 'POST') {
    const err = requireRole(user, new Set(['PRESIDENTE', 'SECRETARIO']));
    if (err) return err;
    const created = {
      ...state.consultas[0],
      id: ++state.nextId,
      titulo: String(body.titulo ?? 'Nueva Carta Consulta'),
      estado: 'ABIERTA',
      participacion_alicuota: '0.0000',
      alicuota_aprobatoria: '0.0000',
      total_votos: 0,
      ya_voto_usuario: false,
      mi_voto: null,
      acta_bitacora_id: null,
    };
    state.consultas.unshift(created);
    broadcastWsEvent({
      tipo: 'CONSULTA',
      unidad_id: null,
      titulo: `Nueva consulta: ${created.titulo}`,
      detalle: 'Consulta comunitaria abierta para votación.',
    });
    return jsonResp(201, created);
  }
  const detailMatch = /^\/api\/consultas\/(\d+)$/.exec(pathname);
  if (detailMatch && method === 'GET') {
    const err = requireActiveUser(user);
    if (err) return err;
    const found = state.consultas.find((c) => c.id === Number(detailMatch[1]));
    return found ? jsonResp(200, found) : jsonResp(404, { detail: 'Consulta no encontrada.' });
  }
  const voteMatch = /^\/api\/consultas\/(\d+)\/votar$/.exec(pathname);
  if (voteMatch && method === 'POST') {
    return castVoteOnConsultation(Number(voteMatch[1]), body, user, state);
  }
  const closeMatch = /^\/api\/consultas\/(\d+)\/cerrar$/.exec(pathname);
  if (closeMatch && method === 'POST') {
    const err = requireRole(user, new Set(['PRESIDENTE', 'SECRETARIO']));
    if (err) return err;
    const consulta =
      state.consultas.find((c) => c.id === Number(closeMatch[1])) ?? state.consultas[0];
    consulta.estado = 'CERRADA_APROBADA';
    consulta.acta_bitacora_id = 301;
    broadcastWsEvent({
      tipo: 'CONSULTA',
      unidad_id: null,
      titulo: `Consulta cerrada: ${consulta.titulo}`,
      detalle: `Resultado oficial: ${consulta.estado}`,
    });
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
      hash_global_escrutinio: 'sha256_escrutinio_qa_11x',
    });
  }
  return null;
}

function verifyQrPassAction(body, user, state) {
  const err = requireRole(user, QR_VERIFIER_ROLES);
  if (err) return err;
  const pase = state.pases.find((p) => p.qr_token === String(body.qr_token ?? '').trim());
  if (!pase) {
    return jsonResp(400, { detail: 'Acceso Denegado: token QR inválido o no reconocido.' });
  }
  if (pase.estado !== 'ACTIVO') {
    return jsonResp(409, { detail: 'Pase QR revocado o ya utilizado (Anti-Replay).' });
  }
  if (pase.modalidad === 'UNICO_USO') {
    pase.estado = 'USADO';
  }
  pase.usado_en = new Date().toISOString();
  pase.verificado_por_id = user.id;
  broadcastWsEvent({
    tipo: 'PASE_QR',
    unidad_id: pase.unidad_id,
    titulo: `Ingreso autorizado — ${pase.nombre_visitante}`,
    detalle: `Pase QR validado en garita para Unidad ${pase.identificador_unidad}.`,
  });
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
    usado_en: pase.usado_en,
    verificado_por_id: user.id,
    mensaje: 'Ingreso autorizado en garita con protección Anti-Replay.',
  });
}

function handleAccessRoutes({ method, pathname, body, user, state }) {
  if (pathname === '/api/accesos/pases/mios' && method === 'GET') {
    const err = requireActiveUser(user);
    if (err) return err;
    const isMultiUnit = (user.unidades_ocupadas?.length ?? 0) > 1;
    const list = isMultiUnit
      ? state.pases.filter((p) => p.unidad_id === user.unidad_activa_id)
      : state.pases;
    return jsonResp(200, list);
  }
  if (pathname === '/api/accesos/pases' && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    const id = ++state.nextId;
    const unit = findUnitById(state, Number(body.unidad_id ?? user.unidad_activa_id ?? 1));
    const pase = {
      id,
      jti: `jti-qa-${id}`,
      unidad_id: unit.id,
      identificador_unidad: unit.identificador,
      creado_por_id: user.id,
      nombre_visitante: String(body.nombre_visitante ?? 'Visitante'),
      cedula_visitante: String(body.cedula_visitante ?? 'V-20000000'),
      placa_vehiculo: body.placa_vehiculo ?? null,
      modalidad: String(body.modalidad ?? 'UNICO_USO'),
      valido_desde: new Date().toISOString(),
      valido_hasta: '2026-12-31T23:59:00Z',
      estado: 'ACTIVO',
      usado_en: null,
      verificado_por_id: null,
      firma_hmac: `hmac_sha256_pase_${id}`,
      qr_token: `qr-qa-${id}.hmac_sha256_pase_${id}`,
    };
    state.pases.unshift(pase);
    return jsonResp(201, pase);
  }
  const revMatch = /^\/api\/accesos\/pases\/(\d+)$/.exec(pathname);
  if (revMatch && method === 'DELETE') {
    const err = requireActiveUser(user);
    if (err) return err;
    const pase = state.pases.find((p) => p.id === Number(revMatch[1]));
    if (!pase) return jsonResp(404, { detail: 'Pase no encontrado.' });
    pase.estado = 'REVOCADO';
    return jsonResp(200, pase);
  }
  if (pathname === '/api/accesos/verificar-qr' && method === 'POST') {
    return verifyQrPassAction(body, user, state);
  }
  return null;
}

function handleParcelsRoutes({ method, pathname, body, user, state }) {
  if (pathname === '/api/paqueteria' && method === 'GET') {
    return requireActiveUser(user) ?? jsonResp(200, state.paquetes);
  }
  if (pathname === '/api/paqueteria/registrar' && method === 'POST') {
    const err = requireRole(user, PARCEL_MANAGER_ROLES);
    if (err) return err;
    const unit = findUnitById(state, Number(body.unidad_id ?? 1));
    const created = {
      id: ++state.nextId,
      unidad_id: unit.id,
      identificador_unidad: unit.identificador,
      recibido_por_id: user.id,
      empresa_envio: String(body.empresa_envio ?? 'ZOOM'),
      descripcion: String(body.descripcion ?? 'Encomienda registrada'),
      url_foto_evidencia: body.url_foto_evidencia ?? null,
      estado: 'EN_GARITA',
      fecha_recepcion: new Date().toISOString(),
      fecha_entrega: null,
      retirado_por_id: null,
    };
    state.paquetes.unshift(created);
    broadcastWsEvent({
      tipo: 'PAQUETE',
      unidad_id: created.unidad_id,
      titulo: `Paquete recibido — Unidad ${created.identificador_unidad}`,
      detalle: `${created.empresa_envio}: ${created.descripcion}`,
    });
    return jsonResp(201, created);
  }
  const deliverMatch = /^\/api\/paqueteria\/(\d+)\/entregar$/.exec(pathname);
  if (deliverMatch && method === 'PUT') {
    const err = requireActiveUser(user);
    if (err) return err;
    const paquete = state.paquetes.find((p) => p.id === Number(deliverMatch[1]));
    if (!paquete) return jsonResp(404, { detail: 'Paquete no encontrado.' });
    paquete.estado = 'ENTREGADO';
    paquete.fecha_entrega = new Date().toISOString();
    paquete.retirado_por_id = user.id;
    return jsonResp(200, paquete);
  }
  return null;
}

function handleAmenitiesRoutes({ method, pathname, body, user, state }) {
  if (pathname === '/api/reservas/areas' && method === 'GET') {
    return requireActiveUser(user) ?? jsonResp(200, state.areasSociales);
  }
  if (pathname === '/api/reservas/areas' && method === 'POST') {
    const err = requireRole(user, AMENITY_MANAGER_ROLES);
    if (err) return err;
    const created = {
      id: ++state.nextId,
      nombre: String(body.nombre ?? 'Parrillera'),
      aforo_maximo: Number(body.aforo_maximo ?? 30),
      costo_uso_usd: String(body.costo_uso_usd ?? '25.00'),
      deposito_garantia_usd: String(body.deposito_garantia_usd ?? '100.00'),
      requiere_solvencia_estricta: Boolean(body.requiere_solvencia_estricta ?? true),
      es_activa: true,
    };
    state.areasSociales.push(created);
    return jsonResp(201, created);
  }
  if (pathname === '/api/reservas' && method === 'GET') {
    return requireActiveUser(user) ?? jsonResp(200, state.reservas);
  }
  if (pathname === '/api/reservas/solicitar' && method === 'POST') {
    const err = requireActiveUser(user);
    if (err) return err;
    const area =
      state.areasSociales.find((a) => a.id === Number(body.area_id)) ?? state.areasSociales[0];
    const unit = findUnitById(state, Number(body.unidad_id ?? user.unidad_activa_id ?? 1));
    const created = {
      id: ++state.nextId,
      area_id: area.id,
      nombre_area: area.nombre,
      unidad_id: unit.id,
      identificador_unidad: unit.identificador,
      solicitante_id: user.id,
      fecha_evento: String(body.fecha_evento ?? '2026-12-20'),
      motivo_evento: String(body.motivo_evento ?? 'Evento familiar'),
      estado: 'CONFIRMADA',
      tarea_inspeccion_id: 88,
      observaciones_inspeccion: null,
      creado_en: new Date().toISOString(),
    };
    state.reservas.unshift(created);
    return jsonResp(201, created);
  }
  const resMatch = /^\/api\/reservas\/(\d+)\/(inspeccionar|cancelar)$/.exec(pathname);
  if (resMatch && method === 'PUT') {
    const err =
      resMatch[2] === 'inspeccionar'
        ? requireRole(user, new Set(['CONSERJE', 'PRESIDENTE', 'TESORERO']))
        : requireActiveUser(user);
    if (err) return err;
    const reserva = state.reservas.find((r) => r.id === Number(resMatch[1])) ?? state.reservas[0];
    if (resMatch[2] === 'cancelar') {
      reserva.estado = 'CANCELADA';
    } else {
      reserva.estado = String(body.estado ?? 'FINALIZADA_SIN_DANOS');
      reserva.observaciones_inspeccion = String(body.observaciones_inspeccion ?? 'Sin novedades');
    }
    return jsonResp(200, reserva);
  }
  return null;
}

function createComplementAsset(list, isParking, body, state) {
  const codigo = String(body.codigo ?? '').trim();
  const ubicacion = String(body.ubicacion ?? '').trim();
  const alicuota = Number.parseFloat(String(body.alicuota_adicional ?? '0.0000'));
  const tarifaRaw = body.tarifa_fija_usd;
  const tarifa =
    tarifaRaw === null || tarifaRaw === undefined || String(tarifaRaw).trim() === ''
      ? null
      : Number.parseFloat(String(tarifaRaw));
  if (
    !codigo ||
    !ubicacion ||
    Number.isNaN(alicuota) ||
    alicuota < 0 ||
    (tarifa !== null && (Number.isNaN(tarifa) || tarifa < 0))
  ) {
    return jsonResp(422, { detail: 'Datos de complemento inmobiliario inválidos.' });
  }
  if (list.some((item) => item.codigo.toLowerCase() === codigo.toLowerCase())) {
    return jsonResp(409, { detail: `El código ${codigo} ya existe.` });
  }
  const unitId = body.unidad_id ? Number(body.unidad_id) : null;
  let identificadorUnidad = null;
  if (unitId !== null) {
    const unit = state.unidades.find((u) => u.id === unitId);
    if (!unit) return jsonResp(404, { detail: 'Unidad no encontrada.' });
    identificadorUnidad = unit.identificador;
  }
  const created = {
    id: ++state.nextId,
    condominio_id: 1,
    unidad_id: unitId,
    identificador_unidad: identificadorUnidad,
    codigo,
    ubicacion,
    ...(isParking ? { tipo: String(body.tipo ?? 'TECHADO') } : {}),
    alicuota_adicional: alicuota.toFixed(4),
    tarifa_fija_usd: tarifa !== null ? tarifa.toFixed(2) : null,
    activo: body.activo !== undefined ? Boolean(body.activo) : true,
    created_at: new Date().toISOString(),
  };
  list.push(created);
  return jsonResp(201, created);
}

function updateComplementAsset(list, itemId, body, state) {
  const item = list.find((entry) => entry.id === itemId);
  if (!item) return jsonResp(404, { detail: 'Complemento no encontrado.' });
  if (body.tarifa_fija_usd !== undefined) {
    if (body.tarifa_fija_usd === null) {
      item.tarifa_fija_usd = null;
    } else {
      const parsed = Number.parseFloat(String(body.tarifa_fija_usd));
      if (Number.isNaN(parsed) || parsed < 0) {
        return jsonResp(422, { detail: 'Tarifa inválida.' });
      }
      item.tarifa_fija_usd = parsed.toFixed(2);
    }
  }
  if (body.unidad_id !== undefined) {
    if (body.unidad_id === null) {
      item.unidad_id = null;
      item.identificador_unidad = null;
    } else {
      const unit = state.unidades.find((u) => u.id === Number(body.unidad_id));
      if (!unit) return jsonResp(404, { detail: 'Unidad no encontrada.' });
      item.unidad_id = unit.id;
      item.identificador_unidad = unit.identificador;
    }
  }
  return jsonResp(200, item);
}

function handleComplementRoutes({ method, pathname, body, user, state, searchParams }) {
  if (pathname === '/api/estructura/complementos' && method === 'GET') {
    const err = requireActiveUser(user);
    if (err) return err;
    const uidRaw = searchParams?.get('unidad_id');
    const uid = uidRaw ? Number(uidRaw) : null;
    if (!JUNTA_ROLES.has(user.rol)) {
      const ownUnitIds = new Set((user.unidades_ocupadas ?? []).map((u) => u.id));
      if (uid !== null && !ownUnitIds.has(uid)) {
        return jsonResp(403, {
          detail: 'No tiene autorización para consultar complementos de esta unidad.',
        });
      }
      const residentFilter = (i) =>
        uid !== null ? i.unidad_id === uid : i.unidad_id !== null && ownUnitIds.has(i.unidad_id);
      return jsonResp(200, {
        puestos_estacionamiento: state.estacionamientos.filter(residentFilter),
        maleteros: state.maleteros.filter(residentFilter),
      });
    }
    const filterFn = (i) => uid === null || i.unidad_id === uid;
    return jsonResp(200, {
      puestos_estacionamiento: state.estacionamientos.filter(filterFn),
      maleteros: state.maleteros.filter(filterFn),
    });
  }
  if (pathname === '/api/estructura/estacionamientos' && method === 'POST') {
    return (
      requireRole(user, BOARD_ADMIN_ROLES) ??
      createComplementAsset(state.estacionamientos, true, body, state)
    );
  }
  if (pathname === '/api/estructura/maleteros' && method === 'POST') {
    return (
      requireRole(user, BOARD_ADMIN_ROLES) ??
      createComplementAsset(state.maleteros, false, body, state)
    );
  }
  const itemMatch = /^\/api\/estructura\/(estacionamientos|maleteros)\/(\d+)$/.exec(pathname);
  if (!itemMatch) return null;
  const err = requireRole(user, BOARD_ADMIN_ROLES);
  if (err) return err;
  const list = itemMatch[1] === 'estacionamientos' ? state.estacionamientos : state.maleteros;
  const itemId = Number(itemMatch[2]);
  if (method === 'PUT') return updateComplementAsset(list, itemId, body, state);
  if (method === 'DELETE') {
    const idx = list.findIndex((i) => i.id === itemId);
    if (idx < 0) return jsonResp(404, { detail: 'Complemento no encontrado.' });
    list.splice(idx, 1);
    return jsonResp(200, { deleted: true, id: itemId, mensaje: 'Complemento eliminado.' });
  }
  return null;
}

function handleStructureRoutes({ method, pathname, body, user, state, searchParams }) {
  const complementResp = handleComplementRoutes({
    method,
    pathname,
    body,
    user,
    state,
    searchParams,
  });
  if (complementResp) return complementResp;
  if (pathname === '/api/estructura/unidades' && method === 'GET') {
    const isJunta = Boolean(user && user.es_activo && JUNTA_ROLES.has(user.rol));
    const list = state.unidades.map((u) =>
      isJunta ? u : { id: u.id, identificador: u.identificador, estructura_id: u.estructura_id },
    );
    return jsonResp(200, list);
  }
  if (pathname === '/api/estructura/unidades/plantilla-csv' && method === 'GET') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    if (err) return err;
    return {
      status: 200,
      headers: {
        'Content-Type': 'text/csv; charset=utf-8',
        'Content-Disposition': 'attachment; filename="plantilla_unidades.csv"',
      },
      rawBody:
        'estructura_nombre,estructura_tipo,identificador,alicuota,cuota_fija_usd,estacionamiento_codigos,estacionamiento_ubicacion,estacionamiento_tipo,estacionamiento_alicuota,estacionamiento_tarifa_usd,maletero_codigo\nTorre Norte,TORRE,A-101,5.0000,45.00,E-01|E-02,Sotano 1,TECHADO,0.2500,5.00,M-01\n',
    };
  }
  if (pathname === '/api/estructura/unidades/importar-csv' && method === 'POST') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    if (err) return err;
    return jsonResp(200, {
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
    });
  }
  if (pathname === '/api/estructura/estructuras' && method === 'GET') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    if (err) return err;
    return jsonResp(200, state.estructuras);
  }
  const coordsMatch = /^\/api\/estructura\/(\d+)\/coordenadas$/.exec(pathname);
  if (coordsMatch && method === 'PUT') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    if (err) return err;
    const est = state.estructuras.find((item) => item.id === Number(coordsMatch[1]));
    if (!est) {
      return jsonResp(404, { detail: 'Estructura no encontrada.' });
    }
    est.latitud = body.latitud === null ? null : String(body.latitud);
    est.longitud = body.longitud === null ? null : String(body.longitud);
    return jsonResp(200, est);
  }
  if (pathname === '/api/estructura/generar' && method === 'POST') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    if (err) return err;
    const ids = Array.isArray(body.identificadores) ? body.identificadores : ['B-101'];
    const createdUnits = ids.map((identificador) => ({
      id: ++state.nextId,
      identificador: String(identificador),
      estructura_id: 2,
      alicuota: '10.0000',
      cuota_fija_usd: null,
      credito_disponible_usd: '0.00',
    }));
    state.unidades.push(...createdUnits);
    return jsonResp(201, {
      estructura_id: 2,
      nombre: String(body.nombre ?? 'Torre Nueva'),
      tipo: String(body.tipo ?? 'TORRE'),
      unidades_creadas: createdUnits.length,
      unidades: createdUnits,
    });
  }
  const alicuotaMatch = /^\/api\/estructura\/unidades\/(\d+)\/alicuota$/.exec(pathname);
  if (alicuotaMatch && method === 'PUT') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    if (err) return err;
    const unit = findUnitById(state, Number(alicuotaMatch[1]));
    unit.alicuota = String(body.alicuota ?? unit.alicuota);
    unit.cuota_fija_usd = body.cuota_fija_usd ?? unit.cuota_fija_usd;
    return jsonResp(200, unit);
  }
  return null;
}

function handleUsersAndBoardRoutes({ method, pathname, body, user, state }) {
  if (pathname === '/api/usuarios/activos' && method === 'GET') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    if (err) return err;
    const activos = Object.values(PROFILES)
      .filter((u) => u.es_activo && u.rol !== 'ADMINISTRADOR')
      .map((u) => hydrateProfile(u, state));
    return jsonResp(200, activos);
  }
  if (pathname === '/api/usuarios' && method === 'POST') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    if (err) return err;
    const created = {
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
    };
    return jsonResp(201, created);
  }
  if (pathname === '/api/usuarios/plantilla-csv' && method === 'GET') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    if (err) return err;
    return {
      status: 200,
      headers: {
        'Content-Type': 'text/csv; charset=utf-8',
        'Content-Disposition': 'attachment; filename="plantilla_usuarios.csv"',
      },
      rawBody:
        'nombre,cedula,correo,telefono,rol,unidad_identificador,tipo_ocupante,puede_votar_asamblea,password_temporal\nAna Propietaria,V-12345678,ana.propietaria@condominio.test,+584141234567,PROPIETARIO,A-101,PROPIETARIO,true,\n',
    };
  }
  if (pathname === '/api/usuarios/importar-csv' && method === 'POST') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    if (err) return err;
    return jsonResp(200, {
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
    });
  }
  if (pathname === '/api/usuarios/pendientes' && method === 'GET') {
    return requireRole(user, BOARD_ADMIN_ROLES) ?? jsonResp(200, state.usuariosPendientes);
  }
  const reset2faMatch = /^\/api\/usuarios\/(\d+)\/reset-2fa$/.exec(pathname);
  if (reset2faMatch && method === 'POST') {
    const err = requireRole(user, new Set(['ADMINISTRADOR', 'PRESIDENTE']));
    if (err) return err;
    const targetId = Number(reset2faMatch[1]);
    const target = Object.values(PROFILES).find((u) => u.id === targetId);
    if (!target) return jsonResp(404, { detail: 'Usuario no encontrado.' });
    if (target.rol === 'ADMINISTRADOR') {
      return jsonResp(403, { detail: 'El 2FA de un ADMINISTRADOR solo puede restablecerse por CLI.' });
    }
    target.totp_enabled = false;
    return jsonResp(200, {
      mensaje: 'Autenticación 2FA restablecida y sesiones activas revocadas.',
    });
  }
  const tempResetMatch = /^\/api\/usuarios\/(\d+)\/reset-password-temporal$/.exec(pathname);
  if (tempResetMatch && method === 'POST') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    if (err) return err;
    const targetId = Number(tempResetMatch[1]);
    const pwd = String(body.password_temporal ?? '');
    if (pwd.length < 8 || pwd.length > 128) {
      return jsonResp(422, {
        detail: 'La contraseña temporal debe tener entre 8 y 128 caracteres.',
      });
    }
    const target = Object.values(PROFILES).find((u) => u.id === targetId);
    if (!target) return jsonResp(404, { detail: 'Usuario no encontrado.' });
    if (user.rol === 'VICEPRESIDENTE' && target.rol === 'PRESIDENTE') {
      return jsonResp(403, {
        detail: 'Un Vicepresidente no puede asignar clave temporal al Presidente.',
      });
    }
    state.temporalPasswordsByUserId[targetId] = { password: pwd, debe_cambiar_password: true };
    return jsonResp(200, {
      usuario_id: targetId,
      debe_cambiar_password: true,
      mensaje: 'Contraseña temporal asignada y sesiones activas revocadas.',
    });
  }
  const assignMatch = /^\/api\/usuarios\/(\d+)\/asignar$/.exec(pathname);
  if (assignMatch && method === 'PUT') {
    const err = requireRole(user, BOARD_ADMIN_ROLES);
    if (err) return err;
    const uid = Number(assignMatch[1]);
    const pending = state.usuariosPendientes.find((u) => u.id === uid);
    if (!pending) return jsonResp(404, { detail: 'Usuario pendiente no encontrado.' });
    state.usuariosPendientes = state.usuariosPendientes.filter((u) => u.id !== uid);
    return jsonResp(200, {
      ...pending,
      es_activo: true,
      rol: String(body.rol ?? 'PROPIETARIO'),
      unidad_activa_id: Number(body.unidad_id ?? 1),
    });
  }
  if (pathname === '/api/junta/cargos' && method === 'PUT') {
    const err = requireRole(user, new Set(['ADMINISTRADOR', 'PRESIDENTE']));
    if (err) return err;
    return jsonResp(200, {
      ...PROFILES.PROPIETARIO,
      id: Number(body.usuario_id ?? 101),
      rol: String(body.cargo ?? 'TESORERO'),
    });
  }
  return null;
}

function handleDiagnosticsRoutes(ctx) {
  const { method, pathname, body, user, state, searchParams } = ctx;
  if (pathname === '/api/sistema/configuracion/funciones' && method === 'GET') {
    const err = requireActiveUser(user);
    if (err) return err;
    return jsonResp(200, state.configuracionFunciones);
  }
  if (pathname === '/api/sistema/configuracion/funciones' && method === 'PUT') {
    const err = requireRole(user, DIAGNOSTICS_ROLES);
    if (err) return err;
    const incoming = body.funciones && typeof body.funciones === 'object' ? body.funciones : {};
    state.configuracionFunciones = {
      condominio_id: 1,
      funciones: { ...state.configuracionFunciones.funciones, ...incoming },
      timeout_inactividad_admin_min: Number(body.timeout_inactividad_admin_min ?? 15),
      timeout_inactividad_residente_min: Number(body.timeout_inactividad_residente_min ?? 30),
      exigir_2fa_privilegiados: Boolean(body.exigir_2fa_privilegiados),
      actualizado_en: new Date().toISOString(),
    };
    broadcastWsEvent({
      tipo: 'CONFIGURACION_ACTUALIZADA',
      titulo: 'Configuración del condominio actualizada',
      detalle: 'Los módulos activos y políticas de sesión fueron actualizados.',
    });
    return jsonResp(200, state.configuracionFunciones);
  }
  if (pathname === '/api/sistema/diagnostico/ui-eventos' && method === 'POST') {
    if (!user || !user.es_activo || user.rol === 'FANTASMA') {
      return jsonResp(user ? 403 : 401, { detail: 'No autorizado para registrar telemetría UI.' });
    }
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
  }
  if (pathname === '/api/sistema/diagnostico/resumen' && method === 'GET') {
    const err = requireRole(user, DIAGNOSTICS_ROLES);
    if (err) return err;
    const limite = Math.max(50, Math.min(2000, Number(searchParams.get('lineas') ?? 500)));
    return jsonResp(200, {
      estado_general: 'HEALTHY',
      version: '1.3.0',
      entorno: 'qa_mock',
      condominio_id: 1,
      generado_en: new Date().toISOString(),
      limite_lineas: limite,
      componentes: [
        {
          componente: 'api',
          nombre: 'API FastAPI',
          estado: 'healthy',
          detectado: true,
          latencia_ms: 0.4,
          detalle: 'v1.3.0 · Python 3.13 · qa_mock',
          lineas_disponibles: 14,
        },
        {
          componente: 'worker',
          nombre: 'Worker Asíncrono (SMTP/AVIF/LPH)',
          estado: 'healthy',
          detectado: true,
          latencia_ms: null,
          detalle: 'Latido hace 2s · tareas_ok=True · colas=0 · dlq=0.',
          lineas_disponibles: 8,
        },
        {
          componente: 'postgres',
          nombre: 'Base de Datos (PostgreSQL 17)',
          estado: 'healthy',
          detectado: true,
          latencia_ms: 1.8,
          detalle: 'Motor activo (postgresql) respondió SELECT 1 correctamente.',
          lineas_disponibles: null,
        },
        {
          componente: 'keydb',
          nombre: 'KeyDB (Caché, Pub/Sub y Colas)',
          estado: 'healthy',
          detectado: true,
          latencia_ms: 0.9,
          detalle: 'PING respondido correctamente por KeyDB.',
          lineas_disponibles: null,
        },
        {
          componente: 'minio',
          nombre: 'Almacenamiento MinIO S3',
          estado: 'healthy',
          detectado: true,
          latencia_ms: 2.3,
          detalle: 'Sonda HTTP 200 OK.',
          lineas_disponibles: null,
        },
        {
          componente: 'frontend_nginx',
          nombre: 'Frontend SPA / Nginx',
          estado: 'healthy',
          detectado: true,
          latencia_ms: 0.7,
          detalle: 'Sonda HTTP 200 OK.',
          lineas_disponibles: state.diagnosticUiEvents.length,
        },
      ],
      conteo_lineas_api: 14,
      conteo_lineas_worker: 8,
      conteo_eventos_frontend: state.diagnosticUiEvents.length,
      logs_api_recientes: [
        '2026-11-28T15:00:00Z [INFO] condominio.diagnostico: Colector circular INFO+ de API inicializado.',
      ],
      logs_worker_recientes: [
        '2026-11-28T15:00:01Z [INFO] condominio.worker: Supervisor QA-HEALTH-01 saludable.',
      ],
      eventos_frontend_recientes: state.diagnosticUiEvents.slice(0, 50),
    });
  }
  if (pathname === '/api/sistema/diagnostico/paquete' && method === 'POST') {
    const err = requireRole(user, DIAGNOSTICS_ROLES);
    if (err) return err;
    const formato = body.formato === 'tar.gz' ? 'tar.gz' : 'zip';
    const contentType = formato === 'tar.gz' ? 'application/gzip' : 'application/zip';
    const ext = formato === 'tar.gz' ? 'tar.gz' : 'zip';
    const rawPayload = Buffer.from('PK\x03\x04CONDOMINIO-DIAGNOSTIC-QA-BUNDLE');
    return jsonResp(200, {
      filename: `condominio-soporte-diagnostico-20261128-150000.${ext}`,
      formato,
      content_type: contentType,
      tamano_bytes: rawPayload.length,
      secretos_redactados: 1,
      archivos_incluidos: [
        'metadata.json',
        'components/components_status.json',
        'backend/api_logs.log',
        'worker/worker_logs.log',
        'frontend/ui_logs.json',
      ],
      generado_en: new Date().toISOString(),
      paquete_base64: rawPayload.toString('base64'),
    });
  }
  return null;
}

const ROUTE_HANDLERS = [
  handleAuthAndHealth,
  handleFinanceCore,
  handleFinanceBillingAndFunds,
  handlePagosRoutes,
  handleIncidentsRoutes,
  handleTasksRoutes,
  handleCommunityAndMedia,
  handleGovernanceRoutes,
  handleAccessRoutes,
  handleParcelsRoutes,
  handleAmenitiesRoutes,
  handleStructureRoutes,
  handleUsersAndBoardRoutes,
  handleDiagnosticsRoutes,
];

function routeRequest(ctx) {
  for (const handler of ROUTE_HANDLERS) {
    const response = handler(ctx);
    if (response) {
      return response;
    }
  }
  return jsonResp(404, {
    detail: `Ruta no implementada en QA mock: ${ctx.method} ${ctx.pathname}`,
  });
}

function sendResponse(res, response) {
  if (response.rawBody !== undefined) {
    res.writeHead(response.status, {
      'Cache-Control': 'no-store',
      ...response.headers,
    });
    res.end(response.rawBody);
    return;
  }
  const payload = JSON.stringify(response.body);
  res.writeHead(response.status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    ...response.headers,
  });
  res.end(payload);
}

function setupGracefulShutdown(server) {
  const shutdown = () => {
    server.close(() => process.exit(0));
    setTimeout(() => process.exit(0), 3000).unref();
  };
  process.on('SIGTERM', shutdown);
  process.on('SIGINT', shutdown);
}

const state = createInitialState();

const server = http.createServer(async (req, res) => {
  const method = String(req.method ?? 'GET').toUpperCase();
  const parsedUrl = new URL(req.url || '/', 'http://127.0.0.1');
  const pathname = parsedUrl.pathname;
  const searchParams = parsedUrl.searchParams;
  const user = resolveSessionUser(req, state);
  const body = method === 'GET' || method === 'HEAD' ? {} : await readRequestBody(req);
  const response = routeRequest({
    method,
    pathname,
    body,
    headers: req.headers,
    user,
    state,
    searchParams,
  });
  sendResponse(res, response);
});

server.on('upgrade', (req, socket, head) => {
  handleWsUpgrade(req, socket, head, state);
});

setupGracefulShutdown(server);
server.listen(PORT, HOST, () => {
  process.stdout.write(`qa-api-mock listening on http://${HOST}:${PORT}\n`);
});
