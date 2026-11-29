"""Rutas administrativas: generación de estructura/unidades, activación de usuarios fantasma y Junta (Hito 4)."""

import logging
from decimal import Decimal

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.asignacion_service import ROLES_JUNTA_LPH, ejecutar_asignacion_usuario
from src.complementos_service import (
    actualizar_maletero_service,
    actualizar_puesto_service,
    crear_maletero_service,
    crear_puesto_service,
    eliminar_maletero_service,
    eliminar_puesto_service,
    listar_complementos_para_usuario,
    resolver_condominio_id,
)
from src.configuracion_service import exigir_funcion_activa, obtener_configuracion_condominio
from src.cuenta_seguridad_service import ejecutar_reset_2fa_administrativo
from src.database import DEFAULT_CONDOMINIO_ID, bind_rls_tenant, get_db
from src.dependencies import (
    IdempotentAPIRoute,
    exigir_idempotencia,
    get_current_user,
    get_optional_active_user,
    verificar_roles,
    verificar_usuario_activo,
)
from src.importacion_csv_service import (
    PLANTILLA_UNIDADES_CSV,
    PLANTILLA_USUARIOS_CSV,
    crear_usuario_directo,
    extraer_bytes_csv_request,
    importar_unidades_csv,
    importar_usuarios_csv,
)
from src.models import ContratoOcupacion, Estructura, Unidad, Usuario
from src.redis_client import (
    bump_user_session_epoch,
    clear_account_login_failures,
    clear_user_session_revocation,
    get_redis_client,
)
from src.schemas import (
    AdminReset2faRequest,
    AlicuotaUpdateRequest,
    ComplementoEliminadoResponse,
    ComplementosEstructuraResponse,
    EstructuraCoordenadasUpdateRequest,
    EstructuraGenerarRequest,
    EstructuraGenerarResponse,
    EstructuraResumenResponse,
    ImportacionUnidadesCsvResponse,
    ImportacionUsuariosCsvResponse,
    JuntaCargoRequest,
    MaleteroCreate,
    MaleteroResponse,
    MaleteroUpdate,
    MensajeResponse,
    PuestoEstacionamientoCreate,
    PuestoEstacionamientoResponse,
    PuestoEstacionamientoUpdate,
    TemporalPasswordResetRequest,
    TemporalPasswordResetResponse,
    UnidadPublicaResponse,
    UnidadResponse,
    UsuarioAsignarRequest,
    UsuarioDirectoCreateRequest,
    UsuarioDirectoCreateResponse,
    UsuarioResponse,
)
from src.security import get_password_hash_async

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Administracion"], route_class=IdempotentAPIRoute)

_ROLES_DIRECTIVA = ("ADMINISTRADOR", "PRESIDENTE", "VICEPRESIDENTE")
_ROLES_ALICUOTA = ("ADMINISTRADOR", "PRESIDENTE", "VICEPRESIDENTE", "TESORERO")
_ROLES_CARGOS_JUNTA = ("ADMINISTRADOR", "PRESIDENTE")
_ROLES_JUNTA_LPH = ROLES_JUNTA_LPH


def _es_miembro_junta(usuario_activo: Usuario | None) -> bool:
    rol = getattr(usuario_activo, "rol", "")
    return usuario_activo is not None and (rol in _ROLES_JUNTA_LPH or rol == "ADMINISTRADOR")


def _serializar_unidades_segun_rol(
    unidades: list[Unidad],
    usuario_activo: Usuario | None,
) -> list[UnidadResponse] | list[UnidadPublicaResponse]:
    if _es_miembro_junta(usuario_activo):
        return [UnidadResponse.model_validate(u) for u in unidades]
    return [UnidadPublicaResponse.model_validate(u) for u in unidades]


@router.get("/estructura/unidades", response_model=list[UnidadResponse] | list[UnidadPublicaResponse])
async def listar_unidades(
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    db: AsyncSession = Depends(get_db),
    usuario_activo: Usuario | None = Depends(get_optional_active_user),
) -> list[UnidadResponse] | list[UnidadPublicaResponse]:
    """Lista unidades (DTO financiero solo para Junta Directiva; DTO público mínimo para residentes/anónimos)."""
    if usuario_activo is None:
        await bind_rls_tenant(db, DEFAULT_CONDOMINIO_ID)
    res = await db.execute(select(Unidad).order_by(Unidad.identificador.asc()).limit(limit).offset(offset))
    return _serializar_unidades_segun_rol(list(res.scalars().all()), usuario_activo)


def _preparar_unidades_estructura(
    db: AsyncSession,
    estructura_id: int,
    identificadores: list[str],
    condominio_id: int = DEFAULT_CONDOMINIO_ID,
) -> list[Unidad]:
    unidades_creadas: list[Unidad] = []
    for ident in dict.fromkeys(filter(None, map(str.strip, identificadores))):
        unidad = Unidad(
            condominio_id=condominio_id,
            identificador=ident,
            estructura_id=estructura_id,
            alicuota=Decimal("0.0000"),
            cuota_fija_usd=None,
            credito_disponible_usd=Decimal("0.00"),
        )
        db.add(unidad)
        unidades_creadas.append(unidad)
    return unidades_creadas


async def _persistir_estructura_y_unidades(
    db: AsyncSession,
    estructura: Estructura,
    identificadores: list[str],
    condominio_id: int = DEFAULT_CONDOMINIO_ID,
) -> list[Unidad]:
    try:
        await db.flush()
        unidades_creadas = _preparar_unidades_estructura(db, estructura.id or 1, identificadores, condominio_id)
        await db.commit()
        await db.refresh(estructura)
        for u in unidades_creadas:
            await db.refresh(u)
        return unidades_creadas
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Uno o más identificadores de unidad ya existen en el condominio.",
        ) from exc
    except Exception as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno al generar la estructura.",
        ) from exc


@router.post(
    "/estructura/generar",
    response_model=EstructuraGenerarResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(exigir_idempotencia("estructura", roles=_ROLES_DIRECTIVA))],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
        409: {"description": "Idempotencia repetida o identificador de unidad duplicado"},
        500: {"description": "Error interno de base de datos"},
    },
)
async def generar_estructura(
    datos: EstructuraGenerarRequest,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> EstructuraGenerarResponse:
    """Crea una estructura (TORRE/BLOQUE/MANZANA/CALLE) con coordenadas opcionales y autogenera sus unidades."""
    verificar_roles(usuario, _ROLES_DIRECTIVA)
    condo_id = resolver_condominio_id(usuario)
    await bind_rls_tenant(db, condo_id)

    estructura = Estructura(
        condominio_id=condo_id,
        nombre=datos.nombre,
        tipo=datos.tipo,
        latitud=datos.latitud,
        longitud=datos.longitud,
    )
    db.add(estructura)
    unidades_creadas = await _persistir_estructura_y_unidades(db, estructura, datos.identificadores, condo_id)

    return EstructuraGenerarResponse(
        estructura_id=estructura.id,
        nombre=estructura.nombre,
        tipo=estructura.tipo,
        latitud=estructura.latitud,
        longitud=estructura.longitud,
        unidades_creadas=len(unidades_creadas),
        unidades=[UnidadResponse.model_validate(u) for u in unidades_creadas],
    )


@router.get(
    "/estructura/estructuras",
    response_model=list[EstructuraResumenResponse],
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
    },
)
async def listar_estructuras(
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> list[EstructuraResumenResponse]:
    """Lista las estructuras físicas del condominio con sus coordenadas geográficas y conteo de unidades."""
    verificar_roles(usuario, _ROLES_DIRECTIVA)
    condo_id = resolver_condominio_id(usuario)
    await bind_rls_tenant(db, condo_id)
    stmt = (
        select(Estructura, func.count(Unidad.id).label("total_unidades"))
        .outerjoin(Unidad, Unidad.estructura_id == Estructura.id)
        .where(Estructura.condominio_id == condo_id)
        .group_by(Estructura.id)
        .order_by(Estructura.nombre.asc(), Estructura.id.asc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await db.execute(stmt)).all()
    return [
        EstructuraResumenResponse(
            id=est.id,
            nombre=est.nombre,
            tipo="TORRE" if est.tipo == "EDIFICIO" else est.tipo,
            latitud=est.latitud,
            longitud=est.longitud,
            total_unidades=int(total),
        )
        for est, total in rows
    ]


@router.put(
    "/estructura/{estructura_id}/coordenadas",
    response_model=EstructuraResumenResponse,
    dependencies=[Depends(exigir_idempotencia("estructura_coords:{estructura_id}", roles=_ROLES_DIRECTIVA))],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
        404: {"description": "Estructura no encontrada"},
        409: {"description": "Petición duplicada (Idempotency-Key ya procesada)"},
        422: {"description": "Coordenadas fuera de rango o incompletas"},
    },
)
async def actualizar_coordenadas_estructura(
    estructura_id: int,
    datos: EstructuraCoordenadasUpdateRequest,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> EstructuraResumenResponse:
    """Actualiza o limpia las coordenadas geográficas (latitud/longitud) de una estructura física."""
    verificar_roles(usuario, _ROLES_DIRECTIVA)
    condo_id = resolver_condominio_id(usuario)
    await bind_rls_tenant(db, condo_id)
    res = await db.execute(
        select(Estructura).where(Estructura.id == estructura_id, Estructura.condominio_id == condo_id).with_for_update()
    )
    estructura = res.scalars().first()
    if estructura is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estructura no encontrada.")
    estructura.latitud = datos.latitud
    estructura.longitud = datos.longitud
    await db.commit()
    await db.refresh(estructura)
    total_unidades = (
        await db.execute(select(func.count(Unidad.id)).where(Unidad.estructura_id == estructura.id))
    ).scalar_one()
    return EstructuraResumenResponse(
        id=estructura.id,
        nombre=estructura.nombre,
        tipo="TORRE" if estructura.tipo == "EDIFICIO" else estructura.tipo,
        latitud=estructura.latitud,
        longitud=estructura.longitud,
        total_unidades=int(total_unidades),
    )


@router.get(
    "/usuarios/pendientes",
    response_model=list[UsuarioResponse],
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
    },
)
async def listar_usuarios_pendientes(
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> list[Usuario]:
    """Lista los Usuarios Fantasma (es_activo=False) pendientes de aprobación por la Junta."""
    verificar_roles(usuario, _ROLES_DIRECTIVA)
    res = await db.execute(
        select(Usuario).where(Usuario.es_activo.is_(False)).order_by(Usuario.id.asc()).limit(limit).offset(offset)
    )
    return list(res.scalars().all())


@router.get(
    "/usuarios/activos",
    response_model=list[UsuarioResponse],
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
    },
)
async def listar_usuarios_activos(
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> list[Usuario]:
    """Lista los usuarios activos (no Fantasma) del condominio para gestión de la Junta Directiva."""
    verificar_roles(usuario, _ROLES_DIRECTIVA)
    condo_id = resolver_condominio_id(usuario)
    await bind_rls_tenant(db, condo_id)
    res = await db.execute(
        select(Usuario)
        .where(
            Usuario.condominio_id == condo_id,
            Usuario.es_activo.is_(True),
            Usuario.rol != "FANTASMA",
            Usuario.rol != "ADMINISTRADOR",
        )
        .order_by(Usuario.id.asc())
        .limit(limit)
        .offset(offset)
    )
    return list(res.scalars().all())


@router.put(
    "/usuarios/{usuario_id}/asignar",
    response_model=UsuarioResponse,
    dependencies=[Depends(exigir_idempotencia("asignar_usuario:{usuario_id}", roles=_ROLES_DIRECTIVA))],
    responses={
        400: {"description": "Inquilino no puede ejercer cargo de Junta Directiva"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
        404: {"description": "Usuario o unidad no encontrada"},
        409: {"description": "Petición duplicada (Idempotency-Key ya procesada)"},
    },
)
async def asignar_y_activar_usuario(
    usuario_id: int,
    datos: UsuarioAsignarRequest,
    db: AsyncSession = Depends(get_db),
    usuario_actual: Usuario = Depends(get_current_user),
) -> Usuario:
    """Aprueba un Usuario Fantasma o reasigna unidad preservando el histórico de contratos y regla LPH."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    objetivo = await ejecutar_asignacion_usuario(db, usuario_actual, usuario_id, datos)
    await clear_user_session_revocation(get_redis_client(), objetivo.id)
    return objetivo


@router.put(
    "/junta/cargos",
    response_model=UsuarioResponse,
    dependencies=[Depends(exigir_idempotencia("junta_cargos", roles=_ROLES_CARGOS_JUNTA))],
    responses={
        400: {"description": "El usuario no cumple el requisito de ser propietario activo"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
        404: {"description": "Usuario no encontrado"},
        409: {"description": "Petición duplicada (Idempotency-Key ya procesada)"},
    },
)
async def asignar_cargo_junta(
    datos: JuntaCargoRequest,
    db: AsyncSession = Depends(get_db),
    usuario_actual: Usuario = Depends(get_current_user),
) -> Usuario:
    """Asigna un cargo de Junta validando que el residente sea PROPIETARIO activo con unidad asignada."""
    verificar_roles(usuario_actual, _ROLES_CARGOS_JUNTA)

    res_u = await db.execute(select(Usuario).where(Usuario.id == datos.usuario_id))
    objetivo = res_u.scalars().first()
    if not objetivo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")
    if getattr(objetivo, "rol", "") == "ADMINISTRADOR":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No se permite asignar cargos de Junta a la cuenta técnica ADMINISTRADOR.",
        )

    res_prop = await db.execute(
        select(ContratoOcupacion).where(
            ContratoOcupacion.usuario_id == objetivo.id,
            ContratoOcupacion.es_activo.is_(True),
            ContratoOcupacion.fecha_fin.is_(None),
            ContratoOcupacion.tipo_ocupante == "PROPIETARIO",
        )
    )
    contrato_propietario = res_prop.scalars().first()
    if not objetivo.es_activo or not contrato_propietario:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Solo los propietarios activos con unidad asignada pueden integrar la Junta de Condominio.",
        )

    objetivo.rol = datos.cargo
    await db.commit()
    await db.refresh(objetivo)
    return objetivo


@router.put(
    "/estructura/unidades/{unidad_id}/alicuota",
    response_model=UnidadResponse,
    dependencies=[Depends(exigir_idempotencia("alicuota:{unidad_id}", roles=_ROLES_ALICUOTA))],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
        404: {"description": "Unidad no encontrada"},
        409: {"description": "Idempotencia repetida"},
    },
)
async def actualizar_alicuota_unidad(
    unidad_id: int,
    datos: AlicuotaUpdateRequest,
    db: AsyncSession = Depends(get_db),
    usuario_actual: Usuario = Depends(get_current_user),
) -> UnidadResponse:
    """Actualiza la alícuota y/o cuota fija mensual de una unidad (Art. 7 LPH)."""
    verificar_roles(usuario_actual, _ROLES_ALICUOTA)

    res_u = await db.execute(select(Unidad).where(Unidad.id == unidad_id))
    unidad = res_u.scalars().first()
    if not unidad:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unidad no encontrada.")

    unidad.alicuota = datos.alicuota.quantize(Decimal("0.0001"))
    unidad.cuota_fija_usd = datos.cuota_fija_usd.quantize(Decimal("0.01")) if datos.cuota_fija_usd is not None else None
    await db.commit()
    await db.refresh(unidad)
    return UnidadResponse.model_validate(unidad)


def _validar_jerarquia_reset_temporal(usuario_actual: Usuario, objetivo: Usuario) -> None:
    if getattr(objetivo, "rol", "") == "ADMINISTRADOR":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No se permite restablecer la contraseña de la cuenta técnica ADMINISTRADOR desde esta vista.",
        )
    if getattr(usuario_actual, "rol", "") in _ROLES_CARGOS_JUNTA:
        return
    if getattr(objetivo, "rol", "") == "PRESIDENTE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo el Presidente o Administrador puede restablecer la contraseña del Presidente.",
        )


@router.post(
    "/usuarios/{usuario_id}/reset-password-temporal",
    response_model=TemporalPasswordResetResponse,
    dependencies=[Depends(exigir_idempotencia("reset_password_temporal:{usuario_id}", roles=_ROLES_DIRECTIVA))],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
        404: {"description": "Usuario no encontrado"},
        409: {"description": "Petición duplicada (Idempotency-Key ya procesada)"},
    },
)
async def resetear_password_temporal_usuario(
    usuario_id: int,
    datos: TemporalPasswordResetRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario_actual: Usuario = Depends(get_current_user),
) -> TemporalPasswordResetResponse:
    """Asigna una contraseña temporal a un usuario, exige cambio al ingresar y revoca sesiones activas."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    condo_id = resolver_condominio_id(usuario_actual)
    objetivo = (
        (await db.execute(select(Usuario).where(Usuario.id == usuario_id, Usuario.condominio_id == condo_id)))
        .scalars()
        .first()
    )
    if objetivo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")
    _validar_jerarquia_reset_temporal(usuario_actual, objetivo)

    objetivo.password_hash = await get_password_hash_async(datos.password_temporal)
    objetivo.debe_cambiar_password = True
    await db.commit()
    await db.refresh(objetivo)
    await bump_user_session_epoch(redis_conn, objetivo.id)
    await clear_account_login_failures(redis_conn, objetivo.correo)
    logger.info(
        "Reset temporal de contraseña ejecutado por usuario_id=%s sobre objetivo_id=%s",
        usuario_actual.id,
        objetivo.id,
    )
    return TemporalPasswordResetResponse(
        usuario_id=objetivo.id,
        debe_cambiar_password=True,
        mensaje="Contraseña temporal asignada. El usuario deberá cambiarla al iniciar sesión.",
    )


@router.get(
    "/estructura/complementos",
    response_model=ComplementosEstructuraResponse,
    dependencies=[Depends(exigir_funcion_activa("complementos_estacionamiento_maletero"))],
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "Usuario fantasma, módulo deshabilitado o sin permisos sobre la unidad solicitada"},
    },
)
async def listar_complementos_estructura(
    unidad_id: int | None = Query(default=None, ge=1),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> ComplementosEstructuraResponse:
    """Lista puestos de estacionamiento y maleteros del condominio (acotado por unidad para residentes)."""
    verificar_usuario_activo(usuario)
    return await listar_complementos_para_usuario(db, usuario, _es_miembro_junta(usuario), unidad_id)


@router.post(
    "/estructura/estacionamientos",
    response_model=PuestoEstacionamientoResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(exigir_funcion_activa("complementos_estacionamiento_maletero")),
        Depends(exigir_idempotencia("estacionamiento_create", roles=_ROLES_DIRECTIVA)),
    ],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes o módulo deshabilitado"},
        404: {"description": "Unidad no encontrada en el condominio"},
        409: {"description": "Código de estacionamiento duplicado o Idempotency-Key repetida"},
    },
)
async def crear_puesto_estacionamiento(
    datos: PuestoEstacionamientoCreate,
    db: AsyncSession = Depends(get_db),
    usuario_actual: Usuario = Depends(get_current_user),
) -> PuestoEstacionamientoResponse:
    """Registra un puesto de estacionamiento y lo vincula opcionalmente a una unidad."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    condo_id = resolver_condominio_id(usuario_actual)
    resp = await crear_puesto_service(db, condo_id, datos)
    logger.info("Estacionamiento creado id=%s codigo=%s por usuario_id=%s", resp.id, resp.codigo, usuario_actual.id)
    return resp


@router.put(
    "/estructura/estacionamientos/{puesto_id}",
    response_model=PuestoEstacionamientoResponse,
    dependencies=[
        Depends(exigir_funcion_activa("complementos_estacionamiento_maletero")),
        Depends(exigir_idempotencia("estacionamiento_update:{puesto_id}", roles=_ROLES_DIRECTIVA)),
    ],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes o módulo deshabilitado"},
        404: {"description": "Estacionamiento o unidad no encontrada"},
        409: {"description": "Código duplicado o Idempotency-Key repetida"},
    },
)
async def actualizar_puesto_estacionamiento(
    puesto_id: int,
    datos: PuestoEstacionamientoUpdate,
    db: AsyncSession = Depends(get_db),
    usuario_actual: Usuario = Depends(get_current_user),
) -> PuestoEstacionamientoResponse:
    """Actualiza datos o vinculación de unidad de un puesto de estacionamiento."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    condo_id = resolver_condominio_id(usuario_actual)
    resp = await actualizar_puesto_service(db, condo_id, puesto_id, datos)
    logger.info("Estacionamiento actualizado id=%s por usuario_id=%s", resp.id, usuario_actual.id)
    return resp


@router.delete(
    "/estructura/estacionamientos/{puesto_id}",
    response_model=ComplementoEliminadoResponse,
    dependencies=[Depends(exigir_funcion_activa("complementos_estacionamiento_maletero"))],
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes o módulo deshabilitado"},
        404: {"description": "Puesto de estacionamiento no encontrado"},
    },
)
async def eliminar_puesto_estacionamiento(
    puesto_id: int,
    db: AsyncSession = Depends(get_db),
    usuario_actual: Usuario = Depends(get_current_user),
) -> ComplementoEliminadoResponse:
    """Elimina un puesto de estacionamiento del condominio."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    condo_id = resolver_condominio_id(usuario_actual)
    codigo = await eliminar_puesto_service(db, condo_id, puesto_id)
    logger.info("Estacionamiento eliminado id=%s codigo=%s por usuario_id=%s", puesto_id, codigo, usuario_actual.id)
    return ComplementoEliminadoResponse(
        deleted=True,
        id=puesto_id,
        mensaje="Puesto de estacionamiento eliminado correctamente.",
    )


@router.post(
    "/estructura/maleteros",
    response_model=MaleteroResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(exigir_funcion_activa("complementos_estacionamiento_maletero")),
        Depends(exigir_idempotencia("maletero_create", roles=_ROLES_DIRECTIVA)),
    ],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes o módulo deshabilitado"},
        404: {"description": "Unidad no encontrada en el condominio"},
        409: {"description": "Código de maletero duplicado o Idempotency-Key repetida"},
    },
)
async def crear_maletero(
    datos: MaleteroCreate,
    db: AsyncSession = Depends(get_db),
    usuario_actual: Usuario = Depends(get_current_user),
) -> MaleteroResponse:
    """Registra un maletero o depósito y lo vincula opcionalmente a una unidad."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    condo_id = resolver_condominio_id(usuario_actual)
    resp = await crear_maletero_service(db, condo_id, datos)
    logger.info("Maletero creado id=%s codigo=%s por usuario_id=%s", resp.id, resp.codigo, usuario_actual.id)
    return resp


@router.put(
    "/estructura/maleteros/{maletero_id}",
    response_model=MaleteroResponse,
    dependencies=[
        Depends(exigir_funcion_activa("complementos_estacionamiento_maletero")),
        Depends(exigir_idempotencia("maletero_update:{maletero_id}", roles=_ROLES_DIRECTIVA)),
    ],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes o módulo deshabilitado"},
        404: {"description": "Maletero o unidad no encontrada"},
        409: {"description": "Código duplicado o Idempotency-Key repetida"},
    },
)
async def actualizar_maletero(
    maletero_id: int,
    datos: MaleteroUpdate,
    db: AsyncSession = Depends(get_db),
    usuario_actual: Usuario = Depends(get_current_user),
) -> MaleteroResponse:
    """Actualiza datos o vinculación de unidad de un maletero."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    condo_id = resolver_condominio_id(usuario_actual)
    resp = await actualizar_maletero_service(db, condo_id, maletero_id, datos)
    logger.info("Maletero actualizado id=%s por usuario_id=%s", resp.id, usuario_actual.id)
    return resp


@router.delete(
    "/estructura/maleteros/{maletero_id}",
    response_model=ComplementoEliminadoResponse,
    dependencies=[Depends(exigir_funcion_activa("complementos_estacionamiento_maletero"))],
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes o módulo deshabilitado"},
        404: {"description": "Maletero no encontrado"},
    },
)
async def eliminar_maletero(
    maletero_id: int,
    db: AsyncSession = Depends(get_db),
    usuario_actual: Usuario = Depends(get_current_user),
) -> ComplementoEliminadoResponse:
    """Elimina un maletero del condominio."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    condo_id = resolver_condominio_id(usuario_actual)
    codigo = await eliminar_maletero_service(db, condo_id, maletero_id)
    logger.info("Maletero eliminado id=%s codigo=%s por usuario_id=%s", maletero_id, codigo, usuario_actual.id)
    return ComplementoEliminadoResponse(
        deleted=True,
        id=maletero_id,
        mensaje="Maletero eliminado correctamente.",
    )


_CSV_UPLOAD_OPENAPI_EXTRA: dict[str, object] = {
    "requestBody": {
        "required": True,
        "content": {
            "text/csv": {"schema": {"type": "string", "format": "binary"}},
            "application/octet-stream": {"schema": {"type": "string", "format": "binary"}},
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "properties": {"archivo": {"type": "string", "format": "binary"}},
                }
            },
        },
    }
}


@router.post(
    "/usuarios",
    response_model=UsuarioDirectoCreateResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(exigir_idempotencia("crear_usuario_directo", roles=_ROLES_DIRECTIVA, cache_response_body=False))
    ],
    responses={
        400: {"description": "Datos o regla LPH inválida"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes o escalación jerárquica prohibida"},
        404: {"description": "Unidad no encontrada"},
        409: {"description": "Correo/cédula duplicado o Idempotency-Key repetida"},
    },
)
async def crear_usuario_directamente(
    datos: UsuarioDirectoCreateRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario_actual: Usuario = Depends(get_current_user),
) -> UsuarioDirectoCreateResponse:
    """Crea un usuario activo con contraseña temporal obligatoria y contrato de unidad opcional."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    creado = await crear_usuario_directo(db, redis_conn, usuario_actual, datos)
    logger.info("Alta directa de usuario id=%s rol=%s por usuario_id=%s", creado.id, creado.rol, usuario_actual.id)
    return creado


@router.get(
    "/usuarios/plantilla-csv",
    responses={
        200: {"content": {"text/csv": {}}, "description": "Plantilla CSV descargable de usuarios"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
    },
)
async def descargar_plantilla_usuarios_csv(
    usuario_actual: Usuario = Depends(get_current_user),
) -> Response:
    """Descarga la plantilla CSV oficial para importación masiva de usuarios."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    return Response(
        content=PLANTILLA_USUARIOS_CSV.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="plantilla_usuarios.csv"'},
    )


@router.post(
    "/usuarios/importar-csv",
    response_model=ImportacionUsuariosCsvResponse,
    dependencies=[
        Depends(
            exigir_idempotencia(
                "importar_usuarios_csv",
                roles=_ROLES_DIRECTIVA,
                hash_body=False,
                cache_response_body=False,
            )
        )
    ],
    openapi_extra=_CSV_UPLOAD_OPENAPI_EXTRA,
    responses={
        400: {"description": "CSV vacío o codificación UTF-8 inválida"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
        409: {"description": "Idempotency-Key repetida"},
        413: {"description": "El archivo CSV excede el máximo de 2 MB"},
        422: {"description": "Columnas faltantes o límite de 500 filas superado"},
    },
)
async def importar_usuarios_masivo_csv(
    request: Request,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario_actual: Usuario = Depends(get_current_user),
) -> ImportacionUsuariosCsvResponse:
    """Importa usuarios masivamente desde CSV (<= 2 MB, máx. 500 filas) usando SAVEPOINT por fila."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    raw_bytes = await extraer_bytes_csv_request(request)
    resumen = await importar_usuarios_csv(db, redis_conn, usuario_actual, raw_bytes)
    logger.info(
        "Importación CSV usuarios completada por usuario_id=%s: creados=%s errores=%s",
        usuario_actual.id,
        resumen.creados,
        resumen.errores,
    )
    return resumen


@router.get(
    "/estructura/unidades/plantilla-csv",
    responses={
        200: {"content": {"text/csv": {}}, "description": "Plantilla CSV descargable de unidades y complementos"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
    },
)
async def descargar_plantilla_unidades_csv(
    usuario_actual: Usuario = Depends(get_current_user),
) -> Response:
    """Descarga la plantilla CSV oficial para carga masiva de unidades, estacionamientos y maleteros."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    return Response(
        content=PLANTILLA_UNIDADES_CSV.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="plantilla_unidades.csv"'},
    )


@router.post(
    "/estructura/unidades/importar-csv",
    response_model=ImportacionUnidadesCsvResponse,
    dependencies=[Depends(exigir_idempotencia("importar_unidades_csv", roles=_ROLES_DIRECTIVA, hash_body=False))],
    openapi_extra=_CSV_UPLOAD_OPENAPI_EXTRA,
    responses={
        400: {"description": "CSV vacío o codificación UTF-8 inválida"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
        409: {"description": "Idempotency-Key repetida"},
        413: {"description": "El archivo CSV excede el máximo de 2 MB"},
        422: {"description": "Columnas faltantes o límite de 1000 filas superado"},
    },
)
async def importar_unidades_masivo_csv(
    request: Request,
    actualizar_existentes: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario_actual: Usuario = Depends(get_current_user),
) -> ImportacionUnidadesCsvResponse:
    """Importa unidades, estructuras, estacionamientos (|) y maleteros desde CSV con SAVEPOINT por fila."""
    verificar_roles(usuario_actual, _ROLES_DIRECTIVA)
    condo_id = resolver_condominio_id(usuario_actual)
    config = await obtener_configuracion_condominio(db, redis_conn, condo_id)
    raw_bytes = await extraer_bytes_csv_request(request)
    resumen = await importar_unidades_csv(
        db,
        usuario_actual,
        raw_bytes,
        actualizar_existentes=actualizar_existentes,
        complementos_activos=bool(config.funciones.complementos_estacionamiento_maletero),
    )
    logger.info(
        "Importación CSV unidades por usuario_id=%s: creados=%s actualizados=%s omitidos=%s errores=%s",
        usuario_actual.id,
        resumen.creados,
        resumen.actualizados,
        resumen.omitidos,
        resumen.errores,
    )
    return resumen


@router.post(
    "/usuarios/{usuario_id}/reset-2fa",
    response_model=MensajeResponse,
    dependencies=[Depends(exigir_idempotencia("reset_2fa_admin:{usuario_id}", roles=("ADMINISTRADOR", "PRESIDENTE")))],
    responses={
        400: {"description": "Contraseña actual del operador incorrecta"},
        401: {"description": "No autenticado o código 2FA del operador inválido"},
        403: {"description": "Permisos insuficientes o intento de resetear 2FA del ADMINISTRADOR"},
        404: {"description": "Usuario no encontrado"},
        409: {"description": "Petición duplicada (Idempotency-Key ya procesada)"},
    },
)
async def resetear_2fa_usuario(
    usuario_id: int,
    datos: AdminReset2faRequest,
    db: AsyncSession = Depends(get_db),
    redis_conn: aioredis.Redis = Depends(get_redis_client),
    usuario_actual: Usuario = Depends(get_current_user),
) -> MensajeResponse:
    """Restablece el 2FA TOTP de un residente o miembro de Junta previa reautenticación step-up."""
    verificar_roles(usuario_actual, ("ADMINISTRADOR", "PRESIDENTE"))
    return await ejecutar_reset_2fa_administrativo(
        db,
        redis_conn,
        usuario_actual,
        usuario_id,
        datos.password_actual,
        datos.totp_code,
    )
