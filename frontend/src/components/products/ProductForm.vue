<script setup lang="ts">
import type { ProductEditing } from '../../types/product'
const sku = defineModel<string>('sku', { required: true })
const name = defineModel<string>('name', { required: true })
const description = defineModel<string>('description', { required: true })
defineProps<{ saving: boolean; loading: boolean; editing: ProductEditing | null; createError: string }>()
const emit = defineEmits<{ submit: []; cancel: [] }>()
</script>

<template>
  <form id="create-product-form" class="create-form panel" :aria-busy="saving" @submit.prevent="emit('submit')">
    <h2>{{ editing ? '编辑产品' : '新增产品' }}</h2>
    <p class="form-hint">
      {{ editing ? '修改后点击保存；取消不会改变已保存的数据。' : '填写产品编号和名称，描述可留空。' }}
    </p>
    <p v-if="editing" class="editing-context">正在编辑：{{ editing.id }} · 基于版本 {{ editing.version }}</p>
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
      <div class="form-actions">
        <button type="button" :disabled="saving" @click="emit('cancel')">取消</button>
        <button class="primary-button" type="submit" :disabled="saving || loading">
          {{ saving ? '正在保存…' : editing ? '保存修改' : '创建产品' }}
        </button>
      </div>
    </fieldset>
  </form>
</template>

<style scoped>
.editing-context {
  margin: 0 0 20px;
  padding: 10px 12px;
  background: #eff6ff;
  color: #2459c4;
  border-radius: 8px;
  font-size: 13px;
  overflow-wrap: anywhere;
}
.primary-button {
  background: #2459c4;
  border-color: #2459c4;
  color: white;
}
.primary-button:hover:not(:disabled) {
  background: #1d49a4;
}
.form-hint {
  margin: -8px 0 20px;
  color: #526480;
  font-size: 14px;
}
.required-note {
  margin-left: 4px;
  color: #64748b;
  font-size: 12px;
  font-weight: 400;
}
.form-grid input:disabled,
.form-grid textarea:disabled {
  background: #f1f5f9;
  color: #64748b;
}
.create-form {
  padding: 20px;
  margin-bottom: 20px;
}
.create-form h2 {
  margin: 0 0 20px;
  font-size: 18px;
}
.create-form fieldset {
  border: 0;
  padding: 0;
  margin: 0;
  min-width: 0;
}
.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}
.form-grid label {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.full-width {
  grid-column: 1 / -1;
}
.form-grid input,
.form-grid textarea {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font: inherit;
}
.form-grid textarea {
  resize: vertical;
}
.form-grid input:focus-visible,
.form-grid textarea:focus-visible {
  outline: 3px solid #93c5fd;
  outline-offset: 2px;
}
.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 16px;
}
.form-error {
  color: #b91c1c;
}
@media (max-width: 640px) {
  .form-grid {
    grid-template-columns: 1fr;
  }
}
</style>
