# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Pruebas unitarias e integración SQLite para rol ADMINISTRADOR y Diagnóstico Multi-Componente (Hito 27)."""

from __future__ import annotations

import base64
import io
import json
import logging
import tarfile
import time
import uuid
import zipfile
from collections.abc import AsyncIterator, Generator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src import diagnostico_service as diag_svc
from src import diagnostico_sondas as diag_sondas
from src.database import get_db
from src.dependencies import ROLES_ACTIVOS_VALIDOS, get_current_user
from src.diagnostico_sanitizador import (
    _ENV_SECRET_KEYS,
    _MIN_LITERAL_SECRET_LEN,
    construir_nombre_y_mime_paquete,
    crear_archivo_targz_bytes,
    crear_archivo_zip_bytes,
    redactar_estructura_diagnostico,
    redactar_texto_diagnostico,
    sanitizar_mapa_archivos,
)
from src.diagnostico_service import (
    APP_VERSION,
    DEFAULT_DIAGNOSTIC_LOG_LINES,
    DIAGNOSTIC_KEYDB_TTL_SECONDS,
    MAX_DIAGNOSTIC_LOG_LINES,
    MAX_UI_EVENTS_STORED,
    PREVIEW_MAX_LINES,
    ROLES_DIAGNOSTICO,
    WORKER_HEARTBEAT_MAX_AGE_SECONDS,
    WORKER_HEARTBEAT_TTL_SECONDS,
    WORKER_LOG_RING_SIZE,
    _ApiDiagnosticLogHandler,
    _WorkerDiagnosticLogHandler,
    _armar_archivos_paquete,
    _combinar_eventos_frontend,
    _decodificar_lineas_texto,
    _decodificar_lista_json_segura,
    _evaluar_estado_global,
    _leer_latido_archivo_local,
    _parsear_latido_keydb,
    _sondear_frontend_nginx,
    _sondear_keydb,
    _sondear_minio,
    _sondear_postgres,
    _sondear_worker,
    construir_paquete_soporte,
    instalar_handler_logs_api,
    instalar_handler_logs_worker,
    obtener_lineas_log_api,
    obtener_resumen_diagnostico,
    registrar_evento_ui,
    registrar_linea_log_api,
    reiniciar_estado_diagnostico_local,
    volcar_telemetria_worker_keydb,
)
from src.diagnostico_sondas import (
    HTTP_PROBE_TIMEOUT_SECONDS,
    clave_worker_heartbeat,
    sondear_api,
    sondear_http_interno,
)
from src.main import app
from src.models import ConsultaComunitaria, OpcionConsulta, Usuario
from src.redis_client import get_redis_client, reset_local_security_state
from src.schemas import ComponenteSaludResponse, DiagnosticoPaqueteRequest, UiEventoDiagnosticoRequest
from src.security import create_access_token
from src.worker_scheduler import _MEDIA_DLQ, _MEDIA_QUEUE, _NOTIFICATIONS_DLQ, _NOTIFICATIONS_QUEUE
from tests._sqlite_helpers import SeededCondoContext, create_sqlite_fk_factory, seed_condo_base


class _FakeKeyDb:
    """KeyDB en memoria minimalista para certificar listas, TTL y latido de diagnóstico."""

    def __init__(self, *, fail_ping: bool = False, fail_ops: bool = False) -> None:
        self.lists: dict[str, list[str]] = {}
        self.kv: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.ltrim_calls: list[tuple[str, int, int]] = []
        self.lrange_calls: list[tuple[str, int, int]] = []
        self.fail_ping = fail_ping
        self.fail_ops = fail_ops

    async def ping(self) -> bool:
        if self.fail_ping:
            raise RedisError("keydb down")
        return True

    async def set(self, key: str, value: str, ex: int | None = None, nx: bool = False) -> bool:
        if self.fail_ops:
            raise RedisError("set failed")
        if nx and key in self.kv:
            return False
        self.kv[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def get(self, key: str) -> str | None:
        if self.fail_ops:
            raise RedisError("get failed")
        return self.kv.get(key)

    async def delete(self, key: str) -> int:
        return 1 if self.kv.pop(key, None) is not None else 0

    async def lpush(self, key: str, value: str) -> int:
        if self.fail_ops:
            raise RedisError("lpush failed")
        bucket = self.lists.setdefault(key, [])
        bucket.insert(0, value)
        return len(bucket)

    async def ltrim(self, key: str, start: int, end: int) -> bool:
        if self.fail_ops:
            raise RedisError("ltrim failed")
        self.ltrim_calls.append((key, start, end))
        bucket = self.lists.get(key, [])
        self.lists[key] = bucket[start : end + 1]
        return True

    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        if self.fail_ops:
            raise RedisError("lrange failed")
        self.lrange_calls.append((key, start, end))
        bucket = self.lists.get(key, [])
        return bucket[start : end + 1]

    async def llen(self, key: str) -> int:
        if self.fail_ops:
            raise RedisError("llen failed")
        return len(self.lists.get(key, []))

    async def expire(self, key: str, ttl: int) -> bool:
        if self.fail_ops:
            raise RedisError("expire failed")
        self.ttls[key] = ttl
        return True

    async def exists(self, key: str) -> int:
        return 1 if key in self.kv else 0


@pytest.fixture(autouse=True)
def _aislar_diagnostico(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    app.dependency_overrides.clear()
    reset_local_security_state()
    reiniciar_estado_diagnostico_local()
    monkeypatch.delenv("MINIO_ENDPOINT", raising=False)
    monkeypatch.delenv("FRONTEND_HEALTH_URL", raising=False)
    monkeypatch.setenv("WORKER_HEARTBEAT_PATH", "/tmp/nonexistent-qa-hb-condo")
    try:
        yield
    finally:
        app.dependency_overrides.clear()
        reset_local_security_state()
        reiniciar_estado_diagnostico_local()


@asynccontextmanager
async def _entorno_diagnostico(
    fake_redis: _FakeKeyDb | None = None,
) -> AsyncIterator[
    tuple[async_sessionmaker[AsyncSession], SeededCondoContext, dict[str, Usuario], AsyncClient, _FakeKeyDb]
]:
    engine, factory = await create_sqlite_fk_factory()
    redis_inst = fake_redis if fake_redis is not None else _FakeKeyDb()
    try:
        ctx = await seed_condo_base(factory)
        async with factory() as session:
            presidente = await session.get(Usuario, ctx.presidente_id)
            tesorero = await session.get(Usuario, ctx.tesorero_id)
            propietario = await session.get(Usuario, ctx.propietario_id)
            inquilino = await session.get(Usuario, ctx.inquilino_id)
            assert presidente and tesorero and propietario and inquilino
            admin = Usuario(
                condominio_id=1,
                nombre="Administrador Técnico Día 0",
                cedula="V-00000099",
                correo="admin.tecnico@condominio.test",
                telefono="+584120000099",
                password_hash=presidente.password_hash,
                es_activo=True,
                rol="ADMINISTRADOR",
            )
            fantasma = Usuario(
                condominio_id=1,
                nombre="Vecino Fantasma",
                cedula="V-00000088",
                correo="fantasma.diag@condominio.test",
                telefono="+584120000088",
                password_hash=presidente.password_hash,
                es_activo=False,
                rol="FANTASMA",
            )
            session.add_all([admin, fantasma])
            await session.commit()
            await session.refresh(admin)
            await session.refresh(fantasma)

        usuarios = {
            "admin": admin,
            "presidente": presidente,
            "tesorero": tesorero,
            "propietario": propietario,
            "inquilino": inquilino,
            "fantasma": fantasma,
        }

        async def _override_db() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                yield session

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_redis_client] = lambda: redis_inst
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            yield factory, ctx, usuarios, client, redis_inst
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def _headers_jwt(usuario: Usuario, *, idempotency: bool = False) -> dict[str, str]:
    token = create_access_token(
        {
            "sub": usuario.correo,
            "rol": usuario.rol,
            "id": usuario.id,
            "condominio_id": usuario.condominio_id,
            "sid": f"sid-{usuario.id}",
        }
    )
    headers = {"Authorization": f"Bearer {token}"}
    if idempotency:
        headers["Idempotency-Key"] = str(uuid.uuid4())
    return headers


# ==============================================================================
# 1. MOTOR PURO DE SANITIZACIÓN Y EMPAQUETADO (src/diagnostico_sanitizador.py)
# ==============================================================================


def test_sanitizador_expurga_todos_los_patrones_y_literales(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _MIN_LITERAL_SECRET_LEN == 6
    assert redactar_texto_diagnostico("") == ("", 0)
    assert redactar_texto_diagnostico("mensaje inocuo sin secretos") == ("mensaje inocuo sin secretos", 0)

    # Lista explícita (oráculo independiente de _ENV_SECRET_KEYS) para matar mutantes de nombres de env
    claves_esperadas = (
        "SECRET_KEY",
        "METRICS_AUTH_TOKEN",
        "POSTGRES_PASSWORD",
        "POSTGRES_APP_PASSWORD",
        "KEYDB_PASSWORD",
        "MINIO_ROOT_PASSWORD",
        "SMTP_PASSWORD",
        "BACKUP_PASSPHRASE",
        "BOOTSTRAP_ADMIN_PASSWORD",
        "DATABASE_URL",
        "ADMIN_DATABASE_URL",
        "REDIS_URL",
    )
    assert _ENV_SECRET_KEYS == claves_esperadas
    for env_key in claves_esperadas:
        monkeypatch.delenv(env_key, raising=False)
    for idx, env_key in enumerate(claves_esperadas):
        val = f"  fake-env-val-{idx:02d}-xyz  "
        monkeypatch.setenv(env_key, val)
        limpio_env, cnt_env = redactar_texto_diagnostico(f"leak:{val.strip()} repeat:{val.strip()}")
        assert limpio_env == "leak:[REDACTED] repeat:[REDACTED]"
        assert cnt_env == 2
        monkeypatch.delenv(env_key, raising=False)

    # Frontera exacta de longitud mínima (5 ignorado vs 6 redactado) y deduplicación
    monkeypatch.setenv("SECRET_KEY", "abcde")  # len == 5 -> ignorado
    assert redactar_texto_diagnostico("valor abcde intacto") == ("valor abcde intacto", 0)
    monkeypatch.setenv("SECRET_KEY", "abcdef")  # len == 6 -> redactado
    monkeypatch.setenv("KEYDB_PASSWORD", "abcdef")  # duplicado -> no duplica reemplazo
    assert redactar_texto_diagnostico("valor abcdef aqui", secretos_extra=("12345", "123456")) == (
        "valor [REDACTED] aqui",
        1,
    )
    assert redactar_texto_diagnostico("extra 12345 vs 123456", secretos_extra=("12345", "123456")) == (
        "extra 12345 vs [REDACTED]",
        1,
    )

    # Extracción de contraseñas embebidas en DSNs (ADMIN_DATABASE_URL / REDIS_URL) aun sin POSTGRES_PASSWORD
    monkeypatch.setenv("ADMIN_DATABASE_URL", "postgresql+asyncpg://admin:FakeDsn%40Pass99@postgres:5432/condo")
    monkeypatch.setenv("REDIS_URL", "redis://:FakeKeydbBare77@keydb:6379/0")
    monkeypatch.setenv("DATABASE_URL", "http://[invalid-ipv6")
    dsn_limpio, dsn_cnt = redactar_texto_diagnostico("Fuga bare FakeDsn@Pass99 y FakeDsn%40Pass99 y FakeKeydbBare77")
    assert dsn_limpio == "Fuga bare [REDACTED] y [REDACTED] y [REDACTED]"
    assert dsn_cnt == 3
    monkeypatch.delenv("ADMIN_DATABASE_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    monkeypatch.setenv("SECRET_KEY", "fake-super-secret-master-key-12345")
    monkeypatch.delenv("KEYDB_PASSWORD", raising=False)
    fake_jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJhZG1pbkB0ZXN0In0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
    texto_bruto = (
        f"Authorization: Bearer tok_super_secreto_123\n"
        f"JWT={fake_jwt}\n"
        f"Cookie: access_token=Bearer xyz; csrf_token=abc\n"
        f"Set-Cookie: refresh_token=topsecret; HttpOnly\n"
        f"DB=postgresql+asyncpg://appuser:fake-pg-pass-99@postgres:5432/condo\n"
        f"CACHE=redis://:fake-keydb-pass-88@keydb:6379/0\n"
        f'{{"password": "fake-json-pwd", "csrf_token": "fake-csrf-99", "metrics_auth_token": "fake-met-11"}}\n'
        f"minio_root_password=fake-minio-pwd smtp_password: fake-smtp-pwd\n"
        f"Literal env: fake-super-secret-master-key-12345 y extra: fake-extra-token-77 y short: xy"
    )
    limpio, conteo = redactar_texto_diagnostico(texto_bruto, secretos_extra=("fake-extra-token-77", "xy"))

    assert conteo == 14
    for prohibido in (
        "tok_super_secreto_123",
        fake_jwt,
        "topsecret",
        "fake-pg-pass-99",
        "fake-keydb-pass-88",
        "fake-json-pwd",
        "fake-csrf-99",
        "fake-met-11",
        "fake-minio-pwd",
        "fake-smtp-pwd",
        "fake-super-secret-master-key-12345",
        "fake-extra-token-77",
    ):
        assert prohibido not in limpio
    assert "Authorization: Bearer [REDACTED]" in limpio
    assert "JWT=[REDACTED_JWT]" in limpio
    assert "Cookie: [REDACTED]" in limpio
    assert "Set-Cookie: [REDACTED]" in limpio
    assert "postgresql+asyncpg://appuser:[REDACTED]@postgres:5432/condo" in limpio
    assert "redis://:[REDACTED]@keydb:6379/0" in limpio
    assert '"password": "[REDACTED]"' in limpio
    assert "minio_root_password=[REDACTED]" in limpio
    assert "smtp_password: [REDACTED]" in limpio
    assert "short: xy" in limpio

    # Idempotencia estricta: una segunda pasada sobre texto ya redactado no debe sumar falsos positivos
    limpio_2, conteo_2 = redactar_texto_diagnostico(limpio, secretos_extra=("fake-extra-token-77", "xy"))
    assert limpio_2 == limpio
    assert conteo_2 == 0

    # Query-strings sensibles (?token=, &api_key=), cookies con comillas y sanitización estructural JSON-safe
    url_q, cnt_q = redactar_texto_diagnostico("GET /ws?token=tok_q_1&api_key=key_q_2#frag")
    assert url_q == "GET /ws?token=[REDACTED]&api_key=[REDACTED]#frag"
    assert cnt_q == 2
    assert redactar_texto_diagnostico(url_q) == (url_q, 0)

    cookie_q, cnt_cq = redactar_texto_diagnostico('Set-Cookie: sid="quoted_secret"; HttpOnly | ok')
    assert cookie_q == "Set-Cookie: [REDACTED] | ok"
    assert cnt_cq == 1
    assert redactar_texto_diagnostico(cookie_q) == (cookie_q, 0)

    estruct_limpia, cnt_est = redactar_estructura_diagnostico(
        {
            "password": "raw-pwd-val",
            "token": "[REDACTED]",
            "secret": "",
            "nota": 'Error con Cookie: sid="abc_999" y Bearer tok_abc',
            "items": [{"api_key": "raw-api-k", "ok": 42, "flag": True}],
        }
    )
    assert cnt_est == 4
    assert estruct_limpia == {
        "password": "[REDACTED]",
        "token": "[REDACTED]",
        "secret": "",
        "nota": "Error con Cookie: [REDACTED]",
        "items": [{"api_key": "[REDACTED]", "ok": 42, "flag": True}],
    }
    assert redactar_estructura_diagnostico(estruct_limpia) == (estruct_limpia, 0)

    # Oráculo completo de claves sensibles JSON en redactar_estructura_diagnostico (case-insensitive)
    for clave_sensible in (
        "password",
        "passwd",
        "passphrase",
        "password_hash",
        "password_temporal",
        "nueva_password",
        "password_actual",
        "secret",
        "secret_key",
        "api_key",
        "apikey",
        "auth_token",
        "access_token",
        "refresh_token",
        "csrf_token",
        "x-csrf-token",
        "metrics_auth_token",
        "private_key",
        "minio_root_password",
        "keydb_password",
        "postgres_password",
        "postgres_app_password",
        "smtp_password",
        "backup_passphrase",
        "bootstrap_admin_password",
        "token",
    ):
        res_k, cnt_k = redactar_estructura_diagnostico({clave_sensible.upper(): "raw-val-123"})
        assert res_k == {clave_sensible.upper(): "[REDACTED]"}
        assert cnt_k == 1
        assert redactar_estructura_diagnostico({clave_sensible: "[REDACTED_JWT]"}) == (
            {clave_sensible: "[REDACTED_JWT]"},
            0,
        )


def test_sanitizador_mapa_y_archivos_zip_y_targz() -> None:
    archivos_crudos = {
        "a.log": "Bearer secreto_uno_abc",
        "b.json": '{"secret_key": "secreto_dos_def"}',
    }
    limpios, total = sanitizar_mapa_archivos(archivos_crudos)
    assert total == 2
    assert limpios["a.log"] == "Bearer [REDACTED]"
    assert limpios["b.json"] == '{"secret_key": "[REDACTED]"}'

    zip_bytes = crear_archivo_zip_bytes(limpios)
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        assert sorted(zf.namelist()) == ["a.log", "b.json"]
        assert zf.getinfo("a.log").compress_type == zipfile.ZIP_DEFLATED
        assert zf.read("a.log").decode("utf-8") == "Bearer [REDACTED]"

    tgz_bytes = crear_archivo_targz_bytes(limpios)
    with tarfile.open(fileobj=io.BytesIO(tgz_bytes), mode="r:gz") as tf:
        assert sorted(tf.getnames()) == ["a.log", "b.json"]
        info_b = tf.getmember("b.json")
        assert info_b.size == len(limpios["b.json"].encode("utf-8"))
        assert info_b.mtime > 0
        extracted = tf.extractfile("b.json")
        assert extracted is not None
        assert extracted.read().decode("utf-8") == '{"secret_key": "[REDACTED]"}'

    momento = datetime(2026, 11, 28, 15, 30, 45, tzinfo=UTC)
    assert construir_nombre_y_mime_paquete("zip", momento) == (
        "condominio-soporte-diagnostico-20261128-153045.zip",
        "application/zip",
    )
    assert construir_nombre_y_mime_paquete("tar.gz", momento) == (
        "condominio-soporte-diagnostico-20261128-153045.tar.gz",
        "application/gzip",
    )
    auto_name, auto_mime = construir_nombre_y_mime_paquete("zip")
    assert auto_name.startswith("condominio-soporte-diagnostico-")
    assert auto_name.endswith(".zip")
    assert auto_mime == "application/zip"


# ==============================================================================
# 2. HANDLERS DE LOGS, SONDAS Y LÍMITES 500 LÍNEAS (src/diagnostico_service.py)
# ==============================================================================


def test_handlers_logs_api_y_worker_capturan_info_y_ignoran_errores_formato(monkeypatch: pytest.MonkeyPatch) -> None:
    assert DEFAULT_DIAGNOSTIC_LOG_LINES == 500
    assert MAX_DIAGNOSTIC_LOG_LINES == 2000
    assert MAX_UI_EVENTS_STORED == 500
    assert WORKER_LOG_RING_SIZE == 500
    assert PREVIEW_MAX_LINES == 100
    assert DIAGNOSTIC_KEYDB_TTL_SECONDS == 7 * 86_400
    assert WORKER_HEARTBEAT_TTL_SECONDS == 180
    assert APP_VERSION == "1.3.1"
    assert WORKER_HEARTBEAT_MAX_AGE_SECONDS == 90
    assert HTTP_PROBE_TIMEOUT_SECONDS == 2.0

    monkeypatch.setattr(diag_svc, "_API_HANDLER_INSTALLED", False)
    monkeypatch.setattr(diag_svc, "_API_LOG_HANDLER", None)
    monkeypatch.setattr(diag_svc, "_WORKER_HANDLER_INSTALLED", False)
    root_logger = logging.getLogger()
    prev_handlers = list(root_logger.handlers)
    prev_level = root_logger.level
    uv_access = logging.getLogger("uvicorn.access")
    uv_error = logging.getLogger("uvicorn.error")
    prev_uv_access = (list(uv_access.handlers), uv_access.propagate, uv_access.level)
    prev_uv_error = (list(uv_error.handlers), uv_error.propagate, uv_error.level)
    try:
        root_logger.setLevel(logging.WARNING)
        uv_access.propagate = False
        uv_access.setLevel(logging.INFO)
        uv_error.propagate = False
        uv_error.setLevel(logging.INFO)
        base_count = len(root_logger.handlers)
        instalar_handler_logs_api()
        assert diag_svc._API_HANDLER_INSTALLED is True
        assert root_logger.level == logging.INFO
        assert len(root_logger.handlers) == base_count + 1
        instalar_handler_logs_api()  # Idempotente: no agrega segundo handler en raíz ni uvicorn
        assert len(root_logger.handlers) == base_count + 1
        assert diag_svc._API_LOG_HANDLER in uv_access.handlers
        assert diag_svc._API_LOG_HANDLER in uv_error.handlers
        assert uv_access.handlers.count(diag_svc._API_LOG_HANDLER) == 1

        # Verifica captura real vía pipeline logging.getLogger().info() y uvicorn.access (propagate=False)
        logging.getLogger("src.test_real_info").info("Evento INFO real en API Bearer tok_real_api")
        uv_access.info("127.0.0.1 - GET /health 200")
        capturadas_real = obtener_lineas_log_api(20)
        assert any("Evento INFO real en API Bearer [REDACTED]" in line for line in capturadas_real)
        assert any("GET /health 200" in line for line in capturadas_real)

        root_logger.setLevel(logging.WARNING)
        instalar_handler_logs_worker()
        assert diag_svc._WORKER_HANDLER_INSTALLED is True
        assert root_logger.level == logging.INFO
        assert len(root_logger.handlers) == base_count + 2
        instalar_handler_logs_worker()  # Idempotente
        assert len(root_logger.handlers) == base_count + 2

        logging.getLogger("src.test_real_worker").info("Evento INFO real en Worker password=fake-w-real")
        assert any("Evento INFO real en Worker password=[REDACTED]" in line for line in diag_svc._WORKER_PENDING_LOGS)
        diag_svc._WORKER_PENDING_LOGS.clear()

        # Preserva DEBUG si ya estaba configurado un nivel más detallado
        root_logger.setLevel(logging.DEBUG)
        diag_svc._asegurar_nivel_info(root_logger)
        assert root_logger.level == logging.DEBUG

        lineas_init = obtener_lineas_log_api(10)
        assert any(
            "[INFO] condominio.diagnostico: Colector circular INFO+ de API inicializado." in line
            for line in lineas_init
        )

        handler_api = _ApiDiagnosticLogHandler()
        assert handler_api.level == logging.INFO
        assert handler_api.formatter is not None
        assert handler_api.formatter._fmt == "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
        rec_info = logging.LogRecord("test.api", logging.INFO, __file__, 1, "Token Bearer secreto_log_999", (), None)
        handler_api.emit(rec_info)
        ultima_api = obtener_lineas_log_api(50)[-1]
        assert "[INFO] test.api: Token Bearer [REDACTED]" in ultima_api
        assert "secreto_log_999" not in ultima_api

        # Error de formato en record no debe lanzar excepción ni encolar None
        prev_api_len = len(diag_svc._API_LOG_RING_BUFFER)
        bad_record = logging.LogRecord("test.bad", logging.INFO, __file__, 1, "Hola %d", ("no-entero",), None)
        handler_api.emit(bad_record)
        assert len(diag_svc._API_LOG_RING_BUFFER) == prev_api_len

        handler_worker = _WorkerDiagnosticLogHandler()
        assert handler_worker.level == logging.INFO
        assert handler_worker.formatter is not None
        assert handler_worker.formatter._fmt == "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
        handler_worker.emit(bad_record)
        assert len(diag_svc._WORKER_PENDING_LOGS) == 0
        handler_worker.emit(
            logging.LogRecord("test.worker", logging.INFO, __file__, 1, "Worker ok password=fake-w-pwd", (), None)
        )
        assert len(diag_svc._WORKER_PENDING_LOGS) == 1
        assert "[INFO] test.worker: Worker ok password=[REDACTED]" in diag_svc._WORKER_PENDING_LOGS[0]
        assert "fake-w-pwd" not in diag_svc._WORKER_PENDING_LOGS[0]

        # Normalización de nivel a mayúsculas, marca ISO UTC y límites 1..2000
        registrar_linea_log_api("warning", "test.lvl", "alerta controlada")
        linea_warn = obtener_lineas_log_api(1)[0]
        assert "+00:00 [WARNING] test.lvl: alerta controlada" in linea_warn
        assert len(obtener_lineas_log_api(0)) == 1

        # Verificación de tope de 500 líneas por defecto y recorte exacto
        for idx in range(520):
            registrar_linea_log_api("INFO", "test.ring", f"evento-ring-{idx}")
        assert len(obtener_lineas_log_api(DEFAULT_DIAGNOSTIC_LOG_LINES)) == 500
        assert "evento-ring-519" in obtener_lineas_log_api(DEFAULT_DIAGNOSTIC_LOG_LINES)[-1]
        assert "evento-ring-20" in obtener_lineas_log_api(DEFAULT_DIAGNOSTIC_LOG_LINES)[0]
        assert len(obtener_lineas_log_api(MAX_DIAGNOSTIC_LOG_LINES + 500)) <= MAX_DIAGNOSTIC_LOG_LINES
    finally:
        root_logger.handlers[:] = prev_handlers
        root_logger.setLevel(prev_level)
        uv_access.handlers[:] = prev_uv_access[0]
        uv_access.propagate = prev_uv_access[1]
        uv_access.setLevel(prev_uv_access[2])
        uv_error.handlers[:] = prev_uv_error[0]
        uv_error.propagate = prev_uv_error[1]
        uv_error.setLevel(prev_uv_error[2])


@pytest.mark.asyncio
async def test_volcar_telemetria_worker_keydb_y_fallback() -> None:
    fake_redis = _FakeKeyDb()
    for i in range(505):
        diag_svc._WORKER_PENDING_LOGS.append(f"2026-11-28 [INFO] worker: linea-{i}")

    enviadas = await volcar_telemetria_worker_keydb(fake_redis, 1, True)
    assert enviadas == WORKER_LOG_RING_SIZE
    clave_logs = "condo:diagnostics:worker_logs:1"
    clave_hb = clave_worker_heartbeat(1)
    assert clave_hb == "condo:diagnostics:worker_heartbeat:1"
    assert len(fake_redis.lists[clave_logs]) == WORKER_LOG_RING_SIZE
    assert fake_redis.ltrim_calls[-1] == (clave_logs, 0, WORKER_LOG_RING_SIZE - 1)
    assert fake_redis.ttls[clave_logs] == DIAGNOSTIC_KEYDB_TTL_SECONDS
    assert "linea-504" in fake_redis.lists[clave_logs][0]
    assert "linea-5" in fake_redis.lists[clave_logs][-1]
    assert clave_hb in fake_redis.kv
    assert fake_redis.ttls[clave_hb] == WORKER_HEARTBEAT_TTL_SECONDS
    hb_parsed = json.loads(fake_redis.kv[clave_hb])
    assert hb_parsed["tareas_saludables"] is True
    assert isinstance(hb_parsed["epoch"], int)
    assert "+00:00" in hb_parsed["actualizado_en"]

    # Lectura cronológica desde KeyDB y límite exacto
    leidas_2 = await diag_svc._leer_logs_worker(fake_redis, 1, 2)
    assert leidas_2 == ["2026-11-28 [INFO] worker: linea-503", "2026-11-28 [INFO] worker: linea-504"]
    assert fake_redis.lrange_calls[-1] == (clave_logs, 0, 1)
    assert len(await diag_svc._leer_logs_worker(fake_redis, 1, 0)) == 1
    assert fake_redis.lrange_calls[-1] == (clave_logs, 0, 0)
    assert len(await diag_svc._leer_logs_worker(fake_redis, 1, 9999)) == WORKER_LOG_RING_SIZE
    assert fake_redis.lrange_calls[-1] == (clave_logs, 0, WORKER_LOG_RING_SIZE - 1)

    # Sin líneas pendientes sigue renovando heartbeat
    assert await volcar_telemetria_worker_keydb(fake_redis, 1, False) == 0
    assert json.loads(fake_redis.kv[clave_hb])["tareas_saludables"] is False

    # Sin cliente Redis guarda en memoria local sin fallar y _leer_logs_worker lee fallback local
    diag_svc._WORKER_PENDING_LOGS.append("2026-11-28 [INFO] worker: local-only")
    assert await volcar_telemetria_worker_keydb(None, 2, True) == 1
    assert await diag_svc._leer_logs_worker(None, 2, 10) == ["2026-11-28 [INFO] worker: local-only"]

    # Error de KeyDB es fail-silent, re-encola líneas no entregadas y mantiene fallback local
    broken_redis = _FakeKeyDb(fail_ops=True)
    diag_svc._WORKER_PENDING_LOGS.append("2026-11-28 [WARNING] worker: redis-fail")
    assert await volcar_telemetria_worker_keydb(broken_redis, 3, True) == 0
    assert list(diag_svc._WORKER_PENDING_LOGS) == ["2026-11-28 [WARNING] worker: redis-fail"]
    assert await diag_svc._leer_logs_worker(broken_redis, 3, 10) == ["2026-11-28 [WARNING] worker: redis-fail"]


@pytest.mark.asyncio
async def test_volcar_telemetria_worker_reencola_y_reintenta_ante_fallos_transitorios_keydb() -> None:
    # 1) Fallo transitorio RedisError en heartbeat re-encola líneas al frente preservando nuevas llegadas en orden
    class _SetFailAndAppendRedis(_FakeKeyDb):
        async def set(self, key: str, value: str, ex: int | None = None, nx: bool = False) -> bool:
            del key, value, ex, nx
            diag_svc._WORKER_PENDING_LOGS.append("2026-11-28 [INFO] worker: L3-durante-fallo")
            raise RedisError("transient set timeout")

    diag_svc._WORKER_PENDING_LOGS.extend(
        [
            "2026-11-28 [INFO] worker: L1-previa",
            "2026-11-28 [INFO] worker: L2-previa",
        ]
    )
    assert await volcar_telemetria_worker_keydb(_SetFailAndAppendRedis(), 1, True) == 0
    assert list(diag_svc._WORKER_PENDING_LOGS) == [
        "2026-11-28 [INFO] worker: L1-previa",
        "2026-11-28 [INFO] worker: L2-previa",
        "2026-11-28 [INFO] worker: L3-durante-fallo",
    ]

    # Siguiente tick sano entrega las líneas re-encoladas más las nuevas en orden cronológico exacto
    diag_svc._WORKER_PENDING_LOGS.append("2026-11-28 [INFO] worker: L4-nuevo-tick")
    healthy_redis = _FakeKeyDb()
    assert await volcar_telemetria_worker_keydb(healthy_redis, 1, True) == 4
    assert len(diag_svc._WORKER_PENDING_LOGS) == 0
    assert await diag_svc._leer_logs_worker(healthy_redis, 1, 10) == [
        "2026-11-28 [INFO] worker: L1-previa",
        "2026-11-28 [INFO] worker: L2-previa",
        "2026-11-28 [INFO] worker: L3-durante-fallo",
        "2026-11-28 [INFO] worker: L4-nuevo-tick",
    ]

    # 2) Fallo parcial OSError en lpush re-encola únicamente las líneas no enviadas sin duplicar las ya entregadas
    class _PartialOsErrorRedis(_FakeKeyDb):
        def __init__(self) -> None:
            super().__init__()
            self._pushes = 0

        async def lpush(self, key: str, value: str) -> int:
            if self._pushes >= 1:
                raise OSError("connection reset by peer")
            self._pushes += 1
            return await super().lpush(key, value)

    partial_redis = _PartialOsErrorRedis()
    diag_svc._WORKER_PENDING_LOGS.extend(
        [
            "2026-11-28 [INFO] worker: P1-ok",
            "2026-11-28 [WARNING] worker: P2-retry",
            "2026-11-28 [ERROR] worker: P3-retry",
        ]
    )
    assert await volcar_telemetria_worker_keydb(partial_redis, 2, True) == 1
    assert list(diag_svc._WORKER_PENDING_LOGS) == [
        "2026-11-28 [WARNING] worker: P2-retry",
        "2026-11-28 [ERROR] worker: P3-retry",
    ]
    # Reintento en siguiente tick sano sobre el mismo KeyDB conserva orden cronológico P1 -> P2 -> P3 sin duplicados
    partial_redis._pushes = -10
    assert await volcar_telemetria_worker_keydb(partial_redis, 2, True) == 2
    assert len(diag_svc._WORKER_PENDING_LOGS) == 0
    assert await diag_svc._leer_logs_worker(partial_redis, 2, 10) == [
        "2026-11-28 [INFO] worker: P1-ok",
        "2026-11-28 [WARNING] worker: P2-retry",
        "2026-11-28 [ERROR] worker: P3-retry",
    ]

    # 3) Tope exacto WORKER_LOG_RING_SIZE: si no_entregadas + nuevas superan 500, conserva las 500 más recientes
    # y evita duplicados en _LOCAL_WORKER_LOGS_FALLBACK al reintentar o tras múltiples ticks caídos
    class _OverflowFailRedis(_FakeKeyDb):
        async def set(self, key: str, value: str, ex: int | None = None, nx: bool = False) -> bool:
            del key, value, ex, nx
            for idx in range(400, 600):
                diag_svc._WORKER_PENDING_LOGS.append(f"linea-{idx}")
            raise RedisError("overflow transient error")

    diag_svc._WORKER_PENDING_LOGS.extend(f"linea-{idx}" for idx in range(400))
    assert await volcar_telemetria_worker_keydb(_OverflowFailRedis(), 3, True) == 0
    assert len(diag_svc._WORKER_PENDING_LOGS) == WORKER_LOG_RING_SIZE
    assert diag_svc._WORKER_PENDING_LOGS[0] == "linea-100"
    assert diag_svc._WORKER_PENDING_LOGS[-1] == "linea-599"

    # Al recuperar KeyDB entrega 500 líneas y el fallback local conserva linea-100..599 sin duplicar
    overflow_ok_redis = _FakeKeyDb()
    assert await volcar_telemetria_worker_keydb(overflow_ok_redis, 3, True) == WORKER_LOG_RING_SIZE
    local_fb_3 = list(diag_svc._LOCAL_WORKER_LOGS_FALLBACK[3])
    assert len(local_fb_3) == WORKER_LOG_RING_SIZE
    assert local_fb_3[0] == "linea-100"
    assert local_fb_3[-1] == "linea-599"
    assert len(set(local_fb_3)) == WORKER_LOG_RING_SIZE

    # 3b) Caída multi-tick consecutiva (3 ticks fallidos + línea nueva) NO duplica fallback local
    failing_redis = _FakeKeyDb(fail_ops=True)
    diag_svc._WORKER_PENDING_LOGS.extend(["2026-11-28 [INFO] worker: MT-1", "2026-11-28 [INFO] worker: MT-2"])
    assert await volcar_telemetria_worker_keydb(failing_redis, 9, True) == 0
    assert await volcar_telemetria_worker_keydb(failing_redis, 9, True) == 0
    diag_svc._WORKER_PENDING_LOGS.append("2026-11-28 [INFO] worker: MT-3")
    assert await volcar_telemetria_worker_keydb(failing_redis, 9, True) == 0
    assert list(diag_svc._LOCAL_WORKER_LOGS_FALLBACK[9]) == [
        "2026-11-28 [INFO] worker: MT-1",
        "2026-11-28 [INFO] worker: MT-2",
        "2026-11-28 [INFO] worker: MT-3",
    ]
    # Recuperación entrega las 3 líneas una sola vez a KeyDB y mantiene el fallback local sin duplicados
    mt_ok_redis = _FakeKeyDb()
    assert await volcar_telemetria_worker_keydb(mt_ok_redis, 9, True) == 3
    assert await diag_svc._leer_logs_worker(mt_ok_redis, 9, 10) == [
        "2026-11-28 [INFO] worker: MT-1",
        "2026-11-28 [INFO] worker: MT-2",
        "2026-11-28 [INFO] worker: MT-3",
    ]
    assert list(diag_svc._LOCAL_WORKER_LOGS_FALLBACK[9]) == [
        "2026-11-28 [INFO] worker: MT-1",
        "2026-11-28 [INFO] worker: MT-2",
        "2026-11-28 [INFO] worker: MT-3",
    ]

    # 3c) Si la cola se limpia externamente, el guard de prefijo respalda igual la nueva línea
    diag_svc._WORKER_PENDING_LOGS.append("2026-11-28 [INFO] worker: PRE-CLEAR")
    assert await volcar_telemetria_worker_keydb(failing_redis, 10, True) == 0
    diag_svc._WORKER_PENDING_LOGS.clear()
    diag_svc._WORKER_PENDING_LOGS.append("2026-11-28 [INFO] worker: POST-CLEAR")
    assert await volcar_telemetria_worker_keydb(None, 10, True) == 1
    assert list(diag_svc._LOCAL_WORKER_LOGS_FALLBACK[10]) == [
        "2026-11-28 [INFO] worker: PRE-CLEAR",
        "2026-11-28 [INFO] worker: POST-CLEAR",
    ]

    # 3d) _publicar_telemetria_worker_tick preserva _WORKER_PENDING_LOGS si redis_getter() lanza RedisError/OSError
    from src import worker as worker_mod

    diag_svc._WORKER_PENDING_LOGS.append("2026-11-28 [INFO] worker: keep-on-getter-error")

    def _raise_redis_err() -> Any:
        raise RedisError("redis getter unavailable")

    def _raise_os_err() -> Any:
        raise OSError("dns unreachable")

    await worker_mod._publicar_telemetria_worker_tick(_raise_redis_err, True)
    await worker_mod._publicar_telemetria_worker_tick(_raise_os_err, True)
    assert list(diag_svc._WORKER_PENDING_LOGS) == ["2026-11-28 [INFO] worker: keep-on-getter-error"]

    tick_ok_redis = _FakeKeyDb()
    await worker_mod._publicar_telemetria_worker_tick(lambda: tick_ok_redis, True)
    assert len(diag_svc._WORKER_PENDING_LOGS) == 0
    assert await diag_svc._leer_logs_worker(tick_ok_redis, 1, 10) == ["2026-11-28 [INFO] worker: keep-on-getter-error"]

    def _raise_runtime_err() -> Any:
        raise RuntimeError("client factory misconfigured")

    diag_svc._WORKER_PENDING_LOGS.append("2026-11-28 [INFO] worker: runtime-fallback-local")
    await worker_mod._publicar_telemetria_worker_tick(_raise_runtime_err, True)
    assert len(diag_svc._WORKER_PENDING_LOGS) == 0

    # 4) Buffer vacío con fallo RedisError no falla y errores no-transitorios (RuntimeError) siguen fail-silent
    diag_svc._WORKER_PENDING_LOGS.clear()
    assert await volcar_telemetria_worker_keydb(_FakeKeyDb(fail_ops=True), 4, True) == 0
    assert len(diag_svc._WORKER_PENDING_LOGS) == 0

    class _RuntimeBrokenRedis:
        async def set(self, *_args: Any, **_kwargs: Any) -> bool:
            raise RuntimeError("loop closed")

    diag_svc._WORKER_PENDING_LOGS.append("2026-11-28 [INFO] worker: runtime-err")
    assert await volcar_telemetria_worker_keydb(_RuntimeBrokenRedis(), 5, True) == 0
    assert len(diag_svc._WORKER_PENDING_LOGS) == 0


@pytest.mark.asyncio
async def test_sondas_componentes_estados_reales_y_degradados(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 0) API sonda: default APP_ENV="development" y valor personalizado con espacios
    monkeypatch.delenv("APP_ENV", raising=False)
    api_def = sondear_api(1.0, 0)
    assert " · development · uptime 1.0s" in api_def.detalle
    monkeypatch.setenv("APP_ENV", "  staging  ")
    api_comp = sondear_api(12.5, 42)
    assert api_comp.componente == "api"
    assert api_comp.nombre == "API FastAPI"
    assert api_comp.estado == "healthy"
    assert api_comp.detectado is True
    assert api_comp.latencia_ms == 0.0
    assert api_comp.lineas_disponibles == 42
    assert "v1.3.1 · Python " in api_comp.detalle
    assert " · staging · uptime 12.5s" in api_comp.detalle

    # Redacción Hito 30: totp_secret, totp_code, otpauth://, recovery_code y listas de códigos
    limpio_2fa, cnt_2fa = redactar_texto_diagnostico(
        "totp_secret=FAKEBASE32MOCK77 totp_code=123456 recovery_code=ABCD-1234 "
        "uri=otpauth://totp/Condominio:u@t.com?secret=FAKEBASE32MOCK77&issuer=Condominio"
    )
    assert "FAKEBASE32MOCK77" not in limpio_2fa
    assert "123456" not in limpio_2fa
    assert "ABCD-1234" not in limpio_2fa
    assert "otpauth://[REDACTED]" in limpio_2fa
    assert cnt_2fa >= 4
    est_2fa, est_cnt = redactar_estructura_diagnostico(
        {
            "totp_secret": "SECRETOBASE32",
            "codigos_recuperacion": ["AAAA-1111", "BBBB-2222"],
            "otpauth_uri": "otpauth://totp/App:a@b.com?secret=XYZ",
        }
    )
    assert est_2fa["totp_secret"] == "[REDACTED]"
    assert est_2fa["codigos_recuperacion"] == ["[REDACTED]", "[REDACTED]"]
    assert est_2fa["otpauth_uri"] == "[REDACTED]"
    assert est_cnt == 4

    # Reloj determinista de perf_counter para validar cálculo exacto round((t1 - t0) * 1000.0, 2) == 123.46
    ticks = iter([10.0, 10.123456] * 20)
    monkeypatch.setattr(diag_sondas.time, "perf_counter", lambda: next(ticks))

    # 1) PostgreSQL / SQLite éxito (dialecto real + fallback "sql") y fallo real con truncamiento y redacción
    class _OkSession:
        def __init__(self, *, bind_none: bool = False) -> None:
            self.queries: list[str] = []
            self._bind_none = bind_none

        async def execute(self, stmt: Any) -> Any:
            self.queries.append(str(stmt))
            return None

        def get_bind(self) -> Any:
            if self._bind_none:
                return None

            class _Dialect:
                name = "postgresql"

            class _Bind:
                dialect = _Dialect()

            return _Bind()

    ok_sess = _OkSession()
    pg_ok = await _sondear_postgres(ok_sess)  # type: ignore[arg-type]
    assert ok_sess.queries == ["SELECT 1"]
    assert pg_ok.componente == "postgres"
    assert pg_ok.nombre == "Base de Datos (PostgreSQL 17)"
    assert pg_ok.estado == "healthy"
    assert pg_ok.detectado is True
    assert pg_ok.latencia_ms == 123.46
    assert pg_ok.detalle == "Motor activo (postgresql) respondió SELECT 1 correctamente."

    pg_fallback = await _sondear_postgres(_OkSession(bind_none=True))  # type: ignore[arg-type]
    assert pg_fallback.detalle == "Motor activo (sql) respondió SELECT 1 correctamente."

    class _BrokenSession:
        async def execute(self, *_args: Any, **_kwargs: Any) -> Any:
            raise SQLAlchemyError("connection refused password=fake-db-pwd " + ("x" * 250))

    pg_fail = await _sondear_postgres(_BrokenSession())  # type: ignore[arg-type]
    assert pg_fail.componente == "postgres"
    assert pg_fail.nombre == "Base de Datos (PostgreSQL 17)"
    assert pg_fail.estado == "unhealthy"
    assert pg_fail.detectado is False
    assert pg_fail.latencia_ms == 123.46
    assert "fake-db-pwd" not in pg_fail.detalle
    assert pg_fail.detalle.startswith("Fallo de conexión SQL: ")
    assert len(pg_fail.detalle) == len("Fallo de conexión SQL: ") + 180

    # 2) KeyDB None, healthy y unhealthy
    k_none = await _sondear_keydb(None)
    assert k_none.componente == "keydb"
    assert k_none.nombre == "KeyDB (Caché, Pub/Sub y Colas)"
    assert k_none.estado == "not_detected"
    assert k_none.detectado is False
    assert k_none.detalle == "Cliente KeyDB no inicializado en este entorno."

    k_ok = await _sondear_keydb(_FakeKeyDb())
    assert k_ok.componente == "keydb"
    assert k_ok.nombre == "KeyDB (Caché, Pub/Sub y Colas)"
    assert k_ok.estado == "healthy"
    assert k_ok.detectado is True
    assert k_ok.latencia_ms == 123.46
    assert k_ok.detalle == "PING respondido correctamente por KeyDB."

    class _SecretFailKeyDb(_FakeKeyDb):
        async def ping(self) -> bool:
            raise RedisError("auth failed password=fake-kdb-err " + ("z" * 250))

    k_fail = await _sondear_keydb(_SecretFailKeyDb())
    assert k_fail.componente == "keydb"
    assert k_fail.nombre == "KeyDB (Caché, Pub/Sub y Colas)"
    assert k_fail.estado == "unhealthy"
    assert k_fail.detectado is False
    assert k_fail.latencia_ms == 123.46
    assert "fake-kdb-err" not in k_fail.detalle
    assert k_fail.detalle.startswith("Error PING KeyDB: ")
    assert len(k_fail.detalle) == len("Error PING KeyDB: ") + 180

    # 3) Worker: not_detected, healthy desde KeyDB (frontera exacta 90s vs 91s), tareas_ok=False,
    # degraded por DLQ notif y DLQ media, suma de ambas colas y fallback archivo local
    redis_ok = _FakeKeyDb()
    w_none = await _sondear_worker(redis_ok, 1, 0)
    assert w_none.componente == "worker"
    assert w_none.nombre == "Worker Asíncrono (SMTP/AVIF/LPH)"
    assert w_none.estado == "not_detected"
    assert w_none.detectado is False
    assert w_none.lineas_disponibles == 0
    assert "colas=0, dlq=0" in w_none.detalle

    ahora_epoch = int(time.time())
    redis_ok.kv["condo:diagnostics:worker_heartbeat:1"] = json.dumps(
        {"epoch": ahora_epoch - WORKER_HEARTBEAT_MAX_AGE_SECONDS, "tareas_saludables": True}
    )
    redis_ok.lists[_NOTIFICATIONS_QUEUE] = ["n1", "n2"]
    redis_ok.lists[_MEDIA_QUEUE] = ["m1"]
    redis_ok.lists[_NOTIFICATIONS_DLQ] = []
    redis_ok.lists[_MEDIA_DLQ] = []
    w_edge_ok = await _sondear_worker(redis_ok, 1, 12)
    assert w_edge_ok.componente == "worker"
    assert w_edge_ok.nombre == "Worker Asíncrono (SMTP/AVIF/LPH)"
    assert w_edge_ok.estado == "healthy"
    assert w_edge_ok.detectado is True
    assert w_edge_ok.lineas_disponibles == 12
    assert "tareas_ok=True · colas=3 · dlq=0." in w_edge_ok.detalle

    # Frontera 91s -> degraded
    redis_ok.kv["condo:diagnostics:worker_heartbeat:1"] = json.dumps(
        {"epoch": ahora_epoch - (WORKER_HEARTBEAT_MAX_AGE_SECONDS + 1), "tareas_saludables": True}
    )
    assert (await _sondear_worker(redis_ok, 1, 12)).estado == "degraded"

    # tareas_saludables=False -> degraded
    redis_ok.kv["condo:diagnostics:worker_heartbeat:1"] = json.dumps({"epoch": ahora_epoch, "tareas_saludables": False})
    w_unhealthy_tasks = await _sondear_worker(redis_ok, 1, 12)
    assert w_unhealthy_tasks.estado == "degraded"
    assert "tareas_ok=False" in w_unhealthy_tasks.detalle

    # DLQ de notificaciones y DLQ de medios -> degraded y suma exacta
    redis_ok.kv["condo:diagnostics:worker_heartbeat:1"] = json.dumps({"epoch": ahora_epoch, "tareas_saludables": True})
    redis_ok.lists[_NOTIFICATIONS_DLQ] = ["failed-n"]
    redis_ok.lists[_MEDIA_DLQ] = ["failed-m1", "failed-m2"]
    w_dlq = await _sondear_worker(redis_ok, 1, 12)
    assert w_dlq.estado == "degraded"
    assert "dlq=3." in w_dlq.detalle
    redis_ok.lists[_NOTIFICATIONS_DLQ].clear()
    redis_ok.lists[_MEDIA_DLQ].clear()

    # Fallback archivo local con ruta explícita y con ruta vacía (tempdir)
    hb_file = tmp_path / "worker_hb"
    hb_file.write_text("2026-11-28T00:00:00Z", encoding="utf-8")
    monkeypatch.setenv("WORKER_HEARTBEAT_PATH", str(hb_file))
    latido_local = _leer_latido_archivo_local()
    assert latido_local is not None
    assert latido_local[0] >= 0 and latido_local[1] is True
    w_file = await _sondear_worker(_FakeKeyDb(fail_ops=True), 9, 3)
    assert w_file.estado == "healthy"
    assert w_file.detectado is True
    assert w_file.lineas_disponibles == 3
    assert "colas=0 · dlq=0." in w_file.detalle
    w_none_redis = await _sondear_worker(None, 9, 4)
    assert w_none_redis.estado == "healthy"
    assert "colas=0 · dlq=0." in w_none_redis.detalle

    # Parseo defensivo de latido (bytes, future epoch clamp a 0, corrupto y tipos inválidos)
    assert _parsear_latido_keydb(None) is None
    assert _parsear_latido_keydb(b"not-json") is None
    assert _parsear_latido_keydb('{"epoch": "bad"}') is None
    assert _parsear_latido_keydb("[1, 2]") is None
    parsed_bytes = _parsear_latido_keydb(json.dumps({"epoch": ahora_epoch + 300}).encode("utf-8"))
    assert parsed_bytes == (0, True)

    assert _decodificar_lista_json_segura([b'{"ok": 1}', b'{"bad": "\xff"}', "not-json", "[1,2]"]) == [
        {"ok": 1},
        {"bad": "\ufffd"},
    ]
    assert _decodificar_lineas_texto([b"linea \xff 2", "linea 1 Bearer secret_tok"]) == [
        "linea 1 Bearer [REDACTED]",
        "linea \ufffd 2",
    ]

    # 4) MinIO y Frontend Nginx: not_configured, URLs exactas, SSL, fronteras HTTP 199/200/299/300 y error red
    m_nc = await _sondear_minio()
    assert m_nc.componente == "minio"
    assert m_nc.nombre == "Almacenamiento MinIO S3"
    assert m_nc.estado == "not_configured"
    assert m_nc.detectado is False
    assert m_nc.detalle == "MINIO_ENDPOINT no configurado en este entorno."

    fe_nc = await _sondear_frontend_nginx(4)
    assert fe_nc.componente == "frontend_nginx"
    assert fe_nc.nombre == "Frontend SPA / Nginx"
    assert fe_nc.estado == "not_configured"
    assert fe_nc.detectado is False
    assert fe_nc.lineas_disponibles == 4
    assert "4 evento(s) UI capturados." in fe_nc.detalle

    monkeypatch.setenv("MINIO_ENDPOINT", "minio.local:9000")
    monkeypatch.setenv("MINIO_USE_SSL", "true")
    monkeypatch.setenv("FRONTEND_HEALTH_URL", "http://frontend.local:8080/nginx-health")
    recorded_calls: list[tuple[str, float | None]] = []

    def _mock_client(status_code: int | None, exc: Exception | None = None) -> Any:
        class _DummyClient:
            def __init__(self, **kwargs: Any) -> None:
                self._timeout = kwargs.get("timeout")

            async def __aenter__(self) -> _DummyClient:
                return self

            async def __aexit__(self, *_args: Any) -> None:
                return None

            async def get(self, url: str) -> httpx.Response:
                recorded_calls.append((url, self._timeout))
                if exc is not None:
                    raise exc
                assert status_code is not None
                return httpx.Response(status_code=status_code)

        return _DummyClient

    monkeypatch.setattr(httpx, "AsyncClient", _mock_client(200))
    m_ok = await _sondear_minio()
    assert m_ok.componente == "minio"
    assert m_ok.nombre == "Almacenamiento MinIO S3"
    assert m_ok.estado == "healthy"
    assert m_ok.detectado is True
    assert m_ok.latencia_ms == 123.46
    assert m_ok.detalle == "Sonda HTTP 200 OK."
    assert recorded_calls[-1] == ("https://minio.local:9000/minio/health/live", HTTP_PROBE_TIMEOUT_SECONDS)

    fe_ok = await _sondear_frontend_nginx(7)
    assert fe_ok.componente == "frontend_nginx"
    assert fe_ok.nombre == "Frontend SPA / Nginx"
    assert fe_ok.estado == "healthy"
    assert fe_ok.detectado is True
    assert fe_ok.latencia_ms == 123.46
    assert fe_ok.lineas_disponibles == 7
    assert fe_ok.detalle == "Sonda HTTP 200 OK."
    assert recorded_calls[-1] == ("http://frontend.local:8080/nginx-health", HTTP_PROBE_TIMEOUT_SECONDS)

    # Fronteras HTTP exactas: 199 (unhealthy), 299 (healthy), 300 (unhealthy)
    monkeypatch.setattr(httpx, "AsyncClient", _mock_client(199))
    r_199 = await sondear_http_interno("minio", "MinIO", "http://x", lineas_disponibles=1)
    assert (
        r_199.estado == "unhealthy"
        and r_199.detectado is True
        and r_199.latencia_ms == 123.46
        and r_199.detalle == "Sonda HTTP retornó código 199."
    )
    monkeypatch.setattr(httpx, "AsyncClient", _mock_client(299))
    r_299 = await sondear_http_interno("minio", "MinIO", "http://x", lineas_disponibles=2)
    assert r_299.estado == "healthy" and r_299.lineas_disponibles == 2 and r_299.detalle == "Sonda HTTP 299 OK."
    monkeypatch.setattr(httpx, "AsyncClient", _mock_client(300))
    r_300 = await sondear_http_interno("minio", "MinIO", "http://x", lineas_disponibles=3)
    assert r_300.estado == "unhealthy" and r_300.lineas_disponibles == 3 and "300" in r_300.detalle

    monkeypatch.setattr(httpx, "AsyncClient", _mock_client(503))
    m_503 = await _sondear_minio()
    assert m_503.estado == "unhealthy" and m_503.detectado is True and "503" in m_503.detalle

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        _mock_client(None, httpx.ConnectError("refused password=fake-http-pwd " + ("a" * 200))),
    )
    m_err = await _sondear_minio()
    assert m_err.estado == "unhealthy"
    assert m_err.detectado is False
    assert m_err.latencia_ms == 123.46
    assert "fake-http-pwd" not in m_err.detalle
    assert m_err.detalle.startswith("Sonda HTTP inaccesible: ")
    assert len(m_err.detalle) == len("Sonda HTTP inaccesible: ") + 160

    # 5) Evaluación de estado global: postgres/keydb críticos vs no críticos (minio/worker)
    comp_pg_ok = ComponenteSaludResponse(
        componente="postgres", nombre="PG", estado="healthy", detectado=True, detalle="ok"
    )
    comp_pg_down = ComponenteSaludResponse(
        componente="postgres", nombre="PG", estado="unhealthy", detectado=False, detalle="down"
    )
    comp_kdb_down = ComponenteSaludResponse(
        componente="keydb", nombre="K", estado="unhealthy", detectado=False, detalle="err"
    )
    comp_minio_down = ComponenteSaludResponse(
        componente="minio", nombre="M", estado="unhealthy", detectado=False, detalle="err"
    )
    comp_deg = ComponenteSaludResponse(
        componente="worker", nombre="W", estado="degraded", detectado=True, detalle="lag"
    )
    comp_nc = ComponenteSaludResponse(
        componente="minio", nombre="M", estado="not_configured", detectado=False, detalle="nc"
    )
    assert _evaluar_estado_global([comp_pg_ok, comp_nc]) == "HEALTHY"
    assert _evaluar_estado_global([comp_pg_ok, comp_deg]) == "DEGRADED"
    assert _evaluar_estado_global([comp_pg_ok, comp_minio_down]) == "DEGRADED"
    assert _evaluar_estado_global([comp_pg_down]) == "CRITICAL"
    assert _evaluar_estado_global([comp_pg_ok, comp_kdb_down]) == "CRITICAL"
    assert diag_sondas._COMPONENTES_CRITICOS == frozenset({"postgres", "keydb"})


def test_combinar_eventos_frontend_deduplica_y_respeta_limite() -> None:
    ev1 = UiEventoDiagnosticoRequest(timestamp="2026-11-28T10:00:00Z", categoria="HTTP_ERROR", mensaje="500", ruta="/x")
    ev2 = UiEventoDiagnosticoRequest(timestamp="2026-11-28T10:01:00Z", categoria="INFO", mensaje="Nav", ruta="/y")
    keydb_evs = [
        {"timestamp": "2026-11-28T10:00:00Z", "categoria": "HTTP_ERROR", "mensaje": "500", "ruta": "/x"},
        {"timestamp": "2026-11-28T10:02:00Z", "categoria": "VUE_EXCEPTION", "mensaje": "Crash", "ruta": "/z"},
        {
            "timestamp": "2026-11-28T10:03:00Z",
            "categoria": "INFO",
            "mensaje": "Custom",
            "ruta": "/w",
            "origen": "worker-custom",
        },
    ]
    merged = _combinar_eventos_frontend([ev1, ev2], keydb_evs, 2)
    assert len(merged) == 2
    assert merged[0]["origen"] == "navegador"
    assert merged[1]["ruta"] == "/y"
    merged_all = _combinar_eventos_frontend([ev1, ev2], keydb_evs, 500)
    assert len(merged_all) == 4
    assert merged_all[2]["origen"] == "keydb"
    assert merged_all[3]["origen"] == "worker-custom"

    # Valida placeholders y todos los campos exactos de _armar_archivos_paquete cuando logs están vacíos
    fake_admin = Usuario(
        condominio_id=3,
        nombre="Admin",
        cedula="V-1",
        correo="admin@condo.test",
        telefono="000",
        password_hash="h",
        es_activo=True,
        rol="ADMINISTRADOR",
    )
    comp_ok = ComponenteSaludResponse(componente="api", nombre="API", estado="healthy", detectado=True, detalle="ok")
    archivos_vacios = _armar_archivos_paquete(
        condominio_id=3,
        usuario=fake_admin,
        solicitud=DiagnosticoPaqueteRequest(formato="zip", limite_lineas=250, notas_operador="  nota limpia  "),
        componentes=[comp_ok],
        logs_api=[],
        logs_worker=[],
        eventos_frontend=[],
    )
    assert "Ring buffer inicializado sin eventos adicionales." in archivos_vacios["backend/api_logs.log"]
    assert "Sin líneas recientes reportadas en KeyDB." in archivos_vacios["worker/worker_logs.log"]
    meta_vacio = json.loads(archivos_vacios["metadata.json"])
    assert meta_vacio["producto"] == "Condominio App"
    assert meta_vacio["version"] == APP_VERSION
    assert meta_vacio["condominio_id"] == 3
    assert meta_vacio["solicitado_por_rol"] == "ADMINISTRADOR"
    assert meta_vacio["solicitado_por_correo"] == "admin@condo.test"
    assert meta_vacio["limite_lineas_por_componente"] == 250
    assert meta_vacio["notas_operador"] == "nota limpia"
    assert meta_vacio["estado_general"] == "HEALTHY"
    assert meta_vacio["conteos"] == {"api_logs": 0, "worker_logs": 0, "frontend_eventos": 0}
    comps_dump = json.loads(archivos_vacios["components/components_status.json"])
    assert len(comps_dump) == 1 and comps_dump[0]["componente"] == "api"


# ==============================================================================
# 3. API ENDPOINTS, RBAC ESTRICTO (SOLO ADMINISTRADOR) Y DEFENSA SERVICIO
# ==============================================================================


@pytest.mark.asyncio
async def test_diagnostico_endpoints_exclusivos_administrador_y_paquetes_zip_targz() -> None:
    assert ROLES_DIAGNOSTICO == ("ADMINISTRADOR",)
    assert "ADMINISTRADOR" in ROLES_ACTIVOS_VALIDOS

    async with _entorno_diagnostico() as (factory, _ctx, usuarios, client, fake_redis):
        admin = usuarios["admin"]
        presidente = usuarios["presidente"]
        tesorero = usuarios["tesorero"]
        propietario = usuarios["propietario"]
        inquilino = usuarios["inquilino"]
        fantasma = usuarios["fantasma"]

        # Sembrar logs worker y latido en KeyDB
        diag_svc._WORKER_PENDING_LOGS.append("2026-11-28T12:00:00Z [INFO] worker: tick ok")
        await volcar_telemetria_worker_keydb(fake_redis, 1, True)
        registrar_linea_log_api("INFO", "condominio.api", "Arranque normal Bearer secreto_en_api_log")

        # Cualquier usuario activo (ej. PROPIETARIO) puede reportar error de UI silenciosamente
        resp_ui = await client.post(
            "/api/sistema/diagnostico/ui-eventos",
            headers=_headers_jwt(propietario),
            json={
                "timestamp": "2026-11-28T12:01:00Z",
                "categoria": "HTTP_ERROR",
                "mensaje": "Fallo 500 gestión con Bearer secreto_ui_987",
                "ruta": "/dashboard",
                "status_code": 500,
                "url": "/api/finanzas/resumen?token=fake_tok_ui",
                "latencia_ms": 42.5,
            },
        )
        assert resp_ui.status_code == 200
        assert resp_ui.json() == {"registrado": True, "total_en_buffer": 1}

        # Verificación de almacenamiento KeyDB, ltrim(0, 499), ensure_ascii=False, TTL y campos sanitizados exactos
        ui_key = "condo:diagnostics:ui_events:1"
        assert fake_redis.ltrim_calls[-1] == (ui_key, 0, MAX_UI_EVENTS_STORED - 1)
        assert fake_redis.ttls[ui_key] == DIAGNOSTIC_KEYDB_TTL_SECONDS
        assert "gestión" in fake_redis.lists[ui_key][0]
        stored_ui = json.loads(fake_redis.lists[ui_key][0])
        assert stored_ui == {
            "timestamp": "2026-11-28T12:01:00Z",
            "categoria": "HTTP_ERROR",
            "mensaje": "Fallo 500 gestión con Bearer [REDACTED]",
            "ruta": "/dashboard",
            "status_code": 500,
            "url": "/api/finanzas/resumen?token=[REDACTED]",
            "latencia_ms": 42.5,
            "reportado_por": propietario.correo,
            "rol_origen": "PROPIETARIO",
        }
        # Clamping de _leer_eventos_ui_almacenados (0->1, 9999->500)
        assert len(await diag_svc._leer_eventos_ui_almacenados(fake_redis, 1, 0)) == 1
        assert fake_redis.lrange_calls[-1] == (ui_key, 0, 0)
        assert len(await diag_svc._leer_eventos_ui_almacenados(fake_redis, 1, 9999)) == 1
        assert fake_redis.lrange_calls[-1] == (ui_key, 0, MAX_UI_EVENTS_STORED - 1)
        # Evento UI con url que contiene password se sanitiza también en url
        r_ui_url = await client.post(
            "/api/sistema/diagnostico/ui-eventos",
            headers=_headers_jwt(propietario),
            json={
                "timestamp": "2026-11-28T12:01:30Z",
                "categoria": "INFO",
                "mensaje": "check url",
                "ruta": "/dashboard",
                "url": "https://user:fake-url-pass@host.test/x",
            },
        )
        assert r_ui_url.status_code == 200
        assert r_ui_url.json() == {"registrado": True, "total_en_buffer": 2}
        assert json.loads(fake_redis.lists[ui_key][0])["url"] == "https://user:[REDACTED]@host.test/x"

        # Usuario Fantasma bloqueado en /ui-eventos (403) y anónimo (401)
        assert (
            await client.post(
                "/api/sistema/diagnostico/ui-eventos",
                headers=_headers_jwt(fantasma),
                json={"timestamp": "2026-11-28T12:01:00Z", "mensaje": "x"},
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/sistema/diagnostico/ui-eventos",
                json={"timestamp": "2026-11-28T12:01:00Z", "mensaje": "x"},
            )
        ).status_code == 401

        # PRESIDENTE y otros roles NO pueden ver /resumen ni descargar /paquete (403 estricto)
        for no_admin in (presidente, tesorero, propietario, inquilino, fantasma):
            r_res = await client.get("/api/sistema/diagnostico/resumen", headers=_headers_jwt(no_admin))
            assert r_res.status_code == 403
            r_pkg = await client.post(
                "/api/sistema/diagnostico/paquete",
                headers=_headers_jwt(no_admin, idempotency=True),
                json={"formato": "zip", "limite_lineas": 500},
            )
            assert r_pkg.status_code == 403

        # Defensa en profundidad a nivel servicio (anti-bypass Depends) y clamping de límites (50..2000 + preview 100)
        for i in range(115):
            registrar_linea_log_api("INFO", "condominio.preview", f"prev-{i}")
        async with factory() as session:
            with pytest.raises(HTTPException) as exc_res:
                await obtener_resumen_diagnostico(session, fake_redis, presidente)
            assert exc_res.value.status_code == 403
            with pytest.raises(HTTPException) as exc_pkg:
                await construir_paquete_soporte(session, fake_redis, presidente, DiagnosticoPaqueteRequest())
            assert exc_pkg.value.status_code == 403

            res_min = await obtener_resumen_diagnostico(session, fake_redis, admin, limite_lineas=10)
            assert res_min.limite_lineas == 50
            assert len(res_min.logs_api_recientes) == 50
            res_max = await obtener_resumen_diagnostico(session, fake_redis, admin, limite_lineas=9999)
            assert res_max.limite_lineas == 2000
            assert len(res_max.logs_api_recientes) == PREVIEW_MAX_LINES
            assert "prev-114" in res_max.logs_api_recientes[-1]
            assert res_max.conteo_lineas_api >= 116
            assert res_max.conteo_lineas_worker == 1
            assert res_max.condominio_id == 1

        # ADMINISTRADOR consulta /resumen
        r_ok = await client.get("/api/sistema/diagnostico/resumen?lineas=500", headers=_headers_jwt(admin))
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["version"] == APP_VERSION
        assert body["limite_lineas"] == 500
        assert body["condominio_id"] == 1
        assert len(body["componentes"]) == 6
        assert {c["componente"] for c in body["componentes"]} == {
            "api",
            "worker",
            "postgres",
            "keydb",
            "minio",
            "frontend_nginx",
        }
        assert body["conteo_eventos_frontend"] == 2
        assert "secreto_ui_987" not in json.dumps(body["eventos_frontend_recientes"])
        assert "secreto_en_api_log" not in json.dumps(body["logs_api_recientes"])

        # ADMINISTRADOR descarga paquete .zip con notas con Cookie:, buffer duplicado con secreto y JSON válido
        idem_headers = _headers_jwt(admin, idempotency=True)
        payload_zip = {
            "formato": "zip",
            "limite_lineas": 500,
            "notas_operador": "Incidencia reportada con password=fake-nota-pass y Cookie: sid=fake-cookie-99",
            "eventos_frontend": [
                {
                    "timestamp": "2026-11-28T12:01:00Z",
                    "categoria": "HTTP_ERROR",
                    "mensaje": "Fallo 500 gestión con Bearer secreto_ui_987",
                    "ruta": "/dashboard",
                    "status_code": 500,
                },
                {
                    "timestamp": "2026-11-28T12:02:00Z",
                    "categoria": "VUE_EXCEPTION",
                    "mensaje": "TypeError en tabla Bearer fake_front_tok Cookie: session=tok123",
                    "ruta": "/admin/estructura",
                },
            ],
        }
        r_zip = await client.post("/api/sistema/diagnostico/paquete", headers=idem_headers, json=payload_zip)
        assert r_zip.status_code == 200
        data_zip = r_zip.json()
        assert data_zip["formato"] == "zip"
        assert data_zip["content_type"] == "application/zip"
        assert data_zip["filename"].endswith(".zip")
        raw_zip = base64.b64decode(data_zip["paquete_base64"])
        assert data_zip["tamano_bytes"] == len(raw_zip)
        assert data_zip["secretos_redactados"] == 5
        assert sorted(data_zip["archivos_incluidos"]) == [
            "backend/api_logs.log",
            "components/components_status.json",
            "frontend/ui_logs.json",
            "metadata.json",
            "worker/worker_logs.log",
        ]
        with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
            meta = json.loads(zf.read("metadata.json").decode("utf-8"))
            assert meta["solicitado_por_rol"] == "ADMINISTRADOR"
            assert meta["solicitado_por_correo"] == admin.correo
            assert meta["limite_lineas_por_componente"] == 500
            assert meta["secretos_redactados"] == data_zip["secretos_redactados"]
            assert "fake-nota-pass" not in meta["notas_operador"]
            assert "fake-cookie-99" not in meta["notas_operador"]
            assert "[REDACTED]" in meta["notas_operador"]
            ui_json = zf.read("frontend/ui_logs.json").decode("utf-8")
            ui_parsed = json.loads(ui_json)
            assert len(ui_parsed) == 3  # Deduplicó evento 12:01:00Z pese a tener secreto en navegador vs KeyDB
            assert "fake_front_tok" not in ui_json
            assert "tok123" not in ui_json
            assert "secreto_ui_987" not in ui_json
            assert "worker: tick ok" in zf.read("worker/worker_logs.log").decode("utf-8")

        # Replay idempotente retorna misma respuesta
        r_replay = await client.post("/api/sistema/diagnostico/paquete", headers=idem_headers, json=payload_zip)
        assert r_replay.status_code == 200
        assert r_replay.headers.get("x-idempotency-replayed") == "true"

        # ADMINISTRADOR descarga paquete .tar.gz
        r_tgz = await client.post(
            "/api/sistema/diagnostico/paquete",
            headers=_headers_jwt(admin, idempotency=True),
            json={"formato": "tar.gz", "limite_lineas": 100},
        )
        assert r_tgz.status_code == 200
        data_tgz = r_tgz.json()
        assert data_tgz["formato"] == "tar.gz"
        assert data_tgz["content_type"] == "application/gzip"
        assert data_tgz["filename"].endswith(".tar.gz")
        raw_tgz = base64.b64decode(data_tgz["paquete_base64"])
        assert data_tgz["tamano_bytes"] == len(raw_tgz)
        with tarfile.open(fileobj=io.BytesIO(raw_tgz), mode="r:gz") as tf:
            assert "components/components_status.json" in tf.getnames()


@pytest.mark.asyncio
async def test_ui_eventos_fallback_local_cuando_keydb_falla() -> None:
    async with _entorno_diagnostico(fake_redis=_FakeKeyDb(fail_ops=True)) as (factory, _ctx, usuarios, client, _):
        admin = usuarios["admin"]
        propietario = usuarios["propietario"]
        resp = await client.post(
            "/api/sistema/diagnostico/ui-eventos",
            headers=_headers_jwt(propietario),
            json={"timestamp": "2026-11-28T12:10:00Z", "categoria": "INFO", "mensaje": "Fallback OK"},
        )
        assert resp.status_code == 200
        assert resp.json() == {"registrado": True, "total_en_buffer": 1}

        async with factory() as session:
            resumen = await obtener_resumen_diagnostico(session, None, admin)
            assert resumen.conteo_eventos_frontend == 1
            assert resumen.eventos_frontend_recientes[0]["mensaje"] == "Fallback OK"

        # También verifica registrar_evento_ui directo con redis=None
        resp_directo = await registrar_evento_ui(
            None,
            propietario,
            UiEventoDiagnosticoRequest(timestamp="2026-11-28T12:11:00Z", mensaje="Directo local"),
        )
        assert resp_directo.total_en_buffer == 2


# ==============================================================================
# 4. GOBERNANZA RBAC DEL ROL TÉCNICO ADMINISTRADOR (DÍA 0 / LPH / PROTECCIÓN)
# ==============================================================================


@pytest.mark.asyncio
async def test_administrador_setup_inicial_no_vota_y_protegido_de_gestion_vecinal() -> None:
    async with _entorno_diagnostico() as (factory, ctx, usuarios, client, _):
        admin = usuarios["admin"]
        presidente = usuarios["presidente"]
        fantasma = usuarios["fantasma"]

        # 1) ADMINISTRADOR puede generar estructura inicial y ver unidades completas
        r_est = await client.post(
            "/api/estructura/generar",
            headers=_headers_jwt(admin, idempotency=True),
            json={"nombre": "Torre Dia 0", "tipo": "TORRE", "identificadores": ["D0-1", "D0-2"]},
        )
        assert r_est.status_code == 201
        r_uni = await client.get("/api/estructura/unidades", headers=_headers_jwt(admin))
        assert r_uni.status_code == 200
        assert "alicuota" in r_uni.json()[0]

        # 2) ADMINISTRADOR no aparece en /api/usuarios/activos ni puede ser modificado por PRESIDENTE
        r_act = await client.get("/api/usuarios/activos", headers=_headers_jwt(presidente))
        assert r_act.status_code == 200
        assert all(u["rol"] != "ADMINISTRADOR" for u in r_act.json())

        # 3) Nadie puede asignar rol ADMINISTRADOR desde API vecinal (422 schema rejection)
        r_bad_rol = await client.put(
            f"/api/usuarios/{fantasma.id}/asignar",
            headers=_headers_jwt(presidente, idempotency=True),
            json={
                "unidad_id": ctx.unidad_a_id,
                "tipo_ocupante": "PROPIETARIO",
                "rol": "ADMINISTRADOR",
            },
        )
        assert r_bad_rol.status_code == 422

        # 4) PRESIDENTE no puede reasignar, dar cargo junta ni resetear contraseña al ADMINISTRADOR (403)
        r_mod_admin = await client.put(
            f"/api/usuarios/{admin.id}/asignar",
            headers=_headers_jwt(presidente, idempotency=True),
            json={
                "unidad_id": ctx.unidad_a_id,
                "tipo_ocupante": "PROPIETARIO",
                "rol": "PROPIETARIO",
            },
        )
        assert r_mod_admin.status_code == 403

        r_cargo_admin = await client.put(
            "/api/junta/cargos",
            headers=_headers_jwt(presidente, idempotency=True),
            json={"usuario_id": admin.id, "cargo": "VOCERO"},
        )
        assert r_cargo_admin.status_code == 403

        r_reset_admin = await client.post(
            f"/api/usuarios/{admin.id}/reset-password-temporal",
            headers=_headers_jwt(presidente, idempotency=True),
            json={"password_temporal": "TempResetNoPermitido1!"},
        )
        assert r_reset_admin.status_code == 403

        # 5) ADMINISTRADOR sí puede activar fantasma con rol PRESIDENTE, asignar cargos de Junta y crear
        #    plantillas iniciales de tareas de conserjería y áreas sociales Día 0
        r_asig_pres = await client.put(
            f"/api/usuarios/{fantasma.id}/asignar",
            headers=_headers_jwt(admin, idempotency=True),
            json={
                "unidad_id": ctx.unidad_b_id,
                "tipo_ocupante": "PROPIETARIO",
                "rol": "PRESIDENTE",
            },
        )
        assert r_asig_pres.status_code == 200
        assert r_asig_pres.json()["rol"] == "PRESIDENTE"

        r_plantilla_admin = await client.post(
            "/api/tareas/plantillas",
            headers=_headers_jwt(admin, idempotency=True),
            json={"titulo": "Revisión inicial de bombas", "area": "Cuarto de Bombas", "frecuencia": "DIARIA"},
        )
        assert r_plantilla_admin.status_code == 201
        assert r_plantilla_admin.json()["titulo"] == "Revisión inicial de bombas"

        r_area_admin = await client.post(
            "/api/reservas/areas",
            headers=_headers_jwt(admin, idempotency=True),
            json={
                "nombre": "Salón de Fiestas Día 0",
                "aforo_maximo": 60,
                "costo_uso_usd": "30.00",
                "deposito_garantia_usd": "100.00",
                "requiere_solvencia_estricta": True,
            },
        )
        assert r_area_admin.status_code == 201
        assert r_area_admin.json()["nombre"] == "Salón de Fiestas Día 0"

        # 5b) Exclusiones operativas y contables/LPH intactas para ADMINISTRADOR (403)
        r_tarea_diaria_admin = await client.post(
            "/api/tareas/diarias",
            headers=_headers_jwt(admin, idempotency=True),
            json={"titulo": "Tarea puntual bloqueada", "area": "Lobby"},
        )
        assert r_tarea_diaria_admin.status_code == 403
        r_aprobar_pago_admin = await client.put(
            "/api/pagos/1/aprobar",
            headers=_headers_jwt(admin, idempotency=True),
            json={},
        )
        assert r_aprobar_pago_admin.status_code == 403
        r_cierre_admin = await client.post(
            "/api/finanzas/cierre-mensual",
            headers=_headers_jwt(admin, idempotency=True),
            json={"periodo": "2026-11"},
        )
        assert r_cierre_admin.status_code == 403

        # 6) ADMINISTRADOR nunca puede votar en Cartas Consulta LPH (403 explícito)
        async with factory() as session:
            ahora = datetime.now(UTC)
            consulta = ConsultaComunitaria(
                condominio_id=1,
                titulo="Consulta LPH Prueba Admin",
                descripcion_legal="Aprobación de pintura",
                tipo_consulta="CARTA_CONSULTA",
                quorum_minimo_alicuota=Decimal("66.0000"),
                regla_quorum="CALIFICADA_66",
                fecha_apertura=ahora - timedelta(hours=1),
                fecha_cierre=ahora + timedelta(days=5),
                estado="ABIERTA",
                creada_por_id=presidente.id,
            )
            session.add(consulta)
            await session.flush()
            opcion = OpcionConsulta(
                condominio_id=1,
                consulta_id=consulta.id,
                etiqueta="Sí, apruebo",
                es_opcion_aprobatoria=True,
            )
            session.add(opcion)
            await session.commit()
            await session.refresh(consulta)
            await session.refresh(opcion)

        r_voto_admin = await client.post(
            f"/api/consultas/{consulta.id}/votar",
            headers=_headers_jwt(admin, idempotency=True),
            json={"unidad_id": ctx.unidad_a_id, "opcion_id": opcion.id},
        )
        assert r_voto_admin.status_code == 403
        assert "ADMINISTRADOR" in r_voto_admin.json()["detail"]

        # Verificar que override de get_current_user no rompe RBAC de diagnóstico
        app.dependency_overrides[get_current_user] = lambda: admin
        r_override = await client.get("/api/sistema/diagnostico/resumen")
        assert r_override.status_code == 200
