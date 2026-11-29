# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Pruebas unitarias e integración para KeyDB Pub/Sub y WebSocket /ws/notificaciones (Hito 26)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import FrozenInstanceError
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import RedisError
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.websockets import WebSocketDisconnect

from src.database import get_db
from src.main import app
from src.models import Base, ContratoOcupacion, Estructura, Unidad, Usuario
from src.realtime_pubsub import (
    MAX_LOCAL_QUEUE_SIZE,
    REALTIME_EVENT_TYPES,
    RealtimeEvent,
    WsSessionContext,
    _local_subscribers,
    build_realtime_event_from_dict,
    build_ws_channel,
    parse_realtime_payload,
    publish_realtime_event,
    register_local_subscriber,
    reset_local_pubsub_state,
    resolve_condominio_id,
    serialize_realtime_event,
    should_deliver_event,
    to_client_event_json,
    unregister_local_subscriber,
)
from src.redis_client import (
    bump_user_session_epoch,
    clear_session_idle,
    get_redis_client,
    initialize_session_idle,
    reset_local_security_state,
    revoke_session_id,
    revoke_user_session,
)
from src.security import create_access_token, get_password_hash
from src.worker import WorkerSettings, procesar_mensaje_notificacion


class _FakePubSub:
    """PubSub asíncrono determinista en memoria que registra suscripciones y cierre aclose()."""

    def __init__(self, bus: _FakeRedisBus, fail_subscribe: bool = False) -> None:
        self._bus = bus
        self._fail_subscribe = fail_subscribe
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.subscribed: list[str] = []
        self.unsubscribed: list[str] = []
        self.closed = False

    async def subscribe(self, channel: str) -> None:
        if self._fail_subscribe:
            raise RedisError("KeyDB Pub/Sub caído")
        self.subscribed.append(channel)
        self._loop = asyncio.get_running_loop()
        self._bus.listeners.setdefault(channel, set()).add((self._loop, self._queue))

    async def unsubscribe(self, channel: str) -> None:
        self.unsubscribed.append(channel)
        bucket = self._bus.listeners.get(channel)
        if bucket and hasattr(self, "_loop"):
            bucket.discard((self._loop, self._queue))

    async def get_message(self, ignore_subscribe_messages: bool = True, timeout: float = 0.1) -> dict[str, Any] | None:
        del ignore_subscribe_messages
        try:
            return await asyncio.wait_for(self._queue.get(), timeout=timeout)
        except TimeoutError:
            return None

    async def aclose(self) -> None:
        self.closed = True


class _FakeRedisBus:
    """Fake Redis/KeyDB con soporte de Pub/Sub, get/set y fallos controlados."""

    def __init__(self, fail_subscribe: bool = False, fail_publish: bool = False, fail_get: bool = False) -> None:
        self.listeners: dict[str, set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]]] = {}
        self.pubsubs: list[_FakePubSub] = []
        self.published: list[tuple[str, str]] = []
        self.store: dict[str, str] = {}
        self.set_calls: list[tuple[str, str, int | None]] = []
        self.fail_subscribe = fail_subscribe
        self.fail_publish = fail_publish
        self.fail_get = fail_get

    def pubsub(self) -> _FakePubSub:
        ps = _FakePubSub(self, fail_subscribe=self.fail_subscribe)
        self.pubsubs.append(ps)
        return ps

    async def publish(self, channel: str, message: str) -> int:
        if self.fail_publish:
            raise RedisError("Fallo temporal publish KeyDB")
        self.published.append((channel, message))
        targets = tuple(self.listeners.get(channel, ()))
        item = {"type": "message", "channel": channel, "data": message}
        for loop, q in targets:
            loop.call_soon_threadsafe(q.put_nowait, item)
        return len(targets)

    async def get(self, key: str) -> str | None:
        if self.fail_get:
            raise RedisError("KeyDB get error")
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.set_calls.append((key, value, ex))
        self.store[key] = value
        return True

    async def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            if key in self.store:
                del self.store[key]
                removed += 1
        return removed

    async def eval(self, script: str, numkeys: int, *args: Any) -> int:
        del script, numkeys
        key = str(args[0])
        nxt = int(self.store.get(key, "0")) + 1
        self.store[key] = str(nxt)
        return nxt


async def _crear_bd_ws(tmp_path: Path) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession], dict[str, int]]:
    db_file = tmp_path / "ws_hito26.db"
    # NullPool evita reutilizar conexiones aiosqlite entre el loop de pytest-asyncio y el portal TestClient
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", poolclass=NullPool)

    def _enable_fk(dbapi_conn: Any, _rec: Any) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    event.listen(engine.sync_engine, "connect", _enable_fk)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    pw = get_password_hash("ClaveSeguraWs123!")
    async with factory() as session:
        est = Estructura(nombre="Torre WS", tipo="TORRE")
        session.add(est)
        await session.flush()
        u1 = Unidad(identificador="W-101", estructura_id=est.id, alicuota=Decimal("50.0000"))
        u2 = Unidad(identificador="W-102", estructura_id=est.id, alicuota=Decimal("50.0000"))
        session.add_all([u1, u2])
        await session.flush()
        prop_a = Usuario(
            nombre="Propietario A",
            cedula="V-26000001",
            correo="propa.ws@condominio.test",
            telefono="+584142600001",
            password_hash=pw,
            es_activo=True,
            rol="PROPIETARIO",
            unidad_activa_id=u1.id,
        )
        prop_b = Usuario(
            nombre="Propietario B",
            cedula="V-26000002",
            correo="propb.ws@condominio.test",
            telefono="+584142600002",
            password_hash=pw,
            es_activo=True,
            rol="PROPIETARIO",
            unidad_activa_id=u2.id,
        )
        ghost = Usuario(
            nombre="Fantasma WS",
            cedula="V-26000003",
            correo="ghost.ws@condominio.test",
            telefono="+584142600003",
            password_hash=pw,
            es_activo=False,
            rol="FANTASMA",
        )
        session.add_all([prop_a, prop_b, ghost])
        await session.flush()
        session.add_all(
            [
                ContratoOcupacion(usuario_id=prop_a.id, unidad_id=u1.id, tipo_ocupante="PROPIETARIO", es_activo=True),
                ContratoOcupacion(usuario_id=prop_b.id, unidad_id=u2.id, tipo_ocupante="PROPIETARIO", es_activo=True),
            ]
        )
        await session.commit()
        ids = {"u1": u1.id, "u2": u2.id, "prop_a": prop_a.id, "prop_b": prop_b.id, "ghost": ghost.id}
    return engine, factory, ids


def test_realtime_pubsub_serialization_filtering_and_helpers() -> None:
    assert MAX_LOCAL_QUEUE_SIZE == 128
    assert REALTIME_EVENT_TYPES == frozenset(
        {
            "COMUNICADO",
            "PAGO",
            "PAQUETE",
            "PASE_QR",
            "CONSULTA",
            "INCIDENCIA",
            "SISTEMA",
            "CONFIGURACION_ACTUALIZADA",
        }
    )
    assert build_ws_channel(1) == "ws:1:events"
    assert build_ws_channel(7) == "ws:7:events"

    for evt_type in ("COMUNICADO", "PAGO", "PAQUETE", "PASE_QR", "CONSULTA", "INCIDENCIA", "SISTEMA"):
        raw_t = serialize_realtime_event(RealtimeEvent(tipo=evt_type, condominio_id=1, titulo="T", detalle="D"))
        parsed_t = parse_realtime_payload(raw_t)
        assert parsed_t is not None and parsed_t["tipo"] == evt_type

    default_evt = RealtimeEvent(tipo="PAGO", condominio_id=1, titulo="T", detalle="D")
    assert default_evt.unidad_id is None
    assert default_evt.roles_destino is None
    assert default_evt.timestamp == ""
    with pytest.raises(FrozenInstanceError):
        default_evt.titulo = "mut"  # type: ignore[misc]
    default_ctx = WsSessionContext(user_id=1, condominio_id=1, rol="PROPIETARIO", unidad_ids=frozenset())
    assert default_ctx.sid == ""
    assert default_ctx.session_epoch == 0
    assert default_ctx.idle_tracked is False
    with pytest.raises(FrozenInstanceError):
        default_ctx.rol = "PRESIDENTE"  # type: ignore[misc]

    class _Obj:
        def __init__(self, cid: Any) -> None:
            self.condominio_id = cid

    assert resolve_condominio_id(_Obj(3)) == 3
    assert resolve_condominio_id(_Obj(None), _Obj(9)) == 9
    assert resolve_condominio_id(_Obj(True), _Obj(0)) == 1
    assert resolve_condominio_id(_Obj(False), _Obj(5)) == 5
    assert resolve_condominio_id(_Obj(-2), _Obj("x")) == 1

    evt = RealtimeEvent(
        tipo=" comunicado ",
        condominio_id=1,
        titulo="  Corte de agua — acción ",
        detalle="  Mantenimiento de bombas ",
        unidad_id=None,
        roles_destino=("PROPIETARIO", " ", "PRESIDENTE"),
        timestamp="2026-11-27T12:00:00Z",
    )
    raw = serialize_realtime_event(evt)
    assert "acción" in raw
    parsed = parse_realtime_payload(raw)
    assert parsed is not None
    assert parsed["tipo"] == "COMUNICADO"
    assert parsed["titulo"] == "Corte de agua — acción"
    assert parsed["detalle"] == "Mantenimiento de bombas"
    assert parsed["roles_destino"] == ["PROPIETARIO", "PRESIDENTE"]

    parsed_bytes = parse_realtime_payload(raw.encode("utf-8"))
    assert parsed_bytes is not None and parsed_bytes["condominio_id"] == 1
    parsed_invalid_utf8 = parse_realtime_payload(b'{"tipo":"PAGO","condominio_id":1,"titulo":"A\xffB","detalle":"D"}')
    assert parsed_invalid_utf8 is not None and parsed_invalid_utf8["tipo"] == "PAGO"

    client_json = json.loads(to_client_event_json(parsed))
    assert "roles_destino" not in client_json
    assert client_json["tipo"] == "COMUNICADO"
    assert client_json["condominio_id"] == 1
    assert client_json["unidad_id"] is None
    assert client_json["titulo"] == "Corte de agua — acción"
    assert client_json["detalle"] == "Mantenimiento de bombas"
    assert client_json["timestamp"] == "2026-11-27T12:00:00Z"

    auto_ts = json.loads(
        serialize_realtime_event(RealtimeEvent(tipo="PAGO", condominio_id=1, titulo="Ok", detalle="D"))
    )
    assert isinstance(auto_ts["timestamp"], str) and len(auto_ts["timestamp"]) > 10
    assert "roles_destino" not in auto_ts

    with pytest.raises(ValueError, match="no soportado"):
        serialize_realtime_event(RealtimeEvent(tipo="INVALIDO", condominio_id=1, titulo="X", detalle="Y"))

    assert parse_realtime_payload("{bad-json") is None
    assert parse_realtime_payload('["lista"]') is None
    assert parse_realtime_payload('{"tipo": "OTRO", "condominio_id": 1}') is None
    assert parse_realtime_payload('{"tipo": "PAGO", "condominio_id": "1"}') is None

    ctx = WsSessionContext(user_id=10, condominio_id=1, rol="PROPIETARIO", unidad_ids=frozenset({5}))
    assert should_deliver_event(parsed, ctx) is True
    assert should_deliver_event({**parsed, "condominio_id": 2}, ctx) is False
    assert should_deliver_event({**parsed, "roles_destino": ["TESORERO"]}, ctx) is False
    assert should_deliver_event({**parsed, "roles_destino": []}, ctx) is True
    assert should_deliver_event({**parsed, "unidad_id": 5}, ctx) is True
    assert should_deliver_event({**parsed, "unidad_id": 6}, ctx) is False
    assert should_deliver_event({**parsed, "unidad_id": True}, ctx) is False
    assert should_deliver_event({**parsed, "unidad_id": "5"}, ctx) is False


def test_build_realtime_event_from_dict_and_local_queues(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_local_pubsub_state()
    assert build_realtime_event_from_dict("no-dict") is None
    assert build_realtime_event_from_dict({"tipo": "DESCONOCIDO", "condominio_id": 1}) is None
    assert build_realtime_event_from_dict({"tipo": "SISTEMA", "condominio_id": 0}) is None
    assert build_realtime_event_from_dict({"tipo": "SISTEMA", "condominio_id": True}) is None

    built = build_realtime_event_from_dict(
        {
            "tipo": "sistema",
            "condominio_id": 2,
            "unidad_id": 9,
            "titulo": "",
            "detalle": "Correo enviado",
            "roles_destino": ["TESORERO", ""],
            "timestamp": "2026-11-27T15:00:00Z",
        }
    )
    assert built is not None
    assert built.tipo == "SISTEMA"
    assert built.condominio_id == 2
    assert built.unidad_id == 9
    assert built.titulo == "Notificación del sistema"
    assert built.roles_destino == ("TESORERO",)

    built_no_roles = build_realtime_event_from_dict({"tipo": "PAGO", "condominio_id": 1, "roles_destino": "bad"})
    assert built_no_roles is not None and built_no_roles.roles_destino is None

    q = register_local_subscriber(1)
    for idx in range(MAX_LOCAL_QUEUE_SIZE + 5):
        asyncio.run(
            publish_realtime_event(
                None,
                RealtimeEvent(tipo="SISTEMA", condominio_id=1, titulo=f"M{idx}", detalle="D"),
            )
        )
    assert q.qsize() == MAX_LOCAL_QUEUE_SIZE

    monkeypatch.setenv("APP_ENV", "production")
    q_prod = register_local_subscriber(99)
    assert (
        asyncio.run(
            publish_realtime_event(None, RealtimeEvent(tipo="SISTEMA", condominio_id=99, titulo="P", detalle="D"))
        )
        is False
    )
    assert q_prod.empty()
    monkeypatch.delenv("APP_ENV", raising=False)

    unregister_local_subscriber(1, q)
    assert 1 not in _local_subscribers
    unregister_local_subscriber(1, q)
    unregister_local_subscriber(99, q_prod)
    assert 99 not in _local_subscribers


@pytest.mark.asyncio
async def test_publish_realtime_event_redis_success_and_fallback() -> None:
    reset_local_pubsub_state()
    bus = _FakeRedisBus()
    evt = RealtimeEvent(tipo="COMUNICADO", condominio_id=1, titulo="Aviso", detalle="Detalle")
    ok = await publish_realtime_event(bus, evt)
    assert ok is True
    assert len(bus.published) == 1
    assert bus.published[0][0] == "ws:1:events"

    failing_bus = _FakeRedisBus(fail_publish=True)
    q = register_local_subscriber(1)
    ok_fail = await publish_realtime_event(failing_bus, evt)
    assert ok_fail is False
    assert not q.empty()
    unregister_local_subscriber(1, q)


@pytest.mark.asyncio
async def test_worker_procesar_notificacion_emite_ws_event() -> None:
    bus = _FakeRedisBus()
    payload = json.dumps(
        {
            "tipo": "EMAIL_NOTIFICATION",
            "destinatarios": ["residente@condominio.test"],
            "asunto": "Recibo PDF",
            "cuerpo": "Adjunto recibo oficial.",
            "ws_event": {
                "tipo": "SISTEMA",
                "condominio_id": 1,
                "unidad_id": 3,
                "titulo": "Recibo enviado por correo",
                "detalle": "Despacho SMTP completado",
            },
        }
    )
    ok = await procesar_mensaje_notificacion(payload, bus, WorkerSettings(smtp_enabled=False))
    assert ok is True
    assert len(bus.published) == 1
    evt_sent = json.loads(bus.published[0][1])
    assert evt_sent["tipo"] == "SISTEMA"
    assert evt_sent["unidad_id"] == 3


@pytest.mark.asyncio
async def test_websocket_notificaciones_handshake_heartbeat_pubsub_and_isolation(tmp_path: Path) -> None:
    reset_local_security_state()
    reset_local_pubsub_state()
    engine, factory, ids = await _crear_bd_ws(tmp_path)
    bus = _FakeRedisBus()

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as s:
            yield s

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis_client] = lambda: bus
    try:
        token_a = create_access_token({"sub": "propa.ws@condominio.test", "sid": "sid-a", "condominio_id": 1})
        token_b = create_access_token({"sub": "propb.ws@condominio.test", "sid": "sid-b", "condominio_id": 1})
        client = TestClient(app)

        # Cookie + Origin permitido + heartbeat ping/pong + JSON ping/pong + trama malformada ignorada
        with client.websocket_connect(
            "/ws/notificaciones",
            headers={"Cookie": f'access_token="Bearer {token_a}"', "Origin": "http://localhost:8080"},
        ) as ws:
            ws.send_text("ping")
            assert ws.receive_text() == "pong"
            ws.send_text('{"type": "ping"}')
            assert json.loads(ws.receive_text()) == {"type": "pong"}
            ws.send_text("trama-basura-no-json")
            ws.send_text("ping")
            assert ws.receive_text() == "pong"

            # Evento global COMUNICADO y evento de unidad A llegan; evento de unidad B NO llega
            await publish_realtime_event(
                bus,
                RealtimeEvent(tipo="PAQUETE", condominio_id=1, unidad_id=ids["u2"], titulo="Otro", detalle="u2"),
            )
            await publish_realtime_event(
                bus,
                RealtimeEvent(tipo="PAQUETE", condominio_id=1, unidad_id=ids["u1"], titulo="Caja u1", detalle="Zoom"),
            )
            received = json.loads(ws.receive_text())
            assert received["tipo"] == "PAQUETE"
            assert received["unidad_id"] == ids["u1"]
            assert received["titulo"] == "Caja u1"

        assert len(bus.pubsubs) == 1
        assert bus.pubsubs[0].subscribed == ["ws:1:events"]
        assert bus.pubsubs[0].unsubscribed == ["ws:1:events"]
        assert bus.pubsubs[0].closed is True

        # Authorization Bearer + Origin Vite localhost:5173
        with client.websocket_connect(
            "/ws/notificaciones",
            headers={"Authorization": f"Bearer {token_b}", "Origin": "http://localhost:5173"},
        ) as ws_b:
            ws_b.send_text("ping")
            assert ws_b.receive_text() == "pong"
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_websocket_notificaciones_security_rejections_and_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_local_security_state()
    reset_local_pubsub_state()
    engine, factory, ids = await _crear_bd_ws(tmp_path)
    bus = _FakeRedisBus()

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as s:
            yield s

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis_client] = lambda: bus
    try:
        client = TestClient(app)
        token_a = create_access_token({"sub": "propa.ws@condominio.test", "sid": "sid-ok", "condominio_id": 1})
        token_ghost = create_access_token({"sub": "ghost.ws@condominio.test", "sid": "sid-g", "condominio_id": 1})
        token_wrong_condo = create_access_token({"sub": "propa.ws@condominio.test", "sid": "sid-c", "condominio_id": 9})

        # 1. Anti-CSWSH Origin malicioso -> 4403
        with pytest.raises(WebSocketDisconnect) as exc_origin:
            with client.websocket_connect(
                "/ws/notificaciones",
                headers={"Cookie": f'access_token="Bearer {token_a}"', "Origin": "https://evil.example.com"},
            ):
                pass
        assert exc_origin.value.code == 4403

        # 2. Sin credenciales, JWT inválido, usuario fantasma, condominio distinto -> 4401
        for hdrs in (
            {"Origin": "http://localhost:8080"},
            {"Cookie": 'access_token="Bearer mock-invalid-jwt"', "Origin": "http://localhost:8080"},
            {"Cookie": f'access_token="Bearer {token_ghost}"', "Origin": "http://localhost:8080"},
            {"Cookie": f'access_token="Bearer {token_wrong_condo}"', "Origin": "http://localhost:8080"},
        ):
            with pytest.raises(WebSocketDisconnect) as exc_unauth:
                with client.websocket_connect("/ws/notificaciones", headers=hdrs):
                    pass
            assert exc_unauth.value.code == 4401

        # 3. Sesión revocada por sid -> 4401
        await revoke_session_id(bus, "sid-ok")
        with pytest.raises(WebSocketDisconnect) as exc_sid:
            with client.websocket_connect(
                "/ws/notificaciones",
                headers={"Cookie": f'access_token="Bearer {token_a}"', "Origin": "http://localhost:8080"},
            ):
                pass
        assert exc_sid.value.code == 4401

        # 4. Epoch de sesión incrementado (reset temporal) -> 4401
        token_ep0 = create_access_token(
            {"sub": "propa.ws@condominio.test", "sid": "sid-ep", "sv": 0, "condominio_id": 1}
        )
        await bump_user_session_epoch(bus, ids["prop_a"])
        with pytest.raises(WebSocketDisconnect) as exc_ep:
            with client.websocket_connect(
                "/ws/notificaciones",
                headers={"Cookie": f'access_token="Bearer {token_ep0}"', "Origin": "http://localhost:8080"},
            ):
                pass
        assert exc_ep.value.code == 4401

        # 5. Usuario revocado globalmente -> 4401
        token_b = create_access_token({"sub": "propb.ws@condominio.test", "sid": "sid-b2", "condominio_id": 1})
        await revoke_user_session(bus, ids["prop_b"])
        with pytest.raises(WebSocketDisconnect) as exc_user:
            with client.websocket_connect(
                "/ws/notificaciones",
                headers={"Cookie": f'access_token="Bearer {token_b}"', "Origin": "http://localhost:8080"},
            ):
                pass
        assert exc_user.value.code == 4401

        # 6. Fallback local cuando pubsub.subscribe falla fuera de producción
        bus_fallback = _FakeRedisBus(fail_subscribe=True, fail_publish=True)
        app.dependency_overrides[get_redis_client] = lambda: bus_fallback
        token_fresh = create_access_token({"sub": "propa.ws@condominio.test", "sid": "sid-fb", "condominio_id": 1})
        with client.websocket_connect(
            "/ws/notificaciones",
            headers={"Cookie": f'access_token="Bearer {token_fresh}"', "Origin": "http://localhost:8080"},
        ) as ws_fb:
            ws_fb.send_text("ping")
            assert ws_fb.receive_text() == "pong"
            await publish_realtime_event(
                bus_fallback,
                RealtimeEvent(tipo="COMUNICADO", condominio_id=1, titulo="Fallback Local", detalle="Ok"),
            )
            msg = json.loads(ws_fb.receive_text())
            assert msg["titulo"] == "Fallback Local"

        # 7. En producción, fallo de KeyDB en subscribe cierra con 1011
        monkeypatch.setenv("APP_ENV", "production")
        with pytest.raises(WebSocketDisconnect) as exc_prod:
            with client.websocket_connect(
                "/ws/notificaciones",
                headers={"Cookie": f'access_token="Bearer {token_fresh}"', "Origin": "http://localhost:8080"},
            ):
                pass
        assert exc_prod.value.code in (1011, 4401)
    finally:
        monkeypatch.delenv("APP_ENV", raising=False)
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_websocket_notificaciones_revocacion_en_vivo_password_pendiente_y_contrato_cerrado(
    tmp_path: Path,
) -> None:
    """Valida corte 4401 de sockets abiertos al revocar sesión, bloqueo debe_cambiar_password y contratos cerrados."""
    from datetime import UTC, datetime

    reset_local_security_state()
    reset_local_pubsub_state()
    engine, factory, ids = await _crear_bd_ws(tmp_path)
    bus = _FakeRedisBus()

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as s:
            yield s

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis_client] = lambda: bus
    try:
        client = TestClient(app)
        token_a = create_access_token({"sub": "propa.ws@condominio.test", "sid": "sid-live-1", "condominio_id": 1})

        # 1. Socket abierto deja de recibir eventos y cierra con 4401 tras revocación de sid (logout)
        with client.websocket_connect(
            "/ws/notificaciones",
            headers={"Cookie": f'access_token="Bearer {token_a}"', "Origin": "http://localhost:8080"},
        ) as ws_live:
            ws_live.send_text("ping")
            assert ws_live.receive_text() == "pong"
            await revoke_session_id(bus, "sid-live-1")
            await publish_realtime_event(
                bus,
                RealtimeEvent(tipo="COMUNICADO", condominio_id=1, titulo="Secreto", detalle="Post logout"),
            )
            with pytest.raises(WebSocketDisconnect) as exc_live:
                ws_live.receive_text()
            assert exc_live.value.code == 4401

        # 2. Socket abierto cierra con 4401 en heartbeat ping tras incremento de session_epoch (reset temporal)
        token_ep = create_access_token(
            {"sub": "propa.ws@condominio.test", "sid": "sid-live-2", "sv": 0, "condominio_id": 1}
        )
        with client.websocket_connect(
            "/ws/notificaciones",
            headers={"Cookie": f'access_token="Bearer {token_ep}"', "Origin": "http://localhost:8080"},
        ) as ws_ep:
            await bump_user_session_epoch(bus, ids["prop_a"])
            ws_ep.send_text("ping")
            with pytest.raises(WebSocketDisconnect) as exc_ep_live:
                ws_ep.receive_text()
            assert exc_ep_live.value.code == 4401

        # 3. Usuario con debe_cambiar_password=True es rechazado al handshake con 4401
        async with factory() as session:
            prop_b = await session.get(Usuario, ids["prop_b"])
            assert prop_b is not None
            prop_b.debe_cambiar_password = True
            await session.commit()

        token_b = create_access_token({"sub": "propb.ws@condominio.test", "sid": "sid-b-pwd", "condominio_id": 1})
        with pytest.raises(WebSocketDisconnect) as exc_pwd:
            with client.websocket_connect(
                "/ws/notificaciones",
                headers={"Cookie": f'access_token="Bearer {token_b}"', "Origin": "http://localhost:8080"},
            ):
                pass
        assert exc_pwd.value.code == 4401

        # 4. Ex-residente con contrato cerrado (fecha_fin) y unidad_activa_id obsoleto NO recibe eventos de esa unidad
        async with factory() as session:
            from sqlalchemy import select as sa_select

            prop_b = await session.get(Usuario, ids["prop_b"])
            assert prop_b is not None
            prop_b.debe_cambiar_password = False
            prop_b.unidad_activa_id = ids["u2"]
            contrato_b = (
                await session.execute(sa_select(ContratoOcupacion).where(ContratoOcupacion.usuario_id == ids["prop_b"]))
            ).scalar_one()
            contrato_b.es_activo = False
            contrato_b.fecha_fin = datetime.now(UTC)
            await session.commit()

        with client.websocket_connect(
            "/ws/notificaciones",
            headers={"Cookie": f'access_token="Bearer {token_b}"', "Origin": "http://localhost:8080"},
        ) as ws_ex:
            await publish_realtime_event(
                bus,
                RealtimeEvent(tipo="PAQUETE", condominio_id=1, unidad_id=ids["u2"], titulo="Privado u2", detalle="No"),
            )
            await publish_realtime_event(
                bus,
                RealtimeEvent(tipo="COMUNICADO", condominio_id=1, titulo="Global OK", detalle="Si"),
            )
            msg = json.loads(ws_ex.receive_text())
            assert msg["tipo"] == "COMUNICADO"
            assert msg["titulo"] == "Global OK"
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_websocket_notificaciones_expiracion_pasiva_inactividad(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida cierre pasivo 4401 en WS cuando expira session_idle:{sid} sin extender TTL ni afectar JWT sin idle."""
    from src.routers import notificaciones as notif_router

    reset_local_security_state()
    reset_local_pubsub_state()
    engine, factory, _ids = await _crear_bd_ws(tmp_path)
    bus = _FakeRedisBus()

    async def _override_db() -> AsyncIterator[AsyncSession]:
        async with factory() as s:
            yield s

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis_client] = lambda: bus
    try:
        client = TestClient(app)

        # 1. JWT con idle=True pero session_idle:{sid} ausente/expirado -> handshake rechazado con 4401
        token_idle_expired = create_access_token(
            {"sub": "propa.ws@condominio.test", "sid": "sid-idle-exp", "idle": True, "condominio_id": 1}
        )
        with pytest.raises(WebSocketDisconnect) as exc_exp:
            with client.websocket_connect(
                "/ws/notificaciones",
                headers={"Cookie": f'access_token="Bearer {token_idle_expired}"', "Origin": "http://localhost:8080"},
            ):
                pass
        assert exc_exp.value.code == 4401

        # 2. JWT con idle=True y session_idle:{sid} vigente -> conecta; ping/pong es estrictamente pasivo (NO llama set)
        token_idle_ok = create_access_token(
            {"sub": "propa.ws@condominio.test", "sid": "sid-idle-live", "idle": True, "condominio_id": 1}
        )
        await initialize_session_idle(bus, "sid-idle-live", 900)
        bus.store["session_idle:sid-idle-live"] = "1700000000"
        bus.set_calls.clear()

        with monkeypatch.context() as mp:
            mp.setattr(notif_router, "_PUBSUB_POLL_TIMEOUT", 0.05)
            with client.websocket_connect(
                "/ws/notificaciones",
                headers={"Cookie": f'access_token="Bearer {token_idle_ok}"', "Origin": "http://localhost:8080"},
            ) as ws_live:
                # Dejar correr varios ticks de poll vacíos (msg is None) mientras session_idle sigue vigente:
                # el socket debe seguir abierto y NO llamar set()
                await asyncio.sleep(0.14)
                ws_live.send_text("ping")
                assert ws_live.receive_text() == "pong"
                assert bus.set_calls == []
                assert bus.store["session_idle:sid-idle-live"] == "1700000000"

                # Al expirar session_idle:{sid} en KeyDB, el socket abierto cierra pasivamente con 4401 sin tramas
                await clear_session_idle(bus, "sid-idle-live")
                with pytest.raises(WebSocketDisconnect) as exc_passive:
                    ws_live.receive_text()
                assert exc_passive.value.code == 4401

        # 3. Socket abierto con idle=True también cierra con 4401 ante ping cuando session_idle:{sid} expiró
        token_idle_ping = create_access_token(
            {"sub": "propa.ws@condominio.test", "sid": "sid-idle-ping", "idle": True, "condominio_id": 1}
        )
        await initialize_session_idle(bus, "sid-idle-ping", 900)
        with client.websocket_connect(
            "/ws/notificaciones",
            headers={"Cookie": f'access_token="Bearer {token_idle_ping}"', "Origin": "http://localhost:8080"},
        ) as ws_ping:
            await clear_session_idle(bus, "sid-idle-ping")
            ws_ping.send_text("ping")
            with pytest.raises(WebSocketDisconnect) as exc_ping:
                ws_ping.receive_text()
            assert exc_ping.value.code == 4401

        # 4. JWT con idle=False, sin idle o sid vacío/espacios NO se ve afectado por ausencia de session_idle:{sid}
        for payload_no_track in (
            {"sub": "propa.ws@condominio.test", "sid": "sid-no-idle", "idle": False, "condominio_id": 1},
            {"sub": "propa.ws@condominio.test", "sid": "", "idle": True, "condominio_id": 1},
            {"sub": "propa.ws@condominio.test", "sid": "   ", "idle": True, "condominio_id": 1},
        ):
            tok = create_access_token(payload_no_track)
            with client.websocket_connect(
                "/ws/notificaciones",
                headers={"Cookie": f'access_token="Bearer {tok}"', "Origin": "http://localhost:8080"},
            ) as ws_ok:
                ws_ok.send_text("ping")
                assert ws_ok.receive_text() == "pong"

        # 5. En APP_ENV=production sin Redis (fail-closed HTTPException 503), handshake WS cierra con 4401
        app.dependency_overrides[get_redis_client] = lambda: None
        with monkeypatch.context() as mp_prod:
            mp_prod.setenv("APP_ENV", "production")
            tok_prod = create_access_token(
                {"sub": "propa.ws@condominio.test", "sid": "sid-prod-fc", "idle": True, "condominio_id": 1}
            )
            with pytest.raises(WebSocketDisconnect) as exc_prod:
                with client.websocket_connect(
                    "/ws/notificaciones",
                    headers={"Cookie": f'access_token="Bearer {tok_prod}"', "Origin": "http://localhost:8080"},
                ):
                    pass
            assert exc_prod.value.code == 4401

        # 6. Cola local (sin Redis en dev) también cierra pasivamente con 4401 cuando expira _local_session_idle
        await initialize_session_idle(None, "sid-local-idle", 900)
        tok_local = create_access_token(
            {"sub": "propa.ws@condominio.test", "sid": "sid-local-idle", "idle": True, "condominio_id": 1}
        )
        with monkeypatch.context() as mp_loc:
            mp_loc.setattr(notif_router, "_PUBSUB_POLL_TIMEOUT", 0.05)
            with client.websocket_connect(
                "/ws/notificaciones",
                headers={"Cookie": f'access_token="Bearer {tok_local}"', "Origin": "http://localhost:8080"},
            ) as ws_loc:
                await clear_session_idle(None, "sid-local-idle")
                with pytest.raises(WebSocketDisconnect) as exc_loc:
                    ws_loc.receive_text()
                assert exc_loc.value.code == 4401
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
