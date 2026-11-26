<script setup lang="ts">
import { RouterLink } from 'vue-router'
</script>

<template>
  <main class="login-page">
    <div class="login-content">
      <div class="login-brand">
        <span class="brand-mark" aria-hidden="true">P</span>
        <span>ProductDesk</span>
      </div>

      <section class="login-card" aria-labelledby="login-title">
        <p class="eyebrow">产品知识与售后工作台</p>
        <h1 id="login-title">邮箱验证码登录</h1>
        <p class="login-description">使用工作邮箱，访问你的产品与知识资料。</p>

        <!-- 本步只实现界面；接入真实接口后再启用两个操作按钮。 -->
        <form class="login-form" @submit.prevent>
          <div class="field">
            <label for="login-email">邮箱地址</label>
            <input id="login-email" name="email" type="email" autocomplete="email" required maxlength="254" placeholder="name@company.com" aria-describedby="email-help">
            <p id="email-help" class="field-help">请输入你常用的工作邮箱。</p>
          </div>

          <div class="field">
            <label for="login-code">邮箱验证码</label>
            <div class="code-row">
              <input id="login-code" name="code" type="text" inputmode="numeric" autocomplete="one-time-code" required placeholder="请输入验证码" aria-describedby="code-help">
              <button class="send-code" type="button" disabled>获取验证码</button>
            </div>
            <p id="code-help" class="field-help">请在邮箱中查看收到的验证码。</p>
          </div>

          <button class="login-submit" type="submit" disabled>登录</button>
        </form>
      </section>

      <RouterLink class="back-link" to="/products">返回产品管理</RouterLink>
    </div>
  </main>
</template>

<style scoped>
/* 本页采用现有页面的文字、背景与蓝色主操作色。 */
.login-page { min-height: 100svh; display: grid; place-items: center; padding: 48px 24px; }
.login-content { width: 100%; max-width: 460px; }
.login-brand { display: flex; align-items: center; justify-content: center; gap: 10px; margin-bottom: 28px; color: #172033; font-size: 20px; font-weight: 700; }
.brand-mark { display: grid; place-items: center; width: 36px; height: 36px; color: white; background: #2459c4; border-radius: 10px; }
.login-card { padding: 36px; border: 1px solid #e2e8f0; border-radius: 16px; background: white; box-shadow: 0 8px 32px #17203306; }
.eyebrow { margin: 0 0 12px; color: #526480; font-size: 13px; }
.login-card h1 { font-size: 25px; line-height: 1.4; }
.login-description { margin: 10px 0 28px; color: #526480; font-size: 14px; line-height: 1.7; }
.login-form { display: flex; flex-direction: column; gap: 22px; }
.field { display: flex; flex-direction: column; gap: 9px; min-width: 0; }
.field label { font-size: 14px; font-weight: 600; }
.field input { width: 100%; min-width: 0; padding: 12px; border: 1px solid #cbd5e1; border-radius: 8px; background: white; color: #172033; font: inherit; font-size: 14px; }
.field input::placeholder { color: #64748b; }
.field input:focus-visible { outline: 3px solid #93c5fd; outline-offset: 2px; }
.field-help { margin: 0; color: #526480; font-size: 12px; line-height: 1.6; }
.code-row { display: flex; gap: 10px; }
.send-code { flex-shrink: 0; font-size: 14px; }
.login-submit { padding: 12px 16px; border-color: #2459c4; background: #2459c4; color: white; font-weight: 600; }
/* 未接入接口的按钮禁用，避免产生发送或登录成功的假反馈。 */
.login-form button:disabled { opacity: 0.6; cursor: not-allowed; }
.back-link { display: block; width: fit-content; margin: 24px auto 0; color: #526480; font-size: 14px; text-decoration: none; }
.back-link:hover { color: #2459c4; text-decoration: underline; }
.back-link:focus-visible { outline: 3px solid #93c5fd; outline-offset: 4px; }
@media (max-width: 480px) {
  .login-page { padding: 32px 16px; }
  .login-card { padding: 28px 20px; }
  .code-row { flex-wrap: wrap; }
  .code-row input { flex: 1 1 140px; }
  .send-code { flex: 1 1 auto; }
}
</style>
