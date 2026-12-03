import assert from 'node:assert/strict'
import { webcrypto } from 'node:crypto'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'
import ts from 'typescript'

const source = readFileSync(new URL('../src/utils/requestId.ts', import.meta.url), 'utf8')
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS },
}).outputText

function load(crypto) {
  const context = { crypto, exports: {} }
  vm.runInNewContext(compiled, context)
  return context.exports.createRequestId
}

test('安全环境优先使用原生 randomUUID，保留调用对象', () => {
  const crypto = {
    randomUUID() {
      assert.equal(this, crypto)
      return 'native-uuid'
    },
  }
  assert.equal(load(crypto)(), 'native-uuid')
})

test('HTTP 环境无 randomUUID 时生成合法、不重复的 UUID v4', () => {
  const create = load({ getRandomValues: webcrypto.getRandomValues.bind(webcrypto) })
  const ids = Array.from({ length: 1000 }, () => create())
  for (const id of ids) assert.match(id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
  assert.equal(new Set(ids).size, ids.length)
})

test('随机字节为零时仍正确设置 UUID 版本、变体及补零', () => {
  const create = load({ getRandomValues: (bytes) => bytes.fill(0) })
  assert.equal(create(), '00000000-0000-4000-8000-000000000000')
})
