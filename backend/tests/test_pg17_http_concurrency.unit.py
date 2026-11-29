# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Pruebas HTTP E2E y de concurrencia real (asyncio.gather) sobre PostgreSQL 17 + KeyDB."""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
import redis.asyncio as aioredis
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.database import get_db
from src.main import app
from src.models import (
    AreaSocial,
    AuditoriaRecibo,
    CertificadoSolvencia,
    ConsultaComunitaria,
    ContratoOcupacion,
    Estructura,
    Maletero,
    OpcionConsulta,
    PagoReportado,
    PuestoEstacionamiento,
    Recibo,
    ReciboItem,
    ReservaAreaSocial,
    TasaCambio,
    Unidad,
    Usuario,
    VotoConsulta,
)
from src.redis_client import get_redis_client
from src.routers.auth import _crear_par_tokens
from src.security import get_password_hash


def _require_pg_and_redis() -> tuple[str, str]:
    pg_url = os.getenv("POSTGRES_TEST_URL", "").strip()
    if not pg_url:
        pytest.skip("Requiere POSTGRES_TEST_URL apuntando a PostgreSQL 17 con Alembic aplicado.")
    redis_url = os.getenv("REDIS_URL", "redis://redis:6379/0").strip()
    return pg_url, redis_url


async def _limpiar_escenario_pg17(
    factory: async_sessionmaker[AsyncSession],
    ids: dict[str, int | bool],
) -> None:
    """Elimina en orden estricto de FK los registros sembrados para esta corrida."""
    async with factory() as s_clean:
        s_clean.sync_session.info["disable_runtime_role"] = True
        s_clean.sync_session.info["is_superadmin"] = True
        recibo_id = int(ids["recibo_id"])
        consulta_id = int(ids["consulta_id"])
        area_id = int(ids["area_id"])

        await s_clean.execute(text("DELETE FROM auditoria_recibos WHERE recibo_id = :rid"), {"rid": recibo_id})
        await s_clean.execute(text("DELETE FROM pagos_reportados WHERE recibo_id = :rid"), {"rid": recibo_id})
        await s_clean.execute(text("DELETE FROM votos_consulta WHERE consulta_id = :cid"), {"cid": consulta_id})
        await s_clean.execute(text("DELETE FROM opciones_consulta WHERE consulta_id = :cid"), {"cid": consulta_id})
        await s_clean.execute(text("DELETE FROM consultas_comunitarias WHERE id = :cid"), {"cid": consulta_id})

        tarea_rows = (
            (
                await s_clean.execute(
                    text("SELECT tarea_inspeccion_id FROM reservas_areas_sociales WHERE area_id = :aid"),
                    {"aid": area_id},
                )
            )
            .scalars()
            .all()
        )
        await s_clean.execute(text("DELETE FROM reservas_areas_sociales WHERE area_id = :aid"), {"aid": area_id})
        for tid in tarea_rows:
            if tid is not None:
                await s_clean.execute(text("DELETE FROM tareas_diarias WHERE id = :tid"), {"tid": int(tid)})
        await s_clean.execute(text("DELETE FROM areas_sociales WHERE id = :aid"), {"aid": area_id})

        await s_clean.execute(
            text("DELETE FROM contratos_ocupacion WHERE unidad_id = :uid"),
            {"uid": int(ids["unidad_id"])},
        )
        await s_clean.execute(text("DELETE FROM recibos WHERE id = :rid"), {"rid": recibo_id})
        if bool(ids.get("created_tasa")):
            await s_clean.execute(
                text("DELETE FROM tasas_cambio WHERE id = :tid"),
                {"tid": int(ids["tasa_id"])},
            )
        await s_clean.execute(
            text("DELETE FROM usuarios WHERE id IN (:u1, :u2)"),
            {"u1": int(ids["tesorero_id"]), "u2": int(ids["propietario_id"])},
        )
        await s_clean.execute(text("DELETE FROM unidades WHERE id = :uid"), {"uid": int(ids["unidad_id"])})
        await s_clean.execute(text("DELETE FROM estructuras WHERE id = :eid"), {"eid": int(ids["estructura_id"])})
        await s_clean.commit()


@pytest.mark.asyncio
async def test_pg17_http_login_concurrencia_e_idempotencia() -> None:
    """Valida flujos HTTP reales con PostgreSQL 17 + KeyDB bajo concurrencia ``asyncio.gather``."""
    pg_url, redis_url = _require_pg_and_redis()
    engine = create_async_engine(pg_url, echo=False, pool_size=10, max_overflow=10)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    redis_conn = aioredis.from_url(redis_url, decode_responses=True)
    assert await redis_conn.ping() is True

    sufijo = uuid.uuid4().hex[:8]
    clave_plana = f"Pg17Real!{sufijo}"
    pw_hash = get_password_hash(clave_plana)
    ahora = datetime.now(UTC)
    periodo_unico = f"209{int(sufijo[0], 16) % 9}-{(int(sufijo[1], 16) % 12) + 1:02d}"
    ids: dict[str, int | bool] = {"created_tasa": False, "tasa_id": 0}

    try:
        async with factory() as s:
            s.sync_session.info["tenant_id"] = "1"
            s.sync_session.info["is_superadmin"] = True

            tasa_hoy = (
                (
                    await s.execute(
                        select(TasaCambio).where(TasaCambio.condominio_id == 1, TasaCambio.fecha == date.today())
                    )
                )
                .scalars()
                .first()
            )
            if tasa_hoy is None:
                tasa_nueva = TasaCambio(condominio_id=1, fecha=date.today(), tasa_usd_ves=Decimal("45.0000"))
                s.add(tasa_nueva)
                await s.flush()
                ids["created_tasa"] = True
                ids["tasa_id"] = tasa_nueva.id

            torre = Estructura(condominio_id=1, nombre=f"Torre-PG17-{sufijo}", tipo="TORRE")
            s.add(torre)
            await s.flush()

            unidad = Unidad(
                condominio_id=1,
                identificador=f"PG17-{sufijo[:6]}",
                estructura_id=torre.id,
                alicuota=Decimal("50.0000"),
            )
            s.add(unidad)
            await s.flush()

            tes_correo = f"tesorero.pg17.{sufijo}@condo.test"
            prop_correo = f"prop.pg17.{sufijo}@condo.test"
            tesorero = Usuario(
                condominio_id=1,
                nombre="Tesorero PG17",
                cedula=f"V-91{sufijo[:6]}",
                correo=tes_correo,
                telefono="+584149100001",
                password_hash=pw_hash,
                es_activo=True,
                rol="TESORERO",
            )
            propietario = Usuario(
                condominio_id=1,
                nombre="Propietario PG17",
                cedula=f"V-92{sufijo[:6]}",
                correo=prop_correo,
                telefono="+584149100002",
                password_hash=pw_hash,
                es_activo=True,
                rol="PROPIETARIO",
            )
            s.add_all([tesorero, propietario])
            await s.flush()

            s.add(
                ContratoOcupacion(
                    condominio_id=1,
                    usuario_id=propietario.id,
                    unidad_id=unidad.id,
                    tipo_ocupante="PROPIETARIO",
                    es_activo=True,
                    puede_votar_asamblea=True,
                )
            )

            recibo = Recibo(
                condominio_id=1,
                unidad_id=unidad.id,
                periodo=periodo_unico,
                monto_usd=Decimal("100.00"),
                monto_pagado_usd=Decimal("0.00"),
                estado="PENDIENTE",
                bloqueado=False,
            )
            s.add(recibo)
            await s.flush()

            pago = PagoReportado(
                condominio_id=1,
                recibo_id=recibo.id,
                usuario_id=propietario.id,
                monto=Decimal("100.00"),
                moneda="USD",
                monto_usd=Decimal("100.00"),
                tasa_cambio=Decimal("45.0000"),
                metodo_pago="TRANSFERENCIA",
                numero_referencia=f"REF-PG17-{sufijo}",
                estado="EN_REVISION",
            )
            s.add(pago)

            consulta = ConsultaComunitaria(
                condominio_id=1,
                titulo=f"Consulta PG17 {sufijo}",
                descripcion_legal="Votación concurrente bajo aislamiento PostgreSQL 17 RLS",
                tipo_consulta="CARTA_CONSULTA_1RA",
                regla_quorum="DOS_TERCIOS",
                quorum_minimo_alicuota=Decimal("50.0000"),
                fecha_cierre=ahora + timedelta(days=5),
                estado="ABIERTA",
                creada_por_id=tesorero.id,
            )
            s.add(consulta)
            await s.flush()

            opcion = OpcionConsulta(
                condominio_id=1,
                consulta_id=consulta.id,
                etiqueta="Aprobar",
                es_opcion_aprobatoria=True,
            )
            s.add(opcion)

            area = AreaSocial(
                condominio_id=1,
                nombre=f"Caney PG17 {sufijo}",
                aforo_maximo=25,
                costo_uso_usd=Decimal("0.00"),
                deposito_garantia_usd=Decimal("0.00"),
                requiere_solvencia_estricta=True,
            )
            s.add(area)
            await s.flush()

            ids.update(
                {
                    "estructura_id": torre.id,
                    "unidad_id": unidad.id,
                    "tesorero_id": tesorero.id,
                    "propietario_id": propietario.id,
                    "recibo_id": recibo.id,
                    "pago_id": pago.id,
                    "consulta_id": consulta.id,
                    "opcion_id": opcion.id,
                    "area_id": area.id,
                }
            )
            await s.commit()

        async def _override_pg_db() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                session.sync_session.info.setdefault("tenant_id", "")
                yield session

        app.dependency_overrides[get_db] = _override_pg_db
        app.dependency_overrides[get_redis_client] = lambda: redis_conn

        async with (
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_tes,
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_prop,
        ):
            r_login_tes = await client_tes.post(
                "/api/auth/login",
                json={"correo": tes_correo, "password": clave_plana},
            )
            assert r_login_tes.status_code == 200
            csrf_tes = r_login_tes.json()["csrf_token"]

            r_login_prop = await client_prop.post(
                "/api/auth/login",
                json={"correo": prop_correo, "password": clave_plana},
            )
            assert r_login_prop.status_code == 200
            csrf_prop = r_login_prop.json()["csrf_token"]

            r_me = await client_prop.get("/api/auth/me")
            assert r_me.status_code == 200
            assert r_me.json()["rol"] == "PROPIETARIO"

            # Carrera 1: Aprobación simultánea del mismo pago (FOR UPDATE + estado EN_REVISION)
            resps_pago = await asyncio.gather(
                client_tes.put(
                    f"/api/pagos/{ids['pago_id']}/aprobar",
                    headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf_tes},
                ),
                client_tes.put(
                    f"/api/pagos/{ids['pago_id']}/aprobar",
                    headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf_tes},
                ),
            )
            assert sorted(r.status_code for r in resps_pago) == [200, 409]

            # Carrera 2: Doble voto concurrente de la misma unidad en PG17 (uq_voto_consulta_unidad)
            resps_voto = await asyncio.gather(
                client_prop.post(
                    f"/api/consultas/{ids['consulta_id']}/votar",
                    json={"unidad_id": ids["unidad_id"], "opcion_id": ids["opcion_id"]},
                    headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf_prop},
                ),
                client_prop.post(
                    f"/api/consultas/{ids['consulta_id']}/votar",
                    json={"unidad_id": ids["unidad_id"], "opcion_id": ids["opcion_id"]},
                    headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf_prop},
                ),
            )
            assert sorted(r.status_code for r in resps_voto) == [201, 409]

            # Carrera 3: Doble reserva concurrente en la misma fecha/área (uq_reserva_area_fecha_activa)
            fecha_reserva = (date.today() + timedelta(days=30)).isoformat()
            idem_reserva = str(uuid.uuid4())
            resps_reserva = await asyncio.gather(
                client_prop.post(
                    "/api/reservas/solicitar",
                    json={
                        "area_id": ids["area_id"],
                        "unidad_id": ids["unidad_id"],
                        "fecha_evento": fecha_reserva,
                        "motivo_evento": "Reunión vecinal concurrente PG17",
                    },
                    headers={"Idempotency-Key": idem_reserva, "X-CSRF-Token": csrf_prop},
                ),
                client_prop.post(
                    "/api/reservas/solicitar",
                    json={
                        "area_id": ids["area_id"],
                        "unidad_id": ids["unidad_id"],
                        "fecha_evento": fecha_reserva,
                        "motivo_evento": "Reunión vecinal concurrente PG17",
                    },
                    headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf_prop},
                ),
            )
            assert sorted(r.status_code for r in resps_reserva) == [201, 409]

            # Verificación de replay idempotente real contra KeyDB si el primer slot ganó
            r_replay = await client_prop.post(
                "/api/reservas/solicitar",
                json={
                    "area_id": ids["area_id"],
                    "unidad_id": ids["unidad_id"],
                    "fecha_evento": fecha_reserva,
                    "motivo_evento": "Reunión vecinal concurrente PG17",
                },
                headers={"Idempotency-Key": idem_reserva, "X-CSRF-Token": csrf_prop},
            )
            assert r_replay.status_code in (201, 409)

        async with factory() as s_verif:
            s_verif.sync_session.info["tenant_id"] = "1"
            rec_db = (await s_verif.execute(select(Recibo).where(Recibo.id == int(ids["recibo_id"])))).scalar_one()
            assert rec_db.monto_pagado_usd == Decimal("100.00")
            assert rec_db.estado == "PAGADO"

            uni_db = (await s_verif.execute(select(Unidad).where(Unidad.id == int(ids["unidad_id"])))).scalar_one()
            assert uni_db.credito_disponible_usd == Decimal("0.00")

            aud_count = len(
                (
                    await s_verif.execute(
                        select(AuditoriaRecibo).where(AuditoriaRecibo.recibo_id == int(ids["recibo_id"]))
                    )
                )
                .scalars()
                .all()
            )
            assert aud_count == 1

            votos_count = len(
                (await s_verif.execute(select(VotoConsulta).where(VotoConsulta.consulta_id == int(ids["consulta_id"]))))
                .scalars()
                .all()
            )
            assert votos_count == 1

            reservas_count = len(
                (
                    await s_verif.execute(
                        select(ReservaAreaSocial).where(ReservaAreaSocial.area_id == int(ids["area_id"]))
                    )
                )
                .scalars()
                .all()
            )
            assert reservas_count == 1
    finally:
        app.dependency_overrides.clear()
        if "estructura_id" in ids:
            await _limpiar_escenario_pg17(factory, ids)
        await redis_conn.aclose()
        await engine.dispose()


async def _limpiar_escenario_solvencia_pg17(
    factory: async_sessionmaker[AsyncSession],
    ids: dict[str, int],
) -> None:
    """Elimina en orden estricto de FK los registros multi-condominio sembrados en PG17."""
    async with factory() as s_clean:
        s_clean.sync_session.info["disable_runtime_role"] = True
        s_clean.sync_session.info["is_superadmin"] = True
        u1 = ids.get("u1_id", 0)
        u2 = ids.get("u2_id", 0)
        rec_c2 = ids.get("rec_c2_id", 0)
        if u2:
            await s_clean.execute(text("DELETE FROM certificados_solvencia WHERE unidad_id = :u2"), {"u2": u2})
            await s_clean.execute(text("DELETE FROM puestos_estacionamiento WHERE unidad_id = :u2"), {"u2": u2})
            await s_clean.execute(text("DELETE FROM maleteros WHERE unidad_id = :u2"), {"u2": u2})
            await s_clean.execute(text("DELETE FROM recibos_items WHERE recibo_id = :rid"), {"rid": rec_c2})
            await s_clean.execute(text("DELETE FROM recibos WHERE unidad_id = :u2"), {"u2": u2})
        for uid in (u1, u2):
            if uid:
                await s_clean.execute(text("DELETE FROM contratos_ocupacion WHERE unidad_id = :uid"), {"uid": uid})
        user_ids = [v for k, v in ids.items() if k in ("tes1_id", "tes2_id") and v]
        if user_ids:
            await s_clean.execute(
                text("DELETE FROM usuarios WHERE id = ANY(:uids)"),
                {"uids": user_ids},
            )
        unit_ids = [v for v in (u1, u2) if v]
        if unit_ids:
            await s_clean.execute(text("DELETE FROM unidades WHERE id = ANY(:uids)"), {"uids": unit_ids})
        est_ids = [v for k, v in ids.items() if k in ("e1_id", "e2_id") and v]
        if est_ids:
            await s_clean.execute(text("DELETE FROM estructuras WHERE id = ANY(:eids)"), {"eids": est_ids})
        await s_clean.commit()


@pytest.mark.asyncio
async def test_pg17_solvencia_condominio_2_emision_verificacion_y_aislamiento() -> None:
    """Valida emisión, verificación pública y aislamiento RLS de solvencia/desglose en condominio_id=2 sobre PG17."""
    pg_url, redis_url = _require_pg_and_redis()
    engine = create_async_engine(pg_url, echo=False, pool_size=10, max_overflow=10)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    redis_conn = aioredis.from_url(redis_url, decode_responses=True)
    assert await redis_conn.ping() is True

    sufijo = uuid.uuid4().hex[:8]
    pw_hash = get_password_hash(f"Pg17Solv!{sufijo}")
    ids: dict[str, int] = {}

    try:
        async with factory() as s:
            s.sync_session.info["tenant_id"] = "1"
            s.sync_session.info["is_superadmin"] = True

            e1 = Estructura(condominio_id=1, nombre=f"Torre-C1-{sufijo}", tipo="TORRE")
            e2 = Estructura(condominio_id=2, nombre=f"Torre-C2-{sufijo}", tipo="TORRE")
            s.add_all([e1, e2])
            await s.flush()

            u1 = Unidad(
                condominio_id=1,
                identificador=f"C1-{sufijo[:6]}",
                estructura_id=e1.id,
                alicuota=Decimal("100.0000"),
            )
            u2 = Unidad(
                condominio_id=2,
                identificador=f"C2-{sufijo[:6]}",
                estructura_id=e2.id,
                alicuota=Decimal("100.0000"),
            )
            s.add_all([u1, u2])
            await s.flush()

            tes1 = Usuario(
                condominio_id=1,
                nombre="Tesorero C1 PG17",
                cedula=f"V-71{sufijo[:6]}",
                correo=f"tes1.pg17.{sufijo}@condo.test",
                telefono="+584147100001",
                password_hash=pw_hash,
                es_activo=True,
                rol="TESORERO",
            )
            tes2 = Usuario(
                condominio_id=2,
                nombre="Tesorero C2 PG17",
                cedula=f"V-72{sufijo[:6]}",
                correo=f"tes2.pg17.{sufijo}@condo.test",
                telefono="+584147200002",
                password_hash=pw_hash,
                es_activo=True,
                rol="TESORERO",
            )
            s.add_all([tes1, tes2])
            await s.flush()

            s.add_all(
                [
                    PuestoEstacionamiento(
                        condominio_id=2,
                        unidad_id=u2.id,
                        codigo="E-C2-01",
                        ubicacion="Sótano PG17 C2",
                        tipo="TECHADO",
                        alicuota_adicional=Decimal("0.0000"),
                        tarifa_fija_usd=Decimal("15.00"),
                        activo=True,
                    ),
                    Maletero(
                        condominio_id=2,
                        unidad_id=u2.id,
                        codigo="M-C2-01",
                        ubicacion="Nivel PG17 C2",
                        alicuota_adicional=Decimal("0.0000"),
                        tarifa_fija_usd=Decimal("5.00"),
                        activo=True,
                    ),
                ]
            )

            rec_c2 = Recibo(
                condominio_id=2,
                unidad_id=u2.id,
                periodo=f"208{int(sufijo[0], 16) % 9}-01",
                monto_usd=Decimal("120.00"),
                monto_pagado_usd=Decimal("120.00"),
                estado="PAGADO",
                bloqueado=True,
            )
            s.add(rec_c2)
            await s.flush()

            s.add(
                ReciboItem(
                    condominio_id=2,
                    recibo_id=rec_c2.id,
                    descripcion="Gasto Común PG17 C2",
                    tipo_item="GASTO_COMUN",
                    monto_usd=Decimal("100.00"),
                )
            )
            await s.commit()

            ids.update(
                {
                    "e1_id": e1.id,
                    "e2_id": e2.id,
                    "u1_id": u1.id,
                    "u2_id": u2.id,
                    "tes1_id": tes1.id,
                    "tes2_id": tes2.id,
                    "rec_c2_id": rec_c2.id,
                }
            )
            u2_identificador = u2.identificador

        async def _override_pg_db() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                session.sync_session.info.setdefault("tenant_id", "")
                yield session

        app.dependency_overrides[get_db] = _override_pg_db
        app.dependency_overrides[get_redis_client] = lambda: redis_conn

        tok1, _, csrf1 = _crear_par_tokens(tes1, sid=f"pg17-c1-{sufijo}")
        tok2, _, csrf2 = _crear_par_tokens(tes2, sid=f"pg17-c2-{sufijo}")

        async with (
            AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://test",
                cookies={"access_token": f"Bearer {tok1}", "csrf_token": csrf1},
            ) as client_c1,
            AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://test",
                cookies={"access_token": f"Bearer {tok2}", "csrf_token": csrf2},
            ) as client_c2,
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_pub,
        ):
            r_c1_desg = await client_c1.get(f"/api/finanzas/recibos/{ids['rec_c2_id']}/desglose")
            assert r_c1_desg.status_code == 404

            r_c1_solv = await client_c1.post(
                f"/api/finanzas/solvencia/{ids['u2_id']}",
                headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf1},
            )
            assert r_c1_solv.status_code == 404

            r_c2_solv = await client_c2.post(
                f"/api/finanzas/solvencia/{ids['u2_id']}",
                headers={"Idempotency-Key": str(uuid.uuid4()), "X-CSRF-Token": csrf2},
            )
            assert r_c2_solv.status_code == 201
            solv_c2 = r_c2_solv.json()
            assert [e["codigo"] for e in solv_c2["estacionamientos"]] == ["E-C2-01"]
            assert [m["codigo"] for m in solv_c2["maleteros"]] == ["M-C2-01"]

            async with factory() as s_chk1:
                s_chk1.sync_session.info["tenant_id"] = "1"
                hidden = (
                    (
                        await s_chk1.execute(
                            select(CertificadoSolvencia).where(CertificadoSolvencia.folio == solv_c2["folio"])
                        )
                    )
                    .scalars()
                    .first()
                )
                assert hidden is None

            async with factory() as s_chk2:
                s_chk2.sync_session.info["tenant_id"] = "2"
                cert_c2 = (
                    await s_chk2.execute(
                        select(CertificadoSolvencia).where(CertificadoSolvencia.folio == solv_c2["folio"])
                    )
                ).scalar_one()
                assert cert_c2.condominio_id == 2

            r_pub = await client_pub.get(
                f"/api/finanzas/solvencia/verificar/{solv_c2['folio']}?sig={solv_c2['firma_hmac']}&condominio_id=2"
            )
            assert r_pub.status_code == 200
            pub_body = r_pub.json()
            assert pub_body["valido"] is True
            assert pub_body["vigente"] is True
            assert pub_body["identificador_unidad"] == u2_identificador
            assert [e["codigo"] for e in pub_body["estacionamientos"]] == ["E-C2-01"]
            assert [m["codigo"] for m in pub_body["maleteros"]] == ["M-C2-01"]

            bad_sig = "0" * len(solv_c2["firma_hmac"])
            r_bad_sig = await client_pub.get(
                f"/api/finanzas/solvencia/verificar/{solv_c2['folio']}?sig={bad_sig}&condominio_id=2"
            )
            assert r_bad_sig.status_code == 400

            async with factory() as s_mora:
                s_mora.sync_session.info["tenant_id"] = "2"
                s_mora.add(
                    Recibo(
                        condominio_id=2,
                        unidad_id=ids["u2_id"],
                        periodo=f"208{int(sufijo[0], 16) % 9}-02",
                        monto_usd=Decimal("50.00"),
                        monto_pagado_usd=Decimal("0.00"),
                        estado="PENDIENTE",
                        bloqueado=False,
                    )
                )
                await s_mora.commit()

            r_mora = await client_pub.get(
                f"/api/finanzas/solvencia/verificar/{solv_c2['folio']}?sig={solv_c2['firma_hmac']}&condominio_id=2"
            )
            assert r_mora.status_code == 200
            mora_body = r_mora.json()
            assert mora_body["valido"] is True
            assert mora_body["vigente"] is False
            assert Decimal(mora_body["deuda_verificada_usd"]) == Decimal("50.00")

        # Verificar que una sesión fresca sigue fail-closed (tenant_id="", is_superadmin=False)
        async for fresh_session in _override_pg_db():
            assert fresh_session.sync_session.info.get("tenant_id") == ""
            assert not fresh_session.sync_session.info.get("is_superadmin")
            leaked = (await fresh_session.execute(select(CertificadoSolvencia))).scalars().all()
            assert leaked == []
            break
    finally:
        app.dependency_overrides.clear()
        if ids:
            await _limpiar_escenario_solvencia_pg17(factory, ids)
        await redis_conn.aclose()
        await engine.dispose()


@pytest.mark.asyncio
async def test_pg17_keydb_sec16_login_2fa_atomico_y_timeout_inactividad() -> None:
    """Prueba unmocked SEC-16 contra PG17 + KeyDB reales: login -> 2FA GETDEL atómico -> keepalive -> idle 401."""
    from src.redis_mfa_session import build_session_idle_key
    from src.security import decode_access_token
    from src.totp_service import compute_totp_code

    pg_url, redis_url = _require_pg_and_redis()
    engine = create_async_engine(pg_url, echo=False, pool_size=10, max_overflow=10)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    redis_conn = aioredis.from_url(redis_url, decode_responses=True)
    sufijo = uuid.uuid4().hex[:8]
    correo = f"sec16.{sufijo}@condo.test"
    clave = "ClaveSeguraSec16!2026"
    user_id = 0

    try:
        async with factory() as s:
            s.sync_session.info["tenant_id"] = "1"
            u = Usuario(
                condominio_id=1,
                nombre="Usuario SEC16 PG17",
                cedula=f"V-16{sufijo[:6]}",
                correo=correo,
                telefono="+584141600000",
                password_hash=get_password_hash(clave),
                es_activo=True,
                rol="PROPIETARIO",
            )
            s.add(u)
            await s.commit()
            await s.refresh(u)
            user_id = u.id

        async def _override_pg_db() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                session.sync_session.info.setdefault("tenant_id", "")
                yield session

        app.dependency_overrides[get_db] = _override_pg_db
        app.dependency_overrides[get_redis_client] = lambda: redis_conn

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r1 = await client.post("/api/auth/login", json={"correo": correo, "password": clave})
            assert r1.status_code == 200
            csrf1 = r1.json()["csrf_token"]

            r_init = await client.post(
                "/api/auth/2fa/iniciar",
                json={"password_actual": clave},
                headers={"X-CSRF-Token": csrf1, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert r_init.status_code == 200
            secret = r_init.json()["secret_manual"]

            r_conf = await client.post(
                "/api/auth/2fa/confirmar",
                json={"codigo": compute_totp_code(secret)},
                headers={"X-CSRF-Token": csrf1, "Idempotency-Key": str(uuid.uuid4())},
            )
            assert r_conf.status_code == 200
            assert len(r_conf.json()["codigos_recuperacion"]) == 8

            r_out = await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf1})
            assert r_out.status_code == 200
            client.cookies.clear()

            # Pre-auth login devuelve challenge_id sin cookies de sesión
            r_pre = await client.post("/api/auth/login", json={"correo": correo, "password": clave})
            assert r_pre.status_code == 200
            assert r_pre.json()["requires_2fa"] is True
            cid = r_pre.json()["challenge_id"]
            assert cid and "access_token" not in r_pre.cookies

            # Carrera concurrente sobre /api/auth/login/2fa: GETDEL real en KeyDB permite exactamente 1 éxito
            code_now = compute_totp_code(secret)
            r_race = await asyncio.gather(
                client.post("/api/auth/login/2fa", json={"challenge_id": cid, "codigo": code_now}),
                client.post("/api/auth/login/2fa", json={"challenge_id": cid, "codigo": code_now}),
            )
            assert sorted(r.status_code for r in r_race) == [200, 401]
            winner = next(r for r in r_race if r.status_code == 200)
            csrf2 = winner.json()["csrf_token"]

            r_ka = await client.post("/api/auth/keepalive", headers={"X-CSRF-Token": csrf2})
            assert r_ka.status_code == 200
            assert r_ka.json()["activo"] is True

            # Simular expiración real en KeyDB de session_idle:{sid} -> 401 inmediato
            access_tok = winner.cookies.get("access_token", "").strip('"').removeprefix("Bearer ").strip()
            sid = str(decode_access_token(access_tok)["sid"])
            assert await redis_conn.delete(build_session_idle_key(sid)) == 1
            r_idle = await client.get("/api/auth/me")
            assert r_idle.status_code == 401
            assert r_idle.json()["detail"] == "Sesión cerrada por inactividad"
    finally:
        app.dependency_overrides.clear()
        if user_id:
            async with factory() as s_del:
                s_del.sync_session.info["disable_runtime_role"] = True
                s_del.sync_session.info["is_superadmin"] = True
                await s_del.execute(text("DELETE FROM usuarios WHERE id = :uid"), {"uid": user_id})
                await s_del.commit()
        await redis_conn.aclose()
        await engine.dispose()


@pytest.mark.asyncio
async def test_pg17_keydb_ws_expiracion_pasiva_ttl_real() -> None:
    """Prueba real unmocked contra PG17 + KeyDB: WS /ws/notificaciones no extiende TTL y cierra 4401 al expirar EX."""
    import contextlib

    from fastapi.testclient import TestClient
    from sqlalchemy.pool import NullPool
    from starlette.websockets import WebSocketDisconnect

    from src.redis_mfa_session import build_session_idle_key
    from src.security import decode_access_token

    pg_url, redis_url = _require_pg_and_redis()
    engine = create_async_engine(pg_url, echo=False, poolclass=NullPool)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    redis_probe = aioredis.from_url(redis_url, decode_responses=True)
    ws_redis_clients: list[aioredis.Redis] = []
    sufijo = uuid.uuid4().hex[:8]
    correo = f"wsidle.{sufijo}@condo.test"
    clave = "ClaveSeguraWsIdle!2026"
    user_id = 0

    try:
        async with factory() as s:
            s.sync_session.info["tenant_id"] = "1"
            u = Usuario(
                condominio_id=1,
                nombre="Usuario WS Idle PG17",
                cedula=f"V-19{sufijo[:6]}",
                correo=correo,
                telefono="+584141900000",
                password_hash=get_password_hash(clave),
                es_activo=True,
                rol="PROPIETARIO",
            )
            s.add(u)
            await s.commit()
            await s.refresh(u)
            user_id = u.id

        async def _override_pg_db() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                session.sync_session.info.setdefault("tenant_id", "")
                yield session

        def _override_ws_redis() -> aioredis.Redis:
            client_loop = aioredis.from_url(redis_url, decode_responses=True)
            ws_redis_clients.append(client_loop)
            return client_loop

        app.dependency_overrides[get_db] = _override_pg_db
        app.dependency_overrides[get_redis_client] = _override_ws_redis

        # 1. Login real contra PG17 + KeyDB -> JWT con idle=True y clave real session_idle:{sid}
        client = TestClient(app)
        r_login = client.post("/api/auth/login", json={"correo": correo, "password": clave})
        assert r_login.status_code == 200
        raw_access = r_login.cookies.get("access_token", "").strip('"').removeprefix("Bearer ").strip()
        payload = decode_access_token(raw_access)
        assert payload.get("idle") is True
        sid = str(payload["sid"])
        idle_key = build_session_idle_key(sid)

        initial_ttl = await redis_probe.ttl(idle_key)
        assert initial_ttl >= 60

        # 2. Acortar TTL real en KeyDB a 2s (sin borrar la clave manualmente)
        assert await redis_probe.expire(idle_key, 2) is True

        # 3. Conectar /ws/notificaciones sobre KeyDB Pub/Sub real; ping/pong NO extiende el TTL
        ws_headers = {"Cookie": f'access_token="Bearer {raw_access}"', "Origin": "http://localhost:8080"}
        with client.websocket_connect("/ws/notificaciones", headers=ws_headers) as ws:
            ws.send_text("ping")
            assert ws.receive_text() == "pong"
            ttl_after_ping = await redis_probe.ttl(idle_key)
            assert 0 < ttl_after_ping <= 2

            # 4. Esperar pasivamente a que KeyDB expire la clave por EX -> cierre automático 4401
            with pytest.raises(WebSocketDisconnect) as exc_live:
                ws.receive_text()
            assert exc_live.value.code == 4401

        assert await redis_probe.get(idle_key) is None

        # 5. Intento de reconexión tras expiración real en KeyDB es rechazado al handshake con 4401
        with pytest.raises(WebSocketDisconnect) as exc_reconn:
            with client.websocket_connect("/ws/notificaciones", headers=ws_headers):
                pass
        assert exc_reconn.value.code == 4401
    finally:
        app.dependency_overrides.clear()
        for rc in ws_redis_clients:
            with contextlib.suppress(Exception):
                await rc.aclose()
        if user_id:
            async with factory() as s_del:
                s_del.sync_session.info["disable_runtime_role"] = True
                s_del.sync_session.info["is_superadmin"] = True
                await s_del.execute(text("DELETE FROM usuarios WHERE id = :uid"), {"uid": user_id})
                await s_del.commit()
        await redis_probe.aclose()
        await engine.dispose()
