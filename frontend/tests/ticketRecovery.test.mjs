import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'
import ts from 'typescript'
import * as vue from 'vue'
import axios from 'axios'
function load(file, dependencies) {
  const exports = {}
  let source = readFileSync(new URL(file, import.meta.url), 'utf8').replace('import.meta.env.BASE_URL', "'/'")
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText
  vm.runInNewContext(code, { exports, URL, URLSearchParams, require: (name) => dependencies[name] })
  return exports
}
const redirect = load('../src/utils/loginRedirect.ts', {})
test('返回目标保留业务参数，拒绝外部与登录循环', () => {
  for (const value of [
    'https://evil.test',
    '//evil.test',
    '/login?redirect=/products',
    '/forgot-password',
    '/%2f%2fevil',
    '/w/a/tickets\\evil',
  ])
    assert.equal(redirect.invitationReturnPath(value), undefined)
  assert.equal(
    redirect.invitationReturnPath('/w/a/tickets?ticketId=t&redirect=https://evil.test&unknown=x'),
    '/w/a/tickets?ticketId=t',
  )
  assert.equal(
    redirect.invitationReturnPath('/support?workspaceId=a&knowledgeBaseId=b&conversationId=c'),
    '/support?workspaceId=a&knowledgeBaseId=b&conversationId=c',
  )
})
test('并发401只导航一次；503守卫保留失败重试目标', async () => {
  let recover, guard, finish
  const calls = []
  const router = {
    currentRoute: { value: { fullPath: '/w/a/tickets?ticketId=t', meta: { requiresAuth: true } } },
    beforeEach: (fn) => {
      guard = fn
    },
    afterEach() {},
    replace: (value) => {
      calls.push(value)
      return new Promise((resolve) => {
        finish = resolve
      })
    },
  }
  load('../src/router/index.ts', {
    '../utils/loginRedirect': redirect,
    './routes': { routes: [] },
    'vue-router': { createRouter: () => router, createWebHistory() {} },
    axios: { isAxiosError: () => true },
    '../api/http': {
      finishUnauthorizedRecovery() {},
      setUnauthorizedRecovery: (fn) => {
        recover = fn
      },
    },
    '../api/auth': {
      getCurrentUser: async () => {
        throw { response: { status: 503 } }
      },
    },
  })
  recover()
  recover()
  recover()
  assert.equal(calls.length, 1)
  assert.equal(calls[0].query.redirect, '/w/a/tickets?ticketId=t')
  finish()
  await Promise.resolve()
  await Promise.resolve()
  router.currentRoute.value = { fullPath: '/login', meta: {} }
  recover()
  assert.equal(calls.length, 1)
  const target = await guard({ fullPath: '/w/a/tickets?ticketId=t', meta: { requiresAuth: true } })
  assert.equal(target.name, 'auth-unavailable')
  assert.equal(target.query.redirect, '/w/a/tickets?ticketId=t')
})
test('活动加载去重、失败重试及旧详情响应隔离', async () => {
  let resolve,
    fail = true
  const activityApi = {
    listTicketActivities: async () => {
      if (fail) {
        fail = false
        throw { response: { status: 503 } }
      }
      return new Promise((r) => {
        resolve = r
      })
    },
  }
  const { useTicketActivities } = load('../src/composables/useTicketActivities.ts', {
    vue,
    '../api/tickets': activityApi,
    '../utils/requestError': { requestError: () => '失败' },
  })
  const scope = vue.effectScope()
  const detail = vue.ref({ id: 't', activities: [{ id: 'one' }], activities_next_cursor: 'cursor' })
  const state = scope.run(() =>
    useTicketActivities(vue.ref('a'), detail, () => {
      detail.value = null
    }),
  )
  await state.loadMoreActivities()
  assert.equal(state.activitiesError.value, '失败')
  assert.equal(detail.value.activities_next_cursor, 'cursor')
  const retry = state.loadMoreActivities()
  resolve({ items: [{ id: 'one' }, { id: 'two' }], next_cursor: 'next' })
  await retry
  assert.deepEqual(
    detail.value.activities.map((item) => item.id),
    ['one', 'two'],
  )
  const pending = state.loadMoreActivities()
  detail.value = { id: 'other', activities: [], activities_next_cursor: null }
  resolve({ items: [{ id: 'stale' }], next_cursor: null })
  await pending
  assert.equal(detail.value.activities.length, 0)
  assert.equal(state.loadingActivities.value, false)
  scope.stop()
})

test('真实HTTP拦截器区分业务401、登录失败、503和守卫自检', async () => {
  const api = load('../src/api/http.ts', { axios })
  let recoveries = 0
  api.setUnauthorizedRecovery(() => {
    recoveries++
  })
  api.http.defaults.adapter = async (config) => {
    if (config.url === '/auth/prelogin/csrf') return { data: { csrf_token: 'token' }, status: 200, config, headers: {} }
    throw { config, response: { status: config.url === '/unavailable' ? 503 : 401 } }
  }
  await assert.rejects(api.http.get('/workspaces'))
  assert.equal(recoveries, 1)
  await assert.rejects(api.http.get('/unavailable'))
  await assert.rejects(api.http.get('/auth/me', { skipAuthRecovery: true }))
  await assert.rejects(api.http.post('/auth/login/password', {}))
  assert.equal(recoveries, 1)
  await assert.rejects(api.http.get('/auth/csrf'))
  assert.equal(recoveries, 2)
  assert.equal(api.isUnauthorizedRecovery(), true)
  api.finishUnauthorizedRecovery()
  assert.equal(api.isUnauthorizedRecovery(), false)
})
