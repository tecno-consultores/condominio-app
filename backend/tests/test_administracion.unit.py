# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Pruebas HTTP de integración SQLite FK para el router de administración y Junta LPH."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import timedelta
from decimal import Decimal
from typing import cast

import httpx
import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.future import select

from src.database import get_db
from src.dependencies import get_current_user
from src.main import app
from src.models import ContratoOcupacion, Estructura, Maletero, PuestoEstacionamiento, Unidad, Usuario
from src.redis_client import get_redis_client, reset_local_security_state
from src.security import create_access_token, get_password_hash
from tests._sqlite_helpers import SeededCondoContext, create_sqlite_fk_factory, seed_condo_base


class _FakeAsyncRedis:
    """Stub mínimo en memoria para la dependencia Redis de idempotencia."""

    def __init__(self) -> None:
        self.kv: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.kv.get(key)

    async def set(
        self,
        key: str,
        value: str,
        *,
        nx: bool = False,
        ex: int | None = None,
    ) -> bool:
        del ex
        if nx and key in self.kv:
            return False
        self.kv[key] = value
        return True

    async def delete(self, *keys: str) -> int:
        deleted = 0
        for key in keys:
            if self.kv.pop(key, None) is not None:
                deleted += 1
        return deleted


async def _cargar_usuario(factory: async_sessionmaker[AsyncSession], user_id: int) -> Usuario:
    async with factory() as session:
        return (await session.execute(select(Usuario).where(Usuario.id == user_id))).scalar_one()


async def _crear_usuario_extra(
    factory: async_sessionmaker[AsyncSession],
    *,
    nombre: str,
    cedula: str,
    correo: str,
    rol: str,
    es_activo: bool,
) -> Usuario:
    async with factory() as session:
        user = Usuario(
            condominio_id=1,
            nombre=nombre,
            cedula=cedula,
            correo=correo,
            telefono="+584140009999",
            password_hash=get_password_hash("ClaveReal11X!"),
            es_activo=es_activo,
            rol=rol,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


def _instalar_overrides(
    factory: async_sessionmaker[AsyncSession],
    fake_redis: _FakeAsyncRedis,
    usuario: Usuario | None = None,
) -> None:
    async def _override_db() -> AsyncGenerator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis_client] = lambda: cast(aioredis.Redis, fake_redis)
    if usuario is not None:
        app.dependency_overrides[get_current_user] = lambda: usuario


async def _listar_y_asegurar_rol(
    factory: async_sessionmaker[AsyncSession],
    ctx: SeededCondoContext,
) -> None:
    fake_redis = _FakeAsyncRedis()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
        # 1. Anónimo y no-Junta reciben DTO público sin datos financieros
        try:
            _instalar_overrides(factory, fake_redis, usuario=None)
            resp_anon = await client.get("/api/estructura/unidades")
            assert resp_anon.status_code == 200
            data_anon = resp_anon.json()
            assert len(data_anon) == 2
            assert set(data_anon[0].keys()) == {"id", "identificador", "estructura_id"}

            resp_pag = await client.get("/api/estructura/unidades", params={"limit": 1, "offset": 1})
            assert resp_pag.status_code == 200
            assert [u["identificador"] for u in resp_pag.json()] == ["1-B"]
        finally:
            app.dependency_overrides.clear()

        for uid in (ctx.propietario_id, ctx.inquilino_id, ctx.conserje_id):
            user = await _cargar_usuario(factory, uid)
            try:
                _instalar_overrides(factory, fake_redis, usuario=user)
                resp = await client.get("/api/estructura/unidades")
                assert resp.status_code == 200
                assert "alicuota" not in resp.json()[0]
            finally:
                app.dependency_overrides.clear()

        # 2. Usuario Fantasma inactivo en override cae en DTO público
        fantasma = await _crear_usuario_extra(
            factory,
            nombre="Fantasma",
            cedula="V-90000001",
            correo="fantasma@condo.test",
            rol="FANTASMA",
            es_activo=False,
        )
        try:
            _instalar_overrides(factory, fake_redis, usuario=fantasma)
            resp_fan = await client.get("/api/estructura/unidades")
            assert resp_fan.status_code == 200
            assert "alicuota" not in resp_fan.json()[0]
        finally:
            app.dependency_overrides.clear()

        # 3. Miembros de la Junta reciben DTO completo con alícuota y crédito
        for uid in (ctx.presidente_id, ctx.tesorero_id, ctx.secretario_id, ctx.vocero_id):
            junta_user = await _cargar_usuario(factory, uid)
            try:
                _instalar_overrides(factory, fake_redis, usuario=junta_user)
                resp_junta = await client.get("/api/estructura/unidades")
                assert resp_junta.status_code == 200
                assert "alicuota" in resp_junta.json()[0]
                assert "credito_disponible_usd" in resp_junta.json()[0]
            finally:
                app.dependency_overrides.clear()

        # 4. Miembro de Junta con clave temporal pendiente (debe_cambiar_password=True) recibe DTO público mínimo
        async with factory() as session:
            pres_db = (await session.execute(select(Usuario).where(Usuario.id == ctx.presidente_id))).scalar_one()
            pres_db.debe_cambiar_password = True
            await session.commit()

        pres_temp = await _cargar_usuario(factory, ctx.presidente_id)
        try:
            _instalar_overrides(factory, fake_redis, usuario=pres_temp)
            resp_temp_ov = await client.get("/api/estructura/unidades")
            assert resp_temp_ov.status_code == 200
            assert set(resp_temp_ov.json()[0].keys()) == {"id", "identificador", "estructura_id"}
            assert "alicuota" not in resp_temp_ov.json()[0]
        finally:
            app.dependency_overrides.clear()

        try:
            _instalar_overrides(factory, fake_redis, usuario=None)
            tok_pres_temp = create_access_token(
                data={"sub": pres_temp.correo, "condominio_id": pres_temp.condominio_id},
                expires_delta=timedelta(minutes=5),
            )
            resp_temp_jwt = await client.get(
                "/api/estructura/unidades",
                headers={"Authorization": f"Bearer {tok_pres_temp}"},
            )
            assert resp_temp_jwt.status_code == 200
            assert set(resp_temp_jwt.json()[0].keys()) == {"id", "identificador", "estructura_id"}
            assert "alicuota" not in resp_temp_jwt.json()[0]
        finally:
            app.dependency_overrides.clear()

        async with factory() as session:
            pres_db = (await session.execute(select(Usuario).where(Usuario.id == ctx.presidente_id))).scalar_one()
            pres_db.debe_cambiar_password = False
            await session.commit()


async def test_listar_unidades_visibilidad_junta_vs_publico() -> None:
    """Valida proyección diferencial (UnidadResponse vs UnidadPublicaResponse) y paginación."""
    reset_local_security_state()
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        await _listar_y_asegurar_rol(factory, ctx)
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


async def test_generar_estructura_rbac_idempotencia_y_conflictos() -> None:
    """Prueba POST /api/estructura/generar con RBAC, deduplicación, replay, 409 y 422."""
    reset_local_security_state()
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        fake_redis = _FakeAsyncRedis()
        presidente = await _cargar_usuario(factory, ctx.presidente_id)
        tesorero = await _cargar_usuario(factory, ctx.tesorero_id)
        vice = await _crear_usuario_extra(
            factory,
            nombre="Vera Vice",
            cedula="V-10000099",
            correo="vice@condo.test",
            rol="VICEPRESIDENTE",
            es_activo=True,
        )

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
            # Sin autenticación -> 401
            try:
                _instalar_overrides(factory, fake_redis, usuario=None)
                resp_unauth = await client.post(
                    "/api/estructura/generar",
                    headers={"Idempotency-Key": "est-unauth-001"},
                    json={"nombre": "Torre B", "tipo": "TORRE", "identificadores": ["2-A"]},
                )
                assert resp_unauth.status_code == 401
            finally:
                app.dependency_overrides.clear()

            # Tesorero no autorizado -> 403
            try:
                _instalar_overrides(factory, fake_redis, usuario=tesorero)
                resp_forb = await client.post(
                    "/api/estructura/generar",
                    headers={"Idempotency-Key": "est-forb-001"},
                    json={"nombre": "Torre B", "tipo": "TORRE", "identificadores": ["2-A"]},
                )
                assert resp_forb.status_code == 403
            finally:
                app.dependency_overrides.clear()

            # Presidente crea estructura deduplicando identificadores + replay + conflicto
            payload = {
                "nombre": "Torre Este",
                "tipo": "TORRE",
                "identificadores": ["2-A", "2-B", "2-A", "   "],
            }
            try:
                _instalar_overrides(factory, fake_redis, usuario=presidente)
                resp_no_key = await client.post("/api/estructura/generar", json=payload)
                assert resp_no_key.status_code == 422

                resp_ok = await client.post(
                    "/api/estructura/generar",
                    headers={"Idempotency-Key": "est-create-001"},
                    json=payload,
                )
                assert resp_ok.status_code == 201
                body = resp_ok.json()
                assert body["unidades_creadas"] == 2
                assert [u["identificador"] for u in body["unidades"]] == ["2-A", "2-B"]

                resp_replay = await client.post(
                    "/api/estructura/generar",
                    headers={"Idempotency-Key": "est-create-001"},
                    json=payload,
                )
                assert resp_replay.status_code == 201
                assert resp_replay.headers.get("X-Idempotency-Replayed") == "true"

                resp_diff = await client.post(
                    "/api/estructura/generar",
                    headers={"Idempotency-Key": "est-create-001"},
                    json={"nombre": "Otra", "tipo": "EDIFICIO", "identificadores": ["9-A"]},
                )
                assert resp_diff.status_code == 409

                # Identificador duplicado con existente ("1-A") -> 409 y libera slot
                resp_dup_uni = await client.post(
                    "/api/estructura/generar",
                    headers={"Idempotency-Key": "est-dup-001"},
                    json={"nombre": "Torre Dup", "tipo": "TORRE", "identificadores": ["1-A"]},
                )
                assert resp_dup_uni.status_code == 409

                resp_invalid = await client.post(
                    "/api/estructura/generar",
                    headers={"Idempotency-Key": "est-bad-001"},
                    json={"nombre": "Torre Bad", "tipo": "CASTILLO", "identificadores": []},
                )
                assert resp_invalid.status_code == 422
            finally:
                app.dependency_overrides.clear()

            # Vicepresidente también autorizado; además reusa clave liberada tras 409
            try:
                _instalar_overrides(factory, fake_redis, usuario=vice)
                resp_vice = await client.post(
                    "/api/estructura/generar",
                    headers={"Idempotency-Key": "est-dup-001"},
                    json={"nombre": "Torre Oeste", "tipo": "EDIFICIO", "identificadores": ["3-A"]},
                )
                assert resp_vice.status_code == 201
            finally:
                app.dependency_overrides.clear()

        async with factory() as session:
            estructuras = (await session.execute(select(Estructura))).scalars().all()
            unidades = (await session.execute(select(Unidad))).scalars().all()
            assert len(estructuras) == 3
            assert len(unidades) == 5
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


async def test_listar_usuarios_pendientes_y_asignar_con_historico_lph() -> None:
    """Cubre /usuarios/pendientes, jerarquía directiva, regla propietario LPH e histórico de contratos."""
    reset_local_security_state()
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        fake_redis = _FakeAsyncRedis()
        presidente = await _cargar_usuario(factory, ctx.presidente_id)
        propietario = await _cargar_usuario(factory, ctx.propietario_id)
        inquilino = await _cargar_usuario(factory, ctx.inquilino_id)
        vice = await _crear_usuario_extra(
            factory,
            nombre="Vera Vice",
            cedula="V-10000098",
            correo="vice2@condo.test",
            rol="VICEPRESIDENTE",
            es_activo=True,
        )
        fantasma = await _crear_usuario_extra(
            factory,
            nombre="Lucía Fantasma",
            cedula="V-20000001",
            correo="lucia@condo.test",
            rol="FANTASMA",
            es_activo=False,
        )

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
            # 1. /usuarios/pendientes RBAC y resultados
            try:
                _instalar_overrides(factory, fake_redis, usuario=propietario)
                assert (await client.get("/api/usuarios/pendientes")).status_code == 403
            finally:
                app.dependency_overrides.clear()

            try:
                _instalar_overrides(factory, fake_redis, usuario=vice)
                resp_pend = await client.get("/api/usuarios/pendientes")
                assert resp_pend.status_code == 200
                assert [u["id"] for u in resp_pend.json()] == [fantasma.id]

                # 2. Jerarquía: VICEPRESIDENTE no puede asignar PRESIDENTE ni modificar al PRESIDENTE
                resp_esc = await client.put(
                    f"/api/usuarios/{fantasma.id}/asignar",
                    headers={"Idempotency-Key": "asig-esc-001"},
                    json={"unidad_id": ctx.unidad_a_id, "tipo_ocupante": "PROPIETARIO", "rol": "PRESIDENTE"},
                )
                assert resp_esc.status_code == 403

                resp_mod_pres = await client.put(
                    f"/api/usuarios/{presidente.id}/asignar",
                    headers={"Idempotency-Key": "asig-esc-002"},
                    json={"unidad_id": ctx.unidad_a_id, "tipo_ocupante": "PROPIETARIO", "rol": "VOCERO"},
                )
                assert resp_mod_pres.status_code == 403

                # 404 usuario y unidad inexistentes
                assert (
                    await client.put(
                        "/api/usuarios/99999/asignar",
                        headers={"Idempotency-Key": "asig-404-u"},
                        json={"unidad_id": ctx.unidad_a_id, "tipo_ocupante": "PROPIETARIO", "rol": "PROPIETARIO"},
                    )
                ).status_code == 404
                assert (
                    await client.put(
                        f"/api/usuarios/{fantasma.id}/asignar",
                        headers={"Idempotency-Key": "asig-404-uni"},
                        json={"unidad_id": 99999, "tipo_ocupante": "PROPIETARIO", "rol": "PROPIETARIO"},
                    )
                ).status_code == 404

                # 3. Regla LPH: inquilino sin contrato de propietario activo no puede ocupar cargo Junta
                resp_inq_junta = await client.put(
                    f"/api/usuarios/{inquilino.id}/asignar",
                    headers={"Idempotency-Key": "asig-lph-400"},
                    json={"unidad_id": ctx.unidad_b_id, "tipo_ocupante": "INQUILINO", "rol": "TESORERO"},
                )
                assert resp_inq_junta.status_code == 400

                # 4. Activación de Fantasma como PROPIETARIO en unidad_a
                resp_act = await client.put(
                    f"/api/usuarios/{fantasma.id}/asignar",
                    headers={"Idempotency-Key": "asig-act-001"},
                    json={"unidad_id": ctx.unidad_a_id, "tipo_ocupante": "PROPIETARIO", "rol": "PROPIETARIO"},
                )
                assert resp_act.status_code == 200
                assert resp_act.json()["es_activo"] is True
                assert resp_act.json()["rol"] == "PROPIETARIO"

                # Replay idempotente
                resp_act_replay = await client.put(
                    f"/api/usuarios/{fantasma.id}/asignar",
                    headers={"Idempotency-Key": "asig-act-001"},
                    json={"unidad_id": ctx.unidad_a_id, "tipo_ocupante": "PROPIETARIO", "rol": "PROPIETARIO"},
                )
                assert resp_act_replay.status_code == 200
                assert resp_act_replay.headers.get("X-Idempotency-Replayed") == "true"

                # 5. Usuario con contrato PROPIETARIO activo en unidad_a puede ser VOCERO en unidad_b
                resp_vocero_b = await client.put(
                    f"/api/usuarios/{propietario.id}/asignar",
                    headers={"Idempotency-Key": "asig-prop-b"},
                    json={
                        "unidad_id": ctx.unidad_b_id,
                        "tipo_ocupante": "INQUILINO",
                        "rol": "VOCERO",
                        "puede_votar_asamblea": False,
                    },
                )
                assert resp_vocero_b.status_code == 200
            finally:
                app.dependency_overrides.clear()

            # 6. Presidente reasigna a Fantasma en misma unidad con mismo tipo (reuso) y luego distinto tipo (cierre)
            try:
                _instalar_overrides(factory, fake_redis, usuario=presidente)
                resp_reuso = await client.put(
                    f"/api/usuarios/{fantasma.id}/asignar",
                    headers={"Idempotency-Key": "asig-reuso-001"},
                    json={
                        "unidad_id": ctx.unidad_a_id,
                        "tipo_ocupante": "PROPIETARIO",
                        "rol": "SECRETARIO",
                        "puede_votar_asamblea": False,
                    },
                )
                assert resp_reuso.status_code == 200

                resp_cambio_tipo = await client.put(
                    f"/api/usuarios/{fantasma.id}/asignar",
                    headers={"Idempotency-Key": "asig-tipo-002"},
                    json={"unidad_id": ctx.unidad_a_id, "tipo_ocupante": "INQUILINO", "rol": "INQUILINO"},
                )
                assert resp_cambio_tipo.status_code == 200
            finally:
                app.dependency_overrides.clear()

        async with factory() as session:
            contratos_fan = (
                (
                    await session.execute(
                        select(ContratoOcupacion)
                        .where(ContratoOcupacion.usuario_id == fantasma.id)
                        .order_by(ContratoOcupacion.id.asc())
                    )
                )
                .scalars()
                .all()
            )
            assert len(contratos_fan) == 2
            assert contratos_fan[0].es_activo is False
            assert contratos_fan[0].fecha_fin is not None
            assert contratos_fan[0].tipo_ocupante == "PROPIETARIO"
            assert contratos_fan[1].es_activo is True
            assert contratos_fan[1].tipo_ocupante == "INQUILINO"
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


async def test_junta_cargos_alicuota_y_jwt_real() -> None:
    """Prueba PUT /api/junta/cargos, PUT /api/estructura/unidades/{id}/alicuota y auth JWT real."""
    reset_local_security_state()
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        fake_redis = _FakeAsyncRedis()
        presidente = await _cargar_usuario(factory, ctx.presidente_id)
        tesorero = await _cargar_usuario(factory, ctx.tesorero_id)
        secretario = await _cargar_usuario(factory, ctx.secretario_id)
        fantasma = await _crear_usuario_extra(
            factory,
            nombre="Inactivo",
            cedula="V-30000001",
            correo="inactivo@condo.test",
            rol="FANTASMA",
            es_activo=False,
        )
        vice = await _crear_usuario_extra(
            factory,
            nombre="Vice Test",
            cedula="V-30000002",
            correo="vice3@condo.test",
            rol="VICEPRESIDENTE",
            es_activo=True,
        )

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
            # Solo PRESIDENTE puede asignar cargos de Junta
            try:
                _instalar_overrides(factory, fake_redis, usuario=vice)
                resp_vice_junta = await client.put(
                    "/api/junta/cargos",
                    headers={"Idempotency-Key": "junta-forb-001"},
                    json={"usuario_id": ctx.propietario_id, "cargo": "TESORERO"},
                )
                assert resp_vice_junta.status_code == 403
            finally:
                app.dependency_overrides.clear()

            try:
                _instalar_overrides(factory, fake_redis, usuario=presidente)
                assert (
                    await client.put(
                        "/api/junta/cargos",
                        headers={"Idempotency-Key": "junta-404-001"},
                        json={"usuario_id": 99999, "cargo": "VOCERO"},
                    )
                ).status_code == 404

                assert (
                    await client.put(
                        "/api/junta/cargos",
                        headers={"Idempotency-Key": "junta-400-inact"},
                        json={"usuario_id": fantasma.id, "cargo": "VOCERO"},
                    )
                ).status_code == 400

                assert (
                    await client.put(
                        "/api/junta/cargos",
                        headers={"Idempotency-Key": "junta-400-inq"},
                        json={"usuario_id": ctx.inquilino_id, "cargo": "TESORERO"},
                    )
                ).status_code == 400

                assert (
                    await client.put(
                        "/api/junta/cargos",
                        headers={"Idempotency-Key": "junta-422-cargo"},
                        json={"usuario_id": ctx.propietario_id, "cargo": "CARGO_INEXISTENTE"},
                    )
                ).status_code == 422

                resp_cargo = await client.put(
                    "/api/junta/cargos",
                    headers={"Idempotency-Key": "junta-ok-001"},
                    json={"usuario_id": ctx.propietario_id, "cargo": "TESORERO"},
                )
                assert resp_cargo.status_code == 200
                assert resp_cargo.json()["rol"] == "TESORERO"
            finally:
                app.dependency_overrides.clear()

            # Alícuotas: secretario prohibido (403); tesorero permitido; 404 y 422
            try:
                _instalar_overrides(factory, fake_redis, usuario=secretario)
                assert (
                    await client.put(
                        f"/api/estructura/unidades/{ctx.unidad_a_id}/alicuota",
                        headers={"Idempotency-Key": "alic-forb-001"},
                        json={"alicuota": "50.0000"},
                    )
                ).status_code == 403
            finally:
                app.dependency_overrides.clear()

            try:
                _instalar_overrides(factory, fake_redis, usuario=tesorero)
                assert (
                    await client.put(
                        "/api/estructura/unidades/99999/alicuota",
                        headers={"Idempotency-Key": "alic-404-001"},
                        json={"alicuota": "50.0000"},
                    )
                ).status_code == 404

                assert (
                    await client.put(
                        f"/api/estructura/unidades/{ctx.unidad_a_id}/alicuota",
                        headers={"Idempotency-Key": "alic-422-001"},
                        json={"alicuota": "100.0001"},
                    )
                ).status_code == 422

                resp_alic = await client.put(
                    f"/api/estructura/unidades/{ctx.unidad_a_id}/alicuota",
                    headers={"Idempotency-Key": "alic-ok-001"},
                    json={"alicuota": "55.12349", "cuota_fija_usd": "125.556"},
                )
                assert resp_alic.status_code == 200
                assert Decimal(resp_alic.json()["alicuota"]) == Decimal("55.1235")
                assert Decimal(resp_alic.json()["cuota_fija_usd"]) == Decimal("125.56")

                # Limpiar cuota_fija_usd con None
                resp_clear = await client.put(
                    f"/api/estructura/unidades/{ctx.unidad_a_id}/alicuota",
                    headers={"Idempotency-Key": "alic-ok-002"},
                    json={"alicuota": "60.0000", "cuota_fija_usd": None},
                )
                assert resp_clear.status_code == 200
                assert resp_clear.json()["cuota_fija_usd"] is None
            finally:
                app.dependency_overrides.clear()

            # Validación real de JWT Bearer sin override de get_current_user
            token_tes = create_access_token({"sub": tesorero.correo, "condominio_id": 1, "sid": "sid-real-1"})
            try:
                _instalar_overrides(factory, fake_redis, usuario=None)
                resp_jwt = await client.get(
                    "/api/estructura/unidades",
                    headers={"Authorization": f"Bearer {token_tes}"},
                )
                assert resp_jwt.status_code == 200
                assert "alicuota" in resp_jwt.json()[0]
            finally:
                app.dependency_overrides.clear()
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


async def test_reset_password_temporal_rbac_jerarquia_e_invalidacion_sesiones() -> None:
    """Valida RBAC, jerarquía VP->Presidente, idempotencia e invalidación de sesiones en reset temporal."""
    reset_local_security_state()
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        vp = await _crear_usuario_extra(
            factory,
            nombre="VP Temporal",
            cedula="V-33300001",
            correo="vp-temp@example.com",
            rol="VICEPRESIDENTE",
            es_activo=True,
        )
        presidente = await _cargar_usuario(factory, ctx.presidente_id)
        propietario = await _cargar_usuario(factory, ctx.propietario_id)
        fake_redis = _FakeAsyncRedis()

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Residente no autorizado -> 403
            _instalar_overrides(factory, fake_redis, usuario=propietario)
            res_res = await client.post(
                f"/api/usuarios/{propietario.id}/reset-password-temporal",
                headers={"Idempotency-Key": "tmp-res-0001"},
                json={"password_temporal": "ClaveSeguraTemp123!"},
            )
            assert res_res.status_code == 403

            # 2. Falta Idempotency-Key -> 422
            _instalar_overrides(factory, fake_redis, usuario=presidente)
            res_no_idem = await client.post(
                f"/api/usuarios/{propietario.id}/reset-password-temporal",
                json={"password_temporal": "ClaveSeguraTemp123!"},
            )
            assert res_no_idem.status_code == 422

            # 3. Usuario inexistente -> 404
            res_404 = await client.post(
                "/api/usuarios/999999/reset-password-temporal",
                headers={"Idempotency-Key": "tmp-404-0001"},
                json={"password_temporal": "ClaveSeguraTemp123!"},
            )
            assert res_404.status_code == 404

            # 4. VICEPRESIDENTE no puede resetear al PRESIDENTE -> 403
            _instalar_overrides(factory, fake_redis, usuario=vp)
            res_vp_pres = await client.post(
                f"/api/usuarios/{presidente.id}/reset-password-temporal",
                headers={"Idempotency-Key": "tmp-vp-pres-001"},
                json={"password_temporal": "ClaveSeguraTemp123!"},
            )
            assert res_vp_pres.status_code == 403

            # 5. PRESIDENTE resetea contraseña temporal del PROPIETARIO -> 200 + invalida JWT previo
            token_previo = create_access_token(
                {
                    "sub": propietario.correo,
                    "id": propietario.id,
                    "rol": "PROPIETARIO",
                    "condominio_id": 1,
                    "sid": "sid-prev-temp",
                    "sv": 0,
                }
            )
            _instalar_overrides(factory, fake_redis, usuario=presidente)
            res_ok = await client.post(
                f"/api/usuarios/{propietario.id}/reset-password-temporal",
                headers={"Idempotency-Key": "tmp-ok-0001"},
                json={"password_temporal": "ClaveSeguraTemp123!"},
            )
            assert res_ok.status_code == 200
            body_ok = res_ok.json()
            assert body_ok["usuario_id"] == propietario.id
            assert body_ok["debe_cambiar_password"] is True

            # Sin override de get_current_user, el JWT previo es rechazado con 401
            _instalar_overrides(factory, fake_redis, usuario=None)
            res_old_tok = await client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {token_previo}"},
            )
            assert res_old_tok.status_code == 401

            # Nuevo login con clave temporal funciona y reporta debe_cambiar_password=True
            res_login_tmp = await client.post(
                "/api/auth/login",
                json={"correo": propietario.correo, "password": "ClaveSeguraTemp123!"},
            )
            assert res_login_tmp.status_code == 200
            assert res_login_tmp.json()["debe_cambiar_password"] is True
    finally:
        app.dependency_overrides.clear()
        reset_local_security_state()
        await engine.dispose()


async def _sembrar_segundo_condominio(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as session:
        est2 = Estructura(condominio_id=2, nombre="Torre Dos", tipo="TORRE")
        session.add(est2)
        await session.flush()
        u2 = Unidad(
            condominio_id=2,
            identificador="C2-01",
            estructura_id=est2.id,
            alicuota=Decimal("100.0000"),
            credito_disponible_usd=Decimal("0.00"),
        )
        session.add(u2)
        await session.flush()
        session.add(
            PuestoEstacionamiento(
                condominio_id=2,
                unidad_id=u2.id,
                codigo="E-C2-01",
                ubicacion="Sótano Condo 2",
                tipo="TECHADO",
                alicuota_adicional=Decimal("0.0000"),
                tarifa_fija_usd=Decimal("12.00"),
                activo=True,
            )
        )
        session.add(
            Maletero(
                condominio_id=2,
                unidad_id=u2.id,
                codigo="M-C2-01",
                ubicacion="Depósito Condo 2",
                alicuota_adicional=Decimal("0.0000"),
                tarifa_fija_usd=Decimal("5.00"),
                activo=True,
            )
        )
        await session.commit()
        return u2.id


async def test_complementos_crud_rbac_idempotencia_y_multitenant() -> None:
    """Valida CRUD completo de estacionamientos/maleteros, RBAC, idempotencia y aislamiento cross-tenant."""
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        unidad_condo2_id = await _sembrar_segundo_condominio(factory)
        presidente = await _cargar_usuario(factory, ctx.presidente_id)
        vp = await _crear_usuario_extra(
            factory,
            nombre="VP Complementos",
            cedula="V-44400001",
            correo="vp-comp@example.com",
            rol="VICEPRESIDENTE",
            es_activo=True,
        )
        tesorero = await _cargar_usuario(factory, ctx.tesorero_id)
        propietario = await _cargar_usuario(factory, ctx.propietario_id)
        conserje = await _cargar_usuario(factory, ctx.conserje_id)
        fantasma = await _crear_usuario_extra(
            factory,
            nombre="Fantasma Complementos",
            cedula="V-44400002",
            correo="fantasma-comp@example.com",
            rol="FANTASMA",
            es_activo=False,
        )
        fake_redis = _FakeAsyncRedis()

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # Anónimo -> 401
            _instalar_overrides(factory, fake_redis, usuario=None)
            assert (await client.get("/api/estructura/complementos")).status_code == 401

            # Fantasma -> 403
            _instalar_overrides(factory, fake_redis, usuario=fantasma)
            assert (await client.get("/api/estructura/complementos")).status_code == 403

            # Propietario/Conserje/Tesorero no pueden crear estacionamientos ni maleteros -> 403
            for usuario_no_directiva in (propietario, conserje, tesorero):
                _instalar_overrides(factory, fake_redis, usuario=usuario_no_directiva)
                r_forb = await client.post(
                    "/api/estructura/estacionamientos",
                    headers={"Idempotency-Key": f"est-forb-{usuario_no_directiva.id:04d}"},
                    json={"codigo": "E-FORB", "ubicacion": "Sótano 1"},
                )
                assert r_forb.status_code == 403

            # Falta Idempotency-Key -> 422
            _instalar_overrides(factory, fake_redis, usuario=presidente)
            r_no_idem = await client.post(
                "/api/estructura/estacionamientos",
                json={"codigo": "E-01", "ubicacion": "Sótano 1"},
            )
            assert r_no_idem.status_code == 422

            # Unidad inexistente o de otro condominio -> 404
            r_cross_tenant = await client.post(
                "/api/estructura/estacionamientos",
                headers={"Idempotency-Key": "est-cross-0001"},
                json={"codigo": "E-CROSS", "ubicacion": "Sótano 1", "unidad_id": unidad_condo2_id},
            )
            assert r_cross_tenant.status_code == 404

            # Crear estacionamiento y validar replay idempotente + conflicto payload
            payload_est = {
                "codigo": "E-01",
                "ubicacion": "Sótano 1",
                "tipo": "DOBLE",
                "unidad_id": ctx.unidad_a_id,
                "alicuota_adicional": "0.5000",
                "tarifa_fija_usd": "15.00",
                "activo": True,
            }
            r_est = await client.post(
                "/api/estructura/estacionamientos",
                headers={"Idempotency-Key": "est-create-0001"},
                json=payload_est,
            )
            assert r_est.status_code == 201
            est_data = r_est.json()
            puesto_id = est_data["id"]
            assert est_data["codigo"] == "E-01"
            assert est_data["identificador_unidad"] == "1-A"
            assert Decimal(est_data["tarifa_fija_usd"]) == Decimal("15.00")

            r_est_replay = await client.post(
                "/api/estructura/estacionamientos",
                headers={"Idempotency-Key": "est-create-0001"},
                json=payload_est,
            )
            assert r_est_replay.status_code == 201
            assert r_est_replay.headers.get("X-Idempotency-Replayed") == "true"

            r_est_mismatch = await client.post(
                "/api/estructura/estacionamientos",
                headers={"Idempotency-Key": "est-create-0001"},
                json={**payload_est, "codigo": "E-02"},
            )
            assert r_est_mismatch.status_code == 409

            # Código duplicado case-insensitive en el mismo condominio -> 409
            r_est_dup = await client.post(
                "/api/estructura/estacionamientos",
                headers={"Idempotency-Key": "est-dup-0001"},
                json={**payload_est, "codigo": "e-01"},
            )
            assert r_est_dup.status_code == 409

            # Crear otro puesto con código usado en condominio 2 -> permitido en condominio 1 (aislado)
            r_est_2 = await client.post(
                "/api/estructura/estacionamientos",
                headers={"Idempotency-Key": "est-create-0002"},
                json={"codigo": "E-C2-01", "ubicacion": "PB", "tipo": "DESCUBIERTO", "unidad_id": ctx.unidad_b_id},
            )
            assert r_est_2.status_code == 201

            # Crear maletero -> 201
            r_mal = await client.post(
                "/api/estructura/maleteros",
                headers={"Idempotency-Key": "mal-create-0001"},
                json={
                    "codigo": "M-01",
                    "ubicacion": "Nivel PB",
                    "unidad_id": ctx.unidad_a_id,
                    "alicuota_adicional": "0.2500",
                    "tarifa_fija_usd": "8.00",
                },
            )
            assert r_mal.status_code == 201
            maletero_id = r_mal.json()["id"]
            assert "tipo" not in r_mal.json()

            # Listado Junta sin filtro y con filtro unidad_id (condominio 2 invisible)
            r_list_all = await client.get("/api/estructura/complementos")
            assert r_list_all.status_code == 200
            body_all = r_list_all.json()
            assert [p["codigo"] for p in body_all["puestos_estacionamiento"]] == ["E-01", "E-C2-01"]
            assert [m["codigo"] for m in body_all["maleteros"]] == ["M-01"]

            r_list_b = await client.get(f"/api/estructura/complementos?unidad_id={ctx.unidad_b_id}")
            assert r_list_b.status_code == 200
            assert len(r_list_b.json()["puestos_estacionamiento"]) == 1
            assert r_list_b.json()["maleteros"] == []

            # Propietario solo ve sus unidades asignadas (403 si solicita unidad ajena)
            _instalar_overrides(factory, fake_redis, usuario=propietario)
            r_prop_own = await client.get("/api/estructura/complementos")
            assert r_prop_own.status_code == 200
            assert [p["codigo"] for p in r_prop_own.json()["puestos_estacionamiento"]] == ["E-01"]
            assert [m["codigo"] for m in r_prop_own.json()["maleteros"]] == ["M-01"]
            assert (await client.get(f"/api/estructura/complementos?unidad_id={ctx.unidad_b_id}")).status_code == 403

            # Conserje sin contratos activos obtiene listas vacías cuando omite unidad_id
            _instalar_overrides(factory, fake_redis, usuario=conserje)
            r_cons = await client.get("/api/estructura/complementos")
            assert r_cons.status_code == 200
            assert r_cons.json() == {"puestos_estacionamiento": [], "maleteros": []}

            # VICEPRESIDENTE actualiza parcialmente + desvincula unidad_id=None + limpia tarifa_fija_usd=None
            _instalar_overrides(factory, fake_redis, usuario=vp)
            r_put_est = await client.put(
                f"/api/estructura/estacionamientos/{puesto_id}",
                headers={"Idempotency-Key": "est-put-0001"},
                json={"codigo": "E-01-MOD", "unidad_id": None, "tarifa_fija_usd": None, "tipo": "SIMPLE"},
            )
            assert r_put_est.status_code == 200
            assert r_put_est.json()["codigo"] == "E-01-MOD"
            assert r_put_est.json()["unidad_id"] is None
            assert r_put_est.json()["identificador_unidad"] is None
            assert r_put_est.json()["tarifa_fija_usd"] is None

            r_put_mal = await client.put(
                f"/api/estructura/maleteros/{maletero_id}",
                headers={"Idempotency-Key": "mal-put-0001"},
                json={"ubicacion": "Nivel 2", "activo": False},
            )
            assert r_put_mal.status_code == 200
            assert r_put_mal.json()["ubicacion"] == "Nivel 2"
            assert r_put_mal.json()["activo"] is False

            # PUT sobre ID inexistente o de otro condominio -> 404
            assert (
                await client.put(
                    "/api/estructura/estacionamientos/999999",
                    headers={"Idempotency-Key": "est-put-404"},
                    json={"ubicacion": "X"},
                )
            ).status_code == 404
            assert (
                await client.put(
                    f"/api/estructura/maleteros/{maletero_id}",
                    headers={"Idempotency-Key": "mal-put-null-422"},
                    json={"codigo": None},
                )
            ).status_code == 422

            # DELETE sin Idempotency-Key -> 200 y remueve el registro
            r_del_est = await client.delete(f"/api/estructura/estacionamientos/{puesto_id}")
            assert r_del_est.status_code == 200
            assert r_del_est.json()["deleted"] is True
            assert r_del_est.json()["id"] == puesto_id

            r_del_mal = await client.delete(f"/api/estructura/maleteros/{maletero_id}")
            assert r_del_mal.status_code == 200
            assert r_del_mal.json()["deleted"] is True

            assert (await client.delete(f"/api/estructura/maleteros/{maletero_id}")).status_code == 404

            # Backward-compat: GET /api/estructura/unidades mantiene claves exactas para residente
            _instalar_overrides(factory, fake_redis, usuario=propietario)
            r_uni = await client.get("/api/estructura/unidades")
            assert r_uni.status_code == 200
            assert set(r_uni.json()[0].keys()) == {"id", "identificador", "estructura_id"}

            # IntegrityError en commit hace rollback y devuelve 409
            from unittest.mock import AsyncMock

            from fastapi import HTTPException
            from sqlalchemy.exc import IntegrityError

            from src.complementos_service import _persistir_complemento

            fake_db = AsyncMock()
            fake_db.commit.side_effect = IntegrityError("dup", None, Exception("unique"))
            try:
                await _persistir_complemento(
                    fake_db,
                    PuestoEstacionamiento(condominio_id=1, codigo="E-X", ubicacion="S1"),
                    "Conflicto único",
                )
            except HTTPException as exc_int:
                assert exc_int.status_code == 409
                fake_db.rollback.assert_awaited_once()
            else:  # pragma: no cover
                raise AssertionError("Se esperaba HTTPException 409")
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


async def test_asignar_multi_inmueble_preserva_contratos_y_reemplazo_explicito() -> None:
    """Valida asignación multi-inmueble aditiva, selector /unidad-activa, cambio de tipo en misma unidad y reemplazo."""
    reset_local_security_state()
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        presidente = await _cargar_usuario(factory, ctx.presidente_id)
        residente = await _crear_usuario_extra(
            factory,
            nombre="Multi Unidad",
            cedula="V-55500001",
            correo="multi-unidad@example.com",
            rol="FANTASMA",
            es_activo=False,
        )
        fake_redis = _FakeAsyncRedis()

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            _instalar_overrides(factory, fake_redis, usuario=presidente)
            r_u1 = await client.put(
                f"/api/usuarios/{residente.id}/asignar",
                headers={"Idempotency-Key": "multi-u1-0001"},
                json={"unidad_id": ctx.unidad_a_id, "tipo_ocupante": "PROPIETARIO", "rol": "PROPIETARIO"},
            )
            assert r_u1.status_code == 200

            r_u2 = await client.put(
                f"/api/usuarios/{residente.id}/asignar",
                headers={"Idempotency-Key": "multi-u2-0001"},
                json={"unidad_id": ctx.unidad_b_id, "tipo_ocupante": "PROPIETARIO", "rol": "PROPIETARIO"},
            )
            assert r_u2.status_code == 200

            async with factory() as session:
                res_db = await session.get(Usuario, residente.id)
                assert res_db is not None
                assert res_db.unidad_activa_id == ctx.unidad_a_id
                contratos = list(
                    (
                        await session.execute(
                            select(ContratoOcupacion)
                            .where(ContratoOcupacion.usuario_id == residente.id)
                            .order_by(ContratoOcupacion.id.asc())
                        )
                    )
                    .scalars()
                    .all()
                )
                assert len(contratos) == 2
                assert all(c.es_activo and c.fecha_fin is None for c in contratos)
                assert all(c.puede_votar_asamblea is True for c in contratos)
                assert {c.unidad_id for c in contratos} == {ctx.unidad_a_id, ctx.unidad_b_id}

            # Verificar GET /api/auth/me y cambio bidireccional en PUT /api/auth/unidad-activa
            token_res = create_access_token(
                {
                    "sub": residente.correo,
                    "id": residente.id,
                    "rol": "PROPIETARIO",
                    "condominio_id": 1,
                    "sid": "sid-multi-1",
                    "sv": 0,
                }
            )
            app.dependency_overrides.clear()
            _instalar_overrides(factory, fake_redis, usuario=None)
            r_me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_res}"})
            assert r_me.status_code == 200
            csrf_res = r_me.headers["X-CSRF-Token"]
            me_json = r_me.json()
            assert me_json["unidad_activa_id"] == ctx.unidad_a_id
            assert {u["id"] for u in me_json["unidades_ocupadas"]} == {ctx.unidad_a_id, ctx.unidad_b_id}

            r_sw_b = await client.put(
                "/api/auth/unidad-activa",
                headers={
                    "Authorization": f"Bearer {token_res}",
                    "X-CSRF-Token": csrf_res,
                    "Idempotency-Key": "sw-u-b-0001",
                },
                json={"unidad_id": ctx.unidad_b_id},
            )
            assert r_sw_b.status_code == 200, r_sw_b.text
            assert r_sw_b.json()["unidad_activa_id"] == ctx.unidad_b_id

            r_sw_a = await client.put(
                "/api/auth/unidad-activa",
                headers={
                    "Authorization": f"Bearer {token_res}",
                    "X-CSRF-Token": csrf_res,
                    "Idempotency-Key": "sw-u-a-0001",
                },
                json={"unidad_id": ctx.unidad_a_id},
            )
            assert r_sw_a.status_code == 200
            assert r_sw_a.json()["unidad_activa_id"] == ctx.unidad_a_id

            r_sw_b2 = await client.put(
                "/api/auth/unidad-activa",
                headers={
                    "Authorization": f"Bearer {token_res}",
                    "X-CSRF-Token": csrf_res,
                    "Idempotency-Key": "sw-u-b-0002",
                },
                json={"unidad_id": ctx.unidad_b_id},
            )
            assert r_sw_b2.status_code == 200
            assert r_sw_b2.json()["unidad_activa_id"] == ctx.unidad_b_id
            client.cookies.clear()

            # Cambio de tipo en unidad_a cierra solo el contrato de unidad_a y preserva unidad_b
            _instalar_overrides(factory, fake_redis, usuario=presidente)
            r_same_unit = await client.put(
                f"/api/usuarios/{residente.id}/asignar",
                headers={"Idempotency-Key": "multi-same-0001"},
                json={"unidad_id": ctx.unidad_a_id, "tipo_ocupante": "INQUILINO", "rol": "PROPIETARIO"},
            )
            assert r_same_unit.status_code == 200

            async with factory() as session:
                contratos_post = list(
                    (
                        await session.execute(
                            select(ContratoOcupacion)
                            .where(ContratoOcupacion.usuario_id == residente.id)
                            .order_by(ContratoOcupacion.id.asc())
                        )
                    )
                    .scalars()
                    .all()
                )
                activos = [c for c in contratos_post if c.es_activo and c.fecha_fin is None]
                cerrados = [c for c in contratos_post if not c.es_activo and c.fecha_fin is not None]
                assert len(cerrados) == 1 and cerrados[0].unidad_id == ctx.unidad_a_id
                fecha_cierre_orig = cerrados[0].fecha_fin
                assert {(c.unidad_id, c.tipo_ocupante, c.puede_votar_asamblea) for c in activos} == {
                    (ctx.unidad_a_id, "INQUILINO", False),
                    (ctx.unidad_b_id, "PROPIETARIO", True),
                }

            # Valor no estricto para reemplazar_contratos -> 422
            r_nonstrict = await client.put(
                f"/api/usuarios/{residente.id}/asignar",
                headers={"Idempotency-Key": "multi-422-0001"},
                json={
                    "unidad_id": ctx.unidad_a_id,
                    "tipo_ocupante": "PROPIETARIO",
                    "rol": "PROPIETARIO",
                    "reemplazar_contratos": "true",
                },
            )
            assert r_nonstrict.status_code == 422

            # reemplazar_contratos=True + INQUILINO + cargo Junta -> 400 (cierra PROPIETARIO en unidad_b)
            r_junta_block = await client.put(
                f"/api/usuarios/{residente.id}/asignar",
                headers={"Idempotency-Key": "multi-400-junta"},
                json={
                    "unidad_id": ctx.unidad_a_id,
                    "tipo_ocupante": "INQUILINO",
                    "rol": "VOCERO",
                    "reemplazar_contratos": True,
                },
            )
            assert r_junta_block.status_code == 400

            # reemplazar_contratos=True cierra contratos activos en otras unidades y actualiza unidad_activa_id
            # Además, un contrato inactivo previo (es_activo=False, fecha_fin=None) en otra unidad no recibe fecha_fin
            async with factory() as session:
                session.add(
                    ContratoOcupacion(
                        condominio_id=1,
                        usuario_id=residente.id,
                        unidad_id=ctx.unidad_b_id,
                        tipo_ocupante="PROPIETARIO",
                        es_activo=False,
                        puede_votar_asamblea=False,
                    )
                )
                await session.commit()

            r_replace = await client.put(
                f"/api/usuarios/{residente.id}/asignar",
                headers={"Idempotency-Key": "multi-replace-0001"},
                json={
                    "unidad_id": ctx.unidad_a_id,
                    "tipo_ocupante": "PROPIETARIO",
                    "rol": "PRESIDENTE",
                    "puede_votar_asamblea": False,
                    "reemplazar_contratos": True,
                },
            )
            assert r_replace.status_code == 200

            async with factory() as session:
                res_final = await session.get(Usuario, residente.id)
                assert res_final is not None
                assert res_final.unidad_activa_id == ctx.unidad_a_id
                assert res_final.rol == "PRESIDENTE"
                contratos_final = list(
                    (
                        await session.execute(
                            select(ContratoOcupacion)
                            .where(ContratoOcupacion.usuario_id == residente.id)
                            .order_by(ContratoOcupacion.id.asc())
                        )
                    )
                    .scalars()
                    .all()
                )
                activos_final = [c for c in contratos_final if c.es_activo and c.fecha_fin is None]
                assert len(activos_final) == 1
                assert activos_final[0].unidad_id == ctx.unidad_a_id
                assert activos_final[0].tipo_ocupante == "PROPIETARIO"
                assert activos_final[0].puede_votar_asamblea is False
                assert contratos_final[0].fecha_fin == fecha_cierre_orig
                inactivos_b = [
                    c
                    for c in contratos_final
                    if c.unidad_id == ctx.unidad_b_id and not c.es_activo and c.fecha_fin is None
                ]
                assert len(inactivos_b) == 1
    finally:
        app.dependency_overrides.clear()
        reset_local_security_state()
        await engine.dispose()


async def test_asignar_y_reset_password_temporal_aislamiento_multitenant() -> None:
    """Valida que asignar y reset-password-temporal retornen 404 ante objetivos o unidades de otro condominio."""
    reset_local_security_state()
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        unidad_condo2_id = await _sembrar_segundo_condominio(factory)
        async with factory() as session:
            usuario_condo2 = Usuario(
                condominio_id=2,
                nombre="Vecino Condo 2",
                cedula="V-66600001",
                correo="vecino-c2@example.com",
                telefono="+584140006666",
                password_hash=get_password_hash("ClaveReal11X!"),
                es_activo=True,
                rol="PROPIETARIO",
            )
            session.add(usuario_condo2)
            await session.commit()
            await session.refresh(usuario_condo2)

        presidente = await _cargar_usuario(factory, ctx.presidente_id)
        fake_redis = _FakeAsyncRedis()

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            _instalar_overrides(factory, fake_redis, usuario=presidente)
            r_cross_user = await client.put(
                f"/api/usuarios/{usuario_condo2.id}/asignar",
                headers={"Idempotency-Key": "cross-asig-user-01"},
                json={"unidad_id": ctx.unidad_a_id, "tipo_ocupante": "PROPIETARIO", "rol": "PROPIETARIO"},
            )
            assert r_cross_user.status_code == 404

            r_cross_unit = await client.put(
                f"/api/usuarios/{ctx.propietario_id}/asignar",
                headers={"Idempotency-Key": "cross-asig-unit-01"},
                json={"unidad_id": unidad_condo2_id, "tipo_ocupante": "PROPIETARIO", "rol": "PROPIETARIO"},
            )
            assert r_cross_unit.status_code == 404

            r_cross_reset = await client.post(
                f"/api/usuarios/{usuario_condo2.id}/reset-password-temporal",
                headers={"Idempotency-Key": "cross-reset-01"},
                json={"password_temporal": "ClaveSeguraTemp123!"},
            )
            assert r_cross_reset.status_code == 404

        async with factory() as session:
            u2_check = await session.get(Usuario, usuario_condo2.id)
            assert u2_check is not None
            assert u2_check.debe_cambiar_password is False
    finally:
        app.dependency_overrides.clear()
        reset_local_security_state()
        await engine.dispose()


async def test_listar_usuarios_activos_rbac_y_autenticacion() -> None:
    """Valida autenticación (401), RBAC (403/200) y rutas reales JWT Bearer/cookie en GET /api/usuarios/activos."""
    reset_local_security_state()
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        vice = await _crear_usuario_extra(
            factory,
            nombre="VP Activos",
            cedula="V-77700001",
            correo="vp-activos@example.com",
            rol="VICEPRESIDENTE",
            es_activo=True,
        )
        fantasma = await _crear_usuario_extra(
            factory,
            nombre="Fantasma Inactivo",
            cedula="V-77700002",
            correo="fantasma-act@example.com",
            rol="FANTASMA",
            es_activo=False,
        )
        prop_inactivo = await _crear_usuario_extra(
            factory,
            nombre="Propietario Inactivo",
            cedula="V-77700003",
            correo="prop-inactivo@example.com",
            rol="PROPIETARIO",
            es_activo=False,
        )
        presidente = await _cargar_usuario(factory, ctx.presidente_id)
        fake_redis = _FakeAsyncRedis()

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # 1) 401 sin credenciales, JWT inválido y JWT expirado (Bearer + cookie)
            _instalar_overrides(factory, fake_redis, usuario=None)
            r_unauth = await client.get("/api/usuarios/activos")
            assert r_unauth.status_code == 401

            r_bad_bearer = await client.get(
                "/api/usuarios/activos",
                headers={"Authorization": "Bearer token-jwt-invalido"},
            )
            assert r_bad_bearer.status_code == 401

            token_expirado = create_access_token(
                {"sub": presidente.correo, "condominio_id": 1, "sid": "sid-exp-1"},
                expires_delta=timedelta(minutes=-5),
            )
            r_exp_bearer = await client.get(
                "/api/usuarios/activos",
                headers={"Authorization": f"Bearer {token_expirado}"},
            )
            assert r_exp_bearer.status_code == 401

            r_exp_cookie = await client.get(
                "/api/usuarios/activos",
                headers={"Cookie": f"access_token={token_expirado}"},
            )
            assert r_exp_cookie.status_code == 401

            # 2) 403 para roles activos fuera de _ROLES_DIRECTIVA
            for uid in (
                ctx.tesorero_id,
                ctx.secretario_id,
                ctx.vocero_id,
                ctx.conserje_id,
                ctx.propietario_id,
                ctx.inquilino_id,
            ):
                rol_user = await _cargar_usuario(factory, uid)
                _instalar_overrides(factory, fake_redis, usuario=rol_user)
                r_denegado = await client.get("/api/usuarios/activos")
                assert r_denegado.status_code == 403

            # 3) 403 para FANTASMA e inactivo via JWT Bearer y cookie real (sin override get_current_user)
            app.dependency_overrides.clear()
            _instalar_overrides(factory, fake_redis, usuario=None)
            for usuario_inactivo in (fantasma, prop_inactivo):
                tok = create_access_token(
                    {"sub": usuario_inactivo.correo, "condominio_id": 1, "sid": f"sid-{usuario_inactivo.id}"}
                )
                r_bearer = await client.get(
                    "/api/usuarios/activos",
                    headers={"Authorization": f"Bearer {tok}"},
                )
                assert r_bearer.status_code == 403

                r_cookie = await client.get(
                    "/api/usuarios/activos",
                    headers={"Cookie": f"access_token={tok}"},
                )
                assert r_cookie.status_code == 403

            # 4) 200 para PRESIDENTE (Bearer real) y VICEPRESIDENTE (cookie real access_token)
            tok_pres = create_access_token({"sub": presidente.correo, "condominio_id": 1, "sid": "sid-pres-1"})
            r_pres = await client.get(
                "/api/usuarios/activos",
                headers={"Authorization": f"Bearer {tok_pres}"},
            )
            assert r_pres.status_code == 200

            tok_vp = create_access_token({"sub": vice.correo, "condominio_id": 1, "sid": "sid-vp-1"})
            r_vp = await client.get(
                "/api/usuarios/activos",
                headers={"Cookie": f"access_token={tok_vp}"},
            )
            assert r_vp.status_code == 200
    finally:
        app.dependency_overrides.clear()
        reset_local_security_state()
        await engine.dispose()


async def test_listar_usuarios_activos_filtrado_orden_paginacion_y_schema() -> None:
    """Valida filtrado de activos/no-fantasma, orden id.asc(), DTO UsuarioResponse, paginación y límites 422."""
    reset_local_security_state()
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        vice = await _crear_usuario_extra(
            factory,
            nombre="VP Activos Orden",
            cedula="V-88800001",
            correo="vp-orden@example.com",
            rol="VICEPRESIDENTE",
            es_activo=True,
        )
        fantasma_inactivo = await _crear_usuario_extra(
            factory,
            nombre="Fantasma Normal",
            cedula="V-88800002",
            correo="fantasma-inactivo@example.com",
            rol="FANTASMA",
            es_activo=False,
        )
        prop_desactivado = await _crear_usuario_extra(
            factory,
            nombre="Residente Desactivado",
            cedula="V-88800003",
            correo="prop-desact@example.com",
            rol="PROPIETARIO",
            es_activo=False,
        )
        fantasma_anomalo = await _crear_usuario_extra(
            factory,
            nombre="Fantasma Anómalo Activo",
            cedula="V-88800004",
            correo="fantasma-anomalo@example.com",
            rol="FANTASMA",
            es_activo=True,
        )
        presidente = await _cargar_usuario(factory, ctx.presidente_id)
        fake_redis = _FakeAsyncRedis()

        expected_active_ids = sorted(
            [
                ctx.presidente_id,
                ctx.tesorero_id,
                ctx.secretario_id,
                ctx.vocero_id,
                ctx.conserje_id,
                ctx.propietario_id,
                ctx.inquilino_id,
                vice.id,
            ]
        )
        excluded_ids = {fantasma_inactivo.id, prop_desactivado.id, fantasma_anomalo.id}

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            _instalar_overrides(factory, fake_redis, usuario=presidente)
            resp = await client.get("/api/usuarios/activos")
            assert resp.status_code == 200
            items = resp.json()
            assert len(items) == 8

            returned_ids = [item["id"] for item in items]
            assert returned_ids == sorted(returned_ids)
            assert returned_ids == expected_active_ids
            assert ctx.presidente_id in returned_ids
            assert excluded_ids.isdisjoint(set(returned_ids))

            expected_keys = {"id", "nombre", "cedula", "correo", "telefono", "es_activo", "rol", "totp_enabled"}
            for item in items:
                assert set(item.keys()) == expected_keys
                assert item["es_activo"] is True
                assert item["rol"] != "FANTASMA"
                assert "password_hash" not in item
                assert "condominio_id" not in item
                assert "debe_cambiar_password" not in item

            # Paginación determinista
            r_page = await client.get("/api/usuarios/activos", params={"limit": 2, "offset": 1})
            assert r_page.status_code == 200
            assert [u["id"] for u in r_page.json()] == expected_active_ids[1:3]

            # Validación 422 de query params
            for invalid_params in ({"limit": 0}, {"limit": 101}, {"offset": -1}):
                r_bad = await client.get("/api/usuarios/activos", params=invalid_params)
                assert r_bad.status_code == 422
    finally:
        app.dependency_overrides.clear()
        reset_local_security_state()
        await engine.dispose()


async def test_listar_usuarios_activos_aislamiento_multitenant() -> None:
    """Valida aislamiento estricto multi-tenant entre Condo 1 y Condo 2 en GET /api/usuarios/activos."""
    reset_local_security_state()
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        await _sembrar_segundo_condominio(factory)
        async with factory() as session:
            pres_c2 = Usuario(
                condominio_id=2,
                nombre="Presidente Condo 2",
                cedula="V-99900001",
                correo="pres-c2@example.com",
                telefono="+584140009901",
                password_hash=get_password_hash("ClaveSegura123!"),
                es_activo=True,
                rol="PRESIDENTE",
            )
            prop_c2 = Usuario(
                condominio_id=2,
                nombre="Propietario Condo 2",
                cedula="V-99900002",
                correo="prop-c2@example.com",
                telefono="+584140009902",
                password_hash=get_password_hash("ClaveSegura123!"),
                es_activo=True,
                rol="PROPIETARIO",
            )
            session.add_all([pres_c2, prop_c2])
            await session.commit()
            await session.refresh(pres_c2)
            await session.refresh(prop_c2)

        condo1_ids = {
            ctx.presidente_id,
            ctx.tesorero_id,
            ctx.secretario_id,
            ctx.vocero_id,
            ctx.conserje_id,
            ctx.propietario_id,
            ctx.inquilino_id,
        }
        condo2_ids = {pres_c2.id, prop_c2.id}
        presidente_c1 = await _cargar_usuario(factory, ctx.presidente_id)
        fake_redis = _FakeAsyncRedis()

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # 1) Presidente Condo 1 no ve ningún usuario de Condo 2
            _instalar_overrides(factory, fake_redis, usuario=presidente_c1)
            r_c1 = await client.get("/api/usuarios/activos")
            assert r_c1.status_code == 200
            ids_c1 = {u["id"] for u in r_c1.json()}
            assert ids_c1 == condo1_ids
            assert ids_c1.isdisjoint(condo2_ids)

            # 2) Presidente Condo 2 autenticado por JWT real ve solo usuarios activos de Condo 2
            app.dependency_overrides.clear()
            _instalar_overrides(factory, fake_redis, usuario=None)
            tok_c2 = create_access_token({"sub": pres_c2.correo, "condominio_id": 2, "sid": "sid-pres-c2"})
            r_c2 = await client.get(
                "/api/usuarios/activos",
                headers={"Authorization": f"Bearer {tok_c2}"},
            )
            assert r_c2.status_code == 200
            ids_c2 = {u["id"] for u in r_c2.json()}
            assert ids_c2 == condo2_ids
            assert ids_c2.isdisjoint(condo1_ids)
    finally:
        app.dependency_overrides.clear()
        reset_local_security_state()
        await engine.dispose()


async def test_complementos_service_fronteras_y_errores_exactos() -> None:
    """Cubre fronteras de complementos_service (sin unidades, códigos duplicados al actualizar, 404/403 exactos)."""
    from types import SimpleNamespace

    import pytest
    from fastapi import HTTPException

    from src import complementos_service as cs
    from src.schemas import (
        MaleteroCreate,
        MaleteroUpdate,
        PuestoEstacionamientoCreate,
        PuestoEstacionamientoUpdate,
    )

    reset_local_security_state()
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        assert cs.resolver_condominio_id(cast(Usuario, SimpleNamespace(condominio_id=None))) == 1
        assert cs.resolver_condominio_id(cast(Usuario, SimpleNamespace(condominio_id=3))) == 3

        async with factory() as session:
            # Listado vacío de complementos (unidad_ids vacío) + _resolver_identificador_unidad(None / inexistente)
            pres = await _cargar_usuario(factory, ctx.presidente_id)
            vacio = await cs.listar_complementos_para_usuario(session, pres, True, None)
            assert vacio.puestos_estacionamiento == []
            assert vacio.maleteros == []
            assert await cs._resolver_identificador_unidad(session, 1, None) is None
            assert await cs._resolver_identificador_unidad(session, 1, 999999) is None

            # Acceso prohibido a unidad ajena con mensaje exacto
            prop = await _cargar_usuario(factory, ctx.propietario_id)
            with pytest.raises(HTTPException) as exc_forb:
                await cs.listar_complementos_para_usuario(session, prop, False, ctx.unidad_b_id)
            assert exc_forb.value.status_code == 403
            assert exc_forb.value.detail == "No tiene autorización para consultar complementos de esta unidad."

            # Crear puesto sin unidad y otro con unidad -> actualizar unidad, tipo, alicuota, conflicto código
            with pytest.raises(HTTPException) as exc_no_uni:
                await cs.crear_puesto_service(
                    session, 1, PuestoEstacionamientoCreate(codigo="E-BAD", ubicacion="S1", unidad_id=999999)
                )
            assert exc_no_uni.value.status_code == 404
            assert exc_no_uni.value.detail == "Unidad no encontrada en el condominio."

            p1 = await cs.crear_puesto_service(
                session, 1, PuestoEstacionamientoCreate(codigo="E-10", ubicacion="S1", unidad_id=None)
            )
            assert p1.unidad_id is None and p1.identificador_unidad is None
            p2 = await cs.crear_puesto_service(
                session, 1, PuestoEstacionamientoCreate(codigo="E-20", ubicacion="S1", unidad_id=ctx.unidad_a_id)
            )
            assert p2.identificador_unidad == "1-A"

            # Actualizar código al mismo (case-insensitive) funciona; al código de p2 falla 409; asignar unidad funciona
            p1_same = await cs.actualizar_puesto_service(
                session,
                1,
                p1.id,
                PuestoEstacionamientoUpdate(
                    codigo="e-10",
                    unidad_id=ctx.unidad_b_id,
                    tipo="DESCUBIERTO",
                    alicuota_adicional=Decimal("0.75"),
                    tarifa_fija_usd=Decimal("12.3"),
                    activo=False,
                ),
            )
            assert p1_same.codigo == "e-10"
            assert p1_same.identificador_unidad == "1-B"
            assert p1_same.tipo == "DESCUBIERTO"
            assert p1_same.alicuota_adicional == Decimal("0.7500")
            assert p1_same.tarifa_fija_usd == Decimal("12.30")
            assert p1_same.activo is False

            with pytest.raises(HTTPException) as exc_dup_upd:
                await cs.actualizar_puesto_service(session, 1, p1.id, PuestoEstacionamientoUpdate(codigo="E-20"))
            assert exc_dup_upd.value.status_code == 409
            assert "E-20" in str(exc_dup_upd.value.detail)

            with pytest.raises(HTTPException) as exc_404_p:
                await cs.actualizar_puesto_service(session, 1, 999999, PuestoEstacionamientoUpdate(ubicacion="X"))
            assert exc_404_p.value.status_code == 404
            assert exc_404_p.value.detail == "Puesto de estacionamiento no encontrado."

            # Maleteros: crear sin unidad, actualizar código/unidad/duplicado y 404
            m1 = await cs.crear_maletero_service(
                session, 1, MaleteroCreate(codigo="M-10", ubicacion="PB", unidad_id=None)
            )
            assert m1.identificador_unidad is None
            m2 = await cs.crear_maletero_service(
                session, 1, MaleteroCreate(codigo="M-20", ubicacion="PB", unidad_id=ctx.unidad_a_id)
            )
            assert m2.identificador_unidad == "1-A"

            m1_upd = await cs.actualizar_maletero_service(
                session,
                1,
                m1.id,
                MaleteroUpdate(codigo="M-10-NEW", unidad_id=ctx.unidad_b_id, alicuota_adicional=Decimal("0.2")),
            )
            assert m1_upd.codigo == "M-10-NEW"
            assert m1_upd.identificador_unidad == "1-B"
            assert m1_upd.alicuota_adicional == Decimal("0.2000")

            with pytest.raises(HTTPException) as exc_dup_m:
                await cs.actualizar_maletero_service(session, 1, m1.id, MaleteroUpdate(codigo="m-20"))
            assert exc_dup_m.value.status_code == 409

            with pytest.raises(HTTPException) as exc_404_m:
                await cs.eliminar_maletero_service(session, 1, 999999)
            assert exc_404_m.value.status_code == 404
            assert exc_404_m.value.detail == "Maletero no encontrado."
    finally:
        app.dependency_overrides.clear()
        reset_local_security_state()
        await engine.dispose()
