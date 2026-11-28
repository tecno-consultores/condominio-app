# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Pruebas unitarias de endpoints PDF, reenvío SMTP idempotente y auto-envío en finanzas."""

from __future__ import annotations

import base64
import json
import logging
import re
import zlib
from collections.abc import AsyncIterator, Generator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.finanzas import generar_firma_solvencia
from src.finanzas_documentos import (
    SolicitudCorreoPdf,
    _formatear_detalle_complemento,
    _limpiar_correos,
    calcular_credito_descontado,
    cargar_complementos_resumen_unidad,
    cargar_info_unidad,
    construir_desglose_recibo,
    convertir_complementos_pdf,
    despachar_pdfs_cierre_mensual,
    despachar_solvencia_emitida,
    encolar_pdf_seguro,
    generar_pdf_recibo_desde_desglose,
    generar_pdf_solvencia_desde_modelo,
    resolver_condominio_id,
    resolver_destinatarios_unidad,
)
from src.main import app
from src.models import (
    CertificadoSolvencia,
    ContratoOcupacion,
    Maletero,
    PuestoEstacionamiento,
    Recibo,
    ReciboItem,
    Unidad,
    Usuario,
)
from src.pdf_service import ComplementoPdfResumen
from src.redis_client import get_redis_client, reset_local_security_state
from src.schemas import ComplementoFinancieroResumen
from src.security import create_access_token, get_password_hash, get_solvency_signing_key
from tests._sqlite_helpers import SeededCondoContext, create_sqlite_fk_factory, seed_condo_base

_DUMMY_PASS_HASH = get_password_hash("dummy-pass-12345")


class _FakeRedisCompleto:
    """Stub asíncrono compatible con idempotencia KeyDB y cola queue:notifications."""

    def __init__(self, *, fail_rpush: bool = False) -> None:
        self.kv: dict[str, str] = {}
        self.lists: dict[str, list[str]] = {}
        self.fail_rpush = fail_rpush

    async def set(self, key: str, value: str, *, nx: bool = False, ex: int | None = None) -> bool:
        del ex
        if nx and key in self.kv:
            return False
        self.kv[key] = value
        return True

    async def get(self, key: str) -> str | None:
        return self.kv.get(key)

    async def delete(self, *keys: str) -> int:
        borrados = 0
        for k in keys:
            if k in self.kv:
                del self.kv[k]
                borrados += 1
        return borrados

    async def rpush(self, key: str, *values: str) -> int:
        if self.fail_rpush:
            raise RedisError("KeyDB temporalmente caída")
        bucket = self.lists.setdefault(key, [])
        bucket.extend(values)
        return len(bucket)


@pytest.fixture(autouse=True)
def _aislar_estado_pdf() -> Generator[None]:
    app.dependency_overrides.clear()
    reset_local_security_state()
    try:
        yield
    finally:
        app.dependency_overrides.clear()
        reset_local_security_state()


def _cookies_usuario(correo: str, usuario_id: int, rol: str) -> dict[str, str]:
    token = create_access_token(data={"sub": correo, "id": usuario_id, "rol": rol, "condominio_id": 1})
    return {"access_token": f"Bearer {token}"}


@asynccontextmanager
async def _entorno_finanzas_pdf(
    *,
    redis_override: Any = None,
) -> AsyncIterator[tuple[Any, SeededCondoContext, AsyncClient, int, int, int, int]]:
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        async with factory() as session:
            fantasma = Usuario(
                condominio_id=1,
                nombre="Usuario Fantasma",
                cedula="V-99999999",
                correo="fantasma@condo.test",
                telefono="0414-0000000",
                password_hash=_DUMMY_PASS_HASH,
                rol="PROPIETARIO",
                es_activo=False,
            )
            unidad_vacia = Unidad(
                condominio_id=1,
                estructura_id=ctx.estructura_id,
                identificador="V-99",
                alicuota=Decimal("0.0000"),
                cuota_fija_usd=Decimal("25.00"),
            )
            session.add_all([fantasma, unidad_vacia])
            await session.flush()

            recibo_pre = Recibo(
                condominio_id=1,
                unidad_id=ctx.unidad_a_id,
                periodo="2026-11",
                monto_usd=Decimal("100.00"),
                monto_pagado_usd=Decimal("0.00"),
                estado="PENDIENTE",
                bloqueado=False,
            )
            recibo_ofi = Recibo(
                condominio_id=1,
                unidad_id=unidad_vacia.id,
                periodo="2026-10",
                monto_usd=Decimal("25.00"),
                monto_pagado_usd=Decimal("25.00"),
                estado="PAGADO",
                bloqueado=True,
            )
            session.add_all([recibo_pre, recibo_ofi])
            await session.flush()

            session.add(
                ReciboItem(
                    condominio_id=1,
                    recibo_id=recibo_pre.id,
                    tipo_item="GASTO_COMUN",
                    descripcion="Servicio electrico",
                    monto_usd=Decimal("100.00"),
                )
            )
            session.add(
                PuestoEstacionamiento(
                    condominio_id=1,
                    unidad_id=ctx.unidad_a_id,
                    codigo="E-101",
                    ubicacion="Sotano 1",
                    tipo="TECHADO",
                    alicuota_adicional=Decimal("0.5000"),
                    tarifa_fija_usd=Decimal("10.00"),
                    activo=True,
                )
            )
            session.add(
                Maletero(
                    condominio_id=1,
                    unidad_id=ctx.unidad_a_id,
                    codigo="M-101",
                    ubicacion="Nivel PB",
                    alicuota_adicional=Decimal("0.2000"),
                    tarifa_fija_usd=None,
                    activo=True,
                )
            )

            venc = date.today() + timedelta(days=10)
            folio = "SOLV-202611-0001-AB12"
            jti = "11111111-2222-4333-8444-555555555555"
            firma = generar_firma_solvencia(folio, "1-A", venc.isoformat(), get_solvency_signing_key(), jti=jti)
            cert = CertificadoSolvencia(
                condominio_id=1,
                jti=jti,
                folio=folio,
                unidad_id=ctx.unidad_a_id,
                emitido_por_id=ctx.tesorero_id,
                fecha_emision=datetime.now(UTC),
                fecha_vencimiento=venc,
                deuda_verificada_usd=Decimal("0.00"),
                firma_hmac=firma,
            )
            session.add(cert)
            await session.commit()
            rec_pre_id = recibo_pre.id
            rec_ofi_id = recibo_ofi.id
            cert_id = cert.id
            fantasma_id = fantasma.id

        async def _override_get_db() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                yield session

        app.dependency_overrides[get_db] = _override_get_db
        app.dependency_overrides[get_redis_client] = lambda: redis_override
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
            yield factory, ctx, ac, rec_pre_id, rec_ofi_id, cert_id, fantasma_id
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_descargar_recibo_pdf_preliminar_oficial_y_rbac() -> None:
    async with _entorno_finanzas_pdf() as (_, ctx, ac, rec_pre_id, rec_ofi_id, _, fantasma_id):
        # 401 sin autenticación
        res_unauth = await ac.get(f"/api/finanzas/recibos/{rec_pre_id}/pdf")
        assert res_unauth.status_code == 401
        assert res_unauth.headers.get("cache-control") == "no-store"
        assert res_unauth.headers.get("x-content-type-options") == "nosniff"

        # 403 usuario fantasma
        cookies_fant = _cookies_usuario("fantasma@condo.test", fantasma_id, "PROPIETARIO")
        res_fant = await ac.get(f"/api/finanzas/recibos/{rec_pre_id}/pdf", cookies=cookies_fant)
        assert res_fant.status_code == 403

        # 403 inquilino de unidad B intentando ver recibo de unidad A
        cookies_inq = _cookies_usuario("inq@condo.test", ctx.inquilino_id, "INQUILINO")
        res_cross = await ac.get(f"/api/finanzas/recibos/{rec_pre_id}/pdf", cookies=cookies_inq)
        assert res_cross.status_code == 403

        # 200 propietario en su propia unidad (PRELIMINAR)
        cookies_prop = _cookies_usuario("prop@condo.test", ctx.propietario_id, "PROPIETARIO")
        res_prop = await ac.get(f"/api/finanzas/recibos/{rec_pre_id}/pdf", cookies=cookies_prop)
        assert res_prop.status_code == 200
        assert "application/pdf" in res_prop.headers["content-type"]
        assert f'filename="recibo_{rec_pre_id}_PRELIMINAR.pdf"' in res_prop.headers["content-disposition"]
        assert res_prop.headers.get("cache-control") == "no-store"
        assert res_prop.content.startswith(b"%PDF-1.4")

        # 200 tesorero descargando recibo OFICIAL de unidad sin residentes
        cookies_tes = _cookies_usuario("tes@condo.test", ctx.tesorero_id, "TESORERO")
        res_ofi = await ac.get(f"/api/finanzas/recibos/{rec_ofi_id}/pdf", cookies=cookies_tes)
        assert res_ofi.status_code == 200
        assert f'filename="recibo_{rec_ofi_id}_OFICIAL.pdf"' in res_ofi.headers["content-disposition"]
        assert res_ofi.content.startswith(b"%PDF-1.4")

        # 404 inexistente + 422 no entero + 405 método inválido
        res_404 = await ac.get("/api/finanzas/recibos/999999/pdf", cookies=cookies_tes)
        assert res_404.status_code == 404
        assert res_404.headers.get("cache-control") == "no-store"
        assert (await ac.get("/api/finanzas/recibos/abc/pdf", cookies=cookies_tes)).status_code == 422
        assert (await ac.post(f"/api/finanzas/recibos/{rec_pre_id}/pdf", cookies=cookies_tes)).status_code == 405


@pytest.mark.asyncio
async def test_descargar_solvencia_pdf_y_rbac() -> None:
    async with _entorno_finanzas_pdf() as (_, ctx, ac, _, _, cert_id, fantasma_id):
        assert (await ac.get(f"/api/finanzas/solvencia/{cert_id}/pdf")).status_code == 401

        cookies_fant = _cookies_usuario("fantasma@condo.test", fantasma_id, "PROPIETARIO")
        assert (await ac.get(f"/api/finanzas/solvencia/{cert_id}/pdf", cookies=cookies_fant)).status_code == 403

        cookies_inq = _cookies_usuario("inq@condo.test", ctx.inquilino_id, "INQUILINO")
        assert (await ac.get(f"/api/finanzas/solvencia/{cert_id}/pdf", cookies=cookies_inq)).status_code == 403

        cookies_prop = _cookies_usuario("prop@condo.test", ctx.propietario_id, "PROPIETARIO")
        res_ok = await ac.get(f"/api/finanzas/solvencia/{cert_id}/pdf", cookies=cookies_prop)
        assert res_ok.status_code == 200
        assert "application/pdf" in res_ok.headers["content-type"]
        assert 'filename="solvencia_SOLV-202611-0001-AB12.pdf"' in res_ok.headers["content-disposition"]
        assert res_ok.content.startswith(b"%PDF-1.4")

        cookies_tes = _cookies_usuario("tes@condo.test", ctx.tesorero_id, "TESORERO")
        assert (await ac.get("/api/finanzas/solvencia/999999/pdf", cookies=cookies_tes)).status_code == 404
        assert (await ac.get("/api/finanzas/solvencia/abc/pdf", cookies=cookies_tes)).status_code == 422


@pytest.mark.asyncio
async def test_reenviar_pdf_recibo_y_solvencia_idempotencia_y_fallback() -> None:
    fake_redis = _FakeRedisCompleto()
    async with _entorno_finanzas_pdf(redis_override=fake_redis) as (_, ctx, ac, rec_pre_id, rec_ofi_id, cert_id, _):
        cookies_prop = _cookies_usuario("prop@condo.test", ctx.propietario_id, "PROPIETARIO")
        cookies_inq = _cookies_usuario("inq@condo.test", ctx.inquilino_id, "INQUILINO")
        cookies_tes = _cookies_usuario("tes@condo.test", ctx.tesorero_id, "TESORERO")

        # 422 si falta Idempotency-Key o es muy corto
        res_no_idem = await ac.post(f"/api/finanzas/recibos/{rec_pre_id}/reenviar-pdf", cookies=cookies_prop)
        assert res_no_idem.status_code == 422
        assert (
            await ac.post(
                f"/api/finanzas/recibos/{rec_pre_id}/reenviar-pdf",
                cookies=cookies_prop,
                headers={"Idempotency-Key": "corto"},
            )
        ).status_code == 422

        # 403 Fetch Metadata cross-site
        res_fm = await ac.post(
            f"/api/finanzas/recibos/{rec_pre_id}/reenviar-pdf",
            cookies=cookies_prop,
            headers={"Idempotency-Key": "reenviar-fm-0001", "Sec-Fetch-Site": "cross-site"},
        )
        assert res_fm.status_code == 403

        # 403 inquilino ajeno
        res_cross = await ac.post(
            f"/api/finanzas/recibos/{rec_pre_id}/reenviar-pdf",
            cookies=cookies_inq,
            headers={"Idempotency-Key": "reenviar-cross-0001"},
        )
        assert res_cross.status_code == 403

        # 404 libera Idempotency-Key
        key_404 = "reenviar-404-0001"
        res_404 = await ac.post(
            "/api/finanzas/recibos/999999/reenviar-pdf",
            cookies=cookies_tes,
            headers={"Idempotency-Key": key_404},
        )
        assert res_404.status_code == 404
        assert fake_redis.kv == {}

        # 202 reenvío de recibo (cuerpo vacío) y replay idempotente
        key_rec = "reenviar-rec-0001"
        res_send = await ac.post(
            f"/api/finanzas/recibos/{rec_pre_id}/reenviar-pdf",
            cookies=cookies_prop,
            headers={"Idempotency-Key": key_rec},
        )
        assert res_send.status_code == 202
        assert res_send.json()["estado"] == "ENCOLADO"
        assert "ENCOLADO" in res_send.json()["estado"]
        assert len(fake_redis.lists["queue:notifications"]) == 1
        evento = json.loads(fake_redis.lists["queue:notifications"][0])
        assert evento["destinatarios"] == ["prop@condo.test"]
        assert evento["adjuntos"][0]["filename"] == f"recibo_{rec_pre_id}_PRELIMINAR.pdf"
        assert base64.b64decode(evento["adjuntos"][0]["content_base64"]).startswith(b"%PDF-1.4")

        res_replay = await ac.post(
            f"/api/finanzas/recibos/{rec_pre_id}/reenviar-pdf",
            cookies=cookies_prop,
            headers={"Idempotency-Key": key_rec},
        )
        assert res_replay.status_code == 202
        assert res_replay.headers.get("x-idempotency-replayed") == "true"
        assert len(fake_redis.lists["queue:notifications"]) == 1

        # Unidad sin ocupantes activos hace fallback a [usuario.correo] (Escenario 26)
        res_vacia = await ac.post(
            f"/api/finanzas/recibos/{rec_ofi_id}/reenviar-pdf",
            cookies=cookies_tes,
            headers={"Idempotency-Key": "reenviar-vacia-0001"},
        )
        assert res_vacia.status_code == 202
        ev_vacia = json.loads(fake_redis.lists["queue:notifications"][1])
        assert ev_vacia["destinatarios"] == ["tes@condo.test"]
        assert ev_vacia["adjuntos"][0]["filename"] == f"recibo_{rec_ofi_id}_OFICIAL.pdf"

        # 202 reenvío de solvencia + replay idempotente + 404
        assert (
            await ac.post(
                "/api/finanzas/solvencia/999999/reenviar-pdf",
                cookies=cookies_tes,
                headers={"Idempotency-Key": "solv-404-0001"},
            )
        ).status_code == 404

        key_solv = "reenviar-solv-0001"
        res_solv = await ac.post(
            f"/api/finanzas/solvencia/{cert_id}/reenviar-pdf",
            cookies=cookies_prop,
            headers={"Idempotency-Key": key_solv},
        )
        assert res_solv.status_code == 202
        assert res_solv.json()["estado"] == "ENCOLADO"
        ev_solv = json.loads(fake_redis.lists["queue:notifications"][2])
        assert ev_solv["adjuntos"][0]["filename"] == "solvencia_SOLV-202611-0001-AB12.pdf"

        res_solv_replay = await ac.post(
            f"/api/finanzas/solvencia/{cert_id}/reenviar-pdf",
            cookies=cookies_prop,
            headers={"Idempotency-Key": key_solv},
        )
        assert res_solv_replay.status_code == 202
        assert res_solv_replay.headers.get("x-idempotency-replayed") == "true"


@pytest.mark.asyncio
async def test_auto_dispatch_cierre_mensual_y_emitir_solvencia() -> None:
    fake_redis = _FakeRedisCompleto()
    async with _entorno_finanzas_pdf(redis_override=fake_redis) as (_, ctx, ac, rec_pre_id, _, _, _):
        cookies_tes = _cookies_usuario("tes@condo.test", ctx.tesorero_id, "TESORERO")

        # 1. Cierre mensual del periodo 2026-11 auto-encola el recibo oficial de la unidad ocupada
        res_cierre = await ac.post(
            "/api/finanzas/cierre-mensual",
            cookies=cookies_tes,
            headers={"Idempotency-Key": "cierre-autodispatch-001"},
            json={"periodo": "2026-11"},
        )
        assert res_cierre.status_code == 200
        assert len(fake_redis.lists["queue:notifications"]) == 1
        ev_cierre = json.loads(fake_redis.lists["queue:notifications"][0])
        assert ev_cierre["destinatarios"] == ["prop@condo.test"]
        assert ev_cierre["adjuntos"][0]["filename"] == f"recibo_{rec_pre_id}_OFICIAL.pdf"

        # 2. Cierre mensual de periodo sin recibos en 2026-09 no encola ni falla
        res_cierre_vacio = await ac.post(
            "/api/finanzas/cierre-mensual",
            cookies=cookies_tes,
            headers={"Idempotency-Key": "cierre-autodispatch-002"},
            json={"periodo": "2026-09"},
        )
        assert res_cierre_vacio.status_code == 200
        assert len(fake_redis.lists["queue:notifications"]) == 1

        # 3. Emitir solvencia sobre unidad B (sin deuda) auto-encola el PDF de solvencia
        res_solv = await ac.post(
            f"/api/finanzas/solvencia/{ctx.unidad_b_id}",
            cookies=cookies_tes,
            headers={"Idempotency-Key": "emitir-solv-autodispatch-001"},
        )
        assert res_solv.status_code == 201
        assert len(fake_redis.lists["queue:notifications"]) == 2
        ev_solv = json.loads(fake_redis.lists["queue:notifications"][1])
        assert ev_solv["destinatarios"] == ["inq@condo.test"]
        assert ev_solv["adjuntos"][0]["filename"].startswith("solvencia_SOLV-")

        # 4. Si rpush falla con RedisError, emitir solvencia sigue haciendo commit y retornando 201
        fake_redis.fail_rpush = True
        res_solv_resiliente = await ac.post(
            f"/api/finanzas/solvencia/{ctx.unidad_b_id}",
            cookies=cookies_tes,
            headers={"Idempotency-Key": "emitir-solv-autodispatch-002"},
        )
        assert res_solv_resiliente.status_code == 201


@pytest.mark.asyncio
async def test_solvencia_publica_validaciones_y_helpers_documentos() -> None:
    fake_redis = _FakeRedisCompleto()
    async with _entorno_finanzas_pdf(redis_override=fake_redis) as (factory, ctx, ac, _, _, _, _):
        cookies_tes = _cookies_usuario("tes@condo.test", ctx.tesorero_id, "TESORERO")
        cookies_inq = _cookies_usuario("inq@condo.test", ctx.inquilino_id, "INQUILINO")

        # Emitir solvencia sobre unidad A (tiene deuda pendiente de 100.00) -> 409
        res_deuda = await ac.post(
            f"/api/finanzas/solvencia/{ctx.unidad_a_id}",
            cookies=cookies_tes,
            headers={"Idempotency-Key": "emitir-solv-deuda-001"},
        )
        assert res_deuda.status_code == 409
        assert "100.00 USD" in res_deuda.json()["detail"]

        # Emitir solvencia unidad inexistente -> 404; sin acceso -> 403
        res_404 = await ac.post(
            "/api/finanzas/solvencia/999999",
            cookies=cookies_tes,
            headers={"Idempotency-Key": "emitir-solv-404-001"},
        )
        assert res_404.status_code == 404
        res_403 = await ac.post(
            f"/api/finanzas/solvencia/{ctx.unidad_a_id}",
            cookies=cookies_inq,
            headers={"Idempotency-Key": "emitir-solv-403-001"},
        )
        assert res_403.status_code == 403

        # Verificar solvencia pública (válido, tampered 400, not found 404)
        async with factory() as db:
            ident_miss, ali_miss = await cargar_info_unidad(db, 999999, condominio_id=1)
            assert ident_miss == "UNIDAD-999999"
            assert ali_miss == Decimal("0.0000")

            dest_vacio = await resolver_destinatarios_unidad(db, 999999, 1)
            assert dest_vacio == []
            dest_fb = await resolver_destinatarios_unidad(db, 999999, 1, fallback_correo=" fallback@condo.test ")
            assert dest_fb == ["fallback@condo.test"]

        await encolar_pdf_seguro(
            fake_redis,
            SolicitudCorreoPdf(destinatarios=[], asunto="A", cuerpo="B", filename="f.pdf", pdf_bytes=b"%PDF-1.4"),
        )
        assert fake_redis.lists.get("queue:notifications", []) == []

        items_mock = [
            ReciboItem(
                condominio_id=1,
                recibo_id=1,
                tipo_item="ABONO_CREDITO_PREVIO",
                descripcion="A",
                monto_usd=Decimal("-7.50"),
            ),
            ReciboItem(
                condominio_id=1,
                recibo_id=1,
                tipo_item="ABONO_CREDITO_PREVIO",
                descripcion="B",
                monto_usd=Decimal("5.00"),
            ),
            ReciboItem(
                condominio_id=1,
                recibo_id=1,
                tipo_item="GASTO_COMUN",
                descripcion="C",
                monto_usd=Decimal("-3.00"),
            ),
        ]
        assert calcular_credito_descontado(items_mock) == Decimal("7.50")

        # Obtener certificado sembrado en _entorno_finanzas_pdf para unidad A (tiene deuda viva 100.00 -> vigente False)
        res_pub_404 = await ac.get("/api/finanzas/solvencia/verificar/SOLV-NO-EXISTE?sig=abc")
        assert res_pub_404.status_code == 404

        async with factory() as db:
            cert = (await db.execute(CertificadoSolvencia.__table__.select())).first()
            assert cert is not None
            folio_val = cert.folio
            firma_val = cert.firma_hmac

        res_pub_400 = await ac.get(f"/api/finanzas/solvencia/verificar/{folio_val}?sig={'0' * 64}")
        assert res_pub_400.status_code == 400

        res_pub_ok = await ac.get(f"/api/finanzas/solvencia/verificar/{folio_val}?sig={firma_val}&condominio_id=1")
        assert res_pub_ok.status_code == 200
        body_pub = res_pub_ok.json()
        assert body_pub["valido"] is True
        assert body_pub["vigente"] is False
        assert Decimal(body_pub["deuda_verificada_usd"]) == Decimal("100.00")
        assert [e["codigo"] for e in body_pub["estacionamientos"]] == ["E-101"]
        assert [m["codigo"] for m in body_pub["maleteros"]] == ["M-101"]


def _extraer_texto_pdf(pdf_bytes: bytes) -> str:
    patron = re.compile(rb"<< /Length \d+ /Filter /FlateDecode >>\nstream\n(.*?)\nendstream", re.DOTALL)
    return "\n".join(zlib.decompress(m.group(1)).decode("cp1252") for m in patron.finditer(pdf_bytes))


@pytest.mark.asyncio
async def test_finanzas_documentos_helpers_y_despachos_completos(caplog: pytest.LogCaptureFixture) -> None:
    # 1. Funciones puras de formato, correos, condominio y complementos
    assert resolver_condominio_id(SimpleNamespace()) == 1
    assert resolver_condominio_id(SimpleNamespace(), defecto=9) == 9
    assert resolver_condominio_id(SimpleNamespace(condominio_id=None), defecto=7) == 7
    assert resolver_condominio_id(SimpleNamespace(condominio_id=5), defecto=7) == 5

    assert _limpiar_correos(["  uno@condo.test ", "", None, "   ", "dos@condo.test", "uno@condo.test"]) == [
        "uno@condo.test",
        "dos@condo.test",
    ]
    assert _limpiar_correos([None, ""]) == []

    assert calcular_credito_descontado([]) == Decimal("0.00")
    assert calcular_credito_descontado(
        [
            ReciboItem(
                condominio_id=1,
                recibo_id=1,
                tipo_item="ABONO_CREDITO_PREVIO",
                descripcion="Cero",
                monto_usd=Decimal("0.00"),
            )
        ]
    ) == Decimal("0.00")

    comp_fijo_cero = ComplementoFinancieroResumen(
        id=1,
        codigo="E-00",
        ubicacion="S1",
        tipo="TECHADO",
        alicuota_adicional=Decimal("0.5000"),
        tarifa_fija_usd=Decimal("0.00"),
    )
    comp_sin_tarifa = ComplementoFinancieroResumen(
        id=2,
        codigo="M-00",
        ubicacion="PB",
        tipo=None,
        alicuota_adicional=Decimal("0.2500"),
        tarifa_fija_usd=None,
    )
    assert _formatear_detalle_complemento(comp_fijo_cero) == "Tarifa fija: $0.00 USD | Alic. adic.: 0.5000%"
    assert _formatear_detalle_complemento(comp_sin_tarifa) == "Alicuota adicional: 0.2500%"

    convertidos = convertir_complementos_pdf([comp_fijo_cero], [comp_sin_tarifa])
    assert convertidos == (
        ComplementoPdfResumen(
            categoria="Estacionamiento",
            codigo="E-00",
            ubicacion="S1",
            detalle_cargo="Tarifa fija: $0.00 USD | Alic. adic.: 0.5000%",
        ),
        ComplementoPdfResumen(
            categoria="Maletero",
            codigo="M-00",
            ubicacion="PB",
            detalle_cargo="Alicuota adicional: 0.2500%",
        ),
    )

    # 2. Encolado seguro: éxito, RedisError y ValueError
    fake_redis = _FakeRedisCompleto()
    sol_ok = SolicitudCorreoPdf(
        destinatarios=["a@condo.test"],
        asunto="Asunto OK",
        cuerpo="Cuerpo OK",
        filename="doc_ok.pdf",
        pdf_bytes=b"%PDF-1.4\nok",
    )
    await encolar_pdf_seguro(fake_redis, sol_ok)
    assert len(fake_redis.lists["queue:notifications"]) == 1
    ev_enc = json.loads(fake_redis.lists["queue:notifications"][0])
    assert ev_enc["destinatarios"] == ["a@condo.test"]
    assert ev_enc["asunto"] == "Asunto OK"
    assert ev_enc["cuerpo"] == "Cuerpo OK"
    assert ev_enc["adjuntos"][0]["filename"] == "doc_ok.pdf"
    assert ev_enc["adjuntos"][0]["maintype"] == "application"
    assert ev_enc["adjuntos"][0]["subtype"] == "pdf"
    assert base64.b64decode(ev_enc["adjuntos"][0]["content_base64"]) == b"%PDF-1.4\nok"

    fake_redis.fail_rpush = True
    await encolar_pdf_seguro(fake_redis, sol_ok)

    class _ValueErrorRedis:
        async def rpush(self, *args: Any) -> int:
            del args
            raise ValueError("payload invalido")

    with caplog.at_level(logging.WARNING, logger="src.finanzas_documentos"):
        await encolar_pdf_seguro(_ValueErrorRedis(), sol_ok)
    assert "No se pudo encolar PDF doc_ok.pdf" in caplog.text

    # 3. Consultas ORM, desglose, PDF y filtros de destinatarios/despacho sobre SQLite real
    async with _entorno_finanzas_pdf(redis_override=_FakeRedisCompleto()) as (
        factory,
        ctx,
        _,
        rec_pre_id,
        rec_ofi_id,
        _,
        fantasma_id,
    ):
        redis_despacho = _FakeRedisCompleto()
        async with factory() as db:
            # Añadir contratos cerrados, inactivos, usuario inactivo y duplicado activo sobre unidad A
            inactivo_user = Usuario(
                condominio_id=1,
                nombre="Inactivo",
                cedula="V-77777777",
                correo="inactivo@condo.test",
                telefono="0414-7777777",
                password_hash=_DUMMY_PASS_HASH,
                rol="INQUILINO",
                es_activo=False,
            )
            db.add(inactivo_user)
            await db.flush()
            db.add_all(
                [
                    ContratoOcupacion(
                        condominio_id=1,
                        usuario_id=fantasma_id,
                        unidad_id=ctx.unidad_a_id,
                        tipo_ocupante="INQUILINO",
                        es_activo=True,
                        fecha_fin=None,
                    ),
                    ContratoOcupacion(
                        condominio_id=1,
                        usuario_id=ctx.inquilino_id,
                        unidad_id=ctx.unidad_a_id,
                        tipo_ocupante="INQUILINO",
                        es_activo=False,
                        fecha_fin=None,
                    ),
                    ContratoOcupacion(
                        condominio_id=1,
                        usuario_id=ctx.inquilino_id,
                        unidad_id=ctx.unidad_a_id,
                        tipo_ocupante="INQUILINO",
                        es_activo=True,
                        fecha_fin=datetime.now(UTC),
                    ),
                    ContratoOcupacion(
                        condominio_id=1,
                        usuario_id=ctx.propietario_id,
                        unidad_id=ctx.unidad_a_id,
                        tipo_ocupante="COPROPIETARIO",
                        es_activo=True,
                        fecha_fin=None,
                    ),
                ]
            )
            # Añadir item de credito previo al recibo preliminar y un recibo en periodo 2026-10 para unidad A
            db.add(
                ReciboItem(
                    condominio_id=1,
                    recibo_id=rec_pre_id,
                    tipo_item="ABONO_CREDITO_PREVIO",
                    descripcion="Credito a favor aplicado",
                    monto_usd=Decimal("-10.00"),
                )
            )
            await db.commit()

            ident_a, ali_a = await cargar_info_unidad(db, ctx.unidad_a_id, condominio_id=1)
            assert ident_a == "1-A"
            assert ali_a == Decimal("60.0000")
            assert await cargar_info_unidad(db, ctx.unidad_a_id, condominio_id=99) == (
                f"UNIDAD-{ctx.unidad_a_id}",
                Decimal("0.0000"),
            )

            dest_a = await resolver_destinatarios_unidad(db, ctx.unidad_a_id, 1, fallback_correo="ignorado@condo.test")
            assert dest_a == ["prop@condo.test"]
            assert await resolver_destinatarios_unidad(db, 999999, 1, fallback_correo="   ") == []

            rec_pre = await db.get(Recibo, rec_pre_id)
            assert rec_pre is not None
            desglose = await construir_desglose_recibo(db, rec_pre, 1)
            assert desglose.recibo_id == rec_pre_id
            assert desglose.identificador_unidad == "1-A"
            assert desglose.alicuota_aplicada == Decimal("60.0000")
            assert desglose.periodo == "2026-11"
            assert desglose.monto_usd == Decimal("100.00")
            assert desglose.monto_pagado_usd == Decimal("0.00")
            assert desglose.saldo_pendiente_usd == Decimal("100.00")
            assert desglose.credito_descontado_usd == Decimal("10.00")
            assert desglose.estado == "PENDIENTE"
            assert desglose.bloqueado is False
            assert len(desglose.items) == 2
            assert [e.codigo for e in desglose.estacionamientos] == ["E-101"]
            assert [m.codigo for m in desglose.maleteros] == ["M-101"]

            pdf_pre, fname_pre = generar_pdf_recibo_desde_desglose(desglose, 1)
            assert fname_pre == f"recibo_{rec_pre_id}_PRELIMINAR.pdf"
            txt_pre = _extraer_texto_pdf(pdf_pre)
            assert "PRELIMINAR" in txt_pre
            assert "Servicio electrico: $100.00 USD" in txt_pre
            assert "Credito Descontado: $10.00 USD" in txt_pre
            assert "Estacionamiento E-101" in txt_pre

            rec_ofi = await db.get(Recibo, rec_ofi_id)
            assert rec_ofi is not None
            desglose_ofi = await construir_desglose_recibo(db, rec_ofi, 1)
            pdf_ofi, fname_ofi = generar_pdf_recibo_desde_desglose(desglose_ofi, 1)
            assert fname_ofi == f"recibo_{rec_ofi_id}_OFICIAL.pdf"
            assert "OFICIAL" in _extraer_texto_pdf(pdf_ofi)

            # Solvencia con folio especial y fecha_emision=None / jti=None
            cert_mock = SimpleNamespace(
                id=None,
                condominio_id=1,
                folio="SOLV/2026:01",
                jti="",
                unidad_id=ctx.unidad_a_id,
                fecha_emision=None,
                fecha_vencimiento=date(2026, 12, 31),
                deuda_verificada_usd=Decimal("0.00"),
                firma_hmac="c" * 64,
            )
            pdf_solv, fname_solv, ident_solv = await generar_pdf_solvencia_desde_modelo(db, cert_mock, 1)  # type: ignore[arg-type]
            assert fname_solv == "solvencia_SOLV_2026_01.pdf"
            assert ident_solv == "1-A"
            txt_solv = _extraer_texto_pdf(pdf_solv)
            assert "Fecha de Emision: 2026-12-31 | Vigente hasta: 2026-12-31" in txt_solv
            assert "Certificado ID: 1" in txt_solv

            est, mal = await cargar_complementos_resumen_unidad(db, ctx.unidad_a_id, SimpleNamespace(), 1)
            assert [e.codigo for e in est] == ["E-101"]
            assert [m.codigo for m in mal] == ["M-101"]

            # despachar_pdfs_cierre_mensual: 2026-11 tiene ocupante; 2026-10 es unidad sin ocupantes (se omite)
            await despachar_pdfs_cierre_mensual(db, redis_despacho, 1, "2026-10")
            assert redis_despacho.lists.get("queue:notifications", []) == []

            rec_pre.bloqueado = True
            await db.commit()
            await despachar_pdfs_cierre_mensual(db, redis_despacho, 1, "2026-11")
            assert len(redis_despacho.lists["queue:notifications"]) == 1
            ev_cierre = json.loads(redis_despacho.lists["queue:notifications"][0])
            assert ev_cierre["asunto"] == "Recibo Oficial 2026-11 - Unidad 1-A"
            assert "periodo 2026-11 para la unidad 1-A" in ev_cierre["cuerpo"]
            assert ev_cierre["adjuntos"][0]["filename"] == f"recibo_{rec_pre_id}_OFICIAL.pdf"

            # despachar_solvencia_emitida: unidad sin ocupantes cae en fallback usuario.correo
            cert_vacia = SimpleNamespace(
                id=77,
                condominio_id=1,
                folio="SOLV-VACIA-77",
                jti="jti-vacia",
                unidad_id=rec_ofi.unidad_id,
                fecha_emision=datetime(2026, 11, 24, tzinfo=UTC),
                fecha_vencimiento=date(2026, 11, 30),
                deuda_verificada_usd=Decimal("0.00"),
                firma_hmac="d" * 64,
            )
            await despachar_solvencia_emitida(
                db,
                redis_despacho,
                cert_vacia,  # type: ignore[arg-type]
                "V-99",
                SimpleNamespace(correo="tesorero.fb@condo.test"),  # type: ignore[arg-type]
            )
            assert len(redis_despacho.lists["queue:notifications"]) == 2
            ev_solv = json.loads(redis_despacho.lists["queue:notifications"][1])
            assert ev_solv["destinatarios"] == ["tesorero.fb@condo.test"]
            assert ev_solv["asunto"] == "Certificado de Solvencia SOLV-VACIA-77 - Unidad V-99"
            assert "certificado de solvencia SOLV-VACIA-77 para la unidad V-99" in ev_solv["cuerpo"]
            assert ev_solv["adjuntos"][0]["filename"] == "solvencia_SOLV-VACIA-77.pdf"
