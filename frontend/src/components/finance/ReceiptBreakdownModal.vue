<script setup lang="ts">
import { ref } from 'vue';
import { useTopLayerDialog } from '../../composables/useTopLayerDialog';
import type { ReciboDesgloseDTO } from '../../stores/financeStore';

const props = withDefaults(
  defineProps<{
    open: boolean;
    desglose: ReciboDesgloseDTO | null;
    pdfLoading?: boolean;
    pdfFeedback?: string | null;
    pdfError?: string | null;
  }>(),
  {
    pdfLoading: false,
    pdfFeedback: null,
    pdfError: null,
  },
);

const emit = defineEmits<{
  (e: 'close'): void;
  (e: 'download-pdf', reciboId: number): void;
  (e: 'resend-pdf', reciboId: number): void;
}>();

const dialogRef = ref<HTMLDialogElement | null>(null);

const { dialogProps, onPointerDown, onPointerUp, onBackdropClick } = useTopLayerDialog({
  dialogRef,
  isOpen: () => Boolean(props.open && props.desglose),
  onClose: () => emit('close'),
  unmountsWhenClosed: true,
});
</script>

<template>
  <dialog
    v-if="open && desglose"
    id="modal-recibo-desglose"
    ref="dialogRef"
    v-bind="dialogProps"
    class="breakdown-modal top-layer-dialog"
    aria-labelledby="breakdown-modal-title"
    @close="emit('close')"
    @pointerdown="onPointerDown"
    @pointerup="onPointerUp"
    @click="onBackdropClick"
  >
    <div class="breakdown-modal__card">
      <header class="breakdown-modal__header">
        <div>
          <h2 id="breakdown-modal-title" class="breakdown-modal__title">
            Desglose del Recibo — {{ desglose.identificador_unidad }}
          </h2>
          <p class="breakdown-modal__meta">
            Periodo: <strong>{{ desglose.periodo }}</strong> · Alícuota:
            <strong class="tabular-num">{{ desglose.alicuota_aplicada }}%</strong>
          </p>
        </div>
        <span class="breakdown-modal__badge">{{ desglose.estado }}</span>
      </header>

      <ul id="breakdown-items-list" class="breakdown-modal__list" aria-label="Conceptos del recibo">
        <li
          v-for="item in desglose.items"
          :key="item.id"
          class="breakdown-modal__item"
          :class="{ 'breakdown-modal__item--credit': item.tipo_item === 'ABONO_CREDITO_PREVIO' }"
        >
          <div class="breakdown-modal__item-info">
            <span class="breakdown-modal__item-type">{{ item.tipo_item }}</span>
            <span class="breakdown-modal__item-desc">{{ item.descripcion }}</span>
          </div>
          <strong class="breakdown-modal__item-amount tabular-num">
            ${{ item.monto_usd }} USD
          </strong>
        </li>
      </ul>

      <section
        v-if="(desglose.estacionamientos?.length ?? 0) > 0 || (desglose.maleteros?.length ?? 0) > 0"
        id="breakdown-complements"
        class="breakdown-modal__complements"
        aria-label="Estacionamientos y maleteros vinculados"
      >
        <h3 class="breakdown-modal__complements-title">Complementos vinculados a la unidad</h3>
        <ul class="breakdown-modal__complements-list">
          <li
            v-for="est in desglose.estacionamientos ?? []"
            :key="`est-${est.id}`"
            class="breakdown-modal__complement-row"
          >
            <span>
              Estacionamiento <strong>{{ est.codigo }}</strong> · {{ est.ubicacion }}
              <span v-if="est.tipo">({{ est.tipo }})</span>
            </span>
            <strong class="tabular-num">
              <template v-if="est.tarifa_fija_usd">${{ est.tarifa_fija_usd }} USD</template>
              <template v-else>{{ est.alicuota_adicional }}%</template>
            </strong>
          </li>
          <li
            v-for="mal in desglose.maleteros ?? []"
            :key="`mal-${mal.id}`"
            class="breakdown-modal__complement-row"
          >
            <span>
              Maletero <strong>{{ mal.codigo }}</strong> · {{ mal.ubicacion }}
            </span>
            <strong class="tabular-num">
              <template v-if="mal.tarifa_fija_usd">${{ mal.tarifa_fija_usd }} USD</template>
              <template v-else>{{ mal.alicuota_adicional }}%</template>
            </strong>
          </li>
        </ul>
      </section>

      <footer class="breakdown-modal__summary">
        <div class="breakdown-modal__row">
          <span>Total Recibo:</span>
          <strong class="tabular-num">${{ desglose.monto_usd }} USD</strong>
        </div>
        <div class="breakdown-modal__row">
          <span>Crédito Descontado:</span>
          <strong class="tabular-num">-${{ desglose.credito_descontado_usd }} USD</strong>
        </div>
        <div class="breakdown-modal__row">
          <span>Saldo Pendiente:</span>
          <strong id="breakdown-saldo-pendiente" class="tabular-num">
            ${{ desglose.saldo_pendiente_usd }} USD
          </strong>
        </div>

        <p
          v-if="pdfFeedback"
          id="pdf-action-feedback"
          role="status"
          class="breakdown-modal__feedback"
        >
          {{ pdfFeedback }}
        </p>
        <p v-if="pdfError" id="modal-pdf-error" role="alert" class="breakdown-modal__error">
          {{ pdfError }}
        </p>

        <div class="breakdown-modal__actions">
          <button
            id="btn-descargar-recibo-pdf"
            type="button"
            class="breakdown-modal__action"
            :disabled="pdfLoading"
            @click="emit('download-pdf', desglose.recibo_id)"
          >
            Descargar PDF
          </button>
          <button
            id="btn-reenviar-recibo-pdf"
            type="button"
            class="breakdown-modal__action"
            :disabled="pdfLoading"
            @click="emit('resend-pdf', desglose.recibo_id)"
          >
            Reenviar PDF por Correo
          </button>
          <button
            id="btn-close-desglose"
            type="button"
            autofocus
            class="breakdown-modal__close"
            @click="emit('close')"
          >
            Cerrar Desglose
          </button>
        </div>
      </footer>
    </div>
  </dialog>
</template>

<style scoped>
.breakdown-modal[open] {
  padding: 0;
  border: none;
  background: transparent;
  inline-size: min(100% - 1.5rem, 34rem);
  max-block-size: min(85dvh, 40rem);
  overscroll-behavior: contain;
}

.breakdown-modal__card {
  inline-size: 100%;
  max-block-size: min(85dvh, 40rem);
  overflow-y: auto;
  overscroll-behavior: contain;
  background-color: var(--surface-elevated);
  color: var(--text-primary);
  border-radius: var(--radius-lg);
  padding: clamp(1rem, 3cqi, 1.5rem);
  border: 1px solid var(--border-subtle);
  box-shadow: var(--shadow-modal);
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.breakdown-modal__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.75rem;
}

.breakdown-modal__title {
  margin: 0;
  font-size: clamp(1rem, 2.5cqi, 1.15rem);
  font-weight: 800;
  color: var(--text-primary);
  text-wrap: balance;
}

.breakdown-modal__meta {
  margin: 0.25rem 0 0;
  font-size: 0.825rem;
  color: var(--text-secondary);
}

.breakdown-modal__badge {
  font-size: 0.725rem;
  font-weight: 700;
  padding: 0.25rem 0.6rem;
  border-radius: var(--radius-pill);
  background-color: var(--brand-tint);
  color: var(--brand-accent);
}

.breakdown-modal__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.breakdown-modal__item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  padding: 0.65rem 0.75rem;
  border-radius: var(--radius-sm);
  background-color: var(--surface-subtle);
  border: 1px solid var(--border-subtle);
}

.breakdown-modal__item--credit {
  background-color: var(--status-ok-bg);
  border-color: var(--status-ok-border);
  color: var(--status-ok-text);
}

.breakdown-modal__item-info {
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
}

.breakdown-modal__item-type {
  font-size: 0.7rem;
  font-weight: 700;
  color: var(--text-secondary);
}

.breakdown-modal__item-desc {
  font-size: 0.85rem;
  color: var(--text-primary);
}

.breakdown-modal__item-amount {
  font-size: 0.875rem;
  color: var(--text-primary);
}

.breakdown-modal__complements {
  border-top: 1px dashed var(--border-subtle);
  padding-top: 0.65rem;
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
}

.breakdown-modal__complements-title {
  margin: 0;
  font-size: 0.78rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--text-secondary);
}

.breakdown-modal__complements-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}

.breakdown-modal__complement-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  padding: 0.45rem 0.65rem;
  border-radius: var(--radius-sm);
  background-color: var(--surface-subtle);
  border: 1px solid var(--border-subtle);
  font-size: 0.82rem;
  color: var(--text-primary);
}

.breakdown-modal__summary {
  border-top: 1px solid var(--border-subtle);
  padding-top: 0.75rem;
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
}

.breakdown-modal__row {
  display: flex;
  justify-content: space-between;
  font-size: 0.875rem;
  color: var(--text-secondary);
}

.breakdown-modal__feedback {
  margin: 0.35rem 0 0;
  padding: 0.5rem 0.75rem;
  border-radius: var(--radius-sm);
  background-color: var(--status-ok-bg);
  border: 1px solid var(--status-ok-border);
  color: var(--status-ok-text);
  font-size: 0.825rem;
  font-weight: 600;
}

.breakdown-modal__error {
  margin: 0.35rem 0 0;
  padding: 0.5rem 0.75rem;
  border-radius: var(--radius-sm);
  background-color: var(--status-danger-bg);
  border: 1px solid var(--status-danger-border);
  color: var(--status-danger-text);
  font-size: 0.825rem;
  font-weight: 600;
}

.breakdown-modal__actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 0.5rem;
  margin-top: 0.5rem;
}

.breakdown-modal__action {
  min-block-size: 2.75rem;
  padding: 0.55rem 0.9rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-control);
  background-color: var(--surface-card);
  color: var(--text-primary);
  font-weight: 700;
  cursor: pointer;
}

.breakdown-modal__close {
  min-block-size: 2.75rem;
  padding: 0.55rem 1rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--brand-600);
  background-color: var(--brand-600);
  color: var(--text-on-accent);
  font-weight: 700;
  cursor: pointer;
}

.tabular-num {
  font-variant-numeric: tabular-nums;
}

@media (max-width: 639px) {
  .breakdown-modal[open] {
    margin: auto 0 0 0;
    inline-size: 100%;
    max-inline-size: 100%;
    max-block-size: 88dvh;
    border-radius: var(--radius-lg) var(--radius-lg) 0 0;
  }

  .breakdown-modal__card {
    border-radius: var(--radius-lg) var(--radius-lg) 0 0;
    max-block-size: 88dvh;
  }
}
</style>
