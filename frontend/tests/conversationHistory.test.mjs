import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'
import ts from 'typescript'
import * as vue from 'vue'

test('会话历史重置隔离迟到响应；加载更多去重且失败可重试', async () => {
  let resolveOld
  let calls = 0
  const api = async () => {
    calls++
    if (calls === 1)
      return new Promise((resolve) => {
        resolveOld = resolve
      })
    if (calls === 2) return { items: [{ id: 'new' }], total: 3 }
    if (calls === 3) throw Error('fixture')
    return { items: [{ id: 'new' }, { id: 'more' }], total: 3 }
  }
  const context = {
    exports: {},
    require(name) {
      if (name === 'vue') return { ...vue, onBeforeUnmount() {} }
      if (name.endsWith('/api/conversations')) return { listConversations: api }
      return { requestError: () => '失败' }
    },
  }
  const source = readFileSync(new URL('../src/composables/useConversationHistory.ts', import.meta.url), 'utf8')
  vm.runInNewContext(
    ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText,
    context,
  )
  const history = context.exports.useConversationHistory(vue.ref('w'), vue.ref('b'), 'agent', () => {})
  const old = history.loadConversations()
  history.resetHistory()
  await history.loadConversations()
  resolveOld({ items: [{ id: 'old' }], total: 9 })
  await old
  assert.deepEqual(
    Array.from(history.conversations.value, (row) => row.id),
    ['new'],
  )
  await history.loadConversations(true)
  assert.equal(history.historyError.value, '失败')
  assert.equal(history.historyPage.value, 1)
  await history.loadConversations(true)
  assert.deepEqual(
    Array.from(history.conversations.value, (row) => row.id),
    ['new', 'more'],
  )
  assert.equal(history.historyError.value, '')
})
