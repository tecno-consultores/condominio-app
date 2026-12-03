// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Condominio App Contributors

import { describe, expect, it } from 'vitest';
import { mount } from '@vue/test-utils';
import AppFooter from './AppFooter.vue';

describe('AppFooter.vue (In-Flow Global Footer Anti-JSDOM)', () => {
  it('renderiza el pie de página global con autoría Tecno Consultores, versión dinámica y licencia MIT', () => {
    const wrapper = mount(AppFooter, {
      props: { version: '2.1.0', license: 'MIT' },
    });
    const footer = wrapper.find('#app-inflow-footer');
    expect(footer.exists()).toBe(true);
    expect(footer.text()).toContain('Elaborado por Tecno Consultores 2023 C.A.');
    expect(footer.text()).toContain('Condominio App v2.1.0');
    expect(footer.text()).toContain('Licencia MIT');

    const defaultWrapper = mount(AppFooter);
    expect(defaultWrapper.text()).toContain('Elaborado por Tecno Consultores 2023 C.A.');
    expect(defaultWrapper.text()).toContain('Condominio App v1.3.1');
    expect(defaultWrapper.text()).toContain('Licencia MIT');
  });
});
