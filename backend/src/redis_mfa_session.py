# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Gestión KeyDB para retos pre-auth 2FA (SEC-16 GETDEL), cambio de correo y ventana de inactividad."""

from __future__ import annotations

import json
import secrets
import time
from typing import Any

import redis.asyncio as redis

from src.redis_idempotency import (
    MAX_LOCAL_SECURITY_ENTRIES,
    is_production_env,
    raise_if_prod,
)

MFA_CHALLENGE_TTL_SECONDS = 300
MFA_CHALLENGE_MAX_ATTEMPTS = 5
TOTP_ENROLL_TTL_SECONDS = 600
TOTP_ENROLL_MAX_ATTEMPTS = 5
EMAIL_CHANGE_TTL_SECONDS = 900
EMAIL_CHANGE_MAX_ATTEMPTS = 5
SESSION_IDLE_THROTTLE_SECONDS = 30

_local_mfa_challenges: dict[str, tuple[str, float]] = {}
_local_totp_enrolls: dict[str, tuple[str, float]] = {}
_local_email_changes: dict[str, tuple[str, float]] = {}
_local_session_idle: dict[str, tuple[int, float]] = {}


def reset_local_mfa_session_state() -> None:
    """Limpia los respaldos locales en memoria usados únicamente en pruebas fuera de producción."""
    _local_mfa_challenges.clear()
    _local_totp_enrolls.clear()
    _local_email_changes.clear()
    _local_session_idle.clear()


def _prune_local_map(store: dict[str, tuple[Any, float]], now: float) -> None:
    expired = [k for k, (_, exp) in store.items() if exp <= now]
    for k in expired:
        store.pop(k, None)
    while len(store) >= MAX_LOCAL_SECURITY_ENTRIES:
        store.pop(next(iter(store)), None)


def _store_local_value(store: dict[str, tuple[Any, float]], key: str, value: Any, ttl_seconds: int) -> None:
    if is_production_env():
        return
    now = time.monotonic()
    _prune_local_map(store, now)
    store[key] = (value, now + max(1, int(ttl_seconds)))


def _pop_local_value(store: dict[str, tuple[Any, float]], key: str) -> Any | None:
    if is_production_env():
        return None
    now = time.monotonic()
    entry = store.pop(key, None)
    if entry is None or entry[1] <= now:
        return None
    return entry[0]


def _get_local_value(store: dict[str, tuple[Any, float]], key: str) -> Any | None:
    if is_production_env():
        return None
    now = time.monotonic()
    entry = store.get(key)
    if entry is None or entry[1] <= now:
        store.pop(key, None)
        return None
    return entry[0]


async def _redis_set_ex(client: redis.Redis | None, key: str, value: str, ttl_seconds: int) -> bool:
    if client is None:
        raise_if_prod()
        return False
    try:
        await client.set(key, value, ex=max(1, int(ttl_seconds)))
        return True
    except Exception as exc:
        raise_if_prod(exc)
        return False


def _decode_raw_str(raw: Any) -> str | None:
    if raw is None:
        return None
    return raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)


async def _fetch_and_delete_key(client: redis.Redis, key: str) -> Any:
    if hasattr(client, "getdel"):
        return await client.getdel(key)
    raw = await client.get(key)
    if raw is not None and hasattr(client, "delete"):
        await client.delete(key)
    return raw


async def _redis_getdel(client: redis.Redis | None, key: str) -> tuple[bool, str | None]:
    """Ejecuta GETDEL atómico en KeyDB (con respaldo get+delete en mocks de pruebas)."""
    if client is None:
        raise_if_prod()
        return False, None
    try:
        raw = await _fetch_and_delete_key(client, key)
        return True, _decode_raw_str(raw)
    except Exception as exc:
        raise_if_prod(exc)
        return False, None


def _is_payload_expired(parsed: dict[str, Any]) -> bool:
    exp = parsed.get("expires_at")
    return isinstance(exp, (int, float)) and int(time.time()) >= int(exp)


def _decode_json_payload(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(parsed, dict) or _is_payload_expired(parsed):
        return None
    return parsed


async def _store_json_key(
    client: redis.Redis | None,
    local_store: dict[str, tuple[Any, float]],
    key: str,
    payload: dict[str, Any],
    ttl_seconds: int,
) -> None:
    encoded = json.dumps(payload, separators=(",", ":"))
    if not await _redis_set_ex(client, key, encoded, ttl_seconds):
        _store_local_value(local_store, key, encoded, ttl_seconds)


async def _requeue_json_attempt(
    client: redis.Redis | None,
    local_store: dict[str, tuple[Any, float]],
    key: str,
    payload: dict[str, Any],
    max_attempts: int,
) -> bool:
    next_attempts = int(payload.get("attempts", 0)) + 1
    remaining = int(payload.get("expires_at", 0)) - int(time.time())
    if next_attempts >= max_attempts or remaining <= 0:
        return False
    await _store_json_key(client, local_store, key, {**payload, "attempts": next_attempts}, remaining)
    return True


def build_mfa_challenge_key(challenge_id: str) -> str:
    return f"mfa_challenge:{challenge_id.strip()}"


async def create_mfa_challenge(
    client: redis.Redis | None,
    payload: dict[str, Any],
    *,
    ttl_seconds: int = MFA_CHALLENGE_TTL_SECONDS,
) -> str:
    """Emite un reto pre-auth CSPRNG (>= 256 bits) en KeyDB con TTL <= 300s (SEC-16)."""
    bounded_ttl = max(1, min(MFA_CHALLENGE_TTL_SECONDS, int(ttl_seconds)))
    challenge_id = secrets.token_urlsafe(32)
    stored = {**payload, "attempts": int(payload.get("attempts", 0)), "expires_at": int(time.time()) + bounded_ttl}
    await _store_json_key(client, _local_mfa_challenges, build_mfa_challenge_key(challenge_id), stored, bounded_ttl)
    return challenge_id


async def consume_mfa_challenge(
    client: redis.Redis | None,
    challenge_id: str,
) -> dict[str, Any] | None:
    """Consume atómicamente vía GETDEL un reto pre-auth 2FA en KeyDB (SEC-16)."""
    clean_id = challenge_id.strip()
    if len(clean_id) < 16:
        return None
    key = build_mfa_challenge_key(clean_id)
    used_redis, raw = await _redis_getdel(client, key)
    if used_redis:
        return _decode_json_payload(raw)
    local_raw = _pop_local_value(_local_mfa_challenges, key)
    return _decode_json_payload(local_raw if isinstance(local_raw, str) else None)


async def requeue_mfa_challenge_attempt(
    client: redis.Redis | None,
    challenge_id: str,
    payload: dict[str, Any],
) -> bool:
    """Re-encola el reto 2FA tras código inválido solo si attempts < 5 y queda TTL."""
    return await _requeue_json_attempt(
        client, _local_mfa_challenges, build_mfa_challenge_key(challenge_id), payload, MFA_CHALLENGE_MAX_ATTEMPTS
    )


def build_totp_enroll_key(user_id: int) -> str:
    return f"totp_enroll:{int(user_id)}"


def _es_payload_totp_enroll_valido(parsed: dict[str, Any] | None) -> bool:
    return parsed is not None and isinstance(parsed.get("secret_b32"), str) and bool(parsed["secret_b32"].strip())


def _parse_totp_enroll_raw(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    clean = raw.strip()
    if clean.startswith("{"):
        parsed = _decode_json_payload(clean)
        return parsed if _es_payload_totp_enroll_valido(parsed) else None
    return {"secret_b32": clean.upper(), "attempts": 0, "expires_at": int(time.time()) + TOTP_ENROLL_TTL_SECONDS}


async def store_totp_enroll_secret(
    client: redis.Redis | None,
    user_id: int,
    secret_b32: str,
    *,
    ttl_seconds: int = TOTP_ENROLL_TTL_SECONDS,
) -> None:
    """Guarda temporalmente el reto TOTP pendiente de confirmación en KeyDB con límite de intentos."""
    bounded_ttl = max(1, min(TOTP_ENROLL_TTL_SECONDS, int(ttl_seconds)))
    payload = {"secret_b32": secret_b32.strip().upper(), "attempts": 0, "expires_at": int(time.time()) + bounded_ttl}
    await _store_json_key(client, _local_totp_enrolls, build_totp_enroll_key(user_id), payload, bounded_ttl)


async def consume_totp_enroll_challenge(client: redis.Redis | None, user_id: int) -> dict[str, Any] | None:
    """Consume atómicamente vía GETDEL el reto TOTP de enrolamiento con contador de intentos y TTL."""
    key = build_totp_enroll_key(user_id)
    used_redis, raw = await _redis_getdel(client, key)
    if used_redis:
        return _parse_totp_enroll_raw(raw)
    local_raw = _pop_local_value(_local_totp_enrolls, key)
    return _parse_totp_enroll_raw(local_raw if isinstance(local_raw, str) else None)


async def requeue_totp_enroll_attempt(
    client: redis.Redis | None,
    user_id: int,
    payload: dict[str, Any],
) -> bool:
    """Re-encola el reto de enrolamiento 2FA preservando TTL restante si attempts < 5."""
    return await _requeue_json_attempt(
        client, _local_totp_enrolls, build_totp_enroll_key(user_id), payload, TOTP_ENROLL_MAX_ATTEMPTS
    )


async def consume_totp_enroll_secret(client: redis.Redis | None, user_id: int) -> str | None:
    """Consume atómicamente el secreto TOTP temporal pendiente de confirmación."""
    reto = await consume_totp_enroll_challenge(client, user_id)
    return str(reto.get("secret_b32") or "").strip().upper() or None if reto else None


def build_email_change_key(user_id: int) -> str:
    return f"email_change:{int(user_id)}"


async def store_email_change_challenge(
    client: redis.Redis | None,
    user_id: int,
    nuevo_correo: str,
    code_hash: str,
    *,
    ttl_seconds: int = EMAIL_CHANGE_TTL_SECONDS,
) -> None:
    """Guarda un reto temporal de verificación de correo en KeyDB."""
    bounded_ttl = max(1, min(EMAIL_CHANGE_TTL_SECONDS, int(ttl_seconds)))
    payload = {
        "nuevo_correo": nuevo_correo.strip().lower(),
        "code_hash": code_hash,
        "attempts": 0,
        "expires_at": int(time.time()) + bounded_ttl,
    }
    await _store_json_key(client, _local_email_changes, build_email_change_key(user_id), payload, bounded_ttl)


async def consume_email_change_challenge(
    client: redis.Redis | None,
    user_id: int,
) -> dict[str, Any] | None:
    """Consume atómicamente vía GETDEL el reto pendiente de verificación de correo."""
    key = build_email_change_key(user_id)
    used_redis, raw = await _redis_getdel(client, key)
    if used_redis:
        return _decode_json_payload(raw)
    local_raw = _pop_local_value(_local_email_changes, key)
    return _decode_json_payload(local_raw if isinstance(local_raw, str) else None)


async def requeue_email_change_attempt(
    client: redis.Redis | None,
    user_id: int,
    payload: dict[str, Any],
) -> bool:
    """Re-encola el reto de cambio de correo tras código inválido si quedan intentos y TTL."""
    return await _requeue_json_attempt(
        client, _local_email_changes, build_email_change_key(user_id), payload, EMAIL_CHANGE_MAX_ATTEMPTS
    )


def build_session_idle_key(sid: str) -> str:
    return f"session_idle:{sid.strip()}"


async def initialize_session_idle(
    client: redis.Redis | None,
    sid: str,
    ttl_seconds: int,
) -> None:
    """Inicializa la ventana deslizante de inactividad session_idle:{sid} en KeyDB."""
    clean_sid = sid.strip()
    if not clean_sid:
        return
    bounded_ttl = max(60, int(ttl_seconds))
    now_ts = int(time.time())
    key = build_session_idle_key(clean_sid)
    if not await _redis_set_ex(client, key, str(now_ts), bounded_ttl):
        _store_local_value(_local_session_idle, key, now_ts, bounded_ttl)


def _parse_str_ts(raw: str | bytes) -> int | None:
    text = raw.decode("utf-8", errors="ignore") if isinstance(raw, bytes) else raw
    clean = text.strip()
    return int(clean) if clean.isascii() and clean.isdigit() else None


def _parse_int_ts(raw: Any) -> int | None:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return int(raw)
    if isinstance(raw, (bytes, str)):
        return _parse_str_ts(raw)
    return None


async def _touch_redis_session_idle(
    client: redis.Redis,
    key: str,
    bounded_ttl: int,
    *,
    force_refresh: bool,
) -> bool:
    raw = await client.get(key)
    last_ts = _parse_int_ts(raw)
    if last_ts is None:
        return False
    now_ts = int(time.time())
    if force_refresh or (now_ts - last_ts) >= SESSION_IDLE_THROTTLE_SECONDS:
        await client.set(key, str(now_ts), ex=bounded_ttl)
    return True


def _touch_local_session_idle(key: str, bounded_ttl: int, *, force_refresh: bool) -> bool:
    last_ts = _get_local_value(_local_session_idle, key)
    if not isinstance(last_ts, int):
        return False
    now_ts = int(time.time())
    if force_refresh or (now_ts - last_ts) >= SESSION_IDLE_THROTTLE_SECONDS:
        _store_local_value(_local_session_idle, key, now_ts, bounded_ttl)
    return True


async def _try_touch_redis_idle(
    client: redis.Redis | None,
    key: str,
    bounded_ttl: int,
    *,
    force_refresh: bool,
) -> bool | None:
    if client is None:
        raise_if_prod()
        return None
    try:
        return await _touch_redis_session_idle(client, key, bounded_ttl, force_refresh=force_refresh)
    except Exception as exc:
        raise_if_prod(exc)
        return None


async def touch_or_check_session_idle(
    client: redis.Redis | None,
    sid: str,
    ttl_seconds: int,
    *,
    force_refresh: bool = False,
) -> bool:
    """Valida vigencia de session_idle:{sid} y refresca TTL con throttle 30s (o forzado en keepalive)."""
    clean_sid = sid.strip()
    if not clean_sid:
        return True
    bounded_ttl = max(60, int(ttl_seconds))
    key = build_session_idle_key(clean_sid)
    redis_res = await _try_touch_redis_idle(client, key, bounded_ttl, force_refresh=force_refresh)
    if redis_res is not None:
        return redis_res
    return _touch_local_session_idle(key, bounded_ttl, force_refresh=force_refresh)


async def _try_read_redis_idle_active(client: redis.Redis | None, key: str) -> bool | None:
    if client is None:
        raise_if_prod()
        return None
    try:
        raw = await client.get(key)
        return _parse_int_ts(raw) is not None
    except Exception as exc:
        raise_if_prod(exc)
        return None


async def is_session_idle_expired(client: redis.Redis | None, sid: str) -> bool:
    """Verifica de forma pasiva (solo lectura, sin extender TTL) si session_idle:{sid} expiró."""
    clean_sid = sid.strip()
    if not clean_sid:
        return False
    key = build_session_idle_key(clean_sid)
    redis_active = await _try_read_redis_idle_active(client, key)
    if redis_active is not None:
        return not redis_active
    return not isinstance(_get_local_value(_local_session_idle, key), int)


async def clear_session_idle(client: redis.Redis | None, sid: str) -> None:
    """Elimina la marca de inactividad session_idle:{sid} al cerrar sesión."""
    clean_sid = sid.strip()
    if not clean_sid:
        return
    key = build_session_idle_key(clean_sid)
    _local_session_idle.pop(key, None)
    if client is None:
        raise_if_prod()
        return
    try:
        if hasattr(client, "delete"):
            await client.delete(key)
    except Exception as exc:
        raise_if_prod(exc)
