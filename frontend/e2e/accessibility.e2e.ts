// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import { expect, test, type Page } from '@playwright/test';
import { installCondominioApiMock, type ProfileKey } from './fixtures/condominioApiMock';
import { Actor, BrowseTheWeb } from './screenplay/core';
import { installNotificationWsMock } from './screenplay/phase8Questions';
import {
  AxeCriticalOrSeriousViolations,
  CurrentColorScheme,
  CurrentPathname,
  CurrentViewportSize,
  ElementAttribute,
  ElementBoundingBox,
  ElementCount,
  HorizontalOverflow,
  IsDialogInTopLayer,
  IsElementVisible,
} from './screenplay/questions';
import {
  ClickThemeToggleButton,
  CloseContextualHelp,
  CloseModal,
  EmitBillingAndInspectBreakdown,
  NavigateTo,
  OpenContextualHelp,
  OpenMobileNavDrawer,
  ResizeViewport,
  ToggleColorTheme,
  VoteInConsultation,
} from './screenplay/tasks';

async function assertThemeAxeAndOverflow(actor: Actor, label: string): Promise<void> {
  expect(await actor.asks(AxeCriticalOrSeriousViolations.detected()), label).toEqual([]);
  const overflow = await actor.asks(HorizontalOverflow.status());
  expect(
    overflow.hasOverflow,
    `${label} overflow: ${overflow.scrollWidth} > ${overflow.innerWidth}`,
  ).toBe(false);
}

async function assertViewA11yAndOverflow(actor: Actor, path: string): Promise<void> {
  await actor.attemptsTo(NavigateTo.path(path));
  for (const theme of ['light', 'dark'] as const) {
    await actor.attemptsTo(ToggleColorTheme.to(theme));
    await assertThemeAxeAndOverflow(actor, `${path} (${theme})`);
  }
}

async function assertRoleRoutesAccessible(actor: Actor, routes: readonly string[]): Promise<void> {
  for (const path of routes) {
    await assertViewA11yAndOverflow(actor, path);
  }
}

async function assertOpenModalLightAndDark(actor: Actor, label: string): Promise<void> {
  await actor.attemptsTo(ToggleColorTheme.to('light'));
  await assertThemeAxeAndOverflow(actor, `${label} (light)`);
  await actor.attemptsTo(ToggleColorTheme.to('dark'));
  await assertThemeAxeAndOverflow(actor, `${label} (dark)`);
}

async function clickFirstVisible(page: Page, selectors: string[]): Promise<void> {
  for (const selector of selectors) {
    const locator = page.locator(selector).first();
    if ((await locator.count()) > 0 && (await locator.isVisible())) {
      await locator.click();
      return;
    }
  }
  throw new Error(`No se encontró ningún selector visible entre: ${selectors.join(', ')}`);
}

async function submitLoginForm(page: Page, correo: string, password: string): Promise<void> {
  await page.fill('#login-correo', correo);
  await page.fill('#login-password', password);
  await page.click('#btn-login-submit');
}

function assertCapturedDiagnosticEvents(
  events: Array<{ categoria?: string; mensaje?: string; status_code?: number | null }>,
): void {
  expect(events.some((ev) => ev.mensaje?.includes('HTTP 500 en /api/auth/login'))).toBe(true);
  expect(events.some((ev) => ev.mensaje?.includes('PreLoginCrashE2E'))).toBe(true);
  expect(events.some((ev) => ev.mensaje?.includes('Origen E2E rechazado'))).toBe(true);
  for (const ev of events) {
    const validStatus =
      ev.status_code === null ||
      ev.status_code === undefined ||
      (Number.isInteger(ev.status_code) && ev.status_code >= 0 && ev.status_code <= 599);
    expect(validStatus).toBe(true);
  }
}

test.describe('Hitos 5, 6, 10, 11 y 15 — Accesibilidad WCAG 2.1 AA, Best-Practice y Geometría Anti-JSDOM', () => {
  test('Vistas públicas /login y /ruta-inexistente-qa (404) cumplen WCAG 2.1 AA, best-practice y cero overflow en claro/oscuro', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: null });
    const anon = Actor.named('A11yPublic').whoCan(BrowseTheWeb.using(page));

    await anon.attemptsTo(NavigateTo.path('/login'));
    expect(await anon.asks(IsElementVisible.matching('#login-form'))).toBe(true);
    await assertViewA11yAndOverflow(anon, '/login');
    await assertViewA11yAndOverflow(anon, '/ruta-inexistente-qa');
  });

  test('Vista /register cumple WCAG 2.1 AA, best-practice, cero overflow y botón submit >= 44px', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: null });
    const anon = Actor.named('A11yRegister').whoCan(BrowseTheWeb.using(page));

    await anon.attemptsTo(NavigateTo.path('/register'));
    expect(await anon.asks(IsElementVisible.matching('#btn-register-submit'))).toBe(true);

    const box = await anon.asks(ElementBoundingBox.of('#btn-register-submit'));
    expect(box).not.toBeNull();
    expect(box?.height).toBeGreaterThanOrEqual(44);

    await assertViewA11yAndOverflow(anon, '/register');
  });

  test('Rutas protegidas (/consultas, /accesos/pases, /reservas/areas) redirigen a /login preservando WCAG 2.1 AA y best-practice', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: null });
    const anon = Actor.named('A11yRedirect').whoCan(BrowseTheWeb.using(page));

    for (const protectedPath of ['/consultas', '/accesos/pases', '/reservas/areas']) {
      await anon.attemptsTo(NavigateTo.path(protectedPath));
      expect(await anon.asks(CurrentPathname.value())).toBe('/login');
      expect(await anon.asks(IsElementVisible.matching('#login-form'))).toBe(true);
    }

    await assertThemeAxeAndOverflow(anon, 'protected-redirect-login');
  });

  test('Diálogo contextual #dialog-contextual-help abre en Top Layer (:modal) con closedby="any" y 0 violaciones', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: null });
    const anon = Actor.named('A11yHelpDialog').whoCan(BrowseTheWeb.using(page));

    await anon.attemptsTo(NavigateTo.path('/login'));
    expect(await anon.asks(IsElementVisible.matching('#btn-contextual-help'))).toBe(true);

    await anon.attemptsTo(OpenContextualHelp.now());
    expect(await anon.asks(IsElementVisible.matching('#dialog-contextual-help'))).toBe(true);
    expect(await anon.asks(ElementAttribute.of('#dialog-contextual-help', 'closedby'))).toBe('any');
    expect(await anon.asks(IsDialogInTopLayer.matching('#dialog-contextual-help'))).toBe(true);
    await assertThemeAxeAndOverflow(anon, 'dialog-contextual-help');

    await anon.attemptsTo(CloseContextualHelp.now());
    expect(await anon.asks(ElementCount.matching('#dialog-contextual-help'))).toBe(0);
  });

  test('Hito 15: Tokens OKLCH, Modo Oscuro (#btn-theme-toggle), Touch Targets >= 44px y Bottom Sheet cumplen WCAG 2.1 AA y best-practice', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: null });
    const actor = Actor.named('A11yThemeToggle').whoCan(BrowseTheWeb.using(page));

    await actor.attemptsTo(NavigateTo.path('/login'));
    expect(await actor.asks(ElementAttribute.of('meta[name="color-scheme"]', 'content'))).toBe(
      'light dark',
    );
    expect(await actor.asks(IsElementVisible.matching('#btn-theme-toggle'))).toBe(true);

    const toggleBox = await actor.asks(ElementBoundingBox.of('#btn-theme-toggle'));
    expect(toggleBox).not.toBeNull();
    expect(toggleBox?.width).toBeGreaterThanOrEqual(44);
    expect(toggleBox?.height).toBeGreaterThanOrEqual(44);

    await actor.attemptsTo(ClickThemeToggleButton.now());
    expect(await actor.asks(ElementAttribute.of('meta[name="color-scheme"]', 'content'))).toBe(
      'dark',
    );
    expect(await actor.asks(CurrentColorScheme.mode())).toBe('dark');
    await assertThemeAxeAndOverflow(actor, '/login (dark-toggle)');

    await actor.attemptsTo(OpenContextualHelp.now());
    const viewport = await actor.asks(CurrentViewportSize.dimensions());
    if (viewport && viewport.width < 640) {
      await expect(async () => {
        const dialogBox = await actor.asks(ElementBoundingBox.of('#dialog-contextual-help'));
        expect(dialogBox).not.toBeNull();
        expect(dialogBox?.width).toBeGreaterThanOrEqual(viewport.width * 0.95);
        if (dialogBox) {
          expect(Math.abs(dialogBox.y + dialogBox.height - viewport.height)).toBeLessThanOrEqual(4);
        }
      }).toPass({ timeout: 2000 });
    }

    await assertThemeAxeAndOverflow(actor, 'dialog-contextual-help (dark)');
    await actor.attemptsTo(CloseContextualHelp.now());
    expect(await actor.asks(ElementCount.matching('#dialog-contextual-help'))).toBe(0);

    await actor.attemptsTo(NavigateTo.path('/register'));
    expect(await actor.asks(IsElementVisible.matching('#btn-register-submit'))).toBe(true);
    await assertThemeAxeAndOverflow(actor, '/register (dark-persisted)');
  });
});

test.describe('Auditoría Integral 23/23 Vistas WCAG 2.1 AA + Best-Practice Claro/Oscuro (Hitos 8 y 23)', () => {
  test('1. Contención Fantasma (/espera-aprobacion) cumple WCAG 2.1 AA, best-practice y cero overflow en claro/oscuro', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: 'FANTASMA' });
    const fantasma = Actor.named('A11yFantasma').whoCan(BrowseTheWeb.using(page));
    await assertViewA11yAndOverflow(fantasma, '/espera-aprobacion');
  });

  test('2. Vistas de Tesorería y Finanzas (6 rutas + Desglose Top-Layer) cumplen WCAG 2.1 AA y best-practice', async ({
    page,
  }) => {
    test.setTimeout(60_000);
    await installCondominioApiMock(page, { initialProfile: 'TESORERO' });
    const tesorero = Actor.named('A11yTesorero').whoCan(BrowseTheWeb.using(page));

    await assertRoleRoutesAccessible(tesorero, [
      '/dashboard',
      '/finanzas/reportar-pago',
      '/tesoreria/pagos',
      '/tesoreria/cierre',
      '/tesoreria/facturacion',
      '/finanzas/solvencia',
    ]);

    await tesorero.attemptsTo(EmitBillingAndInspectBreakdown.forDefaultPeriod());
    await assertOpenModalLightAndDark(tesorero, '#modal-recibo-desglose');
    await tesorero.attemptsTo(CloseModal.byButton('#btn-close-desglose', '#modal-recibo-desglose'));
  });

  test('3. Vistas de Secretaría, Vocería y Conserjería (7 rutas) cumplen WCAG 2.1 AA y best-practice', async ({
    page,
  }) => {
    test.setTimeout(60_000);
    const roleGroups: ReadonlyArray<{ role: ProfileKey; routes: readonly string[] }> = [
      { role: 'SECRETARIO', routes: ['/secretaria/bitacora', '/consultas', '/consultas/1'] },
      { role: 'VOCERO', routes: ['/voceros/galeria'] },
      {
        role: 'CONSERJE',
        routes: ['/operaciones/tareas', '/operaciones/garita-qr', '/operaciones/paqueteria'],
      },
    ];

    for (const group of roleGroups) {
      await installCondominioApiMock(page, { initialProfile: group.role });
      const actor = Actor.named(`A11y-${group.role}`).whoCan(BrowseTheWeb.using(page));
      await assertRoleRoutesAccessible(actor, group.routes);
    }
  });

  test('4. Vistas Comunitarias, Accesos y Administración (6 rutas + VoteReceiptModal) cumplen WCAG 2.1 AA y best-practice', async ({
    page,
  }) => {
    test.setTimeout(60_000);
    await installCondominioApiMock(page, { initialProfile: 'PRESIDENTE' });
    const presidente = Actor.named('A11yPresidente').whoCan(BrowseTheWeb.using(page));

    await assertRoleRoutesAccessible(presidente, [
      '/incidencias',
      '/accesos/pases',
      '/reservas/areas',
      '/admin/estructura',
      '/admin/usuarios',
      '/admin/junta',
    ]);

    await presidente.attemptsTo(VoteInConsultation.firstOpenOption());
    await assertOpenModalLightAndDark(presidente, '#modal-vote-receipt');
    await presidente.attemptsTo(
      CloseModal.byButton('#btn-close-vote-receipt', '#modal-vote-receipt'),
    );
  });

  test('5. Hito 22: Cajón Móvil (#mobile-nav-drawer) cumple WCAG 2.1 AA y best-practice en claro y oscuro', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const mobileActor = Actor.named('A11yMovil').whoCan(BrowseTheWeb.using(page));

    await mobileActor.attemptsTo(
      ResizeViewport.to(375, 667),
      NavigateTo.path('/dashboard'),
      OpenMobileNavDrawer.now(),
    );
    expect(await mobileActor.asks(IsElementVisible.matching('#mobile-nav-drawer'))).toBe(true);
    await assertOpenModalLightAndDark(mobileActor, '#mobile-nav-drawer');
  });

  test('6. Hito 27: Vista /admin/diagnostico exclusiva de ADMINISTRADOR cumple WCAG 2.1 AA, cero overflow y bloquea a PRESIDENTE', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: 'PRESIDENTE' });
    const presidente = Actor.named('DiagDeniedPresidente').whoCan(BrowseTheWeb.using(page));
    await presidente.attemptsTo(NavigateTo.path('/admin/diagnostico'));
    expect(await presidente.asks(CurrentPathname.value())).toBe('/dashboard');

    await installCondominioApiMock(page, { initialProfile: 'ADMINISTRADOR' });
    const admin = Actor.named('A11yAdministrador').whoCan(BrowseTheWeb.using(page));
    await assertViewA11yAndOverflow(admin, '/admin/diagnostico');
    expect(await admin.asks(IsElementVisible.matching('#table-components-status'))).toBe(true);
    expect(await admin.asks(ElementCount.matching('#table-components-status tbody tr'))).toBe(6);

    await page.fill('#textarea-operator-notes', 'Verificación E2E de paquete de soporte');
    await page.click('#btn-download-support-bundle');
    await expect(page.locator('#diag-bundle-success')).toBeVisible();
    await expect(page.locator('#diag-bundle-summary')).toContainText('worker/worker_logs.log');
  });

  test('7. Hito 27: Ciclo E2E pre-login -> WS anómalo -> paquete soporte -> logout sin fuga entre sesiones', async ({
    page,
  }) => {
    const wsCtrl = await installNotificationWsMock(page);
    await installCondominioApiMock(page, { initialProfile: null });

    let preLoginTelemetryPosts = 0;
    let failNextLoginWith500 = true;
    let capturedBundleEvents: Array<{
      categoria?: string;
      mensaje?: string;
      status_code?: number | null;
    }> = [];

    await page.route('**/api/sistema/diagnostico/ui-eventos', async (route) => {
      if (new URL(page.url()).pathname === '/login') {
        preLoginTelemetryPosts += 1;
      }
      await route.fallback();
    });
    await page.route('**/api/auth/login', async (route) => {
      if (failNextLoginWith500 && route.request().method() === 'POST') {
        failNextLoginWith500 = false;
        await route.fulfill({
          status: 500,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'Falla transitoria pre-login simulada' }),
        });
        return;
      }
      await route.fallback();
    });
    await page.route('**/api/sistema/diagnostico/paquete', async (route) => {
      if (route.request().method() === 'POST') {
        const payload = route.request().postDataJSON() as {
          eventos_frontend?: Array<{
            categoria?: string;
            mensaje?: string;
            status_code?: number | null;
          }>;
        };
        capturedBundleEvents = payload.eventos_frontend ?? [];
      }
      await route.fallback();
    });

    await page.goto('/login');
    await expect(page.locator('#login-form')).toBeVisible();

    // 1. Errores pre-login (HTTP 500 + unhandledrejection) se capturan sin disparar POST 401 a /ui-eventos
    await submitLoginForm(page, 'administrador@condominio.test', 'AdminDia0Seguro123!');
    await expect(page.locator('#login-error-banner')).toBeVisible();

    await page.evaluate(() => {
      const rejEvt = new Event('unhandledrejection');
      Object.defineProperty(rejEvt, 'reason', { value: new Error('PreLoginCrashE2E') });
      window.dispatchEvent(rejEvt);
    });
    expect(preLoginTelemetryPosts).toBe(0);

    // 2. Login exitoso como ADMINISTRADOR + cierre anómalo de WebSocket (4403)
    await submitLoginForm(page, 'administrador@condominio.test', 'AdminDia0Seguro123!');
    await expect(page.locator('#app-shell')).toBeVisible();
    await wsCtrl.waitForConnection(1);
    wsCtrl.closeLatest(4403, 'Origen E2E rechazado');

    // 3. Navegación SPA (sin recargar página) hacia /admin/diagnostico conserva buffer pre-login + WS
    await clickFirstVisible(page, ['#side-diagnostico', '#nav-diagnostico']);
    await expect(page.locator('#table-components-status')).toBeVisible();
    await page.click('#tab-log-frontend');
    const preLogoutLog = page.locator('#diag-log-output');
    await expect(preLogoutLog).toContainText('HTTP 500 en /api/auth/login');
    await expect(preLogoutLog).toContainText('PreLoginCrashE2E');
    await expect(preLogoutLog).toContainText(
      'Desconexión anómala WebSocket (código 4403: Origen E2E rechazado)',
    );

    // 4. Descarga de paquete incluye los 3 eventos con status_code válido para Pydantic (null o 0..599)
    await page.click('#btn-download-support-bundle');
    await expect(page.locator('#diag-bundle-success')).toBeVisible();
    assertCapturedDiagnosticEvents(capturedBundleEvents);

    // 5. Logout purga uiDiagnosticBuffer: nuevo login en el mismo navegador NO hereda eventos previos
    await clickFirstVisible(page, ['#btn-sidebar-logout', '#btn-mobile-logout']);
    await expect(page.locator('#login-form')).toBeVisible();

    await submitLoginForm(page, 'administrador@condominio.test', 'AdminDia0Seguro123!');
    await expect(page.locator('#app-shell')).toBeVisible();
    await clickFirstVisible(page, ['#side-diagnostico', '#nav-diagnostico']);
    await expect(page.locator('#table-components-status')).toBeVisible();
    await page.click('#tab-log-frontend');
    const postReloginText = await page.locator('#panel-log-frontend').innerText();
    expect(postReloginText).not.toContain('PreLoginCrashE2E');
    expect(postReloginText).not.toContain('HTTP 500 en /api/auth/login');
    expect(postReloginText).not.toContain('Origen E2E rechazado');
  });

  test('Hito 28 — Pie de página global in-flow en rutas públicas/privadas, /admin/funciones y mapa OSM en /admin/estructura cumplen WCAG 2.1 AA', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: null });
    const anon = Actor.named('H28FooterPublic').whoCan(BrowseTheWeb.using(page));
    await anon.attemptsTo(NavigateTo.path('/login'));
    const publicFooter = page.locator('#app-inflow-footer');
    await expect(publicFooter).toBeVisible();
    await expect(publicFooter).toContainText('Elaborado por Tecno Consultores 2023 C.A.');
    await expect(publicFooter).toContainText('Licencia MIT');

    await installCondominioApiMock(page, { initialProfile: 'ADMINISTRADOR' });
    const admin = Actor.named('H28AdminFlags').whoCan(BrowseTheWeb.using(page));
    await assertViewA11yAndOverflow(admin, '/admin/funciones');
    await expect(page.locator('#app-inflow-footer')).toBeVisible();
    await expect(page.locator('#flag-paqueteria_garita')).toBeVisible();

    await assertViewA11yAndOverflow(admin, '/admin/estructura');
    await expect(page.locator('#structure-location-map-card')).toBeVisible();
    const types = await page
      .locator('#select-est-tipo option')
      .evaluateAll((els) => els.map((e) => (e as HTMLOptionElement).value));
    expect(types).toEqual(['TORRE', 'BLOQUE', 'MANZANA', 'CALLE']);
  });

  test('Hito 29 — Pestañas de Alta Directa/CSV en /admin/usuarios y sección CSV en /admin/estructura cumplen WCAG 2.1 AA', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: 'ADMINISTRADOR' });
    const admin = Actor.named('H29AdminCsv').whoCan(BrowseTheWeb.using(page));

    await assertViewA11yAndOverflow(admin, '/admin/usuarios');
    await page.click('#tab-usuarios-crear');
    await expect(page.locator('#form-crear-usuario-directo')).toBeVisible();
    await assertThemeAxeAndOverflow(admin, '/admin/usuarios#crear');

    await page.click('#tab-usuarios-csv');
    await expect(page.locator('#btn-download-usuarios-plantilla')).toBeVisible();
    await assertThemeAxeAndOverflow(admin, '/admin/usuarios#csv');

    await assertViewA11yAndOverflow(admin, '/admin/estructura');
    await expect(page.locator('#estructura-csv-section')).toBeVisible();
  });

  test('Hito 30 — Vista /mi-cuenta (3 pestañas y QR 2FA local) y aviso /login?reason=idle_timeout cumplen WCAG 2.1 AA', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: null });
    const anon = Actor.named('H30IdleNotice').whoCan(BrowseTheWeb.using(page));
    await anon.attemptsTo(NavigateTo.path('/login?reason=idle_timeout'));
    await expect(page.locator('#login-idle-timeout-banner')).toBeVisible();
    await assertThemeAxeAndOverflow(anon, '/login?reason=idle_timeout');

    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const prop = Actor.named('H30Account2FA').whoCan(BrowseTheWeb.using(page));
    await assertViewA11yAndOverflow(prop, '/mi-cuenta');
    await expect(page.locator('#account-readonly-nombre')).toBeVisible();

    await page.click('#tab-cuenta-password');
    await expect(page.locator('#form-account-password')).toBeVisible();
    await assertThemeAxeAndOverflow(prop, '/mi-cuenta#password');

    await page.click('#tab-cuenta-2fa');
    await expect(page.locator('#form-2fa-start')).toBeVisible();
    await page.fill('#input-2fa-start-password', 'Propietario123!');
    await page.click('#btn-start-2fa');
    await expect(page.locator('#totp-setup-qr-svg')).toBeVisible();
    await assertThemeAxeAndOverflow(prop, '/mi-cuenta#2fa-qr');
  });

  test('Hito 30 — Sincronización multi-pestaña real en Chromium: logout manual (/login limpio) vs inactividad 401 (/login?reason=idle_timeout)', async ({
    context,
    page,
  }) => {
    const tabB = await context.newPage();
    try {
      await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
      await installCondominioApiMock(tabB, { initialProfile: 'PROPIETARIO' });

      await page.goto('/dashboard');
      await tabB.goto('/dashboard');
      await expect(page.locator('#app-shell')).toBeVisible();
      await expect(tabB.locator('#app-shell')).toBeVisible();

      // 1. Cierre manual en Pestaña A -> Pestaña A y Pestaña B van a /login limpio SIN banner de inactividad
      const sidebarLogout = page.locator('#btn-sidebar-logout');
      if (await sidebarLogout.isVisible()) {
        await sidebarLogout.click();
      } else {
        await page.locator('#btn-mobile-logout').click();
      }
      await expect(page).toHaveURL(/\/login$/);
      await expect(tabB).toHaveURL(/\/login$/);
      await expect(page.locator('#login-idle-timeout-banner')).toHaveCount(0);
      await expect(tabB.locator('#login-idle-timeout-banner')).toHaveCount(0);

      // 2. Expiración por inactividad (HTTP 401 "Sesión cerrada por inactividad") en Pestaña A ->
      // ambas pestañas redirigen a /login?reason=idle_timeout mostrando #login-idle-timeout-banner
      await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
      await installCondominioApiMock(tabB, { initialProfile: 'PROPIETARIO' });
      await page.goto('/dashboard');
      await tabB.goto('/dashboard');
      await expect(page.locator('#btn-dual-refresh')).toBeVisible();
      await expect(tabB.locator('#app-shell')).toBeVisible();

      await page.route('**/api/finanzas/resumen**', async (route) => {
        await route.fulfill({
          status: 401,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'Sesión cerrada por inactividad' }),
        });
      });

      await page.locator('#btn-dual-refresh').click();
      await expect(page).toHaveURL(/\/login\?reason=idle_timeout$/);
      await expect(tabB).toHaveURL(/\/login\?reason=idle_timeout$/);
      await expect(page.locator('#login-idle-timeout-banner')).toBeVisible();
      await expect(tabB.locator('#login-idle-timeout-banner')).toBeVisible();
    } finally {
      await tabB.close();
    }
  });
});
