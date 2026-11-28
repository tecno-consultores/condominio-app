"""Endpoints de tesorería: tasa del día, resumen financiero, fondos, facturación LPH, solvencia y cierre de mes."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.database import DEFAULT_CONDOMINIO_ID, get_db
from src.dependencies import (
    IdempotentAPIRoute,
    exigir_idempotencia,
    get_current_user,
    verificar_roles,
    verificar_usuario_activo,
)
from src.facturacion_lph import (
    calcular_cargos_modalidad,
    cargar_complementos_unidades,
    cargar_contexto_facturacion,
    persistir_lote_facturacion,
    verificar_periodo_facturable,
)
from src.finanzas import (
    CERO,
    ErrorFinanciero,
    calcular_deuda_total,
    calcular_saldo_pendiente,
    convertir_a_usd,
    cuantizar,
)
from src.finanzas_documentos import (
    cargar_recibo_autorizado,
    construir_desglose_recibo,
    despachar_pdfs_cierre_mensual,
    emitir_solvencia_para_unidad,
    obtener_pdf_recibo_autorizado,
    obtener_pdf_solvencia_autorizado,
    reenviar_recibo_pdf_unidad,
    reenviar_solvencia_pdf_unidad,
    verificar_solvencia_publica,
)
from src.models import (
    ContratoOcupacion,
    Egreso,
    FondoCondominio,
    PagoReportado,
    Recibo,
    ReporteMensual,
    TasaCambio,
    Usuario,
)
from src.redis_client import get_redis_client
from src.schemas import (
    CertificadoSolvenciaResponse,
    CierreMensualRequest,
    CierreMensualResponse,
    EgresoCreate,
    EgresoCreatedResponse,
    EstadoCobranzaItemResponse,
    FacturarPeriodoRequest,
    FacturarPeriodoResponse,
    FondoCondominioCreate,
    FondoCondominioResponse,
    ReciboDesgloseResponse,
    ReenvioPdfResponse,
    ResumenFinancieroResponse,
    TasaCambioCreate,
    TasaCambioResponse,
    VerificarSolvenciaResponse,
)

router = APIRouter(prefix="/api/finanzas", tags=["Finanzas"], route_class=IdempotentAPIRoute)

_ROLES_TESORERIA = ("TESORERO", "PRESIDENTE")
_ROLES_JUNTA = ("PRESIDENTE", "VICEPRESIDENTE", "TESORERO", "SECRETARIO", "VOCERO")


def _resolver_condominio_id(entidad: object, defecto: int = DEFAULT_CONDOMINIO_ID) -> int:
    raw = getattr(entidad, "condominio_id", None)
    return int(defecto if raw is None else raw)


async def _buscar_tasa_fecha(db: AsyncSession, fecha: date | None = None) -> TasaCambio | None:
    objetivo = fecha or date.today()
    result = await db.execute(select(TasaCambio).where(TasaCambio.fecha == objetivo))
    return result.scalars().first()


@router.post(
    "/tasa",
    response_model=TasaCambioResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(exigir_idempotencia("tasa", roles=_ROLES_TESORERIA))],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes o usuario fantasma"},
        409: {"description": "Petición duplicada (Idempotency-Key ya procesada)"},
    },
)
async def registrar_tasa(
    datos: TasaCambioCreate,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> Any:
    verificar_roles(usuario, _ROLES_TESORERIA)
    fecha_objetivo = datos.fecha or date.today()
    tasa = await _buscar_tasa_fecha(db, fecha_objetivo)
    if tasa:
        tasa.tasa_usd_ves = datos.tasa_usd_ves
    else:
        tasa = TasaCambio(fecha=fecha_objetivo, tasa_usd_ves=datos.tasa_usd_ves)
        db.add(tasa)
    await db.commit()
    await db.refresh(tasa)
    return tasa


@router.get(
    "/tasa",
    response_model=TasaCambioResponse,
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "Usuario fantasma sin activar"},
        404: {"description": "Tasa del día no registrada"},
    },
)
async def obtener_tasa(
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> Any:
    verificar_usuario_activo(usuario)
    tasa = await _buscar_tasa_fecha(db)
    if not tasa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="La tasa de cambio del día no ha sido registrada",
        )
    return tasa


async def _validar_egreso_periodo_abierto(db: AsyncSession, periodo: str) -> None:
    rep_res = await db.execute(select(ReporteMensual).where(ReporteMensual.periodo == periodo))
    reporte = rep_res.scalars().first()
    if reporte is not None and (reporte.estado == "CERRADO" or getattr(reporte, "bloqueado", False)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El periodo está cerrado por Candado Contable; no se admiten nuevos egresos",
        )


async def _descontar_fondo_para_egreso(db: AsyncSession, condominio_id: int, monto_usd: Decimal) -> None:
    res = await db.execute(
        select(FondoCondominio)
        .where(
            FondoCondominio.condominio_id == condominio_id,
            FondoCondominio.es_activo.is_(True),
            FondoCondominio.tipo == "RESERVA_LEGAL",
        )
        .with_for_update()
    )
    fondo = res.scalars().first()
    if fondo is None:
        raise ErrorFinanciero("No existe un Fondo de Reserva Legal activo para imputar el egreso patrimonial")
    saldo_actual = cuantizar(fondo.saldo_actual_usd)
    if saldo_actual < monto_usd:
        raise ErrorFinanciero("Saldo insuficiente en el Fondo de Reserva Legal para cubrir el egreso")
    fondo.saldo_actual_usd = cuantizar(saldo_actual - monto_usd)


async def _crear_y_persistir_egreso(db: AsyncSession, datos: EgresoCreate, condo_id: int) -> Egreso:
    """Valida periodo abierto, tasa y fondo patrimonial antes de persistir el egreso."""
    await _validar_egreso_periodo_abierto(db, datos.periodo)
    tasa = await _buscar_tasa_fecha(db)
    if not tasa:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La tasa de cambio del día no ha sido registrada",
        )
    monto_usd = convertir_a_usd(datos.monto, datos.moneda, tasa.tasa_usd_ves)
    # Los egresos no comunes descuentan directamente del Fondo de Reserva Legal con FOR UPDATE
    if not datos.es_gasto_comun:
        await _descontar_fondo_para_egreso(db, condo_id, monto_usd)
    egreso = Egreso(
        condominio_id=condo_id,
        periodo=datos.periodo,
        categoria=datos.categoria,
        descripcion=datos.descripcion,
        monto=datos.monto,
        moneda=datos.moneda,
        monto_usd=monto_usd,
        tasa_cambio=tasa.tasa_usd_ves,
        url_factura=datos.url_factura,
        incidencia_id=datos.incidencia_id,
        es_gasto_comun=datos.es_gasto_comun,
    )
    db.add(egreso)
    await db.commit()
    await db.refresh(egreso)
    return egreso


@router.post(
    "/egresos",
    response_model=EgresoCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(exigir_idempotencia("egreso", roles=_ROLES_TESORERIA))],
    responses={
        400: {"description": "Tasa del día no registrada, fondo insuficiente o monto inválido"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes o usuario fantasma"},
        409: {"description": "Periodo cerrado (Candado Contable) o Idempotency-Key repetida"},
    },
)
async def registrar_egreso(
    datos: EgresoCreate,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> EgresoCreatedResponse:
    verificar_roles(usuario, _ROLES_TESORERIA)
    condo_id = _resolver_condominio_id(usuario)
    try:
        egreso = await _crear_y_persistir_egreso(db, datos, condo_id)
        return EgresoCreatedResponse(id=egreso.id, monto_usd=str(egreso.monto_usd))
    except HTTPException:
        raise
    except ErrorFinanciero as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error en base de datos al registrar egreso",
        ) from exc


async def _obtener_recibos_resumen(
    db: AsyncSession,
    usuario: Usuario,
    periodo: str | None,
) -> list[Recibo]:
    recibo_stmt = select(Recibo).order_by(Recibo.id.asc())
    if periodo is not None:
        recibo_stmt = recibo_stmt.where(Recibo.periodo == periodo)
    rol = getattr(usuario, "rol", "")
    if rol in _ROLES_JUNTA:
        recibos_result = await db.execute(recibo_stmt)
        return list(recibos_result.scalars().all())
    if rol not in ("PROPIETARIO", "INQUILINO"):
        return []
    contratos_res = await db.execute(
        select(ContratoOcupacion.unidad_id).where(
            ContratoOcupacion.usuario_id == usuario.id,
            ContratoOcupacion.es_activo.is_(True),
            ContratoOcupacion.fecha_fin.is_(None),
        )
    )
    unidades_propias = list(contratos_res.scalars().all())
    if not unidades_propias:
        return []
    recibos_result = await db.execute(recibo_stmt.where(Recibo.unidad_id.in_(unidades_propias)))
    return list(recibos_result.scalars().all())


async def _resumir_egresos_por_categoria(db: AsyncSession, periodo: str | None) -> tuple[Decimal, dict[str, str]]:
    stmt = select(Egreso.categoria, func.coalesce(func.sum(Egreso.monto_usd), CERO)).group_by(Egreso.categoria)
    if periodo is not None:
        stmt = stmt.where(Egreso.periodo == periodo)
    egresos_result = await db.execute(stmt)
    total_egresos = Decimal("0.00")
    gastos_por_categoria: dict[str, str] = {}
    for categoria, monto_sumado in egresos_result.all():
        monto_q = cuantizar(Decimal(str(CERO if monto_sumado is None else monto_sumado)))
        total_egresos += monto_q
        gastos_por_categoria[str(categoria)] = str(monto_q)
    return cuantizar(total_egresos), gastos_por_categoria


def _construir_item_cobranza(recibo: Recibo) -> EstadoCobranzaItemResponse:
    return EstadoCobranzaItemResponse(
        recibo_id=recibo.id,
        unidad_id=recibo.unidad_id,
        periodo=recibo.periodo,
        monto_usd=str(cuantizar(recibo.monto_usd)),
        estado=recibo.estado,
        saldo_usd=str(calcular_saldo_pendiente(recibo.monto_usd, recibo.monto_pagado_usd)),
    )


@router.get(
    "/resumen",
    response_model=ResumenFinancieroResponse,
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "Usuario fantasma sin activar"},
    },
)
async def resumen_financiero(
    periodo: str | None = Query(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> ResumenFinancieroResponse:
    verificar_usuario_activo(usuario)
    # Se consultan recibos antes que egresos para respetar el aislamiento por rol y el orden de sesión
    recibos = await _obtener_recibos_resumen(db, usuario, periodo)
    deuda_total = calcular_deuda_total([(r.monto_usd, r.monto_pagado_usd) for r in recibos])
    total_egresos, gastos_por_categoria = await _resumir_egresos_por_categoria(db, periodo)

    return ResumenFinancieroResponse(
        deuda_total_usd=str(cuantizar(deuda_total)),
        total_egresos_usd=str(total_egresos),
        gastos_por_categoria=gastos_por_categoria,
        estado_cobranza=[_construir_item_cobranza(r) for r in recibos],
    )


async def _validar_cierre_disponible(
    db: AsyncSession,
    condo_id: int,
    periodo: str,
) -> ReporteMensual | None:
    """Verifica que el periodo no esté cerrado ni tenga pagos en revisión pendientes en ese mismo periodo."""
    result = await db.execute(
        select(ReporteMensual)
        .where(ReporteMensual.condominio_id == condo_id, ReporteMensual.periodo == periodo)
        .with_for_update()
    )
    reporte = result.scalars().first()
    if reporte and reporte.estado == "CERRADO":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El mes ya fue cerrado (acción inmutable)",
        )

    # Aísla la validación por periodo mediante JOIN con Recibo para no bloquear otros meses
    pagos_rev = await db.execute(
        select(PagoReportado.id)
        .join(Recibo, PagoReportado.recibo_id == Recibo.id)
        .where(
            PagoReportado.condominio_id == condo_id,
            PagoReportado.estado == "EN_REVISION",
            Recibo.periodo == periodo,
        )
        .limit(1)
    )
    if pagos_rev.scalars().first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede ejecutar el cierre mensual mientras existan pagos en revisión.",
        )
    return reporte


_BloqueableT = TypeVar("_BloqueableT", Recibo, Egreso)


async def _bloquear_periodo_modelo(
    db: AsyncSession,
    modelo: type[_BloqueableT],
    condo_id: int,
    periodo: str,
) -> list[_BloqueableT]:
    res = await db.execute(
        select(modelo).where(modelo.condominio_id == condo_id, modelo.periodo == periodo).with_for_update()
    )
    filas = list(res.scalars().all())
    for fila in filas:
        fila.bloqueado = True
    return filas


@router.post(
    "/cierre-mensual",
    response_model=CierreMensualResponse,
    dependencies=[Depends(exigir_idempotencia("cierre_mensual", roles=_ROLES_TESORERIA))],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes o usuario fantasma"},
        409: {"description": "El mes ya fue cerrado o existen pagos en revisión"},
    },
)
async def cierre_mensual(
    datos: CierreMensualRequest,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
    redis_conn: Any = Depends(get_redis_client),
) -> CierreMensualResponse:
    verificar_roles(usuario, _ROLES_TESORERIA)
    condo_id = _resolver_condominio_id(usuario)
    reporte = await _validar_cierre_disponible(db, condo_id, datos.periodo)
    if reporte is None:
        reporte = ReporteMensual(condominio_id=condo_id, periodo=datos.periodo, estado="PRELIMINAR")
        db.add(reporte)

    recibos_bloqueados = await _bloquear_periodo_modelo(db, Recibo, condo_id, datos.periodo)
    await _bloquear_periodo_modelo(db, Egreso, condo_id, datos.periodo)

    reporte.estado = "CERRADO"
    reporte.cerrado_en = datetime.now(UTC)
    await db.commit()
    if recibos_bloqueados:
        await despachar_pdfs_cierre_mensual(db, redis_conn, condo_id, datos.periodo)
    return CierreMensualResponse(periodo=datos.periodo, estado="CERRADO")


@router.post(
    "/fondos",
    response_model=FondoCondominioResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(exigir_idempotencia("crear_fondo", roles=_ROLES_TESORERIA))],
    responses={
        400: {"description": "Cuerpo JSON malformado"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
        409: {"description": "Fondo duplicado o Idempotency-Key repetida"},
    },
)
async def crear_fondo_condominio(
    datos: FondoCondominioCreate,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> FondoCondominio:
    """Registra un fondo patrimonial del condominio (Reserva Legal, Caja Chica o Especial)."""
    verificar_roles(usuario, _ROLES_TESORERIA)

    existente = await db.execute(select(FondoCondominio).where(FondoCondominio.nombre == datos.nombre.strip()))
    if existente.scalars().first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un fondo patrimonial con ese nombre.",
        )

    fondo = FondoCondominio(
        nombre=datos.nombre.strip(),
        tipo=datos.tipo,
        porcentaje_recargo=cuantizar(datos.porcentaje_recargo),
        saldo_actual_usd=CERO,
        es_activo=True,
    )
    db.add(fondo)
    await db.commit()
    await db.refresh(fondo)
    return fondo


@router.get(
    "/fondos",
    response_model=list[FondoCondominioResponse],
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "Usuario fantasma sin activar"},
    },
)
async def listar_fondos_condominio(
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> list[FondoCondominio]:
    """Lista los fondos patrimoniales activos del condominio y sus saldos en USD."""
    verificar_usuario_activo(usuario)
    res = await db.execute(
        select(FondoCondominio)
        .where(FondoCondominio.es_activo.is_(True))
        .order_by(FondoCondominio.id.asc())
        .limit(limit)
        .offset(offset)
    )
    return list(res.scalars().all())


@router.post(
    "/facturar-periodo",
    response_model=FacturarPeriodoResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(exigir_idempotencia("facturar", roles=_ROLES_TESORERIA))],
    responses={
        400: {"description": "Sin unidades o configuración de alícuotas/cuota fija/fondo inválida"},
        401: {"description": "No autenticado"},
        403: {"description": "Permisos insuficientes"},
        409: {"description": "Periodo ya facturado, bloqueado por Candado Contable o Idempotency-Key repetida"},
    },
)
async def facturar_periodo(
    datos: FacturarPeriodoRequest,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> FacturarPeriodoResponse:
    """Emite atómicamente los recibos del periodo (ALICUOTA, CUOTA_FIJA o PARTES_IGUALES) y su desglose LPH."""
    verificar_roles(usuario, _ROLES_TESORERIA)

    condo_id = _resolver_condominio_id(usuario)
    await verificar_periodo_facturable(db, datos.periodo, condominio_id=condo_id)

    try:
        unidades, total_egresos, fondo_reserva, recargo_reserva = await cargar_contexto_facturacion(
            db, datos, condominio_id=condo_id
        )
        complementos_por_unidad = await cargar_complementos_unidades(
            db,
            [u.id for u in unidades],
            condominio_id=condo_id,
        )
        items_por_unidad, superavit_fondo = calcular_cargos_modalidad(
            datos,
            unidades,
            total_egresos,
            recargo_reserva,
            complementos_por_unidad=complementos_por_unidad,
        )
        total_bruto, total_credito, total_neto = await persistir_lote_facturacion(
            db,
            unidades,
            datos.periodo,
            datos.modalidad,
            items_por_unidad,
            fondo_reserva,
            recargo_reserva,
            superavit_fondo,
            condominio_id=condo_id,
            usuario_id=usuario.id,
        )
    except ErrorFinanciero as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"El periodo {datos.periodo} ya posee recibos emitidos",
        ) from exc

    return FacturarPeriodoResponse(
        periodo=datos.periodo,
        modalidad=datos.modalidad,
        recibos_emitidos=len(unidades),
        total_egresos_comunes_usd=total_egresos,
        recargo_fondo_reserva_usd=recargo_reserva,
        cuota_extraordinaria_total_usd=cuantizar(datos.cuota_extraordinaria_total_usd),
        total_facturado_bruto_usd=total_bruto,
        total_credito_descontado_usd=total_credito,
        total_facturado_neto_usd=total_neto,
        superavit_conciliado_fondo_usd=superavit_fondo,
    )


@router.get(
    "/recibos/{recibo_id}/desglose",
    response_model=ReciboDesgloseResponse,
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "No autorizado para esta unidad"},
        404: {"description": "Recibo o unidad no encontrada"},
    },
)
async def obtener_desglose_recibo(
    recibo_id: int,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> ReciboDesgloseResponse:
    """Devuelve el desglose línea por línea (ReciboItem) de un recibo de condominio."""
    recibo, condo_id = await cargar_recibo_autorizado(db, recibo_id, usuario)
    return await construir_desglose_recibo(db, recibo, condo_id)


@router.get(
    "/recibos/{recibo_id}/pdf",
    responses={
        200: {"content": {"application/pdf": {}}, "description": "Documento PDF determinista del recibo"},
        401: {"description": "No autenticado"},
        403: {"description": "No autorizado para esta unidad"},
        404: {"description": "Recibo no encontrado"},
    },
)
async def descargar_recibo_pdf(
    recibo_id: int,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> Response:
    """Genera y descarga en memoria el PDF determinista (PRELIMINAR u OFICIAL) de un recibo."""
    pdf_bytes, filename = await obtener_pdf_recibo_autorizado(db, recibo_id, usuario)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/recibos/{recibo_id}/reenviar-pdf",
    response_model=ReenvioPdfResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(exigir_idempotencia("reenviar_recibo_pdf:{recibo_id}", hash_body=False))],
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "No autorizado para esta unidad"},
        404: {"description": "Recibo no encontrado"},
        422: {"description": "Idempotency-Key faltante o inválido"},
    },
)
async def reenviar_recibo_pdf(
    recibo_id: int,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
    redis_conn: Any = Depends(get_redis_client),
) -> ReenvioPdfResponse:
    """Genera el PDF del recibo y encola su envío por correo SMTP en KeyDB."""
    return await reenviar_recibo_pdf_unidad(db, redis_conn, recibo_id, usuario)


@router.post(
    "/solvencia/{unidad_id}",
    response_model=CertificadoSolvenciaResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(exigir_idempotencia("solvencia:{unidad_id}"))],
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "No autorizado para esta unidad"},
        404: {"description": "Unidad no encontrada"},
        409: {"description": "La unidad presenta deuda pendiente o Idempotency-Key repetida"},
    },
)
async def emitir_certificado_solvencia(
    unidad_id: int,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
    redis_conn: Any = Depends(get_redis_client),
) -> CertificadoSolvenciaResponse:
    """Verifica deuda cero ($0.00 USD) y emite un Certificado de Solvencia firmado con HMAC-SHA256 y JTI."""
    return await emitir_solvencia_para_unidad(db, redis_conn, unidad_id, usuario)


@router.get(
    "/solvencia/{certificado_id}/pdf",
    responses={
        200: {"content": {"application/pdf": {}}, "description": "Documento PDF del certificado de solvencia"},
        401: {"description": "No autenticado"},
        403: {"description": "No autorizado para esta unidad"},
        404: {"description": "Certificado de solvencia no encontrado"},
    },
)
async def descargar_solvencia_pdf(
    certificado_id: int,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
) -> Response:
    """Genera y descarga en memoria el PDF determinista de un Certificado de Solvencia."""
    pdf_bytes, filename = await obtener_pdf_solvencia_autorizado(db, certificado_id, usuario)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/solvencia/{certificado_id}/reenviar-pdf",
    response_model=ReenvioPdfResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(exigir_idempotencia("reenviar_solvencia_pdf:{certificado_id}", hash_body=False))],
    responses={
        401: {"description": "No autenticado"},
        403: {"description": "No autorizado para esta unidad"},
        404: {"description": "Certificado de solvencia no encontrado"},
        422: {"description": "Idempotency-Key faltante o inválido"},
    },
)
async def reenviar_solvencia_pdf(
    certificado_id: int,
    db: AsyncSession = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
    redis_conn: Any = Depends(get_redis_client),
) -> ReenvioPdfResponse:
    """Genera el PDF del certificado de solvencia y encola su envío por correo SMTP."""
    return await reenviar_solvencia_pdf_unidad(db, redis_conn, certificado_id, usuario)


@router.get(
    "/solvencia/verificar/{folio}",
    response_model=VerificarSolvenciaResponse,
    responses={
        400: {"description": "Firma criptográfica inválida"},
        404: {"description": "Folio de solvencia no encontrado"},
    },
)
async def verificar_certificado_solvencia(
    folio: str,
    sig: str = Query(..., min_length=1, description="Firma HMAC-SHA256 del certificado"),
    condominio_id: int | None = Query(default=None, ge=1, description="Identificador opcional del condominio emisor"),
    db: AsyncSession = Depends(get_db),
) -> VerificarSolvenciaResponse:
    """Verifica públicamente la autenticidad criptográfica y la vigencia viva sin deuda del Certificado."""
    return await verificar_solvencia_publica(db, folio, sig, condominio_id)
