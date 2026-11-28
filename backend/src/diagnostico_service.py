# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Servicio de diagnóstico multi-componente y paquete de soporte 1-Click (.zip/.tar.gz, sin SIEM)."""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import os
import platform
import threading
import time
from collections import deque
from datetime import UTC, datetime
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from src.complementos_service import resolver_condominio_id
from src.dependencies import verificar_roles, verificar_usuario_activo
from src.diagnostico_sanitizador import (
    construir_nombre_y_mime_paquete,
    crear_archivo_targz_bytes,
    crear_archivo_zip_bytes,
    redactar_estructura_diagnostico,
    redactar_texto_diagnostico,
)
from src.diagnostico_sondas import (
    APP_VERSION,
    WORKER_HEARTBEAT_MAX_AGE_SECONDS,
    clave_worker_heartbeat,
    evaluar_estado_global,
    leer_latido_archivo_local,
    parsear_latido_keydb,
    sondear_api,
    sondear_frontend_nginx,
    sondear_keydb,
    sondear_minio,
    sondear_postgres,
    sondear_worker,
)
from src.models import Usuario
from src.schemas import (
    ComponenteSaludResponse,
    DiagnosticoPaqueteRequest,
    DiagnosticoPaqueteResponse,
    DiagnosticoResumenResponse,
    UiEventoDiagnosticoRequest,
    UiEventoDiagnosticoResponse,
)

logger = logging.getLogger(__name__)

ROLES_DIAGNOSTICO: tuple[str, ...] = ("ADMINISTRADOR",)
DEFAULT_DIAGNOSTIC_LOG_LINES = 500
MAX_DIAGNOSTIC_LOG_LINES = 2000
MAX_UI_EVENTS_STORED = 500
WORKER_LOG_RING_SIZE = 500
PREVIEW_MAX_LINES = 100
DIAGNOSTIC_KEYDB_TTL_SECONDS = 7 * 86_400
WORKER_HEARTBEAT_TTL_SECONDS = 180

_API_STARTED_AT = time.monotonic()
_API_LOG_RING_BUFFER: deque[str] = deque(maxlen=MAX_DIAGNOSTIC_LOG_LINES)
_API_HANDLER_INSTALLED = False
_API_LOG_HANDLER: _ApiDiagnosticLogHandler | None = None
_UVICORN_LOGGERS: tuple[str, ...] = ("uvicorn.error", "uvicorn.access")

_WORKER_PENDING_LOGS: deque[str] = deque(maxlen=WORKER_LOG_RING_SIZE)
_WORKER_LOG_LOCK = threading.Lock()
_WORKER_RETRY_BACKED_UP: dict[int, int] = {}
_WORKER_HANDLER_INSTALLED = False

_LOCAL_UI_EVENTS_FALLBACK: dict[int, deque[dict[str, Any]]] = {}
_LOCAL_WORKER_LOGS_FALLBACK: dict[int, deque[str]] = {}

# Alias de compatibilidad para pruebas unitarias directas
_evaluar_estado_global = evaluar_estado_global
_leer_latido_archivo_local = leer_latido_archivo_local
_parsear_latido_keydb = parsear_latido_keydb
_sondear_frontend_nginx = sondear_frontend_nginx
_sondear_keydb = sondear_keydb
_sondear_minio = sondear_minio
_sondear_postgres = sondear_postgres
_sondear_worker = sondear_worker


def _clave_ui_eventos(condominio_id: int) -> str:
    return f"condo:diagnostics:ui_events:{condominio_id}"


def _clave_worker_logs(condominio_id: int) -> str:
    return f"condo:diagnostics:worker_logs:{condominio_id}"


def _formatear_registro_seguro(handler: logging.Handler, record: logging.LogRecord) -> str | None:
    try:
        bruto = handler.format(record)
    except (TypeError, ValueError, KeyError, AttributeError):
        return None
    limpio, _ = redactar_texto_diagnostico(bruto)
    return limpio


class _ApiDiagnosticLogHandler(logging.Handler):
    """Captura en memoria las últimas líneas INFO+ de la API FastAPI ya sanitizadas."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        linea = _formatear_registro_seguro(self, record)
        if linea is not None:
            _API_LOG_RING_BUFFER.append(linea)


class _WorkerDiagnosticLogHandler(logging.Handler):
    """Captura en memoria las últimas líneas INFO+ del Worker para volcado en KeyDB."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        linea = _formatear_registro_seguro(self, record)
        if linea is not None:
            with _WORKER_LOG_LOCK:
                _WORKER_PENDING_LOGS.append(linea)


def _asegurar_nivel_info(target_logger: logging.Logger) -> None:
    """Ajusta el umbral del logger a INFO si está en NOTSET o superior a INFO (evita pérdida de INFO)."""
    if target_logger.level == logging.NOTSET or target_logger.level > logging.INFO:
        target_logger.setLevel(logging.INFO)


def _vincular_loggers_uvicorn(handler: logging.Handler) -> None:
    """Adjunta el colector a loggers uvicorn cuando no propagan al logger raíz."""
    for nombre in _UVICORN_LOGGERS:
        uv_logger = logging.getLogger(nombre)
        if not uv_logger.propagate and handler not in uv_logger.handlers:
            uv_logger.addHandler(handler)


def instalar_handler_logs_api() -> None:
    """Instala de forma idempotente el colector circular INFO+ en el logger raíz y loggers uvicorn."""
    global _API_HANDLER_INSTALLED, _API_LOG_HANDLER
    root = logging.getLogger()
    _asegurar_nivel_info(root)
    if not _API_HANDLER_INSTALLED or _API_LOG_HANDLER is None:
        _API_LOG_HANDLER = _ApiDiagnosticLogHandler()
        root.addHandler(_API_LOG_HANDLER)
        _API_HANDLER_INSTALLED = True
        registrar_linea_log_api("INFO", "condominio.diagnostico", "Colector circular INFO+ de API inicializado.")
    _vincular_loggers_uvicorn(_API_LOG_HANDLER)


def instalar_handler_logs_worker() -> None:
    """Instala de forma idempotente el colector circular INFO+ en el logger raíz del Worker."""
    global _WORKER_HANDLER_INSTALLED
    root = logging.getLogger()
    _asegurar_nivel_info(root)
    if _WORKER_HANDLER_INSTALLED:
        return
    root.addHandler(_WorkerDiagnosticLogHandler())
    _WORKER_HANDLER_INSTALLED = True


def registrar_linea_log_api(nivel: str, origen: str, mensaje: str) -> None:
    """Registra una línea estructurada y sanitizada directamente en el Ring Buffer de la API."""
    marca = datetime.now(UTC).isoformat()
    limpio, _ = redactar_texto_diagnostico(mensaje)
    _API_LOG_RING_BUFFER.append(f"{marca} [{nivel.upper()}] {origen}: {limpio}")


def obtener_lineas_log_api(limite: int = DEFAULT_DIAGNOSTIC_LOG_LINES) -> list[str]:
    """Retorna las últimas N líneas INFO+ del Ring Buffer de la API."""
    tope = max(1, min(limite, MAX_DIAGNOSTIC_LOG_LINES))
    return list(_API_LOG_RING_BUFFER)[-tope:]


def reiniciar_estado_diagnostico_local() -> None:
    """Limpia buffers locales en memoria para aislamiento determinista de pruebas unitarias."""
    _API_LOG_RING_BUFFER.clear()
    with _WORKER_LOG_LOCK:
        _WORKER_PENDING_LOGS.clear()
        _WORKER_RETRY_BACKED_UP.clear()
    _LOCAL_UI_EVENTS_FALLBACK.clear()
    _LOCAL_WORKER_LOGS_FALLBACK.clear()


def _prefijo_ya_respaldado(condominio_id: int, pendientes: list[str], esperado: int) -> int:
    buf = _LOCAL_WORKER_LOGS_FALLBACK.get(condominio_id)
    if not buf or not 0 < esperado <= len(pendientes):
        return 0
    return esperado if list(buf)[-esperado:] == pendientes[:esperado] else 0


def _guardar_worker_logs_local(condominio_id: int, lineas: list[str]) -> None:
    if not lineas:
        return
    buf = _LOCAL_WORKER_LOGS_FALLBACK.setdefault(condominio_id, deque(maxlen=WORKER_LOG_RING_SIZE))
    buf.extend(lineas)


def _drenar_logs_worker_pendientes(condominio_id: int) -> tuple[list[str], int]:
    with _WORKER_LOG_LOCK:
        pendientes = list(_WORKER_PENDING_LOGS)
        _WORKER_PENDING_LOGS.clear()
        esperado = _WORKER_RETRY_BACKED_UP.pop(condominio_id, 0)
    return pendientes, _prefijo_ya_respaldado(condominio_id, pendientes, esperado)


def _reencolar_logs_worker_pendientes(condominio_id: int, no_entregadas: list[str]) -> None:
    """Re-encola líneas no entregadas al frente respetando orden cronológico y WORKER_LOG_RING_SIZE."""
    if not no_entregadas:
        return
    with _WORKER_LOG_LOCK:
        combinadas = [*no_entregadas, *_WORKER_PENDING_LOGS]
        _WORKER_PENDING_LOGS.clear()
        _WORKER_PENDING_LOGS.extend(combinadas[-WORKER_LOG_RING_SIZE:])
        descartadas = max(0, len(combinadas) - WORKER_LOG_RING_SIZE)
        _WORKER_RETRY_BACKED_UP[condominio_id] = max(0, len(no_entregadas) - descartadas)


async def _publicar_lineas_worker_en_keydb(
    redis_client: Any,
    condominio_id: int,
    lineas: list[str],
) -> int:
    if not lineas:
        return 0
    clave = _clave_worker_logs(condominio_id)
    entregadas = 0
    try:
        for linea in lineas:
            await redis_client.lpush(clave, linea)
            entregadas += 1
        await redis_client.ltrim(clave, 0, WORKER_LOG_RING_SIZE - 1)
        await redis_client.expire(clave, DIAGNOSTIC_KEYDB_TTL_SECONDS)
    except (RedisError, OSError):
        _reencolar_logs_worker_pendientes(condominio_id, lineas[entregadas:])
        return entregadas
    return entregadas


async def volcar_telemetria_worker_keydb(
    redis_client: Any,
    condominio_id: int,
    tareas_saludables: bool,
) -> int:
    """Vuelca líneas pendientes INFO+ y latido del worker hacia KeyDB con reintento ante fallos transitorios."""
    pendientes, ya_respaldadas = _drenar_logs_worker_pendientes(condominio_id)
    _guardar_worker_logs_local(condominio_id, pendientes[ya_respaldadas:])
    if redis_client is None:
        return len(pendientes)
    payload_hb = json.dumps(
        {
            "epoch": int(time.time()),
            "tareas_saludables": bool(tareas_saludables),
            "actualizado_en": datetime.now(UTC).isoformat(),
        }
    )
    try:
        await redis_client.set(clave_worker_heartbeat(condominio_id), payload_hb, ex=WORKER_HEARTBEAT_TTL_SECONDS)
        return await _publicar_lineas_worker_en_keydb(redis_client, condominio_id, pendientes)
    except (RedisError, OSError):
        _reencolar_logs_worker_pendientes(condominio_id, pendientes)
        return 0
    except (RuntimeError, AttributeError, TypeError):
        return 0


def _sanitizar_evento_ui(
    evento: UiEventoDiagnosticoRequest,
    actor_correo: str,
    actor_rol: str,
) -> dict[str, Any]:
    mensaje_limpio, _ = redactar_texto_diagnostico(evento.mensaje)
    url_limpia = redactar_texto_diagnostico(evento.url)[0] if evento.url else None
    return {
        "timestamp": evento.timestamp,
        "categoria": evento.categoria,
        "mensaje": mensaje_limpio,
        "ruta": evento.ruta,
        "status_code": evento.status_code,
        "url": url_limpia,
        "latencia_ms": evento.latencia_ms,
        "reportado_por": actor_correo,
        "rol_origen": actor_rol,
    }


def _guardar_evento_ui_local(condominio_id: int, registro: dict[str, Any]) -> int:
    buf = _LOCAL_UI_EVENTS_FALLBACK.setdefault(condominio_id, deque(maxlen=MAX_UI_EVENTS_STORED))
    buf.appendleft(registro)
    return len(buf)


async def registrar_evento_ui(
    redis_conn: Any,
    usuario: Usuario,
    evento: UiEventoDiagnosticoRequest,
) -> UiEventoDiagnosticoResponse:
    """Registra telemetría sanitizada de navegador en KeyDB (abierta a cualquier usuario activo)."""
    verificar_usuario_activo(usuario)
    condo_id = resolver_condominio_id(usuario)
    registro = _sanitizar_evento_ui(evento, str(usuario.correo), str(usuario.rol))
    if redis_conn is not None:
        try:
            clave = _clave_ui_eventos(condo_id)
            await redis_conn.lpush(clave, json.dumps(registro, ensure_ascii=False))
            await redis_conn.ltrim(clave, 0, MAX_UI_EVENTS_STORED - 1)
            await redis_conn.expire(clave, DIAGNOSTIC_KEYDB_TTL_SECONDS)
            total = int(await redis_conn.llen(clave))
            return UiEventoDiagnosticoResponse(registrado=True, total_en_buffer=total)
        except (RedisError, OSError, RuntimeError, AttributeError, TypeError):
            logger.debug("Fallback en memoria al almacenar evento UI de diagnóstico.")
    total_local = _guardar_evento_ui_local(condo_id, registro)
    return UiEventoDiagnosticoResponse(registrado=True, total_en_buffer=total_local)


def _decodificar_lista_json_segura(entradas: list[Any]) -> list[dict[str, Any]]:
    salida: list[dict[str, Any]] = []
    for item in entradas:
        raw = item.decode("utf-8", errors="replace") if isinstance(item, bytes) else str(item)
        with contextlib.suppress(json.JSONDecodeError, TypeError):
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                salida.append(parsed)
    return salida


async def _leer_eventos_ui_almacenados(redis_conn: Any, condominio_id: int, limite: int) -> list[dict[str, Any]]:
    tope = max(1, min(limite, MAX_UI_EVENTS_STORED))
    if redis_conn is not None:
        try:
            crudos = await redis_conn.lrange(_clave_ui_eventos(condominio_id), 0, tope - 1)
            return _decodificar_lista_json_segura(list(crudos))
        except (RedisError, OSError, RuntimeError, AttributeError, TypeError):
            logger.debug("Fallback local al leer eventos UI de KeyDB.")
    return list(_LOCAL_UI_EVENTS_FALLBACK.get(condominio_id, ()))[:tope]


def _decodificar_lineas_texto(entradas: list[Any]) -> list[str]:
    lineas: list[str] = []
    for item in entradas:
        texto = item.decode("utf-8", errors="replace") if isinstance(item, bytes) else str(item)
        limpio, _ = redactar_texto_diagnostico(texto)
        lineas.append(limpio)
    return list(reversed(lineas))


async def _leer_logs_worker(redis_conn: Any, condominio_id: int, limite: int) -> list[str]:
    tope = max(1, min(limite, WORKER_LOG_RING_SIZE))
    if redis_conn is not None:
        try:
            crudos = await redis_conn.lrange(_clave_worker_logs(condominio_id), 0, tope - 1)
            if crudos:
                return _decodificar_lineas_texto(list(crudos))
        except (RedisError, OSError, RuntimeError, AttributeError, TypeError):
            logger.debug("Fallback local al leer logs del worker desde KeyDB.")
    return list(_LOCAL_WORKER_LOGS_FALLBACK.get(condominio_id, ()))[-tope:]


async def _recolectar_snapshot_componentes(
    db: AsyncSession,
    redis_conn: Any,
    condominio_id: int,
    limite_lineas: int,
) -> tuple[list[ComponenteSaludResponse], list[str], list[str], list[dict[str, Any]]]:
    instalar_handler_logs_api()
    logs_api = obtener_lineas_log_api(limite_lineas)
    logs_worker = await _leer_logs_worker(redis_conn, condominio_id, limite_lineas)
    eventos_ui = await _leer_eventos_ui_almacenados(redis_conn, condominio_id, limite_lineas)
    uptime_seg = round(max(0.0, time.monotonic() - _API_STARTED_AT), 1)
    componentes = [
        sondear_api(uptime_seg, len(_API_LOG_RING_BUFFER)),
        await sondear_worker(redis_conn, condominio_id, len(logs_worker)),
        await sondear_postgres(db),
        await sondear_keydb(redis_conn),
        await sondear_minio(),
        await sondear_frontend_nginx(len(eventos_ui)),
    ]
    return componentes, logs_api, logs_worker, eventos_ui


async def obtener_resumen_diagnostico(
    db: AsyncSession,
    redis_conn: Any,
    usuario: Usuario,
    limite_lineas: int = DEFAULT_DIAGNOSTIC_LOG_LINES,
) -> DiagnosticoResumenResponse:
    """Genera resumen en vivo de todos los componentes y vista previa sanitizada (solo ADMINISTRADOR)."""
    verificar_roles(usuario, ROLES_DIAGNOSTICO)
    condo_id = resolver_condominio_id(usuario)
    tope = max(50, min(limite_lineas, MAX_DIAGNOSTIC_LOG_LINES))
    componentes, logs_api, logs_worker, eventos_ui = await _recolectar_snapshot_componentes(
        db,
        redis_conn,
        condo_id,
        tope,
    )
    vista_max = min(tope, PREVIEW_MAX_LINES)
    return DiagnosticoResumenResponse(
        estado_general=evaluar_estado_global(componentes),
        version=APP_VERSION,
        entorno=os.getenv("APP_ENV", "development").strip(),
        condominio_id=condo_id,
        generado_en=datetime.now(UTC),
        limite_lineas=tope,
        componentes=componentes,
        conteo_lineas_api=len(logs_api),
        conteo_lineas_worker=len(logs_worker),
        conteo_eventos_frontend=len(eventos_ui),
        logs_api_recientes=logs_api[-vista_max:],
        logs_worker_recientes=logs_worker[-vista_max:],
        eventos_frontend_recientes=eventos_ui[:vista_max],
    )


def _huella_evento_ui(ev: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(ev.get("timestamp", "")),
        str(ev.get("categoria", "")),
        str(ev.get("mensaje", "")),
        str(ev.get("ruta", "")),
    )


def _sanitizar_candidatos_frontend(
    eventos_navegador: list[UiEventoDiagnosticoRequest],
    eventos_keydb: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    crudos = [
        *({**item.model_dump(), "origen": "navegador"} for item in eventos_navegador),
        *({**item, "origen": item.get("origen", "keydb")} for item in eventos_keydb),
    ]
    limpios, redactados = redactar_estructura_diagnostico(crudos)
    return list(limpios), redactados


def _deduplicar_eventos_frontend(
    candidatos: list[dict[str, Any]],
    limite: int,
) -> list[dict[str, Any]]:
    combinados: list[dict[str, Any]] = []
    vistos: set[tuple[str, str, str, str]] = set()
    for ev in candidatos:
        huella = _huella_evento_ui(ev)
        if huella in vistos:
            continue
        vistos.add(huella)
        combinados.append(ev)
        if len(combinados) >= limite:
            break
    return combinados


def _combinar_eventos_frontend(
    eventos_navegador: list[UiEventoDiagnosticoRequest],
    eventos_keydb: list[dict[str, Any]],
    limite: int,
) -> list[dict[str, Any]]:
    candidatos, _ = _sanitizar_candidatos_frontend(eventos_navegador, eventos_keydb)
    return _deduplicar_eventos_frontend(candidatos, limite)


def _armar_archivos_paquete(
    *,
    condominio_id: int,
    usuario: Usuario,
    solicitud: DiagnosticoPaqueteRequest,
    componentes: list[ComponenteSaludResponse],
    logs_api: list[str],
    logs_worker: list[str],
    eventos_frontend: list[dict[str, Any]],
    secretos_redactados: int = 0,
) -> dict[str, str]:
    ahora_iso = datetime.now(UTC).isoformat()
    api_texto = (
        "\n".join(logs_api)
        if logs_api
        else f"{ahora_iso} [INFO] condominio.api: Ring buffer inicializado sin eventos adicionales."
    )
    worker_texto = (
        "\n".join(logs_worker)
        if logs_worker
        else f"{ahora_iso} [INFO] condominio.worker: Sin líneas recientes reportadas en KeyDB."
    )
    notas_limpias, _ = redactar_texto_diagnostico((solicitud.notas_operador or "").strip())
    correo_limpio, _ = redactar_texto_diagnostico(str(usuario.correo))
    estado_componentes, _ = redactar_estructura_diagnostico([c.model_dump() for c in componentes])
    eventos_limpios, _ = redactar_estructura_diagnostico(eventos_frontend)
    metadatos = {
        "producto": "Condominio App",
        "version": APP_VERSION,
        "entorno": os.getenv("APP_ENV", "development").strip(),
        "generado_en": ahora_iso,
        "condominio_id": condominio_id,
        "solicitado_por_rol": usuario.rol,
        "solicitado_por_correo": correo_limpio,
        "plataforma": platform.platform(),
        "python_version": platform.python_version(),
        "limite_lineas_por_componente": solicitud.limite_lineas,
        "notas_operador": notas_limpias,
        "estado_general": evaluar_estado_global(componentes),
        "secretos_redactados": secretos_redactados,
        "conteos": {
            "api_logs": len(logs_api),
            "worker_logs": len(logs_worker),
            "frontend_eventos": len(eventos_limpios),
        },
    }
    return {
        "metadata.json": json.dumps(metadatos, indent=2, ensure_ascii=False),
        "components/components_status.json": json.dumps(estado_componentes, indent=2, ensure_ascii=False),
        "backend/api_logs.log": api_texto,
        "worker/worker_logs.log": worker_texto,
        "frontend/ui_logs.json": json.dumps(eventos_limpios, indent=2, ensure_ascii=False),
    }


async def construir_paquete_soporte(
    db: AsyncSession,
    redis_conn: Any,
    usuario: Usuario,
    solicitud: DiagnosticoPaqueteRequest,
) -> DiagnosticoPaqueteResponse:
    """Ensambla y sanitiza el paquete .zip o .tar.gz con logs de todos los componentes (solo ADMINISTRADOR)."""
    verificar_roles(usuario, ROLES_DIAGNOSTICO)
    condo_id = resolver_condominio_id(usuario)
    componentes, logs_api, logs_worker, eventos_keydb = await _recolectar_snapshot_componentes(
        db,
        redis_conn,
        condo_id,
        solicitud.limite_lineas,
    )
    candidatos_ui, cnt_ui = _sanitizar_candidatos_frontend(solicitud.eventos_frontend, eventos_keydb)
    eventos_combinados = _deduplicar_eventos_frontend(candidatos_ui, solicitud.limite_lineas)
    logs_api_limpios, cnt_api = redactar_estructura_diagnostico(logs_api)
    logs_worker_limpios, cnt_worker = redactar_estructura_diagnostico(logs_worker)
    _, cnt_notas = redactar_texto_diagnostico((solicitud.notas_operador or "").strip())
    _, cnt_comps = redactar_estructura_diagnostico([c.model_dump() for c in componentes])
    redactados = cnt_ui + cnt_api + cnt_worker + cnt_notas + cnt_comps
    limpios = _armar_archivos_paquete(
        condominio_id=condo_id,
        usuario=usuario,
        solicitud=solicitud,
        componentes=componentes,
        logs_api=list(logs_api_limpios),
        logs_worker=list(logs_worker_limpios),
        eventos_frontend=eventos_combinados,
        secretos_redactados=redactados,
    )
    momento = datetime.now(UTC)
    filename, content_type = construir_nombre_y_mime_paquete(solicitud.formato, momento)
    archivo_bytes = (
        crear_archivo_targz_bytes(limpios) if solicitud.formato == "tar.gz" else crear_archivo_zip_bytes(limpios)
    )
    return DiagnosticoPaqueteResponse(
        filename=filename,
        formato=solicitud.formato,
        content_type=content_type,
        tamano_bytes=len(archivo_bytes),
        secretos_redactados=redactados,
        archivos_incluidos=list(limpios.keys()),
        generado_en=momento,
        paquete_base64=base64.b64encode(archivo_bytes).decode("ascii"),
    )


__all__ = [
    "APP_VERSION",
    "DEFAULT_DIAGNOSTIC_LOG_LINES",
    "MAX_DIAGNOSTIC_LOG_LINES",
    "ROLES_DIAGNOSTICO",
    "WORKER_HEARTBEAT_MAX_AGE_SECONDS",
    "WORKER_LOG_RING_SIZE",
    "_ApiDiagnosticLogHandler",
    "_WorkerDiagnosticLogHandler",
    "_combinar_eventos_frontend",
    "_decodificar_lineas_texto",
    "_decodificar_lista_json_segura",
    "_evaluar_estado_global",
    "_leer_latido_archivo_local",
    "_parsear_latido_keydb",
    "_sondear_frontend_nginx",
    "_sondear_keydb",
    "_sondear_minio",
    "_sondear_postgres",
    "_sondear_worker",
    "construir_paquete_soporte",
    "instalar_handler_logs_api",
    "instalar_handler_logs_worker",
    "obtener_lineas_log_api",
    "obtener_resumen_diagnostico",
    "registrar_evento_ui",
    "registrar_linea_log_api",
    "reiniciar_estado_diagnostico_local",
    "volcar_telemetria_worker_keydb",
]
