<script setup lang="ts">
import { useRoute } from 'vue-router'
import TablePagination from '../common/TablePagination.vue'
import type { Product } from '../../types/product'
import AppIcon from '../common/AppIcon.vue'
const route = useRoute()
defineProps<{
  products: Product[]
  total: number
  loading: boolean
  saving: boolean
  errorMessage: string
  page: number
  pageSize: number
  totalPages: number
  showCreate: boolean
}>()
const emit = defineEmits<{
  retry: []
  edit: [product: Product]
  archive: [product: Product]
  pageChange: [page: number]
}>()
</script>

<template>
  <section class="panel data-panel" :aria-busy="loading" aria-label="产品列表">
    <p v-if="loading" class="message" role="status">正在加载产品…</p>
    <div v-else-if="errorMessage" class="message" role="alert">
      <p>{{ errorMessage }}</p>
      <button type="button" :disabled="saving" @click="emit('retry')">重试</button>
    </div>
    <template v-else>
      <p v-if="products.length === 0" class="message">暂无产品</p>
      <div v-else class="table-scroll" tabindex="0" aria-label="表格数据，可滚动">
        <table>
          <caption class="sr-only">
            产品列表，第
            {{
              page
            }}
            页，每页最多
            {{
              pageSize
            }}
            条
          </caption>
          <thead>
            <tr>
              <th scope="col">产品编号</th>
              <th scope="col">产品名称</th>
              <th scope="col">描述</th>
              <th scope="col">状态</th>
              <th scope="col">版本</th>
              <th scope="col" class="table-actions-heading">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="product in products" :key="product.id">
              <td data-label="产品编号">{{ product.sku }}</td>
              <td data-label="产品名称">
                <RouterLink
                  class="table-name"
                  :to="{
                    name: 'product-detail',
                    params: { workspaceId: route.params.workspaceId, productId: product.id },
                  }"
                  ><AppIcon name="box" />{{ product.name }}</RouterLink
                >
              </td>
              <td class="table-meta" data-label="描述">{{ product.description || '—' }}</td>
              <td data-label="状态">
                <span class="badge" :class="product.status">{{ product.status === 'active' ? '启用' : '已归档' }}</span>
              </td>
              <td data-label="版本">{{ product.version }}</td>
              <td data-label="操作">
                <div class="row-actions">
                  <button
                    class="edit-button"
                    type="button"
                    :disabled="loading || saving"
                    :aria-label="`编辑产品：${product.name}`"
                    @click="emit('edit', product)"
                  >
                    <AppIcon name="edit" />编辑
                  </button>
                  <button
                    v-if="product.status === 'active'"
                    class="archive-button"
                    type="button"
                    :disabled="loading || saving || showCreate"
                    :title="showCreate ? '请先保存或取消当前表单' : '归档后保留产品记录'"
                    :aria-label="`归档产品：${product.name}`"
                    @click="emit('archive', product)"
                  >
                    <AppIcon name="layers" />归档
                  </button>
                  <span v-else class="archived-note">已归档</span>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <TablePagination
        :page="page"
        :total-pages="totalPages"
        :total="total"
        :disabled="loading || saving"
        @page-change="emit('pageChange', $event)"
      />
    </template>
  </section>
</template>

<style scoped>
.row-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}
.archived-note {
  color: var(--muted);
  font-size: 13px;
}
</style>
