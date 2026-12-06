/**
 * 变更波及分析的**章节聚合索引**（13.5 期 T205）。
 *
 * `GET /impact` 的响应里有三份数据：种子（`seeds`）、扩散路径（`paths`）、
 * 受影响实体（`entities`）。本期有三处都要用它们的**交叉视图**：
 *
 * - ① 章节树节点要显示「该章节下有哪些实体标签」+「是种子还是第几跳」；
 * - ② 实体表要显示「传导路径」的可读章节名链；
 * - ③ 实体表的溯源列要显示可读章节名而不是裸 id。
 *
 * 三处各写一份 join 会重复三遍，且组件文件会破 400 行阈值
 * （`specs/验证约定.md` §4.3）。这里抽成**纯函数模块**。
 *
 * **纯函数**：不碰 antd、不碰 DOM、不发请求、不改入参。
 * 与 12.8 期 `structuredPoints.ts` / 12.9 期 `aiProgress.ts` 同款拆法。
 *
 * **入参防御**：`data` 允许为 `null` / `undefined`，其下的
 * `paths` / `seeds` / `entities` 允许为 `undefined`——兜底**在函数内部做**，
 * 不要求调用方先判空（评审意见 P2-3）。
 */

import type {
  Chapter,
  ImpactPath,
  ImpactSeedSource,
  ImpactStrength,
  IncrementalImpactResult,
} from '../api'

/**
 * 实体标签的**固定展示顺序**。
 *
 * 用固定顺序而不是 `Set` 的插入序：标签来自实体表的不同章节，
 * 插入序会随数据变化——同一个章节的标签在两次渲染里顺序不同，
 * e2e 断言与用户视觉都会不稳。
 */
const LABEL_ORDER = ['changed', 'affected', 'unchanged', 'new'] as const

/**
 * `max_hops` 缺失时的兜底值。
 *
 * 后端 `ImpactStatsOut.max_hops` 一定有值（1~3），这里是**防御**：
 * 类型上它是 `number`，但调用方可能传了手搓的测试对象。
 */
const DEFAULT_MAX_HOPS = 3

/** 一个章节的聚合视图。 */
export interface ChapterAggregate {
  /** 章节 id。 */
  chapterId: number
  /** 章节标题（`seeds` / `paths` 两处来源合并）。 */
  title: string
  /** 该章节下命中实体的标签集合（去重，按 `LABEL_ORDER` 排序）。 */
  labels: string[]
  /** 种子来源；**非种子章节为 `null`**。 */
  seedSource: ImpactSeedSource | null
  /** 命中跳数：种子是 `0`，被扩散到的是 `>= 1`。 */
  hops: number
  /** 路径强度；**种子章节为 `null`**（种子没有路径）。 */
  strength: ImpactStrength | null
  /**
   * 传导链（章节 id 序列，从种子到本章）。
   *
   * 种子章节 = `[自己]`；**回溯断链时为 `null`**（调用方降级显示
   * `via_chapters` 的两段原始 id，见 AC-336）。
   */
  chain: number[] | null
}

/** 把入参里的数组字段统一兜底成数组（`null` / `undefined` → `[]`）。 */
function listOf<T>(value: T[] | undefined | null): T[] {
  return value ?? []
}

/**
 * 每个章节的**最佳路径**：`to_chapter_id` → 置信度最高的那条。
 *
 * **口径必须与后端 `resolve_entities` 的 `best_path` 一致**：
 * 同一章节被多条路径命中时取 `path_confidence` 最大者，
 * 否则前端展示的跳数 / 强度会与后端算出的对不上。
 */
function buildBestPathMap(paths: ImpactPath[]): Map<number, ImpactPath> {
  const best = new Map<number, ImpactPath>()
  for (const path of paths) {
    const current = best.get(path.to_chapter_id)
    if (current === undefined || path.path_confidence > current.path_confidence) {
      best.set(path.to_chapter_id, path)
    }
  }
  return best
}

/**
 * 章节 id → 标题（`paths` + `seeds` 两处来源合并）。
 *
 * **为什么两处都要**：扩散路径里有 `from_chapter_title` / `to_chapter_title`，
 * 种子里有 `chapter_title`——某些章节只出现在其中一处
 * （比如种子没有出边、或某章只作为路径终点出现）。
 *
 * 入参为 `null` / `undefined` / 空数组时返回**空 Map**，不抛异常。
 */
export function buildTitleMap(
  data: IncrementalImpactResult | null | undefined,
): Map<number, string> {
  const titles = new Map<number, string>()
  for (const path of listOf(data?.paths)) {
    if (path.from_chapter_id && path.from_chapter_title) {
      titles.set(path.from_chapter_id, path.from_chapter_title)
    }
    if (path.to_chapter_id && path.to_chapter_title) {
      titles.set(path.to_chapter_id, path.to_chapter_title)
    }
  }
  // 种子覆盖路径：种子的 `chapter_title` 是引擎直接给的，更权威。
  for (const seed of listOf(data?.seeds)) {
    if (seed.chapter_id && seed.chapter_title) {
      titles.set(seed.chapter_id, seed.chapter_title)
    }
  }
  return titles
}

/**
 * 回溯传导链：从 `chapterId` 沿最佳路径一路向上找种子。
 *
 * @param chapterId 起点章节 id
 * @param paths 扩散路径全集
 * @param seedIds 种子章节 id 集合
 * @param maxHops 跳数上限（来自 `data.stats.max_hops`）
 * @returns 章节 id 序列（种子 → … → `chapterId`）；**断链 / 超限时返回 `null`**
 *
 * **深度上限由 `maxHops + 1` 推导**，不写死 4（AC-336）：
 * 种子占 1 段，每一跳多 1 段，所以 `maxHops = 3` 时最长 4 段。
 * 写死 4 在 `max_hops` 被调小时会**多显示**不该存在的章节。
 *
 * **为什么断链返回 `null` 而不是尽力而为的短链**：断链意味着
 * 「这条路径的祖先不在数据里」——硬拼出来的链会**骗用户**
 * （看起来像是从某个种子扩散来的）。返回 `null` 让调用方降级成
 * `via_chapters` 的两段原始 id（AC-336）。
 */
export function traceChain(
  chapterId: number,
  paths: ImpactPath[] | undefined | null,
  seedIds: Set<number> | ReadonlySet<number>,
  maxHops: number,
): number[] | null {
  const hops = Math.max(1, maxHops)
  const limit = hops + 1
  const best = buildBestPathMap(listOf(paths))
  const chain: number[] = []
  const visited = new Set<number>()
  let current = chapterId

  for (let step = 0; step <= hops; step += 1) {
    if (visited.has(current)) {
      // 环：同一章节重复出现 → 断链（引擎层已断环，这里是兜底）
      return null
    }
    visited.add(current)
    chain.unshift(current)
    if (chain.length > limit) {
      // 超过深度上限 → 视为断链（不返回超长链）
      return null
    }
    if (seedIds.has(current)) {
      return chain
    }
    const path = best.get(current)
    if (path === undefined) {
      // 找不到上一跳 → 断链
      return null
    }
    current = path.from_chapter_id
  }
  return null
}

/**
 * 章节树在当前筛选下**哪些节点可见**。
 *
 * **筛选口径（AND 关系）**：章节**自身**的标签集合必须**包含全部**选中的标签。
 * 「这个章节有变更，也有受影响」→ 选中「变更」+「受影响」时它才留下。
 *
 * **父节点的处理**：父节点自己没有实体标签（标签是**基线实体**的），
 * 所以父节点的「命中」= **子树里有没有命中的后代**——否则筛「变更」时
 * 所有中间层章节都被隐藏，用户看不到层级结构。
 *
 * **种子来源筛选**（13.5 期 T207）：`activeSeedSources` 非空时，
 * 章节自身必须是该来源的种子；非种子章节靠「子树里有没有该来源的种子」判定。
 * 两个维度是 **AND**：标签命中 **且** 来源命中（或该维度未启用）。
 *
 * **纯函数**：不碰 antd、不碰 DOM。放在这里而不是组件里，
 * 是为了让筛选口径**可被 node 直跑验证**（13.5 期 T206）。
 */
export function computeVisibleChapters(
  chapters: Chapter[],
  aggregateMap: Map<number, ChapterAggregate>,
  activeLabels: string[],
  activeSeedSources: string[] = [],
): Map<number, boolean> {
  const visible = new Map<number, boolean>()

  const walk = (nodes: Chapter[]): boolean => {
    let anyVisible = false
    for (const node of nodes) {
      const childVisible = walk(node.children ?? [])
      const aggregate = aggregateMap.get(node.id)
      const labels = aggregate?.labels ?? []
      const labelHit =
        activeLabels.length === 0 ||
        activeLabels.every((label) => labels.includes(label))
      const sourceHit =
        activeSeedSources.length === 0 ||
        (aggregate?.seedSource != null &&
          activeSeedSources.includes(aggregate.seedSource))
      const selfHit = labelHit && sourceHit
      const hit = selfHit || childVisible
      visible.set(node.id, hit)
      if (hit) anyVisible = true
    }
    return anyVisible
  }

  walk(chapters)
  return visible
}

/**
 * 章节 id → 它的**祖先链**（从根到父节点，不含自己）。
 *
 * **用途**：实体表 → 树联动时，要让目标章节节点**可见**就得先展开它的父级。
 * antd `Tree` 的受控 `expandedKeys` 不会自动补祖先——不补的话
 * 目标节点藏在折叠的父级里，用户看不到「高亮在哪」。
 *
 * 找不到时返回**空数组**（不抛异常）。
 */
export function findChapterParentChain(
  chapters: Chapter[],
  chapterId: number,
): number[] {
  const walk = (
    nodes: Chapter[],
    trail: number[],
  ): number[] | null => {
    for (const node of nodes) {
      if (node.id === chapterId) return trail
      const found = walk(node.children ?? [], [...trail, node.id])
      if (found !== null) return found
    }
    return null
  }
  return walk(chapters, []) ?? []
}

/**
 * 按实体标签过滤实体清单（**AND 关系**）。
 *
 * 「只看变更」+「只看受影响」→ 只剩**既有变更又有受影响**的实体。
 * 空数组（未筛选）→ 原样返回。
 */
export function filterEntitiesByLabels<T extends { label_type: string }>(
  entities: T[],
  activeLabels: string[],
): T[] {
  if (!activeLabels.length) return entities
  return entities.filter((entity) =>
    activeLabels.every((label) => entity.label_type === label),
  )
}

/**
 * 章节 → 聚合视图。
 *
 * **收录范围 = 种子 ∪ 被扩散到的章节**：
 * 既不是种子、也没被任何路径到达的章节**不进索引**——
 * 它没有标签、没有跳数、没有强度，渲染出来只是个空标题，
 * 进索引只会让调用方多判一次 `undefined`。
 *
 * 入参为 `null` / `undefined` / 空数组时返回**空 Map**，不抛异常。
 */
export function buildChapterIndex(
  data: IncrementalImpactResult | null | undefined,
): Map<number, ChapterAggregate> {
  const index = new Map<number, ChapterAggregate>()
  const paths = listOf(data?.paths)
  const seeds = listOf(data?.seeds)
  const entities = listOf(data?.entities)
  if (!paths.length && !seeds.length && !entities.length) {
    return index
  }

  const titles = buildTitleMap(data)
  const best = buildBestPathMap(paths)
  const seedIds = new Set<number>()
  const seedSourceMap = new Map<number, ImpactSeedSource>()
  const seedTitleMap = new Map<number, string>()
  for (const seed of seeds) {
    seedIds.add(seed.chapter_id)
    seedSourceMap.set(seed.chapter_id, seed.source)
    seedTitleMap.set(seed.chapter_id, seed.chapter_title)
  }

  const maxHops = data?.stats?.max_hops ?? DEFAULT_MAX_HOPS

  // 章节 → 标签集合（去重）
  const labelsByChapter = new Map<number, Set<string>>()
  for (const entity of entities) {
    const bucket = labelsByChapter.get(entity.chapter_id)
    if (bucket === undefined) {
      labelsByChapter.set(entity.chapter_id, new Set([entity.label_type]))
    } else {
      bucket.add(entity.label_type)
    }
  }

  // 收录范围：种子 ∪ 路径终点（路径起点必然是种子或上一跳的终点）
  const chapterIds = new Set<number>(seedIds)
  for (const path of paths) {
    chapterIds.add(path.to_chapter_id)
  }

  for (const chapterId of chapterIds) {
    const bestPath = best.get(chapterId)
    const isSeed = seedIds.has(chapterId)
    const labelSet = labelsByChapter.get(chapterId)
    // 显式标注 `string[]`：`LABEL_ORDER.filter` 的返回类型是**窄联合**，
    // 后面要 push 未知标签，窄类型推不出去。
    const labels: string[] = LABEL_ORDER.filter((label) => labelSet?.has(label))
    // 不在 LABEL_ORDER 里的未知标签按字母序补在后面（不丢标签）
    if (labelSet) {
      const known = new Set<string>(LABEL_ORDER)
      const unknown = [...labelSet].filter((label) => !known.has(label)).sort()
      labels.push(...unknown)
    }

    index.set(chapterId, {
      chapterId,
      title: seedTitleMap.get(chapterId) ?? titles.get(chapterId) ?? '',
      labels,
      seedSource: seedSourceMap.get(chapterId) ?? null,
      hops: isSeed ? 0 : (bestPath?.hops ?? 0),
      strength: isSeed ? null : (bestPath?.strength ?? null),
      chain: traceChain(chapterId, paths, seedIds, maxHops),
    })
  }

  return index
}

/**
 * 过滤掉「已被自动识别为种子」的章节 id（13.5.1）。
 *
 * **为什么需要这一步**：`analysis` / `draft` 通道进来的种子，用户再手动勾选
 * 只会让后端按 `manual > analysis` 把来源角标覆盖成「手动补充」——没有功能收益。
 * 树节点虽然加了 `disableCheckbox`，但 antd 勾父级时仍可能**级联**带上子节点，
 * 所以在提交给后端之前再兜一层。
 *
 * `history` 种子**不拦**：它只在打开「含历史分析」时出现，用户可能想把它固定下来。
 */
export function filterAutoSeedIds(
  chapterIds: number[],
  aggregateMap: Map<number, ChapterAggregate>,
): number[] {
  return chapterIds.filter((chapterId) => {
    const source = aggregateMap.get(chapterId)?.seedSource
    return source !== 'analysis' && source !== 'draft'
  })
}
