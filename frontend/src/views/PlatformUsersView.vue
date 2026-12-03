<script setup lang="ts">
import TableSearch from '../components/common/TableSearch.vue'

import { isUnauthorizedRecovery } from '../api/http'
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { isAxiosError } from 'axios'
import { listPlatformUsers, setPlatformUserStatus, type PlatformUser } from '../api/platform'
import { requestError } from '../utils/requestError'
import PlatformNavigation from '../components/platform/PlatformNavigation.vue'
import AppDialog from '../components/common/AppDialog.vue'
import AppSelect from '../components/common/AppSelect.vue'
import AppIcon from '../components/common/AppIcon.vue'
import TablePagination from '../components/common/TablePagination.vue'

const keyword = ref('')
const status = ref('')

const rows = ref<PlatformUser[]>([]),
  total = ref(0),
  page = ref(1)
const loading = ref(false),
  saving = ref(false),
  forbidden = ref(false)
const error = ref(''),
  formError = ref(''),
  reason = ref(''),
  notice = ref('')
const selected = ref<PlatformUser | null>(null),
  stale = ref(false)
const pages = computed(() => Math.max(1, Math.ceil(total.value / 20)))
let request = 0,
  disposed = false
async function load(next = page.value) {
  const current = ++request
  page.value = next
  loading.value = true
  error.value = ''
  try {
    const result = await listPlatformUsers(next, keyword.value.trim(), status.value)
    if (disposed || current !== request) return
    rows.value = result.items
    total.value = result.total
    forbidden.value = false
  } catch (cause) {
    if (disposed || current !== request) return
    rows.value = []
    total.value = 0
    forbidden.value = isAxiosError(cause) && cause.response?.status === 403
    error.value = forbidden.value ? '此页面仅限平台管理员访问。' : requestError(cause, '账号列表加载失败')
  } finally {
    if (!disposed && current === request) loading.value = false
  }
}
function choose(user: PlatformUser) {
  selected.value = { ...user }
  reason.value = ''
  formError.value = ''
  stale.value = false
  notice.value = ''
}
async function submit() {
  if (!selected.value || saving.value || stale.value) return
  if (!reason.value.trim()) {
    formError.value = '请填写操作原因'
    return
  }
  saving.value = true
  formError.value = ''
  try {
    await setPlatformUserStatus(selected.value, reason.value.trim())
    selected.value = null
    notice.value = '账号状态已更新，操作已记录。'
    await load()
  } catch (cause) {
    stale.value = isAxiosError(cause) && cause.response?.status === 409
    formError.value = requestError(cause, '操作失败，请稍后重试')
  } finally {
    saving.value = false
  }
}
async function refreshConflict() {
  selected.value = null
  await load()
}
onMounted(() => load())
onBeforeUnmount(() => {
  disposed = true
  request++
})
onBeforeRouteLeave(() => isUnauthorizedRecovery() || !saving.value)
</script>

<template>
  <section class="platform-users data-panel">
    <PlatformNavigation />
    <header class="page-toolbar list-filters">
      <TableSearch v-model="keyword" label="搜索账号邮箱或标识" :disabled="loading || saving" @search="load(1)" />
      <AppSelect
        v-model="status"
        :options="[
          { value: '', label: '全部状态' },
          { value: 'active', label: '启用' },
          { value: 'disabled', label: '停用' },
        ]"
        aria-label="账号状态"
        :disabled="loading || saving"
        @change="load(1)"
      />
      <button :disabled="loading || saving" @click="load()"><AppIcon name="refresh" />刷新</button>
    </header>
    <p v-if="error" class="feedback error" role="alert">
      {{ error }}<button v-if="!forbidden" :disabled="loading" @click="load()">重试</button>
    </p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="loading" role="status">正在加载账号…</p>
    <template v-if="!forbidden">
      <div class="table-wrap table-scroll">
        <table>
          <thead>
            <tr>
              <th>账号邮箱</th>
              <th>身份</th>
              <th>状态</th>
              <th class="actions">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="user in rows" :key="user.id">
              <td>{{ user.email }}</td>
              <td>{{ user.is_platform_admin ? '平台管理员' : '普通账号' }}</td>
              <td>
                <span class="badge">{{ user.status === 'active' ? '启用' : '停用' }}</span>
              </td>
              <td class="actions">
                <span v-if="user.is_platform_admin" class="muted">受保护</span
                ><button
                  v-else
                  :class="{ danger: user.status === 'active' }"
                  :disabled="loading || saving"
                  @click="choose(user)"
                >
                  <AppIcon name="user" />{{ user.status === 'active' ? '停用' : '启用' }}
                </button>
              </td>
            </tr>
            <tr v-if="!loading && !error && !rows.length">
              <td colspan="4" class="muted">暂无账号</td>
            </tr>
          </tbody>
        </table>
      </div>
      <TablePagination
        :page="page"
        :total-pages="pages"
        :total="total"
        :disabled="loading || saving"
        @page-change="load"
      />
    </template>
    <AppDialog
      :open="!!selected"
      :title="selected?.status === 'active' ? '停用账号' : '启用账号'"
      :busy="saving"
      @close="selected = null"
    >
      <form @submit.prevent="submit">
        <p>{{ selected?.email }}</p>
        <p class="muted">
          {{ selected?.status === 'active' ? '停用后，该账号将无法继续访问平台。' : '启用后，用户需要重新登录。' }}
        </p>
        <label
          >操作原因<textarea
            v-model="reason"
            aria-label="操作原因"
            required
            maxlength="500"
            rows="3"
            :disabled="saving || stale"
          />
        </label>
        <p v-if="formError" class="feedback error" role="alert">{{ formError }}</p>
        <div class="dialog-actions">
          <button type="button" :disabled="saving" @click="selected = null">取消</button
          ><button v-if="stale" type="button" @click="refreshConflict">刷新列表</button
          ><button v-else class="primary" :disabled="saving">{{ saving ? '保存中…' : '确认变更' }}</button>
        </div>
      </form>
    </AppDialog>
  </section>
</template>

<style scoped>
.platform-users {
  display: flex;
  flex-direction: column;
  min-height: 100%;
  gap: var(--section-gap);
}
.table-wrap {
  flex: 1;
  min-width: 0;
  overflow: auto;
}
.actions {
  text-align: right;
}
td {
  overflow-wrap: anywhere;
}
form {
  display: grid;
  gap: var(--section-gap);
}
form p {
  margin: 0;
}
</style>
