"""Pruebas unitarias de autenticación, registro, refresh rotation y lockout con SQLite FK real."""

import hashlib
import json
from collections.abc import AsyncIterator, Generator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

import pytest
import redis.asyncio as aioredis
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.database import get_db
from src.main import app
from src.models import ContratoOcupacion, Unidad, Usuario
from src.redis_client import (
    acquire_idempotency_slot,
    build_scoped_idempotency_key,
    get_redis_client,
    is_session_id_revoked,
    is_user_session_revoked,
    mark_refresh_jti_used,
    reset_local_security_state,
)
from src.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    generate_csrf_token,
    get_password_hash,
)
from tests._sqlite_helpers import SeededCondoContext, create_sqlite_fk_factory, seed_condo_base


@pytest.fixture(autouse=True)
def _limpiar_estado_auth() -> Generator[None]:
    """Aísla el estado local de Redis en memoria y overrides entre pruebas."""
    app.dependency_overrides.clear()
    reset_local_security_state()
    try:
        yield
    finally:
        app.dependency_overrides.clear()
        reset_local_security_state()


@asynccontextmanager
async def _entorno_auth() -> AsyncIterator[tuple[async_sessionmaker[AsyncSession], SeededCondoContext, AsyncClient]]:
    """Prepara SQLite FK real y cliente HTTP asíncrono con limpieza obligatoria en try...finally."""
    engine, factory = await create_sqlite_fk_factory()
    try:
        ctx = await seed_condo_base(factory)

        async def _override_get_db() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                yield session

        app.dependency_overrides[get_db] = _override_get_db
        app.dependency_overrides[get_redis_client] = lambda: None
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
            yield factory, ctx, ac
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_register_user_success() -> None:
    """Valida el registro exitoso persistiendo Usuario FANTASMA y ContratoOcupacion en SQLite FK."""
    async with _entorno_auth() as (factory, ctx, ac):
        payload = {
            "nombre": "Pedro QA",
            "cedula": "V-9999999",
            "correo": "pedro@test.com",
            "telefono": "12345",
            "password": "Mypassword1!",
            "unidad_solicitada_id": ctx.unidad_a_id,
            "tipo_ocupante_solicitado": "PROPIETARIO",
        }
        headers = {"Idempotency-Key": "123e4567-e89b-12d3-a456-426614174000"}
        response = await ac.post("/api/auth/register", json=payload, headers=headers)

        assert response.status_code == 201
        assert response.json()["es_activo"] is False
        assert response.json()["rol"] == "FANTASMA"
        async with factory() as session:
            usr = (await session.execute(select(Usuario).where(Usuario.correo == "pedro@test.com"))).scalars().first()
            assert usr is not None
            contrato = (
                (await session.execute(select(ContratoOcupacion).where(ContratoOcupacion.usuario_id == usr.id)))
                .scalars()
                .first()
            )
            assert contrato is not None and contrato.es_activo is False


@pytest.mark.asyncio
async def test_register_user_duplicate_idempotency_key() -> None:
    """Falla con 409 Conflict si la Idempotency-Key ya fue adquirida en Redis/memoria."""
    async with _entorno_auth() as (_, ctx, ac):
        payload = {
            "nombre": "Pedro Duplicado",
            "cedula": "V-9999999",
            "correo": "pedro@test.com",
            "telefono": "12345",
            "password": "Mypassword1!",
            "unidad_solicitada_id": ctx.unidad_a_id,
            "tipo_ocupante_solicitado": "PROPIETARIO",
        }
        key = "123e4567-e89b-12d3-a456-426614174000"
        raw_body = json.dumps(payload).encode("utf-8")
        redis_key = build_scoped_idempotency_key(1, 0, "register", key)
        await acquire_idempotency_slot(None, redis_key, hashlib.sha256(raw_body).hexdigest())

        response = await ac.post(
            "/api/auth/register",
            content=raw_body,
            headers={"Idempotency-Key": key, "Content-Type": "application/json"},
        )

        assert response.status_code == 409
        assert "Petición duplicada detectada" in response.json()["detail"]


@pytest.mark.asyncio
async def test_register_user_already_registered() -> None:
    """Falla con 409 si el usuario (correo o cédula) ya existe en base de datos."""
    async with _entorno_auth() as (_, ctx, ac):
        payload = {
            "nombre": "Pedro Ya Existe",
            "cedula": "V-9999999",
            "correo": "prop@condo.test",
            "telefono": "12345",
            "password": "Mypassword1!",
            "unidad_solicitada_id": ctx.unidad_a_id,
            "tipo_ocupante_solicitado": "PROPIETARIO",
        }
        headers = {"Idempotency-Key": "unique-idempotency-key-1"}
        response = await ac.post("/api/auth/register", json=payload, headers=headers)

        assert response.status_code == 409
        assert "Usuario ya registrado" in response.json()["detail"]


@pytest.mark.asyncio
async def test_register_missing_idempotency_key() -> None:
    """Falla con 422 si no se envía el header de idempotencia."""
    async with _entorno_auth() as (_, ctx, ac):
        payload = {
            "nombre": "Pedro QA",
            "cedula": "V-9999999",
            "correo": "pedro@test.com",
            "telefono": "12345",
            "password": "Mypassword1!",
            "unidad_solicitada_id": ctx.unidad_a_id,
            "tipo_ocupante_solicitado": "PROPIETARIO",
        }
        response = await ac.post("/api/auth/register", json=payload)
        assert response.status_code == 422


@pytest.mark.asyncio
async def test_register_user_db_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simula una falla catastrófica en la BD durante el registro y verifica rollback real."""
    async with _entorno_auth() as (factory, ctx, ac):
        payload = {
            "nombre": "Pedro Error",
            "cedula": "V-1111111",
            "correo": "error@test.com",
            "telefono": "123",
            "password": "Mypassword1!",
            "unidad_solicitada_id": ctx.unidad_a_id,
            "tipo_ocupante_solicitado": "PROPIETARIO",
        }
        headers = {"Idempotency-Key": "123e4567-e89b-12d3-a456-426614174001"}

        async with factory() as real_session:

            async def _fallar_commit() -> None:
                raise SQLAlchemyError("DB Connection Lost")

            monkeypatch.setattr(real_session, "commit", _fallar_commit)
            app.dependency_overrides[get_db] = lambda: real_session
            response = await ac.post("/api/auth/register", json=payload, headers=headers)

        assert response.status_code == 500
        assert "Error en base de datos" in response.json()["detail"]
        async with factory() as check_session:
            stmt_cnt = select(func.count()).select_from(Usuario).where(Usuario.correo == "error@test.com")
            total = (await check_session.execute(stmt_cnt)).scalar_one()
            assert total == 0


@pytest.mark.asyncio
async def test_register_user_integrity_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un error de integridad en BD se traduce en 400 (dato inválido), nunca en 500."""
    async with _entorno_auth() as (factory, ctx, ac):
        payload = {
            "nombre": "Pedro Integridad",
            "cedula": "V-2222222",
            "correo": "integridad@test.com",
            "telefono": "123",
            "password": "Mypassword1!",
            "unidad_solicitada_id": ctx.unidad_a_id,
            "tipo_ocupante_solicitado": "PROPIETARIO",
        }
        headers = {"Idempotency-Key": "integridad-key-1"}

        async with factory() as real_session:

            async def _fallar_integridad() -> None:
                raise IntegrityError("INSERT usuarios", {}, Exception("duplicado"))

            monkeypatch.setattr(real_session, "commit", _fallar_integridad)
            app.dependency_overrides[get_db] = lambda: real_session
            response = await ac.post("/api/auth/register", json=payload, headers=headers)

        assert response.status_code == 400
        assert "Datos inválidos o duplicados" in response.json()["detail"]


@pytest.mark.asyncio
async def test_login_set_httponly_cookie() -> None:
    """Valida un login exitoso contra SQLite verificando la creación de la cookie HttpOnly."""
    async with _entorno_auth() as (_, _, ac):
        payload = {"correo": "pres@condo.test", "password": "ClaveReal11X!"}
        response = await ac.post("/api/auth/login", json=payload)

        assert response.status_code == 200
        cookies = response.headers.get_list("set-cookie")
        assert any("access_token" in c and "HttpOnly" in c for c in cookies)


@pytest.mark.asyncio
async def test_login_invalid_credentials() -> None:
    """Valida un login con credenciales erróneas devolviendo 401."""
    async with _entorno_auth() as (_, _, ac):
        payload = {"correo": "noexiste@test.com", "password": "WrongPass123!"}
        response = await ac.post("/api/auth/login", json=payload)

        assert response.status_code == 401
        assert "Credenciales inválidas" in response.json()["detail"]


@pytest.mark.asyncio
async def test_me_without_cookie_fails() -> None:
    """Llamada a /api/auth/me sin cookie debe responder 401."""
    async with _entorno_auth() as (_, _, ac):
        response = await ac.get("/api/auth/me")
        assert response.status_code == 401
        assert "No autenticado" in response.json()["detail"]


@pytest.mark.asyncio
async def test_me_with_valid_token_success() -> None:
    """Llamada a /api/auth/me con token válido y usuario FANTASMA real en SQLite."""
    async with _entorno_auth() as (factory, _, ac):
        async with factory() as session:
            pedro = Usuario(
                condominio_id=1,
                nombre="Pedro QA",
                cedula="V-9998887",
                correo="pedro@test.com",
                telefono="0414",
                password_hash=get_password_hash("ClavePedro1!"),
                es_activo=False,
                rol="FANTASMA",
            )
            session.add(pedro)
            await session.commit()
            pedro_id = pedro.id

        token = create_access_token(data={"sub": "pedro@test.com", "rol": "FANTASMA", "id": pedro_id})
        ac.cookies.set("access_token", f"Bearer {token}")
        response = await ac.get("/api/auth/me")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == pedro_id
        assert data["correo"] == "pedro@test.com"
        assert data["rol"] == "FANTASMA"
        assert data["es_activo"] is False


@pytest.mark.asyncio
async def test_me_with_expired_token() -> None:
    """Llamada a /api/auth/me con token expirado debe responder 401."""
    async with _entorno_auth() as (_, _, ac):
        expired_token = create_access_token(data={"sub": "expired@test.com"}, expires_delta=timedelta(seconds=-10))
        ac.cookies.set("access_token", f"Bearer {expired_token}")
        response = await ac.get("/api/auth/me")

        assert response.status_code == 401
        assert "Token expirado" in response.json()["detail"]


@pytest.mark.asyncio
async def test_me_with_invalid_token() -> None:
    """Llamada a /api/auth/me con token adulterado/inválido debe responder 401."""
    async with _entorno_auth() as (_, _, ac):
        ac.cookies.set("access_token", "Bearer token_completamente_invalido")
        response = await ac.get("/api/auth/me")

        assert response.status_code == 401
        assert "Token inválido" in response.json()["detail"]


@pytest.mark.asyncio
async def test_logout_revokes_session_and_clears_cookies() -> None:
    """POST /api/auth/logout revoca sid/jti en KeyDB sin afectar otros dispositivos."""
    async with _entorno_auth() as (_, _, ac):
        access = create_access_token({"sub": "logout@test.com", "rol": "PROPIETARIO", "id": 77, "sid": "sid-logout-1"})
        refresh = create_refresh_token({"sub": "logout@test.com", "id": 77, "sid": "sid-logout-1"})
        jti = str(decode_refresh_token(refresh)["jti"])
        ac.cookies.set("access_token", f"Bearer {access}")
        ac.cookies.set("refresh_token", refresh)

        res = await ac.post("/api/auth/logout")
        assert res.status_code == 200
        assert res.json()["message"] == "Sesión cerrada exitosamente"
        assert res.headers.get("clear-site-data") == '"cookies", "storage", "cache"'
        assert await is_session_id_revoked(None, "sid-logout-1") is True
        assert await is_user_session_revoked(None, 77) is False
        assert await mark_refresh_jti_used(None, jti) is False


@pytest.mark.asyncio
async def test_refresh_token_rotation_grace_period_and_replay() -> None:
    """POST /api/auth/refresh rota refresh_token, soporta grace period 5s y revoca en replay tardío."""
    async with _entorno_auth() as (_, ctx, ac):
        res_missing = await ac.post("/api/auth/refresh")
        assert res_missing.status_code == 401

        expired_refresh = create_refresh_token(
            {"sub": "prop@condo.test", "id": ctx.propietario_id, "sid": "sid-ref-1"},
            expires_delta=timedelta(seconds=-5),
        )
        res_exp = await ac.post("/api/auth/refresh", headers={"Authorization": f"Bearer {expired_refresh}"})
        assert res_exp.status_code == 401
        assert "expirado" in res_exp.json()["detail"]

        res_bad = await ac.post("/api/auth/refresh", headers={"Authorization": "Bearer invalido"})
        assert res_bad.status_code == 401

        incomplete_refresh = create_refresh_token({"id": ctx.propietario_id, "sid": "sid-no-sub"})
        res_nosub = await ac.post("/api/auth/refresh", headers={"Authorization": f"Bearer {incomplete_refresh}"})
        assert res_nosub.status_code == 401

        no_jti_access = create_access_token({"sub": "prop@condo.test", "id": ctx.propietario_id, "sid": "sid-ref-1"})
        res_missing_jti = await ac.post("/api/auth/refresh", headers={"Authorization": f"Bearer {no_jti_access}"})
        assert res_missing_jti.status_code == 401

        kv: dict[str, str] = {}

        class _FakeRedis:
            async def set(self, key: str, value: str, nx: bool = False, ex: int | None = None) -> bool:
                _ = ex
                if nx and key in kv:
                    return False
                kv[key] = value
                return True

            async def get(self, key: str) -> str | None:
                return kv.get(key)

        app.dependency_overrides[get_redis_client] = lambda: _FakeRedis()

        valid_refresh = create_refresh_token({"sub": "prop@condo.test", "id": ctx.propietario_id, "sid": "sid-ref-1"})
        ac.cookies.set("refresh_token", valid_refresh)

        res_ok = await ac.post("/api/auth/refresh")
        assert res_ok.status_code == 200
        assert res_ok.headers.get("x-csrf-token")

        # Segunda pestaña concurrente aún con el token previo dentro del grace period de 5s
        ac.cookies.clear()
        ac.cookies.set("refresh_token", valid_refresh)
        res_grace = await ac.post("/api/auth/refresh")
        assert res_grace.status_code == 200
        assert res_grace.json()["csrf_token"] == res_ok.json()["csrf_token"]

        # Expirado el grace period -> replay tardío revoca usuario/sid y devuelve 401 con Clear-Site-Data
        for key in [k for k in kv if k.startswith("grace_period:")]:
            del kv[key]
        ac.cookies.clear()
        ac.cookies.set("refresh_token", valid_refresh)
        res_replay = await ac.post("/api/auth/refresh")
        assert res_replay.status_code == 401
        assert "reutilizado" in res_replay.json()["detail"]
        assert res_replay.headers.get("clear-site-data") == '"cookies", "storage", "cache"'
        assert kv.get(f"revoked_user:{ctx.propietario_id}") == "1"
        assert kv.get("revoked_sid:sid-ref-1") == "1"


@pytest.mark.asyncio
async def test_me_real_orm_usuario_and_revoked_sid() -> None:
    """GET /api/auth/me resuelve cedula, telefono, unidad_activa_id y rechaza SID revocado o sin sub."""
    async with _entorno_auth() as (_, ctx, ac):
        token_no_sub = create_access_token(data={"rol": "PROPIETARIO"})
        ac.cookies.set("access_token", f"Bearer {token_no_sub}")
        res_no_sub = await ac.get("/api/auth/me")
        assert res_no_sub.status_code == 401

        sid_unico = f"sid-rev-{uuid4().hex[:8]}"
        token_revoked = create_access_token(data={"sub": "prop@condo.test", "id": ctx.propietario_id, "sid": sid_unico})
        ac.cookies.clear()
        ac.cookies.set("access_token", f"Bearer {token_revoked}")
        ok_resp = await ac.get("/api/auth/me")
        assert ok_resp.status_code == 200
        body = ok_resp.json()
        assert body["cedula"] == "V-10000006"
        assert body["telefono"] == "+584140000100"
        assert body["unidad_activa_id"] == ctx.unidad_a_id
        assert ok_resp.headers.get("x-csrf-token") == generate_csrf_token(sid_unico)

        # Revocamos mediante logout y validamos rechazo 401 por SID revocado
        await ac.post("/api/auth/logout")
        ac.cookies.set("access_token", f"Bearer {token_revoked}")
        revoked_resp = await ac.get("/api/auth/me")
        assert revoked_resp.status_code == 401


@pytest.mark.asyncio
async def test_login_lockout_429_and_short_idempotency_key() -> None:
    """Lockout 429 tras 5 fallos (ip, correo) y rechazo 422 de Idempotency-Key < 8 caracteres."""
    async with _entorno_auth() as (_, ctx, ac):
        uid = uuid4()
        hdrs = {"X-Forwarded-For": f"203.{uid.bytes[0]}.{uid.bytes[1]}.{uid.bytes[2] % 250 + 1}"}
        correo_brute = f"brute-{uid.hex[:8]}@test.com"
        for _ in range(5):
            r = await ac.post(
                "/api/auth/login",
                json={"correo": correo_brute, "password": "WrongPass123!"},
                headers=hdrs,
            )
            assert r.status_code == 401

        blocked = await ac.post(
            "/api/auth/login",
            json={"correo": correo_brute, "password": "WrongPass123!"},
            headers=hdrs,
        )
        assert blocked.status_code == 429
        assert "Demasiados intentos" in blocked.json()["detail"]

        res_short = await ac.post(
            "/api/auth/register",
            json={
                "nombre": "Corto",
                "cedula": "V-9991112",
                "correo": "corto@test.com",
                "telefono": "0414",
                "password": "Mypassword1!",
                "unidad_solicitada_id": ctx.unidad_a_id,
                "tipo_ocupante_solicitado": "PROPIETARIO",
            },
            headers={"Idempotency-Key": "short"},
        )
        assert res_short.status_code == 422


class _QueueFakeRedis:
    """Fake Redis mínimo con kv + cola RPUSH para probar forgot/reset-password sin KeyDB real."""

    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.lists: dict[str, list[str]] = {}

    async def get(self, key: str) -> str | None:
        return self.kv.get(key)

    async def set(self, key: str, value: str, *, nx: bool = False, ex: int | None = None) -> bool:
        del ex
        if nx and key in self.kv:
            return False
        self.kv[key] = value
        return True

    async def getdel(self, key: str) -> str | None:
        return self.kv.pop(key, None)

    async def delete(self, *keys: str) -> int:
        return sum(1 for k in keys if self.kv.pop(k, None) is not None)

    async def eval(self, script: str, numkeys: int, *keys_and_args: Any) -> Any:
        del script
        assert numkeys == 1
        key = str(keys_and_args[0])
        if len(keys_and_args) == 1:
            return self.kv.pop(key, None)
        val = int(self.kv.get(key, "0")) + 1
        self.kv[key] = str(val)
        return val

    async def rpush(self, key: str, *values: str) -> int:
        bucket = self.lists.setdefault(key, [])
        bucket.extend(values)
        return len(bucket)


@pytest.mark.asyncio
async def test_forgot_and_reset_password_anti_enumeracion_y_epoch() -> None:
    """Verifica anti-enumeración en forgot-password, token único uso y revocación por epoch."""
    async with _entorno_auth() as (factory, ctx, ac):
        fake_redis = _QueueFakeRedis()
        app.dependency_overrides[get_redis_client] = lambda: cast(aioredis.Redis, fake_redis)

        # Login inicial para obtener sesión previa
        res_login_0 = await ac.post(
            "/api/auth/login",
            json={"correo": "prop@condo.test", "password": "ClaveReal11X!"},
        )
        assert res_login_0.status_code == 200
        csrf_0 = res_login_0.json()["csrf_token"]

        # Correo inexistente y usuario FANTASMA devuelven 200 idéntico sin encolar correo
        async with factory() as session:
            session.add(
                Usuario(
                    condominio_id=1,
                    nombre="Fantasma",
                    cedula="V-7770001",
                    correo="fantasma@example.com",
                    telefono="0414",
                    password_hash=get_password_hash("ClaveSeguraFantasma1!"),
                    es_activo=False,
                    rol="FANTASMA",
                )
            )
            await session.commit()

        r_unknown = await ac.post("/api/auth/forgot-password", json={"correo": "noexiste@example.com"})
        r_ghost = await ac.post("/api/auth/forgot-password", json={"correo": "fantasma@example.com"})
        assert r_unknown.status_code == 200
        assert r_ghost.status_code == 200
        assert r_unknown.json()["mensaje"] == r_ghost.json()["mensaje"]
        assert fake_redis.lists.get("queue:notifications", []) == []

        # Usuario activo con cookie previa no requiere CSRF en forgot-password y normaliza mayúsculas del correo
        r_ok = await ac.post("/api/auth/forgot-password", json={"correo": "Prop@condo.test"})
        assert r_ok.status_code == 200
        assert r_ok.json()["mensaje"] == r_unknown.json()["mensaje"]
        encolados = fake_redis.lists.get("queue:notifications", [])
        assert len(encolados) == 1
        evento = json.loads(encolados[0])
        assert evento["destinatarios"] == ["prop@condo.test"]
        token_reset = evento["cuerpo"].split(": ")[-1].strip()
        assert len(token_reset) >= 32

        # Cooldown por correo evita spam en queue:notifications conservando respuesta 200 uniforme
        r_spam = await ac.post("/api/auth/forgot-password", json={"correo": "prop@condo.test"})
        r_spam_case = await ac.post("/api/auth/forgot-password", json={"correo": "PROP@condo.test"})
        assert r_spam.status_code == 200
        assert r_spam_case.status_code == 200
        assert r_spam.json()["mensaje"] == r_ok.json()["mensaje"]
        assert r_spam_case.json()["mensaje"] == r_ok.json()["mensaje"]
        assert len(fake_redis.lists.get("queue:notifications", [])) == 1

        # Consumir token en /api/auth/reset-password (exento de CSRF)
        r_reset = await ac.post(
            "/api/auth/reset-password",
            json={"token": token_reset, "nueva_password": "ClaveSeguraNueva123!"},
        )
        assert r_reset.status_code == 200

        # Reutilizar el mismo token falla con 401 y detalle exacto
        r_replay = await ac.post(
            "/api/auth/reset-password",
            json={"token": token_reset, "nueva_password": "ClaveSeguraOtra123!"},
        )
        assert r_replay.status_code == 401
        assert r_replay.json()["detail"] == "Token de recuperación inválido o expirado."

        # La sesión previa queda invalidada (401) tras bump de epoch, pero el nuevo login funciona
        assert (await ac.get("/api/auth/me")).status_code == 401
        assert (await ac.post("/api/auth/refresh")).status_code == 401

        ac.cookies.clear()
        r_login_new = await ac.post(
            "/api/auth/login",
            json={"correo": "prop@condo.test", "password": "ClaveSeguraNueva123!"},
        )
        assert r_login_new.status_code == 200
        data_new = r_login_new.json()
        assert data_new["debe_cambiar_password"] is False
        assert data_new["unidad_activa_id"] == ctx.unidad_a_id
        assert data_new["csrf_token"] != csrf_0
        assert (await ac.get("/api/auth/me")).status_code == 200


@pytest.mark.asyncio
async def test_change_password_autenticado_y_rotacion_sesion() -> None:
    """POST /api/auth/change-password valida clave actual, limpia flag y rota sesiones."""
    async with _entorno_auth() as (factory, ctx, ac):
        async with factory() as session:
            prop = await session.get(Usuario, ctx.propietario_id)
            assert prop is not None
            prop.debe_cambiar_password = True
            await session.commit()

        r_login = await ac.post(
            "/api/auth/login",
            json={"correo": "prop@condo.test", "password": "ClaveReal11X!"},
        )
        assert r_login.status_code == 200
        assert r_login.json()["debe_cambiar_password"] is True
        csrf_tok = r_login.json()["csrf_token"]
        other_tok = create_access_token(
            {"sub": "prop@condo.test", "id": ctx.propietario_id, "rol": "PROPIETARIO", "sid": "other-sid", "sv": 0}
        )

        # Contraseña actual incorrecta -> 400
        r_bad = await ac.post(
            "/api/auth/change-password",
            headers={"X-CSRF-Token": csrf_tok, "Idempotency-Key": "chg-bad-0001"},
            json={"password_actual": "PasswordErroneo123!", "nueva_password": "ClaveSeguraCambiada1!"},
        )
        assert r_bad.status_code == 400

        # Mientras debe_cambiar_password=True: /refresh conserva la bandera y rutas de negocio retornan 403
        r_ref = await ac.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf_tok})
        assert r_ref.status_code == 200
        assert r_ref.json()["debe_cambiar_password"] is True
        assert r_ref.json()["unidad_activa_id"] == ctx.unidad_a_id
        csrf_tok = r_ref.json()["csrf_token"]

        assert (await ac.get("/api/finanzas/resumen")).status_code == 403
        assert (
            await ac.put(
                "/api/auth/unidad-activa",
                headers={"X-CSRF-Token": csrf_tok, "Idempotency-Key": "chg-unit-block-1"},
                json={"unidad_id": ctx.unidad_a_id},
            )
        ).status_code == 403

        # Reutilizar exactamente la misma contraseña actual -> 400
        r_same = await ac.post(
            "/api/auth/change-password",
            headers={"X-CSRF-Token": csrf_tok, "Idempotency-Key": "chg-same-0001"},
            json={"password_actual": "ClaveReal11X!", "nueva_password": "ClaveReal11X!"},
        )
        assert r_same.status_code == 400

        # Cambio exitoso -> 200, limpia debe_cambiar_password, restaura negocio e invalida sesión previa
        r_chg = await ac.post(
            "/api/auth/change-password",
            headers={"X-CSRF-Token": csrf_tok, "Idempotency-Key": "chg-ok-0001"},
            json={"password_actual": "ClaveReal11X!", "nueva_password": "ClaveSeguraCambiada1!"},
        )
        assert r_chg.status_code == 200
        assert r_chg.json()["debe_cambiar_password"] is False
        assert (await ac.get("/api/finanzas/resumen")).status_code == 200

        # Cookie renovada permite /api/auth/me; token de otro dispositivo queda en 401
        r_me = await ac.get("/api/auth/me")
        assert r_me.status_code == 200
        assert r_me.json()["debe_cambiar_password"] is False

        ac.cookies.clear()
        r_other = await ac.get("/api/auth/me", headers={"Authorization": f"Bearer {other_tok}"})
        assert r_other.status_code == 401


@pytest.mark.asyncio
async def test_multi_inmueble_unidad_activa_y_contrato_cerrado() -> None:
    """PUT /api/auth/unidad-activa valida contrato activo y actualiza /login y /me."""
    async with _entorno_auth() as (factory, ctx, ac):
        async with factory() as session:
            unidad_c = Unidad(
                condominio_id=1,
                identificador="1-C",
                estructura_id=ctx.estructura_id,
                alicuota=Decimal("15.0000"),
            )
            unidad_ajena = Unidad(
                condominio_id=1,
                identificador="9-Z",
                estructura_id=ctx.estructura_id,
                alicuota=Decimal("10.0000"),
            )
            session.add_all([unidad_c, unidad_ajena])
            await session.flush()
            session.add(
                ContratoOcupacion(
                    condominio_id=1,
                    usuario_id=ctx.propietario_id,
                    unidad_id=unidad_c.id,
                    tipo_ocupante="INQUILINO",
                    es_activo=True,
                    puede_votar_asamblea=False,
                )
            )
            await session.commit()
            unidad_c_id = unidad_c.id
            unidad_ajena_id = unidad_ajena.id

        r_login = await ac.post(
            "/api/auth/login",
            json={"correo": "prop@condo.test", "password": "ClaveReal11X!"},
        )
        assert r_login.status_code == 200
        csrf_tok = r_login.json()["csrf_token"]
        unidades_login = r_login.json()["unidades_ocupadas"]
        assert [u["id"] for u in unidades_login] == [unidad_c_id, ctx.unidad_a_id]
        assert unidades_login[0] == {
            "id": unidad_c_id,
            "identificador": "1-C",
            "tipo": "INQUILINO",
            "alicuota": "15.0000",
        }

        # Cambiar a unidad sin contrato activo -> 403 con detalle exacto
        r_forbidden = await ac.put(
            "/api/auth/unidad-activa",
            headers={"X-CSRF-Token": csrf_tok, "Idempotency-Key": "unit-forb-001"},
            json={"unidad_id": unidad_ajena_id},
        )
        assert r_forbidden.status_code == 403
        assert r_forbidden.json()["detail"] == "No tienes un contrato de ocupación activo para la unidad seleccionada."

        # Cambiar a la segunda unidad de la lista (ctx.unidad_a_id) valida búsqueda preferida != ocupadas[0]
        r_switch_a = await ac.put(
            "/api/auth/unidad-activa",
            headers={"X-CSRF-Token": csrf_tok, "Idempotency-Key": "unit-ok-000"},
            json={"unidad_id": ctx.unidad_a_id},
        )
        assert r_switch_a.status_code == 200
        assert r_switch_a.json()["unidad_activa_id"] == ctx.unidad_a_id

        # Cambiar a unidad_c con contrato activo -> 200 y persiste
        r_switch = await ac.put(
            "/api/auth/unidad-activa",
            headers={"X-CSRF-Token": csrf_tok, "Idempotency-Key": "unit-ok-001"},
            json={"unidad_id": unidad_c_id},
        )
        assert r_switch.status_code == 200
        assert r_switch.json()["unidad_activa_id"] == unidad_c_id

        r_me = await ac.get("/api/auth/me")
        assert r_me.status_code == 200
        assert r_me.json()["unidad_activa_id"] == unidad_c_id

        # Si se cierra el contrato de unidad_c, /me vuelve automáticamente a unidad_a
        async with factory() as session:
            contrato_c = (
                await session.execute(
                    select(ContratoOcupacion).where(
                        ContratoOcupacion.usuario_id == ctx.propietario_id,
                        ContratoOcupacion.unidad_id == unidad_c_id,
                    )
                )
            ).scalar_one()
            contrato_c.fecha_fin = datetime.now(UTC)
            await session.commit()

        r_me_fallback = await ac.get("/api/auth/me")
        assert r_me_fallback.status_code == 200
        assert r_me_fallback.json()["unidad_activa_id"] == ctx.unidad_a_id
        assert len(r_me_fallback.json()["unidades_ocupadas"]) == 1


@pytest.mark.asyncio
async def test_reset_password_limpia_lockout_previo_para_reingreso_inmediato() -> None:
    """Tras 5 intentos fallidos (429), restablecer contraseña desbloquea inmediatamente el login."""
    async with _entorno_auth() as (_factory, _ctx, ac):
        encolados: list[str] = []

        class _FakeRedisLockout:
            def __init__(self) -> None:
                self.kv: dict[str, str] = {}

            async def get(self, key: str) -> str | None:
                return self.kv.get(key)

            async def set(self, key: str, value: str, ex: int | None = None, nx: bool = False) -> bool:
                del ex
                if nx and key in self.kv:
                    return False
                self.kv[key] = value
                return True

            async def getdel(self, key: str) -> str | None:
                return self.kv.pop(key, None)

            async def delete(self, *keys: str) -> int:
                removed = 0
                for key in keys:
                    if key in self.kv:
                        self.kv.pop(key, None)
                        removed += 1
                return removed

            async def scan_iter(self, match: str = "*") -> AsyncIterator[str]:
                prefix, _, suffix = match.partition("*")
                for key in list(self.kv):
                    if key.startswith(prefix) and key.endswith(suffix):
                        yield key

            async def eval(self, _script: str, _numkeys: int, *args: Any) -> int:
                key = str(args[0])
                nxt = int(self.kv.get(key, "0")) + 1
                self.kv[key] = str(nxt)
                return nxt

            async def rpush(self, _queue: str, payload: str) -> int:
                encolados.append(payload)
                return len(encolados)

        fake_redis = _FakeRedisLockout()
        app.dependency_overrides[get_redis_client] = lambda: fake_redis

        for _ in range(5):
            r_fail = await ac.post("/api/auth/login", json={"correo": "prop@condo.test", "password": "Incorrecta999!"})
            assert r_fail.status_code == 401
        r_locked = await ac.post("/api/auth/login", json={"correo": "prop@condo.test", "password": "ClaveReal11X!"})
        assert r_locked.status_code == 429

        assert (await ac.post("/api/auth/forgot-password", json={"correo": "prop@condo.test"})).status_code == 200
        token = json.loads(encolados[0])["cuerpo"].split(": ")[-1].strip()
        r_reset = await ac.post(
            "/api/auth/reset-password",
            json={"token": token, "nueva_password": "ClaveDesbloqueada2026!"},
        )
        assert r_reset.status_code == 200

        r_ok = await ac.post(
            "/api/auth/login",
            json={"correo": "prop@condo.test", "password": "ClaveDesbloqueada2026!"},
        )
        assert r_ok.status_code == 200


@pytest.mark.asyncio
async def test_auth_recovery_service_unitarios_fronteras_y_dedup(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cubre helpers de auth_recovery_service: fronteras, dedup orden desc, cooldown, RLS, 401/403 y 503 prod."""
    from types import SimpleNamespace

    from fastapi import HTTPException

    from src import auth_recovery_service as ars
    from src.database import DEFAULT_CONDOMINIO_ID
    from src.redis_client import create_password_reset_token
    from src.schemas import UnidadOcupadaResumen

    assert ars._entero_estricto_o_none(5) == 5
    assert ars._entero_estricto_o_none(True) is None
    assert ars._entero_estricto_o_none(False) is None
    assert ars._entero_estricto_o_none("5") is None
    assert ars._entero_estricto_o_none(None) is None

    u1 = UnidadOcupadaResumen(id=10, identificador="A-10", tipo="PROPIETARIO", alicuota=Decimal("10.0000"))
    u2 = UnidadOcupadaResumen(id=20, identificador="A-20", tipo="INQUILINO", alicuota=Decimal("20.0000"))
    assert ars._seleccionar_unidad_activa(10, []) is None
    assert ars._seleccionar_unidad_activa(None, [u1, u2]) == 10
    assert ars._seleccionar_unidad_activa(20, [u1, u2]) == 20
    assert ars._seleccionar_unidad_activa(999, [u1, u2]) == 10

    async with _entorno_auth() as (factory, ctx, _ac):
        async with factory() as session:
            # Non-Usuario objeto en resolver_unidad_activa_id (con y sin atributo)
            assert await ars.resolver_unidad_activa_id(session, SimpleNamespace(unidad_activa_id=9)) == 9
            assert await ars.resolver_unidad_activa_id(session, SimpleNamespace(unidad_activa_id=True)) is None
            assert await ars.resolver_unidad_activa_id(session, SimpleNamespace()) is None

            # Contrato inactivo (es_activo=False) se ignora; duplicado más reciente (id desc) gana tipo_ocupante
            unidad_inactiva = Unidad(
                condominio_id=1,
                identificador="9-INACT",
                estructura_id=ctx.estructura_id,
                alicuota=Decimal("5.0000"),
            )
            unidad_cerrada = Unidad(
                condominio_id=1,
                identificador="9-CERR",
                estructura_id=ctx.estructura_id,
                alicuota=Decimal("5.0000"),
            )
            session.add_all([unidad_inactiva, unidad_cerrada])
            await session.flush()
            session.add_all(
                [
                    ContratoOcupacion(
                        condominio_id=1,
                        usuario_id=ctx.propietario_id,
                        unidad_id=unidad_inactiva.id,
                        tipo_ocupante="INQUILINO",
                        es_activo=False,
                    ),
                    ContratoOcupacion(
                        condominio_id=1,
                        usuario_id=ctx.propietario_id,
                        unidad_id=unidad_cerrada.id,
                        tipo_ocupante="INQUILINO",
                        es_activo=True,
                        fecha_fin=datetime.now(UTC),
                    ),
                    ContratoOcupacion(
                        condominio_id=1,
                        usuario_id=ctx.propietario_id,
                        unidad_id=ctx.unidad_a_id,
                        tipo_ocupante="INQUILINO",
                        es_activo=True,
                    ),
                ]
            )
            await session.commit()
            ocupadas = await ars.consultar_unidades_ocupadas(session, ctx.propietario_id)
            assert len(ocupadas) == 1
            assert ocupadas[0].id == ctx.unidad_a_id
            assert ocupadas[0].identificador == "1-A"
            assert ocupadas[0].tipo == "INQUILINO"
            assert ocupadas[0].alicuota == Decimal("60.0000")

            prop = await session.get(Usuario, ctx.propietario_id)
            assert prop is not None
            assert await ars.resolver_unidad_activa_id(session, prop, ocupadas=None) == ctx.unidad_a_id
            assert await ars.resolver_unidad_activa_id(session, prop, ocupadas=[u2]) == 20
            assert await ars.resolver_unidad_activa_id(session, prop, ocupadas=[]) is None

            prop.debe_cambiar_password = True
            await session.commit()
            me_dto = await ars.construir_auth_me_response(session, prop)
            assert me_dto.id == prop.id
            assert me_dto.nombre == prop.nombre
            assert me_dto.cedula == prop.cedula
            assert me_dto.correo == prop.correo
            assert me_dto.telefono == prop.telefono
            assert me_dto.es_activo is True
            assert me_dto.rol == prop.rol
            assert me_dto.debe_cambiar_password is True
            assert me_dto.unidad_activa_id == ctx.unidad_a_id
            assert me_dto.unidades_ocupadas == ocupadas

            # ejecutar_set_unidad_activa rechaza contrato inactivo, cerrado y otro condominio
            for bad_unit_id in (unidad_inactiva.id, unidad_cerrada.id):
                with pytest.raises(HTTPException) as exc_bad_u:
                    await ars.ejecutar_set_unidad_activa(session, prop, bad_unit_id)
                assert exc_bad_u.value.status_code == 403
                assert (
                    exc_bad_u.value.detail == "No tienes un contrato de ocupación activo para la unidad seleccionada."
                )

            prop.condominio_id = 99
            with pytest.raises(HTTPException) as exc_other_condo:
                await ars.ejecutar_set_unidad_activa(session, prop, ctx.unidad_a_id)
            assert exc_other_condo.value.status_code == 403
            prop.condominio_id = 0
            me_fallback_condo = await ars.ejecutar_set_unidad_activa(session, prop, ctx.unidad_a_id)
            assert me_fallback_condo.unidad_activa_id == ctx.unidad_a_id
            prop.condominio_id = 1
            await session.commit()

            # Usuario inactivo en forgot-password NO encola correo; cooldown evita 2do envío; token inválido falla 401
            encolados: list[str] = []

            class _MemRedis:
                def __init__(self) -> None:
                    self.kv: dict[str, str] = {}
                    self.epoch = 0

                async def set(self, k: str, v: str, ex: int | None = None, nx: bool = False) -> bool:
                    del ex
                    if nx and k in self.kv:
                        return False
                    self.kv[k] = v
                    return True

                async def getdel(self, k: str) -> str | None:
                    return self.kv.pop(k, None)

                async def delete(self, *keys: str) -> int:
                    return sum(1 for k in keys if self.kv.pop(k, None) is not None)

                async def eval(self, _script: str, _numkeys: int, *_args: Any) -> int:
                    self.epoch += 1
                    return self.epoch

                async def rpush(self, _q: str, payload: str) -> int:
                    encolados.append(payload)
                    return len(encolados)

            mem_raw = _MemRedis()
            mem_r = cast(aioredis.Redis, mem_raw)
            fantasma = Usuario(
                condominio_id=1,
                nombre="Fantasma Recovery",
                cedula="V-77700011",
                correo="fantasma.rec@condo.test",
                telefono="+584140007711",
                password_hash=get_password_hash("ClaveFantasma123!"),
                es_activo=False,
                rol="FANTASMA",
            )
            session.add(fantasma)
            await session.commit()
            await session.refresh(fantasma)

            session.sync_session.info["tenant_id"] = "999"
            await ars.ejecutar_forgot_password(session, mem_r, fantasma.correo)
            assert session.sync_session.info["tenant_id"] == str(DEFAULT_CONDOMINIO_ID)
            assert encolados == []

            # Primera solicitud con espacios y mayúsculas normaliza búsqueda y cooldown sin envenenar el envío
            await ars.ejecutar_forgot_password(session, mem_r, f"  {prop.correo.upper()}  ")
            assert len(encolados) == 1
            correo_evt = json.loads(encolados[0])
            assert correo_evt["destinatarios"] == [prop.correo]
            assert correo_evt["asunto"] == "Recuperación de contraseña — Condominio App"
            assert correo_evt["cuerpo"].startswith(
                "Tu código de recuperación de contraseña (válido por 15 minutos) es: "
            )
            # Segunda solicitud inmediata cae en cooldown -> no encola segundo correo
            await ars.ejecutar_forgot_password(session, mem_r, prop.correo)
            assert len(encolados) == 1

            # Producción fail-closed cuando KeyDB no está disponible en forgot-password
            monkeypatch.setenv("APP_ENV", "production")
            with pytest.raises(HTTPException) as exc_prod_503:
                await ars.ejecutar_forgot_password(session, cast(aioredis.Redis, None), prop.correo)
            assert exc_prod_503.value.status_code == 503
            monkeypatch.setenv("APP_ENV", "development")

            # Reset con token de usuario inactivo, inexistente o inválido -> 401 detalle exacto
            tok_ghost = await create_password_reset_token(mem_r, fantasma.id)
            tok_missing = await create_password_reset_token(mem_r, 999_999)
            for bad_tok in ("token-inexistente", tok_ghost, tok_missing):
                with pytest.raises(HTTPException) as exc_bad_reset:
                    await ars.ejecutar_reset_password(session, mem_r, bad_tok, "NuevaClaveValida123!")
                assert exc_bad_reset.value.status_code == 401
                assert exc_bad_reset.value.detail == "Token de recuperación inválido o expirado."

            # Reset exitoso limpia debe_cambiar_password=False, fija RLS y sube epoch
            session.sync_session.info["tenant_id"] = "999"
            tok_prop = await create_password_reset_token(mem_r, prop.id)
            await ars.ejecutar_reset_password(session, mem_r, tok_prop, "ClaveReseteadaReal1!")
            assert session.sync_session.info["tenant_id"] == str(DEFAULT_CONDOMINIO_ID)
            await session.refresh(prop)
            assert prop.debe_cambiar_password is False
            assert mem_raw.epoch == 1

            with pytest.raises(HTTPException) as exc_same:
                await ars.ejecutar_change_password(session, mem_r, prop, "ClaveReseteadaReal1!", "ClaveReseteadaReal1!")
            assert exc_same.value.status_code == 400
            assert exc_same.value.detail == "La nueva contraseña debe ser diferente a la actual."

            with pytest.raises(HTTPException) as exc_bad_pw:
                await ars.ejecutar_change_password(session, mem_r, prop, "OtraClave999!", "ClaveDiferente123!")
            assert exc_bad_pw.value.status_code == 400
            assert exc_bad_pw.value.detail == "La contraseña actual es incorrecta."

            prop.debe_cambiar_password = True
            await session.commit()
            new_epoch = await ars.ejecutar_change_password(
                session, mem_r, prop, "ClaveReseteadaReal1!", "ClaveFinalRotada9!"
            )
            assert new_epoch == 2
            await session.refresh(prop)
            assert prop.debe_cambiar_password is False


@pytest.mark.asyncio
async def test_auth_me_y_refresh_validan_claim_condominio_estricto() -> None:
    """Rechaza con 401 tokens con condominio_id cruzado y tolera claim no entero cayendo al tenant por defecto."""
    from src.security import create_access_token, create_refresh_token

    async with _entorno_auth() as (_factory, ctx, ac):
        tok_cross_me = create_access_token(
            {"sub": "prop@condo.test", "id": ctx.propietario_id, "condominio_id": 99, "sid": "sid-cross"}
        )
        r_cross_me = await ac.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_cross_me}"})
        assert r_cross_me.status_code == 401
        assert r_cross_me.json()["detail"] == "Token inválido para el condominio activo"

        tok_cross_ref = create_refresh_token(
            {"sub": "prop@condo.test", "id": ctx.propietario_id, "condominio_id": 99, "sid": "sid-cross-r"}
        )
        r_cross_ref = await ac.post("/api/auth/refresh", headers={"Authorization": f"Bearer {tok_cross_ref}"})
        assert r_cross_ref.status_code == 401
        assert r_cross_ref.json()["detail"] == "Token inválido para el condominio activo"

        tok_bad_claim = create_access_token(
            {"sub": "prop@condo.test", "id": ctx.propietario_id, "condominio_id": "no-entero", "sid": "sid-fallback"}
        )
        r_fallback_me = await ac.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_bad_claim}"})
        assert r_fallback_me.status_code == 200
        assert r_fallback_me.json()["correo"] == "prop@condo.test"
