# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Pruebas unitarias e integración SQLite para Mi Cuenta, 2FA TOTP AES-256-GCM (SEC-16) y Timeout (Hito 30)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.future import select

from src import cuenta_seguridad_service as cuenta_svc
from src import redis_mfa_session as rms
from src import session_idle_guard as idle_guard
from src import totp_service as totp
from src.database import get_db
from src.main import app
from src.models import ConfiguracionCondominio, Usuario
from src.redis_client import get_redis_client, reset_local_security_state
from src.security import decode_access_token, get_password_hash
from tests._sqlite_helpers import create_sqlite_fk_factory, seed_condo_base


@pytest.fixture(autouse=True)
def _acelerar_pbkdf2_wiring_cuenta(monkeypatch: pytest.MonkeyPatch) -> None:
    """Acelera hashing PBKDF2 en pruebas de flujo 2FA/mutación (600k se certifica en test_security_11x)."""
    monkeypatch.setattr("src.security.PBKDF2_ITERATIONS", 1)


class _InMemoryKeyDB:
    """Fake KeyDB con soporte real de GETDEL, EXPIRE/TTL y colas RPUSH."""

    def __init__(self, *, support_getdel: bool = True) -> None:
        self.store: dict[str, tuple[str, float | None]] = {}
        self.lists: dict[str, list[str]] = {}
        self._support_getdel = support_getdel

    def _is_expired(self, key: str) -> bool:
        entry = self.store.get(key)
        if entry is None:
            return True
        _, exp = entry
        if exp is not None and time.monotonic() >= exp:
            self.store.pop(key, None)
            return True
        return False

    async def get(self, key: str) -> str | None:
        if self._is_expired(key):
            return None
        return self.store[key][0]

    async def set(self, key: str, value: str, nx: bool = False, ex: int | None = None) -> bool:
        if nx and not self._is_expired(key):
            return False
        exp = (time.monotonic() + ex) if ex is not None else None
        self.store[key] = (value, exp)
        return True

    async def setex(self, key: str, ttl: int, value: str) -> bool:
        self.store[key] = (value, time.monotonic() + ttl)
        return True

    async def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            if key in self.store:
                del self.store[key]
                removed += 1
        return removed

    async def getdel(self, key: str) -> str | None:
        if not self._support_getdel:
            raise AttributeError("no getdel")
        val = await self.get(key)
        self.store.pop(key, None)
        return val

    async def incr(self, key: str) -> int:
        raw = await self.get(key)
        nxt = int(raw or "0") + 1
        self.store[key] = (str(nxt), None)
        return nxt

    async def eval(self, _script: str, _numkeys: int, key: str, ttl: int) -> int:
        raw = await self.get(key)
        nxt = int(raw or "0") + 1
        self.store[key] = (str(nxt), time.monotonic() + int(ttl))
        return nxt

    async def rpush(self, key: str, value: str) -> int:
        self.lists.setdefault(key, []).append(value)
        return len(self.lists[key])

    async def lpush(self, key: str, value: str) -> int:
        self.lists.setdefault(key, []).insert(0, value)
        return len(self.lists[key])


def _idem(csrf: str | None = None) -> dict[str, str]:
    headers = {"Idempotency-Key": str(uuid.uuid4())}
    if csrf:
        headers["X-CSRF-Token"] = csrf
    return headers


def test_totp_rfc6238_aes256gcm_y_codigos_recuperacion() -> None:
    """Cubre AES-256-GCM + AAD, RFC 6238 vector oficial, ventana ±1, URI otpauth y 8 códigos únicos."""
    assert totp.TOTP_PERIOD_SECONDS == 30
    assert totp.TOTP_DIGITS == 6
    assert totp.TOTP_WINDOW_STEPS == 1
    assert totp.TOTP_SECRET_BYTES == 20
    assert totp.AES_GCM_NONCE_BYTES == 12
    assert totp.AES_GCM_TAG_BYTES == 16
    assert totp.RECOVERY_CODES_DEFAULT_COUNT == 8

    key = totp.derive_totp_aes_key("master-secret-32-bytes-minimum-123456")
    assert len(key) == 32
    assert totp.build_totp_aad(1, 42) == b"1:42:totp-secret-v1"

    sec = totp.generate_totp_secret()
    assert len(sec) == 32
    assert "=" not in sec

    ct, iv, tag = totp.encrypt_totp_secret(sec, condominio_id=1, usuario_id=7)
    assert len(iv) == 12
    assert len(tag) == 16
    assert ct != sec.encode("utf-8")
    assert totp.decrypt_totp_secret(ct, iv, tag, condominio_id=1, usuario_id=7) == sec

    # Manipulación de AAD / tag / longitud IV / texto vacío debe fallar
    with pytest.raises(ValueError, match="autenticar"):
        totp.decrypt_totp_secret(ct, iv, tag, condominio_id=2, usuario_id=7)
    with pytest.raises(ValueError, match="autenticar"):
        totp.decrypt_totp_secret(ct, iv, tag, condominio_id=1, usuario_id=8)
    with pytest.raises(ValueError, match="autenticar"):
        totp.decrypt_totp_secret(ct, iv, bytes([tag[0] ^ 0xFF]) + tag[1:], condominio_id=1, usuario_id=7)
    with pytest.raises(ValueError, match="inválido"):
        totp.decrypt_totp_secret(ct, b"short", tag, condominio_id=1, usuario_id=7)
    with pytest.raises(ValueError, match="inválido"):
        totp.decrypt_totp_secret(b"", iv, tag, condominio_id=1, usuario_id=7)
    with pytest.raises(ValueError, match="vacío"):
        totp.encrypt_totp_secret("   ", condominio_id=1, usuario_id=7)

    # Vector RFC 6238 SHA-1 (clave ASCII "12345678901234567890" -> Base32 GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ)
    rfc_b32 = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert totp.compute_totp_code(rfc_b32, timestamp=59) == "287082"
    assert totp.compute_totp_code(rfc_b32, timestamp=1111111109) == "081804"
    assert totp.verify_totp_code(rfc_b32, "287082", timestamp=59) is True
    assert totp.verify_totp_code(rfc_b32, "287082", timestamp=89, window=1) is True
    assert totp.verify_totp_code(rfc_b32, "287082", timestamp=120, window=1) is False
    assert totp.verify_totp_code(rfc_b32, "abcdef", timestamp=59) is False
    assert totp.verify_totp_code(rfc_b32, "12345", timestamp=59) is False
    assert totp.verify_totp_code("!!!INVALIDO!!!", "287082", timestamp=59) is False
    with pytest.raises(ValueError, match="vacío"):
        totp.compute_totp_code("   ", timestamp=59)

    uri = totp.build_otpauth_uri("Vecino@Condominio.Test", sec)
    assert uri.startswith("otpauth://totp/Condominio%20App:vecino%40condominio.test?")
    assert f"secret={sec}" in uri
    assert "digits=6&period=30" in uri

    # 8 códigos de recuperación de un solo uso
    codes, hashes_json = totp.generate_recovery_codes()
    assert len(codes) == 8
    assert all(len(c) == 9 and c[4] == "-" for c in codes)
    assert totp.count_remaining_recovery_codes(hashes_json) == 8
    assert totp.count_remaining_recovery_codes("no-json") == 0
    assert totp.count_remaining_recovery_codes('{"not": "list"}') == 0

    ok_first, after_first = totp.consume_recovery_code(hashes_json, codes[0].lower().replace("-", ""))
    assert ok_first is True
    assert totp.count_remaining_recovery_codes(after_first) == 7

    # Reutilización del mismo código debe fallar
    ok_replay, after_replay = totp.consume_recovery_code(after_first, codes[0])
    assert ok_replay is False
    assert totp.count_remaining_recovery_codes(after_replay) == 7

    ok_short, _ = totp.consume_recovery_code(after_first, "SHORT")
    assert ok_short is False


@pytest.mark.asyncio
async def test_redis_mfa_session_atomico_throttle_y_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cubre retos SEC-16 GETDEL, 5 intentos máx., correo pendiente, idle throttle 30s y Fail-Closed prod."""
    reset_local_security_state()
    assert rms.MFA_CHALLENGE_TTL_SECONDS == 300
    assert rms.MFA_CHALLENGE_MAX_ATTEMPTS == 5
    assert rms.TOTP_ENROLL_TTL_SECONDS == 600
    assert rms.EMAIL_CHANGE_TTL_SECONDS == 900
    assert rms.SESSION_IDLE_THROTTLE_SECONDS == 30

    # Modo KeyDB real (con GETDEL)
    kdb = _InMemoryKeyDB(support_getdel=True)
    cid = await rms.create_mfa_challenge(kdb, {"user_id": 9, "mode": "verify"}, ttl_seconds=999)
    assert len(cid) >= 32
    stored_raw = await kdb.get(rms.build_mfa_challenge_key(cid))
    assert stored_raw is not None
    stored_obj = json.loads(stored_raw)
    assert stored_obj["expires_at"] - int(time.time()) <= 300

    first = await rms.consume_mfa_challenge(kdb, cid)
    assert first is not None and first["user_id"] == 9
    # Segundo consumo inmediato devuelve None (GETDEL atómico)
    assert await rms.consume_mfa_challenge(kdb, cid) is None
    assert await rms.consume_mfa_challenge(kdb, "short") is None

    # Re-encolado hasta 5 intentos máximos
    payload = dict(first)
    for attempt in range(4):
        assert await rms.requeue_mfa_challenge_attempt(kdb, cid, payload) is True
        popped = await rms.consume_mfa_challenge(kdb, cid)
        assert popped is not None and popped["attempts"] == attempt + 1
        payload = popped
    assert await rms.requeue_mfa_challenge_attempt(kdb, cid, payload) is False

    # Fallback sin método getdel (mock mínimo get+delete)
    class _MinimalRedis:
        def __init__(self) -> None:
            self.kv: dict[str, str] = {}

        async def get(self, key: str) -> str | None:
            return self.kv.get(key)

        async def set(self, key: str, value: str, ex: int | None = None) -> bool:
            _ = ex
            self.kv[key] = value
            return True

        async def delete(self, key: str) -> int:
            return 1 if self.kv.pop(key, None) is not None else 0

    mini = _MinimalRedis()
    await rms.store_totp_enroll_secret(mini, 15, "abcd2345")
    assert await rms.consume_totp_enroll_secret(mini, 15) == "ABCD2345"
    assert await rms.consume_totp_enroll_secret(mini, 15) is None

    # Email change challenge + requeue + max attempts
    await rms.store_email_change_challenge(kdb, 15, "nuevo@test.com", "hash123")
    ec = await rms.consume_email_change_challenge(kdb, 15)
    assert ec is not None and ec["nuevo_correo"] == "nuevo@test.com"
    assert await rms.requeue_email_change_attempt(kdb, 15, ec) is True
    ec2 = await rms.consume_email_change_challenge(kdb, 15)
    assert ec2 is not None and ec2["attempts"] == 1
    assert await rms.requeue_email_change_attempt(kdb, 15, {**ec2, "attempts": 4}) is False

    # Session idle con throttle 30s, force_refresh y expiración
    await rms.initialize_session_idle(kdb, "sid-idle-1", 900)
    assert await rms.touch_or_check_session_idle(kdb, "sid-idle-1", 900) is True
    # Simular marca antigua > 30s
    old_ts = int(time.time()) - 45
    kdb.store[rms.build_session_idle_key("sid-idle-1")] = (str(old_ts), time.monotonic() + 900)
    assert await rms.touch_or_check_session_idle(kdb, "sid-idle-1", 900) is True
    refreshed_ts = int((await kdb.get(rms.build_session_idle_key("sid-idle-1"))) or "0")
    assert refreshed_ts > old_ts
    await rms.clear_session_idle(kdb, "sid-idle-1")
    assert await rms.touch_or_check_session_idle(kdb, "sid-idle-1", 900) is False
    assert await rms.touch_or_check_session_idle(kdb, "   ", 900) is True

    # Modo local en memoria (client=None en dev/test)
    local_cid = await rms.create_mfa_challenge(None, {"user_id": 22, "mode": "verify"})
    assert (await rms.consume_mfa_challenge(None, local_cid)) is not None
    await rms.store_totp_enroll_secret(None, 22, "SECRETB32")
    assert await rms.consume_totp_enroll_secret(None, 22) == "SECRETB32"
    await rms.store_email_change_challenge(None, 22, "l@test.com", "h")
    assert (await rms.consume_email_change_challenge(None, 22)) is not None
    await rms.initialize_session_idle(None, "sid-loc", 600)
    assert await rms.touch_or_check_session_idle(None, "sid-loc", 600, force_refresh=True) is True
    await rms.clear_session_idle(None, "sid-loc")
    assert await rms.touch_or_check_session_idle(None, "sid-loc", 600) is False

    # Fail-Closed en APP_ENV=production cuando KeyDB no está disponible
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(HTTPException) as exc_prod:
        await rms.create_mfa_challenge(None, {"user_id": 1})
    assert exc_prod.value.status_code == 503
    with pytest.raises(HTTPException) as exc_prod2:
        await rms.touch_or_check_session_idle(None, "sid-x", 600)
    assert exc_prod2.value.status_code == 503


@pytest.mark.asyncio
async def test_flujo_completo_mi_cuenta_2fa_timeout_y_reset_administrativo(monkeypatch: pytest.MonkeyPatch) -> None:
    """Certifica todos los endpoints Hito 30 sobre SQLite FK real + KeyDB en memoria."""
    reset_local_security_state()
    engine, factory = await create_sqlite_fk_factory()
    kdb = _InMemoryKeyDB(support_getdel=True)
    pwd_inicial = "ClaveSeguraH30!2026"
    pwd_nueva = "ClaveNuevaH30#2026"

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    try:
        ctx = await seed_condo_base(factory)
        async with factory() as seed:
            prop = await seed.get(Usuario, ctx.propietario_id)
            pres = await seed.get(Usuario, ctx.presidente_id)
            assert prop is not None and pres is not None
            pres_correo = pres.correo
            prop.password_hash = get_password_hash(pwd_inicial)
            pres.password_hash = get_password_hash(pwd_inicial)
            admin = Usuario(
                condominio_id=1,
                nombre="Administrador Tecnico H30",
                cedula="V-00003000",
                correo="admin.h30@condo.test",
                telefono="+584140003000",
                password_hash=get_password_hash(pwd_inicial),
                es_activo=True,
                rol="ADMINISTRADOR",
            )
            seed.add(admin)
            await seed.commit()
            await seed.refresh(admin)
            admin_id = admin.id

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_redis_client] = lambda: kdb
        monkeypatch.setenv("SMTP_ENABLED", "false")

        async with (
            AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client_prop,
            AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client_pres,
            AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client_admin,
        ):
            # 1) Login propietario + keepalive + actualización de teléfono (/api/auth/me/perfil)
            r_login = await client_prop.post(
                "/api/auth/login", json={"correo": "prop@condo.test", "password": pwd_inicial}
            )
            assert r_login.status_code == 200
            body_login = r_login.json()
            assert body_login["requires_2fa"] is False
            assert body_login["idle_timeout_minutes"] == 30
            csrf_p = body_login["csrf_token"]

            r_ka = await client_prop.post("/api/auth/keepalive", headers={"X-CSRF-Token": csrf_p})
            assert r_ka.status_code == 200
            assert r_ka.json() == {"activo": True, "timeout_inactividad_min": 30, "expira_en_segundos": 1800}

            r_perfil = await client_prop.put(
                "/api/auth/me/perfil",
                json={"telefono": "+584129998877"},
                headers=_idem(csrf_p),
            )
            assert r_perfil.status_code == 200
            assert r_perfil.json()["telefono"] == "+584129998877"
            assert r_perfil.json()["totp_enabled"] is False

            # 2) Activación 2FA TOTP (/api/auth/2fa/iniciar + /confirmar)
            r_bad_init = await client_prop.post(
                "/api/auth/2fa/iniciar",
                json={"password_actual": "PasswordIncorrecto1!"},
                headers=_idem(csrf_p),
            )
            assert r_bad_init.status_code == 400

            r_init = await client_prop.post(
                "/api/auth/2fa/iniciar",
                json={"password_actual": pwd_inicial},
                headers=_idem(csrf_p),
            )
            assert r_init.status_code == 200
            secret_p = r_init.json()["secret_manual"]
            assert r_init.json()["otpauth_uri"].startswith("otpauth://totp/")

            r_bad_conf = await client_prop.post(
                "/api/auth/2fa/confirmar",
                json={"codigo": "000000"},
                headers=_idem(csrf_p),
            )
            assert r_bad_conf.status_code == 400

            valid_code_p = totp.compute_totp_code(secret_p)
            r_conf = await client_prop.post(
                "/api/auth/2fa/confirmar",
                json={"codigo": valid_code_p},
                headers=_idem(csrf_p),
            )
            assert r_conf.status_code == 200
            recovery_codes = r_conf.json()["codigos_recuperacion"]
            assert len(recovery_codes) == 8
            assert r_conf.json()["totp_enabled"] is True

            # 3) Cambio voluntario de contraseña exigiendo 2FA (/api/auth/me/password)
            r_pwd_no2fa = await client_prop.put(
                "/api/auth/me/password",
                json={"password_actual": pwd_inicial, "nueva_password": pwd_nueva},
                headers=_idem(csrf_p),
            )
            assert r_pwd_no2fa.status_code == 401

            r_pwd_ok = await client_prop.put(
                "/api/auth/me/password",
                json={"password_actual": pwd_inicial, "nueva_password": pwd_nueva, "totp_code": valid_code_p},
                headers=_idem(csrf_p),
            )
            assert r_pwd_ok.status_code == 200
            csrf_p = r_pwd_ok.headers["x-csrf-token"]

            # 4) Cambio de correo inmediato (SMTP_ENABLED=false) + luego con verificación (SMTP_ENABLED=true)
            r_mail_imm = await client_prop.put(
                "/api/auth/me/correo",
                json={
                    "nuevo_correo": "prop.nuevo@condo.test",
                    "password_actual": pwd_nueva,
                    "totp_code": valid_code_p,
                },
                headers=_idem(csrf_p),
            )
            assert r_mail_imm.status_code == 200
            assert r_mail_imm.json()["estado"] == "ACTUALIZADO"
            assert r_mail_imm.json()["correo"] == "prop.nuevo@condo.test"
            csrf_p = r_mail_imm.headers["x-csrf-token"]

            monkeypatch.setenv("SMTP_ENABLED", "true")
            r_mail_smtp = await client_prop.put(
                "/api/auth/me/correo",
                json={
                    "nuevo_correo": "prop.smtp@condo.test",
                    "password_actual": pwd_nueva,
                    "totp_code": valid_code_p,
                },
                headers=_idem(csrf_p),
            )
            assert r_mail_smtp.status_code == 200
            assert r_mail_smtp.json()["estado"] == "PENDIENTE_VERIFICACION"
            smtp_msgs = kdb.lists.get("queue:notifications", [])
            assert len(smtp_msgs) == 1
            email_payload = json.loads(smtp_msgs[-1])
            verify_code = email_payload["cuerpo"].rsplit(" ", 1)[-1].strip()
            assert len(verify_code) == 6 and verify_code.isdigit()

            r_mail_bad = await client_prop.post(
                "/api/auth/me/correo/confirmar",
                json={"codigo": "999999"},
                headers=_idem(csrf_p),
            )
            assert r_mail_bad.status_code == 400

            r_mail_conf = await client_prop.post(
                "/api/auth/me/correo/confirmar",
                json={"codigo": verify_code},
                headers=_idem(csrf_p),
            )
            assert r_mail_conf.status_code == 200
            assert r_mail_conf.json()["estado"] == "ACTUALIZADO"
            assert r_mail_conf.json()["correo"] == "prop.smtp@condo.test"
            csrf_p = r_mail_conf.headers["x-csrf-token"]
            monkeypatch.setenv("SMTP_ENABLED", "false")

            # 5) Logout + Login con 2FA (sin cookies antes de /login/2fa) + consumo único con código de recuperación
            r_logout = await client_prop.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_p})
            assert r_logout.status_code == 200
            client_prop.cookies.clear()

            r_step1 = await client_prop.post(
                "/api/auth/login", json={"correo": "prop.smtp@condo.test", "password": pwd_nueva}
            )
            assert r_step1.status_code == 200
            assert r_step1.json()["requires_2fa"] is True
            assert r_step1.json()["mfa_mode"] == "verify"
            cid_verify = r_step1.json()["challenge_id"]
            assert cid_verify and "access_token" not in r_step1.cookies

            r_step2_bad = await client_prop.post(
                "/api/auth/login/2fa", json={"challenge_id": cid_verify, "codigo": "000000"}
            )
            assert r_step2_bad.status_code == 401

            r_step2_ok = await client_prop.post(
                "/api/auth/login/2fa", json={"challenge_id": cid_verify, "codigo": recovery_codes[0]}
            )
            assert r_step2_ok.status_code == 200
            assert r_step2_ok.json()["requires_2fa"] is False
            csrf_p = r_step2_ok.json()["csrf_token"]

            # Reintento con el mismo challenge_id debe fallar (GETDEL atómico)
            r_step2_replay = await client_prop.post(
                "/api/auth/login/2fa", json={"challenge_id": cid_verify, "codigo": valid_code_p}
            )
            assert r_step2_replay.status_code == 401

            # 6) Timeout por inactividad en servidor (borrar session_idle:{sid} -> 401)
            raw_access = client_prop.cookies.get("access_token", "").strip('"').removeprefix("Bearer ").strip()
            claims_p = decode_access_token(raw_access)
            assert claims_p["idle"] is True
            await kdb.delete(rms.build_session_idle_key(str(claims_p["sid"])))
            r_expired = await client_prop.get("/api/auth/me")
            assert r_expired.status_code == 401
            assert r_expired.json()["detail"] == "Sesión cerrada por inactividad"

            # 7) Política exigir_2fa_privilegiados=True -> login de PRESIDENTE emite reto enroll obligatorio
            async with factory() as s_cfg:
                cfg_row0 = (
                    (
                        await s_cfg.execute(
                            select(ConfiguracionCondominio).where(ConfiguracionCondominio.condominio_id == 1)
                        )
                    )
                    .scalars()
                    .first()
                )
                if cfg_row0 is None:
                    s_cfg.add(
                        ConfiguracionCondominio(
                            condominio_id=1,
                            exigir_2fa_privilegiados=True,
                            timeout_inactividad_admin_min=15,
                            timeout_inactividad_residente_min=30,
                        )
                    )
                else:
                    cfg_row0.exigir_2fa_privilegiados = True
                    cfg_row0.timeout_inactividad_admin_min = 15
                    cfg_row0.timeout_inactividad_residente_min = 30
                await s_cfg.commit()
            await kdb.delete("condo:config:1")

            r_pres_step1 = await client_pres.post(
                "/api/auth/login", json={"correo": pres_correo, "password": pwd_inicial}
            )
            assert r_pres_step1.status_code == 200
            assert r_pres_step1.json()["requires_2fa"] is True
            assert r_pres_step1.json()["mfa_mode"] == "enroll"
            cid_enroll = r_pres_step1.json()["challenge_id"]
            enroll_secret = r_pres_step1.json()["totp_secret"]
            assert enroll_secret and r_pres_step1.json()["otpauth_uri"]

            code_pres = totp.compute_totp_code(enroll_secret)
            r_pres_step2 = await client_pres.post(
                "/api/auth/login/2fa", json={"challenge_id": cid_enroll, "codigo": code_pres}
            )
            assert r_pres_step2.status_code == 200
            assert len(r_pres_step2.json()["codigos_recuperacion"]) == 8
            assert r_pres_step2.json()["idle_timeout_minutes"] == 15
            csrf_pres = r_pres_step2.json()["csrf_token"]

            # Privilegiado no puede desactivar 2FA mientras la política esté activa (403)
            r_dis_forbid = await client_pres.post(
                "/api/auth/2fa/desactivar",
                json={"password_actual": pwd_inicial, "codigo": code_pres},
                headers=_idem(csrf_pres),
            )
            assert r_dis_forbid.status_code == 403

            # 8) Reset asistido de 2FA con step-up: PRESIDENTE puede resetear residente, NO a ADMINISTRADOR (403)
            r_reset_admin = await client_pres.post(
                f"/api/usuarios/{admin_id}/reset-2fa",
                json={"password_actual": pwd_inicial, "totp_code": code_pres},
                headers=_idem(csrf_pres),
            )
            assert r_reset_admin.status_code == 403

            r_reset_prop = await client_pres.post(
                f"/api/usuarios/{ctx.propietario_id}/reset-2fa",
                json={"password_actual": pwd_inicial, "totp_code": code_pres},
                headers=_idem(csrf_pres),
            )
            assert r_reset_prop.status_code == 200
            assert "restablecida" in r_reset_prop.json()["mensaje"]

            # Residente ahora entra sin 2FA y puede desactivar/activar normalmente
            client_prop.cookies.clear()
            r_prop_no2fa = await client_prop.post(
                "/api/auth/login", json={"correo": "prop.smtp@condo.test", "password": pwd_nueva}
            )
            assert r_prop_no2fa.status_code == 200
            assert r_prop_no2fa.json()["requires_2fa"] is False

            # Apagar política obligatoria -> PRESIDENTE puede desactivar 2FA voluntariamente
            async with factory() as s_cfg2:
                cfg_row = await s_cfg2.get(ConfiguracionCondominio, 1)
                assert cfg_row is not None
                cfg_row.exigir_2fa_privilegiados = False
                await s_cfg2.commit()
            await kdb.delete("condo:config:1")

            r_dis_ok = await client_pres.post(
                "/api/auth/2fa/desactivar",
                json={"password_actual": pwd_inicial, "codigo": code_pres},
                headers=_idem(csrf_pres),
            )
            assert r_dis_ok.status_code == 200

            # Admin login normal sin política obligatoria
            r_adm_in = await client_admin.post(
                "/api/auth/login", json={"correo": "admin.h30@condo.test", "password": pwd_inicial}
            )
            assert r_adm_in.status_code == 200
            assert r_adm_in.json()["idle_timeout_minutes"] == 15

            # Validar ramas defensivas del servicio directamente
            assert cuenta_svc.es_rol_privilegiado_2fa("PRESIDENTE") is True
            assert cuenta_svc.es_rol_privilegiado_2fa("PROPIETARIO") is False
            assert cuenta_svc.es_rol_privilegiado_2fa("CONSERJE") is False
    finally:
        app.dependency_overrides.clear()
        reset_local_security_state()
        await engine.dispose()


@pytest.mark.asyncio
async def test_contratos_estrictos_totp_idle_guard_y_redis_mfa_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cubre fronteras exactas de totp_service, session_idle_guard y redis_mfa_session (Mutmut >= 85%)."""
    reset_local_security_state()

    # 1) totp_service: constantes, zeroization, errores exactos, Base32 sin padding y límites
    assert totp._RECOVERY_ALPHABET == "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    buf = bytearray(b"SECRETO123")
    totp._zeroize_bytearray(buf)
    assert bytes(buf) == b"\x00" * len(buf)

    with pytest.raises(ValueError, match=r"^El secreto TOTP no puede estar vacío\.$"):
        totp.encrypt_totp_secret("   ", condominio_id=1, usuario_id=1)

    ct, iv, tag = totp.encrypt_totp_secret("JBSWY3DPEHPK3PXP", condominio_id=1, usuario_id=7)
    with pytest.raises(ValueError, match=r"^Material cifrado TOTP inválido o corrupto\.$"):
        totp.decrypt_totp_secret(b"", iv, tag, condominio_id=1, usuario_id=7)
    with pytest.raises(ValueError, match=r"^Material cifrado TOTP inválido o corrupto\.$"):
        totp.decrypt_totp_secret(ct, b"short", tag, condominio_id=1, usuario_id=7)
    with pytest.raises(ValueError, match=r"^Material cifrado TOTP inválido o corrupto\.$"):
        totp.decrypt_totp_secret(ct, iv, b"short", condominio_id=1, usuario_id=7)
    with pytest.raises(ValueError, match=r"^No se pudo autenticar el secreto TOTP cifrado\.$"):
        totp.decrypt_totp_secret(ct, iv, tag, condominio_id=2, usuario_id=7)

    s_gen = totp.generate_totp_secret()
    assert len(s_gen) == 32 and "=" not in s_gen
    assert totp._decode_base32_secret(" jbswy3dp ") == b"Hello"
    with pytest.raises(ValueError, match=r"^Secreto TOTP Base32 vacío\.$"):
        totp._decode_base32_secret("   ")
    with pytest.raises(ValueError, match=r"^Secreto TOTP Base32 inválido\.$"):
        totp._decode_base32_secret("!!!INVALID!!!")

    code_t0 = totp.compute_totp_code("JBSWY3DPEHPK3PXP", timestamp=0, step=0)
    assert len(code_t0) == 6
    assert totp.verify_totp_code("JBSWY3DPEHPK3PXP", code_t0, timestamp=0, window=1, step=30) is True
    code_t30 = totp.compute_totp_code("JBSWY3DPEHPK3PXP", timestamp=30, step=30)
    assert totp.verify_totp_code("JBSWY3DPEHPK3PXP", code_t30, timestamp=0, window=0, step=30) is False
    assert totp.verify_totp_code("JBSWY3DPEHPK3PXP", code_t30, timestamp=0, window=1, step=30) is True
    assert totp.verify_totp_code("!!!BAD!!!", "123456") is False
    assert totp.verify_totp_code("JBSWY3DPEHPK3PXP", "12345") is False
    assert totp.verify_totp_code("JBSWY3DPEHPK3PXP", "12345a") is False

    uri = totp.build_otpauth_uri(" Ana@Condo.Test ", " jbswy3dp ", issuer="Mi Condo")
    assert (
        uri
        == "otpauth://totp/Mi%20Condo:ana%40condo.test?secret=JBSWY3DP&issuer=Mi%20Condo&algorithm=SHA1&digits=6&period=30"
    )

    one_code, one_json = totp.generate_recovery_codes(0)
    assert len(one_code) == 1
    assert totp.count_remaining_recovery_codes(one_json) == 1
    assert totp.count_remaining_recovery_codes("not-json") == 0
    assert totp.count_remaining_recovery_codes('{"a": 1}') == 0
    assert totp.count_remaining_recovery_codes('[123, "", "abc"]') == 1
    ok_short, unchanged = totp.consume_recovery_code(one_json, "ABCD")
    assert ok_short is False and unchanged == one_json
    ok_norm, rest_json = totp.consume_recovery_code(one_json, f" {one_code[0].lower().replace('-', ' ')} ")
    assert ok_norm is True and rest_json == "[]"

    # 2) session_idle_guard: constantes, parser JSON, límites [5..120], cache bytes/error, DB y 401
    assert idle_guard.ROLES_TIMEOUT_ADMIN == frozenset(
        {"ADMINISTRADOR", "PRESIDENTE", "VICEPRESIDENTE", "TESORERO", "SECRETARIO", "VOCERO"}
    )
    assert idle_guard.DEFAULT_IDLE_ADMIN_MIN == 15
    assert idle_guard.DEFAULT_IDLE_RESIDENTE_MIN == 30
    assert idle_guard.MIN_IDLE_TIMEOUT_MIN == 5
    assert idle_guard.MAX_IDLE_TIMEOUT_MIN == 120

    assert idle_guard._parsear_json_config(None) is None
    assert idle_guard._parsear_json_config(123) is None
    assert idle_guard._parsear_json_config(b"not-json") is None
    assert idle_guard._parsear_json_config("[1,2]") is None
    assert idle_guard._parsear_json_config(b'{"timeout_inactividad_admin_min": 20}') == {
        "timeout_inactividad_admin_min": 20
    }

    assert idle_guard._normalizar_timeout_valido(True) is None
    assert idle_guard._normalizar_timeout_valido(4) is None
    assert idle_guard._normalizar_timeout_valido(5) == 5
    assert idle_guard._normalizar_timeout_valido(120) == 120
    assert idle_guard._normalizar_timeout_valido(121) is None
    assert idle_guard._normalizar_timeout_valido("15") is None
    assert idle_guard._extraer_minutos_validos(None, True) is None
    assert (
        idle_guard._extraer_minutos_validos(
            {"timeout_inactividad_admin_min": 10, "timeout_inactividad_residente_min": 45}, True
        )
        == 10
    )
    assert (
        idle_guard._extraer_minutos_validos(
            {"timeout_inactividad_admin_min": 10, "timeout_inactividad_residente_min": 45}, False
        )
        == 45
    )

    class _BytesCacheRedis:
        def __init__(self, payload: Any, *, fail: bool = False) -> None:
            self.payload = payload
            self.fail = fail

        async def get(self, key: str) -> Any:
            if self.fail:
                raise RuntimeError("redis down")
            assert key == "condo:config:1"
            return self.payload

    assert await idle_guard._leer_timeout_inactividad_cache(None, 1, True) is None
    assert await idle_guard._leer_timeout_inactividad_cache(object(), 1, True) is None
    assert await idle_guard._leer_timeout_inactividad_cache(_BytesCacheRedis(None, fail=True), 1, True) is None
    assert (
        await idle_guard._leer_timeout_inactividad_cache(
            _BytesCacheRedis(b'{"timeout_inactividad_admin_min": 12, "timeout_inactividad_residente_min": 40}'),
            1,
            True,
        )
        == 12
    )
    assert (
        await idle_guard._leer_timeout_inactividad_cache(
            _BytesCacheRedis('{"timeout_inactividad_admin_min": 12, "timeout_inactividad_residente_min": 40}'),
            1,
            False,
        )
        == 40
    )

    engine, factory = await create_sqlite_fk_factory()
    try:
        async with factory() as db:
            # Sin fila ConfiguracionCondominio -> defaults exactos 15 y 30
            assert await idle_guard.resolver_timeout_inactividad_min_usuario(db, None, 1, "TESORERO") == 15
            assert await idle_guard.resolver_timeout_inactividad_min_usuario(db, None, 1, "PROPIETARIO") == 30
            # Con fila en BD -> lee columna exacta
            db.add(
                ConfiguracionCondominio(
                    condominio_id=1,
                    timeout_inactividad_admin_min=9,
                    timeout_inactividad_residente_min=55,
                )
            )
            await db.commit()
            assert await idle_guard.resolver_timeout_inactividad_min_usuario(db, None, 1, "ADMINISTRADOR") == 9
            assert await idle_guard.resolver_timeout_inactividad_min_usuario(db, None, 1, "INQUILINO") == 55

            fake_user = Usuario(
                id=1,
                condominio_id=1,
                nombre="U",
                cedula="V-1",
                correo="u@t.com",
                telefono="12345",
                password_hash="h",
                es_activo=True,
                rol="PROPIETARIO",
            )
            # Sin idle=True o sid vacío no dispara 401
            assert await idle_guard.validar_inactividad_sesion(db, None, fake_user, {"sid": "s1"}) == 55  # type: ignore[arg-type]
            assert await idle_guard.validar_inactividad_sesion(db, None, fake_user, {"sid": " ", "idle": True}) == 55  # type: ignore[arg-type]
            # Con idle=True y clave ausente -> 401 exacto
            with pytest.raises(HTTPException) as exc_idle:
                await idle_guard.validar_inactividad_sesion(db, None, fake_user, {"sid": "sid-ausente", "idle": True})  # type: ignore[arg-type]
            assert exc_idle.value.status_code == 401
            assert exc_idle.value.detail == "Sesión cerrada por inactividad"
    finally:
        await engine.dispose()

    # 3) redis_mfa_session: constantes, fallback local, límites de intentos, bytes, throttle 30s y producción
    assert rms.MFA_CHALLENGE_TTL_SECONDS == 300
    assert rms.MFA_CHALLENGE_MAX_ATTEMPTS == 5
    assert rms.TOTP_ENROLL_TTL_SECONDS == 600
    assert rms.EMAIL_CHANGE_TTL_SECONDS == 900
    assert rms.EMAIL_CHANGE_MAX_ATTEMPTS == 5
    assert rms.SESSION_IDLE_THROTTLE_SECONDS == 30

    assert rms._parse_int_ts(123) == 123
    assert rms._parse_int_ts(123.9) == 123
    assert rms._parse_int_ts(True) is None
    assert rms._parse_int_ts(b" 456 ") == 456
    assert rms._parse_int_ts("789") == 789
    assert rms._parse_int_ts("abc") is None
    assert rms._parse_int_ts(None) is None
    assert rms._decode_raw_str(None) is None
    assert rms._decode_raw_str(b"hola") == "hola"
    assert rms._decode_raw_str("mundo") == "mundo"
    assert rms._decode_json_payload(None) is None
    assert rms._decode_json_payload("bad-json") is None
    assert rms._decode_json_payload("[1,2]") is None
    assert rms._decode_json_payload(json.dumps({"expires_at": int(time.time()) - 1})) is None

    # Evicción por capacidad máxima y expiración exacta en mapa local
    store_test: dict[str, tuple[Any, float]] = {"old": ("v", time.monotonic() - 1.0)}
    rms._store_local_value(store_test, "k1", "v1", 10)
    assert "old" not in store_test and rms._get_local_value(store_test, "k1") == "v1"
    monkeypatch.setattr(rms, "MAX_LOCAL_SECURITY_ENTRIES", 1)
    rms._store_local_value(store_test, "k2", "v2", 10)
    assert list(store_test.keys()) == ["k2"]
    assert rms._pop_local_value(store_test, "k2") == "v2"
    assert rms._pop_local_value(store_test, "k2") is None

    # Fallback local sin Redis (client=None en desarrollo)
    cid_local = await rms.create_mfa_challenge(None, {"user_id": 9}, ttl_seconds=999)
    assert await rms.consume_mfa_challenge(None, "short") is None
    c_data = await rms.consume_mfa_challenge(None, cid_local)
    assert c_data is not None and c_data["user_id"] == 9
    assert await rms.consume_mfa_challenge(None, cid_local) is None
    assert await rms.requeue_mfa_challenge_attempt(None, cid_local, {**c_data, "attempts": 3}) is True
    assert await rms.requeue_mfa_challenge_attempt(None, cid_local, {**c_data, "attempts": 4}) is False
    assert await rms.requeue_mfa_challenge_attempt(None, cid_local, {"attempts": 0, "expires_at": 1}) is False

    await rms.store_totp_enroll_secret(None, 55, " jbswy3dp ")
    assert await rms.consume_totp_enroll_secret(None, 55) == "JBSWY3DP"
    assert await rms.consume_totp_enroll_secret(None, 55) is None

    await rms.store_email_change_challenge(None, 55, " A@B.COM ", "hash1")
    ec_data = await rms.consume_email_change_challenge(None, 55)
    assert ec_data is not None and ec_data["nuevo_correo"] == "a@b.com"
    assert await rms.requeue_email_change_attempt(None, 55, {**ec_data, "attempts": 3}) is True
    assert await rms.requeue_email_change_attempt(None, 55, {**ec_data, "attempts": 4}) is False
    assert await rms.requeue_email_change_attempt(None, 55, {"attempts": 0, "expires_at": 1}) is False

    # Throttle 30s exacto en session_idle (local y Redis con bytes y sin getdel)
    await rms.initialize_session_idle(None, "  ", 300)
    assert await rms.touch_or_check_session_idle(None, " ", 300) is True
    assert await rms.is_session_idle_expired(None, "   ") is False
    await rms.initialize_session_idle(None, "sid-loc", 10)  # clamped a >= 60s
    assert await rms.is_session_idle_expired(None, "sid-loc") is False
    assert await rms.touch_or_check_session_idle(None, "sid-loc", 300, force_refresh=False) is True
    assert await rms.touch_or_check_session_idle(None, "sid-loc", 300, force_refresh=True) is True
    await rms.clear_session_idle(None, "sid-loc")
    await rms.clear_session_idle(None, "   ")
    assert await rms.touch_or_check_session_idle(None, "sid-loc", 300) is False
    assert await rms.is_session_idle_expired(None, "sid-loc") is True

    class _TrackingRedis:
        def __init__(self, *, fail: bool = False) -> None:
            self.data: dict[str, bytes] = {}
            self.set_calls: list[tuple[str, str, int | None]] = []
            self.del_calls: list[str] = []
            self.fail = fail

        async def set(self, key: str, value: str, ex: int | None = None) -> bool:
            if self.fail:
                raise ConnectionError("redis err")
            self.set_calls.append((key, value, ex))
            self.data[key] = value.encode("utf-8")
            return True

        async def get(self, key: str) -> bytes | None:
            if self.fail:
                raise ConnectionError("redis err")
            return self.data.get(key)

        async def delete(self, key: str) -> int:
            if self.fail:
                raise ConnectionError("redis err")
            self.del_calls.append(key)
            return 1 if self.data.pop(key, None) is not None else 0

    trk = _TrackingRedis()
    # Sin getdel -> usa get+delete (y NO llama delete cuando clave ausente)
    ok_r, val_r = await rms._redis_getdel(trk, "absent")  # type: ignore[arg-type]
    assert ok_r is True and val_r is None and trk.del_calls == []
    await trk.set("present", "valor", ex=60)
    ok_r2, val_r2 = await rms._redis_getdel(trk, "present")  # type: ignore[arg-type]
    assert ok_r2 is True and val_r2 == "valor" and trk.del_calls == ["present"]

    # Throttle 30s en Redis: dentro de 30s NO llama set; >= 30s o force_refresh SÍ llama set
    trk.set_calls.clear()
    now_fixed = 1_700_000_000
    monkeypatch.setattr(rms.time, "time", lambda: float(now_fixed))
    await rms.initialize_session_idle(trk, "sid-trk", 30)  # clamped a 60
    assert trk.set_calls[-1] == ("session_idle:sid-trk", str(now_fixed), 60)
    monkeypatch.setattr(rms.time, "time", lambda: float(now_fixed + 29))
    assert await rms.touch_or_check_session_idle(trk, "sid-trk", 120, force_refresh=False) is True
    assert len(trk.set_calls) == 1
    monkeypatch.setattr(rms.time, "time", lambda: float(now_fixed + 30))
    # Lectura pasiva is_session_idle_expired NO llama set ni extiende TTL aunque hayan pasado >= 30s
    assert await rms.is_session_idle_expired(trk, "sid-trk") is False
    assert len(trk.set_calls) == 1
    assert await rms.touch_or_check_session_idle(trk, "sid-trk", 120, force_refresh=False) is True
    assert trk.set_calls[-1] == ("session_idle:sid-trk", str(now_fixed + 30), 120)
    assert await rms.touch_or_check_session_idle(trk, "sid-trk", 180, force_refresh=True) is True
    assert trk.set_calls[-1] == ("session_idle:sid-trk", str(now_fixed + 30), 180)
    # Valor corrupto (no entero o dígito Unicode no-ASCII como '²') se trata como expirado sin lanzar ValueError
    trk.data["session_idle:sid-corrupt"] = b"not-a-timestamp"
    assert await rms.is_session_idle_expired(trk, "sid-corrupt") is True
    trk.data["session_idle:sid-unicode"] = "²".encode()
    assert await rms.is_session_idle_expired(trk, "sid-unicode") is True
    await rms.clear_session_idle(trk, "sid-trk")
    assert await rms.touch_or_check_session_idle(trk, "sid-trk", 180) is False
    assert await rms.is_session_idle_expired(trk, "sid-trk") is True

    # Errores de Redis caen a fallback local en dev y fallan fail-closed en producción
    err_redis = _TrackingRedis(fail=True)
    assert await rms._redis_set_ex(err_redis, "k", "v", 10) is False  # type: ignore[arg-type]
    assert await rms._redis_getdel(err_redis, "k") == (False, None)  # type: ignore[arg-type]
    await rms.clear_session_idle(err_redis, "sid-err")  # type: ignore[arg-type]
    assert await rms.touch_or_check_session_idle(err_redis, "sid-err", 120) is False  # type: ignore[arg-type]
    assert await rms.is_session_idle_expired(err_redis, "sid-err") is True  # type: ignore[arg-type]
    await rms.initialize_session_idle(None, "sid-err-local", 120)
    assert await rms.is_session_idle_expired(err_redis, "sid-err-local") is False  # type: ignore[arg-type]

    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(HTTPException) as exc_p1:
        await rms._redis_set_ex(None, "k", "v", 10)
    assert exc_p1.value.status_code == 503
    with pytest.raises(HTTPException) as exc_p2:
        await rms._redis_getdel(None, "k")
    assert exc_p2.value.status_code == 503
    with pytest.raises(HTTPException) as exc_p3:
        await rms.touch_or_check_session_idle(None, "sid-prod", 120)
    assert exc_p3.value.status_code == 503
    with pytest.raises(HTTPException) as exc_p3b:
        await rms.is_session_idle_expired(None, "sid-prod")
    assert exc_p3b.value.status_code == 503
    with pytest.raises(HTTPException) as exc_p4:
        await rms.clear_session_idle(None, "sid-prod")
    assert exc_p4.value.status_code == 503
    with pytest.raises(HTTPException):
        await rms._redis_set_ex(err_redis, "k", "v", 10)  # type: ignore[arg-type]
    with pytest.raises(HTTPException):
        await rms._redis_getdel(err_redis, "k")  # type: ignore[arg-type]
    with pytest.raises(HTTPException):
        await rms.touch_or_check_session_idle(err_redis, "sid-prod", 120)  # type: ignore[arg-type]
    with pytest.raises(HTTPException) as exc_p5:
        await rms.is_session_idle_expired(err_redis, "sid-prod")  # type: ignore[arg-type]
    assert exc_p5.value.status_code == 503
    # Incluso en producción, un dígito Unicode no-ASCII ('²') devuelve expirado (True) y NO 503
    assert await rms.is_session_idle_expired(trk, "sid-unicode") is True
    with pytest.raises(HTTPException):
        await rms.clear_session_idle(err_redis, "sid-prod")  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_errores_y_ramas_exactas_cuenta_seguridad_service(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cubre todas las ramas de validación, 400/401/403/404/409 y mensajes exactos de cuenta_seguridad_service."""
    reset_local_security_state()
    assert cuenta_svc.ROLES_PRIVILEGIADOS_2FA == frozenset(
        {"ADMINISTRADOR", "PRESIDENTE", "VICEPRESIDENTE", "TESORERO", "SECRETARIO", "VOCERO"}
    )
    assert cuenta_svc._SMTP_TRUTHY == frozenset({"1", "true", "yes", "on"})
    for val in ("1", "true", "YES", "on"):
        monkeypatch.setenv("SMTP_ENABLED", val)
        assert cuenta_svc._smtp_habilitado() is True
    monkeypatch.setenv("SMTP_ENABLED", "false")
    assert cuenta_svc._smtp_habilitado() is False
    monkeypatch.delenv("SMTP_ENABLED", raising=False)
    assert cuenta_svc._smtp_habilitado() is False

    engine, factory = await create_sqlite_fk_factory()
    kdb = _InMemoryKeyDB(support_getdel=True)
    pwd = "ClaveBaseSvc123!"
    try:
        ctx = await seed_condo_base(factory)
        async with factory() as db:
            prop = await db.get(Usuario, ctx.propietario_id)
            pres = await db.get(Usuario, ctx.presidente_id)
            assert prop is not None and pres is not None
            prop.password_hash = get_password_hash(pwd)
            pres.password_hash = get_password_hash(pwd)
            await db.commit()

            # _resolver_condo_id defensivo
            assert cuenta_svc._resolver_condo_id(prop) == 1

            # Perfil: teléfono demasiado corto o largo -> 400 exacto
            for bad_tel in (" 1234 ", "1" * 31):
                with pytest.raises(HTTPException) as exc_tel:
                    await cuenta_svc.ejecutar_actualizar_perfil(db, prop, bad_tel)
                assert exc_tel.value.status_code == 400
                assert exc_tel.value.detail == "El teléfono debe tener entre 5 y 30 caracteres."

            # Cambio contraseña: clave actual incorrecta (400) y nueva igual a actual (400)
            with pytest.raises(HTTPException) as exc_p1:
                await cuenta_svc.ejecutar_cambiar_password_voluntario(db, kdb, prop, "MalaClave123!", "Otra1234!", None)  # type: ignore[arg-type]
            assert exc_p1.value.status_code == 400
            assert exc_p1.value.detail == "La contraseña actual es incorrecta."

            with pytest.raises(HTTPException) as exc_p2:
                await cuenta_svc.ejecutar_cambiar_password_voluntario(db, kdb, prop, pwd, pwd, None)  # type: ignore[arg-type]
            assert exc_p2.value.status_code == 400
            assert exc_p2.value.detail == "La nueva contraseña debe ser diferente a la actual."

            # Cambio correo: mismo correo (400), duplicado (409), confirmar sin reto (400)
            with pytest.raises(HTTPException) as exc_c1:
                await cuenta_svc.ejecutar_solicitar_cambio_correo(db, kdb, prop, prop.correo.upper(), pwd, None)  # type: ignore[arg-type]
            assert exc_c1.value.status_code == 400
            assert exc_c1.value.detail == "El nuevo correo debe ser diferente al correo actual."

            with pytest.raises(HTTPException) as exc_c2:
                await cuenta_svc.ejecutar_solicitar_cambio_correo(db, kdb, prop, pres.correo, pwd, None)  # type: ignore[arg-type]
            assert exc_c2.value.status_code == 409
            assert exc_c2.value.detail == "El correo electrónico ya está registrado por otro usuario del condominio."

            with pytest.raises(HTTPException) as exc_c3:
                await cuenta_svc.ejecutar_confirmar_cambio_correo(db, kdb, prop, "123456")  # type: ignore[arg-type]
            assert exc_c3.value.status_code == 400
            assert exc_c3.value.detail == "No hay una solicitud vigente de cambio de correo o el código expiró."

            # 2FA: confirmar expirado (400), desactivar sin 2FA activo (400), validar sin cifrado
            assert cuenta_svc.validar_codigo_2fa_usuario(prop, "") == (False, False)
            assert cuenta_svc.validar_codigo_2fa_usuario(prop, "123456") == (False, False)

            with pytest.raises(HTTPException) as exc_2fa_exp:
                await cuenta_svc.ejecutar_confirmar_2fa(db, kdb, prop, "123456")  # type: ignore[arg-type]
            assert exc_2fa_exp.value.status_code == 400
            assert (
                exc_2fa_exp.value.detail == "El proceso de activación 2FA expiró. Inicie nuevamente la configuración."
            )

            with pytest.raises(HTTPException) as exc_2fa_off:
                await cuenta_svc.ejecutar_desactivar_2fa(db, kdb, prop, pwd, "123456")  # type: ignore[arg-type]
            assert exc_2fa_off.value.status_code == 400
            assert exc_2fa_off.value.detail == "La autenticación 2FA no se encuentra activa en su cuenta."

            # Activar 2FA -> 409 en iniciar y confirmar repetidos; validar_codigo_2fa_usuario recovery disallow/allow
            start_res = await cuenta_svc.ejecutar_iniciar_2fa(kdb, prop, pwd)  # type: ignore[arg-type]
            assert start_res.expira_en_segundos == 600
            valid_totp = totp.compute_totp_code(start_res.secret_manual)
            conf_res = await cuenta_svc.ejecutar_confirmar_2fa(db, kdb, prop, valid_totp)  # type: ignore[arg-type]
            assert conf_res.totp_enabled is True and len(conf_res.codigos_recuperacion) == 8

            with pytest.raises(HTTPException) as exc_dup1:
                await cuenta_svc.ejecutar_iniciar_2fa(kdb, prop, pwd)  # type: ignore[arg-type]
            assert exc_dup1.value.status_code == 409
            assert exc_dup1.value.detail == "La autenticación de dos factores (2FA) ya está activa en su cuenta."

            with pytest.raises(HTTPException) as exc_dup2:
                await cuenta_svc.ejecutar_confirmar_2fa(db, kdb, prop, valid_totp)  # type: ignore[arg-type]
            assert exc_dup2.value.status_code == 409

            assert cuenta_svc.validar_codigo_2fa_usuario(prop, valid_totp, permitir_recovery=False) == (True, False)
            assert cuenta_svc.validar_codigo_2fa_usuario(
                prop, conf_res.codigos_recuperacion[0], permitir_recovery=False
            ) == (
                False,
                False,
            )
            assert cuenta_svc.validar_codigo_2fa_usuario(prop, "ZZZZ-9999", permitir_recovery=True) == (False, False)
            assert cuenta_svc.validar_codigo_2fa_usuario(
                prop, conf_res.codigos_recuperacion[0], permitir_recovery=True
            ) == (
                True,
                True,
            )

            # Reset 2FA administrativo: 404 usuario inexistente y 400 clave actor incorrecta
            with pytest.raises(HTTPException) as exc_r404:
                await cuenta_svc.ejecutar_reset_2fa_administrativo(db, kdb, pres, 999_999, pwd, None)  # type: ignore[arg-type]
            assert exc_r404.value.status_code == 404
            assert exc_r404.value.detail == "Usuario no encontrado en el condominio."

            # resolver_login_2fa: reto ausente (401), usuario inexistente (401), enroll inválido y verify TOTP
            with pytest.raises(HTTPException) as exc_m1:
                await cuenta_svc.resolver_login_2fa(db, kdb, "nonexistent-challenge-id-0000", "123456")  # type: ignore[arg-type]
            assert exc_m1.value.status_code == 401
            assert exc_m1.value.detail == "Reto 2FA inválido o expirado."

            cid_ghost = await rms.create_mfa_challenge(kdb, {"user_id": 999_999, "condominio_id": 1, "mode": "verify"})  # type: ignore[arg-type]
            with pytest.raises(HTTPException) as exc_m2:
                await cuenta_svc.resolver_login_2fa(db, kdb, cid_ghost, "123456")  # type: ignore[arg-type]
            assert exc_m2.value.status_code == 401

            cid_enr, sec_enr, _ = await cuenta_svc.iniciar_reto_login_2fa(kdb, pres, "enroll")  # type: ignore[arg-type]
            assert sec_enr is not None
            with pytest.raises(HTTPException) as exc_m3:
                await cuenta_svc.resolver_login_2fa(db, kdb, cid_enr, "000000")  # type: ignore[arg-type]
            assert exc_m3.value.status_code == 401
            assert exc_m3.value.detail == "Código 2FA inválido."

            cid_ver, _, _ = await cuenta_svc.iniciar_reto_login_2fa(kdb, prop, "verify")  # type: ignore[arg-type]
            u_ver, rec_ver = await cuenta_svc.resolver_login_2fa(db, kdb, cid_ver, valid_totp)  # type: ignore[arg-type]
            assert u_ver.id == prop.id and rec_ver is None
    finally:
        reset_local_security_state()
        await engine.dispose()


@pytest.mark.asyncio
async def test_blindaje_zero_cache_secretos_enroll_max_intentos_revocacion_y_mutantes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Certifica: cero cacheo de secretos en KeyDB, 5 intentos enroll 2FA, bloqueo revocados, tenant CLI y mutantes."""
    from types import SimpleNamespace

    from src.redis_client import revoke_user_session
    from src.schemas import ConfiguracionCondominioResponse, FuncionesActivasSchema

    reset_local_security_state()
    assert rms.TOTP_ENROLL_MAX_ATTEMPTS == 5

    # 0) Cobertura estricta de _parse_totp_enroll_raw y fallback local de totp_enroll
    assert rms._parse_totp_enroll_raw(None) is None
    assert rms._parse_totp_enroll_raw("{malformed") is None
    assert rms._parse_totp_enroll_raw('{"secret_b32": "   "}') is None
    assert rms._parse_totp_enroll_raw('{"secret_b32": 123}') is None
    legacy_parsed = rms._parse_totp_enroll_raw(" legacyb32 ")
    assert legacy_parsed is not None and legacy_parsed["secret_b32"] == "LEGACYB32" and legacy_parsed["attempts"] == 0
    await rms.store_totp_enroll_secret(None, 77, " localb32 ", ttl_seconds=9999)
    local_ch = await rms.consume_totp_enroll_challenge(None, 77)
    assert local_ch is not None and local_ch["secret_b32"] == "LOCALB32"
    assert local_ch["expires_at"] - int(time.time()) <= rms.TOTP_ENROLL_TTL_SECONDS
    assert await rms.requeue_totp_enroll_attempt(None, 77, local_ch) is True
    local_ch2 = await rms.consume_totp_enroll_challenge(None, 77)
    assert local_ch2 is not None and local_ch2["attempts"] == 1
    assert await rms.requeue_totp_enroll_attempt(None, 77, {**local_ch2, "attempts": 4}) is False
    assert await rms.requeue_totp_enroll_attempt(None, 77, {**local_ch2, "expires_at": 1}) is False

    # 1) Helpers puros de cuenta_seguridad_service (mata mutantes en fronteras y tipos)
    assert cuenta_svc._resolver_condo_id(SimpleNamespace(condominio_id=3)) == 3  # type: ignore[arg-type]
    assert cuenta_svc._resolver_condo_id(SimpleNamespace(condominio_id=0)) == 1  # type: ignore[arg-type]
    assert cuenta_svc._resolver_condo_id(SimpleNamespace(condominio_id=True)) == 1  # type: ignore[arg-type]
    assert cuenta_svc._resolver_condo_id(SimpleNamespace(condominio_id=None)) == 1  # type: ignore[arg-type]

    cfg_sample = ConfiguracionCondominioResponse(
        condominio_id=1,
        funciones=FuncionesActivasSchema(),
        timeout_inactividad_admin_min=11,
        timeout_inactividad_residente_min=42,
        exigir_2fa_privilegiados=False,
    )
    assert cuenta_svc.resolver_timeout_inactividad_min(cfg_sample, "ADMINISTRADOR") == 11
    assert cuenta_svc.resolver_timeout_inactividad_min(cfg_sample, " proPietario ") == 42

    h1 = cuenta_svc._hash_email_verification_code(7, " 123456 ")
    h2 = cuenta_svc._hash_email_verification_code(7, "123456")
    h3 = cuenta_svc._hash_email_verification_code(8, "123456")
    assert h1 == h2 and h1 != h3 and len(h1) == 64
    gen_code = cuenta_svc._generar_codigo_verificacion_correo()
    assert len(gen_code) == 6 and gen_code.isdigit()

    # _descifrar_secreto_usuario exige ct, iv y tag bytes válidos
    for bad_user in (
        SimpleNamespace(
            id=1, condominio_id=1, totp_secret_ciphertext=None, totp_secret_iv=b"a" * 12, totp_secret_tag=b"b" * 16
        ),
        SimpleNamespace(
            id=1, condominio_id=1, totp_secret_ciphertext=b"ct", totp_secret_iv=None, totp_secret_tag=b"b" * 16
        ),
        SimpleNamespace(
            id=1, condominio_id=1, totp_secret_ciphertext=b"ct", totp_secret_iv=b"a" * 12, totp_secret_tag=None
        ),
    ):
        with pytest.raises(ValueError, match=r"^El usuario no posee secreto TOTP cifrado válido\.$"):
            cuenta_svc._descifrar_secreto_usuario(bad_user)  # type: ignore[arg-type]

    engine, factory = await create_sqlite_fk_factory()
    kdb = _InMemoryKeyDB(support_getdel=True)
    pwd = "ClaveBlindajeH30!2026"
    pwd2 = "ClaveBlindajeH30#2027"

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    try:
        ctx = await seed_condo_base(factory)
        async with factory() as db:
            prop = await db.get(Usuario, ctx.propietario_id)
            pres = await db.get(Usuario, ctx.presidente_id)
            assert prop is not None and pres is not None
            prop.password_hash = get_password_hash(pwd)
            prop.debe_cambiar_password = True
            pres.password_hash = get_password_hash(pwd)
            await db.commit()

            # Límites exactos de longitud de teléfono (5 y 30 pasan)
            p5 = await cuenta_svc.ejecutar_actualizar_perfil(db, prop, " 12345 ")
            assert p5.telefono == "12345"
            p30 = await cuenta_svc.ejecutar_actualizar_perfil(db, prop, "9" * 30)
            assert p30.telefono == "9" * 30

            # Cambio voluntario limpia debe_cambiar_password y rota session_epoch
            ep1 = await cuenta_svc.ejecutar_cambiar_password_voluntario(db, kdb, prop, pwd, pwd2, None)  # type: ignore[arg-type]
            assert ep1 == 1 and prop.debe_cambiar_password is False

            # Enrolamiento 2FA: máximo 5 intentos sin resetear TTL
            start_r = await cuenta_svc.ejecutar_iniciar_2fa(kdb, prop, pwd2)  # type: ignore[arg-type]
            assert start_r.expira_en_segundos == rms.TOTP_ENROLL_TTL_SECONDS
            key_enroll = rms.build_totp_enroll_key(prop.id)
            stored_enroll_0 = json.loads((await kdb.get(key_enroll)) or "{}")
            orig_exp = stored_enroll_0["expires_at"]
            for i in range(5):
                with pytest.raises(HTTPException) as exc_bad_c:
                    await cuenta_svc.ejecutar_confirmar_2fa(db, kdb, prop, "000000")  # type: ignore[arg-type]
                assert exc_bad_c.value.status_code == 400
                assert exc_bad_c.value.detail == "Código TOTP de verificación inválido."
                cur_raw = await kdb.get(key_enroll)
                if i < 4:
                    cur_obj = json.loads(cur_raw or "{}")
                    assert cur_obj["attempts"] == i + 1
                    assert cur_obj["expires_at"] == orig_exp
                else:
                    assert cur_raw is None
            # 6to intento informa reto expirado
            with pytest.raises(HTTPException) as exc_exp_after:
                await cuenta_svc.ejecutar_confirmar_2fa(db, kdb, prop, "000000")  # type: ignore[arg-type]
            assert exc_exp_after.value.status_code == 400
            assert "expiró" in exc_exp_after.value.detail

            # Activar 2FA de verdad y probar _exigir_step_up_usuario (recovery rechazado por defecto, aceptado si True)
            start_r2 = await cuenta_svc.ejecutar_iniciar_2fa(kdb, prop, pwd2)  # type: ignore[arg-type]
            valid_code = totp.compute_totp_code(start_r2.secret_manual)
            conf_r2 = await cuenta_svc.ejecutar_confirmar_2fa(db, kdb, prop, valid_code)  # type: ignore[arg-type]
            assert conf_r2.mensaje == (
                "Autenticación 2FA activada. Guarde sus 8 códigos de recuperación en un lugar seguro."
            )

            with pytest.raises(HTTPException) as exc_su1:
                await cuenta_svc._exigir_step_up_usuario(prop, pwd2, conf_r2.codigos_recuperacion[0])
            assert exc_su1.value.status_code == 401
            assert exc_su1.value.detail == "Código de verificación 2FA inválido o requerido."

            assert (
                await cuenta_svc._exigir_step_up_usuario(
                    prop, pwd2, conf_r2.codigos_recuperacion[0], permitir_recovery=True
                )
                is True
            )

            # Cambio correo SMTP=true: mensaje, cuerpo, re-encolado, 409 en confirmación si tomado y éxito
            monkeypatch.setenv("SMTP_ENABLED", "true")
            res_smtp, ep_none = await cuenta_svc.ejecutar_solicitar_cambio_correo(
                db,
                kdb,
                prop,
                "Nuevo.Smtp@Condo.Test ",
                pwd2,
                valid_code,  # type: ignore[arg-type]
            )
            assert ep_none is None
            assert res_smtp.estado == "PENDIENTE_VERIFICACION"
            assert res_smtp.correo == "nuevo.smtp@condo.test"
            assert res_smtp.mensaje == "Se envió un código de verificación de 6 dígitos al nuevo correo electrónico."
            last_msg = json.loads(kdb.lists["queue:notifications"][-1])
            assert last_msg["destinatarios"] == ["nuevo.smtp@condo.test"]
            assert last_msg["asunto"] == "Verificación de nuevo correo — Condominio App"
            code_email = last_msg["cuerpo"].rsplit(" ", 1)[-1].strip()
            assert cuenta_svc._es_codigo_correo_valido({"code_hash": ""}, prop.id, code_email) is False
            with pytest.raises(HTTPException) as exc_bad_em:
                await cuenta_svc.ejecutar_confirmar_cambio_correo(db, kdb, prop, "000000")  # type: ignore[arg-type]
            assert exc_bad_em.value.status_code == 400
            assert exc_bad_em.value.detail == "Código de verificación inválido."
            res_conf_mail, ep2 = await cuenta_svc.ejecutar_confirmar_cambio_correo(db, kdb, prop, code_email)  # type: ignore[arg-type]
            assert ep2 == 2 and res_conf_mail.estado == "ACTUALIZADO" and prop.correo == "nuevo.smtp@condo.test"
            assert res_conf_mail.mensaje == "Nuevo correo verificado y actualizado correctamente."
            monkeypatch.setenv("SMTP_ENABLED", "false")

            # Cambio inmediato de correo (SMTP=false) actualiza y rota epoch
            res_imm, ep3 = await cuenta_svc.ejecutar_solicitar_cambio_correo(
                db,
                kdb,
                prop,
                "inmediato@condo.test",
                pwd2,
                valid_code,  # type: ignore[arg-type]
            )
            assert ep3 == 3 and res_imm.estado == "ACTUALIZADO" and prop.correo == "inmediato@condo.test"
            assert res_imm.mensaje == "Correo electrónico actualizado y sesión rotada correctamente."

            # Cuenta revocada o deshabilitada NO muta BD ni quema códigos en resolver_login_2fa
            cid_enr_rev, sec_enr_rev, uri_enr_rev = await cuenta_svc.iniciar_reto_login_2fa(kdb, pres, "enroll")  # type: ignore[arg-type]
            assert sec_enr_rev is not None and uri_enr_rev is not None and sec_enr_rev in uri_enr_rev
            stored_mfa = json.loads((await kdb.get(rms.build_mfa_challenge_key(cid_enr_rev))) or "{}")
            assert stored_mfa["user_id"] == pres.id and stored_mfa["mode"] == "enroll"
            assert stored_mfa["pending_secret_b32"] == sec_enr_rev
            await revoke_user_session(kdb, pres.id)  # type: ignore[arg-type]
            with pytest.raises(HTTPException) as exc_rev:
                await cuenta_svc.resolver_login_2fa(
                    db,
                    kdb,
                    cid_enr_rev,
                    totp.compute_totp_code(sec_enr_rev),  # type: ignore[arg-type]
                )
            assert exc_rev.value.status_code == 403
            assert exc_rev.value.detail == "Cuenta o sesión revocada por la administración."
            await db.refresh(pres)
            assert pres.totp_enabled is False

            # Cuenta deshabilitada (es_activo=False y rol != FANTASMA) tampoco pasa login/2fa
            prop.es_activo = False
            await db.commit()
            cid_dis, _, _ = await cuenta_svc.iniciar_reto_login_2fa(kdb, prop, "verify")  # type: ignore[arg-type]
            with pytest.raises(HTTPException) as exc_dis_acc:
                await cuenta_svc.resolver_login_2fa(db, kdb, cid_dis, valid_code)  # type: ignore[arg-type]
            assert exc_dis_acc.value.status_code == 403
            assert exc_dis_acc.value.detail == "Cuenta deshabilitada por la administración."
            prop.es_activo = True
            await db.commit()

            # limpiar_totp_usuario_por_correo aísla por condominio_id
            with pytest.raises(ValueError, match="No se encontró"):
                await idle_guard.limpiar_totp_usuario_por_correo(db, prop.correo, condominio_id=999)
            cleaned = await idle_guard.limpiar_totp_usuario_por_correo(db, prop.correo, condominio_id=1)
            assert cleaned.totp_enabled is False and cleaned.totp_secret_ciphertext is None
            assert cleaned.totp_recovery_codes_hashes == "[]"

        # 2) Prueba HTTP integral: Idempotency-Key en /2fa/iniciar, /2fa/confirmar y /api/usuarios NO cachea secretos
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_redis_client] = lambda: kdb
        kdb.store.clear()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            r_in = await client.post("/api/auth/login", json={"correo": "inmediato@condo.test", "password": pwd2})
            assert r_in.status_code == 200
            csrf = r_in.json()["csrf_token"]

            idem_init = str(uuid.uuid4())
            r_init = await client.post(
                "/api/auth/2fa/iniciar",
                json={"password_actual": pwd2},
                headers={"X-CSRF-Token": csrf, "Idempotency-Key": idem_init},
            )
            assert r_init.status_code == 200
            secret_plain = r_init.json()["secret_manual"]
            # Ninguna clave idemp:* en KeyDB puede contener el secreto Base32 ni otpauth://
            for k, (val, _) in kdb.store.items():
                if k.startswith("idemp:"):
                    assert secret_plain not in val
                    assert "otpauth://" not in val
            # Reintentar misma Idempotency-Key devuelve 409 (no replay del secreto)
            r_init_rep = await client.post(
                "/api/auth/2fa/iniciar",
                json={"password_actual": pwd2},
                headers={"X-CSRF-Token": csrf, "Idempotency-Key": idem_init},
            )
            assert r_init_rep.status_code == 409

            idem_conf = str(uuid.uuid4())
            r_conf = await client.post(
                "/api/auth/2fa/confirmar",
                json={"codigo": totp.compute_totp_code(secret_plain)},
                headers={"X-CSRF-Token": csrf, "Idempotency-Key": idem_conf},
            )
            assert r_conf.status_code == 200
            rec_codes = r_conf.json()["codigos_recuperacion"]
            for k, (val, _) in kdb.store.items():
                if k.startswith("idemp:"):
                    for rc in rec_codes:
                        assert rc not in val
            r_conf_rep = await client.post(
                "/api/auth/2fa/confirmar",
                json={"codigo": totp.compute_totp_code(secret_plain)},
                headers={"X-CSRF-Token": csrf, "Idempotency-Key": idem_conf},
            )
            assert r_conf_rep.status_code == 409
    finally:
        app.dependency_overrides.clear()
        reset_local_security_state()
        await engine.dispose()
