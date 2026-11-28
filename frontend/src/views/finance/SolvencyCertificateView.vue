<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Condominio App Contributors -->

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import CopyButton from '../../components/common/CopyButton.vue';
import { useIdempotency } from '../../composables/useIdempotency';
import { useAuthStore } from '../../stores/authStore';
import { useFinanceStore } from '../../stores/financeStore';
import { useOperationsStore } from '../../stores/operationsStore';
import { buildQrSvgData, type QrSvgData } from '../../utils/qrGenerator';

const route = useRoute();
const authStore = useAuthStore();
const financeStore = useFinanceStore();
const operationsStore = useOperationsStore();
const { currentKey, rotateKey } = useIdempotency();

const selectedUnidadId = ref(1);
const verifyFolio = ref('');
const verifySig = ref('');
const validationError = ref<string | null>(null);
const successBanner = ref<string | null>(null);
const pdfFeedback = ref<string | null>(null);
const pdfBusy = ref(false);

const solvencyQrData = computed<QrSvgData | null>(() => {
  const token = financeStore.data.certificadoSolvenciaActivo?.qr_token;
  if (!token) {
    return null;
  }
  try {
    return buildQrSvgData(token, { ecLevel: 'M', quietZone: 2 });
  } catch {
    return null;
  }
});

const verificationResultClass = computed(() => {
  const verificacion = financeStore.data.verificacionSolvencia;
  if (!verificacion) {
    return '';
  }
  if (!verificacion.valido) {
    return 'solvency-view__certificate--danger';
  }
  return verificacion.vigente
    ? 'solvency-view__certificate--ok'
    : 'solvency-view__certificate--warn';
});

onMounted(async () => {
  await operationsStore.fetchUnidades();
  if (authStore.activeUnitId !== null) {
    selectedUnidadId.value = authStore.activeUnitId;
    return;
  }
  const firstUnit = operationsStore.data.unidades[0];
  if (firstUnit) {
    selectedUnidadId.value = firstUnit.id;
  }
});

watch(
  () => authStore.activeUnitId,
  (newUnitId) => {
    if (newUnitId !== null) {
      selectedUnidadId.value = newUnitId;
    }
  },
);

async function handleEmitSolvency(): Promise<void> {
  if (financeStore.isLoading) {
    return;
  }
  validationError.value = null;
  successBanner.value = null;
  pdfFeedback.value = null;

  try {
    const cert = await financeStore.emitirCertificadoSolvencia(
      selectedUnidadId.value,
      currentKey.value,
    );
    rotateKey();
    verifyFolio.value = cert.folio;
    verifySig.value = cert.firma_hmac;
    successBanner.value = `Certificado ${cert.folio} emitido para ${cert.identificador_unidad}.`;
  } catch {
    // Error preservado en financeStore.errorMessage
  }
}

async function handleDownloadSolvencyPdf(): Promise<void> {
  if (pdfBusy.value || financeStore.isLoading) {
    return;
  }
  const cert = financeStore.data.certificadoSolvenciaActivo;
  if (!cert) {
    return;
  }
  pdfFeedback.value = null;
  pdfBusy.value = true;
  try {
    await financeStore.descargarSolvenciaPdf(cert.id);
    pdfFeedback.value = 'Certificado de solvencia PDF descargado correctamente.';
  } catch {
    // Error preservado en financeStore.errorMessage
  } finally {
    pdfBusy.value = false;
  }
}

async function handleResendSolvencyPdf(): Promise<void> {
  if (pdfBusy.value || financeStore.isLoading) {
    return;
  }
  const cert = financeStore.data.certificadoSolvenciaActivo;
  if (!cert) {
    return;
  }
  pdfFeedback.value = null;
  pdfBusy.value = true;
  try {
    const res = await financeStore.reenviarSolvenciaPdf(cert.id);
    const msg =
      res.mensaje || 'Certificado de solvencia PDF encolado para envío por correo electrónico.';
    successBanner.value = msg;
    pdfFeedback.value = msg;
  } catch {
    // Error preservado en financeStore.errorMessage
  } finally {
    pdfBusy.value = false;
  }
}

function handlePrintSolvencyQr(): void {
  if (typeof window !== 'undefined' && typeof window.print === 'function') {
    window.print();
  }
}

async function handleVerifySolvency(): Promise<void> {
  validationError.value = null;
  successBanner.value = null;

  if (verifyFolio.value.trim().length < 4 || verifySig.value.trim().length < 8) {
    validationError.value = 'Indique el folio y la firma criptográfica HMAC-SHA256 a verificar.';
    return;
  }

  const rawCondo = route?.query?.condominio_id;
  const parsedCondo =
    typeof rawCondo === 'string' && /^\d+$/.test(rawCondo) ? Number.parseInt(rawCondo, 10) : null;

  try {
    if (parsedCondo !== null) {
      await financeStore.verificarCertificadoSolvencia(
        verifyFolio.value,
        verifySig.value,
        parsedCondo,
      );
    } else {
      await financeStore.verificarCertificadoSolvencia(verifyFolio.value, verifySig.value);
    }
  } catch {
    // Error preservado en financeStore.errorMessage
  }
}
</script>

<template>
  <section class="solvency-view" aria-labelledby="solvency-view-heading">
    <header class="solvency-view__header">
      <h1 id="solvency-view-heading" class="solvency-view__title">
        Certificado Digital de Solvencia (Art. 14 LPH)
      </h1>
      <p class="solvency-view__subtitle">
        Emita y verifique certificados inmutables con sello criptográfico HMAC-SHA256 para unidades
        con deuda cero ($0.00 USD).
      </p>
    </header>

    <div
      v-if="financeStore.errorMessage"
      id="solvencia-error-banner"
      class="solvency-view__alert solvency-view__alert--warning"
      role="alert"
    >
      {{ financeStore.errorMessage }}
    </div>

    <div
      v-if="successBanner"
      id="solvencia-success-banner"
      class="solvency-view__alert solvency-view__alert--success"
      role="status"
    >
      {{ successBanner }}
    </div>

    <p v-if="validationError" id="solvencia-validation-error" class="solvency-view__error">
      {{ validationError }}
    </p>

    <div class="solvency-view__layout">
      <article id="card-solvencia-status" class="solvency-view__card">
        <h2 class="solvency-view__card-title">Emisión de Certificado de Solvencia</h2>

        <div class="solvency-view__field">
          <label for="input-solvencia-unidad-id" class="solvency-view__label">
            Unidad Habitacional
          </label>
          <select
            id="input-solvencia-unidad-id"
            v-model.number="selectedUnidadId"
            class="solvency-view__input"
          >
            <option v-for="u in operationsStore.data.unidades" :key="u.id" :value="u.id">
              {{ u.identificador }}
            </option>
          </select>
        </div>

        <button
          id="btn-emitir-solvencia"
          type="button"
          class="solvency-view__submit"
          :disabled="financeStore.isLoading"
          @click="handleEmitSolvency"
        >
          Emitir Certificado de Solvencia
        </button>

        <div
          v-if="financeStore.data.certificadoSolvenciaActivo"
          id="qr-solvencia-badge"
          :data-cert-id="financeStore.data.certificadoSolvenciaActivo.id"
          class="solvency-view__certificate solvency-view__certificate--ok"
        >
          <div class="solvency-view__cert-row">
            <span>Folio Oficial:</span>
            <strong>{{ financeStore.data.certificadoSolvenciaActivo.folio }}</strong>
          </div>
          <div class="solvency-view__cert-row">
            <span>Unidad:</span>
            <strong>{{ financeStore.data.certificadoSolvenciaActivo.identificador_unidad }}</strong>
          </div>
          <div class="solvency-view__cert-row">
            <span>Deuda Verificada:</span>
            <strong class="tabular-nums">
              ${{ financeStore.data.certificadoSolvenciaActivo.deuda_verificada_usd }} USD
            </strong>
          </div>
          <div class="solvency-view__cert-row">
            <span>Vigencia Hasta:</span>
            <strong>{{ financeStore.data.certificadoSolvenciaActivo.fecha_vencimiento }}</strong>
          </div>
          <div
            v-if="
              (financeStore.data.certificadoSolvenciaActivo.estacionamientos?.length ?? 0) > 0 ||
              (financeStore.data.certificadoSolvenciaActivo.maleteros?.length ?? 0) > 0
            "
            id="solvency-complements-list"
            class="solvency-view__complements"
          >
            <span class="solvency-view__complements-title">Complementos vinculados:</span>
            <ul class="solvency-view__complements-items">
              <li
                v-for="est in financeStore.data.certificadoSolvenciaActivo.estacionamientos ?? []"
                :key="`cert-est-${est.id}`"
              >
                Estacionamiento {{ est.codigo }} ({{ est.ubicacion }})
                <span v-if="est.tarifa_fija_usd"> · ${{ est.tarifa_fija_usd }} USD</span>
              </li>
              <li
                v-for="mal in financeStore.data.certificadoSolvenciaActivo.maleteros ?? []"
                :key="`cert-mal-${mal.id}`"
              >
                Maletero {{ mal.codigo }} ({{ mal.ubicacion }})
                <span v-if="mal.tarifa_fija_usd"> · ${{ mal.tarifa_fija_usd }} USD</span>
              </li>
            </ul>
          </div>
          <div class="solvency-view__qr-box">
            <div class="solvency-view__qr-header">
              <span class="solvency-view__qr-label">Sello QR HMAC-SHA256</span>
              <CopyButton
                id="btn-copy-solvency-token"
                target-id="solvency-qr-token"
                label="Copiar sello QR HMAC-SHA256 de solvencia"
              />
            </div>
            <div v-if="solvencyQrData" class="solvency-view__qr-graphic-wrap">
              <svg
                id="solvency-qr-graphic"
                class="solvency-view__qr-svg"
                :viewBox="solvencyQrData.viewBox"
                width="140"
                height="140"
                role="img"
                shape-rendering="crispEdges"
                :aria-label="`Código QR del certificado ${financeStore.data.certificadoSolvenciaActivo.folio}`"
              >
                <rect width="100%" height="100%" fill="#ffffff" />
                <path :d="solvencyQrData.pathData" fill="#000000" />
              </svg>
            </div>
            <code id="solvency-qr-token" class="solvency-view__qr-code">
              {{ financeStore.data.certificadoSolvenciaActivo.qr_token }}
            </code>
          </div>
          <div class="solvency-view__actions">
            <button
              id="btn-descargar-solvencia-pdf"
              type="button"
              class="solvency-view__action-btn"
              :disabled="pdfBusy || financeStore.isLoading"
              @click="handleDownloadSolvencyPdf"
            >
              Descargar PDF
            </button>
            <button
              id="btn-reenviar-solvencia-pdf"
              type="button"
              class="solvency-view__action-btn"
              :disabled="pdfBusy || financeStore.isLoading"
              @click="handleResendSolvencyPdf"
            >
              Reenviar PDF por Correo
            </button>
            <button
              id="btn-print-solvency-qr"
              type="button"
              class="solvency-view__action-btn"
              @click="handlePrintSolvencyQr"
            >
              Imprimir Certificado / QR
            </button>
          </div>
          <p
            v-if="pdfFeedback"
            id="pdf-action-feedback"
            role="status"
            class="solvency-view__pdf-feedback"
          >
            {{ pdfFeedback }}
          </p>
        </div>
      </article>

      <form
        id="form-verificar-solvencia"
        class="solvency-view__card"
        novalidate
        @submit.prevent="handleVerifySolvency"
      >
        <h2 class="solvency-view__card-title">Verificación Pública de Autenticidad</h2>

        <div class="solvency-view__field">
          <label for="input-verificar-folio" class="solvency-view__label">
            Folio del Certificado
          </label>
          <input
            id="input-verificar-folio"
            v-model="verifyFolio"
            type="text"
            class="solvency-view__input"
            placeholder="Ej. SOLV-202610-0001-ABCD"
          />
        </div>

        <div class="solvency-view__field">
          <label for="input-verificar-sig" class="solvency-view__label">
            Firma Criptográfica (HMAC-SHA256)
          </label>
          <input
            id="input-verificar-sig"
            v-model="verifySig"
            type="text"
            class="solvency-view__input"
            placeholder="Digest hexadecimal de 64 caracteres"
          />
        </div>

        <button id="btn-verificar-solvencia" type="submit" class="solvency-view__submit">
          Verificar Firma y Vigencia
        </button>

        <div
          v-if="financeStore.data.verificacionSolvencia"
          id="solvencia-verificacion-result"
          class="solvency-view__certificate"
          :class="verificationResultClass"
        >
          <strong>
            <span aria-hidden="true">{{
              financeStore.data.verificacionSolvencia.valido ? '✓ ' : '✕ '
            }}</span>
            {{
              financeStore.data.verificacionSolvencia.valido ? 'CERTIFICADO AUTÉNTICO' : 'INVÁLIDO'
            }}
          </strong>
          <span>
            Unidad: {{ financeStore.data.verificacionSolvencia.identificador_unidad }} · Vigente:
            {{ financeStore.data.verificacionSolvencia.vigente ? 'SÍ' : 'NO' }}
          </span>
          <div
            v-if="
              (financeStore.data.verificacionSolvencia.estacionamientos?.length ?? 0) > 0 ||
              (financeStore.data.verificacionSolvencia.maleteros?.length ?? 0) > 0
            "
            id="solvency-verified-complements"
            class="solvency-view__complements"
          >
            <span class="solvency-view__complements-title">Complementos vinculados:</span>
            <ul class="solvency-view__complements-items">
              <li
                v-for="est in financeStore.data.verificacionSolvencia.estacionamientos ?? []"
                :key="`ver-est-${est.id}`"
              >
                Estacionamiento {{ est.codigo }} ({{ est.ubicacion }})
              </li>
              <li
                v-for="mal in financeStore.data.verificacionSolvencia.maleteros ?? []"
                :key="`ver-mal-${mal.id}`"
              >
                Maletero {{ mal.codigo }} ({{ mal.ubicacion }})
              </li>
            </ul>
          </div>
        </div>
      </form>
    </div>
  </section>
</template>

<style scoped>
.solvency-view {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.solvency-view__title {
  margin: 0;
  font-size: clamp(1.25rem, 3cqi, 1.5rem);
  font-weight: 800;
  color: var(--text-primary);
  text-wrap: balance;
}

.solvency-view__subtitle {
  margin: 0.25rem 0 0;
  font-size: 0.875rem;
  color: var(--text-secondary);
  max-inline-size: 65ch;
}

.solvency-view__alert {
  padding: 0.75rem 1rem;
  border-radius: var(--radius-md);
  font-size: 0.875rem;
  font-weight: 600;
}

.solvency-view__alert--warning {
  background-color: var(--status-warn-bg);
  border: 1px solid var(--status-warn-border);
  color: var(--status-warn-text);
}

.solvency-view__alert--success {
  background-color: var(--status-ok-bg);
  border: 1px solid var(--status-ok-border);
  color: var(--status-ok-text);
}

.solvency-view__error {
  margin: 0;
  color: var(--status-danger-text);
  font-size: 0.85rem;
  font-weight: 700;
}

.solvency-view__layout {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 20rem), 1fr));
  gap: 1rem;
}

.solvency-view__card {
  background-color: var(--surface-card);
  border: 1px solid var(--border-subtle);
  border-block-start: 3px solid var(--brand-accent);
  border-radius: var(--radius-md);
  padding: clamp(1rem, 2.5cqi, 1.25rem);
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  box-shadow: var(--surface-hairline), var(--shadow-card);
}

.solvency-view__card-title {
  margin: 0;
  font-size: 1rem;
  font-weight: 800;
  color: var(--text-primary);
}

.solvency-view__field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.solvency-view__label {
  font-size: 0.8rem;
  font-weight: 700;
  color: var(--text-secondary);
}

.solvency-view__input {
  min-block-size: 2.75rem;
  padding: 0.55rem 0.75rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  background-color: var(--surface-card);
  color: var(--text-primary);
  font-size: 0.875rem;
}

.solvency-view__submit {
  min-block-size: 2.75rem;
  align-self: flex-start;
  padding: 0.6rem 1rem;
  border-radius: var(--radius-sm);
  border: none;
  background-color: var(--brand-600);
  color: var(--text-on-accent);
  font-weight: 700;
  cursor: pointer;
}

.solvency-view__certificate {
  margin-top: 0.5rem;
  padding: 0.875rem;
  border-radius: var(--radius-md);
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
  font-size: 0.85rem;
}

.solvency-view__certificate--ok {
  background-color: var(--status-ok-bg);
  border: 1px solid var(--status-ok-border);
  color: var(--status-ok-text);
}

.solvency-view__certificate--warn {
  background-color: var(--status-warn-bg);
  border: 1px solid var(--status-warn-border);
  color: var(--status-warn-text);
}

.solvency-view__certificate--danger {
  background-color: var(--status-danger-bg);
  border: 1px solid var(--status-danger-border);
  color: var(--status-danger-text);
}

.solvency-view__cert-row {
  display: flex;
  justify-content: space-between;
  gap: 0.5rem;
}

.solvency-view__qr-box {
  margin-top: 0.35rem;
  padding: 0.5rem;
  border-radius: var(--radius-sm);
  background-color: var(--surface-card);
  border: 1px dashed var(--status-ok-border);
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.solvency-view__qr-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}

.solvency-view__qr-label {
  font-size: 0.72rem;
  font-weight: 700;
  color: var(--status-ok-text);
}

.solvency-view__qr-code {
  font-size: 0.72rem;
  word-break: break-all;
  color: var(--text-primary);
}

.solvency-view__qr-graphic-wrap {
  align-self: center;
  padding: 0.5rem;
  background-color: #ffffff;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  inline-size: fit-content;
}

.solvency-view__qr-svg {
  display: block;
  inline-size: 8.75rem;
  block-size: 8.75rem;
}

.solvency-view__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-top: 0.35rem;
}

.solvency-view__action-btn {
  min-block-size: 2.75rem;
  padding: 0.5rem 0.875rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  background-color: var(--surface-card);
  color: var(--text-primary);
  font-size: 0.825rem;
  font-weight: 700;
  cursor: pointer;
}

.solvency-view__pdf-feedback {
  margin: 0.25rem 0 0;
  font-size: 0.825rem;
  font-weight: 700;
  color: var(--status-ok-text);
}

.solvency-view__complements {
  margin-top: 0.25rem;
  padding-top: 0.35rem;
  border-top: 1px dashed var(--status-ok-border);
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
}

.solvency-view__complements-title {
  font-size: 0.75rem;
  font-weight: 700;
}

.solvency-view__complements-items {
  margin: 0;
  padding-left: 1.1rem;
  font-size: 0.78rem;
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
}
</style>
