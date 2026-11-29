<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Condominio App Contributors -->

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';
import { getActivePinia } from 'pinia';
import { useAuthStore, type RolUsuario, type UnidadOcupadaResumen } from '../../stores/authStore';
import { useFeatureFlagsStore } from '../../stores/featureFlagsStore';
import { NAV_ICON_PATHS } from '../../utils/navIcons';
import { getVisibleNavigationSections } from '../../utils/navigationCatalog';
import ThemeToggleButton from './ThemeToggleButton.vue';

const props = defineProps<{
  userName: string;
  role: RolUsuario | null;
  currentPath: string;
  occupiedUnits?: UnidadOcupadaResumen[];
  activeUnitId?: number | null;
  switchingUnit?: boolean;
}>();

const emit = defineEmits<{
  (e: 'navigate', to: string): void;
  (e: 'logout'): void;
  (e: 'change-unit', unidadId: number): void;
}>();

const desktopSelectRef = ref<HTMLSelectElement | null>(null);

const effectiveRole = computed<RolUsuario | null>(() => {
  if (props.role) {
    return props.role;
  }
  const pinia = getActivePinia();
  return pinia ? useAuthStore(pinia).userRole : null;
});

const resolvedOccupiedUnits = computed<UnidadOcupadaResumen[]>(() => {
  if (props.occupiedUnits !== undefined) {
    return props.occupiedUnits;
  }
  const pinia = getActivePinia();
  return pinia ? useAuthStore(pinia).occupiedUnits : [];
});

const resolvedActiveUnitId = computed<number | null>(() => {
  if (props.activeUnitId !== undefined) {
    return props.activeUnitId;
  }
  const pinia = getActivePinia();
  return pinia ? useAuthStore(pinia).activeUnitId : null;
});

watch([resolvedActiveUnitId, () => props.switchingUnit], ([uid, switching]) => {
  if (!switching && desktopSelectRef.value) {
    desktopSelectRef.value.value = uid !== null ? String(uid) : '';
  }
});

async function handleUnitChange(event: Event): Promise<void> {
  const select = event.target as HTMLSelectElement;
  const nextId = Number(select.value);
  if (!Number.isInteger(nextId) || nextId <= 0 || nextId === resolvedActiveUnitId.value) {
    return;
  }
  emit('change-unit', nextId);
  await nextTick();
  if (!props.switchingUnit && resolvedActiveUnitId.value !== nextId) {
    select.value = resolvedActiveUnitId.value !== null ? String(resolvedActiveUnitId.value) : '';
  }
}

const visibleSections = computed(() => {
  const pinia = getActivePinia();
  const flags = pinia ? useFeatureFlagsStore(pinia).funciones : undefined;
  return getVisibleNavigationSections(effectiveRole.value, flags);
});
</script>

<template>
  <aside id="desktop-sidebar" class="sidebar" aria-label="Menú lateral de escritorio">
    <div class="sidebar__brand">
      <div>
        <strong class="sidebar__title">Condominio App</strong>
        <span class="sidebar__role-badge">{{ effectiveRole || 'RESIDENTE' }}</span>
      </div>
      <ThemeToggleButton button-id="btn-sidebar-theme-toggle" compact />
    </div>

    <p class="sidebar__user">{{ userName }}</p>

    <div class="sidebar__unit-box">
      <label for="desktop-unit-selector" class="sidebar__unit-label">Inmueble activo</label>
      <select
        id="desktop-unit-selector"
        ref="desktopSelectRef"
        data-testid="unit-selector"
        aria-label="Inmueble activo"
        class="sidebar__unit-select"
        :value="resolvedActiveUnitId !== null ? String(resolvedActiveUnitId) : ''"
        :disabled="switchingUnit || resolvedOccupiedUnits.length <= 1"
        @change="handleUnitChange"
      >
        <option v-if="resolvedOccupiedUnits.length === 0" value="">Sin unidad asignada</option>
        <option v-for="unit in resolvedOccupiedUnits" :key="unit.id" :value="String(unit.id)">
          {{ unit.identificador }}
        </option>
      </select>
    </div>

    <div class="sidebar__sections">
      <section
        v-for="section in visibleSections"
        :key="section.key"
        class="sidebar__section"
        :aria-label="section.title"
      >
        <h2 class="sidebar__section-title">{{ section.title }}</h2>
        <ul class="sidebar__list">
          <li v-for="link in section.links" :key="link.to">
            <button
              :id="link.id"
              type="button"
              class="sidebar__link"
              :class="{ 'sidebar__link--active': currentPath === link.to }"
              :aria-current="currentPath === link.to ? 'page' : undefined"
              @click="emit('navigate', link.to)"
            >
              <svg
                class="sidebar__icon"
                width="20"
                height="20"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.75"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path v-for="(pathD, idx) in NAV_ICON_PATHS[link.icon]" :key="idx" :d="pathD" />
              </svg>
              <span>{{ link.label }}</span>
            </button>
          </li>
        </ul>
      </section>
    </div>

    <button id="btn-sidebar-logout" type="button" class="sidebar__logout" @click="emit('logout')">
      Cerrar Sesión
    </button>
  </aside>
</template>

<style scoped>
.sidebar {
  display: none;
  width: 17rem;
  flex-shrink: 0;
  background-color: var(--surface-card);
  color: var(--text-primary);
  padding: 1.25rem 0.875rem;
  flex-direction: column;
  border-right: 1px solid var(--border-subtle);
}

.sidebar__brand {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  margin-bottom: 0.375rem;
}

.sidebar__title {
  display: block;
  font-size: 1.0625rem;
  color: var(--text-primary);
}

.sidebar__role-badge {
  display: inline-block;
  margin-top: 0.25rem;
  font-size: 0.7rem;
  padding: 0.125rem 0.5rem;
  border-radius: var(--radius-pill);
  background-color: var(--brand-tint);
  color: var(--brand-accent);
  font-weight: 700;
}

.sidebar__user {
  font-size: 0.875rem;
  color: var(--text-secondary);
  margin: 0 0 0.75rem;
}

.sidebar__unit-box {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  margin-bottom: 1rem;
}

.sidebar__unit-label {
  font-size: 0.7rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--text-tertiary);
}

.sidebar__unit-select {
  min-block-size: 2.75rem;
  padding: 0.45rem 0.65rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  background-color: var(--surface-subtle);
  color: var(--text-primary);
  font-size: 0.85rem;
  font-weight: 600;
}

.sidebar__sections {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  flex: 1;
  overflow-y: auto;
}

.sidebar__section-title {
  font-size: 0.7rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--text-tertiary);
  margin: 0 0 0.375rem 0.5rem;
}

.sidebar__list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.sidebar__link {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  width: 100%;
  text-align: left;
  padding: 0.5rem 0.75rem;
  min-block-size: 2.75rem;
  border-radius: var(--radius-sm);
  border: none;
  border-inline-start: 3px solid transparent;
  background: transparent;
  color: var(--text-secondary);
  font-size: 0.875rem;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 0.15s ease;
}

.sidebar__link:hover {
  background-color: var(--surface-subtle);
  color: var(--text-primary);
}

.sidebar__link--active {
  background-color: var(--brand-tint);
  border-inline-start-color: var(--brand-accent);
  color: var(--brand-accent);
  font-weight: 600;
}

.sidebar__icon {
  flex-shrink: 0;
}

.sidebar__logout {
  margin-top: 1rem;
  min-block-size: 2.75rem;
  padding: 0.625rem 0.75rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--status-danger-border);
  background: transparent;
  color: var(--status-danger-text);
  font-weight: 600;
  cursor: pointer;
}

.sidebar__logout:hover {
  background-color: var(--status-danger-bg);
}

@media (min-width: 768px) {
  .sidebar {
    display: flex;
  }
}
</style>
