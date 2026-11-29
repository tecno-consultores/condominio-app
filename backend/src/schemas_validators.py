# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Validadores puros reutilizados por los contratos Pydantic en src.schemas."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

import email_validator
from pydantic import BaseModel

_CTRL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_COORD_QUANT = Decimal("0.000001")
_ESQUEMAS_URL_PROHIBIDOS: tuple[str, ...] = ("javascript:", "data:", "vbscript:", "file:")
_PREFIJOS_URL_RELATIVA_PROHIBIDOS: tuple[str, ...] = ("//", "/\\")


@dataclass(frozen=True)
class _ReglasUrlSegura:
    """Política parametrizada de esquemas permitidos y mensajes de rechazo Anti-XSS/LFI."""

    prefijos_permitidos: tuple[str, ...]
    msg_control: str
    msg_protocolo_relativo: str
    msg_esquema_peligroso: str
    msg_prefijo_invalido: str


_REGLAS_URL_EVIDENCIA = _ReglasUrlSegura(
    prefijos_permitidos=("https://", "http://", "s3://", "/"),
    msg_control="La URL contiene caracteres de control no permitidos.",
    msg_protocolo_relativo="URL relativa al protocolo ('//') no permitida por seguridad.",
    msg_esquema_peligroso="Esquema de URL no permitido por seguridad (Anti-XSS/LFI).",
    msg_prefijo_invalido="La URL de evidencia debe iniciar con https://, http://, s3:// o ruta relativa '/'.",
)
_REGLAS_ENLACE_EXTERNO = _ReglasUrlSegura(
    prefijos_permitidos=("https://", "http://"),
    msg_control="El enlace externo contiene caracteres de control no permitidos.",
    msg_protocolo_relativo="Enlace externo peligroso rechazado por seguridad (Anti-XSS).",
    msg_esquema_peligroso="Enlace externo peligroso rechazado por seguridad (Anti-XSS).",
    msg_prefijo_invalido="El enlace externo debe iniciar con https:// o http://.",
)


def _coercer_entero_json_exacto(valor: Any) -> Any:
    """Acepta floats exactos sin fracción preservando rechazo de bool/str/fracciones."""
    if isinstance(valor, float) and math.isfinite(valor) and valor.is_integer():
        return int(valor)
    return valor


def _validar_correo(valor: str) -> str:
    """Valida el correo con reglas format: email permitiendo dominios reservados RFC 2606."""
    try:
        email_validator.validate_email(valor, check_deliverability=False, test_environment=True)
    except email_validator.EmailNotValidError as exc:
        raise ValueError(f"correo electrónico inválido: {exc}") from exc
    return valor


def _validar_url_con_reglas(limpio: str, reglas: _ReglasUrlSegura) -> str:
    """Aplica validaciones Anti-XSS/LFI y de esquema permitido sobre una URL recortada."""
    if limpio.startswith(_PREFIJOS_URL_RELATIVA_PROHIBIDOS):
        raise ValueError(reglas.msg_protocolo_relativo)
    minus = limpio.lower()
    if minus.startswith(_ESQUEMAS_URL_PROHIBIDOS):
        raise ValueError(reglas.msg_esquema_peligroso)
    if not minus.startswith(reglas.prefijos_permitidos):
        raise ValueError(reglas.msg_prefijo_invalido)
    return limpio


def _validar_url_opcional(valor: str | None, reglas: _ReglasUrlSegura) -> str | None:
    """Normaliza una URL opcional retornando None si es vacía o validándola contra la política."""
    if valor is None:
        return None
    if _CTRL_CHAR_RE.search(valor) is not None:
        raise ValueError(reglas.msg_control)
    limpio = valor.strip()
    if not limpio:
        return None
    return _validar_url_con_reglas(limpio, reglas)


def _validar_url_evidencia_segura(valor: str) -> str:
    """Bloquea esquemas peligrosos (XSS/LFI), protocol-relative '//' y caracteres de control en URLs."""
    if _CTRL_CHAR_RE.search(valor) is not None:
        raise ValueError(_REGLAS_URL_EVIDENCIA.msg_control)
    limpio = valor.strip()
    if not limpio:
        raise ValueError("La URL de evidencia no puede estar vacía.")
    return _validar_url_con_reglas(limpio, _REGLAS_URL_EVIDENCIA)


def _limpiar_texto_complemento(valor: Any) -> Any:
    """Recorta espacios en textos de complementos antes de validar longitud mínima/máxima."""
    if isinstance(valor, str):
        return valor.strip()
    return valor


def _validar_nulos_update_complemento(modelo: BaseModel, campos_no_nulos: tuple[str, ...]) -> None:
    """Rechaza asignaciones explícitas de None sobre columnas no anulables en actualizaciones."""
    for campo in campos_no_nulos:
        if campo in modelo.model_fields_set and getattr(modelo, campo) is None:
            raise ValueError(f"El campo {campo} no admite valor nulo.")


def _normalizar_tipo_estructura(valor: Any) -> Any:
    """Unifica el tipo legado EDIFICIO hacia TORRE manteniendo retrocompatibilidad API/CLI."""
    if isinstance(valor, str):
        limpio = valor.strip().upper()
        return "TORRE" if limpio == "EDIFICIO" else limpio
    return valor


def _parsear_texto_coordenada(valor: str) -> Decimal | None:
    limpio = valor.strip()
    return Decimal(limpio) if limpio else None


def _parsear_decimal_coordenada(valor: Any) -> Decimal | None:
    """Convierte una entrada escalar finita en Decimal o None si es vacía."""
    if valor is None:
        return None
    if isinstance(valor, bool):
        raise ValueError("Coordenada geográfica inválida.")
    if isinstance(valor, str):
        return _parsear_texto_coordenada(valor)
    if isinstance(valor, (int, float, Decimal)):
        return Decimal(str(valor))
    raise ValueError("Coordenada geográfica inválida.")


def _cuantizar_coordenada(dec: Decimal) -> Decimal:
    try:
        return dec.quantize(_COORD_QUANT, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError("Coordenada geográfica inválida.") from exc


def _validar_rango_coordenada(dec: Decimal, limite: Decimal | None) -> None:
    if limite is None:
        return
    if dec.copy_abs() > limite:
        raise ValueError(f"La coordenada geográfica debe estar entre -{limite} y {limite}.")


def _normalizar_coordenada(valor: Any, *, limite: Decimal | None = None) -> Decimal | None:
    """Normaliza una coordenada geográfica a precisión Decimal(9,6) validando finitud y rango previo al redondeo."""
    try:
        dec = _parsear_decimal_coordenada(valor)
    except InvalidOperation as exc:
        raise ValueError("Coordenada geográfica inválida.") from exc
    if dec is None:
        return None
    if not dec.is_finite():
        raise ValueError("La coordenada geográfica debe ser un número finito.")
    _validar_rango_coordenada(dec, limite)
    return _cuantizar_coordenada(dec)


def _normalizar_latitud(valor: Any) -> Decimal | None:
    return _normalizar_coordenada(valor, limite=Decimal("90"))


def _normalizar_longitud(valor: Any) -> Decimal | None:
    return _normalizar_coordenada(valor, limite=Decimal("180"))


def _validar_pareja_coordenadas(latitud: Decimal | None, longitud: Decimal | None) -> None:
    """Exige que latitud y longitud se suministren siempre en pareja o ambas nulas."""
    if (latitud is None) != (longitud is None):
        raise ValueError("Debe indicar tanto latitud como longitud, o dejar ambas vacías.")
