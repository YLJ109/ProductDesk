import { onBeforeUnmount, ref } from 'vue'

export function useCountdown() {
  const remainingSeconds = ref(0) // 距离允许重发的秒数
  let timer: ReturnType<typeof setInterval> | undefined

  function stop(): void {
    if (timer !== undefined) clearInterval(timer)
    timer = undefined
  }

  function startCountdown(seconds: number): void {
    stop()
    const deadline = Date.now() + seconds * 1000 // 截止时间不受后台降频影响
    remainingSeconds.value = seconds
    timer = setInterval(() => {
      remainingSeconds.value = Math.max(0, Math.ceil((deadline - Date.now()) / 1000))
      if (remainingSeconds.value === 0) stop()
    }, 1000)
  }

  onBeforeUnmount(stop)
  return { remainingSeconds, startCountdown }
}
