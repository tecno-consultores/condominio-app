# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Validadores puros reutilizados por los contratos Pydantic en src.schemas."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

import email_validator
from pydantic import BaseModel

_CTRL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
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
