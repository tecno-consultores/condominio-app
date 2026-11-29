# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Condominio App Contributors

@parallel=false
Feature: Cobertura Funcional BDD UI Fase 8 — Recuperación de Clave, Multi-Inmueble, Estacionamientos/Maleteros, PDF/SMTP, QR/Cámara y WebSocket Tiempo Real (Hitos 24, 25 y 26)

  Background:
    * def cdpUrl = karate.properties['CHROME_CDP_URL'] || java.lang.System.getenv('CHROME_CDP_URL') || 'http://127.0.0.1:9222'
    * url cdpUrl + '/json/new?about:blank'
    * method put
    * status 200
    * configure driver = { type: 'chrome', start: false, host: '127.0.0.1', port: 9222 }
    * def envBaseUrl = java.lang.System.getenv('UI_BASE_URL')
    * def baseUrl = karate.properties['UI_BASE_URL'] || envBaseUrl || 'http://ui-prod:80'

  # ==============================================================================
  # F1: /recuperar-clave — Solicitud de recuperación de contraseña (1 T1, 1 T2)
  # ==============================================================================

  @tier1 @f1
  Scenario: 1. [F1-T1] El residente solicita recuperación de contraseña en /recuperar-clave y recibe confirmación uniforme
    Given driver baseUrl + '/recuperar-clave'
    And waitFor('#form-forgot-password')
    And waitFor('#input-forgot-email')
    When input('#input-forgot-email', 'propietario@condominio.test')
    And click('#btn-forgot-submit')
    Then waitFor('#forgot-success-banner')
    And match text('#forgot-success-banner') contains 'correo'

  @tier2 @f1
  Scenario: 2. [F1-T2] Correo vacío o inválido muestra error de validación y correo inexistente mantiene respuesta anti-enumeración
    Given driver baseUrl + '/recuperar-clave'
    And waitFor('#form-forgot-password')
    When input('#input-forgot-email', 'correo-invalido')
    And click('#btn-forgot-submit')
    Then waitFor('#forgot-error-banner')
    When script("(() => { const el = document.querySelector('#input-forgot-email'); if (el) { el.value = ''; el.dispatchEvent(new Event('input', { bubbles: true })); } })()")
    And input('#input-forgot-email', 'no-existe-fase8@condominio.test')
    And click('#btn-forgot-submit')
    Then waitFor('#forgot-success-banner')
    And match text('#forgot-success-banner') contains 'Si el correo'

  # ==============================================================================
  # F2: /recuperar-clave — Restablecimiento con token de un solo uso (1 T1, 1 T2)
  # ==============================================================================

  @tier1 @f2
  Scenario: 3. [F2-T1] Solicitud y restablecimiento de contraseña con token único válido en /recuperar-clave muestra confirmación exitosa
    Given driver baseUrl + '/recuperar-clave'
    And waitFor('#form-forgot-password')
    When input('#input-forgot-email', 'residente@condominio.test')
    And click('#btn-forgot-submit')
    Then waitFor('#forgot-success-banner')
    And waitFor('#form-reset-password')
    And waitFor('#input-reset-token')
    And waitFor('#input-reset-password')
    When input('#input-reset-token', 'fake-qa-reset-token-f2-123456')
    And input('#input-reset-password', 'ClaveSeguraNueva2026!')
    And click('#btn-reset-submit')
    Then waitFor('#reset-success-banner')
    And match text('#reset-success-banner') contains 'actualizada'
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'residente@condominio.test', password: 'ClaveSeguraNueva2026!' }
    When method post
    Then status 200
    * def resCsrf = response.csrf_token
    Given path '/api/auth/change-password'
    And header X-CSRF-Token = resCsrf
    And header Idempotency-Key = java.util.UUID.randomUUID() + ''
    And request { password_actual: 'ClaveSeguraNueva2026!', nueva_password: 'Propietario123!' }
    When method post
    Then status 200
    * def rotResCsrf = (karate.response ? karate.response.header('X-CSRF-Token') : null) || (responseCookies && responseCookies.csrf_token ? responseCookies.csrf_token.value : resCsrf)
    Given path '/api/auth/logout'
    And header X-CSRF-Token = rotResCsrf
    When method post
    Then status 200

  @tier2 @f2
  Scenario: 4. [F2-T2] Token expirado o contraseña débil (< 8 caracteres) muestra error en #reset-error-banner sin redirigir
    Given driver baseUrl + '/recuperar-clave'
    And waitFor('#form-reset-password')
    When input('#input-reset-token', 'fake-qa-expired-token-00000000')
    And input('#input-reset-password', 'ClaveSeguraNueva2026!')
    And click('#btn-reset-submit')
    Then waitFor('#reset-error-banner')
    And waitUntil("window.location.pathname === '/recuperar-clave'")
    When script("(() => { for (const s of ['#input-reset-token', '#input-reset-password']) { const el = document.querySelector(s); if (el) { el.value = ''; el.dispatchEvent(new Event('input', { bubbles: true })); } } })()")
    And input('#input-reset-token', 'fake-qa-reset-token-bva-123456')
    And input('#input-reset-password', 'Corta1!')
    And click('#btn-reset-submit')
    Then waitFor('#reset-error-banner')

  # ==============================================================================
  # F3: AdminGhostUsersView — Reset de contraseña temporal por Junta (1 T1, 1 T2)
  # ==============================================================================

  @tier1 @f3
  Scenario: 5. [F3-T1] PRESIDENTE asigna contraseña temporal a residente activo (id 109) desde AdminGhostUsersView sin tocar usuario 501 y restaura credenciales
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'presidente@condominio.test')
    And input('#login-password', 'Presidente123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/usuarios'
    And waitFor('#tab-usuarios-activos')
    And click('#tab-usuarios-activos')
    And waitFor('#btn-temp-reset-109')
    And click('#btn-temp-reset-109')
    And waitFor('#input-temp-password-109, #input-temp-password')
    And input('#input-temp-password-109, #input-temp-password', 'ClaveSeguraTemp123!')
    And waitFor('#btn-confirm-temp-reset-109, #btn-confirm-temp-reset')
    And click('#btn-confirm-temp-reset-109, #btn-confirm-temp-reset')
    Then waitFor('#temp-reset-success-banner')
    And match text('#temp-reset-success-banner') contains 'temporal'
    When click('#tab-usuarios-pendientes')
    Then waitFor('#btn-activate-user-501')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'inquilino@condominio.test', password: 'ClaveSeguraTemp123!' }
    When method post
    Then status 200
    * def inqCsrf = response.csrf_token
    Given path '/api/auth/change-password'
    And header X-CSRF-Token = inqCsrf
    And header Idempotency-Key = java.util.UUID.randomUUID() + ''
    And request { password_actual: 'ClaveSeguraTemp123!', nueva_password: 'ClaveSeguraInquilino123!' }
    When method post
    Then status 200
    * def rotInqCsrf = (karate.response ? karate.response.header('X-CSRF-Token') : null) || (responseCookies && responseCookies.csrf_token ? responseCookies.csrf_token.value : inqCsrf)
    Given path '/api/auth/logout'
    And header X-CSRF-Token = rotInqCsrf
    When method post
    Then status 200

  @tier2 @f3
  Scenario: 6. [F3-T2] PROPIETARIO es bloqueado en /admin/usuarios por RBAC y VICEPRESIDENTE recibe error ante clave temporal débil
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/usuarios'
    Then waitFor('#rbac-notice-banner')
    And waitUntil("window.location.pathname === '/dashboard'")
    And match text('#rbac-notice-banner') contains 'No posee permisos'
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'vicepresidente@condominio.test')
    And input('#login-password', 'Vicepresidente123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/usuarios'
    And waitFor('#tab-usuarios-activos')
    And click('#tab-usuarios-activos')
    And waitFor('#btn-temp-reset-109')
    And click('#btn-temp-reset-109')
    And waitFor('#input-temp-password-109, #input-temp-password')
    And input('#input-temp-password-109, #input-temp-password', '123')
    And waitFor('#btn-confirm-temp-reset-109, #btn-confirm-temp-reset')
    And click('#btn-confirm-temp-reset-109, #btn-confirm-temp-reset')
    Then waitFor('#temp-reset-error-banner')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  # ==============================================================================
  # F4: Login temporal con cambio obligatorio + enlace /login -> /recuperar-clave (1 T1, 1 T2)
  # ==============================================================================

  @tier1 @f4
  Scenario: 7. [F4-T1] Enlace #link-forgot-password navega a /recuperar-clave y login temporal exige rotación antes de /dashboard
    Given driver baseUrl + '/login'
    And waitFor('#link-forgot-password')
    When click('#link-forgot-password')
    Then waitFor('#form-forgot-password')
    And waitUntil("window.location.pathname === '/recuperar-clave'")
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'presidente@condominio.test', password: 'Presidente123!' }
    When method post
    Then status 200
    * def csrfToken = response.csrf_token
    Given path '/api/usuarios/109/reset-password-temporal'
    And header X-CSRF-Token = csrfToken
    And header Idempotency-Key = java.util.UUID.randomUUID() + ''
    And request { password_temporal: 'ClaveSeguraTemp123!' }
    When method post
    Then status 200
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'inquilino@condominio.test')
    And input('#login-password', 'ClaveSeguraTemp123!')
    And click('#btn-login-submit')
    Then waitFor('#input-current-password')
    When input('#input-current-password', 'ClaveSeguraTemp123!')
    And input('#input-new-password', 'ClaveSeguraInquilino123!')
    And click('#btn-change-password-submit')
    Then waitFor('#deuda-card')
    And waitUntil("window.location.pathname === '/dashboard'")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f4
  Scenario: 8. [F4-T2] Usuario con debe_cambiar_password=true queda retenido frente a /dashboard y recibe error si la clave actual es incorrecta
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'presidente@condominio.test', password: 'Presidente123!' }
    When method post
    Then status 200
    * def csrfToken = response.csrf_token
    Given path '/api/usuarios/109/reset-password-temporal'
    And header X-CSRF-Token = csrfToken
    And header Idempotency-Key = java.util.UUID.randomUUID() + ''
    And request { password_temporal: 'ClaveSeguraTemp123!' }
    When method post
    Then status 200
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'inquilino@condominio.test')
    And input('#login-password', 'ClaveSeguraTemp123!')
    And click('#btn-login-submit')
    Then waitFor('#input-current-password')
    When driver baseUrl + '/dashboard'
    Then waitFor('#input-current-password')
    And waitUntil("window.location.pathname !== '/dashboard'")
    When input('#input-current-password', 'PasswordErroneo123!')
    And input('#input-new-password', 'ClaveSeguraInquilino123!')
    And click('#btn-change-password-submit')
    Then waitFor('#change-password-error-banner')
    When script("(() => { const el = document.querySelector('#input-current-password'); if (el) { el.value = ''; el.dispatchEvent(new Event('input', { bubbles: true })); } })()")
    And input('#input-current-password', 'ClaveSeguraTemp123!')
    And click('#btn-change-password-submit')
    Then waitFor('#deuda-card')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  # ==============================================================================
  # F5: Selector Multi-Inmueble Global en AppShellLayout/SidebarNav (2 T1, 2 T2)
  # ==============================================================================

  @tier1 @f5
  Scenario: 9. [F5-T1] PROPIETARIO cambia de unidad activa A-101 a A-102 en selector global, refresca DashboardView y restaura A-101
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    And waitFor('#active-unit-badge')
    And match text('#active-unit-badge') contains 'A-101'
    When waitUntil("(() => { const apply = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; }; const d = document.querySelector('#desktop-unit-selector, #desktop-sidebar select[aria-label*=\"unidad\" i], #select-active-unit'); if (d && d.getBoundingClientRect().width > 0) return apply(d, '2'); const drawer = document.querySelector('#mobile-nav-drawer'); if (!drawer) { const btn = document.querySelector('#btn-mobile-menu'); if (btn && !window.__p8MobileMenuClicked) { window.__p8MobileMenuClicked = true; btn.click(); } return false; } const m = document.querySelector('#mobile-unit-selector, #mobile-nav-drawer select[aria-label*=\"unidad\" i], #drawer-select-active-unit'); if (!m) return false; delete window.__p8MobileMenuClicked; return apply(m, '2'); })()")
    Then waitUntil("document.querySelector('#active-unit-badge')?.textContent?.includes('A-102') === true")
    And waitFor('#deuda-card')
    When waitUntil("(() => { const apply = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; }; const d = document.querySelector('#desktop-unit-selector, #desktop-sidebar select[aria-label*=\"unidad\" i], #select-active-unit'); if (d && d.getBoundingClientRect().width > 0) return apply(d, '1'); const drawer = document.querySelector('#mobile-nav-drawer'); if (!drawer) { const btn = document.querySelector('#btn-mobile-menu'); if (btn && !window.__p8MobileMenuClicked) { window.__p8MobileMenuClicked = true; btn.click(); } return false; } const m = document.querySelector('#mobile-unit-selector, #mobile-nav-drawer select[aria-label*=\"unidad\" i], #drawer-select-active-unit'); if (!m) return false; delete window.__p8MobileMenuClicked; return apply(m, '1'); })()")
    Then waitUntil("document.querySelector('#active-unit-badge')?.textContent?.includes('A-101') === true")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier1 @f5
  Scenario: 10. [F5-T1] Cambio de unidad activa a A-102 sincroniza unidad preseleccionada en Pases QR y Solvencia y restaura A-101
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When waitUntil("(() => { const apply = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; }; const d = document.querySelector('#desktop-unit-selector, #desktop-sidebar select[aria-label*=\"unidad\" i], #select-active-unit'); if (d && d.getBoundingClientRect().width > 0) return apply(d, '2'); const drawer = document.querySelector('#mobile-nav-drawer'); if (!drawer) { const btn = document.querySelector('#btn-mobile-menu'); if (btn && !window.__p8MobileMenuClicked) { window.__p8MobileMenuClicked = true; btn.click(); } return false; } const m = document.querySelector('#mobile-unit-selector, #mobile-nav-drawer select[aria-label*=\"unidad\" i], #drawer-select-active-unit'); if (!m) return false; delete window.__p8MobileMenuClicked; return apply(m, '2'); })()")
    Then waitUntil("document.querySelector('#active-unit-badge')?.textContent?.includes('A-102') === true")
    When driver baseUrl + '/accesos/pases'
    And waitFor('#input-pase-unidad')
    Then waitUntil("document.querySelector('#input-pase-unidad')?.value === '2'")
    When driver baseUrl + '/finanzas/solvencia'
    And waitFor('#input-solvencia-unidad-id')
    Then waitUntil("document.querySelector('#input-solvencia-unidad-id')?.value === '2'")
    When waitUntil("(() => { const apply = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; }; const d = document.querySelector('#desktop-unit-selector, #desktop-sidebar select[aria-label*=\"unidad\" i], #select-active-unit'); if (d && d.getBoundingClientRect().width > 0) return apply(d, '1'); const drawer = document.querySelector('#mobile-nav-drawer'); if (!drawer) { const btn = document.querySelector('#btn-mobile-menu'); if (btn && !window.__p8MobileMenuClicked) { window.__p8MobileMenuClicked = true; btn.click(); } return false; } const m = document.querySelector('#mobile-unit-selector, #mobile-nav-drawer select[aria-label*=\"unidad\" i], #drawer-select-active-unit'); if (!m) return false; delete window.__p8MobileMenuClicked; return apply(m, '1'); })()")
    Then waitUntil("document.querySelector('#active-unit-badge')?.textContent?.includes('A-101') === true")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f5
  Scenario: 11. [F5-T2] Usuario sin contrato vigente sobre otra unidad recibe rechazo 403 al intentar cambiar unidad activa
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'conserje@condominio.test', password: 'Conserje123!' }
    When method post
    Then status 200
    * def csrfToken = response.csrf_token
    Given path '/api/auth/unidad-activa'
    And header X-CSRF-Token = csrfToken
    And header Idempotency-Key = java.util.UUID.randomUUID() + ''
    And request { unidad_id: 2 }
    When method put
    Then status 403
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'conserje@condominio.test')
    And input('#login-password', 'Conserje123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    And match script("document.querySelectorAll('#desktop-unit-selector option, #select-active-unit option').length <= 1") == true
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f5
  Scenario: 12. [F5-T2] Error de red o servidor al cambiar unidad activa muestra alerta degradada sin romper el AppShell
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    And waitFor('#active-unit-badge')
    When script("window.__origFetchP8 = window.fetch; window.fetch = (u, opts) => String(u).includes('/api/auth/unidad-activa') ? Promise.resolve(new Response(JSON.stringify({ detail: 'Fallo simulado de cambio de unidad' }), { status: 500, headers: { 'Content-Type': 'application/json' } })) : window.__origFetchP8(u, opts);")
    And waitUntil("(() => { const apply = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; }; const d = document.querySelector('#desktop-unit-selector, #desktop-sidebar select[aria-label*=\"unidad\" i], #select-active-unit'); if (d && d.getBoundingClientRect().width > 0) return apply(d, '2'); const drawer = document.querySelector('#mobile-nav-drawer'); if (!drawer) { const btn = document.querySelector('#btn-mobile-menu'); if (btn && !window.__p8MobileMenuClicked) { window.__p8MobileMenuClicked = true; btn.click(); } return false; } const m = document.querySelector('#mobile-unit-selector, #mobile-nav-drawer select[aria-label*=\"unidad\" i], #drawer-select-active-unit'); if (!m) return false; delete window.__p8MobileMenuClicked; return apply(m, '2'); })()")
    Then waitUntil("Boolean(document.querySelector('#stale-data-banner, #dashboard-error-banner, #active-unit-error-banner'))")
    And waitFor('#app-shell')
    When script("if (window.__origFetchP8) { window.fetch = window.__origFetchP8; delete window.__origFetchP8; }")
    And match text('#active-unit-badge') contains 'A-101'
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  # ==============================================================================
  # F6: Estacionamientos y Maleteros CRUD en AdminStructureView + Finanzas (2 T1, 2 T2)
  # ==============================================================================

  @tier1 @f6
  Scenario: 13. [F6-T1] PRESIDENTE crea puesto E-P8-01 y maletero M-P8-01 vinculados a A-101 en AdminStructureView y los elimina por fila
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'presidente@condominio.test')
    And input('#login-password', 'Presidente123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/estructura'
    And waitFor('#form-generar-estructura')
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /estacionamiento/i.test(t.textContent || ''))?.click()")
    And waitFor('#input-estacionamiento-codigo')
    And input('#input-estacionamiento-codigo', 'E-P8-01')
    And input('#input-estacionamiento-ubicacion', 'Sótano 1')
    And select('#select-estacionamiento-unidad', '1')
    And input('#input-estacionamiento-alicuota', '0.5000')
    And input('#input-estacionamiento-tarifa', '12.00')
    And click('#btn-submit-estacionamiento')
    Then waitFor('#estructura-success-banner')
    And waitUntil("document.querySelector('#estacionamientos-list')?.textContent?.includes('E-P8-01') === true")
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /maletero/i.test(t.textContent || ''))?.click()")
    When waitFor('#input-maletero-codigo')
    And input('#input-maletero-codigo', 'M-P8-01')
    And input('#input-maletero-ubicacion', 'Nivel Mezanina')
    And select('#select-maletero-unidad', '1')
    And input('#input-maletero-alicuota', '0.2500')
    And input('#input-maletero-tarifa', '6.00')
    And click('#btn-submit-maletero')
    Then waitFor('#estructura-success-banner')
    And waitUntil("document.querySelector('#maleteros-list')?.textContent?.includes('M-P8-01') === true")
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /estacionamiento/i.test(t.textContent || ''))?.click()")
    When waitFor('#estacionamientos-list')
    * def delParkingP801 = script("(() => { const sel = '[id^=\"btn-delete-estacionamiento-\"], [data-testid^=\"delete-estacionamiento-\"], [id^=\"btn-delete-parking-\"]'; const list = document.querySelector('#estacionamientos-list') || document; const btn = Array.from(list.querySelectorAll(sel)).find((b) => { let c = b.parentElement; while (c && c !== list && c.querySelectorAll(sel).length === 1) { if (c.textContent && c.textContent.includes('E-P8-01')) return true; c = c.parentElement; } return false; }); if (!btn) return false; btn.click(); return true; })()")
    And match delParkingP801 == true
    Then waitUntil("!document.querySelector('#estacionamientos-list')?.textContent?.includes('E-P8-01')")
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /maletero/i.test(t.textContent || ''))?.click()")
    When waitFor('#maleteros-list')
    * def delStorageP801 = script("(() => { const sel = '[id^=\"btn-delete-maletero-\"], [data-testid^=\"delete-maletero-\"], [id^=\"btn-delete-storage-\"]'; const list = document.querySelector('#maleteros-list') || document; const btn = Array.from(list.querySelectorAll(sel)).find((b) => { let c = b.parentElement; while (c && c !== list && c.querySelectorAll(sel).length === 1) { if (c.textContent && c.textContent.includes('M-P8-01')) return true; c = c.parentElement; } return false; }); if (!btn) return false; btn.click(); return true; })()")
    And match delStorageP801 == true
    Then waitUntil("!document.querySelector('#maleteros-list')?.textContent?.includes('M-P8-01')")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier1 @f6
  Scenario: 14. [F6-T1] Estacionamiento E-P8-02 y maletero M-P8-02 propios se reflejan en ReceiptBreakdownModal y SolvencyCertificateView y se eliminan por fila
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'presidente@condominio.test')
    And input('#login-password', 'Presidente123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/estructura'
    And waitFor('#form-generar-estructura')
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /estacionamiento/i.test(t.textContent || ''))?.click()")
    And waitFor('#input-estacionamiento-codigo')
    And input('#input-estacionamiento-codigo', 'E-P8-02')
    And input('#input-estacionamiento-ubicacion', 'Sótano 1')
    And select('#select-estacionamiento-unidad', '1')
    And input('#input-estacionamiento-alicuota', '0.5000')
    And input('#input-estacionamiento-tarifa', '12.00')
    And click('#btn-submit-estacionamiento')
    Then waitFor('#estructura-success-banner')
    And waitUntil("document.querySelector('#estacionamientos-list')?.textContent?.includes('E-P8-02') === true")
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /maletero/i.test(t.textContent || ''))?.click()")
    When waitFor('#input-maletero-codigo')
    And input('#input-maletero-codigo', 'M-P8-02')
    And input('#input-maletero-ubicacion', 'Nivel Mezanina')
    And select('#select-maletero-unidad', '1')
    And input('#input-maletero-alicuota', '0.2500')
    And input('#input-maletero-tarifa', '6.00')
    And click('#btn-submit-maletero')
    Then waitFor('#estructura-success-banner')
    And waitUntil("document.querySelector('#maleteros-list')?.textContent?.includes('M-P8-02') === true")
    When driver baseUrl + '/tesoreria/facturacion'
    And waitFor('#btn-inspect-recibo-1')
    And click('#btn-inspect-recibo-1')
    Then waitFor('#modal-recibo-desglose')
    And waitUntil("document.querySelector('#modal-recibo-desglose')?.matches(':modal') === true")
    And waitUntil("document.querySelector('#breakdown-items-list')?.textContent?.includes('E-P8-02') || document.querySelector('#modal-recibo-desglose')?.textContent?.includes('E-P8-02')")
    When click('#btn-close-desglose')
    Then waitUntil("!document.querySelector('#modal-recibo-desglose')")
    When driver baseUrl + '/finanzas/solvencia'
    And waitFor('#btn-emitir-solvencia')
    And select('#input-solvencia-unidad-id', '1')
    And click('#btn-emitir-solvencia')
    Then waitFor('#qr-solvencia-badge')
    And match text('#qr-solvencia-badge') contains 'E-P8-02'
    When driver baseUrl + '/admin/estructura'
    And waitFor('#form-generar-estructura')
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /estacionamiento/i.test(t.textContent || ''))?.click()")
    And waitFor('#estacionamientos-list')
    * def delParkingP802 = script("(() => { const sel = '[id^=\"btn-delete-estacionamiento-\"], [data-testid^=\"delete-estacionamiento-\"], [id^=\"btn-delete-parking-\"]'; const list = document.querySelector('#estacionamientos-list') || document; const btn = Array.from(list.querySelectorAll(sel)).find((b) => { let c = b.parentElement; while (c && c !== list && c.querySelectorAll(sel).length === 1) { if (c.textContent && c.textContent.includes('E-P8-02')) return true; c = c.parentElement; } return false; }); if (!btn) return false; btn.click(); return true; })()")
    And match delParkingP802 == true
    Then waitUntil("!document.querySelector('#estacionamientos-list')?.textContent?.includes('E-P8-02')")
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /maletero/i.test(t.textContent || ''))?.click()")
    When waitFor('#maleteros-list')
    * def delStorageP802 = script("(() => { const sel = '[id^=\"btn-delete-maletero-\"], [data-testid^=\"delete-maletero-\"], [id^=\"btn-delete-storage-\"]'; const list = document.querySelector('#maleteros-list') || document; const btn = Array.from(list.querySelectorAll(sel)).find((b) => { let c = b.parentElement; while (c && c !== list && c.querySelectorAll(sel).length === 1) { if (c.textContent && c.textContent.includes('M-P8-02')) return true; c = c.parentElement; } return false; }); if (!btn) return false; btn.click(); return true; })()")
    And match delStorageP802 == true
    Then waitUntil("!document.querySelector('#maleteros-list')?.textContent?.includes('M-P8-02')")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f6
  Scenario: 15. [F6-T2] Código vacío o tarifa/alícuota negativa en estacionamientos y maleteros dispara validación sin crear registros
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'presidente@condominio.test')
    And input('#login-password', 'Presidente123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/estructura'
    And waitFor('#form-generar-estructura')
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /estacionamiento/i.test(t.textContent || ''))?.click()")
    And waitFor('#input-estacionamiento-tarifa')
    And input('#input-estacionamiento-tarifa', '-10')
    And click('#btn-submit-estacionamiento')
    Then waitUntil("Boolean(document.querySelector('#estructura-validation-error, #estructura-error-banner'))")
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /maletero/i.test(t.textContent || ''))?.click()")
    When waitFor('#input-maletero-alicuota')
    And input('#input-maletero-alicuota', '-1.5')
    And click('#btn-submit-maletero')
    Then waitUntil("Boolean(document.querySelector('#estructura-validation-error, #estructura-error-banner'))")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f6
  Scenario: 16. [F6-T2] TESORERO y PROPIETARIO son bloqueados por RBAC al intentar acceder a /admin/estructura
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'tesorero@condominio.test')
    And input('#login-password', 'Tesorero123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/estructura'
    Then waitFor('#rbac-notice-banner')
    And waitUntil("window.location.pathname === '/dashboard'")
    And match text('#rbac-notice-banner') contains 'No posee permisos'
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/estructura'
    Then waitFor('#rbac-notice-banner')
    And waitUntil("window.location.pathname === '/dashboard'")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  # ==============================================================================
  # F7: Motor PDF y descarga desde Dashboard, Modal y Solvencia + RBAC (2 T1, 2 T2)
  # ==============================================================================

  @tier1 @f7
  Scenario: 17. [F7-T1] Descarga de recibo PDF PRELIMINAR desde DashboardView y ReceiptBreakdownModal con verificación binaria %PDF-
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    And waitFor('#btn-descargar-recibo-pdf, [id^=btn-descargar-recibo-pdf-]')
    When script("window.__dashPdfStatus17 = 0; window.__origFetchPdf17 = window.fetch; window.fetch = async (u, o) => { const r = await window.__origFetchPdf17(u, o); if (String(u).includes('/api/finanzas/recibos/') && String(u).includes('/pdf')) window.__dashPdfStatus17 = r.status; return r; };")
    And click('#btn-descargar-recibo-pdf, [id^=btn-descargar-recibo-pdf-]')
    Then waitUntil("window.__dashPdfStatus17 === 200 || Boolean(document.querySelector('#pdf-action-feedback'))")
    And match script("!document.querySelector('#dashboard-error-banner')") == true
    When script("if (window.__origFetchPdf17) { window.fetch = window.__origFetchPdf17; delete window.__origFetchPdf17; }")
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'propietario@condominio.test', password: 'Propietario123!' }
    When method post
    Then status 200
    Given path '/api/finanzas/recibos/1/pdf'
    When method get
    Then status 200
    And match header Content-Type contains 'application/pdf'
    And match header Content-Disposition contains 'attachment'
    * def pdfHeader = new java.lang.String(responseBytes, 'ISO-8859-1')
    * assert pdfHeader.startsWith('%PDF-')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'presidente@condominio.test')
    And input('#login-password', 'Presidente123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/tesoreria/facturacion'
    And waitFor('#btn-inspect-recibo-1')
    And click('#btn-inspect-recibo-1')
    Then waitFor('#modal-recibo-desglose')
    And waitFor('#modal-recibo-desglose [id^=btn-descargar-recibo-pdf]')
    When script("window.__modalPdfStatus17 = 0; window.__origFetchModalPdf17 = window.fetch; window.fetch = async (u, o) => { const r = await window.__origFetchModalPdf17(u, o); if (String(u).includes('/api/finanzas/recibos/') && String(u).includes('/pdf')) window.__modalPdfStatus17 = r.status; return r; };")
    And click('#modal-recibo-desglose [id^=btn-descargar-recibo-pdf]')
    Then waitUntil("window.__modalPdfStatus17 === 200 || Boolean(document.querySelector('#pdf-action-feedback'))")
    And match script("!document.querySelector('#billing-error-banner') && !document.querySelector('#dashboard-error-banner')") == true
    When script("if (window.__origFetchModalPdf17) { window.fetch = window.__origFetchModalPdf17; delete window.__origFetchModalPdf17; }")
    And click('#btn-close-desglose')
    Then waitUntil("!document.querySelector('#modal-recibo-desglose')")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier1 @f7
  Scenario: 18. [F7-T1] PROPIETARIO emite certificado de solvencia y descarga su PDF firmado (%PDF-) usando el ID emitido dinámicamente
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/finanzas/solvencia'
    And waitFor('#btn-emitir-solvencia')
    When script("window.__lastSolvCertId = null; window.__lastSolvPdfDone = 0; window.__origFetchSolv18 = window.fetch; window.fetch = async (u, o) => { const r = await window.__origFetchSolv18(u, o); try { const urlStr = String(u).split('?')[0]; const method = (o && o.method ? String(o.method) : 'GET').toUpperCase(); if (method === 'POST' && /\\/api\\/finanzas\\/solvencia\\/\\d+$/.test(urlStr)) { const d = await r.clone().json(); if (d && d.id) window.__lastSolvCertId = d.id; } else if (urlStr.includes('/api/finanzas/solvencia/') && urlStr.includes('/pdf')) { window.__lastSolvPdfDone = r.status; } } catch {} return r; };")
    And click('#btn-emitir-solvencia')
    Then waitFor('#qr-solvencia-badge')
    And waitFor('#btn-descargar-solvencia-pdf')
    * def certId = script("document.querySelector('#qr-solvencia-badge')?.getAttribute('data-cert-id') || window.__lastSolvCertId")
    * match certId != null
    When click('#btn-descargar-solvencia-pdf')
    Then waitUntil("window.__lastSolvPdfDone === 200 || Boolean(document.querySelector('#pdf-action-feedback'))")
    And match script("!document.querySelector('#solvencia-error-banner')") == true
    When script("if (window.__origFetchSolv18) { window.fetch = window.__origFetchSolv18; delete window.__origFetchSolv18; }")
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'propietario@condominio.test', password: 'Propietario123!' }
    When method post
    Then status 200
    Given path '/api/finanzas/solvencia/' + certId + '/pdf'
    When method get
    Then status 200
    And match header Content-Type contains 'application/pdf'
    And match header Content-Disposition contains 'attachment'
    * def solvPdf = new java.lang.String(responseBytes, 'ISO-8859-1')
    * assert solvPdf.startsWith('%PDF-')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f7
  Scenario: 19. [F7-T2] Residente de unidad 2 recibe 403 al solicitar PDF de unidad 1 y UI muestra alerta ante fallo de descarga
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'inquilino@condominio.test', password: 'ClaveSeguraInquilino123!' }
    When method post
    Then status 200
    Given path '/api/finanzas/recibos/1/pdf'
    When method get
    Then status 403
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    And waitFor('#btn-descargar-recibo-pdf, [id^=btn-descargar-recibo-pdf-]')
    When script("window.__origFetchPdf = window.fetch; window.fetch = (u, o) => String(u).includes('/pdf') ? Promise.resolve(new Response(JSON.stringify({ detail: 'Sin permiso para descargar PDF' }), { status: 403, headers: { 'Content-Type': 'application/json' } })) : window.__origFetchPdf(u, o);")
    And click('#btn-descargar-recibo-pdf, [id^=btn-descargar-recibo-pdf-]')
    Then waitFor('#dashboard-error-banner')
    When script("if (window.__origFetchPdf) { window.fetch = window.__origFetchPdf; delete window.__origFetchPdf; }")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f7
  Scenario: 20. [F7-T2] Descarga de PDF sin sesión devuelve 401 y recibo o solvencia inexistente devuelve 404
    Given url baseUrl
    And path '/api/finanzas/recibos/1/pdf'
    When method get
    Then status 401
    Given path '/api/auth/login'
    And request { correo: 'propietario@condominio.test', password: 'Propietario123!' }
    When method post
    Then status 200
    Given path '/api/finanzas/recibos/99999/pdf'
    When method get
    Then status 404
    Given path '/api/finanzas/solvencia/99999/pdf'
    When method get
    Then status 404

  # ==============================================================================
  # F8: Reenvío de PDF por SMTP + Toast/Banner de confirmación (1 T1, 1 T2)
  # ==============================================================================

  @tier1 @f8
  Scenario: 21. [F8-T1] Reenvío SMTP de recibo y solvencia desde UI encola correo y muestra banner de confirmación en español
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    And waitFor('#btn-reenviar-recibo-pdf, [id^=btn-reenviar-recibo-pdf-]')
    When click('#btn-reenviar-recibo-pdf, [id^=btn-reenviar-recibo-pdf-]')
    Then waitUntil("document.querySelector('#pdf-action-feedback')?.textContent?.toLowerCase()?.includes('correo') === true")
    When driver baseUrl + '/finanzas/solvencia'
    And waitFor('#btn-emitir-solvencia')
    And click('#btn-emitir-solvencia')
    Then waitFor('#qr-solvencia-badge')
    And waitFor('#btn-reenviar-solvencia-pdf')
    When click('#btn-reenviar-solvencia-pdf')
    Then waitUntil("document.querySelector('#solvencia-success-banner')?.textContent?.toLowerCase()?.includes('correo') === true")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f8
  Scenario: 22. [F8-T2] Error del servidor SMTP/backend al reenviar PDF muestra #dashboard-error-banner sin romper la vista
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    And waitFor('#btn-reenviar-recibo-pdf, [id^=btn-reenviar-recibo-pdf-]')
    When script("window.__origFetchSmtp = window.fetch; window.fetch = (u, o) => String(u).includes('/reenviar-pdf') ? Promise.resolve(new Response(JSON.stringify({ detail: 'Servicio SMTP no disponible temporalmente' }), { status: 500, headers: { 'Content-Type': 'application/json' } })) : window.__origFetchSmtp(u, o);")
    And click('#btn-reenviar-recibo-pdf, [id^=btn-reenviar-recibo-pdf-]')
    Then waitFor('#dashboard-error-banner')
    And match text('#dashboard-error-banner') contains 'SMTP'
    When script("if (window.__origFetchSmtp) { window.fetch = window.__origFetchSmtp; delete window.__origFetchSmtp; }")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  # ==============================================================================
  # F9: QR local SVG/Canvas, Impresión/Descarga, Escáner Cámara y Fallback + camera=(self) (3 T1, 3 T2)
  # ==============================================================================

  @tier1 @f9
  Scenario: 23. [F9-T1] VisitorPassesView renderiza gráfico QR local SVG/Canvas con controles de descarga e impresión por pase
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/accesos/pases'
    And waitFor('#form-crear-pase-qr')
    And input('#input-pase-nombre', 'Visitante QR Grafico')
    And input('#input-pase-cedula', 'V-20111222')
    And click('#btn-submit-pase-qr')
    Then waitFor('#passes-success-banner')
    And waitUntil("(() => { const c = Array.from(document.querySelectorAll('.pass-card')).find((x) => x.textContent?.includes('Visitante QR Grafico')); return Boolean(c && c.querySelector('svg, canvas')); })()")
    And match script("(() => { const c = Array.from(document.querySelectorAll('.pass-card')).find((x) => x.textContent?.includes('Visitante QR Grafico')); return Boolean(c && c.querySelector('[id^=\"btn-download-qr-\"]')); })()") == true
    And match script("(() => { const c = Array.from(document.querySelectorAll('.pass-card')).find((x) => x.textContent?.includes('Visitante QR Grafico')); return Boolean(c && c.querySelector('[id^=\"btn-print-qr-\"]')); })()") == true
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier1 @f9
  Scenario: 24. [F9-T1] SolvencyCertificateView renderiza gráfico QR local SVG/Canvas (#solvency-qr-graphic) y botón de impresión
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/finanzas/solvencia'
    And waitFor('#btn-emitir-solvencia')
    And click('#btn-emitir-solvencia')
    Then waitFor('#qr-solvencia-badge')
    And waitFor('#solvency-qr-graphic')
    And match script("Boolean(document.querySelector('#solvency-qr-graphic svg, #solvency-qr-graphic canvas, svg#solvency-qr-graphic, canvas#solvency-qr-graphic'))") == true
    And waitFor('#btn-print-solvency-qr')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier1 @f9
  Scenario: 25. [F9-T1] Nginx expone Permissions-Policy camera=(self) y CONSERJE valida pase fresco por fallback #input-scan-qr-token sin tocar qr-seed-token-0001
    Given url baseUrl + '/'
    When method get
    Then status 200
    And match header Permissions-Policy contains 'camera=(self)'
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/accesos/pases'
    And waitFor('#form-crear-pase-qr')
    And input('#input-pase-nombre', 'Visitante Garita P8')
    And input('#input-pase-cedula', 'V-20222333')
    And click('#btn-submit-pase-qr')
    Then waitFor('#passes-success-banner')
    And waitUntil("Boolean(Array.from(document.querySelectorAll('.pass-card')).find((c) => c.textContent?.includes('Visitante Garita P8'))?.querySelector('.token-value')?.textContent?.trim())")
    * def freshQrToken = script("Array.from(document.querySelectorAll('.pass-card')).find((c) => c.textContent?.includes('Visitante Garita P8'))?.querySelector('.token-value')?.textContent?.trim()")
    * match freshQrToken != null
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'conserje@condominio.test')
    And input('#login-password', 'Conserje123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/operaciones/garita-qr'
    And waitFor('#form-verificar-qr-garita')
    And input('#input-scan-qr-token', freshQrToken)
    And click('#btn-verify-qr')
    Then waitFor('#qr-scan-success-card')
    And match text('#qr-scan-success-card') contains 'ACCESO AUTORIZADO'
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f9
  Scenario: 26. [F9-T2] Al fallar permiso o hardware de cámara en Chrome headless, GatehouseScannerView muestra aviso y mantiene fallback manual operativo
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'conserje@condominio.test')
    And input('#login-password', 'Conserje123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/operaciones/garita-qr'
    And waitFor('#btn-start-camera-qr')
    And click('#btn-start-camera-qr')
    Then waitFor('#scanner-camera-error')
    And waitFor('#input-scan-qr-token')
    And waitFor('#btn-verify-qr')
    And match script("!document.querySelector('#input-scan-qr-token').disabled && !document.querySelector('#btn-verify-qr').disabled") == true
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f9
  Scenario: 27. [F9-T2] Token QR inválido y re-escaneo Anti-Replay de pase único son rechazados con #qr-scan-error-alert
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/accesos/pases'
    And waitFor('#form-crear-pase-qr')
    And input('#input-pase-nombre', 'Visitante Replay P8')
    And input('#input-pase-cedula', 'V-20333444')
    And click('#btn-submit-pase-qr')
    Then waitFor('#passes-success-banner')
    And waitUntil("Boolean(Array.from(document.querySelectorAll('.pass-card')).find((c) => c.textContent?.includes('Visitante Replay P8'))?.querySelector('.token-value')?.textContent?.trim())")
    * def replayToken = script("Array.from(document.querySelectorAll('.pass-card')).find((c) => c.textContent?.includes('Visitante Replay P8'))?.querySelector('.token-value')?.textContent?.trim()")
    * match replayToken != null
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'conserje@condominio.test')
    And input('#login-password', 'Conserje123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/operaciones/garita-qr'
    And waitFor('#input-scan-qr-token')
    And input('#input-scan-qr-token', 'fake-qa-invalid-qr-00000000')
    And click('#btn-verify-qr')
    Then waitFor('#qr-scan-error-alert')
    And match text('#qr-scan-error-alert') contains 'Acceso Denegado'
    When script("(() => { const el = document.querySelector('#input-scan-qr-token'); if (el) { el.value = ''; el.dispatchEvent(new Event('input', { bubbles: true })); } })()")
    And input('#input-scan-qr-token', replayToken)
    And click('#btn-verify-qr')
    Then waitFor('#qr-scan-success-card')
    When script("(() => { const el = document.querySelector('#input-scan-qr-token'); if (el) { el.value = ''; el.dispatchEvent(new Event('input', { bubbles: true })); } })()")
    And input('#input-scan-qr-token', replayToken)
    And click('#btn-verify-qr')
    Then waitFor('#qr-scan-error-alert')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f9
  Scenario: 28. [F9-T2] PROPIETARIO sin rol de garita es bloqueado al acceder a /operaciones/garita-qr
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/operaciones/garita-qr'
    Then waitUntil("Boolean(document.querySelector('#scanner-rbac-warning') || document.querySelector('#rbac-notice-banner'))")
    And match script("!document.querySelector('#form-verificar-qr-garita')") == true
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  # ==============================================================================
  # F10: Notificaciones en Vivo por WebSocket (/ws/notificaciones) (1 T1, 1 T2)
  # ==============================================================================

  @tier1 @f10
  Scenario: 29. [F10-T1] Sesión autenticada recibe notificación en vivo por WebSocket en toast al publicarse un comunicado
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    And waitFor('#ws-connection-badge')
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'presidente@condominio.test', password: 'Presidente123!' }
    When method post
    Then status 200
    * def csrfToken = response.csrf_token
    Given path '/api/comunicados'
    And header X-CSRF-Token = csrfToken
    And header Idempotency-Key = java.util.UUID.randomUUID() + ''
    And request { titulo: 'Aviso WS Tiempo Real', contenido: 'Prueba live PubSub fase 8', activo: true }
    When method post
    Then status 201
    And waitUntil("(() => { const el = document.querySelector('#realtime-toast-banner, [data-testid=\"ws-notification-toast\"], .ws-notification-toast'); return Boolean(el && (el.textContent || '').includes('Aviso WS Tiempo Real')); })()")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f10
  Scenario: 30. [F10-T2] Handshake WebSocket sin sesión es rechazado y la UI no renderiza notificaciones no autenticadas
    Given driver baseUrl + '/login'
    And waitFor('#login-form')
    When script("window.__wsUnauthState = 'pending'; const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'; const ws = new WebSocket(proto + '//' + location.host + '/ws/notificaciones'); ws.onopen = () => { window.__wsUnauthState = 'opened'; ws.close(); }; ws.onerror = () => { window.__wsUnauthState = 'rejected'; }; ws.onclose = (e) => { if (window.__wsUnauthState !== 'opened') window.__wsUnauthState = 'closed_' + e.code; };")
    Then waitUntil("window.__wsUnauthState !== 'pending'")
    * def wsUnauthNotOpened = script("window.__wsUnauthState !== 'opened'")
    And match wsUnauthNotOpened == true
    And match script("!document.querySelector('#realtime-toast-banner, [data-testid=\"ws-notification-toast\"], .ws-notification-toast')") == true

  # ==============================================================================
  # F11: Resiliencia useRealtimeNotifications + useDualRefresh (1 T1, 1 T2)
  # ==============================================================================

  @tier1 @f11
  Scenario: 31. [F11-T1] Ante desconexión real de WebSocket, #ws-connection-badge degrada a modo polling/desconectado y #btn-dual-refresh actualiza DashboardView
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When script("window.__p8TrackedWs = []; window.__p8BlockWs = false; window.__OrigWsP8 = window.WebSocket; window.WebSocket = function(url, protocols) { if (window.__p8BlockWs) { const closeListeners = []; const f = { readyState: 3, close() {}, send() {}, addEventListener(type, fn) { if (type === 'close' && typeof fn === 'function' && !closeListeners.includes(fn)) closeListeners.push(fn); }, removeEventListener(type, fn) { if (type === 'close') { const i = closeListeners.indexOf(fn); if (i >= 0) closeListeners.splice(i, 1); } } }; setTimeout(() => { const evt = { code: 1006, reason: 'offline' }; if (typeof f.onclose === 'function') f.onclose(evt); closeListeners.slice().forEach((fn) => fn(evt)); }, 10); return f; } const ws = protocols !== undefined ? new window.__OrigWsP8(url, protocols) : new window.__OrigWsP8(url); window.__p8TrackedWs.push(ws); return ws; }; window.WebSocket.CONNECTING = window.__OrigWsP8.CONNECTING; window.WebSocket.OPEN = window.__OrigWsP8.OPEN; window.WebSocket.CLOSING = window.__OrigWsP8.CLOSING; window.WebSocket.CLOSED = window.__OrigWsP8.CLOSED; window.WebSocket.prototype = window.__OrigWsP8.prototype; true;")
    And input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    And waitFor('#ws-connection-badge')
    And waitFor('#btn-dual-refresh')
    When script("window.__p8BlockWs = true; (window.__p8TrackedWs || []).forEach((w) => { try { w.close(3000, 'simulated-disconnect'); } catch {} }); window.dispatchEvent(new Event('offline'));")
    Then waitUntil("(() => { const b = document.querySelector('#ws-connection-badge'); if (!b) return false; const t = (b.textContent || '').toLowerCase(); const s = (b.getAttribute('data-state') || '').toLowerCase(); return t.includes('polling') || t.includes('desconect') || t.includes('reconect') || t.includes('offline') || s === 'polling' || s === 'disconnected' || s === 'reconnecting'; })()")
    When script("window.__refreshCount31 = 0; window.__origFetchRef31 = window.fetch; window.fetch = async (u, o) => { const r = await window.__origFetchRef31(u, o); if (String(u).includes('/api/finanzas/resumen')) window.__refreshCount31 += 1; return r; };")
    And click('#btn-dual-refresh')
    Then waitUntil("window.__refreshCount31 >= 1 && !document.querySelector('#btn-dual-refresh').disabled")
    And waitFor('#deuda-card')
    And match script("!document.querySelector('#dashboard-error-banner')") == true
    When script("if (window.__origFetchRef31) { window.fetch = window.__origFetchRef31; delete window.__origFetchRef31; } if (window.__OrigWsP8) { window.WebSocket = window.__OrigWsP8; delete window.__OrigWsP8; } delete window.__p8BlockWs; delete window.__p8TrackedWs; window.dispatchEvent(new Event('online'));")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @f11
  Scenario: 32. [F11-T2] Cierre manual de #btn-dismiss-realtime-toast y doble clic rápido en #btn-dual-refresh completan ciclo sin errores duplicados
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'presidente@condominio.test', password: 'Presidente123!' }
    When method post
    Then status 200
    * def csrfToken = response.csrf_token
    Given path '/api/comunicados'
    And header X-CSRF-Token = csrfToken
    And header Idempotency-Key = java.util.UUID.randomUUID() + ''
    And request { titulo: 'Aviso Descartable WS', contenido: 'Prueba cierre de toast', activo: true }
    When method post
    Then status 201
    And waitFor('#realtime-toast-banner, [data-testid=ws-notification-toast], .ws-notification-toast')
    When click('#btn-dismiss-realtime-toast, [data-testid=btn-dismiss-ws-toast]')
    Then waitUntil("!document.querySelector('#realtime-toast-banner, [data-testid=\"ws-notification-toast\"], .ws-notification-toast')")
    When script("window.__refreshCount32 = 0; window.__origFetchRef32 = window.fetch; window.fetch = async (u, o) => { const r = await window.__origFetchRef32(u, o); if (String(u).includes('/api/finanzas/resumen')) window.__refreshCount32 += 1; return r; }; document.querySelector('#btn-dual-refresh')?.click(); document.querySelector('#btn-dual-refresh')?.click();")
    Then waitUntil("window.__refreshCount32 >= 1 && !document.querySelector('#btn-dual-refresh').disabled")
    And match script("!document.querySelector('#dashboard-error-banner')") == true
    When script("if (window.__origFetchRef32) { window.fetch = window.__origFetchRef32; delete window.__origFetchRef32; }")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  # ==============================================================================
  # Tier 3: Combinaciones Pairwise UI Cross-Feature (4 Escenarios)
  # ==============================================================================

  @tier3 @f1 @f2 @f4
  Scenario: 33. [T3-Pairwise F1+F2+F4] Enlace desde /login -> solicitud en /recuperar-clave -> restablecimiento con token único -> acceso autenticado
    Given driver baseUrl + '/login'
    And waitFor('#link-forgot-password')
    When click('#link-forgot-password')
    Then waitFor('#form-forgot-password')
    When input('#input-forgot-email', 'inquilino@condominio.test')
    And click('#btn-forgot-submit')
    Then waitFor('#forgot-success-banner')
    When input('#input-reset-token', 'fake-qa-reset-token-t3-123456')
    And input('#input-reset-password', 'ClaveSeguraInquilino123!')
    And click('#btn-reset-submit')
    Then waitFor('#reset-success-banner')
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'inquilino@condominio.test')
    And input('#login-password', 'ClaveSeguraInquilino123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    And waitUntil("window.location.pathname === '/dashboard'")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier3 @f5 @f6 @f7
  Scenario: 34. [T3-Pairwise F5+F6+F7] PRESIDENTE crea puesto E-P8-T3 en A-102 -> PROPIETARIO cambia a A-102, descarga recibo PDF y restaura A-101
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'presidente@condominio.test')
    And input('#login-password', 'Presidente123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/estructura'
    And waitFor('#form-generar-estructura')
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /estacionamiento/i.test(t.textContent || ''))?.click()")
    And waitFor('#input-estacionamiento-codigo')
    And input('#input-estacionamiento-codigo', 'E-P8-T3')
    And input('#input-estacionamiento-ubicacion', 'Sótano 2')
    And select('#select-estacionamiento-unidad', '2')
    And input('#input-estacionamiento-tarifa', '15.00')
    And click('#btn-submit-estacionamiento')
    Then waitFor('#estructura-success-banner')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When waitUntil("(() => { const apply = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; }; const d = document.querySelector('#desktop-unit-selector, #desktop-sidebar select[aria-label*=\"unidad\" i], #select-active-unit'); if (d && d.getBoundingClientRect().width > 0) return apply(d, '2'); const drawer = document.querySelector('#mobile-nav-drawer'); if (!drawer) { const btn = document.querySelector('#btn-mobile-menu'); if (btn && !window.__p8MobileMenuClicked) { window.__p8MobileMenuClicked = true; btn.click(); } return false; } const m = document.querySelector('#mobile-unit-selector, #mobile-nav-drawer select[aria-label*=\"unidad\" i], #drawer-select-active-unit'); if (!m) return false; delete window.__p8MobileMenuClicked; return apply(m, '2'); })()")
    Then waitUntil("document.querySelector('#active-unit-badge')?.textContent?.includes('A-102') === true")
    And waitFor('#btn-descargar-recibo-pdf, [id^=btn-descargar-recibo-pdf-]')
    When script("window.__t3PdfStatus34 = 0; window.__origFetchT3Pdf34 = window.fetch; window.fetch = async (u, o) => { const r = await window.__origFetchT3Pdf34(u, o); if (String(u).includes('/api/finanzas/recibos/') && String(u).includes('/pdf')) window.__t3PdfStatus34 = r.status; return r; };")
    And click('#btn-descargar-recibo-pdf, [id^=btn-descargar-recibo-pdf-]')
    Then waitUntil("window.__t3PdfStatus34 === 200 || Boolean(document.querySelector('#pdf-action-feedback'))")
    When script("if (window.__origFetchT3Pdf34) { window.fetch = window.__origFetchT3Pdf34; delete window.__origFetchT3Pdf34; }")
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'propietario@condominio.test', password: 'Propietario123!' }
    When method post
    Then status 200
    Given path '/api/finanzas/recibos/2/pdf'
    When method get
    Then status 200
    And match header Content-Type contains 'application/pdf'
    When waitUntil("(() => { const apply = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; }; const d = document.querySelector('#desktop-unit-selector, #desktop-sidebar select[aria-label*=\"unidad\" i], #select-active-unit'); if (d && d.getBoundingClientRect().width > 0) return apply(d, '1'); const drawer = document.querySelector('#mobile-nav-drawer'); if (!drawer) { const btn = document.querySelector('#btn-mobile-menu'); if (btn && !window.__p8MobileMenuClicked) { window.__p8MobileMenuClicked = true; btn.click(); } return false; } const m = document.querySelector('#mobile-unit-selector, #mobile-nav-drawer select[aria-label*=\"unidad\" i], #drawer-select-active-unit'); if (!m) return false; delete window.__p8MobileMenuClicked; return apply(m, '1'); })()")
    Then waitUntil("document.querySelector('#active-unit-badge')?.textContent?.includes('A-101') === true")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'presidente@condominio.test')
    And input('#login-password', 'Presidente123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/estructura'
    And waitFor('#form-generar-estructura')
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /estacionamiento/i.test(t.textContent || ''))?.click()")
    And waitFor('#estacionamientos-list')
    * def delParkingP8T3 = script("(() => { const sel = '[id^=\"btn-delete-estacionamiento-\"], [data-testid^=\"delete-estacionamiento-\"], [id^=\"btn-delete-parking-\"]'; const list = document.querySelector('#estacionamientos-list') || document; const btn = Array.from(list.querySelectorAll(sel)).find((b) => { let c = b.parentElement; while (c && c !== list && c.querySelectorAll(sel).length === 1) { if (c.textContent && c.textContent.includes('E-P8-T3')) return true; c = c.parentElement; } return false; }); if (!btn) return false; btn.click(); return true; })()")
    And match delParkingP8T3 == true
    Then waitUntil("!document.querySelector('#estacionamientos-list')?.textContent?.includes('E-P8-T3')")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier3 @f7 @f8 @f9
  Scenario: 35. [T3-Pairwise F7+F8+F9] Solvencia emite QR SVG/Canvas local, descarga PDF y reenvía por SMTP
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/finanzas/solvencia'
    And waitFor('#btn-emitir-solvencia')
    And click('#btn-emitir-solvencia')
    Then waitFor('#qr-solvencia-badge')
    And waitFor('#solvency-qr-graphic')
    And match script("Boolean(document.querySelector('#solvency-qr-graphic svg, #solvency-qr-graphic canvas, svg#solvency-qr-graphic, canvas#solvency-qr-graphic'))") == true
    When script("window.__t3SolvPdfStatus35 = 0; window.__origFetchT3Solv35 = window.fetch; window.fetch = async (u, o) => { const r = await window.__origFetchT3Solv35(u, o); if (String(u).includes('/api/finanzas/solvencia/') && String(u).includes('/pdf')) window.__t3SolvPdfStatus35 = r.status; return r; };")
    And click('#btn-descargar-solvencia-pdf')
    Then waitUntil("window.__t3SolvPdfStatus35 === 200 || Boolean(document.querySelector('#pdf-action-feedback'))")
    When script("if (window.__origFetchT3Solv35) { window.fetch = window.__origFetchT3Solv35; delete window.__origFetchT3Solv35; }")
    And click('#btn-reenviar-solvencia-pdf')
    Then waitUntil("document.querySelector('#solvencia-success-banner')?.textContent?.toLowerCase()?.includes('correo') === true")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier3 @f9 @f10 @f11
  Scenario: 36. [T3-Pairwise F9+F10+F11] Pase QR local -> escaneo CONSERJE por fallback -> refresco dual y alerta WS en vivo para PROPIETARIO
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/accesos/pases'
    And waitFor('#form-crear-pase-qr')
    And input('#input-pase-nombre', 'Visitante T3 Pairwise')
    And input('#input-pase-cedula', 'V-20444555')
    And click('#btn-submit-pase-qr')
    Then waitFor('#passes-success-banner')
    And waitUntil("Boolean(Array.from(document.querySelectorAll('.pass-card')).find((c) => c.textContent?.includes('Visitante T3 Pairwise'))?.querySelector('.token-value')?.textContent?.trim())")
    * def t3QrToken = script("Array.from(document.querySelectorAll('.pass-card')).find((c) => c.textContent?.includes('Visitante T3 Pairwise'))?.querySelector('.token-value')?.textContent?.trim()")
    * match t3QrToken != null
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'conserje@condominio.test')
    And input('#login-password', 'Conserje123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/operaciones/garita-qr'
    And waitFor('#btn-start-camera-qr')
    And click('#btn-start-camera-qr')
    Then waitFor('#scanner-camera-error')
    When input('#input-scan-qr-token', t3QrToken)
    And click('#btn-verify-qr')
    Then waitFor('#qr-scan-success-card')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/accesos/pases'
    And waitFor('#btn-dual-refresh')
    And click('#btn-dual-refresh')
    Then waitUntil("Array.from(document.querySelectorAll('.pass-card')).find((c) => c.textContent?.includes('Visitante T3 Pairwise'))?.textContent?.includes('USADO') === true")
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'conserje@condominio.test', password: 'Conserje123!' }
    When method post
    Then status 200
    * def csrfToken = response.csrf_token
    Given path '/api/paqueteria/registrar'
    And header X-CSRF-Token = csrfToken
    And header Idempotency-Key = java.util.UUID.randomUUID() + ''
    And request { unidad_id: 1, empresa_envio: 'ZOOM', descripcion: 'Paquete T3 WS Vivo' }
    When method post
    Then status 201
    And waitFor('#realtime-toast-banner, [data-testid=ws-notification-toast], .ws-notification-toast')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  # ==============================================================================
  # Tier 4: Flujos Reales PropTech End-to-End en UI (2 Escenarios)
  # ==============================================================================

  @tier4 @f1 @f3 @f4 @f5 @f7 @f8
  Scenario: 37. [T4-RealWorld 1] Residente: recuperación /recuperar-clave -> clave temporal por Junta -> cambio obligatorio -> multi-inmueble -> descarga y reenvío PDF
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'presidente@condominio.test')
    And input('#login-password', 'Presidente123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/usuarios'
    And waitFor('#tab-usuarios-activos')
    And click('#tab-usuarios-activos')
    And waitFor('#btn-temp-reset-109')
    And click('#btn-temp-reset-109')
    And waitFor('#input-temp-password-109, #input-temp-password')
    And input('#input-temp-password-109, #input-temp-password', 'ClaveSeguraTemp123!')
    And waitFor('#btn-confirm-temp-reset-109, #btn-confirm-temp-reset')
    And click('#btn-confirm-temp-reset-109, #btn-confirm-temp-reset')
    Then waitFor('#temp-reset-success-banner')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    And waitFor('#link-forgot-password')
    When click('#link-forgot-password')
    Then waitFor('#form-forgot-password')
    When input('#input-forgot-email', 'inquilino@condominio.test')
    And click('#btn-forgot-submit')
    Then waitFor('#forgot-success-banner')
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'inquilino@condominio.test')
    And input('#login-password', 'ClaveSeguraTemp123!')
    And click('#btn-login-submit')
    Then waitFor('#input-current-password')
    When input('#input-current-password', 'ClaveSeguraTemp123!')
    And input('#input-new-password', 'ClaveSeguraInquilino123!')
    And click('#btn-change-password-submit')
    Then waitFor('#deuda-card')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When waitUntil("(() => { const apply = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; }; const d = document.querySelector('#desktop-unit-selector, #desktop-sidebar select[aria-label*=\"unidad\" i], #select-active-unit'); if (d && d.getBoundingClientRect().width > 0) return apply(d, '2'); const drawer = document.querySelector('#mobile-nav-drawer'); if (!drawer) { const btn = document.querySelector('#btn-mobile-menu'); if (btn && !window.__p8MobileMenuClicked) { window.__p8MobileMenuClicked = true; btn.click(); } return false; } const m = document.querySelector('#mobile-unit-selector, #mobile-nav-drawer select[aria-label*=\"unidad\" i], #drawer-select-active-unit'); if (!m) return false; delete window.__p8MobileMenuClicked; return apply(m, '2'); })()")
    Then waitUntil("document.querySelector('#active-unit-badge')?.textContent?.includes('A-102') === true")
    When waitFor('#btn-descargar-recibo-pdf, [id^=btn-descargar-recibo-pdf-]')
    And script("window.__t4PdfStatus37 = 0; window.__origFetchT4Pdf37 = window.fetch; window.fetch = async (u, o) => { const r = await window.__origFetchT4Pdf37(u, o); if (String(u).includes('/api/finanzas/recibos/') && String(u).includes('/pdf')) window.__t4PdfStatus37 = r.status; return r; };")
    And click('#btn-descargar-recibo-pdf, [id^=btn-descargar-recibo-pdf-]')
    Then waitUntil("window.__t4PdfStatus37 === 200 || Boolean(document.querySelector('#pdf-action-feedback'))")
    When script("if (window.__origFetchT4Pdf37) { window.fetch = window.__origFetchT4Pdf37; delete window.__origFetchT4Pdf37; }")
    And click('#btn-reenviar-recibo-pdf, [id^=btn-reenviar-recibo-pdf-]')
    Then waitUntil("document.querySelector('#pdf-action-feedback')?.textContent?.toLowerCase()?.includes('correo') === true")
    When waitUntil("(() => { const apply = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; }; const d = document.querySelector('#desktop-unit-selector, #desktop-sidebar select[aria-label*=\"unidad\" i], #select-active-unit'); if (d && d.getBoundingClientRect().width > 0) return apply(d, '1'); const drawer = document.querySelector('#mobile-nav-drawer'); if (!drawer) { const btn = document.querySelector('#btn-mobile-menu'); if (btn && !window.__p8MobileMenuClicked) { window.__p8MobileMenuClicked = true; btn.click(); } return false; } const m = document.querySelector('#mobile-unit-selector, #mobile-nav-drawer select[aria-label*=\"unidad\" i], #drawer-select-active-unit'); if (!m) return false; delete window.__p8MobileMenuClicked; return apply(m, '1'); })()")
    Then waitUntil("document.querySelector('#active-unit-badge')?.textContent?.includes('A-101') === true")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier4 @f6 @f9 @f10 @f11
  Scenario: 38. [T4-RealWorld 2] Junta y Garita: estacionamiento/maletero -> pase QR SVG/Canvas e impresión -> escaneo fallback -> alerta WS + dual refresh
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'presidente@condominio.test')
    And input('#login-password', 'Presidente123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/estructura'
    And waitFor('#form-generar-estructura')
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /estacionamiento/i.test(t.textContent || ''))?.click()")
    And waitFor('#input-estacionamiento-codigo')
    And input('#input-estacionamiento-codigo', 'E-P8-T4')
    And input('#input-estacionamiento-ubicacion', 'Planta Baja')
    And select('#select-estacionamiento-unidad', '1')
    And input('#input-estacionamiento-tarifa', '14.00')
    And click('#btn-submit-estacionamiento')
    Then waitFor('#estructura-success-banner')
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /maletero/i.test(t.textContent || ''))?.click()")
    When waitFor('#input-maletero-codigo')
    And input('#input-maletero-codigo', 'M-P8-T4')
    And input('#input-maletero-ubicacion', 'Planta Baja')
    And select('#select-maletero-unidad', '1')
    And input('#input-maletero-tarifa', '7.00')
    And click('#btn-submit-maletero')
    Then waitFor('#estructura-success-banner')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/accesos/pases'
    And waitFor('#form-crear-pase-qr')
    And input('#input-pase-nombre', 'Tecnico T4 Garita')
    And input('#input-pase-cedula', 'V-20555666')
    And click('#btn-submit-pase-qr')
    Then waitFor('#passes-success-banner')
    And waitUntil("(() => { const c = Array.from(document.querySelectorAll('.pass-card')).find((x) => x.textContent?.includes('Tecnico T4 Garita')); return Boolean(c && c.querySelector('svg, canvas')); })()")
    And match script("(() => { const c = Array.from(document.querySelectorAll('.pass-card')).find((x) => x.textContent?.includes('Tecnico T4 Garita')); return Boolean(c && c.querySelector('[id^=\"btn-print-qr-\"]')); })()") == true
    * def t4QrToken = script("Array.from(document.querySelectorAll('.pass-card')).find((c) => c.textContent?.includes('Tecnico T4 Garita'))?.querySelector('.token-value')?.textContent?.trim()")
    * match t4QrToken != null
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'conserje@condominio.test')
    And input('#login-password', 'Conserje123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/operaciones/garita-qr'
    And waitFor('#btn-start-camera-qr')
    And click('#btn-start-camera-qr')
    Then waitFor('#scanner-camera-error')
    When input('#input-scan-qr-token', t4QrToken)
    And click('#btn-verify-qr')
    Then waitFor('#qr-scan-success-card')
    And match text('#qr-scan-success-card') contains 'ACCESO AUTORIZADO'
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    Given url baseUrl
    And path '/api/auth/login'
    And request { correo: 'conserje@condominio.test', password: 'Conserje123!' }
    When method post
    Then status 200
    * def csrfToken = response.csrf_token
    Given path '/api/paqueteria/registrar'
    And header X-CSRF-Token = csrfToken
    And header Idempotency-Key = java.util.UUID.randomUUID() + ''
    And request { unidad_id: 1, empresa_envio: 'MRW', descripcion: 'Sobre T4 WS Tiempo Real' }
    When method post
    Then status 201
    And waitFor('#realtime-toast-banner, [data-testid=ws-notification-toast], .ws-notification-toast')
    When script("window.__refreshCount38 = 0; window.__origFetchRef38 = window.fetch; window.fetch = async (u, o) => { const r = await window.__origFetchRef38(u, o); if (String(u).includes('/api/finanzas/resumen')) window.__refreshCount38 += 1; return r; };")
    And click('#btn-dual-refresh')
    Then waitUntil("window.__refreshCount38 >= 1 && !document.querySelector('#btn-dual-refresh').disabled")
    And match script("!document.querySelector('#dashboard-error-banner')") == true
    When script("if (window.__origFetchRef38) { window.fetch = window.__origFetchRef38; delete window.__origFetchRef38; }")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'presidente@condominio.test')
    And input('#login-password', 'Presidente123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/estructura'
    And waitFor('#form-generar-estructura')
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /estacionamiento/i.test(t.textContent || ''))?.click()")
    And waitFor('#estacionamientos-list')
    * def delParkingP8T4 = script("(() => { const sel = '[id^=\"btn-delete-estacionamiento-\"], [data-testid^=\"delete-estacionamiento-\"], [id^=\"btn-delete-parking-\"]'; const list = document.querySelector('#estacionamientos-list') || document; const btn = Array.from(list.querySelectorAll(sel)).find((b) => { let c = b.parentElement; while (c && c !== list && c.querySelectorAll(sel).length === 1) { if (c.textContent && c.textContent.includes('E-P8-T4')) return true; c = c.parentElement; } return false; }); if (!btn) return false; btn.click(); return true; })()")
    And match delParkingP8T4 == true
    Then waitUntil("!document.querySelector('#estacionamientos-list')?.textContent?.includes('E-P8-T4')")
    * script("Array.from(document.querySelectorAll('[role=\"tab\"]')).find((t) => /maletero/i.test(t.textContent || ''))?.click()")
    When waitFor('#maleteros-list')
    * def delStorageP8T4 = script("(() => { const sel = '[id^=\"btn-delete-maletero-\"], [data-testid^=\"delete-maletero-\"], [id^=\"btn-delete-storage-\"]'; const list = document.querySelector('#maleteros-list') || document; const btn = Array.from(list.querySelectorAll(sel)).find((b) => { let c = b.parentElement; while (c && c !== list && c.querySelectorAll(sel).length === 1) { if (c.textContent && c.textContent.includes('M-P8-T4')) return true; c = c.parentElement; } return false; }); if (!btn) return false; btn.click(); return true; })()")
    And match delStorageP8T4 == true
    Then waitUntil("!document.querySelector('#maleteros-list')?.textContent?.includes('M-P8-T4')")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  # ==============================================================================
  # HITO 27: Rol Técnico ADMINISTRADOR y Diagnóstico Multi-Componente (sin SIEM)
  # ==============================================================================

  @tier1 @hito27
  Scenario: 39. [H27-T1] ADMINISTRADOR accede a /admin/diagnostico, verifica 6 componentes sin SIEM y descarga paquete .tar.gz
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'admin@condominio.test')
    And input('#login-password', 'AdminTecnico123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/diagnostico'
    And waitFor('#table-components-status')
    And match script("document.querySelectorAll('#table-components-status tbody tr').length") == 6
    And match script("document.body.textContent.toLowerCase().includes('siem')") == false
    When click('#tab-log-worker')
    Then waitFor('#diag-log-output')
    And match text('#diag-log-output') contains 'worker'
    When click('#radio-format-targz')
    And input('#textarea-operator-notes', 'Diagnóstico BDD Hito 27')
    And click('#btn-download-support-bundle')
    Then waitFor('#diag-bundle-success')
    And waitFor('#diag-bundle-summary')
    And match text('#diag-bundle-summary') contains '.tar.gz'
    When driver baseUrl + '/operaciones/tareas'
    And waitFor('#form-crear-plantilla')
    And match script("!document.querySelector('#form-crear-tarea-diaria')") == true
    And match script("!document.querySelector('#btn-generar-tareas-diarias')") == true
    And input('#input-plantilla-titulo', 'Revisión Bombas Día 0')
    And click('#btn-submit-plantilla')
    Then waitFor('.banner--success')
    And match text('.banner--success') contains 'Revisión Bombas Día 0'
    When driver baseUrl + '/reservas/areas'
    And waitFor('#form-crear-area')
    And input('#input-area-nombre', 'Salón Social Día 0')
    And click('#btn-submit-area')
    Then waitFor('#amenities-success-banner')
    And match text('#amenities-success-banner') contains 'Salón Social Día 0'
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  @tier2 @hito27
  Scenario: 40. [H27-T2] PRESIDENTE no ve enlace de diagnóstico y al navegar a /admin/diagnostico es redirigido a /dashboard
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'presidente@condominio.test')
    And input('#login-password', 'Presidente123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    And match script("!document.querySelector('#side-diagnostico')") == true
    When driver baseUrl + '/admin/diagnostico'
    Then waitUntil("window.location.pathname === '/dashboard'")
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  # ==============================================================================
  # HITO 28: Feature Flags (9 módulos), Estructura 4 Tipos + Mapa OSM y Footer Global
  # ==============================================================================

  @tier1 @hito28
  Scenario: 41. [H28-T1] Pie de página global en /login, gestión de 9 módulos en /admin/funciones y estructura unificada con mapa OSM
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    And waitFor('#app-inflow-footer')
    And match text('#app-inflow-footer') contains 'Elaborado por Tecno Consultores 2023 C.A.'
    And match text('#app-inflow-footer') contains 'Licencia MIT'
    When input('#login-correo', 'admin@condominio.test')
    And input('#login-password', 'AdminTecnico123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/funciones'
    And waitFor('#form-feature-flags')
    And match script("document.querySelectorAll('#form-feature-flags input[id^=\"flag-\"][role=\"switch\"]').length") == 10
    When click('#flag-paqueteria_garita')
    And click('#btn-save-feature-flags')
    Then waitFor('#flags-success-banner')
    When driver baseUrl + '/operaciones/paqueteria'
    Then waitUntil("window.location.pathname === '/dashboard'")
    And waitFor('#rbac-notice-banner')
    When driver baseUrl + '/admin/funciones'
    And waitFor('#flag-paqueteria_garita')
    And click('#flag-paqueteria_garita')
    And click('#btn-save-feature-flags')
    Then waitFor('#flags-success-banner')
    When driver baseUrl + '/admin/estructura'
    And waitFor('#select-est-tipo')
    And match script("Array.from(document.querySelectorAll('#select-est-tipo option')).map((o) => o.value)") == ['TORRE', 'BLOQUE', 'MANZANA', 'CALLE']
    And waitFor('#structure-location-map-card')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  # ==============================================================================
  # HITO 29: Alta Directa de Usuarios e Importación Masiva CSV (Usuarios y Unidades)
  # ==============================================================================

  @tier1 @hito29
  Scenario: 42. [H29-T1] ADMINISTRADOR crea usuario directo en /admin/usuarios, visualiza pestaña CSV y sección CSV en /admin/estructura
    Given driver baseUrl + '/login'
    And waitFor('#login-correo')
    When input('#login-correo', 'admin@condominio.test')
    And input('#login-password', 'AdminTecnico123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/usuarios'
    And waitFor('#tab-usuarios-crear')
    And click('#tab-usuarios-crear')
    And waitFor('#form-crear-usuario-directo')
    And input('#input-direct-nombre', 'Beatriz Alta Directa')
    And input('#input-direct-cedula', 'V-29998877')
    And input('#input-direct-correo', 'beatriz.h29@condominio.test')
    And input('#input-direct-telefono', '+584142223344')
    And click('#btn-submit-direct-user')
    Then waitFor('#direct-user-password-banner')
    And waitFor('#direct-user-password-code')
    When click('#tab-usuarios-csv')
    Then waitFor('#btn-download-usuarios-plantilla')
    And waitFor('#input-csv-usuarios')
    When driver baseUrl + '/admin/estructura'
    Then waitFor('#estructura-csv-section')
    And waitFor('#btn-download-unidades-plantilla')
    And waitFor('#switch-csv-actualizar-existentes')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')

  # ==============================================================================
  # HITO 30: Mi Cuenta (/mi-cuenta), 2FA TOTP QR Local, Aviso Inactividad y Reset 2FA
  # ==============================================================================

  @tier1 @hito30
  Scenario: 43. [H30-T1] Aviso /login?reason=idle_timeout, autogestión en /mi-cuenta con QR 2FA local y reset 2FA asistido
    Given driver baseUrl + '/login?reason=idle_timeout'
    And waitFor('#login-idle-timeout-banner')
    And match text('#login-idle-timeout-banner') contains 'inactividad'
    When input('#login-correo', 'propietario@condominio.test')
    And input('#login-password', 'Propietario123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/mi-cuenta'
    And waitFor('#form-account-perfil')
    And input('#input-account-telefono', '+584129991122')
    And click('#btn-save-account-perfil')
    Then waitFor('#account-success-banner')
    When click('#tab-cuenta-2fa')
    And waitFor('#form-2fa-start')
    And input('#input-2fa-start-password', 'Propietario123!')
    And click('#btn-start-2fa')
    Then waitFor('#totp-setup-qr-svg')
    And waitFor('#totp-manual-secret')
    When input('#input-2fa-confirm-code', '123456')
    And click('#btn-confirm-2fa')
    Then waitFor('#totp-recovery-codes-box')
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
    When input('#login-correo', 'admin@condominio.test')
    And input('#login-password', 'AdminTecnico123!')
    And click('#btn-login-submit')
    Then waitFor('#deuda-card')
    When driver baseUrl + '/admin/usuarios'
    And waitFor('#tab-usuarios-activos')
    And click('#tab-usuarios-activos')
    Then waitFor('#btn-reset-2fa-101')
    When click('#btn-reset-2fa-101')
    And waitFor('#input-reset2fa-password-101')
    And input('#input-reset2fa-password-101', 'AdminTecnico123!')
    And click('#btn-confirm-reset-2fa-101')
    Then waitFor('#temp-reset-success-banner')
    And match text('#temp-reset-success-banner') contains '2FA'
    When script("(() => { const b = ['#btn-sidebar-logout', '#btn-mobile-drawer-logout', '#btn-mobile-logout'].map((s) => document.querySelector(s)).find((el) => el && el.getBoundingClientRect().width > 0); b?.click(); })()")
    Then waitFor('#login-form')
