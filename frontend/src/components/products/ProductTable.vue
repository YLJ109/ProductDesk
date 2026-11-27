<script setup lang="ts">
import type { Product } from '../../types/product'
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
  <section class="panel" :aria-busy="loading" aria-label="产品列表">
    <p v-if="loading" class="message" role="status">正在加载产品…</p>
    <div v-else-if="errorMessage" class="message" role="alert">
      <p>{{ errorMessage }}</p>
      <button type="button" :disabled="saving" @click="emit('retry')">重试</button>
    </div>
    <template v-else>
      <p class="summary">共 {{ total }} 个产品，当前显示 {{ products.length }} 个</p>
      <p v-if="products.length === 0" class="message">暂无产品</p>
      <div v-else class="table-scroll">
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
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="product in products" :key="product.id">
              <td>{{ product.sku }}</td>
              <td>{{ product.name }}</td>
              <td>{{ product.description || '—' }}</td>
              <td>
                <span class="badge" :class="product.status">{{ product.status === 'active' ? '启用' : '已归档' }}</span>
              </td>
              <td>{{ product.version }}</td>
              <td>
                <div class="row-actions">
                  <button
                    class="edit-button"
                    type="button"
                    :disabled="loading || saving"
                    :aria-label="`编辑产品：${product.name}`"
                    @click="emit('edit', product)"
                  >
                    编辑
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
                    归档
                  </button>
                  <span v-else class="archived-note">已归档</span>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <nav class="pagination" aria-label="产品列表分页">
        <button type="button" :disabled="loading || saving || page <= 1" @click="emit('pageChange', page - 1)">
          上一页
        </button>
        <span>第 {{ page }} / {{ totalPages }} 页 · 共 {{ total }} 条</span>
        <button type="button" :disabled="loading || saving || page >= totalPages" @click="emit('pageChange', page + 1)">
          下一页
        </button>
      </nav>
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
.archive-button {
  padding: 6px 12px;
  color: #92400e;
  border-color: #fcd34d;
}
.archive-button:hover:not(:disabled) {
  background: #fffbeb;
}
.archived-note {
  color: #64748b;
  font-size: 13px;
}
.edit-button {
  padding: 6px 12px;
  color: #2459c4;
  white-space: nowrap;
}
.edit-button:hover:not(:disabled) {
  background: #eff6ff;
}
.pagination {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  padding: 16px 20px;
  border-top: 1px solid #e2e8f0;
}
.pagination span {
  color: #526480;
  font-size: 14px;
}
@media (max-width: 640px) {
  .pagination {
    justify-content: center;
  }
}
</style>
