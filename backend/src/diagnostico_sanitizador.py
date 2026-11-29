# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Motor puro de sanitización Zero-Leak y empaquetado .zip/.tar.gz de diagnóstico."""

from __future__ import annotations

import io
import os
import re
import tarfile
import time
import zipfile
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

FormatoPaquete = Literal["zip", "tar.gz"]

_ENV_SECRET_KEYS: tuple[str, ...] = (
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

_SENSITIVE_DICT_KEYS: frozenset[str] = frozenset(
    {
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
        "totp_secret",
        "totp_code",
        "totp_secret_ciphertext",
        "secret_manual",
        "otpauth_uri",
        "recovery_code",
        "recovery_codes",
        "codigos_recuperacion",
        "challenge_id",
    }
)

_REDACTED_SENTINELS: frozenset[str] = frozenset({"[REDACTED]", "[REDACTED_JWT]"})
_MIN_LITERAL_SECRET_LEN = 6

_SECRET_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(Bearer\s+)(?!\[REDACTED(?:_JWT)?\])[A-Za-z0-9\-._~+/]+=*"), r"\1[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"(?i)otpauth://(?!\[REDACTED\])[^\s\"'|<>]+"), "otpauth://[REDACTED]"),
    (
        re.compile(
            r"(?i)((?:Set-)?Cookie\s*:\s*)(?!\s*\[REDACTED\](?:\s*[|\r\n]|$))[^\s|\r\n][^|\r\n]*?(?=\s*(?:[|\r\n]|$))"
        ),
        r"\1[REDACTED]",
    ),
    (re.compile(r"([a-zA-Z][a-zA-Z0-9+.\-]*://[^:/@\s]*:)(?!\[REDACTED\]@)([^@\s]+)(@)"), r"\1[REDACTED]\3"),
    (
        re.compile(
            r"(?i)([?&](?:token|access_token|refresh_token|auth_token|api_key|apikey|password|secret|totp_secret|totp_code|recovery_code)=)"
            r"(?!\[REDACTED\](?:[&#\s\"'|]|$))[^&#\s\"'|]+"
        ),
        r"\1[REDACTED]",
    ),
    (
        re.compile(
            r'(?i)("(?:password|passwd|passphrase|password_hash|password_temporal|nueva_password|'
            r"password_actual|secret|secret_key|api_key|apikey|auth_token|access_token|refresh_token|"
            r"csrf_token|x-csrf-token|metrics_auth_token|private_key|minio_root_password|"
            r"keydb_password|postgres_password|postgres_app_password|smtp_password|"
            r"backup_passphrase|bootstrap_admin_password|token|totp_secret|totp_code|secret_manual|"
            r'recovery_code|challenge_id)"\s*:\s*")(?!\[REDACTED\]")[^"]+(")'
        ),
        r"\1[REDACTED]\2",
    ),
    (
        re.compile(
            r"(?i)((?:password|passwd|passphrase|password_hash|password_temporal|nueva_password|"
            r"password_actual|secret|secret_key|api_key|apikey|auth_token|access_token|refresh_token|"
            r"csrf_token|x-csrf-token|metrics_auth_token|private_key|minio_root_password|"
            r"keydb_password|postgres_password|postgres_app_password|smtp_password|"
            r"backup_passphrase|bootstrap_admin_password|totp_secret|totp_code|secret_manual|"
            r"recovery_code|challenge_id)\s*[=:]\s*)"
            r"(?!\[REDACTED\](?:[\s,;\"'|&#]|$))[^\s,;\"'|&#]+"
        ),
        r"\1[REDACTED]",
    ),
)


def _agregar_secreto_si_valido(valores: list[str], candidato: str) -> None:
    limpio = candidato.strip()
    if len(limpio) >= _MIN_LITERAL_SECRET_LEN and limpio not in valores:
        valores.append(limpio)


def _extraer_passwords_url(valor: str) -> tuple[str, ...]:
    if "://" not in valor:
        return ()
    try:
        parsed = urlsplit(valor)
    except ValueError:
        return ()
    if not parsed.password:
        return ()
    decodificado = unquote(parsed.password)
    return (parsed.password, decodificado) if decodificado != parsed.password else (parsed.password,)


def _recolectar_secretos_literales_entorno() -> tuple[str, ...]:
    """Recopila secretos activos en variables de entorno y contraseñas embebidas en DSNs."""
    valores: list[str] = []
    for nombre in _ENV_SECRET_KEYS:
        valor = os.getenv(nombre, "").strip()
        _agregar_secreto_si_valido(valores, valor)
        for pwd in _extraer_passwords_url(valor):
            _agregar_secreto_si_valido(valores, pwd)
    return tuple(valores)


def _redactar_literales(texto: str, literales: tuple[str, ...]) -> tuple[str, int]:
    """Reemplaza apariciones exactas de secretos literales de configuración por [REDACTED]."""
    sanitizado = texto
    conteo = 0
    for secreto in literales:
        if secreto in sanitizado:
            apariciones = sanitizado.count(secreto)
            sanitizado = sanitizado.replace(secreto, "[REDACTED]")
            conteo += apariciones
    return sanitizado, conteo


def _filtrar_secretos_extra(secretos_extra: tuple[str, ...]) -> tuple[str, ...]:
    """Filtra secretos adicionales que superen la longitud mínima de redacción."""
    return tuple(s for s in secretos_extra if len(s) >= _MIN_LITERAL_SECRET_LEN)


def redactar_texto_diagnostico(
    texto_crudo: str,
    *,
    secretos_extra: tuple[str, ...] = (),
) -> tuple[str, int]:
    """Expurga secretos, JWT, credenciales en URLs, cookies y claves de entorno en un texto."""
    if not texto_crudo:
        return "", 0
    sanitizado = texto_crudo
    total = 0
    for patron, reemplazo in _SECRET_REDACTION_PATTERNS:
        sanitizado, cantidad = patron.subn(reemplazo, sanitizado)
        total += cantidad
    literales = (*_recolectar_secretos_literales_entorno(), *_filtrar_secretos_extra(secretos_extra))
    sanitizado, lit_count = _redactar_literales(sanitizado, literales)
    return sanitizado, total + lit_count


def _redactar_lista_diagnostico(
    elementos: list[Any],
    *,
    secretos_extra: tuple[str, ...],
) -> tuple[list[Any], int]:
    limpios: list[Any] = []
    total = 0
    for item in elementos:
        limpio, cnt = redactar_estructura_diagnostico(item, secretos_extra=secretos_extra)
        limpios.append(limpio)
        total += cnt
    return limpios, total


def _redactar_lista_sensible(items: list[Any]) -> tuple[list[Any], int]:
    limpios: list[Any] = []
    total = 0
    for item in items:
        if isinstance(item, str) and item and item not in _REDACTED_SENTINELS:
            limpios.append("[REDACTED]")
            total += 1
        else:
            limpios.append(item)
    return limpios, total


def _redactar_valor_sensible(valor: Any) -> tuple[Any, int] | None:
    if isinstance(valor, str):
        return ("[REDACTED]", 1) if (valor and valor not in _REDACTED_SENTINELS) else (valor, 0)
    if isinstance(valor, list):
        return _redactar_lista_sensible(valor)
    return None


def _redactar_valor_dict(
    clave: str,
    valor: Any,
    *,
    secretos_extra: tuple[str, ...],
) -> tuple[Any, int]:
    if clave.lower() in _SENSITIVE_DICT_KEYS:
        redacted = _redactar_valor_sensible(valor)
        if redacted is not None:
            return redacted
    return redactar_estructura_diagnostico(valor, secretos_extra=secretos_extra)


def _redactar_dict_diagnostico(
    datos: dict[str, Any],
    *,
    secretos_extra: tuple[str, ...],
) -> tuple[dict[str, Any], int]:
    limpio: dict[str, Any] = {}
    total = 0
    for clave, valor in datos.items():
        val_limpio, cnt = _redactar_valor_dict(str(clave), valor, secretos_extra=secretos_extra)
        limpio[clave] = val_limpio
        total += cnt
    return limpio, total


def redactar_estructura_diagnostico(
    valor: Any,
    *,
    secretos_extra: tuple[str, ...] = (),
) -> tuple[Any, int]:
    """Sanitiza recursivamente cadenas y claves sensibles en estructuras JSON antes de serializarlas."""
    if isinstance(valor, str):
        return redactar_texto_diagnostico(valor, secretos_extra=secretos_extra)
    if isinstance(valor, list):
        return _redactar_lista_diagnostico(valor, secretos_extra=secretos_extra)
    if isinstance(valor, dict):
        return _redactar_dict_diagnostico(valor, secretos_extra=secretos_extra)
    return valor, 0


def sanitizar_mapa_archivos(archivos: dict[str, str]) -> tuple[dict[str, str], int]:
    """Sanitiza cada archivo del paquete de soporte acumulando el total de secretos redactados."""
    limpios: dict[str, str] = {}
    total_redactados = 0
    for ruta, contenido in archivos.items():
        texto_limpio, conteo = redactar_texto_diagnostico(contenido)
        limpios[ruta] = texto_limpio
        total_redactados += conteo
    return limpios, total_redactados


def crear_archivo_zip_bytes(archivos: dict[str, str]) -> bytes:
    """Empaqueta un diccionario de rutas y contenidos UTF-8 en un archivo .zip en memoria."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for ruta, contenido in archivos.items():
            zf.writestr(ruta, contenido.encode("utf-8"))
    return buf.getvalue()


def crear_archivo_targz_bytes(archivos: dict[str, str]) -> bytes:
    """Empaqueta un diccionario de rutas y contenidos UTF-8 en un archivo .tar.gz en memoria."""
    buf = io.BytesIO()
    ahora = int(time.time())
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for ruta, contenido in archivos.items():
            datos = contenido.encode("utf-8")
            info = tarfile.TarInfo(name=ruta)
            info.size = len(datos)
            info.mtime = ahora
            tf.addfile(info, io.BytesIO(datos))
    return buf.getvalue()


def construir_nombre_y_mime_paquete(
    formato: FormatoPaquete,
    momento: datetime | None = None,
) -> tuple[str, str]:
    """Devuelve nombre de archivo y tipo MIME correspondiente al formato solicitado."""
    marca = (momento or datetime.now(UTC)).strftime("%Y%m%d-%H%M%S")
    if formato == "tar.gz":
        return f"condominio-soporte-diagnostico-{marca}.tar.gz", "application/gzip"
    return f"condominio-soporte-diagnostico-{marca}.zip", "application/zip"
