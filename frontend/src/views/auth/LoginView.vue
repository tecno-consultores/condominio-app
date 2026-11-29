<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import CopyButton from '../../components/common/CopyButton.vue';
import ContextualHelpModal from '../../components/layout/ContextualHelpModal.vue';
import ThemeToggleButton from '../../components/layout/ThemeToggleButton.vue';
import { useAuthStore, type UsuarioPerfil } from '../../stores/authStore';
import { buildQrSvgData, type QrSvgData } from '../../utils/qrGenerator';
import { isSafeRedirectUrl } from '../../utils/security';

const authStore = useAuthStore();
const router = useRouter();
const route = useRoute();

const correo = ref('');
const password = ref('');
const showPassword = ref(false);
const errorBanner = ref<string | null>(null);
const isHelpOpen = ref(false);
const mfaCode = ref('');
const pendingProfileAfterRecovery = ref<UsuarioPerfil | null>(null);

const isIdleTimeoutNotice = computed<boolean>(() => route.query?.reason === 'idle_timeout');

const registerLinkTarget = computed(() => {
  const redirectParam = typeof route.query?.redirect === 'string' ? route.query.redirect : null;
  if (redirectParam && isSafeRedirectUrl(redirectParam)) {
    return { path: '/register', query: { redirect: redirectParam } };
  }
  return '/register';
});

const enrollQrData = computed<QrSvgData | null>(() => {
  const uri = authStore.pendingMfaChallenge?.otpauthUri;
  if (!uri) {
    return null;
  }
  try {
    return buildQrSvgData(uri, { ecLevel: 'M', quietZone: 2 });
  } catch {
    return null;
  }
});

const issuedRecoveryText = computed<string>(() =>
  authStore.lastIssuedRecoveryCodes ? authStore.lastIssuedRecoveryCodes.join('\n') : '',
);

function syncAriaInvalid(event: Event): void {
  const el = event.target as HTMLInputElement;
  el.setAttribute('aria-invalid', el.checkValidity() ? 'false' : 'true');
}

function syncAriaInvalidOnInput(event: Event): void {
  const el = event.target as HTMLInputElement | null;
  if (el && el.hasAttribute('aria-invalid')) {
    syncAriaInvalid(event);
  }
}

async function navigateAfterAuth(profile: UsuarioPerfil | null): Promise<void> {
  if (!profile || !profile.es_activo || profile.rol === 'FANTASMA') {
    await router.push('/espera-aprobacion');
    return;
  }
  if (profile.debe_cambiar_password) {
    await router.push('/cambiar-clave-obligatorio');
    return;
  }
  const redirectParam = typeof route.query?.redirect === 'string' ? route.query.redirect : null;
  const destino = isSafeRedirectUrl(redirectParam) ? (redirectParam as string) : '/dashboard';
  await router.push(destino);
}

async function onSubmit(): Promise<void> {
  errorBanner.value = null;
  if (!correo.value.trim() || !password.value) {
    errorBanner.value = 'Por favor ingrese su correo electrónico y contraseña.';
    return;
  }
  try {
    const profile = await authStore.login(correo.value.trim(), password.value);
    if (authStore.pendingMfaChallenge) {
      mfaCode.value = '';
      return;
    }
    await navigateAfterAuth(profile);
  } catch {
    errorBanner.value = authStore.errorMessage || 'Credenciales inválidas.';
  }
}

async function onSubmitMfa(): Promise<void> {
  errorBanner.value = null;
  const challenge = authStore.pendingMfaChallenge;
  if (!challenge) {
    return;
  }
  if (mfaCode.value.trim().length < 6) {
    errorBanner.value = 'Ingrese el código TOTP de 6 dígitos o un código de recuperación.';
    return;
  }
  try {
    const profile = await authStore.verifyLogin2fa(challenge.challengeId, mfaCode.value.trim());
    mfaCode.value = '';
    if (authStore.lastIssuedRecoveryCodes && authStore.lastIssuedRecoveryCodes.length > 0) {
      pendingProfileAfterRecovery.value = profile;
      return;
    }
    await navigateAfterAuth(profile);
  } catch {
    errorBanner.value = authStore.errorMessage || 'Código 2FA inválido o reto expirado.';
  }
}

function handleBackToLogin(): void {
  errorBanner.value = null;
  mfaCode.value = '';
  authStore.clearMfaChallenge();
}

async function handleContinueAfterRecovery(): Promise<void> {
  const profile = pendingProfileAfterRecovery.value ?? authStore.data;
  pendingProfileAfterRecovery.value = null;
  authStore.clearIssuedRecoveryCodes();
  await navigateAfterAuth(profile);
}
</script>

<template>
  <main class="auth-page">
    <section class="auth-card" aria-labelledby="login-heading">
      <div class="auth-card__header-row">
        <h1 id="login-heading" class="auth-card__title">Iniciar Sesión — Condominio App</h1>
        <div class="auth-card__header-actions">
          <ThemeToggleButton button-id="btn-theme-toggle" compact />
          <button
            id="btn-contextual-help"
            type="button"
            class="auth-card__help-btn"
            aria-label="Abrir ayuda de inicio de sesión"
            @click="isHelpOpen = true"
          >
            ?
          </button>
        </div>
      </div>
      <p class="auth-card__subtitle">
        Acceda al estado de cobranza, reporte de pagos e incidencias de su comunidad.
      </p>

      <div
        v-if="isIdleTimeoutNotice"
        id="login-idle-timeout-banner"
        class="banner--warning"
        role="status"
        aria-live="polite"
      >
        Su sesión se cerró automáticamente por inactividad. Inicie sesión nuevamente para continuar.
      </div>

      <div v-if="errorBanner" id="login-error-banner" class="banner--error" role="alert">
        {{ errorBanner }}
      </div>

      <!-- Paso 3 (opcional): Códigos de recuperación tras enrolamiento 2FA obligatorio -->
      <div
        v-if="authStore.lastIssuedRecoveryCodes && authStore.lastIssuedRecoveryCodes.length > 0"
        id="login-recovery-codes-panel"
        class="mfa-panel"
      >
        <h2 class="mfa-panel__title">2FA Activado — Guarde sus códigos de recuperación</h2>
        <p class="auth-card__subtitle">
          Estos 8 códigos de un solo uso se muestran una única vez. Guárdelos en un lugar seguro.
        </p>
        <pre id="login-recovery-codes-text" class="mfa-panel__codes">{{ issuedRecoveryText }}</pre>
        <div class="mfa-panel__actions">
          <CopyButton
            id="btn-copy-login-recovery"
            target-id="login-recovery-codes-text"
            label="Copiar códigos de recuperación"
          />
          <button
            id="btn-login-recovery-continue"
            type="button"
            class="btn-primary"
            @click="handleContinueAfterRecovery"
          >
            Continuar al panel
          </button>
        </div>
      </div>

      <!-- Paso 2: Verificación o enrolamiento obligatorio 2FA (SEC-16) -->
      <form
        v-else-if="authStore.pendingMfaChallenge"
        id="form-login-2fa"
        class="auth-form"
        novalidate
        @submit.prevent="onSubmitMfa"
      >
        <p id="login-2fa-message" class="auth-card__subtitle">
          {{ authStore.pendingMfaChallenge.message }}
        </p>

        <div
          v-if="authStore.pendingMfaChallenge.mode === 'enroll'"
          id="login-2fa-enroll-box"
          class="mfa-enroll"
        >
          <div v-if="enrollQrData" class="mfa-enroll__qr-wrap">
            <svg
              id="login-2fa-qr-svg"
              :viewBox="enrollQrData.viewBox"
              width="196"
              height="196"
              role="img"
              aria-label="Código QR de configuración 2FA obligatoria"
              shape-rendering="crispEdges"
            >
              <rect width="100%" height="100%" fill="#ffffff" />
              <path :d="enrollQrData.pathData" fill="#000000" />
            </svg>
          </div>
          <div v-if="authStore.pendingMfaChallenge.totpSecret" class="mfa-enroll__secret-row">
            <code id="login-2fa-manual-secret" class="mfa-enroll__secret">{{
              authStore.pendingMfaChallenge.totpSecret
            }}</code>
            <CopyButton
              id="btn-copy-login-2fa-secret"
              target-id="login-2fa-manual-secret"
              label="Copiar clave manual 2FA"
            />
          </div>
        </div>

        <div class="field">
          <label for="login-2fa-code" class="field__label">
            {{
              authStore.pendingMfaChallenge.mode === 'enroll'
                ? 'Código TOTP de 6 dígitos de su aplicación'
                : 'Código TOTP (6 dígitos) o código de recuperación'
            }}
          </label>
          <input
            id="login-2fa-code"
            v-model="mfaCode"
            type="text"
            autocomplete="one-time-code"
            autocorrect="off"
            autocapitalize="none"
            spellcheck="false"
            enterkeyhint="done"
            required
            class="field__input"
          />
        </div>

        <button
          id="btn-login-2fa-submit"
          type="submit"
          class="btn-primary"
          :disabled="authStore.isLoading"
          :aria-busy="authStore.isLoading"
        >
          {{ authStore.isLoading ? 'Verificando 2FA...' : 'Verificar e ingresar' }}
        </button>

        <button
          id="btn-login-2fa-back"
          type="button"
          class="btn-secondary-link"
          @click="handleBackToLogin"
        >
          Volver al inicio de sesión
        </button>
      </form>

      <!-- Paso 1: Correo y contraseña -->
      <form v-else id="login-form" class="auth-form" novalidate @submit.prevent="onSubmit">
        <div class="field">
          <label for="login-correo" class="field__label">Correo electrónico</label>
          <span id="login-correo-hint" class="field__hint">Ejemplo: vecino@condominio.com</span>
          <input
            id="login-correo"
            v-model="correo"
            name="email"
            type="email"
            autocomplete="username"
            spellcheck="false"
            enterkeyhint="next"
            required
            aria-describedby="login-correo-hint"
            class="field__input"
            @blur="syncAriaInvalid"
            @input="syncAriaInvalidOnInput"
          />
        </div>

        <div class="field">
          <div class="field__header">
            <label for="login-password" class="field__label">Contraseña</label>
            <button
              id="btn-toggle-password"
              type="button"
              class="field__toggle"
              :aria-pressed="showPassword"
              @click="showPassword = !showPassword"
            >
              {{ showPassword ? 'Ocultar' : 'Mostrar' }}
            </button>
          </div>
          <input
            id="login-password"
            v-model="password"
            name="password"
            :type="showPassword ? 'text' : 'password'"
            autocomplete="current-password"
            enterkeyhint="done"
            required
            class="field__input"
            @blur="syncAriaInvalid"
            @input="syncAriaInvalidOnInput"
          />
        </div>

        <button
          id="btn-login-submit"
          type="submit"
          class="btn-primary"
          :disabled="authStore.isLoading"
          :aria-busy="authStore.isLoading"
        >
          {{ authStore.isLoading ? 'Verificando...' : 'Iniciar sesión' }}
        </button>
      </form>

      <p class="auth-card__footer">
        <router-link id="link-forgot-password" to="/recuperar-clave" class="auth-card__link">
          ¿Olvidó su contraseña? Recuperar acceso
        </router-link>
      </p>

      <p class="auth-card__footer">
        ¿Nuevo residente en el condominio?
        <router-link id="link-go-register" :to="registerLinkTarget" class="auth-card__link">
          Solicitar registro de unidad
        </router-link>
      </p>
    </section>

    <ContextualHelpModal :open="isHelpOpen" path="/login" @close="isHelpOpen = false" />
  </main>
</template>

<style scoped>
.auth-page {
  flex: 1 0 auto;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1.5rem 1rem;
  background-color: var(--surface-canvas);
  color: var(--text-primary);
}

.auth-card {
  width: 100%;
  max-width: 420px;
  background-color: var(--surface-card);
  border: 1px solid var(--border-subtle);
  border-block-start: 4px solid var(--brand-accent);
  border-radius: var(--radius-lg);
  box-shadow: var(--surface-hairline), var(--shadow-elevated);
  padding: 1.75rem 1.5rem;
}

.auth-card__title {
  font-size: 1.35rem;
  margin: 0 0 0.5rem;
  color: var(--text-primary);
  text-wrap: balance;
}

.auth-card__subtitle {
  font-size: 0.875rem;
  color: var(--text-secondary);
  margin: 0 0 1.25rem;
  text-wrap: pretty;
}

.banner--warning {
  padding: 0.75rem 1rem;
  margin-bottom: 1rem;
  border-radius: var(--radius-sm);
  background-color: var(--status-warn-bg);
  border: 1px solid var(--status-warn-border);
  color: var(--status-warn-text);
  font-size: 0.875rem;
  font-weight: 600;
}

.banner--error {
  padding: 0.75rem 1rem;
  margin-bottom: 1rem;
  border-radius: var(--radius-sm);
  background-color: var(--status-danger-bg);
  border: 1px solid var(--status-danger-border);
  color: var(--status-danger-text);
  font-size: 0.875rem;
  font-weight: 600;
}

.mfa-panel {
  display: flex;
  flex-direction: column;
  gap: 0.85rem;
}

.mfa-panel__title {
  margin: 0;
  font-size: 1rem;
  font-weight: 800;
  color: var(--text-primary);
}

.mfa-panel__codes {
  margin: 0;
  padding: 0.75rem;
  border-radius: var(--radius-sm);
  background-color: var(--surface-subtle);
  border: 1px solid var(--border-subtle);
  font-size: 0.9rem;
  font-weight: 700;
  line-height: 1.55;
}

.mfa-panel__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem;
}

.mfa-enroll {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.75rem;
}

.mfa-enroll__qr-wrap {
  padding: 0.65rem;
  background-color: #ffffff;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-sm);
}

.mfa-enroll__secret-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
}

.mfa-enroll__secret {
  padding: 0.35rem 0.6rem;
  border-radius: var(--radius-sm);
  background-color: var(--surface-subtle);
  border: 1px solid var(--border-subtle);
  font-size: 0.85rem;
  font-weight: 700;
  word-break: break-all;
}

.btn-secondary-link {
  min-block-size: 2.75rem;
  background: transparent;
  border: 1px solid var(--border-control);
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}

.auth-form {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.field {
  display: flex;
  flex-direction: column;
}

.field__header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.field__label {
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 0.25rem;
}

.field__hint {
  font-size: 0.75rem;
  color: var(--text-tertiary);
  margin-bottom: 0.35rem;
}

.field__toggle {
  background: transparent;
  border: none;
  color: var(--brand-accent);
  font-size: 0.8125rem;
  font-weight: 600;
  cursor: pointer;
  min-block-size: 2.75rem;
  min-inline-size: 2.75rem;
  padding: 0.25rem 0.5rem;
}

.field__input {
  min-block-size: 2.75rem;
  padding: 0.65rem 0.75rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  background-color: var(--surface-subtle);
  color: var(--text-primary);
  font-size: 0.95rem;
}

.field__input:user-invalid {
  border-color: var(--status-danger-border);
  background-color: var(--status-danger-tint);
}

.field__input:user-valid {
  border-color: var(--status-ok-border);
}

.btn-primary {
  margin-top: 0.5rem;
  min-height: 48px;
  padding: 0.75rem 1rem;
  border-radius: var(--radius-sm);
  border: none;
  background-color: var(--brand-600);
  color: var(--text-on-accent);
  font-size: 1rem;
  font-weight: 700;
  box-shadow: var(--btn-raised-shadow);
  cursor: pointer;
  transition:
    transform 0.1s ease,
    box-shadow 0.15s ease;
}

.btn-primary:active:not(:disabled) {
  transform: translateY(1px);
  box-shadow: none;
}

.btn-primary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.auth-card__footer {
  margin-top: 1.25rem;
  font-size: 0.85rem;
  color: var(--text-secondary);
  text-align: center;
}

.auth-card__link {
  display: inline-flex;
  align-items: center;
  min-block-size: 2.75rem;
  color: var(--brand-accent);
  font-weight: 600;
}

.auth-card__header-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.75rem;
}

.auth-card__header-actions {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  flex-shrink: 0;
}

.auth-card__help-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  inline-size: 2.75rem;
  block-size: 2.75rem;
  border-radius: 50%;
  border: 1px solid var(--border-control);
  background-color: var(--surface-card);
  color: var(--brand-accent);
  font-size: 0.9375rem;
  font-weight: 700;
  cursor: pointer;
  transition:
    background-color 0.15s ease,
    color 0.15s ease,
    border-color 0.15s ease;
  flex-shrink: 0;
}

.auth-card__help-btn:hover {
  background-color: var(--brand-600);
  color: var(--text-on-accent);
  border-color: var(--brand-600);
}
</style>
