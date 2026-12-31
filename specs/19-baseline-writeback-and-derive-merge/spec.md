# 19 期 · 推导全局归并 · 回写 provenance 与修正 · 体验组（spec）

> **状态**：**三件套待 Review**（2026-12-30；方案稿已定稿，D1 ~ D15 全部已拍板；**首轮评审 F1 ~ F7 已按结论修完**，4 项口径已确认：R49 保留 / T310·T321 拆分 / `ck_bfp_field` 增 `'description'` / T325a·T325b 在 T324 前）。
>
> **方案稿**：`.trae/documents/19-baseline-writeback-and-derive-merge.md`（定稿；15 个决策点 D1 ~ D15 已拍板；评审 B1 ~ B6 + S1 ~ S7 已回改）。
> **输入**：`PROGRESS.md` →「19 期 · 候选清单（2026-12-30 · 项目 6/7 测试登记；原 18 期第二阶段）」`19-E1 ~ 19-E8` + 原 `P2-1 ~ P2-3` + 方案评审追加 `D15`；「20 期 · 候选清单」`20-A1 ~ 20-A4`（本期不做）。
> **基线事实**：18 期已收官（T295 ~ T305 + T303a/T303c/T303b；AC-506 ~ AC-519 通过），迁移 head = **`0045`**；后端全量 **3134 passed / 0 failed**（干净库串行）；e2e **199 tests / 197 passed / 2 failed（均存量清单）**；`npm run lint` **33 warnings / 0 errors**；契约 **21 端点 / 38 对**。
> **裁决状态**：**D1 ~ D15 全部 ✅ 已拍板**（§3.0 / §3.0.1）。执行期不得再征询；需要变更必须由用户显式提出并同步改方案稿与三件套。

---

## 0. 一句话结论表

| 问题 | 结论 |
|---|---|
| **本期做什么** | 四条主线：**A 推导全局归并**（D1 = A+B；含 D13 可复现、D14 降级）· **B 回写 provenance 与修正**（D3/D4/D5 回写不丢信息、D6/D7 来源可见与自动刷新、D8 Tag 语义）· **C 体验组**（D9 实体侧迁移、D10 丢弃/过滤口径）· **D 功能点变化/失效最小闭环**（D15 = A，不自动失效）；另含既有项 17-1/17-7 + 17-10 其余 5 组、P2-2 泛化复跑、P2-3 枚举退化评估 |
| **后端接口改不改** | **新增 1 个读端点**：`GET /api/projects/{project_id}/baselines/field-provenance?target_type=&target_id=`（纳入契约，端点 **21 → 22**）；**改 1 个既有端点内部 + 响应新增 3 个具名字段**：`POST /analyses/{analysis_id}/match-results/apply`（`writeback_provenance_count` / `writeback_source_analysis_id` / `writeback_truncated_fields`，PAIRS **38 → 39**）；`POST /new-drafts/{draft_id}/adopt` 增加可选合并参数（D15-2）；E7 复用既有 migrate 端点（**后端零改**）；D15-3 归档复用既有 PATCH（**后端零改、零迁移**）；推导链路内部改动（温度/上下文/阶段 2 归并）。旧 `POST /analyses/{id}/apply` 与 `ApplyResultOut` **零改动** |
| **表结构改不改** | **唯一迁移 `0046`**（`down_revision = "0045"`，一条迁移吃三组）：① 新表 `baseline_field_provenance`（字段级来源，逐列中文 COMMENT）；② `baseline_derives.call_count` 列（`INT UNSIGNED NOT NULL DEFAULT 0`）；③ 推导模板 V5 → **V6**（零 DDL，只追加两处，降级逐字还原 V5 / `version_no = 5`）。其余改动**零 DDL** |
| **AC 编号** | **AC-520 ~ AC-543**（**24 条，连续无缺号**；18 期收官 AC-519） |
| **任务号** | **T306 ~ T324 + T313a/T313b + T316a/T316b + T325a/T325b**（18 期收官 T305）；**规划期按「单任务 ≤ 5 文件」已完成的额外拆分**：**T310 → T310a/T310b**、**T321 → T321a ~ T321e**（见 `tasks.md` §6.1 任务号变更记录）；**T325a / T325b 在 T324 收官前执行**（方案稿 §12 约定） |
| **迁移号** | **`0046`**（head `0045` → `0046`） |
| **契约锚点** | 开工 **21 端点 / 38 对** → 收官 **22 端点 / 39 对**：T310b 更新 `EXPECTED_ENDPOINTS` / `EXPECTED_PAIRS` + `is_tracked_endpoint` 纳管 `field-provenance` + `PAIRS` 新增 `FieldProvenanceOut ↔ FieldProvenance`（9 键）+ `ImpactReviewOut` 字段对补 3 键（不新增对）+ 变异 |
| **既有测试波及** | `tests/llm/test_openai_compat.py`（`temperature` 默认不传，改断言不删用例）· `tests/e2e/test_match_writeback_ui.py`（弹窗重做）· `tests/e2e/test_match_evidence_ui.py`（已固化 → 已应用）· `tests/e2e/test_match_discard_split_ui.py`（Tab 改名）· `tests/e2e/test_match_analysis_ui.py`（章节 #id 断链兜底改「—」）· 详见 §7.1 / §7.2 |
| **红线** | **R19 ~ R49**（沿用 18 期 + 19 期新增 R45 ~ R49；**R49（D13 可复现口径）已确认保留**，2026-12-30 用户拍板） |
| **泛化边界** | **AC-532（两次推导结构一致）与 AC-536（非 Matrix 泛化）双通过**才可宣称「换文档能用」；任一不通过按 18 期收官口径处理（不宣称） |

### 0.1 本期范围一览（= 执行顺序）

| 批次 | 序 | 候选 / 问题 | 内容 | 任务 |
|---|---|---|---|---|
| 批次 1（P0） | 1 | **19-E6 / D5** | 回写字段语义校验（`api_info` 四段结构）+ 409 `MATCH_WRITEBACK_FIELD_MISMATCH` + 整批不写 | T306 |
| 批次 1 | 2 | **19-E6 / D3** | 四字段统一「保留 + 追加」+ 500 保原值截断 | T307 |
| 批次 1 | 3 | **19-E6 / D3 / B5** | 二次确认弹窗重做 + 两码分支 + `CONFIRM_REQUIRED` 退役 | T308 |
| 批次 2 | 4 | **19-E5 / D6 / B3 / S6** | 迁移 `0046`（provenance 表 + `call_count` 列 + 推导模板 V6） | T309 |
| 批次 2 | 5 | **19-E5 / D6** | 回写写 provenance + 读端点 + apply outcome 3 字段 | T310a |
| 批次 2 | 6 | **19-E5 / B6 / S3** | apply 响应 3 字段 + 契约锚点 21→22 / 38→39 + 前端类型 | T310b |
| 批次 2 | 7 | **19-E5 / B1** | 详情面板回写行级来源标注 | T311 |
| 批次 2 | 8 | **19-E5 / D7 / S2** | 基线页随回写自动刷新（事件订阅 + points 缓存） | T312 |
| 批次 2 | 9 | **19-E4 / D8** | 「已固化」→「已应用」+ Tooltip + 详情面板「已回写」标 | T313a / T313b |
| 批次 2 | 10 | **19-E7 / D9** | 功能节点「迁移到…」入口（复用既有端点） | T314 |
| 批次 2 | 11 | **19-E8 / D10** | Tab ③「丢弃与过滤」+ 类型列 + 空态摘要与截断提示 | T315 |
| 批次 2 | 12 | **19-E3 / D13 / B4** | `LLMRequest.temperature` 默认 `None` + 推导显式传 0 + 审计模型参数 | T316a / T316b |
| 批次 3 | 13 | **19-E3 / P2-1-A / S7** | 跨章上下文完整功能列表 + 预算分账 | T317 |
| 批次 3 | 14 | **19-E1 / 19-E3 / P2-1-B / S5 / B3** | 阶段 2 全局归并 + `merge_skipped` + `call_count` / 审计 + R45 | T318 |
| 批次 3 | 15 | **19-E1 / 19-E2 / B2 / S1** | 代码兜底：空模块剪枝（内容先下沉）+ 同名/明确映射窄兜底 | T319 |
| 批次 3 | 16 | **既有** | 17-1 / 17-7 `graph_path` 落点解耦 | T320 |
| 批次 3 | 17 | **既有** | 17-10 其余 5 组可读性（裸 id 兜底 / 枚举未识别兜底） | T321a ~ T321e |
| 批次 4 | 18 | **P2-2 / AC-536** | 非 Matrix 文档真实模型复跑 + 人工判定表 | T322 |
| 批次 4 | 19 | **P2-3 / AC-537** | 枚举退化评估（命中/兜底比例 + 缩窄清单） | T323 |
| 批次 4（D15 追加，T324 收官前） | 20 | **D15 / AC-542** | 功能点采纳同名防护（合并到已有点 / 仍新建 / 取消） | T325a |
| 批次 4（D15 追加，T324 收官前） | 21 | **D15 / AC-543** | 功能点归档入口 + 影响提示 | T325b |
| 批次 4 | 22 | 收官 | 全量回归 + 真实模型双文档复跑 + 红线自检 + 文档回填 | T324 |

---

## 1. 背景与问题（现状盘点，落到「文件:行号」）

| 议题 | 现状证据（已回源码核对） | 根因摘要 |
|---|---|---|
| **19-E6（P0）回写覆盖有效信息** | `app/incremental/apply.py:180-232` `plan_writeback_field`：`function_desc` 确认后 `final = "\n".join(incoming_lines)`（L215-217）**整段替换**；`WRITEBACK_SYSTEM_PROMPT`（L112-124）只说「只输出本次变更涉及的字段」，**不校验字段语义**；`app/incremental/service.py:3196-3448` `apply_match_results` 抽取（L3306）→ 计划 → 写基线（L3368）；四字段在 `baseline_functions` / `baseline_feature_points` 均为 `VARCHAR(500)`（`app/models/baseline.py`） | 回写规则**允许丢**：`function_desc` 原值消失；约束句可写进 `api_info`；写回内容无来源 |
| **19-E5 回写后不刷新 / 无来源** | `web/src/pages/ProjectDetailPage.tsx:50-51` 「Tabs 切走不卸载」，`baselineKey` 只传给 `ProjectBaselinesTab`（L231），不传 `MatchAnalysisPanel`（L251）；`web/src/pages/ProjectBaselineTree.tsx:198-201` 仅在挂载 / `projectId` / `statusFilter` 变化时 `reload()`；`:216` `if (points[functionId]) return` 命中旧缓存；回写只写纯文本四字段，无 provenance（`apply.py` 全套无写入来源行） | 基线树**不会随回写重取**；功能点缓存挡住更新；写回内容**无行级来源** |
| **19-E4「已固化」语义混叠** | `web/src/pages/MatchEntityTable.tsx:258-267` 行级 Tag 命中口径 = `status === 'active'` 的 `(target_type,target_id)`（15.6 T267 AC-448），文案「已固化」；18 期 T303b 回写提示「已应用 N 条变更并回写字段」并存（`MatchAnalysisPanel.tsx:1226-1232`） | Tag 只表示「匹配结论已应用」，不表示「内容已回写」 |
| **19-E1 空模块** | `app/baselines/derive.py:263-293` `_render_chapter_context` 只给相邻章标题 + 已产出模块名（上限 20）；`merge_same_domain_functions`（L704-808）只处理 `/path` 接口型功能；无空模块剪枝 / 模块级内容下沉 | 逐章独立调用 + 无空模块兜底 |
| **19-E2 中文名接口功能** | `app/baselines/derive.py:606-631` `is_interface_function` 要求 `/xxx` 形态（`_looks_like_api_path`）且 `children` 非空；`_find_business_function`（L647-689）三条判据均依赖 `/path` / `DOMAIN_ALIAS` / 点名 | 代码兜底抓不住中文名接口功能；模板规则 13 未遵守 |
| **19-E3 两次推导结构漂移** | `app/baselines/derive.py:979-1157` `run_derive` 逐章 N 次调用（`:1016-1157` 主循环）；`app/llm/openai_compat.py:12-13,256-271` 请求体**不传 `temperature`**、无 seed；`app/llm/schemas.py:9-14` `LLMRequest.temperature: float = 0.0`（当前未进请求体）；`:296-362` `build_user_prompt` **已是正文优先**（L313 注释 + L349-362「先尝试保住完整正文，只压缩上下文；上下文让位后正文才截」），但**上下文段无独立预算上限**（可吃掉除正文外的全部预算）、无省略数量标注 | 跨章看不见全貌 + 输出不确定 + 上下文无独立上限 / 无省略标注 |
| **19-E7 实体侧无迁移入口** | `web/src/pages/baselineTreeNodes.tsx:266-269` 迁移只在**模块**节点菜单；`:321-345` 功能节点菜单只有 新增功能点 / 编辑 / 标签 / 删除；`ProjectBaselineTreeDialogs.tsx:560-629` MigrateModal 表单顺序「目标模块 → 要迁移的功能」；`app/baselines/router.py:167-180` + `service.py:1201-1266` 已支持按模块迁移功能 id 批量并记 `moved_from_module_id` + 审计 `baseline.module.migrate` | 入口位置错，用户需绕回模块层 |
| **19-E8 丢弃/过滤口径不一致** | `app/incremental/matcher.py:490-531` 候选侧过滤 → `match_filtered`，其余 → `match_discarded`；`web/src/pages/MatchDiscardedPanel.tsx:219-236` Tab 名「未命中与丢弃」，`:264-270` 主表只渲染 `match_discarded`，过滤候选折叠在 L313-356；`MatchAnalysisPanel.tsx:1787,1942` Tab 名 | 命名与内容不一致；**后端口径正确，不改** |
| **D15 功能点变化/失效** | `app/baselines/new_drafts.py:536-576` `_adopt_feature_point`：同功能下同名功能点直接 409 `NEW_DRAFT_DUPLICATE`（无三选一）；`baselineTreeNodes.tsx:405-450` 功能点菜单只有 编辑 / 标签 / 删除（无归档）；`app/baselines/service.py:943-998` + `router.py:424-448` 功能点 PATCH **已支持 `status='archived'`**；`service.py:1153-1195` 删除为物理删 + 清 active 标签；`service.py:1324` `_active_label_count` 已有 | 结构变化会导致新旧双活；失效无人工入口；未命中≠失效 |

---

## 2. 范围

### 2.1 本期做

| # | 项 | 归属 | 交付 / 任务 |
|---|---|---|---|
| 1 | **回写不丢信息**：`api_info` 只收四段结构、不符合整批 409 `FIELD_MISMATCH`；`function_desc` 覆盖改「保留 + 追加」；500 截断保原值优先；二次确认弹窗重做（新增行 `+` 高亮 + 原值保留说明） | 19-E6 / D3 / D4 / D5 | T306 · T307 · T308 |
| 2 | **回写来源可见**：新表 `baseline_field_provenance`（每字段每片段一行，截断后片段）+ 读端点 + apply 响应 3 字段 + 详情面板**回写行级**来源标注（推导来源沿用实体级气泡，不做行级） | 19-E5 / D6 / B1 / B6 | T309 · T310a · T310b · T311 |
| 3 | **基线页随回写自动刷新**：事件订阅重取 + 清空 `points` 缓存并重取已展开功能点（不 reload / 不轮询 / 不 remount） | 19-E5 / D7 / S2 | T312 |
| 4 | **Tag 语义澄清**：「已固化」→「已应用」+ Tooltip；详情面板字段行「已回写」标（数据口径不动） | 19-E4 / D8 | T313a · T313b |
| 5 | **推导全局归并（D1 = A+B）**：模板升 V6（规则 13 强化 + 空模块禁止）+ 上下文给完整三层（模块→功能→功能点）+ 预算分账 + 阶段 2 全局归并（只合并/重命名、功能数 ≤ 阶段 1、降级 `merge_skipped`）+ 代码兜底**仅空模块剪枝 + 同名/明确映射** | 19-E1 / E2 / E3 + P2-1 / D1 / D14 | T309（模板 V6）· T317 · T318 · T319 |
| 6 | **模型可复现（D13，D1 前提）**：`LLMRequest.temperature` 默认 `None`（不传）；仅推导链路显式传 0；模型参数写进 `baseline.derive.run` 审计 JSON | 19-E3 / D13 / B4 | T316a · T316b |
| 7 | **实体侧迁移入口**：功能节点菜单加「迁移到…」，弹窗只选目标模块，复用既有 migrate 端点（**后端零改**） | 19-E7 / D9 | T314 |
| 8 | **丢弃/过滤口径澄清**：Tab ③ 改名「丢弃与过滤」+「类型」列合并两类 + 空态摘要与展开入口 + 超过 200 条截断提示 | 19-E8 / D10 | T315 |
| 9 | **既有项（D11）**：17-1 / 17-7 `graph_path` 落点解耦（T320）；17-10 其余 5 组可读性（T321a ~ T321e） | 既有 | T320 · T321a ~ T321e |
| 10 | **P2-2 非 Matrix 文档泛化复跑**（**门槛**，D12 已拍板进通过条件） | P2-2 / AC-536 | T322 |
| 11 | **P2-3 枚举退化评估**（只评估不扩主逻辑） | P2-3 / AC-537 | T323 |
| 12 | **功能点采纳同名防护（D15）**：同功能下已有同名/明确映射 active 点 → 三选一（合并到已有点 / 仍新建 / 取消）；合并 → 写旧点（保留+追加+逐行去重+500 截断）+ provenance + 标签 `changed` + 草稿指向旧点，不新建 | D15 / AC-542 | T325a |
| 13 | **功能点归档入口 + 影响提示（D15）**：功能点菜单「归档（标记失效）」→ 既有 PATCH `status='archived'`（后端零改、零迁移）；保留行 / provenance / 审计 / 历史标签；默认视图隐藏或置灰；可取消归档；确认框含「被 N 个生效标签引用 / 下游测试点/用例将不再引用」；显式删除仍独立 | D15 / AC-543 | T325b |

### 2.2 本期不做（红线，违反即返工）

| # | 不做 | 为什么 |
|---|---|---|
| N1 | 不改 18 期第一阶段已验收的行为（T295 ~ T305 的产物） | 18 期已收官；19 期是增量修复，不回头翻旧账 |
| N2 | 不做「回写自动批准 / 自动生效」 | 回写产生 `submitted` revision，审核仍在 04 期流程里 |
| N3 | 不回填存量基线字段（不批量补 `api_info`、不重算历史内容） | R20 零物理删除 / 存量不回填；存量冲突一律先问用户 |
| N4 | 不物理删除被覆盖的旧内容 | 旧内容只「保留 + 追加」（D3），不删（R20） |
| N5 | 不引入新外部依赖（不用向量库 / 不引入 LangChain 等编排框架） | 阶段 2 是一次 LLM 调用，不是工作流引擎 |
| N6 | 不把代码规则扩成主逻辑（不新增业务枚举 / 白名单 / 正则替代模型判断；**不扩 `is_interface_function` 做中文接口功能归并**） | 沿用 `specs/验证约定.md §8` 模型 vs 代码分工（R44） |
| N7 | 不做 17-5 基线快照老化 | 架构决策，需单独拍板（D11 已拍板不做） |
| N8 | 不做 17-2 ~ 17-4 跨批次 / 跨版本聚合 | 「跨批次采纳归属哪一批」语义未拍板（D11 已拍板登记不做） |
| N9 | 不做自动失效（变更文档说下线 → 自动 deprecated） | 未命中 ≠ 失效；变更文档常只覆盖增量章节（D15 已拍板，登记 **20-A1**） |
| N10 | 不做旧行失效/取代关系 + 版本留痕 | 19 期只做保留 + 追加 + provenance 高亮（**20-A2**） |
| N11 | 不做功能点合并的完整结构写路径（新点 + 旧归档指向新 + 下游重新关联） | 19 期只做三选一「合并到已有点」，不做旧→新结构迁移（**20-A3**） |
| N12 | 不做功能点换父（移到别的功能） | 需新端点 + 下游影响机制（**20-A4**） |
| H1 | 不宣称「换文档能用」（除非 AC-532 + AC-536 双通过） | 18 期收官边界声明继续有效（D12 已拍板 P2-2 进本期通过条件） |

> **20 期候选登记**：`20-A1 ~ 20-A4`（自动失效 / 旧行取代 + 版本留痕 / 功能点合并完整写路径 / 功能点换父）**只登记、不实现、不改代码**。

### 2.3 与上游的兼容约束

1. 旧 `POST /analyses/{id}/apply` 与 `ApplyResultOut` **零改动**；apply 端点**请求体不变**，响应只增字段（3 个具名扁平字段）。
2. 既有 18 期 testid（含 `match-writeback-confirm-modal/cancel/ok`）**零改名**（R29）；改断言不删用例。
3. 历史迁移 `0045` 及以前**零改动**（R22）；`0046` 降级必须逐字还原 V5 并回 `version_no = 5`。
4. `LLMRequest.temperature` 默认 `None` 时 provider 请求体**与现状逐字节一致**（不写 `temperature`）；仅推导链路显式传 0，其他任务由调用方不传（行为不变）。
5. D15-3 归档只调既有 `PATCH /baselines/feature-points/{id}` `status='archived'`（**后端零改**）；D15-2 合并沿用既有 `POST /new-drafts/{draft_id}/adopt`，仅加可选参数（默认不传 = 既有行为逐字不变）。
6. 推导阶段 2 放在既有代码兜底（`merge_same_domain_functions` / `mark_suspected_jumps` / `sink_jump_expectations`）**之前**。

---

## 3. 业务语义裁决

### 3.0 决策点表（✅ D1 ~ D15 已拍板；保留选项作决策留痕）

| # | 决策点 | 状态 | 拍板结果 | 影响面 / 落点 |
|---|---|---|---|---|
| **D1** | P2-1 选哪个方案做推导全局归并 | ✅ **已拍板** | **A+B 组合**：A = 跨章上下文给完整功能列表（N 章 = N 次）+ B = 一次全局归并（+1 次，R45 豁免）；阶段 2 只允许合并/重命名、不允许新增功能；放在既有代码兜底之前；调用数记 `baseline_derives.call_count` + 审计 JSON `model_call_count` | T316a/b（D13 前提）→ T317（A）→ T318（B）→ T319（兜底） |
| **D2** | D1 选 B 时的 R28 豁免写法 | ✅ **已拍板** | **新增 R45 豁免**：阶段 2 固定 1 次，总调用 = 章数 + 1，`baseline_derives.call_count` 与 `baseline.derive.run` 审计 JSON `model_call_count` **两处对照**；**R28 本条不动**（阶段 1 仍是 N 章 = N 次） | `specs/验证约定.md` R45 登记；AC-533；T309（列）· T318（落库/审计） |
| **D3** | `function_desc` 覆盖口径 | ✅ **已拍板** | **保留原值 + 追加新句**（取消整段替换）；四字段统一「换行追加 + 逐行去重」；500 截断**保原值优先**（从尾部截），响应回报 `writeback_truncated_fields`；`MATCH_WRITEBACK_CONFIRM_REQUIRED` **退役** | AC-520 / AC-540；T307 · T308 |
| **D4** | `api_info` 写入规则 | ✅ **已拍板** | **只收四段结构**（接口路径 / 请求方式 / 请求数据 / 返回数据）：符合 → 允许追加（逐行去重）；不符合 → 不进 `api_info`，按 D5 整条丢弃 + 409 `MATCH_WRITEBACK_FIELD_MISMATCH`；都合法但内容不同 → 409 `MATCH_WRITEBACK_CONFLICT`（确认后追加） | AC-521 / AC-522 / AC-523；T306 · T307 |
| **D5** | 字段语义校验位置 | ✅ **已拍板** | **代码侧纯函数校验**（抽取后、比较前；`_is_api_info_block` 之类，零模型调用）；不通过 → **整条丢弃 + 整批不写 + 409 `MATCH_WRITEBACK_FIELD_MISMATCH`**，**不静默转落 `constraints`**；只校验本次新写入值，不校验存量；前端呈现为**单列说明块**（不是二次确认弹窗） | AC-522；T306 · T308 |
| **D6** | 回写来源的载体 | ✅ **已拍板** | **新表 `baseline_field_provenance`**（实体 + 字段 + 实际写入片段（截断后）+ 来源类型 + 来源文档/版本 + 分析批次 + 时间）；不加外键、不绑 `revision_id`、不软删；**19 期只写 `source_type='incremental_writeback'`**；读侧新端点按实体单查并纳入契约（端点 21→22 / PAIRS 38→39） | AC-524 / AC-525；T309 · T310a · T310b · T311 |
| **D7** | 基线页刷新方式 | ✅ **已拍板** | **事件驱动失效重取**：回写成功后发事件 → 基线树订阅 → 只重取基线树数据 + **清空 `points` 缓存并重取已展开功能点**（修掉 `points[functionId]` 命中即 return）；不整页 reload、不轮询、不 remount；刷新静默 | AC-527；T312 |
| **D8** | 「已固化」Tag 怎么改 | ✅ **已拍板** | 保留 Tag 改文案「**已应用**」+ Tooltip「匹配结论已应用（标签生效）；字段内容是否回写见基线详情」；详情面板字段行新增「**已回写**」标（有 provenance 即标）；**Tag 命中口径与进度条 X/Y 不变** | AC-528；T313a · T313b |
| **D9** | E7 迁移入口放哪 | ✅ **已拍板** | **功能节点菜单加「迁移到…」**（弹窗只选目标模块，原模块在标题里）；**复用既有 migrate 端点**（`POST /{project_id}/baselines/modules/{module_id}/migrate`，`function_ids=[该功能]`，**后端零改**）；功能点层级迁移本期不做 | AC-529；T314 |
| **D10** | E8 怎么改 | ✅ **已拍板** | Tab ③ 改名「**丢弃与过滤**」+ 主表加「**类型**」列（实体丢弃 / 候选过滤）合并两类 + 空态给过滤候选摘要与展开入口 + 超过 200 条截断提示；**后端口径不动** | AC-530；T315 |
| **D11** | 既有 18 期项本期做到哪 | ✅ **已拍板** | 17-1 / 17-7 做（T320）；17-10 其余 5 组做（T321a ~ T321e，按 ≤5 拆）；17-2 ~ 17-4 登记不做；17-5 不做 | T320 · T321a ~ T321e |
| **D12** | P2-2 非 Matrix 泛化是否进本期通过条件 | ✅ **已拍板** | **进**：不通过则 19 期不得宣称「换文档能用」 | AC-536；T322；T324 边界声明 |
| **D13** | 模型可复现怎么处理 | ✅ **已拍板** | `LLMRequest.temperature` 默认 **`None`**（不传，body 与现状一致）；**仅推导链路显式传 0**（每章 + 阶段 2 归并）；模型参数写进 `baseline.derive.run` 审计 JSON；既有 `test_openai_compat.py` 改断言不删用例；provider 不支持固定时验收记录显式标注「不可复现」（不假绿） | AC-541 / AC-532 前提；T316a · T316b；R49 |
| **D14** | 阶段 2 归并失败的降级口径 | ✅ **已拍板** | **保留阶段 1 + 标 `merge_skipped=true` + `merge_skip_reason`**（与 `partial_failure` 章节失败区分，不整轮失败、不丢已产出章）；**校验阶段 2 功能数 ≤ 阶段 1**（超出即丢弃阶段 2）；阶段 2 不重试；前端展示中文（R19） | AC-533；T318 |
| **D15** | 增量回写导致功能点变化/失效怎么处理 | ✅ **已拍板** | **A 最小闭环，不自动失效**：① 内容变化沿用回写（保留+追加+provenance，点 id 不变）；② 采纳同名防护三选一（合并到已有点 / 仍新建 / 取消）；③ 功能点菜单「归档（标记失效）」→ 既有 PATCH `status='archived'`（后端零改、零迁移），可取消归档；④ 归档/删除确认框含「被 N 个生效标签引用 / 下游测试点/用例将不再引用」；仅显式删除才物理删；自动失效/旧行取代/完整合并/换父 → 20 期候选 | AC-542 / AC-543；T325a · T325b |

### 3.0.1 拍板后必须守住的 4 条约束（执行期逐条自检）

1. **回写永不丢原内容**（D3）：`function_desc` 不整段替换；`api_info` 只收四段结构；原值逐字保留（AC-520 / R46）。
2. **推导调用次数可核**（D2 / D13 / B3）：阶段 1 = 章数，阶段 2 = 1，总调用 = 章数 + 1；`baseline_derives.call_count` 与 `baseline.derive.run` 审计 JSON `model_call_count` 两处对照（AC-533 / R45）。
3. **模型主判 + 代码窄兜底**（D4 / D5 / R44 / B2）：模板规则强化 + 阶段 2 全局归并为主判；代码兜底仅空模块剪枝 + 同名/明确映射，**不扩 `is_interface_function`、不引入相似度枚举**（AC-535 / AC-537）。
4. **功能点不自动失效**（D15）：只走人工确认的「合并到已有点 / 仍新建 / 取消」与「归档（标记失效）」；不自动归档、不自动删除；归档保留历史（AC-542 / AC-543）。

### 3.1 D1 = A+B：推导全局归并口径

- **阶段 1（N 章 = N 次）**：每章请求显式 `temperature=0`；跨章上下文从「相邻章标题 + 已产出模块名（上限 20）」升级为**完整功能列表（模块 → 功能 → 功能点）**。
- **预算分账（S7 钉死）**：`total = incremental_max_input_chars`（默认 8000）；① 上下文段上限 **`int(total * 0.25)`**（2000），章节正文保底 `total - 上下文上限`；超限先截**完整功能列表尾部**并注明省略数量（相邻章标题优先保留）；**正文优先口径保持现状不变**（现状 `derive.py:309-362` 已是正文优先：先保完整正文、再压上下文）——本期新增的是**上下文独立上限 25% + 三层完整列表 + 省略数量标注**；② 阶段 2 输入上限 **`int(total * 0.40)`**（3200），超限按模块逐级截断（先省功能点，再省尾部模块并注明省略）后**仍调用阶段 2**（保证调用数恒为 章数 + 1）；③ 截断超限记录在 `DeriveStats` 可选字段 / 审计 JSON。
- **阶段 2（+1 次，R45 豁免）**：输入阶段 1 结构化结果摘要（不含章正文）；输出归并后的模块/功能结构 + 归并说明；**只允许合并 / 重命名，不允许新增功能**；**功能数 > 阶段 1 → 丢弃阶段 2**；输出非法 / provider 异常 → 保留阶段 1 + `merge_skipped`（D14），不重试；阶段 2 放在既有代码兜底之前。
- **调用数**：`baseline_derives.call_count = 章数 + 1`（阶段 2 失败也记 1 次）；审计 `baseline.derive.run` JSON 含 `model_call_count`（与 `call_count` 对照）+ `model` / `temperature` / `max_tokens`。
- **E2 主路径**：模板 V6 规则 13 追加「接口章抽出的功能即使写成中文业务名（上传文件 / 移动文件 / 搜索文件），其接口信息也必须并入对应业务功能，不得独立成功能」；追加【空模块禁止】「同一业务域只保留一个模块名；某模块下若最终没有任何功能，不要输出该模块」。V5 原句**逐字保留**，降级逐字还原 V5（`0045` 常量）。**T317 不再改模板**（S6）。

### 3.2 E6 回写规则（D3 / D4 / D5）

- **校验顺序不可颠倒**：语义校验（③）**在**比较与写入计划（④）**之前**——否则结构不合法的值会先被误报成「内容冲突」。
- **四字段统一**：`constraints` / `expected_results` / `function_desc` / `api_info` 全部「保留原值 + 换行追加 + 逐行去重」；`function_desc` 不再整段替换；500 截断**保原值优先**（从尾部截追加内容），被截字段记 `writeback_truncated_fields`；`baseline_field_provenance.content_fragment` 记**截断后实际写入片段**。
- **`api_info` 四段结构校验**：纯函数 `_is_api_info_block`（四段：接口路径 / 请求方式 / 请求数据 / 返回数据；不依赖库、零模型调用）；不符合 → 409 `MATCH_WRITEBACK_FIELD_MISMATCH`，**整批不写**（不写任何字段、不写标签、不建 revision）；**不静默转落 `constraints`**；**抽取侧同源**：`WRITEBACK_SYSTEM_PROMPT`（`app/incremental/apply.py:112-124`）**同步**写明四段结构（**契约与校验判据同源**，否则模型自由输出 → 校验大面积不过 → 整批 409 整批不写，把 P0 缺陷变成不可用）。
- **409 唯一口径**：见 §5.2.1；`MATCH_WRITEBACK_CONFIRM_REQUIRED` 退役（后端不再返回；`client.ts` 删除该码中文映射；未知码走中文兜底）。

### 3.3 E5 provenance 与自动刷新（D6 / D7 / B1 / S2）

- **provenance 只记回写来源**：19 期只写 `source_type='incremental_writeback'`；推导 / 人工不写行级 provenance（R20 存量不回填）；界面只有**回写来源行**高亮 + 标注；推导来源沿用实体级 `source_document_id` 来源气泡（`baselineSourceTrace.ts`）。
- **一条 provenance** = 实体 + 字段 + **本次实际写入片段（截断后）** + 来源类型 + 来源文档 / 版本 + 分析批次 + 时间；**不存字段全量**（R47）；不加外键到实体表（归档后历史仍留）；不绑 `revision_id`。
- **自动刷新**：回写成功（含功能点字段）→ 发自定义事件 → 基线树订阅后重取树数据 + 清空 `points` 缓存 + 重取已展开功能点；静默、不 reload、不轮询、不 remount（R48）。
- **界面不露裸 id**（R19）：分析批次显示「分析 #13396」这种带业务含义的写法；来源标注默认显示文档名 + 类型，hover 展示版本 / 分析批次 / 时间。

### 3.4 E4 / E7 / E8（D8 / D9 / D10）

- **E4**：Tag 文案「已应用」+ Tooltip；数据命中口径（`status==='active'`）与进度条 X/Y 分子分母**一律不动**；详情面板字段行有 provenance 即标「已回写」。
- **E7**：功能节点菜单加「迁移到…」→ 弹窗只选目标模块（原模块在标题里）→ 复用既有 migrate 端点传 `function_ids=[该功能]`；写 `moved_from_module_id` + 审计 `baseline.module.migrate`；**非管理员 403 提示** e2e 覆盖。
- **E8**：Tab ③ 改名「丢弃与过滤」；主表加「类型」列（实体丢弃 / 候选过滤）两类合并；空态文案含「本轮无实体丢弃 / 候选过滤 N 条」+ 展开入口；`match_filtered_truncated` 时显示「仅展示前 200 条」；后端分桶逻辑不改。

### 3.5 D15 功能点变化/失效（A · 最小闭环）

| # | 口径 | 落法 |
|---|---|---|
| D15-1 | **不自动失效** | 增量/回写不自动改 `status`、不删功能点；「未命中」不作失效依据 |
| D15-2 | **采纳同名防护** | 功能点草稿采纳时同功能下已有同名 / 明确映射 active 点 → 前端弹三选一：① **合并到已有点** → 不新建；按 19 期回写规则（保留 + 追加 + 逐行去重 + 500 保原值截断）把草稿描述写入旧点（功能点草稿当前只携带 `description`，落旧点 `description`）+ 写 provenance（`field_name='description'`，`source_analysis_id`=该草稿分析，来源文档/版本取草稿继承）；草稿 `status='adopted'` 指向旧点；标签按 `changed` 写入（非 `new`）；② **仍新建** → 既有采纳链路（可改名；同名仍受既有 409 约束）；③ **取消** → 无任何字段/标签/草稿状态变更 |
| D15-3 | **归档入口** | 功能点节点菜单加「归档（标记失效）」/「取消归档」→ 既有 `PATCH /baselines/feature-points/{id}` `status='archived'` / `'active'`（**后端零改、零迁移**）；保留行 / provenance / 审计 / 历史标签；默认「在用」视图隐藏或置灰；archived 不再作为回写 active 目标；仅显式删除才物理删（清 active 标签） |
| D15-4 | **影响提示** | 归档 / 删除确认框列「被 N 个生效标签引用（可查则实数）+ 下游测试点/用例将不再引用该功能点」；生效标签数前端复用既有 `GET /{project_id}/baselines/labels?target_type=feature_point&target_id={id}&status=active` 查询；查不到时最差给行为说明 |

> **落地细化（已确认）**：方案稿 §4.1 的 `ck_bfp_field` 原列四字段；因功能点草稿只携带 `name/description`，D15-2「合并到已有点」需写旧点 `description` 并留 provenance → 0046 的 `field_name` CHECK 增补 **`'description'`**（仅功能点使用），并在 spec §4.1 / plan §2.5 明示。**（2026-12-30 用户已确认）**

---

## 4. 数据模型

本期**唯一迁移 `0046`**（一条迁移吃三组：provenance 新表 + `baseline_derives.call_count` 列 + 推导模板 V6），其余改动零 DDL。

### 4.1 迁移 `0046_baseline_field_provenance_and_derive_v6.py`

**① 新表 `baseline_field_provenance`**（逐列中文 COMMENT，按 `check_migrations.py` 规范；ORM 落 `app/models/baseline.py` 新增 `BaselineFieldProvenance`）：

```sql
CREATE TABLE baseline_field_provenance (
  id                         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  project_id                 BIGINT UNSIGNED NOT NULL COMMENT '所属项目',
  target_type                VARCHAR(16)     NOT NULL COMMENT '目标实体类型 function/feature_point',
  target_id                  BIGINT UNSIGNED NOT NULL COMMENT '目标实体主键',
  field_name                 VARCHAR(32)     NOT NULL COMMENT '被写入字段',
  content_fragment           VARCHAR(500)    NOT NULL COMMENT '本次实际写入的文本片段（截断后）',
  source_type                VARCHAR(32)     NOT NULL COMMENT '来源类型 incremental_writeback/derive/manual',
  source_document_id         BIGINT UNSIGNED NULL     COMMENT '来源文档',
  source_document_version_id BIGINT UNSIGNED NULL     COMMENT '来源文档版本',
  source_analysis_id         BIGINT UNSIGNED NULL     COMMENT '来源增量分析批次（回写填）',
  written_at                 DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '写入时间',
  PRIMARY KEY (id),
  KEY idx_bfp_target (project_id, target_type, target_id),
  KEY idx_bfp_analysis (source_analysis_id),
  CONSTRAINT ck_bfp_target_type CHECK (target_type IN ('function','feature_point')),
  CONSTRAINT ck_bfp_field CHECK (field_name IN
    ('constraints','expected_results','function_desc','api_info','description')),
  CONSTRAINT ck_bfp_source_type CHECK (source_type IN
    ('derive','incremental_writeback','manual'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='基线字段级来源：每次字段写入的文本片段与来源';
```

> `ck_bfp_field` 增补 `description` 为 D15-2 落地细化（§3.5 注，**已确认**）；其余列与方案稿 §4.1 逐字一致。**不加外键、不加软删列、不绑 `revision_id`**。

**② `baseline_derives.call_count` 列**（B3）：

```sql
ALTER TABLE baseline_derives
  ADD COLUMN call_count INT UNSIGNED NOT NULL DEFAULT 0
  COMMENT '一次推导的模型调用总数（阶段1 章数 + 阶段2 归并 1 次）';
```

- ORM：`app/models/baseline_derive.py` 增 `call_count`（`INTEGER(unsigned=True)`，`nullable=False`，`server_default=text("0")`，comment 逐字一致）；历史记录默认 0 不回填（R20）。

**③ 推导模板 V6（零 DDL，只改 `prompt_templates` 正文；T309 一次性完成，T317 不再改模板）**：

- 模板：`prompt_templates`「基线推导·文档结构抽取」（`id=3`）`version_no` **5 → 6**；
- **只做两处追加，V5 原句一字不动**：
  1. 规则 13 追加：「**接口章抽出的功能，即使名称写成中文业务名（上传文件 / 移动文件 / 搜索文件），其接口信息也必须并入对应业务功能，不得独立成功能**」；
  2. 追加一条「**【空模块禁止】同一业务域只保留一个模块名；某模块下若最终没有任何功能，不要输出该模块**」。
- **降级护栏**：迁移文件内**逐字抄一份 V5 常量**（与 `0045_derive_template_v5_field_examples.py` 的 V5 常量逐字相等，单测钉住）；`downgrade` 精确还原 V5 正文并 `version_no = 5`；遵守「升/降口径不同用两个常量」铁律五。

**④ 迁移验收口径**：`alembic heads` = `0046 (head)`；`check_migrations.py --strict` 0 ERROR / 0 WARN；新库 `upgrade head` 建表 + `call_count` 默认 0 + 模板 `version_no=6` + V6 追加句；`0045` 零 diff（R22）；`check_migration_roundtrip` 通过（AC-538 / AC-539）。

### 4.2 零 DDL 的其它改动

| 改动 | 为什么不改表 |
|---|---|
| 回写规则（D3 / D4 / D5） | 复用既有四列，只改写入算法（`plan_writeback_field` / `plan_writeback`） |
| `api_info` 四段校验 | 纯函数，落 `app/incremental/apply.py`，不查库 |
| 基线页自动刷新（D7） | 纯前端事件订阅，不落库 |
| E4 Tag 文案 / E8 Tab 命名 | 纯前端文案，不动标签表与命中口径 |
| E7 迁移入口 | 复用既有 migrate 端点与 `baseline.module.migrate` 审计 |
| D15-3 归档 | 复用既有 `PATCH /baselines/feature-points/{id}` `status='archived'` |
| D15-2 合并 | 复用既有 `POST /new-drafts/{draft_id}/adopt` + 可选 `merge_target_point_id` 查询参数（不新增表/列） |

---

## 5. 后端接口

### 5.1 回写链路（`POST /analyses/{analysis_id}/match-results/apply`）内部改动

```
POST /analyses/{analysis_id}/match-results/apply（请求体不变）
  ↓
① 加载 active 目标（既有 load_active_targets）
  ↓
② 抽取（既有 1 次模型调用，R42：≤1 次/apply、不重试、不按行循环）
  ↓
③ ★ T306：字段语义校验（在比较之前）
   - api_info 待写值不是四段结构 → 整条丢弃 + 整批不写
     + 409 MATCH_WRITEBACK_FIELD_MISMATCH（明细：字段 / 原因 / 原句；不静默转落 constraints）
  ↓
④ ★ T307：字段比较与写入规则
   - 四字段统一「保留原值 + 换行追加 + 逐行去重」
   - function_desc 不再整段替换（原值永不丢；500 截断保原值优先）
   - api_info 合法但内容不同 → 409 MATCH_WRITEBACK_CONFLICT（确认后整批重提、追加）
   - 不再返回 MATCH_WRITEBACK_CONFIRM_REQUIRED（退役）
  ↓
⑤ 写基线（既有 _apply_function_fields / _apply_feature_point_fields，version_no += 1）
  ↓
⑥ ★ T310a：写 provenance（每个字段本次实际写入的片段（截断后）各一行）
  ↓
⑦ 新 revision（submitted，structure_json 留空）+ 双审计（既有）
  ↓
⑧ 响应：既有 4 个 writeback_* 字段
   + ★ writeback_provenance_count: int
   + ★ writeback_source_analysis_id: int | None
   + ★ writeback_truncated_fields: list[str]（空数组 = 未截断）
```

- **校验顺序**：语义校验（③）**必须**在比较（④）之前（AC-522 断言「结构不合法不被报成冲突」）；**校验判据与抽取契约同源**（T306 同文件同步抽取 prompt，见 §3.2）。
- **响应契约**（B6 / T310b）：上述 3 字段写入 `ImpactReviewOut`（`app/incremental/schemas.py`）与 TS `ImpactReviewResult`（`web/src/api/index.ts`），纳入 `ImpactReviewOut ↔ ImpactReviewResult` 字段对（`PAIRS` 不新增对、字段数增加）；三处命名不一致 → 契约脚本报红。

### 5.2 provenance 读端点（D6 / B6）

```
GET /api/projects/{project_id}/baselines/field-provenance?target_type=function&target_id=22815
  ↓
app/baselines/router.py → service.list_field_provenance(project_id, target_type, target_id)
  ↓
按 target 过滤 + 按 written_at / id 升序 → list[FieldProvenanceOut]
```

- **响应**：`list[FieldProvenanceOut]`（**不套分页信封**，保持 PAIRS 只加 1 对）；`FieldProvenanceOut` **9 键**：`target_type` / `target_id` / `field_name` / `content_fragment` / `source_type` / `source_document_id` / `source_document_version_id` / `source_analysis_id` / `written_at`（与前端 TS `FieldProvenance` 逐字相等）。
- **权限与错误**（B6）：

| 情形 | 错误码 | HTTP |
|---|---|---|
| 非项目成员读 | `NOT_PROJECT_MEMBER`（既有口径） | 403 |
| 成员含访客读 | 允许（`baselines/service.py:_ensure_member` 口径） | 200 |
| 目标实体不存在 | 既有 404（`FUNCTION_NOT_FOUND` 等） | 404 |
| `target_type` 非法 | 422（Query pattern `^(function\|feature_point)$`） | 422 |

- **契约纳入**（T310b）：`is_tracked_endpoint` 纳管 `GET /projects/{project_id}/baselines/field-provenance` → `EXPECTED_ENDPOINTS 21 → 22`；`PAIRS` 新增 `FieldProvenanceOut ↔ FieldProvenance` → `EXPECTED_PAIRS 38 → 39`；前端 `web/src/api/index.ts` 增加类型与调用函数；契约脚本与变异同步（R25）。

### 5.2.1 409 唯一口径表（apply 端点；B5）

| 409 码 | 触发条件 | 前端呈现 | 状态 |
|---|---|---|---|
| **`MATCH_WRITEBACK_FIELD_MISMATCH`** | 抽取把约束类句子写进 `api_info`（语义校验不过：非四段结构） | **单列说明块**（列出被拦字段 / 原因 / 原句；不弹二次确认、整批不写） | **新增（T306）** |
| **`MATCH_WRITEBACK_CONFLICT`** | 归一化后内容不同且不可自动追加（四字段追加内容与现有不同；`api_info` 存量自由文本 vs 新四段） | **二次确认弹窗**（确认后带 `confirm=true` + `confirm_fields` 整批重提） | 沿用（T307/T308） |
| **`MATCH_WRITEBACK_CONFIRM_REQUIRED`** | ——（无覆盖确认语义） | —— | **退役**：后端不再返回；`web/src/api/client.ts` 的 `CODE_TEXT` 删除该码映射（历史/旧版本出现按未知码中文兜底） |

### 5.3 推导全局归并链路（D1 = A+B / D13 / D14 / R28 / R45）

```
阶段 1：逐章分析（N 次，R28 原口径不变；每章请求显式 temperature=0，R49）
  跨章上下文：相邻章标题 + 完整功能列表（模块 → 功能 → 功能点）
  预算：total=8000（可配）；上下文上限 int(total*0.25)；正文保底 total-上下文上限；正文优先
  ↓
阶段 2：全局归并（+1 次，R45 豁免；请求显式 temperature=0，R49）
  ① 输入：阶段 1 结构化结果摘要（不含章节正文），上限 int(total*0.40)，超限按模块逐级截断后仍调用
  ② 输出：归并后的模块/功能结构 + 归并说明；只允许合并/重命名，不允许新增功能
  ②' 硬校验：阶段 2 功能数 > 阶段 1 功能数 → 丢弃阶段 2（标 merge_skipped）
  ③ 降级（D14）：输出非法 / provider 异常 → 保留阶段 1 + merge_skipped=true + merge_skip_reason（≠ partial_failure）
     → 不重试（R42 同口径）
  ④ 归并后空模块剪枝：有模块级内容先下沉到同域功能 / 归并到目标模块，无内容才不落库（§3.2.1 / T319）
  ↓
既有后处理：merge_same_domain_functions / mark_suspected_jumps / sink_jump_expectations
  ↓
落库：baseline_derives.call_count = 章数 + 1（阶段 2 失败也记 1 次调用）
      审计 baseline.derive.run JSON：model_call_count 对照 + model / temperature / max_tokens
```

- **R28 不破**：阶段 1 仍为 N 章 = N 次；**R45 豁免**仅阶段 2 固定 +1 次；两处调用数对照（`baseline_derives.call_count` 与审计 JSON `model_call_count`）。
- **D13**：`LLMRequest.temperature: float | None = None`；`openai_compat` 仅当 `temperature is not None` 写请求体；仅推导链路（`run_derive` 每章 + 阶段 2）显式传 0；其他任务不传。

### 5.4 为什么不能复用现成做法

| 做法 | 结果 |
|---|---|
| 用 `merge_same_domain_functions` 扩成「中文名接口功能也归并」 | 违反 N6：把格式判据扩成业务枚举，与 P2-3 方向相反 |
| 用 `audit_logs` 代替 provenance | 查不动（无按实体检索）、无法表达逐行来源 |
| 回写时把原值塞进 `audit_logs` 就当「可恢复」 | 界面无从恢复；用户确认后仍永久丢失 |
| 阶段 2 归并失败 → 整轮失败 | 丢掉阶段 1 已产出结果；与「部分失败不整轮回滚」相悖 |
| 方案 A/B 顺带解决 E2 | 规则 13 的遵守靠模板正文强化，A/B 都不会让模型自动遵守 |

---

## 6. 前端

| 组件 / 文件 | 改动 | testid 清单（既有零改名） |
|---|---|---|
| `web/src/pages/MatchAnalysisPanel.tsx` | T308 二次确认弹窗重做：`CONFLICT` 弹二次确认（新增行 `+` 前缀 + 浅色底、原值区显式写「保留」）；`FIELD_MISMATCH` **单列说明块**（不显示「确认写入」）；T312 回写成功后 `window.dispatchEvent(new CustomEvent('baseline:writeback-applied', { detail: { projectId, analysisId } }))`；T315 Tab ③ 改名「丢弃与过滤」 | 既有 `match-writeback-confirm-modal` / `-cancel` / `-ok` 零改名；新增 `match-writeback-mismatch-block` / `-ok`、`match-writeback-confirm-added-{i}`、`match-writeback-confirm-keep-original` |
| `web/src/api/client.ts` | T308 删除 `CODE_TEXT.MATCH_WRITEBACK_CONFIRM_REQUIRED` 映射；新增 `MATCH_WRITEBACK_FIELD_MISMATCH` 中文；未知码中文兜底 | — |
| `web/src/pages/BaselineDetailPanel.tsx` + `StructuredPointList.tsx` | T311 回写来源行级渲染（绿底 + 左侧竖线 + 来源标注；默认显示文档名 + 类型，hover 展示版本 / 分析批次 / 时间；推导 / 无 provenance **不做行级标**、不显示「未知来源」，推导沿用实体级来源气泡）；T313a 字段行「已回写」标（有 provenance 即标） | 既有 `baseline-detail-*` 零改名；新增 `baseline-detail-written-back-{field}`、`baseline-provenance-line-{field}-{i}`、`baseline-provenance-badge-{field}-{i}` |
| `web/src/pages/ProjectBaselineTree.tsx` | T312 订阅 `baseline:writeback-applied`：只重取基线树（modules/functions/points）+ **清空 `points` 缓存** + 重取已展开功能点；不 remount / 不 `location.reload()` / 不轮询；静默刷新；首次进入 / 手动刷新不变 | 既有 testid 零改名 |
| `web/src/pages/MatchEntityTable.tsx` | T313a 行级 Tag 文案「已固化」→「已应用」+ Tooltip「匹配结论已应用（标签生效）；字段内容是否回写见基线详情」；命中口径与进度条不变 | 既有 testid 零改名 |
| `web/src/pages/baselineTreeNodes.tsx` + `ProjectBaselineTreeDialogs.tsx` + `ProjectBaselineTree.tsx` | T314 功能节点菜单加「迁移到…」→ 弹窗只选目标模块（标题含原模块 / 功能名）→ 复用既有 migrate 端点；T325b 功能点菜单加「归档（标记失效）」/「取消归档」→ 确认框含影响提示 → 既有 PATCH `status='archived'` / `'active'`；archived 点默认视图隐藏或置灰 | 模块迁移既有 `baseline-op-migrate-module-{id}` 不变；新增 `baseline-op-migrate-function-{id}`、`baseline-op-archive-point-{id}`（取消归档同 testid 或 `baseline-op-unarchive-point-{id}`）、`baseline-point-archive-confirm` |
| `web/src/pages/MatchDiscardedPanel.tsx` | T315 Tab ③ 内容改名「丢弃与过滤」；主表加「类型」列（实体丢弃 / 候选过滤）合并两类；空态摘要 + 展开入口；`match_filtered_truncated` 显示「仅展示前 200 条」 | 既有 `match-discarded-*` 零改名；新增 `match-discarded-type-tag` |
| `web/src/pages/BaselineDeriveDrawer.tsx` | T318 在 stats 区**新增** `merge_skipped` Tag + 原因中文（与「已处理章节」同行；不露原码，R19）；**`partial_failure` 前端本期不展示**——两者区分只在后端 stats / API 层 | 既有 testid 不变；新增 `baseline-derive-merge-skipped` |
| `web/src/pages/MatchNewDraftPanel.tsx` | T325a 功能点草稿采纳前检测同功能 active 同名 / 明确映射点 → 三选一弹窗（合并到已有点 / 仍新建 / 取消）；合并调 `adoptNewDraft` 带 `merge_target_point_id`；T325b 无 | 新增 `match-draft-dup-modal` / `-merge` / `-new` / `-cancel`；既有 `match-draft-adopt-*` 零改名 |
| `web/src/pages/aiProgress.ts` / 其余 17-10 文件 | T321a ~ T321e 裸 id 兜底统一改「—」/ 未知枚举中文兜底（详见 `tasks.md` 各任务卡） | 既有 testid 零改名 |

---

## 7. 验收标准

### 7.1 既有测试的主动更新清单

| 文件 | 位置 / 断言 | 改动 | 任务 |
|---|---|---|---|
| `tests/llm/test_openai_compat.py` | L133-143「body 不含 temperature」、约 L480「body keys」 | 改断言**不删用例**：默认 `temperature=None` 时不含；显式传 0 时含 | T316a |
| `tests/e2e/test_match_writeback_ui.py` | 二次确认弹窗文案 / 结构 / `CONFIRM_REQUIRED` 断言 | 改断言不删用例；既有 `match-writeback-confirm-*` testid 零改名 | T308 |
| `tests/e2e/test_match_evidence_ui.py` | L262 `to_have_text("已固化")` 等行级 Tag 断言 | 改「已应用」+ 新增 Tooltip 断言；不删用例 | T313b |
| `tests/e2e/test_match_discard_split_ui.py` | Tab 名「未命中与丢弃」、空态 / 折叠断言 | 改「丢弃与过滤」+ 类型列 / 截断提示断言；不删用例 | T315 |
| `tests/e2e/test_match_analysis_ui.py` | L501-522 断链降级 `章节 #999999` | 改断言为「—」（无裸 id）；不删用例 | T321a |
| `tests/migrations/test_0046_*.py`（新建） | — | 新增迁移往返 / V6 / 降级 V5 断言；历史迁移测试零改动 | T309 |

### 7.2 逐条核对：既有断言是否受影响

| 既有断言 / 行为 | 为什么**不破**（或已登记修改） |
|---|---|
| apply 端点既有 4 个 `writeback_*` 与 `ImpactReviewOut` | 只**新增** 3 个具名字段，既有字段名/语义不变；前端类型同步在 T310b（PAIRS 38→39） |
| 18 期 `test_match_apply_writeback.py` 覆盖的抽取次数 / 双审计 / revision / version_no / 权限 | T306/T307/T310a 保持骨架：抽取仍 1 次、整批不写语义不变、双审计与 revision 仍同事务；只改字段写入算法与追加 provenance（既有用例按新确认码更新，改断言不删用例） |
| `test_openai_compat.py` 非推导任务 | 默认 `None` 不写 body → 与现状逐字节一致，仅显式传 0 的推导链路新增字段；改断言已在 §7.1 登记 |
| 推导既有 `test_derive*.py`（坏 JSON 重试 / 跳转下沉 / 同域归并 / 上下文旧断言） | T316b/T317/T318/T319 改 `run_derive` 内部；旧「相邻章标题 + 已产出模块名」断言按 AC-531 新口径更新（不删用例）；坏 JSON 重试（R36）与 `partial_failure` 口径不变（`merge_skipped` 为新增字段） |
| 既有 D15 草稿采纳（function / process_scenario） | `merge_target_point_id` 默认不传 = 既有行为逐字不变；仅 feature_point 显式传参走合并分支 |
| 归档功能点既有 PATCH | 后端零改；前端仅加入口与确认框；既有 `status='archived'` 行为不变 |
| 既有 18 期 testid（含 `match-writeback-confirm-*`、`baseline-detail-*`、`match-draft-adopt-*`） | R29 零改名；新增 testid 只增不改 |
| 迁移 `0045` 及以前 | R22 零改动；仅新增 `0046` |
| `baseline_labels` 命中口径 / 进度条 X/Y | D8 只改文案 + Tooltip，数据口径与分子分母不变（AC-528） |
| 17-10 e2e 已锁回退格式（`功能 #123` / `章节 #123`） | T321a 按 D11 改断言为「—」（§7.1 登记）；其余 5 组按清单逐一改文案，不删用例 |

### 7.3 AC 清单（AC-520 ~ AC-543，24 条连续无缺号）

| AC | 给定 / 当 / 则 |
|---|---|
| **AC-520** | 给定功能 `function_desc` 已有「用户输入账号和密码完成登录。」，当增量回写写入「处理账号密码登录失败…」时，则**原值仍在**（字段值 = 原值 + 新句，换行分隔）、原值逐字不变，确认走 **`MATCH_WRITEBACK_CONFLICT` 追加确认**（不再有覆盖确认语义） |
| **AC-521** | 给定功能 `api_info` 为空，当抽取返回**四段结构**（接口路径 / 请求方式 / 请求数据 / 返回数据）时，则写入成功且四段各占一行 |
| **AC-522** | 给定抽取把**约束类句子**（如「登录失败响应应包含剩余失败次数」）写进 `api_info`，当解析后语义校验时，则该条**不写入 `api_info`**，整批返回 409 `MATCH_WRITEBACK_FIELD_MISMATCH`，**不写任何字段、不写标签、不建 revision**；前端呈现为**单列说明块**（不弹二次确认） |
| **AC-523** | 给定 `api_info` 现有值是四段结构、待写值是另一段四段结构（内容不同），当 apply 时，则返回 409 `MATCH_WRITEBACK_CONFLICT` 且整批不写；带 `confirm=true` + `confirm_fields=['api_info']` 重提后**追加**（原四段保留）；**全链路不出现 `MATCH_WRITEBACK_CONFIRM_REQUIRED`**（已退役） |
| **AC-524** | 给定回写产生写入，则 `baseline_field_provenance` 增行：每字段每片段一行，含 `target_type` / `target_id` / `field_name` / `content_fragment`（**记录截断后实际写入片段**）/ `source_type` / `source_document_id` / `source_document_version_id` / `source_analysis_id`；`version_no` +1；双审计仍在；`category` 不动；apply 响应含 `writeback_provenance_count` / `writeback_source_analysis_id` / `writeback_truncated_fields` |
| **AC-525** | 给定功能 `22815` 有回写 provenance，则基线详情面板「接口信息」逐行渲染：**回写来源行**高亮 + 标注来源文档名与分析批次；**推导来源行不做行级标注，沿用既有实体级 `source_document_id` 来源气泡（`baselineSourceTrace.ts`）**；**界面不出现裸 id**（R19） |
| **AC-526** | 给定无 provenance 的字段（人工填写 / 存量数据 / 推导来源），则不显示行级来源标，也不显示「未知来源」 |
| **AC-527** | 给定在增量分析 Tab 成功回写（含功能点字段），然后切到基线管理 Tab，则基线树**无需整页刷新**即展示新内容：**事件订阅重取**（不 remount、不丢滚动/展开）+ **清空 `points` 缓存并重取已展开功能点**（修掉 `points[fnId]` 命中即 return）；e2e 断言不 reload 页面、已展开功能点详情亦更新 |
| **AC-528** | 给定结果行已有 active 标签，则行级 Tag 文案为「**已应用**」（不再是「已固化」），hover 显示中文说明；**Tag 命中口径不变**（仍按 `status==='active'`），进度条 X/Y 不变；详情面板字段行有 provenance 时标「**已回写**」 |
| **AC-529** | 给定功能节点，则其操作菜单含「迁移到…」；选择目标模块提交后，功能 `module_id` 变为目标模块、`moved_from_module_id` 记原模块、写 `baseline.module.migrate` 审计（**复用既有端点，后端零改**）；非管理员操作有 403 提示 |
| **AC-530** | 给定 `match_discarded_count=0` 且 `match_filtered_count=175` 的分析，则 Tab ③ 标题为「丢弃与过滤」、空态说明含「本轮无实体丢弃 / 候选过滤 175 条」并提供展开入口；**后端口径不变**；明细超过 200 条（`match_filtered_truncated`）时显示「仅展示前 200 条」截断提示（明细行数 ≠ 总数不矛盾） |
| **AC-531** | 给定 D1 = A+B，则跨章上下文 `build_user_prompt` 产物含**模块 → 功能 → 功能点三层**；上下文与章节正文**预算分账**：上下文上限 `int(total*0.25)`、章节正文保底 `total - 上下文上限`；上下文超上限时**先截上下文尾部并标注省略数量**；**正文优先口径与现状一致（已正确，本期不改）**，本期新增的是上下文独立上限 25% + 三层完整列表 + 省略数量标注 |
| **AC-532** | 给定同一份文档连续跑两次推导，则两次的**模块集合与功能归属一致**（真实模型复跑；不一致则记录差异表，不掩盖）；判定前置条件：D13 落地后 `temperature` 固定为 0（审计可核）；**provider 不支持固定时验收记录显式标注「不可复现」，本条按标注口径判定，不假绿** |
| **AC-533** | 给定 D1 = A+B，则阶段 2 固定 **+1 次**调用：**`baseline_derives.call_count == 章数 + 1`**（阶段 2 失败也记 1 次），且与 **`baseline.derive.run` 审计 JSON `model_call_count` 对照一致**；R28 豁免按 D2 登记；阶段 2 输出非法 / provider 异常 → **保留阶段 1 结果并标 `merge_skipped=true` + `merge_skip_reason`**（不标 `partial_failure`，与章节失败区分——**该区分只在后端 stats / API 层**；前端在 stats 区新增 `merge_skipped` 中文 Tag 与原因，与「已处理章节」同行；前端本期不展示 `partial_failure`）；**阶段 2 功能数 > 阶段 1 功能数时丢弃阶段 2** |
| **AC-534** | 给定模板升 V6（T309 一次性完成），则规则 13 含「接口章中文业务名功能不得独立成功能」追加句、「空模块禁止」句；**V5 原句逐字保留**；降级逐字还原 V5（与 `0045` 的 V5 常量逐字相等，单测钉住）；T317 不再改模板 |
| **AC-535** | **空模块剪枝不丢模块级内容**：给定完全空的模块（无功能且模块级字段全空），则该模块不落库、不产生空模块行；给定有模块级内容（`function_desc` / `api_info` 非空）的空模块，则**先下沉到同域功能 / 归并到目标模块**，找不到承接目标时**保留模块并标「空模块待处理」**（不静默丢内容）；代码兜底仅空模块剪枝 + 同名/明确映射，**不扩中文接口功能归并** |
| **AC-536** | 给定一份**非 Matrix** 文档（订单 / 支付域），真实模型复跑推导 + 增量，则产出**真实模型记录 + 人工判定表**（跳转归属 / 模块归属 / 字段抽取三项逐条判定）；**不通过则 19 期不得宣称「换文档能用」** |
| **AC-537** | 给定 P2-3 评估，则记录 17 期映射表（8 条）/ T300 跳转句正则 / T303a 四字段白名单 / `is_interface_function` 等兜底在真实模型下的**命中 vs 兜底比例**，产出缩窄清单（只缩窄为兜底，不扩主逻辑）；**中文接口功能归并的命中/兜底比例一并记录** |
| **AC-538** | 给定执行 `0046` 的 `downgrade`，则 `baseline_field_provenance` 表消失、`baseline_derives.call_count` 列消失、推导模板正文**逐字还原 V5**（与 `0045` 的 V5 常量相等）、`version_no` 还原为 5、其余表结构不变 |
| **AC-539** | 给定新库 `upgrade head`，则 `0046` 建成（provenance 表 + `baseline_derives.call_count` 列默认 0）、模板版本号为 6、正文含 V6 追加句；**`0045` 零 diff**（R22）；`check_migration_roundtrip` 通过 |
| **AC-540** | **500 字符截断**：给定字段原值接近 500 字、追加内容会超限，则**原值逐字保留优先**、仅从追加尾部截断至 500；回写响应 `writeback_truncated_fields` 含该字段名；`baseline_field_provenance.content_fragment` 记录截断后实际写入片段（与字段值一致） |
| **AC-541** | **D13 可复现**：`LLMRequest.temperature` 默认 `None` 时 provider 请求体**不含** `temperature`（既有 `test_openai_compat.py` 改断言不删用例）；推导阶段 1 每章与阶段 2 请求**显式带 `temperature=0`**（请求体断言）；`baseline.derive.run` 审计 JSON 含模型参数（`model` / `temperature` / `max_tokens`）；provider 不支持固定时验收记录**显式标注「不可复现」**（不假绿） |
| **AC-542** | **采纳同名防护（D15 / T325a）**：给定功能点草稿待采纳，且同功能下已有同名 / 明确映射的 active 功能点，则采纳前弹出「**合并到已有点 / 仍新建 / 取消**」三选一：① **合并到已有点** → 不新建功能点；按 19 期回写规则（保留 + 追加 + 逐行去重 + 500 保原值截断）写入旧点（草稿携带的 `description` → 旧点 `description`）并写 provenance（`field_name='description'`，`source_analysis_id`=该草稿分析）；草稿 `status='adopted'` 指向旧点；标签按 `changed` 写入（非 `new`）；② **仍新建** → 走既有采纳链路（可改名；同名仍受既有 409 约束）；③ **取消** → 无任何字段 / 标签 / 草稿状态变更 |
| **AC-543** | **归档入口 + 影响提示（D15 / T325b）**：给定功能点节点，则其操作菜单含「**归档（标记失效）**」；确认框显示「**被 N 个生效标签引用**（可查则实数）+ **下游测试点/用例将不再引用该功能点**」；确认后调既有 `PATCH /baselines/feature-points/{id}` 设 `status='archived'`（**后端零改、零迁移**），行 / provenance / 审计 / 历史标签均保留，默认视图隐藏或置灰、不再作为回写 active 目标；再次操作可取消归档；「删除」仍独立（显式删除才物理删 + 清 active 标签 + 影响提示）；全流程不自动归档 / 不自动删除（**不自动失效**） |

### 7.4 既有遗留验收（不计入 AC-520 ~ AC-543 新增编号）

- **17-1 / 17-7（T320）**：扩散命中章的结果行 `root_chapter_id` 指向命中章、`graph_path` 非空且与 `hop_confidence` 对齐；既有匹配 / 证据链断言不破。
- **17-10 其余 5 组（T321a ~ T321e）**：界面不出现裸 `#id`、未知枚举显示中文兜底；既有 e2e 断言按清单改断言不删用例；静态扫描 + e2e 复核。

---

## 8. 非功能

| 项 | 约束 |
|---|---|
| 字段长度 | 四字段均 `VARCHAR(500)`；追加按行截断到 500（**从尾部截、保原值优先**）；截断字段名写入响应 `writeback_truncated_fields`（AC-540）；**不改列宽** |
| provenance 表增长 | 每次回写每字段每片段一行；单次 apply 上限 = 目标数 × 4 字段；**不做清理**（R20） |
| 推导 prompt 预算（S7） | `total = incremental_max_input_chars`（默认 8000）：① 上下文段上限 `int(total*0.25)`（2000），正文保底 `total - 上下文上限`；超限先截完整功能列表尾部并注明省略数量（相邻章标题优先）；② 阶段 2 输入上限 `int(total*0.40)`（3200），超限按模块逐级截断（先省功能点，再省尾部模块并注明）后**仍调用阶段 2**；③ 截断优先级恒定：**章节正文 > 上下文段**（**现状 `derive.py:309-362` 已是正文优先，本期不改**）；④ 本期新增**上下文独立上限 25%** + 三层完整列表 + 省略数量标注（**正文优先口径现状已正确，不改**）；⑤ 超限降级记录在 `DeriveStats` 可选字段 / 审计 JSON |
| 降级 | 阶段 2 失败 → 保留阶段 1 + `merge_skipped=true` + `merge_skip_reason`（与 `partial_failure` 区分——**该区分只在后端 stats / API 层**；前端展示 `merge_skipped` 中文 Tag）；语义校验不通过 → 整批不写 + 明确错误；**均不静默降级**（R42） |
| 幂等 | 同一次 apply 重提（confirm）结果一致；重复 apply 同一条按既有 409 处理；provenance 不重复写（同一 confirm 重提按本次实际写入计算） |
| 权限 | 回写沿用「成员可写 / 访客 403」；provenance 读端点成员含访客可读，非成员 403 `NOT_PROJECT_MEMBER`；D15-2 合并沿用草稿采纳权限；D15-3 归档沿用 PATCH 权限（管理员） |
| 性能 | 基线树重取走既有 `listBaselineModules` / `listBaselineFunctions`（页 200），不新增 N+1；详情面板 provenance 按需单查；推导阶段 2 输入为结构摘要不含正文 |
| 兼容 | 旧 `/analyses/{id}/apply` 与 `ApplyResultOut` 零改动；既有 18 期 e2e 受影响处改断言不删用例（R29）；`CONFIRM_REQUIRED` 退役同步改断言 |
| 运行时依赖 | 本期无新增运行时依赖（N5） |

---

## 9. 依赖与影响

| 依赖 | 说明 |
|---|---|
| 18 期 T303a 的回写链路 | E6 在其内部改规则：抽取 / 比较 / 写入 / 审计骨架沿用，只改「语义校验」「四字段统一追加」「provenance 落库」三处 |
| 18 期 T303c 的契约 | apply 请求体不变、响应 +3 具名字段；新读端点纳入契约 → 22 端点 / 39 对（T310b） |
| 18 期 T303b 的前端 | 二次确认弹窗重做（T308）；既有 testid 零改名；`CONFIRM_REQUIRED` 退役 |
| 18 期 T304 的进度条口径 | E4 只改文案，不动命中口径与 X/Y（AC-528） |
| 18 期 T299a 的容错口径 | 阶段 2 降级沿用「部分失败不整轮回滚」，但新增 `merge_skipped` / `merge_skip_reason` 与 `partial_failure` 区分；章节失败既有口径不变 |
| `tests/llm/test_openai_compat.py` | D13 改 `temperature` 默认 `None` 后改断言不删用例（T316a） |
| `specs/验证约定.md §8` | 模板强化 = 模型主判；代码兜底只做窄判据（N6 / R44）；P2-3 记录退化比例 |
| 17-1 / 17-7（`graph_path` 落点解耦） | D11 同批做（T320） |
| 17-2 ~ 17-4 / 17-5 | D11 登记不做（N7 / N8） |
| 17-10 其余 5 组 | D11 做（T321a ~ T321e） |
| P2-2 非 Matrix 泛化 | 真实模型复跑依赖真实 provider（`minimax` / MiniMax-M3）；无凭据则本期无法通过 AC-536 |
| `specs/验证约定.md` 文档债 | 新增 R45（阶段 2 豁免）与 R49（可复现口径）；R44 的 19 期缩窄评估落 P2-3 记录（T323 / T324 回填） |

---

## 10. 风险与规避

| 风险 | 表现 | 规避 |
|---|---|---|
| 阶段 2 归并把结构改坏 | 候选树结构错乱，采纳后基线更差 | 阶段 2 只允许合并/重命名、不允许新增功能；功能数校验（≤ 阶段 1，超出丢弃阶段 2 并标 `merge_skipped`）；失败保留阶段 1 |
| 上下文变长挤掉章节正文 | 正文被截，抽取质量下降 | 预算分账（25% / 正文保底）；单测钉住「正文优先」；超限注明省略数量 |
| 「保留 + 追加」让字段迅速触顶 500 | 历史内容丢失 | 追加保原值优先、从尾部截；响应 `writeback_truncated_fields` 回报；不改列宽 |
| 语义校验过严导致大面积失败 | 用户点应用变更被整批拒 | 校验只针对 `api_info` 四段结构（窄判据），其余三字段不校验；**契约与校验同源**（T306 同文件把四段结构写进抽取 prompt，先用真实样本验误杀率）；拦截条目单列展示并说明原因；拦截整批不写但**原值不丢**（R46） |
| provenance 与实际字段值漂移 | 界面显示来自某分析但用户已手改 | provenance 只表示「写入时」来源；界面先只做来源标，漂移提示留待真实反馈 |
| 阶段 2 调用被算成违反 R28 | 收官红线自检报红 | D2 新增 R45 豁免并登记两处调用数对照；R28 本条不动 |
| 既有 e2e 断言漂移 | 18 期弹窗重做 / 已固化改文案 / Tab 改名导致红 | 改断言不删用例（R29）；既有 testid 零改名；§7.1 逐条登记 |
| 真实模型不可复现 | 同文档两次结构不同 → AC-532 偶发红 | D13 固定推导 `temperature=0`；审计记录参数；provider 不支持固定时验收记录显式标注「不可复现」 |
| D13 影响面外溢 | 其他任务都带 temperature 导致行为变化 | 仅 `temperature is not None` 才写请求体；仅推导链路显式传 0；单测断言默认 body 无 temperature |
| 存量数据被误判 | 存量字段格式不统一 → 校验大面积拦 | 校验只作用于本次新写入值，不校验存量 |
| 功能点双活 / 失效误杀（D15） | 新名采纳后新旧双活；按未命中自动归档误杀 | D15 = A：不自动失效；采纳同名防护三选一；失效走人工归档 + 影响提示；自动失效 / 完整合并 / 换父登记 20 期（N9 ~ N12） |

---

## 11. 后续期（20 期候选，本期只登记不做）

| 编号 | 项 | 为什么 19 期不做 |
|---|---|---|
| **20-A1** | 自动失效（变更文档说下线 → 自动 deprecated） | 未命中 ≠ 失效；变更文档常只覆盖增量章节，自动失效会误杀；需权威删除信号 / 模型「明确下线」判定 + 人工确认策略 |
| **20-A2** | 旧行失效 / 取代关系 + 版本留痕 | 19 期只做保留 + 追加 + provenance 高亮；完整版需定义行级状态（原行 / 新增行 / 被取代行）、版本号与展示（功能点当前无 `version_no`） |
| **20-A3** | 功能点合并的完整结构写路径（新点 + 旧归档指向新 + 下游重新关联） | 19 期只做三选一「合并到已有点」，不做旧→新结构关系与下游重新关联 |
| **20-A4** | 功能点换父（移到别的功能） | 19 期 E7 仅做功能节点迁移到目标模块；换父需新端点 + 下游影响机制 + 审计口径 |

> **另登记不做（既有项）**：17-2 ~ 17-4 跨批次 / 跨版本聚合、17-5 基线快照老化（D11 已拍板不做）。






