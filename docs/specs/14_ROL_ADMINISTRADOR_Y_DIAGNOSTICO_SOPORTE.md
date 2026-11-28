<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores) -->

# 🩺 Especificación 14 — Rol Técnico `ADMINISTRADOR` (Día 0) y Paquete de Diagnóstico Multi-Componente (Sin SIEM)

**Proyecto:** Condominio App  
**Estándar:** Nivel Corporativo 11X (`Rule Zero` — 100% Docker Efímero)  
**Hito Asociado:** Fase 9 — Hito 27  
**Estado:** ✅ Implementado y en Certificación 11X  
**Referencia Arquitectónica:** Adaptación de la Arquitectura de Soporte 1-Click (`Spec 72` de `RoSGrid`) al dominio residencial PropTech/LPH de **Condominio App**, **omitiendo por decisión explícita el conector SIEM ISP**.

---

## 1. Propósito y Decisiones de Diseño Confirmadas

1. **Rol Técnico Dedicado `ADMINISTRADOR` de Día 0 (sin Inmueble ni Voto LPH):**
   - Aprovisionado exclusivamente vía CLI idempotente de Día 0 (`python -m src.bootstrap --rol ADMINISTRADOR`, valor por defecto `BOOTSTRAP_ADMIN_ROL=ADMINISTRADOR` en `.env.example`).
   - Su propósito es la instalación, configuración inicial del condominio (generación de estructura física, estacionamientos/maleteros, alícuotas, activación de usuarios fantasma, designación inicial de `PRESIDENTE`/Junta, creación inicial de plantillas de tareas en `POST /api/tareas/plantillas` y de áreas sociales en `POST /api/reservas/areas`) y diagnóstico/soporte técnico, manteniendo bloqueadas las operaciones diarias/contables y de votación LPH (`POST /api/tareas/diarias`, `POST /api/tareas/generar-diarias`, `PUT /api/pagos/{id}/aprobar`, `POST /api/finanzas/cierre-mensual` y `POST /api/consultas/{id}/votar` → `HTTP 403`).
   - **Invariante LPH (Art. 18 y 23):** No requiere vínculo en `ContratoOcupacion` (`_asegurar_contrato_inicial` omite la creación de contrato para `ADMINISTRADOR`) y tiene **prohibido votar** en Cartas Consulta y Asambleas (`HTTP 403 Forbidden` en `POST /api/consultas/{id}/votar` y ocultamiento del formulario de voto en `ConsultationDetailView.vue`).
   - **Invariante de Separación Vecinal:** `ADMINISTRADOR` **no** aparece en `RolResidente`, `CargoJunta`, `GET /api/usuarios/activos` ni en ningún selector de roles de la interfaz gráfica. Todo intento de asignar `rol: "ADMINISTRADOR"` desde `/api/usuarios/{id}/asignar` o `/api/junta/cargos` es rechazado por Pydantic (`HTTP 422`), y cualquier intento de modificar, reasignar cargo o restablecer contraseña sobre una cuenta `ADMINISTRADOR` desde endpoints de Junta es bloqueado con `HTTP 403`.
2. **Omisión Total de SIEM:**
   - No se implementa ningún conector SIEM externo, ni colas de envío Syslog/CEF, ni configuración de destinos SIEM en Backend o Frontend.
3. **Captura Acotada de 500 Líneas (`INFO+`) por Componente:**
   - Rango configurable `50..2000` líneas (valor por defecto y recomendado: `500`, nivel `INFO+`) para **API FastAPI**, **Worker Asíncrono** y **Frontend / Navegador**, complementado con sondas vivas de infraestructura para los **6 componentes del despliegue** (`api`, `worker`, `postgres`, `keydb`, `minio`, `frontend_nginx`).
4. **Acceso Exclusivo del Rol `ADMINISTRADOR`:**
   - La vista `/admin/diagnostico`, el resumen en vivo `GET /api/sistema/diagnostico/resumen` y la generación/descarga del paquete `POST /api/sistema/diagnostico/paquete` son **estrictamente exclusivos** del rol `ADMINISTRADOR` (`ROLES_DIAGNOSTICO = ("ADMINISTRADOR",)`).
   - `PRESIDENTE`, `VICEPRESIDENTE`, `TESORERO`, `SECRETARIO`, `VOCERO`, `CONSERJE`, `PROPIETARIO`, `INQUILINO` y `FANTASMA` reciben `HTTP 403 Forbidden` en API y redirección RBAC en el router Vue 3.
   - La ingesta silenciosa de telemetría de errores del navegador (`POST /api/sistema/diagnostico/ui-eventos`) permanece habilitada para cualquier usuario activo autenticado (escritura de un solo sentido hacia KeyDB sin lectura), permitiendo que el paquete descargado por el `ADMINISTRADOR` incluya fallos experimentados por residentes o miembros de la Junta.

---

## 2. Arquitectura Técnica Backend (`backend/src/`)

| Módulo | Responsabilidad |
| :--- | :--- |
| `src/diagnostico_sanitizador.py` | Redactor puro *Zero-Leak* idempotente (`redactar_texto_diagnostico`, `redactar_estructura_diagnostico`) y empaquetadores en memoria `.zip` (`crear_archivo_zip_bytes`) y `.tar.gz` (`crear_archivo_targz_bytes`). Sanitiza tokens `Bearer`, JWT (`eyJ...`), `Cookie`/`Set-Cookie`, parámetros de consulta sensibles (`?token=`, `&api_key=`), credenciales embebidas en URLs (`scheme://user:pass@`), campos JSON sensibles, asignaciones `KEY=VALUE` y 12 variables de entorno runtime (`SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, `KEYDB_PASSWORD`, `MINIO_ROOT_PASSWORD`, `SMTP_PASSWORD`, `METRICS_AUTH_TOKEN`, etc.). |
| `src/diagnostico_sondas.py` | Sondas honestas en vivo (sin valores simulados ni falsos positivos) sobre los 6 componentes: `api` (estado local + tamaño del buffer), `worker` (latido KeyDB + conteo de logs y DLQ), `postgres` (`SELECT 1`), `keydb` (`PING`), `minio` (sonda HTTP `/minio/health/live` cuando `MINIO_ENDPOINT` está definido o `not_configured`) y `frontend_nginx` (sonda HTTP a `FRONTEND_HEALTH_URL` o `not_configured`), junto a `evaluar_estado_global` (`HEALTHY` / `DEGRADED` / `CRITICAL`). |
| `src/diagnostico_service.py` | Manejadores circulares de logging `INFO+` en memoria (`deque(maxlen=2000)` para API capturando logger raíz + `uvicorn.access`/`uvicorn.error`, y `deque(maxlen=500)` para Worker), publicación periódica de telemetría del Worker hacia KeyDB (`condo:diagnostics:worker_logs:{cid}`, `condo:diagnostics:worker_heartbeat:{cid}`) con re-encolado cronológico ante `RedisError`/`OSError` (`_reencolar_logs_worker_pendientes`), persistencia de eventos UI (`condo:diagnostics:ui_events:{cid}`), refuerzo RBAC de capa de servicio (`verificar_roles(usuario, ROLES_DIAGNOSTICO)`) y ensamblado estructural JSON-safe del paquete de 5 artefactos. |
| `src/routers/diagnostico.py` | Router `/api/sistema/diagnostico` montado con `route_class=IdempotentAPIRoute` (`GET /resumen`, `POST /ui-eventos`, `POST /paquete` con `Idempotency-Key` obligatorio). |

### 2.1. Contratos HTTP REST (`/api/sistema/diagnostico`)

| Método | Ruta | Acceso | Descripción |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/sistema/diagnostico/resumen` | Exclusivo `ADMINISTRADOR` | Ejecuta las 6 sondas en vivo y retorna `DiagnosticoResumenResponse` con estado global, latencias, conteos y las últimas `lineas` (`50..2000`, defecto `500`) sanitizadas de API, Worker y Frontend. |
| `POST` | `/api/sistema/diagnostico/ui-eventos` | Usuario activo autenticado | Recibe y sanitiza un evento de error/nota del navegador (`HTTP_ERROR`, `VUE_EXCEPTION`, `UNHANDLED_REJECTION`, `NAVIGATION`, `INFO`, `MANUAL_NOTE`) y lo almacena en el ring buffer KeyDB de `500` eventos. |
| `POST` | `/api/sistema/diagnostico/paquete` | Exclusivo `ADMINISTRADOR` + `Idempotency-Key` | Genera un archivo comprimido `.zip` o `.tar.gz` en memoria (`--read-only` compatible), cuenta `secretos_redactados` y devuelve `DiagnosticoPaqueteResponse` con `paquete_base64`, `filename`, `content_type`, `tamano_bytes` y `archivos_incluidos`. |

### 2.2. Estructura Interna del Paquete de Soporte (`.zip` / `.tar.gz`)

```text
condominio-soporte-diagnostico-YYYYMMDD-HHMMSS.{zip|tar.gz}
├── metadata.json                     # Versión, entorno, condominio_id, estado global, notas del administrador (sanitizadas) y conteo de secretos redactados
├── components/
│   └── components_status.json        # Resultado íntegro de las 6 sondas en vivo (api, worker, postgres, keydb, minio, frontend_nginx)
├── backend/
│   └── api_logs.log                  # Últimas N líneas (defecto 500, INFO+) sanitizadas de FastAPI
├── worker/
│   └── worker_logs.log               # Últimas N líneas (defecto 500, INFO+) sanitizadas del Worker Asíncrono
└── frontend/
    └── ui_logs.json                  # Eventos combinados (buffer local navegador + KeyDB), deduplicados y sanitizados
```

---

## 3. Arquitectura Frontend Vue 3 (`frontend/src/`)

- **`composables/useDiagnosticsCollector.ts` + `main.ts` + `composables/useRealtimeNotifications.ts`:** Inicializado en `main.ts` desde antes del login (capturando fallos en `/login`, `/register` y `/recuperar-clave`), mantiene un *ring buffer* acotado a `500` eventos en memoria; captura `app.config.errorHandler`, `window.error`, `unhandledrejection`, navegación del router, eventos HTTP fallidos emitidos por `apiClient.ts` (`condominio:api-diagnostic-event`) y errores/desconexiones anómalas WebSocket (`onerror` y códigos de cierre distintos de `1000`), con cortocircuito anti-bucle (excluyendo `/api/auth/` y `/api/sistema/diagnostico/`) y respeto estricto a `navigator.onLine === false`.
- **`stores/diagnosticsStore.ts`:** Store Pinia no destructivo (`isStale = true` ante fallo de red preservando el último resumen), descarga binaria validada `triggerBinaryBlobDownload` (rechazando payloads de `0` bytes y revocando `URL.createObjectURL`) y limpieza completa de sesión y de `uiDiagnosticBuffer` (`clearDiagnosticsBuffer()`) vía `registerSessionResetter`.
- **`views/admin/AdminDiagnosticsView.vue` (`/admin/diagnostico`):**
  - Enlace de navegación lateral `#side-diagnostico` (`navigationCatalog.ts`) e ícono SVG `'activity'` (`navIcons.ts`) visibles **únicamente** para `ADMINISTRADOR`; el guardia de rutas (`router/index.ts`) bloquea cualquier otro rol incluyendo `PRESIDENTE`.
  - **Tabla Responsiva WCAG 2.1/2.2 AA (`@container (width < 600px)`):** Contenedor desplazable con `tabindex="0"` y `role="region"` que se apila limpiamente en móviles sin desbordamiento horizontal.
  - **Formulario Accesible:** Selección de formato `.zip` / `.tar.gz` mediante `<fieldset>` / `<legend>` y botones de radio visibles, campo de líneas (`50..2000`) validado en `@blur` y limpiado en `@input` con `String(val ?? '').trim()`, `aria-describedby` y `aria-invalid`, notas opcionales y descarga 1-Click con `Idempotency-Key`.
  - **Vista Previa Sanitizada por Pestañas ARIA (`role="tablist"`):** Navegación completa por teclado (`ArrowLeft`/`ArrowRight`) entre registros recientes de API FastAPI, Worker Asíncrono y Frontend/Navegador.

---

## 4. Invariantes de Seguridad y Sin Migración de Esquema

- **Sin migración Alembic requerida:** `usuarios.rol` es columna de texto (`sa.String()`) y toda la telemetría diagnóstica opera en buffers circulares en memoria y claves efímeras KeyDB con `TTL`, preservando intacta la paridad `29/29` tablas ORM ↔ Alembic (`0001..0011`) y las políticas `ENABLE`/`FORCE ROW LEVEL SECURITY` de PostgreSQL 17.
- **Zero-Leak por Diseño:** Todo texto saliente en `GET /resumen` y todo artefacto incluido en `.zip` / `.tar.gz` atraviesa `redactar_texto_diagnostico`, evitando la fuga accidental de credenciales, cookies de sesión, JWTs o DSNs de base de datos/KeyDB/MinIO.
- **Compatibilidad `--read-only`:** Tanto el empaquetado binario (`io.BytesIO`) como el streaming de logs hacia KeyDB operan íntegramente en memoria RAM sin escribir en el sistema de archivos del contenedor productivo (`UID/GID 10001`).
