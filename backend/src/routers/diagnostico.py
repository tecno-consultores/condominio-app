# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Rutas de diagnóstico multi-componente y paquete de soporte 1-Click (exclusivo ADMINISTRADOR, sin SIEM)."""

from __future__ import annotations

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.dependencies import (
    IdempotentAPIRoute,
    exigir_idempotencia,
    get_current_user,
    verificar_roles,
    verificar_usuario_activo,
)
from src.diagnostico_service import (
    DEFAULT_DIAGNOSTIC_LOG_LINES,
    MAX_DIAGNOSTIC_LOG_LINES,
    ROLES_DIAGNOSTICO,
    construir_paquete_soporte,
    obtener_resumen_diagnostico,
    registrar_evento_ui,
)
from src.models import Usuario
from src.redis_client import get_redis_client
from src.schemas import (
    DiagnosticoPaqueteRequest,
    DiagnosticoPaqueteResponse,
    DiagnosticoResumenResponse,
    UiEventoDiagnosticoRequest,
    UiEventoDiagnosticoResponse,
)

router = APIRouter(
    prefix="/api/sistema/diagnostico",
    tags=["Diagnóstico y Soporte"],
    route_class=IdempotentAPIRoute,
    responses={401: {"description": "No autenticado"}},
)


@router.get(
    "/resumen",
    response_model=DiagnosticoResumenResponse,
    responses={
        403: {"description": "Acceso exclusivo para el rol técnico ADMINISTRADOR"},
    },
)
async def consultar_resumen_diagnostico(
    lineas: int = Query(default=DEFAULT_DIAGNOSTIC_LOG_LINES, ge=50, le=MAX_DIAGNOSTIC_LOG_LINES),
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario: Usuario = Depends(get_current_user),
) -> DiagnosticoResumenResponse:
    """Retorna salud en vivo de todos los componentes y vista previa sanitizada de logs (solo ADMINISTRADOR)."""
    verificar_roles(usuario, ROLES_DIAGNOSTICO)
    return await obtener_resumen_diagnostico(db, redis_conn, usuario, limite_lineas=lineas)


@router.post(
    "/ui-eventos",
    response_model=UiEventoDiagnosticoResponse,
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        403: {"description": "Usuario fantasma sin activar"},
    },
)
async def registrar_evento_ui_diagnostico(
    evento: UiEventoDiagnosticoRequest,
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario: Usuario = Depends(get_current_user),
) -> UiEventoDiagnosticoResponse:
    """Ingesta silenciosa y sanitizada de errores/eventos del navegador hacia KeyDB para diagnóstico."""
    verificar_usuario_activo(usuario)
    return await registrar_evento_ui(redis_conn, usuario, evento)


@router.post(
    "/paquete",
    response_model=DiagnosticoPaqueteResponse,
    dependencies=[Depends(exigir_idempotencia("diagnostico_paquete", roles=ROLES_DIAGNOSTICO))],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        403: {"description": "Descarga exclusiva para el rol técnico ADMINISTRADOR"},
        409: {"description": "Solicitud duplicada con distinta carga útil (Idempotency-Key)"},
    },
)
async def descargar_paquete_diagnostico(
    solicitud: DiagnosticoPaqueteRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario: Usuario = Depends(get_current_user),
) -> DiagnosticoPaqueteResponse:
    """Genera y entrega un paquete de soporte sanitizado (.zip o .tar.gz) con hasta 500+ líneas por componente."""
    verificar_roles(usuario, ROLES_DIAGNOSTICO)
    return await construir_paquete_soporte(db, redis_conn, usuario, solicitud)
