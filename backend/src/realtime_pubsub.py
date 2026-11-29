# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Bus de notificaciones en vivo sobre KeyDB Pub/Sub con aislamiento por condominio y unidad (Hito 26)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from redis.exceptions import RedisError

from src.redis_idempotency import is_production_env

logger = logging.getLogger(__name__)

REALTIME_EVENT_TYPES: frozenset[str] = frozenset(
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
MAX_LOCAL_QUEUE_SIZE = 128

_local_subscribers: dict[int, dict[asyncio.Queue[str], asyncio.AbstractEventLoop | None]] = {}


@dataclass(frozen=True)
class RealtimeEvent:
    """Evento inmutable de notificación en tiempo real para clientes WebSocket."""

    tipo: str
    condominio_id: int
    titulo: str
    detalle: str
    unidad_id: int | None = None
    roles_destino: tuple[str, ...] | None = None
    timestamp: str = ""


@dataclass(frozen=True)
class WsSessionContext:
    """Identidad y alcance autorizado de una conexión WebSocket autenticada."""

    user_id: int
    condominio_id: int
    rol: str
    unidad_ids: frozenset[int]
    sid: str = ""
    session_epoch: int = 0
    idle_tracked: bool = False


def build_ws_channel(condominio_id: int) -> str:
    """Construye el canal Pub/Sub KeyDB aislado por condominio (SEC-WS-PUBSUB-01)."""
    return f"ws:{int(condominio_id)}:events"


def resolve_condominio_id(entity: Any, fallback: Any = None) -> int:
    """Extrae el condominio_id entero de una entidad ORM o usuario con respaldo seguro."""
    for candidate in (entity, fallback):
        raw = getattr(candidate, "condominio_id", None)
        if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
            return raw
    return 1


def reset_local_pubsub_state() -> None:
    """Limpia los suscriptores en memoria utilizados en pruebas sin KeyDB activo."""
    _local_subscribers.clear()


def _current_running_loop() -> asyncio.AbstractEventLoop | None:
    with contextlib.suppress(RuntimeError):
        return asyncio.get_running_loop()
    return None


def register_local_subscriber(condominio_id: int) -> asyncio.Queue[str]:
    """Registra una cola local acotada para pruebas sin servidor KeyDB."""
    queue: asyncio.Queue[str] = asyncio.Queue(maxsize=MAX_LOCAL_QUEUE_SIZE)
    _local_subscribers.setdefault(int(condominio_id), {})[queue] = _current_running_loop()
    return queue


def unregister_local_subscriber(condominio_id: int, queue: asyncio.Queue[str]) -> None:
    """Elimina una cola local del registro en memoria al cerrar el socket."""
    bucket = _local_subscribers.get(int(condominio_id))
    if not bucket:
        return
    bucket.pop(queue, None)
    if not bucket:
        _local_subscribers.pop(int(condominio_id), None)


def _enqueue_bounded(queue: asyncio.Queue[str], encoded: str) -> None:
    if queue.full():
        with contextlib.suppress(asyncio.QueueEmpty):
            queue.get_nowait()
    queue.put_nowait(encoded)


def _deliver_local_target(
    queue: asyncio.Queue[str],
    loop: asyncio.AbstractEventLoop | None,
    encoded: str,
) -> None:
    current = _current_running_loop()
    if loop is not None and loop.is_running() and loop is not current:
        loop.call_soon_threadsafe(_enqueue_bounded, queue, encoded)
        return
    _enqueue_bounded(queue, encoded)


def _dispatch_local(condominio_id: int, encoded: str) -> None:
    if is_production_env():
        return
    for queue, loop in tuple(_local_subscribers.get(int(condominio_id), {}).items()):
        _deliver_local_target(queue, loop, encoded)


def _clean_roles_list(roles: tuple[str, ...] | None) -> list[str]:
    if not roles:
        return []
    result: list[str] = []
    for rol in roles:
        cleaned = rol.strip().upper()
        if cleaned:
            result.append(cleaned)
    return result


def serialize_realtime_event(event: RealtimeEvent) -> str:
    """Valida y serializa un RealtimeEvent a JSON UTF-8 con timestamp ISO-8601 UTC."""
    tipo = event.tipo.strip().upper()
    if tipo not in REALTIME_EVENT_TYPES:
        raise ValueError(f"Tipo de evento WebSocket no soportado: {event.tipo}")
    unidad_id = None if event.unidad_id is None else int(event.unidad_id)
    timestamp = event.timestamp.strip() or datetime.now(UTC).isoformat()
    payload: dict[str, Any] = {
        "tipo": tipo,
        "condominio_id": int(event.condominio_id),
        "unidad_id": unidad_id,
        "titulo": event.titulo.strip(),
        "detalle": event.detalle.strip(),
        "timestamp": timestamp,
    }
    roles = _clean_roles_list(event.roles_destino)
    if roles:
        payload["roles_destino"] = roles
    return json.dumps(payload, ensure_ascii=False)


def _decode_json_dict(raw: str | bytes) -> dict[str, Any] | None:
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def parse_realtime_payload(raw: str | bytes) -> dict[str, Any] | None:
    """Decodifica un mensaje Pub/Sub JSON validando campos obligatorios básicos."""
    parsed = _decode_json_dict(raw)
    if parsed is None:
        return None
    if parsed.get("tipo") not in REALTIME_EVENT_TYPES:
        return None
    condominio_id = parsed.get("condominio_id")
    if isinstance(condominio_id, bool) or not isinstance(condominio_id, int):
        return None
    return parsed


def _role_matches(payload: dict[str, Any], rol: str) -> bool:
    roles = payload.get("roles_destino")
    if not isinstance(roles, list) or not roles:
        return True
    return rol in roles


def _unit_matches(payload: dict[str, Any], unidad_ids: frozenset[int]) -> bool:
    unidad_id = payload.get("unidad_id")
    if unidad_id is None:
        return True
    if isinstance(unidad_id, bool) or not isinstance(unidad_id, int):
        return False
    return unidad_id in unidad_ids


def should_deliver_event(payload: dict[str, Any], ctx: WsSessionContext) -> bool:
    """Determina si el evento cumple aislamiento por condominio, rol y unidad del socket."""
    if payload.get("condominio_id") != ctx.condominio_id:
        return False
    return _role_matches(payload, ctx.rol) and _unit_matches(payload, ctx.unidad_ids)


def to_client_event_json(payload: dict[str, Any]) -> str:
    """Serializa el evento hacia el cliente omitiendo metadatos internos de enrutamiento."""
    client_payload = {
        "tipo": str(payload["tipo"]),
        "condominio_id": int(payload["condominio_id"]),
        "unidad_id": payload.get("unidad_id"),
        "titulo": str(payload.get("titulo", "")),
        "detalle": str(payload.get("detalle", "")),
        "timestamp": str(payload.get("timestamp", "")),
    }
    return json.dumps(client_payload, ensure_ascii=False)


def _extract_optional_int(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return raw
    return None


def _extract_roles_tuple(raw: Any) -> tuple[str, ...] | None:
    if not isinstance(raw, list):
        return None
    cleaned = tuple(str(item).strip().upper() for item in raw if str(item).strip())
    return cleaned or None


def build_realtime_event_from_dict(raw: Any) -> RealtimeEvent | None:
    """Construye un RealtimeEvent validado desde un diccionario embebido en cola worker."""
    if not isinstance(raw, dict):
        return None
    tipo = str(raw.get("tipo", "")).strip().upper()
    condominio_id = _extract_optional_int(raw.get("condominio_id"))
    if tipo not in REALTIME_EVENT_TYPES or condominio_id is None:
        return None
    return RealtimeEvent(
        tipo=tipo,
        condominio_id=condominio_id,
        titulo=str(raw.get("titulo", "")).strip() or "Notificación del sistema",
        detalle=str(raw.get("detalle", "")).strip(),
        unidad_id=_extract_optional_int(raw.get("unidad_id")),
        roles_destino=_extract_roles_tuple(raw.get("roles_destino")),
        timestamp=str(raw.get("timestamp", "")).strip(),
    )


async def publish_realtime_event(redis_client: Any, event: RealtimeEvent) -> bool:
    """Publica un evento en KeyDB Pub/Sub (o cola local en tests sin KeyDB) sin romper mutaciones HTTP."""
    encoded = serialize_realtime_event(event)
    channel = build_ws_channel(event.condominio_id)
    if redis_client is not None and hasattr(redis_client, "publish"):
        try:
            await redis_client.publish(channel, encoded)
            return True
        except (RedisError, OSError, RuntimeError) as exc:
            logger.warning("Fallo publicando evento WS en KeyDB (%s): %s", channel, exc)
    _dispatch_local(event.condominio_id, encoded)
    return False
