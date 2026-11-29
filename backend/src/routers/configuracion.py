# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Rutas de configuración de módulos opcionales (feature flags), timeout y política 2FA (Hito 28)."""

from __future__ import annotations

import logging

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.configuracion_service import (
    actualizar_configuracion_condominio,
    obtener_configuracion_condominio,
)
from src.database import DEFAULT_CONDOMINIO_ID, get_db
from src.dependencies import (
    IdempotentAPIRoute,
    exigir_idempotencia,
    get_current_user,
    verificar_roles,
    verificar_usuario_activo,
)
from src.models import Usuario
from src.redis_client import get_redis_client
from src.schemas import ConfiguracionCondominioResponse, ConfiguracionCondominioUpdateRequest

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/sistema/configuracion", tags=["Configuracion"], route_class=IdempotentAPIRoute)

_ROLES_CONFIG = ("ADMINISTRADOR",)


def _resolver_condo_id(usuario: Usuario) -> int:
    raw = getattr(usuario, "condominio_id", DEFAULT_CONDOMINIO_ID)
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return raw
    return DEFAULT_CONDOMINIO_ID


@router.get(
    "/funciones",
    response_model=ConfiguracionCondominioResponse,
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "Usuario inactivo o pendiente de aprobación"},
    },
)
async def obtener_funciones_condominio(
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario: Usuario = Depends(get_current_user),
) -> ConfiguracionCondominioResponse:
    """Devuelve los 9 feature flags activos, timeouts de inactividad y política 2FA del condominio."""
    verificar_usuario_activo(usuario, permitir_cambio_clave_pendiente=True)
    return await obtener_configuracion_condominio(db, redis_conn, _resolver_condo_id(usuario))


@router.put(
    "/funciones",
    response_model=ConfiguracionCondominioResponse,
    dependencies=[Depends(exigir_idempotencia("configuracion_funciones", roles=_ROLES_CONFIG))],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes (exclusivo ADMINISTRADOR)"},
        409: {"description": "Idempotency-Key repetida con payload distinto"},
        422: {"description": "Parámetros de configuración inválidos"},
    },
)
async def actualizar_funciones_condominio(
    datos: ConfiguracionCondominioUpdateRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario: Usuario = Depends(get_current_user),
) -> ConfiguracionCondominioResponse:
    """Actualiza los 9 módulos conmutables, timeouts de sesión y política 2FA (exclusivo ADMINISTRADOR)."""
    verificar_roles(usuario, _ROLES_CONFIG)
    condo_id = _resolver_condo_id(usuario)
    config = await actualizar_configuracion_condominio(db, redis_conn, condo_id, datos)
    logger.info("Configuración de módulos actualizada para condominio_id=%s por usuario_id=%s", condo_id, usuario.id)
    return config
