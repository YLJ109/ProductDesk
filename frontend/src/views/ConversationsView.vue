<script setup lang="ts">
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from 'vue'
import { useEventListener } from '@vueuse/core'
import { useRoute, useRouter } from 'vue-router'
import { listConversations, renameConversation, deleteConversation } from '../api/conversations'
import type { Conversation } from '../types/conversation'
import { readProduct } from '../api/products'
import { listWorkspaces } from '../api/workspaces'
import { listKnowledgeBases } from '../api/knowledgeBases'
import type { Workspace } from '../types/workspace'
import type { KnowledgeBase } from '../types/knowledgeBase'
import { requestError } from '../utils/requestError'
import AppSelect from '../components/common/AppSelect.vue'
import AppIcon from '../components/common/AppIcon.vue'
import ChatPanel from '../components/knowledge/ChatPanel.vue'
import AppDialog from '../components/common/AppDialog.vue'
import ConversationHistoryItem from '../components/common/ConversationHistoryItem.vue'

const route = useRoute()
const router = useRouter()
// 缓存的两个页面各自固定模式，避免全局路由变化影响隐藏页面。
const pageName = String(route.name)
const isAgent = pageName === 'agent-chat'
const mode = isAgent ? 'agent' : 'knowledge'
const historyFilter = ref('')
const historyOpen = ref(true)
const activeTitle = computed(() => conversations.value.find((item) => item.id === selectedId.value)?.title || '新对话')
const workspaces = ref<Workspace[]>([])
const bases = ref<KnowledgeBase[]>([])
const workspaceId = ref('')
const baseId = ref('')
const loading = ref(false)
const error = ref('')
const locked = ref(false)
const generation = ref(0)
const conversations = ref<Conversation[]>([])
const selectedId = ref('')
const visibleConversations = computed(() =>
  conversations.value.filter((item) =>
    item.title.toLocaleLowerCase().includes(historyFilter.value.trim().toLocaleLowerCase()),
  ),
)
const newProductId = ref('')
const productName = ref('')
const productError = ref('')
const scopedProductId = computed(() =>
  selectedId.value
    ? conversations.value.find((item) => item.id === selectedId.value)?.product_id || ''
    : newProductId.value,
)
let productRequest = 0
watch([scopedProductId, workspaceId], async ([id, space]) => {
  const request = ++productRequest
  productName.value = ''
  productError.value = ''
  if (!id || !space) return
  try {
    const item = await readProduct(space, id)
    if (request === productRequest && !disposed) productName.value = item.name
  } catch (cause) {
    if (request === productRequest && !disposed) productError.value = requestError(cause, '产品范围读取失败')
  }
})
const mobileHistory = ref(false)
const historyError = ref('')
const historyLoading = ref(false)
const historyPage = ref(1)
const historyTotal = ref(0)
const panelStates = new Map<string, { draft: string; scrollTop: number; atBottom: boolean }>()
const panelStateKey = computed(() => `${workspaceId.value}:${baseId.value}:${selectedId.value || 'new'}`)
const workspaceOptions = computed(() => workspaces.value.map((item) => ({ value: item.id, label: item.name })))
const baseOptions = computed(() => bases.value.map((item) => ({ value: item.id, label: item.name })))
let historyRequest = 0
let scopeRequest = 0
let disposed = false
let active = true
let initialized = false
let scopeDirty = false
useEventListener(window, 'management-changed', () => {
  scopeDirty = true
})
let listScroll = 0
let listScrollLeft = 0
const historyList = ref<HTMLElement | null>(null)

// 缓存历史列表的阅读位置。
function rememberHistoryScroll(): void {
  listScroll = historyList.value?.scrollTop ?? 0
  listScrollLeft = historyList.value?.scrollLeft ?? 0
}
// 仅新会话允许取消产品限定。
function clearProductScope(): void {
  newProductId.value = ''
  remember()
}
function remember(): void {
  if (!active || route.name !== pageName) return
  void router.replace({
    name: pageName,
    query: {
      workspaceId: workspaceId.value,
      knowledgeBaseId: baseId.value,
      conversationId: selectedId.value || undefined,
      productId: !selectedId.value ? newProductId.value || undefined : undefined,
    },
  })
}

function selectConversation(id: string): void {
  mobileHistory.value = false
  if (id === selectedId.value) return
  selectedId.value = id
  generation.value++
  locked.value = true
  remember()
}

async function loadConversations(more = false, restore = false, preferred = ''): Promise<void> {
  const sequence = ++historyRequest
  historyError.value = ''
  if (!workspaceId.value || !baseId.value) {
    conversations.value = []
    historyTotal.value = 0
    historyPage.value = 1
    historyLoading.value = false
    return
  }
  historyLoading.value = true
  const page = more ? historyPage.value + 1 : 1
  try {
    const result = await listConversations(workspaceId.value, baseId.value, mode, page)
    if (disposed || sequence !== historyRequest) return
    conversations.value = more
      ? [...conversations.value, ...result.items].filter(
          (item, index, all) => all.findIndex((row) => row.id === item.id) === index,
        )
      : result.items
    historyPage.value = page
    historyTotal.value = result.total
    if (restore) {
      const id = preferred || result.items[0]?.id || ''
      if (id) selectConversation(id)
      else remember()
    }
  } catch (cause) {
    if (!disposed && sequence === historyRequest) historyError.value = requestError(cause, '对话列表加载失败')
  } finally {
    if (!disposed && sequence === historyRequest) historyLoading.value = false
  }
}

async function managed(id: string, action: 'rename' | 'delete'): Promise<void> {
  if (action === 'delete') {
    panelStates.delete(`${workspaceId.value}:${baseId.value}:${id}`)
    if (selectedId.value === id) {
      newConversation()
      await loadConversations(false, true)
      return
    }
  }
  await loadConversations()
}

function created(id: string): void {
  // 新建面板发送后不卸载，继续接收当前流；迁移其输入/滚动缓存标识。
  const previous = panelStates.get(panelStateKey.value)
  selectedId.value = id
  if (previous) panelStates.set(panelStateKey.value, previous)
  remember()
  void loadConversations()
}

function newConversation(): void {
  historyFilter.value = ''
  mobileHistory.value = false
  newProductId.value = scopedProductId.value
  selectedId.value = ''
  generation.value++
  locked.value = false
  panelStates.delete(panelStateKey.value)
  remember()
}

function resetScope(): void {
  newProductId.value = ''
  historyRequest++
  selectedId.value = ''
  locked.value = false
  conversations.value = []
  historyTotal.value = 0
  historyPage.value = 1
  historyLoading.value = false
  generation.value++
}

async function loadBases(preferred = ''): Promise<void> {
  const sequence = ++scopeRequest
  bases.value = []
  baseId.value = ''
  error.value = ''
  if (!workspaceId.value) return
  loading.value = true
  try {
    const result = await listKnowledgeBases(workspaceId.value)
    if (disposed || sequence !== scopeRequest) return
    bases.value = result
    baseId.value = result.find((item) => item.id === preferred)?.id ?? result[0]?.id ?? ''
  } catch (cause) {
    if (!disposed && sequence === scopeRequest) error.value = requestError(cause, '知识库加载失败，请重试。')
  } finally {
    if (!disposed && sequence === scopeRequest) loading.value = false
  }
}

async function changeWorkspace(): Promise<void> {
  resetScope()
  await loadBases()
  await loadConversations(false, true)
}

async function changeBase(): Promise<void> {
  resetScope()
  await loadConversations(false, true)
}

async function initialize(): Promise<void> {
  const query = { ...route.query }
  loading.value = true
  error.value = ''
  try {
    const result = await listWorkspaces()
    if (disposed) return
    workspaces.value = result.filter((item) => item.status === 'active')
    const preferred = typeof query.workspaceId === 'string' ? query.workspaceId : ''
    workspaceId.value = workspaces.value.find((item) => item.id === preferred)?.id ?? workspaces.value[0]?.id ?? ''
    await loadBases(typeof query.knowledgeBaseId === 'string' ? query.knowledgeBaseId : '')
    const sameScope =
      workspaceId.value === preferred && (!query.knowledgeBaseId || baseId.value === query.knowledgeBaseId)
    newProductId.value = sameScope && typeof query.productId === 'string' ? query.productId : ''
    await loadConversations(
      false,
      !newProductId.value,
      sameScope && typeof query.conversationId === 'string' ? query.conversationId : '',
    )
    initialized = true
  } catch (cause) {
    if (!disposed) error.value = requestError(cause, '工作空间加载失败，请重试。')
  } finally {
    if (!disposed) loading.value = false
  }
}

watch(
  () => route.query.productId,
  (value) => {
    if (
      !active ||
      !initialized ||
      route.name !== pageName ||
      typeof value !== 'string' ||
      value === scopedProductId.value
    )
      return
    newProductId.value = value
    selectedId.value = ''
    generation.value++
    locked.value = false
    remember()
  },
)

watch(
  () => route.query.conversationId,
  (value) => {
    if (!active || !initialized || route.name !== pageName) return
    if (typeof value === 'string' && value !== selectedId.value) selectConversation(value)
  },
)
onMounted(initialize)
onActivated(() => {
  active = true
  if (initialized && typeof route.query.productId === 'string' && route.query.productId !== scopedProductId.value) {
    resetScope()
    void initialize()
    return
  }
  if (initialized && scopeDirty) {
    scopeDirty = false
    resetScope()
    void router.replace({ name: pageName, query: { ...route.query, conversationId: undefined } }).then(initialize)
    return
  }
  if (initialized) remember()
  void nextTick(() => {
    if (historyList.value) {
      historyList.value.scrollTop = listScroll
      historyList.value.scrollLeft = listScrollLeft
    }
  })
})
onDeactivated(() => {
  active = false
  mobileHistory.value = false
})
onBeforeUnmount(() => {
  disposed = true
  scopeRequest++
  historyRequest++
  panelStates.clear()
})
</script>

<template>
  <section class="conversation-page" :class="{ 'history-open': historyOpen }">
    <aside v-show="historyOpen" class="conversation-list" aria-label="对话列表">
      <div class="scope-bar">
        <div class="scope-selectors">
          <div>
            <span id="chat-workspace-label" class="sr-only">工作空间</span>
            <AppSelect
              v-model="workspaceId"
              icon="grid"
              class="compact-select"
              :options="workspaceOptions"
              :disabled="loading || historyLoading"
              aria-labelledby="chat-workspace-label"
              placeholder="选择工作空间"
              @change="changeWorkspace"
            />
          </div>
          <div>
            <span id="chat-base-label" class="sr-only">知识库</span>
            <AppSelect
              v-model="baseId"
              icon="book"
              class="compact-select"
              :options="baseOptions"
              :disabled="loading || historyLoading"
              aria-labelledby="chat-base-label"
              placeholder="选择知识库"
              @change="changeBase"
            />
          </div>
        </div>
      </div>

      <nav class="support-modes" aria-label="助手模式">
        <RouterLink :to="{ name: 'agent-chat' }" :aria-current="isAgent ? 'page' : undefined">综合助手</RouterLink>
        <RouterLink :to="{ name: 'knowledge-chat' }" :aria-current="!isAgent ? 'page' : undefined">知识问答</RouterLink>
      </nav>
      <div class="history-toolbar">
        <div class="history-search">
          <AppIcon name="search" /><input
            v-model="historyFilter"
            class="history-filter"
            aria-label="筛选当前对话列表"
            placeholder="搜索会话…"
          />
        </div>
        <button
          type="button"
          class="new-conversation icon-button"
          aria-label="开始另一段对话"
          title="新建对话"
          @click="newConversation"
        >
          <AppIcon name="plus" />
        </button>
      </div>
      <h2 class="history-heading">最近会话</h2>
      <div ref="historyList" class="history-list" @scroll="rememberHistoryScroll">
        <ConversationHistoryItem
          v-for="item in visibleConversations"
          :key="item.id"
          :title="item.title"
          :updated-at="item.updated_at"
          :selected="item.id === selectedId"
          :agent="isAgent"
          :rename="(name) => renameConversation(workspaceId, baseId, item.id, name)"
          :remove="() => deleteConversation(workspaceId, baseId, item.id)"
          @select="selectConversation(item.id)"
          @changed="managed(item.id, $event)"
        />
        <p v-if="!conversations.length && !historyLoading && !historyError && !historyFilter">暂无历史对话</p>
        <p v-if="historyFilter && !visibleConversations.length">当前列表没有匹配对话</p>
        <p v-if="historyError" role="alert">{{ historyError }} <button @click="loadConversations()">重试</button></p>
        <p v-if="historyLoading" role="status">加载中…</p>
        <button v-if="conversations.length < historyTotal" :disabled="historyLoading" @click="loadConversations(true)">
          更多对话
        </button>
      </div>
    </aside>
    <div class="conversation-main">
      <div class="conversation-body">
        <div v-if="error" role="alert" class="page-state">
          <p>{{ error }}</p>
          <button @click="initialize">重试</button>
        </div>
        <p v-else-if="loading" role="status" class="page-state">正在加载可访问的空间与知识库…</p>
        <p v-else-if="!workspaceId" class="page-state">暂无可用工作空间，请先创建或加入工作空间。</p>
        <p v-else-if="!baseId" class="page-state">当前空间没有可访问的知识库。</p>
        <p v-else-if="productError" role="alert">{{ productError }}，请从产品页重新进入。</p>
        <ChatPanel
          v-else
          :product-name="productName"
          :agent="isAgent"
          :product-id="scopedProductId || undefined"
          :key="`${pageName}:${workspaceId}:${baseId}:${generation}`"
          :workspace-id="workspaceId"
          :knowledge-base-id="baseId"
          :conversation-id="selectedId"
          :view-state="selectedId ? panelStates.get(panelStateKey) : undefined"
          @view-state="panelStates.set($event.key, $event.state)"
          @started="locked = true"
          @created="created"
          @saved="loadConversations()"
          @unavailable="newConversation"
        >
          <template #header>
            <header class="conversation-header">
              <button class="mobile-history-trigger" aria-label="历史对话" @click="mobileHistory = true">
                <AppIcon name="chat" />
              </button>
              <div class="conversation-heading">
                <h1>{{ activeTitle }}</h1>
              </div>
              <button class="mobile-new" aria-label="新建对话" title="新建对话" @click="newConversation">
                <AppIcon name="plus" />
              </button>
              <span v-if="scopedProductId" class="product-scope"
                >{{ productName || '产品范围加载中…'
                }}<button class="compact-button" v-if="!selectedId && !locked" @click="clearProductScope">
                  取消限定
                </button></span
              >
            </header>
          </template>
        </ChatPanel>
      </div>
    </div>
    <AppDialog v-if="mobileHistory" :open="mobileHistory" title="历史对话" sheet @close="mobileHistory = false">
      <div class="mobile-history-list">
        <nav class="support-modes" aria-label="助手模式">
          <RouterLink :to="{ name: 'agent-chat' }" :aria-current="isAgent ? 'page' : undefined">综合助手</RouterLink>
          <RouterLink :to="{ name: 'knowledge-chat' }" :aria-current="!isAgent ? 'page' : undefined"
            >知识问答</RouterLink
          >
        </nav>
        <AppSelect
          v-model="workspaceId"
          icon="grid"
          :options="workspaceOptions"
          :disabled="loading || historyLoading"
          aria-label="工作空间"
          @change="changeWorkspace"
        />
        <AppSelect
          v-model="baseId"
          icon="book"
          :options="baseOptions"
          :disabled="loading || historyLoading"
          aria-label="知识库"
          @change="changeBase"
        />
        <ConversationHistoryItem
          v-for="item in conversations"
          :key="item.id"
          :title="item.title"
          :updated-at="item.updated_at"
          :selected="item.id === selectedId"
          :agent="isAgent"
          :rename="(name) => renameConversation(workspaceId, baseId, item.id, name)"
          :remove="() => deleteConversation(workspaceId, baseId, item.id)"
          @select="selectConversation(item.id)"
          @changed="managed(item.id, $event)"
        />
        <p v-if="!conversations.length && !historyLoading && !historyError">暂无历史对话</p>
        <p v-if="historyLoading" role="status">加载中…</p>
        <p v-if="historyError" role="alert">{{ historyError }} <button @click="loadConversations()">重试</button></p>
        <button v-if="conversations.length < historyTotal" :disabled="historyLoading" @click="loadConversations(true)">
          更多对话
        </button>
      </div>
    </AppDialog>
  </section>
</template>

<style scoped>
.conversation-page {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  min-height: 0;
  overflow: hidden;
  background: white;
}
.conversation-page.history-open {
  grid-template-columns: 240px minmax(0, 1fr);
}
.conversation-list {
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 16px 10px;
  border-right: 1px solid var(--border);
  background: #fcfcfd;
}
.history-toolbar {
  display: flex;
  align-items: center;
  gap: 6px;
}
.history-search {
  position: relative;
  flex: 1;
  min-width: 0;
}
.history-search > svg {
  position: absolute;
  left: 10px;
  top: 9px;
  width: 16px;
  height: 16px;
  color: var(--muted);
}
.history-search input {
  padding-left: 32px;
  background: transparent;
  font-size: 12px;
}
.history-heading {
  font-size: 12px;
  font-weight: 500;
  color: var(--muted);
  margin: 20px 8px 8px;
}
.history-list {
  flex: 1;
  min-height: 0;
  overflow: auto;
}
.history-list p {
  font-size: 12px;
  color: var(--muted);
  padding: 0 8px;
}
.conversation-main {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.conversation-header {
  flex-shrink: 0;
  margin-inline: 20px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  min-height: 52px;
  padding: 10px 4px;
  border-bottom: 1px solid var(--border);
}
h1 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}
.support-modes {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px;
  margin-bottom: 14px;
  background: #eef0f3;
  padding: 3px;
  border-radius: 6px;
}
.support-modes a {
  text-align: center;
  padding: 6px 4px;
  font-size: 12px;
  color: var(--muted);
  border-radius: 4px;
}
.support-modes a[aria-current='page'] {
  color: var(--text);
  background: white;
  box-shadow: 0 1px 3px #18233312;
}
.scope-bar {
  min-width: 0;
  margin-bottom: 12px;
}
.scope-selectors {
  display: flex;
  gap: 8px;
  max-width: 100%;
  flex-direction: column;
  width: 100%;
}
.scope-selectors > div {
  flex: 1;
  min-width: 0;
}
.product-scope {
  font-size: 12px;
  color: var(--muted);
}
.product-scope button {
  margin-left: 8px;
}
.conversation-body {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  padding: 0;
}
.page-state {
  padding: 40px 12px;
  text-align: center;
  color: var(--muted);
}
.mobile-new,
.mobile-history-trigger {
  display: none;
}
.mobile-history-list {
  display: grid;
  gap: 4px;
}
@media (max-width: 1100px) {
  .conversation-page.history-open {
    grid-template-columns: 220px minmax(0, 1fr);
  }
  .conversation-body {
    padding: 0;
  }
}
@media (max-width: 760px) {
  .conversation-page {
    display: grid;
  }
  .conversation-list {
    display: none;
  }
  .conversation-main {
    flex: 1;
  }
  .mobile-new,
  .mobile-history-trigger {
    display: inline-flex;
    width: 36px;
    min-height: 36px;
    padding: 6px;
    border: 0;
  }
  .conversation-header {
    padding: 6px 12px;
    gap: 6px;
  }
  .conversation-header h1 {
    font-size: 14px;
  }
  .scope-bar {
    padding: 0;
    flex: 1;
  }
  .scope-selectors {
    width: 100%;
  }
  .scope-selectors :deep(button) {
    min-height: 40px;
  }
  .conversation-body {
    padding: 0;
  }
  .mobile-new,
  .mobile-history-trigger {
    min-height: 44px;
    width: 44px;
  }
  .support-modes a {
    padding: 8px 6px;
  }
  .mobile-new {
    margin-left: auto;
  }
}
.conversation-heading {
  min-width: 0;
  flex: 1;
}
.conversation-heading h1 {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 420px;
}
@media (max-width: 760px) {
  .conversation-heading {
    display: none;
  }
  .support-modes {
    order: 0;
    margin-right: 0;
    padding-right: 0;
    border: 0;
  }
  .conversation-page.history-open {
    display: grid;
    grid-template-columns: 1fr;
  }
  .conversation-page.history-open .conversation-list {
    display: none;
  }
  .conversation-page.history-open .scope-selectors {
    flex-direction: row;
  }
}
</style>
