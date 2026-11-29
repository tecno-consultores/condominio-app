<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Condominio App Contributors -->

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue';
import EmptyStateCard from '../../components/common/EmptyStateCard.vue';
import SkeletonCard from '../../components/common/SkeletonCard.vue';
import { useDualRefresh } from '../../composables/useDualRefresh';
import { useIdempotency } from '../../composables/useIdempotency';
import { useAuthStore, type UsuarioPerfil } from '../../stores/authStore';
import {
  useOperationsStore,
  type ImportacionUsuariosCsvResponseDTO,
  type RolResidente,
  type TipoOcupante,
  type UsuarioDirectoCreateDTO,
} from '../../stores/operationsStore';
import {
  buildTemporaryCredentialsCsv,
  parseCsvPreview,
  triggerCsvDownload,
  type CsvPreviewData,
} from '../../utils/csvExport';

type UsersAdminTab = 'pendientes' | 'crear' | 'csv' | 'activos';
type DirectCreateRole = Exclude<RolResidente, 'ADMINISTRADOR'>;

const MAX_CSV_BYTES = 2 * 1024 * 1024;
const TAB_ORDER: UsersAdminTab[] = ['pendientes', 'crear', 'csv', 'activos'];

const authStore = useAuthStore();
const operationsStore = useOperationsStore();
const { currentKey, rotateKey } = useIdempotency();
const { currentKey: directCreateKey, rotateKey: rotateDirectCreateKey } = useIdempotency();
const { currentKey: csvImportKey, rotateKey: rotateCsvImportKey } = useIdempotency();
const { currentKey: reset2faKey, rotateKey: rotateReset2faKey } = useIdempotency();

interface PendingRowConfig {
  unidad_id: number;
  tipo_ocupante: TipoOcupante;
  rol: RolResidente;
  puede_votar_asamblea: boolean;
}

interface DirectCredentialOnce {
  identificador: string;
  nombre: string;
  password: string;
}

const activeTab = ref<UsersAdminTab>('pendientes');
const tabRefs = reactive<Record<UsersAdminTab, HTMLButtonElement | null>>({
  pendientes: null,
  crear: null,
  csv: null,
  activos: null,
});

const rowConfigs = reactive<Record<number, PendingRowConfig>>({});
const successBanner = ref<string | null>(null);
const activeResetUserId = ref<number | null>(null);
const tempPasswordInputs = reactive<Record<number, string>>({});
const tempResetSuccess = ref<string | null>(null);
const tempResetError = ref<string | null>(null);
const activeReset2faUserId = ref<number | null>(null);
const reset2faPasswordInputs = reactive<Record<number, string>>({});
const reset2faTotpInputs = reactive<Record<number, string>>({});

const canResetUser2fa = computed<boolean>(
  () => authStore.userRole === 'ADMINISTRADOR' || authStore.userRole === 'PRESIDENTE',
);

// Alta directa (Hito 29)
const directNombre = ref('');
const directCedula = ref('');
const directCorreo = ref('');
const directTelefono = ref('');
const directRol = ref<DirectCreateRole>('PROPIETARIO');
const directUnidadId = ref('');
const directTipoOcupante = ref<TipoOcupante>('PROPIETARIO');
const directPuedeVotar = ref(true);
const directPasswordTemporal = ref('');
const directError = ref<string | null>(null);
const directCreatedCredencial = ref<DirectCredentialOnce | null>(null);

// Importación CSV (Hito 29)
const csvFile = ref<File | null>(null);
const csvPreview = ref<CsvPreviewData | null>(null);
const csvError = ref<string | null>(null);
const csvResult = ref<ImportacionUsuariosCsvResponseDTO | null>(null);
const credentialsDownloaded = ref(false);

const hasGeneratedCredentials = computed<boolean>(() => {
  if (!csvResult.value || credentialsDownloaded.value) {
    return false;
  }
  return csvResult.value.resultados.some(
    (row) => row.estado === 'CREADO' && Boolean(row.password_temporal_generada),
  );
});

function setTabRef(tab: UsersAdminTab, el: unknown): void {
  tabRefs[tab] = el instanceof HTMLButtonElement ? el : null;
}

function switchTab(tab: UsersAdminTab): void {
  activeTab.value = tab;
}

function handleTabKeydown(event: KeyboardEvent, current: UsersAdminTab): void {
  const index = TAB_ORDER.indexOf(current);
  let targetIndex = -1;
  if (event.key === 'ArrowRight') {
    targetIndex = (index + 1) % TAB_ORDER.length;
  } else if (event.key === 'ArrowLeft') {
    targetIndex = (index - 1 + TAB_ORDER.length) % TAB_ORDER.length;
  } else if (event.key === 'Home') {
    targetIndex = 0;
  } else if (event.key === 'End') {
    targetIndex = TAB_ORDER.length - 1;
  }
  if (targetIndex < 0) {
    return;
  }
  event.preventDefault();
  const nextTab = TAB_ORDER[targetIndex];
  activeTab.value = nextTab;
  tabRefs[nextTab]?.focus();
}

async function loadUsersAdminData(): Promise<void> {
  await Promise.allSettled([
    operationsStore.fetchAdminData(),
    operationsStore.fetchUsuariosActivos(),
  ]);
}

const { isRefreshing, triggerRefresh } = useDualRefresh(loadUsersAdminData);

function getRowConfig(userId: number): PendingRowConfig {
  if (!rowConfigs[userId]) {
    rowConfigs[userId] = {
      unidad_id: operationsStore.data.unidades[0]?.id ?? 1,
      tipo_ocupante: 'PROPIETARIO',
      rol: 'PROPIETARIO',
      puede_votar_asamblea: true,
    };
  }
  return rowConfigs[userId];
}

function handleOcupanteChange(userId: number): void {
  const cfg = getRowConfig(userId);
  if (cfg.tipo_ocupante === 'INQUILINO') {
    cfg.puede_votar_asamblea = false;
    cfg.rol = 'INQUILINO';
    return;
  }
  if (cfg.rol === 'INQUILINO') {
    cfg.rol = 'PROPIETARIO';
  }
  cfg.puede_votar_asamblea = true;
}

function handleDirectRolChange(): void {
  if (directRol.value === 'INQUILINO') {
    directTipoOcupante.value = 'INQUILINO';
    directPuedeVotar.value = false;
    return;
  }
  if (directRol.value === 'CONSERJE') {
    directUnidadId.value = '';
    directPuedeVotar.value = false;
    return;
  }
  directTipoOcupante.value = 'PROPIETARIO';
  directPuedeVotar.value = true;
}

function handleDirectOcupanteChange(): void {
  if (directTipoOcupante.value === 'INQUILINO') {
    directPuedeVotar.value = false;
    return;
  }
  directPuedeVotar.value = true;
}

function clearVolatileCredentials(): void {
  directCreatedCredencial.value = null;
  if (csvResult.value) {
    csvResult.value = {
      ...csvResult.value,
      resultados: csvResult.value.resultados.map((row) => ({
        ...row,
        password_temporal_generada: null,
      })),
    };
  }
}

onMounted(() => {
  void loadUsersAdminData();
});

onBeforeUnmount(() => {
  clearVolatileCredentials();
});

function openTempReset(userId: number): void {
  tempResetError.value = null;
  tempResetSuccess.value = null;
  activeReset2faUserId.value = null;
  activeResetUserId.value = activeResetUserId.value === userId ? null : userId;
  if (tempPasswordInputs[userId] === undefined) {
    tempPasswordInputs[userId] = '';
  }
}

function openReset2fa(userId: number): void {
  tempResetError.value = null;
  tempResetSuccess.value = null;
  activeResetUserId.value = null;
  activeReset2faUserId.value = activeReset2faUserId.value === userId ? null : userId;
  if (reset2faPasswordInputs[userId] === undefined) {
    reset2faPasswordInputs[userId] = '';
  }
  if (reset2faTotpInputs[userId] === undefined) {
    reset2faTotpInputs[userId] = '';
  }
}

async function handleConfirmReset2fa(user: UsuarioPerfil): Promise<void> {
  tempResetError.value = null;
  tempResetSuccess.value = null;
  const adminPassword = String(reset2faPasswordInputs[user.id] ?? '');
  if (adminPassword.length < 8) {
    tempResetError.value =
      'Confirme su contraseña actual (mínimo 8 caracteres) para restablecer el 2FA.';
    return;
  }
  const totpCode = String(reset2faTotpInputs[user.id] ?? '').trim();
  try {
    const res = await operationsStore.resetUsuario2fa(
      user.id,
      adminPassword,
      totpCode || undefined,
      reset2faKey.value,
    );
    rotateReset2faKey();
    reset2faPasswordInputs[user.id] = '';
    reset2faTotpInputs[user.id] = '';
    activeReset2faUserId.value = null;
    tempResetSuccess.value =
      res.mensaje || `Autenticación 2FA de ${user.nombre} restablecida correctamente.`;
  } catch {
    tempResetError.value =
      operationsStore.errorMessage || 'No se pudo restablecer el 2FA del usuario.';
  }
}

async function handleConfirmTempReset(user: UsuarioPerfil): Promise<void> {
  tempResetError.value = null;
  tempResetSuccess.value = null;

  const tempPassword = String(tempPasswordInputs[user.id] ?? '');
  if (tempPassword.length < 8 || tempPassword.length > 128) {
    tempResetError.value = 'La contraseña temporal debe tener entre 8 y 128 caracteres.';
    return;
  }

  try {
    await operationsStore.resetPasswordTemporal(user.id, tempPassword, currentKey.value);
    rotateKey();
    tempPasswordInputs[user.id] = '';
    activeResetUserId.value = null;
    tempResetSuccess.value = `Contraseña temporal asignada para ${user.nombre}. Deberá cambiarla al iniciar sesión.`;
  } catch {
    tempResetError.value =
      operationsStore.errorMessage || 'No se pudo asignar la contraseña temporal.';
  }
}

async function handleActivateGhost(userId: number): Promise<void> {
  successBanner.value = null;
  const cfg = getRowConfig(userId);
  const canVote = cfg.tipo_ocupante === 'INQUILINO' ? false : cfg.puede_votar_asamblea;
  try {
    const activated = await operationsStore.asignarUsuarioFantasma(userId, {
      unidad_id: Number(cfg.unidad_id),
      tipo_ocupante: cfg.tipo_ocupante,
      rol: cfg.rol,
      puede_votar_asamblea: canVote,
    });
    successBanner.value = `Usuario "${activated.nombre}" activado con rol ${activated.rol}.`;
  } catch {
    // Error preservado en operationsStore.errorMessage
  }
}

function validateDirectUserForm(): string | null {
  if (
    directNombre.value.trim().length < 2 ||
    directCedula.value.trim().length < 4 ||
    !directCorreo.value.trim().includes('@') ||
    directTelefono.value.trim().length < 7
  ) {
    return 'Complete nombre, cédula, correo válido y teléfono del usuario.';
  }
  const rawPwd = directPasswordTemporal.value.trim();
  if (rawPwd.length > 0 && (rawPwd.length < 12 || rawPwd.length > 128)) {
    return 'Si indica una contraseña temporal manual, debe tener entre 12 y 128 caracteres.';
  }
  return null;
}

function buildDirectUserPayload(): UsuarioDirectoCreateDTO {
  const unitIdNum = directUnidadId.value ? Number(directUnidadId.value) : null;
  const rawPwd = directPasswordTemporal.value.trim();
  const payload: UsuarioDirectoCreateDTO = {
    nombre: directNombre.value.trim(),
    cedula: directCedula.value.trim(),
    correo: directCorreo.value.trim().toLowerCase(),
    telefono: directTelefono.value.trim(),
    rol: directRol.value,
    unidad_id: unitIdNum,
  };
  if (unitIdNum !== null) {
    payload.tipo_ocupante = directTipoOcupante.value;
    payload.puede_votar_asamblea =
      directTipoOcupante.value === 'INQUILINO' ? false : directPuedeVotar.value;
  }
  if (rawPwd.length > 0) {
    payload.password_temporal = rawPwd;
  }
  return payload;
}

function resetDirectUserForm(): void {
  directNombre.value = '';
  directCedula.value = '';
  directCorreo.value = '';
  directTelefono.value = '';
  directRol.value = 'PROPIETARIO';
  directUnidadId.value = '';
  directTipoOcupante.value = 'PROPIETARIO';
  directPuedeVotar.value = true;
  directPasswordTemporal.value = '';
}

async function handleCreateDirectUser(): Promise<void> {
  directError.value = null;
  successBanner.value = null;
  directCreatedCredencial.value = null;

  const validationErr = validateDirectUserForm();
  if (validationErr) {
    directError.value = validationErr;
    return;
  }

  try {
    const created = await operationsStore.crearUsuarioDirecto(
      buildDirectUserPayload(),
      directCreateKey.value,
    );
    rotateDirectCreateKey();
    directCreatedCredencial.value = {
      identificador: created.cedula,
      nombre: created.nombre,
      password: created.password_temporal_generada,
    };
    successBanner.value = `Usuario "${created.nombre}" creado en estado activo con cambio de contraseña obligatorio.`;
    resetDirectUserForm();
  } catch {
    directError.value = operationsStore.errorMessage || 'No se pudo crear el usuario directamente.';
  }
}

function handleDownloadDirectCredential(): void {
  const cred = directCreatedCredencial.value;
  if (!cred) {
    return;
  }
  const csvContent = buildTemporaryCredentialsCsv([
    {
      identificador: cred.identificador,
      estado: 'CREADO',
      password_temporal_generada: cred.password,
    },
  ]);
  triggerCsvDownload(`credencial_temporal_${cred.identificador}.csv`, csvContent);
  directCreatedCredencial.value = null;
}

async function handleDownloadUsersTemplate(): Promise<void> {
  csvError.value = null;
  try {
    await operationsStore.descargarPlantillaUsuariosCsv();
  } catch {
    csvError.value =
      operationsStore.errorMessage || 'No se pudo descargar la plantilla CSV de usuarios.';
  }
}

async function handleUsersCsvFileChange(event: Event): Promise<void> {
  csvError.value = null;
  csvResult.value = null;
  credentialsDownloaded.value = false;
  const input = event.target as HTMLInputElement | null;
  const selected = input?.files?.[0] ?? null;
  if (!selected) {
    csvFile.value = null;
    csvPreview.value = null;
    return;
  }
  if (selected.size > MAX_CSV_BYTES) {
    csvFile.value = null;
    csvPreview.value = null;
    csvError.value = 'El archivo CSV supera el límite permitido de 2 MB.';
    return;
  }
  csvFile.value = selected;
  const rawText = await selected.text();
  csvPreview.value = parseCsvPreview(rawText, 5);
}

async function handleImportUsersCsv(): Promise<void> {
  csvError.value = null;
  successBanner.value = null;
  if (!csvFile.value) {
    csvError.value = 'Seleccione un archivo CSV de usuarios antes de importar.';
    return;
  }
  try {
    const result = await operationsStore.importarUsuariosCsv(csvFile.value, csvImportKey.value);
    rotateCsvImportKey();
    csvResult.value = result;
    credentialsDownloaded.value = false;
    successBanner.value = `Importación CSV completada: ${result.creados} creado(s), ${result.errores} error(es) de ${result.total_filas} fila(s).`;
  } catch {
    csvError.value = operationsStore.errorMessage || 'No se pudo procesar el archivo CSV.';
  }
}

function handleDownloadBatchCredentials(): void {
  if (!csvResult.value || !hasGeneratedCredentials.value) {
    return;
  }
  const csvContent = buildTemporaryCredentialsCsv(csvResult.value.resultados);
  triggerCsvDownload('credenciales_temporales_usuarios.csv', csvContent);
  credentialsDownloaded.value = true;
  clearVolatileCredentials();
}
</script>

<template>
  <section class="ghost-users" aria-labelledby="ghost-users-heading">
    <header class="ghost-users__header">
      <div>
        <h1 id="ghost-users-heading" class="ghost-users__title">
          Gestión de Usuarios y Bandeja de Aprobación
        </h1>
        <p class="ghost-users__subtitle">
          Apruebe residentes pendientes, registre cuentas directamente, importe lotes CSV o asigne
          claves de acceso provisionales.
        </p>
      </div>
      <button
        id="btn-dual-refresh"
        type="button"
        class="dual-refresh-btn"
        :disabled="isRefreshing || operationsStore.isLoading"
        @click="triggerRefresh"
      >
        <span aria-hidden="true">🔄</span>
        <span>{{ isRefreshing ? 'Actualizando...' : 'Refrescar' }}</span>
      </button>
    </header>

    <div
      v-if="operationsStore.errorMessage && !operationsStore.isStale"
      id="ghost-error-banner"
      class="ghost-users__alert ghost-users__alert--danger"
      role="alert"
    >
      {{ operationsStore.errorMessage }}
    </div>

    <div
      v-if="operationsStore.isStale && operationsStore.errorMessage"
      id="ghost-stale-banner"
      class="ghost-users__alert ghost-users__alert--warning"
      role="status"
    >
      {{ operationsStore.errorMessage }}
    </div>

    <div
      v-if="successBanner"
      id="ghost-success-banner"
      class="ghost-users__alert ghost-users__alert--success"
      role="status"
    >
      {{ successBanner }}
    </div>

    <div class="ghost-users__tablist" role="tablist" aria-label="Secciones de gestión de usuarios">
      <button
        id="tab-usuarios-pendientes"
        :ref="(el) => setTabRef('pendientes', el)"
        type="button"
        role="tab"
        class="ghost-users__tab"
        :class="{ 'ghost-users__tab--active': activeTab === 'pendientes' }"
        :aria-selected="activeTab === 'pendientes'"
        aria-controls="panel-usuarios-pendientes"
        :tabindex="activeTab === 'pendientes' ? 0 : -1"
        @click="switchTab('pendientes')"
        @keydown="handleTabKeydown($event, 'pendientes')"
      >
        Pendientes ({{ operationsStore.data.usuariosPendientes.length }})
      </button>

      <button
        id="tab-usuarios-crear"
        :ref="(el) => setTabRef('crear', el)"
        type="button"
        role="tab"
        class="ghost-users__tab"
        :class="{ 'ghost-users__tab--active': activeTab === 'crear' }"
        :aria-selected="activeTab === 'crear'"
        aria-controls="panel-usuarios-crear"
        :tabindex="activeTab === 'crear' ? 0 : -1"
        @click="switchTab('crear')"
        @keydown="handleTabKeydown($event, 'crear')"
      >
        Crear Usuario
      </button>

      <button
        id="tab-usuarios-csv"
        :ref="(el) => setTabRef('csv', el)"
        type="button"
        role="tab"
        class="ghost-users__tab"
        :class="{ 'ghost-users__tab--active': activeTab === 'csv' }"
        :aria-selected="activeTab === 'csv'"
        aria-controls="panel-usuarios-csv"
        :tabindex="activeTab === 'csv' ? 0 : -1"
        @click="switchTab('csv')"
        @keydown="handleTabKeydown($event, 'csv')"
      >
        Importar CSV
      </button>

      <button
        id="tab-usuarios-activos"
        :ref="(el) => setTabRef('activos', el)"
        type="button"
        role="tab"
        class="ghost-users__tab"
        :class="{ 'ghost-users__tab--active': activeTab === 'activos' }"
        :aria-selected="activeTab === 'activos'"
        aria-controls="panel-usuarios-activos"
        :tabindex="activeTab === 'activos' ? 0 : -1"
        @click="switchTab('activos')"
        @keydown="handleTabKeydown($event, 'activos')"
      >
        Usuarios Activos ({{ operationsStore.data.usuariosActivos.length }})
      </button>
    </div>

    <div
      v-if="activeTab === 'pendientes'"
      id="panel-usuarios-pendientes"
      role="tabpanel"
      aria-labelledby="tab-usuarios-pendientes"
      class="ghost-users__tabpanel"
    >
      <SkeletonCard
        v-if="operationsStore.isLoading && operationsStore.data.usuariosPendientes.length === 0"
        :lines="3"
        height="120px"
        label="Cargando usuarios fantasma..."
      />
      <EmptyStateCard
        v-else-if="operationsStore.data.usuariosPendientes.length === 0"
        id="ghost-empty-state"
        class="ghost-users__empty empty-state"
        title="Bandeja sin solicitudes pendientes"
        description="No existen usuarios fantasma pendientes de asignación en este momento."
        icon="users"
      />

      <div v-else class="ghost-users__list">
        <article
          v-for="user in operationsStore.data.usuariosPendientes"
          :key="user.id"
          :data-testid="`ghost-user-card-${user.id}`"
          class="ghost-users__card"
        >
          <div class="ghost-users__info">
            <h2 class="ghost-users__name">{{ user.nombre }}</h2>
            <p class="ghost-users__meta">
              Cédula: <strong>{{ user.cedula }}</strong> · Correo: {{ user.correo }} · Tel:
              {{ user.telefono }}
            </p>
          </div>

          <div class="ghost-users__controls">
            <label :for="`select-unit-${user.id}`" class="ghost-users__label">
              Unidad
              <select
                :id="`select-unit-${user.id}`"
                v-model.number="getRowConfig(user.id).unidad_id"
                class="ghost-users__select"
              >
                <option v-for="u in operationsStore.data.unidades" :key="u.id" :value="u.id">
                  {{ u.identificador }}
                </option>
              </select>
            </label>

            <label :for="`select-ocupante-${user.id}`" class="ghost-users__label">
              Ocupante
              <select
                :id="`select-ocupante-${user.id}`"
                v-model="getRowConfig(user.id).tipo_ocupante"
                class="ghost-users__select"
                @change="handleOcupanteChange(user.id)"
              >
                <option value="PROPIETARIO">PROPIETARIO</option>
                <option value="INQUILINO">INQUILINO</option>
              </select>
            </label>

            <label :for="`select-rol-${user.id}`" class="ghost-users__label">
              Rol RBAC
              <select
                :id="`select-rol-${user.id}`"
                v-model="getRowConfig(user.id).rol"
                class="ghost-users__select"
              >
                <option
                  v-if="getRowConfig(user.id).tipo_ocupante !== 'INQUILINO'"
                  value="PROPIETARIO"
                >
                  PROPIETARIO
                </option>
                <option value="INQUILINO">INQUILINO</option>
                <option v-if="getRowConfig(user.id).tipo_ocupante !== 'INQUILINO'" value="VOCERO">
                  VOCERO
                </option>
                <option v-if="getRowConfig(user.id).tipo_ocupante !== 'INQUILINO'" value="TESORERO">
                  TESORERO
                </option>
                <option
                  v-if="getRowConfig(user.id).tipo_ocupante !== 'INQUILINO'"
                  value="SECRETARIO"
                >
                  SECRETARIO
                </option>
                <option value="CONSERJE">CONSERJE</option>
              </select>
            </label>

            <label :for="`check-votar-${user.id}`" class="ghost-users__checkbox">
              <input
                :id="`check-votar-${user.id}`"
                v-model="getRowConfig(user.id).puede_votar_asamblea"
                type="checkbox"
                :disabled="getRowConfig(user.id).tipo_ocupante === 'INQUILINO'"
              />
              <span>Voto en Asamblea (LPH)</span>
            </label>

            <button
              :id="`btn-activate-user-${user.id}`"
              type="button"
              class="ghost-users__btn"
              @click="handleActivateGhost(user.id)"
            >
              Vincular y Activar Cuenta
            </button>
          </div>
        </article>
      </div>
    </div>

    <div
      v-else-if="activeTab === 'crear'"
      id="panel-usuarios-crear"
      role="tabpanel"
      aria-labelledby="tab-usuarios-crear"
      class="ghost-users__tabpanel"
    >
      <div
        v-if="directError"
        id="direct-user-error"
        class="ghost-users__alert ghost-users__alert--danger"
        role="alert"
      >
        {{ directError }}
      </div>

      <div
        v-if="directCreatedCredencial"
        id="direct-user-password-banner"
        class="ghost-users__alert ghost-users__alert--warning"
        role="status"
      >
        <p class="ghost-users__cred-text">
          Credencial temporal única para <strong>{{ directCreatedCredencial.nombre }}</strong> ({{
            directCreatedCredencial.identificador
          }}):
          <code id="direct-user-password-code">{{ directCreatedCredencial.password }}</code>
        </p>
        <button
          id="btn-download-direct-credencial"
          type="button"
          class="ghost-users__btn ghost-users__btn--secondary"
          @click="handleDownloadDirectCredential"
        >
          Descargar credencial CSV (uso único)
        </button>
      </div>

      <form
        id="form-crear-usuario-directo"
        class="ghost-users__card"
        novalidate
        @submit.prevent="handleCreateDirectUser"
      >
        <h2 class="ghost-users__name">Alta Directa de Usuario Activo</h2>
        <p class="ghost-users__meta">
          El usuario se crea activo con cambio obligatorio de contraseña en su primer acceso. Si
          deja la contraseña vacía, el servidor generará una clave aleatoria segura.
        </p>

        <div class="ghost-users__grid">
          <label for="input-direct-nombre" class="ghost-users__label">
            Nombre completo
            <input
              id="input-direct-nombre"
              v-model="directNombre"
              type="text"
              class="ghost-users__input"
              placeholder="Ej. María Pérez"
            />
          </label>

          <label for="input-direct-cedula" class="ghost-users__label">
            Cédula / RIF
            <input
              id="input-direct-cedula"
              v-model="directCedula"
              type="text"
              class="ghost-users__input"
              placeholder="Ej. V-20123456"
            />
          </label>

          <label for="input-direct-correo" class="ghost-users__label">
            Correo electrónico
            <input
              id="input-direct-correo"
              v-model="directCorreo"
              type="email"
              class="ghost-users__input"
              placeholder="Ej. maria@condominio.test"
            />
          </label>

          <label for="input-direct-telefono" class="ghost-users__label">
            Teléfono
            <input
              id="input-direct-telefono"
              v-model="directTelefono"
              type="tel"
              class="ghost-users__input"
              placeholder="Ej. +584141234567"
            />
          </label>

          <label for="select-direct-rol" class="ghost-users__label">
            Rol RBAC
            <select
              id="select-direct-rol"
              v-model="directRol"
              class="ghost-users__select"
              @change="handleDirectRolChange"
            >
              <option value="PROPIETARIO">PROPIETARIO</option>
              <option value="INQUILINO">INQUILINO</option>
              <option value="CONSERJE">CONSERJE</option>
              <option value="VOCERO">VOCERO</option>
              <option value="TESORERO">TESORERO</option>
              <option value="SECRETARIO">SECRETARIO</option>
              <option value="VICEPRESIDENTE">VICEPRESIDENTE</option>
              <option value="PRESIDENTE">PRESIDENTE</option>
            </select>
          </label>

          <label for="select-direct-unidad" class="ghost-users__label">
            Unidad habitacional (opcional)
            <select
              id="select-direct-unidad"
              v-model="directUnidadId"
              class="ghost-users__select"
              :disabled="directRol === 'CONSERJE'"
            >
              <option value="">Sin unidad asignada</option>
              <option
                v-for="u in operationsStore.data.unidades"
                :key="`direct-u-${u.id}`"
                :value="String(u.id)"
              >
                {{ u.identificador }}
              </option>
            </select>
          </label>

          <label v-if="directUnidadId" for="select-direct-ocupante" class="ghost-users__label">
            Tipo de ocupante
            <select
              id="select-direct-ocupante"
              v-model="directTipoOcupante"
              class="ghost-users__select"
              @change="handleDirectOcupanteChange"
            >
              <option value="PROPIETARIO">PROPIETARIO</option>
              <option value="INQUILINO">INQUILINO</option>
            </select>
          </label>

          <label for="input-direct-password" class="ghost-users__label">
            Contraseña temporal (opcional, mín. 12 caracteres)
            <input
              id="input-direct-password"
              v-model="directPasswordTemporal"
              type="password"
              autocomplete="new-password"
              class="ghost-users__input"
              placeholder="Vacío para autogenerar"
            />
          </label>
        </div>

        <label v-if="directUnidadId" for="check-direct-votar" class="ghost-users__checkbox">
          <input
            id="check-direct-votar"
            v-model="directPuedeVotar"
            type="checkbox"
            :disabled="directTipoOcupante === 'INQUILINO'"
          />
          <span>Puede votar en asamblea (LPH)</span>
        </label>

        <div>
          <button
            id="btn-submit-direct-user"
            type="submit"
            class="ghost-users__btn"
            :disabled="operationsStore.isLoading"
          >
            Crear Usuario Activo
          </button>
        </div>
      </form>
    </div>

    <div
      v-else-if="activeTab === 'csv'"
      id="panel-usuarios-csv"
      role="tabpanel"
      aria-labelledby="tab-usuarios-csv"
      class="ghost-users__tabpanel"
    >
      <div
        v-if="csvError"
        id="csv-usuarios-error"
        class="ghost-users__alert ghost-users__alert--danger"
        role="alert"
      >
        {{ csvError }}
      </div>

      <article class="ghost-users__card">
        <div class="active-users__row">
          <div>
            <h2 class="ghost-users__name">Importación Masiva de Usuarios por CSV</h2>
            <p class="ghost-users__meta">
              Soporta UTF-8/BOM con coma o punto y coma (máximo 2 MB y 500 filas por lote). Cada
              fila se procesa de forma aislada con punto de guardado.
            </p>
          </div>
          <button
            id="btn-download-usuarios-plantilla"
            type="button"
            class="ghost-users__btn ghost-users__btn--secondary"
            @click="handleDownloadUsersTemplate"
          >
            Descargar Plantilla CSV
          </button>
        </div>

        <div class="ghost-users__controls">
          <label for="input-csv-usuarios" class="ghost-users__label">
            Archivo CSV de usuarios
            <input
              id="input-csv-usuarios"
              type="file"
              accept=".csv,text/csv"
              class="ghost-users__input"
              @change="handleUsersCsvFileChange"
            />
          </label>

          <button
            id="btn-submit-csv-usuarios"
            type="button"
            class="ghost-users__btn"
            :disabled="operationsStore.isLoading || !csvFile"
            @click="handleImportUsersCsv"
          >
            Importar Usuarios CSV
          </button>
        </div>

        <div v-if="csvPreview && csvPreview.headers.length > 0" id="csv-usuarios-preview">
          <p class="ghost-users__meta">
            Vista previa ({{ csvPreview.rows.length }} de {{ csvPreview.totalDataRows }} fila(s),
            separador "{{ csvPreview.delimiter }}"):
          </p>
          <div class="ghost-users__table-wrap">
            <table class="ghost-users__table">
              <thead>
                <tr>
                  <th v-for="(header, idx) in csvPreview.headers" :key="`uh-${idx}`" scope="col">
                    {{ header }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, rIdx) in csvPreview.rows" :key="`ur-${rIdx}`">
                  <td v-for="(cell, cIdx) in row" :key="`uc-${rIdx}-${cIdx}`">{{ cell }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div v-if="csvResult" id="csv-usuarios-results" class="ghost-users__results">
          <div class="active-users__row">
            <p class="ghost-users__meta">
              Resumen: <strong>{{ csvResult.creados }}</strong> creado(s) ·
              <strong>{{ csvResult.errores }}</strong> error(es) · Total:
              <strong>{{ csvResult.total_filas }}</strong>
            </p>

            <button
              v-if="hasGeneratedCredentials"
              id="btn-download-credenciales-csv"
              type="button"
              class="ghost-users__btn ghost-users__btn--secondary"
              @click="handleDownloadBatchCredentials"
            >
              Descargar credenciales temporales (uso único)
            </button>
          </div>

          <div class="ghost-users__table-wrap">
            <table class="ghost-users__table">
              <thead>
                <tr>
                  <th scope="col">Fila</th>
                  <th scope="col">Identificador</th>
                  <th scope="col">Estado</th>
                  <th scope="col">Detalle</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in csvResult.resultados" :key="`res-u-${item.fila}`">
                  <td class="tabular-num">{{ item.fila }}</td>
                  <td>{{ item.identificador }}</td>
                  <td>
                    <span
                      class="ghost-users__badge"
                      :class="
                        item.estado === 'CREADO'
                          ? 'ghost-users__badge--ok'
                          : 'ghost-users__badge--danger'
                      "
                    >
                      {{ item.estado }}
                    </span>
                  </td>
                  <td>{{ item.detalle }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </article>
    </div>

    <div
      v-else
      id="panel-usuarios-activos"
      role="tabpanel"
      aria-labelledby="tab-usuarios-activos"
      class="ghost-users__tabpanel"
    >
      <section
        id="active-users-section"
        class="active-users"
        aria-labelledby="active-users-heading"
      >
        <div class="active-users__header">
          <h2 id="active-users-heading" class="active-users__title">
            Residentes Activos — Contraseña Temporal
          </h2>
          <p class="ghost-users__subtitle">
            Asigne una contraseña temporal de un solo uso y revoque sesiones activas del residente.
          </p>
        </div>

        <div
          v-if="tempResetError"
          id="temp-reset-error-banner"
          class="ghost-users__alert ghost-users__alert--danger"
          role="alert"
        >
          {{ tempResetError }}
        </div>

        <div
          v-if="tempResetSuccess"
          id="temp-reset-success-banner"
          class="ghost-users__alert ghost-users__alert--success"
          role="status"
        >
          {{ tempResetSuccess }}
        </div>

        <div v-if="operationsStore.data.usuariosActivos.length > 0" class="ghost-users__list">
          <article
            v-for="user in operationsStore.data.usuariosActivos"
            :key="`active-${user.id}`"
            :data-testid="`active-user-card-${user.id}`"
            class="ghost-users__card"
          >
            <div class="active-users__row">
              <div class="ghost-users__info">
                <h3 class="ghost-users__name">{{ user.nombre }}</h3>
                <p class="ghost-users__meta">
                  Rol: <strong>{{ user.rol }}</strong> · Cédula: {{ user.cedula }} · Correo:
                  {{ user.correo }} ·
                  <span
                    :id="`badge-user-2fa-${user.id}`"
                    class="ghost-users__badge"
                    :class="
                      user.totp_enabled ? 'ghost-users__badge--ok' : 'ghost-users__badge--muted'
                    "
                  >
                    {{ user.totp_enabled ? '2FA activo' : 'Sin 2FA' }}
                  </span>
                </p>
              </div>

              <div class="active-users__actions">
                <button
                  :id="`btn-temp-reset-${user.id}`"
                  :data-testid="`btn-temp-reset-${user.id}`"
                  type="button"
                  class="ghost-users__btn ghost-users__btn--secondary"
                  @click="openTempReset(user.id)"
                >
                  Clave de acceso provisional
                </button>

                <button
                  v-if="canResetUser2fa && user.rol !== 'ADMINISTRADOR'"
                  :id="`btn-reset-2fa-${user.id}`"
                  :data-testid="`btn-reset-2fa-${user.id}`"
                  type="button"
                  class="ghost-users__btn ghost-users__btn--secondary"
                  @click="openReset2fa(user.id)"
                >
                  Restablecer 2FA
                </button>
              </div>
            </div>

            <div v-if="activeResetUserId === user.id" class="active-users__temp-form">
              <label :for="`input-temp-password-${user.id}`" class="ghost-users__label">
                Contraseña temporal
                <input
                  :id="`input-temp-password-${user.id}`"
                  v-model="tempPasswordInputs[user.id]"
                  type="password"
                  autocomplete="new-password"
                  minlength="8"
                  maxlength="128"
                  class="ghost-users__input"
                />
              </label>

              <button
                :id="`btn-confirm-temp-reset-${user.id}`"
                type="button"
                class="ghost-users__btn"
                :disabled="operationsStore.isLoading"
                @click="handleConfirmTempReset(user)"
              >
                Confirmar clave temporal
              </button>
            </div>

            <div v-if="activeReset2faUserId === user.id" class="active-users__temp-form">
              <label :for="`input-reset2fa-password-${user.id}`" class="ghost-users__label">
                Su contraseña actual (verificación step-up)
                <input
                  :id="`input-reset2fa-password-${user.id}`"
                  v-model="reset2faPasswordInputs[user.id]"
                  type="password"
                  autocomplete="current-password"
                  minlength="8"
                  maxlength="128"
                  class="ghost-users__input"
                />
              </label>

              <label
                v-if="authStore.data?.totp_enabled"
                :for="`input-reset2fa-totp-${user.id}`"
                class="ghost-users__label"
              >
                Su código 2FA (6 dígitos)
                <input
                  :id="`input-reset2fa-totp-${user.id}`"
                  v-model="reset2faTotpInputs[user.id]"
                  type="text"
                  inputmode="numeric"
                  autocomplete="one-time-code"
                  maxlength="12"
                  class="ghost-users__input"
                />
              </label>

              <button
                :id="`btn-confirm-reset-2fa-${user.id}`"
                type="button"
                class="ghost-users__btn"
                :disabled="operationsStore.isLoading"
                @click="handleConfirmReset2fa(user)"
              >
                Confirmar restablecimiento 2FA
              </button>
            </div>
          </article>
        </div>

        <EmptyStateCard
          v-else
          id="active-users-empty-state"
          class="ghost-users__empty empty-state"
          title="Sin usuarios activos registrados"
          description="Utilice la pestaña Crear Usuario o Importar CSV para dar de alta residentes."
          icon="users"
        />
      </section>
    </div>
  </section>
</template>

<style scoped>
.ghost-users {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.ghost-users__header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 1rem;
}

.ghost-users__title {
  margin: 0;
  font-size: 1.35rem;
  font-weight: 800;
  color: var(--text-primary);
}

.ghost-users__subtitle {
  margin: 0.25rem 0 0;
  font-size: 0.875rem;
  color: var(--text-secondary);
}

.ghost-users__tablist {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.ghost-users__tab {
  min-block-size: 2.75rem;
  padding: 0.5rem 1rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  background-color: var(--surface-card);
  color: var(--text-secondary);
  font-size: 0.875rem;
  font-weight: 700;
  cursor: pointer;
}

.ghost-users__tab--active {
  background-color: var(--brand-600);
  border-color: var(--brand-600);
  color: var(--text-on-accent);
}

.ghost-users__tabpanel {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.ghost-users__alert {
  padding: 0.75rem 1rem;
  border-radius: var(--radius-md);
  font-size: 0.875rem;
  font-weight: 600;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
}

.ghost-users__alert--danger {
  background-color: var(--status-danger-bg);
  border: 1px solid var(--status-danger-border);
  color: var(--status-danger-text);
}

.ghost-users__alert--warning {
  background-color: var(--status-warn-bg);
  border: 1px solid var(--status-warn-border);
  color: var(--status-warn-text);
}

.ghost-users__alert--success {
  background-color: var(--status-ok-bg);
  border: 1px solid var(--status-ok-border);
  color: var(--status-ok-text);
}

.ghost-users__cred-text {
  margin: 0;
}

.ghost-users__empty {
  margin: 0;
  padding: 1.25rem;
  border-radius: var(--radius-md);
  background-color: var(--surface-subtle);
  border: 1px dashed var(--border-subtle);
  color: var(--text-secondary);
  text-align: center;
}

.ghost-users__list {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
}

.ghost-users__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 0.75rem;
}

.ghost-users__card {
  background-color: var(--surface-card);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  padding: 1rem;
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
}

.ghost-users__name {
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
  color: var(--text-primary);
}

.ghost-users__meta {
  margin: 0.25rem 0 0;
  font-size: 0.825rem;
  color: var(--text-secondary);
}

.ghost-users__controls {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 0.75rem;
}

.ghost-users__label {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  font-size: 0.775rem;
  font-weight: 700;
  color: var(--text-primary);
}

.ghost-users__select {
  min-block-size: 2.75rem;
  padding: 0.5rem 0.65rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  background-color: var(--surface-card);
  color: var(--text-primary);
  font-size: 0.85rem;
}

.ghost-users__checkbox {
  min-block-size: 2.75rem;
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.825rem;
  font-weight: 600;
  color: var(--text-primary);
}

.ghost-users__btn {
  min-block-size: 2.75rem;
  padding: 0.55rem 0.95rem;
  border-radius: var(--radius-sm);
  border: none;
  background-color: var(--brand-600);
  color: var(--text-on-accent);
  font-weight: 700;
  font-size: 0.85rem;
  cursor: pointer;
}

.ghost-users__btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.ghost-users__btn--secondary {
  background-color: var(--surface-subtle);
  border: 1px solid var(--border-control);
  color: var(--text-primary);
}

.ghost-users__input {
  min-block-size: 2.75rem;
  min-inline-size: 12rem;
  padding: 0.5rem 0.7rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  background-color: var(--surface-subtle);
  color: var(--text-primary);
  font-size: 0.875rem;
}

.ghost-users__table-wrap {
  overflow-x: auto;
}

.ghost-users__table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.825rem;
}

.ghost-users__table th,
.ghost-users__table td {
  padding: 0.5rem 0.65rem;
  border-bottom: 1px solid var(--border-subtle);
  text-align: left;
  color: var(--text-primary);
}

.ghost-users__table th {
  background-color: var(--surface-subtle);
  font-weight: 700;
}

.ghost-users__results {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.ghost-users__badge {
  display: inline-block;
  padding: 0.15rem 0.5rem;
  border-radius: var(--radius-pill);
  font-size: 0.75rem;
  font-weight: 700;
}

.ghost-users__badge--ok {
  background-color: var(--status-ok-bg);
  color: var(--status-ok-text);
}

.ghost-users__badge--danger {
  background-color: var(--status-danger-bg);
  color: var(--status-danger-text);
}

.ghost-users__badge--muted {
  background-color: var(--surface-subtle);
  color: var(--text-secondary);
}

.active-users__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.active-users {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
}

.active-users__title {
  margin: 0;
  font-size: 1.1rem;
  font-weight: 800;
  color: var(--text-primary);
}

.active-users__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
}

.active-users__temp-form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 0.75rem;
  padding-top: 0.75rem;
  border-top: 1px dashed var(--border-subtle);
}

.tabular-num {
  font-variant-numeric: tabular-nums;
}
</style>
