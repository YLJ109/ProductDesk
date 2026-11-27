<script setup lang="ts">
withDefaults(defineProps<{ title: string; variant?: 'login' | 'reset' }>(), { variant: 'login' })
</script>

<template>
  <main :class="`${variant}-page`">
    <div :class="`${variant}-content`">
      <div :class="`${variant}-brand`">
        <img class="brand-logo" src="/brand-logo.png" alt="" width="64" height="64" />
        <span>产品工作台</span>
      </div>
      <section :class="`${variant}-card`" :aria-labelledby="`${variant}-title`">
        <h1 :id="`${variant}-title`">{{ title }}</h1>
        <slot />
      </section>
      <slot name="footer" />
    </div>
    <slot name="overlay" />
  </main>
</template>
