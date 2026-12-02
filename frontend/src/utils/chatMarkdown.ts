import MarkdownIt from 'markdown-it'
import type { KnowledgeBaseAnswerSource } from '../types/knowledgeBase'

export const chatMarkdown = new MarkdownIt({ html: false, linkify: false, breaks: true })
// 只为模型原文中的编号标题加视觉标记，不补造步骤或结论。
const renderHeading = chatMarkdown.renderer.rules.heading_open
chatMarkdown.renderer.rules.heading_open = (tokens, index, options, env, renderer) => {
  const token = tokens[index]!
  const inline = tokens[index + 1]
  const first = inline?.children?.[0]
  const step = first?.type === 'text' ? first.content.match(/^(\d+)[.、]\s*/) : null
  if (token.tag === 'h3' && step && first) {
    token.attrSet('class', 'numbered-heading')
    token.attrSet('data-step', step[1]!)
    first.content = first.content.slice(step[0].length)
  }
  return renderHeading
    ? renderHeading(tokens, index, options, env, renderer)
    : renderer.renderToken(tokens, index, options)
}
const renderText = chatMarkdown.renderer.rules.text!
chatMarkdown.renderer.rules.text = (tokens, index, options, env, renderer) => {
  const escaped = renderText(tokens, index, options, env, renderer)
  return escaped.replace(/\[(\d+)\]/g, (label, number: string) => {
    const found = (env?.sources as KnowledgeBaseAnswerSource[] | undefined)?.some(
      (source) => source.number === Number(number),
    )
    return found
      ? `<button type="button" class="inline-citation" data-source-number="${number}" aria-label="查看引用${number}">${label}</button>`
      : label
  })
}
