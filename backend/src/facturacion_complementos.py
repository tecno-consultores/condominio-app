# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Carga y cálculo de cargos LPH para puestos de estacionamiento y maleteros vinculados a unidades."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import TypeVar

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.database import DEFAULT_CONDOMINIO_ID
from src.finanzas import CERO, cuantizar
from src.models import Maletero, PuestoEstacionamiento, Unidad


@dataclass(frozen=True)
class ComplementosUnidad:
    """Puestos de estacionamiento y maleteros activos vinculados a una unidad."""

    puestos: tuple[PuestoEstacionamiento, ...] = ()
    maleteros: tuple[Maletero, ...] = ()


_ComplementoT = TypeVar("_ComplementoT", PuestoEstacionamiento, Maletero)


def _decimal_o_defecto(val: Decimal | None, default: Decimal) -> Decimal:
    return default if val is None else val


def _agrupar_por_unidad(items: Sequence[_ComplementoT]) -> dict[int, list[_ComplementoT]]:
    agrupados: dict[int, list[_ComplementoT]] = {}
    for item in items:
        if item.unidad_id is not None:
            agrupados.setdefault(item.unidad_id, []).append(item)
    return agrupados


def _agrupar_complementos_por_unidad(
    puestos: Sequence[PuestoEstacionamiento],
    maleteros: Sequence[Maletero],
) -> dict[int, ComplementosUnidad]:
    puestos_por_uid = _agrupar_por_unidad(puestos)
    maleteros_por_uid = _agrupar_por_unidad(maleteros)
    unidad_ids = sorted(set(puestos_por_uid) | set(maleteros_por_uid))
    return {
        uid: ComplementosUnidad(
            puestos=tuple(puestos_por_uid.get(uid, ())),
            maleteros=tuple(maleteros_por_uid.get(uid, ())),
        )
        for uid in unidad_ids
    }


async def cargar_complementos_unidades(
    db: AsyncSession,
    unidad_ids: Sequence[int],
    condominio_id: int = DEFAULT_CONDOMINIO_ID,
) -> dict[int, ComplementosUnidad]:
    """Carga puestos de estacionamiento y maleteros activos vinculados a las unidades dadas."""
    ids_limpios = sorted({int(uid) for uid in unidad_ids})
    if not ids_limpios:
        return {}
    puestos_res = await db.execute(
        select(PuestoEstacionamiento)
        .where(
            PuestoEstacionamiento.condominio_id == condominio_id,
            PuestoEstacionamiento.activo.is_(True),
            PuestoEstacionamiento.unidad_id.in_(ids_limpios),
        )
        .order_by(PuestoEstacionamiento.id.asc())
    )
    maleteros_res = await db.execute(
        select(Maletero)
        .where(
            Maletero.condominio_id == condominio_id,
            Maletero.activo.is_(True),
            Maletero.unidad_id.in_(ids_limpios),
        )
        .order_by(Maletero.id.asc())
    )
    return _agrupar_complementos_por_unidad(
        list(puestos_res.scalars().all()),
        list(maleteros_res.scalars().all()),
    )


def _calcular_monto_complemento(
    total_egresos_comunes: Decimal,
    alicuota_adicional: Decimal | None,
    tarifa_fija_usd: Decimal | None,
) -> Decimal:
    base_egresos = max(CERO, total_egresos_comunes)
    alic = max(Decimal("0.0000"), _decimal_o_defecto(alicuota_adicional, Decimal("0.0000")))
    tarifa = max(CERO, _decimal_o_defecto(tarifa_fija_usd, CERO))
    cargo_alicuota = cuantizar(base_egresos * (alic / Decimal("100.0000")))
    cargo_fijo = cuantizar(tarifa)
    return cuantizar(cargo_alicuota + cargo_fijo)


def _lineas_estacionamientos(
    puestos: Sequence[PuestoEstacionamiento],
    total_egresos_comunes: Decimal,
) -> list[tuple[str, str, Decimal]]:
    lineas: list[tuple[str, str, Decimal]] = []
    for puesto in puestos:
        monto = _calcular_monto_complemento(
            total_egresos_comunes,
            getattr(puesto, "alicuota_adicional", None),
            getattr(puesto, "tarifa_fija_usd", None),
        )
        if monto > CERO:
            lineas.append(("ESTACIONAMIENTO", f"Estacionamiento {puesto.codigo} ({puesto.tipo})", monto))
    return lineas


def _lineas_maleteros(
    maleteros: Sequence[Maletero],
    total_egresos_comunes: Decimal,
) -> list[tuple[str, str, Decimal]]:
    lineas: list[tuple[str, str, Decimal]] = []
    for maletero in maleteros:
        monto = _calcular_monto_complemento(
            total_egresos_comunes,
            getattr(maletero, "alicuota_adicional", None),
            getattr(maletero, "tarifa_fija_usd", None),
        )
        if monto > CERO:
            lineas.append(("MALETERO", f"Maletero {maletero.codigo} ({maletero.ubicacion})", monto))
    return lineas


def _anexar_cargos_complementos(
    unidades: Sequence[Unidad],
    total_egresos_comunes: Decimal,
    items_por_unidad: dict[int, list[tuple[str, str, Decimal]]],
    complementos_por_unidad: Mapping[int, ComplementosUnidad] | None,
) -> None:
    if not complementos_por_unidad:
        return
    for unidad in unidades:
        comp = complementos_por_unidad.get(unidad.id)
        if comp is None:
            continue
        items_por_unidad[unidad.id].extend(_lineas_estacionamientos(comp.puestos, total_egresos_comunes))
        items_por_unidad[unidad.id].extend(_lineas_maleteros(comp.maleteros, total_egresos_comunes))
