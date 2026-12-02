import { ref } from 'vue'
import { http } from './http'

export const chatInputMaxChars = ref(2000)

export async function loadClientConfig() {
  try {
    const { data } = await http.get<{ chat_input_max_chars: number }>('/client-config')
    if (
      Number.isInteger(data.chat_input_max_chars) &&
      data.chat_input_max_chars >= 100 &&
      data.chat_input_max_chars <= 20000
    ) {
      chatInputMaxChars.value = data.chat_input_max_chars
    }
  } catch {
    // 服务不可达时保留默认长度，提交仍由服务端最终校验。
  }
}
