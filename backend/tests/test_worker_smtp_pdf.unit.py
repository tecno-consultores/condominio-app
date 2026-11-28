# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Pruebas unitarias y loopback SMTP para adjuntos PDF en worker_scheduler y worker."""

from __future__ import annotations

import base64
import email.parser
import email.policy
import json
import socketserver
import threading
from typing import Any
from unittest.mock import AsyncMock

import pytest

import src.worker as worker_mod
import src.worker_scheduler as scheduler_mod
from src.pdf_service import DatosReciboPdf, DatosSolvenciaPdf, generar_pdf_recibo, generar_pdf_solvencia
from src.worker import WorkerSettings


class _LoopbackSMTPHandler(socketserver.StreamRequestHandler):
    mensajes_capturados: list[str]

    def handle(self) -> None:
        self.wfile.write(b"220 loopback.local ESMTP\r\n")
        self.wfile.flush()
        leyendo_data = False
        lineas_data: list[str] = []
        while True:
            raw_line = self.rfile.readline(8192)
            if not raw_line:
                break
            linea = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
            if leyendo_data:
                if linea == ".":
                    self.mensajes_capturados.append("\r\n".join(lineas_data))
                    leyendo_data = False
                    lineas_data.clear()
                    self.wfile.write(b"250 OK\r\n")
                    self.wfile.flush()
                else:
                    lineas_data.append(linea[1:] if linea.startswith("..") else linea)
                continue
            cmd = linea.upper()
            if cmd.startswith(("EHLO", "HELO", "MAIL FROM", "RCPT TO")):
                self.wfile.write(b"250 OK\r\n")
            elif cmd == "DATA":
                leyendo_data = True
                self.wfile.write(b"354 End data with <CR><LF>.<CR><LF>\r\n")
            elif cmd == "QUIT":
                self.wfile.write(b"221 Bye\r\n")
                self.wfile.flush()
                break
            else:
                self.wfile.write(b"250 OK\r\n")
            self.wfile.flush()


class _ReusableTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True


class _QueueRedisInMemory:
    def __init__(self) -> None:
        self.lists: dict[str, list[str]] = {}

    async def rpush(self, key: str, *values: str) -> int:
        bucket = self.lists.setdefault(key, [])
        bucket.extend(values)
        return len(bucket)

    async def ltrim(self, key: str, start: int, end: int) -> bool:
        bucket = self.lists.get(key, [])
        if start < 0 and end == -1:
            self.lists[key] = bucket[start:]
        return True

    async def blmove(
        self,
        first_list: str,
        second_list: str,
        timeout: float,
        src: str,
        dest: str,
    ) -> str | None:
        del timeout, src, dest
        origen = self.lists.setdefault(first_list, [])
        if not origen:
            return None
        item = origen.pop(0)
        self.lists.setdefault(second_list, []).append(item)
        return item

    async def lrem(self, key: str, count: int, value: str) -> int:
        del count
        bucket = self.lists.setdefault(key, [])
        if value in bucket:
            bucket.remove(value)
            return 1
        return 0


def test_construir_adjunto_pdf_sanitiza_y_codifica() -> None:
    pdf_bytes = b"%PDF-1.4\nprueba"
    adj = scheduler_mod.construir_adjunto_pdf("../../rutas\\recibo_1_OFICIAL.pdf", pdf_bytes)
    assert adj == {
        "filename": "recibo_1_OFICIAL.pdf",
        "maintype": "application",
        "subtype": "pdf",
        "content_base64": base64.b64encode(pdf_bytes).decode("ascii"),
    }
    adj_vacio = scheduler_mod.construir_adjunto_pdf("   ", pdf_bytes)
    assert adj_vacio["filename"] == "documento.pdf"


async def test_encolar_notificacion_correo_con_y_sin_adjuntos() -> None:
    ev_sin = await scheduler_mod.encolar_notificacion_correo(["a@test.com"], "Hola", "Cuerpo", adjuntos=[])
    assert "adjuntos" not in ev_sin

    redis_mock = AsyncMock()
    pdf_bytes = b"%PDF-1.4\ncontenido"
    ev_bytes = await scheduler_mod.encolar_notificacion_correo(
        ["b@test.com"],
        "Recibo",
        "Adjunto",
        redis_client=redis_mock,
        adjuntos=[{"filename": "recibo.pdf", "content_bytes": pdf_bytes}],
    )
    assert len(ev_bytes["adjuntos"]) == 1
    assert ev_bytes["adjuntos"][0]["maintype"] == "application"
    assert ev_bytes["adjuntos"][0]["subtype"] == "pdf"
    assert base64.b64decode(ev_bytes["adjuntos"][0]["content_base64"]) == pdf_bytes
    redis_mock.rpush.assert_awaited_once()

    with pytest.raises(ValueError, match="sin contenido"):
        await scheduler_mod.encolar_notificacion_correo(
            ["b@test.com"],
            "Recibo",
            "Adjunto",
            adjuntos=[{"filename": "vacio.pdf", "content_base64": "  "}],
        )


def test_extraer_y_adjuntar_archivos_correo_validaciones() -> None:
    with pytest.raises(ValueError, match="inválido"):
        scheduler_mod._extraer_datos_adjunto("no-es-dict")

    with pytest.raises(ValueError, match="base64 válido"):
        scheduler_mod._extraer_datos_adjunto({"filename": "x.pdf", "content_base64": ""})

    with pytest.raises(ValueError):
        scheduler_mod._extraer_datos_adjunto({"filename": "x.pdf", "content_base64": "!!!invalido!!!"})

    raw, maintype, subtype, filename = scheduler_mod._extraer_datos_adjunto(
        {
            "filename": "dir/mal\r\nnombre.pdf",
            "maintype": "application\n",
            "subtype": "pdf\r",
            "content_base64": base64.b64encode(b"%PDF-1.4\nok").decode("ascii"),
        }
    )
    assert raw == b"%PDF-1.4\nok"
    assert maintype == "application"
    assert subtype == "pdf"
    assert "\r" not in filename and "\n" not in filename
    assert filename.endswith(".pdf")

    with pytest.raises(ValueError, match="debe ser una lista"):
        worker_mod._construir_mensaje_correo(
            {"asunto": "Test", "cuerpo": "Hola", "adjuntos": "no-lista"},
            ["dest@test.com"],
            "from@test.com",
        )


async def test_loopback_smtp_envio_recibo_y_solvencia_pdf_y_dlq() -> None:
    mensajes_capturados: list[str] = []

    class _Handler(_LoopbackSMTPHandler):
        pass

    _Handler.mensajes_capturados = mensajes_capturados
    server = _ReusableTCPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        fake_redis = _QueueRedisInMemory()
        recibo_pdf = generar_pdf_recibo(
            DatosReciboPdf(
                recibo_id=1,
                condominio_id=1,
                unidad_id=1,
                identificador_unidad="A-01",
                alicuota_aplicada="10.0000",
                periodo="2026-11",
                estado_recibo="PENDIENTE",
                bloqueado=True,
                monto_usd="100.00",
                monto_pagado_usd="0.00",
                saldo_pendiente_usd="100.00",
                credito_descontado_usd="0.00",
            )
        )
        solv_pdf = generar_pdf_solvencia(
            DatosSolvenciaPdf(
                certificado_id=2,
                condominio_id=1,
                folio="SOLV-202611-0001-FF00",
                jti="11111111-1111-4111-8111-111111111111",
                unidad_id=1,
                identificador_unidad="A-01",
                fecha_emision_iso="2026-11-24",
                fecha_vencimiento_iso="2026-11-30",
                deuda_verificada_usd="0.00",
                firma_hmac="b" * 64,
                qr_token="token-qr",
            )
        )
        assert recibo_pdf.startswith(b"%PDF-1.4")
        assert solv_pdf.startswith(b"%PDF-1.4")

        await scheduler_mod.encolar_notificacion_correo(
            ["propietario@example.com"],
            "Recibo Oficial 2026-11",
            "Adjunto su recibo oficial.",
            redis_client=fake_redis,
            adjuntos=[scheduler_mod.construir_adjunto_pdf("recibo_1_OFICIAL.pdf", recibo_pdf)],
        )
        await scheduler_mod.encolar_notificacion_correo(
            ["propietario@example.com"],
            "Certificado de Solvencia",
            "Adjunto su certificado.",
            redis_client=fake_redis,
            adjuntos=[scheduler_mod.construir_adjunto_pdf("solvencia_SOLV-202611-0001-FF00.pdf", solv_pdf)],
        )

        cfg = WorkerSettings(
            smtp_enabled=True,
            smtp_host="127.0.0.1",
            smtp_port=port,
            smtp_use_tls=False,
            smtp_from="no-reply@example.com",
            blpop_timeout_seconds=1,
            max_retries=2,
        )
        await worker_mod._consumir_cola_notificaciones_tick(fake_redis, cfg)
        await worker_mod._consumir_cola_notificaciones_tick(fake_redis, cfg)

        assert len(mensajes_capturados) == 2
        parser = email.parser.BytesParser(policy=email.policy.default)

        msg_1 = parser.parsebytes(mensajes_capturados[0].encode("utf-8"))
        assert msg_1["Subject"] == "Recibo Oficial 2026-11"
        assert msg_1["To"] == "propietario@example.com"
        atts_1 = list(msg_1.iter_attachments())
        assert len(atts_1) == 1
        assert atts_1[0].get_content_type() == "application/pdf"
        assert atts_1[0].get_filename() == "recibo_1_OFICIAL.pdf"
        assert atts_1[0].get_payload(decode=True) == recibo_pdf

        msg_2 = parser.parsebytes(mensajes_capturados[1].encode("utf-8"))
        atts_2 = list(msg_2.iter_attachments())
        assert len(atts_2) == 1
        assert atts_2[0].get_filename() == "solvencia_SOLV-202611-0001-FF00.pdf"
        assert atts_2[0].get_payload(decode=True) == solv_pdf

        assert fake_redis.lists.get("queue:notifications", []) == []
        assert fake_redis.lists.get("queue:notifications:processing", []) == []

        # Adjunto corrupto debe reencolarse y terminar en DLQ al agotar max_retries
        malo: dict[str, Any] = {
            "tipo": "EMAIL_NOTIFICATION",
            "destinatarios": ["propietario@example.com"],
            "asunto": "Corrupto",
            "cuerpo": "Test DLQ",
            "adjuntos": [{"filename": "roto.pdf", "content_base64": "%%%NO_BASE64%%%"}],
        }
        ok_1 = await worker_mod.procesar_mensaje_notificacion(json.dumps(malo), fake_redis, cfg)
        assert ok_1 is False
        assert len(fake_redis.lists.get("queue:notifications", [])) == 1
        reintento = fake_redis.lists["queue:notifications"].pop(0)
        ok_2 = await worker_mod.procesar_mensaje_notificacion(reintento, fake_redis, cfg)
        assert ok_2 is False
        assert len(fake_redis.lists.get("queue:notifications:dlq", [])) == 1
    finally:
        server.shutdown()
        server.server_close()
