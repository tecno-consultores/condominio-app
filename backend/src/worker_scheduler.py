"""Colas KeyDB confiables (BLMOVE/DLQ) y scheduler de tareas LPH por frecuencia (Hito 21)."""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import date
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from src.database import DEFAULT_CONDOMINIO_ID, bind_rls_tenant
from src.models import PlantillaTarea, TareaDiaria

logger = logging.getLogger(__name__)

_NOTIFICATIONS_QUEUE = "queue:notifications"
_NOTIFICATIONS_PROCESSING = "queue:notifications:processing"
_NOTIFICATIONS_DLQ = "queue:notifications:dlq"
_MEDIA_QUEUE = "queue:media:avif"
_MEDIA_PROCESSING = "queue:media:avif:processing"
_MEDIA_DLQ = "queue:media:avif:dlq"
MAX_DLQ_ITEMS = 1000


def _limpiar_nombre_archivo(raw: Any) -> str:
    crudo = str(raw).replace("\\", "/").strip() if raw is not None else ""
    nombre = Path(crudo).name if crudo else ""
    return nombre or "documento.pdf"


def _limpiar_tipo_mime(raw: Any, defecto: str) -> str:
    texto = str(raw).strip() if raw is not None else ""
    return texto or defecto


def _sanitize_header_text(valor: str) -> str:
    return valor.replace("\r", " ").replace("\n", " ").strip()


def construir_adjunto_pdf(filename: str, pdf_bytes: bytes) -> dict[str, str]:
    """Construye un descriptor JSON-safe de adjunto PDF en base64 para la cola SMTP."""
    return {
        "filename": _limpiar_nombre_archivo(filename),
        "maintype": "application",
        "subtype": "pdf",
        "content_base64": base64.b64encode(pdf_bytes).decode("ascii"),
    }


def _extraer_base64_adjunto(item: dict[str, Any]) -> str:
    contenido_raw = item.get("content_bytes")
    if isinstance(contenido_raw, (bytes, bytearray)):
        return base64.b64encode(bytes(contenido_raw)).decode("ascii")
    raw_b64 = item.get("content_base64")
    b64 = raw_b64.strip() if isinstance(raw_b64, str) else ""
    if not b64:
        raise ValueError("Adjunto de correo sin contenido.")
    return b64


def _normalizar_adjunto_individual(item: dict[str, Any]) -> dict[str, str]:
    return {
        "filename": _limpiar_nombre_archivo(item.get("filename")),
        "maintype": _limpiar_tipo_mime(item.get("maintype"), "application"),
        "subtype": _limpiar_tipo_mime(item.get("subtype"), "pdf"),
        "content_base64": _extraer_base64_adjunto(item),
    }


def _normalizar_adjuntos_evento(adjuntos: Sequence[dict[str, Any]] | None) -> list[dict[str, str]]:
    if not adjuntos:
        return []
    return [_normalizar_adjunto_individual(item) for item in adjuntos]


def _extraer_datos_adjunto(item: Any) -> tuple[bytes, str, str, str]:
    if not isinstance(item, dict):
        raise ValueError("Adjunto de correo inválido.")
    raw_b64 = item.get("content_base64")
    if not isinstance(raw_b64, str) or not raw_b64.strip():
        raise ValueError("Adjunto de correo sin contenido base64 válido.")
    raw_bytes = base64.b64decode(raw_b64.strip(), validate=True)
    filename = _sanitize_header_text(_limpiar_nombre_archivo(item.get("filename")))
    maintype = _sanitize_header_text(_limpiar_tipo_mime(item.get("maintype"), "application"))
    subtype = _sanitize_header_text(_limpiar_tipo_mime(item.get("subtype"), "pdf"))
    return raw_bytes, maintype, subtype, filename


def adjuntar_archivos_correo(msg: EmailMessage, evento: dict[str, Any]) -> None:
    """Decodifica y adjunta archivos MIME al EmailMessage validando base64 y cabeceras."""
    adjuntos = evento.get("adjuntos")
    if adjuntos is None:
        return
    if not isinstance(adjuntos, list):
        raise ValueError("El campo adjuntos del correo debe ser una lista.")
    for item in adjuntos:
        raw_bytes, maintype, subtype, filename = _extraer_datos_adjunto(item)
        msg.add_attachment(raw_bytes, maintype=maintype, subtype=subtype, filename=filename)


async def _publicar_evento_notificacion(redis_client: Any, evento: dict[str, Any]) -> None:
    if redis_client is None or not hasattr(redis_client, "rpush"):
        return
    try:
        await redis_client.rpush(_NOTIFICATIONS_QUEUE, json.dumps(evento))
    except (RedisError, OSError) as exc:
        logger.warning("No se pudo encolar notificación en KeyDB: %s", exc)


async def encolar_notificacion_correo(
    destinatarios: list[str],
    asunto: str,
    cuerpo: str,
    redis_client: Any | None = None,
    adjuntos: Sequence[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Encola una tarea asíncrona de notificación por correo en KeyDB/Redis."""
    if not destinatarios:
        raise ValueError("Debe especificar al menos un destinatario.")
    evento: dict[str, Any] = {
        "tipo": "EMAIL_NOTIFICATION",
        "destinatarios": destinatarios,
        "asunto": asunto,
        "cuerpo": cuerpo,
    }
    adjuntos_norm = _normalizar_adjuntos_evento(adjuntos)
    if adjuntos_norm:
        evento["adjuntos"] = adjuntos_norm
    await _publicar_evento_notificacion(redis_client, evento)
    return evento


async def encolar_tarea_media(
    redis_client: Any,
    contenido: bytes,
    prefijo: str,
    mime_origen: str,
    objeto_key: str,
) -> dict[str, Any]:
    """Encola una evidencia binaria en la cola de procesamiento AVIF/MinIO del worker."""
    evento: dict[str, Any] = {
        "tipo": "MEDIA_UPLOAD",
        "prefijo": prefijo,
        "mime_origen": mime_origen,
        "objeto_key": objeto_key,
        "content_base64": base64.b64encode(contenido).decode("ascii"),
        "intentos": 0,
    }
    await redis_client.rpush(_MEDIA_QUEUE, json.dumps(evento))
    return evento


def _clave_unica(_fecha: date, fechas_previas: set[date]) -> bool:
    return len(fechas_previas) == 0


def _debe_generar_semanal(fecha: date, fechas_previas: set[date]) -> bool:
    semana_obj = fecha.isocalendar()[:2]
    return all(f.isocalendar()[:2] != semana_obj for f in fechas_previas)


def _debe_generar_mensual(fecha: date, fechas_previas: set[date]) -> bool:
    mes_obj = (fecha.year, fecha.month)
    return all((f.year, f.month) != mes_obj for f in fechas_previas)


def _debe_generar_diaria(fecha: date, fechas_previas: set[date]) -> bool:
    return fecha not in fechas_previas


_REGLAS_FRECUENCIA: dict[str, Callable[[date, set[date]], bool]] = {
    "UNICA": _clave_unica,
    "SEMANAL": _debe_generar_semanal,
    "MENSUAL": _debe_generar_mensual,
}


def debe_generar_por_frecuencia(frecuencia: str, fecha: date, fechas_previas: set[date]) -> bool:
    """Evalúa si corresponde generar una TareaDiaria para una plantilla según su frecuencia."""
    freq = (frecuencia or "DIARIA").strip().upper()
    regla = _REGLAS_FRECUENCIA.get(freq, _debe_generar_diaria)
    return regla(fecha, fechas_previas)


def _mapear_fechas_previas(tareas: Sequence[TareaDiaria], fecha_fallback: date) -> dict[int, set[date]]:
    fechas_por_plantilla: dict[int, set[date]] = {}
    for tarea in tareas:
        if tarea.plantilla_id is not None:
            fechas_por_plantilla.setdefault(int(tarea.plantilla_id), set()).add(tarea.fecha or fecha_fallback)
    return fechas_por_plantilla


def _agregar_tareas_desde_plantillas(
    db: AsyncSession,
    plantillas: Sequence[PlantillaTarea],
    fechas_por_plantilla: dict[int, set[date]],
    fecha: date,
) -> int:
    creadas = 0
    for plantilla in plantillas:
        previas = fechas_por_plantilla.get(int(plantilla.id), set())
        if not debe_generar_por_frecuencia(str(getattr(plantilla, "frecuencia", None) or "DIARIA"), fecha, previas):
            continue
        db.add(
            TareaDiaria(
                condominio_id=getattr(plantilla, "condominio_id", 1) or 1,
                plantilla_id=plantilla.id,
                incidencia_id=None,
                titulo=plantilla.titulo,
                area=plantilla.area,
                fecha=fecha,
                completada=False,
            )
        )
        creadas += 1
    return creadas


async def generar_tareas_diarias_desde_plantillas(
    db: AsyncSession,
    fecha_objetivo: date | None = None,
    condominio_id: int = DEFAULT_CONDOMINIO_ID,
) -> int:
    """Cronjob idempotente que genera las tareas del conserje respetando la frecuencia de cada plantilla."""
    await bind_rls_tenant(db, condominio_id)
    fecha = fecha_objetivo or date.today()
    res_plantillas = await db.execute(
        select(PlantillaTarea).where(
            PlantillaTarea.condominio_id == condominio_id,
            PlantillaTarea.activa.is_(True),
        )
    )
    plantillas = list(res_plantillas.scalars().all())
    if not plantillas:
        return 0

    res_existentes = await db.execute(
        select(TareaDiaria).where(
            TareaDiaria.condominio_id == condominio_id,
            TareaDiaria.plantilla_id.is_not(None),
            TareaDiaria.fecha <= fecha,
        )
    )
    fechas_por_plantilla = _mapear_fechas_previas(list(res_existentes.scalars().all()), fecha)
    creadas = _agregar_tareas_desde_plantillas(db, plantillas, fechas_por_plantilla, fecha)

    if creadas > 0:
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            return 0
    return creadas


async def enviar_a_dlq_acotado(redis_client: Any, dlq_queue: str, raw_payload: str) -> None:
    """Empuja un mensaje irrecuperable a DLQ acotándola al máximo de MAX_DLQ_ITEMS."""
    if hasattr(redis_client, "rpush"):
        await redis_client.rpush(dlq_queue, raw_payload)
    if hasattr(redis_client, "ltrim"):
        await redis_client.ltrim(dlq_queue, -MAX_DLQ_ITEMS, -1)


async def reencolar_o_dlq(
    redis_client: Any,
    evento: dict[str, Any],
    error: str,
    max_retries: int,
    *,
    queue: str = _NOTIFICATIONS_QUEUE,
    dlq_queue: str = _NOTIFICATIONS_DLQ,
) -> None:
    """Reencola con conteo de intentos o mueve a DLQ al alcanzar max_retries."""
    intentos = int(evento.get("intentos", 0)) + 1
    actualizado = dict(evento)
    actualizado["intentos"] = intentos
    actualizado["ultimo_error"] = error
    encoded = json.dumps(actualizado)
    if intentos < max_retries:
        if hasattr(redis_client, "rpush"):
            await redis_client.rpush(queue, encoded)
        return
    await enviar_a_dlq_acotado(redis_client, dlq_queue, encoded)


def decodificar_json_objeto(raw_payload: str) -> dict[str, Any] | None:
    """Decodifica un payload JSON exigiendo que represente un objeto dict."""
    try:
        evento = json.loads(raw_payload)
    except json.JSONDecodeError:
        return None
    if not isinstance(evento, dict):
        return None
    return evento


async def consumir_cola_tick(
    redis_client: Any,
    queues: tuple[str, str],
    timeout_seconds: int,
    processor: Callable[[str], Awaitable[bool]],
) -> None:
    """Extrae un ítem con BLMOVE hacia :processing, lo procesa y limpia con LREM al finalizar."""
    src_queue, processing_queue = queues
    raw_item = await redis_client.blmove(src_queue, processing_queue, timeout_seconds, "LEFT", "RIGHT")
    if raw_item is None:
        return
    payload_str = raw_item.decode("utf-8") if isinstance(raw_item, bytes) else str(raw_item)
    try:
        await processor(payload_str)
    finally:
        if hasattr(redis_client, "lrem"):
            await redis_client.lrem(processing_queue, 1, raw_item)
