<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores) -->

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import type * as LeafletNS from 'leaflet';
import type { EstructuraResumenDTO } from '../../stores/operationsStore';

const DEFAULT_CENTER: [number, number] = [10.4806, -66.9036];
const DEFAULT_ZOOM = 13;

const props = defineProps<{
  estructuras: EstructuraResumenDTO[];
  selectedLatitud?: string | null;
  selectedLongitud?: string | null;
  activeEstructuraId?: number | null;
}>();

const emit = defineEmits<{
  (e: 'select-coordinates', coords: { latitud: string; longitud: string }): void;
  (e: 'select-structure', estructura: EstructuraResumenDTO): void;
}>();

const mapContainerRef = ref<HTMLDivElement | null>(null);
const mapReady = ref<boolean>(false);
const mapLoadError = ref<string | null>(null);

let leafletLib: typeof LeafletNS | null = null;
let mapInstance: LeafletNS.Map | null = null;
let draftMarker: LeafletNS.CircleMarker | null = null;
let structureLayerGroup: LeafletNS.LayerGroup | null = null;

function parseCoord(raw?: string | number | null): number | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  const cleaned = String(raw).trim();
  if (!cleaned) {
    return null;
  }
  const parsed = Number(cleaned);
  return Number.isFinite(parsed) ? parsed : null;
}

const structuresWithCoords = computed(() =>
  props.estructuras.filter((est) => {
    const lat = parseCoord(est.latitud);
    const lng = parseCoord(est.longitud);
    return lat !== null && lng !== null && lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180;
  }),
);

function formatEstructuraTipo(tipo: string): string {
  const labels: Record<string, string> = {
    TORRE: 'Torre / Edificio',
    BLOQUE: 'Bloque',
    MANZANA: 'Manzana',
    CALLE: 'Calle',
  };
  return labels[tipo] ?? tipo;
}

function buildPopupElement(est: EstructuraResumenDTO): HTMLElement {
  const wrapper = document.createElement('div');
  const title = document.createElement('strong');
  title.textContent = est.nombre;
  const meta = document.createElement('div');
  meta.textContent = `${formatEstructuraTipo(est.tipo)} · ${est.total_unidades} unidad(es)`;
  wrapper.appendChild(title);
  wrapper.appendChild(meta);
  return wrapper;
}

function syncDraftMarker(): void {
  if (!leafletLib || !mapInstance) {
    return;
  }
  const lat = parseCoord(props.selectedLatitud);
  const lng = parseCoord(props.selectedLongitud);
  const valid =
    lat !== null && lng !== null && lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180;
  if (!valid) {
    if (draftMarker) {
      draftMarker.remove();
      draftMarker = null;
    }
    return;
  }
  if (!draftMarker) {
    draftMarker = leafletLib
      .circleMarker([lat, lng], {
        radius: 9,
        color: '#0369a1',
        fillColor: '#0ea5e9',
        fillOpacity: 0.85,
        weight: 2,
      })
      .addTo(mapInstance);
  } else {
    draftMarker.setLatLng([lat, lng]);
  }
}

function syncStructureMarkers(): void {
  if (!leafletLib || !mapInstance || !structureLayerGroup) {
    return;
  }
  structureLayerGroup.clearLayers();
  const points: [number, number][] = [];
  for (const est of structuresWithCoords.value) {
    const lat = parseCoord(est.latitud) as number;
    const lng = parseCoord(est.longitud) as number;
    points.push([lat, lng]);
    const isActive = est.id === props.activeEstructuraId;
    const marker = leafletLib.circleMarker([lat, lng], {
      radius: isActive ? 10 : 7,
      color: isActive ? '#b45309' : '#166534',
      fillColor: isActive ? '#f59e0b' : '#22c55e',
      fillOpacity: 0.85,
      weight: 2,
    });
    marker.bindPopup(buildPopupElement(est));
    marker.on('click', () => {
      emit('select-structure', est);
    });
    marker.addTo(structureLayerGroup);
  }
  if (points.length === 1) {
    mapInstance.setView(points[0], 16);
  } else if (points.length > 1) {
    mapInstance.fitBounds(leafletLib.latLngBounds(points), { padding: [24, 24], maxZoom: 16 });
  }
}

onMounted(async () => {
  if (!mapContainerRef.value) {
    return;
  }
  try {
    const [L] = await Promise.all([import('leaflet'), import('leaflet/dist/leaflet.css')]);
    leafletLib = L;
    if (!mapContainerRef.value) {
      return;
    }
    const initLat = parseCoord(props.selectedLatitud);
    const initLng = parseCoord(props.selectedLongitud);
    const center: [number, number] =
      initLat !== null && initLng !== null ? [initLat, initLng] : DEFAULT_CENTER;

    mapInstance = L.map(mapContainerRef.value, {
      center,
      zoom: DEFAULT_ZOOM,
      scrollWheelZoom: false,
    });
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(mapInstance);
    structureLayerGroup = L.layerGroup().addTo(mapInstance);
    mapInstance.on('click', (ev: LeafletNS.LeafletMouseEvent) => {
      emit('select-coordinates', {
        latitud: ev.latlng.lat.toFixed(6),
        longitud: ev.latlng.lng.toFixed(6),
      });
    });
    mapReady.value = true;
    syncStructureMarkers();
    syncDraftMarker();
  } catch {
    mapLoadError.value =
      'No se pudo inicializar el mapa interactivo OpenStreetMap. Puede ingresar las coordenadas manualmente.';
  }
});

watch(
  () => [props.selectedLatitud, props.selectedLongitud],
  () => {
    syncDraftMarker();
  },
);

watch(
  () => [props.estructuras, props.activeEstructuraId],
  () => {
    syncStructureMarkers();
  },
  { deep: true },
);

onBeforeUnmount(() => {
  if (mapInstance) {
    mapInstance.remove();
    mapInstance = null;
  }
  draftMarker = null;
  structureLayerGroup = null;
});
</script>

<template>
  <div id="structure-location-map-card" class="map-card">
    <div class="map-card__header">
      <strong class="map-card__title">Mapa Interactivo de Estructuras (OpenStreetMap)</strong>
      <span class="map-card__meta">
        {{ structuresWithCoords.length }} / {{ estructuras.length }} georreferenciada(s)
      </span>
    </div>
    <p class="map-card__hint">
      Haga clic en cualquier punto del mapa para fijar las coordenadas (latitud y longitud) o pulse
      un marcador existente para editar su ubicación.
    </p>
    <div
      v-if="mapLoadError"
      id="structure-map-fallback"
      class="map-card__fallback"
      role="status"
      aria-live="polite"
    >
      {{ mapLoadError }}
    </div>
    <div
      v-else
      id="structure-leaflet-canvas"
      ref="mapContainerRef"
      class="map-card__canvas"
      role="region"
      aria-label="Mapa OpenStreetMap para ubicar estructuras del condominio"
      :data-ready="mapReady ? 'true' : 'false'"
    ></div>
  </div>
</template>

<style scoped>
.map-card {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  padding: 1rem;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-subtle);
  background-color: var(--surface-card);
}

.map-card__header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}

.map-card__title {
  font-size: 0.95rem;
  color: var(--text-primary);
}

.map-card__meta {
  font-size: 0.8rem;
  font-weight: 700;
  padding: 0.15rem 0.6rem;
  border-radius: var(--radius-pill);
  background-color: var(--status-info-bg);
  color: var(--status-info-text);
}

.map-card__hint {
  margin: 0;
  font-size: 0.825rem;
  color: var(--text-secondary);
}

.map-card__canvas {
  width: 100%;
  block-size: 20rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  z-index: 1;
}

.map-card__fallback {
  padding: 1rem;
  border-radius: var(--radius-sm);
  background-color: var(--status-warn-bg);
  border: 1px solid var(--status-warn-border);
  color: var(--status-warn-text);
  font-size: 0.875rem;
}
</style>
