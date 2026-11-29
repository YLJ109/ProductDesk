import { useIntervalFn } from '@vueuse/core'
import { ref } from 'vue'

export function useCountdown() {
  const remainingSeconds = ref(0) // 距离允许重发的秒数
  let deadline = 0 // 重发截止时间，单位为毫秒
  const { pause, resume } = useIntervalFn(
    () => {
      remainingSeconds.value = Math.max(0, Math.ceil((deadline - Date.now()) / 1000))
      if (remainingSeconds.value === 0) pause()
    },
    1000,
    { immediate: false },
  ) // VueUse 在组件卸载时自动清理定时器

  function startCountdown(seconds: number): void {
    pause()
    remainingSeconds.value = Number.isFinite(seconds) ? Math.max(0, Math.ceil(seconds)) : 0
    deadline = Date.now() + remainingSeconds.value * 1000 // 按截止时间计算，避免后台降频累计误差
    if (remainingSeconds.value > 0) resume()
  }

  return { remainingSeconds, startCountdown }
}
