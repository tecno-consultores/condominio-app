// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { defineComponent, nextTick, ref, type PropType } from 'vue';
import { mount } from '@vue/test-utils';
import {
  IDLE_BROADCAST_CHANNEL,
  IDLE_STORAGE_SYNC_KEY,
  broadcastIdleSyncEvent,
  resolveIdleTimeoutMinutes,
  useIdleSessionGuard,
  type UseIdleSessionGuardOptions,
} from './useIdleSessionGuard';

class MockBroadcastChannel {
  static instances: MockBroadcastChannel[] = [];
  public readonly name: string;
  public onmessage: ((event: MessageEvent) => void) | null = null;
  public closed = false;

  constructor(name: string) {
    this.name = name;
    MockBroadcastChannel.instances.push(this);
  }

  postMessage(data: unknown): void {
    for (const peer of MockBroadcastChannel.instances) {
      if (peer !== this && peer.name === this.name && !peer.closed && peer.onmessage) {
        peer.onmessage({ data } as MessageEvent);
      }
    }
  }

  close(): void {
    this.closed = true;
    MockBroadcastChannel.instances = MockBroadcastChannel.instances.filter((item) => item !== this);
  }
}

const IdleGuardHarness = defineComponent({
  name: 'IdleGuardHarness',
  props: {
    guardOptions: {
      type: Object as PropType<UseIdleSessionGuardOptions>,
      required: true,
    },
  },
  setup(props) {
    return useIdleSessionGuard(props.guardOptions);
  },
  template: '<div />',
});

describe('useIdleSessionGuard (Hito 30 — Timeout dual y sincronización entre pestañas)', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-11-29T12:00:00Z'));
    MockBroadcastChannel.instances = [];
    vi.stubGlobal('BroadcastChannel', MockBroadcastChannel);
    const backing = new Map<string, string>();
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => backing.get(k) ?? null,
      setItem: (k: string, v: string) => {
        backing.set(k, v);
      },
      removeItem: (k: string) => {
        backing.delete(k);
      },
      clear: () => {
        backing.clear();
      },
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('resolveIdleTimeoutMinutes aplica políticas diferenciadas por rol y límites [5..120]', () => {
    expect(resolveIdleTimeoutMinutes('ADMINISTRADOR', 15, 30)).toBe(15);
    expect(resolveIdleTimeoutMinutes('PRESIDENTE', 12, 45)).toBe(12);
    expect(resolveIdleTimeoutMinutes('TESORERO', 20, 45)).toBe(20);
    expect(resolveIdleTimeoutMinutes('PROPIETARIO', 15, 30)).toBe(30);
    expect(resolveIdleTimeoutMinutes('INQUILINO', 15, 45)).toBe(45);
    expect(resolveIdleTimeoutMinutes('CONSERJE', 15, 25)).toBe(25);
    expect(resolveIdleTimeoutMinutes(null, 15, 30)).toBe(30);
    expect(resolveIdleTimeoutMinutes('ADMINISTRADOR', 2, 30)).toBe(5);
    expect(resolveIdleTimeoutMinutes('PROPIETARIO', 15, 500)).toBe(120);
    expect(resolveIdleTimeoutMinutes('ADMINISTRADOR', Number.NaN, 30)).toBe(15);
    expect(resolveIdleTimeoutMinutes('PROPIETARIO', 15, Number.NaN)).toBe(30);
  });

  it('muestra aviso regresivo 60s antes del vencimiento, renueva con keepalive y cierra al llegar a 0', async () => {
    const enabled = ref(true);
    const timeoutMin = ref(5);
    const onKeepalive = vi.fn().mockResolvedValue({ activo: true });
    const onTimeout = vi.fn().mockResolvedValue(undefined);

    const wrapper = mount(IdleGuardHarness, {
      props: {
        guardOptions: {
          enabled: () => enabled.value,
          timeoutMinutes: () => timeoutMin.value,
          warningSeconds: 60,
          onKeepalive,
          onTimeout,
        },
      },
    });
    expect(wrapper.vm.showWarning).toBe(false);
    expect(wrapper.vm.remainingSeconds).toBe(60);

    // 3m59s de inactividad -> todavía NO abre aviso
    vi.advanceTimersByTime(4 * 60 * 1000 - 1000);
    await nextTick();
    expect(wrapper.vm.showWarning).toBe(false);

    // 1s más (exactamente 4m = 5m - 60s) -> abre aviso en 60s
    vi.advanceTimersByTime(1000);
    await nextTick();
    expect(wrapper.vm.showWarning).toBe(true);
    expect(wrapper.vm.remainingSeconds).toBe(60);

    // Avanzan 10s -> quedan exactamente 50s
    vi.advanceTimersByTime(10 * 1000);
    expect(wrapper.vm.remainingSeconds).toBe(50);

    // Usuario pulsa "Continuar sesión" -> guarda keepalive en localStorage y reinicia
    await wrapper.vm.extendSession();
    expect(onKeepalive).toHaveBeenCalledTimes(1);
    expect(wrapper.vm.showWarning).toBe(false);
    expect(wrapper.vm.isExtending).toBe(false);
    const keepaliveStored = JSON.parse(localStorage.getItem(IDLE_STORAGE_SYNC_KEY) ?? '{}');
    expect(keepaliveStored.type).toBe('keepalive');
    expect(typeof keepaliveStored.ts).toBe('number');

    // Actividad exactamente a los 9999ms se ignora por throttle; a los 10000ms SÍ reinicia y difunde 'activity'
    const baseAfterKeepalive = Date.now();
    vi.advanceTimersByTime(9_999);
    window.dispatchEvent(new Event('mousemove'));
    expect(JSON.parse(localStorage.getItem(IDLE_STORAGE_SYNC_KEY) ?? '{}').type).toBe('keepalive');
    vi.advanceTimersByTime(1);
    window.dispatchEvent(new Event('pointerdown'));
    const activityStored = JSON.parse(localStorage.getItem(IDLE_STORAGE_SYNC_KEY) ?? '{}');
    expect(activityStored.type).toBe('activity');
    expect(activityStored.ts).toBe(baseAfterKeepalive + 10_000);

    // Otros eventos (keydown, scroll, touchstart) tras 10s también registran actividad
    vi.advanceTimersByTime(10_000);
    window.dispatchEvent(new Event('keydown'));
    vi.advanceTimersByTime(10_000);
    window.dispatchEvent(new Event('scroll'));
    vi.advanceTimersByTime(10_000);
    window.dispatchEvent(new Event('touchstart'));

    // Dejar vencer completamente (4m hasta aviso + 60s cuenta regresiva)
    vi.advanceTimersByTime(4 * 60 * 1000);
    expect(wrapper.vm.showWarning).toBe(true);
    expect(wrapper.vm.remainingSeconds).toBe(60);
    vi.advanceTimersByTime(59 * 1000);
    expect(wrapper.vm.remainingSeconds).toBe(1);
    expect(onTimeout).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1000);
    await nextTick();
    expect(onTimeout).toHaveBeenCalledTimes(1);
    expect(wrapper.vm.showWarning).toBe(false);
    expect(wrapper.vm.remainingSeconds).toBe(0);
    expect(JSON.parse(localStorage.getItem(IDLE_STORAGE_SYNC_KEY) ?? '{}').type).toBe(
      'idle_timeout',
    );

    // Verificar limpieza de listeners y canal en unmount
    const removeSpy = vi.spyOn(window, 'removeEventListener');
    wrapper.unmount();
    const removedEvents = removeSpy.mock.calls.map((c) => c[0]);
    expect(removedEvents).toContain('pointerdown');
    expect(removedEvents).toContain('keydown');
    expect(removedEvents).toContain('mousemove');
    expect(removedEvents).toContain('scroll');
    expect(removedEvents).toContain('touchstart');
    expect(removedEvents).toContain('storage');
    expect(MockBroadcastChannel.instances).toHaveLength(0);
  });

  it('sincroniza actividad, keepalive, cierre manual (logout) y expiración real (idle_timeout) entre pestañas vía BroadcastChannel y storage', async () => {
    const onKeepaliveA = vi.fn().mockResolvedValue({ activo: true });
    const onTimeoutA = vi.fn().mockResolvedValue(undefined);
    const onRemoteLogoutA = vi.fn().mockResolvedValue(undefined);
    const onKeepaliveB = vi.fn().mockResolvedValue({ activo: true });
    const onTimeoutB = vi.fn().mockResolvedValue(undefined);
    const onRemoteLogoutB = vi.fn().mockResolvedValue(undefined);

    const mountTab = (
      keepalive: () => Promise<unknown>,
      timeout: () => Promise<void>,
      remoteLogout?: () => Promise<void>,
    ) =>
      mount(IdleGuardHarness, {
        props: {
          guardOptions: {
            enabled: () => true,
            timeoutMinutes: () => 5,
            warningSeconds: 2, // debe acotarse al mínimo de 5s
            onKeepalive: keepalive,
            onTimeout: timeout,
            ...(remoteLogout ? { onRemoteLogout: remoteLogout } : {}),
          },
        },
      });

    const tabA = mountTab(onKeepaliveA, onTimeoutA, onRemoteLogoutA);
    const tabB = mountTab(onKeepaliveB, onTimeoutB, onRemoteLogoutB);
    expect(tabA.vm.remainingSeconds).toBe(5);
    expect(MockBroadcastChannel.instances).toHaveLength(2);
    expect(MockBroadcastChannel.instances[0].name).toBe(IDLE_BROADCAST_CHANNEL);

    // Avanzar 3m -> Tab A registra actividad -> Tab B también reinicia su reloj
    vi.advanceTimersByTime(3 * 60 * 1000);
    tabA.vm.recordActivity(Date.now());
    vi.advanceTimersByTime(3 * 60 * 1000);
    expect(tabB.vm.showWarning).toBe(false);

    // Tab A hace keepalive -> Tab B también se reinicia
    await tabA.vm.extendSession();
    vi.advanceTimersByTime(3 * 60 * 1000);
    expect(tabB.vm.showWarning).toBe(false);

    // Mensaje remoto malformado (null / sin ts numérico / type no string) no altera Tab B
    MockBroadcastChannel.instances[0].postMessage(null);
    MockBroadcastChannel.instances[0].postMessage({ type: 'logout', ts: 'bad' });
    MockBroadcastChannel.instances[0].postMessage({ type: 123, ts: Date.now() });
    expect(onTimeoutB).not.toHaveBeenCalled();
    expect(onRemoteLogoutB).not.toHaveBeenCalled();

    // Si Tab A tenía aviso abierto (3m previos + 1m55s = 4m55s con aviso de 5s), notifyLogoutAcrossTabs emite 'logout' manual:
    // Tab B cierra vía onRemoteLogout (SIN disparar onTimeout) y NO vuelve a emitir mensajes
    vi.advanceTimersByTime(1 * 60 * 1000 + 55 * 1000);
    expect(tabA.vm.showWarning).toBe(true);
    const setItemSpy = vi.spyOn(localStorage, 'setItem');
    setItemSpy.mockClear();
    tabA.vm.notifyLogoutAcrossTabs();
    expect(tabA.vm.showWarning).toBe(false);
    // Tab B recibió logout manual remoto y NO debe volver a emitir 'logout' (solo 1 escritura desde Tab A)
    expect(setItemSpy).toHaveBeenCalledTimes(1);
    expect(JSON.parse(String(setItemSpy.mock.calls[0][1])).type).toBe('logout');
    tabA.vm.notifyLogoutAcrossTabs();
    await nextTick();
    expect(onRemoteLogoutB).toHaveBeenCalledTimes(1);
    expect(onTimeoutB).not.toHaveBeenCalled();
    expect(tabB.vm.showWarning).toBe(false);
    expect(tabB.vm.remainingSeconds).toBe(0);
    // Los temporizadores de Tab A fueron cancelados por notifyLogoutAcrossTabs
    vi.advanceTimersByTime(2 * 60 * 1000);
    expect(onTimeoutA).not.toHaveBeenCalled();

    // Storage fallback: clave ajena/JSON inválido/null ignorados; 'logout' dispara onRemoteLogout (y fallback a onTimeout si no se provee); 'idle_timeout' dispara onTimeout
    const onTimeoutC = vi.fn().mockResolvedValue(undefined);
    const onRemoteLogoutC = vi.fn().mockResolvedValue(undefined);
    const tabC = mountTab(onKeepaliveA, onTimeoutC, onRemoteLogoutC);
    const onTimeoutFallback = vi.fn().mockResolvedValue(undefined);
    const tabFallback = mountTab(onKeepaliveA, onTimeoutFallback);
    window.dispatchEvent(
      new StorageEvent('storage', {
        key: 'clave-ajena',
        newValue: JSON.stringify({ type: 'logout', ts: Date.now() }),
      }),
    );
    window.dispatchEvent(
      new StorageEvent('storage', { key: IDLE_STORAGE_SYNC_KEY, newValue: '{malformed' }),
    );
    window.dispatchEvent(
      new StorageEvent('storage', { key: IDLE_STORAGE_SYNC_KEY, newValue: null }),
    );
    window.dispatchEvent(
      new StorageEvent('storage', {
        key: IDLE_STORAGE_SYNC_KEY,
        newValue: JSON.stringify({ type: 'activity', ts: Date.now() }),
      }),
    );
    expect(onTimeoutC).not.toHaveBeenCalled();
    expect(onRemoteLogoutC).not.toHaveBeenCalled();
    window.dispatchEvent(
      new StorageEvent('storage', {
        key: IDLE_STORAGE_SYNC_KEY,
        newValue: JSON.stringify({ type: 'logout', ts: Date.now() }),
      }),
    );
    await nextTick();
    expect(onRemoteLogoutC).toHaveBeenCalledTimes(1);
    expect(onTimeoutC).not.toHaveBeenCalled();
    // Sin onRemoteLogout explícito, 'logout' hace fallback seguro a onTimeout
    expect(onTimeoutFallback).toHaveBeenCalledTimes(1);

    // Evento 'idle_timeout' por storage dispara onTimeout (y NO onRemoteLogout) sin re-difundir
    const onTimeoutIdle = vi.fn().mockResolvedValue(undefined);
    const onRemoteLogoutIdle = vi.fn().mockResolvedValue(undefined);
    const tabIdle = mountTab(onKeepaliveA, onTimeoutIdle, onRemoteLogoutIdle);
    setItemSpy.mockClear();
    window.dispatchEvent(
      new StorageEvent('storage', {
        key: IDLE_STORAGE_SYNC_KEY,
        newValue: JSON.stringify({ type: 'idle_timeout', ts: Date.now() }),
      }),
    );
    await nextTick();
    expect(onTimeoutIdle).toHaveBeenCalledTimes(1);
    expect(onRemoteLogoutIdle).not.toHaveBeenCalled();
    expect(setItemSpy).not.toHaveBeenCalled();

    // Keepalive fallido (401 en servidor) fuerza cierre inmediato por inactividad y difunde 'idle_timeout'
    const onKeepaliveFail = vi.fn().mockRejectedValue(new Error('401'));
    const onTimeoutFail = vi.fn().mockResolvedValue(undefined);
    const onRemoteLogoutFail = vi.fn().mockResolvedValue(undefined);
    const tabD = mountTab(onKeepaliveFail, onTimeoutFail, onRemoteLogoutFail);
    const onTimeoutPeer = vi.fn().mockResolvedValue(undefined);
    const onRemoteLogoutPeer = vi.fn().mockResolvedValue(undefined);
    const tabPeer = mountTab(onKeepaliveA, onTimeoutPeer, onRemoteLogoutPeer);
    setItemSpy.mockClear();
    await tabD.vm.extendSession();
    await nextTick();
    expect(onTimeoutFail).toHaveBeenCalledTimes(1);
    expect(onRemoteLogoutFail).not.toHaveBeenCalled();
    expect(onTimeoutPeer).toHaveBeenCalledTimes(1);
    expect(onRemoteLogoutPeer).not.toHaveBeenCalled();
    expect(tabD.vm.isExtending).toBe(false);
    expect(setItemSpy).toHaveBeenCalledTimes(1);
    expect(setItemSpy).toHaveBeenCalledWith(
      IDLE_STORAGE_SYNC_KEY,
      expect.stringContaining('"type":"idle_timeout"'),
    );

    tabA.unmount();
    tabB.unmount();
    tabC.unmount();
    tabFallback.unmount();
    tabIdle.unmount();
    tabD.unmount();
    tabPeer.unmount();
    expect(MockBroadcastChannel.instances).toHaveLength(0);
  });

  it('desactiva y reactiva temporizadores según enabled y timeoutMinutes reactivos', async () => {
    const enabled = ref(false);
    const timeoutMin = ref(5);
    const onTimeout = vi.fn();

    const wrapper = mount(IdleGuardHarness, {
      props: {
        guardOptions: {
          enabled: () => enabled.value,
          timeoutMinutes: () => timeoutMin.value,
          onKeepalive: vi.fn().mockResolvedValue({ activo: true }),
          onTimeout,
        },
      },
    });
    // Si inicia en false, no programa temporizadores ni abre aviso
    vi.advanceTimersByTime(10 * 60 * 1000);
    expect(wrapper.vm.showWarning).toBe(false);
    expect(onTimeout).not.toHaveBeenCalled();

    // Al activarse y ampliar timeoutMinutes a 10, respeta la nueva ventana (aviso a los 9m)
    enabled.value = true;
    await nextTick();
    timeoutMin.value = 10;
    await nextTick();
    vi.advanceTimersByTime(5 * 60 * 1000);
    expect(wrapper.vm.showWarning).toBe(false);
    vi.advanceTimersByTime(4 * 60 * 1000);
    expect(wrapper.vm.showWarning).toBe(true);

    // Al desactivarse con el aviso abierto, cierra el aviso y cancela el timeout
    enabled.value = false;
    await nextTick();
    expect(wrapper.vm.showWarning).toBe(false);
    vi.advanceTimersByTime(10 * 60 * 1000);
    expect(onTimeout).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it('tolera BroadcastChannel/localStorage ausentes o con errores, throttle de actividad y re-entrancia de extendSession', async () => {
    class ThrowingChannel {
      constructor() {
        throw new Error('blocked');
      }
    }
    vi.stubGlobal('BroadcastChannel', ThrowingChannel);
    vi.stubGlobal('localStorage', {
      setItem: () => {
        throw new Error('quota');
      },
    });

    let resolveKeepalive!: () => void;
    const onKeepalive = vi.fn(
      () =>
        new Promise<void>((res) => {
          resolveKeepalive = res;
        }),
    );
    const onTimeout = vi.fn();

    const wrapper = mount(IdleGuardHarness, {
      props: {
        guardOptions: {
          enabled: () => true,
          timeoutMinutes: () => 5,
          onKeepalive,
          onTimeout,
        },
      },
    });

    // Actividad repetida dentro de 10s se ignora por throttle
    wrapper.vm.recordActivity(Date.now());
    wrapper.vm.recordActivity(Date.now() + 1000);

    // Eventos de storage con otra clave o payload inválido se ignoran
    window.dispatchEvent(new StorageEvent('storage', { key: 'otra-clave', newValue: '{}' }));
    window.dispatchEvent(
      new StorageEvent('storage', {
        key: IDLE_STORAGE_SYNC_KEY,
        newValue: JSON.stringify({ type: 'unknown', ts: Date.now() }),
      }),
    );

    // Re-entrancia de extendSession mientras isExtending === true no duplica keepalive
    const p1 = wrapper.vm.extendSession();
    const p2 = wrapper.vm.extendSession();
    expect(onKeepalive).toHaveBeenCalledTimes(1);
    resolveKeepalive();
    await Promise.all([p1, p2]);

    // Actividad durante el aviso abierto NO reinicia el temporizador
    vi.advanceTimersByTime(4 * 60 * 1000);
    expect(wrapper.vm.showWarning).toBe(true);
    wrapper.vm.recordActivity(Date.now() + 60_000);
    expect(wrapper.vm.showWarning).toBe(true);

    // Canal cuyo postMessage y close lanzan errores se manejan silenciosamente
    class FragileChannel {
      onmessage: ((e: MessageEvent) => void) | null = null;
      postMessage(): void {
        throw new Error('closed');
      }
      close(): void {
        throw new Error('close-err');
      }
    }
    vi.stubGlobal('BroadcastChannel', FragileChannel);
    const wrapper2 = mount(IdleGuardHarness, {
      props: {
        guardOptions: {
          enabled: () => true,
          timeoutMinutes: () => 5,
          onKeepalive: vi.fn().mockResolvedValue({ activo: true }),
          onTimeout: vi.fn(),
        },
      },
    });
    wrapper2.vm.notifyLogoutAcrossTabs();
    wrapper2.unmount();

    wrapper.unmount();
  });

  it('sincroniza keepalive en servidor ante actividad prolongada sin peticiones HTTP y cierra sesión si el servidor rechaza', async () => {
    const onKeepalive = vi
      .fn()
      .mockResolvedValueOnce({ activo: true })
      .mockRejectedValueOnce(new Error('401 inactividad'));
    const onTimeout = vi.fn().mockResolvedValue(undefined);

    const wrapper = mount(IdleGuardHarness, {
      props: {
        guardOptions: {
          enabled: () => true,
          timeoutMinutes: () => 5,
          warningSeconds: 60,
          onKeepalive,
          onTimeout,
        },
      },
    });

    // Actividad antes del umbral de keepalive (1m59s < 2m) no llama al servidor
    vi.advanceTimersByTime(2 * 60 * 1000 - 1000);
    wrapper.vm.recordActivity(Date.now());
    await nextTick();
    expect(onKeepalive).not.toHaveBeenCalled();

    // Actividad al cumplir >= 2m dispara keepalive en segundo plano y difunde 'keepalive'
    vi.advanceTimersByTime(10_000);
    wrapper.vm.recordActivity(Date.now());
    await Promise.resolve();
    await nextTick();
    expect(onKeepalive).toHaveBeenCalledTimes(1);
    expect(JSON.parse(localStorage.getItem(IDLE_STORAGE_SYNC_KEY) ?? '{}').type).toBe('keepalive');
    expect(onTimeout).not.toHaveBeenCalled();

    // Segunda ronda de actividad prolongada donde el servidor responde 401 -> dispara timeout
    vi.advanceTimersByTime(2 * 60 * 1000);
    wrapper.vm.recordActivity(Date.now());
    await Promise.resolve();
    await Promise.resolve();
    await nextTick();
    expect(onKeepalive).toHaveBeenCalledTimes(2);
    expect(onTimeout).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });

  it('sella cierre manual en notifyLogoutAcrossTabs evitando re-armado por mousemove, keepalive en vuelo o mensajes tardíos', async () => {
    const enabled = ref(true);
    const timeoutMin = ref(5);
    let resolveBgKeepalive!: () => void;
    let rejectBgKeepalive!: (err: Error) => void;
    const onKeepalive = vi
      .fn()
      .mockImplementationOnce(
        () =>
          new Promise<void>((res) => {
            resolveBgKeepalive = res;
          }),
      )
      .mockImplementationOnce(
        () =>
          new Promise<void>((_res, rej) => {
            rejectBgKeepalive = rej;
          }),
      )
      .mockResolvedValue({ activo: true });
    const onTimeout = vi.fn().mockResolvedValue(undefined);
    const onRemoteLogout = vi.fn().mockResolvedValue(undefined);

    const wrapper = mount(IdleGuardHarness, {
      props: {
        guardOptions: {
          enabled: () => enabled.value,
          timeoutMinutes: () => timeoutMin.value,
          warningSeconds: 60,
          onKeepalive,
          onTimeout,
          onRemoteLogout,
        },
      },
    });
    const peerTimeout = vi.fn().mockResolvedValue(undefined);
    const peerRemoteLogout = vi.fn().mockResolvedValue(undefined);
    const peer = mount(IdleGuardHarness, {
      props: {
        guardOptions: {
          enabled: () => true,
          timeoutMinutes: () => 5,
          onKeepalive: vi.fn().mockResolvedValue({ activo: true }),
          onTimeout: peerTimeout,
          onRemoteLogout: peerRemoteLogout,
        },
      },
    });

    // 1. Keepalive en vuelo + cierre manual antes de que resuelva -> NO debe difundir 'keepalive' tras 'logout'
    vi.advanceTimersByTime(2 * 60 * 1000);
    wrapper.vm.recordActivity(Date.now());
    expect(onKeepalive).toHaveBeenCalledTimes(1);

    const setItemSpy = vi.spyOn(localStorage, 'setItem');
    setItemSpy.mockClear();
    wrapper.vm.notifyLogoutAcrossTabs();
    expect(setItemSpy).toHaveBeenCalledTimes(1);
    expect(JSON.parse(String(setItemSpy.mock.calls[0][1])).type).toBe('logout');
    expect(peerRemoteLogout).toHaveBeenCalledTimes(1);
    expect(peerTimeout).not.toHaveBeenCalled();

    // Resolver keepalive en vuelo tras cierre manual -> ignorado (sin escritura 'keepalive')
    resolveBgKeepalive();
    await Promise.resolve();
    await nextTick();
    expect(setItemSpy).toHaveBeenCalledTimes(1);

    // Mientras POST /logout sigue en vuelo (enabled sigue true), mousemove, cambio de timeoutMinutes,
    // extendSession y mensajes remotos 'activity' NO re-arman temporizadores ni llaman keepalive
    vi.advanceTimersByTime(3 * 60 * 1000);
    window.dispatchEvent(new Event('mousemove'));
    timeoutMin.value = 10;
    await nextTick();
    await wrapper.vm.extendSession();
    window.dispatchEvent(
      new StorageEvent('storage', {
        key: IDLE_STORAGE_SYNC_KEY,
        newValue: JSON.stringify({ type: 'activity', ts: Date.now() }),
      }),
    );
    expect(onKeepalive).toHaveBeenCalledTimes(1);
    expect(setItemSpy).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(15 * 60 * 1000);
    expect(onTimeout).not.toHaveBeenCalled();

    // 2. Ciclo completo de re-login (enabled: true -> false -> true) reactiva el guardia normalmente
    enabled.value = false;
    await nextTick();
    await wrapper.vm.extendSession();
    expect(onKeepalive).toHaveBeenCalledTimes(1);

    enabled.value = true;
    await nextTick();
    vi.advanceTimersByTime(5 * 60 * 1000);
    wrapper.vm.recordActivity(Date.now());
    expect(onKeepalive).toHaveBeenCalledTimes(2);
    // Logout manual mientras el segundo keepalive en vuelo rechaza con 401 -> NO dispara onTimeout ni idle_timeout
    setItemSpy.mockClear();
    wrapper.vm.notifyLogoutAcrossTabs();
    rejectBgKeepalive(new Error('401'));
    await Promise.resolve();
    await Promise.resolve();
    await nextTick();
    expect(onTimeout).not.toHaveBeenCalled();
    expect(setItemSpy).toHaveBeenCalledTimes(1);
    expect(JSON.parse(String(setItemSpy.mock.calls[0][1])).type).toBe('logout');

    // 3. Si extendSession() estaba en vuelo y el usuario cierra sesión (o enabled pasa a false) antes de resolver/rechazar
    enabled.value = false;
    await nextTick();
    enabled.value = true;
    await nextTick();
    let resolveExt!: () => void;
    onKeepalive.mockImplementationOnce(
      () =>
        new Promise<void>((res) => {
          resolveExt = res;
        }),
    );
    const extPromise = wrapper.vm.extendSession();
    wrapper.vm.notifyLogoutAcrossTabs();
    setItemSpy.mockClear();
    resolveExt();
    await extPromise;
    expect(setItemSpy).not.toHaveBeenCalled();
    expect(onTimeout).not.toHaveBeenCalled();

    // Si onKeepalive rechaza después de que handleUnauthorizedError ya puso enabled=false -> sin doble onTimeout
    enabled.value = false;
    await nextTick();
    enabled.value = true;
    await nextTick();
    onKeepalive.mockImplementationOnce(async () => {
      enabled.value = false;
      throw new Error('401 inactividad');
    });
    await wrapper.vm.extendSession();
    expect(onTimeout).not.toHaveBeenCalled();

    // 4. broadcastIdleSyncEvent standalone abre canal transitorio BroadcastChannel, emite, cierra y escribe localStorage
    const peerIdleTimeout = vi.fn().mockResolvedValue(undefined);
    const peerIdle = mount(IdleGuardHarness, {
      props: {
        guardOptions: {
          enabled: () => true,
          timeoutMinutes: () => 5,
          onKeepalive: vi.fn().mockResolvedValue({ activo: true }),
          onTimeout: peerIdleTimeout,
        },
      },
    });
    const channelsBefore = MockBroadcastChannel.instances.length;
    broadcastIdleSyncEvent('idle_timeout');
    await nextTick();
    expect(peerIdleTimeout).toHaveBeenCalledTimes(1);
    expect(MockBroadcastChannel.instances).toHaveLength(channelsBefore);
    expect(JSON.parse(localStorage.getItem(IDLE_STORAGE_SYNC_KEY) ?? '{}').type).toBe(
      'idle_timeout',
    );

    // También tolera BroadcastChannel ausente (undefined) en broadcastIdleSyncEvent
    vi.stubGlobal('BroadcastChannel', undefined);
    setItemSpy.mockClear();
    broadcastIdleSyncEvent('logout');
    expect(setItemSpy).toHaveBeenCalledTimes(1);
    expect(JSON.parse(String(setItemSpy.mock.calls[0][1])).type).toBe('logout');

    wrapper.unmount();
    peer.unmount();
    peerIdle.unmount();
  });
});
