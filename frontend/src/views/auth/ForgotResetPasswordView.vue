<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Condominio App Contributors -->

<script setup lang="ts">
import { ref } from 'vue';
import ContextualHelpModal from '../../components/layout/ContextualHelpModal.vue';
import ThemeToggleButton from '../../components/layout/ThemeToggleButton.vue';
import { useAuthStore } from '../../stores/authStore';

const authStore = useAuthStore();

const forgotEmail = ref('');
const forgotError = ref<string | null>(null);
const forgotSuccess = ref<string | null>(null);

const resetToken = ref('');
const resetPassword = ref('');
const resetError = ref<string | null>(null);
const resetSuccess = ref<string | null>(null);

const isHelpOpen = ref(false);

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function formatForgotMessage(rawMessage: string): string {
  const lower = rawMessage.toLowerCase();
  if (lower.includes('si el correo') && lower.includes('correo')) {
    return rawMessage;
  }
  return 'Si el correo electrónico se encuentra registrado, recibirá instrucciones en su correo para restablecer su contraseña.';
}

function formatResetMessage(rawMessage: string): string {
  if (rawMessage.toLowerCase().includes('actualizada')) {
    return rawMessage;
  }
  return `Contraseña actualizada correctamente. ${rawMessage}`.trim();
}

async function handleForgotSubmit(): Promise<void> {
  forgotError.value = null;
  forgotSuccess.value = null;

  const cleanEmail = forgotEmail.value.trim();
  if (!EMAIL_PATTERN.test(cleanEmail)) {
    forgotError.value =
      'Debe ingresar un correo electrónico válido para solicitar la recuperación.';
    return;
  }

  try {
    const mensaje = await authStore.forgotPassword(cleanEmail);
    forgotSuccess.value = formatForgotMessage(mensaje);
  } catch {
    forgotError.value =
      authStore.errorMessage || 'No se pudo enviar el correo de recuperación en este momento.';
  }
}

async function handleResetSubmit(): Promise<void> {
  resetError.value = null;
  resetSuccess.value = null;

  const cleanToken = resetToken.value.trim();
  if (cleanToken.length < 6) {
    resetError.value = 'Debe ingresar un token de recuperación válido.';
    return;
  }
  if (resetPassword.value.length < 8 || resetPassword.value.length > 128) {
    resetError.value = 'La nueva contraseña debe tener entre 8 y 128 caracteres.';
    return;
  }

  try {
    const mensaje = await authStore.resetPassword(cleanToken, resetPassword.value);
    resetSuccess.value = formatResetMessage(mensaje);
    resetToken.value = '';
    resetPassword.value = '';
  } catch {
    resetError.value =
      authStore.errorMessage || 'El token de recuperación es inválido, expiró o ya fue utilizado.';
  }
}
</script>

<template>
  <main class="auth-page">
    <section class="auth-card" aria-labelledby="recovery-heading">
      <div class="auth-card__header-row">
        <h1 id="recovery-heading" class="auth-card__title">Recuperación de Contraseña</h1>
        <div class="auth-card__header-actions">
          <ThemeToggleButton button-id="btn-theme-toggle" compact />
          <button
            id="btn-contextual-help"
            type="button"
            class="auth-card__help-btn"
            aria-label="Abrir ayuda de recuperación de contraseña"
            @click="isHelpOpen = true"
          >
            ?
          </button>
        </div>
      </div>
      <p class="auth-card__subtitle">
        Solicite un enlace o token temporal por correo electrónico o ingrese el token recibido para
        establecer su nueva contraseña.
      </p>

      <form
        id="form-forgot-password"
        class="auth-form auth-form--section"
        novalidate
        @submit.prevent="handleForgotSubmit"
      >
        <h2 class="auth-section-title">1. Solicitar token de recuperación</h2>

        <div v-if="forgotError" id="forgot-error-banner" class="banner--error" role="alert">
          {{ forgotError }}
        </div>
        <div v-if="forgotSuccess" id="forgot-success-banner" class="banner--success" role="status">
          {{ forgotSuccess }}
        </div>

        <div class="field">
          <label for="input-forgot-email" class="field__label">Correo electrónico</label>
          <input
            id="input-forgot-email"
            v-model="forgotEmail"
            name="forgot_email"
            type="email"
            autocomplete="email"
            spellcheck="false"
            required
            :aria-invalid="forgotError ? 'true' : undefined"
            class="field__input"
          />
        </div>

        <button
          id="btn-forgot-submit"
          type="submit"
          class="btn-primary"
          :disabled="authStore.isLoading"
          :aria-busy="authStore.isLoading"
        >
          Enviar instrucciones de recuperación
        </button>
      </form>

      <form
        id="form-reset-password"
        class="auth-form auth-form--section"
        novalidate
        @submit.prevent="handleResetSubmit"
      >
        <h2 class="auth-section-title">2. Restablecer con token de un solo uso</h2>

        <div v-if="resetError" id="reset-error-banner" class="banner--error" role="alert">
          {{ resetError }}
        </div>
        <div v-if="resetSuccess" id="reset-success-banner" class="banner--success" role="status">
          {{ resetSuccess }}
        </div>

        <div class="field">
          <label for="input-reset-token" class="field__label">Token de recuperación</label>
          <input
            id="input-reset-token"
            v-model="resetToken"
            name="reset_token"
            type="text"
            autocomplete="one-time-code"
            spellcheck="false"
            required
            class="field__input"
          />
        </div>

        <div class="field">
          <label for="input-reset-password" class="field__label">Nueva contraseña</label>
          <input
            id="input-reset-password"
            v-model="resetPassword"
            name="new_password"
            type="password"
            autocomplete="new-password"
            minlength="8"
            maxlength="128"
            required
            :aria-invalid="resetError ? 'true' : undefined"
            class="field__input"
          />
        </div>

        <button
          id="btn-reset-submit"
          type="submit"
          class="btn-primary"
          :disabled="authStore.isLoading"
          :aria-busy="authStore.isLoading"
        >
          Restablecer contraseña
        </button>
      </form>

      <p class="auth-card__footer">
        <router-link id="link-back-login" to="/login" class="auth-card__link">
          Volver al inicio de sesión
        </router-link>
      </p>
    </section>

    <ContextualHelpModal :open="isHelpOpen" path="/recuperar-clave" @close="isHelpOpen = false" />
  </main>
</template>

<style scoped>
.auth-page {
  min-height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1.5rem 1rem;
  background-color: var(--surface-canvas);
  color: var(--text-primary);
}

.auth-card {
  width: 100%;
  max-width: 480px;
  background-color: var(--surface-card);
  border: 1px solid var(--border-subtle);
  border-block-start: 4px solid var(--brand-accent);
  border-radius: var(--radius-lg);
  box-shadow: var(--surface-hairline), var(--shadow-elevated);
  padding: 1.75rem 1.5rem;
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
}

.auth-card__help-btn:hover {
  background-color: var(--brand-600);
  color: var(--text-on-accent);
  border-color: var(--brand-600);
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

.auth-section-title {
  font-size: 0.95rem;
  font-weight: 700;
  color: var(--text-primary);
  margin: 0;
}

.auth-form {
  display: flex;
  flex-direction: column;
  gap: 0.85rem;
}

.auth-form--section {
  padding-top: 1rem;
  margin-top: 1rem;
  border-top: 1px solid var(--border-subtle);
}

.field {
  display: flex;
  flex-direction: column;
}

.field__label {
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 0.25rem;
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

.banner--error {
  padding: 0.75rem 1rem;
  border-radius: var(--radius-sm);
  background-color: var(--status-danger-bg);
  border: 1px solid var(--status-danger-border);
  color: var(--status-danger-text);
  font-size: 0.875rem;
  font-weight: 600;
}

.banner--success {
  padding: 0.75rem 1rem;
  border-radius: var(--radius-sm);
  background-color: var(--status-ok-bg);
  border: 1px solid var(--status-ok-border);
  color: var(--status-ok-text);
  font-size: 0.875rem;
  font-weight: 600;
}

.btn-primary {
  margin-top: 0.25rem;
  min-height: 48px;
  padding: 0.75rem 1rem;
  border-radius: var(--radius-sm);
  border: none;
  background-color: var(--brand-600);
  color: var(--text-on-accent);
  font-size: 0.95rem;
  font-weight: 700;
  box-shadow: var(--btn-raised-shadow);
  cursor: pointer;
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
</style>
