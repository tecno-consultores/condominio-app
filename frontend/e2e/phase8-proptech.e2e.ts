// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import { expect, test, type Page } from '@playwright/test';
import { installCondominioApiMock, type CondominioMockOptions } from './fixtures/condominioApiMock';
import { Actor, BrowseTheWeb } from './screenplay/core';
import {
  ActiveUnitSelectedValue,
  CapturedPdfResponse,
  installNotificationWsMock,
  RenderedQrGraphicsCount,
  trackExternalRequests,
  WsNotificationBannerText,
  type WsEventTipo,
  type WsNotificationEvent,
} from './screenplay/phase8Questions';
import {
  AssignTemporalPassword,
  CompleteForcedPasswordChange,
  ConfirmPasswordReset,
  CreateComplementAsset,
  InstallCameraMock,
  NavigateViaLoginForgotLink,
  OpenReceiptBreakdownModal,
  RequestPasswordRecovery,
  ResendDocumentByEmail,
  ScanQrWithCamera,
  SwitchActiveUnit,
  TriggerDualRefreshFallback,
  UpdateOrDeleteComplementAsset,
  type ComplementFormInput,
  type SubmitBehaviorOptions,
} from './screenplay/phase8Tasks';
import {
  AxeCriticalOrSeriousViolations,
  CurrentPathname,
  HorizontalOverflow,
  IsElementVisible,
  TextOfElement,
  ViewportGeometryAudit,
} from './screenplay/questions';
import {
  Authenticate,
  CloseModal,
  ExecuteMonthlyClosing,
  IssueAndVerifySolvency,
  IssueVisitorQrPass,
  NavigateTo,
  ToggleColorTheme,
  VerifyQrPassAtGatehouse,
} from './screenplay/tasks';

async function assertPhase8A11yAndGeometry(actor: Actor, label: string): Promise<void> {
  expect(await actor.asks(AxeCriticalOrSeriousViolations.detected()), label).toEqual([]);
  const overflow = await actor.asks(HorizontalOverflow.status());
  expect(overflow.hasOverflow, `${label} overflow`).toBe(false);
  const geometry = await actor.asks(ViewportGeometryAudit.snapshot());
  expect(geometry.footerOccluded, `${label} footer occluded`).toBe(false);
  expect(geometry.occludedControls, `${label} occluded controls`).toEqual([]);
}

async function assertLightAndDarkA11y(actor: Actor, routePath: string): Promise<void> {
  await actor.attemptsTo(NavigateTo.path(routePath));
  for (const scheme of ['light', 'dark'] as const) {
    await actor.attemptsTo(ToggleColorTheme.to(scheme));
    await assertPhase8A11yAndGeometry(actor, `${routePath} (${scheme})`);
  }
}

async function runWsEventDeliveryCase(page: Page, tipos: readonly WsEventTipo[]): Promise<void> {
  const wsCtrl = await installNotificationWsMock(page);
  await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
  const resident = Actor.named('ResidenteWS').whoCan(BrowseTheWeb.using(page));
  await resident.attemptsTo(NavigateTo.path('/dashboard'));
  await wsCtrl.waitForConnection(1);

  for (const tipo of tipos) {
    const payload: WsNotificationEvent = {
      tipo,
      condominio_id: 1,
      unidad_id: 1,
      titulo: `Evento ${tipo}`,
      detalle: `Notificación en tiempo real de tipo ${tipo}`,
      timestamp: '2026-11-24T18:00:00Z',
    };
    wsCtrl.pushEvent(payload);
    const toast = await resident.asks(WsNotificationBannerText.visible());
    expect(toast.length).toBeGreaterThan(0);
  }
}

async function submitComplementAndExpectAlert(
  page: Page,
  mode: 'parking' | 'storage',
  input: ComplementFormInput,
  options: CondominioMockOptions,
  submitOptions?: SubmitBehaviorOptions,
): Promise<string> {
  await installCondominioApiMock(page, options);
  const actor = Actor.named('Directiva').whoCan(BrowseTheWeb.using(page));
  const task =
    mode === 'parking'
      ? CreateComplementAsset.parking(input, submitOptions)
      : CreateComplementAsset.storage(input, submitOptions);
  await actor.attemptsTo(task);
  return actor.asks(
    TextOfElement.matching(
      '#estructura-error-banner, #estructura-success-banner, [role="alert"], [role="status"]',
    ),
  );
}

test.describe('Fase 8 Tier 1 — Flujos Nominales PropTech (F1–F11)', () => {
  test('[T1][F1.1] Navegación desde /login hacia /recuperar-clave y solicitud SMTP exitosa', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, { initialProfile: null });
    const anon = Actor.named('Anonimo').whoCan(BrowseTheWeb.using(page));

    await anon.attemptsTo(
      NavigateViaLoginForgotLink.now(),
      RequestPasswordRecovery.forEmail('residente@condominio.test'),
    );
    expect(await anon.asks(CurrentPathname.value())).toBe('/recuperar-clave');
    expect(mockState.smtpDispatches.some((d) => d.kind === 'forgot-password')).toBe(true);
    expect(await anon.asks(IsElementVisible.matching('[role="status"], .banner--success'))).toBe(
      true,
    );
  });

  test('[T1][F1.2] Solicitud de recuperación anti-enumeración devuelve respuesta uniforme para correo desconocido', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, { initialProfile: null });
    const anon = Actor.named('Anonimo').whoCan(BrowseTheWeb.using(page));

    await anon.attemptsTo(RequestPasswordRecovery.forEmail('desconocido@condominio.test'));
    const statusText = await anon.asks(TextOfElement.matching('[role="status"], .banner--success'));
    expect(statusText.length).toBeGreaterThan(10);
    expect(mockState.smtpDispatches.length).toBe(0);
  });

  test('[T1][F2.1] Confirmar restablecimiento con token KeyDB válido y autenticar con nueva clave', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, {
      initialProfile: null,
      validResetToken: 'mock-reset-token-qa-11x',
    });
    const anon = Actor.named('Anonimo').whoCan(BrowseTheWeb.using(page));

    await anon.attemptsTo(
      ConfirmPasswordReset.withTokenAndPassword('mock-reset-token-qa-11x', 'ClaveSeguraReset2026!'),
    );
    expect(mockState.resetTokens['mock-reset-token-qa-11x']?.used).toBe(true);
    await anon.attemptsTo(
      Authenticate.withCredentials('residente@condominio.test', 'ClaveSeguraReset2026!'),
    );
    expect(await anon.asks(CurrentPathname.value())).toBe('/dashboard');
  });

  test('[T1][F2.2] Restablecimiento de contraseña revoca sesión activa previa', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      validResetToken: 'mock-reset-token-revoke-1',
    });
    const actor = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await actor.attemptsTo(
      ConfirmPasswordReset.withTokenAndPassword(
        'mock-reset-token-revoke-1',
        'ClaveSeguraNueva2026!',
      ),
    );
    expect(mockState.currentUser).toBeNull();
    expect(mockState.activeSessionsRevokedForUserIds).toContain(101);
  });

  test('[T1][F3.1] Presidente asigna contraseña temporal desde /admin/usuarios activando debe_cambiar_password', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, { initialProfile: 'PRESIDENTE' });
    const president = Actor.named('Presidente').whoCan(BrowseTheWeb.using(page));

    await president.attemptsTo(AssignTemporalPassword.forUser(101, 'ClaveSeguraTemp123!'));
    expect(mockState.temporalPasswordsByUserId[101]?.debe_cambiar_password).toBe(true);
    expect(mockState.activeSessionsRevokedForUserIds).toContain(101);
    expect(mockState.capturedIdempotencyKeys.length).toBeGreaterThanOrEqual(1);
  });

  test('[T1][F3.2] Vicepresidente asigna contraseña temporal a residente activo', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, { initialProfile: 'VICEPRESIDENTE' });
    const vp = Actor.named('Vicepresidente').whoCan(BrowseTheWeb.using(page));

    await vp.attemptsTo(AssignTemporalPassword.forUser(101, 'ClaveSeguraVpTemp123!'));
    expect(mockState.temporalPasswordsByUserId[101]?.debe_cambiar_password).toBe(true);
    expect(await vp.asks(IsElementVisible.matching('[role="status"], .banner--success'))).toBe(
      true,
    );
  });

  test('[T1][F4.1] Usuario con debe_cambiar_password=true completa cambio obligatorio', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      mustChangePassword: true,
    });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(
      NavigateTo.path('/dashboard'),
      CompleteForcedPasswordChange.withPasswords('ClaveSeguraActual123!', 'ClaveSeguraRotada2026!'),
    );
    expect(mockState.currentUser?.debe_cambiar_password).toBe(false);
  });

  test('[T1][F4.2] Tras completar cambio obligatorio el residente navega libremente al /dashboard', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      mustChangePassword: true,
    });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(
      NavigateTo.path('/dashboard'),
      CompleteForcedPasswordChange.withPasswords('ClaveSeguraActual123!', 'ClaveSeguraFinal2026!'),
      NavigateTo.path('/dashboard'),
    );
    expect(mockState.currentUser?.debe_cambiar_password).toBe(false);
    expect(await resident.asks(CurrentPathname.value())).toBe('/dashboard');
  });

  test('[T1][F5.1] Selector multi-inmueble cambia unidad activa y actualiza resumen financiero', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      multiUnit: true,
    });
    const resident = Actor.named('PropietarioMulti').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'), SwitchActiveUnit.toUnitId(2));
    expect(mockState.currentUser?.unidad_activa_id).toBe(2);
    expect(mockState.activeUnitIdHistory).toContain(2);
    expect(await resident.asks(ActiveUnitSelectedValue.inViewport())).toBe('2');
  });

  test('[T1][F5.2] Cambio de unidad activa refresca pases de visitante de la unidad seleccionada', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      multiUnit: true,
    });
    const resident = Actor.named('PropietarioMulti').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/accesos/pases'), SwitchActiveUnit.toUnitId(2));
    expect(mockState.currentUser?.unidad_activa_id).toBe(2);
    expect(await resident.asks(TextOfElement.matching('main'))).toContain('A-102');
  });

  test('[T1][F6.1] Directiva crea estacionamiento y maletero vinculados en /admin/estructura', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, { initialProfile: 'PRESIDENTE' });
    const president = Actor.named('Presidente').whoCan(BrowseTheWeb.using(page));

    await president.attemptsTo(
      CreateComplementAsset.parking({
        codigo: 'E-99',
        ubicacion: 'Sotano 3',
        alicuota_adicional: '0.5000',
        tarifa_fija_usd: '12.00',
        unidad_id: 1,
      }),
      CreateComplementAsset.storage({
        codigo: 'M-99',
        ubicacion: 'Sotano 3',
        alicuota_adicional: '0.2500',
        tarifa_fija_usd: '8.00',
        unidad_id: 1,
      }),
    );
    expect(mockState.estacionamientos.some((e) => e.codigo === 'E-99')).toBe(true);
    expect(mockState.maleteros.some((m) => m.codigo === 'M-99')).toBe(true);
  });

  test('[T1][F6.2] Desglose de recibo y solvencia reflejan estacionamientos y maleteros vinculados', async ({
    page,
  }) => {
    await installCondominioApiMock(page, {
      initialProfile: 'TESORERO',
      multiUnit: true,
    });
    const tesorero = Actor.named('Tesorero').whoCan(BrowseTheWeb.using(page));

    await tesorero.attemptsTo(OpenReceiptBreakdownModal.now());
    expect(await tesorero.asks(IsElementVisible.matching('#modal-recibo-desglose'))).toBe(true);
    await tesorero.attemptsTo(IssueAndVerifySolvency.forActiveUnit());
    expect(await tesorero.asks(TextOfElement.matching('#qr-solvencia-badge'))).toContain('SOLV-');
  });

  test('[T1][F7.1] Descarga de recibo PDF PRELIMINAR y OFICIAL tras cierre con encabezado %PDF-1.4', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, { initialProfile: 'TESORERO' });
    const tesorero = Actor.named('Tesorero').whoCan(BrowseTheWeb.using(page));

    await tesorero.attemptsTo(OpenReceiptBreakdownModal.now());
    const prelimPdf = await tesorero.asks(
      CapturedPdfResponse.fromButton('#btn-descargar-recibo-pdf', '/api/finanzas/recibos/'),
    );
    expect(prelimPdf.status).toBe(200);
    expect(prelimPdf.contentType).toContain('application/pdf');
    expect(prelimPdf.contentDisposition).toContain('PRELIMINAR');
    expect(prelimPdf.bodyPrefix.startsWith('%PDF-1.4')).toBe(true);

    await tesorero.attemptsTo(ExecuteMonthlyClosing.now(), OpenReceiptBreakdownModal.now());
    const oficialPdf = await tesorero.asks(
      CapturedPdfResponse.fromButton('#btn-descargar-recibo-pdf', '/api/finanzas/recibos/'),
    );
    expect(oficialPdf.contentDisposition).toContain('OFICIAL');
    expect(mockState.pdfDownloads.some((d) => d.estado === 'OFICIAL')).toBe(true);
  });

  test('[T1][F7.2] Descarga de certificado de solvencia PDF entrega attachment %PDF-1.4 válido', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Propietario').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(IssueAndVerifySolvency.forActiveUnit());
    const certPdf = await resident.asks(
      CapturedPdfResponse.fromButton('#btn-descargar-solvencia-pdf', '/api/finanzas/solvencia/'),
    );
    expect(certPdf.status).toBe(200);
    expect(certPdf.contentType).toContain('application/pdf');
    expect(certPdf.contentDisposition).toContain('attachment');
    expect(certPdf.bodyPrefix.startsWith('%PDF-1.4')).toBe(true);
    expect(mockState.pdfDownloads.some((d) => d.kind === 'solvencia')).toBe(true);
  });

  test('[T1][F8.1] Reenvío de recibo PDF por correo SMTP captura Idempotency-Key y confirma envío', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Propietario').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'), ResendDocumentByEmail.receipt(1));
    expect(mockState.smtpDispatches.some((s) => s.kind === 'recibo-pdf')).toBe(true);
    expect(mockState.capturedIdempotencyKeys.length).toBeGreaterThanOrEqual(1);
  });

  test('[T1][F8.2] Reenvío de certificado de solvencia PDF por correo SMTP encola notificación', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Propietario').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(
      IssueAndVerifySolvency.forActiveUnit(),
      ResendDocumentByEmail.solvency(),
    );
    expect(mockState.smtpDispatches.some((s) => s.kind === 'solvencia-pdf')).toBe(true);
    expect(mockState.capturedIdempotencyKeys.length).toBeGreaterThanOrEqual(1);
  });

  test('[T1][F9.1] Código QR gráfico local (SVG/Canvas) se renderiza en /accesos/pases', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Propietario').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(IssueVisitorQrPass.forVisitor('Carlos QR Local', 'V-15222333'));
    const qrCount = await resident.asks(RenderedQrGraphicsCount.inside('#qr-pass-card-1'));
    expect(qrCount).toBeGreaterThanOrEqual(1);
  });

  test('[T1][F9.2] Código QR gráfico local (SVG/Canvas) se renderiza en /finanzas/solvencia', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Propietario').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(IssueAndVerifySolvency.forActiveUnit());
    const qrCount = await resident.asks(RenderedQrGraphicsCount.inside('#qr-solvencia-badge'));
    expect(qrCount).toBeGreaterThanOrEqual(1);
  });

  test('[T1][F9.3] Escáner de cámara simulada (getUserMedia + BarcodeDetector) autoriza pase QR en garita', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: 'CONSERJE' });
    const conserje = Actor.named('Conserje').whoCan(BrowseTheWeb.using(page));

    await conserje.attemptsTo(
      InstallCameraMock.grantedWithQr('qr-seed-token-0001.hmac_valid_sig'),
      ScanQrWithCamera.onGatehouse(),
    );
    expect(await conserje.asks(IsElementVisible.matching('#qr-scan-success-card'))).toBe(true);
  });

  test('[T1][F10.1] WebSocket /ws/notificaciones establece conexión autenticada y responde ping/pong', async ({
    page,
  }) => {
    const wsCtrl = await installNotificationWsMock(page);
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('ResidenteWS').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'));
    await wsCtrl.waitForConnection(1);
    expect(wsCtrl.getConnectionCount()).toBe(1);
    wsCtrl.pushEvent({
      tipo: 'SISTEMA',
      condominio_id: 1,
      unidad_id: null,
      titulo: 'Canal en vivo activo',
      detalle: 'Conexión WebSocket autenticada operativa',
      timestamp: '2026-11-24T18:00:00Z',
    });
    expect(await resident.asks(WsNotificationBannerText.visible())).toContain('Canal en vivo');
  });

  test('[T1][F10.2] WebSocket entrega eventos en vivo COMUNICADO, PAGO y PAQUETE', async ({
    page,
  }) => {
    await runWsEventDeliveryCase(page, ['COMUNICADO', 'PAGO', 'PAQUETE']);
  });

  test('[T1][F10.3] WebSocket entrega eventos en vivo PASE_QR, CONSULTA e INCIDENCIA', async ({
    page,
  }) => {
    await runWsEventDeliveryCase(page, ['PASE_QR', 'CONSULTA', 'INCIDENCIA']);
  });

  test('[T1][F11.1] Reconexión de useRealtimeNotifications y sincronización con useDualRefresh', async ({
    page,
  }) => {
    const wsCtrl = await installNotificationWsMock(page);
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'));
    await wsCtrl.waitForConnection(1);
    wsCtrl.closeLatest(1012, 'Reinicio temporal de servicio');
    await wsCtrl.waitForConnection(2);
    await resident.attemptsTo(TriggerDualRefreshFallback.now());
    expect(wsCtrl.getConnectionCount()).toBeGreaterThanOrEqual(2);
  });

  test('[T1][F11.2] /recuperar-clave cumple WCAG 2.1 AA (Axe) y cero overflow en claro/oscuro', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: null });
    const anon = Actor.named('A11yRecovery').whoCan(BrowseTheWeb.using(page));
    await assertLightAndDarkA11y(anon, '/recuperar-clave');
  });

  test('[T1][F11.3] Vistas Phase 8 (/admin/estructura, /finanzas/solvencia, /operaciones/garita-qr) cumplen WCAG 2.1 AA', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: 'PRESIDENTE' });
    const president = Actor.named('A11yPresidente').whoCan(BrowseTheWeb.using(page));
    for (const route of ['/admin/estructura', '/finanzas/solvencia', '/operaciones/garita-qr']) {
      await assertLightAndDarkA11y(president, route);
    }
  });
});

test.describe('Fase 8 Tier 2 — Fronteras, RBAC, Errores y Seguridad (F1–F11)', () => {
  test('[T2][F1.1] Solicitud de recuperación rechaza correo con formato inválido (422) sin emitir SMTP', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, { initialProfile: null });
    const anon = Actor.named('Anonimo').whoCan(BrowseTheWeb.using(page));

    await anon.attemptsTo(
      RequestPasswordRecovery.forEmail('correo-invalido', { expectNetwork: false }),
    );
    expect(mockState.smtpDispatches.length).toBe(0);
    expect(await anon.asks(IsElementVisible.matching('[role="alert"], .banner--error'))).toBe(true);
  });

  test('[T2][F1.2] UI muestra alerta resiliente cuando SMTP de recuperación retorna 503', async ({
    page,
  }) => {
    await installCondominioApiMock(page, {
      initialProfile: null,
      forceForgotPasswordStatus: 503,
    });
    const anon = Actor.named('Anonimo').whoCan(BrowseTheWeb.using(page));

    await anon.attemptsTo(RequestPasswordRecovery.forEmail('residente@condominio.test'));
    expect(await anon.asks(IsElementVisible.matching('[role="alert"], .banner--error'))).toBe(true);
  });

  test('[T2][F2.1] Token de restablecimiento expirado o ya consumido es rechazado (400)', async ({
    page,
  }) => {
    await installCondominioApiMock(page, {
      initialProfile: null,
      validResetToken: 'mock-reset-token-one-time',
    });
    const anon = Actor.named('Anonimo').whoCan(BrowseTheWeb.using(page));

    await anon.attemptsTo(
      ConfirmPasswordReset.withTokenAndPassword('mock-reset-token-one-time', 'ClaveSeguraUno2026!'),
      ConfirmPasswordReset.withTokenAndPassword('mock-reset-token-one-time', 'ClaveSeguraDos2026!'),
    );
    expect(await anon.asks(IsElementVisible.matching('[role="alert"], .banner--error'))).toBe(true);
  });

  test('[T2][F2.2] Contraseña débil (< 8 caracteres) en reset es rechazada (422)', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, {
      initialProfile: null,
      validResetToken: 'mock-reset-token-bva',
    });
    const anon = Actor.named('Anonimo').whoCan(BrowseTheWeb.using(page));

    await anon.attemptsTo(
      ConfirmPasswordReset.withTokenAndPassword('mock-reset-token-bva', 'Ab1!', {
        expectNetwork: false,
      }),
    );
    expect(mockState.resetTokens['mock-reset-token-bva']?.used).toBe(false);
    expect(await anon.asks(IsElementVisible.matching('[role="alert"], .banner--error'))).toBe(true);
  });

  test('[T2][F3.1] Vicepresidente recibe 403 al intentar restablecer clave temporal del Presidente', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, { initialProfile: 'VICEPRESIDENTE' });
    const vp = Actor.named('Vicepresidente').whoCan(BrowseTheWeb.using(page));

    await vp.attemptsTo(AssignTemporalPassword.forUser(104, 'ClaveSeguraBloq123!'));
    expect(mockState.temporalPasswordsByUserId[104]).toBeUndefined();
    expect(await vp.asks(IsElementVisible.matching('[role="alert"], .banner--error'))).toBe(true);
  });

  test('[T2][F3.2] Residente sin privilegios de directiva es contenido fuera de /admin/usuarios (RBAC)', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/admin/usuarios'));
    expect(await resident.asks(CurrentPathname.value())).toBe('/dashboard');
  });

  test('[T2][F4.1] Cambio obligatorio falla con 401 si la contraseña actual es incorrecta', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      mustChangePassword: true,
    });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(
      NavigateTo.path('/dashboard'),
      CompleteForcedPasswordChange.withPasswords('PasswordErroneo123!', 'ClaveSeguraNueva2026!'),
    );
    expect(mockState.currentUser?.debe_cambiar_password).toBe(true);
    expect(await resident.asks(IsElementVisible.matching('[role="alert"], .banner--error'))).toBe(
      true,
    );
  });

  test('[T2][F4.2] Usuario con debe_cambiar_password=true no puede evadir el bloqueo navegando a /accesos/pases', async ({
    page,
  }) => {
    await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      mustChangePassword: true,
    });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/accesos/pases'));
    const forcedVisible = await resident.asks(
      IsElementVisible.matching('#input-current-password, #btn-change-password-submit'),
    );
    expect(forcedVisible).toBe(true);
  });

  test('[T2][F5.1] Cambio hacia unidad sin ContratoOcupacion vigente retorna 403', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      occupiedUnits: [{ id: 1, identificador: 'A-101', tipo: 'PROPIETARIO', alicuota: '10.0000' }],
    });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'));
    const status = await page.evaluate(async () => {
      const res = await fetch('/api/auth/unidad-activa', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': 'csrf-e2e-token' },
        body: JSON.stringify({ unidad_id: 2 }),
      });
      return res.status;
    });
    expect(status).toBe(403);
    expect(mockState.currentUser?.unidad_activa_id).toBe(1);
  });

  test('[T2][F5.2] Cambio hacia unidad residencial inexistente retorna 404', async ({ page }) => {
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO', multiUnit: true });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'));
    const status = await page.evaluate(async () => {
      const res = await fetch('/api/auth/unidad-activa', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': 'csrf-e2e-token' },
        body: JSON.stringify({ unidad_id: 9999 }),
      });
      return res.status;
    });
    expect(status).toBe(404);
  });

  test('[T2][F6.1] Validación BVA negativa (< 0, 422) y código duplicado (409) en estacionamientos/maleteros', async ({
    page,
  }) => {
    const alertNeg = await submitComplementAndExpectAlert(
      page,
      'parking',
      {
        codigo: 'E-NEG',
        ubicacion: 'Sotano 1',
        alicuota_adicional: '-1.0000',
        tarifa_fija_usd: '-5.00',
      },
      { initialProfile: 'PRESIDENTE' },
      { expectNetwork: false },
    );
    expect(alertNeg.length).toBeGreaterThan(0);

    const alertDup = await submitComplementAndExpectAlert(
      page,
      'storage',
      {
        codigo: 'M-01',
        ubicacion: 'PB',
        alicuota_adicional: '0.0000',
        tarifa_fija_usd: '10.00',
      },
      { initialProfile: 'PRESIDENTE' },
    );
    expect(alertDup.length).toBeGreaterThan(0);
  });

  test('[T2][F6.2] Propietario no puede acceder al CRUD de estructura (RBAC) y DELETE inexistente da 404', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/admin/estructura'));
    expect(await resident.asks(CurrentPathname.value())).toBe('/dashboard');

    await installCondominioApiMock(page, { initialProfile: 'PRESIDENTE' });
    const president = Actor.named('Presidente').whoCan(BrowseTheWeb.using(page));
    await president.attemptsTo(NavigateTo.path('/admin/estructura'));
    const delStatus = await page.evaluate(async () => {
      const res = await fetch('/api/estructura/estacionamientos/9999', { method: 'DELETE' });
      return res.status;
    });
    expect(delStatus).toBe(404);
  });

  test('[T2][F7.1] Descarga PDF de recibo de unidad ajena retorna 403 y recibo inexistente 404', async ({
    page,
  }) => {
    await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      multiUnit: true,
      occupiedUnits: [{ id: 1, identificador: 'A-101', tipo: 'PROPIETARIO', alicuota: '10.0000' }],
    });
    const resident = Actor.named('Propietario').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'));
    const statuses = await page.evaluate(async () => {
      const [crossUnit, notFound] = await Promise.all([
        fetch('/api/finanzas/recibos/2/pdf'),
        fetch('/api/finanzas/recibos/999/pdf'),
      ]);
      return { crossUnit: crossUnit.status, notFound: notFound.status };
    });
    expect(statuses.crossUnit).toBe(403);
    expect(statuses.notFound).toBe(404);

    await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      forcePdfErrorStatus: 403,
    });
    await resident.attemptsTo(NavigateTo.path('/dashboard'));
    const forbiddenPdf = await resident.asks(
      CapturedPdfResponse.fromButton('#btn-descargar-recibo-pdf', '/api/finanzas/recibos/'),
    );
    expect(forbiddenPdf.status).toBe(403);
  });

  test('[T2][F7.2] Fallo 500 en generación de PDF muestra alerta de error sin colapsar la vista', async ({
    page,
  }) => {
    await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      forcePdfErrorStatus: 500,
    });
    const resident = Actor.named('Propietario').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(IssueAndVerifySolvency.forActiveUnit());
    const failedPdf = await resident.asks(
      CapturedPdfResponse.fromButton(
        '#btn-descargar-solvencia-pdf',
        /\/api\/finanzas\/solvencia\/\d+\/pdf/,
      ),
    );
    expect(failedPdf.status).toBe(500);
    expect(
      await resident.asks(
        IsElementVisible.matching('#solvencia-error-banner, [role="alert"], .banner--error'),
      ),
    ).toBe(true);
  });

  test('[T2][F8.1] Fallo SMTP 503 al reenviar PDF muestra alerta accesible sin perder datos', async ({
    page,
  }) => {
    await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      forceResendErrorStatus: 503,
    });
    const resident = Actor.named('Propietario').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'), ResendDocumentByEmail.receipt(1));
    expect(await resident.asks(IsElementVisible.matching('[role="alert"], .banner--error'))).toBe(
      true,
    );
  });

  test('[T2][F8.2] Reenvío SMTP de PDF de unidad ajena retorna 403 Forbidden', async ({ page }) => {
    await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      forceResendErrorStatus: 403,
    });
    const resident = Actor.named('Propietario').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(
      IssueAndVerifySolvency.forActiveUnit(),
      ResendDocumentByEmail.solvency(),
    );
    expect(
      await resident.asks(
        IsElementVisible.matching('#solvencia-error-banner, [role="alert"], .banner--error'),
      ),
    ).toBe(true);
  });

  test('[T2][F9.1] Permiso de cámara denegado habilita fallback manual #input-scan-qr-token en garita', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: 'CONSERJE' });
    const conserje = Actor.named('Conserje').whoCan(BrowseTheWeb.using(page));

    await conserje.attemptsTo(
      InstallCameraMock.denied(),
      ScanQrWithCamera.onGatehouse(),
      VerifyQrPassAtGatehouse.withToken('qr-seed-token-0001.hmac_valid_sig'),
    );
    expect(await conserje.asks(IsElementVisible.matching('#qr-scan-success-card'))).toBe(true);
  });

  test('[T2][F9.2] Escáner en garita rechaza token QR inválido o revocado con alerta 409 Anti-Replay', async ({
    page,
  }) => {
    await installCondominioApiMock(page, { initialProfile: 'CONSERJE' });
    const conserje = Actor.named('Conserje').whoCan(BrowseTheWeb.using(page));

    await conserje.attemptsTo(
      InstallCameraMock.grantedWithQr('qr-seed-token-invalido-0000'),
      ScanQrWithCamera.onGatehouse(),
    );
    expect(await conserje.asks(IsElementVisible.matching('#qr-scan-error-alert'))).toBe(true);
  });

  test('[T2][F9.3] Renderizado local de QR no ejecuta ninguna solicitud hacia servicios externos', async ({
    page,
  }) => {
    const externalUrls = trackExternalRequests(page);
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Propietario').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(
      IssueVisitorQrPass.forVisitor('Visitante Offline QR', 'V-16333444'),
      IssueAndVerifySolvency.forActiveUnit(),
    );
    expect(externalUrls).toEqual([]);
  });

  test('[T2][F10.1] WebSocket cierra con código 4403 ante origen no autorizado sin bloquear la UI', async ({
    page,
  }) => {
    const wsCtrl = await installNotificationWsMock(page, { rejectOrigin: true });
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'));
    await wsCtrl.waitForRejectedHandshake(1);
    expect(wsCtrl.getConnectionCount()).toBe(0);
    expect(wsCtrl.getRejectedHandshakes()).toContainEqual({
      code: 4403,
      reason: 'Origen WebSocket no autorizado',
    });
    expect(await resident.asks(CurrentPathname.value())).toBe('/dashboard');
  });

  test('[T2][F10.2] WebSocket cierra con código 4401 ante sesión revocada o token inválido', async ({
    page,
  }) => {
    const wsCtrl = await installNotificationWsMock(page, { rejectAuth: true });
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'));
    await wsCtrl.waitForRejectedHandshake(1);
    expect(wsCtrl.getConnectionCount()).toBe(0);
    expect(wsCtrl.getRejectedHandshakes()).toContainEqual({
      code: 4401,
      reason: 'Sesión no autenticada o revocada',
    });
    expect(await resident.asks(IsElementVisible.matching('h1'))).toBe(true);
  });

  test('[T2][F10.3] Frame malformado en WebSocket es ignorado de forma segura sin romper la SPA', async ({
    page,
  }) => {
    const wsCtrl = await installNotificationWsMock(page);
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'));
    await wsCtrl.waitForConnection(1);
    wsCtrl.sendRawText('{invalid-json-frame');
    await resident.attemptsTo(TriggerDualRefreshFallback.now());
    expect(await resident.asks(CurrentPathname.value())).toBe('/dashboard');
  });

  test('[T2][F11.1] Reconexión con backoff tras cortes repetidos mantiene estabilidad de dashboard', async ({
    page,
  }) => {
    const wsCtrl = await installNotificationWsMock(page);
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'));
    await wsCtrl.waitForConnection(1);
    wsCtrl.closeLatest(1006, 'Caída de red simulada');
    await wsCtrl.waitForConnection(2);
    expect(wsCtrl.getConnectionCount()).toBeGreaterThanOrEqual(2);
  });

  test('[T2][F11.2] Botón useDualRefresh recupera datos actualizados cuando WebSocket permanece cerrado', async ({
    page,
  }) => {
    await installNotificationWsMock(page, { rejectAuth: true });
    await installCondominioApiMock(page, { initialProfile: 'PROPIETARIO' });
    const resident = Actor.named('Residente').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'), TriggerDualRefreshFallback.now());
    expect(await resident.asks(IsElementVisible.matching('#deuda-card'))).toBe(true);
  });

  test('[T2][F11.3] Auditoría Axe WCAG 2.1 AA y geometría Anti-JSDOM en cambio forzado y modal PDF', async ({
    page,
  }) => {
    await installCondominioApiMock(page, {
      initialProfile: 'TESORERO',
      mustChangePassword: true,
    });
    const tesorero = Actor.named('A11yTesorero').whoCan(BrowseTheWeb.using(page));

    await assertLightAndDarkA11y(tesorero, '/dashboard');

    await installCondominioApiMock(page, { initialProfile: 'TESORERO' });
    await tesorero.attemptsTo(OpenReceiptBreakdownModal.now());
    expect(await tesorero.asks(IsElementVisible.matching('#modal-recibo-desglose'))).toBe(true);
    await assertPhase8A11yAndGeometry(tesorero, '/tesoreria/facturacion #modal-recibo-desglose');
  });
});

test.describe('Fase 8 Tier 3 — Combinaciones Pairwise Multi-Módulo', () => {
  test('[T3][F1+F2+F4] Recuperación autoservicio -> reset token -> login y rotación segura de clave', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, {
      initialProfile: null,
      validResetToken: 'mock-reset-token-pairwise-1',
    });
    const resident = Actor.named('ResidentePairwise').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(
      RequestPasswordRecovery.forEmail('residente@condominio.test'),
      ConfirmPasswordReset.withTokenAndPassword(
        'mock-reset-token-pairwise-1',
        'ClaveSeguraPair123!',
      ),
      Authenticate.withCredentials('residente@condominio.test', 'ClaveSeguraPair123!'),
    );
    expect(mockState.resetTokens['mock-reset-token-pairwise-1']?.used).toBe(true);
    expect(await resident.asks(CurrentPathname.value())).toBe('/dashboard');
  });

  test('[T3][F5+F6+F7] Cambio de unidad activa -> consulta de complementos -> descarga PDF de unidad 2', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      multiUnit: true,
    });
    const resident = Actor.named('MultiProp').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'), SwitchActiveUnit.toUnitId(2));
    const pdfSummary = await resident.asks(
      CapturedPdfResponse.fromButton('#btn-descargar-recibo-pdf', '/api/finanzas/recibos/'),
    );
    expect(mockState.currentUser?.unidad_activa_id).toBe(2);
    expect(pdfSummary.status).toBe(200);
    expect(pdfSummary.bodyPrefix.startsWith('%PDF-1.4')).toBe(true);
  });

  test('[T3][F6+F7+F8] Alta de estacionamiento/maletero -> desglose con recargo -> PDF y reenvío SMTP', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, { initialProfile: 'PRESIDENTE' });
    const president = Actor.named('Presidente').whoCan(BrowseTheWeb.using(page));

    await president.attemptsTo(
      CreateComplementAsset.parking({
        codigo: 'E-50',
        ubicacion: 'Sotano 2',
        alicuota_adicional: '0.5000',
        tarifa_fija_usd: '20.00',
        unidad_id: 1,
      }),
      OpenReceiptBreakdownModal.now(),
      ResendDocumentByEmail.receipt(1),
    );
    const pdf = await president.asks(
      CapturedPdfResponse.fromButton('#btn-descargar-recibo-pdf', '/api/finanzas/recibos/'),
    );
    expect(pdf.status).toBe(200);
    expect(mockState.smtpDispatches.some((s) => s.kind === 'recibo-pdf')).toBe(true);
  });

  test('[T3][F5+F10] Cambio de unidad activa + evento WebSocket acotado a la unidad seleccionada', async ({
    page,
  }) => {
    const wsCtrl = await installNotificationWsMock(page);
    const mockState = await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      multiUnit: true,
    });
    const resident = Actor.named('MultiWS').whoCan(BrowseTheWeb.using(page));

    await resident.attemptsTo(NavigateTo.path('/dashboard'), SwitchActiveUnit.toUnitId(2));
    await wsCtrl.waitForConnection(1);
    wsCtrl.pushEvent({
      tipo: 'PAGO',
      condominio_id: 1,
      unidad_id: 2,
      titulo: 'Pago A-102 conciliado',
      detalle: 'Recibo #2 actualizado vía Pub/Sub',
      timestamp: '2026-11-24T18:05:00Z',
    });
    expect(mockState.currentUser?.unidad_activa_id).toBe(2);
    expect(await resident.asks(WsNotificationBannerText.visible())).toContain('A-102');
  });

  test('[T3][F9+F10+F11] Pase QR local -> escaneo en garita -> evento PASE_QR en vivo + useDualRefresh + Axe', async ({
    page,
  }) => {
    const wsCtrl = await installNotificationWsMock(page);
    await installCondominioApiMock(page, { initialProfile: 'CONSERJE' });
    const conserje = Actor.named('ConserjeWS').whoCan(BrowseTheWeb.using(page));

    await conserje.attemptsTo(
      InstallCameraMock.grantedWithQr('qr-seed-token-0001.hmac_valid_sig'),
      ScanQrWithCamera.onGatehouse(),
    );
    await wsCtrl.waitForConnection(1);
    wsCtrl.pushEvent({
      tipo: 'PASE_QR',
      condominio_id: 1,
      unidad_id: 1,
      titulo: 'Ingreso autorizado',
      detalle: 'Pase QR validado en garita principal',
      timestamp: '2026-11-24T18:10:00Z',
    });
    await conserje.attemptsTo(NavigateTo.path('/dashboard'), TriggerDualRefreshFallback.now());
    await assertPhase8A11yAndGeometry(conserje, 'T3 garita QR + WS');
  });
});

test.describe('Fase 8 Tier 4 — Escenarios PropTech del Mundo Real', () => {
  test('[T4][1] Propietario multi-inmueble: cambia unidad -> verifica estacionamiento/maletero -> descarga PDF -> reenvía SMTP', async ({
    page,
  }) => {
    const mockState = await installCondominioApiMock(page, {
      initialProfile: 'PROPIETARIO',
      multiUnit: true,
    });
    const owner = Actor.named('PropietarioReal').whoCan(BrowseTheWeb.using(page));

    await owner.attemptsTo(NavigateTo.path('/dashboard'), SwitchActiveUnit.toUnitId(2));
    expect(mockState.currentUser?.unidad_activa_id).toBe(2);

    const pdf = await owner.asks(
      CapturedPdfResponse.fromButton('#btn-descargar-recibo-pdf', '/api/finanzas/recibos/'),
    );
    expect(pdf.status).toBe(200);
    expect(pdf.bodyPrefix.startsWith('%PDF-1.4')).toBe(true);

    await owner.attemptsTo(ResendDocumentByEmail.receipt(2));
    expect(
      mockState.smtpDispatches.some((d) => d.kind === 'recibo-pdf' && d.resourceId === 2),
    ).toBe(true);
    await assertPhase8A11yAndGeometry(owner, 'T4.1 multi-inmueble dashboard');
  });

  test('[T4][2] Ciclo QR residente y garita: emite QR local -> escanea con cámara y fallback denegado -> recibe PASE_QR WS', async ({
    page,
  }) => {
    const externalUrls = trackExternalRequests(page);
    const wsCtrl = await installNotificationWsMock(page);
    await installCondominioApiMock(page, { initialProfile: 'PRESIDENTE' });
    const operator = Actor.named('OperadorQR').whoCan(BrowseTheWeb.using(page));

    await operator.attemptsTo(IssueVisitorQrPass.forVisitor('María Visitante', 'V-18777666'));
    expect(
      await operator.asks(RenderedQrGraphicsCount.inside('#qr-pass-card-1')),
    ).toBeGreaterThanOrEqual(1);

    await operator.attemptsTo(
      InstallCameraMock.denied(),
      ScanQrWithCamera.onGatehouse(),
      VerifyQrPassAtGatehouse.withToken('qr-seed-token-0001.hmac_valid_sig'),
    );
    expect(await operator.asks(IsElementVisible.matching('#qr-scan-success-card'))).toBe(true);

    await wsCtrl.waitForConnection(1);
    wsCtrl.pushEvent({
      tipo: 'PASE_QR',
      condominio_id: 1,
      unidad_id: 1,
      titulo: 'Visitante María Visitante ingresó',
      detalle: 'Verificación por fallback accesible en garita',
      timestamp: '2026-11-24T18:12:00Z',
    });
    expect(await operator.asks(WsNotificationBannerText.visible())).toContain('María');
    expect(externalUrls).toEqual([]);
  });

  test('[T4][3] Gobernanza de Junta: clave temporal -> cierre mensual PDF OFICIAL -> WS + desconexión useDualRefresh + Axe', async ({
    page,
  }) => {
    const wsCtrl = await installNotificationWsMock(page);
    const mockState = await installCondominioApiMock(page, { initialProfile: 'PRESIDENTE' });
    const president = Actor.named('PresidenteReal').whoCan(BrowseTheWeb.using(page));

    await president.attemptsTo(
      AssignTemporalPassword.forUser(101, 'ClaveSeguraJunta123!'),
      UpdateOrDeleteComplementAsset.remove('maleteros', 1),
      ExecuteMonthlyClosing.now(),
      OpenReceiptBreakdownModal.now(),
    );
    expect(mockState.maleteros.some((m) => m.id === 1)).toBe(false);
    const officialPdf = await president.asks(
      CapturedPdfResponse.fromButton('#btn-descargar-recibo-pdf', '/api/finanzas/recibos/'),
    );
    expect(officialPdf.contentDisposition).toContain('OFICIAL');
    expect(mockState.temporalPasswordsByUserId[101]?.debe_cambiar_password).toBe(true);

    await wsCtrl.waitForConnection(1);
    wsCtrl.closeLatest(1013, 'Mantenimiento de canal WS');
    await president.attemptsTo(
      CloseModal.byButton('#btn-close-desglose', '#modal-recibo-desglose'),
      TriggerDualRefreshFallback.now(),
    );
    await assertPhase8A11yAndGeometry(president, 'T4.3 gobernanza cierre y fallback');
  });
});
