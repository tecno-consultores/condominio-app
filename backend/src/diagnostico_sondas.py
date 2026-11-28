# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Sondas en vivo de componentes de infraestructura para el panel de diagnóstico (Hito 27)."""

from __future__ import annotations

import contextlib
import json
import os
import platform
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.diagnostico_sanitizador import redactar_texto_diagnostico
from src.schemas import ComponenteSaludResponse, EstadoComponenteDiagnostico, EstadoGlobalDiagnostico
from src.worker_media import env_flag, normalize_minio_endpoint
from src.worker_scheduler import _MEDIA_DLQ, _MEDIA_QUEUE, _NOTIFICATIONS_DLQ, _NOTIFICATIONS_QUEUE

APP_VERSION = "1.2.0"
WORKER_HEARTBEAT_MAX_AGE_SECONDS = 90
HTTP_PROBE_TIMEOUT_SECONDS = 2.0
_COMPONENTES_CRITICOS: frozenset[str] = frozenset({"postgres", "keydb"})
_ESTADOS_DEGRADADOS: frozenset[str] = frozenset({"unhealthy", "degraded"})


def clave_worker_heartbeat(condominio_id: int) -> str:
    """Clave KeyDB donde el worker publica su latido periódico por condominio."""
    return f"condo:diagnostics:worker_heartbeat:{condominio_id}"


def sondear_api(uptime_segundos: float, lineas_api: int) -> ComponenteSaludResponse:
    """Retorna el estado en vivo de la instancia FastAPI que atiende la solicitud."""
    entorno = os.getenv("APP_ENV", "development").strip()
    return ComponenteSaludResponse(
        componente="api",
        nombre="API FastAPI",
        estado="healthy",
        detectado=True,
        latencia_ms=0.0,
        detalle=f"v{APP_VERSION} · Python {platform.python_version()} · {entorno} · uptime {uptime_segundos}s",
        lineas_disponibles=lineas_api,
    )


async def sondear_postgres(db: AsyncSession) -> ComponenteSaludResponse:
    """Ejecuta una sonda SQL real SELECT 1 contra el motor activo (PostgreSQL 17 / SQLite)."""
    inicio = time.perf_counter()
    try:
        await db.execute(text("SELECT 1"))
        latencia = round((time.perf_counter() - inicio) * 1000.0, 2)
        bind = db.get_bind()
        motor = getattr(getattr(bind, "dialect", None), "name", "sql")
        return ComponenteSaludResponse(
            componente="postgres",
            nombre="Base de Datos (PostgreSQL 17)",
            estado="healthy",
            detectado=True,
            latencia_ms=latencia,
            detalle=f"Motor activo ({motor}) respondió SELECT 1 correctamente.",
        )
    except (SQLAlchemyError, OSError, RuntimeError) as exc:
        latencia = round((time.perf_counter() - inicio) * 1000.0, 2)
        err_limpio, _ = redactar_texto_diagnostico(str(exc))
        return ComponenteSaludResponse(
            componente="postgres",
            nombre="Base de Datos (PostgreSQL 17)",
            estado="unhealthy",
            detectado=False,
            latencia_ms=latencia,
            detalle=f"Fallo de conexión SQL: {err_limpio[:180]}",
        )


async def sondear_keydb(redis_conn: Any) -> ComponenteSaludResponse:
    """Ejecuta PING real contra KeyDB sin usar comandos bloqueados como CONFIG/DEBUG."""
    if redis_conn is None:
        return ComponenteSaludResponse(
            componente="keydb",
            nombre="KeyDB (Caché, Pub/Sub y Colas)",
            estado="not_detected",
            detectado=False,
            detalle="Cliente KeyDB no inicializado en este entorno.",
        )
    inicio = time.perf_counter()
    try:
        await redis_conn.ping()
        latencia = round((time.perf_counter() - inicio) * 1000.0, 2)
        return ComponenteSaludResponse(
            componente="keydb",
            nombre="KeyDB (Caché, Pub/Sub y Colas)",
            estado="healthy",
            detectado=True,
            latencia_ms=latencia,
            detalle="PING respondido correctamente por KeyDB.",
        )
    except (RedisError, OSError, RuntimeError, AttributeError, TypeError) as exc:
        latencia = round((time.perf_counter() - inicio) * 1000.0, 2)
        err_limpio, _ = redactar_texto_diagnostico(str(exc))
        return ComponenteSaludResponse(
            componente="keydb",
            nombre="KeyDB (Caché, Pub/Sub y Colas)",
            estado="unhealthy",
            detectado=False,
            latencia_ms=latencia,
            detalle=f"Error PING KeyDB: {err_limpio[:180]}",
        )


def leer_latido_archivo_local() -> tuple[int, bool] | None:
    """Lee la frescura del marcador local de latido del worker si existe en disco."""
    ruta_raw = os.getenv("WORKER_HEARTBEAT_PATH", "").strip()
    ruta = Path(ruta_raw) if ruta_raw else Path(tempfile.gettempdir()) / "worker_heartbeat"
    if not ruta.is_file():
        return None
    with contextlib.suppress(OSError):
        edad = max(0, int(time.time() - ruta.stat().st_mtime))
        return edad, True
    return None


def parsear_latido_keydb(raw: Any) -> tuple[int, bool] | None:
    """Decodifica el JSON de latido publicado por el worker en KeyDB."""
    if raw is None:
        return None
    texto = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
    with contextlib.suppress(json.JSONDecodeError, ValueError, TypeError):
        data = json.loads(texto)
        if isinstance(data, dict) and isinstance(data.get("epoch"), int):
            edad = max(0, int(time.time()) - int(data["epoch"]))
            return edad, bool(data.get("tareas_saludables", True))
    return None


async def _obtener_profundidad_colas_worker(redis_conn: Any) -> tuple[int, int]:
    if redis_conn is None:
        return 0, 0
    try:
        pend = int(await redis_conn.llen(_NOTIFICATIONS_QUEUE)) + int(await redis_conn.llen(_MEDIA_QUEUE))
        dlq = int(await redis_conn.llen(_NOTIFICATIONS_DLQ)) + int(await redis_conn.llen(_MEDIA_DLQ))
        return pend, dlq
    except (RedisError, OSError, RuntimeError, AttributeError, TypeError):
        return 0, 0


async def _resolver_latido_worker(redis_conn: Any, condominio_id: int) -> tuple[int, bool] | None:
    if redis_conn is not None:
        with contextlib.suppress(RedisError, OSError, RuntimeError, AttributeError, TypeError):
            latido = parsear_latido_keydb(await redis_conn.get(clave_worker_heartbeat(condominio_id)))
            if latido is not None:
                return latido
    return leer_latido_archivo_local()


def _estado_worker_desde_latido(edad_seg: int, tareas_ok: bool, dlq: int) -> EstadoComponenteDiagnostico:
    if edad_seg <= WORKER_HEARTBEAT_MAX_AGE_SECONDS and tareas_ok and dlq == 0:
        return "healthy"
    return "degraded"


async def sondear_worker(redis_conn: Any, condominio_id: int, lineas_worker: int) -> ComponenteSaludResponse:
    """Inspecciona el latido del worker en KeyDB/disco y profundidad de colas/DLQ."""
    latido = await _resolver_latido_worker(redis_conn, condominio_id)
    pendientes, dlq = await _obtener_profundidad_colas_worker(redis_conn)
    if latido is None:
        return ComponenteSaludResponse(
            componente="worker",
            nombre="Worker Asíncrono (SMTP/AVIF/LPH)",
            estado="not_detected",
            detectado=False,
            detalle=f"Sin latido reciente en KeyDB ni disco local · colas={pendientes}, dlq={dlq}.",
            lineas_disponibles=lineas_worker,
        )
    edad_seg, tareas_ok = latido
    estado = _estado_worker_desde_latido(edad_seg, tareas_ok, dlq)
    return ComponenteSaludResponse(
        componente="worker",
        nombre="Worker Asíncrono (SMTP/AVIF/LPH)",
        estado=estado,
        detectado=True,
        detalle=f"Latido hace {edad_seg}s · tareas_ok={tareas_ok} · colas={pendientes} · dlq={dlq}.",
        lineas_disponibles=lineas_worker,
    )


async def sondear_http_interno(
    componente: str,
    nombre: str,
    url: str,
    *,
    lineas_disponibles: int | None = None,
) -> ComponenteSaludResponse:
    """Sondea un endpoint HTTP interno de infraestructura configurado por variable de entorno."""
    inicio = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=HTTP_PROBE_TIMEOUT_SECONDS) as client:
            resp = await client.get(url)
        latencia = round((time.perf_counter() - inicio) * 1000.0, 2)
        if 200 <= resp.status_code < 300:
            return ComponenteSaludResponse(
                componente=componente,
                nombre=nombre,
                estado="healthy",
                detectado=True,
                latencia_ms=latencia,
                detalle=f"Sonda HTTP {resp.status_code} OK.",
                lineas_disponibles=lineas_disponibles,
            )
        return ComponenteSaludResponse(
            componente=componente,
            nombre=nombre,
            estado="unhealthy",
            detectado=True,
            latencia_ms=latencia,
            detalle=f"Sonda HTTP retornó código {resp.status_code}.",
            lineas_disponibles=lineas_disponibles,
        )
    except (httpx.HTTPError, OSError) as exc:
        latencia = round((time.perf_counter() - inicio) * 1000.0, 2)
        err_limpio, _ = redactar_texto_diagnostico(str(exc))
        return ComponenteSaludResponse(
            componente=componente,
            nombre=nombre,
            estado="unhealthy",
            detectado=False,
            latencia_ms=latencia,
            detalle=f"Sonda HTTP inaccesible: {err_limpio[:160]}",
            lineas_disponibles=lineas_disponibles,
        )


async def sondear_minio() -> ComponenteSaludResponse:
    """Sondea la salud HTTP live de MinIO S3 cuando MINIO_ENDPOINT está configurado."""
    raw_endpoint = os.getenv("MINIO_ENDPOINT", "").strip()
    if not raw_endpoint:
        return ComponenteSaludResponse(
            componente="minio",
            nombre="Almacenamiento MinIO S3",
            estado="not_configured",
            detectado=False,
            detalle="MINIO_ENDPOINT no configurado en este entorno.",
        )
    endpoint = normalize_minio_endpoint(raw_endpoint, env_flag("MINIO_USE_SSL", False))
    return await sondear_http_interno("minio", "Almacenamiento MinIO S3", f"{endpoint}/minio/health/live")


async def sondear_frontend_nginx(eventos_ui_total: int) -> ComponenteSaludResponse:
    """Sondea /nginx-health del contenedor Frontend cuando FRONTEND_HEALTH_URL está configurado."""
    health_url = os.getenv("FRONTEND_HEALTH_URL", "").strip()
    if not health_url:
        return ComponenteSaludResponse(
            componente="frontend_nginx",
            nombre="Frontend SPA / Nginx",
            estado="not_configured",
            detectado=False,
            detalle=f"Sonda Nginx no configurada · {eventos_ui_total} evento(s) UI capturados.",
            lineas_disponibles=eventos_ui_total,
        )
    return await sondear_http_interno(
        "frontend_nginx",
        "Frontend SPA / Nginx",
        health_url,
        lineas_disponibles=eventos_ui_total,
    )


def _es_componente_critico_caido(comp: ComponenteSaludResponse) -> bool:
    return comp.estado == "unhealthy" and comp.componente in _COMPONENTES_CRITICOS


def evaluar_estado_global(componentes: list[ComponenteSaludResponse]) -> EstadoGlobalDiagnostico:
    """Deriva el estado consolidado del despliegue (HEALTHY/DEGRADED/CRITICAL)."""
    for comp in componentes:
        if _es_componente_critico_caido(comp):
            return "CRITICAL"
    for comp in componentes:
        if comp.estado in _ESTADOS_DEGRADADOS:
            return "DEGRADED"
    return "HEALTHY"
