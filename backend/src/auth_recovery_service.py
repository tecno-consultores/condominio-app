# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Servicios de recuperación de contraseña, rotación de credenciales y selector multi-inmueble (Hito 24)."""

from typing import Any

import redis.asyncio as aioredis
from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.database import DEFAULT_CONDOMINIO_ID, bind_rls_tenant
from src.models import ContratoOcupacion, Unidad, Usuario
from src.redis_client import (
    acquire_password_reset_cooldown,
    bump_user_session_epoch,
    clear_account_login_failures,
    consume_password_reset_token,
    create_password_reset_token,
)
from src.schemas import AuthMeResponse, UnidadOcupadaResumen
from src.security import get_password_hash_async, verify_password_async
from src.totp_service import count_remaining_recovery_codes
from src.worker_scheduler import encolar_notificacion_correo


def _entero_estricto_o_none(valor: Any) -> int | None:
    if isinstance(valor, int) and not isinstance(valor, bool):
        return valor
    return None


async def consultar_unidades_ocupadas(db: AsyncSession, user_id: int) -> list[UnidadOcupadaResumen]:
    """Lista las unidades inmobiliarias con contrato de ocupación vigente para un usuario."""
    stmt = (
        select(Unidad, ContratoOcupacion.tipo_ocupante)
        .join(ContratoOcupacion, ContratoOcupacion.unidad_id == Unidad.id)
        .where(
            ContratoOcupacion.usuario_id == user_id,
            ContratoOcupacion.es_activo.is_(True),
            ContratoOcupacion.fecha_fin.is_(None),
        )
        .order_by(ContratoOcupacion.id.desc())
    )
    rows = (await db.execute(stmt)).all()
    vistas: set[int] = set()
    resultado: list[UnidadOcupadaResumen] = []
    for unidad, tipo_ocupante in rows:
        if unidad.id in vistas:
            continue
        vistas.add(unidad.id)
        resultado.append(
            UnidadOcupadaResumen(
                id=unidad.id,
                identificador=unidad.identificador,
                tipo=str(tipo_ocupante),
                alicuota=unidad.alicuota,
            )
        )
    return resultado


def _seleccionar_unidad_activa(preferida: int | None, ocupadas: list[UnidadOcupadaResumen]) -> int | None:
    if not ocupadas:
        return None
    for unidad in ocupadas:
        if unidad.id == preferida:
            return preferida
    return ocupadas[0].id


async def resolver_unidad_activa_id(
    db: AsyncSession,
    user: Any,
    ocupadas: list[UnidadOcupadaResumen] | None = None,
) -> int | None:
    """Resuelve la unidad activa del usuario validando que mantenga un contrato vigente."""
    if not isinstance(user, Usuario):
        return _entero_estricto_o_none(getattr(user, "unidad_activa_id", None))
    if ocupadas is None:
        ocupadas = await consultar_unidades_ocupadas(db, user.id)
    preferida = _entero_estricto_o_none(getattr(user, "unidad_activa_id", None))
    return _seleccionar_unidad_activa(preferida, ocupadas)


async def construir_auth_me_response(db: AsyncSession, user: Usuario) -> AuthMeResponse:
    """Construye el DTO AuthMeResponse incluyendo cambio obligatorio y unidades ocupadas."""
    ocupadas = await consultar_unidades_ocupadas(db, user.id)
    unidad_activa_id = await resolver_unidad_activa_id(db, user, ocupadas)
    return AuthMeResponse(
        id=user.id,
        nombre=user.nombre,
        cedula=str(getattr(user, "cedula", "")),
        correo=user.correo,
        telefono=str(getattr(user, "telefono", "")),
        es_activo=user.es_activo,
        rol=user.rol,
        debe_cambiar_password=bool(getattr(user, "debe_cambiar_password", False)),
        unidad_activa_id=unidad_activa_id,
        unidades_ocupadas=ocupadas,
        totp_enabled=bool(getattr(user, "totp_enabled", False)),
        codigos_recuperacion_restantes=count_remaining_recovery_codes(
            getattr(user, "totp_recovery_codes_hashes", "[]")
        ),
    )


async def ejecutar_forgot_password(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    correo: str,
) -> None:
    """Genera token de recuperación y encola correo SMTP solo si el usuario existe, está activo y fuera de cooldown."""
    correo_limpio = correo.strip().lower()
    if not await acquire_password_reset_cooldown(redis_conn, correo_limpio):
        return
    await bind_rls_tenant(db, DEFAULT_CONDOMINIO_ID)
    user = (await db.execute(select(Usuario).where(func.lower(Usuario.correo) == correo_limpio))).scalars().first()
    if user is not None and bool(getattr(user, "es_activo", False)):
        token = await create_password_reset_token(redis_conn, user.id)
        await encolar_notificacion_correo(
            [user.correo],
            "Recuperación de contraseña — Condominio App",
            f"Tu código de recuperación de contraseña (válido por 15 minutos) es: {token}",
            redis_client=redis_conn,
        )


async def ejecutar_reset_password(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    token: str,
    nueva_password: str,
) -> None:
    """Consume token único uso, actualiza contraseña, limpia flag temporal e invalida sesiones."""
    user_id = await consume_password_reset_token(redis_conn, token)
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de recuperación inválido o expirado.",
        )
    await bind_rls_tenant(db, DEFAULT_CONDOMINIO_ID)
    user = (await db.execute(select(Usuario).where(Usuario.id == user_id))).scalars().first()
    if user is None or not bool(getattr(user, "es_activo", False)):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de recuperación inválido o expirado.",
        )
    user.password_hash = await get_password_hash_async(nueva_password)
    user.debe_cambiar_password = False
    await db.commit()
    await bump_user_session_epoch(redis_conn, user.id)
    await clear_account_login_failures(redis_conn, user.correo)


async def ejecutar_change_password(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    usuario: Usuario,
    password_actual: str,
    nueva_password: str,
) -> int:
    """Verifica contraseña actual, exige contraseña distinta, limpia flag temporal y retorna nuevo epoch."""
    if not await verify_password_async(password_actual, usuario.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La contraseña actual es incorrecta.")
    if nueva_password == password_actual:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La nueva contraseña debe ser diferente a la actual.",
        )
    usuario.password_hash = await get_password_hash_async(nueva_password)
    usuario.debe_cambiar_password = False
    await db.commit()
    return await bump_user_session_epoch(redis_conn, usuario.id)


async def ejecutar_set_unidad_activa(
    db: AsyncSession,
    usuario: Usuario,
    unidad_id: int,
) -> AuthMeResponse:
    """Valida contrato activo para unidad_id, persiste unidad_activa_id y retorna perfil actualizado."""
    condo_id = int(getattr(usuario, "condominio_id", DEFAULT_CONDOMINIO_ID) or DEFAULT_CONDOMINIO_ID)
    stmt = select(ContratoOcupacion).where(
        ContratoOcupacion.condominio_id == condo_id,
        ContratoOcupacion.usuario_id == usuario.id,
        ContratoOcupacion.unidad_id == unidad_id,
        ContratoOcupacion.es_activo.is_(True),
        ContratoOcupacion.fecha_fin.is_(None),
    )
    if (await db.execute(stmt)).scalars().first() is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes un contrato de ocupación activo para la unidad seleccionada.",
        )
    usuario.unidad_activa_id = unidad_id
    await db.commit()
    await db.refresh(usuario)
    return await construir_auth_me_response(db, usuario)
