# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Motor criptográfico 2FA TOTP RFC 6238 en stdlib y bóveda AES-256-GCM con HKDF-SHA256 (Hito 30)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from typing import Any
from urllib.parse import quote

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.security import derive_subkey

TOTP_PERIOD_SECONDS = 30
TOTP_DIGITS = 6
TOTP_WINDOW_STEPS = 1
TOTP_SECRET_BYTES = 20
AES_GCM_NONCE_BYTES = 12
AES_GCM_TAG_BYTES = 16
RECOVERY_CODES_DEFAULT_COUNT = 8
_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _zeroize_bytearray(buf: bytearray) -> None:
    for idx in range(len(buf)):
        buf[idx] = 0


def derive_totp_aes_key(master_secret: str | None = None) -> bytes:
    """Deriva la subclave AES-256 (32 bytes) desde HKDF-SHA256 para cifrar secretos TOTP."""
    return bytes.fromhex(derive_subkey("totp-vault-aes-gcm", master_secret=master_secret))


def build_totp_aad(condominio_id: int, usuario_id: int) -> bytes:
    """Construye los datos autenticados asociados (AAD) por condominio y usuario."""
    return f"{int(condominio_id)}:{int(usuario_id)}:totp-secret-v1".encode("utf-8")


def encrypt_totp_secret(
    secret_b32: str,
    *,
    condominio_id: int,
    usuario_id: int,
    master_secret: str | None = None,
) -> tuple[bytes, bytes, bytes]:
    """Cifra un secreto TOTP en Base32 con AES-256-GCM y retorna (ciphertext, iv, tag)."""
    clean_secret = secret_b32.strip().upper()
    if not clean_secret:
        raise ValueError("El secreto TOTP no puede estar vacío.")
    key_buf = bytearray(derive_totp_aes_key(master_secret=master_secret))
    plain_buf = bytearray(clean_secret.encode("utf-8"))
    try:
        iv = secrets.token_bytes(AES_GCM_NONCE_BYTES)
        aad = build_totp_aad(condominio_id, usuario_id)
        encrypted = AESGCM(bytes(key_buf)).encrypt(iv, bytes(plain_buf), aad)
        return encrypted[:-AES_GCM_TAG_BYTES], iv, encrypted[-AES_GCM_TAG_BYTES:]
    finally:
        _zeroize_bytearray(key_buf)
        _zeroize_bytearray(plain_buf)


def decrypt_totp_secret(
    ciphertext: bytes,
    iv: bytes,
    tag: bytes,
    *,
    condominio_id: int,
    usuario_id: int,
    master_secret: str | None = None,
) -> str:
    """Descifra y autentica un secreto TOTP AES-256-GCM verificando AAD y etiqueta."""
    if len(iv) != AES_GCM_NONCE_BYTES or len(tag) != AES_GCM_TAG_BYTES or not ciphertext:
        raise ValueError("Material cifrado TOTP inválido o corrupto.")
    key_buf = bytearray(derive_totp_aes_key(master_secret=master_secret))
    plain_buf = bytearray()
    try:
        aad = build_totp_aad(condominio_id, usuario_id)
        raw_plain = AESGCM(bytes(key_buf)).decrypt(iv, ciphertext + tag, aad)
        plain_buf = bytearray(raw_plain)
        return plain_buf.decode("utf-8")
    except InvalidTag as exc:
        raise ValueError("No se pudo autenticar el secreto TOTP cifrado.") from exc
    finally:
        _zeroize_bytearray(key_buf)
        _zeroize_bytearray(plain_buf)


def generate_totp_secret() -> str:
    """Genera un secreto TOTP CSPRNG de 160 bits codificado en Base32 sin relleno."""
    return base64.b32encode(secrets.token_bytes(TOTP_SECRET_BYTES)).decode("ascii").rstrip("=")


def _decode_base32_secret(secret_b32: str) -> bytes:
    cleaned = secret_b32.strip().replace(" ", "").upper()
    if not cleaned:
        raise ValueError("Secreto TOTP Base32 vacío.")
    padding = (-len(cleaned)) % 8
    try:
        return base64.b32decode(cleaned + ("=" * padding), casefold=True)
    except ValueError as exc:
        raise ValueError("Secreto TOTP Base32 inválido.") from exc


def _compute_hotp_code(key_bytes: bytes, counter: int, digits: int = TOTP_DIGITS) -> str:
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key_bytes, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10**digits)).zfill(digits)


def compute_totp_code(
    secret_b32: str,
    *,
    timestamp: int | None = None,
    step: int = TOTP_PERIOD_SECONDS,
    digits: int = TOTP_DIGITS,
) -> str:
    """Calcula el código TOTP RFC 6238 (HMAC-SHA1, paso 30s, 6 dígitos)."""
    now_ts = int(time.time()) if timestamp is None else int(timestamp)
    counter = now_ts // max(1, int(step))
    return _compute_hotp_code(_decode_base32_secret(secret_b32), counter, digits=digits)


def _is_valid_totp_digits(clean_code: str) -> bool:
    return len(clean_code) == TOTP_DIGITS and clean_code.isascii() and clean_code.isdigit()


def _try_decode_base32(secret_b32: str) -> bytes | None:
    try:
        return _decode_base32_secret(secret_b32)
    except ValueError:
        return None


def _match_totp_window(key_bytes: bytes, clean_code: str, base_counter: int, window: int) -> bool:
    matched = False
    for delta in range(-window, window + 1):
        candidate_counter = base_counter + delta
        if candidate_counter >= 0:
            expected = _compute_hotp_code(key_bytes, candidate_counter, digits=TOTP_DIGITS)
            matched = matched or hmac.compare_digest(clean_code, expected)
    return matched


def verify_totp_code(
    secret_b32: str,
    code: str,
    *,
    timestamp: int | None = None,
    window: int = TOTP_WINDOW_STEPS,
    step: int = TOTP_PERIOD_SECONDS,
) -> bool:
    """Verifica un código TOTP de 6 dígitos en tiempo constante tolerando ±window pasos."""
    clean_code = code.strip().replace(" ", "")
    if not _is_valid_totp_digits(clean_code):
        return False
    key_bytes = _try_decode_base32(secret_b32)
    if key_bytes is None:
        return False
    now_ts = int(time.time()) if timestamp is None else int(timestamp)
    base_counter = now_ts // max(1, int(step))
    return _match_totp_window(key_bytes, clean_code, base_counter, window)


def build_otpauth_uri(correo: str, secret_b32: str, issuer: str = "Condominio App") -> str:
    """Construye una URI otpauth:// estándar para aplicaciones autenticadoras (RFC 6238)."""
    label = f"{quote(issuer)}:{quote(correo.strip().lower())}"
    params = f"secret={secret_b32.strip().upper()}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"
    return f"otpauth://totp/{label}?{params}"


def _normalize_recovery_code(raw: str) -> str:
    return raw.strip().replace("-", "").replace(" ", "").upper()


def _hash_recovery_code(code: str, master_secret: str | None = None) -> str:
    key = derive_subkey("totp-recovery-hmac", master_secret=master_secret).encode("utf-8")
    normalized = _normalize_recovery_code(code).encode("utf-8")
    return hmac.new(key, normalized, hashlib.sha256).hexdigest()


def _generate_single_recovery_code() -> str:
    part_a = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(4))
    part_b = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(4))
    return f"{part_a}-{part_b}"


def generate_recovery_codes(
    count: int = RECOVERY_CODES_DEFAULT_COUNT,
    *,
    master_secret: str | None = None,
) -> tuple[list[str], str]:
    """Genera códigos de recuperación de un solo uso y su lista JSON de digests HMAC-SHA256."""
    plain_codes = [_generate_single_recovery_code() for _ in range(max(1, int(count)))]
    hashes = [_hash_recovery_code(code, master_secret=master_secret) for code in plain_codes]
    return plain_codes, json.dumps(hashes, separators=(",", ":"))


def _load_json_list(hashes_json: str | None) -> list[Any]:
    if not hashes_json:
        return []
    try:
        parsed = json.loads(hashes_json)
    except (ValueError, TypeError):
        return []
    return parsed if isinstance(parsed, list) else []


def _parse_recovery_hashes(hashes_json: str | None) -> list[str]:
    return [item for item in _load_json_list(hashes_json) if isinstance(item, str) and bool(item)]


def count_remaining_recovery_codes(hashes_json: str | None) -> int:
    """Retorna cuántos códigos de recuperación vigentes conserva el usuario."""
    return len(_parse_recovery_hashes(hashes_json))


def _find_matching_hash_index(hashes: list[str], candidate_digest: str) -> int:
    matched_idx = -1
    for idx, stored in enumerate(hashes):
        if hmac.compare_digest(candidate_digest, stored):
            matched_idx = idx
    return matched_idx


def consume_recovery_code(
    hashes_json: str | None,
    candidate: str,
    *,
    master_secret: str | None = None,
) -> tuple[bool, str]:
    """Valida y quema en tiempo constante un código de recuperación de un solo uso."""
    normalized = _normalize_recovery_code(candidate)
    if len(normalized) < 8:
        return False, hashes_json or "[]"
    hashes = _parse_recovery_hashes(hashes_json)
    matched_idx = _find_matching_hash_index(hashes, _hash_recovery_code(normalized, master_secret=master_secret))
    if matched_idx < 0:
        return False, json.dumps(hashes, separators=(",", ":"))
    remaining = list(hashes)
    remaining.pop(matched_idx)
    return True, json.dumps(remaining, separators=(",", ":"))
