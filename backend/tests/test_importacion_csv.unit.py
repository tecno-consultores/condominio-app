# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Pruebas unitarias e integración SQLite para Alta Directa y Carga Masiva CSV (Hito 29)."""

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

from src import importacion_csv_parser as csv_parser
from src import importacion_csv_service as csv_svc
from src import importacion_unidades_csv_service as csv_units_svc
from src.database import get_db
from src.dependencies import get_current_user
from src.main import app
from src.models import (
    ConfiguracionCondominio,
    ContratoOcupacion,
    Estructura,
    Maletero,
    PuestoEstacionamiento,
    Unidad,
    Usuario,
)
from src.redis_client import get_redis_client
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
    mock.rpush = AsyncMock(return_value=1)
    mock.lpush = AsyncMock(return_value=1)
    mock._store = store
    return mock


def _setup_overrides(factory: async_sessionmaker[AsyncSession], usuario: Usuario, redis_mock: Any) -> None:
    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = lambda: usuario
    app.dependency_overrides[get_redis_client] = lambda: redis_mock


def test_helpers_puros_anti_csv_injection_password_y_parser() -> None:
    """Cubre neutralización Anti-CSV-Injection, generador de claves >=12, delimitadores y fronteras de parser."""
    assert csv_svc.MAX_CSV_BYTES == 2 * 1024 * 1024
    assert csv_svc.MAX_USUARIOS_CSV_ROWS == 500
    assert csv_svc.MAX_UNIDADES_CSV_ROWS == 1_000
    assert csv_svc.TEMP_PASSWORD_LENGTH == 14

    # Neutralización entrada y exportación (Anti-CSV-Injection)
    assert csv_svc.neutralizar_celda_csv_entrada("=CMD|' /C calc'!A0") == "CMD|' /C calc'!A0"
    assert csv_svc.neutralizar_celda_csv_entrada("+SUM(A1:A2)") == "SUM(A1:A2)"
    assert csv_svc.neutralizar_celda_csv_entrada("-1+1") == "1+1"
    assert csv_svc.neutralizar_celda_csv_entrada("@IMPORT") == "IMPORT"
    assert csv_svc.neutralizar_celda_csv_entrada("\t\rHola\x00") == "Hola"
    assert csv_svc.neutralizar_celda_csv_entrada("   ") == ""
    assert csv_svc.neutralizar_celda_csv_entrada("+584141234567", es_telefono=True) == "+584141234567"
    assert csv_svc.neutralizar_celda_csv_entrada("=1+1", es_telefono=True) == "1+1"

    assert csv_svc.escapar_celda_csv_salida("=1+1") == "'=1+1"
    assert csv_svc.escapar_celda_csv_salida("+58414") == "'+58414"
    assert csv_svc.escapar_celda_csv_salida("-neg") == "'-neg"
    assert csv_svc.escapar_celda_csv_salida("@cmd") == "'@cmd"
    assert csv_svc.escapar_celda_csv_salida("Normal\nTexto") == "Normal Texto"

    # Contraseña temporal autogenerada siempre >= 12 caracteres con 4 clases
    pwd_min = csv_svc.generar_password_temporal_segura(8)
    assert len(pwd_min) == 12
    assert any(c.isupper() for c in pwd_min)
    assert any(c.islower() for c in pwd_min)
    assert any(c.isdigit() for c in pwd_min)
    assert any(c in csv_parser._SIMBOLOS_ESPECIALES_ALFABETO for c in pwd_min)
    assert len(csv_svc.generar_password_temporal_segura(16)) == 16

    # Detección de delimitador y parseo UTF-8 con BOM y punto y coma
    assert csv_svc.detectar_delimitador_csv("a;b;c") == ";"
    assert csv_svc.detectar_delimitador_csv("a,b,c") == ","

    bom_csv = "\ufeffnombre;cedula;correo;telefono;rol\nAna;V-123;ana@t.com;0414123;PROPIETARIO\n;\n".encode()
    filas = csv_svc.parsear_csv_bytes(bom_csv, max_rows=10, columnas_requeridas=csv_svc.COLUMNAS_USUARIOS_REQUERIDAS)
    assert len(filas) == 1
    assert filas[0][0] == 2
    assert filas[0][1]["nombre"] == "Ana"

    # Normalización de fila con clave None y valor None
    assert csv_parser._normalizar_fila_dict({None: "ignorar", " Nombre ": None, "Rol": " CONSERJE "}) == {
        "nombre": "",
        "rol": "CONSERJE",
    }

    # Errores de decodificación, vacío, > 2MB, columnas faltantes y exceso de filas
    with pytest.raises(HTTPException) as exc_empty:
        csv_svc.parsear_csv_bytes(b"", max_rows=10, columnas_requeridas=("a",))
    assert exc_empty.value.status_code == 400

    with pytest.raises(HTTPException) as exc_ws:
        csv_svc.parsear_csv_bytes(b"   \n  ", max_rows=10, columnas_requeridas=("a",))
    assert exc_ws.value.status_code == 400

    with pytest.raises(HTTPException) as exc_big:
        csv_svc.parsear_csv_bytes(b"a" * (csv_svc.MAX_CSV_BYTES + 1), max_rows=10, columnas_requeridas=("a",))
    assert exc_big.value.status_code == 413

    with pytest.raises(HTTPException) as exc_utf8:
        csv_svc.parsear_csv_bytes(b"\xff\xfe\xfd", max_rows=10, columnas_requeridas=("a",))
    assert exc_utf8.value.status_code == 400

    with pytest.raises(HTTPException) as exc_cols:
        csv_svc.parsear_csv_bytes(b"nombre,correo\nAna,a@t.com\n", max_rows=10, columnas_requeridas=("nombre", "rol"))
    assert exc_cols.value.status_code == 422

    with pytest.raises(HTTPException) as exc_nodata:
        csv_svc.parsear_csv_bytes(b"nombre,rol\n", max_rows=10, columnas_requeridas=("nombre", "rol"))
    assert exc_nodata.value.status_code == 400

    with pytest.raises(HTTPException) as exc_limit:
        csv_svc.parsear_csv_bytes(b"nombre\na\nb\nc\n", max_rows=2, columnas_requeridas=("nombre",))
    assert exc_limit.value.status_code == 422

    # Validadores booleanos, ocupante, contraseña, decimales, códigos y multipart malformado
    assert csv_svc._parsear_bool_opcional("") is None
    assert csv_svc._parsear_bool_opcional("SI") is True
    assert csv_svc._parsear_bool_opcional("no") is False
    with pytest.raises(ValueError, match="true o false"):
        csv_svc._parsear_bool_opcional("talvez")

    with pytest.raises(ValueError, match="PROPIETARIO o INQUILINO"):
        csv_svc._resolver_ocupante_y_voto("PROPIETARIO", "OTRO", None)
    assert csv_svc._resolver_ocupante_y_voto("INQUILINO", None, None) == ("INQUILINO", False)

    with pytest.raises(ValueError, match="inválido"):
        csv_svc._validar_longitud_texto("A", 2, 10, "Nombre")
    with pytest.raises(ValueError, match="entre 8 y 128"):
        csv_svc._resolver_password_alta("1234567")
    assert csv_svc._resolver_error_fila(RuntimeError("x"), "FallbackDB") == "FallbackDB"

    assert csv_units_svc._parsear_codigos_estacionamiento("E-01 | =E-02 | E-01 | ") == ("E-01", "E-02")
    assert csv_units_svc._validar_tipo_estacionamiento_csv("") == "TECHADO"
    with pytest.raises(ValueError, match="Tipo de estacionamiento inválido"):
        csv_units_svc._validar_tipo_estacionamiento_csv("AVION")

    with pytest.raises(ValueError, match="obligatorio"):
        csv_units_svc._parsear_decimal_requerido(
            "", etiqueta="alicuota", quant=Decimal("0.0001"), maximo=Decimal("100")
        )
    with pytest.raises(ValueError, match="inválido"):
        csv_units_svc._parsear_decimal_requerido(
            "abc", etiqueta="alicuota", quant=Decimal("0.0001"), maximo=Decimal("100")
        )
    with pytest.raises(ValueError, match="fuera de rango"):
        csv_units_svc._parsear_decimal_requerido(
            "150", etiqueta="alicuota", quant=Decimal("0.0001"), maximo=Decimal("100")
        )
    with pytest.raises(ValueError, match="fuera de rango"):
        csv_units_svc._parsear_decimal_requerido(
            "-1", etiqueta="alicuota", quant=Decimal("0.0001"), maximo=Decimal("100")
        )
    with pytest.raises(ValueError, match="obligatorios"):
        csv_units_svc._validar_identidad_unidad_fila({"estructura_nombre": "A", "identificador": ""})
    with pytest.raises(ValueError, match="Tipo de estructura inválido"):
        csv_units_svc._validar_identidad_unidad_fila(
            {"estructura_nombre": "Torre X", "estructura_tipo": "OTRO", "identificador": "X-1"}
        )

    with pytest.raises(HTTPException) as exc_mp_bad:
        csv_parser._extraer_archivo_multipart_csv("text/plain", b"abc")
    assert exc_mp_bad.value.status_code == 400

    with pytest.raises(HTTPException) as exc_mp_nofile:
        csv_parser._extraer_archivo_multipart_csv(
            "multipart/form-data; boundary=BOUND",
            b'--BOUND\r\nContent-Disposition: form-data; name="otro"\r\n\r\nvalor\r\n--BOUND--\r\n',
        )
    assert exc_mp_nofile.value.status_code == 400


@pytest.mark.asyncio
async def test_api_alta_directa_y_csv_usuarios_con_savepoint_y_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    """Certifica POST /api/usuarios, plantilla CSV y POST /api/usuarios/importar-csv con SAVEPOINT y RBAC."""
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        async with factory() as seed:
            vice = Usuario(
                condominio_id=1,
                nombre="Vice Directivo",
                cedula="V-77700011",
                correo="vice.h29@condo.test",
                telefono="+584147770011",
                password_hash="hash",
                es_activo=True,
                rol="VICEPRESIDENTE",
            )
            seed.add(vice)
            await seed.commit()
            await seed.refresh(vice)
            presi = await seed.get(Usuario, ctx.presidente_id)
            prop = await seed.get(Usuario, ctx.propietario_id)
            assert presi is not None and prop is not None

        redis_mock = _make_redis_mock()
        monkeypatch.setenv("SMTP_ENABLED", "true")

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            # 1. Propietario bloqueado con 403 en todos los endpoints de alta/CSV
            _setup_overrides(factory, prop, redis_mock)
            assert (await client.get("/api/usuarios/plantilla-csv")).status_code == 403
            assert (await client.post("/api/usuarios", headers=_idem(), json={})).status_code == 403

            # 2. VICEPRESIDENTE recibe 403 al intentar crear PRESIDENTE
            _setup_overrides(factory, vice, redis_mock)
            r_escal = await client.post(
                "/api/usuarios",
                headers=_idem(),
                json={
                    "nombre": "Falso Presi",
                    "cedula": "V-88800001",
                    "correo": "falso.presi@condo.test",
                    "telefono": "+584148880001",
                    "rol": "PRESIDENTE",
                    "unidad_id": ctx.unidad_a_id,
                    "tipo_ocupante": "PROPIETARIO",
                },
            )
            assert r_escal.status_code == 403

            # 3. PRESIDENTE descarga plantilla y crea CONSERJE sin unidad (clave autogenerada >=12)
            _setup_overrides(factory, presi, redis_mock)
            r_tpl = await client.get("/api/usuarios/plantilla-csv")
            assert r_tpl.status_code == 200
            assert "text/csv" in r_tpl.headers["content-type"]
            assert "nombre,cedula,correo,telefono,rol" in r_tpl.text

            r_conserje = await client.post(
                "/api/usuarios",
                headers=_idem(),
                json={
                    "nombre": "Pedro Conserje",
                    "cedula": "V-55500001",
                    "correo": "pedro.conserje@condo.test",
                    "telefono": "+584145550001",
                    "rol": "CONSERJE",
                },
            )
            assert r_conserje.status_code == 201
            body_c = r_conserje.json()
            assert body_c["es_activo"] is True
            assert body_c["debe_cambiar_password"] is True
            assert body_c["unidad_activa_id"] is None
            assert len(body_c["password_temporal_generada"]) >= 12
            assert redis_mock.rpush.await_count >= 1

            # 4. Alta directa con unidad crea contrato activo + validaciones 400 (Junta sin unidad), 404 y 409
            r_prop_new = await client.post(
                "/api/usuarios",
                headers=_idem(),
                json={
                    "nombre": "=Elena Propietaria",
                    "cedula": "V-55500002",
                    "correo": "elena.prop@condo.test",
                    "telefono": "+584145550002",
                    "rol": "PROPIETARIO",
                    "unidad_id": ctx.unidad_a_id,
                    "tipo_ocupante": "PROPIETARIO",
                    "password_temporal": "TemporalManual123!",
                },
            )
            assert r_prop_new.status_code == 201
            assert r_prop_new.json()["nombre"] == "Elena Propietaria"
            assert r_prop_new.json()["unidad_activa_id"] == ctx.unidad_a_id
            assert r_prop_new.json()["password_temporal_generada"] == "TemporalManual123!"

            r_dup = await client.post(
                "/api/usuarios",
                headers=_idem(),
                json={
                    "nombre": "Duplicada",
                    "cedula": "V-55500002",
                    "correo": "otra@condo.test",
                    "telefono": "+584145550099",
                    "rol": "CONSERJE",
                },
            )
            assert r_dup.status_code == 409
            assert r_dup.json()["detail"] == "Ya existe un usuario registrado con ese correo o cédula en el condominio."

            r_junta_sin_unidad = await client.post(
                "/api/usuarios",
                headers=_idem(),
                json={
                    "nombre": "Tesorero Sin Unidad",
                    "cedula": "V-55500003",
                    "correo": "tes.nouni@condo.test",
                    "telefono": "+584145550003",
                    "rol": "TESORERO",
                },
            )
            assert r_junta_sin_unidad.status_code == 400

            r_404_unit = await client.post(
                "/api/usuarios",
                headers=_idem(),
                json={
                    "nombre": "Unidad Rota",
                    "cedula": "V-55500004",
                    "correo": "urota@condo.test",
                    "telefono": "+584145550004",
                    "rol": "PROPIETARIO",
                    "unidad_id": 999999,
                },
            )
            assert r_404_unit.status_code == 404
            assert r_404_unit.json()["detail"] == "Unidad no encontrada en el condominio."

            # 5. Importación CSV fila por fila con SAVEPOINT (multipart/form-data): 2 válidas + 3 inválidas
            csv_usuarios = (
                "nombre;cedula;correo;telefono;rol;unidad_identificador;tipo_ocupante;puede_votar_asamblea;password_temporal\n"
                "=Marta Csv;V-66600001;marta.csv@condo.test;+584146660001;PROPIETARIO;1-A;PROPIETARIO;true;\n"
                "Malo Duplicado;V-55500002;dup.csv@condo.test;+584146660002;CONSERJE;;;;\n"
                "Rol Prohibido;V-66600003;adm.csv@condo.test;+584146660003;ADMINISTRADOR;;;;\n"
                "Unidad Inexistente;V-66600004;nouni.csv@condo.test;+584146660004;PROPIETARIO;Z-999;PROPIETARIO;true;\n"
                "Carlos Conserje;V-66600005;carlos.csv@condo.test;+584146660005;CONSERJE;;;;ClaveCsvConserje1!\n"
            ).encode("utf-8")

            # Redis fallo en rpush no aborta el commit de usuarios creados
            redis_mock.rpush.side_effect = RedisError("offline")
            r_csv = await client.post(
                "/api/usuarios/importar-csv",
                headers=_idem(),
                files={"archivo": ("usuarios.csv", csv_usuarios, "text/csv")},
            )
            assert r_csv.status_code == 200
            data_csv = r_csv.json()
            assert data_csv["total_filas"] == 5
            assert data_csv["creados"] == 2
            assert data_csv["errores"] == 3
            assert data_csv["resultados"][0]["estado"] == "CREADO"
            assert data_csv["resultados"][0]["identificador"] == "marta.csv@condo.test"
            assert data_csv["resultados"][0]["detalle"] == "Usuario activado con rol PROPIETARIO."
            assert data_csv["resultados"][0]["usuario_id"] is not None
            assert len(data_csv["resultados"][0]["password_temporal_generada"]) >= 12
            assert data_csv["resultados"][1]["estado"] == "ERROR"
            assert (
                data_csv["resultados"][1]["detalle"]
                == "Ya existe un usuario registrado con ese correo o cédula en el condominio."
            )
            assert data_csv["resultados"][2]["estado"] == "ERROR"
            assert data_csv["resultados"][2]["detalle"] == "Rol no permitido para alta vecinal: ADMINISTRADOR."
            assert data_csv["resultados"][3]["estado"] == "ERROR"
            assert data_csv["resultados"][3]["detalle"] == "Unidad 'Z-999' no encontrada en el condominio."
            assert data_csv["resultados"][4]["estado"] == "CREADO"
            assert data_csv["resultados"][4]["detalle"] == "Usuario activado con rol CONSERJE."
            assert data_csv["resultados"][4]["password_temporal_generada"] == "ClaveCsvConserje1!"

            async with factory() as verify:
                marta = (
                    (await verify.execute(select(Usuario).where(Usuario.correo == "marta.csv@condo.test")))
                    .scalars()
                    .one()
                )
                assert marta.nombre == "Marta Csv"
                assert marta.debe_cambiar_password is True
                contrato = (
                    (await verify.execute(select(ContratoOcupacion).where(ContratoOcupacion.usuario_id == marta.id)))
                    .scalars()
                    .one()
                )
                assert contrato.unidad_id == ctx.unidad_a_id
                assert contrato.es_activo is True
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_api_csv_unidades_estacionamientos_maleteros_idempotencia_y_flag() -> None:
    """Certifica plantilla CSV y POST /api/estructura/unidades/importar-csv (omitir vs actualizar, |, flag OFF)."""
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)
        async with factory() as seed:
            presi = await seed.get(Usuario, ctx.presidente_id)
            assert presi is not None

        redis_mock = _make_redis_mock()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            _setup_overrides(factory, presi, redis_mock)

            # 1. Descarga de plantilla oficial de unidades
            r_tpl = await client.get("/api/estructura/unidades/plantilla-csv")
            assert r_tpl.status_code == 200
            assert "estacionamiento_codigos" in r_tpl.text

            # 2. Carga inicial con 2 filas válidas (EDIFICIO -> TORRE, múltiples E-01|E-02 y maletero) + 1 fila inválida
            csv_unidades = (
                "estructura_nombre,estructura_tipo,identificador,alicuota,cuota_fija_usd,"
                "estacionamiento_codigos,estacionamiento_ubicacion,estacionamiento_tipo,"
                "estacionamiento_alicuota,estacionamiento_tarifa_usd,maletero_codigo\n"
                "=Torre Este,EDIFICIO,E-101,12.5000,40.00,EP-01|EP-02,Sotano 1,TECHADO,0.5000,8.00,MAL-01\n"
                "Torre Este,TORRE,E-102,10.0000,,EP-03,Sotano 2,DESCUBIERTO,0.0000,0.00,\n"
                "Torre Rota,NAVE_ESPACIAL,E-ERR,5.0000,,,,,,,\n"
            ).encode("utf-8")

            r_imp1 = await client.post(
                "/api/estructura/unidades/importar-csv",
                headers={**_idem(), "Content-Type": "text/csv"},
                content=csv_unidades,
            )
            assert r_imp1.status_code == 200
            b1 = r_imp1.json()
            assert b1["total_filas"] == 3
            assert b1["creados"] == 2
            assert b1["errores"] == 1
            assert b1["estacionamientos_creados"] == 3
            assert b1["maleteros_creados"] == 1

            # 3. Re-importar con actualizar_existentes=false omite las 2 existentes
            r_imp_skip = await client.post(
                "/api/estructura/unidades/importar-csv?actualizar_existentes=false",
                headers={**_idem(), "Content-Type": "text/csv"},
                content=csv_unidades,
            )
            assert r_imp_skip.status_code == 200
            b_skip = r_imp_skip.json()
            assert b_skip["omitidos"] == 2
            assert b_skip["errores"] == 1

            # 4. Re-importar con actualizar_existentes=true actualiza alícuota/cuota y detecta choque de estacionamiento
            csv_update = (
                "estructura_nombre,estructura_tipo,identificador,alicuota,cuota_fija_usd,"
                "estacionamiento_codigos,estacionamiento_ubicacion,estacionamiento_tipo,"
                "estacionamiento_alicuota,estacionamiento_tarifa_usd,maletero_codigo\n"
                "Torre Este,TORRE,E-101,15.0000,55.00,EP-01|EP-04,Sotano 1,TECHADO,0.5000,9.00,MAL-01\n"
                "Torre Este,TORRE,E-102,10.0000,,EP-01,Sotano 2,TECHADO,0.0000,0.00,\n"
                "Torre Este,TORRE,E-103,8.0000,,,,,,,MAL-01\n"
            ).encode("utf-8")
            r_imp_upd = await client.post(
                "/api/estructura/unidades/importar-csv?actualizar_existentes=true",
                headers={**_idem(), "Content-Type": "text/csv"},
                content=csv_update,
            )
            assert r_imp_upd.status_code == 200
            b_upd = r_imp_upd.json()
            assert b_upd["actualizados"] == 1
            assert b_upd["errores"] == 2  # EP-01 y MAL-01 pertenecen a E-101
            assert b_upd["estacionamientos_creados"] == 1  # EP-04

            # 5. Con feature flag complementos_estacionamiento_maletero=False crea unidad pero omite complementos
            async with factory() as db_cfg:
                db_cfg.add(
                    ConfiguracionCondominio(
                        condominio_id=1,
                        funciones_activas_json='{"complementos_estacionamiento_maletero":false}',
                    )
                )
                await db_cfg.commit()
            redis_mock._store.clear()

            csv_flag_off = (
                "estructura_nombre,estructura_tipo,identificador,alicuota,cuota_fija_usd,"
                "estacionamiento_codigos,estacionamiento_ubicacion,estacionamiento_tipo,"
                "estacionamiento_alicuota,estacionamiento_tarifa_usd,maletero_codigo\n"
                "Bloque C,BLOQUE,C-201,5.0000,,EP-99,PB,TECHADO,0.0000,0.00,MAL-99\n"
            ).encode("utf-8")
            r_flag_off = await client.post(
                "/api/estructura/unidades/importar-csv",
                headers={**_idem(), "Content-Type": "text/csv"},
                content=csv_flag_off,
            )
            assert r_flag_off.status_code == 200
            b_off = r_flag_off.json()
            assert b_off["creados"] == 1
            assert b_off["estacionamientos_creados"] == 0
            assert b_off["maleteros_creados"] == 0
            assert "deshabilitado" in b_off["resultados"][0]["detalle"]

            async with factory() as verify:
                est = (
                    (await verify.execute(select(Estructura).where(Estructura.nombre == "Torre Este"))).scalars().one()
                )
                assert est.tipo == "TORRE"
                u101 = (await verify.execute(select(Unidad).where(Unidad.identificador == "E-101"))).scalars().one()
                assert u101.alicuota == Decimal("15.0000")
                assert u101.cuota_fija_usd == Decimal("55.00")
                assert (
                    await verify.execute(select(PuestoEstacionamiento).where(PuestoEstacionamiento.codigo == "EP-99"))
                ).scalars().first() is None
                assert (
                    await verify.execute(select(Maletero).where(Maletero.codigo == "MAL-99"))
                ).scalars().first() is None
                ep01 = (
                    (await verify.execute(select(PuestoEstacionamiento).where(PuestoEstacionamiento.codigo == "EP-01")))
                    .scalars()
                    .one()
                )
                assert ep01.unidad_id == u101.id
                assert ep01.ubicacion == "Sotano 1"
                assert ep01.tipo == "TECHADO"
                assert ep01.alicuota_adicional == Decimal("0.5000")
                assert ep01.tarifa_fija_usd == Decimal("9.00")
                assert ep01.activo is True
                mal01 = (await verify.execute(select(Maletero).where(Maletero.codigo == "MAL-01"))).scalars().one()
                assert mal01.unidad_id == u101.id
                assert mal01.ubicacion == "General"
                assert mal01.alicuota_adicional == Decimal("0.0000")
                assert mal01.tarifa_fija_usd is None
                assert mal01.activo is True
                assert b1["resultados"][0]["detalle"] == "Unidad creado en Torre Este."
                assert b_skip["resultados"][0]["detalle"] == "Unidad ya existente (omitida por modo idempotente)."
                assert b_upd["resultados"][0]["detalle"] == "Unidad actualizado en Torre Este."
                assert b_upd["resultados"][1]["detalle"] == "El estacionamiento 'EP-01' ya pertenece a otra unidad."
                assert b_upd["resultados"][2]["detalle"] == "El maletero 'MAL-01' ya pertenece a otra unidad."
                expected_off = (
                    "Unidad creado en Bloque C "
                    "(complementos omitidos: módulo estacionamientos/maleteros deshabilitado)."
                )
                assert b_off["resultados"][0]["detalle"] == expected_off
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_contratos_exactos_y_fronteras_mutacion_hito29(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mata mutantes de constantes, fronteras, mensajes y flujos internos en los 3 módulos del Hito 29."""
    from types import SimpleNamespace

    # 1. Constantes exactas de parser
    assert csv_parser.ROLES_PERMITIDOS_ALTA == frozenset(
        {"PROPIETARIO", "INQUILINO", "CONSERJE", "VOCERO", "TESORERO", "SECRETARIO", "VICEPRESIDENTE", "PRESIDENTE"}
    )
    assert csv_parser.TIPOS_ESTRUCTURA_VALIDOS == frozenset({"TORRE", "BLOQUE", "MANZANA", "CALLE"})
    assert csv_parser.TIPOS_ESTACIONAMIENTO_VALIDOS == frozenset({"TECHADO", "DESCUBIERTO", "MOTO", "VISITANTE"})
    assert csv_parser.TIPOS_OCUPANTE_VALIDOS == frozenset({"PROPIETARIO", "INQUILINO"})
    assert csv_parser.CSV_FORMULA_PREFIXES == ("=", "+", "-", "@", "\t", "\r")
    assert csv_parser.COLUMNAS_USUARIOS_REQUERIDAS == ("nombre", "cedula", "correo", "telefono", "rol")
    assert csv_parser.COLUMNAS_UNIDADES_REQUERIDAS == (
        "estructura_nombre",
        "estructura_tipo",
        "identificador",
        "alicuota",
    )
    assert csv_parser.PLANTILLA_USUARIOS_CSV.startswith(
        "nombre,cedula,correo,telefono,rol,unidad_identificador,tipo_ocupante,puede_votar_asamblea,password_temporal\n"
    )
    assert "Ana Propietaria,V-12345678,ana.propietaria@condominio.test" in csv_parser.PLANTILLA_USUARIOS_CSV
    assert "Luis Conserje,V-23456789,luis.conserje@condominio.test" in csv_parser.PLANTILLA_USUARIOS_CSV
    assert csv_parser.PLANTILLA_UNIDADES_CSV.startswith(
        "estructura_nombre,estructura_tipo,identificador,alicuota,cuota_fija_usd,"
        "estacionamiento_codigos,estacionamiento_ubicacion,estacionamiento_tipo,"
        "estacionamiento_alicuota,estacionamiento_tarifa_usd,maletero_codigo\n"
    )
    assert "Torre Norte,TORRE,A-101,5.0000,45.00,E-01|E-02" in csv_parser.PLANTILLA_UNIDADES_CSV
    assert "Torre Norte,TORRE,A-102,5.0000,,E-03" in csv_parser.PLANTILLA_UNIDADES_CSV

    # 2. Anti-CSV-Injection exacto incluyendo \t, \r y bordes de longitud
    assert csv_parser.escapar_celda_csv_salida("\tcmd") == "'\tcmd"
    assert csv_parser.escapar_celda_csv_salida("hola\rmundo") == "hola mundo"
    assert csv_parser.escapar_celda_csv_salida("normal") == "normal"
    assert csv_parser.neutralizar_celda_csv_entrada("+58414-1234567", es_telefono=True) == "+58414-1234567"
    assert csv_parser.neutralizar_celda_csv_entrada("+58414-1234567", es_telefono=False) == "58414-1234567"

    # 3. _CsvStreamReader, _buscar_parte_csv y fronteras de tamaño/filas
    class _FakeReq:
        def __init__(self, chunks: list[bytes], content_type: str = "text/csv") -> None:
            self._chunks = chunks
            self.headers = {"content-type": content_type}

        async def stream(self) -> AsyncIterator[bytes]:
            for ch in self._chunks:
                yield ch

    reader = csv_parser._CsvStreamReader(_FakeReq([b"", b"abc", b"", b"def"]))  # type: ignore[arg-type]
    assert await reader.read(10) == b"abc"
    assert await reader.read(10) == b"def"
    assert await reader.read(10) == b""

    raw_mp = b'--B1\r\nContent-Disposition: form-data; name="file"\r\n\r\na,b\n1,2\n\r\n--B1--\r\n'
    extracted = await csv_parser.extraer_bytes_csv_request(
        _FakeReq([raw_mp], "multipart/form-data; boundary=B1")  # type: ignore[arg-type]
    )
    assert extracted == b"a,b\n1,2\n"

    # Frontera exacta: len == max_rows pasa, len == max_rows + 1 falla con detalle exacto
    exact_rows = csv_parser.parsear_csv_bytes(b"a\n1\n2\n", max_rows=2, columnas_requeridas=("a",))
    assert exact_rows == [(2, {"a": "1"}), (3, {"a": "2"})]
    with pytest.raises(HTTPException) as exc_lim:
        csv_parser.parsear_csv_bytes(b"a\n1\n2\n3\n", max_rows=2, columnas_requeridas=("a",))
    assert exc_lim.value.status_code == 422
    assert exc_lim.value.detail == "El archivo CSV excede el límite máximo de 2 filas."

    with pytest.raises(HTTPException) as exc_empty_d:
        csv_parser._decodificar_texto_csv(b"")
    assert exc_empty_d.value.detail == "El archivo CSV está vacío."
    with pytest.raises(HTTPException) as exc_big_d:
        csv_parser._decodificar_texto_csv(b"x" * (csv_parser.MAX_CSV_BYTES + 1))
    assert exc_big_d.value.detail == "El archivo CSV excede el límite máximo permitido de 2 MB."
    assert len(csv_parser._decodificar_texto_csv(b"x" * csv_parser.MAX_CSV_BYTES)) == csv_parser.MAX_CSV_BYTES
    with pytest.raises(HTTPException) as exc_utf_d:
        csv_parser._decodificar_texto_csv(b"\xff\xfe")
    assert exc_utf_d.value.detail == "El archivo CSV debe estar codificado en UTF-8 válido."
    with pytest.raises(HTTPException) as exc_cols_d:
        csv_parser._validar_columnas_csv(["nombre"], ("nombre", "rol", "correo"))
    assert exc_cols_d.value.detail == "Faltan columnas obligatorias en el CSV: rol, correo."
    assert csv_parser._extraer_nombres_columnas([" Nombre ", "", "ROL"]) == {"nombre", "rol"}

    # 4. Reglas exactas de importacion_csv_service (mutación >= 80% individual)
    import json
    from dataclasses import FrozenInstanceError
    from sqlalchemy.exc import IntegrityError

    norm_sample = csv_svc._DatosUsuarioNormalizados(
        nombre="Ana",
        cedula="V-123",
        correo="ana@test.com",
        telefono="+58414",
        rol="PROPIETARIO",
        unidad_id=None,
        tipo_ocupante="PROPIETARIO",
        puede_votar_asamblea=True,
        password_plano="Clave12345!",
    )
    with pytest.raises(FrozenInstanceError):
        norm_sample.nombre = "mut"  # type: ignore[misc]

    admin_actor = SimpleNamespace(rol="ADMINISTRADOR")
    presi_actor = SimpleNamespace(rol="PRESIDENTE")
    vice_actor = SimpleNamespace(rol="VICEPRESIDENTE")
    no_rol_actor = SimpleNamespace()
    csv_svc._validar_jerarquia_alta(admin_actor, "PRESIDENTE")  # type: ignore[arg-type]
    csv_svc._validar_jerarquia_alta(presi_actor, "PRESIDENTE")  # type: ignore[arg-type]
    with pytest.raises(ValueError) as exc_rol_inv:
        csv_svc._validar_jerarquia_alta(admin_actor, "FANTASMA")  # type: ignore[arg-type]
    assert str(exc_rol_inv.value) == "Rol no permitido para alta vecinal: FANTASMA."
    with pytest.raises(HTTPException) as exc_esc:
        csv_svc._validar_jerarquia_alta(vice_actor, "PRESIDENTE")  # type: ignore[arg-type]
    assert exc_esc.value.status_code == 403
    assert exc_esc.value.detail == "Solo el Administrador o Presidente puede crear un usuario con rol PRESIDENTE."
    with pytest.raises(HTTPException):
        csv_svc._validar_jerarquia_alta(no_rol_actor, "PRESIDENTE")  # type: ignore[arg-type]

    assert csv_svc._resolver_ocupante_y_voto("PROPIETARIO", None, None) == ("PROPIETARIO", True)
    assert csv_svc._resolver_ocupante_y_voto("PROPIETARIO", "PROPIETARIO", False) == ("PROPIETARIO", False)
    assert csv_svc._resolver_ocupante_y_voto("PROPIETARIO", "inquilino", None) == ("INQUILINO", False)
    assert csv_svc._resolver_ocupante_y_voto("INQUILINO", None, True) == ("INQUILINO", True)
    with pytest.raises(ValueError) as exc_ocu:
        csv_svc._resolver_ocupante_y_voto("PROPIETARIO", "OTRO", None)
    assert str(exc_ocu.value) == "tipo_ocupante debe ser PROPIETARIO o INQUILINO."

    csv_svc._validar_regla_lph_alta("CONSERJE", None, "PROPIETARIO")
    csv_svc._validar_regla_lph_alta("TESORERO", 1, "PROPIETARIO")
    with pytest.raises(ValueError) as exc_lph1:
        csv_svc._validar_regla_lph_alta("TESORERO", None, "PROPIETARIO")
    assert str(exc_lph1.value) == "Los cargos de Junta de Condominio requieren unidad asignada como PROPIETARIO."
    with pytest.raises(ValueError) as exc_lph2:
        csv_svc._validar_regla_lph_alta("TESORERO", 1, "INQUILINO")
    assert str(exc_lph2.value) == "Los cargos de Junta de Condominio requieren unidad asignada como PROPIETARIO."

    for tok in ("true", "1", "si", "sí", "yes", " TRUE "):
        assert csv_svc._parsear_bool_opcional(tok) is True
    for tok in ("false", "0", "no", " NO "):
        assert csv_svc._parsear_bool_opcional(tok) is False
    with pytest.raises(ValueError) as exc_bool:
        csv_svc._parsear_bool_opcional("otro")
    assert str(exc_bool.value) == "puede_votar_asamblea debe ser true o false."

    assert csv_svc._validar_longitud_texto("ab", 2, 4, "Nombre") == "ab"
    assert csv_svc._validar_longitud_texto("abcd", 2, 4, "Nombre") == "abcd"
    with pytest.raises(ValueError) as exc_len1:
        csv_svc._validar_longitud_texto("a", 2, 4, "Nombre")
    assert str(exc_len1.value) == "Nombre inválido (debe tener entre 2 y 4 caracteres)."
    with pytest.raises(ValueError) as exc_len2:
        csv_svc._validar_longitud_texto("abcde", 2, 4, "Nombre")
    assert str(exc_len2.value) == "Nombre inválido (debe tener entre 2 y 4 caracteres)."

    # Fronteras exactas: Nombre (2..120), Cédula (3..30) y Teléfono (5..30, es_telefono=True)
    assert csv_svc._validar_campos_basicos_usuario("An", "V-1", "ANA@Test.COM", "04141") == (
        "An",
        "V-1",
        "ana@test.com",
        "04141",
    )
    assert csv_svc._validar_campos_basicos_usuario("Ana", "V-12", "ana@test.com", "+58414") == (
        "Ana",
        "V-12",
        "ana@test.com",
        "+58414",
    )
    assert csv_svc._validar_campos_basicos_usuario("N" * 120, "C" * 30, "a@b.co", "+" + "9" * 29) == (
        "N" * 120,
        "C" * 30,
        "a@b.co",
        "+" + "9" * 29,
    )
    for bad_args, expected_msg in (
        (("A", "V-1", "a@b.co", "04141"), "Nombre inválido (debe tener entre 2 y 120 caracteres)."),
        (("A" * 121, "V-1", "a@b.co", "04141"), "Nombre inválido (debe tener entre 2 y 120 caracteres)."),
        (("Ana", "V1", "a@b.co", "04141"), "Cédula inválido (debe tener entre 3 y 30 caracteres)."),
        (("Ana", "C" * 31, "a@b.co", "04141"), "Cédula inválido (debe tener entre 3 y 30 caracteres)."),
        (("Ana", "V-1", "a@b.co", "0414"), "Teléfono inválido (debe tener entre 5 y 30 caracteres)."),
        (("Ana", "V-1", "a@b.co", "1" * 31), "Teléfono inválido (debe tener entre 5 y 30 caracteres)."),
    ):
        with pytest.raises(ValueError) as exc_cb:
            csv_svc._validar_campos_basicos_usuario(*bad_args)
        assert str(exc_cb.value) == expected_msg

    assert len(csv_svc._resolver_password_alta(None)) == 14
    assert len(csv_svc._resolver_password_alta("   ")) == 14
    assert csv_svc._resolver_password_alta("12345678") == "12345678"
    assert csv_svc._resolver_password_alta("a" * 128) == "a" * 128
    with pytest.raises(ValueError) as exc_pw1:
        csv_svc._resolver_password_alta("1234567")
    assert str(exc_pw1.value) == "La contraseña temporal debe tener entre 8 y 128 caracteres."
    with pytest.raises(ValueError) as exc_pw2:
        csv_svc._resolver_password_alta("a" * 129)
    assert str(exc_pw2.value) == "La contraseña temporal debe tener entre 8 y 128 caracteres."

    for val in ("1", "true", "yes", "on", " TRUE "):
        monkeypatch.setenv("SMTP_ENABLED", val)
        assert csv_svc._smtp_habilitado_env() is True
    monkeypatch.setenv("SMTP_ENABLED", "false")
    assert csv_svc._smtp_habilitado_env() is False
    monkeypatch.delenv("SMTP_ENABLED", raising=False)
    assert csv_svc._smtp_habilitado_env() is False

    # Notificación SMTP no-op cuando SMTP=false o redis_conn=None, y payload JSON exacto cuando activo
    fake_user = SimpleNamespace(id=7, nombre="Ana", correo="ana@test.com", rol="PROPIETARIO")
    redis_ok = _make_redis_mock()
    await csv_svc._notificar_bienvenida_si_smtp(redis_ok, fake_user)  # type: ignore[arg-type]
    assert redis_ok.rpush.await_count == 0
    monkeypatch.setenv("SMTP_ENABLED", "true")
    await csv_svc._notificar_bienvenida_si_smtp(None, fake_user)  # type: ignore[arg-type]
    await csv_svc._notificar_bienvenida_si_smtp(redis_ok, fake_user)  # type: ignore[arg-type]
    assert redis_ok.rpush.await_count == 1
    mail_payload = json.loads(redis_ok.rpush.await_args.args[1])
    assert mail_payload["destinatarios"] == ["ana@test.com"]
    assert mail_payload["asunto"] == "Bienvenido a Condominio App — Acceso activado"
    assert mail_payload["cuerpo"] == (
        "Hola Ana, su cuenta con rol PROPIETARIO fue creada por la Junta. "
        "Solicite su clave temporal a la administración y cámbiela al iniciar sesión."
    )

    assert csv_svc._resolver_error_fila(HTTPException(status_code=409, detail="Dup"), "FB") == "Dup"
    assert csv_svc._resolver_error_fila(ValueError("Val"), "FB") == "Val"
    assert csv_svc._resolver_error_fila(RuntimeError("x"), "FB") == "FB"

    # Claves ausentes en fila CSV, tipo_ocupante/puede_votar_asamblea explícitos, orden ident y fallback IntegrityError
    engine_csv, factory_csv = await create_sqlite_fk_factory()
    try:
        ctx_csv = await seed_condo_base(factory_csv)
        async with factory_csv() as db_csv:
            presi_csv = await db_csv.get(Usuario, ctx_csv.presidente_id)
            assert presi_csv is not None

            # Claves ausentes en _crear_usuario_desde_fila_csv -> mensajes exactos (sin fallback XXXX)
            with pytest.raises(ValueError) as exc_miss_rol:
                await csv_svc._crear_usuario_desde_fila_csv(db_csv, 1, presi_csv, {})
            assert str(exc_miss_rol.value) == "Rol no permitido para alta vecinal: ."

            with pytest.raises(ValueError) as exc_miss_nom:
                await csv_svc._crear_usuario_desde_fila_csv(db_csv, 1, presi_csv, {"rol": "CONSERJE"})
            assert str(exc_miss_nom.value) == "Nombre inválido (debe tener entre 2 y 120 caracteres)."

            with pytest.raises(ValueError) as exc_miss_ced:
                await csv_svc._crear_usuario_desde_fila_csv(db_csv, 1, presi_csv, {"rol": "CONSERJE", "nombre": "Ana"})
            assert str(exc_miss_ced.value) == "Cédula inválido (debe tener entre 3 y 30 caracteres)."

            with pytest.raises(ValueError) as exc_miss_tel:
                await csv_svc._crear_usuario_desde_fila_csv(
                    db_csv, 1, presi_csv, {"rol": "CONSERJE", "nombre": "Ana", "cedula": "V-123"}
                )
            assert str(exc_miss_tel.value) == "Teléfono inválido (debe tener entre 5 y 30 caracteres)."

            with pytest.raises(ValueError) as exc_miss_cor:
                await csv_svc._crear_usuario_desde_fila_csv(
                    db_csv,
                    1,
                    presi_csv,
                    {"rol": "CONSERJE", "nombre": "Ana", "cedula": "V-123", "telefono": "+5841411"},
                )
            assert "correo" in str(exc_miss_cor.value).lower() or "@" in str(exc_miss_cor.value)

            # Fila mínima con solo las 5 columnas requeridas (sin unidad_identificador, tipo_ocupante ni puede_votar)
            u_min, correo_min, _pwd_min = await csv_svc._crear_usuario_desde_fila_csv(
                db_csv,
                1,
                presi_csv,
                {
                    "rol": "CONSERJE",
                    "nombre": "Minimo Csv",
                    "cedula": "V-9090001",
                    "correo": "minimo.csv@condo.test",
                    "telefono": "+584149090001",
                },
            )
            assert correo_min == "minimo.csv@condo.test"
            assert u_min.unidad_activa_id is None

            # Fila con tipo_ocupante="INQUILINO" y puede_votar_asamblea="false" verificados en ContratoOcupacion
            u_opt, _c_opt, _p_opt = await csv_svc._crear_usuario_desde_fila_csv(
                db_csv,
                1,
                presi_csv,
                {
                    "rol": "PROPIETARIO",
                    "nombre": "Prop Inq",
                    "cedula": "V-9090002",
                    "correo": "propinq.csv@condo.test",
                    "telefono": "+584149090002",
                    "unidad_identificador": "1-A",
                    "tipo_ocupante": "INQUILINO",
                    "puede_votar_asamblea": "false",
                },
            )
            contrato_opt = (
                (await db_csv.execute(select(ContratoOcupacion).where(ContratoOcupacion.usuario_id == u_opt.id)))
                .scalars()
                .one()
            )
            assert contrato_opt.tipo_ocupante == "INQUILINO"
            assert contrato_opt.puede_votar_asamblea is False

            # Orden exacto de identificador en error: correo -> cedula -> fila-{n}
            r_id1, u_id1 = await csv_svc._procesar_fila_usuario_csv(
                db_csv, 1, presi_csv, 4, {"correo": "bad@t.com", "cedula": "V-111", "rol": "INVALIDO"}
            )
            assert u_id1 is None and r_id1.identificador == "bad@t.com"
            r_id2, u_id2 = await csv_svc._procesar_fila_usuario_csv(
                db_csv, 1, presi_csv, 5, {"correo": "", "cedula": "V-222", "rol": "INVALIDO"}
            )
            assert u_id2 is None and r_id2.identificador == "V-222"
            r_id3, u_id3 = await csv_svc._procesar_fila_usuario_csv(
                db_csv, 1, presi_csv, 7, {"correo": "", "cedula": "", "rol": "INVALIDO"}
            )
            assert u_id3 is None and r_id3.identificador == "fila-7"

            # IntegrityError en _procesar_fila_usuario_csv retorna mensaje exacto de fallback
            async def _raise_integrity(*_a: Any, **_kw: Any) -> Any:
                raise IntegrityError("INSERT", {}, Exception("unique"))

            monkeypatch.setattr(csv_svc, "_crear_usuario_desde_fila_csv", _raise_integrity)
            r_int, u_int = await csv_svc._procesar_fila_usuario_csv(db_csv, 1, presi_csv, 8, {"correo": "int@t.com"})
            assert u_int is None
            assert r_int.estado == "ERROR"
            assert r_int.detalle == "Conflicto de unicidad en base de datos."
    finally:
        await engine_csv.dispose()

    # 5. Reglas exactas y fronteras de importacion_unidades_csv_service
    assert csv_units_svc._convertir_decimal_acotado("0", "alicuota", Decimal("0.0001"), Decimal("100.0000")) == Decimal(
        "0.0000"
    )
    assert csv_units_svc._convertir_decimal_acotado(
        "100.0000", "alicuota", Decimal("0.0001"), Decimal("100.0000")
    ) == Decimal("100.0000")
    assert csv_units_svc._convertir_decimal_acotado(
        "5.12345", "alicuota", Decimal("0.0001"), Decimal("100.0000")
    ) == Decimal("5.1235")
    for bad in ("NaN", "Infinity", "-0.0001", "100.0001"):
        with pytest.raises(ValueError, match=r"alicuota fuera de rango permitido \[0, 100\.0000\]\."):
            csv_units_svc._convertir_decimal_acotado(bad, "alicuota", Decimal("0.0001"), Decimal("100.0000"))
    with pytest.raises(ValueError, match=r"Valor numérico inválido en cuota\."):
        csv_units_svc._convertir_decimal_acotado("no-num", "cuota", Decimal("0.01"), Decimal("100"))
    with pytest.raises(ValueError, match=r"El campo alicuota es obligatorio\."):
        csv_units_svc._parsear_decimal_requerido(
            "  ", etiqueta="alicuota", quant=Decimal("0.0001"), maximo=Decimal("100")
        )
    assert (
        csv_units_svc._parsear_decimal_opcional("  ", etiqueta="cuota", quant=Decimal("0.01"), maximo=Decimal("100"))
        is None
    )
    assert csv_units_svc._parsear_decimal_opcional(
        "12.345", etiqueta="cuota", quant=Decimal("0.01"), maximo=Decimal("100")
    ) == Decimal("12.35")

    assert csv_units_svc._validar_identidad_unidad_fila(
        {"estructura_nombre": "AB", "estructura_tipo": "EDIFICIO", "identificador": "1"}
    ) == ("AB", "TORRE", "1")
    with pytest.raises(ValueError, match="estructura_nombre e identificador son obligatorios."):
        csv_units_svc._validar_identidad_unidad_fila(
            {"estructura_nombre": "A", "estructura_tipo": "TORRE", "identificador": "1"}
        )
    with pytest.raises(ValueError, match="estructura_nombre e identificador son obligatorios."):
        csv_units_svc._validar_identidad_unidad_fila(
            {"estructura_nombre": "AB", "estructura_tipo": "TORRE", "identificador": ""}
        )
    with pytest.raises(ValueError, match="Tipo de estructura inválido: NAVE."):
        csv_units_svc._validar_identidad_unidad_fila(
            {"estructura_nombre": "Torre", "estructura_tipo": "NAVE", "identificador": "1"}
        )

    parsed_min = csv_units_svc._parsear_fila_unidad(
        {"estructura_nombre": "Torre Min", "estructura_tipo": "BLOQUE", "identificador": "B-1", "alicuota": "2.5"}
    )
    assert parsed_min.estructura_nombre == "Torre Min"
    assert parsed_min.estructura_tipo == "BLOQUE"
    assert parsed_min.identificador == "B-1"
    assert parsed_min.alicuota == Decimal("2.5000")
    assert parsed_min.cuota_fija_usd is None
    assert parsed_min.estacionamiento_codigos == ()
    assert parsed_min.estacionamiento_ubicacion == "General"
    assert parsed_min.estacionamiento_tipo == "TECHADO"
    assert parsed_min.estacionamiento_alicuota == Decimal("0.0000")
    assert parsed_min.estacionamiento_tarifa_usd is None
    assert parsed_min.maletero_codigo is None
