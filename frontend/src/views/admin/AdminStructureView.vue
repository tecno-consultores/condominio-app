<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Condominio App Contributors -->

<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useIdempotency } from '../../composables/useIdempotency';
import {
  useOperationsStore,
  type ComplementoFinancieroDTO,
  type TipoEstructura,
  type TipoPuestoEstacionamiento,
} from '../../stores/operationsStore';
import { compareDecimal, parseDecimal, roundDecimalHalfUp } from '../../utils/decimal';

type ComplementTab = 'estacionamientos' | 'maleteros';

const operationsStore = useOperationsStore();
const { currentKey, rotateKey } = useIdempotency();
const { currentKey: alicuotaKey, rotateKey: rotateAlicuotaKey } = useIdempotency();
const { currentKey: parkingKey, rotateKey: rotateParkingKey } = useIdempotency();
const { currentKey: storageKey, rotateKey: rotateStorageKey } = useIdempotency();

const nombre = ref('');
const tipo = ref<TipoEstructura>('TORRE');
const identificadoresRaw = ref('');
const selectedUnidadId = ref(1);
const alicuotaValor = ref('10.0000');
const cuotaFijaUnidad = ref('');
const validationError = ref<string | null>(null);
const successBanner = ref<string | null>(null);

const activeComplementTab = ref<ComplementTab>('estacionamientos');
const tabParkingRef = ref<HTMLButtonElement | null>(null);
const tabStorageRef = ref<HTMLButtonElement | null>(null);

const parkingCodigo = ref('');
const parkingUbicacion = ref('');
const parkingUnidadId = ref('');
const parkingTipo = ref<TipoPuestoEstacionamiento>('TECHADO');
const parkingAlicuota = ref('0.0000');
const parkingTarifa = ref('0.00');
const editingParkingId = ref<number | null>(null);
const editParkingTarifa = ref('');

const storageCodigo = ref('');
const storageUbicacion = ref('');
const storageUnidadId = ref('');
const storageAlicuota = ref('0.0000');
const storageTarifa = ref('0.00');
const editingStorageId = ref<number | null>(null);
const editStorageTarifa = ref('');

onMounted(async () => {
  await Promise.allSettled([operationsStore.fetchAdminData(), operationsStore.fetchComplementos()]);
  const firstUnit = operationsStore.data.unidades[0];
  if (firstUnit && !operationsStore.data.unidades.some((u) => u.id === selectedUnidadId.value)) {
    selectedUnidadId.value = firstUnit.id;
  }
});

async function handleGenerateStructure(): Promise<void> {
  validationError.value = null;
  successBanner.value = null;

  const cleanIdentificadores = identificadoresRaw.value
    .split(',')
    .map((item) => item.trim())
    .filter((item) => item.length > 0);

  if (nombre.value.trim().length < 2 || cleanIdentificadores.length === 0) {
    validationError.value =
      'Debe indicar un nombre de estructura válido y al menos un identificador de unidad.';
    return;
  }

  try {
    const res = await operationsStore.generarEstructura(
      {
        nombre: nombre.value.trim(),
        tipo: tipo.value,
        identificadores: cleanIdentificadores,
      },
      currentKey.value,
    );
    rotateKey();
    nombre.value = '';
    identificadoresRaw.value = '';
    successBanner.value = `Estructura "${res.nombre}" generada con ${res.unidades_creadas} unidades.`;
  } catch {
    // Error preservado en operationsStore.errorMessage
  }
}

async function handleUpdateAlicuota(): Promise<void> {
  validationError.value = null;
  successBanner.value = null;

  const rawAlicuota = String(alicuotaValor.value ?? '').trim();
  const parsedAlicuota = parseDecimal(rawAlicuota);
  if (
    !parsedAlicuota ||
    compareDecimal(rawAlicuota, '0') < 0 ||
    compareDecimal(rawAlicuota, '100') > 0
  ) {
    validationError.value = 'La alícuota debe ser un porcentaje válido entre 0.0000 y 100.0000.';
    return;
  }

  const rawCuotaFija = String(cuotaFijaUnidad.value ?? '').trim();
  if (rawCuotaFija) {
    const parsedCuota = parseDecimal(rawCuotaFija);
    if (!parsedCuota || compareDecimal(rawCuotaFija, '0') < 0) {
      validationError.value = 'La cuota fija debe ser un monto válido mayor o igual a cero.';
      return;
    }
  }

  try {
    const normalizedAlicuota = roundDecimalHalfUp(rawAlicuota, 4);
    const normalizedCuotaFija = rawCuotaFija ? roundDecimalHalfUp(rawCuotaFija, 2) : null;
    const updated = await operationsStore.actualizarAlicuotaUnidad(
      selectedUnidadId.value,
      {
        alicuota: normalizedAlicuota,
        cuota_fija_usd: normalizedCuotaFija,
      },
      alicuotaKey.value,
    );
    rotateAlicuotaKey();
    successBanner.value = `Unidad ${updated.identificador} actualizada (Alícuota: ${updated.alicuota ?? normalizedAlicuota}%).`;
  } catch {
    // Error preservado en operationsStore.errorMessage
  }
}

function parseSelectedUnidadId(rawValue: string): number | null {
  const parsed = Number.parseInt(rawValue.trim(), 10);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
}

function resolveUnitLabel(item: ComplementoFinancieroDTO): string {
  if (item.identificador_unidad) {
    return item.identificador_unidad;
  }
  if (item.unidad_id === null) {
    return 'Sin asignar';
  }
  const match = operationsStore.data.unidades.find((u) => u.id === item.unidad_id);
  return match?.identificador ?? `Unidad #${item.unidad_id}`;
}

function validateComplementFields(
  codigoRaw: string,
  ubicacionRaw: string,
  alicuotaRaw: string,
  tarifaRaw: string,
): string | null {
  if (codigoRaw.trim().length < 1 || ubicacionRaw.trim().length < 1) {
    return 'Debe indicar un código y una ubicación válidos.';
  }
  const resolvedAlicuota = alicuotaRaw || '0.0000';
  if (
    !parseDecimal(resolvedAlicuota) ||
    compareDecimal(resolvedAlicuota, '0') < 0 ||
    compareDecimal(resolvedAlicuota, '100') > 0
  ) {
    return 'La alícuota adicional debe ser un porcentaje entre 0.0000 y 100.0000.';
  }
  if (tarifaRaw && (!parseDecimal(tarifaRaw) || compareDecimal(tarifaRaw, '0') < 0)) {
    return 'La tarifa fija mensual debe ser un monto válido mayor o igual a cero.';
  }
  return null;
}

function validateTarifaUpdate(tarifaRaw: string): string | null {
  if (!tarifaRaw) {
    return null;
  }
  if (!parseDecimal(tarifaRaw) || compareDecimal(tarifaRaw, '0') < 0) {
    return 'La tarifa fija mensual debe ser un monto válido mayor o igual a cero.';
  }
  return null;
}

function switchComplementTab(tab: ComplementTab): void {
  activeComplementTab.value = tab;
}

function handleComplementTabKeydown(event: KeyboardEvent, current: ComplementTab): void {
  const isNavKey = ['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key);
  if (!isNavKey) {
    return;
  }
  event.preventDefault();
  let nextTab: ComplementTab = 'estacionamientos';
  if (event.key === 'End') {
    nextTab = 'maleteros';
  } else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
    nextTab = current === 'estacionamientos' ? 'maleteros' : 'estacionamientos';
  }
  activeComplementTab.value = nextTab;
  const targetRef = nextTab === 'estacionamientos' ? tabParkingRef.value : tabStorageRef.value;
  targetRef?.focus();
}

async function handleCreateParking(): Promise<void> {
  validationError.value = null;
  successBanner.value = null;

  const rawAlicuota = String(parkingAlicuota.value ?? '').trim() || '0.0000';
  const rawTarifa = String(parkingTarifa.value ?? '').trim();
  const err = validateComplementFields(
    parkingCodigo.value,
    parkingUbicacion.value,
    rawAlicuota,
    rawTarifa,
  );
  if (err) {
    validationError.value = err;
    return;
  }

  try {
    const created = await operationsStore.crearPuestoEstacionamiento(
      {
        codigo: parkingCodigo.value.trim(),
        ubicacion: parkingUbicacion.value.trim(),
        unidad_id: parseSelectedUnidadId(parkingUnidadId.value),
        tipo: parkingTipo.value,
        alicuota_adicional: roundDecimalHalfUp(rawAlicuota, 4),
        tarifa_fija_usd: rawTarifa ? roundDecimalHalfUp(rawTarifa, 2) : null,
      },
      parkingKey.value,
    );
    rotateParkingKey();
    parkingCodigo.value = '';
    parkingUbicacion.value = '';
    parkingAlicuota.value = '0.0000';
    parkingTarifa.value = '0.00';
    successBanner.value = `Puesto de estacionamiento "${created.codigo}" registrado.`;
  } catch {
    // Error preservado en operationsStore.errorMessage
  }
}

function startEditParking(item: ComplementoFinancieroDTO): void {
  validationError.value = null;
  editingParkingId.value = item.id;
  editParkingTarifa.value = item.tarifa_fija_usd ?? '0.00';
}

async function handleSaveParkingTarifa(puestoId: number): Promise<void> {
  validationError.value = null;
  successBanner.value = null;
  const rawTarifa = String(editParkingTarifa.value ?? '').trim();
  const err = validateTarifaUpdate(rawTarifa);
  if (err) {
    validationError.value = err;
    return;
  }
  try {
    const updated = await operationsStore.actualizarPuestoEstacionamiento(
      puestoId,
      { tarifa_fija_usd: rawTarifa ? roundDecimalHalfUp(rawTarifa, 2) : null },
      parkingKey.value,
    );
    rotateParkingKey();
    editingParkingId.value = null;
    successBanner.value = `Puesto "${updated.codigo}" actualizado.`;
  } catch {
    // Error preservado en operationsStore.errorMessage
  }
}

async function handleDeleteParking(puestoId: number): Promise<void> {
  validationError.value = null;
  successBanner.value = null;
  try {
    await operationsStore.eliminarPuestoEstacionamiento(puestoId);
    successBanner.value = 'Puesto de estacionamiento eliminado.';
  } catch {
    // Error preservado en operationsStore.errorMessage
  }
}

async function handleCreateStorage(): Promise<void> {
  validationError.value = null;
  successBanner.value = null;

  const rawAlicuota = String(storageAlicuota.value ?? '').trim() || '0.0000';
  const rawTarifa = String(storageTarifa.value ?? '').trim();
  const err = validateComplementFields(
    storageCodigo.value,
    storageUbicacion.value,
    rawAlicuota,
    rawTarifa,
  );
  if (err) {
    validationError.value = err;
    return;
  }

  try {
    const created = await operationsStore.crearMaletero(
      {
        codigo: storageCodigo.value.trim(),
        ubicacion: storageUbicacion.value.trim(),
        unidad_id: parseSelectedUnidadId(storageUnidadId.value),
        alicuota_adicional: roundDecimalHalfUp(rawAlicuota, 4),
        tarifa_fija_usd: rawTarifa ? roundDecimalHalfUp(rawTarifa, 2) : null,
      },
      storageKey.value,
    );
    rotateStorageKey();
    storageCodigo.value = '';
    storageUbicacion.value = '';
    storageAlicuota.value = '0.0000';
    storageTarifa.value = '0.00';
    successBanner.value = `Maletero "${created.codigo}" registrado.`;
  } catch {
    // Error preservado en operationsStore.errorMessage
  }
}

function startEditStorage(item: ComplementoFinancieroDTO): void {
  validationError.value = null;
  editingStorageId.value = item.id;
  editStorageTarifa.value = item.tarifa_fija_usd ?? '0.00';
}

async function handleSaveStorageTarifa(maleteroId: number): Promise<void> {
  validationError.value = null;
  successBanner.value = null;
  const rawTarifa = String(editStorageTarifa.value ?? '').trim();
  const err = validateTarifaUpdate(rawTarifa);
  if (err) {
    validationError.value = err;
    return;
  }
  try {
    const updated = await operationsStore.actualizarMaletero(
      maleteroId,
      { tarifa_fija_usd: rawTarifa ? roundDecimalHalfUp(rawTarifa, 2) : null },
      storageKey.value,
    );
    rotateStorageKey();
    editingStorageId.value = null;
    successBanner.value = `Maletero "${updated.codigo}" actualizado.`;
  } catch {
    // Error preservado en operationsStore.errorMessage
  }
}

async function handleDeleteStorage(maleteroId: number): Promise<void> {
  validationError.value = null;
  successBanner.value = null;
  try {
    await operationsStore.eliminarMaletero(maleteroId);
    successBanner.value = 'Maletero eliminado.';
  } catch {
    // Error preservado en operationsStore.errorMessage
  }
}
</script>

<template>
  <section class="admin-structure" aria-labelledby="admin-structure-heading">
    <header class="admin-structure__header">
      <h1 id="admin-structure-heading" class="admin-structure__title">
        Generador Dinámico de Estructura Física
      </h1>
      <p class="admin-structure__subtitle">
        Cree torres, bloques, manzanas o calles junto con sus unidades habitacionales de forma
        idempotente.
      </p>
    </header>

    <div
      v-if="operationsStore.errorMessage && !operationsStore.isStale"
      id="estructura-error-banner"
      class="admin-structure__alert admin-structure__alert--danger"
      role="alert"
    >
      {{ operationsStore.errorMessage }}
    </div>

    <div
      v-if="operationsStore.isStale && operationsStore.errorMessage"
      id="estructura-stale-banner"
      class="admin-structure__alert admin-structure__alert--warning"
      role="status"
    >
      {{ operationsStore.errorMessage }}
    </div>

    <div
      v-if="successBanner"
      id="estructura-success-banner"
      class="admin-structure__alert admin-structure__alert--success"
      role="status"
    >
      {{ successBanner }}
    </div>

    <form
      id="form-generar-estructura"
      class="admin-structure__form"
      novalidate
      @submit.prevent="handleGenerateStructure"
    >
      <div class="admin-structure__grid">
        <div class="admin-structure__field">
          <label for="input-est-nombre" class="admin-structure__label">
            Nombre de la Estructura
          </label>
          <input
            id="input-est-nombre"
            v-model="nombre"
            type="text"
            class="admin-structure__input"
            placeholder="Ej. Torre Norte"
          />
        </div>

        <div class="admin-structure__field">
          <label for="select-est-tipo" class="admin-structure__label">Tipo de Agrupación</label>
          <select id="select-est-tipo" v-model="tipo" class="admin-structure__input">
            <option value="TORRE">TORRE</option>
            <option value="BLOQUE">BLOQUE</option>
            <option value="MANZANA">MANZANA</option>
            <option value="CALLE">CALLE</option>
            <option value="EDIFICIO">EDIFICIO</option>
          </select>
        </div>
      </div>

      <div class="admin-structure__field">
        <label for="input-est-identificadores" class="admin-structure__label">
          Identificadores de Inmuebles (separados por coma)
        </label>
        <input
          id="input-est-identificadores"
          v-model="identificadoresRaw"
          type="text"
          class="admin-structure__input"
          placeholder="Ej. Apto 1-A, Apto 1-B, Apto 2-A"
        />
      </div>

      <p
        v-if="validationError"
        id="estructura-validation-error"
        class="admin-structure__error"
        role="alert"
      >
        {{ validationError }}
      </p>

      <button id="btn-submit-estructura" type="submit" class="admin-structure__submit">
        Generar Estructura y Unidades
      </button>
    </form>

    <section class="admin-structure__units" aria-label="Unidades registradas">
      <h2 class="admin-structure__section-title">
        Unidades Registradas ({{ operationsStore.data.unidades.length }})
      </h2>
      <ul id="unidades-list" class="admin-structure__unit-list">
        <li
          v-for="u in operationsStore.data.unidades"
          :key="u.id"
          class="admin-structure__unit-chip"
        >
          <strong>{{ u.identificador }}</strong>
          <span v-if="u.alicuota"> ({{ u.alicuota }}%)</span>
        </li>
      </ul>
    </section>

    <section
      class="admin-structure__complements"
      aria-label="Gestión de estacionamientos y maleteros"
    >
      <div class="admin-structure__tablist" role="tablist" aria-label="Complementos inmobiliarios">
        <button
          id="tab-estacionamientos"
          ref="tabParkingRef"
          type="button"
          role="tab"
          class="admin-structure__tab"
          :class="{ 'admin-structure__tab--active': activeComplementTab === 'estacionamientos' }"
          :aria-selected="activeComplementTab === 'estacionamientos'"
          aria-controls="panel-estacionamientos"
          :tabindex="activeComplementTab === 'estacionamientos' ? 0 : -1"
          @click="switchComplementTab('estacionamientos')"
          @keydown="handleComplementTabKeydown($event, 'estacionamientos')"
        >
          Estacionamientos ({{ operationsStore.data.puestosEstacionamiento.length }})
        </button>

        <button
          id="tab-maleteros"
          ref="tabStorageRef"
          type="button"
          role="tab"
          class="admin-structure__tab"
          :class="{ 'admin-structure__tab--active': activeComplementTab === 'maleteros' }"
          :aria-selected="activeComplementTab === 'maleteros'"
          aria-controls="panel-maleteros"
          :tabindex="activeComplementTab === 'maleteros' ? 0 : -1"
          @click="switchComplementTab('maleteros')"
          @keydown="handleComplementTabKeydown($event, 'maleteros')"
        >
          Maleteros ({{ operationsStore.data.maleteros.length }})
        </button>
      </div>

      <div
        v-if="activeComplementTab === 'estacionamientos'"
        id="panel-estacionamientos"
        role="tabpanel"
        aria-labelledby="tab-estacionamientos"
        class="admin-structure__tabpanel"
      >
        <form
          id="form-crear-estacionamiento"
          class="admin-structure__form"
          novalidate
          @submit.prevent="handleCreateParking"
        >
          <h2 class="admin-structure__section-title">Registrar Puesto de Estacionamiento</h2>
          <div class="admin-structure__grid">
            <div class="admin-structure__field">
              <label for="input-estacionamiento-codigo" class="admin-structure__label">
                Código del Puesto
              </label>
              <input
                id="input-estacionamiento-codigo"
                v-model="parkingCodigo"
                type="text"
                class="admin-structure__input"
                placeholder="Ej. E-101"
              />
            </div>

            <div class="admin-structure__field">
              <label for="input-estacionamiento-ubicacion" class="admin-structure__label">
                Ubicación
              </label>
              <input
                id="input-estacionamiento-ubicacion"
                v-model="parkingUbicacion"
                type="text"
                class="admin-structure__input"
                placeholder="Ej. Sótano 1"
              />
            </div>

            <div class="admin-structure__field">
              <label for="select-estacionamiento-unidad" class="admin-structure__label">
                Unidad Vinculada
              </label>
              <select
                id="select-estacionamiento-unidad"
                v-model="parkingUnidadId"
                class="admin-structure__input"
              >
                <option value="">Sin asignar</option>
                <option
                  v-for="u in operationsStore.data.unidades"
                  :key="u.id"
                  :value="String(u.id)"
                >
                  {{ u.identificador }}
                </option>
              </select>
            </div>

            <div class="admin-structure__field">
              <label for="select-estacionamiento-tipo" class="admin-structure__label">
                Tipo de Puesto
              </label>
              <select
                id="select-estacionamiento-tipo"
                v-model="parkingTipo"
                class="admin-structure__input"
              >
                <option value="TECHADO">TECHADO</option>
                <option value="DESCUBIERTO">DESCUBIERTO</option>
                <option value="MOTO">MOTO</option>
                <option value="VISITANTE">VISITANTE</option>
              </select>
            </div>

            <div class="admin-structure__field">
              <label for="input-estacionamiento-alicuota" class="admin-structure__label">
                Alícuota Adicional (%)
              </label>
              <input
                id="input-estacionamiento-alicuota"
                v-model="parkingAlicuota"
                type="number"
                step="0.0001"
                class="admin-structure__input"
              />
            </div>

            <div class="admin-structure__field">
              <label for="input-estacionamiento-tarifa" class="admin-structure__label">
                Cargo Fijo Mensual (USD)
              </label>
              <input
                id="input-estacionamiento-tarifa"
                v-model="parkingTarifa"
                type="number"
                step="0.01"
                class="admin-structure__input"
              />
            </div>
          </div>

          <button id="btn-submit-estacionamiento" type="submit" class="admin-structure__submit">
            Agregar Estacionamiento
          </button>
        </form>

        <ul id="estacionamientos-list" class="admin-structure__complement-list">
          <li
            v-for="item in operationsStore.data.puestosEstacionamiento"
            :key="item.id"
            class="admin-structure__complement-row"
          >
            <div class="admin-structure__complement-info">
              <strong>{{ item.codigo }}</strong> · {{ item.ubicacion }}
              <span v-if="item.tipo"> ({{ item.tipo }})</span> · Unidad:
              <strong>{{ resolveUnitLabel(item) }}</strong> · Alícuota:
              <span class="tabular-num">{{ item.alicuota_adicional }}%</span>
              <span v-if="item.tarifa_fija_usd" class="tabular-num">
                · Tarifa: ${{ item.tarifa_fija_usd }} USD
              </span>
            </div>

            <div v-if="editingParkingId === item.id" class="admin-structure__inline-edit">
              <label for="input-edit-estacionamiento-tarifa" class="sr-only">
                Nueva tarifa fija USD
              </label>
              <input
                id="input-edit-estacionamiento-tarifa"
                v-model="editParkingTarifa"
                type="number"
                step="0.01"
                aria-label="Nueva tarifa fija (USD)"
                class="admin-structure__input admin-structure__input--compact"
              />
              <button
                :id="`btn-save-estacionamiento-${item.id}`"
                type="button"
                class="admin-structure__btn-secondary"
                @click="handleSaveParkingTarifa(item.id)"
              >
                Guardar
              </button>
            </div>

            <div class="admin-structure__row-actions">
              <button
                :id="`btn-edit-estacionamiento-${item.id}`"
                :data-testid="`edit-estacionamiento-${item.id}`"
                type="button"
                class="admin-structure__btn-secondary"
                @click="startEditParking(item)"
              >
                Editar
              </button>
              <button
                :id="`btn-delete-estacionamiento-${item.id}`"
                :data-testid="`delete-estacionamiento-${item.id}`"
                type="button"
                class="admin-structure__btn-danger"
                @click="handleDeleteParking(item.id)"
              >
                Eliminar
              </button>
            </div>
          </li>
        </ul>
      </div>

      <div
        v-else
        id="panel-maleteros"
        role="tabpanel"
        aria-labelledby="tab-maleteros"
        class="admin-structure__tabpanel"
      >
        <form
          id="form-crear-maletero"
          class="admin-structure__form"
          novalidate
          @submit.prevent="handleCreateStorage"
        >
          <h2 class="admin-structure__section-title">Registrar Maletero o Depósito</h2>
          <div class="admin-structure__grid">
            <div class="admin-structure__field">
              <label for="input-maletero-codigo" class="admin-structure__label">
                Código del Maletero
              </label>
              <input
                id="input-maletero-codigo"
                v-model="storageCodigo"
                type="text"
                class="admin-structure__input"
                placeholder="Ej. M-101"
              />
            </div>

            <div class="admin-structure__field">
              <label for="input-maletero-ubicacion" class="admin-structure__label">
                Ubicación
              </label>
              <input
                id="input-maletero-ubicacion"
                v-model="storageUbicacion"
                type="text"
                class="admin-structure__input"
                placeholder="Ej. Nivel Mezanina"
              />
            </div>

            <div class="admin-structure__field">
              <label for="select-maletero-unidad" class="admin-structure__label">
                Unidad Vinculada
              </label>
              <select
                id="select-maletero-unidad"
                v-model="storageUnidadId"
                class="admin-structure__input"
              >
                <option value="">Sin asignar</option>
                <option
                  v-for="u in operationsStore.data.unidades"
                  :key="u.id"
                  :value="String(u.id)"
                >
                  {{ u.identificador }}
                </option>
              </select>
            </div>

            <div class="admin-structure__field">
              <label for="input-maletero-alicuota" class="admin-structure__label">
                Alícuota Adicional (%)
              </label>
              <input
                id="input-maletero-alicuota"
                v-model="storageAlicuota"
                type="number"
                step="0.0001"
                class="admin-structure__input"
              />
            </div>

            <div class="admin-structure__field">
              <label for="input-maletero-tarifa" class="admin-structure__label">
                Cargo Fijo Mensual (USD)
              </label>
              <input
                id="input-maletero-tarifa"
                v-model="storageTarifa"
                type="number"
                step="0.01"
                class="admin-structure__input"
              />
            </div>
          </div>

          <button id="btn-submit-maletero" type="submit" class="admin-structure__submit">
            Agregar Maletero
          </button>
        </form>

        <ul id="maleteros-list" class="admin-structure__complement-list">
          <li
            v-for="item in operationsStore.data.maleteros"
            :key="item.id"
            class="admin-structure__complement-row"
          >
            <div class="admin-structure__complement-info">
              <strong>{{ item.codigo }}</strong> · {{ item.ubicacion }} · Unidad:
              <strong>{{ resolveUnitLabel(item) }}</strong> · Alícuota:
              <span class="tabular-num">{{ item.alicuota_adicional }}%</span>
              <span v-if="item.tarifa_fija_usd" class="tabular-num">
                · Tarifa: ${{ item.tarifa_fija_usd }} USD
              </span>
            </div>

            <div v-if="editingStorageId === item.id" class="admin-structure__inline-edit">
              <label for="input-edit-maletero-tarifa" class="sr-only">
                Nueva tarifa fija USD
              </label>
              <input
                id="input-edit-maletero-tarifa"
                v-model="editStorageTarifa"
                type="number"
                step="0.01"
                aria-label="Nueva tarifa fija (USD)"
                class="admin-structure__input admin-structure__input--compact"
              />
              <button
                :id="`btn-save-maletero-${item.id}`"
                type="button"
                class="admin-structure__btn-secondary"
                @click="handleSaveStorageTarifa(item.id)"
              >
                Guardar
              </button>
            </div>

            <div class="admin-structure__row-actions">
              <button
                :id="`btn-edit-maletero-${item.id}`"
                :data-testid="`edit-maletero-${item.id}`"
                type="button"
                class="admin-structure__btn-secondary"
                @click="startEditStorage(item)"
              >
                Editar
              </button>
              <button
                :id="`btn-delete-maletero-${item.id}`"
                :data-testid="`delete-maletero-${item.id}`"
                type="button"
                class="admin-structure__btn-danger"
                @click="handleDeleteStorage(item.id)"
              >
                Eliminar
              </button>
            </div>
          </li>
        </ul>
      </div>
    </section>

    <form
      id="form-actualizar-alicuota"
      class="admin-structure__form"
      novalidate
      @submit.prevent="handleUpdateAlicuota"
    >
      <h2 class="admin-structure__section-title">
        Configurar Alícuota LPH y Cuota Fija por Unidad
      </h2>
      <div class="admin-structure__grid">
        <div class="admin-structure__field">
          <label for="select-alicuota-unidad" class="admin-structure__label">Unidad</label>
          <select
            id="select-alicuota-unidad"
            v-model.number="selectedUnidadId"
            class="admin-structure__input"
          >
            <option v-for="u in operationsStore.data.unidades" :key="u.id" :value="u.id">
              {{ u.identificador }}
            </option>
          </select>
        </div>

        <div class="admin-structure__field">
          <label for="input-alicuota-valor" class="admin-structure__label">
            Alícuota de Participación (%)
          </label>
          <input
            id="input-alicuota-valor"
            v-model="alicuotaValor"
            type="number"
            step="0.0001"
            class="admin-structure__input"
            placeholder="Ej. 12.5000"
          />
        </div>

        <div class="admin-structure__field">
          <label for="input-cuota-fija-unidad" class="admin-structure__label">
            Cuota Fija Diferenciada (USD, opcional)
          </label>
          <input
            id="input-cuota-fija-unidad"
            v-model="cuotaFijaUnidad"
            type="number"
            step="0.01"
            class="admin-structure__input"
            placeholder="Ej. 25.00"
          />
        </div>
      </div>

      <button id="btn-submit-alicuota" type="submit" class="admin-structure__submit">
        Guardar Alícuota / Cuota Fija
      </button>
    </form>
  </section>
</template>

<style scoped>
.admin-structure {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.admin-structure__title {
  margin: 0;
  font-size: 1.35rem;
  font-weight: 800;
  color: var(--text-primary);
}

.admin-structure__subtitle {
  margin: 0.25rem 0 0;
  font-size: 0.875rem;
  color: var(--text-secondary);
}

.admin-structure__alert {
  padding: 0.75rem 1rem;
  border-radius: var(--radius-md);
  font-size: 0.875rem;
  font-weight: 600;
}

.admin-structure__alert--danger {
  background-color: var(--status-danger-bg);
  border: 1px solid var(--status-danger-border);
  color: var(--status-danger-text);
}

.admin-structure__alert--warning {
  background-color: var(--status-warn-bg);
  border: 1px solid var(--status-warn-border);
  color: var(--status-warn-text);
}

.admin-structure__alert--success {
  background-color: var(--status-ok-bg);
  border: 1px solid var(--status-ok-border);
  color: var(--status-ok-text);
}

.admin-structure__form {
  background-color: var(--surface-card);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  padding: 1rem;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.admin-structure__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 0.75rem;
}

.admin-structure__field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.admin-structure__label {
  font-size: 0.8rem;
  font-weight: 700;
  color: var(--text-primary);
}

.admin-structure__input {
  min-block-size: 2.75rem;
  padding: 0.55rem 0.75rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  background-color: var(--surface-card);
  color: var(--text-primary);
  font-size: 0.875rem;
}

.admin-structure__error {
  margin: 0;
  color: var(--status-danger-text);
  font-size: 0.825rem;
  font-weight: 600;
}

.admin-structure__submit {
  min-block-size: 2.75rem;
  align-self: flex-start;
  padding: 0.625rem 1rem;
  border-radius: var(--radius-sm);
  border: none;
  background-color: var(--brand-600);
  color: var(--text-on-accent);
  font-weight: 700;
  cursor: pointer;
}

.admin-structure__section-title {
  margin: 0 0 0.5rem;
  font-size: 1rem;
  font-weight: 700;
  color: var(--text-primary);
}

.admin-structure__unit-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.admin-structure__unit-chip {
  padding: 0.4rem 0.75rem;
  border-radius: var(--radius-pill);
  background-color: var(--surface-subtle);
  border: 1px solid var(--border-subtle);
  font-size: 0.825rem;
  color: var(--text-primary);
}

.admin-structure__complements {
  display: flex;
  flex-direction: column;
  gap: 0.85rem;
}

.admin-structure__tablist {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.admin-structure__tab {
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

.admin-structure__tab--active {
  background-color: var(--brand-600);
  border-color: var(--brand-600);
  color: var(--text-on-accent);
}

.admin-structure__tabpanel {
  display: flex;
  flex-direction: column;
  gap: 0.85rem;
}

.admin-structure__complement-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.65rem;
}

.admin-structure__complement-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  padding: 0.75rem 1rem;
  border-radius: var(--radius-md);
  background-color: var(--surface-card);
  border: 1px solid var(--border-subtle);
}

.admin-structure__complement-info {
  font-size: 0.875rem;
  color: var(--text-primary);
}

.admin-structure__inline-edit,
.admin-structure__row-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
}

.admin-structure__input--compact {
  max-inline-size: 8.5rem;
}

.admin-structure__btn-secondary,
.admin-structure__btn-danger {
  min-block-size: 2.75rem;
  padding: 0.45rem 0.85rem;
  border-radius: var(--radius-sm);
  font-size: 0.825rem;
  font-weight: 700;
  cursor: pointer;
}

.admin-structure__btn-secondary {
  border: 1px solid var(--border-control);
  background-color: var(--surface-subtle);
  color: var(--text-primary);
}

.admin-structure__btn-danger {
  border: 1px solid var(--status-danger-border);
  background-color: var(--status-danger-bg);
  color: var(--status-danger-text);
}

.tabular-num {
  font-variant-numeric: tabular-nums;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}
</style>
