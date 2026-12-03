<script setup lang="ts">
import { isUnauthorizedRecovery } from '../api/http'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { isAxiosError } from 'axios'
import {
  getModelConfiguration,
  saveModelConfiguration,
  testModelConnection,
  type ModelConfiguration,
  type ModelConnection,
  type ModelConnectionWrite,
  type ModelProvider,
} from '../api/platform'
import { requestError } from '../utils/requestError'
import PlatformNavigation from '../components/platform/PlatformNavigation.vue'
import AppIcon from '../components/common/AppIcon.vue'

const config = ref<ModelConfiguration | null>(null)
const active = ref<ModelProvider>('bailian')
const cloud = ref<ModelConnectionWrite | null>(null),
  local = ref<ModelConnectionWrite | null>(null)
const loading = ref(false),
  saving = ref(false),
  testing = ref<ModelProvider | null>(null)
const error = ref(''),
  reason = ref(''),
  stale = ref(false),
  forbidden = ref(false)
const testResults = ref<Record<string, string>>({})
const busy = computed(() => loading.value || saving.value || !!testing.value)
const connections = computed(() => [
  {
    key: 'bailian' as const,
    title: '云端 API',
    value: cloud.value,
    saved: config.value?.cloud,
  },
  {
    key: 'ollama' as const,
    title: '本地 Ollama',
    value: local.value,
    saved: config.value?.local,
  },
])
let disposed = false
function editor(value: ModelConnection): ModelConnectionWrite {
  const { has_api_key: _key, ...fields } = value
  return { ...fields, api_key: '', clear_api_key: false }
}
function apply(data: ModelConfiguration) {
  config.value = data
  active.value = data.active_provider
  cloud.value = editor(data.cloud)
  local.value = editor(data.local)
  reason.value = ''
  stale.value = false
  testResults.value = {}
}
async function load() {
  if (busy.value) return
  loading.value = true
  error.value = ''
  try {
    const data = await getModelConfiguration()
    if (!disposed) {
      apply(data)
      forbidden.value = false
    }
  } catch (cause) {
    if (!disposed) {
      forbidden.value = isAxiosError(cause) && cause.response?.status === 403
      config.value = null
      error.value = requestError(cause, '模型配置加载失败')
    }
  } finally {
    if (!disposed) loading.value = false
  }
}
function clearKey(value: ModelConnectionWrite) {
  if (value.clear_api_key) value.api_key = ''
}
async function save() {
  if (!config.value || !cloud.value || !local.value || busy.value || stale.value) return
  if (!reason.value.trim()) {
    error.value = '请填写变更原因'
    return
  }
  saving.value = true
  error.value = ''
  try {
    const data = await saveModelConfiguration({
      expected_version: config.value.version,
      active_provider: active.value,
      cloud: cloud.value,
      local: local.value,
      reason: reason.value.trim(),
    })
    if (!disposed) {
      apply(data)
    }
  } catch (cause) {
    if (!disposed) {
      stale.value = isAxiosError(cause) && cause.response?.status === 409
      error.value = requestError(cause, '保存失败，请检查配置')
    }
  } finally {
    if (!disposed) saving.value = false
  }
}
async function test(provider: ModelProvider, value: ModelConnectionWrite) {
  if (busy.value) return
  testing.value = provider
  testResults.value[provider] = ''
  try {
    const result = await testModelConnection(provider, value)
    if (!disposed) testResults.value[provider] = `${result.message}（${(result.duration_ms / 1000).toFixed(2)} 秒）`
  } catch (cause) {
    if (!disposed) testResults.value[provider] = requestError(cause, '连接测试失败')
  } finally {
    if (!disposed) testing.value = null
  }
}
onMounted(load)
onBeforeRouteLeave(() => isUnauthorizedRecovery() || (!saving.value && !testing.value))
onBeforeUnmount(() => {
  disposed = true
  if (cloud.value) cloud.value.api_key = ''
  if (local.value) local.value.api_key = ''
})
</script>
<template>
  <section class="model-settings data-panel">
    <PlatformNavigation />
    <p v-if="loading" role="status">正在加载模型配置…</p>
    <p v-if="error" class="feedback error" role="alert">
      {{ error }} <button v-if="!forbidden && !busy" @click="load">{{ stale ? '刷新配置' : '重新加载' }}</button>
    </p>
    <form v-if="config" class="settings-body settings-form" @submit.prevent="save">
      <fieldset :disabled="busy">
        <div class="connection-grid">
          <section
            v-for="item in connections"
            :key="item.key"
            class="connection-card"
            :class="{ selected: active === item.key }"
          >
            <template v-if="item.value">
              <label class="connection-title"
                ><input
                  v-model="active"
                  type="radio"
                  name="active-provider"
                  :value="item.key"
                  :aria-label="`使用${item.title}`"
                /><strong>{{ item.title }}</strong
                ><span v-if="active === item.key" class="badge">默认连接</span></label
              >
              <label
                >接口地址<input
                  v-model.trim="item.value.base_url"
                  :aria-label="`${item.title}接口地址`"
                  placeholder="https://api.example.com/v1"
                  type="url"
                  maxlength="500"
              /></label>
              <label
                >模型名称<input
                  v-model.trim="item.value.model"
                  :aria-label="`${item.title}模型名称`"
                  placeholder="填写服务中可用的模型名称"
                  maxlength="200"
              /></label>
              <label
                >API 密钥
                <span class="muted">{{ item.saved?.has_api_key ? '已配置，留空保持原值' : '尚未配置' }}</span><input
                  v-model="item.value.api_key"
                  :aria-label="`${item.title}API 密钥`"
                  type="password"
                  autocomplete="new-password"
                  :disabled="item.value.clear_api_key"
                  maxlength="4096"
                  placeholder="留空保持，服务端加密保存"
              /></label>
              <label v-if="item.saved?.has_api_key" class="check-row"
                ><input
                  v-model="item.value.clear_api_key"
                  type="checkbox"
                  @change="clearKey(item.value)"
                />清除已有密钥</label
              >
              <div class="numeric-fields">
                <label
                  >请求超时（秒）<input
                    v-model.number="item.value.timeout_seconds"
                    :aria-label="`${item.title}请求超时`"
                    type="number"
                    min="5"
                    max="600"
                    required /></label
                ><label
                  >最大输出 token<input
                    v-model.number="item.value.max_tokens"
                    :aria-label="`${item.title}最大输出 token`"
                    type="number"
                    min="8"
                    max="32768"
                    required
                /></label>
              </div>
              <label class="check-row"
                ><input v-model="item.value.stream_usage" type="checkbox" />请求流式用量尾包</label
              >
              <button type="button" @click="test(item.key, item.value)">
                <AppIcon name="check" />{{ testing === item.key ? '测试中…' : '测试连接' }}
              </button>
              <p v-if="testResults[item.key]" class="test-result" role="status">{{ testResults[item.key] }}</p>
            </template>
          </section>
        </div>
        <div class="save-area">
          <label
            >变更原因<input
              v-model="reason"
              aria-label="变更原因"
              maxlength="500"
              required
              placeholder="例如：切换到内网模型进行验证" /></label
          ><button class="primary" :disabled="stale">
            <AppIcon name="check" />{{ saving ? '保存中…' : '保存并应用' }}
          </button>
        </div>
      </fieldset>
    </form>
  </section>
</template>
<style scoped>
.model-settings {
  gap: var(--section-gap);
}
p {
  margin: 0;
}
.settings-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding-right: 4px;
}
fieldset {
  border: 0;
  margin: 0;
  padding: 0;
  min-width: 0;
}
.connection-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--section-gap);
}
.connection-card {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 12px;
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: var(--panel-padding);
  min-width: 0;
}
.connection-card.selected {
  border-color: var(--primary);
}
.connection-title,
.check-row {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 8px;
}
.connection-title input,
.check-row input {
  width: auto;
  flex: none;
}
.connection-title {
  color: var(--text);
}
.numeric-fields {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.connection-card > button {
  align-self: flex-start;
}
.save-area {
  display: flex;
  align-items: flex-end;
  gap: var(--section-gap);
  margin-top: 20px;
}
.save-area > label {
  flex: 1;
}
.save-area > button {
  flex-shrink: 0;
}
.test-result {
  line-height: 1.6;
}
@media (max-width: 800px) {
  .connection-grid {
    grid-template-columns: 1fr;
  }
  .save-area {
    align-items: stretch;
    flex-direction: column;
  }
}
</style>
