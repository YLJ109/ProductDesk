<script setup lang="ts">
import WorkspaceMembersDialog from '../components/workspaces/WorkspaceMembersDialog.vue'
import InviteMemberDialog from '../components/workspaces/InviteMemberDialog.vue'
import AppDialog from '../components/common/AppDialog.vue'
import AppIcon from '../components/common/AppIcon.vue'
import WorkspacePicker from '../components/workspaces/WorkspacePicker.vue'
import WorkspaceCreateForm from '../components/workspaces/WorkspaceCreateForm.vue'
import { listWorkspaces, createWorkspace } from '../api/workspaces'
import type { Workspace } from '../types/workspace'
import { requestError } from '../utils/requestError'
import ProductForm from '../components/products/ProductForm.vue'
import ProductTable from '../components/products/ProductTable.vue'
import { computed, onMounted, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { isAxiosError } from 'axios'

import { useRouter, useRoute, onBeforeRouteUpdate, onBeforeRouteLeave } from 'vue-router'
import type { Product, ProductStatus, ProductEditing } from '../types/product'
import { archiveProduct, createProduct, listProducts, updateProduct } from '../api/products'

const workspaces = ref<Workspace[]>([])
const workspaceId = ref('')
const spacesLoading = ref(false)
const spacesError = ref('')
const showSpaceForm = ref(false)
const spaceSaving = ref(false)
const spaceError = ref('')
let requestId = 0
let disposed = false
let spacesReady = false
let allowCreatedNavigation = false
const routeError = ref('')
const showMembers = ref(false)
const membersSaving = ref(false)
const showInvite = ref(false)
const inviteSending = ref(false)
const currentSpace = computed(() => workspaces.value.find((space) => space.id === workspaceId.value))

function resetProducts(): void {
  showMembers.value = false
  showInvite.value = false
  archiveTarget.value = null
  requestId += 1 // 使切换前尚未完成的列表请求失效。
  loading.value = false
  products.value = []
  total.value = 0
  page.value = 1
  selectedStatus.value = ''
  showCreate.value = false
  editing.value = null
  form.sku = ''
  form.name = ''
  form.description = ''
  errorMessage.value = ''
  createError.value = ''
  actionError.value = ''
  successMessage.value = ''
}

async function syncWorkspaceRoute(): Promise<void> {
  if (!spacesReady || disposed) return
  const id = typeof route.params.workspaceId === 'string' ? route.params.workspaceId : ''
  resetProducts()
  workspaceId.value = ''
  routeError.value = ''
  showSpaceForm.value = false
  if (!id) {
    const first = workspaces.value[0]
    if (first) await router.replace({ name: 'workspace-products', params: { workspaceId: first.id } })
    else showSpaceForm.value = true
    return
  }
  if (!workspaces.value.some((space) => space.id === id)) {
    routeError.value = '工作空间不存在或不可访问，请选择其他空间。'
    return
  }
  workspaceId.value = id
  await loadProducts()
}

async function selectWorkspace(id: string): Promise<void> {
  if (saving.value || spaceSaving.value || !workspaces.value.some((space) => space.id === id)) return
  if (id === workspaceId.value) return
  try {
    await router.push({ name: 'workspace-products', params: { workspaceId: id } })
  } catch {
    routeError.value = '空间切换失败，请重试。'
  }
}

async function loadWorkspaces(): Promise<void> {
  if (spacesLoading.value || saving.value || spaceSaving.value) return
  spacesLoading.value = true
  spacesError.value = ''
  spacesReady = false
  routeError.value = ''
  resetProducts()
  workspaceId.value = ''
  workspaces.value = []
  try {
    const result = await listWorkspaces()
    if (disposed) return
    workspaces.value = result
    spacesReady = true
    await syncWorkspaceRoute()
  } catch (error: unknown) {
    if (!disposed) spacesError.value = requestError(error, '空间加载失败，请重试。')
  } finally {
    if (!disposed) spacesLoading.value = false
  }
}

async function submitWorkspace(name: string): Promise<void> {
  if (spaceSaving.value || saving.value) return
  spaceSaving.value = true
  spaceError.value = ''
  try {
    const space = await createWorkspace({ name })
    if (disposed) return
    workspaces.value = [...workspaces.value, space]
    showSpaceForm.value = false
    allowCreatedNavigation = true
    await router.push({ name: 'workspace-products', params: { workspaceId: space.id } })
  } catch (error: unknown) {
    if (!disposed)
      spaceError.value = requestError(
        error,
        '未能确认创建结果，请刷新空间列表核对后再重试。',
        '空间名称须为 1～100 个字符。',
      )
  } finally {
    allowCreatedNavigation = false
    if (!disposed) spaceSaving.value = false
  }
}

function openSpaceForm(): void {
  closeForm()
  spaceError.value = ''
  showSpaceForm.value = true
}

onBeforeUnmount(() => {
  disposed = true
  requestId += 1
})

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
const archiveTarget = ref<Product | null>(null)

const router = useRouter()
const route = useRoute()

watch(
  () => route.params.workspaceId,
  () => {
    void syncWorkspaceRoute()
  },
)
onBeforeRouteLeave(() => {
  if (inviteSending.value || membersSaving.value) return false
})
onBeforeRouteUpdate(() => {
  if (inviteSending.value || membersSaving.value) return false
  // 保存进行中不切换空间，避免将提交结果显示到另一个空间。
  if (saving.value || (spaceSaving.value && !allowCreatedNavigation)) return false
})
const emit = defineEmits<{ busyChange: [busy: boolean] }>()
// 将页面忙碌状态交给公共布局，避免保存过程中退出登录。
watch(
  () =>
    saving.value ||
    spaceSaving.value ||
    spacesLoading.value ||
    showCreate.value ||
    inviteSending.value ||
    membersSaving.value,
  (busy) => emit('busyChange', busy),
  { immediate: true },
)
onBeforeUnmount(() => emit('busyChange', false))

async function loadProducts(): Promise<void> {
  if (loading.value || !workspaceId.value) return

  const targetSpace = workspaceId.value
  const sequence = ++requestId
  loading.value = true
  errorMessage.value = ''

  try {
    const result = await listProducts(targetSpace, {
      page: page.value,
      page_size: pageSize,
      product_status: selectedStatus.value || undefined,
    })

    if (disposed || sequence !== requestId || targetSpace !== workspaceId.value) return
    products.value = result.items
    total.value = result.total
  } catch (error: unknown) {
    if (disposed || sequence !== requestId) return
    products.value = []
    total.value = 0
    errorMessage.value = requestError(error, '产品加载失败，请重试。')
  } finally {
    if (!disposed && sequence === requestId) loading.value = false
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
  if (saving.value || loading.value || !workspaceId.value || spaceSaving.value || spacesLoading.value) return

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
      product = await updateProduct(workspaceId.value, target.id, {
        ...payload,
        version: target.version,
      })
    } else {
      product = await createProduct(workspaceId.value, payload)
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
      } else if (code === 403) {
        createError.value = typeof detail === 'string' ? detail : '没有管理此空间的权限。'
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
  if (saving.value || loading.value || !workspaceId.value || spaceSaving.value || spacesLoading.value) return

  editing.value = null
  form.sku = ''
  form.name = ''
  form.description = ''
  createError.value = ''
  successMessage.value = ''
  showCreate.value = true
}

function startEdit(product: Product): void {
  if (saving.value || loading.value || !workspaceId.value || spaceSaving.value || spacesLoading.value) return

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
  if (
    loading.value ||
    saving.value ||
    showCreate.value ||
    !workspaceId.value ||
    spaceSaving.value ||
    spacesLoading.value
  )
    return
  if (product.status === 'archived') return

  actionError.value = ''
  successMessage.value = ''
  saving.value = true

  try {
    const archived = await archiveProduct(workspaceId.value, product.id, product.version)
    archiveTarget.value = null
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
      } else if (code === 403) {
        actionError.value = typeof detail === 'string' ? detail : '没有管理此空间的权限。'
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

onMounted(loadWorkspaces)
</script>

<template>
  <section class="products-page">
    <h1 class="sr-only">工作空间产品管理</h1>
    <WorkspaceMembersDialog
      v-if="showMembers && currentSpace"
      :key="currentSpace.id"
      :workspace-id="currentSpace.id"
      :owner-id="currentSpace.owner_id"
      @close="showMembers = false"
      @busy-change="membersSaving = $event"
    />
    <InviteMemberDialog
      v-if="showInvite && currentSpace"
      :workspace-id="currentSpace.id"
      :workspace-name="currentSpace.name"
      :owner-id="currentSpace.owner_id"
      @close="showInvite = false"
      @busy-change="inviteSending = $event"
    />
    <div class="toolbar">
      <WorkspacePicker
        :workspaces="workspaces"
        :selected-id="workspaceId"
        :loading="spacesLoading"
        :busy="saving || spaceSaving"
        :error="spacesError"
        @select="selectWorkspace"
        @create="openSpaceForm"
        @retry="loadWorkspaces"
      />
      <div v-if="workspaceId" class="product-actions">
        <button type="button" :disabled="saving || spaceSaving || inviteSending" @click="showMembers = true">
          <AppIcon name="user" />成员管理
        </button>
        <button type="button" :disabled="saving || spaceSaving || inviteSending" @click="showInvite = true">
          <AppIcon name="mail" />邀请成员
        </button>
        <label class="sr-only" for="product-status">产品状态</label>
        <select
          id="product-status"
          v-model="selectedStatus"
          :disabled="loading || saving || spaceSaving"
          @change="changeStatus"
        >
          <option value="">全部状态</option>
          <option value="active">启用</option>
          <option value="archived">已归档</option>
        </select>
        <button
          class="refresh-button"
          type="button"
          :disabled="loading || saving || spaceSaving"
          aria-label="刷新列表"
          @click="loadProducts"
        >
          <AppIcon name="refresh" />
        </button>
        <button
          class="primary-button"
          type="button"
          :disabled="saving || loading || spaceSaving"
          :aria-expanded="showCreate"
          aria-controls="create-product-form"
          @click="startCreate"
        >
          <AppIcon name="plus" />新增产品
        </button>
      </div>
    </div>
    <p v-if="routeError" class="form-error" role="alert">{{ routeError }}</p>
    <AppDialog
      :open="showSpaceForm && !spacesLoading && !spacesError"
      title="创建工作空间"
      :busy="spaceSaving"
      @close="showSpaceForm = false"
    >
      <WorkspaceCreateForm
        v-if="showSpaceForm && !spacesLoading && !spacesError"
        :saving="spaceSaving"
        :error="spaceError"
        @submit="submitWorkspace"
        @cancel="showSpaceForm = false"
      />
    </AppDialog>
    <p v-if="successMessage" class="success-message" role="status">{{ successMessage }}</p>
    <div v-if="actionError && !archiveTarget" class="action-error" role="alert">
      <span>{{ actionError }}</span>
      <button type="button" :disabled="loading || saving" @click="loadProducts">刷新列表核对</button>
    </div>

    <AppDialog :open="showCreate" :title="editing ? '编辑产品' : '新增产品'" :busy="saving" @close="closeForm">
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
    </AppDialog>

    <AppDialog :open="archiveTarget !== null" title="归档产品" :busy="saving" @close="archiveTarget = null">
      <p class="archive-question">确认归档“{{ archiveTarget?.name }}”？</p>
      <p v-if="actionError" class="form-error" role="alert">{{ actionError }}</p>
      <div class="dialog-actions">
        <button type="button" :disabled="saving" @click="archiveTarget = null">取消</button>
        <button
          class="primary-button"
          type="button"
          :disabled="saving"
          @click="archiveTarget && handleArchive(archiveTarget)"
        >
          {{ saving ? '正在归档…' : '确认归档' }}
        </button>
      </div>
    </AppDialog>
    <ProductTable
      v-if="workspaceId"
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
      @archive="
        (product) => {
          actionError = ''
          archiveTarget = product
        }
      "
      @page-change="changePage"
    />
  </section>
</template>

<style scoped>
.archive-question {
  margin: 0 0 20px;
  overflow-wrap: anywhere;
}
.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 20px;
}
.products-page {
  display: flex;
  flex-direction: column;
  gap: 20px;
  min-width: 0;
}
.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 16px;
}
.product-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 40px;
}
.primary-button {
  color: white;
  background: #2459c4;
  border-color: #2459c4;
}
.primary-button:hover:not(:disabled) {
  background: #1d49a4;
}
.refresh-button {
  padding: 9px;
}
select {
  min-height: 40px;
  padding: 8px 12px;
  border: 1px solid #d5dce8;
  border-radius: 8px;
  color: #334155;
  background: white;
  font: inherit;
  font-size: 14px;
}
select:focus-visible {
  outline: 3px solid #93c5fd;
  outline-offset: 2px;
}
.form-error {
  margin: 0;
  color: #b91c1c;
}
.success-message {
  margin: 0;
  padding: 12px 16px;
  color: #166534;
  background: #ecfdf3;
  border-radius: 8px;
}
.action-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 16px;
  color: #991b1b;
  background: #fef2f2;
  border-radius: 8px;
}
@media (max-width: 640px) {
  .products-page {
    gap: 16px;
  }
  .product-actions {
    width: 100%;
    justify-content: flex-end;
  }
}
</style>
