<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Condominio App Contributors -->

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import StructureLocationMap from '../../components/operations/StructureLocationMap.vue';
import { useIdempotency } from '../../composables/useIdempotency';
import { useFeatureFlagsStore } from '../../stores/featureFlagsStore';
import {
  useOperationsStore,
  type ComplementoFinancieroDTO,
  type EstructuraResumenDTO,
  type ImportacionUnidadesCsvResponseDTO,
  type TipoEstructura,
  type TipoPuestoEstacionamiento,
} from '../../stores/operationsStore';
import { parseCsvPreview, type CsvPreviewData } from '../../utils/csvExport';
import { compareDecimal, parseDecimal, roundDecimalHalfUp } from '../../utils/decimal';

type ComplementTab = 'estacionamientos' | 'maleteros';

const ESTRUCTURA_TYPE_LABELS: Record<string, string> = {
  TORRE: 'Torre / Edificio',
  BLOQUE: 'Bloque',
  MANZANA: 'Manzana',
  CALLE: 'Calle',
};

const operationsStore = useOperationsStore();
const featureFlagsStore = useFeatureFlagsStore();
const { currentKey, rotateKey } = useIdempotency();
const { currentKey: coordsKey, rotateKey: rotateCoordsKey } = useIdempotency();
const { currentKey: alicuotaKey, rotateKey: rotateAlicuotaKey } = useIdempotency();
const { currentKey: parkingKey, rotateKey: rotateParkingKey } = useIdempotency();
const { currentKey: storageKey, rotateKey: rotateStorageKey } = useIdempotency();
const { currentKey: csvUnitsKey, rotateKey: rotateCsvUnitsKey } = useIdempotency();

const MAX_CSV_BYTES = 2 * 1024 * 1024;

const complementsEnabled = computed<boolean>(() =>
  featureFlagsStore.isEnabled('complementos_estacionamiento_maletero'),
);

const nombre = ref('');
const tipo = ref<TipoEstructura>('TORRE');
const identificadoresRaw = ref('');
const latitudRaw = ref('');
const longitudRaw = ref('');
const editingEstructuraId = ref<number | null>(null);
const editLatitudRaw = ref('');
const editLongitudRaw = ref('');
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

const unitsCsvFile = ref<File | null>(null);
const unitsCsvPreview = ref<CsvPreviewData | null>(null);
const unitsCsvActualizarExistentes = ref(false);
const unitsCsvError = ref<string | null>(null);
const unitsCsvResult = ref<ImportacionUnidadesCsvResponseDTO | null>(null);

onMounted(async () => {
  const tasks: Promise<unknown>[] = [
    operationsStore.fetchAdminData(),
    operationsStore.fetchEstructuras(),
  ];
  if (complementsEnabled.value) {
    tasks.push(operationsStore.fetchComplementos());
  }
  await Promise.allSettled(tasks);
  const firstUnit = operationsStore.data.unidades[0];
  if (firstUnit && !operationsStore.data.unidades.some((u) => u.id === selectedUnidadId.value)) {
    selectedUnidadId.value = firstUnit.id;
  }
});

watch(complementsEnabled, (enabled) => {
  if (enabled) {
    void operationsStore.fetchComplementos();
  }
});

function formatEstructuraTipo(rawTipo: string): string {
  return ESTRUCTURA_TYPE_LABELS[rawTipo] ?? rawTipo;
}

function validateCoordinatePair(
  rawLat: unknown,
  rawLng: unknown,
): { latitud: string | null; longitud: string | null; error: string | null } {
  const latStr = String(rawLat ?? '').trim();
  const lngStr = String(rawLng ?? '').trim();
  if (!latStr && !lngStr) {
    return { latitud: null, longitud: null, error: null };
  }
  if (!latStr || !lngStr) {
    return {
      latitud: null,
      longitud: null,
      error: 'Debe indicar tanto latitud como longitud, o dejar ambas vacías.',
    };
  }
  const latNum = Number(latStr);
  const lngNum = Number(lngStr);
  if (
    !Number.isFinite(latNum) ||
    !Number.isFinite(lngNum) ||
    latNum < -90 ||
    latNum > 90 ||
    lngNum < -180 ||
    lngNum > 180
  ) {
    return {
      latitud: null,
      longitud: null,
      error: 'Las coordenadas deben estar dentro de latitud [-90, 90] y longitud [-180, 180].',
    };
  }
  return {
    latitud: latNum.toFixed(6),
    longitud: lngNum.toFixed(6),
    error: null,
  };
}

function handleMapSelectCoordinates(coords: { latitud: string; longitud: string }): void {
  if (editingEstructuraId.value !== null) {
    editLatitudRaw.value = coords.latitud;
    editLongitudRaw.value = coords.longitud;
    return;
  }
  latitudRaw.value = coords.latitud;
  longitudRaw.value = coords.longitud;
}

function startEditStructureCoords(est: EstructuraResumenDTO): void {
  validationError.value = null;
  successBanner.value = null;
  editingEstructuraId.value = est.id;
  editLatitudRaw.value = est.latitud ?? '';
  editLongitudRaw.value = est.longitud ?? '';
}

function cancelEditStructureCoords(): void {
  editingEstructuraId.value = null;
  editLatitudRaw.value = '';
  editLongitudRaw.value = '';
}

async function handleSaveStructureCoords(estructuraId: number): Promise<void> {
  validationError.value = null;
  successBanner.value = null;
  const parsed = validateCoordinatePair(editLatitudRaw.value, editLongitudRaw.value);
  if (parsed.error) {
    validationError.value = parsed.error;
    return;
  }
  try {
    const updated = await operationsStore.actualizarCoordenadasEstructura(
      estructuraId,
      { latitud: parsed.latitud, longitud: parsed.longitud },
      coordsKey.value,
    );
    rotateCoordsKey();
    cancelEditStructureCoords();
    successBanner.value = updated.latitud
      ? `Coordenadas actualizadas para "${updated.nombre}" (${updated.latitud}, ${updated.longitud}).`
      : `Coordenadas limpiadas para "${updated.nombre}".`;
  } catch {
    // Error preservado en operationsStore.errorMessage
  }
}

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

  const coords = validateCoordinatePair(latitudRaw.value, longitudRaw.value);
  if (coords.error) {
    validationError.value = coords.error;
    return;
  }

  try {
    const payload =
      coords.latitud !== null && coords.longitud !== null
        ? {
            nombre: nombre.value.trim(),
            tipo: tipo.value,
            identificadores: cleanIdentificadores,
            latitud: coords.latitud,
            longitud: coords.longitud,
          }
        : {
            nombre: nombre.value.trim(),
            tipo: tipo.value,
            identificadores: cleanIdentificadores,
          };
    const res = await operationsStore.generarEstructura(payload, currentKey.value);
    rotateKey();
    nombre.value = '';
    identificadoresRaw.value = '';
    latitudRaw.value = '';
    longitudRaw.value = '';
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

async function handleDownloadUnitsTemplate(): Promise<void> {
  unitsCsvError.value = null;
  try {
    await operationsStore.descargarPlantillaUnidadesCsv();
  } catch {
    unitsCsvError.value =
      operationsStore.errorMessage || 'No se pudo descargar la plantilla CSV de unidades.';
  }
}

async function handleUnitsCsvFileChange(event: Event): Promise<void> {
  unitsCsvError.value = null;
  unitsCsvResult.value = null;
  const input = event.target as HTMLInputElement | null;
  const selected = input?.files?.[0] ?? null;
  if (!selected) {
    unitsCsvFile.value = null;
    unitsCsvPreview.value = null;
    return;
  }
  if (selected.size > MAX_CSV_BYTES) {
    unitsCsvFile.value = null;
    unitsCsvPreview.value = null;
    unitsCsvError.value = 'El archivo CSV supera el límite permitido de 2 MB.';
    return;
  }
  unitsCsvFile.value = selected;
  const rawText = await selected.text();
  unitsCsvPreview.value = parseCsvPreview(rawText, 5);
}

async function handleImportUnitsCsv(): Promise<void> {
  unitsCsvError.value = null;
  successBanner.value = null;
  if (!unitsCsvFile.value) {
    unitsCsvError.value = 'Seleccione un archivo CSV de unidades antes de importar.';
    return;
  }
  try {
    const res = await operationsStore.importarUnidadesCsv(
      unitsCsvFile.value,
      unitsCsvActualizarExistentes.value,
      csvUnitsKey.value,
    );
    rotateCsvUnitsKey();
    unitsCsvResult.value = res;
    successBanner.value = `Importación CSV completada: ${res.creados} creada(s), ${res.actualizados} actualizada(s), ${res.omitidos} omitida(s), ${res.errores} error(es).`;
  } catch {
    unitsCsvError.value =
      operationsStore.errorMessage || 'No se pudo importar el archivo CSV de unidades.';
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
            <option value="TORRE">Torre / Edificio</option>
            <option value="BLOQUE">Bloque</option>
            <option value="MANZANA">Manzana</option>
            <option value="CALLE">Calle</option>
          </select>
        </div>
      </div>

      <div class="admin-structure__grid">
        <div class="admin-structure__field">
          <label for="input-est-latitud" class="admin-structure__label">
            Latitud (opcional, clic en mapa)
          </label>
          <input
            id="input-est-latitud"
            v-model="latitudRaw"
            type="text"
            inputmode="decimal"
            class="admin-structure__input"
            placeholder="Ej. 10.480600"
          />
        </div>

        <div class="admin-structure__field">
          <label for="input-est-longitud" class="admin-structure__label">
            Longitud (opcional, clic en mapa)
          </label>
          <input
            id="input-est-longitud"
            v-model="longitudRaw"
            type="text"
            inputmode="decimal"
            class="admin-structure__input"
            placeholder="Ej. -66.903600"
          />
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

    <section
      id="estructuras-mapa-section"
      class="admin-structure__map-section"
      aria-label="Mapa geográfico y estructuras registradas"
    >
      <StructureLocationMap
        :estructuras="operationsStore.data.estructuras"
        :selected-latitud="editingEstructuraId !== null ? editLatitudRaw : latitudRaw"
        :selected-longitud="editingEstructuraId !== null ? editLongitudRaw : longitudRaw"
        :active-estructura-id="editingEstructuraId"
        @select-coordinates="handleMapSelectCoordinates"
        @select-structure="startEditStructureCoords"
      />

      <div v-if="operationsStore.data.estructuras.length > 0" class="admin-structure__list-wrap">
        <h2 class="admin-structure__section-title">
          Estructuras Registradas ({{ operationsStore.data.estructuras.length }})
        </h2>
        <ul id="estructuras-list" class="admin-structure__complement-list">
          <li
            v-for="est in operationsStore.data.estructuras"
            :key="est.id"
            class="admin-structure__complement-row"
          >
            <div class="admin-structure__complement-info">
              <strong>{{ est.nombre }}</strong> · {{ formatEstructuraTipo(est.tipo) }} ·
              {{ est.total_unidades }} unidad(es) ·
              <span v-if="est.latitud && est.longitud" class="tabular-num">
                GPS: {{ est.latitud }}, {{ est.longitud }}
              </span>
              <span v-else>Sin coordenadas</span>
            </div>

            <div v-if="editingEstructuraId === est.id" class="admin-structure__inline-edit">
              <label for="input-edit-est-lat" class="sr-only">Latitud estructura</label>
              <input
                id="input-edit-est-lat"
                v-model="editLatitudRaw"
                type="text"
                inputmode="decimal"
                placeholder="Latitud"
                class="admin-structure__input"
              />
              <label for="input-edit-est-lng" class="sr-only">Longitud estructura</label>
              <input
                id="input-edit-est-lng"
                v-model="editLongitudRaw"
                type="text"
                inputmode="decimal"
                placeholder="Longitud"
                class="admin-structure__input"
              />
              <button
                :id="`btn-save-est-coords-${est.id}`"
                type="button"
                class="admin-structure__btn-small"
                @click="handleSaveStructureCoords(est.id)"
              >
                Guardar GPS
              </button>
              <button
                type="button"
                class="admin-structure__btn-small"
                @click="cancelEditStructureCoords"
              >
                Cancelar
              </button>
            </div>

            <div v-else class="admin-structure__inline-actions">
              <button
                :id="`btn-edit-est-coords-${est.id}`"
                type="button"
                class="admin-structure__btn-small"
                @click="startEditStructureCoords(est)"
              >
                Ubicar en mapa
              </button>
            </div>
          </li>
        </ul>
      </div>
    </section>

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

    <div
      v-if="!complementsEnabled"
      id="complementos-disabled-banner"
      class="admin-structure__alert admin-structure__alert--warning"
      role="status"
    >
      El módulo de Estacionamientos y Maleteros está deshabilitado por el administrador del
      condominio. Los registros históricos se conservan intactos en base de datos.
    </div>

    <section
      v-if="complementsEnabled"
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

    <section
      id="estructura-csv-section"
      class="admin-structure__form"
      aria-labelledby="estructura-csv-heading"
    >
      <div class="admin-structure__csv-header">
        <div>
          <h2 id="estructura-csv-heading" class="admin-structure__section-title">
            Importar Unidades y Complementos desde CSV
          </h2>
          <p class="admin-structure__subtitle">
            Cargue estructuras, unidades habitacionales, múltiples estacionamientos (separados por
            <code>|</code>) y maletero opcional (máx. 2 MB y 1.000 filas).
          </p>
        </div>
        <button
          id="btn-download-unidades-plantilla"
          type="button"
          class="admin-structure__btn-secondary"
          @click="handleDownloadUnitsTemplate"
        >
          Descargar Plantilla CSV
        </button>
      </div>

      <div
        v-if="!complementsEnabled"
        id="csv-complementos-disabled-warning"
        class="admin-structure__alert admin-structure__alert--warning"
        role="status"
      >
        El módulo de Estacionamientos y Maleteros está deshabilitado: el CSV importará estructuras y
        unidades, pero omitirá las columnas de estacionamientos y maleteros.
      </div>

      <div
        v-if="unitsCsvError"
        id="csv-unidades-error"
        class="admin-structure__alert admin-structure__alert--danger"
        role="alert"
      >
        {{ unitsCsvError }}
      </div>

      <div class="admin-structure__grid">
        <div class="admin-structure__field">
          <label for="input-csv-unidades" class="admin-structure__label">
            Archivo CSV de unidades
          </label>
          <input
            id="input-csv-unidades"
            type="file"
            accept=".csv,text/csv"
            class="admin-structure__input"
            @change="handleUnitsCsvFileChange"
          />
        </div>

        <label for="switch-csv-actualizar-existentes" class="admin-structure__checkbox">
          <input
            id="switch-csv-actualizar-existentes"
            v-model="unitsCsvActualizarExistentes"
            type="checkbox"
          />
          <span>Actualizar unidades existentes (si se desmarca, se omiten)</span>
        </label>
      </div>

      <div>
        <button
          id="btn-submit-csv-unidades"
          type="button"
          class="admin-structure__submit"
          :disabled="operationsStore.isLoading || !unitsCsvFile"
          @click="handleImportUnitsCsv"
        >
          Importar Unidades CSV
        </button>
      </div>

      <div v-if="unitsCsvPreview && unitsCsvPreview.headers.length > 0" id="csv-unidades-preview">
        <p class="admin-structure__subtitle">
          Vista previa ({{ unitsCsvPreview.rows.length }} de
          {{ unitsCsvPreview.totalDataRows }} fila(s), separador "{{ unitsCsvPreview.delimiter }}"):
        </p>
        <div class="admin-structure__table-wrap">
          <table class="admin-structure__table">
            <thead>
              <tr>
                <th
                  v-for="(header, idx) in unitsCsvPreview.headers"
                  :key="`unh-${idx}`"
                  scope="col"
                >
                  {{ header }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, rIdx) in unitsCsvPreview.rows" :key="`unr-${rIdx}`">
                <td v-for="(cell, cIdx) in row" :key="`unc-${rIdx}-${cIdx}`">{{ cell }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div v-if="unitsCsvResult" id="csv-unidades-results" class="admin-structure__csv-results">
        <p class="admin-structure__subtitle">
          Resumen: <strong>{{ unitsCsvResult.creados }}</strong> creada(s) ·
          <strong>{{ unitsCsvResult.actualizados }}</strong> actualizada(s) ·
          <strong>{{ unitsCsvResult.omitidos }}</strong> omitida(s) ·
          <strong>{{ unitsCsvResult.errores }}</strong> error(es) · Estacionamientos:
          <strong>{{ unitsCsvResult.estacionamientos_creados }}</strong> · Maleteros:
          <strong>{{ unitsCsvResult.maleteros_creados }}</strong>
        </p>
        <div class="admin-structure__table-wrap">
          <table class="admin-structure__table">
            <thead>
              <tr>
                <th scope="col">Fila</th>
                <th scope="col">Unidad</th>
                <th scope="col">Estado</th>
                <th scope="col">Detalle</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in unitsCsvResult.resultados" :key="`res-un-${item.fila}`">
                <td class="tabular-num">{{ item.fila }}</td>
                <td>{{ item.identificador }}</td>
                <td>
                  <span
                    class="admin-structure__badge"
                    :class="
                      item.estado === 'ERROR'
                        ? 'admin-structure__badge--danger'
                        : 'admin-structure__badge--ok'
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
    </section>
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
.admin-structure__btn-small,
.admin-structure__btn-danger {
  min-block-size: 2.75rem;
  padding: 0.45rem 0.85rem;
  border-radius: var(--radius-sm);
  font-size: 0.825rem;
  font-weight: 700;
  cursor: pointer;
}

.admin-structure__btn-secondary,
.admin-structure__btn-small {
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

.admin-structure__csv-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.75rem;
}

.admin-structure__checkbox {
  min-block-size: 2.75rem;
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--text-primary);
}

.admin-structure__table-wrap {
  overflow-x: auto;
}

.admin-structure__table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.825rem;
}

.admin-structure__table th,
.admin-structure__table td {
  padding: 0.45rem 0.65rem;
  border-bottom: 1px solid var(--border-subtle);
  text-align: left;
  color: var(--text-primary);
}

.admin-structure__table th {
  background-color: var(--surface-subtle);
  font-weight: 700;
}

.admin-structure__csv-results {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.admin-structure__badge {
  display: inline-block;
  padding: 0.15rem 0.5rem;
  border-radius: var(--radius-pill);
  font-size: 0.75rem;
  font-weight: 700;
}

.admin-structure__badge--ok {
  background-color: var(--status-ok-bg);
  color: var(--status-ok-text);
}

.admin-structure__badge--danger {
  background-color: var(--status-danger-bg);
  color: var(--status-danger-text);
}

.admin-structure__submit:disabled {
  opacity: 0.6;
  cursor: not-allowed;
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
