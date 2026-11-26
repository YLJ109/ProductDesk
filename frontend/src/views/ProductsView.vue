<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { isAxiosError } from 'axios'
// useRouter（路由实例）：退出后跳转至登录页。
import { useRouter } from 'vue-router'
import { logout } from '../api/auth'
import type { Product, ProductStatus } from '../types/product'
import { archiveProduct, createProduct, listProducts, updateProduct } from '../api/products'

const products = ref<Product[]>([])
const total = ref(0)
const loading = ref(false)
const errorMessage = ref('')

const selectedStatus = ref<ProductStatus | ''>('')
const page = ref(1)
const pageSize = 10

const totalPages = computed(()=> Math.max(1,Math.ceil(total.value / pageSize)))

const showCreate = ref(false)
const saving = ref(false)
const createError = ref('')
const successMessage = ref('')

const form = reactive({
  sku: '',
  name: '',
  description: '',
})

// null 表示新增模式；有值表示正在编辑某个产品。
// 只记录 ID 和版本快照，不直接修改表格中的原始对象。
const editing = ref<{ id: string; version: number } | null>(null)

// 列表操作错误，与表单错误 createError 分开显示。
const actionError = ref('')

// 【新增】退出状态与错误独立管理，避免覆盖产品操作的提示。
const router = useRouter()
const loggingOut = ref(false)
const logoutError = ref('')

async function handleLogout(): Promise<void> {
  // 表单打开时先保存或取消；请求进行中不重复退出。
  if (loggingOut.value || saving.value || loading.value || showCreate.value) return

  loggingOut.value = true
  logoutError.value = ''

  try {
    // 请求拦截器自动携带正式会话的 CSRF Token。
    await logout()
  } catch (error: unknown) {
    // 401 表示会话已经失效，同样可以返回登录页。
    const alreadyLoggedOut = isAxiosError(error) && error.response?.status === 401
    if (!alreadyLoggedOut) {
      logoutError.value = '退出失败，请稍后重试。'
      loggingOut.value = false
      return
    }
  }

  try {
    // replace（替换历史记录）：退出后进入登录页。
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
            product_status:selectedStatus.value || undefined
        })

        products.value = result.items
        total.value = result.total
    }catch {
        errorMessage.value = "加载失败,请稍后重试"
    }finally {
        loading.value = false
    }
}

async function changeStatus(): Promise<void>{
    page.value = 1
    await loadProducts()
}

async function changePage(targetPage: number): Promise<void> {
  // 同时防止重复请求和越界翻页。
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

  // 保存本次操作目标，明确本次是新增还是编辑。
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
      // 编辑时多发送一个 version，由后端原子校验并递增。
      product = await updateProduct(target.id, {
        ...payload,
        version: target.version,
      })
    } else {
      product = await createProduct(payload)
    }

    successMessage.value = target
      ? `产品“${product.name}”修改成功。`
      : `产品“${product.name}”创建成功。`

    form.sku = ''
    form.name = ''
    form.description = ''
    showCreate.value = false
    editing.value = null

    // 新增时回到全部产品第一页；编辑时保留当前筛选和页码。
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
        // 409 既可能是编号重复，也可能是版本过期。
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

function startCreate():void {
    if(saving.value || loading.value) return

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

  // 记住打开编辑时的版本，之后不能随列表刷新而自动替换。
  editing.value = { id: product.id, version: product.version }

  // 回填独立表单，输入时不会直接改变表格内容。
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
  // 表单打开时先不归档，避免影响尚未保存的编辑。
  if (loading.value || saving.value || showCreate.value) return
  if (product.status === 'archived') return

  // confirm（确认框）：返回 true 表示确认，false 表示取消。
  const confirmed = window.confirm(`确认归档“${product.name}”？记录会保留，可在“已归档”中查看。`)
  if (!confirmed) return

  actionError.value = ''
  successMessage.value = ''
  saving.value = true

  try {
    // 使用列表读取时的版本；过期请求由后端拒绝。
    const archived = await archiveProduct(product.id, product.version)
    successMessage.value = `产品“${archived.name}”已归档。`

    await loadProducts()

    // 在“启用”筛选下归档末页最后一条后，页码可能超出范围。
    // 列表刷新成功时，退回新的最后一页，再查询一次。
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
        <p class="brand"><img src="/brand-logo.png" alt="" width="24" height="24">产品工作台</p>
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
        <button class="primary-button" type="button" :disabled="saving || loading" :aria-expanded="showCreate" aria-controls="create-product-form" @click="startCreate">
          新增产品
        </button>
        <!-- 【新增】复用标题右侧操作区和现有按钮样式。 -->
        <button type="button" :disabled="loggingOut || saving || loading || showCreate" :title="showCreate ? '请先保存或取消当前表单' : '退出当前登录'" @click="handleLogout">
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

    <!-- 表单输入绑定到脚本中的 form，提交交给 submitProduct。 -->
    <form v-if="showCreate" id="create-product-form" class="create-form panel" :aria-busy="saving" @submit.prevent="submitProduct">
      <h2>{{ editing ? '编辑产品' : '新增产品' }}</h2>
      <p class="form-hint">{{ editing ? '修改后点击保存；取消不会改变已保存的数据。' : '填写产品编号和名称，描述可留空。' }}</p>
      <p v-if="editing" class="editing-context">正在编辑：{{ editing.id }} · 基于版本 {{ editing.version }}</p>
      <fieldset :disabled="saving">
        <legend class="sr-only">产品基本信息</legend>
        <div class="form-grid">
          <label for="create-sku">
            <span>产品编号 <span class="required-note">必填</span></span>
            <input id="create-sku" v-model="form.sku" required maxlength="64" placeholder="例如 PD-002">
          </label>
          <label for="create-name">
            <span>产品名称 <span class="required-note">必填</span></span>
            <input id="create-name" v-model="form.name" required maxlength="200" placeholder="请输入产品名称">
          </label>
          <label for="create-description" class="full-width">
            <span>产品描述（可选）</span>
            <textarea id="create-description" v-model="form.description" maxlength="5000" rows="3" placeholder="简要描述产品用途或特点"></textarea>
          </label>
        </div>
        <p v-if="createError" class="form-error" role="alert">{{ createError }}</p>
        <div class="form-actions">
          <button type="button" :disabled="saving" @click="closeForm">取消</button>
          <button class="primary-button" type="submit" :disabled="saving || loading">{{ saving ? '正在保存…' : editing ? '保存修改' : '创建产品' }}</button>
        </div>
      </fieldset>
    </form>

    <section class="panel" :aria-busy="loading" aria-label="产品列表">
      <p v-if="loading" class="message" role="status">正在加载产品…</p>
      <div v-else-if="errorMessage" class="message" role="alert">
        <p>{{ errorMessage }}</p>
        <button type="button" :disabled="saving" @click="loadProducts">重试</button>
      </div>
      <template v-else>
        <p class="summary">共 {{ total }} 个产品，当前显示 {{ products.length }} 个</p>
        <p v-if="products.length === 0" class="message">暂无产品</p>
        <div v-else class="table-scroll">
          <table>
            <caption class="sr-only">产品列表，第 {{ page }} 页，每页最多 {{ pageSize }} 条</caption>
            <thead>
              <tr>
                <th scope="col">产品编号</th>
                <th scope="col">产品名称</th>
                <th scope="col">描述</th>
                <th scope="col">状态</th>
                <th scope="col">版本</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="product in products" :key="product.id">
                <td>{{ product.sku }}</td>
                <td>{{ product.name }}</td>
                <td>{{ product.description || '—' }}</td>
                <td><span class="badge" :class="product.status">{{ product.status === 'active' ? '启用' : '已归档' }}</span></td>
                <td>{{ product.version }}</td>
                <td>
                  <div class="row-actions">
                    <button class="edit-button" type="button" :disabled="loading || saving" :aria-label="`编辑产品：${product.name}`" @click="startEdit(product)">编辑</button>
                    <button v-if="product.status === 'active'" class="archive-button" type="button" :disabled="loading || saving || showCreate" :title="showCreate ? '请先保存或取消当前表单' : '归档后保留产品记录'" :aria-label="`归档产品：${product.name}`" @click="handleArchive(product)">归档</button>
                    <span v-else class="archived-note">已归档</span>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <nav class="pagination" aria-label="产品列表分页">
          <button type="button" :disabled="loading || saving || page <= 1" @click="changePage(page - 1)">上一页</button>
          <span>第 {{ page }} / {{ totalPages }} 页 · 共 {{ total }} 条</span>
          <button type="button" :disabled="loading || saving || page >= totalPages" @click="changePage(page + 1)">下一页</button>
        </nav>
      </template>
    </section>
  </main>
</template>

<style scoped>
/* scoped：样式仅作用于当前组件。 */
.row-actions { display: flex; align-items: center; gap: 8px; white-space: nowrap; }
.archive-button { padding: 6px 12px; color: #92400e; border-color: #fcd34d; }
.archive-button:hover:not(:disabled) { background: #fffbeb; }
.archived-note { color: #64748b; font-size: 13px; }
.action-error { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; padding: 12px 16px; margin-bottom: 16px; color: #991b1b; background: #fef2f2; border: 1px solid #fecaca; border-radius: 8px; }
.editing-context { margin: 0 0 20px; padding: 10px 12px; background: #eff6ff; color: #2459c4; border-radius: 8px; font-size: 13px; overflow-wrap: anywhere; }
.edit-button { padding: 6px 12px; color: #2459c4; white-space: nowrap; }
.edit-button:hover:not(:disabled) { background: #eff6ff; }
.primary-button { background: #2459c4; border-color: #2459c4; color: white; }
.primary-button:hover:not(:disabled) { background: #1d49a4; }
.form-hint { margin: -8px 0 20px; color: #526480; font-size: 14px; }
.required-note { margin-left: 4px; color: #64748b; font-size: 12px; font-weight: 400; }
.form-grid input:disabled, .form-grid textarea:disabled { background: #f1f5f9; color: #64748b; }
.header-actions { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }
.filters { display: flex; align-items: center; gap: 12px; }
.filters select { padding: 8px 12px; border: 1px solid #cbd5e1; border-radius: 8px; background: white; font: inherit; }
.pagination { display: flex; justify-content: flex-end; align-items: center; flex-wrap: wrap; gap: 12px; padding: 16px 20px; border-top: 1px solid #e2e8f0; }
.pagination span { color: #526480; font-size: 14px; }

.create-form { padding: 20px; margin-bottom: 20px; }
.create-form h2 { margin: 0 0 20px; font-size: 18px; }
.create-form fieldset { border: 0; padding: 0; margin: 0; min-width: 0; }
.form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.form-grid label { display: flex; flex-direction: column; gap: 8px; }
.full-width { grid-column: 1 / -1; }
.form-grid input, .form-grid textarea { width: 100%; padding: 10px 12px; border: 1px solid #cbd5e1; border-radius: 8px; font: inherit; }
.form-grid textarea { resize: vertical; }
.form-grid input:focus-visible, .form-grid textarea:focus-visible { outline: 3px solid #93c5fd; outline-offset: 2px; }
.form-actions { display: flex; justify-content: flex-end; gap: 12px; margin-top: 16px; }
.form-error { color: #b91c1c; }
.success-message { padding: 12px 16px; background: #dcfce7; color: #166534; border-radius: 8px; }
@media (max-width: 640px) {
  .form-grid { grid-template-columns: 1fr; }
  .page-header { align-items: flex-start; flex-direction: column; }
  .header-actions { width: 100%; justify-content: space-between; }
  .pagination { justify-content: center; }
}
</style>
