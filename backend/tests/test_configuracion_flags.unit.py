# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Pruebas unitarias e integración SQLite para Feature Flags (9 módulos) y Estructura/Mapa (Hito 28)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src import configuracion_service as cs
from src.database import get_db
from src.dependencies import get_current_user
from src.main import app
from src.models import ConfiguracionCondominio, Estructura, Incidencia, PaqueteRecibido, Unidad, Usuario
from src.realtime_pubsub import register_local_subscriber, reset_local_pubsub_state, unregister_local_subscriber
from src.redis_client import get_redis_client
from src.schemas import ConfiguracionCondominioUpdateRequest, FuncionesActivasSchema
from tests._sqlite_helpers import create_sqlite_fk_factory, seed_condo_base


def _idem() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def _make_redis_mock() -> AsyncMock:
    store: dict[str, str] = {}
    mock = AsyncMock()

    async def _get(key: str) -> str | None:
        return store.get(key)

    async def _setex(key: str, _ttl: int, value: str) -> bool:
        store[key] = value
        return True

    async def _set(key: str, value: str, nx: bool = False, ex: int | None = None) -> bool:
        _ = ex
        if nx and key in store:
            return False
        store[key] = value
        return True

    async def _delete(*keys: str) -> int:
        removed = 0
        for key in keys:
            if key in store:
                del store[key]
                removed += 1
        return removed

    mock.get.side_effect = _get
    mock.setex.side_effect = _setex
    mock.set.side_effect = _set
    mock.delete.side_effect = _delete
    mock.publish = AsyncMock(return_value=1)
    mock._store = store
    return mock


def _setup_overrides(factory: async_sessionmaker[AsyncSession], usuario: Usuario, redis_mock: Any) -> None:
    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = lambda: usuario
    app.dependency_overrides[get_redis_client] = lambda: redis_mock


def test_configuracion_helpers_puros_y_catalogo() -> None:
    """Cubre constantes, claves, parser JSON, serializador y validación de feature flag desconocido."""
    assert cs.FEATURE_FLAGS_CATALOGO == (
        "paqueteria_garita",
        "pases_visita_qr",
        "areas_sociales",
        "cartas_consulta",
        "galeria_voceros",
        "tareas_conserjeria",
        "bitacora_actas",
        "incidencias",
        "complementos_estacionamiento_maletero",
    )
    assert len(cs.FEATURE_FLAGS_CATALOGO) == 9
    assert cs.DEFAULT_FEATURE_FLAGS == {k: True for k in cs.FEATURE_FLAGS_CATALOGO}
    assert cs.DEFAULT_TIMEOUT_ADMIN_MIN == 15
    assert cs.DEFAULT_TIMEOUT_RESIDENTE_MIN == 30
    assert cs.CONFIG_CACHE_TTL_SECONDS == 300
    assert cs.build_config_cache_key(7) == "condo:config:7"

    # parse_funciones_json tolerante a vacíos, malformados, tipos no-dict y valores no-bool
    assert cs.parse_funciones_json(None) == cs.DEFAULT_FEATURE_FLAGS
    assert cs.parse_funciones_json("") == cs.DEFAULT_FEATURE_FLAGS
    assert cs.parse_funciones_json("{no-json") == cs.DEFAULT_FEATURE_FLAGS
    assert cs.parse_funciones_json('["lista"]') == cs.DEFAULT_FEATURE_FLAGS
    parsed = cs.parse_funciones_json(
        '{"incidencias": false, "areas_sociales": "no-bool", "desconocido": false, "paqueteria_garita": true}'
    )
    assert parsed["incidencias"] is False
    assert parsed["areas_sociales"] is True
    assert parsed["paqueteria_garita"] is True
    assert "desconocido" not in parsed

    serial = cs.serialize_funciones_json({"incidencias": False})
    assert '"incidencias":false' in serial
    assert '"paqueteria_garita":true' in serial

    # _decodificar_cache_payload y _resolver_condo_usuario
    assert cs._decodificar_cache_payload(123) is None
    assert cs._decodificar_cache_payload(b"{invalid") is None
    valid_bytes = cs._config_default(3).model_dump_json().encode("utf-8")
    decoded = cs._decodificar_cache_payload(valid_bytes)
    assert decoded is not None and decoded.condominio_id == 3

    user_ok = Usuario(nombre="A", cedula="V-1", correo="a@t.com", telefono="1", password_hash="x", condominio_id=4)
    assert cs._resolver_condo_usuario(user_ok) == 4
    user_bad_bool = Usuario(nombre="A", cedula="V-2", correo="b@t.com", telefono="1", password_hash="x")
    user_bad_bool.condominio_id = True  # type: ignore[assignment]
    assert cs._resolver_condo_usuario(user_bad_bool) == 1
    user_zero = Usuario(nombre="A", cedula="V-3", correo="c@t.com", telefono="1", password_hash="x", condominio_id=0)
    assert cs._resolver_condo_usuario(user_zero) == 1

    with pytest.raises(ValueError, match=r"^Feature flag desconocido: modulo_inexistente$"):
        cs.exigir_funcion_activa("modulo_inexistente")


@pytest.mark.asyncio
async def test_configuracion_service_cache_resiliencia_y_errores_keydb() -> None:
    """Verifica caché hit/miss, resiliencia ante caídas KeyDB y rechazo de flag desconocido."""
    engine, factory = await create_sqlite_fk_factory()
    try:
        broken_redis = AsyncMock()
        broken_redis.get.side_effect = RedisError("offline")
        broken_redis.setex.side_effect = OSError("offline")
        broken_redis.delete.side_effect = RuntimeError("offline")
        broken_redis.publish.side_effect = RedisError("offline")

        async with factory() as db:
            cfg = await cs.obtener_configuracion_condominio(db, broken_redis, 1)
            assert cfg.condominio_id == 1
            assert cfg.timeout_inactividad_admin_min == 15
            assert cfg.timeout_inactividad_residente_min == 30
            assert cfg.exigir_2fa_privilegiados is False
            assert cfg.funciones.paqueteria_garita is True

            # Sin redis (None) también funciona sin lanzar error
            cfg_no_redis = await cs.obtener_configuracion_condominio(db, None, 1)
            assert cfg_no_redis.funciones.incidencias is True
            await cs._guardar_config_cache(None, cfg_no_redis)
            await cs._invalidar_config_cache(None, 1)

            # Upsert creación y luego actualización con Redis caído
            payload_1 = ConfiguracionCondominioUpdateRequest(
                funciones=FuncionesActivasSchema(incidencias=False, areas_sociales=False),
                timeout_inactividad_admin_min=10,
                timeout_inactividad_residente_min=45,
                exigir_2fa_privilegiados=True,
            )
            saved_1 = await cs.actualizar_configuracion_condominio(db, broken_redis, 1, payload_1)
            assert saved_1.funciones.incidencias is False
            assert saved_1.funciones.areas_sociales is False
            assert saved_1.timeout_inactividad_admin_min == 10
            assert saved_1.timeout_inactividad_residente_min == 45
            assert saved_1.exigir_2fa_privilegiados is True
            assert saved_1.actualizado_en is not None

            payload_2 = ConfiguracionCondominioUpdateRequest(
                funciones=FuncionesActivasSchema(incidencias=True, areas_sociales=False),
                timeout_inactividad_admin_min=20,
                timeout_inactividad_residente_min=60,
                exigir_2fa_privilegiados=False,
            )
            saved_2 = await cs.actualizar_configuracion_condominio(db, broken_redis, 1, payload_2)
            assert saved_2.funciones.incidencias is True
            assert saved_2.timeout_inactividad_admin_min == 20
            assert saved_2.exigir_2fa_privilegiados is False

            with pytest.raises(ValueError, match=r"^Feature flag desconocido: invalido$"):
                await cs.verificar_funcion_activa(db, broken_redis, 1, "invalido")

            with pytest.raises(HTTPException) as exc_info:
                await cs.verificar_funcion_activa(db, broken_redis, 1, "areas_sociales")
            assert exc_info.value.status_code == 403
            assert exc_info.value.detail == (
                "El módulo 'areas_sociales' está deshabilitado por el administrador del condominio."
            )

            # Verificar llamadas exactas de caché (clave, TTL=300, JSON) y publicación WS (titulo, detalle)
            ok_redis = AsyncMock()
            ok_redis.get.return_value = None
            await cs.obtener_configuracion_condominio(db, ok_redis, 1)
            ok_redis.get.assert_awaited_once_with("condo:config:1")
            assert ok_redis.setex.await_count == 1
            setex_key, setex_ttl, setex_payload = ok_redis.setex.await_args.args
            assert setex_key == "condo:config:1"
            assert setex_ttl == 300
            assert '"timeout_inactividad_admin_min":20' in setex_payload

            # Hit de caché evita tocar BD y retorna exacto
            ok_redis.get.return_value = setex_payload
            cached_hit = await cs.obtener_configuracion_condominio(db, ok_redis, 1)
            assert cached_hit.timeout_inactividad_admin_min == 20
            assert cached_hit.funciones.areas_sociales is False

            # Objeto sin métodos get/setex/delete no falla
            bare_obj = object()
            assert await cs._leer_config_cache(bare_obj, 1) is None
            await cs._guardar_config_cache(bare_obj, cached_hit)
            await cs._invalidar_config_cache(bare_obj, 1)

            # Guardar con ok_redis valida delete + publish exacto y aislamiento multi-condominio
            await cs.actualizar_configuracion_condominio(db, ok_redis, 2, payload_1)
            ok_redis.delete.assert_awaited_with("condo:config:2")
            pub_channel, pub_payload = ok_redis.publish.await_args.args
            assert pub_channel == "ws:2:events"
            assert "Configuración del condominio actualizada" in pub_payload
            assert "Los módulos activos y políticas de sesión fueron actualizados." in pub_payload

            # Condo 1 no fue sobreescrito por Condo 2
            ok_redis.get.return_value = None
            c1 = await cs.obtener_configuracion_condominio(db, ok_redis, 1)
            c2 = await cs.obtener_configuracion_condominio(db, ok_redis, 2)
            assert c1.condominio_id == 1 and c1.timeout_inactividad_admin_min == 20
            assert c2.condominio_id == 2 and c2.timeout_inactividad_admin_min == 10
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_api_feature_flags_rbac_cache_ws_y_bloqueo_9_modulos() -> None:
    """Certifica GET/PUT /api/sistema/configuracion/funciones, WS CONFIGURACION_ACTUALIZADA y bloqueo 403 real."""
    engine, factory = await create_sqlite_fk_factory()
    reset_local_pubsub_state()
    ws_queue = register_local_subscriber(1)
    try:
        ctx = await seed_condo_base(factory)
        async with factory() as seed:
            admin = Usuario(
                condominio_id=1,
                nombre="Admin Técnico",
                cedula="V-99900011",
                correo="admin.flags@condo.test",
                telefono="+584149990011",
                password_hash="hash",
                es_activo=True,
                rol="ADMINISTRADOR",
            )
            fantasma = Usuario(
                condominio_id=1,
                nombre="Vecino Fantasma",
                cedula="V-99900012",
                correo="fantasma.flags@condo.test",
                telefono="+584149990012",
                password_hash="hash",
                es_activo=False,
                rol="FANTASMA",
            )
            seed.add_all([admin, fantasma])
            seed.add(
                Incidencia(
                    condominio_id=1,
                    usuario_creador_id=ctx.propietario_id,
                    area="Lobby",
                    descripcion="Dato histórico preservado",
                    estado="ABIERTO",
                )
            )
            seed.add(
                PaqueteRecibido(
                    condominio_id=1,
                    unidad_id=ctx.unidad_a_id,
                    recibido_por_id=ctx.presidente_id,
                    empresa_envio="MRW",
                    descripcion="Paquete histórico",
                    estado="EN_GARITA",
                )
            )
            await seed.commit()
            await seed.refresh(admin)
            await seed.refresh(fantasma)

            presi = await seed.get(Usuario, ctx.presidente_id)
            prop = await seed.get(Usuario, ctx.propietario_id)
            assert presi is not None and prop is not None

        redis_mock = _make_redis_mock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            # 1. Fantasma bloqueado en GET
            _setup_overrides(factory, fantasma, redis_mock)
            r_ghost = await client.get("/api/sistema/configuracion/funciones")
            assert r_ghost.status_code == 403

            # 2. Propietario activo lee defaults (y puebla KeyDB cache)
            _setup_overrides(factory, prop, redis_mock)
            r_get = await client.get("/api/sistema/configuracion/funciones")
            assert r_get.status_code == 200
            body_default = r_get.json()
            assert body_default["timeout_inactividad_admin_min"] == 15
            assert body_default["timeout_inactividad_residente_min"] == 30
            assert body_default["exigir_2fa_privilegiados"] is False
            assert all(body_default["funciones"].values())
            assert "condo:config:1" in redis_mock._store

            # Segunda lectura viene de caché KeyDB
            r_cached = await client.get("/api/sistema/configuracion/funciones")
            assert r_cached.status_code == 200

            # 3. PRESIDENTE NO puede mutar feature flags (exclusivo ADMINISTRADOR)
            _setup_overrides(factory, presi, redis_mock)
            r_presi_put = await client.put(
                "/api/sistema/configuracion/funciones",
                headers=_idem(),
                json={
                    "funciones": {"incidencias": False},
                    "timeout_inactividad_admin_min": 15,
                    "timeout_inactividad_residente_min": 30,
                    "exigir_2fa_privilegiados": False,
                },
            )
            assert r_presi_put.status_code == 403

            # 4. ADMINISTRADOR apaga los 9 módulos y valida invalidación + evento WS
            _setup_overrides(factory, admin, redis_mock)
            all_off = {flag: False for flag in cs.FEATURE_FLAGS_CATALOGO}
            r_put = await client.put(
                "/api/sistema/configuracion/funciones",
                headers=_idem(),
                json={
                    "funciones": all_off,
                    "timeout_inactividad_admin_min": 12,
                    "timeout_inactividad_residente_min": 40,
                    "exigir_2fa_privilegiados": True,
                },
            )
            assert r_put.status_code == 200
            assert r_put.json()["funciones"] == all_off
            assert "condo:config:1" not in redis_mock._store
            assert redis_mock.publish.await_count == 1
            channel_arg, payload_arg = redis_mock.publish.await_args.args
            assert channel_arg == "ws:1:events"
            assert '"CONFIGURACION_ACTUALIZADA"' in payload_arg

            # 5. Todos los 9 módulos opcionales devuelven 403 al estar apagados
            _setup_overrides(factory, prop, redis_mock)
            gated_gets = (
                "/api/paqueteria",
                "/api/accesos/pases/mios",
                "/api/reservas/areas",
                "/api/consultas",
                "/api/voceros/galeria",
                "/api/tareas/diarias",
                "/api/bitacora/historial",
                "/api/incidencias/abiertas",
                "/api/estructura/complementos",
            )
            for path in gated_gets:
                r_blocked = await client.get(path)
                assert r_blocked.status_code == 403, f"Se esperaba 403 en {path}, recibido {r_blocked.status_code}"

            # 6. Los datos históricos permanecen intactos en BD
            async with factory() as verify:
                inc_count = len((await verify.execute(select(Incidencia))).scalars().all())
                paq_count = len((await verify.execute(select(PaqueteRecibido))).scalars().all())
                cfg_row = (await verify.execute(select(ConfiguracionCondominio))).scalars().one()
                assert inc_count >= 1
                assert paq_count >= 1
                assert cfg_row.timeout_inactividad_admin_min == 12

            # 7. Reactivar módulos restaura acceso 200 con datos intactos
            _setup_overrides(factory, admin, redis_mock)
            all_on = {flag: True for flag in cs.FEATURE_FLAGS_CATALOGO}
            r_restore = await client.put(
                "/api/sistema/configuracion/funciones",
                headers=_idem(),
                json={
                    "funciones": all_on,
                    "timeout_inactividad_admin_min": 15,
                    "timeout_inactividad_residente_min": 30,
                    "exigir_2fa_privilegiados": False,
                },
            )
            assert r_restore.status_code == 200
            _setup_overrides(factory, prop, redis_mock)
            r_inc_ok = await client.get("/api/incidencias/abiertas")
            assert r_inc_ok.status_code == 200
            assert len(r_inc_ok.json()) >= 1
    finally:
        unregister_local_subscriber(1, ws_queue)
        reset_local_pubsub_state()
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_estructura_unificada_coordenadas_y_endpoints_mapa() -> None:
    """Certifica normalización EDIFICIO->TORRE, coordenadas opcionales, listado y PUT coordenadas."""
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        async with factory() as seed:
            presi = await seed.get(Usuario, ctx.presidente_id)
            prop = await seed.get(Usuario, ctx.propietario_id)
            assert presi is not None and prop is not None

        redis_mock = _make_redis_mock()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            _setup_overrides(factory, presi, redis_mock)

            # 1. Crear estructura con alias legado EDIFICIO + coordenadas
            r_gen = await client.post(
                "/api/estructura/generar",
                headers=_idem(),
                json={
                    "nombre": "Torre Ávila",
                    "tipo": "EDIFICIO",
                    "identificadores": ["AV-1", "AV-2"],
                    "latitud": "10.480612",
                    "longitud": "-66.903615",
                },
            )
            assert r_gen.status_code == 201
            data_gen = r_gen.json()
            assert data_gen["tipo"] == "TORRE"
            assert Decimal(str(data_gen["latitud"])) == Decimal("10.480612")
            assert Decimal(str(data_gen["longitud"])) == Decimal("-66.903615")
            est_id = data_gen["estructura_id"]

            # 2. Rechazo 422 si solo viene una coordenada o fuera de rango
            r_half = await client.post(
                "/api/estructura/generar",
                headers=_idem(),
                json={
                    "nombre": "Bloque Malo",
                    "tipo": "BLOQUE",
                    "identificadores": ["BM-1"],
                    "latitud": "10.4806",
                },
            )
            assert r_half.status_code == 422

            r_range = await client.put(
                f"/api/estructura/{est_id}/coordenadas",
                headers=_idem(),
                json={"latitud": "95.0", "longitud": "-66.0"},
            )
            assert r_range.status_code == 422

            # Extremos de precisión y exponente gigante devuelven 422 (jamás 500)
            for bad_pair in (
                {"latitud": "1e30", "longitud": "-66.0"},
                {"latitud": "90.0000004", "longitud": "-66.0"},
                {"latitud": "10.0", "longitud": "-180.0000004"},
            ):
                r_edge = await client.put(
                    f"/api/estructura/{est_id}/coordenadas",
                    headers=_idem(),
                    json=bad_pair,
                )
                assert r_edge.status_code == 422

            # 3. Listar estructuras incluye coordenadas y conteo de unidades
            r_list = await client.get("/api/estructura/estructuras")
            assert r_list.status_code == 200
            estructuras = r_list.json()
            creada = next(item for item in estructuras if item["id"] == est_id)
            assert creada["tipo"] == "TORRE"
            assert creada["total_unidades"] == 2
            assert Decimal(str(creada["latitud"])) == Decimal("10.480612")

            # 4. Actualizar y limpiar coordenadas + 404 inexistente
            r_upd = await client.put(
                f"/api/estructura/{est_id}/coordenadas",
                headers=_idem(),
                json={"latitud": "10.500000", "longitud": "-66.910000"},
            )
            assert r_upd.status_code == 200
            assert Decimal(str(r_upd.json()["latitud"])) == Decimal("10.500000")

            r_clear = await client.put(
                f"/api/estructura/{est_id}/coordenadas",
                headers=_idem(),
                json={"latitud": None, "longitud": None},
            )
            assert r_clear.status_code == 200
            assert r_clear.json()["latitud"] is None
            assert r_clear.json()["longitud"] is None

            r_404 = await client.put(
                "/api/estructura/999999/coordenadas",
                headers=_idem(),
                json={"latitud": "10.5", "longitud": "-66.9"},
            )
            assert r_404.status_code == 404

            # 5. Propietario no tiene permiso sobre listado/edición de estructuras
            _setup_overrides(factory, prop, redis_mock)
            assert (await client.get("/api/estructura/estructuras")).status_code == 403
            assert (
                await client.put(
                    f"/api/estructura/{est_id}/coordenadas",
                    headers=_idem(),
                    json={"latitud": "10.5", "longitud": "-66.9"},
                )
            ).status_code == 403
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_configuracion_upsert_integrity_error_recovery() -> None:
    """Si un INSERT concurrente colisiona con IntegrityError, _upsert_configuracion_row reintenta UPDATE limpio."""
    from sqlalchemy.exc import IntegrityError

    engine, factory = await create_sqlite_fk_factory()
    try:
        payload_1 = ConfiguracionCondominioUpdateRequest(
            funciones=FuncionesActivasSchema(incidencias=False),
            timeout_inactividad_admin_min=10,
            timeout_inactividad_residente_min=25,
            exigir_2fa_privilegiados=False,
        )
        payload_2 = ConfiguracionCondominioUpdateRequest(
            funciones=FuncionesActivasSchema(incidencias=True, areas_sociales=False),
            timeout_inactividad_admin_min=20,
            timeout_inactividad_residente_min=45,
            exigir_2fa_privilegiados=True,
        )
        async with factory() as db_seed:
            await cs._upsert_configuracion_row(db_seed, 1, payload_1)

        # Simular carrera: primera lectura retorna None, commit lanza IntegrityError y re-consulta actualiza
        async with factory() as db_race:
            original_commit = db_race.commit
            original_buscar = cs._buscar_config_row
            calls = {"commit": 0, "buscar": 0}

            async def _fake_buscar(session: AsyncSession, condo_id: int) -> ConfiguracionCondominio | None:
                calls["buscar"] += 1
                if calls["buscar"] == 1:
                    return None
                return await original_buscar(session, condo_id)

            async def _fake_commit() -> None:
                calls["commit"] += 1
                if calls["commit"] == 1:
                    raise IntegrityError("INSERT", {}, Exception("UNIQUE constraint failed"))
                await original_commit()

            orig_module_buscar = cs._buscar_config_row
            cs._buscar_config_row = _fake_buscar  # type: ignore[assignment]
            db_race.commit = _fake_commit  # type: ignore[method-assign]
            try:
                recovered = await cs._upsert_configuracion_row(db_race, 1, payload_2)
                assert recovered.timeout_inactividad_admin_min == 20
                assert recovered.timeout_inactividad_residente_min == 45
                assert recovered.exigir_2fa_privilegiados is True
                assert cs.parse_funciones_json(recovered.funciones_activas_json)["areas_sociales"] is False
            finally:
                cs._buscar_config_row = orig_module_buscar  # type: ignore[assignment]
    finally:
        await engine.dispose()
