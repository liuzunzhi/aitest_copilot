/**
 * 长耗时 AI 任务的**进度文案**（12.9 期）。
 *
 * 12.9 期：推导是同步长耗时请求，前端只能干等 1–2 分钟。
 * 后端把「正在解析第几章、这一章新增了什么」抛出来，
 * 这里负责把它变成人能读的句子。
 *
 * **为什么单独一个文件**（而不是塞进 `AiProgressLog.tsx`）：
 * 文案与格式化是纯逻辑，混进组件会让那个文件变长、也让逻辑无法单独核对。
 * 与 12.8 期的 `structuredPoints.ts` 同款拆法。
 *
 * 本文件无 JSX、无副作用、无 React 依赖。
 */

/**
 * 一章的进度行——**组件的输入契约**。
 *
 * 类型定义在本文件（而不是 API 层）：进度日志是「进度」的消费方，
 * 由它定义自己要什么形状；API 层只负责把后端 JSON 取回来。
 */
export interface AiProgressLogLine {
  index: number
  total: number
  title: string
  level: number
  new_modules: number
  new_functions: number
  new_points: number
  /** 跳过原因（后端常量原值），null 表示这一章正常处理完了。 */
  skipped_reason: string | null
}

/** 进度状态：与后端 `app/common/progress.py` 的三个取值一致。 */
export type AiProgressStatus = 'running' | 'succeeded' | 'failed'

/**
 * 跳过原因 → 中文。
 *
 * **字面量必须与后端 `app/baselines/derive.py` 的常量一致**：
 * - `EMPTY_CHAPTER_REASON` = `empty_content`
 * - `NO_STRUCTURE_REASON` = `no_structured_content`
 * - `LLM_OUTPUT_INVALID_REASON` = `llm_output_invalid`（18 期 T299b / AC-512）
 *
 * 同一批数据（推导结果抽屉的「跳过 N 章」标签、进度日志的「跳过（…）」）
 * 用两种说法会让用户以为是两回事。
 * 抽屉那边**从本文件引入**，从「两份字面量靠约定保持一致」
 * 变成「只有一份，不可能漂」。
 *
 * **R19**：`llm_output_invalid` 必须映射中文「模型输出非法」，
 * 不把内部原码摆上界面（进度日志 / 结果抽屉共用这份词典）。
 */
export const SKIP_REASON_LABEL: Record<string, string> = {
  empty_content: '空章节',
  no_structured_content: '无结构化内容',
  llm_output_invalid: '模型输出非法',
}

/** 终态集合——与后端 `TERMINAL_STATUSES` 对齐。 */
export const TERMINAL_STATUSES: readonly AiProgressStatus[] = [
  'succeeded',
  'failed',
]

/** 这个状态是不是终态（跑完了，不会再变）。 */
export function isTerminalStatus(status: string): boolean {
  return TERMINAL_STATUSES.includes(status as AiProgressStatus)
}

/**
 * 把一章的进度排成一行。
 *
 * 正常：`第 3/12 章 · 4.2 登录失败次数限制 → 新增 1 模块 2 功能`
 * 跳过：`第 5/12 章 · 附录 A · 跳过（空章节）`
 *
 * **用「新增」不用「抽出」**：跨章节同名模块按名字合并，只有第一次出现
 * 才算新增。写「抽出」会与计数对不上——第 2 章的模型确实吐出了「登录模块」，
 * 但它在第 1 章已经出现过，这一章的增量是 0。
 *
 * 章节标题**原样输出**：原文标题自带 `4.2` 这样的编号，
 * 前端不再拼层级号（拼了会变成「1.1 1.1 引言」）。
 * `level` 只用来做缩进，不参与文案。
 */
export function formatProgressLine(line: AiProgressLogLine): string {
  const head = `第 ${line.index}/${line.total} 章 · ${line.title}`
  if (line.skipped_reason) {
    const reason = SKIP_REASON_LABEL[line.skipped_reason] ?? line.skipped_reason
    return `${head} · 跳过（${reason}）`
  }
  return `${head} → 新增 ${line.new_modules} 模块 ${line.new_functions} 功能`
}

/** 底部状态条：`已完成 3/12 章`。 */
export function buildProgressSummary(total: number, completed: number): string {
  return `已完成 ${completed}/${total} 章`
}
