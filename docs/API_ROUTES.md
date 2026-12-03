# Mapa de Vistas (GUI) y Rutas API
**Proyecto:** Condominio App
**Versión:** 1.3.1 (Fase 10 Completa — Hitos 28, 29 y 30: Feature Flags, Mapa Leaflet/OSM, Pie Global, Alta Directa/CSV, Mi Cuenta, 2FA TOTP `AES-256-GCM` y Timeout Dual)
**Inventario Verificado:** `28` rutas nombradas Vue 3 (`frontend/src/router/index.ts`, más redirección `/` $\to$ `/dashboard` y `6` alias) · `100` endpoints HTTP REST (`99` operaciones OpenAPI + `GET /metrics`) + `1` canal WebSocket (`WS /ws/notificaciones`) en `13` routers FastAPI

Este documento integra la navegación del Frontend (Vue 3), el diseño de la Interfaz Gráfica (UI/UX) y los Endpoints del Backend (FastAPI) requeridos para cada pantalla.

*Nota de Diseño General:* El layout principal en móviles utiliza una **Bottom Navigation Bar** y un cajón lateral `<dialog>` (`MobileNavDrawer`) con botón **Salir** y selector global de unidad activa en `< 768px`. En escritorio, muta a un **Sidebar** lateral con selector multi-inmueble e indicador de conexión en tiempo real (`#ws-connection-badge`). Toda mutación protegida por `IdempotentAPIRoute` (`Idempotency-Key` `8..128` caracteres, scope `idemp:{condominio_id}:{usuario_id}:{scope}:{key}`) aplica *replay* determinista en `2xx` (`X-Idempotency-Replayed: true`), rechaza cambios de cuerpo (`409`) y libera la clave en `4xx`/`5xx`. Todos los listados `GET` soportan paginación acotada (`limit=1..100`, `offset=0..1_000_000`).

---

## 1. Módulo de Autenticación y Registro

### 🖥️ Vista: Pantalla de Inicio de Sesión, Registro, Recuperación y Autogestión de Cuenta (`/mi-cuenta`)
* **Ruta Vue:** `/login` | `/register` | `/recuperar-clave` (`ForgotResetPasswordView.vue`) | `/cambiar-clave-obligatorio` (`ForceChangePasswordView.vue`) | `/mi-cuenta` (`AccountSecurityView.vue`)
* **Diseño GUI (Registro, Recuperación, 2FA y Autogestión):** 
  * Formulario público: Nombre, Cédula, Correo, Teléfono.
  * Selectores: Buscador de Unidad (Ej. "A-42") y un selector de estatus inicial ("Soy Propietario" / "Soy Inquilino").
  * **Recuperación Autoservicio, 2FA en Login y Cambio Obligatorio:** Enlace `#link-forgot-password` hacia `/recuperar-clave`, paso interactivo 2FA (`verify` / `enroll` con QR SVG local y códigos de respaldo) en `/login`, banner `#login-idle-timeout-banner` tras cierre por inactividad (`?reason=idle_timeout`), y redirección forzosa a `/cambiar-clave-obligatorio` cuando `debe_cambiar_password = true`.
  * **Mi Cuenta (`/mi-cuenta`):** `3` pestañas accesibles (*Datos y Correo*, *Contraseña*, *Autenticación 2FA*) con actualización de perfil, cambio de correo en dos pasos con código temporal, cambio de contraseña voluntario, activación/desactivación de 2FA TOTP (QR SVG local + entrega única/descarga `.txt` de `8` códigos de respaldo) y aviso de política cuando `exigir_2fa_privilegiados` está activo.
  * **Guardia de Inactividad Multi-Pestaña:** Diálogo nativo `<dialog id="dialog-idle-session-warning" closedby="none">` con cuenta regresiva de `60s`, botón **"Continuar sesión"** (`POST /api/auth/keepalive`) y sincronización entre pestañas (`BroadcastChannel` + `localStorage`).
  * **Pantalla de Bloqueo:** Al completar el registro, el usuario es redirigido a `/espera-aprobacion` con un mensaje fijo: *"Registro completado. Esperando validación de la Junta"*.
* **Endpoints FastAPI:**
  * `POST /api/auth/login`: Autentica con lockout Lua atómico (`5` fallos / IP y `10` globales / cuenta en `15m` -> `429`), preservación de revocaciones administrativas activas (`403`), mitigación anti-timing (`DUMMY_PASSWORD_HASH`), desafío `SEC-16` (`requiere_2fa`, `modo_2fa`: `verify`/`enroll`, `challenge_id`) cuando el usuario tiene 2FA activo o aplica `exigir_2fa_privilegiados`, y entrega JWT (`access_token` + `refresh_token` con `idle: true` y ventana `session_idle:{sid}` en KeyDB) en cookies `HttpOnly` junto con `csrf_token` (`X-CSRF-Token`) y `debe_cambiar_password`.
  * `POST /api/auth/login/2fa`: Completa el desafío `SEC-16` (`mfa_challenge:{id}`, TTL `300s`, máx. `5` intentos, consumo atómico `GETDEL` en KeyDB) validando código TOTP de `6` dígitos o código de recuperación de un solo uso (o confirmando enrolamiento obligatorio) y emite la sesión completa.
  * `POST /api/auth/keepalive`: Renueva explícitamente la ventana deslizante de inactividad `session_idle:{sid}` en KeyDB y retorna los segundos restantes.
  * `PUT /api/auth/me/perfil`: Actualiza nombre y teléfono del usuario autenticado. *[Header: `Idempotency-Key`]*
  * `PUT /api/auth/me/password`: Cambio voluntario de contraseña verificando clave actual, incrementando `session_epoch` y revocando otras sesiones. *[Header: `Idempotency-Key`]*
  * `PUT /api/auth/me/correo`: Solicita cambio de correo con verificación de contraseña actual, emitiendo código de `6` dígitos (`email_change:{uid}`, TTL `900s`) por SMTP al nuevo correo. *[Header: `Idempotency-Key`]*
  * `POST /api/auth/me/correo/confirmar`: Confirma el código temporal de cambio de correo y actualiza la dirección verificando unicidad. *[Header: `Idempotency-Key`]*
  * `POST /api/auth/2fa/iniciar`: Inicia el enrolamiento TOTP (`totp_enroll:{uid}`, TTL `600s`) verificando contraseña actual y devolviendo `otpauth_uri` + secreto manual. *[Header: `Idempotency-Key`]*
  * `POST /api/auth/2fa/confirmar`: Verifica el código TOTP de `6` dígitos, cifra el secreto con `AES-256-GCM` en BD y entrega una única vez `8` códigos de recuperación (`HMAC-SHA256`). *[Header: `Idempotency-Key`]*
  * `POST /api/auth/2fa/desactivar`: Desactiva 2FA verificando contraseña + TOTP (bloqueado `403` si `exigir_2fa_privilegiados` aplica al rol) e incrementa `session_epoch`. *[Header: `Idempotency-Key`]*
  * `POST /api/auth/register`: Crea usuario "Fantasma" verificando existencia de la unidad solicitada (`404 Not Found`). *[Header: `Idempotency-Key` `8..128` caracteres, TTL `86400s`]* -> Dispara notificación por correo.
  * `POST /api/auth/refresh`: Rota el par `access_token` / `refresh_token` con periodo de gracia concurrente de `5s`, revoca el `sid` completo ante reuso tardío (`401`), preserva `debe_cambiar_password`, `unidad_activa_id` y `unidades_ocupadas` en la respuesta y rota `X-CSRF-Token`.
  * `POST /api/auth/logout`: Revoca individualmente la sesión activa del dispositivo (`sid` y `jti`) en KeyDB (cerrando también cualquier `WS /ws/notificaciones` activo con `4401`), purga cookies y emite `Clear-Site-Data: "cookies", "storage", "cache"`.
  * `GET /api/auth/me`: Retorna perfil DTO completo (`id`, `nombre`, `cedula`, `correo`, `telefono`, `es_activo`, `rol`, `debe_cambiar_password`, `unidad_activa_id`, `unidades_disponibles`) y rehidrata la cookie/cabecera `X-CSRF-Token`.
  * `POST /api/auth/forgot-password`: Aplica enfriamiento por correo en KeyDB (`TTL 60s`, *fail-closed* `503` en producción), genera token aleatorio SHA-256 (`TTL <= 900s` en KeyDB) y encola envío SMTP manteniendo respuesta uniforme anti-enumeración (`200`).
  * `POST /api/auth/reset-password`: Consume atómicamente el token de un solo uso (`401` si es inválido/expirado), actualiza clave, limpia contadores de lockout (`login_fail:*`) e incrementa `session_epoch` (`sv`) revocando sesiones anteriores.
  * `POST /api/auth/change-password`: Única mutación habilitada para usuarios activos con `debe_cambiar_password = true` (mientras el resto de rutas privadas y `WS /ws/notificaciones` bloquean con `403`/cierre); rechaza contraseña idéntica a la actual (`400`), limpia `debe_cambiar_password`, incrementa `session_epoch` y emite un nuevo par de tokens. *[Header: `Idempotency-Key`]*
  * `PUT /api/auth/unidad-activa`: Exige usuario activo sin cambio de clave pendiente (`403`) y cambia el inmueble activo (`unidad_activa_id`) validando `ContratoOcupacion` vigente (`403` sin contrato activo). *[Header: `Idempotency-Key`]*

---

## 2. Dashboard Financiero (Inicio)

### 🖥️ Vista: Resumen y Cartelera
* **Ruta Vue:** `/dashboard` (alias `/inicio`; `/` redirige a `/dashboard`)
* **Diseño GUI:**
  * **Cabecera:** Logo, saludo al usuario y **Tasa de Cambio del Día**.
  * **Banner Condicional:** Si el día actual es entre el 1 y el 10, muestra una tarjeta destacada: *"📊 Cierre Financiero disponible"*.
  * **Carrusel de Comunicados:** Deslizable horizontalmente con los anuncios de la junta (soporta enlaces a WhatsApp/Webs).
  * **Cuerpo Central (Tabs):**
    * *Tab 1 (Estado de Cobranza):* Lista tipo semáforo (Verde: solventes, Rojo: deudores). La unidad del usuario aparece de primera.
    * *Tab 2 (Relación de Gastos):* Gráfica de dona dividida por categorías y lista de facturas.
  * **Botón Flotante (FAB):** Botón principal para `"Pagar / Reportar"`.
* **Endpoints FastAPI:**
  * `GET /api/finanzas/tasa`: Obtiene la tasa de cambio USD/VES vigente del día.
  * `GET /api/finanzas/resumen`: Devuelve deuda y egresos por categoría, con `estado_cobranza` completo para roles de Junta/Cobranza, filtrado a las unidades activas propias para residentes y vacío (`[]`) para `CONSERJE`.
  * `GET /api/comunicados/recientes`: Lista los comunicados activos de la cartelera.

---

## 3. Flujo de Reporte de Pagos

### 🖥️ Vista: Wizard de Pago
* **Ruta Vue:** `/finanzas/reportar-pago` (alias `/pagar`)
* **Diseño GUI (Proceso Paso a Paso):**
  * **Paso 1:** Selección de recibo pendiente, monto y selector `VES`/`USD` (conversión automática según tasa BCV vigente).
  * **Paso 2:** Selección de Método (`PAGO_MOVIL`, `TRANSFERENCIA`, `ZELLE`, `EFECTIVO`). *Regla UI: Si no es `EFECTIVO`, exige Número de Referencia (mínimo 4 caracteres).*
  * **Paso 3:** Subida opcional de comprobante (`AVIF`, `WebP`, `PNG`, `JPG` o `PDF`, $\le 2\text{ MB}$) y confirmación.
  * **Botón Final:** "Confirmar y Enviar Pago". Bloquea el envío concurrente mediante `useIdempotency`.
* **Endpoints FastAPI:**
  * `POST /api/evidencias/subir`: Ingesta previa opcional (`FormData` multipart con `categoria=comprobantes`) antes de reportar.
  * `POST /api/pagos/reportar`: Registra el pago (con campo opcional `url_comprobante` devuelto en `PagoResponse`) y la tasa del día exacto tras verificar titularidad activa en `ContratoOcupacion` (anti-IDOR, salvo roles `TESORERO`/`PRESIDENTE`) y unicidad parcial `uq_pagos_metodo_ref_activo` en `(metodo_pago, numero_referencia)` (`409 Conflict`). **Requiere campo `numero_referencia` en el payload si el método no es efectivo.** *[Header: Idempotency-Key]* -> Worker convierte imagen a AVIF.

---

## 4. Panel de Tesorería (Aprobaciones y Cierre)

### 🖥️ Vistas: Pagos Pendientes y Cierre de Mes
* **Ruta Vue:** `/tesoreria/pagos` (alias `/admin/pagos-revision`), `/tesoreria/cierre` (alias `/admin/finanzas`)
* **Diseño GUI:**
  * **Pagos Pendientes:** Lista de Tarjetas (Cards) expandibles (Acordeón). Al expandir, muestra el comprobante y cálculos. Dos botones grandes: `[ APROBAR ]` y `[ RECHAZAR ]`.
  * *Flujo de Rechazo:* Si pulsa rechazar, se oculta la evidencia y aparece un Modal `<dialog>` exigiendo escribir el "Motivo" para habilitar la confirmación.
  * **Cierre de Mes:** Presenta tres paneles operativos: registro de Tasa Oficial BCV del Día, registro de Gasto / Egreso multimoneda y ejecución inmutable del Candado Contable mediante `<dialog>` de confirmación; al cerrar, oficializa recibos y habilita descarga/reenvío PDF `OFICIAL` vía SMTP.
* **Endpoints FastAPI:**
  * `POST /api/finanzas/tasa` y `GET /api/finanzas/tasa`: Registra/actualiza y consulta la tasa oficial USD/VES. *[Header: Idempotency-Key]*
  * `POST /api/finanzas/egresos`: Registra gastos operativos y egresos multimoneda (descontando del `FondoCondominio` `RESERVA_LEGAL` cuando `es_gasto_comun=false`) con validación de factura segura y bloqueo `409 Conflict` por Candado Contable (`ReporteMensual.estado == "CERRADO"`). *[Header: Idempotency-Key]*
  * `GET /api/pagos/revision`: Lista paginada (`limit`/`offset`) de pagos pendientes.
  * `PUT /api/pagos/{id}/aprobar`: Cambia estado con bloqueos pesimistas `.with_for_update()` (`PagoReportado`, `Recibo`, `Unidad`) y audita. *[Header: Idempotency-Key]*
  * `PUT /api/pagos/{id}/rechazar`: Requiere `motivo`, `.with_for_update()` y registra `AuditoriaRecibo`. *[Header: Idempotency-Key]*
  * `POST /api/finanzas/cierre-mensual`: Acción inmutable bloqueada con `409` mientras existan pagos `EN_REVISION`. Bloquea registros del mes y oficializa el periodo. *[Header: Idempotency-Key]*

---

## 5. Embudo de Incidencias ("Me Sumo")

### 🖥️ Vista: Feed de Reportes y Adhesión
* **Ruta Vue:** `/incidencias`
* **Diseño GUI:**
  * **Feed de Incidencias:** Estilo Instagram con tarjetas. Muestra foto, área, y un contador de afectados (*"🔥 12 vecinos"*).
  * **Botón Adherir:** Debajo de cada tarjeta, un botón `"Me Sumo"`. Al pulsarlo, el contador sube visualmente.
  * **Nuevo Reporte:** Solo al hacer scroll hasta el final del feed aparece el botón `"Crear nuevo reporte"`. Pide ubicación, descripción y foto.
* **Endpoints FastAPI:**
  * `GET /api/incidencias/abiertas`: Lista reportes de los últimos 7 días.
  * `POST /api/incidencias/{id}/adherir`: Suma el usuario actual al reporte.
  * `POST /api/incidencias/crear`: Nuevo reporte. *[Header: Idempotency-Key]* -> Worker notifica a la Junta.

---

## 6. Panel de Administración y Configuración

### 🖥️ Vistas: Estructura, Usuarios y Junta
* **Ruta Vue:** `/admin/estructura`, `/admin/usuarios` (alias `/admin/usuarios-pendientes`), `/admin/junta`
* **Diseño GUI:**
  * **Constructor:** Formulario unificado de `4` tipos (`TORRE` *"Torre / Edificio"*, `BLOQUE`, `MANZANA`, `CALLE`), coordenadas GPS opcionales con mapa interactivo **Leaflet + OpenStreetMap**, edición de alícuota (%) y cuota fija por unidad, gestión de puestos de estacionamiento/maleteros y sección **Importar Unidades CSV** (switch *"Actualizar existentes"*, descarga de plantilla, vista previa y resultados por fila con `SAVEPOINT`).
  * **Bandeja de Usuarios:** `4` pestañas accesibles (*Pendientes*, *Crear Usuario*, *Importar CSV*, *Usuarios Activos*): aprobación de Usuarios Fantasma, alta directa activa con contraseña temporal autogenerada (`>= 12` chars) o manual + descarga única CSV, carga masiva CSV (`<= 2 MB`, máx. `500` filas, `SAVEPOINT` fila por fila, Anti-CSV-Injection) y asignación de contraseñas temporales con cambio obligatorio (`POST /api/usuarios/{id}/reset-password-temporal`).
  * **Composición de Junta:** Asignación de cargos (`PRESIDENTE`, `VICEPRESIDENTE`, `TESORERO`, `SECRETARIO`, `VOCERO`) exclusiva de `ADMINISTRADOR` y `PRESIDENTE`.
* **Endpoints FastAPI:**
  * `GET /api/estructura/unidades`: Lista las unidades con DTO dual: `UnidadResponse` completo (`alicuota`, `cuota_fija_usd`, `credito_disponible_usd`, estacionamientos/maleteros) exclusivo para roles de Junta/Cobranza (`ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE`, `TESORERO`, `SECRETARIO`, `VOCERO`), y `UnidadPublicaResponse` (`id`, `identificador`, `estructura_id`) para residentes, Usuarios Fantasma y anónimos.
  * `POST /api/estructura/generar`: Crea sectores (`TORRE`/`BLOQUE`/`MANZANA`/`CALLE`, alias `EDIFICIO -> TORRE`), coordenadas GPS opcionales y unidades con su identificador.
  * `GET /api/estructura/estructuras` y `PUT /api/estructura/{estructura_id}/coordenadas`: Listan estructuras físicas y actualizan pareja GPS `(latitud, longitud)` (`ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE`).
  * `GET /api/estructura/unidades/plantilla-csv` y `POST /api/estructura/unidades/importar-csv?actualizar_existentes=false`: Descarga de plantilla y carga masiva CSV de unidades/estructuras/estacionamientos (`|`) y maleteros con `SAVEPOINT` y `Decimal` (`ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE`).
  * `GET /api/estructura/complementos`: Lista puestos de estacionamiento y maleteros (global para Junta; filtrado por unidad propia para residentes).
  * `POST /api/estructura/estacionamientos`, `PUT /api/estructura/estacionamientos/{puesto_id}`, `DELETE /api/estructura/estacionamientos/{puesto_id}`: CRUD de puestos de estacionamiento (`ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE`).
  * `POST /api/estructura/maleteros`, `PUT /api/estructura/maleteros/{maletero_id}`, `DELETE /api/estructura/maleteros/{maletero_id}`: CRUD de maleteros (`ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE`).
  * `GET /api/usuarios/pendientes` y `GET /api/usuarios/activos`: Listan "Fantasmas" pendientes y usuarios activos del condominio.
  * `POST /api/usuarios`, `GET /api/usuarios/plantilla-csv` y `POST /api/usuarios/importar-csv`: Alta directa activa (`debe_cambiar_password=True`, unidad opcional, `CONSERJE` activo sin unidad, bloquea `ADMINISTRADOR` y escalación `VICEPRESIDENTE -> PRESIDENTE`), descarga de plantilla y carga masiva CSV (`<= 2 MB`, `500` filas, `SAVEPOINT`, Anti-CSV-Injection y correo SMTP opcional).
  * `PUT /api/usuarios/{id}/asignar`: Asigna unidad, rol y activa al usuario.
  * `POST /api/usuarios/{usuario_id}/reset-password-temporal`: Asigna clave temporal, activa `debe_cambiar_password` y revoca sesiones previas (`ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE`, impidiendo a `VICEPRESIDENTE` resetear al `PRESIDENTE`).
  * `PUT /api/junta/cargos`: Actualiza la composición de la junta.

---

## 7. Módulo de Operaciones (Conserjería y Voceros)

### 🖥️ Vistas: Tablero de Tareas y Galerías
* **Ruta Vue:** `/operaciones/tareas` (alias `/conserje/tareas`), `/voceros/galeria`
* **Diseño GUI:**
  * **Gestión Tareas (Presidente):** Creador con botones tipo pastilla para frecuencia (`Única`, `Diaria`, `Semanal`, `Mensual`).
  * **App Conserje:** Checklist diario ultra minimalista. Círculos grandes para hacer *check-off*. Permite adjuntar foto (AVIF) como evidencia de cumplimiento.
  * **Vista Tareas (Propietarios):** Panel de solo lectura para ver el avance del conserje.
  * **Galería Voceros (Modo Subida):** Botón gigante y contador *"X / 30 fotos este mes"*.
  * **Galería Voceros (Modo Público):** Cuadrícula de fotos (Grid) agrupada por áreas para que los propietarios vean el estado físico del conjunto.
* **Endpoints FastAPI:**
  * `POST /api/tareas/plantillas`: `ADMINISTRADOR` (configuración inicial Día 0), `PRESIDENTE` y `VICEPRESIDENTE` crean asignaciones periódicas.
  * `POST /api/tareas/diarias` y `POST /api/tareas/generar-diarias`: `PRESIDENTE` y `VICEPRESIDENTE` crean una tarea puntual o generan las tareas diarias a partir de plantillas activas (`ADMINISTRADOR` bloqueado con `403`).
  * `GET /api/tareas/diarias`: Checklist del día en curso.
  * `PUT /api/tareas/{id}/completar`: Conserje marca como lista (acepta URL de foto opcional).
  * `POST /api/evidencias/subir`: Ingesta binaria segura (`application/octet-stream` o `multipart/form-data`, $\le 2\text{ MB}$ y verificación de *Magic Bytes* + Pillow) que encola conversión AVIF/S3 en KeyDB (`202 ENCOLADO`; conectado en `PaymentWizardView`, `IncidentsFeedView` y `SpokespersonGalleryView`, Hito 22). *[Header: Idempotency-Key]*
  * `POST /api/voceros/fotos`: Sube AVIFs (Límite: 30 con bloqueo pesimista `.with_for_update()`). *[Header: Idempotency-Key]*
  * `GET /api/voceros/galeria`: Lista fotos del mes en curso organizadas por área.

---

## 8. Bitácora del Secretario

### 🖥️ Vista: Actas y Reuniones
* **Ruta Vue:** `/secretaria/bitacora`
* **Diseño GUI:**
  * **Editor:** Formulario simple (Fecha, Hora, Ubicación) y caja de texto con formato básico (negritas, viñetas).
  * **Vista Pública:** Línea de tiempo (Timeline) vertical con el resumen histórico de actas para lectura de todos los propietarios.
* **Endpoints FastAPI:**
  * `POST /api/bitacora/acta`: Guarda una nueva acta o minuta.
  * `GET /api/bitacora/historial`: Devuelve la lista ordenada por fecha.
  * `POST /api/comunicados`: Publica comunicados oficiales en la cartelera vecinal con validación segura de enlace (`ruta interna` o `https://`).
  * `GET /api/comunicados/recientes`: Lista comunicados activos para la cartelera en `/dashboard`.

---

---

## 9. Motor de Alícuotas, Facturación Mensual LPH y Solvencia Digital (Fase 4 — Spec 07 — Implementado en Hito 10)

### 🖥️ Vistas: Facturación Trimodal y Certificado de Solvencia
* **Rutas Vue:** `/tesoreria/facturacion`, `/finanzas/solvencia`
* **Diseño GUI:**
  * **Facturación Mensual (`BillingGeneratorView.vue`):** Selector de modalidad (`ALICUOTA` mediante el *Método del Resto Mayor / Hamilton*, `CUOTA_FIJA` mensual con conciliación automática de superávit/déficit hacia `FondoCondominio`, y `PARTES_IGUALES`), gestión de fondos patrimoniales, aplicación automática de saldo a favor (`credito_disponible_usd`) y modal de desglose de recibos (`ReceiptBreakdownModal.vue`).
  * **Solvencia Digital (`SolvencyCertificateView.vue`):** Emisión de Certificado Digital de Solvencia para unidades con deuda cero ($0.00\text{ USD}$) con sello QR firmado (`HMAC-SHA256`) y verificador público de autenticidad.
* **Endpoints FastAPI:**
  * `PUT /api/estructura/unidades/{id}/alicuota`: Actualiza el porcentaje de participación (`alicuota`) y la cuota fija diferenciada (`cuota_fija_usd`) de la unidad. *[Header: Idempotency-Key]*
  * `POST /api/finanzas/fondos` y `GET /api/finanzas/fondos`: Gestión de fondos patrimoniales y de reserva. *[Header: Idempotency-Key]*
  * `POST /api/finanzas/facturar-periodo`: Emite o fusiona vía `UPSERT` recibos mensuales únicos por `(unidad_id, periodo)` (`uq_recibo_unidad_periodo`, integrando cargos preliminares `USO_AREA_SOCIAL`/`DANOS_AREA_SOCIAL`) bajo modalidad `ALICUOTA`, `CUOTA_FIJA` o `PARTES_IGUALES`, valida `validar_suma_alicuotas`, prorratea cuotas extraordinarias y aplica saldos a favor (`credito_disponible_usd`). *[Header: Idempotency-Key]*
  * `GET /api/finanzas/recibos/{id}/desglose`: Devuelve las líneas detalladas (`ReciboItem`), estacionamientos y maleteros vinculados del recibo.
  * `GET /api/finanzas/recibos/{recibo_id}/pdf` y `POST /api/finanzas/recibos/{recibo_id}/reenviar-pdf`: Descarga en memoria el PDF 1.4 determinista (`PRELIMINAR` u `OFICIAL`) y encola su reenvío SMTP con adjunto. *[Header: Idempotency-Key en reenvío]*
  * `POST /api/finanzas/solvencia/{unidad_id}`, `GET /api/finanzas/solvencia/{certificado_id}/pdf`, `POST /api/finanzas/solvencia/{certificado_id}/reenviar-pdf` y `GET /api/finanzas/solvencia/verificar/{folio}`: Emite, descarga/reenvía en PDF y verifica públicamente certificados digitales de solvencia con matriz QR local (`qrGenerator.ts`). *[Header: Idempotency-Key en emisión/reenvío]*

---

## 10. Gobernanza Digital: Cartas Consulta (Art. 23 LPH) y Asambleas (Fase 4 — Spec 08 — Implementado en Hito 11)

### 🖥️ Vistas: Cartas Consulta y Votación Ponderada por Alícuota
* **Rutas Vue:** `/consultas`, `/consultas/:id`
* **Diseño GUI:**
  * **Listado (`ConsultationsListView.vue`) y Detalle (`ConsultationDetailView.vue`):** Muestra el quórum requerido ($2/3$ racional exacto $\approx 66.6667\%$ en `DOS_TERCIOS`, $> 50.0000\%$ estricto en `MAYORIA_SIMPLE` o $100.0000\%$ en `UNANIMIDAD`), barra nativa `<progress id="quorum-progress-bar">` en tiempo real por alícuota acumulada y opciones de votación.
  * **Recibo Criptográfico (`VoteReceiptModal.vue`):** Al votar, presenta modal `<dialog id="modal-vote-receipt" closedby="any">` con el hash `HMAC-SHA256` del voto, la unidad inmobiliaria y la alícuota capturada.
* **Endpoints FastAPI:**
  * `POST /api/consultas`, `GET /api/consultas`, `GET /api/consultas/{id}`: Creación y consulta de Cartas Consulta y Asambleas. *[Header: Idempotency-Key]*
  * `POST /api/consultas/{id}/votar`: Registra voto único por unidad ponderado por su alícuota (exclusivo `PROPIETARIO` o representante con `puede_votar_asamblea = true`). *[Header: Idempotency-Key]*
  * `POST /api/consultas/{id}/cerrar`: Cierra el escrutinio y genera automáticamente el acuerdo inmutable en `BitacoraActa`. *[Header: Idempotency-Key]*

---

## 11. Control de Acceso QR, Paquetería en Garita y Reserva de Áreas Sociales (Fase 4 — Spec 09 — Hitos 12 y 13 Implementados)

### 🖥️ Vistas: Pases de Visita QR, Escáner de Garita, Paquetería y Reservas
* **Rutas Vue:** `/accesos/pases` (`VisitorPassesView.vue`), `/operaciones/garita-qr` (`GatehouseScannerView.vue`), `/operaciones/paqueteria` (`ParcelsTrackerView.vue`), `/reservas/areas` (`AmenitiesReservationView.vue`)
* **Endpoints FastAPI:**
  * `POST /api/accesos/pases`, `GET /api/accesos/pases/mios`, `DELETE /api/accesos/pases/{pase_id}`: Emisión, listado filtrado exclusivamente por el propietario/residente titular y revocación de pases QR firmados con subclave `HKDF-SHA256`. *[Header: Idempotency-Key]*
  * `POST /api/accesos/verificar-qr`: Verifica firma, vigencia y unicidad (`jti` anti-replay en KeyDB Multi-Hilo). *[Header: Idempotency-Key]*
  * `POST /api/paqueteria/registrar`, `GET /api/paqueteria`, `PUT /api/paqueteria/{paquete_id}/entregar`: Cadena de custodia de encomiendas en conserjería con registro restringido a `CONSERJE` y `PRESIDENTE`, listado global acotado a `CONSERJE` y `PRESIDENTE` (y vista filtrada a sus unidades vigentes para el resto de roles activos) y confirmación de entrega por conserjería o residente destinatario. *[Header: Idempotency-Key]*
  * `POST /api/reservas/areas`, `GET /api/reservas/areas`, `GET /api/reservas`, `POST /api/reservas/solicitar`, `PUT /api/reservas/{reserva_id}/cancelar`, `PUT /api/reservas/{reserva_id}/inspeccionar`: Creación de áreas sociales habilitada para `ADMINISTRADOR` (Día 0), `PRESIDENTE` y `TESORERO`; reserva de amenidades con listado global restringido a `CONSERJE`, `PRESIDENTE`, `VICEPRESIDENTE`, `SECRETARIO` y `TESORERO` (y acotado a unidades propias para residentes/voceros), índice único parcial excluyendo `CANCELADA`, bloqueo a unidades insolventes, cargo automático `USO_AREA_SOCIAL` si `costo_uso_usd > 0`, reverso o crédito al cancelar, inspección post-evento (`CONSERJE`, `PRESIDENTE`, `TESORERO`) y cargo contable `DANOS_AREA_SOCIAL` si concluye `FINALIZADA_CON_DANOS`. *[Header: Idempotency-Key]*

---

## 12. Notificaciones en Vivo (WebSocket), Diagnóstico Multi-Componente y Vista Comodín 404

### 🖥️ Vista: Diagnóstico del Sistema y Paquete de Soporte (`AdminDiagnosticsView.vue` — Hito 27)
* **Ruta Vue:** `/admin/diagnostico` *(exclusivo `ADMINISTRADOR`; cualquier otro rol, incluido `PRESIDENTE`, es redirigido por el guardia RBAC)*
* **Diseño GUI (Sin SIEM, WCAG 2.1/2.2 AA):**
  * **Tabla Responsiva de 6 Sondas en Vivo (`@container (width < 600px)`):** Estado, latencia y detalle técnico de `API FastAPI`, `Worker Asíncrono`, `PostgreSQL 17`, `KeyDB`, `MinIO S3` y `Frontend SPA / Nginx`.
  * **Descarga 1-Click Sanitizada (`.zip` / `.tar.gz`):** Selector de formato mediante `<fieldset>`/`<legend>` con radios visibles, límite de líneas (`50..2000`, recomendado `500`, validado en `@blur` y `@input` con `String(val).trim()`), notas opcionales y descarga binaria `Blob` con protección `Idempotency-Key`.
  * **Vista Previa Sanitizada por Pestañas (`role="tablist"`):** Navegación por teclado (`ArrowLeft`/`ArrowRight`) sobre los registros recientes `INFO+` de API, Worker y navegador (`useDiagnosticsCollector.ts`).
* **Endpoints FastAPI de Sistema, Diagnóstico y Tiempo Real:**
  * `GET /health`: Sonda liveness pública (`{"status": "healthy"}`), utilizada por el `HEALTHCHECK` del contenedor `api` y por Nginx (`/health`).
  * `GET /metrics`: Métricas RED de `prometheus_fastapi_instrumentator` (`text/plain`, excluido de `/openapi.json`); protegido en producción mediante `METRICS_AUTH_TOKEN` (`X-Metrics-Token` o `Authorization: Bearer`) y en desarrollo por `TRUSTED_PROXY_IPS`.
  * `GET /api/sistema/diagnostico/resumen`: Exclusivo `ADMINISTRADOR` (`403` para `PRESIDENTE` y demás roles); retorna las 6 sondas en vivo y vista previa sanitizada de hasta `lineas` (`50..2000`, defecto `500`) de API, Worker y Frontend.
  * `POST /api/sistema/diagnostico/ui-eventos`: Habilitado para cualquier usuario activo autenticado; ingesta silenciosa y sanitizada de errores/eventos del navegador hacia el ring buffer de `500` eventos en KeyDB.
  * `POST /api/sistema/diagnostico/paquete`: Exclusivo `ADMINISTRADOR` + `Idempotency-Key`; ensambla en memoria un paquete `.zip` o `.tar.gz` de `5` artefactos con sanitización *Zero-Leak* (`secretos_redactados`, sin SIEM).
  * `WS /ws/notificaciones`: Canal WebSocket autenticado (`notificaciones.py` + `realtime_pubsub.py`) con validación Anti-CSWSH (`4403`), revocación `user`/`sid`/`session_epoch` (`4401`), suscripción Pub/Sub KeyDB `ws:{condominio_id}:events` filtrada por `unidad_ids`, heartbeat `ping`/`pong` y eventos en vivo de comunicados, pagos, paquetería, pases QR, consultas e incidencias.

### 🖥️ Vista Comodín 404 y Shell Autenticado (`AppShellLayout`)
* **Rutas Vue:** Todas las rutas autenticadas viven bajo el padre `<AppShellLayout>` (`/` con redirección vacía hacia `/dashboard`, integrando `useRealtimeNotifications` + `#ws-connection-badge` + selector multi-inmueble + `useDiagnosticsCollector`), más la ruta comodín pública `/:pathMatch(.*)*` (`NotFoundView.vue`, `#not-found-card`).

---

## 13. Inventario Verificado (`27` Rutas Vue 3 + `85` HTTP REST + `1` WebSocket FastAPI)

### 13.1. Catálogo Completo de `27` Rutas Nombradas Vue 3 (`frontend/src/router/index.ts`)

| # | Ruta (`path`) | Nombre (`name`) | Alias | Acceso / Roles (`meta`) |
| :---: | :--- | :--- | :--- | :--- |
| 1 | `/login` | `login` | — | Pública (`public: true`) |
| 2 | `/register` | `register` | — | Pública (`public: true`) |
| 3 | `/recuperar-clave` | `recuperar-clave` | — | Pública (`public: true`) |
| 4 | `/cambiar-clave-obligatorio` | `cambiar-clave-obligatorio` | — | Autenticado con cambio obligatorio (`forcePasswordChange: true`) |
| 5 | `/espera-aprobacion` | `espera-aprobacion` | — | Solo Fantasma (`ghostOnly: true`) |
| 6 | `/dashboard` | `dashboard` | `/inicio` | Activo (cualquier rol activo; `/` redirige aquí) |
| 7 | `/finanzas/reportar-pago` | `reportar-pago` | `/pagar` | Activo |
| 8 | `/tesoreria/pagos` | `tesoreria-pagos` | `/admin/pagos-revision` | `TESORERO`, `PRESIDENTE` |
| 9 | `/tesoreria/cierre` | `tesoreria-cierre` | `/admin/finanzas` | `TESORERO`, `PRESIDENTE` |
| 10 | `/tesoreria/facturacion` | `tesoreria-facturacion` | — | `TESORERO`, `PRESIDENTE` |
| 11 | `/finanzas/solvencia` | `finanzas-solvencia` | — | Activo |
| 12 | `/incidencias` | `incidencias` | — | Activo |
| 13 | `/operaciones/tareas` | `operaciones-tareas` | `/conserje/tareas` | Activo |
| 14 | `/voceros/galeria` | `voceros-galeria` | — | Activo |
| 15 | `/secretaria/bitacora` | `secretaria-bitacora` | — | Activo |
| 16 | `/consultas` | `consultas-list` | — | Activo |
| 17 | `/consultas/:id` | `consulta-detail` | — | Activo |
| 18 | `/accesos/pases` | `accesos-pases` | — | Activo |
| 19 | `/operaciones/garita-qr` | `operaciones-garita-qr` | — | `CONSERJE`, `PRESIDENTE`, `VOCERO` |
| 20 | `/operaciones/paqueteria` | `operaciones-paqueteria` | — | Activo |
| 21 | `/reservas/areas` | `reservas-areas` | — | Activo |
| 22 | `/admin/estructura` | `admin-estructura` | — | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` |
| 23 | `/admin/usuarios` | `admin-usuarios` | `/admin/usuarios-pendientes` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` |
| 24 | `/admin/junta` | `admin-junta` | — | `ADMINISTRADOR`, `PRESIDENTE` |
| 25 | `/admin/funciones` | `admin-funciones` | — | Exclusivo `ADMINISTRADOR` (9 feature flags, timeouts y política 2FA) |
| 26 | `/admin/diagnostico` | `admin-diagnostico` | — | Exclusivo `ADMINISTRADOR` |
| 27 | `/:pathMatch(.*)*` | `not-found` | — | Comodín 404 (`publicNotFound: true`) |

### 13.2. Catálogo Completo de `90` Endpoints HTTP REST + `1` WebSocket (`backend/src/main.py` + `routers/*.py`)

| # | Método | Ruta | Origen | RBAC / Idempotencia |
| :---: | :---: | :--- | :--- | :--- |
| 1 | `GET` | `/health` | `main.py` | Público (liveness) |
| 2 | `GET` | `/metrics` | `main.py` | `METRICS_AUTH_TOKEN` / `TRUSTED_PROXY_IPS` (fuera de OpenAPI) |
| 3 | `POST` | `/api/auth/register` | `auth.py` | Público + `Idempotency-Key` anónima |
| 4 | `POST` | `/api/auth/login` | `auth.py` | Público + lockout Lua (`5` IP / `10` cuenta en `15m`) |
| 5 | `POST` | `/api/auth/logout` | `auth.py` | Sesión activa / cookie; revoca `sid`/`jti` |
| 6 | `POST` | `/api/auth/refresh` | `auth.py` | Cookie `refresh_token` (`5s` grace period) |
| 7 | `GET` | `/api/auth/me` | `auth.py` | Autenticado (incluye `FANTASMA`) |
| 8 | `POST` | `/api/auth/forgot-password` | `auth.py` | Público (respuesta uniforme anti-enumeración, cooldown KeyDB `60s`, token SHA-256 `TTL <= 900s`) |
| 9 | `POST` | `/api/auth/reset-password` | `auth.py` | Público (token único en KeyDB; `401` si inválido/expirado; rota `sv`) |
| 10 | `POST` | `/api/auth/change-password` | `auth.py` | Autenticado + `Idempotency-Key` (limpia `debe_cambiar_password`, rota `sv`) |
| 11 | `PUT` | `/api/auth/unidad-activa` | `auth.py` | Activo (titular con contrato vigente) + `Idempotency-Key` |
| 12 | `GET` | `/api/estructura/unidades` | `administracion.py` | Público/Autenticado (DTO dual Junta operativa sin clave temporal pendiente vs Público) |
| 13 | `POST` | `/api/estructura/generar` | `administracion.py` | `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` |
| 14 | `GET` | `/api/usuarios/pendientes` | `administracion.py` | `PRESIDENTE`, `VICEPRESIDENTE` |
| 15 | `GET` | `/api/usuarios/activos` | `administracion.py` | `PRESIDENTE`, `VICEPRESIDENTE` |
| 16 | `PUT` | `/api/usuarios/{usuario_id}/asignar` | `administracion.py` | `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` |
| 17 | `POST` | `/api/usuarios/{usuario_id}/reset-password-temporal` | `administracion.py` | `PRESIDENTE`, `VICEPRESIDENTE` (sin escalar sobre `PRESIDENTE`) + `Idempotency-Key` |
| 18 | `PUT` | `/api/junta/cargos` | `administracion.py` | `PRESIDENTE` + `Idempotency-Key` |
| 19 | `PUT` | `/api/estructura/unidades/{unidad_id}/alicuota` | `administracion.py` | `PRESIDENTE`, `VICEPRESIDENTE`, `TESORERO` + `Idempotency-Key` |
| 20 | `GET` | `/api/estructura/complementos` | `administracion.py` | Activo (Junta global; residentes acotado a unidades propias) |
| 21 | `POST` | `/api/estructura/estacionamientos` | `administracion.py` | `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` |
| 22 | `PUT` | `/api/estructura/estacionamientos/{puesto_id}` | `administracion.py` | `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` |
| 23 | `DELETE` | `/api/estructura/estacionamientos/{puesto_id}` | `administracion.py` | `PRESIDENTE`, `VICEPRESIDENTE` |
| 24 | `POST` | `/api/estructura/maleteros` | `administracion.py` | `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` |
| 25 | `PUT` | `/api/estructura/maleteros/{maletero_id}` | `administracion.py` | `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` |
| 26 | `DELETE` | `/api/estructura/maleteros/{maletero_id}` | `administracion.py` | `PRESIDENTE`, `VICEPRESIDENTE` |
| 27 | `POST` | `/api/pagos/reportar` | `pagos.py` | Activo (titular o `TESORERO`/`PRESIDENTE`) + `Idempotency-Key` |
| 28 | `GET` | `/api/pagos/revision` | `pagos.py` | `TESORERO`, `PRESIDENTE` |
| 29 | `PUT` | `/api/pagos/{pago_id}/aprobar` | `pagos.py` | `TESORERO`, `PRESIDENTE` + `Idempotency-Key` |
| 30 | `PUT` | `/api/pagos/{pago_id}/rechazar` | `pagos.py` | `TESORERO`, `PRESIDENTE` + `Idempotency-Key` |
| 31 | `POST` | `/api/finanzas/tasa` | `finanzas.py` | `TESORERO`, `PRESIDENTE` + `Idempotency-Key` |
| 32 | `GET` | `/api/finanzas/tasa` | `finanzas.py` | Activo |
| 33 | `POST` | `/api/finanzas/egresos` | `finanzas.py` | `TESORERO`, `PRESIDENTE` + `Idempotency-Key` |
| 34 | `GET` | `/api/finanzas/resumen` | `finanzas.py` | Activo (Junta global; residente propio; `CONSERJE` `[]`) |
| 35 | `POST` | `/api/finanzas/cierre-mensual` | `finanzas.py` | `TESORERO`, `PRESIDENTE` + `Idempotency-Key` |
| 36 | `POST` | `/api/finanzas/fondos` | `finanzas.py` | `TESORERO`, `PRESIDENTE` + `Idempotency-Key` |
| 37 | `GET` | `/api/finanzas/fondos` | `finanzas.py` | Activo |
| 38 | `POST` | `/api/finanzas/facturar-periodo` | `finanzas.py` | `TESORERO`, `PRESIDENTE` + `Idempotency-Key` |
| 39 | `GET` | `/api/finanzas/recibos/{recibo_id}/desglose` | `finanzas.py` | Activo (titular o Junta) |
| 40 | `GET` | `/api/finanzas/recibos/{recibo_id}/pdf` | `finanzas.py` | Activo (titular o Junta; PDF 1.4 `PRELIMINAR`/`OFICIAL`) |
| 41 | `POST` | `/api/finanzas/recibos/{recibo_id}/reenviar-pdf` | `finanzas.py` | Activo (titular o Junta) + `Idempotency-Key` (`202 Accepted`) |
| 42 | `POST` | `/api/finanzas/solvencia/{unidad_id}` | `finanzas.py` | Activo (titular o Junta) + `Idempotency-Key` |
| 43 | `GET` | `/api/finanzas/solvencia/{certificado_id}/pdf` | `finanzas.py` | Activo (titular o Junta; PDF 1.4 determinista) |
| 44 | `POST` | `/api/finanzas/solvencia/{certificado_id}/reenviar-pdf` | `finanzas.py` | Activo (titular o Junta) + `Idempotency-Key` (`202 Accepted`) |
| 45 | `GET` | `/api/finanzas/solvencia/verificar/{folio}` | `finanzas.py` | Público (`?sig=...`) |
| 46 | `GET` | `/api/incidencias/abiertas` | `incidencias.py` | Activo |
| 47 | `POST` | `/api/incidencias/crear` | `incidencias.py` | Activo + `Idempotency-Key` |
| 48 | `POST` | `/api/incidencias/{incidencia_id}/adherir` | `incidencias.py` | Activo + `Idempotency-Key` |
| 49 | `POST` | `/api/tareas/plantillas` | `operaciones.py` | `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` |
| 50 | `POST` | `/api/tareas/diarias` | `operaciones.py` | `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` |
| 51 | `POST` | `/api/tareas/generar-diarias` | `operaciones.py` | `PRESIDENTE`, `VICEPRESIDENTE` |
| 52 | `GET` | `/api/tareas/diarias` | `operaciones.py` | Activo |
| 53 | `PUT` | `/api/tareas/{tarea_id}/completar` | `operaciones.py` | `CONSERJE`, `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` |
| 54 | `POST` | `/api/voceros/fotos` | `operaciones.py` | `VOCERO`, `PRESIDENTE` + `Idempotency-Key` |
| 55 | `GET` | `/api/voceros/galeria` | `operaciones.py` | Activo |
| 56 | `POST` | `/api/bitacora/acta` | `operaciones.py` | `SECRETARIO`, `PRESIDENTE` + `Idempotency-Key` |
| 57 | `GET` | `/api/bitacora/historial` | `operaciones.py` | Activo |
| 58 | `POST` | `/api/comunicados` | `operaciones.py` | `SECRETARIO`, `PRESIDENTE` + `Idempotency-Key` |
| 59 | `GET` | `/api/comunicados/recientes` | `operaciones.py` | Activo |
| 60 | `POST` | `/api/evidencias/subir` | `operaciones.py` | Activo + `Idempotency-Key` (`hash_body=False`) |
| 61 | `POST` | `/api/consultas` | `consultas.py` | `PRESIDENTE`, `SECRETARIO` + `Idempotency-Key` |
| 62 | `GET` | `/api/consultas` | `consultas.py` | Activo |
| 63 | `GET` | `/api/consultas/{consulta_id}` | `consultas.py` | Activo |
| 64 | `POST` | `/api/consultas/{consulta_id}/votar` | `consultas.py` | Activo (`PROPIETARIO` / representante habilitado) + `Idempotency-Key` |
| 65 | `POST` | `/api/consultas/{consulta_id}/cerrar` | `consultas.py` | `PRESIDENTE`, `SECRETARIO` + `Idempotency-Key` |
| 66 | `POST` | `/api/accesos/pases` | `accesos.py` | Activo (titular o Junta) + `Idempotency-Key` |
| 67 | `GET` | `/api/accesos/pases/mios` | `accesos.py` | Activo (acotado al usuario/unidades propias) |
| 68 | `DELETE` | `/api/accesos/pases/{pase_id}` | `accesos.py` | Activo (creador o `PRESIDENTE`) |
| 69 | `POST` | `/api/accesos/verificar-qr` | `accesos.py` | `CONSERJE`, `PRESIDENTE`, `VOCERO` + `Idempotency-Key` |
| 70 | `POST` | `/api/paqueteria/registrar` | `accesos.py` | `CONSERJE`, `PRESIDENTE` + `Idempotency-Key` |
| 71 | `GET` | `/api/paqueteria` | `accesos.py` | Activo (`CONSERJE`/`PRESIDENTE` global; residentes propio) |
| 72 | `PUT` | `/api/paqueteria/{paquete_id}/entregar` | `accesos.py` | Activo (`CONSERJE`/`PRESIDENTE` o unidad destinataria) + `Idempotency-Key` |
| 73 | `POST` | `/api/reservas/areas` | `reservas.py` | `PRESIDENTE`, `TESORERO` + `Idempotency-Key` |
| 74 | `GET` | `/api/reservas/areas` | `reservas.py` | Activo |
| 75 | `GET` | `/api/reservas` | `reservas.py` | Activo (`CONSERJE`/`PRESIDENTE`/`VICEPRESIDENTE`/`SECRETARIO`/`TESORERO` global; resto propio) |
| 76 | `POST` | `/api/reservas/solicitar` | `reservas.py` | Activo (titular solvente `$0.00`) + `Idempotency-Key` |
| 77 | `PUT` | `/api/reservas/{reserva_id}/cancelar` | `reservas.py` | Activo (titular o Junta) + `Idempotency-Key` |
| 78 | `PUT` | `/api/reservas/{reserva_id}/inspeccionar` | `reservas.py` | `CONSERJE`, `PRESIDENTE`, `TESORERO` + `Idempotency-Key` |
| 79 | `GET` | `/api/sistema/diagnostico/resumen` | `diagnostico.py` | Exclusivo `ADMINISTRADOR` (`6` sondas vivas + vista previa `INFO+` sanitizada) |
| 80 | `POST` | `/api/sistema/diagnostico/ui-eventos` | `diagnostico.py` | Usuario activo autenticado (ingesta silenciosa de errores de navegador hacia KeyDB `500` eventos) |
| 81 | `POST` | `/api/sistema/diagnostico/paquete` | `diagnostico.py` | Exclusivo `ADMINISTRADOR` + `Idempotency-Key` (descarga `.zip` / `.tar.gz` *Zero-Leak* sin SIEM, `50..2000` líneas) |
| 82 | `GET` | `/api/sistema/configuracion/funciones` | `configuracion.py` | Activo (incl. clave pendiente); devuelve los 9 feature flags, timeouts y política 2FA (caché KeyDB `condo:config:{id}`) |
| 83 | `PUT` | `/api/sistema/configuracion/funciones` | `configuracion.py` | Exclusivo `ADMINISTRADOR` + `Idempotency-Key`; actualiza flags/políticas, invalida KeyDB y emite WS `CONFIGURACION_ACTUALIZADA` |
| 84 | `GET` | `/api/estructura/estructuras` | `administracion.py` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE`; lista estructuras físicas (`TORRE`/`BLOQUE`/`MANZANA`/`CALLE`) con `latitud`/`longitud` y conteo de unidades |
| 85 | `PUT` | `/api/estructura/{estructura_id}/coordenadas` | `administracion.py` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key`; actualiza o limpia pareja GPS `(latitud, longitud)` |
| 86 | `POST` | `/api/usuarios` | `administracion.py` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key`; alta directa activa (`debe_cambiar_password=True`, unidad opcional, `CONSERJE` sin unidad) |
| 87 | `GET` | `/api/usuarios/plantilla-csv` | `administracion.py` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE`; descarga plantilla CSV oficial de usuarios |
| 88 | `POST` | `/api/usuarios/importar-csv` | `administracion.py` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` (`hash_body=False`); carga masiva `<= 2 MB` / `500` filas con `SAVEPOINT` y Anti-CSV-Injection |
| 89 | `GET` | `/api/estructura/unidades/plantilla-csv` | `administracion.py` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE`; descarga plantilla CSV oficial de unidades y complementos |
| 90 | `POST` | `/api/estructura/unidades/importar-csv` | `administracion.py` | `ADMINISTRADOR`, `PRESIDENTE`, `VICEPRESIDENTE` + `Idempotency-Key` (`hash_body=False`); carga masiva `<= 2 MB` / `1.000` filas (`?actualizar_existentes=false\|true`, `E-01\|E-02`, `Decimal`) |
| 91 | `POST` | `/api/auth/login/2fa` | `auth.py` | Pre-auth `SEC-16` (`mfa_challenge:{id}` consumo atómico `GETDEL` en KeyDB, `verify`/`enroll`, código TOTP o recuperación) |
| 92 | `POST` | `/api/auth/keepalive` | `cuenta.py` | Activo autenticado; renueva ventana deslizante `session_idle:{sid}` en KeyDB |
| 93 | `PUT` | `/api/auth/me/perfil` | `cuenta.py` | Activo autenticado + `Idempotency-Key`; actualiza nombre y teléfono propios |
| 94 | `PUT` | `/api/auth/me/password` | `cuenta.py` | Activo autenticado + `Idempotency-Key`; rotación voluntaria de contraseña + incremento `session_epoch` |
| 95 | `PUT` | `/api/auth/me/correo` | `cuenta.py` | Activo autenticado + `Idempotency-Key`; inicia cambio de correo con código temporal `900s` |
| 96 | `POST` | `/api/auth/me/correo/confirmar` | `cuenta.py` | Activo autenticado + `Idempotency-Key`; confirma código de cambio de correo |
| 97 | `POST` | `/api/auth/2fa/iniciar` | `cuenta.py` | Activo autenticado + `Idempotency-Key`; genera enrolamiento TOTP (`totp_enroll:{uid}`, `600s`) |
| 98 | `POST` | `/api/auth/2fa/confirmar` | `cuenta.py` | Activo autenticado + `Idempotency-Key`; cifra secreto `AES-256-GCM` y emite `8` códigos de recuperación |
| 99 | `POST` | `/api/auth/2fa/desactivar` | `cuenta.py` | Activo autenticado + `Idempotency-Key`; desactiva 2FA (bloqueado `403` bajo política obligatoria) |
| 100 | `POST` | `/api/usuarios/{usuario_id}/reset-2fa` | `administracion.py` | `ADMINISTRADOR`, `PRESIDENTE` + `Idempotency-Key` + verificación step-up; bloqueado `403` si el objetivo es `ADMINISTRADOR` (solo CLI `--reset-2fa`) |
| 101 | `WS` | `/ws/notificaciones` | `notificaciones.py` | Activo (`verify_websocket_origin` `4403`, JWT Cookie/Bearer + revocación `4401`, KeyDB Pub/Sub, incl. `CONFIGURACION_ACTUALIZADA`) |
