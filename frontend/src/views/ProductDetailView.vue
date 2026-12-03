<script setup lang="ts">
import TableSearch from '../components/common/TableSearch.vue'

import { chatInputMaxChars } from '../api/clientConfig'
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { useRoute } from 'vue-router'
import { readProduct, productSupportInfo } from '../api/products'
import { searchProductSources } from '../api/knowledgeBases'
import type { Product } from '../types/product'
import type { KnowledgeBaseSearchHit } from '../types/knowledgeBase'
import type { DocumentItem } from '../types/document'
import AppSelect from '../components/common/AppSelect.vue'
import AppIcon from '../components/common/AppIcon.vue'
import TablePagination from '../components/common/TablePagination.vue'
import SourceContextDialog from '../components/knowledge/SourceContextDialog.vue'
import DocumentPreviewDialog from '../components/knowledge/DocumentPreviewDialog.vue'
import { requestError } from '../utils/requestError'
const listQuery = ref('')

const route = useRoute()
const workspaceId = String(route.params.workspaceId)
const productId = String(route.params.productId)
const product = ref<Product>()
const info = ref<Awaited<ReturnType<typeof productSupportInfo>>>()
const page = ref(1)
const tab = ref<'documents' | 'tickets'>('documents')
const loading = ref(false)
const error = ref('')
const baseId = ref('')
const query = ref('')
const searching = ref(false)
const searched = ref(false)
const searchError = ref('')
const hits = ref<KnowledgeBaseSearchHit[]>([])
const source = ref<{ hit: KnowledgeBaseSearchHit; baseId: string }>()
const preview = ref<DocumentItem>()
const resultBase = ref('')
const total = computed(() =>
  tab.value === 'documents' ? info.value?.document_total || 0 : info.value?.ticket_total || 0,
)
let disposed = false
let sequence = 0
onBeforeUnmount(() => {
  disposed = true
  sequence++
})
// 关联信息的两个列表使用同一页码，计数均由后端权限过滤。
async function load(target = page.value) {
  loading.value = true
  error.value = ''
  try {
    const [item, related] = await Promise.all([
      readProduct(workspaceId, productId),
      productSupportInfo(workspaceId, productId, target, listQuery.value.trim()),
    ])
    if (disposed) return
    product.value = item
    info.value = related
    page.value = target
    baseId.value = related.bases.find((base) => base.id === baseId.value)?.id || related.bases[0]?.id || ''
  } catch (cause) {
    if (!disposed) error.value = requestError(cause, '产品资料加载失败')
  } finally {
    if (!disposed) loading.value = false
  }
}
// 先展示真实检索原文，不把检索结果误称为模型生成的答案。
async function search() {
  if (!baseId.value || !query.value.trim() || searching.value) return
  const current = ++sequence
  const selectedBase = baseId.value
  searching.value = true
  searchError.value = ''
  searched.value = false
  hits.value = []
  try {
    const rows = await searchProductSources(workspaceId, selectedBase, productId, query.value.trim())
    if (disposed || current !== sequence) return
    hits.value = rows
    resultBase.value = selectedBase
    searched.value = true
  } catch (cause) {
    if (!disposed && current === sequence) searchError.value = requestError(cause, '检索失败')
  } finally {
    if (!disposed && current === sequence) searching.value = false
  }
}
// 切换关联列表时回到第一页。
function searchRelated(): void {
  void load(1)
}
function changeRelatedTab(value: 'documents' | 'tickets'): void {
  tab.value = value
  void load(1)
}
onMounted(() => load())
</script>
<template>
  <section class="product-detail">
    <header class="detail-toolbar">
      <RouterLink class="back-link" :to="{ name: 'workspace-products', params: { workspaceId } }"
        ><AppIcon name="arrow" />返回产品</RouterLink
      >
      <button class="quiet-button" :disabled="loading" @click="load()"><AppIcon name="refresh" />刷新</button>
    </header>
    <p v-if="loading" role="status">正在加载…</p>
    <p v-else-if="error" role="alert">{{ error }} <button @click="load()">重试</button></p>
    <template v-else-if="product && info">
      <div class="product-summary">
        <div class="product-identity">
          <div class="product-symbol"><AppIcon name="box" /></div>
          <div class="product-heading">
            <div class="product-title">
              <h1>{{ product.name }}</h1>
              <span class="badge" :class="product.status">{{ product.status === 'active' ? '启用' : '已归档' }}</span>
            </div>
            <p class="product-code">
              产品编号 <span>{{ product.sku }}</span>
            </p>
          </div>
        </div>
        <RouterLink class="button-link primary" :to="{ name: 'agent-chat', query: { workspaceId, productId } }"
          ><AppIcon name="chat" />咨询此产品</RouterLink
        >
        <p class="product-description">{{ product.description || '暂无描述' }}</p>
      </div>
      <section class="product-search">
        <h2><AppIcon name="search" />查产品资料</h2>
        <form @submit.prevent="search">
          <AppSelect
            v-model="baseId"
            :options="info.bases.map((base) => ({ value: base.id, label: base.name }))"
            aria-label="检索知识库"
            icon="book"
            :disabled="searching"
          />
          <input
            v-model="query"
            aria-label="产品资料问题"
            :maxlength="chatInputMaxChars"
            placeholder="输入故障现象、操作问题或资料关键词"
            :disabled="searching"
          />
          <button class="primary" :disabled="searching || !baseId || !query.trim()">
            <AppIcon name="search" />{{ searching ? '检索中…' : '查资料' }}
          </button>
        </form>
        <p class="scope-note">范围：{{ product.name }}及通用资料 · 只查询当前有权访问的生效版本</p>
        <p v-if="!info.bases.length">暂无可访问的知识库。</p>
        <p v-if="searchError" role="alert">{{ searchError }}</p>
        <p v-if="searched && !hits.length">没有找到相关资料。</p>
        <article v-for="hit in hits" :key="hit.id" class="search-hit">
          <h3>{{ hit.title || '正文片段' }}</h3>
          <p>{{ hit.content }}</p>
          <button @click="source = { hit, baseId: resultBase }">定位原文</button>
        </article>
      </section>
      <div class="related-tabs">
        <button :aria-pressed="tab === 'documents'" @click="changeRelatedTab('documents')">
          <AppIcon name="file" />关联资料 <span class="tab-count">{{ info.document_total }}</span></button
        ><button :aria-pressed="tab === 'tickets'" @click="changeRelatedTab('tickets')">
          <AppIcon name="clipboard" />售后记录 <span class="tab-count">{{ info.ticket_total }}</span>
        </button>
      </div>
      <div class="list-filters">
        <TableSearch
          v-model="listQuery"
          label="搜索关联文档名称或工单主题"
          :disabled="loading"
          @search="searchRelated"
        />
      </div>
      <div class="related-content">
        <section v-if="tab === 'documents'" class="panel data-panel" aria-label="关联资料">
          <div class="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>名称</th>
                  <th>范围</th>
                  <th>入库状态</th>
                  <th class="table-actions-heading">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="doc in info.documents" :key="doc.id">
                  <td>
                    <div class="document-name">
                      <AppIcon name="file" /><span>{{ doc.display_name || doc.filename }}</span>
                    </div>
                  </td>
                  <td>{{ doc.product_id ? '本产品' : '通用' }}</td>
                  <td>
                    <span class="document-status" :class="{ published: doc.active_version_id }">{{
                      doc.active_version_id ? '已生效' : '尚未生效'
                    }}</span>
                  </td>
                  <td data-label="操作">
                    <button class="quiet-button compact-button" @click="preview = doc">
                      预览<AppIcon name="external" />
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
            <p v-if="!info.documents.length" class="message">暂无关联资料</p>
          </div>
        </section>
        <section v-else class="panel data-panel" aria-label="售后记录">
          <div class="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>问题</th>
                  <th>状态</th>
                  <th>创建时间</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="ticket in info.tickets" :key="ticket.id">
                  <td>
                    <RouterLink
                      :to="{ name: 'workspace-tickets', params: { workspaceId }, query: { ticketId: ticket.id } }"
                      >{{ ticket.subject }}</RouterLink
                    >
                  </td>
                  <td>
                    <span class="badge" :class="`status-${ticket.status}`">{{
                      { open: '待处理', processing: '处理中', closed: '已关闭' }[ticket.status]
                    }}</span>
                  </td>
                  <td>{{ new Date(ticket.created_at).toLocaleDateString() }}</td>
                </tr>
              </tbody>
            </table>
            <p v-if="!info.tickets.length" class="message">暂无可访问的售后记录</p>
          </div>
        </section>
      </div>
      <TablePagination
        :page="page"
        :total="total"
        :total-pages="Math.max(1, Math.ceil(total / 10))"
        :disabled="loading"
        @page-change="load($event)"
      />
    </template>
    <SourceContextDialog
      v-if="source"
      :key="source.hit.id"
      :workspace-id="workspaceId"
      :knowledge-base-id="source.baseId"
      :parent-id="source.hit.id"
      :version-id="source.hit.version_id"
      @close="source = undefined"
    />
    <DocumentPreviewDialog
      v-if="preview"
      :key="preview.id"
      :workspace-id="workspaceId"
      :knowledge-base-id="preview.knowledge_base_id"
      :document="preview"
      :can-retry="false"
      @close="preview = undefined"
    />
  </section>
</template>
<style scoped>
.product-detail {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}
.detail-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.back-link {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--muted);
}
.back-link svg {
  width: 16px;
  height: 16px;
  transform: rotate(180deg);
}
.product-summary {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px 24px;
  padding: 0 0 4px;
}
.product-identity {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}
.product-symbol {
  display: grid;
  place-items: center;
  width: 48px;
  height: 48px;
  flex-shrink: 0;
  border-radius: var(--radius-card);
  background: var(--primary-soft);
  color: var(--primary);
}
.product-symbol svg {
  width: 26px;
  height: 26px;
}
.product-heading {
  min-width: 0;
}
.product-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
.product-title h1 {
  font-size: 22px;
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.product-code {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 12px;
}
.product-code span {
  margin-left: 8px;
  color: var(--text);
  overflow-wrap: anywhere;
}
.product-description {
  grid-column: 1 / -1;
  margin: 0;
  color: var(--muted);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-size: 13px;
  line-height: 1.7;
}
.product-search {
  padding: 16px 20px;
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  background: var(--surface-hover);
}
h2 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  margin: 0 0 12px;
}
h2 svg {
  width: 18px;
  height: 18px;
  color: var(--muted);
}
.product-search form {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr) auto;
  gap: 8px;
}
.scope-note {
  font-size: 12px;
  color: var(--muted);
  margin: 10px 0 0;
}
.search-hit {
  border-top: 1px solid var(--border);
  padding-top: 12px;
  margin-top: 12px;
}
.search-hit h3 {
  font-size: 14px;
}
.search-hit p {
  white-space: pre-wrap;
  line-height: 1.7;
  overflow-wrap: anywhere;
}
.related-tabs {
  display: flex;
  gap: 20px;
  border-bottom: 1px solid var(--border);
}
.related-tabs button {
  padding: 10px 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  color: var(--muted);
}
.related-tabs button[aria-pressed='true'] {
  color: var(--primary);
  box-shadow: inset 0 -2px var(--primary);
}
.related-tabs svg {
  width: 16px;
  height: 16px;
}
.tab-count {
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.related-content {
  display: flex;
  flex: 1;
  min-height: 160px;
}
.document-name {
  display: flex;
  align-items: center;
  gap: 10px;
}
.document-name svg {
  width: 18px;
  height: 18px;
  color: var(--muted);
}
.document-name span {
  overflow-wrap: anywhere;
}
.document-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--muted);
  font-size: 13px;
  white-space: nowrap;
}
.document-status::before {
  content: '';
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.document-status.published {
  color: var(--success);
}
.product-detail > :deep(.pagination) {
  margin-top: auto;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  padding: 8px 0;
  border-top: 1px solid var(--border);
  font-size: 12px;
  color: var(--muted);
}
@media (max-width: 640px) {
  .product-search form {
    grid-template-columns: minmax(0, 1fr) auto;
  }
  .product-search form > :first-child {
    grid-column: 1 / -1;
  }
  .detail-toolbar {
    gap: 8px;
  }
}
</style>
