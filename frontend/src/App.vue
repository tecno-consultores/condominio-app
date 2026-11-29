<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (C) 2026 Condominio App Contributors -->

<script setup lang="ts">
import { RouterView } from 'vue-router';
import AppFooter from './components/layout/AppFooter.vue';
</script>

<template>
  <div id="condominio-root" class="condominio-root">
    <RouterView v-slot="{ Component }">
      <div v-if="Component" class="condominio-root__view">
        <component :is="Component" />
      </div>
      <AppFooter v-if="Component" />
    </RouterView>
  </div>
</template>

<style>
.condominio-root {
  display: flex;
  flex-direction: column;
  min-height: 100dvh;
  background-color: var(--surface-canvas);
  color: var(--text-primary);
}

.condominio-root__view {
  flex: 1 0 auto;
  display: flex;
  flex-direction: column;
}

@media (max-width: 767.98px) {
  .condominio-root:has(#mobile-bottom-nav) {
    padding-bottom: calc(5.5rem + env(safe-area-inset-bottom, 0px));
  }
}

@media (forced-colors: active) {
  button {
    border: 1px solid ButtonText;
  }

  dialog[open] {
    border: 2px solid CanvasText;
  }
}
</style>
