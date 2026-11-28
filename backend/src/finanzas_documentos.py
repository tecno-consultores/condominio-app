# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Servicios de dominio para generación PDF de recibos/solvencias, verificación y despacho SMTP."""

from __future__ import annotations

import calendar
import hmac
import logging
import re
import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from redis.exceptions import RedisError
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.database import DEFAULT_CONDOMINIO_ID, bind_rls_tenant
from src.dependencies import verificar_usuario_activo
from src.facturacion_lph import ComplementosUnidad, cargar_complementos_unidades
from src.finanzas import (
    CERO,
    calcular_saldo_pendiente,
    construir_qr_token_solvencia,
    cuantizar,
    generar_firma_solvencia,
    verificar_firma_solvencia,
)
from src.models import (
    CertificadoSolvencia,
    ContratoOcupacion,
    Recibo,
    ReciboItem,
    Unidad,
    Usuario,
)
from src.pdf_service import (
    ComplementoPdfResumen,
    DatosReciboPdf,
    DatosSolvenciaPdf,
    ItemPdfRecibo,
    generar_pdf_recibo,
    generar_pdf_solvencia,
)
from src.schemas import (
    CertificadoSolvenciaResponse,
    ComplementoFinancieroResumen,
    ReciboDesgloseResponse,
    ReciboItemResponse,
    ReenvioPdfResponse,
    VerificarSolvenciaResponse,
)
from src.security import get_solvency_signing_key
from src.worker_scheduler import construir_adjunto_pdf, encolar_notificacion_correo

logger = logging.getLogger(__name__)
_ROLES_JUNTA_DOC = ("PRESIDENTE", "VICEPRESIDENTE", "TESORERO", "SECRETARIO", "VOCERO")


@dataclass(frozen=True)
class SolicitudCorreoPdf:
    """DTO inmutable para encolar correos SMTP con adjunto PDF."""

    destinatarios: list[str]
    asunto: str
    cuerpo: str
    filename: str
    pdf_bytes: bytes


def resolver_condominio_id(entidad: object, defecto: int = DEFAULT_CONDOMINIO_ID) -> int:
    raw = getattr(entidad, "condominio_id", None)
    return int(defecto if raw is None else raw)


async def verificar_acceso_unidad(
    db: AsyncSession,
    usuario: Usuario,
    unidad_id: int,
    roles_junta: Sequence[str] = _ROLES_JUNTA_DOC,
) -> None:
    if getattr(usuario, "rol", "") in roles_junta:
        return
    condo_id = resolver_condominio_id(usuario)
    res = await db.execute(
        select(ContratoOcupacion).where(
            ContratoOcupacion.usuario_id == usuario.id,
            ContratoOcupacion.unidad_id == unidad_id,
            ContratoOcupacion.condominio_id == condo_id,
            ContratoOcupacion.es_activo.is_(True),
            ContratoOcupacion.fecha_fin.is_(None),
        )
    )
    if res.scalars().first() is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tiene autorización para consultar o emitir documentos de esta unidad.",
        )


async def cargar_recibo_autorizado(
    db: AsyncSession,
    recibo_id: int,
    usuario: Usuario,
) -> tuple[Recibo, int]:
    verificar_usuario_activo(usuario)
    condo_id = resolver_condominio_id(usuario)
    rec_res = await db.execute(select(Recibo).where(Recibo.id == recibo_id, Recibo.condominio_id == condo_id))
    recibo = rec_res.scalars().first()
    if not recibo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recibo no encontrado.")
    await verificar_acceso_unidad(db, usuario, recibo.unidad_id)
    return recibo, condo_id


async def cargar_certificado_autorizado(
    db: AsyncSession,
    certificado_id: int,
    usuario: Usuario,
) -> tuple[CertificadoSolvencia, int]:
    verificar_usuario_activo(usuario)
    condo_id = resolver_condominio_id(usuario)
    cert_res = await db.execute(
        select(CertificadoSolvencia).where(
            CertificadoSolvencia.id == certificado_id,
            CertificadoSolvencia.condominio_id == condo_id,
        )
    )
    cert = cert_res.scalars().first()
    if not cert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Certificado de solvencia no encontrado.")
    await verificar_acceso_unidad(db, usuario, cert.unidad_id)
    return cert, condo_id


async def cargar_info_unidad(
    db: AsyncSession,
    unidad_id: int,
    condominio_id: int = DEFAULT_CONDOMINIO_ID,
) -> tuple[str, Decimal]:
    uni_res = await db.execute(select(Unidad).where(Unidad.id == unidad_id, Unidad.condominio_id == condominio_id))
    unidad = uni_res.scalars().first()
    if unidad is None:
        return f"UNIDAD-{unidad_id}", Decimal("0.0000")
    alicuota_raw = getattr(unidad, "alicuota", None)
    return unidad.identificador, Decimal("0.0000") if alicuota_raw is None else alicuota_raw


def calcular_credito_descontado(items: Sequence[ReciboItem]) -> Decimal:
    total = CERO
    for it in items:
        if it.tipo_item == "ABONO_CREDITO_PREVIO" and it.monto_usd < CERO:
            total -= it.monto_usd
    return cuantizar(total)


async def cargar_complementos_resumen_unidad(
    db: AsyncSession,
    unidad_id: int,
    entidad: object,
    condo_defecto: int,
) -> tuple[list[ComplementoFinancieroResumen], list[ComplementoFinancieroResumen]]:
    condominio_id = resolver_condominio_id(entidad, condo_defecto)
    comp_map = await cargar_complementos_unidades(db, [unidad_id], condominio_id=condominio_id)
    comp = comp_map.get(unidad_id, ComplementosUnidad())
    return (
        [ComplementoFinancieroResumen.model_validate(p) for p in comp.puestos],
        [ComplementoFinancieroResumen.model_validate(m) for m in comp.maleteros],
    )


def _formatear_detalle_complemento(comp: ComplementoFinancieroResumen) -> str:
    if comp.tarifa_fija_usd is not None:
        return f"Tarifa fija: ${cuantizar(comp.tarifa_fija_usd)} USD | Alic. adic.: {comp.alicuota_adicional}%"
    return f"Alicuota adicional: {comp.alicuota_adicional}%"


def convertir_complementos_pdf(
    estacionamientos: Sequence[ComplementoFinancieroResumen],
    maleteros: Sequence[ComplementoFinancieroResumen],
) -> tuple[ComplementoPdfResumen, ...]:
    lista: list[ComplementoPdfResumen] = []
    for puesto in estacionamientos:
        lista.append(
            ComplementoPdfResumen(
                categoria="Estacionamiento",
                codigo=puesto.codigo,
                ubicacion=puesto.ubicacion,
                detalle_cargo=_formatear_detalle_complemento(puesto),
            )
        )
    for maletero in maleteros:
        lista.append(
            ComplementoPdfResumen(
                categoria="Maletero",
                codigo=maletero.codigo,
                ubicacion=maletero.ubicacion,
                detalle_cargo=_formatear_detalle_complemento(maletero),
            )
        )
    return tuple(lista)


def _limpiar_correos(raw_correos: Sequence[str | None]) -> list[str]:
    limpios = [c.strip() for c in raw_correos if c and c.strip()]
    return list(dict.fromkeys(limpios))


async def resolver_destinatarios_unidad(
    db: AsyncSession,
    unidad_id: int,
    condo_id: int,
    fallback_correo: str | None = None,
) -> list[str]:
    res_contratos = await db.execute(
        select(ContratoOcupacion.usuario_id).where(
            ContratoOcupacion.unidad_id == unidad_id,
            ContratoOcupacion.condominio_id == condo_id,
            ContratoOcupacion.es_activo.is_(True),
            ContratoOcupacion.fecha_fin.is_(None),
        )
    )
    uids = list(res_contratos.scalars().all())
    correos: list[str] = []
    if uids:
        res_usuarios = await db.execute(
            select(Usuario.correo).where(
                Usuario.id.in_(uids),
                Usuario.condominio_id == condo_id,
                Usuario.es_activo.is_(True),
            )
        )
        correos = _limpiar_correos(list(res_usuarios.scalars().all()))
    if not correos and fallback_correo:
        return _limpiar_correos([fallback_correo])
    return correos


async def encolar_pdf_seguro(redis_conn: Any, solicitud: SolicitudCorreoPdf) -> None:
    if not solicitud.destinatarios:
        return
    try:
        adjunto = construir_adjunto_pdf(solicitud.filename, solicitud.pdf_bytes)
        await encolar_notificacion_correo(
            solicitud.destinatarios,
            solicitud.asunto,
            solicitud.cuerpo,
            redis_client=redis_conn,
            adjuntos=[adjunto],
        )
    except (RedisError, OSError, ValueError) as exc:
        logger.warning("No se pudo encolar PDF %s para correo SMTP: %s", solicitud.filename, exc)


async def construir_desglose_recibo(
    db: AsyncSession,
    recibo: Recibo,
    condo_id: int,
) -> ReciboDesgloseResponse:
    identificador, alicuota = await cargar_info_unidad(db, recibo.unidad_id, condominio_id=condo_id)
    items_res = await db.execute(
        select(ReciboItem)
        .where(ReciboItem.recibo_id == recibo.id, ReciboItem.condominio_id == condo_id)
        .order_by(ReciboItem.id.asc())
    )
    items = list(items_res.scalars().all())
    credito_desc = calcular_credito_descontado(items)
    estacionamientos, maleteros = await cargar_complementos_resumen_unidad(db, recibo.unidad_id, recibo, condo_id)
    return ReciboDesgloseResponse(
        recibo_id=recibo.id,
        unidad_id=recibo.unidad_id,
        identificador_unidad=identificador,
        alicuota_aplicada=alicuota,
        periodo=recibo.periodo,
        monto_usd=cuantizar(recibo.monto_usd),
        monto_pagado_usd=cuantizar(recibo.monto_pagado_usd),
        saldo_pendiente_usd=calcular_saldo_pendiente(recibo.monto_usd, recibo.monto_pagado_usd),
        credito_descontado_usd=credito_desc,
        estado=recibo.estado,
        bloqueado=recibo.bloqueado,
        items=[ReciboItemResponse.model_validate(it) for it in items],
        estacionamientos=estacionamientos,
        maleteros=maleteros,
    )


def generar_pdf_recibo_desde_desglose(desglose: ReciboDesgloseResponse, condo_id: int) -> tuple[bytes, str]:
    estado_doc = "OFICIAL" if desglose.bloqueado else "PRELIMINAR"
    filename = f"recibo_{desglose.recibo_id}_{estado_doc}.pdf"
    items_pdf = tuple(
        ItemPdfRecibo(tipo_item=it.tipo_item, descripcion=it.descripcion, monto_usd=str(cuantizar(it.monto_usd)))
        for it in desglose.items
    )
    datos_pdf = DatosReciboPdf(
        recibo_id=desglose.recibo_id,
        condominio_id=condo_id,
        unidad_id=desglose.unidad_id,
        identificador_unidad=desglose.identificador_unidad,
        alicuota_aplicada=str(desglose.alicuota_aplicada),
        periodo=desglose.periodo,
        estado_recibo=desglose.estado,
        bloqueado=desglose.bloqueado,
        monto_usd=str(cuantizar(desglose.monto_usd)),
        monto_pagado_usd=str(cuantizar(desglose.monto_pagado_usd)),
        saldo_pendiente_usd=str(cuantizar(desglose.saldo_pendiente_usd)),
        credito_descontado_usd=str(cuantizar(desglose.credito_descontado_usd)),
        items=items_pdf,
        complementos=convertir_complementos_pdf(desglose.estacionamientos, desglose.maleteros),
    )
    return generar_pdf_recibo(datos_pdf), filename


async def generar_pdf_solvencia_desde_modelo(
    db: AsyncSession,
    cert: CertificadoSolvencia,
    condo_id: int,
) -> tuple[bytes, str, str]:
    identificador, _ = await cargar_info_unidad(db, cert.unidad_id, condominio_id=condo_id)
    estacionamientos, maleteros = await cargar_complementos_resumen_unidad(db, cert.unidad_id, cert, condo_id)
    venc_iso = cert.fecha_vencimiento.isoformat()
    emision_iso = cert.fecha_emision.date().isoformat() if cert.fecha_emision else venc_iso
    cert_jti = getattr(cert, "jti", None) or ""
    qr_token = construir_qr_token_solvencia(cert.folio, identificador, venc_iso, cert.firma_hmac, jti=cert_jti)
    folio_limpio = re.sub(r"[^A-Za-z0-9._-]", "_", cert.folio)
    filename = f"solvencia_{folio_limpio}.pdf"
    datos_pdf = DatosSolvenciaPdf(
        certificado_id=cert.id or 1,
        condominio_id=condo_id,
        folio=cert.folio,
        jti=cert_jti,
        unidad_id=cert.unidad_id,
        identificador_unidad=identificador,
        fecha_emision_iso=emision_iso,
        fecha_vencimiento_iso=venc_iso,
        deuda_verificada_usd=str(cuantizar(cert.deuda_verificada_usd)),
        firma_hmac=cert.firma_hmac,
        qr_token=qr_token,
        complementos=convertir_complementos_pdf(estacionamientos, maleteros),
    )
    return generar_pdf_solvencia(datos_pdf), filename, identificador


async def despachar_pdfs_cierre_mensual(
    db: AsyncSession,
    redis_conn: Any,
    condo_id: int,
    periodo: str,
) -> None:
    res_recibos = await db.execute(
        select(Recibo).where(Recibo.condominio_id == condo_id, Recibo.periodo == periodo).order_by(Recibo.id.asc())
    )
    for recibo in res_recibos.scalars().all():
        destinatarios = await resolver_destinatarios_unidad(db, recibo.unidad_id, condo_id)
        if not destinatarios:
            continue
        desglose = await construir_desglose_recibo(db, recibo, condo_id)
        pdf_bytes, filename = generar_pdf_recibo_desde_desglose(desglose, condo_id)
        await encolar_pdf_seguro(
            redis_conn,
            SolicitudCorreoPdf(
                destinatarios=destinatarios,
                asunto=f"Recibo Oficial {recibo.periodo} - Unidad {desglose.identificador_unidad}",
                cuerpo=(
                    f"Adjunto su recibo oficial correspondiente al periodo {recibo.periodo} "
                    f"para la unidad {desglose.identificador_unidad}."
                ),
                filename=filename,
                pdf_bytes=pdf_bytes,
            ),
        )


async def despachar_solvencia_emitida(
    db: AsyncSession,
    redis_conn: Any,
    cert: CertificadoSolvencia,
    identificador: str,
    usuario: Usuario,
) -> None:
    condo_id = resolver_condominio_id(cert)
    pdf_bytes, filename, _ = await generar_pdf_solvencia_desde_modelo(db, cert, condo_id)
    destinatarios = await resolver_destinatarios_unidad(
        db,
        cert.unidad_id,
        condo_id,
        fallback_correo=getattr(usuario, "correo", None),
    )
    await encolar_pdf_seguro(
        redis_conn,
        SolicitudCorreoPdf(
            destinatarios=destinatarios,
            asunto=f"Certificado de Solvencia {cert.folio} - Unidad {identificador}",
            cuerpo=f"Adjunto su certificado de solvencia {cert.folio} para la unidad {identificador}.",
            filename=filename,
            pdf_bytes=pdf_bytes,
        ),
    )


async def obtener_pdf_recibo_autorizado(db: AsyncSession, recibo_id: int, usuario: Usuario) -> tuple[bytes, str]:
    recibo, condo_id = await cargar_recibo_autorizado(db, recibo_id, usuario)
    desglose = await construir_desglose_recibo(db, recibo, condo_id)
    return generar_pdf_recibo_desde_desglose(desglose, condo_id)


async def reenviar_recibo_pdf_unidad(
    db: AsyncSession,
    redis_conn: Any,
    recibo_id: int,
    usuario: Usuario,
) -> ReenvioPdfResponse:
    recibo, condo_id = await cargar_recibo_autorizado(db, recibo_id, usuario)
    desglose = await construir_desglose_recibo(db, recibo, condo_id)
    pdf_bytes, filename = generar_pdf_recibo_desde_desglose(desglose, condo_id)
    destinatarios = await resolver_destinatarios_unidad(
        db,
        recibo.unidad_id,
        condo_id,
        fallback_correo=getattr(usuario, "correo", None),
    )
    estado_doc = "OFICIAL" if desglose.bloqueado else "PRELIMINAR"
    await encolar_pdf_seguro(
        redis_conn,
        SolicitudCorreoPdf(
            destinatarios=destinatarios,
            asunto=f"Recibo {estado_doc} {recibo.periodo} - Unidad {desglose.identificador_unidad}",
            cuerpo=(
                f"Adjunto su recibo {estado_doc.lower()} del periodo {recibo.periodo} "
                f"para la unidad {desglose.identificador_unidad}."
            ),
            filename=filename,
            pdf_bytes=pdf_bytes,
        ),
    )
    return ReenvioPdfResponse(mensaje=f"Recibo PDF {filename} encolado para envío por correo SMTP.", estado="ENCOLADO")


async def obtener_pdf_solvencia_autorizado(
    db: AsyncSession,
    certificado_id: int,
    usuario: Usuario,
) -> tuple[bytes, str]:
    cert, condo_id = await cargar_certificado_autorizado(db, certificado_id, usuario)
    pdf_bytes, filename, _ = await generar_pdf_solvencia_desde_modelo(db, cert, condo_id)
    return pdf_bytes, filename


async def reenviar_solvencia_pdf_unidad(
    db: AsyncSession,
    redis_conn: Any,
    certificado_id: int,
    usuario: Usuario,
) -> ReenvioPdfResponse:
    cert, condo_id = await cargar_certificado_autorizado(db, certificado_id, usuario)
    pdf_bytes, filename, identificador = await generar_pdf_solvencia_desde_modelo(db, cert, condo_id)
    destinatarios = await resolver_destinatarios_unidad(
        db,
        cert.unidad_id,
        condo_id,
        fallback_correo=getattr(usuario, "correo", None),
    )
    await encolar_pdf_seguro(
        redis_conn,
        SolicitudCorreoPdf(
            destinatarios=destinatarios,
            asunto=f"Certificado de Solvencia {cert.folio} - Unidad {identificador}",
            cuerpo=f"Adjunto su certificado de solvencia {cert.folio} para la unidad {identificador}.",
            filename=filename,
            pdf_bytes=pdf_bytes,
        ),
    )
    return ReenvioPdfResponse(
        mensaje=f"Certificado de solvencia PDF {filename} encolado para envío por correo SMTP.",
        estado="ENCOLADO",
    )


def _fin_de_mes(fecha_base: date) -> date:
    ultimo_dia = calendar.monthrange(fecha_base.year, fecha_base.month)[1]
    return date(fecha_base.year, fecha_base.month, ultimo_dia)


async def obtener_deuda_viva_unidad(
    db: AsyncSession,
    unidad_id: int,
    condominio_id: int = DEFAULT_CONDOMINIO_ID,
) -> Decimal:
    """Calcula en SQL la deuda viva total (> 0.00) de una unidad sobre recibos no pagados."""
    stmt = select(func.coalesce(func.sum(Recibo.monto_usd - Recibo.monto_pagado_usd), CERO)).where(
        Recibo.unidad_id == unidad_id,
        Recibo.condominio_id == condominio_id,
        Recibo.estado != "PAGADO",
    )
    res = await db.execute(stmt)
    raw = res.scalars().first()
    deuda = cuantizar(Decimal(str(raw if raw is not None else CERO)))
    return max(CERO, deuda)


async def emitir_solvencia_para_unidad(
    db: AsyncSession,
    redis_conn: Any,
    unidad_id: int,
    usuario: Usuario,
) -> CertificadoSolvenciaResponse:
    verificar_usuario_activo(usuario)
    condo_id = resolver_condominio_id(usuario)
    uni_res = await db.execute(select(Unidad).where(Unidad.id == unidad_id, Unidad.condominio_id == condo_id))
    unidad = uni_res.scalars().first()
    if not unidad:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unidad no encontrada.")
    await verificar_acceso_unidad(db, usuario, unidad.id)
    deuda = await obtener_deuda_viva_unidad(db, unidad.id, condominio_id=condo_id)
    if deuda > CERO:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"La unidad presenta deuda pendiente de {deuda} USD y no puede emitir Certificado de Solvencia.",
        )
    hoy = date.today()
    vencimiento = _fin_de_mes(hoy)
    folio = f"SOLV-{hoy.strftime('%Y%m')}-{unidad.id:04d}-{secrets.token_hex(2).upper()}"
    cert_jti = str(uuid.uuid4())
    firma = generar_firma_solvencia(
        folio,
        unidad.identificador,
        vencimiento.isoformat(),
        get_solvency_signing_key(),
        jti=cert_jti,
    )
    ahora = datetime.now(UTC)
    cert = CertificadoSolvencia(
        condominio_id=condo_id,
        jti=cert_jti,
        folio=folio,
        unidad_id=unidad.id,
        emitido_por_id=usuario.id,
        fecha_emision=ahora,
        fecha_vencimiento=vencimiento,
        deuda_verificada_usd=CERO,
        firma_hmac=firma,
    )
    db.add(cert)
    await db.commit()
    await db.refresh(cert)
    qr_token = construir_qr_token_solvencia(folio, unidad.identificador, vencimiento.isoformat(), firma, jti=cert_jti)
    estacionamientos, maleteros = await cargar_complementos_resumen_unidad(db, unidad.id, unidad, condo_id)
    await despachar_solvencia_emitida(db, redis_conn, cert, unidad.identificador, usuario)
    return CertificadoSolvenciaResponse(
        id=cert.id or 1,
        jti=cert.jti,
        folio=cert.folio,
        unidad_id=cert.unidad_id,
        identificador_unidad=unidad.identificador,
        emitido_por_id=cert.emitido_por_id,
        fecha_emision=cert.fecha_emision or ahora,
        fecha_vencimiento=cert.fecha_vencimiento,
        deuda_verificada_usd=CERO,
        firma_hmac=cert.firma_hmac,
        qr_token=qr_token,
        estacionamientos=estacionamientos,
        maleteros=maleteros,
    )


def _validar_firma_certificado(cert: CertificadoSolvencia, identificador: str, sig: str, cert_jti: str) -> None:
    es_valida = verificar_firma_solvencia(
        cert.folio,
        identificador,
        cert.fecha_vencimiento.isoformat(),
        sig,
        get_solvency_signing_key(),
        jti=cert_jti or None,
    )
    if not es_valida or not hmac.compare_digest(sig.strip(), cert.firma_hmac):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Firma criptográfica de solvencia inválida o adulterada.",
        )


async def verificar_solvencia_publica(
    db: AsyncSession,
    folio: str,
    sig: str,
    condominio_id: int | None,
) -> VerificarSolvenciaResponse:
    await bind_rls_tenant(db, condominio_id or DEFAULT_CONDOMINIO_ID)
    cert_res = await db.execute(select(CertificadoSolvencia).where(CertificadoSolvencia.folio == folio.strip()))
    cert = cert_res.scalars().first()
    if not cert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Certificado de solvencia no encontrado.")
    cert_condo = resolver_condominio_id(cert)
    identificador, _ = await cargar_info_unidad(db, cert.unidad_id, condominio_id=cert_condo)
    cert_jti = getattr(cert, "jti", None) or ""
    _validar_firma_certificado(cert, identificador, sig, cert_jti)
    deuda_viva = await obtener_deuda_viva_unidad(db, cert.unidad_id, condominio_id=cert_condo)
    vigente = cert.fecha_vencimiento >= date.today() and deuda_viva == CERO
    estacionamientos, maleteros = await cargar_complementos_resumen_unidad(db, cert.unidad_id, cert, cert_condo)
    return VerificarSolvenciaResponse(
        valido=True,
        jti=cert_jti,
        folio=cert.folio,
        unidad_id=cert.unidad_id,
        identificador_unidad=identificador,
        fecha_vencimiento=cert.fecha_vencimiento,
        vigente=vigente,
        deuda_verificada_usd=deuda_viva,
        firma_hmac=cert.firma_hmac,
        estacionamientos=estacionamientos,
        maleteros=maleteros,
    )
