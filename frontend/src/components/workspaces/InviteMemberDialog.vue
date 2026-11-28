<script setup lang="ts">
import AppSelect from '../common/AppSelect.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { getCurrentUser } from '../../api/auth'
import { sendInvitation } from '../../api/invitations'
import type { InvitationRole } from '../../types/invitation'
import { requestError } from '../../utils/requestError'
import AppDialog from '../common/AppDialog.vue'
import AppIcon from '../common/AppIcon.vue'

const props = defineProps<{ workspaceId: string; workspaceName: string; ownerId: string }>()
const emit = defineEmits<{ close: []; busyChange: [busy: boolean] }>()
const email = ref('')
const role = ref<InvitationRole>('member')
const userId = ref('')
const loading = ref(true)
const sending = ref(false)
const error = ref('')
const sent = ref(false)
const canInviteAdmin = computed(() => userId.value === props.ownerId)
let disposed = false
onBeforeUnmount(() => {
  disposed = true
  emit('busyChange', false)
})

async function loadIdentity(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const user = await getCurrentUser()
    if (!disposed) userId.value = user.id
  } catch {
    if (!disposed) error.value = '无法确认当前账号，请重试。'
  } finally {
    if (!disposed) loading.value = false
  }
}
onMounted(loadIdentity)

async function submit(): Promise<void> {
  if (sending.value || loading.value || !userId.value || sent.value) return
  sending.value = true
  emit('busyChange', true)
  error.value = ''
  try {
    await sendInvitation(props.workspaceId, { email: email.value.trim(), role: role.value })
    if (!disposed) sent.value = true
  } catch (cause: unknown) {
    if (!disposed)
      error.value = requestError(
        cause,
        '邮件投递结果未能确认，请先检查收件箱或垃圾邮件，再决定是否重试。',
        '请检查邮箱和邀请角色。',
      )
  } finally {
    if (!disposed) {
      sending.value = false
      emit('busyChange', false)
    }
  }
}
</script>

<template>
  <AppDialog :open="true" title="邀请成员" :busy="sending" @close="emit('close')">
    <div v-if="sent" class="sent-state">
      <AppIcon name="mail" />
      <p role="status">邀请邮件已提交至 {{ email.trim() }}，等待对方接受。</p>
      <button type="button" class="primary-button" @click="emit('close')">完成</button>
    </div>
    <form v-else class="invite-form" :aria-busy="sending || loading" @submit.prevent="submit">
      <p class="space-name">{{ workspaceName }}</p>
      <p v-if="error" class="form-error" role="alert">{{ error }}</p>
      <button v-if="!loading && !userId" type="button" @click="loadIdentity">重新加载账号</button>
      <fieldset :disabled="loading || sending || !userId">
        <legend class="sr-only">邀请信息</legend>
        <div class="field">
          <label for="invite-email"><AppIcon name="mail" />受邀邮箱</label>
          <input
            id="invite-email"
            v-model="email"
            type="email"
            required
            maxlength="254"
            autocomplete="off"
            placeholder="请输入邮箱"
          />
        </div>
        <div class="field">
          <label for="invite-role"><AppIcon name="shield" />成员角色</label>
          <AppSelect
            id="invite-role"
            v-model="role"
            :disabled="loading || sending || !userId"
            :options="
              canInviteAdmin
                ? [
                    { value: 'member', label: '普通成员' },
                    { value: 'admin', label: '管理员' },
                  ]
                : [{ value: 'member', label: '普通成员' }]
            "
          />
        </div>
      </fieldset>
      <div class="actions">
        <button type="button" :disabled="sending" @click="emit('close')">取消</button>
        <button type="submit" class="primary-button" :disabled="sending || loading || !userId">
          {{ sending ? '正在发送…' : '发送邀请' }}
        </button>
      </div>
    </form>
  </AppDialog>
</template>

<style scoped>
.invite-form,
fieldset,
.field,
.sent-state {
  display: flex;
  flex-direction: column;
  gap: 18px;
  min-width: 0;
}
fieldset {
  border: 0;
  margin: 0;
  padding: 0;
}
.field {
  gap: 8px;
}
label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}
input,
:deep(.app-select) {
  width: 100%;
  min-width: 0;
  padding: 11px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  font: inherit;
  background: white;
  color: #172033;
}
.space-name {
  margin: 0;
  color: #64748b;
  overflow-wrap: anywhere;
}
.form-error {
  margin: 0;
  color: #b91c1c;
  overflow-wrap: anywhere;
}
.actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}
.primary-button {
  color: white;
  background: #2459c4;
  border-color: #2459c4;
}
.sent-state p {
  margin: 0;
  overflow-wrap: anywhere;
}
.sent-state button {
  align-self: flex-end;
}
</style>
