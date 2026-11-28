<script setup lang="ts">
import AppSelect from '../common/AppSelect.vue'
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { uploadDocument } from '../../api/documents'
import { listProducts } from '../../api/products'
import type { Product } from '../../types/product'
import { requestError } from '../../utils/requestError'
import AppDialog from '../common/AppDialog.vue'

const props = defineProps<{ workspaceId: string; knowledgeBaseId: string }>()
const emit = defineEmits<{ close: []; uploaded: []; busyChange: [busy: boolean] }>()
const file = ref<File | null>(null)
const productId = ref('')
const products = ref<Product[]>([])
const productPage = ref(1)
const productTotal = ref(0)
const loading = ref(false)
const productError = ref('')
const error = ref('')
const saving = ref(false)
let disposed = false

async function loadProducts(page = 1): Promise<void> {
  if (loading.value || saving.value) return
  loading.value = true
  productError.value = ''
  try {
    const result = await listProducts(props.workspaceId, { page, page_size: 20, product_status: 'active' })
    if (disposed) return
    products.value = result.items
    productTotal.value = result.total
    productPage.value = page
    productId.value = ''
  } catch (cause) {
    if (!disposed) productError.value = requestError(cause, '产品加载失败，可以重试或不关联产品。')
  } finally {
    if (!disposed) loading.value = false
  }
}
function choose(event: Event): void {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null
  error.value = ''
}
async function submit(): Promise<void> {
  if (saving.value || loading.value) return
  const selected = file.value
  if (!selected) {
    error.value = '请选择文件。'
    return
  }
  if (!/\.(txt|md|pdf)$/i.test(selected.name)) {
    error.value = '仅支持 TXT、Markdown 和 PDF 文件。'
    return
  }
  if (!selected.size) {
    error.value = '不能上传空文件。'
    return
  }
  saving.value = true
  emit('busyChange', true)
  error.value = ''
  let uploaded = false
  try {
    await uploadDocument(props.workspaceId, props.knowledgeBaseId, selected, productId.value || undefined)
    uploaded = true
  } catch (cause) {
    if (!disposed) error.value = requestError(cause, '未能确认上传结果，请关闭弹窗并刷新列表核对后再重试。')
  } finally {
    saving.value = false
    emit('busyChange', false)
  }
  if (uploaded && !disposed) emit('uploaded')
}
onMounted(() => void loadProducts())
onBeforeUnmount(() => {
  disposed = true
})
</script>

<template>
  <AppDialog open title="上传文档" :busy="saving" @close="emit('close')">
    <form class="upload-form" @submit.prevent="submit">
      <label for="document-file">文件</label>
      <input id="document-file" type="file" accept=".txt,.md,.pdf" :disabled="saving" @change="choose" />
      <label for="document-product">关联产品（可选）</label>
      <AppSelect
        id="document-product"
        v-model="productId"
        :disabled="saving || loading"
        :options="[
          { value: '', label: '不关联产品' },
          ...products.map((product) => ({ value: product.id, label: product.name + ' · ' + product.sku })),
        ]"
      />
      <p v-if="loading" role="status">正在加载产品…</p>
      <div v-if="productError" class="error" role="alert">
        {{ productError }}
        <button type="button" :disabled="saving || loading" @click="loadProducts(productPage)">重试</button>
      </div>
      <div v-if="productTotal > 20" class="actions">
        <button type="button" :disabled="saving || loading || productPage === 1" @click="loadProducts(productPage - 1)">
          上一批产品
        </button>
        <span>{{ productPage }} / {{ Math.ceil(productTotal / 20) }}</span>
        <button
          type="button"
          :disabled="saving || loading || productPage * 20 >= productTotal"
          @click="loadProducts(productPage + 1)"
        >
          下一批产品
        </button>
      </div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div class="actions">
        <button type="button" :disabled="saving" @click="emit('close')">取消</button>
        <button class="primary" :disabled="saving || loading || !file">{{ saving ? '正在上传…' : '上传' }}</button>
      </div>
    </form>
  </AppDialog>
</template>

<style scoped>
.upload-form {
  display: grid;
  gap: 14px;
}
label {
  font-weight: 600;
}
input,
:deep(.app-select) {
  width: 100%;
  min-width: 0;
  padding: 10px;
  border: 1px solid #d5dce8;
  border-radius: 8px;
  font: inherit;
  background: white;
}
p {
  margin: 0;
  overflow-wrap: anywhere;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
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
}
</style>
