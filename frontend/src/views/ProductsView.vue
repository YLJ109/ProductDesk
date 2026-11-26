<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { listProducts } from '../api/products'
import type { Product } from '../types/product'

const products = ref<Product[]>([])
const total = ref(0)
const loading = ref(false)
const errorMessage = ref('')

async function loadProducts(): Promise<void> {
    if (loading.value) return

    loading.value = true
    errorMessage.value = ''

    try {
        const result = await listProducts({ page: 1, page_size: 10 })

        products.value = result.items
        total.value = result.total
    }catch {
        errorMessage.value = "加载失败,请稍后重试"
    }finally {
        loading.value = false
    }
}

onMounted(loadProducts)
</script>

<template>
    <main class="page">
        <header>
            <div>
                <p class="brand">ProductDesk</p>
                <h1>产品管理</h1>
            </div>
            <button type="button" :disabled="loading" @click="loadProducts">
                {{ loading ? '加载中' : '刷新列表' }}
            </button>
        </header>
        <section class="panel" :aria-busy="loading">
            <p v-if="loading" class="message" role="status">
                正在加载产品...
            </p>
            <div v-else-if="errorMessage" class="message" role="alter">
                <p>{{ errorMessage }}</p>
                <button type="button" @click="loadProducts">重试</button>
            </div>
            <template v-else>
                <p class="summary">
                    共{{ total }} 个产品,当前显示{{ products.length }}
                </p>
                <p v-if="products.length === 0" class="message">
                    暂无产品
                </p>
                <div v-else class="table-scroll">
          <table>
            <caption class="sr-only">
              产品列表，显示第一页，最多十条
            </caption>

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
            </template>
        </section>
    </main>
</template>