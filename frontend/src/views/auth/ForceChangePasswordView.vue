<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Condominio App Contributors -->

<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import ContextualHelpModal from '../../components/layout/ContextualHelpModal.vue';
import ThemeToggleButton from '../../components/layout/ThemeToggleButton.vue';
import { useIdempotency } from '../../composables/useIdempotency';
import { useAuthStore } from '../../stores/authStore';

const authStore = useAuthStore();
const router = useRouter();
const { currentKey, rotateKey } = useIdempotency();

const currentPassword = ref('');
const newPassword = ref('');
const errorBanner = ref<string | null>(null);
const isHelpOpen = ref(false);

function validatePasswordInputs(): string | null {
  if (!currentPassword.value) {
    return 'Debe ingresar su contraseña actual o temporal.';
  }
  if (newPassword.value.length < 8 || newPassword.value.length > 128) {
    return 'La nueva contraseña debe tener entre 8 y 128 caracteres.';
  }
  if (newPassword.value === currentPassword.value) {
    return 'La nueva contraseña debe ser diferente a la actual.';
  }
  return null;
}

async function onSubmit(): Promise<void> {
  errorBanner.value = null;
  const validationErr = validatePasswordInputs();
  if (validationErr) {
    errorBanner.value = validationErr;
    return;
  }

  try {
    await authStore.changePassword(currentPassword.value, newPassword.value, currentKey.value);
    rotateKey();
    await router.push('/dashboard');
  } catch {
    errorBanner.value =
      authStore.errorMessage || 'No se pudo actualizar la contraseña. Verifique su clave actual.';
  }
}

async function handleLogout(): Promise<void> {
  await authStore.logout();
  await router.push('/login');
}
</script>

<template>
  <main class="auth-page">
    <section class="auth-card" aria-labelledby="force-change-heading">
      <div class="auth-card__header">
        <span class="auth-card__badge">Rotación Obligatoria</span>
        <h1 id="force-change-heading" class="auth-card__title">Cambio Obligatorio de Contraseña</h1>
      </div>

      <p class="auth-card__subtitle">
        Su cuenta posee una contraseña temporal asignada por la Junta. Por seguridad, debe definir
        una nueva contraseña personal antes de acceder al panel.
      </p>

      <div v-if="errorBanner" id="change-password-error-banner" class="banner--error" role="alert">
        {{ errorBanner }}
      </div>

      <form id="form-change-password" class="auth-form" novalidate @submit.prevent="onSubmit">
        <div class="field">
          <label for="input-current-password" class="field__label">Contraseña actual</label>
          <input
            id="input-current-password"
            v-model="currentPassword"
            name="current_password"
            type="password"
            autocomplete="current-password"
            required
            class="field__input"
          />
        </div>

        <div class="field">
          <label for="input-new-password" class="field__label">Nueva contraseña</label>
          <input
            id="input-new-password"
            v-model="newPassword"
            name="new_password"
            type="password"
            autocomplete="new-password"
            minlength="8"
            maxlength="128"
            required
            class="field__input"
          />
        </div>

        <button
          id="btn-change-password-submit"
          type="submit"
          class="btn-primary"
          :disabled="authStore.isLoading"
          :aria-busy="authStore.isLoading"
        >
          {{ authStore.isLoading ? 'Actualizando...' : 'Actualizar contraseña' }}
        </button>

        <button id="btn-logout" type="button" class="btn-secondary" @click="handleLogout">
          Cerrar sesión
        </button>
      </form>

      <div class="auth-card__utility-actions">
        <ThemeToggleButton button-id="btn-theme-toggle" compact />
        <button
          id="btn-contextual-help"
          type="button"
          class="auth-card__help-btn"
          aria-label="Abrir ayuda de cambio obligatorio de contraseña"
          @click="isHelpOpen = true"
        >
          ?
        </button>
      </div>
    </section>

    <ContextualHelpModal
      :open="isHelpOpen"
      path="/cambiar-clave-obligatorio"
      @close="isHelpOpen = false"
    />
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
  max-width: 460px;
  background-color: var(--surface-card);
  border: 1px solid var(--border-subtle);
  border-block-start: 4px solid var(--status-warn-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--surface-hairline), var(--shadow-elevated);
  padding: 1.75rem 1.5rem;
}

.auth-card__header {
  margin-bottom: 0.25rem;
}

.auth-card__utility-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 0.5rem;
  margin-top: 1rem;
  padding-top: 0.75rem;
  border-top: 1px solid var(--border-subtle);
}

.auth-card__badge {
  display: inline-block;
  margin-bottom: 0.5rem;
  padding: 0.25rem 0.75rem;
  border-radius: var(--radius-pill);
  background-color: var(--status-warn-bg);
  color: var(--status-warn-text);
  font-size: 0.75rem;
  font-weight: 700;
  text-transform: uppercase;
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

.auth-form {
  display: flex;
  flex-direction: column;
  gap: 1rem;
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

.btn-primary {
  margin-top: 0.25rem;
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
}

.btn-primary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-secondary {
  min-height: 48px;
  padding: 0.75rem 1rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  background: transparent;
  color: var(--text-primary);
  font-weight: 600;
  cursor: pointer;
}
</style>
