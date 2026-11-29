// 使用虚拟时间检查倒计时，不等待真实秒数；通过 Node 24 运行。
import assert from 'node:assert/strict'
import { effectScope } from 'vue'
import { useCountdown } from '../src/composables/useCountdown.ts'

const original = { now: Date.now, setInterval: globalThis.setInterval, clearInterval: globalThis.clearInterval }
const timers = new Map()
let now = 0
let nextId = 0
const scope = effectScope()

try {
  Date.now = () => now
  globalThis.setInterval = (callback) => {
    const id = ++nextId
    timers.set(id, callback)
    return id
  }
  globalThis.clearInterval = (id) => timers.delete(id)
  const countdown = scope.run(() => useCountdown())
  const tick = (milliseconds) => {
    now += milliseconds
    for (const callback of [...timers.values()]) callback()
  }

  countdown.startCountdown(60)
  assert.equal(countdown.remainingSeconds.value, 60)
  tick(12500)
  assert.equal(countdown.remainingSeconds.value, 48, '后台恢复时按截止时间计算')
  countdown.startCountdown(3)
  assert.equal(timers.size, 1, '重新开始不会叠加定时器')
  tick(3000)
  assert.equal(countdown.remainingSeconds.value, 0)
  assert.equal(timers.size, 0, '结束后停止定时器')

  for (const seconds of [0, -1, NaN, Infinity]) {
    countdown.startCountdown(seconds)
    assert.equal(countdown.remainingSeconds.value, 0)
    assert.equal(timers.size, 0)
  }
  countdown.startCountdown(30)
  scope.stop()
  assert.equal(timers.size, 0, '组件作用域销毁后自动清理')
  console.log('倒计时验证通过：截止时间、重启、结束、非法输入、作用域清理')
} finally {
  scope.stop()
  Date.now = original.now
  globalThis.setInterval = original.setInterval
  globalThis.clearInterval = original.clearInterval
}
