<script setup lang="ts">
import type { ProductEditing } from '../../types/product'
const sku = defineModel<string>('sku', { required: true })
const name = defineModel<string>('name', { required: true })
const description = defineModel<string>('description', { required: true })
defineProps<{ saving: boolean; loading: boolean; editing: ProductEditing | null; createError: string }>()
const emit = defineEmits<{ submit: []; cancel: [] }>()
</script>

<template>
  <form id="create-product-form" class="create-form" :aria-busy="saving" @submit.prevent="emit('submit')">
    <fieldset :disabled="saving">
      <legend class="sr-only">产品基本信息</legend>
      <div class="form-grid">
        <label for="create-sku">
          <span>产品编号 <span class="required-note">必填</span></span>
          <input id="create-sku" v-model="sku" required maxlength="64" placeholder="例如 PD-002" />
        </label>
        <label for="create-name">
          <span>产品名称 <span class="required-note">必填</span></span>
          <input id="create-name" v-model="name" required maxlength="200" placeholder="请输入产品名称" />
        </label>
        <label for="create-description" class="full-width">
          <span>产品描述（可选）</span>
          <textarea
            id="create-description"
            v-model="description"
            maxlength="5000"
            rows="3"
            placeholder="简要描述产品用途或特点"
          ></textarea>
        </label>
      </div>
      <p v-if="createError" class="form-error" role="alert">{{ createError }}</p>
      <div class="dialog-actions">
        <button type="button" :disabled="saving" @click="emit('cancel')">取消</button>
        <button class="primary-button" type="submit" :disabled="saving || loading">
          {{ saving ? '正在保存…' : editing ? '保存修改' : '创建产品' }}
        </button>
      </div>
    </fieldset>
  </form>
</template>

<style scoped>
.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}
.full-width {
  grid-column: 1 / -1;
}
.required-note {
  font-size: 12px;
  color: var(--muted);
  font-weight: 400;
}
@media (max-width: 640px) {
  .form-grid {
    grid-template-columns: 1fr;
  }
}
</style>
