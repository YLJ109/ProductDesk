export function passwordError(password: string): string {
  const length = Array.from(password).length
  if (length < 8 || length > 20 || !/[A-Za-z\x21-\x2F\x3A-\x40\x5B-\x60\x7B-\x7E]/.test(password)) {
    return '密码须为 8～20 位，且至少包含一个英文字母或英文符号。'
  }
  return ''
}
