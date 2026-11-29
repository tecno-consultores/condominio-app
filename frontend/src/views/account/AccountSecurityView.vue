<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores) -->

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import CopyButton from '../../components/common/CopyButton.vue';
import { useAuthStore, type RolUsuario } from '../../stores/authStore';
import { useFeatureFlagsStore } from '../../stores/featureFlagsStore';
import { buildQrSvgData, type QrSvgData } from '../../utils/qrGenerator';

type AccountTab = 'perfil' | 'password' | '2fa';

const PRIVILEGED_2FA_ROLES = new Set<RolUsuario>([
  'ADMINISTRADOR',
  'PRESIDENTE',
  'VICEPRESIDENTE',
  'TESORERO',
  'SECRETARIO',
  'VOCERO',
]);

const authStore = useAuthStore();
const featureFlagsStore = useFeatureFlagsStore();

const activeTab = ref<AccountTab>('perfil');
const tabOrder: readonly AccountTab[] = ['perfil', 'password', '2fa'];
const tabRefs = ref<Partial<Record<AccountTab, HTMLButtonElement | null>>>({});

const feedbackSuccess = ref<string | null>(null);
const feedbackError = ref<string | null>(null);

// Tab 1: Perfil y correo
const telefonoInput = ref<string>(authStore.data?.telefono ?? '');
const nuevoCorreo = ref<string>('');
const correoPasswordActual = ref<string>('');
const correoTotpCode = ref<string>('');
const pendingEmailVerification = ref<string | null>(null);
const emailVerifyCode = ref<string>('');

// Tab 2: Cambio voluntario de contraseña
const pwdActual = ref<string>('');
const pwdNueva = ref<string>('');
const pwdConfirmar = ref<string>('');
const pwdTotpCode = ref<string>('');
const showPwdActual = ref<boolean>(false);
const showPwdNueva = ref<boolean>(false);

// Tab 3: 2FA TOTP
const init2faPassword = ref<string>('');
const setupSecretManual = ref<string | null>(null);
const setupOtpauthUri = ref<string | null>(null);
const confirm2faCode = ref<string>('');
const issuedRecoveryCodes = ref<string[] | null>(null);
const disable2faPassword = ref<string>('');
const disable2faCode = ref<string>('');

const has2faEnabled = computed<boolean>(() => Boolean(authStore.data?.totp_enabled));
const remainingRecoveryCount = computed<number>(
  () => authStore.data?.codigos_recuperacion_restantes ?? 0,
);
const isPrivilegedRole = computed<boolean>(
  () => authStore.userRole !== null && PRIVILEGED_2FA_ROLES.has(authStore.userRole),
);
const mustKeep2faActive = computed<boolean>(
  () => featureFlagsStore.exigir2faPrivilegiados && isPrivilegedRole.value,
);

const setupQrData = computed<QrSvgData | null>(() => {
  if (!setupOtpauthUri.value) {
    return null;
  }
  try {
    return buildQrSvgData(setupOtpauthUri.value, { ecLevel: 'M', quietZone: 2 });
  } catch {
    return null;
  }
});

const recoveryCodesText = computed<string>(() =>
  issuedRecoveryCodes.value ? issuedRecoveryCodes.value.join('\n') : '',
);

watch(
  () => authStore.data?.telefono,
  (nextTel) => {
    if (typeof nextTel === 'string') {
      telefonoInput.value = nextTel;
    }
  },
);

onMounted(() => {
  if (authStore.data?.telefono) {
    telefonoInput.value = authStore.data.telefono;
  }
});

function setTabRef(tab: AccountTab, el: unknown): void {
  tabRefs.value[tab] = el instanceof HTMLButtonElement ? el : null;
}

function switchTab(tab: AccountTab): void {
  activeTab.value = tab;
  feedbackError.value = null;
}

function handleTabKeydown(event: KeyboardEvent, current: AccountTab): void {
  const idx = tabOrder.indexOf(current);
  let targetIdx: number | null = null;
  if (event.key === 'ArrowRight') {
    targetIdx = (idx + 1) % tabOrder.length;
  } else if (event.key === 'ArrowLeft') {
    targetIdx = (idx - 1 + tabOrder.length) % tabOrder.length;
  } else if (event.key === 'Home') {
    targetIdx = 0;
  } else if (event.key === 'End') {
    targetIdx = tabOrder.length - 1;
  }
  if (targetIdx !== null) {
    event.preventDefault();
    const nextTab = tabOrder[targetIdx];
    switchTab(nextTab);
    tabRefs.value[nextTab]?.focus();
  }
}

function clearBanners(): void {
  feedbackSuccess.value = null;
  feedbackError.value = null;
}

async function handleSaveProfile(): Promise<void> {
  clearBanners();
  const cleanTel = telefonoInput.value.trim();
  if (cleanTel.length < 5 || cleanTel.length > 30) {
    feedbackError.value = 'El teléfono debe tener entre 5 y 30 caracteres.';
    return;
  }
  try {
    await authStore.updateMyProfile(cleanTel);
    feedbackSuccess.value = 'Teléfono de contacto actualizado correctamente.';
  } catch {
    feedbackError.value = authStore.errorMessage || 'No se pudo actualizar el perfil.';
  }
}

async function handleRequestEmailChange(): Promise<void> {
  clearBanners();
  if (!nuevoCorreo.value.trim() || !correoPasswordActual.value) {
    feedbackError.value = 'Ingrese el nuevo correo electrónico y su contraseña actual.';
    return;
  }
  try {
    const res = await authStore.requestEmailChange(
      nuevoCorreo.value.trim(),
      correoPasswordActual.value,
      correoTotpCode.value || undefined,
    );
    correoPasswordActual.value = '';
    correoTotpCode.value = '';
    if (res.estado === 'PENDIENTE_VERIFICACION') {
      pendingEmailVerification.value = res.correo;
      feedbackSuccess.value = res.mensaje;
    } else {
      pendingEmailVerification.value = null;
      nuevoCorreo.value = '';
      feedbackSuccess.value = res.mensaje;
    }
  } catch {
    feedbackError.value = authStore.errorMessage || 'No se pudo procesar el cambio de correo.';
  }
}

async function handleConfirmEmailChange(): Promise<void> {
  clearBanners();
  if (emailVerifyCode.value.trim().length < 6) {
    feedbackError.value = 'Ingrese el código de verificación de 6 dígitos enviado a su correo.';
    return;
  }
  try {
    const res = await authStore.confirmEmailChange(emailVerifyCode.value.trim());
    pendingEmailVerification.value = null;
    emailVerifyCode.value = '';
    nuevoCorreo.value = '';
    feedbackSuccess.value = res.mensaje;
  } catch {
    feedbackError.value = authStore.errorMessage || 'Código de verificación inválido o expirado.';
  }
}

async function handleChangePassword(): Promise<void> {
  clearBanners();
  if (!pwdActual.value || pwdNueva.value.length < 8) {
    feedbackError.value = 'La nueva contraseña debe tener al menos 8 caracteres.';
    return;
  }
  if (pwdNueva.value !== pwdConfirmar.value) {
    feedbackError.value = 'La confirmación de la nueva contraseña no coincide.';
    return;
  }
  try {
    const res = await authStore.changeMyPassword(
      pwdActual.value,
      pwdNueva.value,
      pwdTotpCode.value || undefined,
    );
    pwdActual.value = '';
    pwdNueva.value = '';
    pwdConfirmar.value = '';
    pwdTotpCode.value = '';
    feedbackSuccess.value = res.mensaje || 'Contraseña actualizada exitosamente.';
  } catch {
    feedbackError.value = authStore.errorMessage || 'No se pudo actualizar la contraseña.';
  }
}

async function handleStart2fa(): Promise<void> {
  clearBanners();
  if (!init2faPassword.value) {
    feedbackError.value = 'Ingrese su contraseña actual para iniciar la configuración 2FA.';
    return;
  }
  try {
    const res = await authStore.start2faSetup(init2faPassword.value);
    setupSecretManual.value = res.secret_manual;
    setupOtpauthUri.value = res.otpauth_uri;
    init2faPassword.value = '';
    confirm2faCode.value = '';
    issuedRecoveryCodes.value = null;
  } catch {
    feedbackError.value = authStore.errorMessage || 'No se pudo iniciar la configuración 2FA.';
  }
}

async function handleConfirm2fa(): Promise<void> {
  clearBanners();
  if (confirm2faCode.value.trim().length < 6) {
    feedbackError.value = 'Ingrese el código TOTP de 6 dígitos generado por su aplicación.';
    return;
  }
  try {
    const res = await authStore.confirm2faSetup(confirm2faCode.value.trim());
    setupSecretManual.value = null;
    setupOtpauthUri.value = null;
    confirm2faCode.value = '';
    issuedRecoveryCodes.value = res.codigos_recuperacion;
    feedbackSuccess.value = res.mensaje;
  } catch {
    feedbackError.value = authStore.errorMessage || 'El código TOTP es inválido o expiró.';
  }
}

function handleDownloadRecoveryCodes(): void {
  if (!issuedRecoveryCodes.value || issuedRecoveryCodes.value.length === 0) {
    return;
  }
  const content = [
    'Condominio App — Códigos de recuperación 2FA (uso único)',
    `Cuenta: ${authStore.data?.correo ?? ''}`,
    '',
    ...issuedRecoveryCodes.value,
    '',
    'Guarde este archivo en un lugar seguro. Cada código puede utilizarse una sola vez.',
  ].join('\n');
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'condominio-codigos-recuperacion-2fa.txt';
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

async function handleDisable2fa(): Promise<void> {
  clearBanners();
  if (!disable2faPassword.value || disable2faCode.value.trim().length < 6) {
    feedbackError.value = 'Ingrese su contraseña actual y un código TOTP o de recuperación válido.';
    return;
  }
  try {
    const res = await authStore.disable2fa(disable2faPassword.value, disable2faCode.value.trim());
    disable2faPassword.value = '';
    disable2faCode.value = '';
    issuedRecoveryCodes.value = null;
    feedbackSuccess.value = res.mensaje;
  } catch {
    feedbackError.value = authStore.errorMessage || 'No se pudo desactivar el 2FA.';
  }
}
</script>

<template>
  <section id="account-security-view" class="account-view" aria-labelledby="account-heading">
    <header class="account-view__header">
      <div>
        <h1 id="account-heading" class="account-view__title">Mi Cuenta y Seguridad 2FA</h1>
        <p class="account-view__subtitle">
          Administre su teléfono de contacto, correo electrónico, contraseña y doble factor TOTP.
        </p>
      </div>
      <span
        id="badge-account-2fa-status"
        class="account-view__badge"
        :class="has2faEnabled ? 'account-view__badge--ok' : 'account-view__badge--muted'"
      >
        {{ has2faEnabled ? '2FA TOTP Activo' : '2FA Desactivado' }}
      </span>
    </header>

    <div
      v-if="feedbackError"
      id="account-error-banner"
      class="account-view__alert account-view__alert--danger"
      role="alert"
    >
      {{ feedbackError }}
    </div>

    <div
      v-if="feedbackSuccess"
      id="account-success-banner"
      class="account-view__alert account-view__alert--success"
      role="status"
      aria-live="polite"
    >
      {{ feedbackSuccess }}
    </div>

    <div class="account-view__tablist" role="tablist" aria-label="Secciones de Mi Cuenta">
      <button
        id="tab-cuenta-perfil"
        :ref="(el) => setTabRef('perfil', el)"
        type="button"
        role="tab"
        class="account-view__tab"
        :class="{ 'account-view__tab--active': activeTab === 'perfil' }"
        :aria-selected="activeTab === 'perfil'"
        aria-controls="panel-cuenta-perfil"
        :tabindex="activeTab === 'perfil' ? 0 : -1"
        @click="switchTab('perfil')"
        @keydown="handleTabKeydown($event, 'perfil')"
      >
        Datos y Correo
      </button>

      <button
        id="tab-cuenta-password"
        :ref="(el) => setTabRef('password', el)"
        type="button"
        role="tab"
        class="account-view__tab"
        :class="{ 'account-view__tab--active': activeTab === 'password' }"
        :aria-selected="activeTab === 'password'"
        aria-controls="panel-cuenta-password"
        :tabindex="activeTab === 'password' ? 0 : -1"
        @click="switchTab('password')"
        @keydown="handleTabKeydown($event, 'password')"
      >
        Contraseña
      </button>

      <button
        id="tab-cuenta-2fa"
        :ref="(el) => setTabRef('2fa', el)"
        type="button"
        role="tab"
        class="account-view__tab"
        :class="{ 'account-view__tab--active': activeTab === '2fa' }"
        :aria-selected="activeTab === '2fa'"
        aria-controls="panel-cuenta-2fa"
        :tabindex="activeTab === '2fa' ? 0 : -1"
        @click="switchTab('2fa')"
        @keydown="handleTabKeydown($event, '2fa')"
      >
        Autenticación 2FA
      </button>
    </div>

    <!-- PANEL 1: PERFIL Y CORREO -->
    <div
      v-if="activeTab === 'perfil'"
      id="panel-cuenta-perfil"
      role="tabpanel"
      aria-labelledby="tab-cuenta-perfil"
      class="account-view__grid"
    >
      <article class="account-card">
        <h2 class="account-card__title">Identidad y Teléfono</h2>
        <p class="account-card__hint">
          Nombre completo y cédula permanecen protegidos por integridad documental LPH.
        </p>

        <dl class="account-dl">
          <div>
            <dt>Nombre completo</dt>
            <dd id="account-readonly-nombre">{{ authStore.data?.nombre || '—' }}</dd>
          </div>
          <div>
            <dt>Cédula / Documento</dt>
            <dd id="account-readonly-cedula">{{ authStore.data?.cedula || '—' }}</dd>
          </div>
          <div>
            <dt>Rol asignado</dt>
            <dd id="account-readonly-rol">{{ authStore.data?.rol || '—' }}</dd>
          </div>
        </dl>

        <form id="form-account-perfil" class="account-form" @submit.prevent="handleSaveProfile">
          <div class="field">
            <label for="input-account-telefono" class="field__label">Teléfono de contacto</label>
            <input
              id="input-account-telefono"
              v-model="telefonoInput"
              type="tel"
              autocomplete="tel"
              minlength="5"
              maxlength="30"
              required
              class="field__input"
            />
          </div>
          <button
            id="btn-save-account-perfil"
            type="submit"
            class="btn-primary"
            :disabled="authStore.isLoading"
          >
            Guardar teléfono
          </button>
        </form>
      </article>

      <article class="account-card">
        <h2 class="account-card__title">Cambiar Correo Electrónico</h2>
        <p class="account-card__hint">
          Correo actual: <strong id="account-current-correo">{{ authStore.data?.correo }}</strong>
        </p>

        <form
          id="form-account-correo"
          class="account-form"
          @submit.prevent="handleRequestEmailChange"
        >
          <div class="field">
            <label for="input-nuevo-correo" class="field__label">Nuevo correo electrónico</label>
            <input
              id="input-nuevo-correo"
              v-model="nuevoCorreo"
              type="email"
              autocomplete="email"
              spellcheck="false"
              required
              class="field__input"
            />
          </div>

          <div class="field">
            <label for="input-correo-password" class="field__label">Contraseña actual</label>
            <input
              id="input-correo-password"
              v-model="correoPasswordActual"
              type="password"
              autocomplete="current-password"
              minlength="8"
              required
              class="field__input"
            />
          </div>

          <div v-if="has2faEnabled" class="field">
            <label for="input-correo-totp" class="field__label">Código 2FA (6 dígitos)</label>
            <input
              id="input-correo-totp"
              v-model="correoTotpCode"
              type="text"
              inputmode="numeric"
              autocomplete="one-time-code"
              autocorrect="off"
              autocapitalize="none"
              spellcheck="false"
              maxlength="12"
              required
              class="field__input"
            />
          </div>

          <button
            id="btn-submit-account-correo"
            type="submit"
            class="btn-primary"
            :disabled="authStore.isLoading"
          >
            Actualizar correo
          </button>
        </form>

        <form
          v-if="pendingEmailVerification"
          id="form-confirm-account-correo"
          class="account-form account-form--nested"
          @submit.prevent="handleConfirmEmailChange"
        >
          <p class="account-card__hint">
            Ingrese el código de 6 dígitos enviado a <strong>{{ pendingEmailVerification }}</strong
            >.
          </p>
          <div class="field">
            <label for="input-email-verify-code" class="field__label">Código de verificación</label>
            <input
              id="input-email-verify-code"
              v-model="emailVerifyCode"
              type="text"
              inputmode="numeric"
              autocomplete="one-time-code"
              autocorrect="off"
              autocapitalize="none"
              spellcheck="false"
              minlength="6"
              maxlength="12"
              required
              class="field__input"
            />
          </div>
          <button
            id="btn-confirm-account-correo"
            type="submit"
            class="btn-primary"
            :disabled="authStore.isLoading"
          >
            Confirmar nuevo correo
          </button>
        </form>
      </article>
    </div>

    <!-- PANEL 2: CONTRASEÑA -->
    <div
      v-else-if="activeTab === 'password'"
      id="panel-cuenta-password"
      role="tabpanel"
      aria-labelledby="tab-cuenta-password"
      class="account-view__single"
    >
      <article class="account-card">
        <h2 class="account-card__title">Cambiar Contraseña</h2>
        <p class="account-card__hint">
          Al cambiar su contraseña se revocarán todas las sesiones abiertas en otros dispositivos.
        </p>

        <form
          id="form-account-password"
          class="account-form"
          @submit.prevent="handleChangePassword"
        >
          <div class="field">
            <div class="field__header">
              <label for="input-pwd-actual" class="field__label">Contraseña actual</label>
              <button
                type="button"
                class="field__toggle"
                :aria-pressed="showPwdActual"
                @click="showPwdActual = !showPwdActual"
              >
                {{ showPwdActual ? 'Ocultar' : 'Mostrar' }}
              </button>
            </div>
            <input
              id="input-pwd-actual"
              v-model="pwdActual"
              :type="showPwdActual ? 'text' : 'password'"
              autocomplete="current-password"
              minlength="8"
              required
              class="field__input"
            />
          </div>

          <div class="field">
            <div class="field__header">
              <label for="input-pwd-nueva" class="field__label">Nueva contraseña</label>
              <button
                type="button"
                class="field__toggle"
                :aria-pressed="showPwdNueva"
                @click="showPwdNueva = !showPwdNueva"
              >
                {{ showPwdNueva ? 'Ocultar' : 'Mostrar' }}
              </button>
            </div>
            <input
              id="input-pwd-nueva"
              v-model="pwdNueva"
              :type="showPwdNueva ? 'text' : 'password'"
              autocomplete="new-password"
              minlength="8"
              maxlength="128"
              required
              class="field__input"
            />
          </div>

          <div class="field">
            <label for="input-pwd-confirmar" class="field__label">Confirmar nueva contraseña</label>
            <input
              id="input-pwd-confirmar"
              v-model="pwdConfirmar"
              :type="showPwdNueva ? 'text' : 'password'"
              autocomplete="new-password"
              minlength="8"
              maxlength="128"
              required
              class="field__input"
            />
          </div>

          <div v-if="has2faEnabled" class="field">
            <label for="input-pwd-totp" class="field__label">Código 2FA (6 dígitos)</label>
            <input
              id="input-pwd-totp"
              v-model="pwdTotpCode"
              type="text"
              inputmode="numeric"
              autocomplete="one-time-code"
              autocorrect="off"
              autocapitalize="none"
              spellcheck="false"
              maxlength="12"
              required
              class="field__input"
            />
          </div>

          <button
            id="btn-submit-account-password"
            type="submit"
            class="btn-primary"
            :disabled="authStore.isLoading"
          >
            Cambiar contraseña
          </button>
        </form>
      </article>
    </div>

    <!-- PANEL 3: AUTENTICACIÓN 2FA TOTP -->
    <div
      v-else
      id="panel-cuenta-2fa"
      role="tabpanel"
      aria-labelledby="tab-cuenta-2fa"
      class="account-view__single"
    >
      <article class="account-card">
        <h2 class="account-card__title">Autenticación de Dos Factores (TOTP)</h2>
        <p class="account-card__hint">
          Compatible con Google Authenticator, FreeOTP, Aegis o Bitwarden. El QR se genera
          localmente sin servicios externos.
        </p>

        <!-- Códigos de respaldo emitidos una única vez -->
        <div
          v-if="issuedRecoveryCodes && issuedRecoveryCodes.length > 0"
          id="totp-recovery-codes-box"
          class="recovery-box"
          role="region"
          aria-labelledby="recovery-box-heading"
        >
          <h3 id="recovery-box-heading" class="recovery-box__title">
            Guarde sus 8 códigos de recuperación (se muestran una sola vez)
          </h3>
          <p class="recovery-box__hint">
            Si pierde su teléfono, podrá usar cualquiera de estos códigos de un solo uso para
            ingresar.
          </p>
          <pre id="totp-recovery-codes-text" class="recovery-box__codes">{{
            recoveryCodesText
          }}</pre>
          <div class="recovery-box__actions">
            <CopyButton
              id="btn-copy-recovery-codes"
              target-id="totp-recovery-codes-text"
              label="Copiar códigos de recuperación"
            />
            <button
              id="btn-download-recovery-codes"
              type="button"
              class="btn-secondary"
              @click="handleDownloadRecoveryCodes"
            >
              Descargar .txt
            </button>
          </div>
        </div>

        <!-- Estado 1: 2FA desactivado -->
        <template v-if="!has2faEnabled">
          <form
            v-if="!setupSecretManual"
            id="form-2fa-start"
            class="account-form"
            @submit.prevent="handleStart2fa"
          >
            <div class="field">
              <label for="input-2fa-start-password" class="field__label">
                Confirme su contraseña actual para generar el código QR
              </label>
              <input
                id="input-2fa-start-password"
                v-model="init2faPassword"
                type="password"
                autocomplete="current-password"
                minlength="8"
                required
                class="field__input"
              />
            </div>
            <button
              id="btn-start-2fa"
              type="submit"
              class="btn-primary"
              :disabled="authStore.isLoading"
            >
              Activar autenticación 2FA
            </button>
          </form>

          <div v-else id="totp-setup-panel" class="totp-setup">
            <p class="account-card__hint">
              1. Escanee el código QR con su aplicación autenticadora o copie la clave manual.
            </p>

            <div class="totp-setup__qr-wrap">
              <svg
                v-if="setupQrData"
                id="totp-setup-qr-svg"
                :viewBox="setupQrData.viewBox"
                width="208"
                height="208"
                role="img"
                aria-label="Código QR para configurar autenticación 2FA TOTP"
                shape-rendering="crispEdges"
                class="totp-setup__qr"
              >
                <rect width="100%" height="100%" fill="#ffffff" />
                <path :d="setupQrData.pathData" fill="#000000" />
              </svg>
            </div>

            <div class="totp-setup__secret-row">
              <code id="totp-manual-secret" class="totp-setup__secret">{{
                setupSecretManual
              }}</code>
              <CopyButton
                id="btn-copy-totp-secret"
                target-id="totp-manual-secret"
                label="Copiar clave secreta TOTP"
              />
            </div>

            <form id="form-2fa-confirm" class="account-form" @submit.prevent="handleConfirm2fa">
              <div class="field">
                <label for="input-2fa-confirm-code" class="field__label">
                  2. Ingrese el código de 6 dígitos generado por su app
                </label>
                <input
                  id="input-2fa-confirm-code"
                  v-model="confirm2faCode"
                  type="text"
                  inputmode="numeric"
                  autocomplete="one-time-code"
                  autocorrect="off"
                  autocapitalize="none"
                  spellcheck="false"
                  minlength="6"
                  maxlength="12"
                  required
                  class="field__input"
                />
              </div>
              <div class="totp-setup__actions">
                <button
                  id="btn-confirm-2fa"
                  type="submit"
                  class="btn-primary"
                  :disabled="authStore.isLoading"
                >
                  Confirmar y activar 2FA
                </button>
                <button
                  id="btn-cancel-2fa-setup"
                  type="button"
                  class="btn-secondary"
                  @click="
                    setupSecretManual = null;
                    setupOtpauthUri = null;
                  "
                >
                  Cancelar
                </button>
              </div>
            </form>
          </div>
        </template>

        <!-- Estado 2: 2FA activo -->
        <template v-else>
          <p id="totp-remaining-recovery" class="account-card__hint">
            Códigos de recuperación disponibles:
            <strong class="tabular-num">{{ remainingRecoveryCount }}</strong>
          </p>

          <p
            v-if="mustKeep2faActive"
            id="totp-policy-lock-notice"
            class="account-view__alert account-view__alert--warning"
          >
            La política de seguridad del condominio exige 2FA activo para su rol ({{
              authStore.userRole
            }}). No puede desactivarlo mientras la política esté habilitada.
          </p>

          <form
            v-else
            id="form-2fa-disable"
            class="account-form"
            @submit.prevent="handleDisable2fa"
          >
            <div class="field">
              <label for="input-2fa-disable-password" class="field__label">Contraseña actual</label>
              <input
                id="input-2fa-disable-password"
                v-model="disable2faPassword"
                type="password"
                autocomplete="current-password"
                minlength="8"
                required
                class="field__input"
              />
            </div>
            <div class="field">
              <label for="input-2fa-disable-code" class="field__label">
                Código TOTP (6 dígitos) o código de recuperación
              </label>
              <input
                id="input-2fa-disable-code"
                v-model="disable2faCode"
                type="text"
                autocomplete="one-time-code"
                autocorrect="off"
                autocapitalize="none"
                spellcheck="false"
                minlength="6"
                maxlength="32"
                required
                class="field__input"
              />
            </div>
            <button
              id="btn-disable-2fa"
              type="submit"
              class="btn-danger"
              :disabled="authStore.isLoading"
            >
              Desactivar autenticación 2FA
            </button>
          </form>
        </template>
      </article>
    </div>
  </section>
</template>

<style scoped>
.account-view {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.account-view__header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.75rem;
}

.account-view__title {
  margin: 0;
  font-size: 1.45rem;
  font-weight: 800;
  color: var(--text-primary);
}

.account-view__subtitle {
  margin: 0.25rem 0 0;
  font-size: 0.9rem;
  color: var(--text-secondary);
}

.account-view__badge {
  display: inline-flex;
  align-items: center;
  min-block-size: 2rem;
  padding: 0.25rem 0.75rem;
  border-radius: var(--radius-pill);
  font-size: 0.8125rem;
  font-weight: 700;
}

.account-view__badge--ok {
  background-color: var(--status-ok-bg);
  border: 1px solid var(--status-ok-border);
  color: var(--status-ok-text);
}

.account-view__badge--muted {
  background-color: var(--surface-subtle);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
}

.account-view__alert {
  padding: 0.75rem 1rem;
  border-radius: var(--radius-sm);
  font-size: 0.875rem;
  font-weight: 600;
}

.account-view__alert--danger {
  background-color: var(--status-danger-bg);
  border: 1px solid var(--status-danger-border);
  color: var(--status-danger-text);
}

.account-view__alert--success {
  background-color: var(--status-ok-bg);
  border: 1px solid var(--status-ok-border);
  color: var(--status-ok-text);
}

.account-view__alert--warning {
  background-color: var(--status-warn-bg);
  border: 1px solid var(--status-warn-border);
  color: var(--status-warn-text);
}

.account-view__tablist {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  border-bottom: 1px solid var(--border-subtle);
  padding-bottom: 0.5rem;
}

.account-view__tab {
  min-block-size: 2.75rem;
  padding: 0.5rem 1rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-subtle);
  background-color: var(--surface-card);
  color: var(--text-secondary);
  font-size: 0.875rem;
  font-weight: 700;
  cursor: pointer;
}

.account-view__tab--active {
  background-color: var(--brand-600);
  border-color: var(--brand-600);
  color: var(--text-on-accent);
}

.account-view__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 1.25rem;
}

.account-view__single {
  max-inline-size: 40rem;
}

.account-card {
  background-color: var(--surface-card);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-lg);
  padding: 1.25rem;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.account-card__title {
  margin: 0;
  font-size: 1.1rem;
  font-weight: 700;
  color: var(--text-primary);
}

.account-card__hint {
  margin: 0;
  font-size: 0.875rem;
  color: var(--text-secondary);
}

.account-dl {
  margin: 0;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 0.75rem;
  padding: 0.75rem;
  border-radius: var(--radius-sm);
  background-color: var(--surface-subtle);
}

.account-dl dt {
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--text-tertiary);
}

.account-dl dd {
  margin: 0.15rem 0 0;
  font-size: 0.9rem;
  font-weight: 700;
  color: var(--text-primary);
}

.account-form {
  display: flex;
  flex-direction: column;
  gap: 0.85rem;
}

.account-form--nested {
  padding-top: 0.75rem;
  border-top: 1px dashed var(--border-subtle);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.field__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.field__label {
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--text-primary);
}

.field__toggle {
  background: transparent;
  border: none;
  color: var(--brand-accent);
  font-size: 0.8125rem;
  font-weight: 600;
  cursor: pointer;
  min-block-size: 2.75rem;
  padding: 0.25rem 0.5rem;
}

.field__input {
  min-block-size: 2.75rem;
  padding: 0.55rem 0.75rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  background-color: var(--surface-subtle);
  color: var(--text-primary);
  font-size: 0.95rem;
}

.btn-primary,
.btn-secondary,
.btn-danger {
  min-block-size: 2.75rem;
  padding: 0.6rem 1.1rem;
  border-radius: var(--radius-sm);
  font-size: 0.9rem;
  font-weight: 700;
  cursor: pointer;
  align-self: flex-start;
}

.btn-primary {
  border: none;
  background-color: var(--brand-600);
  color: var(--text-on-accent);
}

.btn-secondary {
  border: 1px solid var(--border-control);
  background-color: var(--surface-subtle);
  color: var(--text-primary);
}

.btn-danger {
  border: 1px solid var(--status-danger-border);
  background-color: var(--status-danger-bg);
  color: var(--status-danger-text);
}

.btn-primary:disabled,
.btn-danger:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.totp-setup {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.totp-setup__qr-wrap {
  display: flex;
  justify-content: center;
  padding: 0.75rem;
  background-color: #ffffff;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
  inline-size: fit-content;
}

.totp-setup__qr {
  display: block;
}

.totp-setup__secret-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
}

.totp-setup__secret {
  padding: 0.5rem 0.75rem;
  border-radius: var(--radius-sm);
  background-color: var(--surface-subtle);
  border: 1px solid var(--border-subtle);
  font-size: 0.9rem;
  font-weight: 700;
  letter-spacing: 0.08em;
  word-break: break-all;
}

.totp-setup__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
}

.recovery-box {
  padding: 1rem;
  border-radius: var(--radius-sm);
  background-color: var(--status-warn-bg);
  border: 1px solid var(--status-warn-border);
  display: flex;
  flex-direction: column;
  gap: 0.65rem;
}

.recovery-box__title {
  margin: 0;
  font-size: 0.95rem;
  font-weight: 800;
  color: var(--status-warn-text);
}

.recovery-box__hint {
  margin: 0;
  font-size: 0.85rem;
  color: var(--status-warn-text);
}

.recovery-box__codes {
  margin: 0;
  padding: 0.75rem;
  border-radius: var(--radius-sm);
  background-color: var(--surface-card);
  border: 1px solid var(--border-subtle);
  color: var(--text-primary);
  font-size: 0.95rem;
  font-weight: 700;
  line-height: 1.6;
}

.recovery-box__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem;
}
</style>
