# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Tokens de recuperación de contraseña de único uso y epoch monotónico de sesiones en KeyDB."""

import hashlib
import secrets
import time
from typing import Any

import redis.asyncio as redis

from src.redis_idempotency import (
    MAX_LOCAL_SECURITY_ENTRIES,
    has_local_ttl,
    is_production_env,
    raise_if_prod,
    store_local_ttl,
)

PWD_RESET_TTL_SECONDS = 900
PWD_RESET_COOLDOWN_SECONDS = 60
DEFAULT_SESSION_EPOCH_TTL_SECONDS = max(7, 7) * 86_400

_LUA_INCR_EXPIRE = (
    "local c = redis.call('INCR', KEYS[1]); "
    "if c == 1 or redis.call('TTL', KEYS[1]) < 0 then "
    "redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1])) "
    "end; "
    "return c"
)
_LUA_GETDEL = "local v = redis.call('GET', KEYS[1]); if v then redis.call('DEL', KEYS[1]); end; return v"

_local_pwd_reset_tokens: dict[str, tuple[int, float]] = {}
_local_pwd_reset_cooldowns: dict[str, float] = {}
_local_user_session_epochs: dict[int, tuple[int, float]] = {}


def reset_local_reset_token_state() -> None:
    """Reinicia los mapas locales en memoria para tokens de recuperación, cooldowns y epochs."""
    _local_pwd_reset_tokens.clear()
    _local_pwd_reset_cooldowns.clear()
    _local_user_session_epochs.clear()


def hash_password_reset_token(raw_token: str) -> str:
    """Calcula el hash SHA-256 hexadecimal de un token de recuperación."""
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def build_password_reset_key(token_hash: str) -> str:
    """Construye la clave KeyDB para almacenar el hash de un token de recuperación."""
    return f"pwd_reset:{token_hash}"


def build_password_reset_cooldown_key(correo: str) -> str:
    """Construye la clave KeyDB para el enfriamiento por correo de recuperación de contraseña."""
    digest = hashlib.sha256(correo.strip().lower().encode("utf-8")).hexdigest()
    return f"pwd_reset_cooldown:{digest}"


def build_user_session_epoch_key(user_id: int) -> str:
    """Construye la clave KeyDB para el epoch monotónico de sesiones del usuario."""
    return f"user_session_epoch:{int(user_id)}"


def _purge_expired_tuple_map(store: dict[Any, tuple[int, float]], now: float) -> None:
    expired = [k for k, (_, exp) in store.items() if exp <= now]
    for k in expired:
        store.pop(k, None)


def _store_local_int_ttl(store: dict[Any, tuple[int, float]], key: Any, value: int, ttl_seconds: int) -> None:
    if is_production_env():
        return
    now = time.monotonic()
    _purge_expired_tuple_map(store, now)
    if key not in store and len(store) >= MAX_LOCAL_SECURITY_ENTRIES:
        oldest_key = min(store, key=lambda k: store[k][1])
        store.pop(oldest_key, None)
    store[key] = (value, now + max(1, int(ttl_seconds)))


def _pop_local_int_ttl(store: dict[Any, tuple[int, float]], key: Any) -> int | None:
    if is_production_env():
        return None
    entry = store.pop(key, None)
    if entry is None or entry[1] <= time.monotonic():
        return None
    return entry[0] if entry[0] > 0 else None


def _read_local_int_ttl(store: dict[Any, tuple[int, float]], key: Any) -> int:
    if is_production_env():
        return 0
    now = time.monotonic()
    entry = store.get(key)
    if entry is None:
        return 0
    if entry[1] <= now:
        store.pop(key, None)
        return 0
    return entry[0]


def _parse_positive_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        parsed = int(raw)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


async def _redis_getdel(client: redis.Redis, key: str) -> Any:
    if hasattr(client, "getdel"):
        return await client.getdel(key)
    return await client.eval(_LUA_GETDEL, 1, key)


async def acquire_password_reset_cooldown(
    client: redis.Redis | None,
    correo: str,
    ttl_seconds: int = PWD_RESET_COOLDOWN_SECONDS,
) -> bool:
    """Adquiere ventana de enfriamiento por correo (True si procede envío, False si en cooldown)."""
    clean_correo = correo.strip().lower()
    if not clean_correo:
        return False
    ttl = max(1, int(ttl_seconds))
    key = build_password_reset_cooldown_key(clean_correo)
    if client is not None:
        try:
            acquired = await client.set(key, "1", nx=True, ex=ttl)
            return bool(acquired)
        except Exception as exc:
            raise_if_prod(exc)
    else:
        raise_if_prod()
    if has_local_ttl(_local_pwd_reset_cooldowns, key):
        return False
    store_local_ttl(_local_pwd_reset_cooldowns, key, ttl)
    return True


async def create_password_reset_token(
    client: redis.Redis | None,
    user_id: int,
    ttl_seconds: int = PWD_RESET_TTL_SECONDS,
) -> str:
    """Genera un token CSPRNG >= 256 bits y almacena su hash en KeyDB con TTL <= 900s."""
    uid = int(user_id)
    ttl = min(max(1, int(ttl_seconds)), PWD_RESET_TTL_SECONDS)
    raw_token = secrets.token_urlsafe(32)
    key = build_password_reset_key(hash_password_reset_token(raw_token))
    if client is not None:
        try:
            await client.set(key, str(uid), ex=ttl)
            return raw_token
        except Exception as exc:
            raise_if_prod(exc)
    else:
        raise_if_prod()
    _store_local_int_ttl(_local_pwd_reset_tokens, key, uid, ttl)
    return raw_token


async def consume_password_reset_token(
    client: redis.Redis | None,
    raw_token: str,
) -> int | None:
    """Consume atómicamente un token de recuperación de único uso y retorna su user_id."""
    clean_token = raw_token.strip()
    if not clean_token:
        return None
    key = build_password_reset_key(hash_password_reset_token(clean_token))
    if client is not None:
        try:
            return _parse_positive_int(await _redis_getdel(client, key))
        except Exception as exc:
            raise_if_prod(exc)
    else:
        raise_if_prod()
    return _pop_local_int_ttl(_local_pwd_reset_tokens, key)


def _bump_local_session_epoch(uid: int, ttl_seconds: int) -> int:
    now = time.monotonic()
    _purge_expired_tuple_map(_local_user_session_epochs, now)
    prev = _local_user_session_epochs.get(uid)
    current = prev[0] if prev is not None and prev[1] > now else 0
    new_epoch = current + 1
    _store_local_int_ttl(_local_user_session_epochs, uid, new_epoch, ttl_seconds)
    return new_epoch


async def bump_user_session_epoch(
    client: redis.Redis | None,
    user_id: int,
    ttl_seconds: int = DEFAULT_SESSION_EPOCH_TTL_SECONDS,
) -> int:
    """Incrementa el epoch de sesión del usuario para invalidar JWT previos sin bloquear el login."""
    uid = int(user_id)
    key = build_user_session_epoch_key(uid)
    ttl = max(1, int(ttl_seconds))
    if client is not None and hasattr(client, "eval"):
        try:
            parsed = _parse_positive_int(await client.eval(_LUA_INCR_EXPIRE, 1, key, ttl))
            if parsed is not None:
                return parsed
        except Exception as exc:
            raise_if_prod(exc)
    else:
        raise_if_prod()
    return _bump_local_session_epoch(uid, ttl)


async def get_user_session_epoch(
    client: redis.Redis | None,
    user_id: int,
) -> int:
    """Obtiene el epoch de sesión vigente del usuario (0 si nunca ha rotado credenciales)."""
    uid = int(user_id)
    local_val = _read_local_int_ttl(_local_user_session_epochs, uid)
    if client is None:
        raise_if_prod()
        return local_val
    try:
        raw = await client.get(build_user_session_epoch_key(uid))
        redis_val = _parse_positive_int(raw) or 0
    except Exception as exc:
        raise_if_prod(exc)
        redis_val = 0
    return max(local_val, redis_val)
