/**
 * 结构化字段（界面元素 / 约束条件 / 预期结果）的**文本解析**。
 *
 * 12.8 期：详情面板要把这三字段从「一整块文本」变成「逐条带序号」，
 * 前端得先把文本拆成条目。这里只做**纯逻辑**，不碰渲染。
 *
 * **为什么单独一个文件**（而不是塞进 `BaselineDetailPanel.tsx`）：
 * 解析规则是正则密集的代码，混进面板会让那个文件破 400 行阈值
 * （`specs/验证约定.md` §4.3）。本文件无 JSX、无副作用、无 React 依赖。
 */

/**
 * **行首**编号前缀（剥离用）。
 *
 * 四种写法都认：`1.` `1、` `1)` `（1）`。
 *
 * **`.` 后面必须是空白或非数字字符**——这是防误伤的关键：
 * 「v2.0 支持邮箱」「3.5 秒内完成」里的 `2.` / `3.` 后面跟的是数字，
 * 因此**不构成编号**，整段保持原样。
 */
const LEADING_NO =
  /^(?:\d{1,2}[.．](?:\s+|(?=[^\d\s]))|\d{1,2}[、)）]\s*|[（(]\d{1,2}[)）]\s*)/

/**
 * **行内**编号匹配点（切分用）。
 *
 * 规则与 `LEADING_NO` 同源，只是 `.` 后用零宽断言（切分点本身不吃掉空白，
 * 空白交给后续的 trim）。
 *
 * 带括号的形式 `（1）` 整体匹配——因为正则从左往右扫描，
 * 位置 0 的「（」先被分支命中，不会退化成「3）」那种半个括号。
 */
const INLINE_NO =
  /(?:\d{1,2}[.．](?=\s|[^\d\s])|\d{1,2}[、)）]|[（(]\d{1,2}[)）])/g

/**
 * 把一行按行内编号切成多片。
 *
 * **命中不足 2 个编号时原样返回**——单个编号不构成「分点」，
 * 切了反而多出一个空条目。
 */
function splitInlineNumbers(line: string): string[] {
  const matches = [...line.matchAll(INLINE_NO)]
  if (matches.length < 2) return [line]
  const parts: string[] = []
  let cursor = 0
  for (const match of matches) {
    const at = match.index ?? 0
    parts.push(line.slice(cursor, at))
    cursor = at + match[0].length
  }
  parts.push(line.slice(cursor))
  return parts
}

/**
 * 解析结构化字段 → 条目数组。
 *
 * **两级拆分**（spec §3.1）：
 * 1. 先按换行拆行；
 * 2. 每行剥掉行首编号；行内命中 ≥ 2 个编号时再切一刀。
 *
 * **条目数 < 2 时原样返回 `[value]`**——这是保住 12.7 期既有 e2e
 * 逐字断言的唯一手段（`to_have_text("用户名输入框、密码输入框、登录按钮")`
 * 不能因为外层多包一个序号而失配）。调用方据此决定「拆」还是「不拆」。
 *
 * 渲染时的序号**统一重排为 1..n**，不沿用原文编号——
 * 原文可能从 `3.` 起、可能跳号，沿用会让序号出现「缺号」，看着像丢内容。
 */
export function parseStructuredPoints(value: string): string[] {
  const lines = value
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
  const items: string[] = []
  for (const line of lines) {
    for (const part of splitInlineNumbers(line)) {
      const text = part.replace(LEADING_NO, '').trim()
      if (text) items.push(text)
    }
  }
  return items.length >= 2 ? items : [value]
}
