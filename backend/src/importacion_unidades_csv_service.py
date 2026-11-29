# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Servicio de importación masiva CSV de unidades, estructuras, estacionamientos y maleteros (Hito 29)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.complementos_service import resolver_condominio_id
from src.database import bind_rls_tenant
from src.importacion_csv_parser import (
    COLUMNAS_UNIDADES_REQUERIDAS,
    MAX_UNIDADES_CSV_ROWS,
    TIPOS_ESTACIONAMIENTO_VALIDOS,
    TIPOS_ESTRUCTURA_VALIDOS,
    neutralizar_celda_csv_entrada,
    parsear_csv_bytes,
)
from src.models import Estructura, Maletero, PuestoEstacionamiento, Unidad, Usuario
from src.schemas import ImportacionUnidadesCsvResponse, ResultadoFilaUnidadCsv
from src.schemas_validators import _normalizar_tipo_estructura

_ALICUOTA_QUANT = Decimal("0.0001")
_MONTO_QUANT = Decimal("0.01")
_ALICUOTA_MAX = Decimal("100.0000")
_MONTO_MAX = Decimal("9999999999.99")


@dataclass(frozen=True)
class _DatosUnidadFila:
    estructura_nombre: str
    estructura_tipo: str
    identificador: str
    alicuota: Decimal
    cuota_fija_usd: Decimal | None
    estacionamiento_codigos: tuple[str, ...]
    estacionamiento_ubicacion: str
    estacionamiento_tipo: str
    estacionamiento_alicuota: Decimal
    estacionamiento_tarifa_usd: Decimal | None
    maletero_codigo: str | None


def _convertir_decimal_acotado(limpio: str, etiqueta: str, quant: Decimal, maximo: Decimal) -> Decimal:
    try:
        val = Decimal(limpio)
    except InvalidOperation as exc:
        raise ValueError(f"Valor numérico inválido en {etiqueta}.") from exc
    if not val.is_finite() or val < Decimal("0") or val > maximo:
        raise ValueError(f"{etiqueta} fuera de rango permitido [0, {maximo}].")
    return val.quantize(quant, rounding=ROUND_HALF_UP)


def _parsear_decimal_requerido(raw: str, *, etiqueta: str, quant: Decimal, maximo: Decimal) -> Decimal:
    limpio = raw.strip()
    if not limpio:
        raise ValueError(f"El campo {etiqueta} es obligatorio.")
    return _convertir_decimal_acotado(limpio, etiqueta, quant, maximo)


def _parsear_decimal_opcional(raw: str, *, etiqueta: str, quant: Decimal, maximo: Decimal) -> Decimal | None:
    limpio = raw.strip()
    if not limpio:
        return None
    return _convertir_decimal_acotado(limpio, etiqueta, quant, maximo)


def _parsear_codigos_estacionamiento(raw: str) -> tuple[str, ...]:
    codigos: list[str] = []
    for parte in raw.split("|"):
        limpio = neutralizar_celda_csv_entrada(parte)
        if limpio and limpio not in codigos:
            codigos.append(limpio)
    return tuple(codigos)


def _validar_tipo_estacionamiento_csv(raw: str) -> str:
    tipo = (raw.strip() or "TECHADO").upper()
    if tipo not in TIPOS_ESTACIONAMIENTO_VALIDOS:
        raise ValueError(f"Tipo de estacionamiento inválido: {tipo}.")
    return tipo


def _validar_identidad_unidad_fila(fila: dict[str, str]) -> tuple[str, str, str]:
    est_nombre = neutralizar_celda_csv_entrada(fila.get("estructura_nombre", ""))
    identificador = neutralizar_celda_csv_entrada(fila.get("identificador", ""))
    if len(est_nombre) < 2 or len(identificador) < 1:
        raise ValueError("estructura_nombre e identificador son obligatorios.")
    est_tipo = str(_normalizar_tipo_estructura(fila.get("estructura_tipo", "")))
    if est_tipo not in TIPOS_ESTRUCTURA_VALIDOS:
        raise ValueError(f"Tipo de estructura inválido: {est_tipo}.")
    return est_nombre, est_tipo, identificador


def _parsear_complementos_fila(
    fila: dict[str, str],
) -> tuple[tuple[str, ...], str, str, Decimal, Decimal | None, str | None]:
    est_alicuota = _parsear_decimal_opcional(
        fila.get("estacionamiento_alicuota", ""),
        etiqueta="estacionamiento_alicuota",
        quant=_ALICUOTA_QUANT,
        maximo=_ALICUOTA_MAX,
    ) or Decimal("0.0000")
    est_tarifa = _parsear_decimal_opcional(
        fila.get("estacionamiento_tarifa_usd", ""),
        etiqueta="estacionamiento_tarifa_usd",
        quant=_MONTO_QUANT,
        maximo=_MONTO_MAX,
    )
    ubicacion = neutralizar_celda_csv_entrada(fila.get("estacionamiento_ubicacion", "")) or "General"
    maletero = neutralizar_celda_csv_entrada(fila.get("maletero_codigo", "")) or None
    return (
        _parsear_codigos_estacionamiento(fila.get("estacionamiento_codigos", "")),
        ubicacion,
        _validar_tipo_estacionamiento_csv(fila.get("estacionamiento_tipo", "")),
        est_alicuota,
        est_tarifa,
        maletero,
    )


def _parsear_fila_unidad(fila: dict[str, str]) -> _DatosUnidadFila:
    est_nombre, est_tipo, identificador = _validar_identidad_unidad_fila(fila)
    alicuota = _parsear_decimal_requerido(
        fila.get("alicuota", ""), etiqueta="alicuota", quant=_ALICUOTA_QUANT, maximo=_ALICUOTA_MAX
    )
    cuota_fija = _parsear_decimal_opcional(
        fila.get("cuota_fija_usd", ""), etiqueta="cuota_fija_usd", quant=_MONTO_QUANT, maximo=_MONTO_MAX
    )
    codigos, ubicacion, est_tipo_puesto, est_alicuota, est_tarifa, maletero = _parsear_complementos_fila(fila)
    return _DatosUnidadFila(
        estructura_nombre=est_nombre,
        estructura_tipo=est_tipo,
        identificador=identificador,
        alicuota=alicuota,
        cuota_fija_usd=cuota_fija,
        estacionamiento_codigos=codigos,
        estacionamiento_ubicacion=ubicacion,
        estacionamiento_tipo=est_tipo_puesto,
        estacionamiento_alicuota=est_alicuota,
        estacionamiento_tarifa_usd=est_tarifa,
        maletero_codigo=maletero,
    )


async def _obtener_o_crear_estructura(db: AsyncSession, condo_id: int, nombre: str, tipo: str) -> Estructura:
    existente = (
        (await db.execute(select(Estructura).where(Estructura.condominio_id == condo_id, Estructura.nombre == nombre)))
        .scalars()
        .first()
    )
    if existente is not None:
        return existente
    nueva = Estructura(condominio_id=condo_id, nombre=nombre, tipo=tipo)
    db.add(nueva)
    await db.flush()
    return nueva


async def _sincronizar_estacionamiento(
    db: AsyncSession,
    condo_id: int,
    unidad_id: int,
    codigo: str,
    datos: _DatosUnidadFila,
) -> int:
    existente = (
        (
            await db.execute(
                select(PuestoEstacionamiento).where(
                    PuestoEstacionamiento.condominio_id == condo_id,
                    PuestoEstacionamiento.codigo == codigo,
                )
            )
        )
        .scalars()
        .first()
    )
    if existente is not None:
        if existente.unidad_id not in (None, unidad_id):
            raise ValueError(f"El estacionamiento '{codigo}' ya pertenece a otra unidad.")
        existente.unidad_id = unidad_id
        existente.ubicacion = datos.estacionamiento_ubicacion
        existente.tipo = datos.estacionamiento_tipo
        existente.alicuota_adicional = datos.estacionamiento_alicuota
        existente.tarifa_fija_usd = datos.estacionamiento_tarifa_usd
        return 0
    db.add(
        PuestoEstacionamiento(
            condominio_id=condo_id,
            unidad_id=unidad_id,
            codigo=codigo,
            ubicacion=datos.estacionamiento_ubicacion,
            tipo=datos.estacionamiento_tipo,
            alicuota_adicional=datos.estacionamiento_alicuota,
            tarifa_fija_usd=datos.estacionamiento_tarifa_usd,
            activo=True,
        )
    )
    return 1


async def _sincronizar_maletero(db: AsyncSession, condo_id: int, unidad_id: int, codigo: str | None) -> int:
    if codigo is None:
        return 0
    existente = (
        (await db.execute(select(Maletero).where(Maletero.condominio_id == condo_id, Maletero.codigo == codigo)))
        .scalars()
        .first()
    )
    if existente is not None:
        if existente.unidad_id not in (None, unidad_id):
            raise ValueError(f"El maletero '{codigo}' ya pertenece a otra unidad.")
        existente.unidad_id = unidad_id
        return 0
    db.add(
        Maletero(
            condominio_id=condo_id,
            unidad_id=unidad_id,
            codigo=codigo,
            ubicacion="General",
            alicuota_adicional=Decimal("0.0000"),
            tarifa_fija_usd=None,
            activo=True,
        )
    )
    return 1


async def _aplicar_complementos_unidad(
    db: AsyncSession,
    condo_id: int,
    unidad_id: int,
    datos: _DatosUnidadFila,
    complementos_activos: bool,
) -> tuple[int, int, str]:
    tiene_complementos = bool(datos.estacionamiento_codigos or datos.maletero_codigo)
    if not tiene_complementos:
        return 0, 0, ""
    if not complementos_activos:
        return 0, 0, " (complementos omitidos: módulo estacionamientos/maleteros deshabilitado)"
    est_creados = 0
    for codigo in datos.estacionamiento_codigos:
        est_creados += await _sincronizar_estacionamiento(db, condo_id, unidad_id, codigo, datos)
    mal_creados = await _sincronizar_maletero(db, condo_id, unidad_id, datos.maletero_codigo)
    return est_creados, mal_creados, ""


async def _persistir_unidad_fila(
    db: AsyncSession,
    condo_id: int,
    datos: _DatosUnidadFila,
    actualizar_existentes: bool,
    complementos_activos: bool,
) -> tuple[str, str, int, int]:
    estructura = await _obtener_o_crear_estructura(db, condo_id, datos.estructura_nombre, datos.estructura_tipo)
    unidad = (
        (
            await db.execute(
                select(Unidad).where(Unidad.condominio_id == condo_id, Unidad.identificador == datos.identificador)
            )
        )
        .scalars()
        .first()
    )
    if unidad is not None and not actualizar_existentes:
        return "OMITIDO", "Unidad ya existente (omitida por modo idempotente).", 0, 0
    estado = "ACTUALIZADO" if unidad is not None else "CREADO"
    if unidad is None:
        unidad = Unidad(
            condominio_id=condo_id,
            identificador=datos.identificador,
            estructura_id=estructura.id,
            alicuota=datos.alicuota,
            cuota_fija_usd=datos.cuota_fija_usd,
            credito_disponible_usd=Decimal("0.00"),
        )
        db.add(unidad)
        await db.flush()
    else:
        unidad.estructura_id = estructura.id
        unidad.alicuota = datos.alicuota
        unidad.cuota_fija_usd = datos.cuota_fija_usd
    est_n, mal_n, nota = await _aplicar_complementos_unidad(db, condo_id, unidad.id, datos, complementos_activos)
    detalle = f"Unidad {estado.lower()} en {estructura.nombre}{nota}."
    return estado, detalle, est_n, mal_n


async def _procesar_fila_unidad_csv(
    db: AsyncSession,
    condo_id: int,
    fila_num: int,
    fila: dict[str, str],
    actualizar_existentes: bool,
    complementos_activos: bool,
) -> tuple[ResultadoFilaUnidadCsv, int, int]:
    ident = fila.get("identificador") or f"fila-{fila_num}"
    try:
        datos = _parsear_fila_unidad(fila)
        async with db.begin_nested():
            estado, detalle, est_n, mal_n = await _persistir_unidad_fila(
                db, condo_id, datos, actualizar_existentes, complementos_activos
            )
            await db.flush()
        return (
            ResultadoFilaUnidadCsv(fila=fila_num, identificador=datos.identificador, estado=estado, detalle=detalle),  # type: ignore[arg-type]
            est_n,
            mal_n,
        )
    except (ValueError, IntegrityError) as exc:
        detalle = str(exc) if isinstance(exc, ValueError) else "Conflicto de unicidad en unidad o complemento."
        return ResultadoFilaUnidadCsv(fila=fila_num, identificador=ident, estado="ERROR", detalle=detalle), 0, 0


async def importar_unidades_csv(
    db: AsyncSession,
    actor: Usuario,
    raw_bytes: bytes,
    *,
    actualizar_existentes: bool = False,
    complementos_activos: bool = True,
) -> ImportacionUnidadesCsvResponse:
    """Importa unidades, estructuras y complementos masivamente desde CSV con SAVEPOINT por fila."""
    condo_id = resolver_condominio_id(actor)
    await bind_rls_tenant(db, condo_id)
    filas = parsear_csv_bytes(
        raw_bytes, max_rows=MAX_UNIDADES_CSV_ROWS, columnas_requeridas=COLUMNAS_UNIDADES_REQUERIDAS
    )

    resultados: list[ResultadoFilaUnidadCsv] = []
    conteos = {"CREADO": 0, "ACTUALIZADO": 0, "OMITIDO": 0, "ERROR": 0}
    est_total = 0
    mal_total = 0
    for fila_num, fila in filas:
        res_fila, est_n, mal_n = await _procesar_fila_unidad_csv(
            db, condo_id, fila_num, fila, actualizar_existentes, complementos_activos
        )
        resultados.append(res_fila)
        conteos[res_fila.estado] += 1
        est_total += est_n
        mal_total += mal_n

    await db.commit()
    return ImportacionUnidadesCsvResponse(
        total_filas=len(resultados),
        creados=conteos["CREADO"],
        actualizados=conteos["ACTUALIZADO"],
        omitidos=conteos["OMITIDO"],
        errores=conteos["ERROR"],
        estacionamientos_creados=est_total,
        maleteros_creados=mal_total,
        resultados=resultados,
    )
