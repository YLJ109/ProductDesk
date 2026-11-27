<script setup lang="ts">
import { ref } from 'vue'
import AppIcon from '../common/AppIcon.vue'

const props = defineProps<{ saving: boolean; error: string }>()
const emit = defineEmits<{ submit: [name: string]; cancel: [] }>()
const name = ref('')
const validationError = ref('')

function submit(): void {
  if (props.saving) return
  const value = name.value.trim()
  validationError.value = ''
  if (!value || Array.from(value).length > 100) {
    validationError.value = '空间名称须为 1～100 个字符。'
    return
  }
  emit('submit', value)
}
</script>

<template>
  <section class="workspace-form" aria-label="创建工作空间">
    <form :aria-busy="saving" @submit.prevent="submit">
      <div class="field">
        <label for="workspace-name">空间名称</label>
        <input
          id="workspace-name"
          v-model="name"
          name="workspace-name"
          type="text"
          required
          :disabled="saving"
          :aria-invalid="Boolean(validationError)"
          :aria-describedby="validationError || error ? 'workspace-create-error' : undefined"
          placeholder="例如：产品工作台"
          @input="validationError = ''"
        />
      </div>
      <p v-if="validationError || error" id="workspace-create-error" class="error" role="alert">
        {{ validationError || error }}
      </p>
      <div class="form-actions">
        <button type="button" :disabled="saving" @click="emit('cancel')">取消</button>
        <button class="primary" type="submit" :disabled="saving">
          {{ saving ? '正在创建…' : '创建并进入' }}<AppIcon v-if="!saving" name="arrow" />
        </button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.workspace-form {
  padding: 0;
}
.form-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  margin-bottom: 20px;
}
h2 {
  margin: 0;
  font-size: 20px;
}
form,
.field {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.field {
  gap: 8px;
}
label {
  font-size: 14px;
  font-weight: 600;
}
input {
  width: 100%;
  min-width: 0;
  padding: 11px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font: inherit;
  color: #172033;
  background: white;
}
input:focus-visible {
  outline: 3px solid #93c5fd;
  outline-offset: 2px;
}
input[aria-invalid='true'] {
  border-color: #dc2626;
}
.error {
  margin: 0;
  color: #b91c1c;
  overflow-wrap: anywhere;
}
.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}
button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
}
.close-button {
  padding: 6px;
  border-color: transparent;
}
.primary {
  background: #2459c4;
  border-color: #2459c4;
  color: white;
}
.primary:hover:not(:disabled) {
  background: #1d49a4;
}
@media (max-width: 640px) {
  .workspace-form {
    padding: 0;
  }
  .form-actions > button {
    flex: 1;
  }
}
</style>
