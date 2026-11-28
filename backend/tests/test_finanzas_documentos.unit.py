# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Pruebas unitarias rápidas y aisladas de src/finanzas_documentos.py para Mutmut 11X."""

from __future__ import annotations

import re
import zlib
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from redis.exceptions import RedisError

import src.finanzas_documentos as doc_mod
from src.database import DEFAULT_CONDOMINIO_ID
from src.facturacion_lph import ComplementosUnidad
from src.finanzas import construir_qr_token_solvencia, generar_firma_solvencia
from src.models import CertificadoSolvencia
from src.schemas import ComplementoFinancieroResumen, ReciboDesgloseResponse, ReciboItemResponse
from src.security import get_solvency_signing_key


class _FakeScalarResult:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def first(self) -> Any:
        return self._items[0] if self._items else None

    def all(self) -> list[Any]:
        return list(self._items)


class _FakeExecuteResult:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def scalars(self) -> _FakeScalarResult:
        return _FakeScalarResult(self._items)


def _make_db(resultados: list[list[Any]]) -> Any:
    cola = list(resultados)
    db = SimpleNamespace()
    db.stmts = []

    async def _execute(stmt: Any) -> _FakeExecuteResult:
        compiled = stmt.compile()
        db.stmts.append((str(compiled), dict(compiled.params)))
        return _FakeExecuteResult(cola.pop(0) if cola else [])

    db.execute = AsyncMock(side_effect=_execute)
    db.added = []
    db.add = lambda obj: db.added.append(obj)
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    return db


def _usuario(
    *,
    uid: int = 10,
    rol: str = "PROPIETARIO",
    es_activo: bool = True,
    condominio_id: int | None = 1,
    correo: str = "prop@condo.test",
) -> Any:
    return SimpleNamespace(
        id=uid,
        rol=rol,
        es_activo=es_activo,
        condominio_id=condominio_id,
        correo=correo,
    )


def _descomprimir_pdf(pdf_bytes: bytes) -> str:
    patron = re.compile(rb"<< /Length \d+ /Filter /FlateDecode >>\nstream\n(.*?)\nendstream", re.DOTALL)
    return "\n".join(zlib.decompress(m.group(1)).decode("cp1252") for m in patron.finditer(pdf_bytes))


def test_resolver_condominio_y_credito_y_complementos() -> None:
    assert doc_mod.resolver_condominio_id(SimpleNamespace(condominio_id=4)) == 4
    assert doc_mod.resolver_condominio_id(SimpleNamespace(condominio_id=None), defecto=9) == 9
    assert doc_mod.resolver_condominio_id(object()) == DEFAULT_CONDOMINIO_ID

    items = [
        SimpleNamespace(tipo_item="ABONO_CREDITO_PREVIO", monto_usd=Decimal("-12.345")),
        SimpleNamespace(tipo_item="ABONO_CREDITO_PREVIO", monto_usd=Decimal("0.00")),
        SimpleNamespace(tipo_item="ABONO_CREDITO_PREVIO", monto_usd=Decimal("5.00")),
        SimpleNamespace(tipo_item="GASTO_COMUN", monto_usd=Decimal("-4.00")),
    ]
    assert doc_mod.calcular_credito_descontado(items) == Decimal("12.35")

    est = ComplementoFinancieroResumen(
        id=1,
        codigo="E-01",
        ubicacion="Sotano 1",
        tipo="TECHADO",
        alicuota_adicional=Decimal("0.5000"),
        tarifa_fija_usd=Decimal("10.00"),
    )
    mal = ComplementoFinancieroResumen(
        id=2,
        codigo="M-02",
        ubicacion="PB",
        tipo=None,
        alicuota_adicional=Decimal("0.2500"),
        tarifa_fija_usd=None,
    )
    res_comp = doc_mod.convertir_complementos_pdf([est], [mal])
    assert len(res_comp) == 2
    assert res_comp[0].categoria == "Estacionamiento"
    assert res_comp[0].codigo == "E-01"
    assert res_comp[0].ubicacion == "Sotano 1"
    assert res_comp[0].detalle_cargo == "Tarifa fija: $10.00 USD | Alic. adic.: 0.5000%"
    assert res_comp[1].categoria == "Maletero"
    assert res_comp[1].codigo == "M-02"
    assert res_comp[1].ubicacion == "PB"
    assert res_comp[1].detalle_cargo == "Alicuota adicional: 0.2500%"

    assert doc_mod._limpiar_correos([None, "  ", " a@b.com ", "a@b.com", "c@d.com"]) == ["a@b.com", "c@d.com"]
    assert doc_mod._fin_de_mes(date(2024, 2, 10)) == date(2024, 2, 29)
    assert doc_mod._fin_de_mes(date(2025, 2, 10)) == date(2025, 2, 28)


@pytest.mark.asyncio
async def test_verificar_acceso_y_cargadores_autorizados() -> None:
    for rol in ("PRESIDENTE", "VICEPRESIDENTE", "TESORERO", "SECRETARIO", "VOCERO"):
        db_junta = _make_db([])
        await doc_mod.verificar_acceso_unidad(db_junta, _usuario(rol=rol), 99)
        db_junta.execute.assert_not_awaited()

    db_prop_ok = _make_db([[SimpleNamespace(id=1)]])
    await doc_mod.verificar_acceso_unidad(db_prop_ok, _usuario(uid=11, rol="PROPIETARIO", condominio_id=3), 5)
    db_prop_ok.execute.assert_awaited_once()
    sql_acc, params_acc = db_prop_ok.stmts[0]
    assert "contratos_ocupacion.usuario_id =" in sql_acc
    assert "contratos_ocupacion.unidad_id =" in sql_acc
    assert "contratos_ocupacion.condominio_id =" in sql_acc
    assert "contratos_ocupacion.es_activo IS true" in sql_acc
    assert "contratos_ocupacion.fecha_fin IS NULL" in sql_acc
    assert set(params_acc.values()) == {11, 5, 3}

    db_prop_deny = _make_db([[]])
    with pytest.raises(HTTPException) as exc_403:
        await doc_mod.verificar_acceso_unidad(db_prop_deny, _usuario(rol="INQUILINO"), 5)
    assert exc_403.value.status_code == 403
    assert exc_403.value.detail == "No tiene autorización para consultar o emitir documentos de esta unidad."

    with pytest.raises(HTTPException) as exc_fant:
        await doc_mod.cargar_recibo_autorizado(_make_db([]), 1, _usuario(es_activo=False))
    assert exc_fant.value.status_code == 403

    db_rec_404 = _make_db([[]])
    with pytest.raises(HTTPException) as exc_rec_404:
        await doc_mod.cargar_recibo_autorizado(db_rec_404, 15, _usuario(rol="TESORERO", condominio_id=4))
    assert exc_rec_404.value.status_code == 404
    assert exc_rec_404.value.detail == "Recibo no encontrado."
    assert "recibos.id =" in db_rec_404.stmts[0][0]
    assert "recibos.condominio_id =" in db_rec_404.stmts[0][0]
    assert set(db_rec_404.stmts[0][1].values()) == {15, 4}

    recibo_obj = SimpleNamespace(id=12, unidad_id=7, condominio_id=3)
    db_rec_prop = _make_db([[recibo_obj], []])
    with pytest.raises(HTTPException) as exc_rec_403:
        await doc_mod.cargar_recibo_autorizado(db_rec_prop, 12, _usuario(rol="PROPIETARIO", condominio_id=3))
    assert exc_rec_403.value.status_code == 403

    rec, condo = await doc_mod.cargar_recibo_autorizado(
        _make_db([[recibo_obj]]), 12, _usuario(rol="PRESIDENTE", condominio_id=3)
    )
    assert rec is recibo_obj
    assert condo == 3

    with pytest.raises(HTTPException) as exc_cert_fant:
        await doc_mod.cargar_certificado_autorizado(_make_db([]), 8, _usuario(es_activo=False))
    assert exc_cert_fant.value.status_code == 403

    db_cert_404 = _make_db([[]])
    with pytest.raises(HTTPException) as exc_cert_404:
        await doc_mod.cargar_certificado_autorizado(db_cert_404, 8, _usuario(rol="TESORERO", condominio_id=6))
    assert exc_cert_404.value.status_code == 404
    assert exc_cert_404.value.detail == "Certificado de solvencia no encontrado."
    assert "certificados_solvencia.id =" in db_cert_404.stmts[0][0]
    assert "certificados_solvencia.condominio_id =" in db_cert_404.stmts[0][0]
    assert set(db_cert_404.stmts[0][1].values()) == {8, 6}

    cert_obj = SimpleNamespace(id=8, unidad_id=7, condominio_id=2)
    db_cert_prop = _make_db([[cert_obj], [SimpleNamespace(id=1)]])
    cert, condo_c = await doc_mod.cargar_certificado_autorizado(
        db_cert_prop, 8, _usuario(rol="PROPIETARIO", condominio_id=2)
    )
    assert cert is cert_obj
    assert condo_c == 2
    assert len(db_cert_prop.stmts) == 2

    with pytest.raises(HTTPException) as exc_cert_403:
        await doc_mod.cargar_certificado_autorizado(
            _make_db([[cert_obj], []]), 8, _usuario(rol="PROPIETARIO", condominio_id=2)
        )
    assert exc_cert_403.value.status_code == 403


@pytest.mark.asyncio
async def test_cargar_info_unidad_complementos_y_destinatarios(monkeypatch: pytest.MonkeyPatch) -> None:
    db_u44 = _make_db([[]])
    assert await doc_mod.cargar_info_unidad(db_u44, 44) == ("UNIDAD-44", Decimal("0.0000"))
    assert "unidades.id =" in db_u44.stmts[0][0]
    assert "unidades.condominio_id =" in db_u44.stmts[0][0]
    assert set(db_u44.stmts[0][1].values()) == {44, DEFAULT_CONDOMINIO_ID}

    assert await doc_mod.cargar_info_unidad(
        _make_db([[SimpleNamespace(identificador="B-02", alicuota=None)]]), 2, condominio_id=5
    ) == ("B-02", Decimal("0.0000"))
    assert await doc_mod.cargar_info_unidad(
        _make_db([[SimpleNamespace(identificador="A-01", alicuota=Decimal("12.5000"))]]), 1
    ) == ("A-01", Decimal("12.5000"))

    puesto = SimpleNamespace(
        id=1,
        codigo="E-1",
        ubicacion="S1",
        tipo="TECHADO",
        alicuota_adicional=Decimal("0.5000"),
        tarifa_fija_usd=Decimal("5.00"),
    )
    mal = SimpleNamespace(
        id=2,
        codigo="M-1",
        ubicacion="PB",
        alicuota_adicional=Decimal("0.1000"),
        tarifa_fija_usd=None,
    )
    fake_loader = AsyncMock(return_value={5: ComplementosUnidad(puestos=(puesto,), maleteros=(mal,))})
    monkeypatch.setattr(doc_mod, "cargar_complementos_unidades", fake_loader)

    db_comp = _make_db([])
    ests, mals = await doc_mod.cargar_complementos_resumen_unidad(db_comp, 5, SimpleNamespace(condominio_id=3), 1)
    fake_loader.assert_awaited_once_with(db_comp, [5], condominio_id=3)
    assert [e.codigo for e in ests] == ["E-1"]
    assert [m.codigo for m in mals] == ["M-1"]

    ests_empty, mals_empty = await doc_mod.cargar_complementos_resumen_unidad(_make_db([]), 999, object(), 7)
    assert ests_empty == [] and mals_empty == []
    assert fake_loader.await_args.kwargs["condominio_id"] == 7

    db_dest = _make_db([[1, 2], [" u1@condo.test ", "u2@condo.test", "u1@condo.test"]])
    assert await doc_mod.resolver_destinatarios_unidad(db_dest, 5, 3, fallback_correo="ignorado@condo.test") == [
        "u1@condo.test",
        "u2@condo.test",
    ]
    sql_c, params_c = db_dest.stmts[0]
    assert "contratos_ocupacion.unidad_id =" in sql_c
    assert "contratos_ocupacion.condominio_id =" in sql_c
    assert "contratos_ocupacion.es_activo IS true" in sql_c
    assert "contratos_ocupacion.fecha_fin IS NULL" in sql_c
    assert set(params_c.values()) == {5, 3}
    sql_u, params_u = db_dest.stmts[1]
    assert "usuarios.id IN" in sql_u
    assert "usuarios.condominio_id =" in sql_u
    assert "usuarios.es_activo IS true" in sql_u
    assert 3 in params_u.values()

    assert await doc_mod.resolver_destinatarios_unidad(_make_db([[]]), 5, 1, fallback_correo=" fb@condo.test ") == [
        "fb@condo.test"
    ]
    assert await doc_mod.resolver_destinatarios_unidad(_make_db([[1], []]), 5, 1, fallback_correo="fb@condo.test") == [
        "fb@condo.test"
    ]
    assert await doc_mod.resolver_destinatarios_unidad(_make_db([[]]), 5, 1, fallback_correo="  ") == []
    assert await doc_mod.resolver_destinatarios_unidad(_make_db([[]]), 5, 1) == []


@pytest.mark.asyncio
async def test_encolar_pdf_seguro_y_desglose_y_pdfs(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    encolar_mock = AsyncMock()
    monkeypatch.setattr(doc_mod, "encolar_notificacion_correo", encolar_mock)

    await doc_mod.encolar_pdf_seguro(
        object(),
        doc_mod.SolicitudCorreoPdf(destinatarios=[], asunto="A", cuerpo="B", filename="x.pdf", pdf_bytes=b"%PDF"),
    )
    encolar_mock.assert_not_awaited()

    await doc_mod.encolar_pdf_seguro(
        "redis",
        doc_mod.SolicitudCorreoPdf(
            destinatarios=["a@b.com"],
            asunto="Asunto",
            cuerpo="Cuerpo",
            filename="recibo.pdf",
            pdf_bytes=b"%PDF-1.4",
        ),
    )
    encolar_mock.assert_awaited_once()
    assert encolar_mock.await_args.args == (["a@b.com"], "Asunto", "Cuerpo")
    assert encolar_mock.await_args.kwargs["redis_client"] == "redis"
    adj = encolar_mock.await_args.kwargs["adjuntos"][0]
    assert adj["filename"] == "recibo.pdf"
    assert adj["maintype"] == "application"
    assert adj["subtype"] == "pdf"

    for exc_tipo in (RedisError("caida"), OSError("io"), ValueError("val")):
        monkeypatch.setattr(doc_mod, "encolar_notificacion_correo", AsyncMock(side_effect=exc_tipo))
        with caplog.at_level("WARNING", logger="src.finanzas_documentos"):
            await doc_mod.encolar_pdf_seguro(
                "redis",
                doc_mod.SolicitudCorreoPdf(
                    destinatarios=["a@b.com"],
                    asunto="A",
                    cuerpo="B",
                    filename="recibo.pdf",
                    pdf_bytes=b"%PDF-1.4",
                ),
            )
    assert "No se pudo encolar PDF recibo.pdf para correo SMTP: caida" in caplog.text
    assert "No se pudo encolar PDF recibo.pdf para correo SMTP: io" in caplog.text
    assert "No se pudo encolar PDF recibo.pdf para correo SMTP: val" in caplog.text

    puesto = SimpleNamespace(
        id=1,
        codigo="E-10",
        ubicacion="Sotano",
        tipo="TECHADO",
        alicuota_adicional=Decimal("0.5000"),
        tarifa_fija_usd=Decimal("5.00"),
    )
    maletero = SimpleNamespace(
        id=2,
        codigo="M-20",
        ubicacion="PB",
        alicuota_adicional=Decimal("0.2000"),
        tarifa_fija_usd=None,
    )
    monkeypatch.setattr(
        doc_mod,
        "cargar_complementos_unidades",
        AsyncMock(return_value={3: ComplementosUnidad(puestos=(puesto,), maleteros=(maletero,))}),
    )
    recibo = SimpleNamespace(
        id=15,
        unidad_id=3,
        condominio_id=2,
        periodo="2026-11",
        monto_usd=Decimal("100.00"),
        monto_pagado_usd=Decimal("25.00"),
        estado="PAGADO_PARCIAL",
        bloqueado=False,
    )
    item = SimpleNamespace(
        id=1,
        recibo_id=15,
        tipo_item="ABONO_CREDITO_PREVIO",
        descripcion="Saldo favor",
        monto_usd=Decimal("-10.00"),
    )
    db_desg = _make_db([[SimpleNamespace(identificador="A-101", alicuota=Decimal("10.0000"))], [item]])
    desglose = await doc_mod.construir_desglose_recibo(db_desg, recibo, 2)
    assert isinstance(desglose, ReciboDesgloseResponse)
    assert desglose.recibo_id == 15
    assert desglose.unidad_id == 3
    assert desglose.identificador_unidad == "A-101"
    assert desglose.alicuota_aplicada == Decimal("10.0000")
    assert desglose.periodo == "2026-11"
    assert desglose.monto_usd == Decimal("100.00")
    assert desglose.monto_pagado_usd == Decimal("25.00")
    assert desglose.saldo_pendiente_usd == Decimal("75.00")
    assert desglose.credito_descontado_usd == Decimal("10.00")
    assert desglose.estado == "PAGADO_PARCIAL"
    assert desglose.bloqueado is False
    assert len(desglose.items) == 1 and isinstance(desglose.items[0], ReciboItemResponse)
    assert [e.codigo for e in desglose.estacionamientos] == ["E-10"]
    assert [m.codigo for m in desglose.maleteros] == ["M-20"]
    sql_items, params_items = db_desg.stmts[1]
    assert "recibos_items.recibo_id =" in sql_items
    assert "recibos_items.condominio_id =" in sql_items
    assert "ORDER BY recibos_items.id ASC" in sql_items
    assert set(params_items.values()) == {15, 2}

    pdf_pre, name_pre = doc_mod.generar_pdf_recibo_desde_desglose(desglose, 2)
    assert name_pre == "recibo_15_PRELIMINAR.pdf"
    txt_pre = _descomprimir_pdf(pdf_pre)
    for esperado in (
        "RECIBO DE CONDOMINIO - PRELIMINAR",
        "Recibo ID: 15 | Condominio ID: 2",
        "Unidad: A-101 \\(ID 3\\) | Alicuota: 10.0000%",
        "Periodo: 2026-11 | Estado de Pago: PAGADO_PARCIAL",
        "[ABONO_CREDITO_PREVIO] Saldo favor: $-10.00 USD",
        "Monto Facturado: $100.00 USD",
        "Credito Descontado: $10.00 USD",
        "Monto Pagado: $25.00 USD",
        "Saldo Pendiente: $75.00 USD",
        "Estacionamiento E-10",
        "Maletero M-20",
    ):
        assert esperado in txt_pre

    desglose_ofi = desglose.model_copy(update={"bloqueado": True})
    pdf_ofi, name_ofi = doc_mod.generar_pdf_recibo_desde_desglose(desglose_ofi, 2)
    assert name_ofi == "recibo_15_OFICIAL.pdf"
    assert "RECIBO DE CONDOMINIO - OFICIAL" in _descomprimir_pdf(pdf_ofi)

    venc = date(2026, 11, 30)
    cert_min = SimpleNamespace(
        id=None,
        unidad_id=3,
        condominio_id=2,
        folio="SOLV/2026:11",
        jti=None,
        fecha_emision=None,
        fecha_vencimiento=venc,
        deuda_verificada_usd=Decimal("0.00"),
        firma_hmac="a" * 64,
    )
    pdf_cert, name_cert, ident_cert = await doc_mod.generar_pdf_solvencia_desde_modelo(
        _make_db([[SimpleNamespace(identificador="A-101", alicuota=Decimal("10.0000"))]]),
        cert_min,
        2,
    )
    assert name_cert == "solvencia_SOLV_2026_11.pdf"
    assert ident_cert == "A-101"
    txt_cert = _descomprimir_pdf(pdf_cert)
    plano_cert = "".join(re.findall(r"Tm \((.*?)\) Tj", txt_cert))
    qr_esperado_min = construir_qr_token_solvencia("SOLV/2026:11", "A-101", "2026-11-30", "a" * 64, jti="")
    assert "Folio: SOLV/2026:11 | Certificado ID: 1" in txt_cert
    assert "Condominio ID: 2" in txt_cert
    assert "Deuda Verificada: $0.00 USD" in txt_cert
    assert "Fecha de Emision: 2026-11-30 | Vigente hasta: 2026-11-30" in txt_cert
    assert f"Token QR: {qr_esperado_min}" in plano_cert

    cert_full = SimpleNamespace(
        id=42,
        unidad_id=3,
        condominio_id=2,
        folio="SOLV-2026-42",
        jti="jti-42",
        fecha_emision=datetime(2026, 11, 15, 10, 0, tzinfo=UTC),
        fecha_vencimiento=venc,
        deuda_verificada_usd=Decimal("0.00"),
        firma_hmac="b" * 64,
    )
    pdf_full, name_full, _ = await doc_mod.generar_pdf_solvencia_desde_modelo(
        _make_db([[SimpleNamespace(identificador="A-101", alicuota=Decimal("10.0000"))]]),
        cert_full,
        2,
    )
    assert name_full == "solvencia_SOLV-2026-42.pdf"
    txt_full = _descomprimir_pdf(pdf_full)
    plano_full = "".join(re.findall(r"Tm \((.*?)\) Tj", txt_full))
    qr_esperado_full = construir_qr_token_solvencia("SOLV-2026-42", "A-101", "2026-11-30", "b" * 64, jti="jti-42")
    assert "Folio: SOLV-2026-42 | Certificado ID: 42" in txt_full
    assert "JTI: jti-42" in txt_full
    assert "Fecha de Emision: 2026-11-15 | Vigente hasta: 2026-11-30" in txt_full
    assert f"Token QR: {qr_esperado_full}" in plano_full
    assert "Estacionamiento E-10" in txt_full


@pytest.mark.asyncio
async def test_despachos_reenvios_emision_y_verificacion_publica(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doc_mod, "cargar_complementos_unidades", AsyncMock(return_value={}))
    enviados: list[tuple[Any, doc_mod.SolicitudCorreoPdf]] = []

    async def _cap_encolar(redis_c: Any, sol: doc_mod.SolicitudCorreoPdf) -> None:
        enviados.append((redis_c, sol))

    monkeypatch.setattr(doc_mod, "encolar_pdf_seguro", _cap_encolar)

    # despachar_pdfs_cierre_mensual: rec1 sin destinatarios (skip), rec2 con destinatario
    rec1 = SimpleNamespace(
        id=1,
        unidad_id=1,
        condominio_id=1,
        periodo="2026-11",
        monto_usd=Decimal("10"),
        monto_pagado_usd=Decimal("0"),
        estado="PENDIENTE",
        bloqueado=True,
    )
    rec2 = SimpleNamespace(
        id=2,
        unidad_id=2,
        condominio_id=1,
        periodo="2026-11",
        monto_usd=Decimal("50"),
        monto_pagado_usd=Decimal("0"),
        estado="PENDIENTE",
        bloqueado=False,
    )
    db_cierre = _make_db(
        [
            [rec1, rec2],
            [],  # contratos rec1 -> sin destinatarios
            [20],  # contratos rec2
            ["vecino2@condo.test"],
            [SimpleNamespace(identificador="U-2", alicuota=Decimal("5.0000"))],
            [],  # items rec2
        ]
    )
    await doc_mod.despachar_pdfs_cierre_mensual(db_cierre, "redis-cierre", 1, "2026-11")
    sql_cierre, params_cierre = db_cierre.stmts[0]
    assert "recibos.condominio_id =" in sql_cierre
    assert "recibos.periodo =" in sql_cierre
    assert "ORDER BY recibos.id ASC" in sql_cierre
    assert set(params_cierre.values()) == {1, "2026-11"}
    assert len(enviados) == 1
    assert enviados[0][0] == "redis-cierre"
    sol_cierre = enviados[0][1]
    assert sol_cierre.destinatarios == ["vecino2@condo.test"]
    assert sol_cierre.asunto == "Recibo Oficial 2026-11 - Unidad U-2"
    assert sol_cierre.cuerpo == "Adjunto su recibo oficial correspondiente al periodo 2026-11 para la unidad U-2."
    assert sol_cierre.filename == "recibo_2_PRELIMINAR.pdf"
    assert sol_cierre.pdf_bytes.startswith(b"%PDF-1.4")

    # obtener_pdf_recibo_autorizado & reenviar_recibo_pdf_unidad (PRELIMINAR y OFICIAL)
    user_tes = _usuario(uid=99, rol="TESORERO", correo="tes@condo.test")
    db_pdf_rec = _make_db([[rec1], [SimpleNamespace(identificador="U-1", alicuota=Decimal("5.0000"))], []])
    b_rec, f_rec = await doc_mod.obtener_pdf_recibo_autorizado(db_pdf_rec, 1, user_tes)
    assert f_rec == "recibo_1_OFICIAL.pdf" and b_rec.startswith(b"%PDF-1.4")

    resp_pre = await doc_mod.reenviar_recibo_pdf_unidad(
        _make_db([[rec2], [SimpleNamespace(identificador="U-2", alicuota=Decimal("5.0000"))], [], []]),
        "redis-pre",
        2,
        user_tes,
    )
    assert resp_pre.estado == "ENCOLADO"
    assert resp_pre.mensaje == "Recibo PDF recibo_2_PRELIMINAR.pdf encolado para envío por correo SMTP."
    assert enviados[-1][0] == "redis-pre"
    assert enviados[-1][1].destinatarios == ["tes@condo.test"]
    assert enviados[-1][1].asunto == "Recibo PRELIMINAR 2026-11 - Unidad U-2"
    assert enviados[-1][1].cuerpo == "Adjunto su recibo preliminar del periodo 2026-11 para la unidad U-2."

    resp_ofi = await doc_mod.reenviar_recibo_pdf_unidad(
        _make_db([[rec1], [SimpleNamespace(identificador="U-1", alicuota=Decimal("5.0000"))], [], []]),
        "redis-ofi",
        1,
        user_tes,
    )
    assert resp_ofi.mensaje == "Recibo PDF recibo_1_OFICIAL.pdf encolado para envío por correo SMTP."
    assert enviados[-1][1].asunto == "Recibo OFICIAL 2026-11 - Unidad U-1"
    assert enviados[-1][1].cuerpo == "Adjunto su recibo oficial del periodo 2026-11 para la unidad U-1."

    # obtener_pdf_solvencia_autorizado & reenviar_solvencia_pdf_unidad
    venc = date.today() + timedelta(days=5)
    folio = "SOLV-202611-0002-ABCD"
    jti = "11111111-2222-4333-8444-555555555555"
    firma = generar_firma_solvencia(folio, "U-2", venc.isoformat(), get_solvency_signing_key(), jti=jti)
    cert = SimpleNamespace(
        id=7,
        unidad_id=2,
        condominio_id=1,
        folio=folio,
        jti=jti,
        fecha_emision=datetime.now(UTC),
        fecha_vencimiento=venc,
        deuda_verificada_usd=Decimal("0.00"),
        firma_hmac=firma,
    )
    b_solv, f_solv = await doc_mod.obtener_pdf_solvencia_autorizado(
        _make_db([[cert], [SimpleNamespace(identificador="U-2", alicuota=Decimal("5.0000"))]]),
        7,
        user_tes,
    )
    assert f_solv == f"solvencia_{folio}.pdf" and b_solv.startswith(b"%PDF-1.4")

    resp_solv = await doc_mod.reenviar_solvencia_pdf_unidad(
        _make_db([[cert], [SimpleNamespace(identificador="U-2", alicuota=Decimal("5.0000"))], []]),
        "redis-solv",
        7,
        user_tes,
    )
    assert resp_solv.estado == "ENCOLADO"
    assert (
        resp_solv.mensaje == f"Certificado de solvencia PDF solvencia_{folio}.pdf encolado para envío por correo SMTP."
    )
    assert enviados[-1][0] == "redis-solv"
    assert enviados[-1][1].destinatarios == ["tes@condo.test"]
    assert enviados[-1][1].asunto == f"Certificado de Solvencia {folio} - Unidad U-2"
    assert enviados[-1][1].cuerpo == f"Adjunto su certificado de solvencia {folio} para la unidad U-2."
    assert enviados[-1][1].filename == f"solvencia_{folio}.pdf"

    # obtener_deuda_viva_unidad
    db_deuda_none = _make_db([[None]])
    assert await doc_mod.obtener_deuda_viva_unidad(db_deuda_none, 2, condominio_id=3) == Decimal("0.00")
    sql_deuda, params_deuda = db_deuda_none.stmts[0]
    assert "coalesce(sum(recibos.monto_usd - recibos.monto_pagado_usd)" in sql_deuda.lower()
    assert "recibos.unidad_id =" in sql_deuda
    assert "recibos.condominio_id =" in sql_deuda
    assert "recibos.estado !=" in sql_deuda
    assert set(params_deuda.values()) == {2, 3, "PAGADO", Decimal("0.00")}
    assert await doc_mod.obtener_deuda_viva_unidad(_make_db([[Decimal("-3.00")]]), 2) == Decimal("0.00")
    assert await doc_mod.obtener_deuda_viva_unidad(_make_db([[Decimal("45.125")]]), 2) == Decimal("45.13")

    # emitir_solvencia_para_unidad: 403 fantasma, 404, 403 unidad, 409, 201
    with pytest.raises(HTTPException) as exc_emit_fant:
        await doc_mod.emitir_solvencia_para_unidad(_make_db([]), "redis", 2, _usuario(es_activo=False))
    assert exc_emit_fant.value.status_code == 403

    db_u404 = _make_db([[]])
    with pytest.raises(HTTPException) as exc_u404:
        await doc_mod.emitir_solvencia_para_unidad(db_u404, "redis", 99, user_tes)
    assert exc_u404.value.status_code == 404
    assert exc_u404.value.detail == "Unidad no encontrada."
    assert "unidades.id =" in db_u404.stmts[0][0]
    assert "unidades.condominio_id =" in db_u404.stmts[0][0]

    uni_obj = SimpleNamespace(id=2, identificador="U-2", condominio_id=3)
    with pytest.raises(HTTPException) as exc_u403:
        await doc_mod.emitir_solvencia_para_unidad(_make_db([[uni_obj], []]), "redis", 2, _usuario(rol="PROPIETARIO"))
    assert exc_u403.value.status_code == 403

    with pytest.raises(HTTPException) as exc_409:
        await doc_mod.emitir_solvencia_para_unidad(_make_db([[uni_obj], [Decimal("15.00")]]), "redis", 2, user_tes)
    assert exc_409.value.status_code == 409
    assert (
        exc_409.value.detail
        == "La unidad presenta deuda pendiente de 15.00 USD y no puede emitir Certificado de Solvencia."
    )

    user_c3 = _usuario(uid=99, rol="TESORERO", condominio_id=3, correo="tes3@condo.test")
    db_emit = _make_db(
        [
            [uni_obj],
            [Decimal("0.00")],  # deuda viva
            [uni_obj],  # cargar_info_unidad dentro de despachar_solvencia_emitida
            [],  # contratos -> fallback tes3@condo.test
        ]
    )
    emitido = await doc_mod.emitir_solvencia_para_unidad(db_emit, "redis-emit", 2, user_c3)
    assert len(db_emit.added) == 1
    cert_creado = db_emit.added[0]
    assert isinstance(cert_creado, CertificadoSolvencia)
    assert cert_creado.condominio_id == 3
    assert cert_creado.unidad_id == 2
    assert cert_creado.emitido_por_id == 99
    assert cert_creado.deuda_verificada_usd == Decimal("0.00")
    assert cert_creado.fecha_vencimiento == doc_mod._fin_de_mes(date.today())
    assert cert_creado.folio.startswith(f"SOLV-{date.today().strftime('%Y%m')}-0002-")
    assert len(cert_creado.jti) == 36
    assert len(cert_creado.firma_hmac) == 64
    db_emit.commit.assert_awaited_once()
    db_emit.refresh.assert_awaited_once_with(cert_creado)

    assert emitido.id == 1
    assert emitido.jti == cert_creado.jti
    assert emitido.folio == cert_creado.folio
    assert emitido.unidad_id == 2
    assert emitido.identificador_unidad == "U-2"
    assert emitido.emitido_por_id == 99
    assert emitido.fecha_emision == cert_creado.fecha_emision
    assert emitido.fecha_vencimiento == cert_creado.fecha_vencimiento
    assert emitido.deuda_verificada_usd == Decimal("0.00")
    assert emitido.firma_hmac == cert_creado.firma_hmac
    assert emitido.qr_token == construir_qr_token_solvencia(
        cert_creado.folio, "U-2", cert_creado.fecha_vencimiento.isoformat(), cert_creado.firma_hmac, jti=cert_creado.jti
    )
    assert enviados[-1][0] == "redis-emit"
    assert enviados[-1][1].destinatarios == ["tes3@condo.test"]
    assert enviados[-1][1].filename == f"solvencia_{cert_creado.folio}.pdf"
    assert enviados[-1][1].asunto == f"Certificado de Solvencia {cert_creado.folio} - Unidad U-2"

    # verificar_solvencia_publica: 404, 400 (sig inválida y compare_digest mismatch), 200 vigente=True/False
    bind_mock = AsyncMock()
    monkeypatch.setattr(doc_mod, "bind_rls_tenant", bind_mock)
    db_pub_404 = _make_db([[]])
    with pytest.raises(HTTPException) as exc_pub_404:
        await doc_mod.verificar_solvencia_publica(db_pub_404, " X ", "sig", None)
    assert exc_pub_404.value.status_code == 404
    assert exc_pub_404.value.detail == "Certificado de solvencia no encontrado."
    bind_mock.assert_awaited_once_with(db_pub_404, DEFAULT_CONDOMINIO_ID)
    assert "certificados_solvencia.folio =" in db_pub_404.stmts[0][0]
    assert db_pub_404.stmts[0][1] == {"folio_1": "X"}

    with pytest.raises(HTTPException) as exc_pub_400:
        await doc_mod.verificar_solvencia_publica(
            _make_db([[cert], [SimpleNamespace(identificador="U-2", alicuota=Decimal("5.0000"))]]),
            folio,
            "0" * 64,
            1,
        )
    assert exc_pub_400.value.status_code == 400
    assert exc_pub_400.value.detail == "Firma criptográfica de solvencia inválida o adulterada."

    # Caso borde: verificar_firma_solvencia True pero compare_digest falla por whitespace/mismatch
    with monkeypatch.context() as mp:
        mp.setattr(doc_mod, "verificar_firma_solvencia", lambda *a, **k: True)
        with pytest.raises(HTTPException) as exc_cmp_400:
            await doc_mod.verificar_solvencia_publica(
                _make_db([[cert], [SimpleNamespace(identificador="U-2", alicuota=Decimal("5.0000"))]]),
                folio,
                "distinta",
                5,
            )
        assert exc_cmp_400.value.status_code == 400
        assert bind_mock.await_args.args[1] == 5

    # Boundary fecha_vencimiento == date.today() -> vigente True
    cert_hoy = SimpleNamespace(
        id=8,
        unidad_id=2,
        condominio_id=4,
        folio="SOLV-HOY",
        jti=jti,
        fecha_emision=datetime.now(UTC),
        fecha_vencimiento=date.today(),
        deuda_verificada_usd=Decimal("0.00"),
        firma_hmac=generar_firma_solvencia(
            "SOLV-HOY", "U-2", date.today().isoformat(), get_solvency_signing_key(), jti=jti
        ),
    )
    res_hoy = await doc_mod.verificar_solvencia_publica(
        _make_db([[cert_hoy], [SimpleNamespace(identificador="U-2", alicuota=Decimal("5.0000"))], [Decimal("0.00")]]),
        " SOLV-HOY ",
        f" {cert_hoy.firma_hmac} ",
        4,
    )
    assert res_hoy.valido is True
    assert res_hoy.jti == jti
    assert res_hoy.folio == "SOLV-HOY"
    assert res_hoy.unidad_id == 2
    assert res_hoy.identificador_unidad == "U-2"
    assert res_hoy.fecha_vencimiento == date.today()
    assert res_hoy.vigente is True
    assert res_hoy.deuda_verificada_usd == Decimal("0.00")
    assert res_hoy.firma_hmac == cert_hoy.firma_hmac

    # Vencido ayer con deuda 0 -> vigente False
    ayer = date.today() - timedelta(days=1)
    cert_ayer = SimpleNamespace(
        id=9,
        unidad_id=2,
        condominio_id=4,
        folio="SOLV-AYER",
        jti=jti,
        fecha_emision=datetime.now(UTC),
        fecha_vencimiento=ayer,
        deuda_verificada_usd=Decimal("0.00"),
        firma_hmac=generar_firma_solvencia("SOLV-AYER", "U-2", ayer.isoformat(), get_solvency_signing_key(), jti=jti),
    )
    res_ayer = await doc_mod.verificar_solvencia_publica(
        _make_db([[cert_ayer], [SimpleNamespace(identificador="U-2", alicuota=Decimal("5.0000"))], [Decimal("0.00")]]),
        "SOLV-AYER",
        cert_ayer.firma_hmac,
        4,
    )
    assert res_ayer.vigente is False

    res_deuda = await doc_mod.verificar_solvencia_publica(
        _make_db([[cert], [SimpleNamespace(identificador="U-2", alicuota=Decimal("5.0000"))], [Decimal("12.00")]]),
        folio,
        firma,
        1,
    )
    assert res_deuda.vigente is False
