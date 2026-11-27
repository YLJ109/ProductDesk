// 只允许返回本项目的邀请页面，拒绝外部网址和任意跳转地址。
export function invitationReturnPath(value: unknown): string | undefined {
  return typeof value === 'string' && /^\/invitations\/[A-Za-z0-9_-]{43}$/.test(value) ? value : undefined
}
