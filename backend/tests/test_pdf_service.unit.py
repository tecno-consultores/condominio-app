# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Pruebas unitarias del motor determinista de generación PDF 1.4 en memoria."""

from __future__ import annotations

import re
import zlib

import pytest

from src.pdf_service import (
    ComplementoPdfResumen,
    DatosReciboPdf,
    DatosSolvenciaPdf,
    ItemPdfRecibo,
    PdfLinea,
    _ensamblar_pdf_14,
    _envolver_linea,
    _escapar_cadena_pdf,
    _normalizar_texto_winansi,
    _paginar_lineas,
    _renderizar_stream_pagina,
    generar_pdf_recibo,
    generar_pdf_solvencia,
)


def _extraer_streams_texto(pdf_bytes: bytes) -> list[str]:
    patron = re.compile(rb"<< /Length (\d+) /Filter /FlateDecode >>\nstream\n(.*?)\nendstream", re.DOTALL)
    textos: list[str] = []
    for match in patron.finditer(pdf_bytes):
        longitud = int(match.group(1))
        comprimido = match.group(2)
        assert len(comprimido) == longitud
        textos.append(zlib.decompress(comprimido).decode("cp1252"))
    return textos


def _verificar_estructura_pdf(pdf_bytes: bytes) -> int:
    assert pdf_bytes.startswith(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    assert pdf_bytes.endswith(b"%%EOF\n")

    startxref_match = re.search(rb"startxref\n(\d+)\n%%EOF\n$", pdf_bytes)
    assert startxref_match is not None
    xref_offset = int(startxref_match.group(1))

    xref_tail = pdf_bytes[xref_offset:]
    header_match = re.match(rb"xref\n0 (\d+)\n", xref_tail)
    assert header_match is not None
    total_objs = int(header_match.group(1))
    assert total_objs >= 7

    tabla = xref_tail[header_match.end() :].splitlines()
    assert tabla[0] == b"0000000000 65535 f "
    for obj_id in range(1, total_objs):
        entrada = tabla[obj_id]
        assert len(entrada) == 19
        off = int(entrada[:10])
        assert entrada[10:] == b" 00000 n "
        assert pdf_bytes[off:].startswith(f"{obj_id} 0 obj\n".encode("ascii"))

    assert b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n" in pdf_bytes
    assert (
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>\nendobj\n"
        in pdf_bytes
    )
    assert (
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>\nendobj\n"
        in pdf_bytes
    )
    assert b"/MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >>" in pdf_bytes
    assert f"trailer\n<< /Size {total_objs} /Root 1 0 R >>".encode("ascii") in pdf_bytes

    count_match = re.search(rb"2 0 obj\n<< /Type /Pages /Kids \[([^\]]+)\] /Count (\d+) >>", pdf_bytes)
    assert count_match is not None
    paginas = int(count_match.group(2))
    assert len(count_match.group(1).split(b" 0 R")) - 1 == paginas
    return paginas


def test_pdf_recibo_preliminar_vs_oficial_determinista() -> None:
    base_kwargs = {
        "recibo_id": 15,
        "condominio_id": 1,
        "unidad_id": 7,
        "identificador_unidad": "A-101",
        "alicuota_aplicada": "12.5000",
        "periodo": "2026-11",
        "estado_recibo": "PENDIENTE",
        "monto_usd": "120.00",
        "monto_pagado_usd": "20.00",
        "saldo_pendiente_usd": "100.00",
        "credito_descontado_usd": "5.00",
        "items": (
            ItemPdfRecibo(tipo_item="GASTO_COMUN", descripcion="Mantenimiento ascensor", monto_usd="110.00"),
            ItemPdfRecibo(tipo_item="ESTACIONAMIENTO", descripcion="Puesto E-01", monto_usd="10.00"),
        ),
        "complementos": (
            ComplementoPdfResumen(
                categoria="Estacionamiento",
                codigo="E-01",
                ubicacion="Sotano 1",
                detalle_cargo="Tarifa fija: $10.00 USD | Alic. adic.: 0.5000%",
            ),
            ComplementoPdfResumen(
                categoria="Maletero",
                codigo="M-03",
                ubicacion="Nivel PB",
                detalle_cargo="Alicuota adicional: 0.2500%",
            ),
        ),
    }
    datos_preliminar = DatosReciboPdf(bloqueado=False, **base_kwargs)
    datos_oficial = DatosReciboPdf(bloqueado=True, **base_kwargs)

    pdf_pre_1 = generar_pdf_recibo(datos_preliminar)
    pdf_pre_2 = generar_pdf_recibo(datos_preliminar)
    pdf_ofi = generar_pdf_recibo(datos_oficial)

    assert pdf_pre_1 == pdf_pre_2
    assert pdf_pre_1 != pdf_ofi
    assert _verificar_estructura_pdf(pdf_pre_1) == 1
    assert _verificar_estructura_pdf(pdf_ofi) == 1
    assert b"/Kids [5 0 R]" in pdf_ofi
    assert b"/Type /Page /Parent 2 0 R" in pdf_ofi
    assert b"/Contents 6 0 R" in pdf_ofi

    streams_pre = _extraer_streams_texto(pdf_pre_1)
    streams_ofi = _extraer_streams_texto(pdf_ofi)
    assert len(streams_pre) == 1
    assert "/F2 13 Tf 1 0 0 1 48 748 Tm (RECIBO DE CONDOMINIO - PRELIMINAR) Tj ET" in streams_pre[0]
    assert "/F2 10 Tf 1 0 0 1 48 733 Tm (Estado de Documento: PRELIMINAR) Tj ET" in streams_pre[0]
    assert "/F2 13 Tf 1 0 0 1 48 748 Tm (RECIBO DE CONDOMINIO - OFICIAL) Tj ET" in streams_ofi[0]
    assert "/F2 10 Tf 1 0 0 1 48 733 Tm (Estado de Documento: OFICIAL) Tj ET" in streams_ofi[0]

    contenido = streams_ofi[0]
    for esperado in (
        "(Recibo ID: 15 | Condominio ID: 1) Tj",
        "(Unidad: A-101 \\(ID 7\\) | Alicuota: 12.5000%) Tj",
        "(Periodo: 2026-11 | Estado de Pago: PENDIENTE) Tj",
        "/F2 10 Tf 1 0 0 1 48 658 Tm (DETALLE DE CONCEPTOS) Tj",
        "([GASTO_COMUN] Mantenimiento ascensor: $110.00 USD) Tj",
        "([ESTACIONAMIENTO] Puesto E-01: $10.00 USD) Tj",
        "/F2 10 Tf 1 0 0 1 48 598 Tm (RESUMEN FINANCIERO) Tj",
        "(Monto Facturado: $120.00 USD) Tj",
        "(Credito Descontado: $5.00 USD) Tj",
        "(Monto Pagado: $20.00 USD) Tj",
        "/F2 10 Tf 1 0 0 1 48 538 Tm (Saldo Pendiente: $100.00 USD) Tj",
        "/F2 10 Tf 1 0 0 1 48 508 Tm (ESTACIONAMIENTOS Y MALETEROS VINCULADOS) Tj",
        "(- Estacionamiento E-01 | Ubicacion: Sotano 1 | Tarifa fija: $10.00 USD | Alic. adic.:) Tj",
        "(0.5000%) Tj",
        "(- Maletero M-03 | Ubicacion: Nivel PB | Alicuota adicional: 0.2500%) Tj",
    ):
        assert esperado in contenido


def test_pdf_recibo_sin_items_ni_complementos() -> None:
    datos = DatosReciboPdf(
        recibo_id=1,
        condominio_id=1,
        unidad_id=1,
        identificador_unidad="B-01",
        alicuota_aplicada="5.0000",
        periodo="2026-10",
        estado_recibo="PAGADO",
        bloqueado=True,
        monto_usd="50.00",
        monto_pagado_usd="50.00",
        saldo_pendiente_usd="0.00",
        credito_descontado_usd="0.00",
    )
    pdf_bytes = generar_pdf_recibo(datos)
    assert _verificar_estructura_pdf(pdf_bytes) == 1
    texto = _extraer_streams_texto(pdf_bytes)[0]
    assert "(Sin conceptos detallados.) Tj" in texto
    assert "(Sin estacionamientos ni maleteros activos vinculados.) Tj" in texto


def test_pdf_solvencia_determinista_y_contenido() -> None:
    datos = DatosSolvenciaPdf(
        certificado_id=9,
        condominio_id=2,
        folio="SOLV-202611-0007-AB12",
        jti="11111111-2222-4333-8444-555555555555",
        unidad_id=7,
        identificador_unidad="PH-01",
        fecha_emision_iso="2026-11-24",
        fecha_vencimiento_iso="2026-11-30",
        deuda_verificada_usd="0.00",
        firma_hmac="a" * 64,
        qr_token="qr-seed-token-solvencia.mock-aaaa",
        complementos=(
            ComplementoPdfResumen(
                categoria="Estacionamiento",
                codigo="E-12",
                ubicacion="Sotano 2",
                detalle_cargo="Tarifa fija: $5.00 USD | Alic. adic.: 0.0000%",
            ),
        ),
    )
    pdf_1 = generar_pdf_solvencia(datos)
    pdf_2 = generar_pdf_solvencia(datos)
    assert pdf_1 == pdf_2
    assert _verificar_estructura_pdf(pdf_1) == 1

    texto = _extraer_streams_texto(pdf_1)[0]
    for esperado in (
        "/F2 13 Tf 1 0 0 1 48 748 Tm (CERTIFICADO DE SOLVENCIA DE CONDOMINIO) Tj",
        "/F2 10 Tf 1 0 0 1 48 733 Tm (Folio: SOLV-202611-0007-AB12 | Certificado ID: 9) Tj",
        "(JTI: 11111111-2222-4333-8444-555555555555) Tj",
        "(Unidad: PH-01 \\(ID 7\\) | Condominio ID: 2) Tj",
        "/F2 10 Tf 1 0 0 1 48 688 Tm (Deuda Verificada: $0.00 USD) Tj",
        "(Fecha de Emision: 2026-11-24 | Vigente hasta: 2026-11-30) Tj",
        "/F2 10 Tf 1 0 0 1 48 643 Tm (ESTACIONAMIENTOS Y MALETEROS VINCULADOS) Tj",
        "(- Estacionamiento E-12 | Ubicacion: Sotano 2 | Tarifa fija: $5.00 USD | Alic. adic.:) Tj",
        "(0.0000%) Tj",
        "/F2 10 Tf 1 0 0 1 48 583 Tm (VERIFICACION CRIPTOGRAFICA Y QR) Tj",
        f"(Firma HMAC-SHA256: {'a' * 64}) Tj",
        "(Token QR: qr-seed-token-solvencia.mock-aaaa) Tj",
    ):
        assert esperado in texto


def test_winansi_escape_wrapping_y_paginacion_multipagina() -> None:
    escapado = _escapar_cadena_pdf("Café (Torre\\Norte)\u2014\u2013\u2018A\u2019\u201cVIP\u201d\r\t\n")
    assert escapado == b"Caf\xe9 \\(Torre\\\\Norte\\)--'A'\"VIP\"   "
    assert _normalizar_texto_winansi("\u2603") == b"?"

    assert _envolver_linea(PdfLinea("   ", negrita=True, tamano=11)) == [PdfLinea("", negrita=True, tamano=11)]
    envueltas = _envolver_linea(PdfLinea("X" * 180, negrita=False, tamano=9))
    assert len(envueltas) == 3
    assert len(envueltas[0].texto) == 86
    assert all(len(seg.texto) <= 86 and seg.tamano == 9 and not seg.negrita for seg in envueltas)

    larga_guion = "A" * 80 + "-" + "B" * 20
    env_guion = _envolver_linea(PdfLinea(larga_guion))
    assert env_guion == [PdfLinea("A" * 80 + "-" + "B" * 5), PdfLinea("B" * 15)]

    assert _paginar_lineas([]) == [[]]
    pags_44 = _paginar_lineas([PdfLinea(f"L{i}") for i in range(44)])
    assert len(pags_44) == 1
    pags_45 = _paginar_lineas([PdfLinea(f"L{i}") for i in range(45)])
    assert [len(p) for p in pags_45] == [44, 1]

    stream_comp = _renderizar_stream_pagina([PdfLinea("Titulo", negrita=True, tamano=12)])
    assert stream_comp == zlib.compress(b"BT /F2 12 Tf 1 0 0 1 48 748 Tm (Titulo) Tj ET\n", level=6)

    pdf_dos_streams = _ensamblar_pdf_14([stream_comp, stream_comp])
    assert _verificar_estructura_pdf(pdf_dos_streams) == 2
    assert b"/Kids [5 0 R 7 0 R] /Count 2" in pdf_dos_streams
    assert b"5 0 obj\n<< /Type /Page" in pdf_dos_streams
    assert b"6 0 obj\n<< /Length " in pdf_dos_streams
    assert b"7 0 obj\n<< /Type /Page" in pdf_dos_streams
    assert b"8 0 obj\n<< /Length " in pdf_dos_streams

    items_largos = tuple(
        ItemPdfRecibo(
            tipo_item="GASTO_COMUN",
            descripcion=f"Concepto operativo #{idx} con detalle extendido de mantenimiento general del edificio",
            monto_usd="1.00",
        )
        for idx in range(1, 70)
    )
    datos_multi = DatosReciboPdf(
        recibo_id=99,
        condominio_id=1,
        unidad_id=3,
        identificador_unidad="C-303",
        alicuota_aplicada="4.0000",
        periodo="2026-11",
        estado_recibo="PENDIENTE",
        bloqueado=False,
        monto_usd="69.00",
        monto_pagado_usd="0.00",
        saldo_pendiente_usd="69.00",
        credito_descontado_usd="0.00",
        items=items_largos,
    )
    pdf_multi = generar_pdf_recibo(datos_multi)
    num_paginas = _verificar_estructura_pdf(pdf_multi)
    assert num_paginas >= 2
    streams = _extraer_streams_texto(pdf_multi)
    assert len(streams) == num_paginas
    assert "Concepto operativo #69" in "\n".join(streams)


def test_pdf_validaciones_y_coordenadas_stream() -> None:
    stream_dos = zlib.decompress(_renderizar_stream_pagina([PdfLinea("L1"), PdfLinea("L2", negrita=True, tamano=11)]))
    assert b"BT /F1 10 Tf 1 0 0 1 48 748 Tm (L1) Tj ET\n" in stream_dos
    assert b"BT /F2 11 Tf 1 0 0 1 48 733 Tm (L2) Tj ET\n" in stream_dos
    assert _escapar_cadena_pdf("A\x1f \x21B") == b"A  !B"

    rec_base = {
        "recibo_id": 1,
        "condominio_id": 1,
        "unidad_id": 1,
        "identificador_unidad": "A-01",
        "alicuota_aplicada": "10.0000",
        "periodo": "2026-11",
        "estado_recibo": "PENDIENTE",
        "bloqueado": False,
        "monto_usd": "10.00",
        "monto_pagado_usd": "0.00",
        "saldo_pendiente_usd": "10.00",
        "credito_descontado_usd": "0.00",
    }
    for campo, val, msg in (
        ("recibo_id", 0, "positivos"),
        ("recibo_id", -1, "positivos"),
        ("unidad_id", 0, "positivos"),
        ("unidad_id", -1, "positivos"),
        ("identificador_unidad", "  ", "identificador de unidad y periodo"),
        ("periodo", "  ", "identificador de unidad y periodo"),
    ):
        with pytest.raises(ValueError, match=msg):
            generar_pdf_recibo(DatosReciboPdf(**{**rec_base, campo: val}))  # type: ignore[arg-type]

    solv_base = {
        "certificado_id": 1,
        "condominio_id": 1,
        "folio": "SOLV-1",
        "jti": "jti-1",
        "unidad_id": 1,
        "identificador_unidad": "A-01",
        "fecha_emision_iso": "2026-11-01",
        "fecha_vencimiento_iso": "2026-11-30",
        "deuda_verificada_usd": "0.00",
        "firma_hmac": "f" * 64,
        "qr_token": "qr",
    }
    for campo, val, msg in (
        ("certificado_id", 0, "positivos"),
        ("certificado_id", -1, "positivos"),
        ("unidad_id", 0, "positivos"),
        ("unidad_id", -1, "positivos"),
        ("folio", "  ", "folio e identificador"),
        ("identificador_unidad", "  ", "folio e identificador"),
    ):
        with pytest.raises(ValueError, match=msg):
            generar_pdf_solvencia(DatosSolvenciaPdf(**{**solv_base, campo: val}))  # type: ignore[arg-type]
