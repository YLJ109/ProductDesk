import { computed, onBeforeUnmount, reactive, ref, type Ref } from 'vue'
import { isAxiosError } from 'axios'
import { archiveProduct, createProduct, listProducts, updateProduct } from '../api/products'
import type { Product, ProductStatus, ProductEditing } from '../types/product'
import { requestError } from '../utils/requestError'

/** 产品列表、分页和编辑状态；workspaceBusy 表示空间正在加载或保存。 */
export function useProducts(workspaceId: Ref<string>, workspaceBusy: Readonly<Ref<boolean>>) {
  let requestId = 0
  let disposed = false
  const products = ref<Product[]>([])
  const total = ref(0)
  const loading = ref(false)
  const errorMessage = ref('')

  const keyword = ref('')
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

  function resetProducts(): void {
    archiveTarget.value = null
    requestId += 1 // 使切换前尚未完成的列表请求失效。
    loading.value = false
    products.value = []
    total.value = 0
    page.value = 1
    keyword.value = ''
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

  onBeforeUnmount(() => {
    disposed = true
    requestId += 1
  })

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
        q: keyword.value.trim() || undefined,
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
    if (saving.value || loading.value || !workspaceId.value || workspaceBusy.value) return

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
    if (saving.value || loading.value || !workspaceId.value || workspaceBusy.value) return

    editing.value = null
    form.sku = ''
    form.name = ''
    form.description = ''
    createError.value = ''
    successMessage.value = ''
    showCreate.value = true
  }

  function startEdit(product: Product): void {
    if (saving.value || loading.value || !workspaceId.value || workspaceBusy.value) return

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
    if (loading.value || saving.value || showCreate.value || !workspaceId.value || workspaceBusy.value) return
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

  return {
    products,
    total,
    loading,
    errorMessage,
    selectedStatus,
    keyword,
    page,
    pageSize,
    totalPages,
    showCreate,
    saving,
    createError,
    successMessage,
    form,
    editing,
    actionError,
    archiveTarget,
    loadProducts,
    changeStatus,
    changePage,
    submitProduct,
    startCreate,
    startEdit,
    closeForm,
    handleArchive,
    resetProducts,
  }
}
