import { describe, expect, it } from 'vitest';
import { getVisibleNavigationSections, NAVIGATION_LINKS } from './navigationCatalog';

describe('Catálogo compartido de navegación RBAC (navigationCatalog.ts)', () => {
  it('filtra correctamente enlaces administrativos y operativos según rol', () => {
    const propSections = getVisibleNavigationSections('PROPIETARIO');
    const propIds = propSections.flatMap((s) => s.links.map((l) => l.id));
    expect(propIds).toContain('side-dashboard');
    expect(propIds).toContain('side-mi-cuenta');
    expect(propIds).toContain('side-consultas');
    expect(propIds).toContain('side-reservas');
    expect(propIds).toContain('side-pases-qr');
    expect(propIds).not.toContain('side-revision-pagos');
    expect(propIds).not.toContain('side-garita-qr');
    expect(propIds).not.toContain('side-junta');

    const presSections = getVisibleNavigationSections('PRESIDENTE');
    const presIds = presSections.flatMap((s) => s.links.map((l) => l.id));
    expect(presIds).toHaveLength(NAVIGATION_LINKS.length - 2);
    expect(presIds).not.toContain('side-diagnostico');
    expect(presIds).not.toContain('side-funciones');

    const adminSections = getVisibleNavigationSections('ADMINISTRADOR');
    const adminIds = adminSections.flatMap((s) => s.links.map((l) => l.id));
    expect(adminIds).toContain('side-diagnostico');
    expect(adminIds).toContain('side-funciones');
    expect(adminIds).toContain('side-estructura');
    expect(adminIds).toContain('side-usuarios');
    expect(adminIds).toContain('side-junta');

    const filteredSections = getVisibleNavigationSections('PROPIETARIO', {
      paqueteria_garita: false,
      incidencias: false,
      pases_visita_qr: false,
    });
    const filteredIds = filteredSections.flatMap((s) => s.links.map((l) => l.id));
    expect(filteredIds).not.toContain('side-paqueteria');
    expect(filteredIds).not.toContain('side-incidencias');
    expect(filteredIds).not.toContain('side-pases-qr');
    expect(filteredIds).toContain('side-dashboard');

    const anonSections = getVisibleNavigationSections(null);
    const anonIds = anonSections.flatMap((s) => s.links.map((l) => l.id));
    expect(anonIds).not.toContain('side-junta');
    expect(anonIds).not.toContain('side-diagnostico');
    expect(anonIds).not.toContain('side-funciones');
  });
});
