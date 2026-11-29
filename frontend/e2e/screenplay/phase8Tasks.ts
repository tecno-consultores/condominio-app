// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import type { Locator, Page } from '@playwright/test';
import { waitForDialogSettled, waitForPaintSettled, type Actor, type Task } from './core';
import { OpenMobileNavDrawer } from './tasks';

export interface ComplementFormInput {
  codigo: string;
  ubicacion: string;
  alicuota_adicional: string;
  tarifa_fija_usd: string;
  unidad_id?: number;
  tipo?: string;
}

export interface SubmitBehaviorOptions {
  expectNetwork?: boolean;
}

const VALIDATION_ERROR_SELECTOR =
  '#estructura-error-banner, #solvencia-error-banner, [role="alert"], .banner--error, .field-error, [aria-invalid="true"]';

async function clickAndAwaitMutationOrValidation(
  page: Page,
  clickTarget: Locator,
  urlPattern: string | RegExp,
  method: 'POST' | 'PUT' | 'DELETE',
  expectNetwork = true,
): Promise<void> {
  const matchesResponse = (res: {
    url: () => string;
    request: () => { method: () => string };
  }): boolean => {
    if (res.request().method() !== method) return false;
    const url = res.url();
    return typeof urlPattern === 'string' ? url.includes(urlPattern) : urlPattern.test(url);
  };
  if (expectNetwork) {
    const responsePromise = page.waitForResponse(matchesResponse);
    await clickTarget.click();
    await responsePromise;
    await waitForPaintSettled(page);
    return;
  }
  const boundedResponse = page
    .waitForResponse(matchesResponse, { timeout: 2500 })
    .catch(() => undefined);
  const validationWait = page
    .locator(VALIDATION_ERROR_SELECTOR)
    .first()
    .waitFor({ state: 'visible', timeout: 2500 })
    .catch(() => undefined);
  await clickTarget.click();
  await Promise.race([boundedResponse, validationWait]);
  await waitForPaintSettled(page);
}

function getMobileBreakpoint(page: Page): boolean {
  return (page.viewportSize()?.width ?? 1440) < 768;
}

function resolveUnitSelector(page: Page): Locator {
  if (getMobileBreakpoint(page)) {
    return page
      .locator('#mobile-nav-drawer select[aria-label*="unidad" i]')
      .or(page.locator('#mobile-nav-drawer [data-testid="unit-selector"]'))
      .or(page.locator('#mobile-unit-selector'))
      .first();
  }
  return page
    .locator('#desktop-sidebar select[aria-label*="unidad" i]')
    .or(page.locator('#desktop-sidebar [data-testid="unit-selector"]'))
    .or(page.locator('#desktop-unit-selector'))
    .first();
}

export class NavigateViaLoginForgotLink implements Task {
  readonly description = 'navegar al flujo de recuperación desde el enlace de /login';

  static now(): NavigateViaLoginForgotLink {
    return new NavigateViaLoginForgotLink();
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    await page.goto('/login', { waitUntil: 'domcontentloaded' });
    const forgotLink = page
      .getByRole('link', { name: /olvid|recuperar/i })
      .or(page.locator('#link-forgot-password'))
      .first();
    await forgotLink.click();
    await page.waitForURL('**/recuperar-clave');
    await page.locator('h1').first().waitFor({ state: 'visible' });
  }
}

export class RequestPasswordRecovery implements Task {
  readonly description: string;

  private constructor(
    private readonly correo: string,
    private readonly expectNetwork = true,
  ) {
    this.description = `solicitar recuperación de contraseña para ${correo}`;
  }

  static forEmail(correo: string, options?: SubmitBehaviorOptions): RequestPasswordRecovery {
    return new RequestPasswordRecovery(correo, options?.expectNetwork ?? true);
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    if (!page.url().includes('/recuperar-clave')) {
      await page.goto('/recuperar-clave', { waitUntil: 'domcontentloaded' });
      await page.locator('h1').first().waitFor({ state: 'visible' });
    }
    const emailInput = page
      .getByLabel(/correo/i)
      .or(page.locator('#input-forgot-email'))
      .first();
    await emailInput.fill(this.correo);
    const submitBtn = page
      .getByRole('button', { name: /enviar|solicitar|recuperar/i })
      .or(page.locator('#btn-forgot-submit'))
      .first();
    await clickAndAwaitMutationOrValidation(
      page,
      submitBtn,
      '/api/auth/forgot-password',
      'POST',
      this.expectNetwork,
    );
  }
}

export class ConfirmPasswordReset implements Task {
  readonly description = 'confirmar restablecimiento de contraseña con token';

  private constructor(
    private readonly token: string,
    private readonly nuevaPassword: string,
    private readonly expectNetwork = true,
  ) {}

  static withTokenAndPassword(
    token: string,
    nuevaPassword: string,
    options?: SubmitBehaviorOptions,
  ): ConfirmPasswordReset {
    return new ConfirmPasswordReset(token, nuevaPassword, options?.expectNetwork ?? true);
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    if (!page.url().includes('/recuperar-clave')) {
      await page.goto('/recuperar-clave', { waitUntil: 'domcontentloaded' });
      await page.locator('h1').first().waitFor({ state: 'visible' });
    }
    const tokenInput = page.getByLabel(/token/i).or(page.locator('#input-reset-token')).first();
    await tokenInput.fill(this.token);
    const passInput = page
      .getByLabel(/nueva contraseña|nueva clave/i)
      .or(page.locator('#input-reset-password'))
      .first();
    await passInput.fill(this.nuevaPassword);
    const submitBtn = page
      .getByRole('button', { name: /restablecer|confirmar/i })
      .or(page.locator('#btn-reset-submit'))
      .first();
    await clickAndAwaitMutationOrValidation(
      page,
      submitBtn,
      '/api/auth/reset-password',
      'POST',
      this.expectNetwork,
    );
  }
}

export class AssignTemporalPassword implements Task {
  readonly description: string;

  private constructor(
    private readonly userId: number,
    private readonly temporalPassword: string,
    private readonly expectNetwork = true,
  ) {
    this.description = `asignar contraseña temporal al usuario ${userId}`;
  }

  static forUser(
    userId: number,
    temporalPassword: string,
    options?: SubmitBehaviorOptions,
  ): AssignTemporalPassword {
    return new AssignTemporalPassword(userId, temporalPassword, options?.expectNetwork ?? true);
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    await page.goto('/admin/usuarios', { waitUntil: 'domcontentloaded' });
    await page.locator('h1').first().waitFor({ state: 'visible' });
    const activosTab = page.locator('#tab-usuarios-activos');
    if (await activosTab.isVisible()) {
      await activosTab.click();
    }
    const trigger = page
      .locator(`[data-testid="btn-temp-reset-${this.userId}"], #btn-temp-reset-${this.userId}`)
      .or(page.getByRole('button', { name: /temporal|restablecer clave/i }))
      .first();
    await trigger.click();
    const pwdInput = page
      .locator(`#input-temp-password-${this.userId}, #input-temp-password`)
      .or(page.locator('input').and(page.getByLabel(/contraseña temporal|clave temporal/i)))
      .first();
    await pwdInput.fill(this.temporalPassword);
    const confirmBtn = page
      .getByRole('button', { name: /asignar|confirmar/i })
      .or(page.locator(`#btn-confirm-temp-reset-${this.userId}, #btn-confirm-temp-reset`))
      .first();
    await clickAndAwaitMutationOrValidation(
      page,
      confirmBtn,
      `/api/usuarios/${this.userId}/reset-password-temporal`,
      'POST',
      this.expectNetwork,
    );
  }
}

export class CompleteForcedPasswordChange implements Task {
  readonly description = 'completar cambio obligatorio de contraseña temporal';

  private constructor(
    private readonly actual: string,
    private readonly nueva: string,
    private readonly expectNetwork = true,
  ) {}

  static withPasswords(
    actual: string,
    nueva: string,
    options?: SubmitBehaviorOptions,
  ): CompleteForcedPasswordChange {
    return new CompleteForcedPasswordChange(actual, nueva, options?.expectNetwork ?? true);
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    const actualInput = page
      .getByLabel(/contraseña actual|clave actual/i)
      .or(page.locator('#input-current-password'))
      .first();
    await actualInput.fill(this.actual);
    const nuevaInput = page
      .getByLabel(/nueva contraseña|nueva clave/i)
      .or(page.locator('#input-new-password'))
      .first();
    await nuevaInput.fill(this.nueva);
    const submitBtn = page
      .getByRole('button', { name: /cambiar|actualizar|guardar/i })
      .or(page.locator('#btn-change-password-submit'))
      .first();
    await clickAndAwaitMutationOrValidation(
      page,
      submitBtn,
      '/api/auth/change-password',
      'POST',
      this.expectNetwork,
    );
  }
}

export class SwitchActiveUnit implements Task {
  readonly description: string;

  private constructor(private readonly unidadId: number) {
    this.description = `cambiar unidad activa hacia unidad ${unidadId}`;
  }

  static toUnitId(unidadId: number): SwitchActiveUnit {
    return new SwitchActiveUnit(unidadId);
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    const isMobile = getMobileBreakpoint(page);
    if (isMobile) {
      const standalone = await page
        .locator('#mobile-unit-selector')
        .first()
        .isVisible()
        .catch(() => false);
      const drawerVisible = await page
        .locator('#mobile-nav-drawer')
        .isVisible()
        .catch(() => false);
      if (!standalone && !drawerVisible) {
        await OpenMobileNavDrawer.now().performAs(actor);
      }
    }
    const selector = resolveUnitSelector(page);
    const responsePromise = page.waitForResponse(
      (res) => res.request().method() === 'PUT' && res.url().includes('/api/auth/unidad-activa'),
    );
    await selector.selectOption(String(this.unidadId));
    await responsePromise;
    if (isMobile) {
      const drawer = page.locator('#mobile-nav-drawer');
      if (await drawer.isVisible().catch(() => false)) {
        await page.locator('#btn-close-mobile-drawer').click();
        await drawer.waitFor({ state: 'hidden' });
      }
    }
    await waitForPaintSettled(page);
  }
}

export class CreateComplementAsset implements Task {
  readonly description: string;

  private constructor(
    private readonly kind: 'estacionamientos' | 'maleteros',
    private readonly input: ComplementFormInput,
    private readonly expectNetwork = true,
  ) {
    this.description = `crear ${kind} ${input.codigo}`;
  }

  static parking(
    input: ComplementFormInput,
    options?: SubmitBehaviorOptions,
  ): CreateComplementAsset {
    return new CreateComplementAsset('estacionamientos', input, options?.expectNetwork ?? true);
  }

  static storage(
    input: ComplementFormInput,
    options?: SubmitBehaviorOptions,
  ): CreateComplementAsset {
    return new CreateComplementAsset('maleteros', input, options?.expectNetwork ?? true);
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    if (new URL(page.url()).pathname !== '/admin/estructura') {
      await page.goto('/admin/estructura', { waitUntil: 'domcontentloaded' });
      await page.locator('h1').first().waitFor({ state: 'visible' });
    }
    const tabPattern = this.kind === 'estacionamientos' ? /estacionamiento/i : /maletero/i;
    const tabBtn = page.getByRole('tab', { name: tabPattern }).first();
    if (await tabBtn.isVisible().catch(() => false)) {
      await tabBtn.click();
    }
    const prefix = this.kind === 'estacionamientos' ? 'estacionamiento' : 'maletero';
    await page
      .locator(`#input-${prefix}-codigo`)
      .or(page.getByLabel(/código/i))
      .first()
      .fill(this.input.codigo);
    await page
      .locator(`#input-${prefix}-ubicacion`)
      .or(page.getByLabel(/ubicación/i))
      .first()
      .fill(this.input.ubicacion);
    await page
      .locator(`#input-${prefix}-alicuota`)
      .or(page.getByLabel(/alícuota/i))
      .first()
      .fill(this.input.alicuota_adicional);
    await page
      .locator(`#input-${prefix}-tarifa`)
      .or(page.getByLabel(/tarifa/i))
      .first()
      .fill(this.input.tarifa_fija_usd);
    if (this.input.unidad_id !== undefined) {
      const unitSelect = page
        .locator(`#select-${prefix}-unidad`)
        .or(page.locator('select').and(page.getByLabel(/unidad vinculada|unidad/i)))
        .first();
      if (await unitSelect.isVisible().catch(() => false)) {
        await unitSelect.selectOption(String(this.input.unidad_id));
      }
    }
    const submitBtn = page
      .locator(`#btn-submit-${prefix}`)
      .or(page.getByRole('button', { name: /agregar|crear|guardar/i }))
      .first();
    await clickAndAwaitMutationOrValidation(
      page,
      submitBtn,
      `/api/estructura/${this.kind}`,
      'POST',
      this.expectNetwork,
    );
  }
}

export class UpdateOrDeleteComplementAsset implements Task {
  readonly description: string;

  private constructor(
    private readonly mode: 'update' | 'delete',
    private readonly kind: 'estacionamientos' | 'maleteros',
    private readonly itemId: number,
    private readonly tarifa?: string,
  ) {
    this.description = `${mode} ${kind} #${itemId}`;
  }

  static updateTarifa(
    kind: 'estacionamientos' | 'maleteros',
    itemId: number,
    tarifa: string,
  ): UpdateOrDeleteComplementAsset {
    return new UpdateOrDeleteComplementAsset('update', kind, itemId, tarifa);
  }

  static remove(
    kind: 'estacionamientos' | 'maleteros',
    itemId: number,
  ): UpdateOrDeleteComplementAsset {
    return new UpdateOrDeleteComplementAsset('delete', kind, itemId);
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    if (new URL(page.url()).pathname !== '/admin/estructura') {
      await page.goto('/admin/estructura', { waitUntil: 'domcontentloaded' });
      await page.locator('h1').first().waitFor({ state: 'visible' });
    }
    const tabPattern = this.kind === 'estacionamientos' ? /estacionamiento/i : /maletero/i;
    const tabBtn = page.getByRole('tab', { name: tabPattern }).first();
    if (await tabBtn.isVisible().catch(() => false)) {
      await tabBtn.click();
    }
    const prefix = this.kind === 'estacionamientos' ? 'estacionamiento' : 'maletero';
    const expectedMethod = this.mode === 'delete' ? 'DELETE' : 'PUT';
    const responsePromise = page.waitForResponse(
      (res) =>
        res.request().method() === expectedMethod &&
        res.url().includes(`/api/estructura/${this.kind}/${this.itemId}`),
    );
    if (this.mode === 'delete') {
      await page
        .locator(
          `#btn-delete-${prefix}-${this.itemId}, [data-testid="delete-${prefix}-${this.itemId}"]`,
        )
        .first()
        .click();
    } else {
      await page
        .locator(
          `#btn-edit-${prefix}-${this.itemId}, [data-testid="edit-${prefix}-${this.itemId}"]`,
        )
        .first()
        .click();
      await page
        .locator(`#input-edit-${prefix}-tarifa`)
        .or(page.getByLabel(/tarifa/i))
        .first()
        .fill(this.tarifa ?? '20.00');
      await page
        .locator(`#btn-save-${prefix}-${this.itemId}`)
        .or(page.getByRole('button', { name: /guardar|actualizar/i }))
        .first()
        .click();
    }
    await responsePromise;
    await waitForPaintSettled(page);
  }
}

export class DownloadDocumentPdf implements Task {
  readonly description: string;

  private constructor(
    private readonly kind: 'recibo' | 'solvencia',
    private readonly resourceId?: number,
  ) {
    this.description = `descargar PDF de ${kind} #${resourceId ?? 'activo'}`;
  }

  static receipt(reciboId: number): DownloadDocumentPdf {
    return new DownloadDocumentPdf('recibo', reciboId);
  }

  static solvency(certId?: number): DownloadDocumentPdf {
    return new DownloadDocumentPdf('solvencia', certId);
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    const segment = this.kind === 'recibo' ? 'recibos' : 'solvencia';
    const fallbackSel =
      this.kind === 'recibo'
        ? `#btn-descargar-recibo-pdf-${this.resourceId ?? ''}, #btn-descargar-recibo-pdf`
        : '#btn-descargar-solvencia-pdf';
    const btn = page
      .locator(fallbackSel)
      .or(page.getByRole('button', { name: /descargar pdf/i }))
      .first();
    const urlPattern =
      this.resourceId !== undefined
        ? `/api/finanzas/${segment}/${this.resourceId}/pdf`
        : new RegExp(`/api/finanzas/${segment}/\\d+/pdf`);
    const responsePromise = page.waitForResponse(
      (res) =>
        res.request().method() === 'GET' &&
        (typeof urlPattern === 'string'
          ? res.url().includes(urlPattern)
          : urlPattern.test(res.url())),
    );
    await btn.click();
    await responsePromise;
    await waitForPaintSettled(page);
  }
}

export class ResendDocumentByEmail implements Task {
  readonly description: string;

  private constructor(
    private readonly kind: 'recibo' | 'solvencia',
    private readonly resourceId?: number,
  ) {
    this.description = `reenviar PDF de ${kind} #${resourceId ?? 'activo'} por correo`;
  }

  static receipt(reciboId: number): ResendDocumentByEmail {
    return new ResendDocumentByEmail('recibo', reciboId);
  }

  static solvency(certId?: number): ResendDocumentByEmail {
    return new ResendDocumentByEmail('solvencia', certId);
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    const segment = this.kind === 'recibo' ? 'recibos' : 'solvencia';
    const fallbackSel =
      this.kind === 'recibo'
        ? `#btn-reenviar-recibo-pdf-${this.resourceId ?? ''}, #btn-reenviar-recibo-pdf`
        : '#btn-reenviar-solvencia-pdf';
    const btn = page
      .locator(fallbackSel)
      .or(page.getByRole('button', { name: /reenviar|enviar.*correo/i }))
      .first();
    const urlPattern =
      this.resourceId !== undefined
        ? `/api/finanzas/${segment}/${this.resourceId}/reenviar-pdf`
        : new RegExp(`/api/finanzas/${segment}/\\d+/reenviar-pdf`);
    await clickAndAwaitMutationOrValidation(page, btn, urlPattern, 'POST', true);
  }
}

export class InstallCameraMock implements Task {
  readonly description: string;

  private constructor(
    private readonly mode: 'granted' | 'denied',
    private readonly qrToken?: string,
  ) {
    this.description = `instalar mock de cámara (${mode})`;
  }

  static grantedWithQr(qrToken: string): InstallCameraMock {
    return new InstallCameraMock('granted', qrToken);
  }

  static denied(): InstallCameraMock {
    return new InstallCameraMock('denied');
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    await page.addInitScript(
      ({ mode, qrToken }) => {
        const mediaDevicesObj = {
          getUserMedia: async (): Promise<unknown> => {
            if (mode === 'denied') {
              throw new DOMException('Permiso de cámara denegado', 'NotAllowedError');
            }
            return {
              getTracks: () => [{ stop: () => undefined }],
            };
          },
        };
        Object.defineProperty(navigator, 'mediaDevices', {
          configurable: true,
          value: mediaDevicesObj,
        });
        class MockBarcodeDetector {
          async detect(): Promise<Array<{ rawValue: string }>> {
            return qrToken ? [{ rawValue: qrToken }] : [];
          }
        }
        (window as unknown as Record<string, unknown>).BarcodeDetector = MockBarcodeDetector;
      },
      { mode: this.mode, qrToken: this.qrToken ?? '' },
    );
  }
}

export class ScanQrWithCamera implements Task {
  readonly description = 'activar escáner de cámara en garita';

  static onGatehouse(): ScanQrWithCamera {
    return new ScanQrWithCamera();
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    if (!page.url().includes('/operaciones/garita-qr')) {
      await page.goto('/operaciones/garita-qr', { waitUntil: 'domcontentloaded' });
      await page.locator('h1').first().waitFor({ state: 'visible' });
    }
    const camBtn = page
      .locator('#btn-start-camera-qr')
      .or(page.getByRole('button', { name: /cámara|escanear/i }))
      .first();
    await camBtn.click();
    await page
      .locator('#qr-scan-success-card, #qr-scan-error-alert, [role="alert"]')
      .first()
      .waitFor({ state: 'visible' });
  }
}

export class OpenReceiptBreakdownModal implements Task {
  readonly description = 'abrir modal de desglose del recibo desde facturación';

  static now(): OpenReceiptBreakdownModal {
    return new OpenReceiptBreakdownModal();
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    await page.goto('/tesoreria/facturacion', { waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: 'Ver Desglose' }).first().click();
    await waitForDialogSettled(page, '#modal-recibo-desglose');
  }
}

export class TriggerDualRefreshFallback implements Task {
  readonly description = 'activar refresco manual dual (useDualRefresh)';

  static now(): TriggerDualRefreshFallback {
    return new TriggerDualRefreshFallback();
  }

  async performAs(actor: Actor): Promise<void> {
    const page = actor.page();
    const refreshBtn = page
      .locator('#btn-dual-refresh')
      .or(page.getByRole('button', { name: /refrescar|actualizar/i }))
      .first();
    await refreshBtn.click();
    await waitForPaintSettled(page);
  }
}
