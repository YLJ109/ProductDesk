import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'
import ts from 'typescript'
import * as vue from 'vue'

// 执行真实页面脚本，替换路由、HTTP 与浏览器生命周期；不以源码字符串匹配代替行为断言。
function setup(overrides = {}) {
  const route = vue.reactive({ params: { workspaceId: 'a' }, query: {} })
  const ticket = {
    id: 't',
    subject: '原主题',
    status: 'open',
    version: 1,
    assigned_to: null,
    activities: [{ id: 'old' }],
  }
  const api = {
    listTickets: async () => ({ items: [ticket], total: 1 }),
    readTicket: async () => ticket,
    updateTicket: async () => ({
      ...ticket,
      subject: '新主题',
      version: 2,
      activities: [{ id: 'old' }, { id: 'new' }],
    }),
    ...overrides,
  }
  const source = readFileSync(new URL('../src/views/TicketsView.vue', import.meta.url), 'utf8')
    .split('<script setup lang="ts">')[1]
    .split('</script>')[0]
  const expose =
    '\nexport { rows, total, detail, note, assignee, nextStatus, spaces, dirty, discardOpen, load, open, closeDetail, finishDiscard, renameSubject, submit, initialize, saving, customerReference, priority, dueAt };'
  const compiled = ts.transpileModule(source + expose, {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  }).outputText
  const context = {
    exports: {},
    window: {},
    require(name) {
      if (name === 'axios') return { isAxiosError: (error) => !!error.response }
      if (name === 'vue') return { ...vue, onMounted() {}, onBeforeUnmount() {} }
      if (name === 'vue-router')
        return {
          useRoute: () => route,
          useRouter: () => ({ replace: async () => {} }),
          onBeforeRouteLeave() {},
          onBeforeRouteUpdate() {},
        }
      if (name.endsWith('/composables/useTicketActivities') || name.endsWith('/composables/useTicketDiscard')) {
        const output = { exports: {} }
        const code = ts.transpileModule(
          readFileSync(new URL(`../src/composables/${name.split('/').at(-1)}.ts`, import.meta.url), 'utf8'),
          { compilerOptions: { module: ts.ModuleKind.CommonJS } },
        ).outputText
        vm.runInNewContext(code, { ...context, exports: output.exports })
        return output.exports
      }
      if (name.endsWith('/api/http')) return { isUnauthorizedRecovery: () => false }
      if (name.endsWith('/api/tickets')) return api
      if (name.endsWith('/api/auth')) return { getCurrentUser: async () => ({ id: 'u' }) }
      if (name.endsWith('/api/workspaces'))
        return {
          listWorkspaces: async () => [{ id: 'a', current_role: 'owner' }],
          listWorkspaceMembers: async () => [],
        }
      if (name.endsWith('/utils/requestError')) return { requestError: () => '失败' }
      return {}
    },
  }
  const scope = vue.effectScope()
  scope.run(() => vm.runInNewContext(compiled, context))
  const state = context.exports
  state.spaces.value = [{ id: 'a', current_role: 'owner' }]
  return { ...state, route, ticket, stop: () => scope.stop() }
}

test('刷新失败清除旧列表及详情', async () => {
  const s = setup({
    listTickets: async () => {
      throw { response: { status: 403 } }
    },
  })
  s.rows.value = [s.ticket]
  s.total.value = 1
  s.detail.value = s.ticket
  await s.load()
  assert.equal(s.rows.value.length, 0)
  assert.equal(s.total.value, 0)
  assert.equal(s.detail.value, null)
  s.stop()
})
test('切换空间立即清理旧数据，忽略先前响应', async () => {
  let resolve
  const s = setup({
    listTickets: () =>
      new Promise((r) => {
        resolve = r
      }),
  })
  const loading = s.load()
  s.rows.value = [s.ticket]
  s.total.value = 1
  s.route.params.workspaceId = 'b'
  await vue.nextTick()
  assert.equal(s.rows.value.length, 0)
  resolve({ items: [s.ticket], total: 1 })
  await loading
  assert.equal(s.rows.value.length, 0)
  s.stop()
})
test('返回与刷新需确认，取消保留说明', async () => {
  const s = setup()
  await s.open(s.ticket)
  s.note.value = '未保存'
  const close = s.closeDetail()
  assert.equal(s.discardOpen.value, true)
  s.finishDiscard(false)
  await close
  assert.equal(s.note.value, '未保存')
  assert.equal(s.detail.value.id, 't')
  const refresh = s.open(s.ticket)
  s.finishDiscard(false)
  await refresh
  assert.equal(s.note.value, '未保存')
  const leave = s.closeDetail()
  s.finishDiscard(true)
  await leave
  assert.equal(s.detail.value, null)
  s.stop()
})
test('改名保留历史和未提交说明，保存后解除脏状态', async () => {
  const s = setup()
  await s.open(s.ticket)
  assert.equal(s.dirty.value, false)
  s.note.value = '待保存'
  await s.renameSubject('新主题')
  assert.equal(s.detail.value.activities.length, 2)
  assert.equal(s.note.value, '待保存')
  await s.submit()
  assert.equal(s.dirty.value, false)
  assert.equal(s.saving.value, false)
  s.stop()
})
test('详情不存在后清空旧对象', async () => {
  const s = setup({
    readTicket: async () => {
      throw Error('404')
    },
  })
  s.detail.value = s.ticket
  s.nextStatus.value = 'open'
  await s.open(s.ticket)
  assert.equal(s.detail.value, null)
  s.stop()
})

test('客户编号、优先级和到期编辑触发未保存保护并规范提交', async () => {
  let saved
  const s = setup({
    updateTicket: async (...args) => {
      saved = args.at(-1)
      return { ...s.ticket, ...saved, version: 2 }
    },
  })
  await s.open(s.ticket)
  s.customerReference.value = ' C-123 '
  s.priority.value = 'urgent'
  s.dueAt.value = '2026-12-05T12:00'
  assert.equal(s.dirty.value, true)
  await s.submit()
  assert.equal(saved.customer_reference, 'C-123')
  assert.equal(saved.priority, 'urgent')
  assert.equal(new Date(saved.due_at).getTime(), new Date('2026-12-05T12:00').getTime())
  assert.equal(s.dirty.value, false)
  s.stop()
})
