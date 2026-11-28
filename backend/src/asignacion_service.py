# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Servicio de dominio para asignación multi-inmueble y gestión histórica de contratos LPH."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.complementos_service import resolver_condominio_id
from src.database import DEFAULT_CONDOMINIO_ID
from src.models import ContratoOcupacion, Unidad, Usuario
from src.schemas import UsuarioAsignarRequest

ROLES_JUNTA_LPH = frozenset({"PRESIDENTE", "VICEPRESIDENTE", "TESORERO", "SECRETARIO", "VOCERO"})


@dataclass(frozen=True)
class _ContextoContrato:
    datos: UsuarioAsignarRequest
    puede_votar: bool
    ahora: datetime
    condominio_id: int = DEFAULT_CONDOMINIO_ID


def _tiene_otro_contrato_propietario_activo(
    contratos: list[ContratoOcupacion],
    unidad_destino_id: int,
) -> bool:
    return any(
        c.es_activo and c.fecha_fin is None and c.tipo_ocupante == "PROPIETARIO" and c.unidad_id != unidad_destino_id
        for c in contratos
    )


def _es_contrato_reutilizable(contrato: ContratoOcupacion, datos: UsuarioAsignarRequest) -> bool:
    if contrato.fecha_fin is not None or contrato.unidad_id != datos.unidad_id:
        return False
    if not contrato.es_activo:
        return True
    return contrato.tipo_ocupante == datos.tipo_ocupante


def _resolver_puede_votar(datos: UsuarioAsignarRequest) -> bool:
    if datos.puede_votar_asamblea is not None:
        return datos.puede_votar_asamblea
    return datos.tipo_ocupante == "PROPIETARIO"


def _cerrar_contrato_si_activo(contrato: ContratoOcupacion, ahora: datetime) -> None:
    if contrato.es_activo and contrato.fecha_fin is None:
        contrato.es_activo = False
        contrato.fecha_fin = ahora


def _debe_cerrar_contrato(contrato: ContratoOcupacion, datos: UsuarioAsignarRequest) -> bool:
    if contrato.fecha_fin is not None:
        return False
    if contrato.unidad_id != datos.unidad_id:
        return datos.reemplazar_contratos
    return contrato.es_activo and contrato.tipo_ocupante != datos.tipo_ocupante


def _reutilizar_o_cerrar_contrato(
    contrato: ContratoOcupacion,
    ctx: _ContextoContrato,
    ya_asignado: bool,
) -> bool:
    if _es_contrato_reutilizable(contrato, ctx.datos):
        if not ya_asignado:
            contrato.tipo_ocupante = ctx.datos.tipo_ocupante
            contrato.es_activo = True
            contrato.puede_votar_asamblea = ctx.puede_votar
        return True
    if _debe_cerrar_contrato(contrato, ctx.datos):
        _cerrar_contrato_si_activo(contrato, ctx.ahora)
    return ya_asignado


def _aplicar_historico_contratos(
    db: AsyncSession,
    contratos_usuario: list[ContratoOcupacion],
    objetivo_id: int,
    datos: UsuarioAsignarRequest,
    condominio_id: int = DEFAULT_CONDOMINIO_ID,
) -> None:
    """Preserva el histórico de ocupación cerrando contratos previos incompatibles sin mutar unidad_id."""
    ctx = _ContextoContrato(
        datos=datos,
        puede_votar=_resolver_puede_votar(datos),
        ahora=datetime.now(UTC),
        condominio_id=condominio_id,
    )
    ya_asignado = False

    for contrato in contratos_usuario:
        ya_asignado = _reutilizar_o_cerrar_contrato(contrato, ctx, ya_asignado)

    if not ya_asignado:
        db.add(
            ContratoOcupacion(
                condominio_id=ctx.condominio_id,
                usuario_id=objetivo_id,
                unidad_id=datos.unidad_id,
                tipo_ocupante=datos.tipo_ocupante,
                es_activo=True,
                puede_votar_asamblea=ctx.puede_votar,
            )
        )


def _validar_jerarquia_directiva_asignacion(
    usuario_actual: Usuario,
    objetivo: Usuario,
    rol_destino: str,
) -> None:
    if getattr(objetivo, "rol", "") == "ADMINISTRADOR":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No se permite modificar cuentas con rol técnico ADMINISTRADOR desde la gestión vecinal.",
        )
    if getattr(usuario_actual, "rol", "") in {"ADMINISTRADOR", "PRESIDENTE"}:
        return
    if rol_destino == "PRESIDENTE" or getattr(objetivo, "rol", "") == "PRESIDENTE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo el Presidente o Administrador puede asignar o modificar el cargo de Presidente.",
        )


def _validar_requisito_propietario_junta(
    contratos_usuario: list[ContratoOcupacion],
    unidad_id: int,
    datos: UsuarioAsignarRequest,
) -> None:
    if datos.rol not in ROLES_JUNTA_LPH or datos.tipo_ocupante == "PROPIETARIO":
        return
    if datos.reemplazar_contratos or not _tiene_otro_contrato_propietario_activo(contratos_usuario, unidad_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Solo los propietarios activos pueden ocupar cargos en la Junta de Condominio.",
        )


def _actualizar_estado_usuario_asignado(objetivo: Usuario, datos: UsuarioAsignarRequest) -> None:
    objetivo.es_activo = True
    objetivo.rol = datos.rol
    if objetivo.unidad_activa_id is None or datos.reemplazar_contratos:
        objetivo.unidad_activa_id = datos.unidad_id


async def ejecutar_asignacion_usuario(
    db: AsyncSession,
    usuario_actual: Usuario,
    usuario_id: int,
    datos: UsuarioAsignarRequest,
) -> Usuario:
    """Ejecuta la asignación de unidad, histórico de contratos y activación LPH aislada por condominio."""
    condo_id = resolver_condominio_id(usuario_actual)

    res_u = await db.execute(select(Usuario).where(Usuario.id == usuario_id, Usuario.condominio_id == condo_id))
    objetivo = res_u.scalars().first()
    if not objetivo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")

    _validar_jerarquia_directiva_asignacion(usuario_actual, objetivo, datos.rol)

    res_unidad = await db.execute(select(Unidad).where(Unidad.id == datos.unidad_id, Unidad.condominio_id == condo_id))
    unidad = res_unidad.scalars().first()
    if not unidad:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unidad no encontrada.")

    res_contratos = await db.execute(
        select(ContratoOcupacion)
        .where(ContratoOcupacion.usuario_id == objetivo.id, ContratoOcupacion.condominio_id == condo_id)
        .order_by(ContratoOcupacion.id.asc())
    )
    contratos_usuario = list(res_contratos.scalars().all())
    _validar_requisito_propietario_junta(contratos_usuario, unidad.id, datos)

    _aplicar_historico_contratos(db, contratos_usuario, objetivo.id, datos, condominio_id=condo_id)
    _actualizar_estado_usuario_asignado(objetivo, datos)
    await db.commit()
    await db.refresh(objetivo)
    return objetivo
