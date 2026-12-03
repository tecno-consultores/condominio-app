<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores) -->

# Condominio App — Frontend (`sinfallas/condominio-frontend`)

Imagen oficial multi-arquitectura (**`linux/amd64`**, **`linux/arm64`**) de la interfaz web **Mobile-First Vue 3 + TypeScript** de [**Condominio App**](https://github.com/tecno-consultores/condominio-app), servida mediante **Nginx `1.30-alpine` endurecido no-root** con proxy inverso integrado para la API REST y WebSockets.

- **Repositorio Git:** <https://github.com/tecno-consultores/condominio-app>
- **Imagen Backend requerida:** [`sinfallas/condominio-backend`](https://hub.docker.com/r/sinfallas/condominio-backend)
- **Versión actual:** `1.3.1`
- **Licencia:** MIT
- **Arquitecturas:** `linux/amd64`, `linux/arm64`
- **Base runtime:** `nginx:1.30-alpine` (compilación multi-stage con `pnpm --frozen-lockfile --ignore-scripts`)

---

## Características de la Interfaz (`v1.3.1`)

- **SPA Mobile-First & Accesible (WCAG 2.1/2.2 AA):** `28` rutas y `50` componentes Vue 3 (`<script setup lang="ts">`) con sistema de tokens perceptuales `OKLCH` + `light-dark()` (modo claro/oscuro), navegación responsiva (`BottomNavBar` + `MobileNavDrawer` en móvil, `SidebarNav` en escritorio) y pie de página global *in-flow*.
- **Operación PropTech Completa:** Dashboard financiero, wizard idempotente de reporte de pagos, mesa de tesorería y cierre mensual, facturación por alícuotas con descarga PDF, certificados de solvencia, Cartas Consulta LPH, incidencias vecinales, checklist de conserjería, paquetería y reserva de áreas sociales.
- **Módulos Avanzados `v1.3.x`:**
  - Panel de **9 feature flags** (`/admin/funciones`) y diagnóstico multi-componente (`/admin/diagnostico`) exclusivos para `ADMINISTRADOR`.
  - **Mapa interactivo Leaflet/OpenStreetMap** en carga diferida (*lazy chunk*) en `/admin/estructura`.
  - **Alta directa e importación masiva CSV** (usuarios y unidades/complementos) con vista previa y exportación segura Anti-CSV-Injection.
  - **Autogestión `/mi-cuenta` y 2FA TOTP** con generación local de QR SVG (sin llamadas a terceros) y guardia de inactividad multi-pestaña (`BroadcastChannel` + `localStorage`).
  - **Pases QR gráficos locales y escáner por cámara** en garita (`/operaciones/garita-qr`) con fallback manual accesible.
  - **Notificaciones en vivo** por WebSocket (`/ws/notificaciones`) combinadas con refresco manual.

---

## Enrutamiento Nginx y Endurecimiento de Seguridad

- **Usuario no-root estricto:** Ejecuta como usuario `nginx` (`UID 101`, `GID 101`) escuchando en el puerto no privilegiado **`8080/tcp`**.
- **Sistema de archivos `--read-only`:** Todos los directorios temporales de Nginx (`client_body`, `proxy`, `fastcgi`, `uwsgi`, `scgi` y `nginx.pid`) operan bajo `/tmp`, compatible con `--read-only --tmpfs /tmp:size=32M,noexec,nosuid,nodev`, `--cap-drop=ALL` y `no-new-privileges:true`.
- **Proxy Inverso Integrado (Docker DNS `127.0.0.11`):**
  - `/api/` → `http://api:8000` (API REST FastAPI)
  - `/ws/` → `http://api:8000` (WebSockets con `Upgrade` / `Connection`)
  - `/health` → `http://api:8000` (salud del backend)
  - `/nginx-health` → respuesta local `200 ok` usada por `HEALTHCHECK` sin depender del backend
  - `/*` → SPA `index.html` con compresión `gzip` y límite `client_max_body_size 2M`
- **Cabeceras OWASP / STIG (`OSHP`):** `server_tokens off`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy`, `Permissions-Policy: camera=(self)` (habilitando únicamente el escáner QR en el mismo origen) y `Content-Security-Policy` restrictiva con permiso acotado `img-src` para tiles de OpenStreetMap.
- **Cadena de suministro verificada:** Escaneada con Trivy (`0` vulnerabilidades `HIGH`/`CRITICAL` con parche disponible) e inventario SBOM CycloneDX.

---

## Etiquetas (Tags) Disponibles

- `1.3.1` — Versión estable fijada (recomendada para producción).
- `1.3` — Último parche de la rama menor `1.3.x`.
- `latest` — Última versión estable publicada.
- `main` — Última compilación certificada de la rama principal.

---

## Despliegue Rápido

### 1. Con la Pila Productiva Completa (`docker-compose.prod.yml`)

Este contenedor espera conectarse a la misma red Docker donde el servicio backend de [`sinfallas/condominio-backend`](https://hub.docker.com/r/sinfallas/condominio-backend) responde bajo el nombre de host **`api`** en el puerto **`8000`**:

```bash
curl -fsSLO https://raw.githubusercontent.com/tecno-consultores/condominio-app/main/docker-compose.prod.yml
curl -fsSLO https://raw.githubusercontent.com/tecno-consultores/condominio-app/main/.env.example
cp .env.example .env && chmod 600 .env
# Configure las variables de producción en .env y luego ejecute:
docker compose -f docker-compose.prod.yml up -d
```

Por defecto el servicio queda expuesto localmente en `http://127.0.0.1:8080` (configurable con `FRONTEND_PORT`) listo para terminar **HTTPS/TLS** detrás de un proxy inverso perimetral (Nginx, Caddy o Traefik).

### 2. Ejecución Directa del Contenedor (en una red existente con el servicio `api`)

```bash
docker run -d \
  --name condominio_frontend \
  --network condominio_frontend_net \
  --read-only \
  --tmpfs /tmp:size=32M,noexec,nosuid,nodev \
  --cap-drop=ALL \
  --security-opt no-new-privileges:true \
  -p 127.0.0.1:8080:8080 \
  sinfallas/condominio-frontend:1.3.1
```

### Verificación de Salud

```bash
curl -fsS http://127.0.0.1:8080/nginx-health
```

---

## Puertos y Requisitos

| Parámetro | Valor | Detalle |
| :--- | :--- | :--- |
| **Puerto expuesto** | `8080/tcp` | HTTP interno no-root (terminar TLS en proxy externo para habilitar cookies `Secure` y acceso a cámara `getUserMedia`). |
| **Upstream requerido** | `http://api:8000` | Resuelto dinámicamente vía DNS interno de Docker (`127.0.0.11`) sin bloquear el arranque de Nginx. |
| **Healthcheck** | `GET /nginx-health` | Integrado en la imagen (`interval=30s`, `timeout=5s`, `retries=3`). |
| **Volúmenes** | Ninguno | Totalmente sin estado (*stateless*); solo requiere `/tmp` escribible en `tmpfs`. |

---

## Documentación y Soporte

- **Manual del Administrador e Instalador:** [docs/MANUAL_ADMINISTRADOR_E_INSTALADOR.md](https://github.com/tecno-consultores/condominio-app/blob/main/docs/MANUAL_ADMINISTRADOR_E_INSTALADOR.md)
- **Manual del Usuario Residente:** [docs/MANUAL_USUARIO_RESIDENTE.md](https://github.com/tecno-consultores/condominio-app/blob/main/docs/MANUAL_USUARIO_RESIDENTE.md)
- **Política de Seguridad:** [SECURITY.md](https://github.com/tecno-consultores/condominio-app/blob/main/SECURITY.md)
- **Historial de Cambios:** [CHANGELOG.md](https://github.com/tecno-consultores/condominio-app/blob/main/CHANGELOG.md)
- **Incidencias:** <https://github.com/tecno-consultores/condominio-app/issues>
