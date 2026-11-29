# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Servicios de seguridad de cuenta (/mi-cuenta), 2FA TOTP (SEC-16), correo verificado y reset asistido (Hito 30)."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
from typing import Any, Literal

import redis.asyncio as aioredis
from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.auth_recovery_service import construir_auth_me_response
from src.configuracion_service import obtener_configuracion_condominio
from src.database import DEFAULT_CONDOMINIO_ID, bind_rls_tenant
from src.models import Usuario
from src.redis_client import (
    EMAIL_CHANGE_TTL_SECONDS,
    TOTP_ENROLL_TTL_SECONDS,
    bump_user_session_epoch,
    consume_email_change_challenge,
    consume_mfa_challenge,
    consume_totp_enroll_challenge,
    create_mfa_challenge,
    is_user_session_revoked,
    requeue_email_change_attempt,
    requeue_mfa_challenge_attempt,
    requeue_totp_enroll_attempt,
    store_email_change_challenge,
    store_totp_enroll_secret,
)
from src.schemas import (
    AuthMeResponse,
    CambioCorreoResponse,
    ConfiguracionCondominioResponse,
    MensajeResponse,
    TotpSetupConfirmResponse,
    TotpSetupStartResponse,
)
from src.security import derive_subkey, get_password_hash_async, verify_password_async
from src.totp_service import (
    build_otpauth_uri,
    consume_recovery_code,
    decrypt_totp_secret,
    encrypt_totp_secret,
    generate_recovery_codes,
    generate_totp_secret,
    verify_totp_code,
)
from src.worker_scheduler import encolar_notificacion_correo

logger = logging.getLogger(__name__)

ROLES_PRIVILEGIADOS_2FA: frozenset[str] = frozenset(
    {"ADMINISTRADOR", "PRESIDENTE", "VICEPRESIDENTE", "TESORERO", "SECRETARIO", "VOCERO"}
)
_SMTP_TRUTHY: frozenset[str] = frozenset({"1", "true", "yes", "on"})


def es_rol_privilegiado_2fa(rol: str) -> bool:
    """Determina si el rol corresponde a ADMINISTRADOR o Junta de Condominio."""
    return rol.strip().upper() in ROLES_PRIVILEGIADOS_2FA


def resolver_timeout_inactividad_min(config: ConfiguracionCondominioResponse, rol: str) -> int:
    """Resuelve los minutos de inactividad aplicables según el rol del usuario."""
    if es_rol_privilegiado_2fa(rol):
        return int(config.timeout_inactividad_admin_min)
    return int(config.timeout_inactividad_residente_min)


def _smtp_habilitado() -> bool:
    return os.getenv("SMTP_ENABLED", "false").strip().lower() in _SMTP_TRUTHY


def _resolver_condo_id(usuario: Usuario) -> int:
    raw = getattr(usuario, "condominio_id", DEFAULT_CONDOMINIO_ID)
    return int(raw) if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else DEFAULT_CONDOMINIO_ID


def _hash_email_verification_code(user_id: int, code: str) -> str:
    key = derive_subkey("email-change-code-hmac").encode("utf-8")
    msg = f"{int(user_id)}:{code.strip()}".encode("utf-8")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def _generar_codigo_verificacion_correo() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _descifrar_secreto_usuario(usuario: Usuario) -> str:
    ct = getattr(usuario, "totp_secret_ciphertext", None)
    iv = getattr(usuario, "totp_secret_iv", None)
    tag = getattr(usuario, "totp_secret_tag", None)
    if (
        not isinstance(ct, (bytes, bytearray))
        or not isinstance(iv, (bytes, bytearray))
        or not isinstance(tag, (bytes, bytearray))
    ):
        raise ValueError("El usuario no posee secreto TOTP cifrado válido.")
    return decrypt_totp_secret(
        bytes(ct),
        bytes(iv),
        bytes(tag),
        condominio_id=_resolver_condo_id(usuario),
        usuario_id=int(usuario.id),
    )


def _try_consume_recovery_code(usuario: Usuario, codigo: str, permitir_recovery: bool) -> tuple[bool, bool]:
    if not permitir_recovery:
        return False, False
    matched, updated_hashes = consume_recovery_code(getattr(usuario, "totp_recovery_codes_hashes", "[]"), codigo)
    if matched:
        usuario.totp_recovery_codes_hashes = updated_hashes
        return True, True
    return False, False


def validar_codigo_2fa_usuario(
    usuario: Usuario,
    codigo: str | None,
    *,
    permitir_recovery: bool = False,
) -> tuple[bool, bool]:
    """Valida código TOTP (o código de recuperación si se permite). Retorna (valido, muto_recovery)."""
    if not codigo or not codigo.strip():
        return False, False
    try:
        secreto = _descifrar_secreto_usuario(usuario)
    except ValueError:
        return False, False
    if verify_totp_code(secreto, codigo):
        return True, False
    return _try_consume_recovery_code(usuario, codigo, permitir_recovery)


async def _exigir_step_up_usuario(
    usuario: Usuario,
    password_actual: str,
    totp_code: str | None,
    *,
    permitir_recovery: bool = False,
) -> bool:
    if not await verify_password_async(password_actual, usuario.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La contraseña actual es incorrecta.")
    if not getattr(usuario, "totp_enabled", False):
        return False
    valido, muto_recovery = validar_codigo_2fa_usuario(usuario, totp_code, permitir_recovery=permitir_recovery)
    if not valido:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Código de verificación 2FA inválido o requerido.",
        )
    return muto_recovery


def _activar_totp_en_modelo(usuario: Usuario, secret_b32: str) -> list[str]:
    ct, iv, tag = encrypt_totp_secret(
        secret_b32,
        condominio_id=_resolver_condo_id(usuario),
        usuario_id=int(usuario.id),
    )
    plain_codes, hashes_json = generate_recovery_codes()
    usuario.totp_enabled = True
    usuario.totp_secret_ciphertext = ct
    usuario.totp_secret_iv = iv
    usuario.totp_secret_tag = tag
    usuario.totp_recovery_codes_hashes = hashes_json
    return plain_codes


def _limpiar_totp_en_modelo(usuario: Usuario) -> None:
    usuario.totp_enabled = False
    usuario.totp_secret_ciphertext = None
    usuario.totp_secret_iv = None
    usuario.totp_secret_tag = None
    usuario.totp_recovery_codes_hashes = "[]"


async def ejecutar_actualizar_perfil(db: AsyncSession, usuario: Usuario, telefono: str) -> AuthMeResponse:
    """Actualiza el teléfono del usuario manteniendo nombre y cédula inmutables por integridad LPH."""
    limpio = telefono.strip()
    if len(limpio) < 5 or len(limpio) > 30:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El teléfono debe tener entre 5 y 30 caracteres.",
        )
    await bind_rls_tenant(db, _resolver_condo_id(usuario))
    usuario.telefono = limpio
    await db.commit()
    await db.refresh(usuario)
    return await construir_auth_me_response(db, usuario)


async def ejecutar_cambiar_password_voluntario(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    usuario: Usuario,
    password_actual: str,
    nueva_password: str,
    totp_code: str | None,
) -> int:
    """Cambia voluntariamente la contraseña exigiendo clave actual (+ 2FA si aplica) y rotando epoch."""
    await _exigir_step_up_usuario(usuario, password_actual, totp_code, permitir_recovery=False)
    if nueva_password == password_actual:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La nueva contraseña debe ser diferente a la actual.",
        )
    await bind_rls_tenant(db, _resolver_condo_id(usuario))
    usuario.password_hash = await get_password_hash_async(nueva_password)
    usuario.debe_cambiar_password = False
    await db.commit()
    return await bump_user_session_epoch(redis_conn, usuario.id)


async def _verificar_correo_disponible(db: AsyncSession, condo_id: int, nuevo_correo: str, excluir_uid: int) -> None:
    res = await db.execute(
        select(Usuario.id).where(
            Usuario.condominio_id == condo_id,
            func.lower(Usuario.correo) == nuevo_correo.lower(),
            Usuario.id != excluir_uid,
        )
    )
    if res.scalars().first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El correo electrónico ya está registrado por otro usuario del condominio.",
        )


async def ejecutar_solicitar_cambio_correo(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    usuario: Usuario,
    nuevo_correo: str,
    password_actual: str,
    totp_code: str | None,
) -> tuple[CambioCorreoResponse, int | None]:
    """Procesa solicitud de cambio de correo (verificación SMTP si está activo o cambio auditado inmediato)."""
    correo_norm = nuevo_correo.strip().lower()
    if correo_norm == usuario.correo.strip().lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El nuevo correo debe ser diferente al correo actual.",
        )
    await _exigir_step_up_usuario(usuario, password_actual, totp_code, permitir_recovery=False)
    condo_id = _resolver_condo_id(usuario)
    await bind_rls_tenant(db, condo_id)
    await _verificar_correo_disponible(db, condo_id, correo_norm, usuario.id)

    if _smtp_habilitado():
        codigo = _generar_codigo_verificacion_correo()
        code_hash = _hash_email_verification_code(usuario.id, codigo)
        await store_email_change_challenge(
            redis_conn, usuario.id, correo_norm, code_hash, ttl_seconds=EMAIL_CHANGE_TTL_SECONDS
        )
        await encolar_notificacion_correo(
            [correo_norm],
            "Verificación de nuevo correo — Condominio App",
            f"Tu código de verificación para cambiar tu correo (válido por 15 minutos) es: {codigo}",
            redis_client=redis_conn,
        )
        return (
            CambioCorreoResponse(
                estado="PENDIENTE_VERIFICACION",
                correo=correo_norm,
                mensaje="Se envió un código de verificación de 6 dígitos al nuevo correo electrónico.",
            ),
            None,
        )

    correo_anterior = usuario.correo
    usuario.correo = correo_norm
    await db.commit()
    await db.refresh(usuario)
    new_epoch = await bump_user_session_epoch(redis_conn, usuario.id)
    logger.info(
        "Cambio inmediato de correo auditado usuario_id=%s de=%s a=%s",
        usuario.id,
        correo_anterior,
        correo_norm,
    )
    return (
        CambioCorreoResponse(
            estado="ACTUALIZADO",
            correo=correo_norm,
            mensaje="Correo electrónico actualizado y sesión rotada correctamente.",
        ),
        new_epoch,
    )


def _es_codigo_correo_valido(reto: dict[str, Any], user_id: int, codigo: str) -> bool:
    expected_hash = str(reto.get("code_hash") or "")
    provided_hash = _hash_email_verification_code(user_id, codigo)
    return bool(expected_hash) and hmac.compare_digest(provided_hash, expected_hash)


async def ejecutar_confirmar_cambio_correo(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    usuario: Usuario,
    codigo: str,
) -> tuple[CambioCorreoResponse, int]:
    """Confirma el código de 6 dígitos enviado al nuevo correo y rota la sesión."""
    reto = await consume_email_change_challenge(redis_conn, usuario.id)
    if reto is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No hay una solicitud vigente de cambio de correo o el código expiró.",
        )
    if not _es_codigo_correo_valido(reto, usuario.id, codigo):
        await requeue_email_change_attempt(redis_conn, usuario.id, reto)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Código de verificación inválido.")

    nuevo_correo = str(reto.get("nuevo_correo") or "").strip().lower()
    condo_id = _resolver_condo_id(usuario)
    await bind_rls_tenant(db, condo_id)
    await _verificar_correo_disponible(db, condo_id, nuevo_correo, usuario.id)
    usuario.correo = nuevo_correo
    await db.commit()
    await db.refresh(usuario)
    new_epoch = await bump_user_session_epoch(redis_conn, usuario.id)
    return (
        CambioCorreoResponse(
            estado="ACTUALIZADO",
            correo=nuevo_correo,
            mensaje="Nuevo correo verificado y actualizado correctamente.",
        ),
        new_epoch,
    )


async def ejecutar_iniciar_2fa(
    redis_conn: aioredis.Redis,
    usuario: Usuario,
    password_actual: str,
) -> TotpSetupStartResponse:
    """Inicia el enrolamiento 2FA generando secreto Base32 efímero en KeyDB."""
    if getattr(usuario, "totp_enabled", False):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La autenticación de dos factores (2FA) ya está activa en su cuenta.",
        )
    if not await verify_password_async(password_actual, usuario.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La contraseña actual es incorrecta.")
    secret_b32 = generate_totp_secret()
    await store_totp_enroll_secret(redis_conn, usuario.id, secret_b32, ttl_seconds=TOTP_ENROLL_TTL_SECONDS)
    return TotpSetupStartResponse(
        secret_manual=secret_b32,
        otpauth_uri=build_otpauth_uri(usuario.correo, secret_b32),
        expira_en_segundos=TOTP_ENROLL_TTL_SECONDS,
    )


def _extraer_secreto_enroll(reto: dict[str, Any] | None) -> str:
    secret_b32 = str(reto.get("secret_b32") or "").strip() if reto is not None else ""
    if not secret_b32:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El proceso de activación 2FA expiró. Inicie nuevamente la configuración.",
        )
    return secret_b32


async def ejecutar_confirmar_2fa(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    usuario: Usuario,
    codigo: str,
) -> TotpSetupConfirmResponse:
    """Confirma el enrolamiento 2FA verificando el código TOTP (máx. 5 intentos) y emitiendo 8 códigos."""
    if getattr(usuario, "totp_enabled", False):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La autenticación de dos factores (2FA) ya está activa en su cuenta.",
        )
    reto = await consume_totp_enroll_challenge(redis_conn, usuario.id)
    secret_b32 = _extraer_secreto_enroll(reto)
    if not verify_totp_code(secret_b32, codigo):
        if reto is not None:
            await requeue_totp_enroll_attempt(redis_conn, usuario.id, reto)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Código TOTP de verificación inválido.")

    await bind_rls_tenant(db, _resolver_condo_id(usuario))
    recovery_codes = _activar_totp_en_modelo(usuario, secret_b32)
    await db.commit()
    await db.refresh(usuario)
    return TotpSetupConfirmResponse(
        totp_enabled=True,
        codigos_recuperacion=recovery_codes,
        mensaje="Autenticación 2FA activada. Guarde sus 8 códigos de recuperación en un lugar seguro.",
    )


async def ejecutar_desactivar_2fa(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    usuario: Usuario,
    password_actual: str,
    codigo: str,
) -> int:
    """Desactiva 2FA previa reautenticación y respetando la política obligatoria para privilegiados."""
    if not getattr(usuario, "totp_enabled", False):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La autenticación 2FA no se encuentra activa en su cuenta.",
        )
    condo_id = _resolver_condo_id(usuario)
    config = await obtener_configuracion_condominio(db, redis_conn, condo_id)
    if config.exigir_2fa_privilegiados and es_rol_privilegiado_2fa(usuario.rol):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="La política del condominio exige mantener 2FA activo para su rol.",
        )
    await _exigir_step_up_usuario(usuario, password_actual, codigo, permitir_recovery=True)
    await bind_rls_tenant(db, condo_id)
    _limpiar_totp_en_modelo(usuario)
    await db.commit()
    await db.refresh(usuario)
    return await bump_user_session_epoch(redis_conn, usuario.id)


async def ejecutar_reset_2fa_administrativo(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    actor: Usuario,
    usuario_id: int,
    password_actual: str,
    totp_code: str | None,
) -> MensajeResponse:
    """Permite a ADMINISTRADOR o PRESIDENTE (con step-up) restablecer el 2FA de cuentas no-ADMINISTRADOR."""
    await _exigir_step_up_usuario(actor, password_actual, totp_code, permitir_recovery=False)
    condo_id = _resolver_condo_id(actor)
    await bind_rls_tenant(db, condo_id)
    objetivo = (
        (await db.execute(select(Usuario).where(Usuario.id == usuario_id, Usuario.condominio_id == condo_id)))
        .scalars()
        .first()
    )
    if objetivo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado en el condominio.")
    if objetivo.rol == "ADMINISTRADOR":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El 2FA del ADMINISTRADOR solo puede restablecerse por CLI en el servidor.",
        )
    _limpiar_totp_en_modelo(objetivo)
    await db.commit()
    await bump_user_session_epoch(redis_conn, objetivo.id)
    logger.info("Reset asistido de 2FA sobre usuario_id=%s ejecutado por actor_id=%s", objetivo.id, actor.id)
    return MensajeResponse(mensaje=f"Autenticación 2FA restablecida para {objetivo.nombre}.")


async def iniciar_reto_login_2fa(
    redis_conn: aioredis.Redis,
    usuario: Usuario,
    mode: Literal["verify", "enroll"],
) -> tuple[str, str | None, str | None]:
    """Crea un reto pre-auth CSPRNG en KeyDB (TTL <= 300s) para completar el acceso con 2FA."""
    payload: dict[str, Any] = {
        "user_id": int(usuario.id),
        "condominio_id": _resolver_condo_id(usuario),
        "correo": usuario.correo,
        "mode": mode,
    }
    secret_b32: str | None = None
    otpauth_uri: str | None = None
    if mode == "enroll":
        secret_b32 = generate_totp_secret()
        otpauth_uri = build_otpauth_uri(usuario.correo, secret_b32)
        payload["pending_secret_b32"] = secret_b32
    challenge_id = await create_mfa_challenge(redis_conn, payload)
    return challenge_id, secret_b32, otpauth_uri


async def _cargar_usuario_reto_mfa(db: AsyncSession, reto: dict[str, Any]) -> Usuario:
    condo_id = int(reto.get("condominio_id") or DEFAULT_CONDOMINIO_ID)
    user_id = int(reto.get("user_id") or 0)
    await bind_rls_tenant(db, condo_id)
    usuario = (
        (await db.execute(select(Usuario).where(Usuario.id == user_id, Usuario.condominio_id == condo_id)))
        .scalars()
        .first()
    )
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Reto 2FA inválido o expirado.")
    return usuario


async def _validar_reto_modo_enroll(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    usuario: Usuario,
    challenge_id: str,
    reto: dict[str, Any],
    codigo: str,
) -> list[str]:
    pending_secret = str(reto.get("pending_secret_b32") or "")
    if not pending_secret or not verify_totp_code(pending_secret, codigo):
        await requeue_mfa_challenge_attempt(redis_conn, challenge_id, reto)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Código 2FA inválido.")
    recovery_codes = _activar_totp_en_modelo(usuario, pending_secret)
    await db.commit()
    await db.refresh(usuario)
    return recovery_codes


async def _validar_reto_modo_verify(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    usuario: Usuario,
    challenge_id: str,
    reto: dict[str, Any],
    codigo: str,
) -> None:
    valido, muto_recovery = validar_codigo_2fa_usuario(usuario, codigo, permitir_recovery=True)
    if not valido:
        await requeue_mfa_challenge_attempt(redis_conn, challenge_id, reto)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Código 2FA inválido.")
    if muto_recovery:
        await db.commit()
        await db.refresh(usuario)


async def _verificar_usuario_habilitado_mfa(redis_conn: aioredis.Redis, usuario: Usuario) -> None:
    if await is_user_session_revoked(redis_conn, int(usuario.id)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cuenta o sesión revocada por la administración.",
        )
    if not getattr(usuario, "es_activo", False) and getattr(usuario, "rol", "") != "FANTASMA":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cuenta deshabilitada por la administración.",
        )


async def resolver_login_2fa(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    challenge_id: str,
    codigo: str,
) -> tuple[Usuario, list[str] | None]:
    """Consume atómicamente vía GETDEL el reto SEC-16, valida cuenta activa y verifica TOTP/recovery."""
    reto = await consume_mfa_challenge(redis_conn, challenge_id)
    if reto is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Reto 2FA inválido o expirado.")
    usuario = await _cargar_usuario_reto_mfa(db, reto)
    await _verificar_usuario_habilitado_mfa(redis_conn, usuario)
    mode = str(reto.get("mode") or "verify")
    if mode == "enroll":
        recovery_codes = await _validar_reto_modo_enroll(db, redis_conn, usuario, challenge_id, reto, codigo)
        return usuario, recovery_codes
    await _validar_reto_modo_verify(db, redis_conn, usuario, challenge_id, reto, codigo)
    return usuario, None
