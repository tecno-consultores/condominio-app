# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Servicio de alta directa de usuarios e importación masiva CSV con SAVEPOINT y Anti-CSV-Injection (Hito 29)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status
from redis.exceptions import RedisError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.asignacion_service import ROLES_JUNTA_LPH
from src.complementos_service import resolver_condominio_id
from src.database import bind_rls_tenant
from src.importacion_csv_parser import (
    COLUMNAS_UNIDADES_REQUERIDAS,
    COLUMNAS_USUARIOS_REQUERIDAS,
    CSV_FORMULA_PREFIXES,
    MAX_CSV_BYTES,
    MAX_UNIDADES_CSV_ROWS,
    MAX_USUARIOS_CSV_ROWS,
    PLANTILLA_UNIDADES_CSV,
    PLANTILLA_USUARIOS_CSV,
    ROLES_PERMITIDOS_ALTA,
    TEMP_PASSWORD_LENGTH,
    TIPOS_ESTACIONAMIENTO_VALIDOS,
    TIPOS_ESTRUCTURA_VALIDOS,
    TIPOS_OCUPANTE_VALIDOS,
    detectar_delimitador_csv,
    escapar_celda_csv_salida,
    extraer_bytes_csv_request,
    generar_password_temporal_segura,
    neutralizar_celda_csv_entrada,
    parsear_csv_bytes,
)
from src.importacion_unidades_csv_service import importar_unidades_csv
from src.models import ContratoOcupacion, Unidad, Usuario
from src.schemas import (
    ImportacionUsuariosCsvResponse,
    ResultadoFilaUsuarioCsv,
    UsuarioDirectoCreateRequest,
    UsuarioDirectoCreateResponse,
)
from src.schemas_validators import _validar_correo
from src.security import get_password_hash_async
from src.worker_scheduler import encolar_notificacion_correo

logger = logging.getLogger(__name__)

__all__ = [
    "COLUMNAS_UNIDADES_REQUERIDAS",
    "COLUMNAS_USUARIOS_REQUERIDAS",
    "CSV_FORMULA_PREFIXES",
    "MAX_CSV_BYTES",
    "MAX_UNIDADES_CSV_ROWS",
    "MAX_USUARIOS_CSV_ROWS",
    "PLANTILLA_UNIDADES_CSV",
    "PLANTILLA_USUARIOS_CSV",
    "ROLES_PERMITIDOS_ALTA",
    "TEMP_PASSWORD_LENGTH",
    "TIPOS_ESTACIONAMIENTO_VALIDOS",
    "TIPOS_ESTRUCTURA_VALIDOS",
    "TIPOS_OCUPANTE_VALIDOS",
    "crear_usuario_directo",
    "detectar_delimitador_csv",
    "escapar_celda_csv_salida",
    "extraer_bytes_csv_request",
    "generar_password_temporal_segura",
    "importar_unidades_csv",
    "importar_usuarios_csv",
    "neutralizar_celda_csv_entrada",
    "parsear_csv_bytes",
]


@dataclass(frozen=True)
class _DatosUsuarioNormalizados:
    nombre: str
    cedula: str
    correo: str
    telefono: str
    rol: str
    unidad_id: int | None
    tipo_ocupante: str
    puede_votar_asamblea: bool
    password_plano: str


def _validar_jerarquia_alta(actor: Usuario, rol_destino: str) -> None:
    if rol_destino not in ROLES_PERMITIDOS_ALTA:
        raise ValueError(f"Rol no permitido para alta vecinal: {rol_destino}.")
    actor_rol = getattr(actor, "rol", "")
    if actor_rol not in {"ADMINISTRADOR", "PRESIDENTE"} and rol_destino == "PRESIDENTE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo el Administrador o Presidente puede crear un usuario con rol PRESIDENTE.",
        )


def _resolver_ocupante_y_voto(rol: str, tipo_ocupante: str | None, puede_votar: bool | None) -> tuple[str, bool]:
    ocupante = (tipo_ocupante or ("INQUILINO" if rol == "INQUILINO" else "PROPIETARIO")).strip().upper()
    if ocupante not in TIPOS_OCUPANTE_VALIDOS:
        raise ValueError("tipo_ocupante debe ser PROPIETARIO o INQUILINO.")
    voto = (ocupante == "PROPIETARIO") if puede_votar is None else bool(puede_votar)
    return ocupante, voto


def _validar_regla_lph_alta(rol: str, unidad_id: int | None, tipo_ocupante: str) -> None:
    if rol not in ROLES_JUNTA_LPH:
        return
    if unidad_id is None or tipo_ocupante != "PROPIETARIO":
        raise ValueError("Los cargos de Junta de Condominio requieren unidad asignada como PROPIETARIO.")


def _parsear_bool_opcional(raw: str) -> bool | None:
    limpio = raw.strip().lower()
    if not limpio:
        return None
    if limpio in {"true", "1", "si", "sí", "yes"}:
        return True
    if limpio in {"false", "0", "no"}:
        return False
    raise ValueError("puede_votar_asamblea debe ser true o false.")


def _validar_longitud_texto(valor: str, minimo: int, maximo: int, etiqueta: str) -> str:
    if minimo <= len(valor) <= maximo:
        return valor
    raise ValueError(f"{etiqueta} inválido (debe tener entre {minimo} y {maximo} caracteres).")


def _validar_campos_basicos_usuario(nombre: str, cedula: str, correo: str, telefono: str) -> tuple[str, str, str, str]:
    n = _validar_longitud_texto(neutralizar_celda_csv_entrada(nombre), 2, 120, "Nombre")
    c = _validar_longitud_texto(neutralizar_celda_csv_entrada(cedula), 3, 30, "Cédula")
    t = _validar_longitud_texto(neutralizar_celda_csv_entrada(telefono, es_telefono=True), 5, 30, "Teléfono")
    correo_valido = _validar_correo(correo.strip().lower()).lower()
    return n, c, correo_valido, t


def _resolver_password_alta(password_raw: str | None) -> str:
    if password_raw is None or not password_raw.strip():
        return generar_password_temporal_segura()
    pwd = password_raw.strip()
    if len(pwd) < 8 or len(pwd) > 128:
        raise ValueError("La contraseña temporal debe tener entre 8 y 128 caracteres.")
    return pwd


async def _verificar_unicidad_usuario(db: AsyncSession, condo_id: int, correo: str, cedula: str) -> None:
    res = await db.execute(
        select(Usuario).where(
            Usuario.condominio_id == condo_id,
            (func.lower(Usuario.correo) == correo.lower()) | (Usuario.cedula == cedula),
        )
    )
    if res.scalars().first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un usuario registrado con ese correo o cédula en el condominio.",
        )


async def _verificar_unidad_por_id(db: AsyncSession, condo_id: int, unidad_id: int | None) -> int | None:
    if unidad_id is None:
        return None
    unidad = (
        (await db.execute(select(Unidad).where(Unidad.id == unidad_id, Unidad.condominio_id == condo_id)))
        .scalars()
        .first()
    )
    if unidad is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unidad no encontrada en el condominio.")
    return unidad.id


async def _buscar_unidad_por_identificador(db: AsyncSession, condo_id: int, identificador: str) -> int | None:
    limpio = neutralizar_celda_csv_entrada(identificador)
    if not limpio:
        return None
    unidad = (
        (await db.execute(select(Unidad).where(Unidad.condominio_id == condo_id, Unidad.identificador == limpio)))
        .scalars()
        .first()
    )
    if unidad is None:
        raise ValueError(f"Unidad '{limpio}' no encontrada en el condominio.")
    return unidad.id


async def _persistir_usuario_con_contrato(
    db: AsyncSession,
    condo_id: int,
    datos: _DatosUsuarioNormalizados,
) -> Usuario:
    password_hash = await get_password_hash_async(datos.password_plano)
    nuevo = Usuario(
        condominio_id=condo_id,
        nombre=datos.nombre,
        cedula=datos.cedula,
        correo=datos.correo,
        telefono=datos.telefono,
        password_hash=password_hash,
        es_activo=True,
        rol=datos.rol,
        debe_cambiar_password=True,
        unidad_activa_id=datos.unidad_id,
    )
    db.add(nuevo)
    await db.flush()
    if datos.unidad_id is not None:
        db.add(
            ContratoOcupacion(
                condominio_id=condo_id,
                usuario_id=nuevo.id,
                unidad_id=datos.unidad_id,
                tipo_ocupante=datos.tipo_ocupante,
                es_activo=True,
                puede_votar_asamblea=datos.puede_votar_asamblea,
            )
        )
    return nuevo


def _smtp_habilitado_env() -> bool:
    return os.getenv("SMTP_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


async def _notificar_bienvenida_si_smtp(redis_conn: Any, usuario: Usuario) -> None:
    if not _smtp_habilitado_env() or redis_conn is None:
        return
    try:
        await encolar_notificacion_correo(
            destinatarios=[usuario.correo],
            asunto="Bienvenido a Condominio App — Acceso activado",
            cuerpo=(
                f"Hola {usuario.nombre}, su cuenta con rol {usuario.rol} fue creada por la Junta. "
                "Solicite su clave temporal a la administración y cámbiela al iniciar sesión."
            ),
            redis_client=redis_conn,
        )
    except (RedisError, OSError, RuntimeError) as exc:
        logger.warning("No se pudo encolar correo de bienvenida para usuario_id=%s: %s", usuario.id, exc)


async def crear_usuario_directo(
    db: AsyncSession,
    redis_conn: Any,
    actor: Usuario,
    datos: UsuarioDirectoCreateRequest,
) -> UsuarioDirectoCreateResponse:
    """Crea un usuario activo con clave temporal obligatoria y contrato de unidad opcional."""
    condo_id = resolver_condominio_id(actor)
    await bind_rls_tenant(db, condo_id)
    try:
        _validar_jerarquia_alta(actor, datos.rol)
        nombre, cedula, correo, telefono = _validar_campos_basicos_usuario(
            datos.nombre, datos.cedula, datos.correo, datos.telefono
        )
        ocupante, puede_votar = _resolver_ocupante_y_voto(datos.rol, datos.tipo_ocupante, datos.puede_votar_asamblea)
        _validar_regla_lph_alta(datos.rol, datos.unidad_id, ocupante)
        password_plano = _resolver_password_alta(datos.password_temporal)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    unidad_id = await _verificar_unidad_por_id(db, condo_id, datos.unidad_id)
    await _verificar_unicidad_usuario(db, condo_id, correo, cedula)
    normalizados = _DatosUsuarioNormalizados(
        nombre=nombre,
        cedula=cedula,
        correo=correo,
        telefono=telefono,
        rol=datos.rol,
        unidad_id=unidad_id,
        tipo_ocupante=ocupante,
        puede_votar_asamblea=puede_votar,
        password_plano=password_plano,
    )
    nuevo = await _persistir_usuario_con_contrato(db, condo_id, normalizados)
    await db.commit()
    await db.refresh(nuevo)
    await _notificar_bienvenida_si_smtp(redis_conn, nuevo)
    return UsuarioDirectoCreateResponse(
        id=nuevo.id,
        nombre=nuevo.nombre,
        cedula=nuevo.cedula,
        correo=nuevo.correo,
        telefono=nuevo.telefono,
        es_activo=nuevo.es_activo,
        rol=nuevo.rol,
        debe_cambiar_password=nuevo.debe_cambiar_password,
        unidad_activa_id=nuevo.unidad_activa_id,
        password_temporal_generada=password_plano,
    )


def _resolver_error_fila(exc: Exception, fallback_integrity: str) -> str:
    if isinstance(exc, HTTPException):
        return str(exc.detail)
    if isinstance(exc, ValueError):
        return str(exc)
    return fallback_integrity


async def _crear_usuario_desde_fila_csv(
    db: AsyncSession,
    condo_id: int,
    actor: Usuario,
    fila: dict[str, str],
) -> tuple[Usuario, str, str]:
    rol = fila.get("rol", "").strip().upper()
    _validar_jerarquia_alta(actor, rol)
    nombre, cedula, correo, telefono = _validar_campos_basicos_usuario(
        fila.get("nombre", ""), fila.get("cedula", ""), fila.get("correo", ""), fila.get("telefono", "")
    )
    unidad_id = await _buscar_unidad_por_identificador(db, condo_id, fila.get("unidad_identificador", ""))
    puede_votar_opt = _parsear_bool_opcional(fila.get("puede_votar_asamblea", ""))
    ocupante, puede_votar = _resolver_ocupante_y_voto(rol, fila.get("tipo_ocupante") or None, puede_votar_opt)
    _validar_regla_lph_alta(rol, unidad_id, ocupante)
    password_plano = _resolver_password_alta(fila.get("password_temporal") or None)
    async with db.begin_nested():
        await _verificar_unicidad_usuario(db, condo_id, correo, cedula)
        norm = _DatosUsuarioNormalizados(
            nombre=nombre,
            cedula=cedula,
            correo=correo,
            telefono=telefono,
            rol=rol,
            unidad_id=unidad_id,
            tipo_ocupante=ocupante,
            puede_votar_asamblea=puede_votar,
            password_plano=password_plano,
        )
        nuevo = await _persistir_usuario_con_contrato(db, condo_id, norm)
        await db.flush()
    return nuevo, correo, password_plano


async def _procesar_fila_usuario_csv(
    db: AsyncSession,
    condo_id: int,
    actor: Usuario,
    fila_num: int,
    fila: dict[str, str],
) -> tuple[ResultadoFilaUsuarioCsv, Usuario | None]:
    ident = fila.get("correo") or fila.get("cedula") or f"fila-{fila_num}"
    try:
        nuevo, correo, password_plano = await _crear_usuario_desde_fila_csv(db, condo_id, actor, fila)
        return (
            ResultadoFilaUsuarioCsv(
                fila=fila_num,
                identificador=correo,
                estado="CREADO",
                detalle=f"Usuario activado con rol {nuevo.rol}.",
                usuario_id=nuevo.id,
                password_temporal_generada=password_plano,
            ),
            nuevo,
        )
    except (HTTPException, ValueError, IntegrityError) as exc:
        detalle = _resolver_error_fila(exc, "Conflicto de unicidad en base de datos.")
        return ResultadoFilaUsuarioCsv(fila=fila_num, identificador=ident, estado="ERROR", detalle=detalle), None


async def importar_usuarios_csv(
    db: AsyncSession,
    redis_conn: Any,
    actor: Usuario,
    raw_bytes: bytes,
) -> ImportacionUsuariosCsvResponse:
    """Importa usuarios masivamente desde CSV usando SAVEPOINT por fila (máx. 500 filas)."""
    condo_id = resolver_condominio_id(actor)
    await bind_rls_tenant(db, condo_id)
    filas = parsear_csv_bytes(
        raw_bytes, max_rows=MAX_USUARIOS_CSV_ROWS, columnas_requeridas=COLUMNAS_USUARIOS_REQUERIDAS
    )

    resultados: list[ResultadoFilaUsuarioCsv] = []
    creados_usuarios: list[Usuario] = []
    for fila_num, fila in filas:
        res_fila, usuario_creado = await _procesar_fila_usuario_csv(db, condo_id, actor, fila_num, fila)
        resultados.append(res_fila)
        if usuario_creado is not None:
            creados_usuarios.append(usuario_creado)

    await db.commit()
    for creado in creados_usuarios:
        await _notificar_bienvenida_si_smtp(redis_conn, creado)

    return ImportacionUsuariosCsvResponse(
        total_filas=len(resultados),
        creados=len(creados_usuarios),
        errores=len(resultados) - len(creados_usuarios),
        resultados=resultados,
    )
