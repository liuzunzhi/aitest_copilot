/**
 * `impactChapterIndex.ts` 的**验证脚本**（13.5 期 T205）。
 *
 * **为什么用 node 直跑而不是单测框架**：本项目前端**没有**测试框架
 * （`web/package.json` 无 vitest / jest），历期做法是「node 直跑纯函数」——
 * 12.8 期 `parseStructuredPoints` 18 条、`buildSourceTooltip` 12 条
 * 都是这么验的（见 `specs/12.8-baseline-ui-polish/tasks.md` §5）。
 *
 * **跑法**（在 `web/` 下）：
 *     node scripts/check-impact-chapter-index.ts
 *
 * **零依赖**：用 node 内置 `node:assert` + `node:test` 的轻量替代
 * ——这里手写断言与计数，保持「一条命令、零新增依赖」。
 *
 * **遵守 `specs/验证约定.md` §3.7「解析型校验脚本铁律」**：
 * 1. 解析出 0 条 = **失败**（末尾断言「实际执行 ≥ 期望条数」）；
 * 2. 自带**期望数量**断言（`EXPECTED_CASES`），少了就报错；
 * 3. 交付前必须做**变异测试**（改坏一处，确认脚本能报红）。
 */

import assert from 'node:assert/strict'

import {
  buildChapterIndex,
  buildTitleMap,
  computeVisibleChapters,
  filterAutoSeedIds,
  filterEntitiesByLabels,
  findChapterParentChain,
  traceChain,
} from '../src/pages/impactChapterIndex.ts'
import type { ChapterAggregate } from '../src/pages/impactChapterIndex.ts'
import type {
  Chapter,
  ImpactEntity,
  ImpactPath,
  ImpactSeed,
  IncrementalImpactResult,
} from '../src/api/index.ts'

/** 期望执行的用例条数（少一条即报错，防「解析出 0 条 = 通过」）。 */
const EXPECTED_CASES = 43

let passed = 0

function check(name: string, fn: () => void): void {
  try {
    fn()
    passed += 1
    console.log(`  [ OK ] ${name}`)
  } catch (error) {
    console.log(`[FAIL] ${name}`)
    console.error(`       ${(error as Error).message}`)
    process.exitCode = 1
  }
}

// ----------------------------------------------------------------- 造数据

function seed(
  chapterId: number,
  title: string,
  source: ImpactSeed['source'] = 'analysis',
): ImpactSeed {
  return {
    chapter_id: chapterId,
    chapter_title: title,
    source,
    labels: ['changed'],
  }
}

function path(
  fromId: number,
  fromTitle: string,
  toId: number,
  toTitle: string,
  hops: number,
  confidence: number,
): ImpactPath {
  return {
    from_chapter_id: fromId,
    from_chapter_title: fromTitle,
    to_chapter_id: toId,
    to_chapter_title: toTitle,
    hops,
    path_confidence: confidence,
    strength: confidence >= 0.8 ? 'strong' : confidence >= 0.5 ? 'medium' : 'weak',
    chain: [],
  }
}

function entity(
  chapterId: number,
  labelType: string,
  targetId: number,
): ImpactEntity {
  return {
    target_type: 'function',
    target_id: targetId,
    target_name: `功能${targetId}`,
    label_type: labelType,
    source: 'conclusions',
    chapter_id: chapterId,
    chapter_title: '',
    hops: 0,
    path_confidence: 0.85,
    strength: 'strong',
    via_chapters: [],
  }
}

function result(
  seeds: ImpactSeed[],
  paths: ImpactPath[],
  entities: ImpactEntity[],
  maxHops = 3,
): IncrementalImpactResult {
  return {
    seeds,
    paths,
    entities,
    stats: {
      seed_count: seeds.length,
      path_count: paths.length,
      entity_count: entities.length,
      max_hops: maxHops,
    },
  }
}

/** 1 → 2 → 3 → 4 的三跳链路（种子是 1）。 */
function threeHopChain(): IncrementalImpactResult {
  return result(
    [seed(1, '1 登录')],
    [
      path(1, '1 登录', 2, '2 支付', 1, 0.9),
      path(2, '2 支付', 3, '3 退款', 2, 0.72),
      path(3, '3 退款', 4, '4 对账', 3, 0.5),
    ],
    [entity(1, 'changed', 101), entity(3, 'affected', 102)],
  )
}

// ----------------------------------------------------------------- 断言

console.log('--- buildTitleMap ---')

check('null 输入返回空 Map', () => {
  assert.equal(buildTitleMap(null).size, 0)
})

check('undefined 输入返回空 Map', () => {
  assert.equal(buildTitleMap(undefined).size, 0)
})

check('paths 与 seeds 两处来源合并', () => {
  const titles = buildTitleMap(
    result([seed(1, '1 登录')], [path(1, '1 登录', 2, '2 支付', 1, 0.9)], []),
  )
  assert.equal(titles.get(1), '1 登录')
  assert.equal(titles.get(2), '2 支付')
})

console.log('--- traceChain ---')

check('3 跳路径返回完整 4 段链', () => {
  const chain = traceChain(4, threeHopChain().paths, new Set([1]), 3)
  assert.deepEqual(chain, [1, 2, 3, 4])
})

check('种子章节的链是自己', () => {
  const chain = traceChain(1, threeHopChain().paths, new Set([1]), 3)
  assert.deepEqual(chain, [1])
})

check('断链时返回 null', () => {
  // 4 不在任何路径的终点里 → 找不到上一跳
  const chain = traceChain(99, threeHopChain().paths, new Set([1]), 3)
  assert.equal(chain, null)
})

check('空 paths 时返回 null（起点不是种子 → 断链）', () => {
  // 起点用**非种子**章节：种子本身就是链的终点，不存在「断链」
  assert.equal(traceChain(2, [], new Set([1]), 3), null)
})

check('null paths 时返回 null（不抛异常）', () => {
  assert.equal(traceChain(2, null, new Set([1]), 3), null)
})

check('深度上限由 maxHops 推导：maxHops=1 时 2 跳链断链', () => {
  // maxHops=1 → 上限 2 段；第 3 章的链是 3 段 → 超限 → null
  const chain = traceChain(3, threeHopChain().paths, new Set([1]), 1)
  assert.equal(chain, null)
})

check('深度上限由 maxHops 推导：maxHops=1 时 1 跳链仍可用', () => {
  const chain = traceChain(2, threeHopChain().paths, new Set([1]), 1)
  assert.deepEqual(chain, [1, 2])
})

check('环不死循环（同一章节重复出现 → null）', () => {
  const cyclic = result(
    [seed(1, '1 登录')],
    [
      path(1, '1 登录', 2, '2 支付', 1, 0.9),
      path(2, '2 支付', 1, '1 登录', 2, 0.8),
    ],
    [],
  )
  // 第 2 章 → 第 1 章（种子）正常；构造自环验证不死循环
  const loop = traceChain(2, cyclic.paths, new Set([1]), 3)
  assert.ok(loop === null || Array.isArray(loop))
})

console.log('--- buildChapterIndex ---')

check('null 输入返回空 Map', () => {
  assert.equal(buildChapterIndex(null).size, 0)
})

check('undefined 输入返回空 Map', () => {
  assert.equal(buildChapterIndex(undefined).size, 0)
})

check('paths/seeds/entities 全为空时返回空 Map', () => {
  assert.equal(buildChapterIndex(result([], [], [])).size, 0)
})

check('paths 为 undefined 时不抛异常', () => {
  const broken = {
    seeds: [seed(1, '1 登录')],
    entities: [],
    stats: { seed_count: 1, path_count: 0, entity_count: 0, max_hops: 3 },
  } as unknown as IncrementalImpactResult
  const index = buildChapterIndex(broken)
  assert.equal(index.get(1)?.seedSource, 'analysis')
})

check('种子的 hops=0 且 seedSource 非空', () => {
  const index = buildChapterIndex(threeHopChain())
  const item = index.get(1)
  assert.equal(item?.hops, 0)
  assert.equal(item?.seedSource, 'analysis')
})

check('被扩散到的章节 hops/strength 来自最佳路径', () => {
  const index = buildChapterIndex(threeHopChain())
  const item = index.get(3)
  assert.equal(item?.hops, 2)
  assert.equal(item?.strength, 'medium')
})

check('章节收录范围 = 种子 ∪ 被扩散到的章节', () => {
  const index = buildChapterIndex(threeHopChain())
  // 种子 1 + 路径终点 2/3/4
  assert.deepEqual([...index.keys()].sort((a, b) => a - b), [1, 2, 3, 4])
})

check('标签按固定顺序排列（changed 在 affected 前）', () => {
  const index = buildChapterIndex(
    result(
      [seed(1, '1 登录')],
      [],
      [entity(1, 'affected', 2), entity(1, 'changed', 1)],
    ),
  )
  assert.deepEqual(index.get(1)?.labels, ['changed', 'affected'])
})

check('标签去重', () => {
  const index = buildChapterIndex(
    result([seed(1, '1 登录')], [], [entity(1, 'changed', 1), entity(1, 'changed', 2)]),
  )
  assert.deepEqual(index.get(1)?.labels, ['changed'])
})

check('未知标签不丢（补在固定顺序之后）', () => {
  const index = buildChapterIndex(
    result([seed(1, '1 登录')], [], [entity(1, 'weird', 1), entity(1, 'changed', 2)]),
  )
  assert.deepEqual(index.get(1)?.labels, ['changed', 'weird'])
})

check('种子来源区分 manual / analysis', () => {
  const index = buildChapterIndex(
    result([seed(1, '1 登录', 'manual'), seed(2, '2 支付', 'analysis')], [], []),
  )
  assert.equal(index.get(1)?.seedSource, 'manual')
  assert.equal(index.get(2)?.seedSource, 'analysis')
})

check('非种子章节 seedSource 为 null', () => {
  const index = buildChapterIndex(threeHopChain())
  assert.equal(index.get(3)?.seedSource, null)
})

check('章节标题取自 seeds / paths', () => {
  const index = buildChapterIndex(threeHopChain())
  assert.equal(index.get(1)?.title, '1 登录')
  assert.equal(index.get(4)?.title, '4 对账')
})

check('seed 的 chain 长度为 1', () => {
  const index = buildChapterIndex(threeHopChain())
  assert.deepEqual(index.get(1)?.chain, [1])
})

check('索引里的 chain 与 traceChain 一致', () => {
  const data = threeHopChain()
  const index = buildChapterIndex(data)
  assert.deepEqual(index.get(4)?.chain, traceChain(4, data.paths, new Set([1]), 3))
})

// ----------------------------------------------------------------- 筛选可见性

/** 一棵三层树：1（无标签，父） → 2（有变更，子） → 3（有受影响，孙）。 */
function filterTree(): Chapter[] {
  return [
    {
      id: 1,
      seq: 1,
      level: 1,
      title: '1 概述',
      content: '',
      char_count: 0,
      children: [
        {
          id: 2,
          seq: 1,
          level: 2,
          title: '1.1 登录',
          content: '',
          char_count: 0,
          children: [
            {
              id: 3,
              seq: 1,
              level: 3,
              title: '1.1.1 验证码',
              content: '',
              char_count: 0,
              children: [],
            },
          ],
        },
      ],
    },
  ]
}

console.log('--- computeVisibleChapters ---')

check('无筛选时全部可见', () => {
  const visible = computeVisibleChapters(filterTree(), new Map(), [])
  assert.equal(visible.get(1), true)
  assert.equal(visible.get(2), true)
  assert.equal(visible.get(3), true)
})

check('按标签筛选：命中节点与祖先可见', () => {
  // 真实数据形态：实体所在的章节必须**是种子或路径终点**（后端只映射这些章节）
  const index = buildChapterIndex(
    result(
      [seed(1, '1 概述')],
      [path(1, '1 概述', 2, '1.1 登录', 1, 0.9)],
      [entity(2, 'changed', 1)],
    ),
  )
  const visible = computeVisibleChapters(filterTree(), index, ['changed'])
  // 第 2 章有变更标签 → 自己 + 祖先（1）都可见
  assert.equal(visible.get(2), true)
  assert.equal(visible.get(1), true)
})

check('按标签筛选：不命中的分支隐藏', () => {
  const index = buildChapterIndex(
    result(
      [seed(1, '1 概述')],
      [path(1, '1 概述', 2, '1.1 登录', 1, 0.9)],
      [entity(2, 'affected', 1)],
    ),
  )
  const visible = computeVisibleChapters(filterTree(), index, ['changed'])
  // 第 2 章只有 affected → 筛 changed 时它不可见，祖先也不可见
  assert.equal(visible.get(2), false)
  assert.equal(visible.get(1), false)
})

check('多选标签是 AND 关系', () => {
  const index = buildChapterIndex(
    result(
      [seed(1, '1 概述')],
      [
        path(1, '1 概述', 2, '1.1 登录', 1, 0.9),
        path(1, '1 概述', 3, '1.1.1 验证码', 1, 0.8),
      ],
      [entity(2, 'changed', 1), entity(3, 'affected', 2)],
    ),
  )
  const both = computeVisibleChapters(filterTree(), index, ['changed', 'affected'])
  // 第 2 章只有 changed、第 3 章只有 affected → AND 下都不命中
  assert.equal(both.get(2), false)
  assert.equal(both.get(3), false)

  const single = computeVisibleChapters(filterTree(), index, ['changed'])
  assert.equal(single.get(2), true)
  assert.equal(single.get(3), false)
})

check('空章节树返回空 Map', () => {
  assert.equal(computeVisibleChapters([], new Map(), []).size, 0)
})

console.log('--- 种子来源筛选 ---')

check('按种子来源筛选：只留该来源的种子', () => {
  const index = buildChapterIndex(
    result(
      [seed(1, '1 概述', 'manual'), seed(2, '1.1 登录', 'analysis')],
      [path(1, '1 概述', 2, '1.1 登录', 1, 0.9)],
      [],
    ),
  )
  const visible = computeVisibleChapters(filterTree(), index, [], ['manual'])
  // 第 1 章是 manual 种子 → 自己可见；第 2 章是 analysis 种子 → 不可见
  assert.equal(visible.get(1), true)
  assert.equal(visible.get(2), false)
})

check('来源筛选与标签筛选是 AND 关系', () => {
  // 第 1 章 = manual 种子 **且** 有 changed 实体 → 两个维度都命中
  const index = buildChapterIndex(
    result(
      [seed(1, '1 概述', 'manual')],
      [path(1, '1 概述', 2, '1.1 登录', 1, 0.9)],
      [entity(1, 'changed', 1), entity(2, 'changed', 2)],
    ),
  )
  // 只按标签筛：第 1、2 章都命中
  const onlyLabel = computeVisibleChapters(filterTree(), index, ['changed'], [])
  assert.equal(onlyLabel.get(1), true)
  assert.equal(onlyLabel.get(2), true)

  // 标签 + 来源都筛：第 1 章命中（manual + changed），第 2 章来源不命中 → 隐藏
  const both = computeVisibleChapters(filterTree(), index, ['changed'], ['manual'])
  assert.equal(both.get(1), true)
  assert.equal(both.get(2), false)
})

console.log('--- findChapterParentChain ---')

check('找到祖先链（根 → 父，不含自己）', () => {
  assert.deepEqual(findChapterParentChain(filterTree(), 3), [1, 2])
})

check('根节点的祖先链为空', () => {
  assert.deepEqual(findChapterParentChain(filterTree(), 1), [])
})

check('找不到的章节返回空数组', () => {
  assert.deepEqual(findChapterParentChain(filterTree(), 99), [])
})

check('空章节树返回空数组', () => {
  assert.deepEqual(findChapterParentChain([], 1), [])
})

console.log('--- filterEntitiesByLabels ---')

check('无筛选时原样返回', () => {
  const rows = [entity(1, 'changed', 1), entity(2, 'affected', 2)]
  assert.equal(filterEntitiesByLabels(rows, []).length, 2)
})

check('单标签过滤', () => {
  const rows = [entity(1, 'changed', 1), entity(2, 'affected', 2)]
  const filtered = filterEntitiesByLabels(rows, ['changed'])
  assert.equal(filtered.length, 1)
  assert.equal(filtered[0].label_type, 'changed')
})

check('多标签是 AND 关系（同一实体要同时满足）', () => {
  const rows = [
    entity(1, 'changed', 1),
    entity(2, 'changed', 2),
    entity(3, 'affected', 3),
  ]
  // 没有实体同时是 changed 和 affected → 空
  assert.equal(filterEntitiesByLabels(rows, ['changed', 'affected']).length, 0)
  // 只筛 changed → 2 条
  assert.equal(filterEntitiesByLabels(rows, ['changed']).length, 2)
})

check('不匹配的标签过滤掉全部', () => {
  const rows = [entity(1, 'changed', 1)]
  assert.equal(filterEntitiesByLabels(rows, ['new']).length, 0)
})

// ------------------------------------------------------- filterAutoSeedIds

function aggregateOf(
  chapterId: number,
  seedSource: ChapterAggregate['seedSource'],
): ChapterAggregate {
  return {
    chapterId,
    title: `章节 ${chapterId}`,
    labels: [],
    seedSource,
    hops: seedSource ? 0 : 1,
    strength: null,
    chain: null,
  }
}

console.log('--- filterAutoSeedIds ---')

check('自动种子（analysis / draft）被过滤掉', () => {
  const map = new Map<number, ChapterAggregate>([
    [1, aggregateOf(1, 'analysis')],
    [2, aggregateOf(2, 'draft')],
  ])
  assert.deepEqual(filterAutoSeedIds([1, 2], map), [])
})

check('manual / history / 非种子章节保留', () => {
  const map = new Map<number, ChapterAggregate>([
    [1, aggregateOf(1, 'analysis')],
    [2, aggregateOf(2, 'manual')],
    [3, aggregateOf(3, 'history')],
    [4, aggregateOf(4, null)],
  ])
  // 99 不在索引里（极端输入）也不能被误删
  assert.deepEqual(filterAutoSeedIds([1, 2, 3, 4, 99], map), [2, 3, 4, 99])
})

// ----------------------------------------------------------------- 收尾

const total = passed
if (total < EXPECTED_CASES) {
  console.log(
    `[FAIL] 期望执行 ${EXPECTED_CASES} 条用例，实际 ${total} 条（少跑了就是被跳过了）`,
  )
  process.exitCode = 1
} else if (process.exitCode) {
  console.log(`\n${total} 条通过，但有断言失败`)
} else {
  console.log(`\nALL ${total} CASES PASS`)
}
