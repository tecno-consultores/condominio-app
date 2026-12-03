<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores) -->

# 🚀 Especificación 15 — Plataforma Modular (Feature Flags), Mapa Leaflet/OSM, Carga Masiva CSV y Seguridad 2FA TOTP (`v1.3.0`)

**Proyecto:** Condominio App  
**Estándar:** Nivel Corporativo 11X (`Rule Zero` — 100% Docker Efímero)  
**Hitos Asociados:** Fase 10 — Hitos 28, 29 y 30  
**Estado:** ✅ Implementado y Certificado (`100%` — `v1.3.0`)

---

## 1. Hito 28 — Feature Flags (9 Módulos), Estructura Unificada (4 Tipos), Mapa Leaflet/OSM y Pie Global

### 1.1. Backend (`0012_configuracion_mapa_y_2fa.py` y `configuracion_service.py`)

- **Tabla `configuracion_condominio` (`30` tablas ORM con `ENABLE`/`FORCE ROW LEVEL SECURITY` en PostgreSQL 17):** Persiste el mapa booleano de los **9 módulos opcionales**, los umbrales de inactividad (`timeout_inactividad_admin_min` y `timeout_inactividad_residente_min`, rango `5..120` minutos; defectos `15` y `30`) y la política `exigir_2fa_privilegiados`.
- **Claves de Feature Flags (`FeatureFlagKey`):**
  - `paqueteria_garita`, `pases_visita_qr`, `areas_sociales`, `cartas_consulta`, `galeria_voceros`, `tareas_conserjeria`, `bitacora_actas`, `incidencias` y `complementos_estacionamiento_maletero`.
- **Caché y Propagación en Vivo:** `backend/src/configuracion_service.py` cachea la configuración en KeyDB (`condo:config:{condominio_id}`), invalida al actualizar y publica el evento WebSocket `CONFIGURACION_ACTUALIZADA`. La dependencia `exigir_funcion_activa` bloquea con `HTTP 403` los endpoints de módulos deshabilitados sin borrar ni alterar datos históricos en base de datos.
- **Estructura Unificada (4 Tipos) y Georreferenciación:** `TipoEstructura` unifica los tipos soportados en `TORRE`, `BLOQUE`, `MANZANA` y `CALLE` (migrando/normalizando el alias heredado `EDIFICIO -> TORRE`). Las columnas `latitud`/`longitud` se validan estrictamente en pareja y con tolerancia a exponentes extremos sin producir `HTTP 500`.

| Método | Ruta | Acceso | Descripción |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/sistema/configuracion/funciones` | Usuario activo autenticado | Retorna el estado activo de los 9 feature flags, timeouts de inactividad y política 2FA del condominio. |
| `PUT` | `/api/sistema/configuracion/funciones` | Exclusivo `ADMINISTRADOR` + `Idempotency-Key` | Actualiza feature flags, timeouts y política 2FA, invalida caché KeyDB y emite evento WS `CONFIGURACION_ACTUALIZADA`. |
| `GET` | `/api/estructura/estructuras` | Usuario activo autenticado | Lista estructuras del condominio con tipo unificado y coordenadas opcionales. |
| `PUT` | `/api/estructura/{estructura_id}/coordenadas` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` | Actualiza o limpia la pareja `(latitud, longitud)` de una estructura. |

### 1.2. Frontend Vue 3 (`featureFlagsStore.ts`, `/admin/funciones`, Mapa y Pie Global)

- **`stores/featureFlagsStore.ts` + `views/admin/AdminFeatureFlagsView.vue` (`/admin/funciones`):** Panel exclusivo `ADMINISTRADOR` para activar/desactivar los 9 módulos opcionales, ajustar timeouts de inactividad y exigir 2FA en roles privilegiados. Filtra dinámicamente navegación (`navigationCatalog.ts`), guardias de ruta (`router/index.ts`), accesos rápidos en `DashboardView.vue`, eventos WebSocket y cambio de unidad activa.
- **`components/operations/StructureLocationMap.vue`:** Mapa interactivo basado en `leaflet` / OpenStreetMap cargado en *chunk* diferido (*lazy*) para no penalizar `/login` ni `/register`, con política `img-src` acotada para tiles OSM en `frontend/nginx.conf` y `frontend/nginx.qa.conf`, integrado en `AdminStructureView.vue` junto al selector unificado de 4 tipos.
- **Pie de Página Global In-Flow (`AppFooter.vue` en `App.vue`):** Visible en el `100%` de las vistas (públicas y autenticadas) sin `position: fixed` (`UI-11X-01`), inyectando versión y licencia en tiempo de compilación (`__APP_VERSION__` / `__APP_LICENSE__`).

---

## 2. Hito 29 — Alta Directa de Usuarios e Importación Masiva CSV (`SAVEPOINT` + Anti-CSV-Injection)

### 2.1. Backend (`importacion_csv_parser.py`, `importacion_csv_service.py`, `importacion_unidades_csv_service.py`)

- **Parser Seguro y Aislamiento por Fila:** Lectura streaming acotada (`<= 2 MB`), soporte UTF-8 con/sin BOM y delimitadores `,` o `;`, topes de `500` filas para usuarios y `1.000` filas para unidades, neutralización *Anti-CSV-Injection* (`=`, `+`, `-`, `@`, `\t`, `\r`, preservando teléfonos E.164 válidos), aritmética `Decimal` estricta y `SAVEPOINT` por fila (`async with db.begin_nested()`) para aislar errores parciales sin abortar las filas válidas.
- **Reglas de Alta Directa y Zero-Cache:** `POST /api/usuarios` y `POST /api/usuarios/importar-csv` crean usuarios activos con `debe_cambiar_password=True` (contraseña temporal CSPRNG `>= 12` caracteres opcional), permiten `CONSERJE` sin inmueble, bloquean asignación de `ADMINISTRADOR` y escalación `VICEPRESIDENTE -> PRESIDENTE`, y operan con `cache_response_body=False` en KeyDB (`CONSUMED` -> `409 Conflict` en replay) para impedir caché de contraseñas temporales.

| Método | Ruta | Acceso | Descripción |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/usuarios` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` | Alta directa de usuario activo con unidad opcional y contraseña temporal de entrega única. |
| `GET` | `/api/usuarios/plantilla-csv` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` | Descarga plantilla CSV oficial para importación masiva de residentes/operadores. |
| `POST` | `/api/usuarios/importar-csv` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` | Importación masiva de usuarios con `SAVEPOINT` por fila y envío SMTP de bienvenida opcional. |
| `GET` | `/api/estructura/unidades/plantilla-csv` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` | Descarga plantilla CSV oficial de unidades, alícuotas, estacionamientos y maleteros. |
| `POST` | `/api/estructura/unidades/importar-csv` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` | Carga masiva (`?actualizar_existentes=false|true`) de unidades y complementos (`E-01|E-02`), respetando `complementos_estacionamiento_maletero`. |

### 2.2. Frontend Vue 3 (`csvExport.ts`, `AdminGhostUsersView.vue`, `AdminStructureView.vue`)

- **`utils/csvExport.ts`:** Vista previa segura UTF-8/BOM y descarga única de credenciales en `Blob` con escape RFC 4180 y neutralización *Anti-CSV-Injection*.
- **`AdminGhostUsersView.vue` (`/admin/usuarios`):** Ampliada a `4` pestañas accesibles por teclado (*Pendientes*, *Crear Usuario*, *Importar CSV*, *Usuarios Activos*) con descarga única de credenciales generadas.
- **`AdminStructureView.vue` (`/admin/estructura`):** Sección **Importar Unidades CSV** con descarga de plantilla, switch *Actualizar existentes*, vista previa, aviso dinámico según el flag `complementos_estacionamiento_maletero` y tabla de resultados fila por fila.

---

## 3. Hito 30 — Autogestión `/mi-cuenta`, 2FA TOTP `AES-256-GCM` (`SEC-16`) y Timeout Dual

### 3.1. Backend (`0013_seguridad_cuenta_totp_2fa.py`, `totp_service.py`, `routers/cuenta.py`, `redis_mfa_session.py`, `session_idle_guard.py`)

- **Bóveda TOTP `AES-256-GCM` y Códigos de Respaldo:** Incorpora `cryptography>=44.0.0` derivando subclave `HKDF-SHA256("totp-vault-aes-gcm")` con IV de `12` bytes, tag de `16` bytes, AAD ligado a `(condominio_id, usuario_id)` y limpieza explícita de `bytearray`; cálculo TOTP RFC 6238 en biblioteca estándar (`30s`, `6` dígitos, ventana `±1`) y `8` códigos de respaldo `HMAC-SHA256` de un solo uso.
- **Invariante `SEC-16` y Zero-Cache:** El segundo factor en `POST /api/auth/login/2fa` utiliza desafíos CSPRNG en KeyDB (`mfa_challenge:{id}`, `TTL <= 300s`), consumo atómico `GETDEL`, límite de `5` intentos preservando TTL restante en `totp_enroll:{uid}`, y validación previa de estado de cuenta (`403` si fue revocada/deshabilitada). Los endpoints `POST /api/auth/2fa/{iniciar,confirmar}` operan con `cache_response_body=False` en `idemp:*`.
- **Reset 2FA Asistido, CLI Día 0 y Sanitización:** `POST /api/usuarios/{id}/reset-2fa` exige confirmación step-up y bloquea con `403` mutaciones sobre `ADMINISTRADOR`; la recuperación técnica de emergencia se realiza vía `python -m src.bootstrap --reset-2fa`; y `diagnostico_sanitizador.py` redacta secretos TOTP, códigos de respaldo, URIs `otpauth://` y `challenge_id`.
- **Timeout Dual de Inactividad (HTTP + WebSocket Pasivo):** `session_idle_guard.py` mantiene la ventana deslizante `session_idle:{sid}` en KeyDB (`401 "Sesión cerrada por inactividad"`). `WS /ws/notificaciones` ejecuta validación pasiva de solo lectura (`is_session_idle_expired`, cerrando con `4401` sin extender TTL cuando expira) con limpieza protegida mediante `anyio.CancelScope(shield=True)`.

| Método | Ruta | Acceso | Descripción |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/auth/keepalive` | Usuario activo autenticado | Renueva explícitamente la ventana `session_idle:{sid}` ante actividad confirmada. |
| `PUT` | `/api/auth/me/perfil` | Usuario activo autenticado + `Idempotency-Key` | Actualiza datos personales propios (nombre/teléfono). |
| `PUT` | `/api/auth/me/password` | Usuario activo autenticado + `Idempotency-Key` | Cambio voluntario de contraseña verificando clave actual y rotando `session_epoch`. |
| `PUT` | `/api/auth/me/correo` | Usuario activo autenticado + `Idempotency-Key` | Solicita cambio de correo electrónico con verificación paso a paso. |
| `POST` | `/api/auth/me/correo/confirmar` | Usuario activo autenticado + `Idempotency-Key` | Confirma el cambio de correo con código/token de un solo uso. |
| `POST` | `/api/auth/2fa/iniciar` | Usuario activo o pre-auth `enroll` + `Idempotency-Key` | Genera secreto TOTP efímero y URI `otpauth://` (Zero-Cache en KeyDB). |
| `POST` | `/api/auth/2fa/confirmar` | Usuario activo o pre-auth `enroll` + `Idempotency-Key` | Valida código TOTP, cifra el secreto con `AES-256-GCM` y emite `8` códigos de respaldo únicos. |
| `POST` | `/api/auth/2fa/desactivar` | Usuario activo autenticado + `Idempotency-Key` | Desactiva 2FA previa verificación step-up (bloqueado si el rol exige 2FA por política). |
| `POST` | `/api/auth/login/2fa` | Pre-auth con `challenge_id` | Completa el inicio de sesión (`verify`/`enroll`) consumiendo `mfa_challenge:{id}` con `GETDEL`. |
| `POST` | `/api/usuarios/{usuario_id}/reset-2fa` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` | Restablece el 2FA de un usuario con verificación step-up (`403` sobre `ADMINISTRADOR`). |

### 3.2. Frontend Vue 3 (`/mi-cuenta`, Login 2FA y `useIdleSessionGuard`)

- **`views/account/AccountSecurityView.vue` (`/mi-cuenta`):** Vista con `3` pestañas ARIA (*Datos y Correo*, *Contraseña*, *Autenticación 2FA*), generación local de QR SVG mediante `qrGenerator.ts` (sin servicios externos) y descarga `.txt` de los `8` códigos de respaldo.
- **`views/auth/LoginView.vue` + `AdminGhostUsersView.vue`:** Soporte de pasos `verify` y `enroll` (enrolamiento obligatorio por política), aviso `#login-idle-timeout-banner` para `?reason=idle_timeout`, y acción *"Restablecer 2FA"* con confirmación step-up en gestión de usuarios.
- **`composables/useIdleSessionGuard.ts` + `AppShellLayout.vue`:** Guardia de inactividad sincronizado entre pestañas (`BroadcastChannel` + `localStorage`) con diálogo nativo Top-Layer `<dialog id="dialog-idle-session-warning" closedby="none">` de cuenta regresiva `60s`, diferenciando cierre manual (`logout` -> `/login`) frente a vencimiento por inactividad (`idle_timeout` -> `/login?reason=idle_timeout`, incluyendo `401` del servidor) y evitando peticiones fantasma post-logout.
