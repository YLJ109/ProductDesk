<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { listProducts } from '../api/products'
import type { Product, ProductStatus } from '../types/product'

const products = ref<Product[]>([])
const total = ref(0)
const loading = ref(false)
const errorMessage = ref('')

const selectedStatus = ref<ProductStatus | ''>('')
const page = ref(1)
const pageSize = 10

const totalPages = computed(()=> Math.max(1,Math.ceil(total.value / pageSize)))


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
onMounted(loadProducts)

</script>

<template>
    <main class="page">
        <header class="page-header">
            <div>
                <p class="brand">ProductDesk</p>
                <h1>产品管理</h1>
            </div>
            <div class="header-actions">
                <div class="filters">
                    <label for="product-status">产品状态</label>
                    <select id="product-status" v-model="selectedStatus" :disabled="loading" @change="changeStatus">
                        <option value="">全部</option>
                        <option value="active">启用</option>
                        <option value="archived">已归档</option>
                    </select>
                </div>
                <button type="button" :disabled="loading" @click="loadProducts">
                    {{ loading ? '加载中…' : '刷新列表' }}
                </button>
            </div>
        </header>
        <section class="panel" :aria-busy="loading">
            <p v-if="loading" class="message" role="status">
                正在加载产品...
            </p>
            <div v-else-if="errorMessage" class="message" role="alert">
                <p>{{ errorMessage }}</p>
                <button type="button" @click="loadProducts">重试</button>
            </div>
            <template v-else>
                <p class="summary">
                    共 {{ total }} 个产品，当前显示 {{ products.length }} 个
                </p>
                <p v-if="products.length === 0" class="message">
                    暂无产品
                </p>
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
              </tr>
            </thead>

            <tbody>
              <tr v-for="product in products" :key="product.id">
                <td>{{ product.sku }}</td>
                <td>{{ product.name }}</td>
                <td>{{ product.description || '—' }}</td>
                <td>
                  <span class="badge" :class="product.status">
                    {{ product.status === 'active' ? '启用' : '已归档' }}
                  </span>
                </td>
                <td>{{ product.version }}</td>
              </tr>
            </tbody>
          </table>
        </div>
    <nav class="pagination" aria-label="产品列表分页">
  <button type="button" :disabled="loading || page <= 1" @click="changePage(page - 1)">
    上一页
  </button>

  <span>第 {{ page }} / {{ totalPages }} 页 · 共 {{ total }} 条</span>

  <button type="button" :disabled="loading || page >= totalPages" @click="changePage(page + 1)">
    下一页
  </button>
</nav>
            </template>
        </section>
    </main>

</template>

<style scoped>
/* scoped：样式仅作用于当前组件。 */
.header-actions { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }
.filters { display: flex; align-items: center; gap: 12px; }
.filters select { padding: 8px 12px; border: 1px solid #cbd5e1; border-radius: 8px; background: white; font: inherit; }
.pagination { display: flex; justify-content: flex-end; align-items: center; flex-wrap: wrap; gap: 12px; padding: 16px 20px; border-top: 1px solid #e2e8f0; }
.pagination span { color: #526480; font-size: 14px; }
@media (max-width: 640px) {
  .page-header { align-items: flex-start; flex-direction: column; }
  .header-actions { width: 100%; justify-content: space-between; }
  .pagination { justify-content: center; }
}
</style>