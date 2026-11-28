import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import SolvencyCertificateView from './SolvencyCertificateView.vue';
import { useAuthStore } from '../../stores/authStore';
import { useFinanceStore } from '../../stores/financeStore';
import { useOperationsStore } from '../../stores/operationsStore';

const mockRoute: { path: string; query?: Record<string, string> } = {
  path: '/finanzas/solvencia',
};

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useRoute: () => mockRoute,
}));

describe('SolvencyCertificateView.vue', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    delete mockRoute.query;
  });

  it('emite certificado de solvencia (#qr-solvencia-badge) y verifica su firma HMAC-SHA256', async () => {
    const authStore = useAuthStore();
    authStore.data = {
      id: 1,
      nombre: 'Ana Pérez',
      cedula: 'V-12345678',
      correo: 'ana@condominio.local',
      telefono: '04141234567',
      rol: 'PROPIETARIO',
      es_activo: true,
      unidad_activa_id: 1,
    };

    const financeStore = useFinanceStore();
    const operationsStore = useOperationsStore();
    const unidadesList = [
      { id: 1, identificador: 'Apto 1-A', estructura_id: 1, alicuota: '25.0000' },
    ];
    operationsStore.data.unidades = unidadesList;
    const fetchUnidadesSpy = vi
      .spyOn(operationsStore, 'fetchUnidades')
      .mockResolvedValue(unidadesList);

    const emitirSpy = vi
      .spyOn(financeStore, 'emitirCertificadoSolvencia')
      .mockImplementation(async () => {
        financeStore.data.certificadoSolvenciaActivo = {
          id: 1,
          folio: 'SOLV-202610-0001-ABCD',
          unidad_id: 1,
          identificador_unidad: 'Apto 1-A',
          emitido_por_id: 1,
          fecha_emision: '2026-10-30T10:00:00Z',
          fecha_vencimiento: '2026-10-31',
          deuda_verificada_usd: '0.00',
          firma_hmac: '1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef',
          qr_token: 'U09MVnx2MQ.1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef',
        };
        return financeStore.data.certificadoSolvenciaActivo;
      });

    const verificarSpy = vi
      .spyOn(financeStore, 'verificarCertificadoSolvencia')
      .mockImplementation(async () => {
        financeStore.data.verificacionSolvencia = {
          valido: true,
          folio: 'SOLV-202610-0001-ABCD',
          unidad_id: 1,
          identificador_unidad: 'Apto 1-A',
          fecha_vencimiento: '2026-10-31',
          vigente: true,
          deuda_verificada_usd: '0.00',
          firma_hmac: '1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef',
        };
        return financeStore.data.verificacionSolvencia;
      });

    const wrapper = mount(SolvencyCertificateView);
    await flushPromises();

    expect(fetchUnidadesSpy).toHaveBeenCalledOnce();
    expect(wrapper.find('#input-solvencia-unidad-id').text()).toContain('Apto 1-A');
    expect(wrapper.find('#input-solvencia-unidad-id').text()).not.toContain('#1 —');

    // Emitir certificado seleccionando unidad
    await wrapper.find('#input-solvencia-unidad-id').setValue('1');
    await wrapper.find('#btn-emitir-solvencia').trigger('click');
    await flushPromises();
    expect(emitirSpy).toHaveBeenCalledOnce();
    expect(wrapper.find('#qr-solvencia-badge').exists()).toBe(true);
    expect(wrapper.find('#qr-solvencia-badge').attributes('data-cert-id')).toBe('1');
    expect(wrapper.find('#qr-solvencia-badge #solvency-qr-graphic').exists()).toBe(true);
    expect(wrapper.find('#solvency-qr-graphic path').attributes('d')).toContain('M');
    expect(wrapper.find('#qr-solvencia-badge').text()).toContain('SOLV-202610-0001-ABCD');
    expect(wrapper.find('#solvency-qr-token').text()).toContain('U09MVnx2MQ');
    expect(wrapper.find('#btn-copy-solvency-token').attributes('commandfor')).toBe(
      'solvency-qr-token',
    );

    // Descargar PDF, reenviar por correo e imprimir QR de solvencia
    const downloadPdfSpy = vi
      .spyOn(financeStore, 'descargarSolvenciaPdf')
      .mockResolvedValue({ filename: 'solvencia_SOLV-202610-0001-ABCD.pdf', size: 200 });
    const resendPdfSpy = vi
      .spyOn(financeStore, 'reenviarSolvenciaPdf')
      .mockResolvedValue({ mensaje: 'Certificado enviado por correo SMTP.', estado: 'ENCOLADO' });
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {});

    await wrapper.find('#btn-descargar-solvencia-pdf').trigger('click');
    await flushPromises();
    expect(downloadPdfSpy).toHaveBeenCalledWith(1);
    expect(wrapper.find('#pdf-action-feedback').text()).toContain('descargado');

    await wrapper.find('#btn-reenviar-solvencia-pdf').trigger('click');
    await flushPromises();
    expect(resendPdfSpy).toHaveBeenCalledWith(1);
    expect(wrapper.find('#solvencia-success-banner').text().toLowerCase()).toContain('correo');

    await wrapper.find('#btn-print-solvency-qr').trigger('click');
    expect(printSpy).toHaveBeenCalledOnce();

    downloadPdfSpy.mockRejectedValueOnce(new Error('Fallo descarga'));
    resendPdfSpy.mockRejectedValueOnce(new Error('Fallo SMTP'));
    await wrapper.find('#btn-descargar-solvencia-pdf').trigger('click');
    await wrapper.find('#btn-reenviar-solvencia-pdf').trigger('click');
    await flushPromises();

    // Validación con firma vacía
    await wrapper.find('#input-verificar-folio').setValue('SOLV-202610-0001-ABCD');
    await wrapper.find('#input-verificar-sig').setValue('corta');
    await wrapper.find('#form-verificar-solvencia').trigger('submit.prevent');
    expect(wrapper.find('#solvencia-validation-error').text()).toContain('HMAC-SHA256');

    // Verificación válida
    await wrapper
      .find('#input-verificar-sig')
      .setValue('1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef');
    await wrapper.find('#form-verificar-solvencia').trigger('submit.prevent');
    await flushPromises();
    expect(verificarSpy).toHaveBeenCalledOnce();
    expect(wrapper.find('#solvencia-verificacion-result').text()).toContain(
      'CERTIFICADO AUTÉNTICO',
    );
    expect(wrapper.find('#solvencia-verificacion-result').classes()).toContain(
      'solvency-view__certificate--ok',
    );

    // Estado válido pero vencido -> warn
    financeStore.data.verificacionSolvencia = {
      valido: true,
      folio: 'SOLV-202610-0001-ABCD',
      unidad_id: 1,
      identificador_unidad: 'Apto 1-A',
      fecha_vencimiento: '2026-09-30',
      vigente: false,
      deuda_verificada_usd: '0.00',
      firma_hmac: '1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef',
    };
    await flushPromises();
    expect(wrapper.find('#solvencia-verificacion-result').classes()).toContain(
      'solvency-view__certificate--warn',
    );

    // Estado inválido, banner de error y fallos de red en emisión/verificación
    financeStore.errorMessage = 'Fallo de red simulado';
    financeStore.data.verificacionSolvencia = {
      valido: false,
      folio: 'SOLV-202610-0001-ABCD',
      unidad_id: 1,
      identificador_unidad: 'Apto 1-A',
      fecha_vencimiento: '2026-10-31',
      vigente: false,
      deuda_verificada_usd: '0.00',
      firma_hmac: '0000',
    };
    emitirSpy.mockRejectedValueOnce(new Error('Insolvente'));
    verificarSpy.mockRejectedValueOnce(new Error('No encontrado'));
    await wrapper.find('#btn-emitir-solvencia').trigger('click');
    await wrapper.find('#form-verificar-solvencia').trigger('submit.prevent');
    await flushPromises();
    expect(wrapper.find('#solvencia-error-banner').exists()).toBe(true);
    expect(wrapper.find('#solvencia-verificacion-result').text()).toContain('INVÁLIDO');
    expect(wrapper.find('#solvencia-verificacion-result').classes()).toContain(
      'solvency-view__certificate--danger',
    );
  });

  it('sincroniza activeUnitId reactivamente, muestra complementos y reenvía ?condominio_id=', async () => {
    mockRoute.query = { condominio_id: '2' };
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 1,
      nombre: 'Ana',
      cedula: 'V-1',
      correo: 'ana@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'PROPIETARIO',
      unidad_activa_id: 1,
    });
    const opsStore = useOperationsStore();
    const units = [
      { id: 1, identificador: 'A-101', estructura_id: 1 },
      { id: 2, identificador: 'A-102', estructura_id: 1 },
    ];
    opsStore.data.unidades = units;
    vi.spyOn(opsStore, 'fetchUnidades').mockResolvedValue(units);

    const financeStore = useFinanceStore();
    financeStore.data.certificadoSolvenciaActivo = {
      id: 10,
      folio: 'SOLV-COMP-1',
      unidad_id: 1,
      identificador_unidad: 'A-101',
      emitido_por_id: 1,
      fecha_emision: '2026-11-24',
      fecha_vencimiento: '2026-12-24',
      deuda_verificada_usd: '0.00',
      firma_hmac: 'a'.repeat(64),
      qr_token: 'SOLV-COMP-1.' + 'a'.repeat(64),
      estacionamientos: [
        {
          id: 1,
          codigo: 'E-P8-02',
          ubicacion: 'Sótano 1',
          tipo: 'TECHADO',
          alicuota_adicional: '0.5000',
          tarifa_fija_usd: '12.00',
        },
      ],
      maleteros: [
        {
          id: 2,
          codigo: 'M-P8-02',
          ubicacion: 'Mezanina',
          tipo: null,
          alicuota_adicional: '0.2500',
          tarifa_fija_usd: '6.00',
        },
      ],
    };
    const verificarSpy = vi
      .spyOn(financeStore, 'verificarCertificadoSolvencia')
      .mockImplementation(async () => {
        const res = {
          valido: true,
          folio: 'SOLV-COMP-1',
          unidad_id: 1,
          identificador_unidad: 'A-101',
          fecha_vencimiento: '2026-12-24',
          vigente: true,
          deuda_verificada_usd: '0.00',
          firma_hmac: 'a'.repeat(64),
          estacionamientos: financeStore.data.certificadoSolvenciaActivo?.estacionamientos,
          maleteros: financeStore.data.certificadoSolvenciaActivo?.maleteros,
        };
        financeStore.data.verificacionSolvencia = res;
        return res;
      });

    const wrapper = mount(SolvencyCertificateView);
    await flushPromises();

    expect(wrapper.find('#qr-solvencia-badge').text()).toContain('E-P8-02');
    expect(wrapper.find('#qr-solvencia-badge').text()).toContain('M-P8-02');

    // Cambio reactivo de unidad activa
    authStore.data = { ...authStore.data!, unidad_activa_id: 2 };
    await flushPromises();
    expect((wrapper.find('#input-solvencia-unidad-id').element as HTMLSelectElement).value).toBe(
      '2',
    );

    await wrapper.find('#input-verificar-folio').setValue('SOLV-COMP-1');
    await wrapper.find('#input-verificar-sig').setValue('a'.repeat(64));
    await wrapper.find('#form-verificar-solvencia').trigger('submit.prevent');
    await flushPromises();
    expect(verificarSpy).toHaveBeenCalledWith('SOLV-COMP-1', 'a'.repeat(64), 2);
    expect(wrapper.find('#solvency-verified-complements').text()).toContain('E-P8-02');

    // Inicialización con activeUnitId=null usa primera unidad de operationsStore
    authStore.data = { ...authStore.data!, unidad_activa_id: null };
    const fallbackWrapper = mount(SolvencyCertificateView);
    await flushPromises();
    expect(
      (fallbackWrapper.find('#input-solvencia-unidad-id').element as HTMLSelectElement).value,
    ).toBe('1');
  });

  it('deshabilita botón de emisión y bloquea doble clic concurrente en emisión y PDF de solvencia', async () => {
    const opsStore = useOperationsStore();
    const units = [{ id: 1, identificador: 'Apto 1-A', estructura_id: 1, alicuota: '25.0000' }];
    opsStore.data.unidades = units;
    vi.spyOn(opsStore, 'fetchUnidades').mockResolvedValue(units);

    const financeStore = useFinanceStore();
    const certFixture = {
      id: 1,
      folio: 'SOLV-202611-0001-ABCD',
      unidad_id: 1,
      identificador_unidad: 'Apto 1-A',
      emitido_por_id: 1,
      fecha_emision: '2026-11-24T10:00:00Z',
      fecha_vencimiento: '2026-12-24',
      deuda_verificada_usd: '0.00',
      firma_hmac: 'b'.repeat(64),
      qr_token: `SOLV-202611-0001-ABCD.${'b'.repeat(64)}`,
    };

    let resolveEmit!: (cert: typeof certFixture) => void;
    const emitirSpy = vi
      .spyOn(financeStore, 'emitirCertificadoSolvencia')
      .mockImplementation(() => {
        financeStore.isLoading = true;
        return new Promise((resolve) => {
          resolveEmit = (cert) => {
            financeStore.data.certificadoSolvenciaActivo = cert;
            financeStore.isLoading = false;
            resolve(cert);
          };
        });
      });

    const wrapper = mount(SolvencyCertificateView);
    await flushPromises();

    const emitBtn = wrapper.find('#btn-emitir-solvencia');
    await Promise.all([emitBtn.trigger('click'), emitBtn.trigger('click')]);
    await flushPromises();
    expect((emitBtn.element as HTMLButtonElement).disabled).toBe(true);
    await emitBtn.trigger('click');
    expect(emitirSpy).toHaveBeenCalledTimes(1);

    resolveEmit(certFixture);
    await flushPromises();
    expect((emitBtn.element as HTMLButtonElement).disabled).toBe(false);

    // Doble clic en el mismo tick sobre descargar y reenviar PDF de solvencia
    let resolveDownload!: (res: { filename: string; size: number }) => void;
    const downloadSpy = vi.spyOn(financeStore, 'descargarSolvenciaPdf').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveDownload = resolve;
        }),
    );
    const dlBtn = wrapper.find('#btn-descargar-solvencia-pdf');
    await Promise.all([dlBtn.trigger('click'), dlBtn.trigger('click')]);
    expect(downloadSpy).toHaveBeenCalledTimes(1);
    resolveDownload({ filename: 'solvencia.pdf', size: 120 });
    await flushPromises();

    let resolveResend!: (res: { mensaje: string; estado: string }) => void;
    const resendSpy = vi.spyOn(financeStore, 'reenviarSolvenciaPdf').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveResend = resolve;
        }),
    );
    const rsBtn = wrapper.find('#btn-reenviar-solvencia-pdf');
    await Promise.all([rsBtn.trigger('click'), rsBtn.trigger('click')]);
    expect(resendSpy).toHaveBeenCalledTimes(1);
    resolveResend({ mensaje: 'Solvencia enviada por correo.', estado: 'ENCOLADO' });
    await flushPromises();
  });
});
