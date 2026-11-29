# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Router de autogestión de cuenta (/mi-cuenta), 2FA TOTP y keepalive de sesión (Hito 30)."""

from __future__ import annotations

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.cuenta_seguridad_service import (
    ejecutar_actualizar_perfil,
    ejecutar_cambiar_password_voluntario,
    ejecutar_confirmar_2fa,
    ejecutar_confirmar_cambio_correo,
    ejecutar_desactivar_2fa,
    ejecutar_iniciar_2fa,
    ejecutar_solicitar_cambio_correo,
)
from src.database import get_db
from src.dependencies import (
    IdempotentAPIRoute,
    _decodificar_payload_token,
    exigir_idempotencia,
    get_current_user,
    verificar_usuario_activo,
)
from src.models import Usuario
from src.redis_client import get_redis_client
from src.routers.auth import _rotar_sesion_usuario
from src.schemas import (
    AuthMeResponse,
    CambioCorreoConfirmarRequest,
    CambioCorreoRequest,
    CambioCorreoResponse,
    ChangePasswordResponse,
    KeepaliveResponse,
    MensajeResponse,
    PasswordVoluntarioRequest,
    PerfilUpdateRequest,
    TotpConfirmarRequest,
    TotpDesactivarRequest,
    TotpIniciarRequest,
    TotpSetupConfirmResponse,
    TotpSetupStartResponse,
)
from src.session_idle_guard import validar_inactividad_sesion

router = APIRouter(prefix="/api/auth", tags=["Cuenta y Seguridad 2FA"], route_class=IdempotentAPIRoute)


@router.post(
    "/keepalive",
    response_model=KeepaliveResponse,
    status_code=status.HTTP_200_OK,
    responses={
        401: {"description": "Sesión expirada o cerrada por inactividad"},
        403: {"description": "Cuenta pendiente de aprobación"},
    },
)
async def session_keepalive(
    request: Request,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario: Usuario = Depends(get_current_user),
) -> KeepaliveResponse:
    """Renueva explícitamente la ventana deslizante session_idle:{sid} en KeyDB ('Continuar sesión')."""
    verificar_usuario_activo(usuario, permitir_cambio_clave_pendiente=True)
    payload = _decodificar_payload_token(request)
    timeout_min = await validar_inactividad_sesion(db, redis_conn, usuario, payload, force_refresh=True)
    return KeepaliveResponse(
        activo=True,
        timeout_inactividad_min=timeout_min,
        expira_en_segundos=timeout_min * 60,
    )


@router.put(
    "/me/perfil",
    response_model=AuthMeResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(exigir_idempotencia("me_perfil"))],
    responses={
        400: {"description": "Teléfono inválido"},
        401: {"description": "No autenticado"},
        403: {"description": "Cuenta pendiente de aprobación"},
        409: {"description": "Petición duplicada (Idempotency-Key ya procesada)"},
    },
)
async def update_my_profile(
    datos: PerfilUpdateRequest,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> AuthMeResponse:
    """Actualiza el teléfono del usuario activo preservando nombre y cédula solo-lectura (LPH)."""
    verificar_usuario_activo(usuario)
    return await ejecutar_actualizar_perfil(db, usuario, datos.telefono)


@router.put(
    "/me/password",
    response_model=ChangePasswordResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(exigir_idempotencia("me_password"))],
    responses={
        400: {"description": "Contraseña actual incorrecta o nueva contraseña idéntica"},
        401: {"description": "No autenticado o código 2FA inválido"},
        403: {"description": "Cuenta pendiente de aprobación"},
        409: {"description": "Petición duplicada (Idempotency-Key ya procesada)"},
    },
)
async def change_my_password_voluntarily(
    datos: PasswordVoluntarioRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario: Usuario = Depends(get_current_user),
) -> ChangePasswordResponse:
    """Cambio voluntario de contraseña desde /mi-cuenta con step-up 2FA y rotación de sesión."""
    verificar_usuario_activo(usuario)
    new_epoch = await ejecutar_cambiar_password_voluntario(
        db, redis_conn, usuario, datos.password_actual, datos.nueva_password, datos.totp_code
    )
    await _rotar_sesion_usuario(db, response, redis_conn, usuario, new_epoch)
    return ChangePasswordResponse(mensaje="Contraseña actualizada exitosamente.", debe_cambiar_password=False)


@router.put(
    "/me/correo",
    response_model=CambioCorreoResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(exigir_idempotencia("me_correo"))],
    responses={
        400: {"description": "Correo idéntico o contraseña actual incorrecta"},
        401: {"description": "No autenticado o código 2FA inválido"},
        403: {"description": "Cuenta pendiente de aprobación"},
        409: {"description": "El correo ya pertenece a otro usuario del condominio"},
    },
)
async def request_my_email_change(
    datos: CambioCorreoRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario: Usuario = Depends(get_current_user),
) -> CambioCorreoResponse:
    """Actualiza el correo del usuario (con código SMTP si está habilitado o cambio auditado inmediato)."""
    verificar_usuario_activo(usuario)
    res, new_epoch = await ejecutar_solicitar_cambio_correo(
        db, redis_conn, usuario, datos.nuevo_correo, datos.password_actual, datos.totp_code
    )
    if new_epoch is not None:
        await _rotar_sesion_usuario(db, response, redis_conn, usuario, new_epoch)
    return res


@router.post(
    "/me/correo/confirmar",
    response_model=CambioCorreoResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(exigir_idempotencia("me_correo_confirmar"))],
    responses={
        400: {"description": "Código de verificación inválido o expirado"},
        401: {"description": "No autenticado"},
        403: {"description": "Cuenta pendiente de aprobación"},
        409: {"description": "El correo ya fue registrado por otro usuario"},
    },
)
async def confirm_my_email_change(
    datos: CambioCorreoConfirmarRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario: Usuario = Depends(get_current_user),
) -> CambioCorreoResponse:
    """Confirma el cambio de correo con código de 6 dígitos enviado por SMTP y rota la sesión."""
    verificar_usuario_activo(usuario)
    res, new_epoch = await ejecutar_confirmar_cambio_correo(db, redis_conn, usuario, datos.codigo)
    await _rotar_sesion_usuario(db, response, redis_conn, usuario, new_epoch)
    return res


@router.post(
    "/2fa/iniciar",
    response_model=TotpSetupStartResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(exigir_idempotencia("2fa_iniciar", cache_response_body=False))],
    responses={
        400: {"description": "Contraseña actual incorrecta"},
        401: {"description": "No autenticado"},
        403: {"description": "Cuenta pendiente de aprobación"},
        409: {"description": "El usuario ya tiene 2FA activo o Idempotency-Key repetida"},
    },
)
async def start_2fa_setup(
    datos: TotpIniciarRequest,
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario: Usuario = Depends(get_current_user),
) -> TotpSetupStartResponse:
    """Genera secreto TOTP temporal y URI otpauth:// para escanear en la aplicación autenticadora."""
    verificar_usuario_activo(usuario)
    return await ejecutar_iniciar_2fa(redis_conn, usuario, datos.password_actual)


@router.post(
    "/2fa/confirmar",
    response_model=TotpSetupConfirmResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(exigir_idempotencia("2fa_confirmar", cache_response_body=False))],
    responses={
        400: {"description": "Código TOTP inválido o sesión de enrolamiento expirada"},
        401: {"description": "No autenticado"},
        403: {"description": "Cuenta pendiente de aprobación"},
        409: {"description": "El usuario ya tiene 2FA activo o Idempotency-Key repetida"},
    },
)
async def confirm_2fa_setup(
    datos: TotpConfirmarRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario: Usuario = Depends(get_current_user),
) -> TotpSetupConfirmResponse:
    """Verifica el código TOTP, cifra el secreto en AES-256-GCM y emite 8 códigos de respaldo."""
    verificar_usuario_activo(usuario)
    return await ejecutar_confirmar_2fa(db, redis_conn, usuario, datos.codigo)


@router.post(
    "/2fa/desactivar",
    response_model=MensajeResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(exigir_idempotencia("2fa_desactivar"))],
    responses={
        400: {"description": "Contraseña incorrecta o 2FA no activo"},
        401: {"description": "No autenticado o código 2FA inválido"},
        403: {"description": "Política del condominio exige 2FA activo para roles privilegiados"},
        409: {"description": "Petición duplicada (Idempotency-Key ya procesada)"},
    },
)
async def disable_2fa_setup(
    datos: TotpDesactivarRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario: Usuario = Depends(get_current_user),
) -> MensajeResponse:
    """Desactiva 2FA tras validar contraseña y código TOTP/recuperación, rotando sesiones."""
    verificar_usuario_activo(usuario)
    new_epoch = await ejecutar_desactivar_2fa(db, redis_conn, usuario, datos.password_actual, datos.codigo)
    await _rotar_sesion_usuario(db, response, redis_conn, usuario, new_epoch)
    return MensajeResponse(mensaje="Autenticación 2FA desactivada correctamente.")
