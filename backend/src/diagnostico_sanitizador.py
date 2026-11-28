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
from typing import Literal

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

_MIN_LITERAL_SECRET_LEN = 6

_SECRET_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9\-._~+/]+=*"), r"\1[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"(?i)((?:Set-)?Cookie\s*:\s*)[^|\r\n]+"), r"\1[REDACTED]"),
    (re.compile(r"([a-zA-Z][a-zA-Z0-9+.\-]*://[^:/@\s]*:)([^@\s]+)(@)"), r"\1[REDACTED]\3"),
    (
        re.compile(
            r'(?i)("(?:password|passwd|passphrase|password_hash|password_temporal|nueva_password|'
            r"password_actual|secret|secret_key|api_key|apikey|auth_token|access_token|refresh_token|"
            r"csrf_token|x-csrf-token|metrics_auth_token|private_key|minio_root_password|"
            r"keydb_password|postgres_password|postgres_app_password|smtp_password|"
            r'backup_passphrase|bootstrap_admin_password|token)"\s*:\s*")[^"]*(")'
        ),
        r"\1[REDACTED]\2",
    ),
    (
        re.compile(
            r"(?i)((?:password|passwd|passphrase|password_hash|password_temporal|nueva_password|"
            r"password_actual|secret|secret_key|api_key|apikey|auth_token|access_token|refresh_token|"
            r"csrf_token|x-csrf-token|metrics_auth_token|private_key|minio_root_password|"
            r"keydb_password|postgres_password|postgres_app_password|smtp_password|"
            r"backup_passphrase|bootstrap_admin_password)\s*[=:]\s*)[^\s,;\"'|&]+"
        ),
        r"\1[REDACTED]",
    ),
)


def _recolectar_secretos_literales_entorno() -> tuple[str, ...]:
    """Recopila secretos activos en variables de entorno con longitud mínima segura."""
    valores: list[str] = []
    for nombre in _ENV_SECRET_KEYS:
        valor = os.getenv(nombre, "").strip()
        if len(valor) >= _MIN_LITERAL_SECRET_LEN and valor not in valores:
            valores.append(valor)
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
