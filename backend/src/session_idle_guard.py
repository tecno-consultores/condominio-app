# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Guardia de inactividad de sesión (KeyDB) y soporte CLI de restablecimiento 2FA (Hito 30)."""

from __future__ import annotations

import json
from typing import Any

import redis.asyncio as aioredis
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.database import DEFAULT_CONDOMINIO_ID
from src.models import ConfiguracionCondominio, Usuario
from src.redis_mfa_session import touch_or_check_session_idle

ROLES_TIMEOUT_ADMIN: frozenset[str] = frozenset(
    {"ADMINISTRADOR", "PRESIDENTE", "VICEPRESIDENTE", "TESORERO", "SECRETARIO", "VOCERO"}
)
DEFAULT_IDLE_ADMIN_MIN: int = 15
DEFAULT_IDLE_RESIDENTE_MIN: int = 30
MIN_IDLE_TIMEOUT_MIN: int = 5
MAX_IDLE_TIMEOUT_MIN: int = 120


def _parsear_json_config(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, (str, bytes)):
        return None
    texto = raw.decode("utf-8", errors="ignore") if isinstance(raw, bytes) else raw
    try:
        parsed = json.loads(texto)
    except (ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _normalizar_timeout_valido(val: Any) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool) and MIN_IDLE_TIMEOUT_MIN <= val <= MAX_IDLE_TIMEOUT_MIN:
        return int(val)
    return None


def _extraer_minutos_validos(parsed: dict[str, Any] | None, es_admin: bool) -> int | None:
    if parsed is None:
        return None
    key = "timeout_inactividad_admin_min" if es_admin else "timeout_inactividad_residente_min"
    return _normalizar_timeout_valido(parsed.get(key))


async def _leer_timeout_inactividad_cache(redis_conn: Any, condo_id: int, es_admin: bool) -> int | None:
    if redis_conn is None or not hasattr(redis_conn, "get"):
        return None
    try:
        raw = await redis_conn.get(f"condo:config:{int(condo_id)}")
    except Exception:
        return None
    return _extraer_minutos_validos(_parsear_json_config(raw), es_admin)


async def resolver_timeout_inactividad_min_usuario(
    db: AsyncSession,
    redis_conn: Any,
    condo_id: int,
    rol: str,
) -> int:
    """Obtiene el timeout de inactividad (minutos) para el rol del usuario desde KeyDB o BD."""
    es_admin = rol.strip().upper() in ROLES_TIMEOUT_ADMIN
    cached = await _leer_timeout_inactividad_cache(redis_conn, condo_id, es_admin)
    if cached is not None:
        return cached
    row = (
        (await db.execute(select(ConfiguracionCondominio).where(ConfiguracionCondominio.condominio_id == condo_id)))
        .scalars()
        .first()
    )
    if row is not None:
        return int(row.timeout_inactividad_admin_min if es_admin else row.timeout_inactividad_residente_min)
    return DEFAULT_IDLE_ADMIN_MIN if es_admin else DEFAULT_IDLE_RESIDENTE_MIN


def _extraer_sid_idle(payload: dict[str, Any]) -> str | None:
    if payload.get("idle") is not True:
        return None
    sid = str(payload.get("sid") or "").strip()
    return sid or None


async def validar_inactividad_sesion(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    user: Usuario,
    payload: dict[str, Any],
    *,
    force_refresh: bool = False,
) -> int:
    """Verifica y refresca session_idle:{sid} (401 si expiró por inactividad). Retorna minutos configurados."""
    condo_id = int(getattr(user, "condominio_id", DEFAULT_CONDOMINIO_ID) or DEFAULT_CONDOMINIO_ID)
    timeout_min = await resolver_timeout_inactividad_min_usuario(db, redis_conn, condo_id, str(user.rol))
    sid = _extraer_sid_idle(payload)
    if sid is not None:
        vigente = await touch_or_check_session_idle(redis_conn, sid, timeout_min * 60, force_refresh=force_refresh)
        if not vigente:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sesión cerrada por inactividad",
            )
    return timeout_min


async def limpiar_totp_usuario_por_correo(
    session: AsyncSession,
    correo_norm: str,
    *,
    condominio_id: int = DEFAULT_CONDOMINIO_ID,
) -> Usuario:
    """Limpia las credenciales TOTP de un usuario del tenant en BD para recuperación CLI Día 0."""
    res = await session.execute(
        select(Usuario).where(Usuario.correo == correo_norm, Usuario.condominio_id == int(condominio_id))
    )
    user = res.scalars().first()
    if user is None:
        raise ValueError(f"No se encontró un usuario registrado con correo '{correo_norm}'.")
    user.totp_enabled = False
    user.totp_secret_ciphertext = None
    user.totp_secret_iv = None
    user.totp_secret_tag = None
    user.totp_recovery_codes_hashes = "[]"
    await session.commit()
    return user
