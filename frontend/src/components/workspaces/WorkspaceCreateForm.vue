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
      <div class="dialog-actions">
        <button type="button" :disabled="saving" @click="emit('cancel')">取消</button>
        <button class="primary" type="submit" :disabled="saving">
          {{ saving ? '正在创建…' : '创建并进入' }}<AppIcon v-if="!saving" name="arrow" />
        </button>
      </div>
    </form>
  </section>
</template>
