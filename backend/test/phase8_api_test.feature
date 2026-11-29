# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Condominio App Contributors

@parallel=false
Feature: Validación BDD de Caja Negra Fase 8 — PropTech v1.2.0 (Hitos 24, 25 y 26)

  Background:
    * url 'http://api:8000'
    * configure headers = { 'Content-Type': 'application/json' }

  # ==============================================================================
  # TIER 1: Flujos Positivos, Contratos y Límites Válidos (34 Escenarios: 1–34)
  # ==============================================================================

  # --- F1: POST /api/auth/forgot-password (3 escenarios) ---

  @tier1 @f1
  Scenario: 1. Solicitud forgot-password de residente activo devuelve 200 uniforme y cabeceras OSHP sin exponer token
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s01-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-01 ' + uid)", tipo: 'TORRE', identificadores: ["#('P801-' + uid)"] }
    When method post
    Then status 201
    * def unidadId = response.unidades[0].id

    * def propEmail = 'prop.p801.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s01-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente F1 01",
        "cedula": "#('V-801' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145550101",
        "password": "fake-qa-p801-123456!",
        "unidad_solicitada_id": #(unidadId),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s01-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(unidadId), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/forgot-password'
    And request { correo: "#(propEmail)" }
    When method post
    Then status 200
    And match response.mensaje == '#string'
    And match response.token == '#notpresent'
    And match header Cache-Control == 'no-store'
    And match header X-Content-Type-Options == 'nosniff'

  @tier1 @f1
  Scenario: 2. Paridad anti-enumeración en forgot-password entre usuario activo, FANTASMA y correo inexistente
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s02-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-02 ' + uid)", tipo: 'TORRE', identificadores: ["#('P802-' + uid)"] }
    When method post
    Then status 201
    * def unidadId = response.unidades[0].id

    * def activeEmail = 'act.p802.' + uid + '@condominio.test'
    * def ghostEmail = 'gho.p802.' + uid + '@condominio.test'
    * def unknownEmail = 'unk.p802.' + uid + '@condominio.test'

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s02-rega-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Activo F1 02",
        "cedula": "#('V-802A' + uid.substring(0, 4))",
        "correo": "#(activeEmail)",
        "telefono": "+584145550201",
        "password": "fake-qa-p802a-123456!",
        "unidad_solicitada_id": #(unidadId),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def activeId = response.id

    Given path '/api/usuarios/' + activeId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s02-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(unidadId), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s02-regg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Fantasma F1 02",
        "cedula": "#('V-802B' + uid.substring(0, 4))",
        "correo": "#(ghostEmail)",
        "telefono": "+584145550202",
        "password": "fake-qa-p802b-123456!",
        "unidad_solicitada_id": #(unidadId),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201

    Given path '/api/auth/forgot-password'
    And request { correo: "#(activeEmail)" }
    When method post
    Then status 200
    * def activeMsg = response.mensaje

    Given path '/api/auth/forgot-password'
    And request { correo: "#(ghostEmail)" }
    When method post
    Then status 200
    And match response.mensaje == activeMsg

    Given path '/api/auth/forgot-password'
    And request { correo: "#(unknownEmail)" }
    When method post
    Then status 200
    And match response.mensaje == activeMsg

  @tier1 @f1
  Scenario: 3. Exención CSRF pre-autenticación en forgot-password cuando existen cookies de sesión sin X-CSRF-Token
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/auth/forgot-password'
    And request { correo: "#('csrf.exempt.' + uid + '@condominio.test')" }
    When method post
    Then status 200
    And match response.mensaje == '#string'

  # --- F2: POST /api/auth/reset-password (3 escenarios) ---

  @tier1 @f2
  Scenario: 4. Contrato reset-password acepta límite mínimo de 8 caracteres y rechaza token sintético sin alterar clave real
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s04-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-04 ' + uid)", tipo: 'TORRE', identificadores: ["#('P804-' + uid)"] }
    When method post
    Then status 201
    * def unidadId = response.unidades[0].id

    * def propEmail = 'prop.p804.' + uid + '@condominio.test'
    * def origPass = 'fake-qa-p804-' + uid + '-123456!'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s04-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente F2 04",
        "cedula": "#('V-804' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145550401",
        "password": "#(origPass)",
        "unidad_solicitada_id": #(unidadId),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s04-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(unidadId), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/reset-password'
    And request { token: "#('mock-token-p804-' + uid + '-123456')", nueva_password: 'fake8ch!' }
    When method post
    * assert [400, 401].indexOf(responseStatus) >= 0
    And match response.detail == '#string'

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(origPass)" }
    When method post
    Then status 200
    And match response.rol == 'PROPIETARIO'

  @tier1 @f2
  Scenario: 5. Contrato reset-password acepta límite máximo de 128 caracteres con cookie activa y sin X-CSRF-Token
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    * def pass128 = 'fake-qa-123456!' + 'a'.repeat(113)
    Given path '/api/auth/reset-password'
    And request { token: "#('dummy-reset-token-' + uid + '-123456')", nueva_password: "#(pass128)" }
    When method post
    * assert [400, 401].indexOf(responseStatus) >= 0
    And match response.detail == '#string'
    And match header X-Content-Type-Options == 'nosniff'

  @tier1 @f2
  Scenario: 6. Paridad determinista en reset-password ante múltiples tokens desconocidos consecutivos
    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/auth/reset-password'
    And request { token: "#('mock-token-a-' + uid + '-123456')", nueva_password: 'SecurePassword123!' }
    When method post
    * def statusA = responseStatus
    * assert [400, 401].indexOf(statusA) >= 0
    And match response.detail == '#string'

    Given path '/api/auth/reset-password'
    And request { token: "#('mock-token-b-' + uid + '-123456')", nueva_password: 'SecurePassword123!' }
    When method post
    Then match responseStatus == statusA
    And match response.detail == '#string'

  # --- F3: POST /api/usuarios/{id}/reset-password-temporal (3 escenarios) ---

  @tier1 @f3
  Scenario: 7. PRESIDENTE emite contraseña temporal para PROPIETARIO activo y respuesta fija debe_cambiar_password=true
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s07-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-07 ' + uid)", tipo: 'TORRE', identificadores: ["#('P807-' + uid)"] }
    When method post
    Then status 201
    * def unidadId = response.unidades[0].id

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s07-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario F3 07",
        "cedula": "#('V-807' + uid.substring(0, 5))",
        "correo": "#('prop.p807.' + uid + '@condominio.test')",
        "telefono": "+584145550701",
        "password": "fake-qa-p807-123456!",
        "unidad_solicitada_id": #(unidadId),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s07-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(unidadId), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/usuarios/' + propId + '/reset-password-temporal'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s07-rst-' + java.util.UUID.randomUUID()
    And request { password_temporal: "#('fake-qa-tmp-' + uid + '-123456!')" }
    When method post
    Then status 200
    And match response == { usuario_id: #(propId), debe_cambiar_password: true, mensaje: '#string' }

  @tier1 @f3
  Scenario: 8. VICEPRESIDENTE restablece clave temporal de INQUILINO y replay idempotente retorna X-Idempotency-Replayed=true
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s08-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-08 ' + uid)", tipo: 'TORRE', identificadores: ["#('P808-' + uid)"] }
    When method post
    Then status 201
    * def unidadId = response.unidades[0].id

    * def vpEmail = 'vp.p808.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s08-regv-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Vicepresidente F3 08",
        "cedula": "#('V-808A' + uid.substring(0, 4))",
        "correo": "#(vpEmail)",
        "telefono": "+584145550801",
        "password": "fake-qa-vp08-123456!",
        "unidad_solicitada_id": #(unidadId),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def vpId = response.id

    Given path '/api/usuarios/' + vpId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s08-asgv-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(unidadId), tipo_ocupante: 'PROPIETARIO', rol: 'VICEPRESIDENTE' }
    When method put
    Then status 200

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s08-regi-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Inquilino F3 08",
        "cedula": "#('V-808B' + uid.substring(0, 4))",
        "correo": "#('inq.p808.' + uid + '@condominio.test')",
        "telefono": "+584145550802",
        "password": "fake-qa-inq08-123456!",
        "unidad_solicitada_id": #(unidadId),
        "tipo_ocupante_solicitado": "INQUILINO"
      }
      """
    When method post
    Then status 201
    * def inqId = response.id

    Given path '/api/usuarios/' + inqId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s08-asgi-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(unidadId), tipo_ocupante: 'INQUILINO', rol: 'INQUILINO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(vpEmail)", password: 'fake-qa-vp08-123456!' }
    When method post
    Then status 200
    * def vpCsrf = response.csrf_token

    * def idempKey = 'p8-s08-rst-' + java.util.UUID.randomUUID()
    Given path '/api/usuarios/' + inqId + '/reset-password-temporal'
    And header X-CSRF-Token = vpCsrf
    And header Idempotency-Key = idempKey
    And request { password_temporal: 'ClaveSegura123!' }
    When method post
    Then status 200
    And match response.debe_cambiar_password == true

    Given path '/api/usuarios/' + inqId + '/reset-password-temporal'
    And header X-CSRF-Token = vpCsrf
    And header Idempotency-Key = idempKey
    And request { password_temporal: 'ClaveSegura123!' }
    When method post
    Then status 200
    And match header X-Idempotency-Replayed == 'true'
    And match response.usuario_id == inqId

  @tier1 @f3
  Scenario: 9. Reset temporal revoca inmediatamente access_token y refresh_token previos del residente
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s09-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-09 ' + uid)", tipo: 'TORRE', identificadores: ["#('P809-' + uid)"] }
    When method post
    Then status 201
    * def unidadId = response.unidades[0].id

    * def propEmail = 'prop.p809.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s09-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente F3 09",
        "cedula": "#('V-809' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145550901",
        "password": "fake-qa-p809-123456!",
        "unidad_solicitada_id": #(unidadId),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s09-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(unidadId), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p809-123456!' }
    When method post
    Then status 200
    * def fmtCookie = function(name, val){ return val.startsWith('"') ? (name + '=' + val) : (name + '="' + val + '"'); }
    * def oldAccessCookie = fmtCookie('access_token', responseCookies.access_token.value)
    * def oldRefreshCookie = fmtCookie('refresh_token', responseCookies.refresh_token.value)
    * def oldCsrf = response.csrf_token

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf2 = response.csrf_token

    * def tempPass = 'fake-qa-tmp-' + uid + '-123456!'
    Given path '/api/usuarios/' + propId + '/reset-password-temporal'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s09-rst-' + java.util.UUID.randomUUID()
    And request { password_temporal: "#(tempPass)" }
    When method post
    Then status 200

    Given path '/api/auth/logout'
    And header X-CSRF-Token = presCsrf2
    When method post
    Then status 200

    Given path '/api/auth/me'
    And header Cookie = oldAccessCookie
    When method get
    Then status 401

    Given path '/api/auth/refresh'
    And header Cookie = oldRefreshCookie
    And header X-CSRF-Token = oldCsrf
    When method post
    Then status 401

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(tempPass)" }
    When method post
    Then status 200
    And match response.debe_cambiar_password == true

  # --- F4: POST /api/auth/change-password (3 escenarios) ---

  @tier1 @f4
  Scenario: 10. Residente con clave temporal inicia sesión con debe_cambiar_password=true, rota clave y flag pasa a false
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s10-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-10 ' + uid)", tipo: 'TORRE', identificadores: ["#('P810-' + uid)"] }
    When method post
    Then status 201
    * def unidadId = response.unidades[0].id

    * def propEmail = 'prop.p810.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s10-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente F4 10",
        "cedula": "#('V-810' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145551001",
        "password": "fake-qa-p810-123456!",
        "unidad_solicitada_id": #(unidadId),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s10-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(unidadId), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    * def tempPass = 'fake-qa-tmp-' + uid + '-123456!'
    Given path '/api/usuarios/' + propId + '/reset-password-temporal'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s10-rst-' + java.util.UUID.randomUUID()
    And request { password_temporal: "#(tempPass)" }
    When method post
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(tempPass)" }
    When method post
    Then status 200
    And match response.debe_cambiar_password == true
    * def propCsrf = response.csrf_token

    Given path '/api/auth/me'
    When method get
    Then status 200
    And match response.debe_cambiar_password == true

    * def newPass = 'fake-qa-rot-' + uid + '-123456!'
    Given path '/api/auth/change-password'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s10-chg-' + java.util.UUID.randomUUID()
    And request { password_actual: "#(tempPass)", nueva_password: "#(newPass)" }
    When method post
    Then status 200
    And match response.debe_cambiar_password == false

    Given path '/api/auth/me'
    When method get
    Then status 200
    And match response.debe_cambiar_password == false

  @tier1 @f4
  Scenario: 11. Tras change-password, contraseña anterior falla con 401 y nueva contraseña inicia sesión con 200
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s11-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-11 ' + uid)", tipo: 'TORRE', identificadores: ["#('P811-' + uid)"] }
    When method post
    Then status 201
    * def unidadId = response.unidades[0].id

    * def propEmail = 'prop.p811.' + uid + '@condominio.test'
    * def oldPass = 'fake-qa-old-' + uid + '-123456!'
    * def newPass = 'fake-qa-new-' + uid + '-123456!'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s11-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente F4 11",
        "cedula": "#('V-811' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145551101",
        "password": "#(oldPass)",
        "unidad_solicitada_id": #(unidadId),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s11-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(unidadId), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(oldPass)" }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token

    Given path '/api/auth/change-password'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s11-chg-' + java.util.UUID.randomUUID()
    And request { password_actual: "#(oldPass)", nueva_password: "#(newPass)" }
    When method post
    Then status 200
    * def rotCsrf = (karate.response ? karate.response.header('X-CSRF-Token') : null) || (responseCookies && responseCookies.csrf_token ? responseCookies.csrf_token.value : propCsrf)

    Given path '/api/auth/logout'
    And header X-CSRF-Token = rotCsrf
    When method post
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(oldPass)" }
    When method post
    Then status 401

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(newPass)" }
    When method post
    Then status 200
    And match response.csrf_token == '#string'

  @tier1 @f4
  Scenario: 12. Replay idempotente en change-password retorna X-Idempotency-Replayed=true y mantiene sesión válida
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s12-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-12 ' + uid)", tipo: 'TORRE', identificadores: ["#('P812-' + uid)"] }
    When method post
    Then status 201
    * def unidadId = response.unidades[0].id

    * def propEmail = 'prop.p812.' + uid + '@condominio.test'
    * def oldPass = 'fake-qa-old-' + uid + '-123456!'
    * def newPass = 'fake-qa-new-' + uid + '-123456!'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s12-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente F4 12",
        "cedula": "#('V-812' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145551201",
        "password": "#(oldPass)",
        "unidad_solicitada_id": #(unidadId),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s12-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(unidadId), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(oldPass)" }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token

    * def chgKey = 'p8-s12-chg-' + java.util.UUID.randomUUID()
    Given path '/api/auth/change-password'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = chgKey
    And request { password_actual: "#(oldPass)", nueva_password: "#(newPass)" }
    When method post
    Then status 200
    * def rotCsrf = (karate.response ? karate.response.header('X-CSRF-Token') : null) || (responseCookies && responseCookies.csrf_token ? responseCookies.csrf_token.value : propCsrf)

    Given path '/api/auth/change-password'
    And header X-CSRF-Token = rotCsrf
    And header Idempotency-Key = chgKey
    And request { password_actual: "#(oldPass)", nueva_password: "#(newPass)" }
    When method post
    Then status 200
    And match header X-Idempotency-Replayed == 'true'

    Given path '/api/auth/me'
    When method get
    Then status 200
    And match response.debe_cambiar_password == false

  # --- F5: PUT /api/auth/unidad-activa y unidades_ocupadas (3 escenarios) ---

  @tier1 @f5
  Scenario: 13. Login y /api/auth/me incluyen debe_cambiar_password, unidad_activa_id y estructura completa de unidades_ocupadas
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s13-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-13 ' + uid)", tipo: 'TORRE', identificadores: ["#('P813-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p813.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s13-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente F5 13",
        "cedula": "#('V-813' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145551301",
        "password": "fake-qa-p813-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s13-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p813-123456!' }
    When method post
    Then status 200
    And match response.debe_cambiar_password == false
    And match response.unidad_activa_id == u1
    And match response.unidades_ocupadas contains { id: #(u1), identificador: '#string', tipo: '#string', alicuota: '#notnull' }
    * def propCsrf = response.csrf_token

    Given path '/api/auth/me'
    When method get
    Then status 200
    And match response.unidad_activa_id == u1
    And match response.unidades_ocupadas contains { id: #(u1), identificador: '#string', tipo: '#string', alicuota: '#notnull' }

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s13-ua-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1) }
    When method put
    Then status 200
    And match response.unidad_activa_id == u1

  @tier1 @f5
  Scenario: 14. Propietario multi-inmueble cambia unidad_activa_id entre dos unidades activas y persiste en /api/auth/me
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s14-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-14 ' + uid)", tipo: 'TORRE', identificadores: ["#('P814A-' + uid)", "#('P814B-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id
    * def u2 = response.unidades[1].id

    * def propEmail = 'prop.p814.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s14-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario Multi 14",
        "cedula": "#('V-814' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145551401",
        "password": "fake-qa-p814-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s14-asg1-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s14-asg2-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u2), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p814-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token

    Given path '/api/auth/me'
    When method get
    Then status 200
    * def ids = karate.map(response.unidades_ocupadas, function(x){ return x.id })
    And match ids contains u1
    And match ids contains u2

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s14-ua1-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1) }
    When method put
    Then status 200
    And match response.unidad_activa_id == u1

    Given path '/api/auth/me'
    When method get
    Then status 200
    And match response.unidad_activa_id == u1

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s14-ua2-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u2) }
    When method put
    Then status 200
    And match response.unidad_activa_id == u2

  @tier1 @f5
  Scenario: 15. Replay idempotente en PUT /api/auth/unidad-activa retorna X-Idempotency-Replayed=true y AuthMeResponse
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def idempKey = 'p8-s15-ua-' + java.util.UUID.randomUUID()
    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = idempKey
    And request { unidad_id: 1 }
    When method put
    Then status 200
    And match response.unidad_activa_id == 1

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = idempKey
    And request { unidad_id: 1 }
    When method put
    Then status 200
    And match header X-Idempotency-Replayed == 'true'
    And match response.unidad_activa_id == 1

  # --- F6: Estacionamientos y Maleteros CRUD + Finanzas (4 escenarios) ---

  @tier1 @f6
  Scenario: 16. PRESIDENTE crea puesto de estacionamiento y maletero vinculados a unidad y los lista en /complementos
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s16-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-16 ' + uid)", tipo: 'TORRE', identificadores: ["#('P816-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s16-pk-' + java.util.UUID.randomUUID()
    And request { codigo: "#('E-' + uid)", ubicacion: 'Sótano 1', tipo: 'TECHADO', unidad_id: #(u1), alicuota_adicional: '0.5000', tarifa_fija_usd: '15.00', activo: true }
    When method post
    Then status 201
    And match response.unidad_id == u1
    * def puestoId = response.id

    Given path '/api/estructura/maleteros'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s16-ml-' + java.util.UUID.randomUUID()
    And request { codigo: "#('M-' + uid)", ubicacion: 'Nivel PB', unidad_id: #(u1), alicuota_adicional: '0.2500', tarifa_fija_usd: '10.00', activo: true }
    When method post
    Then status 201
    And match response.unidad_id == u1
    * def maleteroId = response.id

    Given path '/api/estructura/complementos'
    And param unidad_id = u1
    When method get
    Then status 200
    * def pkList = karate.filter(response.puestos_estacionamiento, function(x){ return x.id == puestoId })
    * def mlList = karate.filter(response.maleteros, function(x){ return x.id == maleteroId })
    And match pkList == '#[1]'
    And match mlList == '#[1]'

  @tier1 @f6
  Scenario: 17. VICEPRESIDENTE actualiza puesto de estacionamiento y maletero y verifica cambios en /complementos
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s17-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-17 ' + uid)", tipo: 'TORRE', identificadores: ["#('P817-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def vpEmail = 'vp.p817.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s17-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "VP F6 17",
        "cedula": "#('V-817' + uid.substring(0, 5))",
        "correo": "#(vpEmail)",
        "telefono": "+584145551701",
        "password": "fake-qa-p817-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def vpId = response.id

    Given path '/api/usuarios/' + vpId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s17-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'VICEPRESIDENTE' }
    When method put
    Then status 200

    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s17-pk-' + java.util.UUID.randomUUID()
    And request { codigo: "#('E17-' + uid)", ubicacion: 'Sótano 1', tipo: 'SIMPLE', unidad_id: #(u1), alicuota_adicional: '0.2000', tarifa_fija_usd: '12.00', activo: true }
    When method post
    Then status 201
    * def puestoId = response.id

    Given path '/api/estructura/maleteros'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s17-ml-' + java.util.UUID.randomUUID()
    And request { codigo: "#('M17-' + uid)", ubicacion: 'Sótano 1', unidad_id: #(u1), alicuota_adicional: '0.1000', tarifa_fija_usd: '6.00', activo: true }
    When method post
    Then status 201
    * def maleteroId = response.id

    Given path '/api/auth/login'
    And request { correo: "#(vpEmail)", password: 'fake-qa-p817-123456!' }
    When method post
    Then status 200
    * def vpCsrf = response.csrf_token

    Given path '/api/estructura/estacionamientos/' + puestoId
    And header X-CSRF-Token = vpCsrf
    And header Idempotency-Key = 'p8-s17-upk-' + java.util.UUID.randomUUID()
    And request { codigo: "#('E17-' + uid)", ubicacion: 'Sótano 2 VIP', tipo: 'DOBLE', unidad_id: #(u1), alicuota_adicional: '0.8000', tarifa_fija_usd: '25.00', activo: true }
    When method put
    Then status 200
    And match response.ubicacion == 'Sótano 2 VIP'

    Given path '/api/estructura/maleteros/' + maleteroId
    And header X-CSRF-Token = vpCsrf
    And header Idempotency-Key = 'p8-s17-uml-' + java.util.UUID.randomUUID()
    And request { codigo: "#('M17-' + uid)", ubicacion: 'Nivel Mezzanina', unidad_id: #(u1), alicuota_adicional: '0.3000', tarifa_fija_usd: '14.00', activo: true }
    When method put
    Then status 200
    And match response.ubicacion == 'Nivel Mezzanina'

    Given path '/api/estructura/complementos'
    And param unidad_id = u1
    When method get
    Then status 200
    * def pkUpd = karate.filter(response.puestos_estacionamiento, function(x){ return x.id == puestoId })
    And match pkUpd[0].ubicacion == 'Sótano 2 VIP'

  @tier1 @f6
  Scenario: 18. PRESIDENTE elimina puesto de estacionamiento y maletero y dejan de aparecer activos en /complementos
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s18-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-18 ' + uid)", tipo: 'TORRE', identificadores: ["#('P818-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s18-pk-' + java.util.UUID.randomUUID()
    And request { codigo: "#('E18-' + uid)", ubicacion: 'Sótano 1', tipo: 'SIMPLE', unidad_id: #(u1), alicuota_adicional: '0.1000', tarifa_fija_usd: '10.00', activo: true }
    When method post
    Then status 201
    * def puestoId = response.id

    Given path '/api/estructura/maleteros'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s18-ml-' + java.util.UUID.randomUUID()
    And request { codigo: "#('M18-' + uid)", ubicacion: 'Sótano 1', unidad_id: #(u1), alicuota_adicional: '0.1000', tarifa_fija_usd: '5.00', activo: true }
    When method post
    Then status 201
    * def maleteroId = response.id

    Given path '/api/estructura/estacionamientos/' + puestoId
    And header X-CSRF-Token = presCsrf
    When method delete
    * assert [200, 204].indexOf(responseStatus) >= 0

    Given path '/api/estructura/maleteros/' + maleteroId
    And header X-CSRF-Token = presCsrf
    When method delete
    * assert [200, 204].indexOf(responseStatus) >= 0

    Given path '/api/estructura/complementos'
    And param unidad_id = u1
    When method get
    Then status 200
    * def pkLeft = karate.filter(response.puestos_estacionamiento, function(x){ return x.id == puestoId && x.activo == true })
    * def mlLeft = karate.filter(response.maleteros, function(x){ return x.id == maleteroId && x.activo == true })
    And match pkLeft == '#[0]'
    And match mlLeft == '#[0]'

  @tier1 @f6 @parallel=false
  Scenario: 19. Facturación incorpora cargos de estacionamiento y maletero vinculados en /desglose del recibo
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s19-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-19 ' + uid)", tipo: 'TORRE', identificadores: ["#('P819-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def pkCode = 'E19-' + uid
    * def mlCode = 'M19-' + uid
    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s19-pk-' + java.util.UUID.randomUUID()
    And request { codigo: "#(pkCode)", ubicacion: 'Sótano 1', tipo: 'TECHADO', unidad_id: #(u1), alicuota_adicional: '0.0000', tarifa_fija_usd: '15.00', activo: true }
    When method post
    Then status 201

    Given path '/api/estructura/maleteros'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s19-ml-' + java.util.UUID.randomUUID()
    And request { codigo: "#(mlCode)", ubicacion: 'Nivel PB', unidad_id: #(u1), alicuota_adicional: '0.0000', tarifa_fija_usd: '10.00', activo: true }
    When method post
    Then status 201

    Given path '/api/finanzas/tasa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s19-tasa-' + java.util.UUID.randomUUID()
    And request { tasa_usd_ves: '45.0000' }
    When method post
    Then status 201

    Given path '/api/finanzas/egresos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s19-egr-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-01', categoria: 'MANTENIMIENTO', descripcion: "#('Limpieza ' + uid)", monto: '40.00', moneda: 'USD', es_gasto_comun: true }
    When method post
    Then status 201

    Given path '/api/finanzas/facturar-periodo'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s19-fact-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-01', modalidad: 'PARTES_IGUALES', incluir_fondo_reserva: false, cuota_extraordinaria_total_usd: '0.00' }
    When method post
    Then status 201

    Given path '/api/finanzas/resumen'
    And param periodo = '2092-01'
    When method get
    Then status 200
    * def recs = karate.filter(response.estado_cobranza, function(x){ return x.unidad_id == u1 })
    * def reciboId = recs[0].recibo_id

    Given path '/api/finanzas/recibos/' + reciboId + '/desglose'
    When method get
    Then status 200
    * def dump = karate.toString(response)
    * assert dump.indexOf(pkCode) >= 0 || dump.indexOf(mlCode) >= 0

  # --- F7: Motor PDF determinista (4 escenarios) ---

  @tier1 @f7 @parallel=false
  Scenario: 20. Propietario descarga PDF PRELIMINAR de recibo con cabeceras attachment y firma binaria %PDF-
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s20-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-20 ' + uid)", tipo: 'TORRE', identificadores: ["#('P820-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p820.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s20-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario F7 20",
        "cedula": "#('V-820' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145552001",
        "password": "fake-qa-p820-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s20-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/finanzas/tasa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s20-tasa-' + java.util.UUID.randomUUID()
    And request { tasa_usd_ves: '45.0000' }
    When method post
    Then status 201

    Given path '/api/finanzas/egresos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s20-egr-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-02', categoria: 'MANTENIMIENTO', descripcion: "#('Bomba ' + uid)", monto: '25.00', moneda: 'USD', es_gasto_comun: true }
    When method post
    Then status 201

    Given path '/api/finanzas/facturar-periodo'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s20-fact-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-02', modalidad: 'PARTES_IGUALES', incluir_fondo_reserva: false, cuota_extraordinaria_total_usd: '0.00' }
    When method post
    Then status 201

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p820-123456!' }
    When method post
    Then status 200

    Given path '/api/finanzas/resumen'
    And param periodo = '2092-02'
    When method get
    Then status 200
    * def recs = karate.filter(response.estado_cobranza, function(x){ return x.unidad_id == u1 })
    * def reciboId = recs[0].recibo_id

    Given path '/api/finanzas/recibos/' + reciboId + '/pdf'
    When method get
    Then status 200
    And match header Content-Type contains 'application/pdf'
    And match header Content-Disposition contains 'attachment'
    And match header Content-Disposition contains 'PRELIMINAR'
    * def pdfHead = new java.lang.String(responseBytes, 'US-ASCII')
    * assert pdfHead.startsWith('%PDF-') == true

  @tier1 @f7 @parallel=false
  Scenario: 21. Tras cierre-mensual, descarga de recibo PDF refleja estado OFICIAL en Content-Disposition
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s21-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-21 ' + uid)", tipo: 'TORRE', identificadores: ["#('P821-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p821.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s21-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario F7 21",
        "cedula": "#('V-821' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145552101",
        "password": "fake-qa-p821-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s21-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/finanzas/tasa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s21-tasa-' + java.util.UUID.randomUUID()
    And request { tasa_usd_ves: '45.0000' }
    When method post
    Then status 201

    Given path '/api/finanzas/egresos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s21-egr-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-03', categoria: 'MANTENIMIENTO', descripcion: "#('Ascensor ' + uid)", monto: '30.00', moneda: 'USD', es_gasto_comun: true }
    When method post
    Then status 201

    Given path '/api/finanzas/facturar-periodo'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s21-fact-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-03', modalidad: 'PARTES_IGUALES', incluir_fondo_reserva: false, cuota_extraordinaria_total_usd: '0.00' }
    When method post
    Then status 201

    Given path '/api/finanzas/cierre-mensual'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s21-cie-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-03' }
    When method post
    Then status 200
    And match response.estado == 'CERRADO'

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p821-123456!' }
    When method post
    Then status 200

    Given path '/api/finanzas/resumen'
    And param periodo = '2092-03'
    When method get
    Then status 200
    * def recs = karate.filter(response.estado_cobranza, function(x){ return x.unidad_id == u1 })
    * def reciboId = recs[0].recibo_id

    Given path '/api/finanzas/recibos/' + reciboId + '/pdf'
    When method get
    Then status 200
    And match header Content-Type contains 'application/pdf'
    And match header Content-Disposition contains 'OFICIAL'
    * def pdfHead = new java.lang.String(responseBytes, 'US-ASCII')
    * assert pdfHead.startsWith('%PDF-') == true

  @tier1 @f7 @parallel=false
  Scenario: 22. Propietario emite certificado de solvencia y descarga su PDF con folio oficial y bytes %PDF-
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s22-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-22 ' + uid)", tipo: 'TORRE', identificadores: ["#('P822-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p822.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s22-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario F7 22",
        "cedula": "#('V-822' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145552201",
        "password": "fake-qa-p822-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s22-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p822-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token

    Given path '/api/finanzas/solvencia/' + u1
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s22-solv-' + java.util.UUID.randomUUID()
    When method post
    Then status 201
    * def certId = response.id
    * def folio = response.folio

    Given path '/api/finanzas/solvencia/' + certId + '/pdf'
    When method get
    Then status 200
    And match header Content-Type contains 'application/pdf'
    And match header Content-Disposition contains 'attachment'
    And match header Content-Disposition contains ('solvencia_' + folio + '.pdf')
    * def pdfHead = new java.lang.String(responseBytes, 'US-ASCII')
    * assert pdfHead.startsWith('%PDF-') == true

  @tier1 @f7 @parallel=false
  Scenario: 23. TESORERO descarga PDF de recibo y solvencia de cualquier unidad del condominio
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s23-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-23 ' + uid)", tipo: 'TORRE', identificadores: ["#('P823A-' + uid)", "#('P823B-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id
    * def u2 = response.unidades[1].id

    * def tesEmail = 'tes.p823.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s23-regt-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Tesorero F7 23",
        "cedula": "#('V-823T' + uid.substring(0, 4))",
        "correo": "#(tesEmail)",
        "telefono": "+584145552301",
        "password": "fake-qa-tes23-123456!",
        "unidad_solicitada_id": #(u2),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def tesId = response.id

    Given path '/api/usuarios/' + tesId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s23-asgt-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u2), tipo_ocupante: 'PROPIETARIO', rol: 'TESORERO' }
    When method put
    Then status 200

    Given path '/api/finanzas/solvencia/' + u1
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s23-solv-' + java.util.UUID.randomUUID()
    When method post
    Then status 201
    * def certId = response.id

    Given path '/api/finanzas/tasa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s23-tasa-' + java.util.UUID.randomUUID()
    And request { tasa_usd_ves: '45.0000' }
    When method post
    Then status 201

    Given path '/api/finanzas/egresos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s23-egr-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-04', categoria: 'MANTENIMIENTO', descripcion: "#('Pintura ' + uid)", monto: '20.00', moneda: 'USD', es_gasto_comun: true }
    When method post
    Then status 201

    Given path '/api/finanzas/facturar-periodo'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s23-fact-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-04', modalidad: 'PARTES_IGUALES', incluir_fondo_reserva: false, cuota_extraordinaria_total_usd: '0.00' }
    When method post
    Then status 201

    Given path '/api/auth/login'
    And request { correo: "#(tesEmail)", password: 'fake-qa-tes23-123456!' }
    When method post
    Then status 200

    Given path '/api/finanzas/resumen'
    And param periodo = '2092-04'
    When method get
    Then status 200
    * def recs = karate.filter(response.estado_cobranza, function(x){ return x.unidad_id == u1 })
    * def reciboId = recs[0].recibo_id

    Given path '/api/finanzas/recibos/' + reciboId + '/pdf'
    When method get
    Then status 200
    * def recPdf = new java.lang.String(responseBytes, 'US-ASCII')
    * assert recPdf.startsWith('%PDF-') == true

    Given path '/api/finanzas/solvencia/' + certId + '/pdf'
    When method get
    Then status 200
    * def solPdf = new java.lang.String(responseBytes, 'US-ASCII')
    * assert solPdf.startsWith('%PDF-') == true

  # --- F8: Reenvío SMTP de PDF (3 escenarios) ---

  @tier1 @f8 @parallel=false
  Scenario: 24. Propietario solicita reenvío SMTP del PDF de su recibo vía /reenviar-pdf
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s24-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-24 ' + uid)", tipo: 'TORRE', identificadores: ["#('P824-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p824.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s24-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario F8 24",
        "cedula": "#('V-824' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145552401",
        "password": "fake-qa-p824-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s24-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/finanzas/tasa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s24-tasa-' + java.util.UUID.randomUUID()
    And request { tasa_usd_ves: '45.0000' }
    When method post
    Then status 201

    Given path '/api/finanzas/egresos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s24-egr-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-05', categoria: 'MANTENIMIENTO', descripcion: "#('Reenvío ' + uid)", monto: '15.00', moneda: 'USD', es_gasto_comun: true }
    When method post
    Then status 201

    Given path '/api/finanzas/facturar-periodo'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s24-fact-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-05', modalidad: 'PARTES_IGUALES', incluir_fondo_reserva: false, cuota_extraordinaria_total_usd: '0.00' }
    When method post
    Then status 201

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p824-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token

    Given path '/api/finanzas/resumen'
    And param periodo = '2092-05'
    When method get
    Then status 200
    * def recs = karate.filter(response.estado_cobranza, function(x){ return x.unidad_id == u1 })
    * def reciboId = recs[0].recibo_id

    Given path '/api/finanzas/recibos/' + reciboId + '/reenviar-pdf'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s24-mail-' + java.util.UUID.randomUUID()
    When method post
    * assert [200, 202].indexOf(responseStatus) >= 0
    And match response.mensaje == '#string'

  @tier1 @f8 @parallel=false
  Scenario: 25. Propietario solicita reenvío SMTP del PDF de certificado de solvencia vía /reenviar-pdf
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s25-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-25 ' + uid)", tipo: 'TORRE', identificadores: ["#('P825-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p825.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s25-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario F8 25",
        "cedula": "#('V-825' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145552501",
        "password": "fake-qa-p825-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s25-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p825-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token

    Given path '/api/finanzas/solvencia/' + u1
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s25-solv-' + java.util.UUID.randomUUID()
    When method post
    Then status 201
    * def certId = response.id

    Given path '/api/finanzas/solvencia/' + certId + '/reenviar-pdf'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s25-mail-' + java.util.UUID.randomUUID()
    When method post
    * assert [200, 202].indexOf(responseStatus) >= 0
    And match response.mensaje == '#string'

  @tier1 @f8 @parallel=false
  Scenario: 26. Replay idempotente en reenvío SMTP de recibo y solvencia devuelve X-Idempotency-Replayed=true
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s26-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-26 ' + uid)", tipo: 'TORRE', identificadores: ["#('P826-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    Given path '/api/finanzas/solvencia/' + u1
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s26-solv-' + java.util.UUID.randomUUID()
    When method post
    Then status 201
    * def certId = response.id

    Given path '/api/finanzas/tasa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s26-tasa-' + java.util.UUID.randomUUID()
    And request { tasa_usd_ves: '45.0000' }
    When method post
    Then status 201

    Given path '/api/finanzas/egresos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s26-egr-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-06', categoria: 'MANTENIMIENTO', descripcion: "#('Replay ' + uid)", monto: '15.00', moneda: 'USD', es_gasto_comun: true }
    When method post
    Then status 201

    Given path '/api/finanzas/facturar-periodo'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s26-fact-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-06', modalidad: 'PARTES_IGUALES', incluir_fondo_reserva: false, cuota_extraordinaria_total_usd: '0.00' }
    When method post
    Then status 201

    Given path '/api/finanzas/resumen'
    And param periodo = '2092-06'
    When method get
    Then status 200
    * def recs = karate.filter(response.estado_cobranza, function(x){ return x.unidad_id == u1 })
    * def reciboId = recs[0].recibo_id

    * def recMailKey = 'p8-s26-rmail-' + java.util.UUID.randomUUID()
    Given path '/api/finanzas/recibos/' + reciboId + '/reenviar-pdf'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = recMailKey
    When method post
    * assert [200, 202].indexOf(responseStatus) >= 0

    Given path '/api/finanzas/recibos/' + reciboId + '/reenviar-pdf'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = recMailKey
    When method post
    * assert [200, 202].indexOf(responseStatus) >= 0
    And match header X-Idempotency-Replayed == 'true'

    * def solMailKey = 'p8-s26-smail-' + java.util.UUID.randomUUID()
    Given path '/api/finanzas/solvencia/' + certId + '/reenviar-pdf'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = solMailKey
    When method post
    * assert [200, 202].indexOf(responseStatus) >= 0

    Given path '/api/finanzas/solvencia/' + certId + '/reenviar-pdf'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = solMailKey
    When method post
    * assert [200, 202].indexOf(responseStatus) >= 0
    And match header X-Idempotency-Replayed == 'true'

  # --- F9: Política camera=() backend + ciclo QR firmado (2 escenarios) ---

  @tier1 @f9
  Scenario: 27. API FastAPI /health preserva Permissions-Policy camera=() junto a cabeceras OSHP
    Given path '/health'
    When method get
    Then status 200
    And match response == { status: 'healthy' }
    And match header Permissions-Policy contains 'camera=()'
    And match header X-Content-Type-Options == 'nosniff'
    And match header Cache-Control == 'no-store'

  @tier1 @f9 @parallel=false
  Scenario: 28. Ciclo QR firmado: emisión de pase y verificación por CONSERJE + verificación pública de QR de solvencia
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s28-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-28 ' + uid)", tipo: 'TORRE', identificadores: ["#('P828-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p828.' + uid + '@condominio.test'
    * def consEmail = 'cons.p828.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s28-regp-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario F9 28",
        "cedula": "#('V-828A' + uid.substring(0, 4))",
        "correo": "#(propEmail)",
        "telefono": "+584145552801",
        "password": "fake-qa-p828-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s28-asgp-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s28-regc-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Conserje F9 28",
        "cedula": "#('V-828B' + uid.substring(0, 4))",
        "correo": "#(consEmail)",
        "telefono": "+584145552802",
        "password": "fake-qa-c828-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "INQUILINO"
      }
      """
    When method post
    Then status 201
    * def consId = response.id

    Given path '/api/usuarios/' + consId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s28-asgc-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'INQUILINO', rol: 'CONSERJE' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p828-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token

    Given path '/api/accesos/pases'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s28-pase-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), nombre_visitante: 'Visitante F9 28', cedula_visitante: 'V-33280011', modalidad: 'UNICO_USO' }
    When method post
    Then status 201
    * def qrToken = response.qr_token

    Given path '/api/finanzas/solvencia/' + u1
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s28-solv-' + java.util.UUID.randomUUID()
    When method post
    Then status 201
    * def folio = response.folio
    * def firma = response.firma_hmac
    And match response.qr_token == '#string'

    Given path '/api/auth/login'
    And request { correo: "#(consEmail)", password: 'fake-qa-c828-123456!' }
    When method post
    Then status 200
    * def consCsrf = response.csrf_token

    Given path '/api/accesos/verificar-qr'
    And header X-CSRF-Token = consCsrf
    And header Idempotency-Key = 'p8-s28-vqr-' + java.util.UUID.randomUUID()
    And request { qr_token: "#(qrToken)" }
    When method post
    Then status 200
    And match response.autorizado == true

    Given path '/api/finanzas/solvencia/verificar/' + folio
    And param sig = firma
    When method get
    Then status 200
    And match response.valido == true
    And match response.vigente == true

  # --- F10: WS /ws/notificaciones (4 escenarios) ---

  @tier1 @f10 @parallel=false
  Scenario: 29. Handshake autenticado en WS /ws/notificaciones con Origin permitido y heartbeat ping/pong
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def rawCookie = responseCookies.access_token.value
    * def wsCookie = rawCookie.startsWith('"') ? 'access_token=' + rawCookie : 'access_token="' + rawCookie + '"'
    * def wsHeaders = { Cookie: '#(wsCookie)', Origin: 'http://localhost:8080' }
    * def ws = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: wsHeaders })
    * eval ws.send('ping')
    * listen 3000
    * eval ws.close()
    * assert listenResult != null
    * assert listenResult == 'pong'

  @tier1 @f10 @parallel=false
  Scenario: 30. WS /ws/notificaciones acepta Origin Vite localhost:5173 y Origin omitido en qa_test respondiendo pong
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def rawCookie = responseCookies.access_token.value
    * def wsCookie = rawCookie.startsWith('"') ? 'access_token=' + rawCookie : 'access_token="' + rawCookie + '"'

    * def wsHeadersVite = { Cookie: '#(wsCookie)', Origin: 'http://localhost:5173' }
    * def ws1 = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: wsHeadersVite })
    * eval ws1.send('ping')
    * listen 3000
    * eval ws1.close()
    * assert listenResult == 'pong'

    * def wsHeadersNoOrigin = { Cookie: '#(wsCookie)' }
    * def ws2 = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: wsHeadersNoOrigin })
    * eval ws2.send('ping')
    * listen 3000
    * eval ws2.close()
    * assert listenResult == 'pong'

  @tier1 @f10 @parallel=false
  Scenario: 31. WS /ws/notificaciones recibe evento COMUNICADO en vivo vía KeyDB Pub/Sub al publicar comunicado
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token
    * def rawCookie = responseCookies.access_token.value
    * def wsCookie = rawCookie.startsWith('"') ? 'access_token=' + rawCookie : 'access_token="' + rawCookie + '"'
    * def wsHeaders = { Cookie: '#(wsCookie)', Origin: 'http://localhost:8080' }

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    * def msgTitle = 'Aviso WS ' + uid
    * def ws = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: wsHeaders })

    Given path '/api/comunicados'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s31-com-' + java.util.UUID.randomUUID()
    And request { titulo: "#(msgTitle)", contenido: "#('Notificación en vivo Pub/Sub ' + uid)" }
    When method post
    Then status 201

    * listen 4000
    * eval ws.close()
    * assert listenResult != null
    * json evt = listenResult
    And match evt.tipo == 'COMUNICADO'
    And match evt.condominio_id == '#number'
    And match evt.titulo == '#string'
    And match evt.detalle == '#string'
    And match evt.timestamp == '#string'

  @tier1 @f10 @parallel=false
  Scenario: 32. WS /ws/notificaciones recibe eventos INCIDENCIA y CONSULTA en vivo al crear incidencia y consulta
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token
    * def rawCookie = responseCookies.access_token.value
    * def wsCookie = rawCookie.startsWith('"') ? 'access_token=' + rawCookie : 'access_token="' + rawCookie + '"'
    * def wsHeaders = { Cookie: '#(wsCookie)', Origin: 'http://localhost:8080' }

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    * def wsInc = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: wsHeaders })

    Given path '/api/incidencias/crear'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s32-inc-' + java.util.UUID.randomUUID()
    And request { area: "#('Bomba WS ' + uid)", descripcion: 'Fuga menor detectada en prueba WS' }
    When method post
    Then status 201

    * listen 4000
    * eval wsInc.close()
    * assert listenResult != null
    * json evtInc = listenResult
    And match evtInc.tipo == 'INCIDENCIA'
    And match evtInc.condominio_id == '#number'

    * def wsCon = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: wsHeaders })

    Given path '/api/consultas'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s32-con-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "titulo": "#('Consulta WS ' + uid)",
        "descripcion_legal": "Consulta LPH de prueba para evento WebSocket en vivo.",
        "tipo_consulta": "CARTA_CONSULTA_1RA",
        "regla_quorum": "MAYORIA_SIMPLE",
        "fecha_cierre": "2099-12-31T23:59:59Z",
        "opciones": [
          { "etiqueta": "Aprobar", "es_opcion_aprobatoria": true },
          { "etiqueta": "Rechazar", "es_opcion_aprobatoria": false }
        ]
      }
      """
    When method post
    Then status 201

    * listen 4000
    * eval wsCon.close()
    * assert listenResult != null
    * json evtCon = listenResult
    And match evtCon.tipo == 'CONSULTA'
    And match evtCon.condominio_id == '#number'

  # --- F11: Fan-out Pub/Sub y Reconexión WS (2 escenarios) ---

  @tier1 @f11 @parallel=false
  Scenario: 33. Fan-out multi-cliente y aislamiento por unidad: COMUNICADO llega a todos pero PAQUETE de uA no filtra a uB
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s33-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-33 ' + uid)", tipo: 'TORRE', identificadores: ["#('P833A-' + uid)", "#('P833B-' + uid)"] }
    When method post
    Then status 201
    * def uA = response.unidades[0].id
    * def uB = response.unidades[1].id

    * def emailA = 'resA.p833.' + uid + '@condominio.test'
    * def emailB = 'resB.p833.' + uid + '@condominio.test'

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s33-rega-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente A 33",
        "cedula": "#('V-833A' + uid.substring(0, 4))",
        "correo": "#(emailA)",
        "telefono": "+584145553301",
        "password": "fake-qa-a33-123456!",
        "unidad_solicitada_id": #(uA),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def idA = response.id

    Given path '/api/usuarios/' + idA + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s33-asga-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(uA), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s33-regb-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente B 33",
        "cedula": "#('V-833B' + uid.substring(0, 4))",
        "correo": "#(emailB)",
        "telefono": "+584145553302",
        "password": "fake-qa-b33-123456!",
        "unidad_solicitada_id": #(uB),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def idB = response.id

    Given path '/api/usuarios/' + idB + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s33-asgb-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(uB), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    * def fmtCookie = function(name, val){ return val.startsWith('"') ? (name + '=' + val) : (name + '="' + val + '"'); }

    Given path '/api/auth/login'
    And request { correo: "#(emailA)", password: 'fake-qa-a33-123456!' }
    When method post
    Then status 200
    * def wsCookieA = fmtCookie('access_token', responseCookies.access_token.value)

    Given path '/api/auth/login'
    And request { correo: "#(emailB)", password: 'fake-qa-b33-123456!' }
    When method post
    Then status 200
    * def wsCookieB = fmtCookie('access_token', responseCookies.access_token.value)

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf2 = response.csrf_token

    # Phase A: wsB open alone (recibe COMUNICADO del condominio, NO recibe PAQUETE de uA)
    * def wsB = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: { Cookie: wsCookieB, Origin: 'http://localhost:8080' } })

    Given path '/api/comunicados'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s33-comb-' + java.util.UUID.randomUUID()
    And request { titulo: "#('Fanout B ' + uid)", contenido: 'Comunicado global de prueba fan-out fase A.' }
    When method post
    Then status 201

    * listen 4000
    * assert listenResult != null
    * json comB = listenResult
    And match comB.tipo == 'COMUNICADO'

    Given path '/api/paqueteria/registrar'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s33-paqb-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(uA), empresa_envio: 'Zoom', descripcion: "#('Caja uA phaseA ' + uid)" }
    When method post
    Then status 201

    * listen 1200
    * eval wsB.close()
    * assert listenResult == null || JSON.parse(listenResult).unidad_id != uA

    # Phase B: wsA open alone (recibe COMUNICADO del condominio y PAQUETE de uA)
    * def wsA = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: { Cookie: wsCookieA, Origin: 'http://localhost:8080' } })

    Given path '/api/comunicados'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s33-coma-' + java.util.UUID.randomUUID()
    And request { titulo: "#('Fanout A ' + uid)", contenido: 'Comunicado global de prueba fan-out fase B.' }
    When method post
    Then status 201

    * listen 4000
    * assert listenResult != null
    * json comA = listenResult
    And match comA.tipo == 'COMUNICADO'

    Given path '/api/paqueteria/registrar'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s33-paqa-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(uA), empresa_envio: 'Zoom', descripcion: "#('Caja uA phaseB ' + uid)" }
    When method post
    Then status 201

    * listen 4000
    * eval wsA.close()
    * assert listenResult != null
    * json pkgA = listenResult
    And match pkgA.tipo == 'PAQUETE'
    And match pkgA.unidad_id == uA

  @tier1 @f11 @parallel=false
  Scenario: 34. Resiliencia de reconexión WS: cliente cierra conexión, reconecta con misma cookie y recibe evento
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token
    * def rawCookie = responseCookies.access_token.value
    * def wsCookie = rawCookie.startsWith('"') ? 'access_token=' + rawCookie : 'access_token="' + rawCookie + '"'
    * def wsHeaders = { Cookie: '#(wsCookie)', Origin: 'http://localhost:8080' }

    * def ws1 = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: wsHeaders })
    * eval ws1.send('ping')
    * listen 3000
    * eval ws1.close()
    * assert listenResult == 'pong'

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    * def ws2 = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: wsHeaders })
    * eval ws2.send('ping')
    * listen 3000
    * assert listenResult == 'pong'

    Given path '/api/comunicados'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s34-com-' + java.util.UUID.randomUUID()
    And request { titulo: "#('Reconexión WS ' + uid)", contenido: 'Evento tras reconexión limpia de cliente WS.' }
    When method post
    Then status 201

    * listen 4000
    * eval ws2.close()
    * assert listenResult != null
    * json evt = listenResult
    And match evt.tipo == 'COMUNICADO'

  # ==============================================================================
  # TIER 2: Validaciones Negativas, Fronteras, RBAC, IDOR y Seguridad (34: 35–68)
  # ==============================================================================

  # --- F1 Negativos (3 escenarios: 35–37) ---

  @tier2 @f1
  Scenario: 35. forgot-password rechaza con 422 correo malformado o campo faltante
    Given path '/api/auth/forgot-password'
    And request { correo: 'no-es-correo' }
    When method post
    Then status 422

    Given path '/api/auth/forgot-password'
    And request {}
    When method post
    Then status 422

  @tier2 @f1
  Scenario: 36. forgot-password rechaza asignación masiva extra=forbid con 422
    Given path '/api/auth/forgot-password'
    And request { correo: 'presidente.bootstrap@condominio.test', rol: 'PRESIDENTE', token: 'dummy-override-123456' }
    When method post
    Then status 422

  @tier2 @f1
  Scenario: 37. forgot-password rechaza método GET con 405 y rechaza correo con caracteres de control con 422
    Given path '/api/auth/forgot-password'
    When method get
    Then status 405
    And match header Allow contains 'POST'

    Given path '/api/auth/forgot-password'
    And request { correo: 'bad\nemail@condominio.test' }
    When method post
    Then status 422

  # --- F2 Negativos (3 escenarios: 38–40) ---

  @tier2 @f2
  Scenario: 38. reset-password rechaza con 422 campos faltantes o cadenas vacías
    Given path '/api/auth/reset-password'
    And request { nueva_password: 'SecurePassword123!' }
    When method post
    Then status 422

    Given path '/api/auth/reset-password'
    And request { token: 'mock-token-empty-123456' }
    When method post
    Then status 422

    Given path '/api/auth/reset-password'
    And request { token: '', nueva_password: '' }
    When method post
    Then status 422

  @tier2 @f2
  Scenario: 39. reset-password aplica fronteras estrictas de longitud: < 8 chars y > 128 chars devuelven 422
    Given path '/api/auth/reset-password'
    And request { token: 'mock-token-short-123456', nueva_password: 'fake7ch' }
    When method post
    Then status 422

    * def over128 = 'fake-qa-123456!' + 'x'.repeat(114)
    Given path '/api/auth/reset-password'
    And request { token: 'mock-token-long-123456', nueva_password: "#(over128)" }
    When method post
    Then status 422

  @tier2 @f2
  Scenario: 40. reset-password rechaza asignación masiva extra=forbid con 422
    Given path '/api/auth/reset-password'
    And request { token: 'mock-token-forbid-123456', nueva_password: 'SecurePassword123!', rol: 'PRESIDENTE', debe_cambiar_password: false }
    When method post
    Then status 422

  # --- F3 Negativos (3 escenarios: 41–43) ---

  @tier2 @f3
  Scenario: 41. reset-password-temporal rechaza sin auth (401), por PROPIETARIO (403) y por VICEPRESIDENTE sobre PRESIDENTE (403)
    Given path '/api/usuarios/1/reset-password-temporal'
    And header Idempotency-Key = 'p8-s41-unauth-' + java.util.UUID.randomUUID()
    And request { password_temporal: 'ClaveSegura123!' }
    When method post
    Then status 401

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    Given path '/api/auth/me'
    When method get
    Then status 200
    * def presId = response.id

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s41-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-41 ' + uid)", tipo: 'TORRE', identificadores: ["#('P841-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p841.' + uid + '@condominio.test'
    * def vpEmail = 'vp.p841.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s41-regp-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Prop 41",
        "cedula": "#('V-841A' + uid.substring(0, 4))",
        "correo": "#(propEmail)",
        "telefono": "+584145554101",
        "password": "fake-qa-p841-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s41-asgp-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s41-regv-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "VP 41",
        "cedula": "#('V-841B' + uid.substring(0, 4))",
        "correo": "#(vpEmail)",
        "telefono": "+584145554102",
        "password": "fake-qa-v841-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def vpId = response.id

    Given path '/api/usuarios/' + vpId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s41-asgv-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'VICEPRESIDENTE' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p841-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token

    Given path '/api/usuarios/' + vpId + '/reset-password-temporal'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s41-prop-' + java.util.UUID.randomUUID()
    And request { password_temporal: 'ClaveSegura123!' }
    When method post
    Then status 403

    Given path '/api/auth/login'
    And request { correo: "#(vpEmail)", password: 'fake-qa-v841-123456!' }
    When method post
    Then status 200
    * def vpCsrf = response.csrf_token

    Given path '/api/usuarios/' + presId + '/reset-password-temporal'
    And header X-CSRF-Token = vpCsrf
    And header Idempotency-Key = 'p8-s41-vpp-' + java.util.UUID.randomUUID()
    And request { password_temporal: 'ClaveSegura123!' }
    When method post
    Then status 403

  @tier2 @f3
  Scenario: 42. reset-password-temporal valida Idempotency-Key, Fetch Metadata cross-site (403), longitudes y extra=forbid
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    Given path '/api/usuarios/1/reset-password-temporal'
    And header Sec-Fetch-Site = 'cross-site'
    And header Sec-Fetch-Mode = 'cors'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s42-cs-' + java.util.UUID.randomUUID()
    And request { password_temporal: 'ClaveSegura123!' }
    When method post
    Then status 403

    Given path '/api/usuarios/1/reset-password-temporal'
    And header X-CSRF-Token = presCsrf
    And request { password_temporal: 'ClaveSegura123!' }
    When method post
    Then status 422

    Given path '/api/usuarios/1/reset-password-temporal'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'short'
    And request { password_temporal: 'ClaveSegura123!' }
    When method post
    Then status 422

    Given path '/api/usuarios/1/reset-password-temporal'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s42-len-' + java.util.UUID.randomUUID()
    And request { password_temporal: 'fake7ch' }
    When method post
    Then status 422

    Given path '/api/usuarios/1/reset-password-temporal'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s42-ext-' + java.util.UUID.randomUUID()
    And request { password_temporal: 'ClaveSegura123!', rol: 'PRESIDENTE' }
    When method post
    Then status 422

  @tier2 @f3
  Scenario: 43. reset-password-temporal devuelve 404 para usuario inexistente y libera Idempotency-Key en 4xx
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def sharedKey = 'p8-s43-rel-' + java.util.UUID.randomUUID()
    Given path '/api/usuarios/99999999/reset-password-temporal'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = sharedKey
    And request { password_temporal: 'ClaveSegura123!' }
    When method post
    Then status 404

    Given path '/api/usuarios/99999999/reset-password-temporal'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = sharedKey
    And request { password_temporal: 'ClaveSegura456!' }
    When method post
    Then status 404

  # --- F4 Negativos (3 escenarios: 44–46) ---

  @tier2 @f4
  Scenario: 44. change-password rechaza sin autenticación (401), clave actual errónea (400) y cross-site Fetch Metadata (403)
    Given path '/api/auth/change-password'
    And header Idempotency-Key = 'p8-s44-unauth-' + java.util.UUID.randomUUID()
    And request { password_actual: 'PasswordErroneo123!', nueva_password: 'SecurePassword123!' }
    When method post
    Then status 401

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    Given path '/api/auth/change-password'
    And header Sec-Fetch-Site = 'cross-site'
    And header Sec-Fetch-Mode = 'cors'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s44-cs-' + java.util.UUID.randomUUID()
    And request { password_actual: 'PasswordErroneo123!', nueva_password: 'SecurePassword123!' }
    When method post
    Then status 403

    Given path '/api/auth/change-password'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s44-bad-' + java.util.UUID.randomUUID()
    And request { password_actual: 'PasswordErroneo123!', nueva_password: 'SecurePassword123!' }
    When method post
    Then status 400

  @tier2 @f4
  Scenario: 45. change-password valida límites de longitud (< 8, > 128), Idempotency-Key ausente y extra=forbid
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    Given path '/api/auth/change-password'
    And header X-CSRF-Token = presCsrf
    And request { password_actual: 'fake-qa-bootstrap-123456!', nueva_password: 'SecurePassword123!' }
    When method post
    Then status 422

    Given path '/api/auth/change-password'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s45-min-' + java.util.UUID.randomUUID()
    And request { password_actual: 'fake-qa-bootstrap-123456!', nueva_password: 'fake7ch' }
    When method post
    Then status 422

    * def over128 = 'fake-qa-123456!' + 'z'.repeat(114)
    Given path '/api/auth/change-password'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s45-max-' + java.util.UUID.randomUUID()
    And request { password_actual: 'fake-qa-bootstrap-123456!', nueva_password: "#(over128)" }
    When method post
    Then status 422

    Given path '/api/auth/change-password'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s45-ext-' + java.util.UUID.randomUUID()
    And request { password_actual: 'fake-qa-bootstrap-123456!', nueva_password: 'SecurePassword123!', debe_cambiar_password: false }
    When method post
    Then status 422

  @tier2 @f4
  Scenario: 46. Cookies access_token y refresh_token capturadas antes de change-password quedan revocadas (401)
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s46-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-46 ' + uid)", tipo: 'TORRE', identificadores: ["#('P846-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p846.' + uid + '@condominio.test'
    * def oldPass = 'fake-qa-p846-' + uid + '-123456!'
    * def newPass = 'fake-qa-r846-' + uid + '-123456!'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s46-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente F4 46",
        "cedula": "#('V-846' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145554601",
        "password": "#(oldPass)",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s46-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(oldPass)" }
    When method post
    Then status 200
    * def fmtCookie = function(name, val){ return val.startsWith('"') ? (name + '=' + val) : (name + '="' + val + '"'); }
    * def staleAccess = fmtCookie('access_token', responseCookies.access_token.value)
    * def staleRefresh = fmtCookie('refresh_token', responseCookies.refresh_token.value)
    * def propCsrf = response.csrf_token

    Given path '/api/auth/change-password'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s46-chg-' + java.util.UUID.randomUUID()
    And request { password_actual: "#(oldPass)", nueva_password: "#(newPass)" }
    When method post
    Then status 200
    * def rotCsrf = (karate.response ? karate.response.header('X-CSRF-Token') : null) || (responseCookies && responseCookies.csrf_token ? responseCookies.csrf_token.value : propCsrf)

    Given path '/api/auth/logout'
    And header X-CSRF-Token = rotCsrf
    When method post
    Then status 200

    Given path '/api/auth/me'
    And header Cookie = staleAccess
    When method get
    Then status 401

    Given path '/api/auth/refresh'
    And header Cookie = staleRefresh
    And header X-CSRF-Token = propCsrf
    When method post
    Then status 401

  # --- F5 Negativos (3 escenarios: 47–49) ---

  @tier2 @f5
  Scenario: 47. Anti-IDOR en PUT /api/auth/unidad-activa: sin auth (401), FANTASMA (403) y unidad sin contrato (403)
    Given path '/api/auth/unidad-activa'
    And header Idempotency-Key = 'p8-s47-unauth-' + java.util.UUID.randomUUID()
    And request { unidad_id: 1 }
    When method put
    Then status 401

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s47-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-47 ' + uid)", tipo: 'TORRE', identificadores: ["#('P847A-' + uid)", "#('P847B-' + uid)"] }
    When method post
    Then status 201
    * def uA = response.unidades[0].id
    * def uB = response.unidades[1].id

    * def emailA = 'propA.p847.' + uid + '@condominio.test'
    * def emailG = 'ghost.p847.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s47-rega-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente A 47",
        "cedula": "#('V-847A' + uid.substring(0, 4))",
        "correo": "#(emailA)",
        "telefono": "+584145554701",
        "password": "fake-qa-a47-123456!",
        "unidad_solicitada_id": #(uA),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def idA = response.id

    Given path '/api/usuarios/' + idA + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s47-asga-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(uA), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s47-regg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Fantasma 47",
        "cedula": "#('V-847B' + uid.substring(0, 4))",
        "correo": "#(emailG)",
        "telefono": "+584145554702",
        "password": "fake-qa-g47-123456!",
        "unidad_solicitada_id": #(uB),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201

    Given path '/api/auth/login'
    And request { correo: "#(emailG)", password: 'fake-qa-g47-123456!' }
    When method post
    Then status 200
    * def ghostCsrf = response.csrf_token

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = ghostCsrf
    And header Idempotency-Key = 'p8-s47-gho-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(uB) }
    When method put
    Then status 403

    Given path '/api/auth/login'
    And request { correo: "#(emailA)", password: 'fake-qa-a47-123456!' }
    When method post
    Then status 200
    * def csrfA = response.csrf_token

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = csrfA
    And header Idempotency-Key = 'p8-s47-idor-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(uB) }
    When method put
    Then status 403

  @tier2 @f5
  Scenario: 48. PUT /api/auth/unidad-activa valida Fetch Metadata, Idempotency-Key, unidad inexistente y extra=forbid
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    Given path '/api/auth/unidad-activa'
    And header Sec-Fetch-Site = 'cross-site'
    And header Sec-Fetch-Mode = 'cors'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s48-cs-' + java.util.UUID.randomUUID()
    And request { unidad_id: 1 }
    When method put
    Then status 403

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = presCsrf
    And request { unidad_id: 1 }
    When method put
    Then status 422

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s48-ext-' + java.util.UUID.randomUUID()
    And request { unidad_id: 1, rol: 'PRESIDENTE' }
    When method put
    Then status 422

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s48-typ-' + java.util.UUID.randomUUID()
    And request { unidad_id: 'no-entero' }
    When method put
    Then status 422

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s48-404-' + java.util.UUID.randomUUID()
    And request { unidad_id: 99999999 }
    When method put
    * assert [403, 404].indexOf(responseStatus) >= 0

  @tier2 @f5
  Scenario: 49. PUT /api/auth/unidad-activa devuelve 409 ante conflicto de Idempotency-Key con payload distinto
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s49-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-49 ' + uid)", tipo: 'TORRE', identificadores: ["#('P849-' + uid)"] }
    When method post
    Then status 201
    * def uOther = response.unidades[0].id

    * def conflictKey = 'p8-s49-conf-' + java.util.UUID.randomUUID()
    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = conflictKey
    And request { unidad_id: 1 }
    When method put
    Then status 200

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = conflictKey
    And request { unidad_id: #(uOther) }
    When method put
    Then status 409

  # --- F6 Negativos (4 escenarios: 50–53) ---

  @tier2 @f6
  Scenario: 50. RBAC estricto en estacionamientos y maleteros: sin auth (401) y PROPIETARIO/CONSERJE/FANTASMA (403)
    Given path '/api/estructura/estacionamientos'
    And header Idempotency-Key = 'p8-s50-unauth-' + java.util.UUID.randomUUID()
    And request { codigo: 'E-UNAUTH', ubicacion: 'Sótano', tipo: 'SIMPLE', unidad_id: 1, alicuota_adicional: '0.0000', tarifa_fija_usd: '10.00', activo: true }
    When method post
    Then status 401

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s50-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-50 ' + uid)", tipo: 'TORRE', identificadores: ["#('P850-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p850.' + uid + '@condominio.test'
    * def consEmail = 'cons.p850.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s50-regp-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Prop 50",
        "cedula": "#('V-850A' + uid.substring(0, 4))",
        "correo": "#(propEmail)",
        "telefono": "+584145555001",
        "password": "fake-qa-p850-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s50-asgp-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s50-regc-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Conserje 50",
        "cedula": "#('V-850B' + uid.substring(0, 4))",
        "correo": "#(consEmail)",
        "telefono": "+584145555002",
        "password": "fake-qa-c850-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "INQUILINO"
      }
      """
    When method post
    Then status 201
    * def consId = response.id

    Given path '/api/usuarios/' + consId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s50-asgc-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'INQUILINO', rol: 'CONSERJE' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p850-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token

    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s50-ppk-' + java.util.UUID.randomUUID()
    And request { codigo: "#('E50-' + uid)", ubicacion: 'Sótano', tipo: 'SIMPLE', unidad_id: #(u1), alicuota_adicional: '0.0000', tarifa_fija_usd: '10.00', activo: true }
    When method post
    Then status 403

    Given path '/api/auth/login'
    And request { correo: "#(consEmail)", password: 'fake-qa-c850-123456!' }
    When method post
    Then status 200
    * def consCsrf = response.csrf_token

    Given path '/api/estructura/maleteros'
    And header X-CSRF-Token = consCsrf
    And header Idempotency-Key = 'p8-s50-cml-' + java.util.UUID.randomUUID()
    And request { codigo: "#('M50-' + uid)", ubicacion: 'PB', unidad_id: #(u1), alicuota_adicional: '0.0000', tarifa_fija_usd: '5.00', activo: true }
    When method post
    Then status 403

  @tier2 @f6
  Scenario: 51. Validación de límites en estacionamientos y maleteros: negativos, alícuota > 100, código vacío y extra=forbid
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s51-neg-' + java.util.UUID.randomUUID()
    And request { codigo: 'E51-NEG', ubicacion: 'Sótano', tipo: 'SIMPLE', unidad_id: 1, alicuota_adicional: '0.0000', tarifa_fija_usd: '-1.00', activo: true }
    When method post
    Then status 422

    Given path '/api/estructura/maleteros'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s51-ali-' + java.util.UUID.randomUUID()
    And request { codigo: 'M51-ALI', ubicacion: 'PB', unidad_id: 1, alicuota_adicional: '101.0000', tarifa_fija_usd: '5.00', activo: true }
    When method post
    Then status 422

    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s51-emp-' + java.util.UUID.randomUUID()
    And request { codigo: '', ubicacion: 'Sótano', tipo: 'SIMPLE', unidad_id: 1, alicuota_adicional: '0.0000', tarifa_fija_usd: '5.00', activo: true }
    When method post
    Then status 422

    Given path '/api/estructura/maleteros'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s51-ext-' + java.util.UUID.randomUUID()
    And request { codigo: 'M51-EXT', ubicacion: 'PB', unidad_id: 1, alicuota_adicional: '0.0000', tarifa_fija_usd: '5.00', activo: true, condominio_id: 2 }
    When method post
    Then status 422

    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = presCsrf
    And request { codigo: 'E51-NOID', ubicacion: 'Sótano', tipo: 'SIMPLE', unidad_id: 1, alicuota_adicional: '0.0000', tarifa_fija_usd: '5.00', activo: true }
    When method post
    Then status 422

  @tier2 @f6
  Scenario: 52. Conflictos 409 por código duplicado y 404 por unidad o complemento inexistente
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    * def dupCode = 'E52-' + uid
    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s52-pk1-' + java.util.UUID.randomUUID()
    And request { codigo: "#(dupCode)", ubicacion: 'Sótano', tipo: 'SIMPLE', unidad_id: 1, alicuota_adicional: '0.0000', tarifa_fija_usd: '10.00', activo: true }
    When method post
    Then status 201

    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s52-pk2-' + java.util.UUID.randomUUID()
    And request { codigo: "#(dupCode)", ubicacion: 'Sótano', tipo: 'SIMPLE', unidad_id: 1, alicuota_adicional: '0.0000', tarifa_fija_usd: '10.00', activo: true }
    When method post
    Then status 409

    Given path '/api/estructura/maleteros'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s52-u404-' + java.util.UUID.randomUUID()
    And request { codigo: "#('M52-' + uid)", ubicacion: 'PB', unidad_id: 99999999, alicuota_adicional: '0.0000', tarifa_fija_usd: '5.00', activo: true }
    When method post
    Then status 404

    Given path '/api/estructura/estacionamientos/99999999'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s52-up404-' + java.util.UUID.randomUUID()
    And request { codigo: 'E52-MISS', ubicacion: 'Sótano', tipo: 'SIMPLE', unidad_id: 1, alicuota_adicional: '0.0000', tarifa_fija_usd: '10.00', activo: true }
    When method put
    Then status 404

    Given path '/api/estructura/maleteros/99999999'
    And header X-CSRF-Token = presCsrf
    When method delete
    Then status 404

  @tier2 @f6
  Scenario: 53. Protección Fetch Metadata cross-site (403) y bloqueo a FANTASMA (403) en /complementos
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    Given path '/api/estructura/estacionamientos'
    And header Sec-Fetch-Site = 'cross-site'
    And header Sec-Fetch-Mode = 'cors'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s53-cs-' + java.util.UUID.randomUUID()
    And request { codigo: 'E53-CS', ubicacion: 'Sótano', tipo: 'SIMPLE', unidad_id: 1, alicuota_adicional: '0.0000', tarifa_fija_usd: '10.00', activo: true }
    When method post
    Then status 403

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    * def ghostEmail = 'ghost.p853.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s53-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Fantasma 53",
        "cedula": "#('V-853' + uid.substring(0, 5))",
        "correo": "#(ghostEmail)",
        "telefono": "+584145555301",
        "password": "fake-qa-g53-123456!",
        "unidad_solicitada_id": 1,
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201

    Given path '/api/auth/login'
    And request { correo: "#(ghostEmail)", password: 'fake-qa-g53-123456!' }
    When method post
    Then status 200

    Given path '/api/estructura/complementos'
    When method get
    Then status 403

  # --- F7 Negativos (4 escenarios: 54–57) ---

  @tier2 @f7 @parallel=false
  Scenario: 54. Anti-IDOR en descargas PDF: residente B no puede descargar PDF de recibo ni solvencia de unidad A (403)
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s54-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-54 ' + uid)", tipo: 'TORRE', identificadores: ["#('P854A-' + uid)", "#('P854B-' + uid)"] }
    When method post
    Then status 201
    * def uA = response.unidades[0].id
    * def uB = response.unidades[1].id

    * def emailB = 'propB.p854.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s54-regb-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario B 54",
        "cedula": "#('V-854B' + uid.substring(0, 4))",
        "correo": "#(emailB)",
        "telefono": "+584145555402",
        "password": "fake-qa-b54-123456!",
        "unidad_solicitada_id": #(uB),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def idB = response.id

    Given path '/api/usuarios/' + idB + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s54-asgb-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(uB), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/finanzas/solvencia/' + uA
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s54-solv-' + java.util.UUID.randomUUID()
    When method post
    Then status 201
    * def certA = response.id

    Given path '/api/finanzas/tasa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s54-tasa-' + java.util.UUID.randomUUID()
    And request { tasa_usd_ves: '45.0000' }
    When method post
    Then status 201

    Given path '/api/finanzas/egresos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s54-egr-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-07', categoria: 'MANTENIMIENTO', descripcion: "#('IDOR PDF ' + uid)", monto: '20.00', moneda: 'USD', es_gasto_comun: true }
    When method post
    Then status 201

    Given path '/api/finanzas/facturar-periodo'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s54-fact-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-07', modalidad: 'PARTES_IGUALES', incluir_fondo_reserva: false, cuota_extraordinaria_total_usd: '0.00' }
    When method post
    Then status 201

    Given path '/api/finanzas/resumen'
    And param periodo = '2092-07'
    When method get
    Then status 200
    * def recsA = karate.filter(response.estado_cobranza, function(x){ return x.unidad_id == uA })
    * def reciboA = recsA[0].recibo_id

    Given path '/api/auth/login'
    And request { correo: "#(emailB)", password: 'fake-qa-b54-123456!' }
    When method post
    Then status 200

    Given path '/api/finanzas/recibos/' + reciboA + '/pdf'
    When method get
    Then status 403

    Given path '/api/finanzas/solvencia/' + certA + '/pdf'
    When method get
    Then status 403

  @tier2 @f7
  Scenario: 55. Descarga de PDF sin autenticación devuelve 401 y usuario FANTASMA recibe 403
    Given path '/api/finanzas/recibos/1/pdf'
    When method get
    Then status 401

    Given path '/api/finanzas/solvencia/1/pdf'
    When method get
    Then status 401

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    * def ghostEmail = 'ghost.p855.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s55-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Fantasma 55",
        "cedula": "#('V-855' + uid.substring(0, 5))",
        "correo": "#(ghostEmail)",
        "telefono": "+584145555501",
        "password": "fake-qa-g55-123456!",
        "unidad_solicitada_id": 1,
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201

    Given path '/api/auth/login'
    And request { correo: "#(ghostEmail)", password: 'fake-qa-g55-123456!' }
    When method post
    Then status 200

    Given path '/api/finanzas/recibos/1/pdf'
    When method get
    Then status 403

    Given path '/api/finanzas/solvencia/1/pdf'
    When method get
    Then status 403

  @tier2 @f7
  Scenario: 56. Descarga de PDF con ID inexistente devuelve 404 y parámetro no entero devuelve 422
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200

    Given path '/api/finanzas/recibos/99999999/pdf'
    When method get
    Then status 404

    Given path '/api/finanzas/solvencia/99999999/pdf'
    When method get
    Then status 404

    Given path '/api/finanzas/recibos/abc/pdf'
    When method get
    Then status 422

  @tier2 @f7
  Scenario: 57. Endpoints PDF rechazan método POST con 405 y conservan cabeceras OSHP en errores
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    Given path '/api/finanzas/recibos/1/pdf'
    And header X-CSRF-Token = presCsrf
    When method post
    Then status 405

    Given path '/api/finanzas/recibos/99999999/pdf'
    When method get
    Then status 404
    And match header Cache-Control == 'no-store'
    And match header X-Content-Type-Options == 'nosniff'

  # --- F8 Negativos (3 escenarios: 58–60) ---

  @tier2 @f8 @parallel=false
  Scenario: 58. Anti-IDOR y RBAC en reenvío SMTP: sin auth (401), residente B sobre unidad A (403) y FANTASMA (403)
    Given path '/api/finanzas/recibos/1/reenviar-pdf'
    And header Idempotency-Key = 'p8-s58-unauth-' + java.util.UUID.randomUUID()
    When method post
    Then status 401

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s58-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-58 ' + uid)", tipo: 'TORRE', identificadores: ["#('P858A-' + uid)", "#('P858B-' + uid)"] }
    When method post
    Then status 201
    * def uA = response.unidades[0].id
    * def uB = response.unidades[1].id

    * def emailB = 'propB.p858.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s58-regb-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Prop B 58",
        "cedula": "#('V-858B' + uid.substring(0, 4))",
        "correo": "#(emailB)",
        "telefono": "+584145555802",
        "password": "fake-qa-b58-123456!",
        "unidad_solicitada_id": #(uB),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def idB = response.id

    Given path '/api/usuarios/' + idB + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s58-asgb-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(uB), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/finanzas/solvencia/' + uA
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s58-solv-' + java.util.UUID.randomUUID()
    When method post
    Then status 201
    * def certA = response.id

    Given path '/api/finanzas/tasa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s58-tasa-' + java.util.UUID.randomUUID()
    And request { tasa_usd_ves: '45.0000' }
    When method post
    Then status 201

    Given path '/api/finanzas/egresos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s58-egr-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-08', categoria: 'MANTENIMIENTO', descripcion: "#('IDOR SMTP ' + uid)", monto: '20.00', moneda: 'USD', es_gasto_comun: true }
    When method post
    Then status 201

    Given path '/api/finanzas/facturar-periodo'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s58-fact-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-08', modalidad: 'PARTES_IGUALES', incluir_fondo_reserva: false, cuota_extraordinaria_total_usd: '0.00' }
    When method post
    Then status 201

    Given path '/api/finanzas/resumen'
    And param periodo = '2092-08'
    When method get
    Then status 200
    * def recsA = karate.filter(response.estado_cobranza, function(x){ return x.unidad_id == uA })
    * def reciboA = recsA[0].recibo_id

    Given path '/api/auth/login'
    And request { correo: "#(emailB)", password: 'fake-qa-b58-123456!' }
    When method post
    Then status 200
    * def csrfB = response.csrf_token

    Given path '/api/finanzas/recibos/' + reciboA + '/reenviar-pdf'
    And header X-CSRF-Token = csrfB
    And header Idempotency-Key = 'p8-s58-idorr-' + java.util.UUID.randomUUID()
    When method post
    Then status 403

    Given path '/api/finanzas/solvencia/' + certA + '/reenviar-pdf'
    And header X-CSRF-Token = csrfB
    And header Idempotency-Key = 'p8-s58-idors-' + java.util.UUID.randomUUID()
    When method post
    Then status 403

    * def emailG = 'ghost.p858.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s58-regg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Fantasma 58",
        "cedula": "#('V-858G' + uid.substring(0, 4))",
        "correo": "#(emailG)",
        "telefono": "+584145555803",
        "password": "fake-qa-g58-123456!",
        "unidad_solicitada_id": #(uA),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201

    Given path '/api/auth/login'
    And request { correo: "#(emailG)", password: 'fake-qa-g58-123456!' }
    When method post
    Then status 200
    * def ghostCsrf = response.csrf_token

    Given path '/api/finanzas/recibos/' + reciboA + '/reenviar-pdf'
    And header X-CSRF-Token = ghostCsrf
    And header Idempotency-Key = 'p8-s58-ghor-' + java.util.UUID.randomUUID()
    When method post
    Then status 403

    Given path '/api/finanzas/solvencia/' + certA + '/reenviar-pdf'
    And header X-CSRF-Token = ghostCsrf
    And header Idempotency-Key = 'p8-s58-ghos-' + java.util.UUID.randomUUID()
    When method post
    Then status 403

  @tier2 @f8
  Scenario: 59. Reenvío SMTP exige Idempotency-Key >= 8 chars (422) y bloquea Fetch Metadata cross-site (403)
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    Given path '/api/finanzas/recibos/1/reenviar-pdf'
    And header Sec-Fetch-Site = 'cross-site'
    And header Sec-Fetch-Mode = 'cors'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s59-cs-' + java.util.UUID.randomUUID()
    When method post
    Then status 403

    Given path '/api/finanzas/recibos/1/reenviar-pdf'
    And header X-CSRF-Token = presCsrf
    When method post
    Then status 422

    Given path '/api/finanzas/solvencia/1/reenviar-pdf'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'short'
    When method post
    Then status 422

  @tier2 @f8
  Scenario: 60. Reenvío SMTP con ID inexistente devuelve 404 y libera Idempotency-Key tras 4xx
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def keyRec = 'p8-s60-rec-' + java.util.UUID.randomUUID()
    Given path '/api/finanzas/recibos/99999999/reenviar-pdf'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = keyRec
    When method post
    Then status 404

    Given path '/api/finanzas/solvencia/99999999/reenviar-pdf'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = keyRec
    When method post
    Then status 404

  # --- F9 Negativos (2 escenarios: 61–62) ---

  @tier2 @f9
  Scenario: 61. Seguridad QR: token falsificado (400), rol PROPIETARIO en garita (403) y replay UNICO_USO (409)
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s61-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-61 ' + uid)", tipo: 'TORRE', identificadores: ["#('P861-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p861.' + uid + '@condominio.test'
    * def consEmail = 'cons.p861.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s61-regp-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Prop 61",
        "cedula": "#('V-861A' + uid.substring(0, 4))",
        "correo": "#(propEmail)",
        "telefono": "+584145556101",
        "password": "fake-qa-p861-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s61-asgp-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s61-regc-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Conserje 61",
        "cedula": "#('V-861B' + uid.substring(0, 4))",
        "correo": "#(consEmail)",
        "telefono": "+584145556102",
        "password": "fake-qa-c861-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "INQUILINO"
      }
      """
    When method post
    Then status 201
    * def consId = response.id

    Given path '/api/usuarios/' + consId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s61-asgc-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'INQUILINO', rol: 'CONSERJE' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p861-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token

    Given path '/api/accesos/pases'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s61-pase-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), nombre_visitante: 'Visitante Replay', cedula_visitante: 'V-33610011', modalidad: 'UNICO_USO' }
    When method post
    Then status 201
    * def qrToken = response.qr_token

    Given path '/api/accesos/verificar-qr'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s61-prb-' + java.util.UUID.randomUUID()
    And request { qr_token: "#(qrToken)" }
    When method post
    Then status 403

    Given path '/api/auth/login'
    And request { correo: "#(consEmail)", password: 'fake-qa-c861-123456!' }
    When method post
    Then status 200
    * def consCsrf = response.csrf_token

    Given path '/api/accesos/verificar-qr'
    And header X-CSRF-Token = consCsrf
    And header Idempotency-Key = 'p8-s61-fqr-' + java.util.UUID.randomUUID()
    And request { qr_token: 'dummy-forged-qr-token-123456' }
    When method post
    Then status 400

    Given path '/api/accesos/verificar-qr'
    And header X-CSRF-Token = consCsrf
    And header Idempotency-Key = 'p8-s61-ok-' + java.util.UUID.randomUUID()
    And request { qr_token: "#(qrToken)" }
    When method post
    Then status 200

    Given path '/api/accesos/verificar-qr'
    And header X-CSRF-Token = consCsrf
    And header Idempotency-Key = 'p8-s61-rep-' + java.util.UUID.randomUUID()
    And request { qr_token: "#(qrToken)" }
    When method post
    Then status 409

  @tier2 @f9 @parallel=false
  Scenario: 62. Firma HMAC adulterada en verificación de solvencia (400), folio inexistente (404) y Permissions-Policy intacto
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s62-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-62 ' + uid)", tipo: 'TORRE', identificadores: ["#('P862-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    Given path '/api/finanzas/solvencia/' + u1
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s62-solv-' + java.util.UUID.randomUUID()
    When method post
    Then status 201
    * def folio = response.folio

    Given path '/api/finanzas/solvencia/verificar/' + folio
    And param sig = 'tampered-hmac-signature-123456'
    When method get
    Then status 400

    Given path '/api/finanzas/solvencia/verificar/SOLV-INEXISTENTE-' + uid
    And param sig = 'tampered-hmac-signature-123456'
    When method get
    Then status 404

    Given path '/health'
    When method get
    Then status 200
    And match header Permissions-Policy contains 'camera=()'

  # --- F10 Negativos (4 escenarios: 63–66) ---

  @tier2 @f10
  Scenario: 63. Anti-CSWSH en WS /ws/notificaciones: Origin malicioso rechazado incluso con cookie válida
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def rawCookie = responseCookies.access_token.value
    * def wsCookie = rawCookie.startsWith('"') ? 'access_token=' + rawCookie : 'access_token="' + rawCookie + '"'
    * def badWsHeaders = { Cookie: '#(wsCookie)', Origin: 'https://evil.example.com' }

    * def wsRejected = false
    * eval
      """
      try {
        var wsBad = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: badWsHeaders });
        wsBad.send('ping');
      } catch (e) {
        wsRejected = true;
        karate.signal('WS_REJECTED');
      }
      """
    * listen 1000
    * assert wsRejected == true || listenResult == null

  @tier2 @f10
  Scenario: 64. WS /ws/notificaciones rechaza conexión sin cookie de sesión y con JWT sintético inválido
    * def wsNoAuthHeaders = { Origin: 'http://localhost:8080' }
    * def wsRejected1 = false
    * eval
      """
      try {
        var ws1 = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: wsNoAuthHeaders });
        ws1.send('ping');
      } catch (e) {
        wsRejected1 = true;
        karate.signal('WS_REJECTED_1');
      }
      """
    * listen 1000
    * assert wsRejected1 == true || listenResult == null

    * def wsBadJwtHeaders = { Cookie: 'access_token="Bearer mock-invalid-jwt-123456"', Origin: 'http://localhost:8080' }
    * def wsRejected2 = false
    * eval
      """
      try {
        var ws2 = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: wsBadJwtHeaders });
        ws2.send('ping');
      } catch (e) {
        wsRejected2 = true;
        karate.signal('WS_REJECTED_2');
      }
      """
    * listen 1000
    * assert wsRejected2 == true || listenResult == null

  @tier2 @f10
  Scenario: 65. WS /ws/notificaciones rechaza cookie de sesión revocada tras /api/auth/logout
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s65-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-65 ' + uid)", tipo: 'TORRE', identificadores: ["#('P865-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p865.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s65-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente WS 65",
        "cedula": "#('V-865' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145556501",
        "password": "fake-qa-p865-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s65-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p865-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token
    * def rawCookie = responseCookies.access_token.value
    * def wsCookie = rawCookie.startsWith('"') ? 'access_token=' + rawCookie : 'access_token="' + rawCookie + '"'

    Given path '/api/auth/logout'
    And header X-CSRF-Token = propCsrf
    When method post
    Then status 200

    * def badWsHeaders = { Cookie: '#(wsCookie)', Origin: 'http://localhost:8080' }
    * def wsRejected = false
    * eval
      """
      try {
        var wsBad = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: badWsHeaders });
        wsBad.send('ping');
      } catch (e) {
        wsRejected = true;
        karate.signal('WS_REJECTED');
      }
      """
    * listen 1000
    * assert wsRejected == true || listenResult == null

  @tier2 @f10
  Scenario: 66. WS /ws/notificaciones rechaza cookie previa cuando Junta ejecuta reset-password-temporal
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s66-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-66 ' + uid)", tipo: 'TORRE', identificadores: ["#('P866-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p866.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s66-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente WS 66",
        "cedula": "#('V-866' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145556601",
        "password": "fake-qa-p866-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s66-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p866-123456!' }
    When method post
    Then status 200
    * def rawCookie = responseCookies.access_token.value
    * def wsCookie = rawCookie.startsWith('"') ? 'access_token=' + rawCookie : 'access_token="' + rawCookie + '"'

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf2 = response.csrf_token

    Given path '/api/usuarios/' + propId + '/reset-password-temporal'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s66-rst-' + java.util.UUID.randomUUID()
    And request { password_temporal: 'ClaveSegura123!' }
    When method post
    Then status 200

    * def badWsHeaders = { Cookie: '#(wsCookie)', Origin: 'http://localhost:8080' }
    * def wsRejected = false
    * eval
      """
      try {
        var wsBad = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: badWsHeaders });
        wsBad.send('ping');
      } catch (e) {
        wsRejected = true;
        karate.signal('WS_REJECTED');
      }
      """
    * listen 1000
    * assert wsRejected == true || listenResult == null

  # --- F11 Negativos (2 escenarios: 67–68) ---

  @tier2 @f11 @parallel=false
  Scenario: 67. Usuario FANTASMA rechazado en WS y eventos de paquete de unidad A no filtran a residente de unidad B
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s67-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-67 ' + uid)", tipo: 'TORRE', identificadores: ["#('P867A-' + uid)", "#('P867B-' + uid)"] }
    When method post
    Then status 201
    * def uA = response.unidades[0].id
    * def uB = response.unidades[1].id

    * def ghostEmail = 'ghost.p867.' + uid + '@condominio.test'
    * def emailB = 'propB.p867.' + uid + '@condominio.test'

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s67-regg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Fantasma 67",
        "cedula": "#('V-867G' + uid.substring(0, 4))",
        "correo": "#(ghostEmail)",
        "telefono": "+584145556701",
        "password": "fake-qa-g67-123456!",
        "unidad_solicitada_id": #(uA),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s67-regb-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Prop B 67",
        "cedula": "#('V-867B' + uid.substring(0, 4))",
        "correo": "#(emailB)",
        "telefono": "+584145556702",
        "password": "fake-qa-b67-123456!",
        "unidad_solicitada_id": #(uB),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def idB = response.id

    Given path '/api/usuarios/' + idB + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s67-asgb-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(uB), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    * def fmtCookie = function(name, val){ return val.startsWith('"') ? (name + '=' + val) : (name + '="' + val + '"'); }

    Given path '/api/auth/login'
    And request { correo: "#(ghostEmail)", password: 'fake-qa-g67-123456!' }
    When method post
    Then status 200
    * def ghostWsCookie = fmtCookie('access_token', responseCookies.access_token.value)

    * def ghostHeaders = { Cookie: '#(ghostWsCookie)', Origin: 'http://localhost:8080' }
    * def wsRejected = false
    * eval
      """
      try {
        var wsGhost = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: ghostHeaders });
        wsGhost.send('ping');
      } catch (e) {
        wsRejected = true;
        karate.signal('WS_GHOST_REJECTED');
      }
      """
    * listen 1000
    * assert wsRejected == true || listenResult == null

    Given path '/api/auth/login'
    And request { correo: "#(emailB)", password: 'fake-qa-b67-123456!' }
    When method post
    Then status 200
    * def wsCookieB = fmtCookie('access_token', responseCookies.access_token.value)

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf2 = response.csrf_token

    * def wsB = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: { Cookie: wsCookieB, Origin: 'http://localhost:8080' } })

    Given path '/api/paqueteria/registrar'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s67-paq-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(uA), empresa_envio: 'DHL', descripcion: "#('Paquete privado uA ' + uid)" }
    When method post
    Then status 201

    * listen 1200
    * eval wsB.close()
    * assert listenResult == null || JSON.parse(listenResult).unidad_id != uA

  @tier2 @f11 @parallel=false
  Scenario: 68. Payload WS malformado no tumba socket (ping sigue respondiendo pong) y reconexión post-logout es denegada
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s68-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-68 ' + uid)", tipo: 'TORRE', identificadores: ["#('P868-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p868.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s68-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente WS 68",
        "cedula": "#('V-868' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145556801",
        "password": "fake-qa-p868-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s68-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p868-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token
    * def rawCookie = responseCookies.access_token.value
    * def wsCookie = rawCookie.startsWith('"') ? 'access_token=' + rawCookie : 'access_token="' + rawCookie + '"'
    * def wsHeaders = { Cookie: '#(wsCookie)', Origin: 'http://localhost:8080' }

    * def ws = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: wsHeaders })
    * eval ws.send('not-json-garbage-payload')
    * eval ws.send('ping')
    * listen 3000
    * eval ws.close()
    * assert listenResult == 'pong'

    Given path '/api/auth/logout'
    And header X-CSRF-Token = propCsrf
    When method post
    Then status 200

    * def wsRejected = false
    * eval
      """
      try {
        var ws2 = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: wsHeaders });
        ws2.send('ping');
      } catch (e) {
        wsRejected = true;
        karate.signal('WS_RECONN_DENIED');
      }
      """
    * listen 1000
    * assert wsRejected == true || listenResult == null

  # ==============================================================================
  # TIER 3: Pruebas Combinatorias Pairwise Multi-Feature (6 Escenarios: 69–74)
  # ==============================================================================

  @tier3 @f3 @f4 @f10 @parallel=false
  Scenario: 69. Pairwise F3+F4+F10: reset temporal revoca WS previo, rotación con change-password habilita nuevo WS en vivo
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s69-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-69 ' + uid)", tipo: 'TORRE', identificadores: ["#('P869-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p869.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s69-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente Pairwise 69",
        "cedula": "#('V-869' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145556901",
        "password": "fake-qa-p869-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s69-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    * def fmtCookie = function(name, val){ return val.startsWith('"') ? (name + '=' + val) : (name + '="' + val + '"'); }

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p869-123456!' }
    When method post
    Then status 200
    * def oldWsCookie = fmtCookie('access_token', responseCookies.access_token.value)

    * def oldWsHeaders = { Cookie: '#(oldWsCookie)', Origin: 'http://localhost:8080' }
    * def wsOld = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: oldWsHeaders })
    * eval wsOld.send('ping')
    * listen 3000
    * eval wsOld.close()
    * assert listenResult == 'pong'

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf2 = response.csrf_token

    * def tempPass = 'fake-qa-tmp69-' + uid + '-123456!'
    Given path '/api/usuarios/' + propId + '/reset-password-temporal'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s69-rst-' + java.util.UUID.randomUUID()
    And request { password_temporal: "#(tempPass)" }
    When method post
    Then status 200

    * def wsRejected = false
    * eval
      """
      try {
        var wsRev = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: oldWsHeaders });
        wsRev.send('ping');
      } catch (e) {
        wsRejected = true;
        karate.signal('WS_REVOKED');
      }
      """
    * listen 1000
    * assert wsRejected == true || listenResult == null

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(tempPass)" }
    When method post
    Then status 200
    And match response.debe_cambiar_password == true
    * def propCsrf = response.csrf_token

    * def finalPass = 'fake-qa-fin69-' + uid + '-123456!'
    Given path '/api/auth/change-password'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s69-chg-' + java.util.UUID.randomUUID()
    And request { password_actual: "#(tempPass)", nueva_password: "#(finalPass)" }
    When method post
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(finalPass)" }
    When method post
    Then status 200
    * def freshWsCookie = fmtCookie('access_token', responseCookies.access_token.value)

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf3 = response.csrf_token

    * def wsNew = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: { Cookie: freshWsCookie, Origin: 'http://localhost:8080' } })

    Given path '/api/comunicados'
    And header X-CSRF-Token = presCsrf3
    And header Idempotency-Key = 'p8-s69-com-' + java.util.UUID.randomUUID()
    And request { titulo: "#('Aviso P69 ' + uid)", contenido: 'Comunicado recibido tras rotación completa.' }
    When method post
    Then status 201

    * listen 4000
    * eval wsNew.close()
    * assert listenResult != null
    * json evt = listenResult
    And match evt.tipo == 'COMUNICADO'

  @tier3 @f5 @f6 @f7 @parallel=false
  Scenario: 70. Pairwise F5+F6+F7: unidad activa con estacionamiento y maletero facturados refleja desglose y PDF PRELIMINAR
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s70-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-70 ' + uid)", tipo: 'TORRE', identificadores: ["#('P870-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p870.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s70-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario Pairwise 70",
        "cedula": "#('V-870' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145557001",
        "password": "fake-qa-p870-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s70-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    * def pkCode = 'P70-' + uid
    * def mlCode = 'M70-' + uid
    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s70-pk-' + java.util.UUID.randomUUID()
    And request { codigo: "#(pkCode)", ubicacion: 'Sótano 1', tipo: 'TECHADO', unidad_id: #(u1), alicuota_adicional: '0.0000', tarifa_fija_usd: '20.00', activo: true }
    When method post
    Then status 201

    Given path '/api/estructura/maleteros'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s70-ml-' + java.util.UUID.randomUUID()
    And request { codigo: "#(mlCode)", ubicacion: 'PB', unidad_id: #(u1), alicuota_adicional: '0.0000', tarifa_fija_usd: '10.00', activo: true }
    When method post
    Then status 201

    Given path '/api/finanzas/tasa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s70-tasa-' + java.util.UUID.randomUUID()
    And request { tasa_usd_ves: '45.0000' }
    When method post
    Then status 201

    Given path '/api/finanzas/egresos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s70-egr-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-09', categoria: 'MANTENIMIENTO', descripcion: "#('Gasto P70 ' + uid)", monto: '30.00', moneda: 'USD', es_gasto_comun: true }
    When method post
    Then status 201

    Given path '/api/finanzas/facturar-periodo'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s70-fact-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-09', modalidad: 'PARTES_IGUALES', incluir_fondo_reserva: false, cuota_extraordinaria_total_usd: '0.00' }
    When method post
    Then status 201

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p870-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s70-ua-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1) }
    When method put
    Then status 200
    And match response.unidad_activa_id == u1

    Given path '/api/finanzas/resumen'
    And param periodo = '2092-09'
    When method get
    Then status 200
    * def recs = karate.filter(response.estado_cobranza, function(x){ return x.unidad_id == u1 })
    * def reciboId = recs[0].recibo_id

    Given path '/api/finanzas/recibos/' + reciboId + '/desglose'
    When method get
    Then status 200
    * def dump = karate.toString(response)
    * assert dump.indexOf(pkCode) >= 0 || dump.indexOf(mlCode) >= 0

    Given path '/api/finanzas/recibos/' + reciboId + '/pdf'
    When method get
    Then status 200
    And match header Content-Disposition contains 'PRELIMINAR'
    * def pdfHead = new java.lang.String(responseBytes, 'US-ASCII')
    * assert pdfHead.startsWith('%PDF-') == true

  @tier3 @f6 @f7 @f8 @parallel=false
  Scenario: 71. Pairwise F6+F7+F8: complemento vinculado, cierre mensual OFICIAL, descarga PDF y reenvío SMTP idempotente
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s71-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-71 ' + uid)", tipo: 'TORRE', identificadores: ["#('P871-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s71-pk-' + java.util.UUID.randomUUID()
    And request { codigo: "#('P71-' + uid)", ubicacion: 'Sótano 2', tipo: 'SIMPLE', unidad_id: #(u1), alicuota_adicional: '0.0000', tarifa_fija_usd: '15.00', activo: true }
    When method post
    Then status 201

    Given path '/api/finanzas/tasa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s71-tasa-' + java.util.UUID.randomUUID()
    And request { tasa_usd_ves: '45.0000' }
    When method post
    Then status 201

    Given path '/api/finanzas/egresos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s71-egr-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-10', categoria: 'MANTENIMIENTO', descripcion: "#('Gasto P71 ' + uid)", monto: '25.00', moneda: 'USD', es_gasto_comun: true }
    When method post
    Then status 201

    Given path '/api/finanzas/facturar-periodo'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s71-fact-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-10', modalidad: 'PARTES_IGUALES', incluir_fondo_reserva: false, cuota_extraordinaria_total_usd: '0.00' }
    When method post
    Then status 201

    Given path '/api/finanzas/cierre-mensual'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s71-cie-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-10' }
    When method post
    Then status 200
    And match response.estado == 'CERRADO'

    Given path '/api/finanzas/resumen'
    And param periodo = '2092-10'
    When method get
    Then status 200
    * def recs = karate.filter(response.estado_cobranza, function(x){ return x.unidad_id == u1 })
    * def reciboId = recs[0].recibo_id

    Given path '/api/finanzas/recibos/' + reciboId + '/pdf'
    When method get
    Then status 200
    And match header Content-Disposition contains 'OFICIAL'
    * def pdfHead = new java.lang.String(responseBytes, 'US-ASCII')
    * assert pdfHead.startsWith('%PDF-') == true

    * def mailKey = 'p8-s71-mail-' + java.util.UUID.randomUUID()
    Given path '/api/finanzas/recibos/' + reciboId + '/reenviar-pdf'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = mailKey
    When method post
    * assert [200, 202].indexOf(responseStatus) >= 0

    Given path '/api/finanzas/recibos/' + reciboId + '/reenviar-pdf'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = mailKey
    When method post
    * assert [200, 202].indexOf(responseStatus) >= 0
    And match header X-Idempotency-Replayed == 'true'

  @tier3 @f5 @f10 @parallel=false
  Scenario: 72. Pairwise F5+F10: cambio de unidad_activa en sesión y recepción de eventos WS PAQUETE para la unidad activa
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s72-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-72 ' + uid)", tipo: 'TORRE', identificadores: ["#('P872A-' + uid)", "#('P872B-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id
    * def u2 = response.unidades[1].id

    * def propEmail = 'prop.p872.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s72-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario Multi 72",
        "cedula": "#('V-872' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145557201",
        "password": "fake-qa-p872-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s72-asg1-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s72-asg2-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u2), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p872-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token
    * def rawCookie = responseCookies.access_token.value
    * def wsCookie = rawCookie.startsWith('"') ? 'access_token=' + rawCookie : 'access_token="' + rawCookie + '"'

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s72-ua-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u2) }
    When method put
    Then status 200
    And match response.unidad_activa_id == u2

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf2 = response.csrf_token

    * def ws = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: { Cookie: wsCookie, Origin: 'http://localhost:8080' } })

    Given path '/api/paqueteria/registrar'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s72-paq-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u2), empresa_envio: 'Tealca', descripcion: "#('Paquete u2 ' + uid)" }
    When method post
    Then status 201

    * listen 4000
    * eval ws.close()
    * assert listenResult != null
    * json evt = listenResult
    And match evt.tipo == 'PAQUETE'
    And match evt.unidad_id == u2

  @tier3 @f7 @f8 @f9 @parallel=false
  Scenario: 73. Pairwise F7+F8+F9: solvencia QR verificada públicamente, descarga PDF, reenvío SMTP y /health camera=()
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s73-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-73 ' + uid)", tipo: 'TORRE', identificadores: ["#('P873-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    Given path '/api/finanzas/solvencia/' + u1
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s73-solv-' + java.util.UUID.randomUUID()
    When method post
    Then status 201
    * def certId = response.id
    * def folio = response.folio
    * def firma = response.firma_hmac

    Given path '/api/finanzas/solvencia/verificar/' + folio
    And param sig = firma
    When method get
    Then status 200
    And match response.valido == true

    Given path '/api/finanzas/solvencia/' + certId + '/pdf'
    When method get
    Then status 200
    * def pdfHead = new java.lang.String(responseBytes, 'US-ASCII')
    * assert pdfHead.startsWith('%PDF-') == true

    Given path '/api/finanzas/solvencia/' + certId + '/reenviar-pdf'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s73-mail-' + java.util.UUID.randomUUID()
    When method post
    * assert [200, 202].indexOf(responseStatus) >= 0

    Given path '/health'
    When method get
    Then status 200
    And match header Permissions-Policy contains 'camera=()'

  @tier3 @f1 @f2 @f4
  Scenario: 74. Pairwise F1+F2+F4: forgot-password, sondeo reset-password inválido no altera clave, y rotación exitosa vía change-password
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s74-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre P8-74 ' + uid)", tipo: 'TORRE', identificadores: ["#('P874-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.p874.' + uid + '@condominio.test'
    * def origPass = 'fake-qa-orig74-' + uid + '-123456!'
    * def rotPass = 'fake-qa-rot74-' + uid + '-123456!'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s74-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente Pairwise 74",
        "cedula": "#('V-874' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145557401",
        "password": "#(origPass)",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s74-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/forgot-password'
    And request { correo: "#(propEmail)" }
    When method post
    Then status 200
    And match response.mensaje == '#string'

    Given path '/api/auth/reset-password'
    And request { token: "#('mock-token-p874-' + uid + '-123456')", nueva_password: 'SecurePassword123!' }
    When method post
    * assert [400, 401].indexOf(responseStatus) >= 0

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(origPass)" }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token

    Given path '/api/auth/change-password'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s74-chg-' + java.util.UUID.randomUUID()
    And request { password_actual: "#(origPass)", nueva_password: "#(rotPass)" }
    When method post
    Then status 200
    * def chgCsrf = (karate.response ? karate.response.header('X-CSRF-Token') : null) || (responseCookies && responseCookies.csrf_token ? responseCookies.csrf_token.value : propCsrf)

    Given path '/api/auth/logout'
    And header X-CSRF-Token = chgCsrf
    When method post
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(origPass)" }
    When method post
    Then status 401

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(rotPass)" }
    When method post
    Then status 200

  # ==============================================================================
  # TIER 4: Flujos E2E Realistas de Aplicación PropTech (3 Escenarios: 75–77)
  # ==============================================================================

  @tier4 @f1 @f2 @f3 @f4 @f5 @f7 @parallel=false
  Scenario: 75. E2E PropTech 1: Onboarding residente, bloqueo FANTASMA, reset temporal, rotación, multi-inmueble y descarga PDF
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s75-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre E2E-75 ' + uid)", tipo: 'TORRE', identificadores: ["#('E75A-' + uid)", "#('E75B-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id
    * def u2 = response.unidades[1].id

    * def propEmail = 'prop.e2e75.' + uid + '@condominio.test'
    * def regPass = 'fake-qa-reg75-' + uid + '-123456!'
    * def tmpPass = 'fake-qa-tmp75-' + uid + '-123456!'
    * def finalPass = 'fake-qa-fin75-' + uid + '-123456!'

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s75-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Residente PropTech 75",
        "cedula": "#('V-875' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145557501",
        "password": "#(regPass)",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(regPass)" }
    When method post
    Then status 200

    Given path '/api/finanzas/resumen'
    When method get
    Then status 403

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf2 = response.csrf_token

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s75-asg1-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s75-asg2-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u2), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/usuarios/' + propId + '/reset-password-temporal'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s75-rst-' + java.util.UUID.randomUUID()
    And request { password_temporal: "#(tmpPass)" }
    When method post
    Then status 200

    Given path '/api/finanzas/tasa'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s75-tasa-' + java.util.UUID.randomUUID()
    And request { tasa_usd_ves: '45.0000' }
    When method post
    Then status 201

    Given path '/api/finanzas/egresos'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s75-egr-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-11', categoria: 'MANTENIMIENTO', descripcion: "#('E2E 75 ' + uid)", monto: '40.00', moneda: 'USD', es_gasto_comun: true }
    When method post
    Then status 201

    Given path '/api/finanzas/facturar-periodo'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = 'p8-s75-fact-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-11', modalidad: 'PARTES_IGUALES', incluir_fondo_reserva: false, cuota_extraordinaria_total_usd: '0.00' }
    When method post
    Then status 201

    Given path '/api/auth/forgot-password'
    And request { correo: "#(propEmail)" }
    When method post
    Then status 200

    Given path '/api/auth/reset-password'
    And request { token: "#('mock-token-e2e75-' + uid + '-123456')", nueva_password: 'SecurePassword123!' }
    When method post
    * assert [400, 401].indexOf(responseStatus) >= 0

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: "#(tmpPass)" }
    When method post
    Then status 200
    And match response.debe_cambiar_password == true
    * def propCsrf = response.csrf_token

    Given path '/api/auth/change-password'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s75-chg-' + java.util.UUID.randomUUID()
    And request { password_actual: "#(tmpPass)", nueva_password: "#(finalPass)" }
    When method post
    Then status 200
    And match response.debe_cambiar_password == false
    * def propCsrf2 = (karate.response ? karate.response.header('X-CSRF-Token') : null) || (responseCookies && responseCookies.csrf_token ? responseCookies.csrf_token.value : propCsrf)

    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = propCsrf2
    And header Idempotency-Key = 'p8-s75-ua-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1) }
    When method put
    Then status 200
    * def occIds = karate.map(response.unidades_ocupadas, function(x){ return x.id })
    And match occIds contains u1
    And match occIds contains u2

    Given path '/api/finanzas/resumen'
    And param periodo = '2092-11'
    When method get
    Then status 200
    * def recs = karate.filter(response.estado_cobranza, function(x){ return x.unidad_id == u1 })
    * def reciboId = recs[0].recibo_id

    Given path '/api/finanzas/recibos/' + reciboId + '/desglose'
    When method get
    Then status 200

    Given path '/api/finanzas/recibos/' + reciboId + '/pdf'
    When method get
    Then status 200
    And match header Content-Disposition contains 'PRELIMINAR'
    * def pdfHead = new java.lang.String(responseBytes, 'US-ASCII')
    * assert pdfHead.startsWith('%PDF-') == true

  @tier4 @f6 @f7 @f8 @f10 @parallel=false
  Scenario: 76. E2E PropTech 2: Junta configura estacionamiento/maletero, aprueba pago, ejecuta cierre OFICIAL, PDF, SMTP y WS en vivo
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s76-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre E2E-76 ' + uid)", tipo: 'TORRE', identificadores: ["#('E76-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.e2e76.' + uid + '@condominio.test'
    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s76-reg-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario PropTech 76",
        "cedula": "#('V-876' + uid.substring(0, 5))",
        "correo": "#(propEmail)",
        "telefono": "+584145557601",
        "password": "fake-qa-p876-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s76-asg-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/estructura/estacionamientos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s76-pk-' + java.util.UUID.randomUUID()
    And request { codigo: "#('E76-' + uid)", ubicacion: 'Sótano 1', tipo: 'TECHADO', unidad_id: #(u1), alicuota_adicional: '0.0000', tarifa_fija_usd: '15.00', activo: true }
    When method post
    Then status 201

    Given path '/api/estructura/maleteros'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s76-ml-' + java.util.UUID.randomUUID()
    And request { codigo: "#('M76-' + uid)", ubicacion: 'PB', unidad_id: #(u1), alicuota_adicional: '0.0000', tarifa_fija_usd: '10.00', activo: true }
    When method post
    Then status 201

    Given path '/api/finanzas/tasa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s76-tasa-' + java.util.UUID.randomUUID()
    And request { tasa_usd_ves: '45.0000' }
    When method post
    Then status 201

    Given path '/api/finanzas/egresos'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s76-egr-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-12', categoria: 'MANTENIMIENTO', descripcion: "#('E2E 76 ' + uid)", monto: '25.00', moneda: 'USD', es_gasto_comun: true }
    When method post
    Then status 201

    Given path '/api/finanzas/facturar-periodo'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s76-fact-' + java.util.UUID.randomUUID()
    And request { periodo: '2092-12', modalidad: 'PARTES_IGUALES', incluir_fondo_reserva: false, cuota_extraordinaria_total_usd: '0.00' }
    When method post
    Then status 201

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p876-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token
    * def rawCookie = responseCookies.access_token.value
    * def wsCookie = rawCookie.startsWith('"') ? 'access_token=' + rawCookie : 'access_token="' + rawCookie + '"'

    Given path '/api/finanzas/resumen'
    And param periodo = '2092-12'
    When method get
    Then status 200
    * def recs = karate.filter(response.estado_cobranza, function(x){ return x.unidad_id == u1 })
    * def reciboId = recs[0].recibo_id
    * def montoTotal = recs[0].monto_usd

    Given path '/api/pagos/reportar'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s76-pag-' + java.util.UUID.randomUUID()
    And request { recibo_id: #(reciboId), monto: #(montoTotal), moneda: 'USD', metodo_pago: 'ZELLE', numero_referencia: "#('REF76-' + uid)" }
    When method post
    Then status 201
    * def pagoId = response.id

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf2 = response.csrf_token

    * def aprKey = 'p8-s76-apr-' + java.util.UUID.randomUUID()
    * def cieKey = 'p8-s76-cie-' + java.util.UUID.randomUUID()
    * def ws = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: { Cookie: wsCookie, Origin: 'http://localhost:8080' } })

    Given path '/api/pagos/' + pagoId + '/aprobar'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = aprKey
    When method put
    Then status 200
    And match response.estado == 'APROBADO'

    * listen 5000
    * eval ws.close()
    * assert listenResult != null
    * json evt = listenResult
    And match evt.tipo == 'PAGO'
    And match evt.condominio_id == '#number'

    Given path '/api/finanzas/cierre-mensual'
    And header X-CSRF-Token = presCsrf2
    And header Idempotency-Key = cieKey
    And request { periodo: '2092-12' }
    When method post
    Then status 200
    And match response.estado == 'CERRADO'

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p876-123456!' }
    When method post
    Then status 200
    * def propCsrf2 = response.csrf_token

    Given path '/api/finanzas/recibos/' + reciboId + '/pdf'
    When method get
    Then status 200
    And match header Content-Disposition contains 'OFICIAL'
    * def pdfHead = new java.lang.String(responseBytes, 'US-ASCII')
    * assert pdfHead.startsWith('%PDF-') == true

    Given path '/api/finanzas/recibos/' + reciboId + '/reenviar-pdf'
    And header X-CSRF-Token = propCsrf2
    And header Idempotency-Key = 'p8-s76-mail-' + java.util.UUID.randomUUID()
    When method post
    * assert [200, 202].indexOf(responseStatus) >= 0

  @tier4 @f7 @f8 @f9 @f10 @f11 @parallel=false
  Scenario: 77. E2E PropTech 3: Garita QR CONSERJE, eventos WS PASE_QR y PAQUETE, entrega y auditoría PDF de solvencia
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    * def uid = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s77-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre E2E-77 ' + uid)", tipo: 'TORRE', identificadores: ["#('E77-' + uid)"] }
    When method post
    Then status 201
    * def u1 = response.unidades[0].id

    * def propEmail = 'prop.e2e77.' + uid + '@condominio.test'
    * def consEmail = 'cons.e2e77.' + uid + '@condominio.test'

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s77-regp-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Propietario PropTech 77",
        "cedula": "#('V-877A' + uid.substring(0, 4))",
        "correo": "#(propEmail)",
        "telefono": "+584145557701",
        "password": "fake-qa-p877-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "PROPIETARIO"
      }
      """
    When method post
    Then status 201
    * def propId = response.id

    Given path '/api/usuarios/' + propId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s77-asgp-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'PROPIETARIO', rol: 'PROPIETARIO' }
    When method put
    Then status 200

    Given path '/api/auth/register'
    And header Idempotency-Key = 'p8-s77-regc-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "Conserje PropTech 77",
        "cedula": "#('V-877B' + uid.substring(0, 4))",
        "correo": "#(consEmail)",
        "telefono": "+584145557702",
        "password": "fake-qa-c877-123456!",
        "unidad_solicitada_id": #(u1),
        "tipo_ocupante_solicitado": "INQUILINO"
      }
      """
    When method post
    Then status 201
    * def consId = response.id

    Given path '/api/usuarios/' + consId + '/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'p8-s77-asgc-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), tipo_ocupante: 'INQUILINO', rol: 'CONSERJE' }
    When method put
    Then status 200

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p877-123456!' }
    When method post
    Then status 200
    * def propCsrf = response.csrf_token
    * def rawCookie = responseCookies.access_token.value
    * def wsCookie = rawCookie.startsWith('"') ? 'access_token=' + rawCookie : 'access_token="' + rawCookie + '"'

    Given path '/api/accesos/pases'
    And header X-CSRF-Token = propCsrf
    And header Idempotency-Key = 'p8-s77-pase-' + java.util.UUID.randomUUID()
    And request { unidad_id: #(u1), nombre_visitante: 'Visitante E2E 77', cedula_visitante: 'V-33770011', modalidad: 'UNICO_USO' }
    When method post
    Then status 201
    * def qrToken = response.qr_token

    Given path '/api/auth/login'
    And request { correo: "#(consEmail)", password: 'fake-qa-c877-123456!' }
    When method post
    Then status 200
    * def consCsrf = response.csrf_token

    * def vqrKey = 'p8-s77-vqr-' + java.util.UUID.randomUUID()
    * def paqKey = 'p8-s77-paq-' + java.util.UUID.randomUUID()
    * def ws = karate.webSocket('ws://api:8000/ws/notificaciones', null, { headers: { Cookie: wsCookie, Origin: 'http://localhost:8080' } })

    Given path '/api/accesos/verificar-qr'
    And header X-CSRF-Token = consCsrf
    And header Idempotency-Key = vqrKey
    And request { qr_token: "#(qrToken)" }
    When method post
    Then status 200
    And match response.autorizado == true

    * listen 4000
    * assert listenResult != null
    * json evtQr = listenResult
    And match evtQr.tipo == 'PASE_QR'

    Given path '/api/paqueteria/registrar'
    And header X-CSRF-Token = consCsrf
    And header Idempotency-Key = paqKey
    And request { unidad_id: #(u1), empresa_envio: 'MRW', descripcion: "#('Caja E2E 77 ' + uid)" }
    When method post
    Then status 201
    * def paqueteId = response.id

    * listen 4000
    * eval ws.close()
    * assert listenResult != null
    * json evtPkg = listenResult
    And match evtPkg.tipo == 'PAQUETE'

    Given path '/api/paqueteria/' + paqueteId + '/entregar'
    And header X-CSRF-Token = consCsrf
    And header Idempotency-Key = 'p8-s77-ent-' + java.util.UUID.randomUUID()
    When method put
    Then status 200
    And match response.estado == 'ENTREGADO'

    Given path '/api/auth/login'
    And request { correo: "#(propEmail)", password: 'fake-qa-p877-123456!' }
    When method post
    Then status 200
    * def propCsrf2 = response.csrf_token

    Given path '/api/finanzas/solvencia/' + u1
    And header X-CSRF-Token = propCsrf2
    And header Idempotency-Key = 'p8-s77-solv-' + java.util.UUID.randomUUID()
    When method post
    Then status 201
    * def certId = response.id
    * def folio = response.folio
    * def firma = response.firma_hmac

    Given path '/api/finanzas/solvencia/verificar/' + folio
    And param sig = firma
    When method get
    Then status 200
    And match response.valido == true
    And match response.vigente == true

    Given path '/api/finanzas/solvencia/' + certId + '/pdf'
    When method get
    Then status 200
    And match header Content-Disposition contains ('solvencia_' + folio + '.pdf')
    * def pdfHead = new java.lang.String(responseBytes, 'US-ASCII')
    * assert pdfHead.startsWith('%PDF-') == true

    Given path '/api/finanzas/solvencia/' + certId + '/reenviar-pdf'
    And header X-CSRF-Token = propCsrf2
    And header Idempotency-Key = 'p8-s77-mail-' + java.util.UUID.randomUUID()
    When method post
    * assert [200, 202].indexOf(responseStatus) >= 0

    Given path '/health'
    When method get
    Then status 200
    And match header Permissions-Policy contains 'camera=()'

  # ==============================================================================
  # HITO 27: Rol Técnico ADMINISTRADOR Día 0 y Diagnóstico Multi-Componente (sin SIEM)
  # ==============================================================================

  @tier1 @hito27
  Scenario: 78. ADMINISTRADOR consulta resumen de 6 componentes y descarga paquetes sanitizados .zip y .tar.gz (500 líneas INFO+)
    Given path '/api/auth/login'
    And request { correo: 'admin.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    And match response.rol == 'ADMINISTRADOR'
    And match response.unidad_activa_id == null
    And match response.unidades_ocupadas == []
    * def adminCsrf = response.csrf_token

    Given path '/api/sistema/diagnostico/resumen'
    And param lineas = 500
    When method get
    Then status 200
    And match response.limite_lineas == 500
    And match response.componentes == '#[6]'
    And match response.componentes[*].componente contains only ['api', 'worker', 'postgres', 'keydb', 'minio', 'frontend_nginx']

    Given path '/api/sistema/diagnostico/paquete'
    And header X-CSRF-Token = adminCsrf
    And header Idempotency-Key = 'h27-zip-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "formato": "zip",
        "limite_lineas": 500,
        "notas_operador": "Soporte técnico con password=fake-karate-secret-99",
        "eventos_frontend": [
          {
            "timestamp": "2026-11-28T15:00:00Z",
            "categoria": "HTTP_ERROR",
            "mensaje": "Fallo simulado Bearer fake_karate_bearer_tok",
            "ruta": "/admin/diagnostico",
            "status_code": 500
          }
        ]
      }
      """
    When method post
    Then status 200
    And match response.formato == 'zip'
    And match response.content_type == 'application/zip'
    And match response.tamano_bytes == '#? _ > 0'
    And match response.secretos_redactados == '#? _ >= 2'
    And match response.archivos_incluidos contains only ['metadata.json', 'components/components_status.json', 'backend/api_logs.log', 'worker/worker_logs.log', 'frontend/ui_logs.json']

    Given path '/api/sistema/diagnostico/paquete'
    And header X-CSRF-Token = adminCsrf
    And header Idempotency-Key = 'h27-tgz-' + java.util.UUID.randomUUID()
    And request { formato: 'tar.gz', limite_lineas: 500 }
    When method post
    Then status 200
    And match response.formato == 'tar.gz'
    And match response.content_type == 'application/gzip'
    And match response.filename contains '.tar.gz'

    * def uidSetup = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/tareas/plantillas'
    And header X-CSRF-Token = adminCsrf
    And header Idempotency-Key = 'h27-tpl-' + java.util.UUID.randomUUID()
    And request { titulo: "#('Rutina Día 0 ' + uidSetup)", area: 'Sala de Bombas', frecuencia: 'DIARIA' }
    When method post
    Then status 201
    And match response.activa == true

    Given path '/api/reservas/areas'
    And header X-CSRF-Token = adminCsrf
    And header Idempotency-Key = 'h27-area-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Salón Día 0 ' + uidSetup)", aforo_maximo: 60, costo_uso_usd: '25.00', deposito_garantia_usd: '100.00', requiere_solvencia_estricta: true }
    When method post
    Then status 201
    And match response.es_activa == true

    Given path '/api/tareas/diarias'
    And header X-CSRF-Token = adminCsrf
    And header Idempotency-Key = 'h27-td-deny-' + java.util.UUID.randomUUID()
    And request { titulo: 'Tarea puntual no permitida', area: 'Lobby' }
    When method post
    Then status 403

    Given path '/api/finanzas/cierre-mensual'
    And header X-CSRF-Token = adminCsrf
    And header Idempotency-Key = 'h27-cierre-deny-' + java.util.UUID.randomUUID()
    And request { periodo: '2099-01' }
    When method post
    Then status 403

  @tier2 @hito27
  Scenario: 79. PRESIDENTE es bloqueado (403) al consultar/descargar diagnóstico y no puede asignar rol ADMINISTRADOR (422)
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    Given path '/api/sistema/diagnostico/ui-eventos'
    And header X-CSRF-Token = presCsrf
    And request { timestamp: '2026-11-28T15:05:00Z', categoria: 'INFO', mensaje: 'Evento UI reportado por presidente', ruta: '/dashboard' }
    When method post
    Then status 200
    And match response.registrado == true

    Given path '/api/sistema/diagnostico/resumen'
    When method get
    Then status 403

    Given path '/api/sistema/diagnostico/paquete'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'h27-deny-' + java.util.UUID.randomUUID()
    And request { formato: 'zip', limite_lineas: 500 }
    When method post
    Then status 403

    Given path '/api/usuarios/1/asignar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'h27-badrol-' + java.util.UUID.randomUUID()
    And request { unidad_id: 1, tipo_ocupante: 'PROPIETARIO', rol: 'ADMINISTRADOR' }
    When method put
    Then status 422

  # ==============================================================================
  # HITO 28: Feature Flags (9 módulos), Estructura Unificada (4 tipos) y Coordenadas GPS
  # ==============================================================================

  @tier1 @hito28
  Scenario: 80. ADMINISTRADOR consulta/actualiza configuración y crea/georreferencia estructura unificando EDIFICIO->TORRE
    Given path '/api/auth/login'
    And request { correo: 'admin.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def adminCsrf = response.csrf_token

    Given path '/api/sistema/configuracion/funciones'
    When method get
    Then status 200
    And match response.funciones.paqueteria_garita == true
    And match response.funciones.complementos_estacionamiento_maletero == true
    And match response.timeout_inactividad_admin_min == '#number'

    * def cfgIdem = 'h28-cfg-' + java.util.UUID.randomUUID()
    Given path '/api/sistema/configuracion/funciones'
    And header X-CSRF-Token = adminCsrf
    And header Idempotency-Key = cfgIdem
    And request
      """
      {
        "funciones": {
          "paqueteria_garita": true,
          "pases_visita_qr": true,
          "areas_sociales": true,
          "cartas_consulta": true,
          "galeria_voceros": true,
          "tareas_conserjeria": true,
          "bitacora_actas": true,
          "incidencias": true,
          "complementos_estacionamiento_maletero": true
        },
        "timeout_inactividad_admin_min": 15,
        "timeout_inactividad_residente_min": 30,
        "exigir_2fa_privilegiados": false
      }
      """
    When method put
    Then status 200
    And match response.timeout_inactividad_admin_min == 15
    And match response.timeout_inactividad_residente_min == 30

    * def uid28 = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = adminCsrf
    And header Idempotency-Key = 'h28-est-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Torre GPS ' + uid28)", tipo: 'EDIFICIO', identificadores: ["#('G28-' + uid28)"], latitud: '10.480600', longitud: '-66.903600' }
    When method post
    Then status 201
    And match response.tipo == 'TORRE'
    * def estId = response.estructura_id

    Given path '/api/estructura/estructuras'
    When method get
    Then status 200
    And match response[*].id contains estId

    Given path '/api/estructura/' + estId + '/coordenadas'
    And header X-CSRF-Token = adminCsrf
    And header Idempotency-Key = 'h28-gps-' + java.util.UUID.randomUUID()
    And request { latitud: '10.491234', longitud: '-66.912345' }
    When method put
    Then status 200
    And match response.tipo == 'TORRE'
    And match response.total_unidades == 1

  @tier2 @hito28
  Scenario: 81. PRESIDENTE recibe 403 al modificar feature flags y 422 ante coordenadas incompletas
    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    Given path '/api/sistema/configuracion/funciones'
    When method get
    Then status 200

    Given path '/api/sistema/configuracion/funciones'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'h28-deny-' + java.util.UUID.randomUUID()
    And request { funciones: { incidencias: false }, timeout_inactividad_admin_min: 15, timeout_inactividad_residente_min: 30, exigir_2fa_privilegiados: false }
    When method put
    Then status 403

    * def uidBad = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/estructura/generar'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'h28-badcoord-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Bad GPS ' + uidBad)", tipo: 'BLOQUE', identificadores: ["#('B28-' + uidBad)"], latitud: '10.480600' }
    When method post
    Then status 422

  # ==============================================================================
  # HITO 29: Alta Directa de Usuarios e Importación Masiva CSV (SAVEPOINT)
  # ==============================================================================

  @tier1 @hito29
  Scenario: 82. ADMINISTRADOR crea usuario directo (CONSERJE), descarga plantillas y ejecuta carga masiva CSV de unidades y usuarios
    Given path '/api/auth/login'
    And request { correo: 'admin.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def adminCsrf = response.csrf_token

    Given path '/api/usuarios/plantilla-csv'
    When method get
    Then status 200
    And match response contains 'nombre,cedula,correo,telefono,rol'

    Given path '/api/estructura/unidades/plantilla-csv'
    When method get
    Then status 200
    And match response contains 'estacionamiento_codigos'

    * def uid29 = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/usuarios'
    And header X-CSRF-Token = adminCsrf
    And header Idempotency-Key = 'h29-direct-' + java.util.UUID.randomUUID()
    And request
      """
      {
        "nombre": "#('Conserje Directo ' + uid29)",
        "cedula": "#('V-29' + uid29)",
        "correo": "#('conserje.' + uid29 + '@condominio.test')",
        "telefono": "+584142900001",
        "rol": "CONSERJE"
      }
      """
    When method post
    Then status 201
    And match response.es_activo == true
    And match response.debe_cambiar_password == true
    And match response.password_temporal_generada == '#string'

    * def unitCode = 'H29-' + uid29
    * def park1 = 'E29A-' + uid29
    * def park2 = 'E29B-' + uid29
    * def mal1 = 'M29-' + uid29
    * def csvUnits = 'estructura_nombre,estructura_tipo,identificador,alicuota,cuota_fija_usd,estacionamiento_codigos,estacionamiento_ubicacion,estacionamiento_tipo,estacionamiento_alicuota,estacionamiento_tarifa_usd,maletero_codigo\nTorre CSV ' + uid29 + ',EDIFICIO,' + unitCode + ',4.0000,30.00,' + park1 + '|' + park2 + ',Sotano 1,TECHADO,0.2500,5.00,' + mal1 + '\nTorre Mala,TIPO_INVALIDO,BAD-' + uid29 + ',4.0000,,,,,,,\n'

    Given path '/api/estructura/unidades/importar-csv'
    And header X-CSRF-Token = adminCsrf
    And header Idempotency-Key = 'h29-csv-u-' + java.util.UUID.randomUUID()
    And header Content-Type = 'text/csv'
    And request csvUnits
    When method post
    Then status 200
    And match response.total_filas == 2
    And match response.creados == 1
    And match response.errores == 1
    And match response.estacionamientos_creados == 2
    And match response.maleteros_creados == 1

    * def csvUsers = 'nombre,cedula,correo,telefono,rol,unidad_identificador,tipo_ocupante,puede_votar_asamblea,password_temporal\nVecino CSV ' + uid29 + ',V-99' + uid29 + ',vecino.' + uid29 + '@condominio.test,+584142900002,PROPIETARIO,' + unitCode + ',PROPIETARIO,true,\nInvalido,V-00' + uid29 + ',bad.' + uid29 + '@condominio.test,+584142900003,ADMINISTRADOR,,,,\n'

    Given path '/api/usuarios/importar-csv'
    And header X-CSRF-Token = adminCsrf
    And header Idempotency-Key = 'h29-csv-usr-' + java.util.UUID.randomUUID()
    And header Content-Type = 'text/csv'
    And request csvUsers
    When method post
    Then status 200
    And match response.total_filas == 2
    And match response.creados == 1
    And match response.errores == 1
    And match response.resultados[0].estado == 'CREADO'
    And match response.resultados[1].estado == 'ERROR'

  @tier2 @hito29
  Scenario: 83. Usuario Fantasma/residente sin permisos recibe 403 en alta directa y carga CSV
    * def uidDeny = (java.util.UUID.randomUUID() + '').substring(0, 8)
    Given path '/api/auth/register'
    And header Idempotency-Key = 'h29-reg-' + java.util.UUID.randomUUID()
    And request { nombre: 'Residente H29', cedula: "#('V-88' + uidDeny)", correo: "#('res29.' + uidDeny + '@condominio.test')", telefono: '+584148800001', password: 'ClaveSeguraRes123!', unidad_solicitada_id: 1, tipo_ocupante_solicitado: 'PROPIETARIO' }
    When method post
    Then status 201

    Given path '/api/auth/login'
    And request { correo: "#('res29.' + uidDeny + '@condominio.test')", password: 'ClaveSeguraRes123!' }
    When method post
    Then status 200
    * def resCsrf = response.csrf_token

    Given path '/api/usuarios/plantilla-csv'
    When method get
    Then status 403

    Given path '/api/usuarios'
    And header X-CSRF-Token = resCsrf
    And header Idempotency-Key = 'h29-deny-' + java.util.UUID.randomUUID()
    And request { nombre: 'No Permitido', cedula: 'V-77112233', correo: 'noperm@condominio.test', telefono: '+584147711223', rol: 'CONSERJE' }
    When method post
    Then status 403

  # ==============================================================================
  # HITO 30: Mi Cuenta (/mi-cuenta), 2FA TOTP (SEC-16), Timeout y Reset Asistido
  # ==============================================================================

  @tier1 @hito30
  Scenario: 84. Usuario activo actualiza teléfono, cambia contraseña/correo, renueva keepalive e inicia enrolamiento 2FA
    Given path '/api/auth/login'
    And request { correo: 'admin.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def admCsrf = response.csrf_token

    * def uid30 = (java.util.UUID.randomUUID() + '').substring(0, 8)
    * def uMail = 'h30.' + uid30 + '@condominio.test'
    * def uMail2 = 'h30.upd.' + uid30 + '@condominio.test'
    * def uPwd1 = 'ClaveInicialH30!'
    * def uPwd2 = 'ClaveNuevaH30!2026'

    Given path '/api/usuarios'
    And header X-CSRF-Token = admCsrf
    And header Idempotency-Key = 'h30-create-' + java.util.UUID.randomUUID()
    And request { nombre: "#('Cuenta H30 ' + uid30)", cedula: "#('V-30' + uid30)", correo: "#(uMail)", telefono: '+584143000001', rol: 'CONSERJE', password_temporal: "#(uPwd1)" }
    When method post
    Then status 201
    * def createdUid = response.id

    Given path '/api/auth/login'
    And request { correo: "#(uMail)", password: "#(uPwd1)" }
    When method post
    Then status 200
    * def uCsrf = response.csrf_token

    Given path '/api/auth/change-password'
    And header X-CSRF-Token = uCsrf
    And header Idempotency-Key = 'h30-chpwd-' + java.util.UUID.randomUUID()
    And request { password_actual: "#(uPwd1)", nueva_password: "#(uPwd2)" }
    When method post
    Then status 200
    * def uCsrf2 = responseHeaders['X-CSRF-Token'] ? responseHeaders['X-CSRF-Token'][0] : uCsrf

    Given path '/api/auth/keepalive'
    And header X-CSRF-Token = uCsrf2
    When method post
    Then status 200
    And match response.activo == true

    Given path '/api/auth/me/perfil'
    And header X-CSRF-Token = uCsrf2
    And header Idempotency-Key = 'h30-perf-' + java.util.UUID.randomUUID()
    And request { telefono: '+584143009999' }
    When method put
    Then status 200
    And match response.telefono == '+584143009999'
    And match response.totp_enabled == false

    Given path '/api/auth/me/correo'
    And header X-CSRF-Token = uCsrf2
    And header Idempotency-Key = 'h30-mail-' + java.util.UUID.randomUUID()
    And request { nuevo_correo: "#(uMail2)", password_actual: "#(uPwd2)" }
    When method put
    Then status 200
    And match response.estado == 'ACTUALIZADO'
    And match response.correo == uMail2
    * def uCsrf3 = responseHeaders['X-CSRF-Token'] ? responseHeaders['X-CSRF-Token'][0] : uCsrf2

    Given path '/api/auth/2fa/iniciar'
    And header X-CSRF-Token = uCsrf3
    And header Idempotency-Key = 'h30-2fa-init-' + java.util.UUID.randomUUID()
    And request { password_actual: "#(uPwd2)" }
    When method post
    Then status 200
    And match response.secret_manual == '#string'
    And match response.otpauth_uri contains 'otpauth://totp/'

    Given path '/api/auth/login'
    And request { correo: 'admin.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def admCsrf2 = response.csrf_token

    Given path '/api/usuarios/' + createdUid + '/reset-2fa'
    And header X-CSRF-Token = admCsrf2
    And header Idempotency-Key = 'h30-reset2fa-' + java.util.UUID.randomUUID()
    And request { password_actual: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    And match response.mensaje contains 'restablecida'

  @tier2 @hito30
  Scenario: 85. Reto 2FA inválido devuelve 401 y PRESIDENTE recibe 403 al intentar resetear 2FA de cuenta ADMINISTRADOR
    Given path '/api/auth/login/2fa'
    And request { challenge_id: 'challenge-inexistente-1234567890', codigo: '123456' }
    When method post
    Then status 401

    Given path '/api/auth/login'
    And request { correo: 'admin.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200

    Given path '/api/auth/me'
    When method get
    Then status 200
    * def adminId = response.id

    Given path '/api/auth/login'
    And request { correo: 'presidente.bootstrap@condominio.test', password: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 200
    * def presCsrf = response.csrf_token

    Given path '/api/usuarios/' + adminId + '/reset-2fa'
    And header X-CSRF-Token = presCsrf
    And header Idempotency-Key = 'h30-deny-adm-' + java.util.UUID.randomUUID()
    And request { password_actual: 'fake-qa-bootstrap-123456!' }
    When method post
    Then status 403
