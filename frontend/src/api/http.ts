import axios from 'axios'

export const http = axios.create({
    baseURL: '/api/v1', // 设置基础 URL，所有请求将以 /api 开头

    // timeout: (超市), // 设置请求超时时间（可选）
    timeout: 10_000, // 设置请求超时时间为 5000 毫秒（可选）
})