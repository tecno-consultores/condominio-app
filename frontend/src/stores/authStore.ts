import { computed, ref } from 'vue';
import { defineStore, getActivePinia } from 'pinia';
import type { Router } from 'vue-router';
import { clearDiagnosticsBuffer } from '../composables/useDiagnosticsCollector';
import { broadcastIdleSyncEvent } from '../composables/useIdleSessionGuard';
import {
  ApiError,
  apiRequest,
  registerUnauthorizedCallback,
  resetCsrfToken,
} from '../services/apiClient';
import { generateIdempotencyKey, isSafeRedirectUrl } from '../utils/security';

let boundRouter: Router | null = null;
const resettersByPinia = new WeakMap<object, Set<() => void>>();

export function registerAuthRouter(router: Router): void {
  boundRouter = router;
}

export function registerSessionResetter(resetFn: () => void): void {
  const activePinia = getActivePinia();
  if (!activePinia) {
    return;
  }
  let group = resettersByPinia.get(activePinia);
  if (!group) {
    group = new Set<() => void>();
    resettersByPinia.set(activePinia, group);
  }
  group.add(resetFn);
}

function runRegisteredResetters(): void {
  const activePinia = getActivePinia();
  if (!activePinia) {
    return;
  }
  const group = resettersByPinia.get(activePinia);
  if (!group) {
    return;
  }
  for (const resetFn of group) {
    resetFn();
  }
}

export type RolUsuario =
  | 'ADMINISTRADOR'
  | 'FANTASMA'
  | 'PROPIETARIO'
  | 'INQUILINO'
  | 'PRESIDENTE'
  | 'VICEPRESIDENTE'
  | 'TESORERO'
  | 'SECRETARIO'
  | 'VOCERO'
  | 'CONSERJE';

export interface UnidadOcupadaResumen {
  id: number;
  identificador: string;
  tipo: 'PROPIETARIO' | 'INQUILINO';
  alicuota: string;
}

export interface UsuarioPerfil {
  id: number;
  nombre: string;
  cedula: string;
  correo: string;
  telefono: string;
  es_activo: boolean;
  rol: RolUsuario;
  debe_cambiar_password?: boolean;
  unidad_activa_id?: number | null;
  unidades_ocupadas?: UnidadOcupadaResumen[];
  totp_enabled?: boolean;
  codigos_recuperacion_restantes?: number;
}

export interface AuthSessionResponse {
  message: string;
  rol: RolUsuario;
  csrf_token: string;
  debe_cambiar_password?: boolean;
  unidad_activa_id?: number | null;
  unidades_ocupadas?: UnidadOcupadaResumen[];
  requires_2fa?: boolean;
  mfa_mode?: 'verify' | 'enroll' | null;
  challenge_id?: string | null;
  totp_secret?: string | null;
  otpauth_uri?: string | null;
  codigos_recuperacion?: string[] | null;
  idle_timeout_minutes?: number | null;
}

export interface PendingMfaChallenge {
  mode: 'verify' | 'enroll';
  challengeId: string;
  totpSecret: string | null;
  otpauthUri: string | null;
  rol: RolUsuario;
  message: string;
}

export interface CambioCorreoResponse {
  estado: 'ACTUALIZADO' | 'PENDIENTE_VERIFICACION';
  correo: string;
  mensaje: string;
}

export interface TotpSetupStartResponse {
  secret_manual: string;
  otpauth_uri: string;
  expira_en_segundos: number;
}

export interface TotpSetupConfirmResponse {
  totp_enabled: boolean;
  codigos_recuperacion: string[];
  mensaje: string;
}

export interface KeepaliveResponse {
  activo: boolean;
  timeout_inactividad_min: number;
  expira_en_segundos: number;
}

export interface MensajeAuthResponse {
  mensaje: string;
}

export interface ChangePasswordResponse {
  mensaje?: string;
  debe_cambiar_password: boolean;
}

export interface RegistroPayload {
  nombre: string;
  cedula: string;
  correo: string;
  telefono: string;
  password: string;
  unidad_solicitada_id: number;
  tipo_ocupante_solicitado: 'PROPIETARIO' | 'INQUILINO';
}

export interface AsyncStoreState<T> {
  data: T | null;
  isLoading: boolean;
  isStale: boolean;
  errorMessage: string | null;
  lastUpdatedAt: number | null;
}

function isValidProfilePayload(payload: unknown): payload is UsuarioPerfil {
  return (
    Boolean(payload) &&
    typeof payload === 'object' &&
    typeof (payload as UsuarioPerfil).id === 'number' &&
    typeof (payload as UsuarioPerfil).rol === 'string'
  );
}

export const useAuthStore = defineStore('auth', () => {
  const data = ref<UsuarioPerfil | null>(null);
  const isLoading = ref<boolean>(false);
  const isStale = ref<boolean>(false);
  const errorMessage = ref<string | null>(null);
  const lastUpdatedAt = ref<number | null>(null);
  const sessionHydrated = ref<boolean>(false);
  const rbacNotice = ref<string | null>(null);
  const pendingMfaChallenge = ref<PendingMfaChallenge | null>(null);
  const lastIssuedRecoveryCodes = ref<string[] | null>(null);

  const isAuthenticated = computed<boolean>(() => data.value !== null);
  const isGhostUser = computed<boolean>(
    () => data.value !== null && (!data.value.es_activo || data.value.rol === 'FANTASMA'),
  );
  const isActiveUser = computed<boolean>(
    () => data.value !== null && data.value.es_activo && data.value.rol !== 'FANTASMA',
  );
  const userRole = computed<RolUsuario | null>(() => data.value?.rol ?? null);
  const activeUnitId = computed<number | null>(() => data.value?.unidad_activa_id ?? null);
  const mustChangePassword = computed<boolean>(() => Boolean(data.value?.debe_cambiar_password));
  const occupiedUnits = computed<UnidadOcupadaResumen[]>(() => data.value?.unidades_ocupadas ?? []);
  const activeUnitSummary = computed<UnidadOcupadaResumen | null>(() => {
    const unitId = activeUnitId.value;
    if (unitId === null) {
      return null;
    }
    return occupiedUnits.value.find((u) => u.id === unitId) ?? null;
  });

  function clearUnauthenticatedState(): void {
    data.value = null;
    isStale.value = false;
    errorMessage.value = null;
    lastUpdatedAt.value = null;
    rbacNotice.value = null;
    pendingMfaChallenge.value = null;
    lastIssuedRecoveryCodes.value = null;
    sessionHydrated.value = true;
    resetCsrfToken();
  }

  function clearSession(): void {
    clearUnauthenticatedState();
    clearDiagnosticsBuffer();
    runRegisteredResetters();
  }

  function teardownAuthState(): void {
    if (data.value !== null) {
      clearSession();
    } else {
      clearUnauthenticatedState();
    }
  }

  async function fetchProfile(): Promise<UsuarioPerfil | null> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const profile = await apiRequest<UsuarioPerfil>('/api/auth/me');
      if (!isValidProfilePayload(profile)) {
        teardownAuthState();
        return null;
      }
      data.value = profile;
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return profile;
    } catch (err) {
      const apiErr = err instanceof ApiError ? err : new ApiError(0, 'Error inesperado');
      if (apiErr.status === 401) {
        teardownAuthState();
        return null;
      }
      errorMessage.value = apiErr.detail;
      if (data.value !== null && (apiErr.status === 0 || apiErr.status >= 500)) {
        isStale.value = true;
      }
      return data.value;
    } finally {
      sessionHydrated.value = true;
      isLoading.value = false;
    }
  }

  async function login(correo: string, password: string): Promise<UsuarioPerfil | null> {
    isLoading.value = true;
    errorMessage.value = null;
    pendingMfaChallenge.value = null;
    lastIssuedRecoveryCodes.value = null;
    try {
      const session = await apiRequest<AuthSessionResponse>('/api/auth/login', {
        method: 'POST',
        body: { correo, password },
      });
      if (session?.requires_2fa && session.challenge_id) {
        pendingMfaChallenge.value = {
          mode: session.mfa_mode === 'enroll' ? 'enroll' : 'verify',
          challengeId: session.challenge_id,
          totpSecret: session.totp_secret ?? null,
          otpauthUri: session.otpauth_uri ?? null,
          rol: session.rol,
          message: session.message,
        };
        return null;
      }
      const profile = await fetchProfile();
      sessionHydrated.value = true;
      return profile;
    } catch (err) {
      const apiErr = err instanceof ApiError ? err : new ApiError(0, 'Error al iniciar sesión');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  async function verifyLogin2fa(
    challengeId: string,
    codigo: string,
  ): Promise<UsuarioPerfil | null> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const session = await apiRequest<AuthSessionResponse>('/api/auth/login/2fa', {
        method: 'POST',
        body: { challenge_id: challengeId, codigo: codigo.trim() },
      });
      pendingMfaChallenge.value = null;
      lastIssuedRecoveryCodes.value =
        Array.isArray(session?.codigos_recuperacion) && session.codigos_recuperacion.length > 0
          ? session.codigos_recuperacion
          : null;
      const profile = await fetchProfile();
      sessionHydrated.value = true;
      return profile;
    } catch (err) {
      const apiErr =
        err instanceof ApiError ? err : new ApiError(0, 'Código de verificación 2FA inválido.');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  function clearMfaChallenge(): void {
    pendingMfaChallenge.value = null;
    errorMessage.value = null;
  }

  function clearIssuedRecoveryCodes(): void {
    lastIssuedRecoveryCodes.value = null;
  }

  async function register(
    payload: RegistroPayload,
    idempotencyKey: string,
  ): Promise<UsuarioPerfil> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const created = await apiRequest<UsuarioPerfil>('/api/auth/register', {
        method: 'POST',
        idempotencyKey,
        body: payload,
      });
      data.value = created;
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      sessionHydrated.value = true;
      return created;
    } catch (err) {
      const apiErr = err instanceof ApiError ? err : new ApiError(0, 'Error en el registro');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  async function forgotPassword(correo: string): Promise<string> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const res = await apiRequest<MensajeAuthResponse>('/api/auth/forgot-password', {
        method: 'POST',
        body: { correo: correo.trim() },
      });
      return res.mensaje;
    } catch (err) {
      const apiErr =
        err instanceof ApiError ? err : new ApiError(0, 'No se pudo procesar la solicitud.');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  async function resetPassword(token: string, nuevaPassword: string): Promise<string> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const res = await apiRequest<MensajeAuthResponse>('/api/auth/reset-password', {
        method: 'POST',
        body: { token: token.trim(), nueva_password: nuevaPassword },
      });
      // Al restablecer contraseña el backend revoca todas las sesiones activas previas
      clearSession();
      return res.mensaje;
    } catch (err) {
      const apiErr =
        err instanceof ApiError ? err : new ApiError(0, 'No se pudo restablecer la contraseña.');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  async function changePassword(
    passwordActual: string,
    nuevaPassword: string,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<ChangePasswordResponse> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const res = await apiRequest<ChangePasswordResponse>('/api/auth/change-password', {
        method: 'POST',
        idempotencyKey,
        body: { password_actual: passwordActual, nueva_password: nuevaPassword },
      });
      if (data.value) {
        data.value = {
          ...data.value,
          debe_cambiar_password: false,
        };
      }
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (err) {
      const apiErr =
        err instanceof ApiError ? err : new ApiError(0, 'No se pudo actualizar la contraseña.');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  async function switchActiveUnit(
    unidadId: number,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<UsuarioPerfil> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const updated = await apiRequest<UsuarioPerfil>('/api/auth/unidad-activa', {
        method: 'PUT',
        idempotencyKey,
        body: { unidad_id: unidadId },
      });
      if (!isValidProfilePayload(updated)) {
        throw new ApiError(500, 'Respuesta inválida al cambiar de unidad activa.');
      }
      data.value = updated;
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return updated;
    } catch (err) {
      const apiErr =
        err instanceof ApiError ? err : new ApiError(0, 'No se pudo cambiar la unidad activa.');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  async function keepaliveSession(): Promise<KeepaliveResponse> {
    return apiRequest<KeepaliveResponse>('/api/auth/keepalive', { method: 'POST' });
  }

  async function updateMyProfile(
    telefono: string,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<UsuarioPerfil> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const updated = await apiRequest<UsuarioPerfil>('/api/auth/me/perfil', {
        method: 'PUT',
        idempotencyKey,
        body: { telefono: telefono.trim() },
      });
      if (!isValidProfilePayload(updated)) {
        throw new ApiError(500, 'Respuesta inválida al actualizar el perfil.');
      }
      data.value = updated;
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return updated;
    } catch (err) {
      const apiErr =
        err instanceof ApiError ? err : new ApiError(0, 'No se pudo actualizar el perfil.');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  async function changeMyPassword(
    passwordActual: string,
    nuevaPassword: string,
    totpCode?: string,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<ChangePasswordResponse> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const body: { password_actual: string; nueva_password: string; totp_code?: string } = {
        password_actual: passwordActual,
        nueva_password: nuevaPassword,
      };
      if (totpCode && totpCode.trim()) {
        body.totp_code = totpCode.trim();
      }
      const res = await apiRequest<ChangePasswordResponse>('/api/auth/me/password', {
        method: 'PUT',
        idempotencyKey,
        body,
      });
      if (data.value) {
        data.value = { ...data.value, debe_cambiar_password: false };
      }
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (err) {
      const apiErr =
        err instanceof ApiError ? err : new ApiError(0, 'No se pudo cambiar la contraseña.');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  async function requestEmailChange(
    nuevoCorreo: string,
    passwordActual: string,
    totpCode?: string,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<CambioCorreoResponse> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const body: { nuevo_correo: string; password_actual: string; totp_code?: string } = {
        nuevo_correo: nuevoCorreo.trim(),
        password_actual: passwordActual,
      };
      if (totpCode && totpCode.trim()) {
        body.totp_code = totpCode.trim();
      }
      const res = await apiRequest<CambioCorreoResponse>('/api/auth/me/correo', {
        method: 'PUT',
        idempotencyKey,
        body,
      });
      if (res.estado === 'ACTUALIZADO' && data.value) {
        data.value = { ...data.value, correo: res.correo };
      }
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (err) {
      const apiErr =
        err instanceof ApiError
          ? err
          : new ApiError(0, 'No se pudo solicitar el cambio de correo.');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  async function confirmEmailChange(
    codigo: string,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<CambioCorreoResponse> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const res = await apiRequest<CambioCorreoResponse>('/api/auth/me/correo/confirmar', {
        method: 'POST',
        idempotencyKey,
        body: { codigo: codigo.trim() },
      });
      if (data.value) {
        data.value = { ...data.value, correo: res.correo };
      }
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (err) {
      const apiErr =
        err instanceof ApiError ? err : new ApiError(0, 'No se pudo verificar el nuevo correo.');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  async function start2faSetup(
    passwordActual: string,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<TotpSetupStartResponse> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      return await apiRequest<TotpSetupStartResponse>('/api/auth/2fa/iniciar', {
        method: 'POST',
        idempotencyKey,
        body: { password_actual: passwordActual },
      });
    } catch (err) {
      const apiErr =
        err instanceof ApiError ? err : new ApiError(0, 'No se pudo iniciar la configuración 2FA.');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  async function confirm2faSetup(
    codigo: string,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<TotpSetupConfirmResponse> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const res = await apiRequest<TotpSetupConfirmResponse>('/api/auth/2fa/confirmar', {
        method: 'POST',
        idempotencyKey,
        body: { codigo: codigo.trim() },
      });
      if (data.value) {
        data.value = {
          ...data.value,
          totp_enabled: true,
          codigos_recuperacion_restantes: res.codigos_recuperacion.length,
        };
      }
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (err) {
      const apiErr =
        err instanceof ApiError ? err : new ApiError(0, 'No se pudo confirmar la activación 2FA.');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  async function disable2fa(
    passwordActual: string,
    codigo: string,
    idempotencyKey: string = generateIdempotencyKey(),
  ): Promise<MensajeAuthResponse> {
    isLoading.value = true;
    errorMessage.value = null;
    try {
      const res = await apiRequest<MensajeAuthResponse>('/api/auth/2fa/desactivar', {
        method: 'POST',
        idempotencyKey,
        body: { password_actual: passwordActual, codigo: codigo.trim() },
      });
      if (data.value) {
        data.value = {
          ...data.value,
          totp_enabled: false,
          codigos_recuperacion_restantes: 0,
        };
      }
      isStale.value = false;
      lastUpdatedAt.value = Date.now();
      return res;
    } catch (err) {
      const apiErr =
        err instanceof ApiError ? err : new ApiError(0, 'No se pudo desactivar el 2FA.');
      errorMessage.value = apiErr.detail;
      throw apiErr;
    } finally {
      isLoading.value = false;
    }
  }

  function setRbacNotice(message: string | null): void {
    rbacNotice.value = message;
  }

  async function logout(): Promise<void> {
    try {
      // Enviar POST /api/auth/logout antes de limpiar CSRF/stores para revocar la sesión en KeyDB
      await apiRequest('/api/auth/logout', { method: 'POST' });
    } catch {
      // Garantizamos limpieza local aunque la red falle durante el cierre de sesión
    } finally {
      clearSession();
    }
  }

  async function redirectAfterUnauthorized(
    wasAuthenticated: boolean,
    isIdleTimeout: boolean,
  ): Promise<void> {
    if (!boundRouter) {
      return;
    }
    const currentRoute = boundRouter.currentRoute.value;
    const currentPath = currentRoute.path;
    const currentFullPath = currentRoute.fullPath || currentPath;
    if (
      currentPath === '/login' ||
      currentPath === '/register' ||
      currentPath === '/recuperar-clave'
    ) {
      return;
    }
    if (isIdleTimeout) {
      await boundRouter.push({ path: '/login', query: { reason: 'idle_timeout' } });
      return;
    }
    if (
      wasAuthenticated &&
      currentPath !== '/dashboard' &&
      currentPath !== '/espera-aprobacion' &&
      isSafeRedirectUrl(currentFullPath)
    ) {
      await boundRouter.push({ path: '/login', query: { redirect: currentFullPath } });
      return;
    }
    await boundRouter.push('/login');
  }

  async function handleUnauthorizedError(err: unknown): Promise<boolean> {
    if (!(err instanceof ApiError) || err.status !== 401) {
      return false;
    }
    const wasAuthenticated = data.value !== null;
    const isIdleTimeout = err.detail.toLowerCase().includes('inactividad');
    clearSession();
    if (wasAuthenticated && isIdleTimeout) {
      broadcastIdleSyncEvent('idle_timeout');
    }
    errorMessage.value = isIdleTimeout
      ? 'Su sesión se cerró automáticamente por inactividad.'
      : 'Su sesión ha expirado. Inicie sesión nuevamente.';
    await redirectAfterUnauthorized(wasAuthenticated, isIdleTimeout);
    return true;
  }

  registerUnauthorizedCallback(async (err) => {
    if (data.value !== null) {
      await handleUnauthorizedError(err);
    } else {
      clearUnauthenticatedState();
    }
  });

  function setProfileForTesting(profile: UsuarioPerfil | null): void {
    data.value = profile;
    isStale.value = false;
    errorMessage.value = null;
    lastUpdatedAt.value = profile ? Date.now() : null;
    sessionHydrated.value = true;
  }

  return {
    data,
    isLoading,
    isStale,
    errorMessage,
    lastUpdatedAt,
    sessionHydrated,
    rbacNotice,
    pendingMfaChallenge,
    lastIssuedRecoveryCodes,
    isAuthenticated,
    isGhostUser,
    isActiveUser,
    userRole,
    activeUnitId,
    mustChangePassword,
    occupiedUnits,
    activeUnitSummary,
    fetchProfile,
    login,
    verifyLogin2fa,
    clearMfaChallenge,
    clearIssuedRecoveryCodes,
    register,
    forgotPassword,
    resetPassword,
    changePassword,
    switchActiveUnit,
    keepaliveSession,
    updateMyProfile,
    changeMyPassword,
    requestEmailChange,
    confirmEmailChange,
    start2faSetup,
    confirm2faSetup,
    disable2fa,
    setRbacNotice,
    clearSession,
    logout,
    handleUnauthorizedError,
    setProfileForTesting,
  };
});
