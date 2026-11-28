# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Servicio de dominio para consulta, validación y persistencia de estacionamientos y maleteros."""

from __future__ import annotations

from decimal import Decimal
from typing import TypeVar

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.database import DEFAULT_CONDOMINIO_ID
from src.models import ContratoOcupacion, Maletero, PuestoEstacionamiento, Unidad, Usuario
from src.schemas import (
    ComplementosEstructuraResponse,
    MaleteroCreate,
    MaleteroResponse,
    MaleteroUpdate,
    PuestoEstacionamientoCreate,
    PuestoEstacionamientoResponse,
    PuestoEstacionamientoUpdate,
)

_ComplementoT = TypeVar("_ComplementoT", PuestoEstacionamiento, Maletero)


def resolver_condominio_id(usuario: Usuario) -> int:
    raw = getattr(usuario, "condominio_id", None)
    return int(DEFAULT_CONDOMINIO_ID if raw is None else raw)


def _cuantizar_alicuota(alicuota: Decimal) -> Decimal:
    return alicuota.quantize(Decimal("0.0001"))


def _cuantizar_tarifa(tarifa: Decimal | None) -> Decimal | None:
    return None if tarifa is None else tarifa.quantize(Decimal("0.01"))


async def _validar_unidad_en_condominio(
    db: AsyncSession,
    unidad_id: int | None,
    condo_id: int,
) -> Unidad | None:
    if unidad_id is None:
        return None
    res = await db.execute(select(Unidad).where(Unidad.id == unidad_id, Unidad.condominio_id == condo_id))
    unidad = res.scalars().first()
    if unidad is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unidad no encontrada en el condominio.")
    return unidad


async def _resolver_identificador_unidad(
    db: AsyncSession,
    condo_id: int,
    unidad_id: int | None,
) -> str | None:
    if unidad_id is None:
        return None
    res = await db.execute(select(Unidad.identificador).where(Unidad.id == unidad_id, Unidad.condominio_id == condo_id))
    ident = res.scalars().first()
    return None if ident is None else str(ident)


async def _obtener_unidades_propias_activas(
    db: AsyncSession,
    usuario_id: int,
    condo_id: int,
) -> list[int]:
    res = await db.execute(
        select(ContratoOcupacion.unidad_id).where(
            ContratoOcupacion.condominio_id == condo_id,
            ContratoOcupacion.usuario_id == usuario_id,
            ContratoOcupacion.es_activo.is_(True),
            ContratoOcupacion.fecha_fin.is_(None),
        )
    )
    return [int(uid) for uid in res.scalars().all()]


def _validar_acceso_unidad_complementos(propias: list[int], unidad_id: int | None) -> list[int]:
    if unidad_id is None:
        return propias
    if unidad_id not in propias:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tiene autorización para consultar complementos de esta unidad.",
        )
    return [unidad_id]


async def _consultar_complementos_modelo(
    db: AsyncSession,
    modelo: type[_ComplementoT],
    condo_id: int,
    unidad_ids: list[int] | None,
) -> list[_ComplementoT]:
    if unidad_ids is not None and not unidad_ids:
        return []
    stmt = select(modelo).where(modelo.condominio_id == condo_id)
    if unidad_ids is not None:
        stmt = stmt.where(modelo.unidad_id.in_(unidad_ids))
    res = await db.execute(stmt.order_by(modelo.id.asc()))
    return list(res.scalars().all())


def _recolectar_unidad_ids(
    puestos: list[PuestoEstacionamiento],
    maleteros: list[Maletero],
) -> set[int]:
    ids: set[int] = set()
    combinados: tuple[PuestoEstacionamiento | Maletero, ...] = (*puestos, *maleteros)
    for item in combinados:
        if item.unidad_id is not None:
            ids.add(item.unidad_id)
    return ids


async def _cargar_mapa_identificadores_unidades(
    db: AsyncSession,
    condo_id: int,
    unidad_ids: set[int],
) -> dict[int, str]:
    if not unidad_ids:
        return {}
    res = await db.execute(
        select(Unidad.id, Unidad.identificador).where(
            Unidad.condominio_id == condo_id,
            Unidad.id.in_(sorted(unidad_ids)),
        )
    )
    return {int(uid): str(ident) for uid, ident in res.all()}


def _serializar_puesto(puesto: PuestoEstacionamiento, ident_unidad: str | None) -> PuestoEstacionamientoResponse:
    return PuestoEstacionamientoResponse.model_validate(puesto).model_copy(
        update={"identificador_unidad": ident_unidad}
    )


def _serializar_maletero(maletero: Maletero, ident_unidad: str | None) -> MaleteroResponse:
    return MaleteroResponse.model_validate(maletero).model_copy(update={"identificador_unidad": ident_unidad})


async def _verificar_codigo_complemento_unico(
    db: AsyncSession,
    modelo: type[_ComplementoT],
    condo_id: int,
    codigo: str,
    excluir_id: int | None = None,
) -> None:
    stmt = select(modelo.id).where(
        modelo.condominio_id == condo_id,
        func.lower(modelo.codigo) == codigo.lower(),
    )
    if excluir_id is not None:
        stmt = stmt.where(modelo.id != excluir_id)
    if (await db.execute(stmt)).scalars().first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe un registro con el código '{codigo}' en el condominio.",
        )


async def _validar_codigo_si_cambia(
    db: AsyncSession,
    modelo: type[_ComplementoT],
    condo_id: int,
    nuevo_codigo: str | None,
    codigo_actual: str,
    excluir_id: int,
) -> None:
    if nuevo_codigo is not None and nuevo_codigo.lower() != codigo_actual.lower():
        await _verificar_codigo_complemento_unico(db, modelo, condo_id, nuevo_codigo, excluir_id=excluir_id)


async def _obtener_complemento_o_404(
    db: AsyncSession,
    modelo: type[_ComplementoT],
    item_id: int,
    condo_id: int,
    etiqueta: str,
) -> _ComplementoT:
    res = await db.execute(select(modelo).where(modelo.id == item_id, modelo.condominio_id == condo_id))
    entidad = res.scalars().first()
    if entidad is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{etiqueta} no encontrado.")
    return entidad


async def _persistir_complemento(
    db: AsyncSession,
    entidad: _ComplementoT,
    mensaje_conflicto: str,
) -> _ComplementoT:
    try:
        await db.commit()
        await db.refresh(entidad)
        return entidad
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=mensaje_conflicto) from exc


def _aplicar_atributos_texto_estado(
    entidad: PuestoEstacionamiento | Maletero,
    datos: PuestoEstacionamientoUpdate | MaleteroUpdate,
) -> None:
    if datos.codigo is not None:
        entidad.codigo = datos.codigo
    if datos.ubicacion is not None:
        entidad.ubicacion = datos.ubicacion
    if datos.activo is not None:
        entidad.activo = datos.activo


def _aplicar_atributos_financieros(
    entidad: PuestoEstacionamiento | Maletero,
    datos: PuestoEstacionamientoUpdate | MaleteroUpdate,
) -> None:
    if "unidad_id" in datos.model_fields_set:
        entidad.unidad_id = datos.unidad_id
    if datos.alicuota_adicional is not None:
        entidad.alicuota_adicional = _cuantizar_alicuota(datos.alicuota_adicional)
    if "tarifa_fija_usd" in datos.model_fields_set:
        entidad.tarifa_fija_usd = _cuantizar_tarifa(datos.tarifa_fija_usd)


def _ident_desde_mapa(mapa: dict[int, str], unidad_id: int | None) -> str | None:
    return None if unidad_id is None else mapa.get(unidad_id)


async def _resolver_filtro_unidades_complementos(
    db: AsyncSession,
    usuario: Usuario,
    condo_id: int,
    es_junta: bool,
    unidad_id: int | None,
) -> list[int] | None:
    if es_junta:
        return None if unidad_id is None else [unidad_id]
    propias = await _obtener_unidades_propias_activas(db, usuario.id, condo_id)
    return _validar_acceso_unidad_complementos(propias, unidad_id)


async def listar_complementos_para_usuario(
    db: AsyncSession,
    usuario: Usuario,
    es_junta: bool,
    unidad_id: int | None,
) -> ComplementosEstructuraResponse:
    condo_id = resolver_condominio_id(usuario)
    filtro_unidades = await _resolver_filtro_unidades_complementos(db, usuario, condo_id, es_junta, unidad_id)
    puestos = await _consultar_complementos_modelo(db, PuestoEstacionamiento, condo_id, filtro_unidades)
    maleteros = await _consultar_complementos_modelo(db, Maletero, condo_id, filtro_unidades)
    unidad_ids = _recolectar_unidad_ids(puestos, maleteros)
    mapa_unidades = await _cargar_mapa_identificadores_unidades(db, condo_id, unidad_ids)
    return ComplementosEstructuraResponse(
        puestos_estacionamiento=[_serializar_puesto(p, _ident_desde_mapa(mapa_unidades, p.unidad_id)) for p in puestos],
        maleteros=[_serializar_maletero(m, _ident_desde_mapa(mapa_unidades, m.unidad_id)) for m in maleteros],
    )


async def crear_puesto_service(
    db: AsyncSession,
    condo_id: int,
    datos: PuestoEstacionamientoCreate,
) -> PuestoEstacionamientoResponse:
    unidad = await _validar_unidad_en_condominio(db, datos.unidad_id, condo_id)
    await _verificar_codigo_complemento_unico(db, PuestoEstacionamiento, condo_id, datos.codigo)
    puesto = PuestoEstacionamiento(
        condominio_id=condo_id,
        unidad_id=datos.unidad_id,
        codigo=datos.codigo,
        ubicacion=datos.ubicacion,
        tipo=datos.tipo,
        alicuota_adicional=_cuantizar_alicuota(datos.alicuota_adicional),
        tarifa_fija_usd=_cuantizar_tarifa(datos.tarifa_fija_usd),
        activo=datos.activo,
    )
    db.add(puesto)
    puesto = await _persistir_complemento(
        db, puesto, f"Ya existe un puesto de estacionamiento con el código '{datos.codigo}'."
    )
    return _serializar_puesto(puesto, None if unidad is None else unidad.identificador)


async def actualizar_puesto_service(
    db: AsyncSession,
    condo_id: int,
    puesto_id: int,
    datos: PuestoEstacionamientoUpdate,
) -> PuestoEstacionamientoResponse:
    puesto = await _obtener_complemento_o_404(
        db, PuestoEstacionamiento, puesto_id, condo_id, "Puesto de estacionamiento"
    )
    await _validar_codigo_si_cambia(db, PuestoEstacionamiento, condo_id, datos.codigo, puesto.codigo, puesto.id)
    if "unidad_id" in datos.model_fields_set:
        await _validar_unidad_en_condominio(db, datos.unidad_id, condo_id)
    _aplicar_atributos_texto_estado(puesto, datos)
    _aplicar_atributos_financieros(puesto, datos)
    if datos.tipo is not None:
        puesto.tipo = datos.tipo
    puesto = await _persistir_complemento(db, puesto, "Ya existe un puesto de estacionamiento con ese código.")
    ident = await _resolver_identificador_unidad(db, condo_id, puesto.unidad_id)
    return _serializar_puesto(puesto, ident)


async def eliminar_puesto_service(db: AsyncSession, condo_id: int, puesto_id: int) -> str:
    puesto = await _obtener_complemento_o_404(
        db, PuestoEstacionamiento, puesto_id, condo_id, "Puesto de estacionamiento"
    )
    codigo = puesto.codigo
    await db.delete(puesto)
    await db.commit()
    return codigo


async def crear_maletero_service(
    db: AsyncSession,
    condo_id: int,
    datos: MaleteroCreate,
) -> MaleteroResponse:
    unidad = await _validar_unidad_en_condominio(db, datos.unidad_id, condo_id)
    await _verificar_codigo_complemento_unico(db, Maletero, condo_id, datos.codigo)
    maletero = Maletero(
        condominio_id=condo_id,
        unidad_id=datos.unidad_id,
        codigo=datos.codigo,
        ubicacion=datos.ubicacion,
        alicuota_adicional=_cuantizar_alicuota(datos.alicuota_adicional),
        tarifa_fija_usd=_cuantizar_tarifa(datos.tarifa_fija_usd),
        activo=datos.activo,
    )
    db.add(maletero)
    maletero = await _persistir_complemento(db, maletero, f"Ya existe un maletero con el código '{datos.codigo}'.")
    return _serializar_maletero(maletero, None if unidad is None else unidad.identificador)


async def actualizar_maletero_service(
    db: AsyncSession,
    condo_id: int,
    maletero_id: int,
    datos: MaleteroUpdate,
) -> MaleteroResponse:
    maletero = await _obtener_complemento_o_404(db, Maletero, maletero_id, condo_id, "Maletero")
    await _validar_codigo_si_cambia(db, Maletero, condo_id, datos.codigo, maletero.codigo, maletero.id)
    if "unidad_id" in datos.model_fields_set:
        await _validar_unidad_en_condominio(db, datos.unidad_id, condo_id)
    _aplicar_atributos_texto_estado(maletero, datos)
    _aplicar_atributos_financieros(maletero, datos)
    maletero = await _persistir_complemento(db, maletero, "Ya existe un maletero con ese código.")
    ident = await _resolver_identificador_unidad(db, condo_id, maletero.unidad_id)
    return _serializar_maletero(maletero, ident)


async def eliminar_maletero_service(db: AsyncSession, condo_id: int, maletero_id: int) -> str:
    maletero = await _obtener_complemento_o_404(db, Maletero, maletero_id, condo_id, "Maletero")
    codigo = maletero.codigo
    await db.delete(maletero)
    await db.commit()
    return codigo
