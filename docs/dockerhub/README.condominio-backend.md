<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores) -->

# Condominio App — Backend (`sinfallas/condominio-backend`)

Imagen oficial multi-arquitectura (**`linux/amd64`**, **`linux/arm64`**) del núcleo **Backend FastAPI + Worker Asíncrono** de [**Condominio App**](https://github.com/tecno-consultores/condominio-app), plataforma de código abierto para la administración de condominios, edificios y urbanizaciones bajo la Ley de Propiedad Horizontal (LPH) y el estándar corporativo **QA Nivel 11X**.

- **Repositorio Git:** <https://github.com/tecno-consultores/condominio-app>
- **Imagen Frontend complementaria:** [`sinfallas/condominio-frontend`](https://hub.docker.com/r/sinfallas/condominio-frontend)
- **Versión actual:** `1.3.1`
- **Licencia:** MIT
- **Arquitecturas:** `linux/amd64`, `linux/arm64`
- **Base:** `python:3.13-slim-bookworm` (build multi-stage con `uv sync --frozen --no-dev`, sin `pip` ni herramientas de compilación en runtime)

---

## Arquitectura Multi-Rol (`CONTAINER_ROLE`)

Esta única imagen ejecuta dos roles productivos independientes controlados mediante la variable `CONTAINER_ROLE` y un entrypoint unificado (`/usr/local/bin/docker-entrypoint.sh`):

| `CONTAINER_ROLE` | Proceso ejecutado | Healthcheck integrado (`--healthcheck`) | Puerto |
| :--- | :--- | :--- | :--- |
| **`api`** *(defecto)* | `uvicorn src.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --no-server-header` | Sonda HTTP local `GET http://127.0.0.1:8000/health` (`200 OK`) | `8000/tcp` |
| **`worker`** | `python -m src.worker` (conversión AVIF hacia MinIO S3, envío SMTP con adjuntos PDF y scheduler diario) | Verificación de heartbeat físico (`python -m src.worker --check-health`) | Ninguno |

---

## Características Principales (`v1.3.1`)

- **Finanzas & LPH:** Cobranza multimoneda (`USD`/`VES`), facturación por alícuotas (Método de Hamilton), Candado Contable inmutable, motor **PDF 1.4 determinista en memoria** (recibos `PRELIMINAR`/`OFICIAL` y certificados de solvencia con firma `HMAC-SHA256`) y distribución SMTP.
- **Gobernanza y Operaciones:** Cartas Consulta (Art. 23 LPH) con voto ponderado y firma `HMAC-SHA256`, pases de visita QR con anti-replay en KeyDB, paquetería en garita, reserva de áreas sociales sujeta a solvencia, incidencias vecinales y checklist de conserjería.
- **Plataforma Modular y Aprovisionamiento:** `9` feature flags configurables por condominio (`/api/sistema/configuracion/funciones`), estructura unificada (`TORRE`, `BLOQUE`, `MANZANA`, `CALLE`) con georreferenciación, puestos de estacionamiento y maleteros, alta directa de usuarios e importación masiva CSV con `SAVEPOINT` por fila y protección Anti-CSV-Injection.
- **Identidad, Tiempo Real y Soporte:** Autogestión `/mi-cuenta`, **2FA TOTP RFC 6238 cifrado con `AES-256-GCM`** y desafío atómico en KeyDB (`GETDEL`), timeout deslizante de inactividad en servidor (HTTP + validación pasiva en `WS /ws/notificaciones`), notificaciones en vivo vía KeyDB Pub/Sub, rol técnico `ADMINISTRADOR` Día 0 y paquete de diagnóstico `.zip`/`.tar.gz` *Zero-Leak* sin SIEM.

---

## Endurecimiento de Seguridad

- **Usuario no-root estricto:** Ejecuta bajo `appuser` (`UID 10001`, `GID 10001`).
- **Sistema de archivos de solo lectura:** Diseñada para ejecutarse con `--read-only` y `tmpfs` en `/tmp` (`noexec,nosuid,nodev`), `--cap-drop=ALL` y `security_opt: no-new-privileges:true`.
- **PostgreSQL 17 RLS real:** `30` tablas con `ENABLE` y `FORCE ROW LEVEL SECURITY` sobre `condominio_id`, separación de credenciales (`ADMIN_DATABASE_URL` para migraciones Alembic vs. `DATABASE_URL` con rol runtime sin privilegios `NOBYPASSRLS`) y tablas WORM (`auditoria_recibos`, `votos_consulta`).
- **Fail-Fast en producción (`APP_ENV=production`):** Aborta el arranque si `SECRET_KEY` es débil (`< 32` caracteres o placeholder) o si faltan orígenes CORS válidos.
- **Verificación de cadena de suministro:** Escaneada con Trivy (`0` vulnerabilidades `HIGH`/`CRITICAL` con parche disponible) e inventario SBOM CycloneDX.

---

## Etiquetas (Tags) Disponibles

- `1.3.1` — Versión estable fijada (recomendada para producción).
- `1.3` — Último parche de la rama menor `1.3.x`.
- `latest` — Última versión estable publicada.
- `main` — Última compilación certificada de la rama principal.

---

## Despliegue Rápido con Docker Compose

### Opción A: Asistente Automatizado No-Root (Recomendado)

```bash
curl -fsSL https://raw.githubusercontent.com/tecno-consultores/condominio-app/main/scripts/instalar-condominio.sh | bash
```

### Opción B: Despliegue Manual con [`docker-compose.prod.yml`](https://github.com/tecno-consultores/condominio-app/blob/main/docker-compose.prod.yml)

Se recomienda desplegar la topología completa (`postgres:17-alpine`, `eqalpha/keydb:alpine`, `minio`, `api`, `worker` y `sinfallas/condominio-frontend`) utilizando [`docker-compose.prod.yml`](https://github.com/tecno-consultores/condominio-app/blob/main/docker-compose.prod.yml) y [`.env.example`](https://github.com/tecno-consultores/condominio-app/blob/main/.env.example):

```bash
# 1. Descargar manifiesto productivo y plantilla de variables
curl -fsSLO https://raw.githubusercontent.com/tecno-consultores/condominio-app/main/docker-compose.prod.yml
curl -fsSLO https://raw.githubusercontent.com/tecno-consultores/condominio-app/main/.env.example

# 2. Preparar archivo de entorno y generar claves con `openssl rand -hex 32`
cp .env.example .env && chmod 600 .env
# Edite .env configurando SECRET_KEY, ALLOWED_ORIGINS, contraseñas de PostgreSQL, KeyDB y MinIO.

# 3. Levantar servicios base (PostgreSQL, KeyDB, MinIO) y ejecutar migraciones (crea rol runtime condominio_app + RLS)
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d --wait --wait-timeout 90 postgres keydb minio
docker compose -f docker-compose.prod.yml run --rm -T --no-deps api alembic upgrade head

# 4. Levantar API, Worker y Frontend
docker compose -f docker-compose.prod.yml up -d --wait --wait-timeout 90 api worker frontend

# 5. Inicializar el Administrador Técnico Día 0 (sin exponer clave en argumentos CLI)
docker compose -f docker-compose.prod.yml exec \
  -e BOOTSTRAP_ADMIN_PASSWORD="CHANGE_ME_CONTRASENA_SEGURA_MIN_12" \
  api python -m src.bootstrap --from-env
```

### Recuperación de Emergencia de 2FA (CLI Día 0)

```bash
docker compose -f docker-compose.prod.yml exec api \
  python -m src.bootstrap --reset-2fa --correo admin@condominio.ejemplo.local
```

---

## Variables de Entorno Principales

### Obligatorias en Producción (`api` y `worker`)

| Variable | Descripción | Ejemplo |
| :--- | :--- | :--- |
| `CONTAINER_ROLE` | Rol del contenedor (`api` o `worker`). | `api` |
| `APP_ENV` | Modo de ejecución (`production` activa Fail-Fast y oculta `/docs`). | `production` |
| `SECRET_KEY` | Secreto maestro `>= 32` caracteres (`openssl rand -hex 32`) para subclaves HKDF, JWT, CSRF y bóveda TOTP `AES-256-GCM`. | `CHANGE_ME_...` |
| `DATABASE_URL` | Cadena `postgresql+asyncpg://` del usuario runtime sin superusuario (`condominio_app`). | `postgresql+asyncpg://condominio_app:CHANGE_ME@postgres:5432/condominio_db` |
| `REDIS_URL` | Conexión autenticada hacia KeyDB/Redis (sesiones, revocación, Pub/Sub, colas y `SEC-16`). | `redis://:CHANGE_ME@keydb:6379/0` |
| `ALLOWED_ORIGINS` | Orígenes HTTPS permitidos por CORS y Anti-CSWSH en WebSockets *(solo `api`)*. | `https://condominio.ejemplo.local` |
| `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` | Credenciales S3/MinIO para comprobantes y galería AVIF. | `condominio_minio` / `CHANGE_ME` |

### Opcionales Relevantes

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `PORT` | `8000` | Puerto interno de escucha de Uvicorn (`api`). |
| `ADMIN_DATABASE_URL` | *(vacío)* | Conexión administrativa `condominio_admin` usada durante `alembic upgrade head`. |
| `COOKIE_SECURE` / `CSRF_ENFORCE` | `true` / `true` | Endurecimiento de cookies `HttpOnly` y validación `X-CSRF-Token`. |
| `ALLOWED_HOSTS` / `TRUSTED_PROXY_IPS` | *(vacío)* | Lista blanca de cabeceras `Host` e IPs de proxy inverso confiables. |
| `METRICS_AUTH_TOKEN` | *(vacío)* | Token Bearer para proteger el endpoint Prometheus `/metrics`. |
| `CONDOMINIO_ID` | `1` | Identificador del condominio en despliegue Single-Condo. |
| `MINIO_ENDPOINT` / `MINIO_BUCKET_NAME` / `MINIO_USE_SSL` | `http://minio:9000` / `condominio-media` / `false` | Parámetros del almacenamiento S3 compatible. |
| `FRONTEND_HEALTH_URL` | `http://frontend:8080/nginx-health` | Sonda interna del frontend usada en el panel `/admin/diagnostico`. |
| `WORKER_HEARTBEAT_PATH` / `WORKER_POLL_SECONDS` / `WORKER_MEDIA_ENABLED` | `/tmp/worker_heartbeat` / `1` / `true` | Control operativo y healthcheck del rol `worker`. |
| `SMTP_ENABLED`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS` | `false` / `587` / `true` | Envío SMTP `STARTTLS` de recibos PDF, solvencias y recuperación de clave (`worker`). |

---

## Documentación y Soporte

- **Manual del Administrador e Instalador:** [docs/MANUAL_ADMINISTRADOR_E_INSTALADOR.md](https://github.com/tecno-consultores/condominio-app/blob/main/docs/MANUAL_ADMINISTRADOR_E_INSTALADOR.md)
- **Contrato de Rutas API:** [docs/API_ROUTES.md](https://github.com/tecno-consultores/condominio-app/blob/main/docs/API_ROUTES.md)
- **Política de Seguridad:** [SECURITY.md](https://github.com/tecno-consultores/condominio-app/blob/main/SECURITY.md)
- **Historial de Cambios:** [CHANGELOG.md](https://github.com/tecno-consultores/condominio-app/blob/main/CHANGELOG.md)
- **Incidencias:** <https://github.com/tecno-consultores/condominio-app/issues>
