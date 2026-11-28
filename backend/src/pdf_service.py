# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Motor determinista en memoria de generación PDF 1.4 (stdlib only, compatible read_only: true y non-root)."""

from __future__ import annotations

import textwrap
import zlib
from collections.abc import Sequence
from dataclasses import dataclass

_ANCHO_MAX_POR_DEFECTO = 86
_LINEAS_POR_PAGINA = 44
_MARGEN_IZQUIERDO = 48
_Y_INICIAL = 748
_PASO_Y = 15

_MAPA_WINANSI: dict[str, str] = {
    "\r": " ",
    "\n": " ",
    "\t": " ",
    "\u2014": "-",
    "\u2013": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
}


@dataclass(frozen=True)
class PdfLinea:
    """Línea lógica de texto tipografiado para renderizado en una página PDF."""

    texto: str
    negrita: bool = False
    tamano: int = 10


@dataclass(frozen=True)
class ItemPdfRecibo:
    """Línea de detalle contable de un recibo para impresión en PDF."""

    tipo_item: str
    descripcion: str
    monto_usd: str


@dataclass(frozen=True)
class ComplementoPdfResumen:
    """Resumen inmutable de estacionamiento o maletero vinculado a la unidad."""

    categoria: str
    codigo: str
    ubicacion: str
    detalle_cargo: str


@dataclass(frozen=True)
class DatosReciboPdf:
    """DTO inmutable con los datos requeridos para generar el PDF de un recibo."""

    recibo_id: int
    condominio_id: int
    unidad_id: int
    identificador_unidad: str
    alicuota_aplicada: str
    periodo: str
    estado_recibo: str
    bloqueado: bool
    monto_usd: str
    monto_pagado_usd: str
    saldo_pendiente_usd: str
    credito_descontado_usd: str
    items: tuple[ItemPdfRecibo, ...] = ()
    complementos: tuple[ComplementoPdfResumen, ...] = ()


@dataclass(frozen=True)
class DatosSolvenciaPdf:
    """DTO inmutable con los datos requeridos para generar el PDF de solvencia."""

    certificado_id: int
    condominio_id: int
    folio: str
    jti: str
    unidad_id: int
    identificador_unidad: str
    fecha_emision_iso: str
    fecha_vencimiento_iso: str
    deuda_verificada_usd: str
    firma_hmac: str
    qr_token: str
    complementos: tuple[ComplementoPdfResumen, ...] = ()


def _normalizar_texto_winansi(texto: str) -> bytes:
    depurado = "".join(_MAPA_WINANSI.get(ch, " " if ord(ch) < 32 else ch) for ch in texto)
    return depurado.encode("cp1252", errors="replace")


def _escapar_cadena_pdf(texto: str) -> bytes:
    crudo = _normalizar_texto_winansi(texto)
    return crudo.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _envolver_linea(linea: PdfLinea, ancho_max: int = _ANCHO_MAX_POR_DEFECTO) -> list[PdfLinea]:
    limpio = linea.texto.strip()
    if not limpio:
        return [PdfLinea(texto="", negrita=linea.negrita, tamano=linea.tamano)]
    segmentos = textwrap.wrap(limpio, width=ancho_max, break_long_words=True, break_on_hyphens=False) or [""]
    return [PdfLinea(texto=seg, negrita=linea.negrita, tamano=linea.tamano) for seg in segmentos]


def _paginar_lineas(lineas: Sequence[PdfLinea], por_pagina: int = _LINEAS_POR_PAGINA) -> list[list[PdfLinea]]:
    if not lineas:
        return [[]]
    expandidas: list[PdfLinea] = []
    for linea in lineas:
        expandidas.extend(_envolver_linea(linea))
    return [expandidas[i : i + por_pagina] for i in range(0, len(expandidas), por_pagina)]


def _renderizar_stream_pagina(lineas: Sequence[PdfLinea]) -> bytes:
    buf = bytearray()
    y = _Y_INICIAL
    for linea in lineas:
        fuente = b"/F2" if linea.negrita else b"/F1"
        tamano_b = str(linea.tamano).encode("ascii")
        y_b = str(y).encode("ascii")
        margen_b = str(_MARGEN_IZQUIERDO).encode("ascii")
        literal = _escapar_cadena_pdf(linea.texto)
        buf.extend(
            b"BT "
            + fuente
            + b" "
            + tamano_b
            + b" Tf 1 0 0 1 "
            + margen_b
            + b" "
            + y_b
            + b" Tm ("
            + literal
            + b") Tj ET\n"
        )
        y -= _PASO_Y
    return zlib.compress(bytes(buf), level=6)


def _agregar_objeto_pdf(buf: bytearray, offsets: list[int], obj_id: int, cuerpo: bytes) -> None:
    offsets.append(len(buf))
    buf.extend(f"{obj_id} 0 obj\n".encode("ascii"))
    buf.extend(cuerpo)
    buf.extend(b"\nendobj\n")


def _objetos_pagina(stream_comp: bytes, content_id: int) -> tuple[bytes, bytes]:
    page_obj = (
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >>"
    ).encode("ascii")
    content_obj = (
        f"<< /Length {len(stream_comp)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
        + stream_comp
        + b"\nendstream"
    )
    return page_obj, content_obj


def _escribir_objetos_base(buf: bytearray, offsets: list[int], total_paginas: int) -> None:
    kids = " ".join(f"{5 + (idx * 2)} 0 R" for idx in range(total_paginas))
    _agregar_objeto_pdf(buf, offsets, 1, b"<< /Type /Catalog /Pages 2 0 R >>")
    _agregar_objeto_pdf(buf, offsets, 2, f"<< /Type /Pages /Kids [{kids}] /Count {total_paginas} >>".encode("ascii"))
    _agregar_objeto_pdf(
        buf,
        offsets,
        3,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    )
    _agregar_objeto_pdf(
        buf,
        offsets,
        4,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    )


def _ensamblar_pdf_14(streams: Sequence[bytes]) -> bytes:
    buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    _escribir_objetos_base(buf, offsets, len(streams))
    for idx, stream_comp in enumerate(streams):
        page_id = 5 + (idx * 2)
        content_id = page_id + 1
        page_obj, content_obj = _objetos_pagina(stream_comp, content_id)
        _agregar_objeto_pdf(buf, offsets, page_id, page_obj)
        _agregar_objeto_pdf(buf, offsets, content_id, content_obj)

    xref_off = len(buf)
    total_entries = len(offsets) + 1
    buf.extend(f"xref\n0 {total_entries}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets:
        buf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    buf.extend(f"trailer\n<< /Size {total_entries} /Root 1 0 R >>\nstartxref\n{xref_off}\n%%EOF\n".encode("ascii"))
    return bytes(buf)


def _lineas_complementos(complementos: Sequence[ComplementoPdfResumen]) -> list[PdfLinea]:
    lineas: list[PdfLinea] = [PdfLinea("ESTACIONAMIENTOS Y MALETEROS VINCULADOS", negrita=True, tamano=10)]
    if not complementos:
        lineas.append(PdfLinea("Sin estacionamientos ni maleteros activos vinculados."))
        return lineas
    for comp in complementos:
        texto = f"- {comp.categoria} {comp.codigo} | Ubicacion: {comp.ubicacion} | {comp.detalle_cargo}"
        lineas.append(PdfLinea(texto))
    return lineas


def _validar_recibo_pdf(datos: DatosReciboPdf) -> None:
    if datos.recibo_id <= 0 or datos.unidad_id <= 0:
        raise ValueError("Los identificadores de recibo y unidad deben ser positivos.")
    if not datos.identificador_unidad.strip() or not datos.periodo.strip():
        raise ValueError("El recibo requiere identificador de unidad y periodo.")


def _lineas_items_recibo(items: Sequence[ItemPdfRecibo]) -> list[PdfLinea]:
    if not items:
        return [PdfLinea("Sin conceptos detallados.")]
    return [PdfLinea(f"[{it.tipo_item}] {it.descripcion}: ${it.monto_usd} USD") for it in items]


def _construir_lineas_recibo(datos: DatosReciboPdf) -> list[PdfLinea]:
    estado_doc = "OFICIAL" if datos.bloqueado else "PRELIMINAR"
    lineas: list[PdfLinea] = [
        PdfLinea(f"RECIBO DE CONDOMINIO - {estado_doc}", negrita=True, tamano=13),
        PdfLinea(f"Estado de Documento: {estado_doc}", negrita=True, tamano=10),
        PdfLinea(f"Recibo ID: {datos.recibo_id} | Condominio ID: {datos.condominio_id}"),
        PdfLinea(f"Unidad: {datos.identificador_unidad} (ID {datos.unidad_id}) | Alicuota: {datos.alicuota_aplicada}%"),
        PdfLinea(f"Periodo: {datos.periodo} | Estado de Pago: {datos.estado_recibo}"),
        PdfLinea(""),
        PdfLinea("DETALLE DE CONCEPTOS", negrita=True, tamano=10),
        *_lineas_items_recibo(datos.items),
        PdfLinea(""),
        PdfLinea("RESUMEN FINANCIERO", negrita=True, tamano=10),
        PdfLinea(f"Monto Facturado: ${datos.monto_usd} USD"),
        PdfLinea(f"Credito Descontado: ${datos.credito_descontado_usd} USD"),
        PdfLinea(f"Monto Pagado: ${datos.monto_pagado_usd} USD"),
        PdfLinea(f"Saldo Pendiente: ${datos.saldo_pendiente_usd} USD", negrita=True, tamano=10),
        PdfLinea(""),
        *_lineas_complementos(datos.complementos),
    ]
    return lineas


def _validar_solvencia_pdf(datos: DatosSolvenciaPdf) -> None:
    if datos.certificado_id <= 0 or datos.unidad_id <= 0:
        raise ValueError("Los identificadores de certificado y unidad deben ser positivos.")
    if not datos.folio.strip() or not datos.identificador_unidad.strip():
        raise ValueError("El certificado de solvencia requiere folio e identificador de unidad.")


def _construir_lineas_solvencia(datos: DatosSolvenciaPdf) -> list[PdfLinea]:
    return [
        PdfLinea("CERTIFICADO DE SOLVENCIA DE CONDOMINIO", negrita=True, tamano=13),
        PdfLinea(f"Folio: {datos.folio} | Certificado ID: {datos.certificado_id}", negrita=True, tamano=10),
        PdfLinea(f"JTI: {datos.jti}"),
        PdfLinea(f"Unidad: {datos.identificador_unidad} (ID {datos.unidad_id}) | Condominio ID: {datos.condominio_id}"),
        PdfLinea(f"Deuda Verificada: ${datos.deuda_verificada_usd} USD", negrita=True, tamano=10),
        PdfLinea(f"Fecha de Emision: {datos.fecha_emision_iso} | Vigente hasta: {datos.fecha_vencimiento_iso}"),
        PdfLinea(""),
        *_lineas_complementos(datos.complementos),
        PdfLinea(""),
        PdfLinea("VERIFICACION CRIPTOGRAFICA Y QR", negrita=True, tamano=10),
        PdfLinea(f"Firma HMAC-SHA256: {datos.firma_hmac}"),
        PdfLinea(f"Token QR: {datos.qr_token}"),
    ]


def generar_pdf_recibo(datos: DatosReciboPdf) -> bytes:
    """Genera en memoria un documento PDF 1.4 determinista para un recibo de condominio."""
    _validar_recibo_pdf(datos)
    paginas = _paginar_lineas(_construir_lineas_recibo(datos))
    streams = [_renderizar_stream_pagina(pag) for pag in paginas]
    return _ensamblar_pdf_14(streams)


def generar_pdf_solvencia(datos: DatosSolvenciaPdf) -> bytes:
    """Genera en memoria un documento PDF 1.4 determinista para un certificado de solvencia."""
    _validar_solvencia_pdf(datos)
    paginas = _paginar_lineas(_construir_lineas_solvencia(datos))
    streams = [_renderizar_stream_pagina(pag) for pag in paginas]
    return _ensamblar_pdf_14(streams)
