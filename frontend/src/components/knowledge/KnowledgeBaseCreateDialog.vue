<script setup lang="ts">
import AppSelect from '../common/AppSelect.vue'
import { onBeforeUnmount, ref } from 'vue'
import { createKnowledgeBase } from '../../api/knowledgeBases'
import type { KnowledgeBase, KnowledgeBaseVisibility } from '../../types/knowledgeBase'
import { requestError } from '../../utils/requestError'
import AppDialog from '../common/AppDialog.vue'

const props = defineProps<{ workspaceId: string }>()
const emit = defineEmits<{ close: []; created: [value: KnowledgeBase]; busyChange: [busy: boolean] }>()
const name = ref('')
const visibility = ref<KnowledgeBaseVisibility>('managers')
const saving = ref(false)
const error = ref('')
let disposed = false
onBeforeUnmount(() => {
  disposed = true
  emit('busyChange', false)
})

async function submit(): Promise<void> {
  if (saving.value) return
  error.value = ''
  if (!name.value.trim()) {
    error.value = '请输入知识库名称。'
    return
  }
  saving.value = true
  emit('busyChange', true)
  let result: KnowledgeBase | undefined
  try {
    result = await createKnowledgeBase(props.workspaceId, { name: name.value.trim(), visibility: visibility.value })
  } catch (cause) {
    if (!disposed) error.value = requestError(cause, '创建结果未能确认，请先关闭弹窗并刷新列表，避免重复创建。')
  } finally {
    if (!disposed) {
      saving.value = false
      emit('busyChange', false)
    }
  }
  if (result && !disposed) emit('created', result)
}
</script>

<template>
  <AppDialog :open="true" title="创建知识库" :busy="saving" @close="emit('close')">
    <form class="form" @submit.prevent="submit">
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <fieldset :disabled="saving">
        <label for="knowledge-name">知识库名称</label>
        <input
          id="knowledge-name"
          v-model="name"
          required
          maxlength="100"
          autocomplete="off"
          placeholder="请输入知识库名称"
        />
        <label for="knowledge-visibility">可见范围</label>
        <AppSelect
          id="knowledge-visibility"
          v-model="visibility"
          :disabled="saving"
          :options="[
            { value: 'managers', label: '仅所有者和管理员' },
            { value: 'workspace', label: '当前空间全部成员' },
          ]"
        />
      </fieldset>
      <div class="actions">
        <button type="button" :disabled="saving" @click="emit('close')">取消</button>
        <button type="submit" class="primary" :disabled="saving">{{ saving ? '正在创建…' : '创建' }}</button>
      </div>
    </form>
  </AppDialog>
</template>

<style scoped>
.form {
  display: grid;
  gap: 20px;
}
fieldset {
  display: grid;
  gap: 10px;
  border: 0;
  padding: 0;
  margin: 0;
  min-width: 0;
}
label {
  font-weight: 600;
}
label:not(:first-child) {
  margin-top: 8px;
}
input,
:deep(.app-select) {
  width: 100%;
  min-width: 0;
  padding: 11px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: white;
  color: #172033;
  font: inherit;
}
.actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}
.primary {
  background: #2459c4;
  color: white;
  border-color: #2459c4;
}
.error {
  color: #b91c1c;
  margin: 0;
  overflow-wrap: anywhere;
}
</style>
