# Bitácora de Pruebas y Validación (TESTING.md) - Backend

**Proyecto:** Condominio App  
**Estándar:** QA Blueprint Nivel 11X

---

## 1. Cobertura de Negocio en Pruebas Unitarias

La suite unitaria actual cubre de forma completamente aislada (sin red ni base de datos real):

- `tests/test_main.unit.py`:
  - Healthcheck HTTP `/health` respondiendo con estado 200 y JSON `{"status": "healthy"}`, `OPTIONS` devolviendo `405` con cabecera `Allow`, `Cache-Control: no-store`, cabeceras Modern Web Guidance (`Content-Security-Policy` con `frame-ancestors 'none'`, `Cross-Origin-Opener-Policy: same-origin-allow-popups`, `Cross-Origin-Resource-Policy: same-origin`, `Permissions-Policy`, `Vary` fusionado sin duplicados y `Strict-Transport-Security` condicional), aislamiento Fetch Metadata pre-auth (`403` ante `cross-site`) y arranque *Fail-Fast* en `lifespan` bajo `APP_ENV=production`.
- `tests/test_security_11x.unit.py`:
  - Hashing `PBKDF2-HMAC-SHA256` con sal criptográfica de 16 bytes, verificación en tiempo constante (`hmac.compare_digest`), rechazo estricto de hashes legacy SHA-256 sin sal con cómputo ficticio PBKDF2 en tiempo constante y validación `validate_production_security_settings()` *Fail-Fast* en `APP_ENV=production`.
  - Generación y validación de tokens CSRF `HMAC-SHA256` (`generate_csrf_token`, `validate_csrf_token`).
  - Validador Anti-SSRF `validate_safe_outgoing_url` (bloqueo de esquemas no HTTP, credenciales en URL, `localhost`, contenedores internos `postgres`/`redis`/`minio`, rangos RFC 1918 y fallo DNS).
  - Lector seguro de archivos `read_uploaded_file_safely` (corte inmediato HTTP 413 al superar 2 MB).
  - Validador Anti-CSWSH `verify_websocket_origin` para conexiones WebSocket.
  - Aislamiento de claves de idempotencia por alcance (`build_idempotency_key`: `idemp:{scope}:{key}`) y periodo de gracia de 5s para rotación concurrente de refresh tokens en KeyDB.
  - Bloqueo de Mass Assignment (`ConfigDict(extra="forbid")`), extracción dual `Cookie`/`Bearer` y sanitización de errores `422` en modo `production`.
- `tests/test_schemas.unit.py`:
  - Validación de esquemas Pydantic `UsuarioCreate` (datos válidos, rechazo de correo malformado con validador de correo, campos requeridos, bloqueo de campos extra).
  - Validación de `UrlEvidenciaSegura` (bloqueo de esquemas peligrosos `javascript:`, `data:`, `vbscript:` y `file:`, y aceptación de `https://`, `http://`, `s3://` y rutas relativas `/`).
  - Validación de serialización de respuesta en `UsuarioResponse` (`from_attributes`).
- `tests/test_models.unit.py`:
  - Modelado SQLAlchemy de `Usuario` (campos, defaults, flag fantasma `es_activo = False`).
  - Modelado de `Estructura` (Torres, Calles, Edificios).
  - Modelado de `Unidad` con identificador único.
  - Modelado de `ContratoOcupacion` (histórico de inquilinos y propietarios).
- `tests/test_auth.unit.py`:
  - Registro de usuarios fantasma (`POST /api/auth/register`) con mocking asíncrono de sesión DB y KeyDB.
  - Validación de unicidad de clave de idempotencia aislada por alcance (`Idempotency-Key` devolviendo 409 Conflict si está repetida).
  - Rechazo de petición sin encabezado de idempotencia (código 422).
  - Validación de usuario duplicado (correo o cédula) retornando 409 Conflict y de violación de unicidad de BD (IntegrityError) retornando 400.
  - Manejo y rollback ante fallos inesperados de base de datos (código 500).
  - Inicio de sesión (`POST /api/auth/login`) con verificación de credenciales y creación de cookie `HttpOnly` `access_token`.
  - Rechazo de inicio de sesión con credenciales inválidas (código 401).
  - Endpoint `/api/auth/me`, `/api/auth/refresh`, `/api/auth/logout`, `/api/auth/login` y seguridad `17.2`: rechazo sin credenciales (`401`), validación de firma y expiración JWT (`401`), DTO `/me` con `cedula`, `telefono` y `unidad_activa_id`, rotación de tokens + CSRF real (`X-CSRF-Token` `403`), bloqueo progresivo `/login` (`5/15m` -> `429` + anti-timing), fail-closed en KeyDB (`503`), cierre de sesión con revocación JTI + `Clear-Site-Data` e `Idempotency-Key` (`8..128` caracteres, TTL `86400s`).
  - Suite ampliada Hito 17.2 + Modern Web Guidance: **229/229 pruebas unitarias aprobadas (`99.16%` cobertura global)**, `uv audit` limpio (**0 vulnerabilidades** en 117 paquetes tras actualizar `dnspython>=2.9.2`) en contenedor Docker efímero (`make qa-unit`, `make qa-lint` con `ruff` + `mypy --strict` + `bandit` + `radon`, y empaquetado `--no-dev`).
- `tests/test_dependencies.unit.py`:
  - Dependencia `get_current_user`: rechazo sin cookie ni Bearer (401), token expirado, token adulterado y token sin `sub` (401), usuario inexistente (401) y continuación exitosa hacia el endpoint protegido.
- `tests/test_finanzas_core.unit.py` (núcleo matemático, fronteras súper estrictas para mutmut):
  - Redondeo `HALF_UP` a centavos y conversión USD/VES por la tasa del día (incluye tasa cero/negativa y moneda no soportada).
  - Regla de referencia obligatoria por método (`ZELLE`, `PAGO_MOVIL`, `TRANSFERENCIA` vs `EFECTIVO`).
  - Frontera exacta de "pago parcial vs total" (igual, excedente, acumulación de pagos previos y pago en cero).
  - Cálculo de saldo pendiente (nunca negativo) y deuda total agregada.
- `tests/test_pagos.unit.py`:
  - `POST /api/pagos/reportar`: conversión por tasa del día, idempotencia aislada por usuario (409), referencia obligatoria (400), tasa no registrada (400), recibo inexistente (404), periodo bloqueado por Candado Contable (409), moneda inválida (422), falta de `Idempotency-Key` (422) y fallo de BD (500).
  - `PUT /api/pagos/{id}/aprobar`: aplicación de pago parcial, pago total exacto y acumulación sobre saldo previo; auditoría; conflictos 404/409.
  - `PUT /api/pagos/{id}/rechazar`: motivo obligatorio (422), registro de auditoría con motivo y conflictos 404/409.
  - `GET /api/pagos/revision`: listado de pagos `EN_REVISION`.
- `tests/test_finanzas_router.unit.py`:
  - `POST/GET /api/finanzas/tasa`: alta, actualización (upsert), validación de tasa positiva (422) y 404 si no está registrada.
  - `POST /api/finanzas/egresos`: conversión multimoneda, falta de tasa (400), periodo inválido (422), tasa cero (400) y fallo de BD (500).
  - `GET /api/finanzas/resumen`: deuda total, total de egresos, egresos por categoría y estado de cobranza.
  - `POST /api/finanzas/cierre-mensual`: bloqueo de recibos/egresos, inmutabilidad del Candado Contable (409 si ya cerrado) y periodo inválido (422).
- `tests/test_hito4_operaciones.unit.py`:
  - `src/worker.py`: conversión determinista AVIF (`convertir_y_subir_avif`), cola de notificaciones en KeyDB (`encolar_notificacion_correo`) y generador idempotente diario de tareas (`generar_tareas_diarias_desde_plantillas`).
  - `src/routers/administracion.py`: generación idempotente de estructura/unidades (`POST /api/estructura/generar`), listado de unidades (`GET /api/estructura/unidades`), listado de Usuarios Fantasma (`GET /api/usuarios/pendientes`), activación/asignación de unidad (`PUT /api/usuarios/{id}/asignar`) y designación de cargos de Junta (`PUT /api/junta/cargos` validando contrato activo de `PROPIETARIO`).
  - `src/routers/incidencias.py`: listado de incidencias abiertas por prioridad (`GET /api/incidencias/abiertas`), creación idempotente (`POST /api/incidencias/crear`) y adhesión única por vecino (`POST /api/incidencias/{id}/adherir`).
  - `src/routers/operaciones.py`: plantillas y tareas del conserje con cierre automático de incidencia vinculada (`PUT /api/tareas/{id}/completar`), galería de voceros con límite estricto de 30 fotos/mes (`POST /api/voceros/fotos` devolviendo `429 Too Many Requests`), bitácora del secretario (`POST /api/bitacora/acta`, `GET /api/bitacora/historial`) y comunicados con validación Anti-SSRF (`POST /api/comunicados`, `GET /api/comunicados/recientes`).
- `tests/test_hito10_alicuotas_solvencia.unit.py`:
  - `src/security.py` y `src/redis_client.py`: validación binaria de Magic Bytes (`validate_file_magic_bytes` para PDF, PNG, JPEG, WEBP y AVIF devolviendo `415`) y revocación instantánea de sesiones en KeyDB (`revoke_user_session`, `is_user_session_revoked`, `clear_user_session_revocation`) verificada en `get_current_user` y `GET /api/auth/me`.
  - `src/routers/pagos.py`: bloqueo `HTTP 409 Conflict` ante reutilización de `(metodo, numero_referencia)` en pagos bancarios no rechazados y acreditación automática de sobrepagos en `Unidad.credito_disponible_usd`.
  - `src/routers/administracion.py` y `src/routers/finanzas.py`: actualización idempotente de alícuota y cuota fija (`PUT /api/estructura/unidades/{id}/alicuota`), fondos patrimoniales (`POST/GET /api/finanzas/fondos`), facturación mensual trimodal (`POST /api/finanzas/facturar-periodo` en modalidades `ALICUOTA`, `CUOTA_FIJA` con conciliación a fondo y `PARTES_IGUALES`), desglose de recibo (`GET /api/finanzas/recibos/{id}/desglose`) y emisión/verificación criptográfica `HMAC-SHA256` de certificados de solvencia (`POST /api/finanzas/solvencia/{unidad_id}`, `GET /api/finanzas/solvencia/verificar/{folio}`).
- `tests/test_hito11_consultas_asambleas.unit.py`:
  - `src/finanzas.py`: firma y verificación `HMAC-SHA256` de votos (`generar_firma_voto_consulta`, `verificar_firma_voto_consulta`), anonimización de IP (`calcular_ip_hash_voto`), umbrales de quórum (`umbral_quorum_por_regla`: `DOS_TERCIOS` $66.6700\%$, `MAYORIA_SIMPLE` $50.0100\%$, `UNANIMIDAD` $100.0000\%$) y motor de escrutinio ponderado por `alicuota_capturada` (`evaluar_escrutinio_consulta` para `APROBADA`, `RECHAZADA` y `SIN_QUORUM`).
  - `src/routers/consultas.py`: contención de Usuario Fantasma (`403 Forbidden`), creación idempotente de Cartas Consulta (`POST /api/consultas` validando al menos una opción aprobatoria y rechazando duplicados con `409 Conflict`), listado y detalle con recibo de voto propio (`GET /api/consultas`, `GET /api/consultas/{id}`), emisión de voto ponderado (`POST /api/consultas/{id}/votar` bloqueando inquilinos sin poder `puede_votar_asamblea=False` con `403`, fechas de cierre vencidas con `409` y doble voto por unidad con `409`) y cierre con generación atómica de acuerdo en `BitacoraActa` (`POST /api/consultas/{id}/cerrar`).
- `tests/test_hito12_accesos_paqueteria.unit.py`:
  - `src/finanzas.py` y `src/redis_client.py`: construcción, firma y verificación en tiempo constante `HMAC-SHA256` de pases QR (`construir_claims_pase_qr`, `generar_firma_pase_qr`, `construir_token_pase_qr`, `decodificar_y_verificar_token_pase_qr`) y quema atómica de nonce Anti-Replay en KeyDB (`build_qr_nonce_key`, `burn_qr_nonce`, `is_qr_nonce_burned`).
  - `src/routers/accesos.py`: emisión idempotente de pases de visita QR (`POST /api/accesos/pases`), listado (`GET /api/accesos/pases/mios`), revocación inmediata (`DELETE /api/accesos/pases/{id}`), verificación en garita (`POST /api/accesos/verificar-qr` bloqueando firmas adulteradas con `400`, pases vencidos/revocados con `409` y ataques de repetición con `409`) y cadena de custodia de paquetería (`POST /api/paqueteria/registrar`, `GET /api/paqueteria`, `PUT /api/paqueteria/{id}/entregar`).
- `tests/test_hito13_reservas_areas.unit.py`:
  - `src/routers/reservas.py`: configuración idempotente y listado de áreas sociales (`POST/GET /api/reservas/areas`), solicitud de reserva con Candado de Solvencia Estricta (`POST /api/reservas/solicitar` rechazando unidades con deuda en `Recibo` con `403 Forbidden`, bloqueando fechas ocupadas con `409 Conflict` y creando `TareaDiaria` de inspección post-evento), listado (`GET /api/reservas`) e inspección post-evento (`PUT /api/reservas/{id}/inspeccionar` completando la `TareaDiaria` del conserje).
- `tests/test_hito17_3_concurrencia_finanzas.unit.py`:
  - `src/models.py`, `src/facturacion_lph.py`, `src/routers/pagos.py`, `src/routers/finanzas.py` y `src/finanzas.py`: unicidad de `Recibo(unidad_id, periodo)` (`uq_recibo_unidad_periodo`), índice único parcial `uq_pagos_metodo_ref_activo` (excluyendo `RECHAZADO` y `NULL`), titularidad Anti-IDOR en `POST /api/pagos/reportar` (`403`), aprobación atómica con `Idempotency-Key` y bloqueos `.with_for_update()` (`PUT /api/pagos/{id}/aprobar`), bloqueo `409 Conflict` de `POST /api/finanzas/egresos` tras cierre mensual (`ReporteMensual.estado == "CERRADO"`), prorrateo por alícuotas de cuotas extraordinarias en modalidad `ALICUOTA`, validación `validar_suma_alicuotas` y quórum racional exacto `2/3` (`FRACCION_DOS_TERCIOS`).
  - Suite completa certificada Hito 17.3: **236/236 pruebas unitarias aprobadas (`99.11%` cobertura global)**, `uv audit` limpio (**0 vulnerabilidades** en 117 paquetes) en contenedor Docker efímero (`make qa-unit`, `make qa-lint` con `ruff` + `mypy --strict` + `bandit` + `radon`, arranque `--no-dev`).
- `tests/test_hito17_4_integridad_rls.unit.py`:
  - Cobertura de integridad LPH, reservas, privacidad DTO y RLS PG17: validación `fecha_cierre` (`409`), bloqueo pesimista en cierre de consultas, `jti` anti-replay en votos/solvencia y verificación live de deuda, índice parcial `uq_reserva_area_fecha_activa` + `PUT /api/reservas/{reserva_id}/cancelar` + cargo `DANOS_AREA_SOCIAL` en `FINALIZADA_CON_DANOS`, DTO dual `UnidadPublicaResponse` vs `UnidadResponse`, preservación de histórico `ContratoOcupacion`, regla LPH Junta y aislamiento multi-tenant PostgreSQL 17 (`FORCE ROW LEVEL SECURITY` en 27/27 tablas con `condominio_app_runtime`).
  - Suite completa certificada Hito 17.4–17.5: **241/241 pruebas aprobadas (`97.07%` cobertura global, `0 skipped` con `POSTGRES_TEST_URL`)**, reversibilidad `upgrade head -> downgrade base -> upgrade head`, `uv audit` (`0` CVEs), `ruff` + `mypy --strict` + `bandit` + `radon` Grade A/B y arranque `--no-dev`.
- `tests/test_hito18_worker_prod.unit.py`:
  - Cobertura de infraestructura productiva y worker real (`src/worker.py`): codificación real `Pillow` AVIF (`pillow==13.0.0`), carga MinIO S3 firmada con `AWS4-HMAC-SHA256`, normalización `MINIO_USE_SSL` (`_normalize_minio_endpoint` y `WorkerSettings.minio_use_ssl`), restricción `uq_tarea_diaria_plantilla_fecha` en `TareaDiaria` y rollback ante carrera concurrente DB, consumidor `BLPOP` SMTP `STARTTLS` con sanitización CRLF y DLQ (`queue:notifications:dlq`), loop opcional de medios, supervisor `QA-HEALTH-01` sin mocks (`run_worker_orchestrator`, heartbeat físico, aborto limpio si falla tarea obligatoria) y entradas CLI `--check-health`, `--once` y `--help`.
- `tests/test_bootstrap_cli.unit.py`:
  - Cobertura del CLI idempotente Día 0 (`src/bootstrap.py`, `python -m src.bootstrap`), `--from-env`, flags CLI sin exposición de `--password`, defaults de `BootstrapConfig` y `BootstrapResult`, promoción de Usuarios Fantasma bloqueando cuentas revocadas administrativamente, detección de conflictos, `PBKDF2` completo (`600_000` iteraciones) y aislamiento multi-tenant RLS bajo PostgreSQL 17.
- `tests/test_hito20_seguridad_rls_rbac.unit.py`:
  - Cobertura de defensa Hito 20: subclaves `HKDF-SHA256`, validación JWT `typ`/`iat`/`iss`/`aud`, KeyDB fail-closed 7d sin fugas RAM, `/logout` por `sid` y lockout Lua atómico, cierre CSRF `Cookie + Bearer dummy`, protección `/metrics`, `ALLOWED_HOSTS`/`TRUSTED_PROXY_IPS`, OSHP en `500`, anti-SSRF asíncrono y cierre RBAC/IDOR en administración, finanzas, paquetería, reservas y accesos.
- `tests/test_hito21_contabilidad_idempotencia_worker.unit.py`:
  - Cobertura de exactitud contable LPH e infraestructura productiva Hito 21: rechazo `<= 0` y micro-VES, quórum `MAYORIA_SIMPLE` estricto (`> 50.0000%`), `Decimal` acotados y `EnteroEstricto` (`BeforeValidator` JSON Schema Draft 2020-12), fusión `UPSERT` reservas ↔ `facturar-periodo`, créditos al 100%, fondos patrimoniales, bloqueo `409` de `cierre-mensual` con pagos `EN_REVISION`, *replay* HTTP `X-Idempotency-Replayed: true` y liberación en `4xx`, `/health` loopback ante `ALLOWED_HOSTS`, `POST /api/evidencias/subir`, cotas temporales en consultas y QR, bombardeo AVIF `16M px`, SigV4 RFC 3986, `BLMOVE`/`LREM`/`LTRIM` DLQ, frecuencias `PlantillaTarea` y `scripts/find_worker.py`.
- **Erradicación Anti-Mock Blindness Hito 23 (`Rule Zero`):**
  - Nuevas suites reales con `PRAGMA foreign_keys=ON` (eliminación integral de `_mock_session` y roles ficticios): `tests/test_database.unit.py`, `tests/test_facturacion_lph.unit.py`, `tests/test_redis_client.unit.py`, `tests/test_administracion.unit.py`, `tests/test_incidencias.unit.py` y `tests/test_pg17_http_concurrency.unit.py`, además de cobertura dinámica integral de las **27 tablas ORM** (`test_models.unit.py`) y esquemas Pydantic con `extra="forbid"` (`test_schemas.unit.py` / `test_security_11x.unit.py`).
  - **Suite certificada `v1.2.0` (Fase 8 — Hitos 24, 25 y 26 + Remediación Post-Auditoría):**
    - Nuevas suites: `tests/test_pdf_service.unit.py`, `tests/test_finanzas_documentos.unit.py`, `tests/test_finanzas_pdf.unit.py`, `tests/test_worker_smtp_pdf.unit.py` y `tests/test_realtime_ws.unit.py` (con `NullPool` en SQLite para aislar los event loops de `pytest-asyncio` y `TestClient`, incluyendo revocación viva `4401`, rechazo `debe_cambiar_password` y aislamiento de contratos cerrados), más ampliaciones en `test_auth.unit.py`, `test_administracion.unit.py`, `test_dependencies.unit.py`, `test_hito18_worker_prod.unit.py` (subproceso real `python -m src.worker`), `test_facturacion_lph.unit.py`, `test_redis_client.unit.py`, `test_schemas.unit.py` y `test_pg17_http_concurrency.unit.py` cubriendo las **29 tablas ORM** (`0001..0011`).
    - **`538 passed, 5 skipped`** en SQLite (`99.28%` cobertura global; `6.625` stmts, `48` missed; `100%` en `dependencies.py`, `auth_recovery_service.py`, `redis_reset_tokens.py`, `pdf_service.py`, `finanzas_documentos.py`, `realtime_pubsub.py`, `worker_media.py`, `worker_scheduler.py`), **`24 passed, 0 skipped`** en `qa-parity` sobre PostgreSQL 17 + KeyDB reales (`0001..0011` reversible + RLS en `29/29` tablas), **`ruff check`/`format` (`88` archivos)** + **`mypy --strict` (`35` archivos)** + **`bandit` (`0` hallazgos)**, **Radon Grado A estricto (`MAX_GRADE = 1`, `CC <= 5`, `MI >= A`)**, **Mutmut íntegro `21/21` módulos** (`90.17%` MSI global `3.405/3.776`, todos `>= 81.30%`, incluyendo `auth_recovery_service.py` `91.55%`, `dependencies.py` `85.02%` y `redis_reset_tokens.py` `85.25%`), **Schemathesis `77/77` operaciones (`11.527/11.527` casos + `154/154` escenarios stateful)**, **OWASP ZAP DAST** (`zap.yaml` no-root, `103 URLs`, **`0 WARN-NEW / 0 FAIL-NEW`**, `PASS: 62`), **Caos Pumba (`netem 500ms ± 50ms`) + Locust** (`2.310` reqs incluyendo **`226` checks autenticados `WS /ws/notificaciones [ping/pong]`**, **`0.00%` fallos**, `38.72 req/s`, `p50 1000ms`) y validación externa estricta con `pypdf` + prueba E2E viva sobre los `6` servicios de `docker-compose.yml`.

  - **Fase 9 — Hito 27 (Rol Técnico `ADMINISTRADOR` Día 0 y Diagnóstico Multi-Componente sin SIEM):**
    - Nueva suite `tests/test_diagnostico.unit.py` + extensiones en `test_bootstrap_cli.unit.py`, `test_dependencies.unit.py`, `test_schemas.unit.py`, `test_hito4_operaciones.unit.py` y `test_hito13_reservas_areas.unit.py`: certifica sanitización *Zero-Leak* (`diagnostico_sanitizador.py` `100%` cov / `90.62%` MSI), las `6` sondas vivas (`diagnostico_sondas.py` `99%` cov / `94.92%` MSI), buffers circulares `INFO+` de `500` líneas y re-encolado cronológico thread-safe y deduplicado ante fallos transitorios de KeyDB (`diagnostico_service.py` `99%` cov / `80.61%` MSI; `worker.py` `99%` cov / `88.57%` MSI), paquetes `.zip` y `.tar.gz` con replay idempotente, acceso exclusivo `ADMINISTRADOR` (`403` para `PRESIDENTE` y demás roles), personalización Día 0 de plantillas de tareas (`POST /api/tareas/plantillas`) y áreas sociales (`POST /api/reservas/areas`) y bloqueo LPH/contable (`403`) en voto, pagos, cierre contable y tareas diarias.
    - **Totales verificados (`Rule Zero`):** **`558 passed, 5 skipped` (`99.30%` cobertura; `7.273` stmts, `51` missed)**, **`25 passed, 0 skipped`** en `qa-parity` PG17 (`29` tablas, `0001..0011` reversible), **`ruff` (`93` archivos)** + **`mypy --strict` (`39` archivos)** + **`bandit` (`0`)** + **Radon Grado A (`39` archivos)** + **`uv audit` (`0` CVEs en `117` paquetes)**, **Mutmut `84.23%` MSI combinado (`diagnostico_service.py` `80.61%` `237/294` + `worker.py` `88.57%` `217/245`)** y **`112/112` Karate API BDD** (`33/33` `api_test.feature` + `79/79` `phase8_api_test.feature` incluyendo Escenarios `78–79`).
  - **Fase 10 — Hito 28 (Feature Flags 9 Módulos, Estructura 4 Tipos y Coordenadas GPS — Migración `0012`):**
    - Nueva suite `tests/test_configuracion_flags.unit.py` + extensiones en `test_schemas.unit.py`, `test_models.unit.py`, `test_bootstrap_cli.unit.py`, `test_hito17_4_integridad_rls.unit.py` y `test_realtime_ws.unit.py`: certifica `GET/PUT /api/sistema/configuracion/funciones`, caché KeyDB `condo:config:{id}`, evento WS `CONFIGURACION_ACTUALIZADA`, recuperación ante `IntegrityError`, bloqueo `403` en los `9` módulos preservando datos históricos, unificación `EDIFICIO -> TORRE`, validación previa al redondeo y anti-overflow (`1e30`) de coordenadas GPS y aislamiento `condominio_id`/RLS en generación y actualización de estructuras.
    - **Totales verificados (`Rule Zero`):** **`568 passed, 5 skipped` (`99.30%` cobertura; `7.596` stmts, `53` missed)**, **`25 passed, 0 skipped`** en `qa-parity` PG17 (`30` tablas, `0001..0012` reversible), **`ruff` (`97` archivos)** + **`mypy --strict` (`41` archivos)** + **`bandit` (`0`)** + **Radon Grado A (`41` archivos)**, **Mutmut `93.53%` MSI (`578/618`, `0` timeouts)** en los `4` módulos tocados (`bootstrap.py` `96.73%`, `schemas_validators.py` `95.77%`, `realtime_pubsub.py` `89.86%`, `configuracion_service.py` `87.10%`) y **`114/114` Karate API BDD** (`33/33` + `81/81` incluyendo Escenarios `80–81`).
  - **Fase 10 — Hito 29 (Alta Directa de Usuarios e Importación Masiva CSV con `SAVEPOINT` y Anti-CSV-Injection):**
    - Nueva suite `tests/test_importacion_csv.unit.py` + extensiones en `test_schemas.unit.py`: certifica `importacion_csv_parser.py` (`100%` cov, `88.12%` MSI), `importacion_csv_service.py` (`99%` cov, `75.30%` MSI), `importacion_unidades_csv_service.py` (`99%` cov, `85.79%` MSI), `POST /api/usuarios`, `GET /api/usuarios/plantilla-csv`, `POST /api/usuarios/importar-csv`, `GET /api/estructura/unidades/plantilla-csv` y `POST /api/estructura/unidades/importar-csv?actualizar_existentes=false|true`, con `SAVEPOINT` por fila, aritmética `Decimal`, Anti-CSV-Injection, SMTP condicional y barrera RBAC.
    - **Totales verificados (`Rule Zero`):** **`578 passed, 5 skipped` (`99.31%` cobertura; `8.146` stmts, `56` missed)**, **`ruff` (`101` archivos)** + **`mypy --strict` (`44` archivos)** + **`bandit` (`0`)** + **Radon Grado A (`44` archivos)**, **Mutmut `83.17%` MSI (`435/523`, `1` timeout)** en los `3` módulos CSV y **`116/116` Karate API BDD** (`33/33` + `83/83` incluyendo Escenarios `82–83`).
  - **Fase 10 — Hito 30 (Mi Cuenta, 2FA TOTP `AES-256-GCM` + `SEC-16`, Timeout Dual KeyDB y Cierre `v1.3.0`):**
    - Nueva suite `tests/test_cuenta_seguridad_2fa.unit.py` + extensiones en `test_pg17_http_concurrency.unit.py` (prueba unmocked `SEC-16` KeyDB `GETDEL` paralelo `[200, 401]` y expiración real `session_idle:{sid}` -> `401`), `test_bootstrap_cli.unit.py` (`--reset-2fa`), `test_diagnostico.unit.py` (redacción TOTP/`otpauth://`/`recovery_codes`/`challenge_id`), `test_redis_client.unit.py`, `test_administracion.unit.py`, `test_main.unit.py` y `test_schemas.unit.py`: certifica `totp_service.py` (`99%` cov, `86.75%` MSI), `session_idle_guard.py` (`100%` cov, `86.30%` MSI), `redis_mfa_session.py` (`99%` cov, `80.29%` MSI), `cuenta_seguridad_service.py` (`100%` cov, `74.37%` MSI), `routers/cuenta.py` (`100%` cov), `bootstrap.py` (`99%` cov, `92.58%` MSI) y `diagnostico_sanitizador.py` (`99%` cov, `90.61%` MSI).
    - **Totales verificados `v1.3.0` (`Rule Zero`):** **`598 passed, 6 skipped` (`99.28%` cobertura; `9.049` stmts, `65` missed)**, **`28 passed, 0 skipped`** en `qa-parity` PG17 + KeyDB (`30` tablas, `0001..0013` reversible), **`ruff` (`108` archivos)** + **`mypy --strict` (`49` archivos)** + **`bandit` (`0`, `16.635` líneas)** + **Radon Grado A (`49/49` archivos)** + **`uv audit` (`0` CVEs en `118` paquetes)**, **Mutmut `85.37%` MSI (`1.027/1.203`, `0` timeouts)** en los `6` módulos Hito 30 (`80.44%` en los `4` nuevos) y **`118/118` Karate API BDD** (`33/33` + `85/85` incluyendo Escenarios `84–85`).

---

## 2. Pruebas BDD, Paridad PostgreSQL 17, Caos y Resiliencia

- `test/api_test.feature` + `test/phase8_api_test.feature`: **118 escenarios funcionales** (`33/33` base + `85/85` Fases 8–10) en Gherkin ejecutados por Karate Labs de caja negra contra la API viva (`make qa-bdd`, **118/118 pass**, `0` fallos): cubren los **13 routers**, rol `ADMINISTRADOR` Día 0, feature flags, coordenadas GPS, alta directa y carga masiva CSV, autogestión `/api/auth/me/*`, 2FA TOTP `/api/auth/2fa/*` y `/api/auth/login/2fa`, reset 2FA asistido, keepalive de inactividad, diagnóstico sin SIEM, recuperación de contraseña, multi-inmueble, estacionamientos/maleteros, PDF `PRELIMINAR`/`OFICIAL`/solvencia y contención RBAC/IDOR aislados por UUID.
- `make qa-parity`: Verificación de paridad real entre `alembic upgrade head` sobre `postgres:17-alpine` y las **30 tablas** de los modelos SQLAlchemy (`../.agents/scripts/verify_alembic_orm_parity.py`, `0001..0013` reversible) junto a pruebas HTTP/concurrencia reales, bootstrap `ADMINISTRADOR` y prueba unmocked `SEC-16` (`GETDEL` + `session_idle:{sid}`) contra PG17 + KeyDB (`28 passed, 0 skipped`).
- `tests/locustfile.py`: Perfil de carga real autenticado con sesión, control `401` y tarea RFC 6455 WebSocket `WS /ws/notificaciones [ping/pong]` (`qa-chaos`: `2.310` reqs / `226` WS, `0.00%` fallos bajo Pumba `netem 500ms ± 50ms` activo gracias a validación paralela en KeyDB pre-DB y `--timeout-keep-alive 30`).

---

## 3. Ejecución Efímera en Docker

Todas las pruebas se ejecutan utilizando contenedores efímeros sin dependencias instaladas en el host mediante `backend/Makefile`:

```bash
make qa-unit         # Pruebas unitarias + cobertura (mínimo 95% -> 99.28%, 598 passed)
make qa-lint         # Ruff (108 archivos) + Mypy (--strict, 49 archivos) + Bandit (SAST)
make qa-complexity   # Radon Grado A (CC <= 5, MI >= A en 49/49 archivos de src/)
make qa-deps         # Auditoría de vulnerabilidades en dependencias (uv audit -> 0 CVEs en 118 pkgs)
make qa-parity       # Paridad real Alembic <-> ORM (30 tablas, 0001..0013) + PG17 + KeyDB (28 passed, 0 skipped)
make qa-bdd          # Escenarios BDD Gherkin con Karate Labs (118/118 pass)
make qa-profile      # Perfilado de CPU con sidecar py-spy (SYS_PTRACE aislado) bajo carga Locust
make qa-infra        # Auditoría Trivy IaC + FS (HIGH/CRITICAL = 0)
make qa-mutation     # Pruebas de mutación (Mutmut >= 80% -> 85.37% MSI Hito 30 / 90.17% baseline)
make qa-contracts    # Fuzzing OpenAPI (Schemathesis -> 77/77 ops, 11.527 casos, 0 fallos)
make qa-dast         # Seguridad dinámica (OWASP ZAP con zap.yaml no-root -> 103 URLs, 0/0)
make qa-chaos        # Ingeniería del Caos (Pumba + Locust + WS /ws/notificaciones -> 2.310 reqs, 0% fallos)
make qa-all          # Pipeline integral
```
