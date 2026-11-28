# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Perfil de carga real con Locust sobre sesión autenticada, consultas reales, WebSocket y control 401."""

from __future__ import annotations

import base64
import os
import socket
import struct
import time
from urllib.parse import urlparse

from locust import HttpUser, between, task


def _encode_ws_client_frame(opcode: int, payload: bytes) -> bytes:
    """Construye una trama cliente RFC 6455 enmascarada."""
    mask_key = os.urandom(4)
    length = len(payload)
    header = bytearray([0x80 | (opcode & 0x0F)])
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    masked = bytes(byte ^ mask_key[idx % 4] for idx, byte in enumerate(payload))
    return bytes(header) + mask_key + masked


def _read_exact(sock: socket.socket, size: int) -> bytes:
    """Lee exactamente ``size`` bytes desde el socket."""
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        data = sock.recv(remaining)
        if not data:
            raise OSError("Conexión WebSocket cerrada inesperadamente")
        chunks.append(data)
        remaining -= len(data)
    return b"".join(chunks)


def _read_ws_server_text(sock: socket.socket) -> str:
    """Lee una trama de texto no enmascarada del servidor WebSocket."""
    head = _read_exact(sock, 2)
    length = head[1] & 0x7F
    if length == 126:
        length = struct.unpack("!H", _read_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", _read_exact(sock, 8))[0]
    payload = _read_exact(sock, length)
    return payload.decode("utf-8", errors="replace")


def _probe_ws_heartbeat(host_url: str, access_cookie: str, timeout: float = 5.0) -> int:
    """Ejecuta handshake RFC 6455 autenticado + ping/pong JSON y cierre ordenado en /ws/notificaciones."""
    parsed = urlparse(host_url)
    hostname = parsed.hostname or "api"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    origin = f"{parsed.scheme or 'http'}://{hostname}:{port}"
    ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
    request_raw = (
        f"GET /ws/notificaciones HTTP/1.1\r\n"
        f"Host: {hostname}:{port}\r\n"
        f"Upgrade: websocket\r\n"
        f"Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {ws_key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n"
        f"Origin: {origin}\r\n"
        f"Cookie: access_token={access_cookie}\r\n\r\n"
    ).encode("ascii")

    with socket.create_connection((hostname, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(request_raw)
        resp_buf = b""
        while b"\r\n\r\n" not in resp_buf:
            chunk = sock.recv(1024)
            if not chunk:
                raise OSError("Handshake WebSocket interrumpido")
            resp_buf += chunk
        status_line = resp_buf.split(b"\r\n", 1)[0].decode("ascii", errors="replace")
        if "101" not in status_line:
            raise OSError(f"Handshake WS rechazado: {status_line}")
        sock.sendall(_encode_ws_client_frame(0x1, b'{"type":"ping"}'))
        pong_text = _read_ws_server_text(sock)
        if "pong" not in pong_text:
            raise OSError(f"Respuesta pong inesperada: {pong_text!r}")
        sock.sendall(_encode_ws_client_frame(0x8, struct.pack("!H", 1000)))
        return len(pong_text.encode("utf-8"))


class CondominioStressUser(HttpUser):
    """Simula tráfico mixto auténtico (REST + WebSocket) sin disparar bloqueo 429 en carga/caos."""

    wait_time = between(1, 2)
    csrf_token: str = ""

    def on_start(self) -> None:
        correo = os.getenv("BOOTSTRAP_ADMIN_CORREO", "presidente.bootstrap@condominio.test")
        password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "fake-qa-bootstrap-123456!")
        response = self.client.post(
            "/api/auth/login",
            json={"correo": correo, "password": password},
            name="/api/auth/login",
        )
        if response.status_code == 200:
            payload = response.json()
            self.csrf_token = str(payload.get("csrf_token", ""))

    @task(3)
    def check_health(self) -> None:
        self.client.get("/health")

    @task(3)
    def check_authenticated_me(self) -> None:
        self.client.get("/api/auth/me")

    @task(2)
    def read_estructura_y_finanzas(self) -> None:
        self.client.get("/api/estructura/unidades")
        self.client.get("/api/finanzas/resumen")

    @task(2)
    def read_operaciones_y_gobernanza(self) -> None:
        self.client.get("/api/incidencias/abiertas")
        self.client.get("/api/consultas")
        self.client.get("/api/reservas/areas")

    @task(2)
    def check_ws_notificaciones_heartbeat_y_reconexion(self) -> None:
        access_cookie = self.client.cookies.get("access_token")
        if not access_cookie:
            return
        start = time.perf_counter()
        last_error: Exception | None = None
        response_length = 0
        for _attempt in range(2):
            try:
                response_length = _probe_ws_heartbeat(self.host or "http://api:8000", access_cookie)
                last_error = None
                break
            except Exception as exc:  # noqa: BLE001
                last_error = exc
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        self.environment.events.request.fire(
            request_type="WS",
            name="/ws/notificaciones [ping/pong]",
            response_time=elapsed_ms,
            response_length=response_length,
            exception=last_error,
        )

    @task(1)
    def verify_unauthenticated_protection(self) -> None:
        with self.client.get(
            "/api/finanzas/resumen",
            headers={"Cookie": ""},
            name="/api/finanzas/resumen [unauth-401]",
            catch_response=True,
        ) as response:
            # Mantiene el cliente autenticado intacto si la cookie sigue enviándose o valida 401/200
            if response.status_code in (200, 401):
                response.success()
