<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Condominio App Contributors -->

# 🏡 Guía Práctica del Residente y Propietario

**Condominio App — Tu Comunidad al Alcance de tu Mano**  
*Manual de Uso para Propietarios, Inquilinos, Conserjes y Junta Directiva*  
**Versión:** 1.3.1 (Lanzamiento Oficial — Fase 10 Completada)  
**Fecha de Publicación:** Diciembre 2026

---

## 🌟 Bienvenidos a Condominio App

¡Bienvenido a la nueva plataforma digital de nuestra comunidad! Esta aplicación fue diseñada pensando en la comodidad de todos los vecinos, facilitando el reporte de pagos, la consulta de recibos de condominio, la participación en consultas y votaciones comunitarias, y el control de accesos de manera rápida, transparente y segura desde cualquier teléfono inteligente, tableta o computadora.

---

## 📑 Contenido de la Guía

1. [Primeros Pasos: Registro y Activación de Cuenta](#1-primeros-pasos-registro-y-activación-de-cuenta)
2. [Tu Hogar Hoy: El Panel Principal](#2-tu-hogar-hoy-el-panel-principal)
3. [Cómo Reportar tus Pagos Paso a Paso](#3-cómo-reportar-tus-pagos-paso-a-paso)
4. [Averías e Incidencias Vecinales: El Botón "¡Me sumo!"](#4-averías-e-incidencias-vecinales-el-botón-me-sumo)
5. [Participación en Cartas Consulta y Votaciones Digitales](#5-participación-en-cartas-consulta-y-votaciones-digitales)
6. [Pases QR para Invitados, Familiares y Delivery](#6-pases-qr-para-invitados-familiares-y-delivery)
7. [Recepción y Retiro de Paquetes en Garita](#7-recepción-y-retiro-de-paquetes-en-garita)
8. [Reserva de Áreas Sociales (Salón de Fiesta, Churuatas, Parrillera)](#8-reserva-de-áreas-sociales-salón-de-fiesta-churuatas-parrillera)
9. [Certificado Digital de Solvencia con Código QR](#9-certificado-digital-de-solvencia-con-código-qr)
10. [Preguntas Frecuentes y Ayuda en Pantalla](#10-preguntas-frecuentes-y-ayuda-en-pantalla)
11. [Mi Cuenta, Verificación en Dos Pasos (2FA) y Cierre por Inactividad](#11-mi-cuenta-verificación-en-dos-pasos-2fa-y-cierre-por-inactividad)
- [ANEXO: CÓMO GUARDAR ESTE MANUAL EN FORMATO PDF PARA WHATSAPP](#anexo-cómo-guardar-este-manual-en-formato-pdf-para-whatsapp)

---

## 1. Primeros Pasos: Registro y Activación de Cuenta

Para comenzar a usar la plataforma, cada residente debe registrarse una única vez:

1. **Ingreso a la App:** Abra en el navegador de su teléfono o computadora la dirección web de su condominio (ejemplo: `https://condominio.mi-comunidad.com`).
2. **Crear Cuenta:** En la pantalla de bienvenida (`/login`), pulse sobre el enlace **"Solicitar registro de unidad"** (`/register`).
3. **Formulario de Registro:**
   - Escriba su **Nombre completo** y **Documento de identidad (Cédula)**.
   - Coloque su **Correo electrónico** (será su usuario de acceso).
   - Ingrese su número de **Teléfono móvil**.
   - Seleccione su **Unidad Habitacional** en la lista desplegable.
   - Indique su condición: **Propietario** o **Inquilino**.
   - Cree una **Contraseña** segura de entre `8` y `128` caracteres.
4. **Validación por Seguridad:** Al presionar **"Crear cuenta de residente"**, será redirigido a `/espera-aprobacion` (*Cuenta en Validación*: *"Registro completado. Esperando validación de la Junta"*). El **Presidente** o **Vicepresidente** validará su unidad y activará su cuenta; mientras tanto puede consultar el estado con **"Verificar estado de aprobación"**.

---

## 2. Tu Hogar Hoy: El Panel Principal

Al ingresar al sistema (`/dashboard`, alias `/inicio`), lo primero que verá es su **Panel Residencial**, donde encontrará un resumen claro del estado de su inmueble:

- **Estado de Cuenta Consolidado y Descarga PDF:** Indica si su unidad se encuentra **Solvente / Al día** (`$0.00 USD`) o si presenta recibos pendientes de pago. Desde cada recibo puede abrir el desglose detallado (incluyendo puestos de estacionamiento y maleteros vinculados), descargar el **PDF determinista** (`PRELIMINAR` antes del cierre mensual u `OFICIAL` tras el cierre) o pulsar **"Reenviar PDF por correo"**.
- **Selector Global Multi-Inmueble:** Si posee o habita más de una unidad en el condominio, el selector de inmueble en el menú lateral/superior le permite cambiar de unidad activa en un toque, actualizando automáticamente su saldo, recibos, solvencias, pases QR y votaciones.
- **Notificaciones en Tiempo Real (`En vivo`):** La insignia de conexión WebSocket (`/ws/notificaciones`) refresca automáticamente comunicados, aprobaciones de pago, llegada de paquetes, uso de pases QR, consultas e incidencias sin recargar la página (conservando siempre el botón **`Refrescar`** como respaldo).
- **Tasa Oficial del Día:** Muestra la tasa oficial del Banco Central de Venezuela (BCV) vigente en el sistema para calcular el monto equivalente en bolívares (VES).
- **Banner de Cierre Mensual:** Cuando hay un cierre contable publicado entre los días 1 y 10 del mes, aparece un aviso destacado en la parte superior.
- **Comunicados Oficiales:** Carrusel horizontal con los avisos oficiales publicados por Secretaría o la Junta Directiva.
- **Pestaña "Semáforo de Cobranza":** Por privacidad, los residentes (`Propietario` e `Inquilino`) visualizan exclusivamente el estado de sus propias unidades activas (los miembros de la Junta Directiva ven el resumen general comunitario y `Conserje` no visualiza datos de cobranza).
- **Pestaña "Gastos por Categoría":** Gráfica comparativa de los egresos comunes del condominio (seguridad, mantenimiento de bombas, electricidad común, limpieza, ascensores, jardinería, etc.).

---

## 3. Cómo Reportar tus Pagos Paso a Paso

El reporte de pagos en `/finanzas/reportar-pago` (alias `/pagar`) es un proceso guiado de **3 pasos sencillos** accesible desde el botón **"Reportar Pago"** o el botón flotante **"Pagar / Reportar"**:

### Paso 1: 1. Monto y Recibo
1. Seleccione el recibo pendiente que desea abonar.
2. Ingrese la cantidad que canceló.
3. Seleccione la moneda en la que realizó la operación:
   - **Bolívares (VES):** El sistema aplicará la tasa oficial BCV vigente para calcular su equivalente exacto en dólares.
   - **Dólares (USD):** Pago en divisas.
4. El sistema le indicará en pantalla si el monto cubre un **PAGO TOTAL** o un **ABONO PARCIAL** y luego pulse **"Continuar al Paso 2"**.

### Paso 2: 2. Método y Soporte
1. Elija el método utilizado:
   - **Pago Móvil:** Ingrese el **Número de Referencia** bancaria (mínimo 4 caracteres).
   - **Transferencia Bancaria:** Ingrese el número de confirmación emitido por su banco.
   - **Zelle:** Indique el código de confirmación / referencia de la operación Zelle.
   - **Efectivo (USD):** Especifique el pago en efectivo sin número de referencia obligatorio.
2. **Adjuntar Comprobante:** Suba la fotografía o documento del recibo bancario (formatos permitidos: **AVIF, WebP, PNG, JPG o PDF**, máximo **2 MB**) y pulse **"Revisar y Confirmar"**.

### Paso 3: 3. Confirmar Envío
1. Revise el resumen con todos los datos de su pago.
2. Presione **"Confirmar y Enviar Pago"**.
3. **¿Qué sucede luego?:** El pago quedará en revisión para conciliación por Tesorería (`TESORERO` o `PRESIDENTE`). Al aprobarse, su saldo se actualizará automáticamente.

> [!TIP]
> **¿Qué pasa si pago de más?:** Si realizó un pago por un monto superior a su recibo, ¡no se preocupe! El sistema calculará el excedente y lo guardará automáticamente como **Crédito a Favor**, descontándolo de su próximo recibo mensual.

---

## 4. Averías e Incidencias Vecinales: El Botón "¡Me sumo!"

¿Notó una bombilla quemada en el pasillo, un ruido extraño en el portón o una fuga de agua en el jardín? No es necesario enviar múltiples quejas repetidas al grupo de WhatsApp:

1. Ingrese a **Comunidad y Gobernanza** $\rightarrow$ **Embudo de Incidencias** (`/incidencias`).
2. **Revise si el problema ya fue publicado:** Si otro vecino ya reportó la misma avería, simplemente pulse el botón **"¡Me sumo!"**. Esto aumentará el contador de prioridad comunitaria sin crear reportes duplicados.
3. **Crear un Nuevo Reporte:** Si nadie lo ha reportado aún, pulse **"Reportar Nueva Falla"**, seleccione el **Área afectada**, describa el problema (mínimo 5 caracteres), adjunte una foto opcional ($\le 2\text{ MB}$) y presione **"Publicar Incidencia"**.
4. **Seguimiento:** Cuando el **Conserje** o la directiva complete la tarea vinculada en **Tareas de Conserjería** (`/operaciones/tareas`), la incidencia se marcará automáticamente como **Cerrada / Resuelta**.

---

## 5. Participación en Cartas Consulta y Votaciones Digitales

De acuerdo con el Artículo 23 de la Ley de Propiedad Horizontal, las decisiones importantes del condominio (como impermeabilización, servicios de conserjería o reformas de normas) pueden votarse por escrito o de forma digital:

1. Ingrese a **Comunidad y Gobernanza** $\rightarrow$ **Cartas Consulta (Art. 23)** (`/consultas`).
2. Pulse **"Ver Detalle y Votar"** en la consulta comunitaria abierta que desea revisar (`/consultas/:id`).
3. Lea la descripción, el quórum requerido y las opciones disponibles.
4. Seleccione su opción preferida, la **Unidad Inmobiliaria Representada** y presione **"Emitir Voto Firmado (HMAC-SHA256)"** (exclusivo para `PROPIETARIO` o representante con `puede_votar_asamblea` activo).
5. **Recibo Criptográfico:** Al votar, podrá abrir **"Ver Recibo Criptográfico"** para consultar su comprobante inalterable con sello **HMAC-SHA256**. Cada voto se pondera automáticamente por la alícuota de su inmueble.

---

## 6. Pases QR para Invitados, Familiares y Delivery

Olvídese de llamar constantemente a la garita para autorizar la entrada de sus visitas:

1. Vaya a **Operaciones y Junta Directiva** $\rightarrow$ **Pases de Visita QR** (`/accesos/pases`).
2. Complete los datos de su autorización:
   - **Unidad Anfitriona** y **Modalidad del Pase** (*Único Uso* o *Ventana Temporal*).
   - **Vigencia** (`1` a `72` horas).
   - **Nombre Completo del Visitante o Técnico**, **Cédula / Documento** y **Placa Vehicular (Opcional)**.
3. Pulse **"Emitir Pase QR Firmado"**.
4. El sistema generará al instante una **matriz QR gráfica local** lista para mostrar en pantalla, descargar o imprimir, junto con el botón **"Copiar Token QR"** (también puede anularlo en cualquier momento pulsando **"Revocar Pase"**).
5. Al llegar al portón, el **Conserje** o un miembro autorizado de la Junta (`CONSERJE`, `PRESIDENTE` o `VOCERO`) escaneará el código QR con la cámara de garita o mediante ingreso manual en **Escáner Garita QR** (`/operaciones/garita-qr`). Si el pase es de *Único Uso*, se quemará atómicamente en KeyDB para impedir su reutilización y usted recibirá aviso en tiempo real.

---

## 7. Recepción y Retiro de Paquetes en Garita

Cuando realice compras en línea o reciba correspondencia:

1. La empresa de mensajería (`ZOOM`, `MRW`, `TEALCA`, `MERCADOLIBRE`, `PEDIDOSYA` u `OTRO`) entregará el paquete en conserjería / garita.
2. El **Conserje** o **Presidente** (`CONSERJE` o `PRESIDENTE`) registrará la unidad destinataria, courier y descripción/guía en **Paquetería en Garita** (`/operaciones/paqueteria`).
3. Por privacidad, cada residente visualiza exclusivamente las encomiendas asignadas a sus unidades activas.
4. Al acudir a retirar su paquete, tanto el conserje/Presidente como el residente de la unidad destinataria pueden pulsar **"Confirmar Retiro / Entrega"**, manteniendo un historial transparente de custodia.

---

## 8. Reserva de Áreas Sociales (Salón de Fiesta, Churuatas, Parrillera)

Para celebrar cumpleaños, reuniones familiares o usar los espacios recreativos comunes:

1. Ingrese a **Comunidad y Gobernanza** $\rightarrow$ **Reserva de Áreas Sociales** (`/reservas/areas`).
2. Elija el área social deseada, su unidad y la fecha del evento.
3. **Condición Obligatoria de Solvencia:** Por disposición de las normas de convivencia, sólo las unidades que se encuentren al día con el pago del condominio (`$0.00 USD` de deuda) pueden solicitar reservas. Si posee recibos vencidos, deberá reportar su pago previamente.
4. Presione **"Solicitar Reserva (Solvencia Estricta)"** para asegurar su fecha (si necesita anular mientras esté `CONFIRMADA`, use **"Cancelar Reserva"**).
5. Tras el evento, el **Conserje**, **Presidente** o **Tesorero** registrará la inspección post-evento de las instalaciones.

---

## 9. Certificado Digital de Solvencia con Código QR

Si necesita demostrar que su inmueble está libre de deudas para trámites legales, protocolización en Notaría, Registro Inmobiliario o contratos de arrendamiento:

1. Diríjase a **Mi Hogar y Finanzas** $\rightarrow$ **Certificado de Solvencia** (`/finanzas/solvencia`).
2. Seleccione su **Unidad Habitacional** y, si su saldo es cero, presione **"Emitir Certificado de Solvencia"**.
3. El sistema generará al instante un certificado con:
   - Folio oficial único e identificador `jti`.
   - Unidad verificada (con sus puestos de estacionamiento y maleteros vinculados) y fecha de vencimiento.
   - **Código QR gráfico local** (SVG/Canvas), token y firma criptográfica **HMAC-SHA256**, además de botones para **Descargar PDF** y **Reenviar PDF por correo**.
4. Cualquier tercero puede comprobar la autenticidad y deuda viva cero ingresando folio y firma en la sección **Verificación Pública de Autenticidad** (**"Verificar Firma y Vigencia"**).

---

## 10. Preguntas Frecuentes y Ayuda en Pantalla

- **¿Olvidé mi contraseña, cómo la recupero?**  
  En la pantalla de inicio de sesión (`/login`), pulse **"¿Olvidaste tu contraseña?"** (`/recuperar-clave`), ingrese su correo registrado y utilice el token de un solo uso recibido por correo (válido por 15 minutos) para definir una nueva contraseña; todas sus sesiones anteriores se cerrarán automáticamente. Si no tiene acceso a su correo, la Junta Directiva (`PRESIDENTE` o `VICEPRESIDENTE`) puede asignarle una clave temporal desde `/admin/usuarios`, tras la cual el sistema le pedirá cambiarla obligatoriamente en `/cambiar-clave-obligatorio`.
- **¿Puedo tener más de un usuario por apartamento?**  
  Sí. Tanto el propietario como los inquilinos pueden solicitar su registro asociándolo a la misma unidad para su aprobación por la directiva.
- **¿Cómo abro la ayuda en cualquier pantalla y cómo cierro sesión?**  
  En la barra superior encontrará el botón **`? Ayuda`** (o **`?`** en pantallas de acceso) con la guía paso a paso de esa vista. Para cerrar sesión de forma segura, pulse **Salir** en la barra superior móvil (`< 768px`) o **Cerrar sesión** en el menú lateral / cajón móvil.

---

## 11. Mi Cuenta, Verificación en Dos Pasos (2FA) y Cierre por Inactividad

### 11.1. Gestión de Datos, Correo y Contraseña (`/mi-cuenta`)
Desde el menú lateral o móvil ingrese a **Mi Hogar y Finanzas** $\rightarrow$ **Mi Cuenta y 2FA** (`/mi-cuenta`):
1. **Datos y Correo:** Actualice su nombre o teléfono, o solicite un cambio de correo electrónico confirmando con su contraseña actual y el código de `6` dígitos enviado a su nuevo correo (válido por 15 minutos).
2. **Contraseña:** Cambie su contraseña en cualquier momento confirmando su contraseña actual; al completarlo, el sistema cierra automáticamente las sesiones abiertas en otros dispositivos.

### 11.2. Activar Autenticación en Dos Pasos (2FA TOTP)
1. En la pestaña **Autenticación 2FA** de `/mi-cuenta`, confirme su contraseña y pulse **"Iniciar configuración 2FA"**.
2. Escanee el **código QR generado localmente** (o copie la clave manual) con su aplicación autenticadora (*Google Authenticator*, *Aegis*, *Authy*, *Microsoft Authenticator* o *Bitwarden*).
3. Ingrese el código numérico de `6` dígitos y pulse **"Confirmar y activar 2FA"**.
4. **Guarde sus `8` códigos de recuperación** (puede copiarlos o descargar el archivo `.txt`); se muestran una única vez y le permiten acceder si pierde su teléfono. Si también los extraviara, solicite al Presidente o Administrador el restablecimiento asistido de su 2FA.

### 11.3. Aviso de Cierre de Sesión por Inactividad
Por seguridad, la plataforma cierra su sesión automáticamente tras el periodo de inactividad configurado por el condominio (por defecto `30` minutos para residentes y `15` minutos para Junta Directiva):
- **60 segundos antes del cierre**, aparecerá un cuadro de aviso con cuenta regresiva sincronizado entre todas sus pestañas abiertas.
- Pulse **"Continuar sesión"** para extender su tiempo de trabajo, o **"Cerrar sesión ahora"** para salir de inmediato. Si el contador llega a cero, será redirigido a `/login` con el aviso informativo correspondiente.

---

# ANEXO: CÓMO GUARDAR ESTE MANUAL EN FORMATO PDF PARA WHATSAPP

Si desea guardar este manual como un documento PDF para tenerlo en su celular o compartirlo en el grupo de WhatsApp de sus vecinos:

1. **Desde la Computadora (Google Chrome, Edge, Safari o Firefox):**
   - Presione las teclas `Ctrl + P` (en Windows/Linux) o `Cmd + P` (en Mac).
   - En la opción **Destino**, elija **"Guardar como PDF"**.
   - En **Páginas**, seleccione **"Todas"**.
   - En opciones avanzadas, asegúrese de marcar la casilla **"Gráficos de fondo"** para que los colores y recuadros se vean perfectamente.
   - Haga clic en **Guardar** y elija la carpeta donde desea conservarlo.

2. **Desde el Teléfono Móvil (Android / iPhone):**
   - Abra la versión web del manual en su navegador móvil.
   - Toque el menú de tres puntos (en Android) o el botón de compartir (en iPhone).
   - Seleccione la opción **"Imprimir"** o **"Crear PDF"**.
   - Guarde el archivo en las descargas de su teléfono. ¡Listo para compartir por WhatsApp!
