// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import type { EstructuraResumenDTO } from '../../stores/operationsStore';

type ClickHandler = (ev: { latlng: { lat: number; lng: number } }) => void;

const leafletMockState = {
  shouldThrow: false,
  mapClickHandler: null as ClickHandler | null,
  markerClickHandlers: [] as Array<() => void>,
  removeSpy: vi.fn(),
  setViewSpy: vi.fn(),
  fitBoundsSpy: vi.fn(),
  clearLayersSpy: vi.fn(),
  setLatLngSpy: vi.fn(),
  draftRemoveSpy: vi.fn(),
  tileLayerSpy: vi.fn(),
};

vi.mock('leaflet/dist/leaflet.css', () => ({}));

vi.mock('leaflet', () => ({
  map: vi.fn(() => {
    if (leafletMockState.shouldThrow) {
      throw new Error('Leaflet canvas error');
    }
    return {
      on: vi.fn((event: string, cb: ClickHandler) => {
        if (event === 'click') {
          leafletMockState.mapClickHandler = cb;
        }
      }),
      remove: leafletMockState.removeSpy,
      setView: leafletMockState.setViewSpy,
      fitBounds: leafletMockState.fitBoundsSpy,
    };
  }),
  tileLayer: vi.fn((url: string, opts: unknown) => {
    leafletMockState.tileLayerSpy(url, opts);
    return { addTo: vi.fn() };
  }),
  layerGroup: vi.fn(() => ({
    addTo: vi.fn().mockReturnThis(),
    clearLayers: leafletMockState.clearLayersSpy,
  })),
  circleMarker: vi.fn(() => {
    const marker = {
      addTo: vi.fn().mockReturnThis(),
      bindPopup: vi.fn().mockReturnThis(),
      on: vi.fn((event: string, cb: () => void) => {
        if (event === 'click') {
          leafletMockState.markerClickHandlers.push(cb);
        }
        return marker;
      }),
      setLatLng: leafletMockState.setLatLngSpy,
      remove: leafletMockState.draftRemoveSpy,
    };
    return marker;
  }),
  latLngBounds: vi.fn((pts: unknown) => pts),
}));

import StructureLocationMap from './StructureLocationMap.vue';

const SAMPLE_ESTRUCTURAS: EstructuraResumenDTO[] = [
  {
    id: 1,
    nombre: 'Torre Norte',
    tipo: 'TORRE',
    latitud: '10.480600',
    longitud: '-66.903600',
    total_unidades: 8,
  },
  {
    id: 2,
    nombre: 'Bloque Sur',
    tipo: 'BLOQUE',
    latitud: '10.482000',
    longitud: '-66.901000',
    total_unidades: 4,
  },
  {
    id: 3,
    nombre: 'Calle Este',
    tipo: 'CALLE',
    latitud: null,
    longitud: null,
    total_unidades: 2,
  },
];

describe('StructureLocationMap.vue (Leaflet + OpenStreetMap Lazy)', () => {
  beforeEach(() => {
    leafletMockState.shouldThrow = false;
    leafletMockState.mapClickHandler = null;
    leafletMockState.markerClickHandlers = [];
    leafletMockState.removeSpy.mockReset();
    leafletMockState.setViewSpy.mockReset();
    leafletMockState.fitBoundsSpy.mockReset();
    leafletMockState.clearLayersSpy.mockReset();
    leafletMockState.setLatLngSpy.mockReset();
    leafletMockState.draftRemoveSpy.mockReset();
    leafletMockState.tileLayerSpy.mockReset();
  });

  it('inicializa Leaflet con tiles OpenStreetMap, muestra marcadores y emite coordenadas al hacer clic', async () => {
    const wrapper = mount(StructureLocationMap, {
      props: {
        estructuras: [SAMPLE_ESTRUCTURAS[0]],
        selectedLatitud: '10.480600',
        selectedLongitud: '-66.903600',
        activeEstructuraId: 1,
      },
    });
    await flushPromises();

    expect(wrapper.find('#structure-leaflet-canvas').attributes('data-ready')).toBe('true');
    expect(leafletMockState.tileLayerSpy).toHaveBeenCalledWith(
      'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
      expect.objectContaining({ maxZoom: 19 }),
    );
    expect(leafletMockState.setViewSpy).toHaveBeenCalledWith([10.4806, -66.9036], 16);

    // Clic en el mapa emite coordenadas con 6 decimales
    leafletMockState.mapClickHandler?.({ latlng: { lat: 10.4912346, lng: -66.9123454 } });
    expect(wrapper.emitted('select-coordinates')?.[0]).toEqual([
      { latitud: '10.491235', longitud: '-66.912345' },
    ]);

    // Clic en marcador emite estructura seleccionada
    leafletMockState.markerClickHandlers[0]?.();
    expect(wrapper.emitted('select-structure')?.[0]).toEqual([SAMPLE_ESTRUCTURAS[0]]);

    // Actualizar props mueve draft marker y fitBounds con múltiples estructuras
    await wrapper.setProps({
      estructuras: SAMPLE_ESTRUCTURAS,
      selectedLatitud: '10.495000',
      selectedLongitud: '-66.915000',
      activeEstructuraId: null,
    });
    await flushPromises();
    expect(leafletMockState.setLatLngSpy).toHaveBeenCalledWith([10.495, -66.915]);
    expect(leafletMockState.fitBoundsSpy).toHaveBeenCalled();

    // Limpiar coordenadas remueve el marcador borrador
    await wrapper.setProps({ selectedLatitud: '', selectedLongitud: '' });
    await flushPromises();
    expect(leafletMockState.draftRemoveSpy).toHaveBeenCalled();

    wrapper.unmount();
    expect(leafletMockState.removeSpy).toHaveBeenCalledTimes(1);
  });

  it('muestra fallback accesible cuando falla la carga de Leaflet', async () => {
    leafletMockState.shouldThrow = true;
    const wrapper = mount(StructureLocationMap, {
      props: {
        estructuras: [],
        selectedLatitud: null,
        selectedLongitud: null,
      },
    });
    await flushPromises();

    expect(wrapper.find('#structure-map-fallback').exists()).toBe(true);
    expect(wrapper.find('#structure-map-fallback').text()).toContain('OpenStreetMap');
    wrapper.unmount();
  });
});
