import { createApp } from 'vue';
import { createPinia } from 'pinia';
import './assets/tokens.css';
import App from './App.vue';
import { captureVueAppError, useDiagnosticsCollector } from './composables/useDiagnosticsCollector';
import { initThemeMode } from './composables/useThemeMode';
import { buildAppRouter } from './router';

initThemeMode();
useDiagnosticsCollector();

const app = createApp(App);
app.config.errorHandler = (err, _instance, info) => {
  captureVueAppError(err, info);
};
app.use(createPinia());
app.use(buildAppRouter());
app.mount('#app');
