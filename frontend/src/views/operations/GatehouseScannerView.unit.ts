import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import GatehouseScannerView from './GatehouseScannerView.vue';
import { useAccessAmenitiesStore } from '../../stores/accessAmenitiesStore';
import { useAuthStore } from '../../stores/authStore';

describe('GatehouseScannerView.vue', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it('verifica un pase QR válido en garita sin exponer JTI y alerta Replay Attack', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 5,
      nombre: 'Pedro Conserje',
      cedula: 'V-5',
      correo: 'conserje@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'CONSERJE',
    });

    const store = useAccessAmenitiesStore();
    vi.spyOn(store, 'verificarPaseQR').mockImplementation(async (token) => {
      if (token === 'replay.token') {
        store.error = 'Alerta de Seguridad: Este pase QR de único uso ya fue utilizado';
        throw new Error(store.error);
      }
      store.error = null;
      const res = {
        autorizado: true,
        pase_id: 50,
        jti: '550e8400-e29b-41d4-a716-446655440111',
        unidad_id: 1,
        identificador_unidad: 'PH-1',
        nombre_visitante: 'Técnico Fibra',
        cedula_visitante: 'V-15000111',
        placa_vehiculo: 'XYZ-999',
        modalidad: 'UNICO_USO' as const,
        estado: 'USADO' as const,
        usado_en: '2026-10-30T12:00:00Z',
        verificado_por_id: 5,
        mensaje: 'Acceso autorizado a Unidad PH-1 para Técnico Fibra.',
      };
      store.ultimoEscaneo = res;
      return res;
    });

    const wrapper = mount(GatehouseScannerView);

    // Envío vacío no invoca al store
    await wrapper.find('#form-verificar-qr-garita').trigger('submit.prevent');
    expect(store.verificarPaseQR).not.toHaveBeenCalled();

    // 1. Primer escaneo válido
    await wrapper.find('#input-scan-qr-token').setValue('valid.token');
    await wrapper.find('#form-verificar-qr-garita').trigger('submit.prevent');
    await flushPromises();

    expect(wrapper.find('#qr-scan-success-card').exists()).toBe(true);
    expect(wrapper.find('#qr-scan-success-card').text()).toContain('Técnico Fibra');
    expect(wrapper.find('#qr-scan-success-card').text()).toContain('XYZ-999');
    expect(wrapper.find('#qr-scan-success-card').text()).not.toContain('JTI:');
    expect(wrapper.find('#qr-scan-success-card').text()).not.toContain('550e8400');

    // 2. Intento de Replay Attack
    await wrapper.find('#input-scan-qr-token').setValue('replay.token');
    await wrapper.find('#form-verificar-qr-garita').trigger('submit.prevent');
    await flushPromises();

    expect(wrapper.find('#qr-scan-error-alert').exists()).toBe(true);
    expect(wrapper.find('#qr-scan-error-alert').text()).toContain('único uso ya fue utilizado');
  });

  it('oculta escáner para residentes sin privilegios de garita', () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 2,
      nombre: 'Residente',
      cedula: 'V-2',
      correo: 'res@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'PROPIETARIO',
    });

    const wrapper = mount(GatehouseScannerView);
    expect(wrapper.find('#form-verificar-qr-garita').exists()).toBe(false);
    expect(wrapper.find('#scanner-rbac-warning').exists()).toBe(true);
  });

  it('gestiona cámara QR (sin mediaDevices, permiso denegado, sin BarcodeDetector, lectura y limpieza)', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 5,
      nombre: 'Pedro Conserje',
      cedula: 'V-5',
      correo: 'conserje@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'CONSERJE',
    });
    const store = useAccessAmenitiesStore();
    const verifySpy = vi.spyOn(store, 'verificarPaseQR').mockResolvedValue({
      autorizado: true,
      pase_id: 60,
      jti: 'jti-cam',
      unidad_id: 1,
      identificador_unidad: 'A-101',
      nombre_visitante: 'Visitante Cámara',
      cedula_visitante: 'V-20111222',
      placa_vehiculo: null,
      modalidad: 'UNICO_USO',
      estado: 'USADO',
      usado_en: '2026-11-24T12:00:00Z',
      verificado_por_id: 5,
      mensaje: 'Acceso autorizado.',
    });

    // 1. Navegador sin mediaDevices
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: undefined,
    });
    const wrapper = mount(GatehouseScannerView);
    await wrapper.find('#btn-start-camera-qr').trigger('click');
    await flushPromises();
    expect(wrapper.find('#scanner-camera-error').attributes('role')).toBe('alert');
    expect(wrapper.find('#scanner-camera-error').text()).toContain('Cámara no disponible');
    expect((wrapper.find('#input-scan-qr-token').element as HTMLInputElement).disabled).toBe(false);
    expect((wrapper.find('#btn-verify-qr').element as HTMLButtonElement).disabled).toBe(false);

    // 2. Permiso denegado
    const getUserMediaMock = vi.fn().mockRejectedValueOnce(new Error('NotAllowedError'));
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: getUserMediaMock },
    });
    await wrapper.find('#btn-start-camera-qr').trigger('click');
    await flushPromises();
    expect(wrapper.find('#scanner-camera-error').text()).toContain('permiso denegado');

    // 3. Sin window.BarcodeDetector -> detiene stream y muestra aviso
    const stopTrackMock = vi.fn();
    const fakeStream = { getTracks: () => [{ stop: stopTrackMock }] } as unknown as MediaStream;
    getUserMediaMock.mockResolvedValueOnce(fakeStream);
    delete (window as unknown as Record<string, unknown>).BarcodeDetector;
    await wrapper.find('#btn-start-camera-qr').trigger('click');
    await flushPromises();
    expect(stopTrackMock).toHaveBeenCalledOnce();
    expect(wrapper.find('#scanner-camera-error').text()).toContain('BarcodeDetector');

    // 4. Con BarcodeDetector que detecta token automáticamente
    stopTrackMock.mockClear();
    getUserMediaMock.mockResolvedValueOnce(fakeStream);
    const detectMock = vi.fn().mockResolvedValueOnce([{ rawValue: 'cam.valid.token' }]);
    (window as unknown as Record<string, unknown>).BarcodeDetector = class {
      detect = detectMock;
    };
    await wrapper.find('#btn-start-camera-qr').trigger('click');
    await flushPromises();
    expect(stopTrackMock).toHaveBeenCalledOnce();
    expect(verifySpy).toHaveBeenCalledWith('cam.valid.token');

    // 5. Escaneo continuo sin detección inicial + botón detener + limpieza al desmontar
    stopTrackMock.mockClear();
    getUserMediaMock.mockResolvedValue(fakeStream);
    const emptyDetectMock = vi.fn().mockResolvedValue([]);
    (window as unknown as Record<string, unknown>).BarcodeDetector = class {
      detect = emptyDetectMock;
    };
    await wrapper.find('#btn-start-camera-qr').trigger('click');
    await flushPromises();
    expect(wrapper.find('#btn-stop-camera-qr').exists()).toBe(true);
    await wrapper.find('#btn-stop-camera-qr').trigger('click');
    expect(stopTrackMock).toHaveBeenCalledOnce();
    expect(wrapper.find('#btn-start-camera-qr').exists()).toBe(true);

    // Iniciar y desmontar limpia el stream
    stopTrackMock.mockClear();
    await wrapper.find('#btn-start-camera-qr').trigger('click');
    await flushPromises();
    wrapper.unmount();
    expect(stopTrackMock).toHaveBeenCalledOnce();
    delete (window as unknown as Record<string, unknown>).BarcodeDetector;
  });

  it('evita doble apertura por doble clic rápido mientras getUserMedia está pendiente', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 5,
      nombre: 'Pedro Conserje',
      cedula: 'V-5',
      correo: 'conserje@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'CONSERJE',
    });

    const stopTrackMock = vi.fn();
    const fakeStream = { getTracks: () => [{ stop: stopTrackMock }] } as unknown as MediaStream;
    let resolveMedia!: (stream: MediaStream) => void;
    const pendingMedia = new Promise<MediaStream>((resolve) => {
      resolveMedia = resolve;
    });
    const getUserMediaMock = vi.fn().mockReturnValue(pendingMedia);
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: getUserMediaMock },
    });
    const detectMock = vi.fn().mockResolvedValue([]);
    (window as unknown as Record<string, unknown>).BarcodeDetector = class {
      detect = detectMock;
    };

    const wrapper = mount(GatehouseScannerView);
    const startBtn = wrapper.find('#btn-start-camera-qr');
    await Promise.all([startBtn.trigger('click'), startBtn.trigger('click')]);

    expect(getUserMediaMock).toHaveBeenCalledTimes(1);
    expect((startBtn.element as HTMLButtonElement).disabled).toBe(true);

    resolveMedia(fakeStream);
    await flushPromises();
    expect(wrapper.find('#btn-stop-camera-qr').exists()).toBe(true);

    wrapper.unmount();
    expect(stopTrackMock).toHaveBeenCalledOnce();
    delete (window as unknown as Record<string, unknown>).BarcodeDetector;
  });

  it('detiene el MediaStream si el componente se desmonta mientras getUserMedia está pendiente', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 5,
      nombre: 'Pedro Conserje',
      cedula: 'V-5',
      correo: 'conserje@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'CONSERJE',
    });

    const stopTrackMock = vi.fn();
    const fakeStream = { getTracks: () => [{ stop: stopTrackMock }] } as unknown as MediaStream;
    let resolveMedia!: (stream: MediaStream) => void;
    const pendingMedia = new Promise<MediaStream>((resolve) => {
      resolveMedia = resolve;
    });
    const getUserMediaMock = vi.fn().mockReturnValue(pendingMedia);
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: getUserMediaMock },
    });
    const detectMock = vi.fn().mockResolvedValue([]);
    (window as unknown as Record<string, unknown>).BarcodeDetector = class {
      detect = detectMock;
    };

    const wrapper = mount(GatehouseScannerView);
    await wrapper.find('#btn-start-camera-qr').trigger('click');
    expect(stopTrackMock).not.toHaveBeenCalled();

    wrapper.unmount();
    resolveMedia(fakeStream);
    await flushPromises();

    expect(stopTrackMock).toHaveBeenCalledOnce();
    expect(detectMock).not.toHaveBeenCalled();
    delete (window as unknown as Record<string, unknown>).BarcodeDetector;
  });

  it('cierra el MediaStream y muestra alerta si el constructor de BarcodeDetector lanza error', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 5,
      nombre: 'Pedro Conserje',
      cedula: 'V-5',
      correo: 'conserje@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'CONSERJE',
    });

    const stopTrackMock = vi.fn();
    const fakeStream = { getTracks: () => [{ stop: stopTrackMock }] } as unknown as MediaStream;
    const getUserMediaMock = vi.fn().mockResolvedValueOnce(fakeStream);
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: getUserMediaMock },
    });
    (window as unknown as Record<string, unknown>).BarcodeDetector = class {
      constructor() {
        throw new Error('Formato qr_code no soportado');
      }
    };

    const wrapper = mount(GatehouseScannerView);
    await wrapper.find('#btn-start-camera-qr').trigger('click');
    await flushPromises();

    expect(stopTrackMock).toHaveBeenCalledOnce();
    expect(wrapper.find('#btn-start-camera-qr').exists()).toBe(true);
    expect(wrapper.find('#scanner-camera-error').attributes('role')).toBe('alert');
    expect(wrapper.find('#scanner-camera-error').text()).toContain('detector óptico QR');
    expect((wrapper.find('#input-scan-qr-token').element as HTMLInputElement).disabled).toBe(false);
    expect((wrapper.find('#btn-verify-qr').element as HTMLButtonElement).disabled).toBe(false);

    wrapper.unmount();
    delete (window as unknown as Record<string, unknown>).BarcodeDetector;
  });

  it('detecta token en el ciclo periódico de 150ms y limpia si se desmonta durante play()', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 5,
      nombre: 'Pedro Conserje',
      cedula: 'V-5',
      correo: 'conserje@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'CONSERJE',
    });

    const store = useAccessAmenitiesStore();
    const verifySpy = vi.spyOn(store, 'verificarPaseQR').mockResolvedValue({
      autorizado: true,
      pase_id: 61,
      jti: 'jti-interval',
      unidad_id: 1,
      identificador_unidad: 'A-101',
      nombre_visitante: 'Visitante Intervalo',
      cedula_visitante: 'V-20222333',
      placa_vehiculo: null,
      modalidad: 'UNICO_USO',
      estado: 'USADO',
      usado_en: '2026-11-24T12:00:00Z',
      verificado_por_id: 5,
      mensaje: 'Acceso autorizado.',
    });

    const stopTrackMock = vi.fn();
    const fakeStream = { getTracks: () => [{ stop: stopTrackMock }] } as unknown as MediaStream;
    const getUserMediaMock = vi.fn().mockResolvedValue(fakeStream);
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: getUserMediaMock },
    });

    vi.useFakeTimers();
    try {
      const detectMock = vi
        .fn()
        .mockResolvedValueOnce([])
        .mockResolvedValueOnce([{ rawValue: 'interval.qr.token' }]);
      (window as unknown as Record<string, unknown>).BarcodeDetector = class {
        detect = detectMock;
      };

      const wrapper = mount(GatehouseScannerView);
      await wrapper.find('#btn-start-camera-qr').trigger('click');
      await flushPromises();
      expect(verifySpy).not.toHaveBeenCalled();

      await vi.advanceTimersByTimeAsync(160);
      await flushPromises();
      expect(verifySpy).toHaveBeenCalledWith('interval.qr.token');
      expect(stopTrackMock).toHaveBeenCalledOnce();
      wrapper.unmount();

      // Desmontar mientras video.play() está pendiente aborta antes de activar detección
      stopTrackMock.mockClear();
      const detectPlayUnmountMock = vi.fn().mockResolvedValue([]);
      (window as unknown as Record<string, unknown>).BarcodeDetector = class {
        detect = detectPlayUnmountMock;
      };
      let resolvePlay!: () => void;
      const wrapperPlay = mount(GatehouseScannerView);
      const videoEl = wrapperPlay.find('#scanner-camera-preview').element as HTMLVideoElement;
      videoEl.play = vi.fn(
        () =>
          new Promise<void>((resolve) => {
            resolvePlay = resolve;
          }),
      );
      await wrapperPlay.find('#btn-start-camera-qr').trigger('click');
      await flushPromises();
      wrapperPlay.unmount();
      resolvePlay();
      await flushPromises();
      expect(stopTrackMock).toHaveBeenCalledOnce();
      expect(detectPlayUnmountMock).not.toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
      delete (window as unknown as Record<string, unknown>).BarcodeDetector;
    }
  });

  it('ignora detección pendiente de BarcodeDetector si se detiene la cámara o se desmonta antes de resolver', async () => {
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 5,
      nombre: 'Pedro Conserje',
      cedula: 'V-5',
      correo: 'conserje@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'CONSERJE',
    });

    const store = useAccessAmenitiesStore();
    const verifySpy = vi.spyOn(store, 'verificarPaseQR').mockResolvedValue({
      autorizado: true,
      pase_id: 70,
      jti: 'jti-stale',
      unidad_id: 1,
      identificador_unidad: 'A-101',
      nombre_visitante: 'No Debe Verificarse',
      cedula_visitante: 'V-99999999',
      placa_vehiculo: null,
      modalidad: 'UNICO_USO',
      estado: 'USADO',
      usado_en: '2026-11-24T12:00:00Z',
      verificado_por_id: 5,
      mensaje: 'Acceso autorizado.',
    });

    const stopTrackMock = vi.fn();
    const fakeStream = { getTracks: () => [{ stop: stopTrackMock }] } as unknown as MediaStream;
    const getUserMediaMock = vi.fn().mockResolvedValue(fakeStream);
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: getUserMediaMock },
    });

    try {
      // 1. Detener cámara con #btn-stop-camera-qr mientras detect() está en curso
      let resolveDetectStop!: (value: Array<{ rawValue?: string }>) => void;
      const detectStopMock = vi.fn(
        () =>
          new Promise<Array<{ rawValue?: string }>>((resolve) => {
            resolveDetectStop = resolve;
          }),
      );
      (window as unknown as Record<string, unknown>).BarcodeDetector = class {
        detect = detectStopMock;
      };

      const wrapperStop = mount(GatehouseScannerView);
      await wrapperStop.find('#btn-start-camera-qr').trigger('click');
      await flushPromises();
      expect(detectStopMock).toHaveBeenCalledOnce();

      await wrapperStop.find('#btn-stop-camera-qr').trigger('click');
      expect(stopTrackMock).toHaveBeenCalledOnce();

      resolveDetectStop([{ rawValue: 'STALE-AFTER-STOP' }]);
      await flushPromises();
      expect(verifySpy).not.toHaveBeenCalled();
      expect((wrapperStop.find('#input-scan-qr-token').element as HTMLInputElement).value).toBe('');
      wrapperStop.unmount();

      // 2. Desmontar componente mientras detect() está en curso
      stopTrackMock.mockClear();
      let resolveDetectUnmount!: (value: Array<{ rawValue?: string }>) => void;
      const detectUnmountMock = vi.fn(
        () =>
          new Promise<Array<{ rawValue?: string }>>((resolve) => {
            resolveDetectUnmount = resolve;
          }),
      );
      (window as unknown as Record<string, unknown>).BarcodeDetector = class {
        detect = detectUnmountMock;
      };

      const wrapperUnmount = mount(GatehouseScannerView);
      await wrapperUnmount.find('#btn-start-camera-qr').trigger('click');
      await flushPromises();
      expect(detectUnmountMock).toHaveBeenCalledOnce();

      wrapperUnmount.unmount();
      expect(stopTrackMock).toHaveBeenCalledOnce();

      resolveDetectUnmount([{ rawValue: 'STALE-AFTER-UNMOUNT' }]);
      await flushPromises();
      expect(verifySpy).not.toHaveBeenCalled();
    } finally {
      delete (window as unknown as Record<string, unknown>).BarcodeDetector;
    }
  });
});
