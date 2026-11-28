<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Condominio App Contributors -->

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue';
import { useAccessAmenitiesStore } from '../../stores/accessAmenitiesStore';
import { useAuthStore } from '../../stores/authStore';

interface DetectedBarcode {
  rawValue?: string;
}

interface BarcodeDetectorLike {
  detect(source: HTMLVideoElement): Promise<DetectedBarcode[]>;
}

interface BarcodeDetectorCtor {
  new (options?: { formats?: string[] }): BarcodeDetectorLike;
}

interface WindowWithBarcodeDetector {
  BarcodeDetector?: BarcodeDetectorCtor;
}

const authStore = useAuthStore();
const store = useAccessAmenitiesStore();
const qrTokenInput = ref('');
const isCameraActive = ref(false);
const isStartingCamera = ref(false);
const cameraError = ref<string | null>(null);
const videoRef = ref<HTMLVideoElement | null>(null);

let activeStream: MediaStream | null = null;
let scanTimer: ReturnType<typeof setInterval> | null = null;
let isDetecting = false;
let isUnmounted = false;

const canVerifyQr = computed(() => {
  const rol = authStore.userRole;
  return rol === 'CONSERJE' || rol === 'PRESIDENTE' || rol === 'VOCERO';
});

function getBarcodeDetectorCtor(): BarcodeDetectorCtor | null {
  if (typeof window === 'undefined') {
    return null;
  }
  const win = window as unknown as WindowWithBarcodeDetector;
  return typeof win.BarcodeDetector === 'function' ? win.BarcodeDetector : null;
}

function stopMediaStream(stream: MediaStream | null): void {
  if (!stream) {
    return;
  }
  for (const track of stream.getTracks()) {
    track.stop();
  }
}

function stopCameraScanner(): void {
  if (scanTimer !== null) {
    clearInterval(scanTimer);
    scanTimer = null;
  }
  stopMediaStream(activeStream);
  activeStream = null;
  if (videoRef.value) {
    videoRef.value.srcObject = null;
  }
  isDetecting = false;
  isCameraActive.value = false;
}

async function handleVerificarQR(): Promise<void> {
  if (!canVerifyQr.value || !qrTokenInput.value.trim()) {
    return;
  }
  try {
    await store.verificarPaseQR(qrTokenInput.value.trim());
  } catch {
    // El error de firma o Anti-Replay se expone en store.error
  }
}

async function detectFromVideo(detector: BarcodeDetectorLike): Promise<void> {
  if (isDetecting || !isCameraActive.value || !videoRef.value) {
    return;
  }
  isDetecting = true;
  try {
    const barcodes = await detector.detect(videoRef.value);
    if (isUnmounted || !isCameraActive.value) {
      return;
    }
    const detected = barcodes.find((item) => item.rawValue && item.rawValue.trim().length > 0);
    const rawValue = detected?.rawValue?.trim();
    if (rawValue) {
      stopCameraScanner();
      qrTokenInput.value = rawValue;
      await handleVerificarQR();
    }
  } catch {
    // Ignorar errores transitorios de lectura por cuadro de video
  } finally {
    isDetecting = false;
  }
}

async function attachVideoStream(stream: MediaStream): Promise<void> {
  isCameraActive.value = true;
  await nextTick();
  if (isUnmounted || !videoRef.value) {
    return;
  }
  let attached = false;
  try {
    videoRef.value.srcObject = stream;
    attached = true;
  } catch {
    // Permitir streams simulados en pruebas E2E o navegadores con MediaProvider estricto
  }
  if (attached && typeof videoRef.value.play === 'function') {
    await Promise.resolve(videoRef.value.play()).catch(() => undefined);
  }
}

async function acquireCameraStream(): Promise<MediaStream | null> {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: 'environment' },
    });
    if (isUnmounted) {
      stopMediaStream(stream);
      return null;
    }
    return stream;
  } catch {
    if (!isUnmounted) {
      cameraError.value =
        'No se pudo acceder a la cámara (permiso denegado o hardware no disponible). Use el formulario manual.';
    }
    return null;
  }
}

function createBarcodeDetector(): BarcodeDetectorLike | null {
  const DetectorCtor = getBarcodeDetectorCtor();
  if (!DetectorCtor) {
    cameraError.value =
      'El navegador no soporta detección óptica BarcodeDetector. Ingrese el token manualmente.';
    return null;
  }
  try {
    return new DetectorCtor({ formats: ['qr_code'] });
  } catch {
    cameraError.value =
      'No se pudo inicializar el detector óptico QR del navegador. Ingrese el token manualmente.';
    return null;
  }
}

async function startCameraScanner(): Promise<void> {
  if (isStartingCamera.value || isCameraActive.value) {
    return;
  }
  cameraError.value = null;
  if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
    cameraError.value =
      'Cámara no disponible en este navegador. Use el ingreso manual del token QR.';
    return;
  }

  isStartingCamera.value = true;
  try {
    const stream = await acquireCameraStream();
    if (!stream) {
      stopCameraScanner();
      return;
    }
    stopMediaStream(activeStream);
    activeStream = stream;

    const detector = createBarcodeDetector();
    if (!detector) {
      stopCameraScanner();
      return;
    }

    await attachVideoStream(activeStream);
    if (isUnmounted) {
      stopCameraScanner();
      return;
    }
    await detectFromVideo(detector);
    if (isCameraActive.value && !isUnmounted) {
      scanTimer = setInterval(() => {
        void detectFromVideo(detector);
      }, 150);
    }
  } finally {
    isStartingCamera.value = false;
  }
}

onBeforeUnmount(() => {
  isUnmounted = true;
  stopCameraScanner();
});
</script>

<template>
  <section class="scanner-view" aria-labelledby="scanner-title">
    <header class="scanner-view__header">
      <h1 id="scanner-title" class="scanner-view__title">
        Escáner y Verificador de Pases QR en Garita
      </h1>
      <p class="scanner-view__subtitle">
        Valide en tiempo constante la firma HMAC-SHA256 y la unicidad Anti-Replay del visitante.
      </p>
    </header>

    <div v-if="!canVerifyQr" id="scanner-rbac-warning" class="alert alert--error" role="alert">
      Acceso exclusivo para Conserjería o Junta Directiva.
    </div>

    <div v-else class="scanner-workspace">
      <div class="card scanner-camera-panel">
        <div class="scanner-camera-panel__actions">
          <button
            v-if="!isCameraActive"
            id="btn-start-camera-qr"
            type="button"
            class="btn btn--secondary"
            :disabled="isStartingCamera"
            @click="startCameraScanner"
          >
            Escanear con Cámara
          </button>
          <button
            v-else
            id="btn-stop-camera-qr"
            type="button"
            class="btn btn--secondary"
            @click="stopCameraScanner"
          >
            Detener Cámara
          </button>
        </div>

        <div v-show="isCameraActive" class="scanner-camera-preview-box">
          <video
            id="scanner-camera-preview"
            ref="videoRef"
            class="scanner-camera-video"
            aria-label="Vista previa de cámara para escaneo QR"
            autoplay
            playsinline
            muted
          />
        </div>

        <div v-if="cameraError" id="scanner-camera-error" class="alert alert--error" role="alert">
          {{ cameraError }}
        </div>
      </div>

      <form
        id="form-verificar-qr-garita"
        class="card scanner-form"
        aria-label="Formulario de verificación de pase QR en garita"
        @submit.prevent="handleVerificarQR"
      >
        <label class="field" for="input-scan-qr-token">
          <span>Token Criptográfico del Pase QR</span>
          <input
            id="input-scan-qr-token"
            v-model="qrTokenInput"
            type="text"
            placeholder="Pegue o escanee el código base64url.firma_hmac…"
            required
          />
        </label>

        <button
          id="btn-verify-qr"
          type="submit"
          class="btn btn--primary"
          :disabled="store.isLoading"
        >
          {{ store.isLoading ? 'Verificando Firma y Nonce…' : 'Verificar Pase QR en Garita' }}
        </button>
      </form>
    </div>

    <div v-if="store.error" id="qr-scan-error-alert" class="alert alert--error" role="alert">
      <strong>Acceso Denegado:</strong> {{ store.error }}
    </div>

    <article
      v-if="store.ultimoEscaneo && !store.error"
      id="qr-scan-success-card"
      class="card result-card"
      aria-live="polite"
    >
      <div class="result-card__header">
        <span class="badge badge--authorized">ACCESO AUTORIZADO</span>
        <span class="result-card__modality">
          {{ store.ultimoEscaneo.estado }} · {{ store.ultimoEscaneo.modalidad }}
        </span>
      </div>

      <h2 class="result-card__visitor">{{ store.ultimoEscaneo.nombre_visitante }}</h2>
      <p class="result-card__detail">
        <strong>Cédula:</strong> {{ store.ultimoEscaneo.cedula_visitante }} ·
        <strong>Unidad Destino:</strong> {{ store.ultimoEscaneo.identificador_unidad }}
      </p>
      <p v-if="store.ultimoEscaneo.placa_vehiculo" class="result-card__detail">
        <strong>Vehículo Autorizado:</strong> {{ store.ultimoEscaneo.placa_vehiculo }}
      </p>
      <p class="result-card__message">{{ store.ultimoEscaneo.mensaje }}</p>
    </article>
  </section>
</template>

<style scoped>
.scanner-view {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.scanner-view__title {
  font-size: 1.35rem;
  font-weight: 700;
  color: var(--text-primary);
  margin: 0;
}

.scanner-view__subtitle {
  color: var(--text-secondary);
  font-size: 0.92rem;
  margin: 0.25rem 0 0;
}

.card {
  background: var(--surface-card);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  padding: 1.25rem;
}

.scanner-form {
  display: flex;
  flex-direction: column;
  gap: 0.9rem;
}

.scanner-workspace {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.scanner-camera-panel {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.scanner-camera-panel__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.scanner-camera-preview-box {
  inline-size: min(100%, 24rem);
  aspect-ratio: 4 / 3;
  border-radius: var(--radius-sm);
  overflow: hidden;
  border: 1px solid var(--border-control);
  background-color: #000000;
}

.scanner-camera-video {
  display: block;
  inline-size: 100%;
  block-size: 100%;
  object-fit: cover;
}

.btn--secondary {
  background: var(--surface-subtle);
  border: 1px solid var(--border-control);
  color: var(--text-primary);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
  font-size: 0.88rem;
  font-weight: 600;
  color: var(--text-primary);
}

.field input {
  min-block-size: 2.75rem;
  padding: 0.65rem 0.8rem;
  border: 1px solid var(--border-control);
  background: var(--surface-card);
  border-radius: var(--radius-sm);
  font-size: 0.95rem;
  color: var(--text-primary);
}

.btn {
  min-block-size: 2.75rem;
  padding: 0.65rem 1.1rem;
  border-radius: var(--radius-sm);
  font-weight: 700;
  cursor: pointer;
  border: none;
}

.btn--primary {
  background: var(--brand-600);
  color: var(--text-on-accent);
}

.alert--error {
  padding: 0.9rem 1rem;
  border-radius: var(--radius-sm);
  background: var(--status-danger-bg);
  border: 1px solid var(--status-danger-border);
  color: var(--status-danger-text);
}

.result-card {
  border-left: 4px solid var(--status-ok-border);
}

.result-card__header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 0.5rem;
}

.badge--authorized {
  background: var(--status-ok-bg);
  color: var(--status-ok-text);
  font-size: 0.75rem;
  font-weight: 700;
  padding: 0.2rem 0.6rem;
  border-radius: var(--radius-pill);
}

.result-card__modality {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--text-secondary);
}

.result-card__visitor {
  margin: 0 0 0.35rem;
  font-size: 1.15rem;
  color: var(--text-primary);
}

.result-card__detail {
  margin: 0.2rem 0;
  color: var(--text-primary);
  font-size: 0.9rem;
}

.result-card__message {
  margin: 0.5rem 0 0;
  font-weight: 600;
  color: var(--status-ok-text);
}
</style>
