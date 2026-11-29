// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { onBeforeUnmount, ref, watch, type Ref } from 'vue';
import type { RolUsuario } from '../stores/authStore';

export const IDLE_WARNING_SECONDS = 60;
export const IDLE_ACTIVITY_THROTTLE_MS = 10_000;
export const IDLE_KEEPALIVE_MIN_INTERVAL_MS = 60_000;
export const IDLE_KEEPALIVE_MAX_INTERVAL_MS = 240_000;
export const IDLE_BROADCAST_CHANNEL = 'condominio-idle-session';
export const IDLE_STORAGE_SYNC_KEY = 'condominio:idle-session-sync';

const PRIVILEGED_IDLE_ROLES = new Set<RolUsuario>([
  'ADMINISTRADOR',
  'PRESIDENTE',
  'VICEPRESIDENTE',
  'TESORERO',
  'SECRETARIO',
  'VOCERO',
]);

export type IdleSyncEventType = 'activity' | 'keepalive' | 'idle_timeout' | 'logout';

export interface IdleSyncMessage {
  type: IdleSyncEventType;
  ts: number;
}

export interface UseIdleSessionGuardOptions {
  enabled: () => boolean;
  timeoutMinutes: () => number;
  warningSeconds?: number;
  onKeepalive: () => Promise<unknown>;
  onTimeout: () => Promise<void> | void;
  onRemoteLogout?: () => Promise<void> | void;
}

export interface UseIdleSessionGuardReturn {
  showWarning: Ref<boolean>;
  remainingSeconds: Ref<number>;
  isExtending: Ref<boolean>;
  extendSession: () => Promise<void>;
  notifyLogoutAcrossTabs: () => void;
  recordActivity: (now?: number) => void;
}

export function resolveIdleTimeoutMinutes(
  role: RolUsuario | null,
  adminMinutes: number,
  residentMinutes: number,
): number {
  const isPrivileged = role !== null && PRIVILEGED_IDLE_ROLES.has(role);
  const raw = isPrivileged ? adminMinutes : residentMinutes;
  const parsed = Number.isFinite(raw) ? Math.floor(raw) : isPrivileged ? 15 : 30;
  return Math.min(120, Math.max(5, parsed));
}

const VALID_SYNC_EVENTS: ReadonlySet<string> = new Set<IdleSyncEventType>([
  'activity',
  'keepalive',
  'idle_timeout',
  'logout',
]);

function isIdleSyncEventType(value: unknown): value is IdleSyncEventType {
  return typeof value === 'string' && VALID_SYNC_EVENTS.has(value);
}

function parseIdleSyncMessage(raw: unknown): IdleSyncMessage | null {
  if (!raw || typeof raw !== 'object') {
    return null;
  }
  const candidate = raw as { type?: unknown; ts?: unknown };
  if (isIdleSyncEventType(candidate.type) && typeof candidate.ts === 'number') {
    return { type: candidate.type, ts: candidate.ts };
  }
  return null;
}

const ACTIVITY_EVENTS: readonly (keyof WindowEventMap)[] = [
  'pointerdown',
  'keydown',
  'mousemove',
  'scroll',
  'touchstart',
];

function postToBroadcastChannel(
  payload: IdleSyncMessage,
  activeChannel?: BroadcastChannel | null,
): void {
  if (activeChannel) {
    try {
      activeChannel.postMessage(payload);
    } catch {
      // Ignorar si el canal fue cerrado
    }
    return;
  }
  if (typeof BroadcastChannel === 'undefined') {
    return;
  }
  try {
    const transient = new BroadcastChannel(IDLE_BROADCAST_CHANNEL);
    transient.postMessage(payload);
    transient.close();
  } catch {
    // Ignorar si BroadcastChannel no está disponible
  }
}

export function broadcastIdleSyncEvent(
  type: IdleSyncEventType,
  activeChannel?: BroadcastChannel | null,
): void {
  const payload: IdleSyncMessage = { type, ts: Date.now() };
  postToBroadcastChannel(payload, activeChannel);
  if (typeof localStorage !== 'undefined' && typeof localStorage.setItem === 'function') {
    try {
      localStorage.setItem(IDLE_STORAGE_SYNC_KEY, JSON.stringify(payload));
    } catch {
      // Ignorar en modos privados sin cuota de storage
    }
  }
}

export function useIdleSessionGuard(
  options: UseIdleSessionGuardOptions,
): UseIdleSessionGuardReturn {
  const warningWindowSec = Math.max(5, Math.floor(options.warningSeconds ?? IDLE_WARNING_SECONDS));
  const showWarning = ref<boolean>(false);
  const remainingSeconds = ref<number>(warningWindowSec);
  const isExtending = ref<boolean>(false);

  let warningTimer: ReturnType<typeof setTimeout> | null = null;
  let countdownInterval: ReturnType<typeof setInterval> | null = null;
  let deadlineMs = 0;
  let lastActivityBroadcastMs = 0;
  let lastServerKeepaliveMs = 0;
  let serverKeepaliveIntervalMs = IDLE_KEEPALIVE_MIN_INTERVAL_MS;
  let timeoutTriggered = false;
  let channel: BroadcastChannel | null = null;
  let listenersAttached = false;

  function clearTimers(): void {
    if (warningTimer !== null) {
      clearTimeout(warningTimer);
      warningTimer = null;
    }
    if (countdownInterval !== null) {
      clearInterval(countdownInterval);
      countdownInterval = null;
    }
  }

  function broadcastSync(type: IdleSyncEventType): void {
    broadcastIdleSyncEvent(type, channel);
  }

  function consumeSessionClosure(): boolean {
    if (timeoutTriggered) {
      return false;
    }
    timeoutTriggered = true;
    clearTimers();
    showWarning.value = false;
    remainingSeconds.value = 0;
    return true;
  }

  async function triggerTimeout(shouldBroadcast: boolean): Promise<void> {
    if (!consumeSessionClosure()) {
      return;
    }
    if (shouldBroadcast) {
      broadcastSync('idle_timeout');
    }
    await options.onTimeout();
  }

  async function triggerRemoteLogout(): Promise<void> {
    if (!consumeSessionClosure()) {
      return;
    }
    if (options.onRemoteLogout) {
      await options.onRemoteLogout();
      return;
    }
    await options.onTimeout();
  }

  function startCountdown(): void {
    showWarning.value = true;
    const syncRemaining = (): void => {
      const secs = Math.max(0, Math.ceil((deadlineMs - Date.now()) / 1000));
      remainingSeconds.value = secs;
      if (secs <= 0) {
        void triggerTimeout(true);
      }
    };
    syncRemaining();
    countdownInterval = setInterval(syncRemaining, 1000);
  }

  function scheduleFromNow(now: number = Date.now()): void {
    clearTimers();
    timeoutTriggered = false;
    showWarning.value = false;
    remainingSeconds.value = warningWindowSec;
    const totalMs = Math.max(60, Math.floor(options.timeoutMinutes() * 60)) * 1000;
    const warningMs = Math.min(totalMs - 1000, warningWindowSec * 1000);
    serverKeepaliveIntervalMs = Math.max(
      IDLE_KEEPALIVE_MIN_INTERVAL_MS,
      Math.min(IDLE_KEEPALIVE_MAX_INTERVAL_MS, Math.floor((totalMs - warningMs) / 2)),
    );
    deadlineMs = now + totalMs;
    const delayToWarningMs = Math.max(0, totalMs - warningMs);
    warningTimer = setTimeout(() => {
      startCountdown();
    }, delayToWarningMs);
  }

  function syncServerKeepaliveIfDue(now: number): void {
    if (isExtending.value || now - lastServerKeepaliveMs < serverKeepaliveIntervalMs) {
      return;
    }
    lastServerKeepaliveMs = now;
    void Promise.resolve(options.onKeepalive())
      .then(() => {
        if (!timeoutTriggered && options.enabled()) {
          broadcastSync('keepalive');
        }
      })
      .catch(() => {
        if (options.enabled()) {
          void triggerTimeout(true);
        }
      });
  }

  function recordActivity(now: number = Date.now()): void {
    if (!options.enabled() || showWarning.value || timeoutTriggered) {
      return;
    }
    if (now - lastActivityBroadcastMs < IDLE_ACTIVITY_THROTTLE_MS) {
      return;
    }
    lastActivityBroadcastMs = now;
    scheduleFromNow(now);
    broadcastSync('activity');
    syncServerKeepaliveIfDue(now);
  }

  function handleWindowActivity(): void {
    recordActivity(Date.now());
  }

  function handleRemoteSessionTermination(type: IdleSyncEventType): boolean {
    if (type === 'idle_timeout') {
      void triggerTimeout(false);
      return true;
    }
    if (type === 'logout') {
      void triggerRemoteLogout();
      return true;
    }
    return false;
  }

  function handleRemoteMessage(msg: IdleSyncMessage | null): void {
    if (!msg || !options.enabled() || timeoutTriggered) {
      return;
    }
    if (handleRemoteSessionTermination(msg.type)) {
      return;
    }
    lastActivityBroadcastMs = Math.max(lastActivityBroadcastMs, msg.ts);
    if (msg.type === 'keepalive') {
      lastServerKeepaliveMs = Math.max(lastServerKeepaliveMs, msg.ts);
    }
    scheduleFromNow(msg.ts);
  }

  function handleStorageEvent(event: StorageEvent): void {
    if (event.key !== IDLE_STORAGE_SYNC_KEY || !event.newValue) {
      return;
    }
    try {
      handleRemoteMessage(parseIdleSyncMessage(JSON.parse(event.newValue)));
    } catch {
      // Ignorar payload malformado
    }
  }

  async function extendSession(): Promise<void> {
    if (isExtending.value || timeoutTriggered || !options.enabled()) {
      return;
    }
    isExtending.value = true;
    try {
      await options.onKeepalive();
      if (timeoutTriggered || !options.enabled()) {
        return;
      }
      const now = Date.now();
      lastActivityBroadcastMs = now;
      lastServerKeepaliveMs = now;
      scheduleFromNow(now);
      broadcastSync('keepalive');
    } catch {
      if (options.enabled()) {
        await triggerTimeout(true);
      }
    } finally {
      isExtending.value = false;
    }
  }

  function notifyLogoutAcrossTabs(): void {
    if (!consumeSessionClosure()) {
      return;
    }
    broadcastSync('logout');
  }

  function attachListeners(): void {
    if (listenersAttached || typeof window === 'undefined') {
      return;
    }
    listenersAttached = true;
    for (const evName of ACTIVITY_EVENTS) {
      window.addEventListener(evName, handleWindowActivity, { passive: true });
    }
    window.addEventListener('storage', handleStorageEvent);
    if (typeof BroadcastChannel !== 'undefined') {
      try {
        channel = new BroadcastChannel(IDLE_BROADCAST_CHANNEL);
        channel.onmessage = (event: MessageEvent) => {
          handleRemoteMessage(parseIdleSyncMessage(event.data));
        };
      } catch {
        channel = null;
      }
    }
  }

  function detachListeners(): void {
    clearTimers();
    if (listenersAttached && typeof window !== 'undefined') {
      for (const evName of ACTIVITY_EVENTS) {
        window.removeEventListener(evName, handleWindowActivity);
      }
      window.removeEventListener('storage', handleStorageEvent);
      listenersAttached = false;
    }
    if (channel) {
      try {
        channel.close();
      } catch {
        // Ignorar al cerrar canal
      }
      channel = null;
    }
  }

  watch(
    () => [options.enabled(), options.timeoutMinutes()] as const,
    ([active], prev) => {
      if (active) {
        if (prev?.[0] && timeoutTriggered) {
          return;
        }
        const now = Date.now();
        lastServerKeepaliveMs = now;
        attachListeners();
        scheduleFromNow(now);
      } else {
        timeoutTriggered = false;
        showWarning.value = false;
        clearTimers();
      }
    },
    { immediate: true },
  );

  onBeforeUnmount(() => {
    detachListeners();
  });

  return {
    showWarning,
    remainingSeconds,
    isExtending,
    extendSession,
    notifyLogoutAcrossTabs,
    recordActivity,
  };
}
