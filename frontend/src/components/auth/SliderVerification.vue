<script setup lang="ts">
import AuthIcon from '../common/AppIcon.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { isAxiosError, isCancel } from 'axios'
import { requestHumanChallenge, verifyHumanChallenge } from '../../api/auth'
import type { HumanChallenge, HumanVerifyResponse } from '../../types/humanVerification'

const props = defineProps<{ email: string }>()
const emit = defineEmits<{ verified: [result: HumanVerifyResponse]; close: [] }>()
const dialog = ref<HTMLDialogElement | null>(null)
const track = ref<HTMLDivElement | null>(null)
const thumb = ref<HTMLButtonElement | null>(null)
const challenge = ref<HumanChallenge | null>(null)
const loading = ref(false)
const verifying = ref(false)
const dragging = ref(false)
const position = ref(0)
const travel = ref(1)
const error = ref('')
const busy = computed(() => loading.value || verifying.value)
const percentage = computed(() => Math.round((position.value / travel.value) * 100))
const pieceStyle = computed(() => {
  const puzzle = challenge.value
  if (!puzzle) return {}
  return {
    width: `${(puzzle.piece_width / puzzle.image_width) * 100}%`,
    left: `${(position.value / travel.value) * (1 - puzzle.piece_width / puzzle.image_width) * 100}%`,
    top: `${(puzzle.piece_top / puzzle.image_height) * 100}%`,
  }
})
let activePointer: number | null = null
let startX = 0
let startedAt = 0
let expiresAt = 0
let observer: ResizeObserver | undefined
let activeRequest: AbortController | undefined
let disposed = false

function resetDrag(): void {
  const previous = activePointer
  activePointer = null
  if (previous !== null && thumb.value?.hasPointerCapture(previous)) thumb.value.releasePointerCapture(previous)
  dragging.value = false
  position.value = 0
  startedAt = 0
}

function errorText(caught: unknown): string {
  if (isAxiosError<{ detail?: unknown }>(caught)) {
    const detail = caught.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (typeof detail === 'object' && detail !== null && 'message' in detail && typeof detail.message === 'string')
      return detail.message
    if (caught.response?.status === 422) return '验证数据不正确，请重新获取拼图。'
  }
  return '验证服务暂时不可用，请稍后重试。'
}

async function loadChallenge(): Promise<void> {
  if (verifying.value) return
  activeRequest?.abort()
  const request = new AbortController()
  activeRequest = request
  resetDrag()
  challenge.value = null
  error.value = ''
  loading.value = true
  try {
    const result = await requestHumanChallenge(props.email, request.signal)
    if (disposed || request.signal.aborted) return
    challenge.value = result
    expiresAt = Date.now() + result.expires_in * 1000
  } catch (caught: unknown) {
    if (!disposed && !isCancel(caught)) error.value = errorText(caught)
  } finally {
    if (!disposed && !request.signal.aborted) loading.value = false
  }
}

async function verifyPosition(): Promise<void> {
  const puzzle = challenge.value
  if (!puzzle || busy.value) return
  if (Date.now() >= expiresAt) {
    error.value = '拼图已过期，请重新获取。'
    resetDrag()
    return
  }
  const request = new AbortController()
  activeRequest = request
  verifying.value = true
  error.value = ''
  try {
    const result = await verifyHumanChallenge(
      {
        email: props.email,
        challenge_id: puzzle.challenge_id,
        distance: (position.value / travel.value) * (puzzle.image_width - puzzle.piece_width),
        duration_ms: Math.max(0, Math.round(performance.now() - startedAt)),
      },
      request.signal,
    )
    if (!disposed) emit('verified', result)
  } catch (caught: unknown) {
    if (!disposed && !isCancel(caught)) {
      error.value = errorText(caught)
      resetDrag()
    }
  } finally {
    if (!disposed) verifying.value = false
  }
}

function close(): void {
  if (!verifying.value) emit('close')
}

function pointerDown(event: PointerEvent): void {
  if (busy.value || !challenge.value || activePointer !== null || !event.isPrimary || event.button !== 0) return
  event.preventDefault()
  activePointer = event.pointerId
  startX = event.clientX - position.value
  startedAt = performance.now()
  dragging.value = true
  error.value = ''
  thumb.value?.focus()
  thumb.value?.setPointerCapture(event.pointerId)
}

function pointerMove(event: PointerEvent): void {
  if (event.pointerId !== activePointer || !dragging.value) return
  position.value = Math.max(0, Math.min(travel.value, event.clientX - startX))
}

function pointerUp(event: PointerEvent): void {
  if (event.pointerId !== activePointer) return
  pointerMove(event)
  activePointer = null
  dragging.value = false
  if (thumb.value?.hasPointerCapture(event.pointerId)) thumb.value.releasePointerCapture(event.pointerId)

  if (position.value > 0) void verifyPosition()
  else resetDrag()
}

function pointerCancel(event: PointerEvent): void {
  if (event.pointerId === activePointer) resetDrag()
}

function keyDown(event: KeyboardEvent): void {
  if (busy.value || !challenge.value || dragging.value) return
  if (!['ArrowRight', 'ArrowLeft', 'Home', 'End', 'Enter', ' '].includes(event.key)) return
  event.preventDefault()
  if (!startedAt) startedAt = performance.now()
  const step = (travel.value / 100) * (event.shiftKey ? 10 : 1)
  if (event.key === 'ArrowRight') position.value = Math.min(travel.value, position.value + step)
  if (event.key === 'ArrowLeft') position.value = Math.max(0, position.value - step)
  if (event.key === 'Home') position.value = 0
  if (event.key === 'End') position.value = travel.value
  if (event.key === 'Enter' || event.key === ' ') void verifyPosition()
}

onMounted(() => {
  dialog.value?.showModal()
  observer = new ResizeObserver(() => {
    if (!track.value || !thumb.value) return
    const nextTravel = Math.max(1, track.value.clientWidth - thumb.value.offsetWidth - 8)
    if (travel.value !== nextTravel) {
      travel.value = nextTravel
      if (!verifying.value) resetDrag()
    }
  })
  if (track.value) observer.observe(track.value)
  void loadChallenge()
})

onBeforeUnmount(() => {
  disposed = true
  activeRequest?.abort()
  observer?.disconnect()
  dialog.value?.close()
})
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="verification-dialog" aria-labelledby="verification-title" @cancel.prevent="close">
      <header class="dialog-header">
        <h2 id="verification-title">安全验证</h2>
        <div class="dialog-actions">
          <button
            class="close-button"
            type="button"
            aria-label="刷新拼图"
            title="刷新拼图"
            :disabled="busy || dragging"
            @click="loadChallenge"
          >
            <AuthIcon name="refresh" />
          </button>
          <button class="close-button" type="button" aria-label="关闭人机验证" :disabled="verifying" @click="close">
            <AuthIcon name="close" />
          </button>
        </div>
      </header>
      <div class="puzzle-area" :aria-busy="busy">
        <p class="puzzle-instruction">拖动拼图，对齐缺口</p>
        <div
          v-if="challenge"
          class="puzzle-image"
          :style="{ aspectRatio: `${challenge.image_width} / ${challenge.image_height}` }"
        >
          <img
            class="puzzle-background"
            :src="challenge.background_image"
            alt="带有拼图缺口的验证图片"
            draggable="false"
            @error="error = '图片加载失败，请重新获取拼图。'"
          />
          <img class="puzzle-piece" :src="challenge.piece_image" alt="" :style="pieceStyle" draggable="false" />
        </div>
        <div v-else class="puzzle-placeholder" role="status">{{ loading ? '正在加载拼图…' : '请重新获取拼图' }}</div>
        <div ref="track" class="slider-track" :class="{ dragging }">
          <div class="slider-fill" :style="{ width: `${position + 44}px` }" aria-hidden="true"></div>
          <span class="track-label" aria-hidden="true">{{ verifying ? '正在校验…' : '按住滑块拖动' }}</span>
          <button
            ref="thumb"
            class="slider-thumb"
            type="button"
            role="slider"
            aria-label="移动拼图"
            aria-describedby="slider-keyboard"
            aria-valuemin="0"
            aria-valuemax="100"
            :aria-valuenow="percentage"
            :disabled="busy || !challenge"
            :style="{ transform: `translateX(${position}px)` }"
            @pointerdown="pointerDown"
            @pointermove="pointerMove"
            @pointerup="pointerUp"
            @pointercancel="pointerCancel"
            @lostpointercapture="pointerCancel"
            @keydown="keyDown"
          >
            <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path
                d="m9 6 6 6-6 6"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
          </button>
        </div>
      </div>
      <p v-if="error" class="verification-error" role="alert">{{ error }}</p>

      <span id="slider-keyboard" class="sr-only">方向键移动拼图，按住 Shift 加速，回车提交。</span>
    </dialog>
  </Teleport>
</template>

<style scoped>
.verification-dialog {
  width: min(400px, calc(100vw - 24px));
  max-height: calc(100svh - 24px);
  overflow-y: auto;
  padding: 20px;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  color: #172033;
  background: white;
  box-shadow: 0 24px 80px #17203330;
}
.verification-dialog[open] {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.verification-dialog::backdrop {
  background: #17203366;
  backdrop-filter: blur(3px);
}
.dialog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
h2 {
  margin: 0;
  font-size: 20px;
}
.close-button {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border-color: transparent;
  color: #64748b;
  font-size: 25px;
}
.close-button:hover {
  background: #f1f5f9;
}
.puzzle-area {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
.puzzle-instruction {
  margin: 0;
  color: #526480;
  font-size: 13px;
}
.puzzle-image {
  position: relative;
  width: 100%;
  overflow: hidden;
  border-radius: 8px;
  background: #e8edf5;
  user-select: none;
}
.puzzle-background {
  display: block;
  width: 100%;
  height: 100%;
}
.puzzle-piece {
  position: absolute;
  height: auto;
  filter: drop-shadow(0 1px 2px #0008);
  pointer-events: none;
}
.puzzle-placeholder {
  display: grid;
  place-items: center;
  aspect-ratio: 2;
  border-radius: 8px;
  background: #f1f5f9;
  color: #64748b;
  font-size: 13px;
}
.slider-track {
  position: relative;
  height: 52px;
  border-radius: 8px;
  background: #e8edf5;
  overflow: hidden;
  user-select: none;
}
.slider-fill {
  position: absolute;
  inset: 0 auto 0 0;
  max-width: 100%;
  background: #dbeafe;
  transition: width 140ms ease;
}
.track-label {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  padding-left: 40px;
  color: #526480;
  font-size: 13px;
  pointer-events: none;
}
.slider-thumb {
  position: absolute;
  left: 4px;
  top: 4px;
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  padding: 0;
  border: 1px solid #c7d7ef;
  border-radius: 6px;
  background: white;
  color: #2459c4;
  box-shadow: 0 2px 6px #17203312;
  cursor: grab;
  touch-action: none;
  transition: transform 140ms ease;
}
.slider-thumb svg {
  width: 24px;
  height: 24px;
}
.dragging .slider-thumb {
  cursor: grabbing;
}
.dragging .slider-thumb,
.dragging .slider-fill {
  transition: none;
}
.slider-thumb:disabled {
  opacity: 0.6;
  cursor: default;
}
.slider-thumb:focus-visible {
  outline: 2px solid #2459c4;
  outline-offset: -4px;
}
.verification-error {
  margin: 0;
  padding: 10px;
  border-radius: 8px;
  background: #fef2f2;
  color: #991b1b;
  font-size: 13px;
  line-height: 1.6;
}
.dialog-actions {
  display: flex;
  gap: 4px;
}
@media (prefers-reduced-motion: reduce) {
  .slider-thumb,
  .slider-fill {
    transition: none;
  }
}
</style>
