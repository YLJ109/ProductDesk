<script setup lang="ts">
import ProductForm from '../components/products/ProductForm.vue'
import ProductTable from '../components/products/ProductTable.vue'
import { computed, onMounted, reactive, ref } from 'vue'
import { isAxiosError } from 'axios'

import { useRouter } from 'vue-router'
import { logout } from '../api/auth'
import type { Product, ProductStatus, ProductEditing } from '../types/product'
import { archiveProduct, createProduct, listProducts, updateProduct } from '../api/products'

const products = ref<Product[]>([])
const total = ref(0)
const loading = ref(false)
const errorMessage = ref('')

const selectedStatus = ref<ProductStatus | ''>('')
const page = ref(1)
const pageSize = 10

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))

const showCreate = ref(false)
const saving = ref(false)
const createError = ref('')
const successMessage = ref('')

const form = reactive({
  sku: '',
  name: '',
  description: '',
})

const editing = ref<ProductEditing | null>(null) // 保存打开编辑时的版本快照

const actionError = ref('')

const router = useRouter()
const loggingOut = ref(false)
const logoutError = ref('')

async function handleLogout(): Promise<void> {
  if (loggingOut.value || saving.value || loading.value || showCreate.value) return

  loggingOut.value = true
  logoutError.value = ''

  try {
    await logout()
  } catch (error: unknown) {
    const alreadyLoggedOut = isAxiosError(error) && error.response?.status === 401
    if (!alreadyLoggedOut) {
      logoutError.value = '退出失败，请稍后重试。'
      loggingOut.value = false
      return
    }
  }

  try {
    await router.replace({ name: 'login' })
  } catch {
    logoutError.value = '登录状态已退出，请刷新页面返回登录页。'
  } finally {
    loggingOut.value = false
  }
}

async function loadProducts(): Promise<void> {
  if (loading.value) return

  loading.value = true
  errorMessage.value = ''

  try {
    const result = await listProducts({
      page: page.value,
      page_size: pageSize,
      product_status: selectedStatus.value || undefined,
    })

    products.value = result.items
    total.value = result.total
  } catch {
    errorMessage.value = '加载失败,请稍后重试'
  } finally {
    loading.value = false
  }
}

async function changeStatus(): Promise<void> {
  page.value = 1
  await loadProducts()
}

async function changePage(targetPage: number): Promise<void> {
  if (loading.value || targetPage < 1 || targetPage > totalPages.value) return

  page.value = targetPage
  await loadProducts()
}

async function submitProduct(): Promise<void> {
  if (saving.value || loading.value) return

  createError.value = ''
  successMessage.value = ''

  const sku = form.sku.trim()
  const name = form.name.trim()

  if (!sku || !name) {
    createError.value = '产品编号和名称不能为空。'
    return
  }

  const target = editing.value
  const payload = {
    sku,
    name,
    description: form.description.trim() || null,
  }

  saving.value = true

  try {
    let product: Product

    if (target) {
      product = await updateProduct(target.id, {
        ...payload,
        version: target.version,
      })
    } else {
      product = await createProduct(payload)
    }

    successMessage.value = target ? `产品“${product.name}”修改成功。` : `产品“${product.name}”创建成功。`

    form.sku = ''
    form.name = ''
    form.description = ''
    showCreate.value = false
    editing.value = null

    if (!target) {
      selectedStatus.value = ''
      page.value = 1
    }

    await loadProducts()
  } catch (error: unknown) {
    if (isAxiosError<{ detail?: unknown }>(error)) {
      const code = error.response?.status
      const detail = error.response?.data?.detail

      if (code === 409) {
        createError.value = typeof detail === 'string' ? detail : '数据冲突，请刷新后核对。'
      } else if (code === 404) {
        createError.value = '产品不存在，请刷新列表。'
      } else if (code === 422) {
        createError.value = '输入内容不符合要求，请检查字段。'
      } else {
        createError.value = '未能确认保存结果，请刷新列表核对后再重试。'
      }
    } else {
      createError.value = '保存时发生错误，请稍后重试。'
    }
  } finally {
    saving.value = false
  }
}

function startCreate(): void {
  if (saving.value || loading.value) return

  editing.value = null
  form.sku = ''
  form.name = ''
  form.description = ''
  createError.value = ''
  successMessage.value = ''
  showCreate.value = true
}

function startEdit(product: Product): void {
  if (saving.value || loading.value) return

  editing.value = { id: product.id, version: product.version }

  form.sku = product.sku
  form.name = product.name
  form.description = product.description ?? ''

  createError.value = ''
  successMessage.value = ''
  showCreate.value = true
}

function closeForm(): void {
  if (saving.value) return

  showCreate.value = false
  editing.value = null
  createError.value = ''
}

async function handleArchive(product: Product): Promise<void> {
  if (loading.value || saving.value || showCreate.value) return
  if (product.status === 'archived') return

  const confirmed = window.confirm(`确认归档“${product.name}”？记录会保留，可在“已归档”中查看。`)
  if (!confirmed) return

  actionError.value = ''
  successMessage.value = ''
  saving.value = true

  try {
    const archived = await archiveProduct(product.id, product.version)
    successMessage.value = `产品“${archived.name}”已归档。`

    await loadProducts()

    if (!errorMessage.value && page.value > totalPages.value) {
      page.value = totalPages.value
      await loadProducts()
    }
  } catch (error: unknown) {
    if (isAxiosError<{ detail?: unknown }>(error)) {
      const code = error.response?.status
      const detail = error.response?.data?.detail

      if (code === 409) {
        actionError.value = typeof detail === 'string' ? detail : '产品已变化，请刷新后重新操作。'
      } else if (code === 404) {
        actionError.value = '产品不存在，请刷新列表。'
      } else {
        actionError.value = '未能确认归档结果，请刷新列表核对后再操作。'
      }
    } else {
      actionError.value = '归档时发生错误，请稍后重试。'
    }
  } finally {
    saving.value = false
  }
}

onMounted(loadProducts)
</script>

<template>
  <main class="page" :inert="loggingOut">
    <header class="page-header">
      <div>
        <p class="brand"><img src="/brand-logo.png" alt="" width="24" height="24" />产品工作台</p>
        <h1>产品管理</h1>
      </div>
      <div class="header-actions">
        <div class="filters">
          <label for="product-status">产品状态</label>
          <select id="product-status" v-model="selectedStatus" :disabled="loading || saving" @change="changeStatus">
            <option value="">全部</option>
            <option value="active">启用</option>
            <option value="archived">已归档</option>
          </select>
        </div>
        <button type="button" :disabled="loading || saving" @click="loadProducts">
          {{ loading ? '加载中…' : '刷新列表' }}
        </button>
        <button
          class="primary-button"
          type="button"
          :disabled="saving || loading"
          :aria-expanded="showCreate"
          aria-controls="create-product-form"
          @click="startCreate"
        >
          新增产品
        </button>

        <button
          type="button"
          :disabled="loggingOut || saving || loading || showCreate"
          :title="showCreate ? '请先保存或取消当前表单' : '退出当前登录'"
          @click="handleLogout"
        >
          {{ loggingOut ? '正在退出…' : '退出登录' }}
        </button>
      </div>
    </header>

    <p v-if="logoutError" class="form-error" role="alert">{{ logoutError }}</p>
    <p v-if="successMessage" class="success-message" role="status">{{ successMessage }}</p>
    <div v-if="actionError" class="action-error" role="alert">
      <span>{{ actionError }}</span>
      <button type="button" :disabled="loading || saving" @click="loadProducts">刷新列表核对</button>
    </div>

    <ProductForm
      v-if="showCreate"
      v-model:sku="form.sku"
      v-model:name="form.name"
      v-model:description="form.description"
      :saving="saving"
      :loading="loading"
      :editing="editing"
      :create-error="createError"
      @submit="submitProduct"
      @cancel="closeForm"
    />

    <ProductTable
      :products="products"
      :total="total"
      :loading="loading"
      :saving="saving"
      :error-message="errorMessage"
      :page="page"
      :page-size="pageSize"
      :total-pages="totalPages"
      :show-create="showCreate"
      @retry="loadProducts"
      @edit="startEdit"
      @archive="handleArchive"
      @page-change="changePage"
    />
  </main>
</template>

<style scoped>
.action-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 12px 16px;
  margin-bottom: 16px;
  color: #991b1b;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 8px;
}
.primary-button {
  background: #2459c4;
  border-color: #2459c4;
  color: white;
}
.primary-button:hover:not(:disabled) {
  background: #1d49a4;
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}
.filters {
  display: flex;
  align-items: center;
  gap: 12px;
}
.filters select {
  padding: 8px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: white;
  font: inherit;
}
.form-error {
  color: #b91c1c;
}
.success-message {
  padding: 12px 16px;
  background: #dcfce7;
  color: #166534;
  border-radius: 8px;
}
@media (max-width: 640px) {
  .page-header {
    align-items: flex-start;
    flex-direction: column;
  }
  .header-actions {
    width: 100%;
    justify-content: space-between;
  }
}
</style>
