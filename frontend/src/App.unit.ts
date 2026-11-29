// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import { h } from 'vue';
import { describe, expect, it } from 'vitest';
import { mount } from '@vue/test-utils';
import App from './App.vue';

const StubPage = () => h('div', { id: 'stub-router-view' }, 'Vista');

describe('App.vue', () => {
  it('monta el contenedor raíz con RouterView y el pie de página global in-flow', () => {
    const wrapper = mount(App, {
      global: {
        stubs: {
          RouterView: {
            render() {
              const defaultSlot = this.$slots.default;
              return defaultSlot ? defaultSlot({ Component: StubPage }) : null;
            },
          },
        },
      },
    });
    expect(wrapper.find('#condominio-root').exists()).toBe(true);
    expect(wrapper.find('#stub-router-view').text()).toBe('Vista');
    const footer = wrapper.find('#app-inflow-footer');
    expect(footer.exists()).toBe(true);
    expect(footer.text()).toContain('Elaborado por Tecno Consultores 2023 C.A.');
  });
});
