// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import type { Download, Page, WebSocketRoute } from '@playwright/test';
import { waitForPaintSettled, type Actor, type Question } from './core';

export type WsEventTipo =
  'COMUNICADO' | 'PAGO' | 'PAQUETE' | 'PASE_QR' | 'CONSULTA' | 'INCIDENCIA' | 'SISTEMA';

export interface WsNotificationEvent {
  tipo: WsEventTipo;
  condominio_id: number;
  unidad_id: number | null;
  titulo: string;
  detalle: string;
  timestamp: string;
}

export interface NotificationWsMockOptions {
  rejectOrigin?: boolean;
  rejectAuth?: boolean;
  rejectAfterCount?: number;
}

export interface WsRejectedHandshake {
  code: number;
  reason: string;
}

export interface NotificationWsController {
  getConnectionCount(): number;
  getSentMessages(): string[];
  getRejectedHandshakes(): WsRejectedHandshake[];
  waitForConnection(minCount?: number): Promise<void>;
  waitForRejectedHandshake(minCount?: number): Promise<void>;
  pushEvent(event: WsNotificationEvent): void;
  sendRawText(payload: string): void;
  closeLatest(code?: number, reason?: string): void;
}

function resolveThresholdWaiters(
  waiters: Array<{ minCount: number; resolve: () => void }>,
  currentCount: number,
): void {
  for (let i = waiters.length - 1; i >= 0; i -= 1) {
    const waiter = waiters[i]!;
    if (currentCount >= waiter.minCount) {
      waiters.splice(i, 1);
      waiter.resolve();
    }
  }
}

function handleIncomingWsFrame(ws: WebSocketRoute, raw: unknown, sentMessages: string[]): void {
  const text = typeof raw === 'string' ? raw : '';
  sentMessages.push(text);
  if (text === 'ping') {
    ws.send('pong');
    return;
  }
  try {
    const parsed = JSON.parse(text) as { type?: string };
    if (parsed.type === 'ping') {
      ws.send(JSON.stringify({ type: 'pong' }));
    }
  } catch {
    // Ignorar frames no JSON en prueba de resiliencia
  }
}

export async function installNotificationWsMock(
  page: Page,
  options: NotificationWsMockOptions = {},
): Promise<NotificationWsController> {
  const connections: WebSocketRoute[] = [];
  const sentMessages: string[] = [];
  const rejectedHandshakes: WsRejectedHandshake[] = [];
  const waiters: Array<{ minCount: number; resolve: () => void }> = [];
  const rejectionWaiters: Array<{ minCount: number; resolve: () => void }> = [];

  await page.routeWebSocket('**/ws/notificaciones', (ws) => {
    const connNumber = connections.length + 1;
    if (options.rejectOrigin) {
      const reason = 'Origen WebSocket no autorizado';
      rejectedHandshakes.push({ code: 4403, reason });
      resolveThresholdWaiters(rejectionWaiters, rejectedHandshakes.length);
      ws.close({ code: 4403, reason });
      return;
    }
    if (
      options.rejectAuth &&
      (!options.rejectAfterCount || connNumber >= options.rejectAfterCount)
    ) {
      const reason = 'Sesión no autenticada o revocada';
      rejectedHandshakes.push({ code: 4401, reason });
      resolveThresholdWaiters(rejectionWaiters, rejectedHandshakes.length);
      ws.close({ code: 4401, reason });
      return;
    }
    connections.push(ws);
    ws.onMessage((msg) => handleIncomingWsFrame(ws, msg, sentMessages));
    resolveThresholdWaiters(waiters, connections.length);
  });

  return {
    getConnectionCount: () => connections.length,
    getSentMessages: () => [...sentMessages],
    getRejectedHandshakes: () => rejectedHandshakes.map((item) => ({ ...item })),
    waitForConnection: (minCount = 1) => {
      if (connections.length >= minCount) {
        return Promise.resolve();
      }
      return new Promise<void>((resolve) => {
        waiters.push({ minCount, resolve });
      });
    },
    waitForRejectedHandshake: (minCount = 1) => {
      if (rejectedHandshakes.length >= minCount) {
        return Promise.resolve();
      }
      return new Promise<void>((resolve) => {
        rejectionWaiters.push({ minCount, resolve });
      });
    },
    pushEvent: (event) => {
      const latest = connections[connections.length - 1];
      if (latest) {
        latest.send(JSON.stringify(event));
      }
    },
    sendRawText: (payload) => {
      const latest = connections[connections.length - 1];
      if (latest) {
        latest.send(payload);
      }
    },
    closeLatest: (code = 1000, reason = 'Cierre simulado de WebSocket') => {
      const latest = connections[connections.length - 1];
      if (latest) {
        latest.close({ code, reason });
      }
    },
  };
}

export class RenderedQrGraphicsCount implements Question<number> {
  readonly description: string;

  private constructor(private readonly containerSelector: string) {
    this.description = `contar gráficos QR SVG/Canvas visibles en ${containerSelector}`;
  }

  static inside(containerSelector: string): RenderedQrGraphicsCount {
    return new RenderedQrGraphicsCount(containerSelector);
  }

  async answeredBy(actor: Actor): Promise<number> {
    const page = actor.page();
    await waitForPaintSettled(page);
    return page.evaluate((sel) => {
      const container = document.querySelector(sel);
      if (!container) return 0;
      const graphics = Array.from(container.querySelectorAll('svg, canvas'));
      return graphics.filter((node) => {
        const rect = node.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
      }).length;
    }, this.containerSelector);
  }
}

export interface PdfResponseSummary {
  status: number;
  contentType: string;
  contentDisposition: string;
  bodyPrefix: string;
}

async function readDownloadPrefix(download: Download): Promise<string> {
  const stream = await download.createReadStream();
  if (!stream) return '';
  let text = '';
  for await (const chunk of stream) {
    text +=
      typeof chunk === 'string' ? chunk : new TextDecoder('utf-8').decode(chunk as Uint8Array);
    if (text.length >= 16) break;
  }
  return text;
}

export class CapturedPdfResponse implements Question<PdfResponseSummary> {
  readonly description: string;

  private constructor(
    private readonly buttonSelector: string,
    private readonly pdfPathMatcher: string | RegExp,
  ) {
    this.description = `capturar respuesta PDF al pulsar ${buttonSelector}`;
  }

  static fromButton(
    buttonSelector: string,
    pdfPathMatcher: string | RegExp = '/pdf',
  ): CapturedPdfResponse {
    return new CapturedPdfResponse(buttonSelector, pdfPathMatcher);
  }

  async answeredBy(actor: Actor): Promise<PdfResponseSummary> {
    const page = actor.page();
    const button = page
      .locator(this.buttonSelector)
      .or(page.getByRole('button', { name: /descargar pdf/i }))
      .first();
    const matchesPdf = (url: string): boolean =>
      typeof this.pdfPathMatcher === 'string'
        ? url.includes(this.pdfPathMatcher) && url.includes('/pdf')
        : this.pdfPathMatcher.test(url);
    let capturedDownload: Download | null = null;
    let notifyDownload: ((download: Download) => void) | null = null;
    const onDownload = (download: Download): void => {
      capturedDownload = download;
      notifyDownload?.(download);
    };
    page.once('download', onDownload);
    try {
      const [response] = await Promise.all([
        page.waitForResponse((res) => res.request().method() === 'GET' && matchesPdf(res.url())),
        button.click(),
      ]);
      let textBody = await response.text().catch(() => '');
      const headers = response.headers();
      const contentType = headers['content-type'] ?? '';
      if (!textBody && response.status() === 200 && contentType.includes('application/pdf')) {
        const download =
          capturedDownload ??
          (await new Promise<Download | null>((resolve) => {
            const timer = setTimeout(() => resolve(null), 1500);
            notifyDownload = (d) => {
              clearTimeout(timer);
              resolve(d);
            };
          }));
        if (download) {
          textBody = await readDownloadPrefix(download);
        }
      }
      return {
        status: response.status(),
        contentType,
        contentDisposition: headers['content-disposition'] ?? '',
        bodyPrefix: textBody.slice(0, 8),
      };
    } finally {
      page.off('download', onDownload);
    }
  }
}

export class ActiveUnitSelectedValue implements Question<string> {
  readonly description = 'consultar la unidad seleccionada en el selector global multi-inmueble';

  static inViewport(): ActiveUnitSelectedValue {
    return new ActiveUnitSelectedValue();
  }

  async answeredBy(actor: Actor): Promise<string> {
    const page = actor.page();
    const isMobile = (page.viewportSize()?.width ?? 1440) < 768;
    if (!isMobile) {
      const sel =
        '#desktop-sidebar select[aria-label*="unidad" i], #desktop-sidebar [data-testid="unit-selector"], #desktop-unit-selector';
      return page.locator(sel).first().inputValue();
    }
    const standalone = page.locator('#mobile-unit-selector').first();
    if (await standalone.isVisible().catch(() => false)) {
      return standalone.inputValue();
    }
    const drawer = page.locator('#mobile-nav-drawer');
    const wasOpen = await drawer.isVisible().catch(() => false);
    if (!wasOpen) {
      await page.locator('#btn-mobile-menu').click();
      await drawer.waitFor({ state: 'visible' });
    }
    const val = await page
      .locator(
        '#mobile-nav-drawer select[aria-label*="unidad" i], #mobile-nav-drawer [data-testid="unit-selector"], #mobile-unit-selector',
      )
      .first()
      .inputValue();
    if (!wasOpen) {
      await page.locator('#btn-close-mobile-drawer').click();
      await drawer.waitFor({ state: 'hidden' });
    }
    return val;
  }
}

export class WsNotificationBannerText implements Question<string> {
  readonly description = 'leer notificación en vivo recibida vía WebSocket';

  static visible(): WsNotificationBannerText {
    return new WsNotificationBannerText();
  }

  async answeredBy(actor: Actor): Promise<string> {
    const banner = actor
      .page()
      .locator('[data-testid="ws-notification-toast"], .ws-notification-toast, [role="status"]')
      .first();
    await banner.waitFor({ state: 'visible' });
    return (await banner.innerText()).trim();
  }
}

export function trackExternalRequests(page: Page): string[] {
  const externalUrls: string[] = [];
  const internalHosts = new Set(['127.0.0.1', 'localhost', 'ui-prod']);
  page.on('request', (req) => {
    const rawUrl = req.url();
    if (rawUrl.startsWith('data:') || rawUrl.startsWith('blob:')) return;
    try {
      const parsed = new URL(rawUrl);
      if (!internalHosts.has(parsed.hostname)) {
        externalUrls.push(rawUrl);
      }
    } catch {
      // Ignorar URLs no parseables
    }
  });
  return externalUrls;
}
