<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Condominio App Contributors -->

<script setup lang="ts">
import { computed } from 'vue';

const props = defineProps<{
  version?: string;
  license?: string;
}>();

const resolvedVersion = computed<string>(() => {
  const explicit = props.version?.trim();
  if (explicit) {
    return explicit;
  }
  return typeof __APP_VERSION__ === 'string' && __APP_VERSION__.trim() ? __APP_VERSION__ : '1.3.0';
});

const resolvedLicense = computed<string>(() => {
  const explicit = props.license?.trim();
  if (explicit) {
    return explicit;
  }
  return typeof __APP_LICENSE__ === 'string' && __APP_LICENSE__.trim() ? __APP_LICENSE__ : 'MIT';
});
</script>

<template>
  <footer id="app-inflow-footer" class="app-footer">
    <p class="app-footer__text">
      Elaborado por Tecno Consultores 2023 C.A. · Condominio App v{{ resolvedVersion }} · Licencia
      {{ resolvedLicense }}
    </p>
  </footer>
</template>

<style scoped>
.app-footer {
  margin-top: auto;
  padding: 1rem;
  border-top: 1px solid var(--border-subtle, #e2e8f0);
  background-color: var(--surface-canvas, transparent);
  color: var(--text-secondary, #475569);
  font-size: 0.75rem;
  text-align: center;
}

.app-footer__text {
  margin: 0;
}
</style>
