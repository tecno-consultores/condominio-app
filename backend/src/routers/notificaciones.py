# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Endpoint WebSocket autenticado en vivo (/ws/notificaciones) sobre KeyDB Pub/Sub (Hito 26)."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any, cast

import anyio
import jwt
import redis.asyncio as aioredis
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.database import DEFAULT_CONDOMINIO_ID, AsyncSessionLocal, bind_rls_tenant, get_db
from src.dependencies import ROLES_ACTIVOS_VALIDOS
from src.models import ContratoOcupacion, Usuario
from src.realtime_pubsub import (
    WsSessionContext,
    build_ws_channel,
    parse_realtime_payload,
    register_local_subscriber,
    should_deliver_event,
    to_client_event_json,
    unregister_local_subscriber,
)
from src.redis_client import (
    get_redis_client,
    get_user_session_epoch,
    is_session_id_revoked,
    is_session_idle_expired,
    is_user_session_revoked,
)
from src.redis_idempotency import is_production_env
from src.security import decode_access_token, verify_websocket_origin

logger = logging.getLogger(__name__)

WS_CLOSE_UNAUTHORIZED = 4401
WS_CLOSE_FORBIDDEN_ORIGIN = 4403
WS_CLOSE_INTERNAL_ERROR = 1011
_PUBSUB_POLL_TIMEOUT = 1.0

router = APIRouter(tags=["Notificaciones WebSocket"])


def _clean_ws_token(raw: str) -> str:
    limpio = raw.strip().strip('"').strip()
    if limpio.startswith("Bearer "):
        return limpio.removeprefix("Bearer ").strip()
    return limpio


def _extract_ws_token(websocket: WebSocket) -> str | None:
    raw_cookie = websocket.cookies.get("access_token")
    if raw_cookie:
        return _clean_ws_token(raw_cookie) or None
    auth_header = websocket.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header.removeprefix("Bearer ").strip() or None
    return None


def _decode_ws_payload(websocket: WebSocket) -> dict[str, Any] | None:
    token = _extract_ws_token(websocket)
    if not token:
        return None
    try:
        payload = decode_access_token(token)
    except jwt.InvalidTokenError:
        return None
    return payload if payload.get("sub") else None


def _resolve_claim_condominio(payload: dict[str, Any]) -> int:
    raw = payload.get("condominio_id")
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return raw
    return DEFAULT_CONDOMINIO_ID


async def _resolve_redis(websocket: WebSocket) -> Any:
    override = websocket.app.dependency_overrides.get(get_redis_client)
    if override is None:
        return get_redis_client()
    candidate = override()
    return await candidate if inspect.isawaitable(candidate) else candidate


@asynccontextmanager
async def _short_lived_db_session(websocket: WebSocket) -> AsyncIterator[AsyncSession]:
    override = websocket.app.dependency_overrides.get(get_db)
    if override is None:
        async with AsyncSessionLocal() as session:
            yield session
        return
    agen = override()
    session = cast(AsyncSession, await anext(agen))
    try:
        yield session
    finally:
        await agen.aclose()


async def _check_ws_idle_expired(
    redis_conn: Any,
    sid: str,
    idle_tracked: bool,
) -> bool:
    if not idle_tracked or not sid:
        return False
    return await is_session_idle_expired(redis_conn, sid)


async def _check_ws_revocation_flags(
    redis_conn: Any,
    user_id: int,
    sid: str,
    session_epoch: int,
    idle_tracked: bool = False,
) -> bool:
    user_revoked, sid_revoked, current_epoch, idle_expired = await asyncio.gather(
        is_user_session_revoked(redis_conn, user_id),
        is_session_id_revoked(redis_conn, sid),
        get_user_session_epoch(redis_conn, user_id),
        _check_ws_idle_expired(redis_conn, sid, idle_tracked),
    )
    epoch_stale = current_epoch > 0 and session_epoch != current_epoch
    return any((user_revoked, sid_revoked, epoch_stale, idle_expired))


async def _is_ws_session_revoked(
    redis_conn: Any,
    user_id: int,
    sid: str,
    session_epoch: int,
    idle_tracked: bool = False,
) -> bool:
    try:
        return await _check_ws_revocation_flags(redis_conn, user_id, sid, session_epoch, idle_tracked)
    except HTTPException:
        return True


def _has_active_role(user: Usuario) -> bool:
    if getattr(user, "es_activo", False) is not True:
        return False
    if getattr(user, "debe_cambiar_password", False) is True:
        return False
    return str(getattr(user, "rol", "") or "") in ROLES_ACTIVOS_VALIDOS


def _is_active_tenant_user(user: Usuario | None, claim_condo: int) -> bool:
    if user is None or not _has_active_role(user):
        return False
    raw_condo = getattr(user, "condominio_id", claim_condo)
    user_condo = int(raw_condo) if raw_condo else claim_condo
    return user_condo == claim_condo


async def _load_active_unit_ids(db: AsyncSession, user: Usuario) -> frozenset[int]:
    condo_id = int(getattr(user, "condominio_id", DEFAULT_CONDOMINIO_ID) or DEFAULT_CONDOMINIO_ID)
    stmt = select(ContratoOcupacion.unidad_id).where(
        ContratoOcupacion.condominio_id == condo_id,
        ContratoOcupacion.usuario_id == user.id,
        ContratoOcupacion.es_activo.is_(True),
        ContratoOcupacion.fecha_fin.is_(None),
    )
    return frozenset(int(uid) for uid in (await db.execute(stmt)).scalars().all())


def _extract_session_meta(payload: dict[str, Any]) -> tuple[str, int, bool]:
    sid_raw = payload.get("sid")
    sv_raw = payload.get("sv")
    sid = str(sid_raw).strip() if sid_raw else ""
    epoch = int(sv_raw) if sv_raw else 0
    idle_tracked = payload.get("idle") is True
    return sid, epoch, idle_tracked


async def _cargar_usuario_y_unidades_ws(
    websocket: WebSocket,
    payload: dict[str, Any],
    claim_condo: int,
) -> tuple[int, str, frozenset[int]] | None:
    async with _short_lived_db_session(websocket) as db:
        await bind_rls_tenant(db, claim_condo)
        res = await db.execute(select(Usuario).where(Usuario.correo == str(payload["sub"])))
        user = res.scalars().first()
        if not _is_active_tenant_user(user, claim_condo):
            return None
        verified = cast(Usuario, user)
        unit_ids = await _load_active_unit_ids(db, verified)
        return int(verified.id), str(verified.rol), unit_ids


async def _authenticate_ws(websocket: WebSocket, redis_conn: Any) -> WsSessionContext | None:
    payload = _decode_ws_payload(websocket)
    if payload is None:
        return None
    claim_condo = _resolve_claim_condominio(payload)
    sid, session_epoch, idle_tracked = _extract_session_meta(payload)
    datos = await _cargar_usuario_y_unidades_ws(websocket, payload, claim_condo)
    if datos is None:
        return None
    user_id, rol, unit_ids = datos
    if await _is_ws_session_revoked(redis_conn, user_id, sid, session_epoch, idle_tracked):
        return None
    return WsSessionContext(
        user_id=user_id,
        condominio_id=claim_condo,
        rol=rol,
        unidad_ids=unit_ids,
        sid=sid,
        session_epoch=session_epoch,
        idle_tracked=idle_tracked,
    )


def _build_heartbeat_reply(raw_text: str) -> str | None:
    cleaned = raw_text.strip()
    if cleaned == "ping":
        return "pong"
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, dict) and parsed.get("type") == "ping":
        return json.dumps({"type": "pong"})
    return None


async def _abort_if_revoked(websocket: WebSocket, redis_conn: Any, ctx: WsSessionContext) -> bool:
    if not await _is_ws_session_revoked(redis_conn, ctx.user_id, ctx.sid, ctx.session_epoch, ctx.idle_tracked):
        return False
    with contextlib.suppress(Exception):
        await websocket.close(code=WS_CLOSE_UNAUTHORIZED, reason="Sesión revocada")
    return True


async def _handle_client_frame(
    websocket: WebSocket,
    message: Mapping[str, Any],
    redis_conn: Any,
    ctx: WsSessionContext,
) -> bool:
    if message.get("type") == "websocket.disconnect":
        return False
    if await _abort_if_revoked(websocket, redis_conn, ctx):
        return False
    text = message.get("text")
    reply = _build_heartbeat_reply(text) if isinstance(text, str) else None
    if reply is not None:
        await websocket.send_text(reply)
    return True


async def _client_receive_loop(websocket: WebSocket, redis_conn: Any, ctx: WsSessionContext) -> None:
    """Vigila desconexión del cliente, valida revocación viva y responde heartbeats ping/pong."""
    try:
        while await _handle_client_frame(websocket, await websocket.receive(), redis_conn, ctx):
            pass
    except (WebSocketDisconnect, RuntimeError):
        return


async def _forward_if_authorized(
    websocket: WebSocket,
    raw_data: Any,
    redis_conn: Any,
    ctx: WsSessionContext,
) -> bool:
    if await _abort_if_revoked(websocket, redis_conn, ctx):
        return False
    if not isinstance(raw_data, (str, bytes)):
        return True
    payload = parse_realtime_payload(raw_data)
    if payload is not None and should_deliver_event(payload, ctx):
        await websocket.send_text(to_client_event_json(payload))
    return True


async def _process_pubsub_message(
    websocket: WebSocket,
    msg: Any,
    redis_conn: Any,
    ctx: WsSessionContext,
) -> bool:
    if msg is None:
        if await _abort_if_revoked(websocket, redis_conn, ctx):
            return False
        await asyncio.sleep(0.01)
        return True
    if msg.get("type") == "message":
        return await _forward_if_authorized(websocket, msg.get("data"), redis_conn, ctx)
    return True


async def _pubsub_forward_loop(
    websocket: WebSocket,
    pubsub: aioredis.client.PubSub,
    redis_conn: Any,
    ctx: WsSessionContext,
) -> None:
    """Reenvía eventos autorizados desde el canal KeyDB Pub/Sub verificando revocación en vivo."""
    try:
        while True:
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=_PUBSUB_POLL_TIMEOUT)
            if not await _process_pubsub_message(websocket, msg, redis_conn, ctx):
                return
    except (WebSocketDisconnect, RedisError, OSError, RuntimeError):
        return


async def _next_local_event(queue: asyncio.Queue[str]) -> tuple[bool, str | None]:
    try:
        return True, await asyncio.wait_for(queue.get(), timeout=_PUBSUB_POLL_TIMEOUT)
    except TimeoutError:
        return False, None


async def _step_local_queue(
    websocket: WebSocket,
    queue: asyncio.Queue[str],
    redis_conn: Any,
    ctx: WsSessionContext,
) -> bool:
    has_event, raw_data = await _next_local_event(queue)
    if not has_event:
        return not await _abort_if_revoked(websocket, redis_conn, ctx)
    return await _forward_if_authorized(websocket, raw_data, redis_conn, ctx)


async def _local_queue_forward_loop(
    websocket: WebSocket,
    queue: asyncio.Queue[str],
    redis_conn: Any,
    ctx: WsSessionContext,
) -> None:
    """Reenvía eventos desde la cola local en pruebas sin KeyDB verificando revocación viva."""
    try:
        while await _step_local_queue(websocket, queue, redis_conn, ctx):
            pass
    except (WebSocketDisconnect, RuntimeError):
        return


async def _open_event_subscription(
    redis_conn: Any,
    condominio_id: int,
) -> tuple[Any | None, asyncio.Queue[str] | None]:
    channel = build_ws_channel(condominio_id)
    if redis_conn is not None and hasattr(redis_conn, "pubsub"):
        pubsub = redis_conn.pubsub()
        try:
            await pubsub.subscribe(channel)
            return pubsub, None
        except (RedisError, OSError, RuntimeError) as exc:
            with contextlib.suppress(Exception):
                await pubsub.aclose()
            logger.warning("No se pudo suscribir a KeyDB Pub/Sub (%s): %s", channel, exc)
            if is_production_env():
                raise
    return None, register_local_subscriber(condominio_id)


async def _close_event_subscription(
    pubsub: Any | None,
    local_queue: asyncio.Queue[str] | None,
    condominio_id: int,
) -> None:
    channel = build_ws_channel(condominio_id)
    if pubsub is not None:
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe(channel)
        with contextlib.suppress(Exception):
            await pubsub.aclose()
    if local_queue is not None:
        unregister_local_subscriber(condominio_id, local_queue)


async def _cancel_ws_tasks(tasks: tuple[asyncio.Task[None], ...]) -> None:
    pending = [task for task in tasks if not task.done()]
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)


async def _run_ws_session_loops(
    websocket: WebSocket,
    ctx: WsSessionContext,
    redis_conn: Any,
    pubsub: Any | None,
    local_queue: asyncio.Queue[str] | None,
) -> None:
    rx_task = asyncio.create_task(_client_receive_loop(websocket, redis_conn, ctx))
    tx_coro = (
        _pubsub_forward_loop(websocket, pubsub, redis_conn, ctx)
        if pubsub is not None
        else _local_queue_forward_loop(websocket, cast(asyncio.Queue[str], local_queue), redis_conn, ctx)
    )
    tx_task = asyncio.create_task(tx_coro)
    try:
        await asyncio.wait({rx_task, tx_task}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        with anyio.CancelScope(shield=True):
            await _cancel_ws_tasks((rx_task, tx_task))
            await _close_event_subscription(pubsub, local_queue, ctx.condominio_id)


async def _handshake_guard(websocket: WebSocket, redis_conn: Any) -> WsSessionContext | None:
    if not verify_websocket_origin(websocket.headers.get("origin")):
        await websocket.close(code=WS_CLOSE_FORBIDDEN_ORIGIN, reason="Origen WebSocket no autorizado")
        return None
    ctx = await _authenticate_ws(websocket, redis_conn)
    if ctx is None:
        await websocket.close(code=WS_CLOSE_UNAUTHORIZED, reason="Sesión no autenticada o revocada")
        return None
    return ctx


@router.websocket("/ws/notificaciones")
async def websocket_notificaciones(websocket: WebSocket) -> None:
    """Canal WebSocket autenticado en vivo con validación Anti-CSWSH, revocación y KeyDB Pub/Sub."""
    redis_conn = await _resolve_redis(websocket)
    ctx = await _handshake_guard(websocket, redis_conn)
    if ctx is None:
        return
    try:
        pubsub, local_queue = await _open_event_subscription(redis_conn, ctx.condominio_id)
    except (RedisError, OSError, RuntimeError):
        await websocket.close(code=WS_CLOSE_INTERNAL_ERROR, reason="Bus de eventos temporalmente no disponible")
        return
    await websocket.accept()
    await _run_ws_session_loops(websocket, ctx, redis_conn, pubsub, local_queue)
