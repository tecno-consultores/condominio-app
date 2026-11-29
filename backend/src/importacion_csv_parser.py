# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Utilidades de parseo CSV seguro, Anti-CSV-Injection y generación CSPRNG de claves temporales."""

from __future__ import annotations

import csv
import io
import re
import secrets
import string
from email.parser import BytesParser
from email.policy import default as default_email_policy
from typing import Any

from fastapi import HTTPException, Request, status

from src.security import read_uploaded_file_safely

MAX_CSV_BYTES = 2 * 1024 * 1024
MAX_USUARIOS_CSV_ROWS = 500
MAX_UNIDADES_CSV_ROWS = 1_000
TEMP_PASSWORD_LENGTH = 14

ROLES_PERMITIDOS_ALTA: frozenset[str] = frozenset(
    {"PROPIETARIO", "INQUILINO", "CONSERJE", "VOCERO", "TESORERO", "SECRETARIO", "VICEPRESIDENTE", "PRESIDENTE"}
)
TIPOS_ESTRUCTURA_VALIDOS: frozenset[str] = frozenset({"TORRE", "BLOQUE", "MANZANA", "CALLE"})
TIPOS_ESTACIONAMIENTO_VALIDOS: frozenset[str] = frozenset({"TECHADO", "DESCUBIERTO", "MOTO", "VISITANTE"})
TIPOS_OCUPANTE_VALIDOS: frozenset[str] = frozenset({"PROPIETARIO", "INQUILINO"})
CSV_FORMULA_PREFIXES: tuple[str, ...] = ("=", "+", "-", "@", "\t", "\r")

COLUMNAS_USUARIOS_REQUERIDAS: tuple[str, ...] = ("nombre", "cedula", "correo", "telefono", "rol")
COLUMNAS_UNIDADES_REQUERIDAS: tuple[str, ...] = ("estructura_nombre", "estructura_tipo", "identificador", "alicuota")

PLANTILLA_USUARIOS_CSV = (
    "nombre,cedula,correo,telefono,rol,unidad_identificador,tipo_ocupante,puede_votar_asamblea,password_temporal\n"
    "Ana Propietaria,V-12345678,ana.propietaria@condominio.test,+584141234567,PROPIETARIO,A-101,PROPIETARIO,true,\n"
    "Luis Conserje,V-23456789,luis.conserje@condominio.test,+584149876543,CONSERJE,,,,\n"
)

PLANTILLA_UNIDADES_CSV = (
    "estructura_nombre,estructura_tipo,identificador,alicuota,cuota_fija_usd,"
    "estacionamiento_codigos,estacionamiento_ubicacion,estacionamiento_tipo,"
    "estacionamiento_alicuota,estacionamiento_tarifa_usd,maletero_codigo\n"
    "Torre Norte,TORRE,A-101,5.0000,45.00,E-01|E-02,Sotano 1,TECHADO,0.2500,5.00,M-01\n"
    "Torre Norte,TORRE,A-102,5.0000,,E-03,Sotano 1,DESCUBIERTO,0.0000,0.00,\n"
)

_TELEFONO_E164_RE = re.compile(r"^\+\d[\d\s\-()]{4,28}$")
_SIMBOLOS_ESPECIALES_ALFABETO = "!@#$%^&*-_"


class _CsvStreamReader:
    """Adaptador de lectura acotada por streaming sobre Starlette request.stream()."""

    def __init__(self, request: Request) -> None:
        self._iterator = request.stream()

    async def read(self, size: int = -1) -> bytes:
        del size
        while True:
            try:
                chunk = await anext(self._iterator)
            except StopAsyncIteration:
                return b""
            if chunk:
                return chunk


def neutralizar_celda_csv_entrada(valor: str, *, es_telefono: bool = False) -> str:
    """Elimina prefijos peligrosos de CSV Injection preservando teléfonos E.164 válidos."""
    limpio = valor.replace("\x00", "").strip()
    if not limpio:
        return ""
    if es_telefono and _TELEFONO_E164_RE.match(limpio):
        return limpio
    return limpio.lstrip("=+-@\t\r").strip()


def escapar_celda_csv_salida(valor: str) -> str:
    """Neutraliza cualquier celda exportada a CSV que inicie con caracteres de fórmula."""
    limpio = valor.replace("\r", " ").replace("\n", " ")
    if limpio.startswith(CSV_FORMULA_PREFIXES):
        return f"'{limpio}"
    return limpio


def generar_password_temporal_segura(longitud: int = TEMP_PASSWORD_LENGTH) -> str:
    """Genera una contraseña temporal criptográficamente aleatoria de al menos 12 caracteres."""
    largo = max(12, int(longitud))
    obligatorios = [
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.digits),
        secrets.choice(_SIMBOLOS_ESPECIALES_ALFABETO),
    ]
    alfabeto = string.ascii_letters + string.digits + _SIMBOLOS_ESPECIALES_ALFABETO
    restantes = [secrets.choice(alfabeto) for _ in range(largo - len(obligatorios))]
    caracteres = obligatorios + restantes
    secrets.SystemRandom().shuffle(caracteres)
    return "".join(caracteres)


def detectar_delimitador_csv(cabecera: str) -> str:
    """Detecta automáticamente delimitador punto y coma o coma en la línea de cabecera."""
    return ";" if cabecera.count(";") > cabecera.count(",") else ","


def _buscar_parte_csv(msg: Any) -> bytes | None:
    for part in msg.iter_parts():
        disp_name = part.get_param("name", header="Content-Disposition")
        if part.get_filename() or disp_name in {"archivo", "file"}:
            payload = part.get_payload(decode=True)
            if isinstance(payload, bytes):
                return payload
    return None


def _extraer_archivo_multipart_csv(content_type: str, raw_body: bytes) -> bytes:
    envelope = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1", "ignore") + raw_body
    msg = BytesParser(policy=default_email_policy).parsebytes(envelope)
    if not msg.is_multipart():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cuerpo multipart/form-data inválido.")
    contenido = _buscar_parte_csv(msg)
    if contenido is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se encontró el archivo CSV en la carga multipart/form-data.",
        )
    return contenido


async def extraer_bytes_csv_request(request: Request) -> bytes:
    """Lee el cuerpo CSV (multipart o binario directo) aplicando cuota estricta <= 2 MB."""
    raw_body = await read_uploaded_file_safely(_CsvStreamReader(request), max_bytes=MAX_CSV_BYTES)
    content_type = request.headers.get("content-type", "")
    if content_type.lower().startswith("multipart/form-data"):
        return _extraer_archivo_multipart_csv(content_type, raw_body)
    return raw_body


def _decodificar_texto_csv(raw_bytes: bytes) -> str:
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El archivo CSV está vacío.")
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="El archivo CSV excede el límite máximo permitido de 2 MB.",
        )
    try:
        return raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El archivo CSV debe estar codificado en UTF-8 válido.",
        ) from exc


def _normalizar_fila_dict(raw_row: dict[str | None, Any]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for key, value in raw_row.items():
        if key is None:
            continue
        clean_key = key.strip().lower()
        normalized[clean_key] = "" if value is None else str(value).strip()
    return normalized


def _extraer_nombres_columnas(fieldnames: list[str] | None) -> set[str]:
    presentes: set[str] = set()
    for name in fieldnames or []:
        if name:
            presentes.add(name.strip().lower())
    return presentes


def _validar_columnas_csv(fieldnames: list[str] | None, columnas_requeridas: tuple[str, ...]) -> None:
    presentes = _extraer_nombres_columnas(fieldnames)
    faltantes = [col for col in columnas_requeridas if col not in presentes]
    if faltantes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Faltan columnas obligatorias en el CSV: {', '.join(faltantes)}.",
        )


def _extraer_filas_dict_csv(reader: csv.DictReader[str]) -> list[tuple[int, dict[str, str]]]:
    filas: list[tuple[int, dict[str, str]]] = []
    for idx, raw_row in enumerate(reader, start=2):
        fila_norm = _normalizar_fila_dict(raw_row)
        if any(fila_norm.values()):
            filas.append((idx, fila_norm))
    return filas


def _primera_linea_no_vacia(texto: str) -> str:
    for line in texto.splitlines():
        if line.strip():
            return line
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El archivo CSV está vacío.")


def parsear_csv_bytes(
    raw_bytes: bytes,
    *,
    max_rows: int,
    columnas_requeridas: tuple[str, ...],
) -> list[tuple[int, dict[str, str]]]:
    """Decodifica UTF-8/BOM, detecta delimitador, valida columnas y acota el número de filas."""
    texto = _decodificar_texto_csv(raw_bytes)
    cabecera = _primera_linea_no_vacia(texto)
    reader = csv.DictReader(io.StringIO(texto), delimiter=detectar_delimitador_csv(cabecera))
    _validar_columnas_csv(list(reader.fieldnames or []), columnas_requeridas)
    filas = _extraer_filas_dict_csv(reader)
    if not filas:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="El archivo CSV no contiene filas de datos."
        )
    if len(filas) > max_rows:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"El archivo CSV excede el límite máximo de {max_rows} filas.",
        )
    return filas
