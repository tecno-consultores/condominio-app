# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Servicio de configuración del condominio: feature flags (9 módulos), timeout y política 2FA (Hito 28)."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from fastapi import Depends, HTTPException, status
from redis.exceptions import RedisError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.database import DEFAULT_CONDOMINIO_ID, bind_rls_tenant, get_db
from src.dependencies import get_current_user
from src.models import ConfiguracionCondominio, Usuario
from src.realtime_pubsub import RealtimeEvent, publish_realtime_event
from src.redis_client import get_redis_client
from src.schemas import (
    ConfiguracionCondominioResponse,
    ConfiguracionCondominioUpdateRequest,
    FuncionesActivasSchema,
)

logger = logging.getLogger(__name__)

FEATURE_FLAGS_CATALOGO: tuple[str, ...] = (
    "paqueteria_garita",
    "pases_visita_qr",
    "areas_sociales",
    "cartas_consulta",
    "galeria_voceros",
    "tareas_conserjeria",
    "bitacora_actas",
    "incidencias",
    "complementos_estacionamiento_maletero",
)
DEFAULT_FEATURE_FLAGS: dict[str, bool] = {flag: True for flag in FEATURE_FLAGS_CATALOGO}
DEFAULT_TIMEOUT_ADMIN_MIN = 15
DEFAULT_TIMEOUT_RESIDENTE_MIN = 30
CONFIG_CACHE_TTL_SECONDS = 300


def build_config_cache_key(condominio_id: int) -> str:
    """Construye la clave de caché KeyDB aislada por condominio."""
    return f"condo:config:{int(condominio_id)}"


def _cargar_json_dict_seguro(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def parse_funciones_json(raw: str | None) -> dict[str, bool]:
    """Combina el JSON persistido con el catálogo por defecto (todos los flags True)."""
    merged = dict(DEFAULT_FEATURE_FLAGS)
    parsed = _cargar_json_dict_seguro(raw)
    for flag in FEATURE_FLAGS_CATALOGO:
        val = parsed.get(flag)
        if isinstance(val, bool):
            merged[flag] = val
    return merged


def serialize_funciones_json(funciones: Mapping[str, bool]) -> str:
    """Serializa el mapa de 9 feature flags en formato JSON determinista."""
    normalized = {flag: bool(funciones.get(flag, True)) for flag in FEATURE_FLAGS_CATALOGO}
    return json.dumps(normalized, sort_keys=True, separators=(",", ":"))


def _config_default(condominio_id: int) -> ConfiguracionCondominioResponse:
    return ConfiguracionCondominioResponse(
        condominio_id=int(condominio_id),
        funciones=FuncionesActivasSchema(**DEFAULT_FEATURE_FLAGS),
        timeout_inactividad_admin_min=DEFAULT_TIMEOUT_ADMIN_MIN,
        timeout_inactividad_residente_min=DEFAULT_TIMEOUT_RESIDENTE_MIN,
        exigir_2fa_privilegiados=False,
        actualizado_en=None,
    )


def _row_a_response(row: ConfiguracionCondominio) -> ConfiguracionCondominioResponse:
    return ConfiguracionCondominioResponse(
        condominio_id=int(row.condominio_id),
        funciones=FuncionesActivasSchema(**parse_funciones_json(row.funciones_activas_json)),
        timeout_inactividad_admin_min=int(row.timeout_inactividad_admin_min),
        timeout_inactividad_residente_min=int(row.timeout_inactividad_residente_min),
        exigir_2fa_privilegiados=bool(row.exigir_2fa_privilegiados),
        actualizado_en=row.actualizado_en,
    )


def _decodificar_cache_payload(raw: Any) -> ConfiguracionCondominioResponse | None:
    if not isinstance(raw, (str, bytes)):
        return None
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    try:
        return ConfiguracionCondominioResponse.model_validate_json(text)
    except ValueError:
        return None


async def _leer_config_cache(redis_conn: Any, condominio_id: int) -> ConfiguracionCondominioResponse | None:
    if redis_conn is None or not hasattr(redis_conn, "get"):
        return None
    try:
        raw = await redis_conn.get(build_config_cache_key(condominio_id))
    except (RedisError, OSError, RuntimeError, TypeError) as exc:
        logger.warning("Fallo leyendo caché de configuración en KeyDB: %s", exc)
        return None
    return _decodificar_cache_payload(raw)


async def _guardar_config_cache(redis_conn: Any, config: ConfiguracionCondominioResponse) -> None:
    if redis_conn is None or not hasattr(redis_conn, "setex"):
        return
    try:
        await redis_conn.setex(
            build_config_cache_key(config.condominio_id),
            CONFIG_CACHE_TTL_SECONDS,
            config.model_dump_json(),
        )
    except (RedisError, OSError, RuntimeError, TypeError) as exc:
        logger.warning("Fallo guardando caché de configuración en KeyDB: %s", exc)


async def _invalidar_config_cache(redis_conn: Any, condominio_id: int) -> None:
    if redis_conn is None or not hasattr(redis_conn, "delete"):
        return
    try:
        await redis_conn.delete(build_config_cache_key(condominio_id))
    except (RedisError, OSError, RuntimeError, TypeError) as exc:
        logger.warning("Fallo invalidando caché de configuración en KeyDB: %s", exc)


async def obtener_configuracion_condominio(
    db: AsyncSession,
    redis_conn: Any,
    condominio_id: int,
) -> ConfiguracionCondominioResponse:
    """Obtiene la configuración efectiva del condominio con caché en KeyDB y fallback seguro a BD."""
    cached = await _leer_config_cache(redis_conn, condominio_id)
    if cached is not None:
        return cached
    await bind_rls_tenant(db, condominio_id)
    res = await db.execute(
        select(ConfiguracionCondominio).where(ConfiguracionCondominio.condominio_id == int(condominio_id))
    )
    row = res.scalars().first()
    config = _row_a_response(row) if row is not None else _config_default(condominio_id)
    await _guardar_config_cache(redis_conn, config)
    return config


def _aplicar_campos_config(
    row: ConfiguracionCondominio,
    funciones_json: str,
    datos: ConfiguracionCondominioUpdateRequest,
    ahora: datetime,
) -> None:
    row.funciones_activas_json = funciones_json
    row.timeout_inactividad_admin_min = int(datos.timeout_inactividad_admin_min)
    row.timeout_inactividad_residente_min = int(datos.timeout_inactividad_residente_min)
    row.exigir_2fa_privilegiados = bool(datos.exigir_2fa_privilegiados)
    row.actualizado_en = ahora


async def _buscar_config_row(db: AsyncSession, condominio_id: int) -> ConfiguracionCondominio | None:
    res = await db.execute(
        select(ConfiguracionCondominio).where(ConfiguracionCondominio.condominio_id == int(condominio_id))
    )
    return res.scalars().first()


async def _upsert_configuracion_row(
    db: AsyncSession,
    condominio_id: int,
    datos: ConfiguracionCondominioUpdateRequest,
) -> ConfiguracionCondominio:
    await bind_rls_tenant(db, condominio_id)
    row = await _buscar_config_row(db, condominio_id)
    funciones_json = serialize_funciones_json(datos.funciones.model_dump())
    ahora = datetime.now(UTC)
    if row is None:
        row = ConfiguracionCondominio(condominio_id=int(condominio_id))
        _aplicar_campos_config(row, funciones_json, datos, ahora)
        db.add(row)
    else:
        _aplicar_campos_config(row, funciones_json, datos, ahora)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        await bind_rls_tenant(db, condominio_id)
        existing = await _buscar_config_row(db, condominio_id)
        if existing is None:
            raise
        _aplicar_campos_config(existing, funciones_json, datos, ahora)
        await db.commit()
        row = existing
    await db.refresh(row)
    return row


async def actualizar_configuracion_condominio(
    db: AsyncSession,
    redis_conn: Any,
    condominio_id: int,
    datos: ConfiguracionCondominioUpdateRequest,
) -> ConfiguracionCondominioResponse:
    """Persiste la configuración, invalida KeyDB y difunde evento WebSocket CONFIGURACION_ACTUALIZADA."""
    row = await _upsert_configuracion_row(db, condominio_id, datos)
    config = _row_a_response(row)
    await _invalidar_config_cache(redis_conn, condominio_id)
    await publish_realtime_event(
        redis_conn,
        RealtimeEvent(
            tipo="CONFIGURACION_ACTUALIZADA",
            condominio_id=int(condominio_id),
            titulo="Configuración del condominio actualizada",
            detalle="Los módulos activos y políticas de sesión fueron actualizados.",
        ),
    )
    return config


def _resolver_condo_usuario(usuario: Usuario) -> int:
    raw = getattr(usuario, "condominio_id", DEFAULT_CONDOMINIO_ID)
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return raw
    return DEFAULT_CONDOMINIO_ID


async def verificar_funcion_activa(
    db: AsyncSession,
    redis_conn: Any,
    condominio_id: int,
    feature_key: str,
) -> None:
    """Bloquea con HTTP 403 si el módulo opcional fue deshabilitado por el administrador."""
    if feature_key not in FEATURE_FLAGS_CATALOGO:
        raise ValueError(f"Feature flag desconocido: {feature_key}")
    config = await obtener_configuracion_condominio(db, redis_conn, condominio_id)
    if not getattr(config.funciones, feature_key, True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"El módulo '{feature_key}' está deshabilitado por el administrador del condominio.",
        )


def exigir_funcion_activa(feature_key: str) -> Callable[..., Awaitable[None]]:
    """Dependencia FastAPI que exige un módulo opcional habilitado para el condominio activo."""
    if feature_key not in FEATURE_FLAGS_CATALOGO:
        raise ValueError(f"Feature flag desconocido: {feature_key}")

    async def _dependency(
        usuario: Usuario = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
        redis_conn: aioredis.Redis = Depends(get_redis_client),
    ) -> None:
        await verificar_funcion_activa(db, redis_conn, _resolver_condo_usuario(usuario), feature_key)

    return _dependency
