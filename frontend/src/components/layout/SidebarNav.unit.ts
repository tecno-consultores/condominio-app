import { describe, expect, it } from 'vitest';
import { mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { useAuthStore } from '../../stores/authStore';
import SidebarNav from './SidebarNav.vue';

describe('SidebarNav.vue', () => {
  it('muestra nombre de usuario, rol, 3 grupos semánticos, iconos SVG, enlaces RBAC filtrados y emite navigate/logout', async () => {
    const wrapper = mount(SidebarNav, {
      props: {
        userName: 'María Gómez',
        role: 'TESORERO',
        currentPath: '/dashboard',
      },
    });

    expect(wrapper.text()).toContain('María Gómez');
    expect(wrapper.text()).toContain('TESORERO');
    expect(wrapper.text()).toContain('Mi Hogar y Finanzas');
    expect(wrapper.text()).toContain('Comunidad y Gobernanza');
    expect(wrapper.text()).toContain('Operaciones y Junta Directiva');
    expect(wrapper.find('#btn-sidebar-theme-toggle').exists()).toBe(true);
    expect(wrapper.findAll('button.sidebar__link svg').length).toBeGreaterThan(0);

    expect(wrapper.find('#side-dashboard').attributes('aria-current')).toBe('page');
    expect(wrapper.find('#side-revision-pagos').exists()).toBe(true);
    expect(wrapper.find('#side-cierre-mensual').exists()).toBe(true);
    expect(wrapper.find('#side-facturacion').exists()).toBe(true);
    expect(wrapper.find('#side-estructura').exists()).toBe(false);
    expect(wrapper.find('#side-junta').exists()).toBe(false);
    expect(wrapper.find('#side-garita-qr').exists()).toBe(false);

    await wrapper.find('#side-pagar').trigger('click');
    expect(wrapper.emitted('navigate')?.[0]).toEqual(['/finanzas/reportar-pago']);

    await wrapper.find('#btn-sidebar-logout').trigger('click');
    expect(wrapper.emitted('logout')).toBeTruthy();

    setActivePinia(createPinia());
    const authStore = useAuthStore();
    authStore.setProfileForTesting({
      id: 1,
      nombre: 'Presidencia',
      cedula: 'V-1',
      correo: 'pres@test.com',
      telefono: '0414',
      es_activo: true,
      rol: 'PRESIDENTE',
    });

    const fallbackWrapper = mount(SidebarNav, {
      props: {
        userName: 'Presidencia',
        role: null,
        currentPath: '/admin/junta',
      },
    });
    expect(fallbackWrapper.text()).toContain('PRESIDENTE');
    expect(fallbackWrapper.find('#side-junta').exists()).toBe(true);
    expect(fallbackWrapper.find('#side-garita-qr').exists()).toBe(true);
  });

  it('renderiza #desktop-unit-selector para 0, 1 y N unidades y emite change-unit', async () => {
    const emptyWrapper = mount(SidebarNav, {
      props: {
        userName: 'Conserje',
        role: 'CONSERJE',
        currentPath: '/dashboard',
        occupiedUnits: [{ id: 1, identificador: 'A-101', tipo: 'INQUILINO', alicuota: '10.0000' }],
        activeUnitId: 1,
      },
    });
    const singleSelect = emptyWrapper.find('#desktop-unit-selector');
    expect(singleSelect.findAll('option').length).toBeLessThanOrEqual(1);
    expect((singleSelect.element as HTMLSelectElement).disabled).toBe(true);

    const multiWrapper = mount(SidebarNav, {
      props: {
        userName: 'Ana',
        role: 'PROPIETARIO',
        currentPath: '/dashboard',
        occupiedUnits: [
          { id: 1, identificador: 'A-101', tipo: 'PROPIETARIO', alicuota: '10.0000' },
          { id: 2, identificador: 'A-102', tipo: 'PROPIETARIO', alicuota: '10.0000' },
        ],
        activeUnitId: 1,
        switchingUnit: false,
      },
    });
    const multiSelect = multiWrapper.find('#desktop-unit-selector');
    const desktopLabel = multiWrapper.find('label[for="desktop-unit-selector"]');
    expect(desktopLabel.text()).toBe('Inmueble activo');
    expect(desktopLabel.text()).not.toMatch(/unidad/i);
    expect(multiSelect.attributes('id')).toBe('desktop-unit-selector');
    expect(multiSelect.attributes('data-testid')).toBe('unit-selector');
    expect(multiSelect.attributes('aria-label')).toBe('Inmueble activo');
    expect(multiSelect.attributes('aria-label')).not.toMatch(/unidad/i);
    expect(multiSelect.findAll('option')).toHaveLength(2);
    await multiSelect.setValue('2');
    expect(multiWrapper.emitted('change-unit')?.[0]).toEqual([2]);

    // Si la unidad activa no cambió, el select revierte a '1'
    expect((multiSelect.element as HTMLSelectElement).value).toBe('1');
    // Seleccionar la misma unidad no vuelve a emitir
    await multiSelect.setValue('1');
    expect(multiWrapper.emitted('change-unit')).toHaveLength(1);

    // Con switchingUnit=false -> true -> false sincroniza select
    await multiWrapper.setProps({ switchingUnit: true });
    await multiWrapper.setProps({ switchingUnit: false, activeUnitId: 2 });
    expect((multiSelect.element as HTMLSelectElement).value).toBe('2');
  });
});
