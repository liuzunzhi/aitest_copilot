# AI 辅助测试平台 · 项目地图

> **一句话**：这是一个基于 LLM 的自动化测试辅助平台，主打「文档 → 基线 → 增量 → 用例 → 执行」的闭环——把需求文档喂给大模型，自动长出功能基线、增量影响分析、测试点与测试用例，并接上自动化执行与报告。

- 后端：FastAPI + SQLAlchemy 2.0 + MySQL + Redis + Alembic
- 前端：React 18 + TypeScript + Vite + Ant Design 6
- 大模型：统一 Provider 抽象（OpenAI 兼容协议）+ Mock 实现，测试零真实网络
- 研发方法：Spec Coding（`specs/` 下 spec / plan / tasks 三件套 + 可执行验收标准）
- 当前进度：**18 期已收官**（后端 3134 passed + e2e 199 条，迁移 head `0045`；收官总结见 `specs/18-project5-issues-closure/收官总结.md`）

---

## 0. 核心能力速览

| 能力 | 落地期 | 一句话 | 关键入口 |
|---|---|---|---|
| 文档 → 功能基线 | 04 | 从需求文档推导「模块 / 功能 / 功能点」三级基线，带标签、快照与审核 | `app/baselines/derive.py` |
| 增量分析 | 05 → **15 重构** | 「生效基线 ⟷ 新文档章节」做**实体级精准比对**：行级 diff + 图扩散 + 防呆匹配，产出「变更 / 受影响 / 新增」三类结果 | `app/incremental/matcher.py`、`match_scope.py`、`graph_walk.py`、`match_router.py` |
| 章节引用图 | 12 / 12.5 | 章节间的 `references / depends_on` 边，AI 分析 + 人工评审闭环 | `app/incremental/links.py`、`link_analyze.py` |
| **变更波及分析** | **13**（后端保留） | 基于章节关联图谱的**多跳扩散（最多 3 跳）**，实时算出受影响的基线实体清单 | `app/incremental/impact.py`、`impact_router.py` |
| **新实体草稿池** | **13** | AI 发现「基线里还不存在」的功能时不再丢弃，落成可编辑草稿，人工**采纳**进基线 | `app/models/baseline_new_drafts.py`、`app/baselines/new_drafts.py` |
| **迭代结清** | **13** | 一键**归档本轮结论 + 逻辑清除本轮标签**，为下一迭代留出干净底座 | `POST .../incremental/analyses/{id}/settle` |
| **增量分析闭环** | **15** | 匹配结果**落库**可回看；主表【应用变更】固化、Tab ② 草稿采纳进基线，形成「比对 → 固化」闭环 | `app/incremental/match_router.py`、`MatchAnalysisPanel.tsx` |
| **字段级回写** | **18** | 【应用变更】1 次聚合抽取四字段白名单（`constraints` / `expected_results` / `function_desc` / `api_info`）；归一化比较去重，冲突 / 覆盖 409 两码 + 二次确认重提；新 `submitted` revision + 双审计；前端提示回写字段与二次确认弹窗 | `app/incremental/apply.py`、`MatchAnalysisPanel.tsx` |
| **推导质量与归属** | **17 / 18** | 推导模板 **V5**（输出示例补 `function_desc` / `api_info`，迁移 `0045`）；坏 JSON 单章重试 1 次 / 跳过 + 部分失败中文展示；模块级跳转预期下沉兜底；模块归属模型主判 + 原文出现校验兜底 | `app/baselines/derive.py`、`app/incremental/match_semantic.py` |
| **全界面可读性** | **17 / 18** | 来源列 / 提示列拆分、候选清单中文化（未知类型本地兜底）、错误码 / 409 冲突码中文映射、Tooltip 只显中文说明 | `MatchEntityTable.tsx`、`MatchTraceDrawer.tsx`、`web/src/api/client.ts` |
| **大模型高可用基建** | **12.11** | 支持**关闭思维链**（按模型族动态分派参数）与 `max_tokens` 输出上界 | `app/llm/openai_compat.py`、`app/llm_admin/provider_service.py` |
| 测试点 / 测试用例 | 07 / 08 | 由基线与测试点派生测试点与用例，支持评审、待复核指纹、Excel 导出 | `app/test_points/`、`app/test_cases/` |
| 自动化执行 | 09 | 扫描测试资产入库，pytest 执行器编排与报告追溯 | `app/automation/` |
| 流程基线 | 10 | 场景 CRUD、步骤覆盖、关联功能基线、反推与审核快照 | `app/process_baselines/` |

### 增量分析是怎么算的（15 期终局形态）

```
① 分析范围（用户勾选「分析根」章节）
   只算勾选章节里的需求实体；跨版本 / 跨文档一律不算

② 基线侧锚定（行级 diff）
   用基线实体自带的 source_version_id + source_chapter_id 定位基线侧旧正文，
   与目标侧正文做行级 hunks；超 2000 字降级为段落截取比对

③ 图扩散（默认 1 跳，硬上限 2）
   只认 status='approved' 的 references / depends_on 边；
   置信度沿路连乘，< 0.5 丢弃，单根最多 50 个上游章节

④ 防呆匹配（LLM + L2 护栏）
   逐实体判 modify / depend / null；越界目标、无理由、自相矛盾三类硬丢弃；
   约束词命中强制 changed；运维侧词 / 入口类候选剔除

⑤ 三类结果
   变更（changed）/ 受影响（affected）进主表；
   新增（new）落 baseline_new_drafts 草稿池（Tab ② 人工采纳）

⑥ 四个写操作
   应用变更 → 写 baseline_labels + incremental_labels（成对，不产生游离标签）；
              18 期起同时做 1 次字段级回写抽取（四字段白名单），内容不同 409 二次确认，
              有回写时新建 submitted revision + 双审计（不自动批准）
   草稿采纳 → 建实体 + 写标签，source_method='incremental_new'
   丢弃草稿 → 只改状态，行不删
   结　　清 → 归档结论 + 清本轮标签（impact.settle_round，入口在「基线管理」Tab）
```

> **匹配结果落库**：新链路把结果行写进 `incremental_match_results`（判定理由 / diff 摘录 /
> 传导路径一并留存），刷新后可回看、可溯源；重跑时旧结果 `status='archived'`，**不物理删行**。
> **不产生游离标签**：应用变更与草稿采纳都成对写「基线标签 + 增量映射」，结清只动有映射的本轮标签。

**13 / 13.5 期的旧形态已退役**：「第二遍裁决」「评审回写」「手动选种子」「章节局部结论」
以及旧「增量分析」Tab 的 10 个前端组件均已下线（T244）。13 期「变更波及」的 8 个后端端点**保留**，
其中 `settle` 仍被结清使用，其余仅作历史兼容；其算法现状如下（已按 14 / 15 期修正）：

```
① 种子提取（三通道合并，同章节只留最高优先级）
   draft > analysis > history
   └─ 种子 = 「章节内含有带 changed / affected 标签的实体」的章节
      （14 期 T220 起**手动通道已删除**——波及扫描不接受用户勾选种子）

② 章节级扩散（最多 3 跳，全局 visited 断环）
   只认 status='approved' 的 references / depends_on 边
   路径置信度沿路连乘 Π edge.confidence，NULL 视为 1.0

③ 实体级映射（三通道）
   通道 A（结论）：incremental_conclusions → 保留实体原有标签
   通道 B（归属兜底）：baseline_*.source_chapter_id 落在种子章节 → 标签恒为 unchanged
   渠道 C（扩散命中）：实体所在章节被路径命中 → 标签恒为 affected
   同一实体多通道命中时按 A > B > C 取最高优先级

④ 两个写操作（扫描本身只读）
   应用变更 → 写标签 + 映射（13 期端点 /impact/review 保留，前端已不再调用）
   结　　清 → 结论 status='archived' + 本轮标签 clear_reason='requirement_done'
```

---

## 1. 全局目录树

```
aitest_copilot/
├── app/                          # 后端应用
│   ├── main.py                   # 应用入口 + 全部路由注册（含 13 期 impact_router / 15 期 match_router）
│   ├── common/                   # 通用基建
│   │   ├── config.py             # 配置（.env / 环境变量，必填项缺失即启动失败）
│   │   ├── db.py                 # SQLAlchemy 引擎与会话（连接即强制 UTC）
│   │   ├── deps.py               # 鉴权依赖 current_user（令牌 → 未吊销 → 未过期 → active）
│   │   ├── permissions.py        # 项目级权限判定（成员 / 管理员 / 可读）
│   │   ├── errors.py             # 全局错误码与异常处理（含 13 期 GUEST_NOT_ALLOWED 等）
│   │   ├── audit.py              # 审计写入
│   │   ├── security.py           # 密码哈希、令牌
│   │   ├── settings.py           # 系统配置（落库）
│   │   ├── progress.py           # 12.9 期：长耗时任务进度（进程内存快照，无新表）
│   │   ├── graph_snapshot.py     # 14 期：章节引用图快照（建/复用 + 边快照）
│   │   ├── clock.py / captcha.py / scoped_repo.py
│   ├── models/                   # ORM 模型（新增模型必须在此 import）
│   │   ├── user.py / token.py / project.py / application.py / system.py
│   │   ├── document.py / baseline.py / baseline_derive.py / baseline_review.py
│   │   ├── baseline_new_drafts.py   # 13 期：基线外新实体草稿表
│   │   ├── chapter_link.py / chapter_graph.py / incremental.py / llm.py
│   │   ├── test_point.py / test_case.py / automation.py / process_baseline.py
│   ├── auth/                     # 01 登录、注册、改密、令牌
│   ├── users/                    # 01 用户管理（系统管理员）
│   ├── projects/                 # 02 项目、成员、概览、待办
│   ├── applications/             # 02 项目申请（申请人与项目管理员侧）
│   ├── admin/                    # 02 全局申请审批
│   ├── documents/                # 03 文档上传与解析（docx / pdf）、章节、版本
│   ├── baselines/                # 04 功能基线：模块/功能/功能点、标签、快照、审核、反推
│   │   └── new_drafts.py         # 13 期：草稿 CRUD / 编辑 / 丢弃 / 采纳进基线
│   ├── incremental/              # 05 / 15 增量分析：基线精准比对 + 图扩散 + 防呆匹配（旧轨已退役）
│   │   ├── context.py / context2b.py / engine.py / second_pass.py
│   │   ├── links.py / links_router.py / link_analyze.py / apply.py
│   │   ├── impact.py             # 13 期：种子三通道 + 3 跳扩散 + 实体三通道映射 + 结清（后端保留）
│   │   ├── impact_router.py      # 13 期：波及 / 草稿 / 结清共 8 个端点（独立路由文件）
│   │   ├── matcher.py / match_prompt.py / match_context.py / match_scope.py
│   │   ├── match_config.py / graph_walk.py / text_diff.py / anchor.py / chapter_diff.py
│   │   ├── match_router.py       # 15 期新链路：建记录 / scope-run / 进度 / 结果 / 固化；18 期字段级回写契约
│   ├── llm/                      # 06 大模型底座：Provider、Mock、JSON 容错、加密、留痕
│   │   └── openai_compat.py      # 12.11 期：关闭思维链（按模型族分派）+ max_tokens
│   ├── llm_admin/                # 06 大模型配置与提示词模板管理（系统设置页）
│   ├── test_points/              # 07 测试点分析
│   ├── test_cases/               # 08 测试用例分析（含 Excel 导出）
│   ├── automation/               # 09 自动化执行：扫描、入库、执行器、报告
│   └── process_baselines/        # 10 流程基线（场景 CRUD、步骤覆盖、关联、反推）
│
├── web/                          # 前端
│   └── src/
│       ├── main.tsx / App.tsx    # 路由表
│       ├── api/                  # client.ts（axios 封装 + 错误码中文）+ index.ts（接口与类型）
│       ├── auth/                 # AuthProvider / RequireAuth
│       ├── layout/AppLayout.tsx  # 侧边栏 + 顶栏 + 角色标签
│       └── pages/                # 页面与 Tab 组件
│           ├── ProjectDetailPage.tsx        # 项目详情：8 个顶层 Tab 的宿主
│           ├── ProjectDocumentsTab.tsx / ProjectBaselinesTab.tsx / ProjectBaselineTree.tsx
│           ├── ProjectTestPointsTab.tsx / ProjectTestCasesTab.tsx
│           ├── ProjectAutomationTab.tsx / ProjectTodoCard.tsx
│           ├── ProjectBaselineManagementTab.tsx  # 顶层「基线管理」Tab（功能基线 / 流程基线）
│           ├── ChapterLinkDrawer.tsx / ChapterLinkTable.tsx  # 12 期：章节引用图
│           ├── ProjectProcessBaselineTab.tsx / ProcessBaselineDrawer.tsx / ProcessBaselineReviewDrawer.tsx  # 10 期：流程基线
│           ├── MatchAnalysisPanel.tsx       # 15 期：增量分析（页面标题：增量分析 · 精准比对）
│           ├── MatchChapterTree.tsx         # 15 期：可勾选章节树（分析根）
│           ├── MatchEntityTable.tsx         # 15 期：匹配结果主表
│           ├── MatchNewDraftPanel.tsx       # 15 期：新增实体面板（Tab ②）
│           ├── MatchDiscardedPanel.tsx      # 15 期：未命中与丢弃（Tab ③）
│           ├── MatchTraceDrawer.tsx         # 15 期：详情抽屉（四段）
│           └── settings/         # LlmProviderPanel（含思维链开关）/ PromptTemplatePanel
│
├── migrations/                   # Alembic 迁移（当前 head = 0045）
│   ├── env.py
│   └── versions/0001_baseline.py … 0045_derive_template_v5_field_examples.py
│
├── tests/                        # 后端测试 + Playwright 前台 e2e
├── specs/                        # 各期 spec / plan / tasks（与代码同库提交）
├── scripts/                      # dev_check.py / run_e2e.py / check_migration.py / check_frontend_contract.py …
├── pyproject.toml / alembic.ini
└── PROGRESS.md                   # 开发进展看板（每次开工前必读）
```

---

## 2. 核心模块指南（01 ~ 18 期）

> 快速定位：后端 Router（前缀）→ 核心 Service / 引擎 → 前端 Tab 入口。

| 期 | 模块 | 后端 Router | 核心 Service / 引擎 | 前端入口 |
|---|---|---|---|---|
| 01 | **Auth** 登录注册 | `app/auth/router.py`<br>`/api/auth` | `app/auth/service.py`、`app/auth/tokens.py` | `pages/LoginPage.tsx`<br>`auth/AuthProvider.tsx` |
| 02 | **Projects** 项目与申请 | `app/projects/router.py`（`/api/projects`）<br>`app/applications/router.py`（`/api/applications`）<br>`app/admin/applications_router.py`（`/api/admin`）<br>`app/users/router.py`（`/api/admin/users`） | `app/projects/service.py`、`query_service.py`、`apply_service.py` | `pages/ProjectListPage.tsx`<br>`AvailableProjectsPage.tsx`、`MyApplicationsPage.tsx`、`AdminApplicationsPage.tsx`、`AdminUsersPage.tsx` |
| 03 | **Documents** 文档解析 | `app/documents/router.py`（`/api/projects/{id}/documents`） | `app/documents/service.py`、`parser.py`、`pdf.py` | 项目详情 **「文档」Tab**<br>`ProjectDocumentsTab.tsx` |
| 04 | **Baseline** 功能基线 | `app/baselines/router.py`（`/api/projects/{id}/baselines/...`） | `app/baselines/service.py`（模块/功能/功能点、标签、快照、审核）、`derive.py`（反推引擎）、`approval.py`、`references.py`、`constants.py` | 项目详情 **「基线管理」Tab**<br>`ProjectBaselineTree.tsx`、`ProjectBaselineSnapshots.tsx`、`BaselineDeriveDrawer.tsx`、`BaselineReviewDrawer.tsx` |
| 05 | **Incremental** 增量分析 | `app/incremental/router.py`（`/api/projects/{id}/incremental`）<br>`app/incremental/match_router.py`（**15 期新链路**：建记录 / scope-run / 进度 / 结果 / 固化；**18 期** `match-results/apply` 接入 1 次聚合抽取字段级回写 + 409 二次确认 + 4 个顶层扁平 `writeback_*` 字段）<br>`app/incremental/links_router.py`（`.../documents/{id}/versions/{vid}/links`） | `app/incremental/service.py`、`matcher.py`（**15 期**：防呆匹配 + L2 护栏）、`match_prompt.py`、`match_context.py`、`match_scope.py`、`match_config.py`、`graph_walk.py`、`text_diff.py`、`anchor.py`、`chapter_diff.py`、`engine.py`、`context.py` / `context2b.py`、`second_pass.py`、`apply.py`、`links.py` | 项目详情 **「增量分析」Tab**（15 期新链路，**旧轨同名 Tab 已于 T244 退役**；页面内标题「增量分析 · 精准比对」）<br>`MatchAnalysisPanel.tsx`、`MatchChapterTree.tsx`、`MatchEntityTable.tsx`、`MatchNewDraftPanel.tsx`、`MatchDiscardedPanel.tsx`、`MatchTraceDrawer.tsx`、`ChapterLinkDrawer.tsx` |
| 06 | **LLM** 大模型与模板 | `app/llm_admin/router.py`<br>`admin_router`（`/api/admin/llm-providers`、`/api/admin/prompt-templates`）<br>`templates_router`（`/api/prompt-templates`） | `app/llm_admin/provider_service.py`、`template_service.py`；底座 `app/llm/provider.py`、`openai_compat.py`、`mock.py`、`json_utils.py`、`crypto.py`、`run_log.py` | **「系统设置」页**<br>`pages/settings/LlmProviderPanel.tsx`、`PromptTemplatePanel.tsx` |
| 07 | **TestPoints** 测试点 | `app/test_points/router.py`（`/api/projects/{id}/test-points`） | `app/test_points/service.py`、`engine.py`（纯函数）、`context.py` | 项目详情 **「测试点」Tab**<br>`ProjectTestPointsTab.tsx`、`TestPointDrawer.tsx` |
| 08 | **TestCases** 测试用例 | `app/test_cases/router.py`（`/api/projects/{id}/test-cases`） | `app/test_cases/service.py`、`engine.py`、`context.py`、`fingerprint.py`（SHA-256 待复核判定）、`labels.py`、`exporter.py`（Excel 导出） | 项目详情 **「测试用例」Tab**<br>`ProjectTestCasesTab.tsx`、`TestCaseDrawer.tsx`、`TestCaseStepsEditor.tsx` |
| 09 | **Automation** 自动化执行 | `app/automation/router.py`（`/api/projects/{id}/automation`） | `app/automation/service.py`（扫描入库、执行编排、报告）、`scanner.py`（纯函数扫描）、`runner.py`（pytest 执行器） | 项目详情 **「自动化执行」Tab**<br>`ProjectAutomationTab.tsx`、`AutomationScanModal.tsx`、`AutomationReportDrawer.tsx` |
| 10 | **ProcessBaseline** 流程基线 | `app/process_baselines/router.py`（`/api/projects/{id}/process-baselines`） | `app/process_baselines/service.py`（场景 CRUD、步骤覆盖、关联）、`derive.py`（反推）、`schemas.py` | **「基线管理」Tab → 二级子菜单「流程基线」**<br>`ProjectProcessBaselineTab.tsx` |
| 11 | **NavTabs** 导航收敛 | —（纯前端） | — | `ProjectDetailPage.tsx`（顶层 10 → 8 个 Tab）、`ProjectMembersTab.tsx` |
| 12 / 12.5 | **ChapterLink** 章节引用图 | `app/incremental/links_router.py`（9 个端点：列表 / 新建 / 抽取引用 / AI 分析 / 单条与批量采纳 / 编辑 / 删除 / 变更历史） | `app/incremental/links.py`、`link_analyze.py`（AI 分析 + 优雅降级）、`app/models/chapter_link.py` | `ChapterLinkDrawer.tsx`、`ChapterLinkTable.tsx`、`ChapterLinkDetailModal.tsx` |
| 12.6 ~ 12.9 | **Baseline UX** 基线体验 | `app/baselines/router.py`（推导进度接口等） | `app/common/progress.py`（进度快照） | `ProjectBaselineTree.tsx`、`BaselineDetailPanel.tsx`、`AiProgressLog.tsx` |
| 12.10 | **MatchFix** 增量「瞎认亲戚」修复（**旧轨，已退役**） | —（既有端点内改） | `app/incremental/engine.py`（防呆三条）、`context.py`（Prompt 硬约束）、`service.py`（`target_name` 读时注入） | `incrementalMeta.tsx`（现仅被章节引用图组件复用） |
| 12.11 | **Thinking** 关闭思维链 | `app/llm_admin/router.py`（配置项透传） | `app/llm/openai_compat.py`（按模型族分派 `thinking` / `enable_thinking` / `reasoning_effort`）、`app/llm/provider.py`（唯一工厂入口） | `pages/settings/LlmProviderPanel.tsx`（思维链开关 + max_tokens） |
| **13** | **Impact** 变更波及分析 | `app/incremental/impact_router.py`（8 个端点，见下表） | `app/incremental/impact.py`（种子三通道 → 3 跳 BFS → 实体三通道映射 → 结清） | **旧前端已于 15 期 T244 退役**（`ProjectIncrementalDrawer` / `IncrementalImpactPanel` / `ImpactEntityTable` / `ImpactChapterTree` / `ImpactTraceDrawer`）；后端端点**保留**（结清仍用 `settle_round`） |
| **13** | **NewDraft** 新实体草稿池 | 同上（草稿 4 端点） | `app/baselines/new_drafts.py`（列表 / 落库 / 编辑 / 丢弃 / 采纳）、`app/models/baseline_new_drafts.py` | **旧 `NewDraftPanel.tsx` 已于 T244 退役**；新链路复用同一套草稿端点 → `MatchNewDraftPanel.tsx`（Tab ②） |
| **13** | **Settle** 迭代结清 | `POST .../incremental/analyses/{id}/settle`（**限管理员**） | `impact.py::settle_round`（归档结论 + 清本轮标签 + 审计 + 幂等） | `ProjectBaselineManagementTab.tsx`（`incremental-settle-section`） |
| **15.5 / 15.6** | **MatchPolish / Evidence** 精准比对体验与纠错闭环 | `app/incremental/match_router.py`（批次聚合、撤销 `revoke`、单条详情、运行留痕） | 批次聚合 / 失败不清空 / 语义补全 Prompt 进模板表；撤销（标签 `cleared` + 行归档，`category` 不变）；上下文快照 + 逐跳置信度 | `MatchAnalysisPanel.tsx`、`MatchTraceDrawer.tsx`、`MatchRunLogDrawer.tsx` |
| **16** | **BaselineFirst** 推导归并 / 布局 | `app/baselines/router.py` | 推导实体抽取收敛、模块/功能名归一化归并、候选剔除与丢弃分离、新增实体所属模块 | `ProjectDetailPage.tsx`（8 Tab + 工作区布局）、`MatchNewDraftPanel.tsx`、`MatchDiscardedPanel.tsx` |
| **17** | **MatchReview** 基线语义回正与匹配可审 | `app/incremental/match_router.py`（`override` / `DELETE override`）、`app/baselines/router.py` | 字段分工 `function_desc` / `api_info`；`validate_module_name` 原文校验；人工改判 4 列留痕 + 审计；可读性整改 | `MatchEntityTable.tsx`（来源 / 提示列）、`BaselineDetailPanel.tsx` |
| **18** | **Closure** 项目 5 问题收官 | 迁移 `0045`（V5 输出示例补两键）；`match-results/apply` 字段级回写 + `ImpactReviewIn/Out` | 坏 JSON 单章重试 / 跳过 + 部分失败；跳转预期下沉兜底；模块归属模型主判 + 原文兜底；字段级回写（冲突 409 / 二次确认 / 新 revision / 双审计）；进度条行粒度；契约 21 端点 / 38 对 | `MatchAnalysisPanel.tsx`（回写提示 + 二次确认）、`MatchNewDraftPanel.tsx`（回执 / 筛选）、`MatchTraceDrawer.tsx` |

### 13 期端点一览（后端保留，旧前端已退役；前缀 `/api/projects/{project_id}/incremental`）

| 方法 | 路径 | 作用 | 权限 |
|---|---|---|---|
| GET | `/analyses/{analysis_id}/impact` | 实时扫描（**只读**） | 成员（非访客） |
| POST | `/analyses/{analysis_id}/impact/review` | 应用变更（13 期旧端点，保留）：勾选实体写成基线标签 | 成员（非访客） |
| GET | `/analyses/{analysis_id}/changed-entities` | 变更实体清单（只读，独立分页） | 成员（非访客） |
| GET | `/analyses/{analysis_id}/new-drafts` | 草稿列表（只读） | 成员（非访客） |
| PATCH | `/new-drafts/{draft_id}` | 编辑草稿（名称 / 描述 / 归属章节 / 标签） | 成员（非访客） |
| POST | `/new-drafts/{draft_id}/adopt` | 采纳草稿进基线（`source_method='incremental_new'`） | 成员（非访客） |
| POST | `/new-drafts/{draft_id}/skip` | 丢弃草稿（**行不删**，只改状态） | 成员（非访客） |
| POST | `/analyses/{analysis_id}/settle` | **结清本轮变更**：归档结论 + 清本轮标签 | **仅管理员**（`NOT_PROJECT_ADMIN`） |

> **访客拦截**：访客（`role='guest'`）在这 8 个端点上一律 **403 `GUEST_NOT_ALLOWED`**（13 期新增错误码）。
> 拦截顺序是「**先判项目成员、再判访客**」——顺序反了会让非成员收到「你是访客」，泄露项目存在访客角色。
> 结清端点走 `ensure_admin`，访客与普通成员一样得到 403 `NOT_PROJECT_ADMIN`。

### 15 期新增端点一览（新链路，前缀 `/api/projects/{project_id}/incremental`）

| 方法 | 路径 | 作用 | 权限 |
|---|---|---|---|
| POST | `/match-analyses` | 建一条新链路分析记录（**不跑第一遍**），绑定基线 / 文档版本与图快照 | 项目管理员 |
| POST | `/analyses/{id}/scope-run` | **异步**跑匹配：立即返回 `task_id`，后台线程执行（保存到库） | 项目管理员 |
| GET | `/analyses/{id}/scope-progress` | 读一次匹配进度（404 = 进度不可用，前端停止轮询） | 成员（含访客） |
| POST | `/analyses/{id}/match-results/apply` | **【应用变更】**：勾选行写基线标签 + 增量映射 +（18 期）字段级回写；内容不同返回 409 `MATCH_WRITEBACK_CONFLICT` / `MATCH_WRITEBACK_CONFIRM_REQUIRED`，带 `confirm=true`（可带 `confirm_fields`）重提；响应含 4 个顶层扁平 `writeback_*` 字段 | 成员（非访客） |
| GET | `/analyses/{id}/match-results` | 匹配结果列表（主表数据源，**只收 changed / affected**） | 成员（含访客） |
| GET | `/analyses/{id}/match-results/{result_id}` | 单条结果详情（判定理由 / diff 证据 / 上下文 / 传导链路） | 成员（含访客） |
| GET | `/analyses/{id}/scope-tree` | 分析根树（统计条 + 类别聚合 + 扩散徽标） | 成员（含访客） |

### 通用约定

- **权限判定顺序统一为**：`项目 404 → 归档 409 → 角色 403 → 业务校验 400`（见 `app/common/permissions.py`）。
- **路由统一前缀**：`/api/projects/{project_id}/...`；系统级为 `/api/admin/...`。
- **引擎层是纯函数**：签名里没有 `session`，不写库，便于不起 HTTP、不起数据库地逐条断言（`app/*/engine.py`、`app/automation/scanner.py`）。
- **错误码统一**：`app/common/errors.py` 集中定义（当前 **153 个错误码**），前端在 `web/src/api/client.ts` 里配中文文案。
- **前后端契约**：`scripts/check_frontend_contract.py` 校验 **21 个端点 / 38 对 schema↔TS 字段** + 请求体锚点；新增 / 删除端点或字段必须同步 `EXPECTED_ENDPOINTS` / `EXPECTED_PAIRS` 并做变异测试（R25）。
- **前端 Tab 宿主**：项目详情页 `web/src/pages/ProjectDetailPage.tsx`（顶层 8 个 Tab：概览 / 文档 / 基线管理 / 增量分析 / 测试点 / 测试用例 / 自动化执行 / 成员——「基线管理」内含二级子菜单「功能基线」/「流程基线」；「成员」内含二级子菜单「成员列表」/「加入申请」；「版本快照」并入「文档」Tab 内的卡片）。
- **一个 Provider 入口**：`app/` 下只有 `app/llm/provider.py`（工厂）与 `app/llm_admin/provider_service.py`（连通性测试）两处构造 `OpenAICompatProvider`，**任何引擎不得自建 provider**（`tests/llm/test_provider_single_entry.py` 源码扫描防呆）。

---

## 3. 测试体系

### 目录分布（`tests/`，共 3333 条：后端 3134 + e2e 199）

| 目录 | 条数 | 覆盖 |
|---|---|---|
| `tests/incremental/` | 1470 | 章节链接、标签应用、权限、状态机、基线描述 / 三结构化字段进 prompt、变更波及全链路（种子 / 扩散 / 映射 / 结清，13 期）、**15 期新链路（匹配 Prompt / 防呆护栏 / 反向图扩散 / 行级 diff / 锚定 / scope-run 异步与进度 / 固化闭环）**、**18 期字段级回写（B1=C 抽取 / 冲突 409 / confirm / 新 revision / 双审计）** |
| `tests/baselines/` | 327 | 模块/功能/功能点 CRUD、标签、快照、审核、反推、保留策略、三结构化字段读写与推导（12.7）、**草稿 CRUD / 采纳 / 迁移（13 期）**、**18 期 V5 两键 / 单章重试跳过 / 跳转下沉** |
| `tests/llm/` | 234 | Provider 工厂、OpenAI 兼容、JSON 容错（thinking / code fence）、密钥加解密、模板与运行留痕、**关闭思维链与 max_tokens（12.11）** |
| `tests/process_baselines/` | 176 | 流程基线数据层与迁移、场景 CRUD、步骤覆盖、关联功能基线、反推、审核快照 |
| `tests/projects/` | 160 | 项目 CRUD、成员与角色、项目隔离、申请与审批、概览、待办计数 |
| `tests/automation/` | 141 | 扫描路径安全、入库、资产 CRUD、执行器超时与死锁防护、报告追溯 |
| `tests/test_cases/` | 141 | 用例生成引擎、步骤覆盖、评审、待复核指纹、Excel 导出、权限 |
| `tests/common/` | 112 | 审计覆盖、权限、安全、配置、验证码、迁移静态检查 |
| `tests/test_points/` | 101 | 测试点生成引擎、评审、待复核、留痕、权限 |
| `tests/migrations/` | 79 | 迁移链与往返（`0045` 模板 V5 / 降级逐字还原 V4 / `0044` 零 diff） |
| `tests/documents/` | 78 | 上传、解析、章节、版本激活/作废、下载、概览计数 |
| `tests/auth/` | 58 | 注册、登录、登出、令牌、改密、密码重置、守卫 |
| `tests/users/` | 33 | 用户管理、角色 |
| `tests/integration/` | 3 | 审计链路贯通 |
| `tests/test_config.py` / `test_db.py` / `test_models.py` | 21 | 配置、连接、模型基线 |
| `tests/e2e/` | **199** | Playwright 前台用例（真实浏览器，独立执行） |

### 规模与执行方式

- **当前规模：后端 3134 条（`pytest` 全量）+ e2e 199 条 = 3333 条**，覆盖 01 ~ 18 期全部模块；18 期全量结果：后端 **3134 passed / 0 failed**，e2e **197 passed / 2 failed（均登记存量清单）/ 清单外新红 0**。
- 后端与 e2e **分开跑**：平台 `addopts` 含 `-m 'not e2e'`，全量 pytest 默认自动排除 e2e。

```powershell
# 后端全量（串行，禁止用 -n auto）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml

# 读统计数字（不要靠肉眼找统计行）
$x = [xml](Get-Content var\pytest-full.xml -Raw)
"tests=" + $x.testsuites.testsuite.tests + " failures=" + $x.testsuites.testsuite.failures

# e2e 全量（自动起 8001/5174，指向 e2e 库）
.\.venv\Scripts\python.exe scripts\run_e2e.py

# 开跑前环境自检
.\.venv\Scripts\python.exe scripts\dev_check.py            # dev 库
.\.venv\Scripts\python.exe scripts\dev_check.py --expect-db e2e
```

- **必须串行**：`pytest -n auto` 会让多 worker 压同一个 MySQL 库，实测出现 `(1213) Deadlock` / `(1305) SAVEPOINT does not exist`（与业务代码无关）。
- **不要在命令行重复加 `-q`**：`pyproject.toml` 的 `addopts` 已含 `-q`，重复加会变成 `-qq`，**pytest 的统计行会被整个吞掉**。
- 命名约定：后端 `test_ac_<AC号>_<场景>`，e2e `test_ac_<AC号>_<场景>_ui`，与 `specs/` 的验收标准一一对应。
- **零真实 socket**：所有 LLM 相关测试一律走 `httpx.MockTransport` 或 Mock Provider。

### 防雷机制（新增，交付前必跑）

| 脚本 | 防的是什么 | 怎么用 |
|---|---|---|
| `scripts/check_migration.py` | **迁移探针误连业务库真执行 DDL**（13 期 T193 真踩过：一次探针把唯一索引真删了，后续正式迁移直接报 1091） | `.\.venv\Scripts\python.exe scripts\check_migration.py --column incremental_conclusions.status`（也支持 `--name` / `--table`；**只读复核**，按列/索引/表三种粒度精确匹配，避免既有历史漂移误报） |
| `scripts/check_frontend_contract.py` | **前后端字段漂移**（前端 TS 类型是手写的，与后端 Pydantic 各写一份，字段名对不上要等运行时才发现） | `.\.venv\Scripts\python.exe scripts\check_frontend_contract.py`（机器比对「后端 schema 字段集 ↔ 前端 TS 接口」+「前端调用路径 ↔ 后端实际注册端点」） |
| `scripts/check_migration_roundtrip.py` | 迁移**往返**不干净（降级后枚举/结构漂移） | `.\.venv\Scripts\python.exe scripts\check_migration_roundtrip.py` |
| `scripts/dev_check.py` | 「看起来全通、数据却写错库」（端口被旧后端占住） | `.\.venv\Scripts\python.exe scripts\dev_check.py --expect-db e2e` |

> **解析型校验脚本铁律**（`specs/验证约定.md` §3.7）：解析出 **0 条 = 失败**，不是通过；
> 脚本必须自带**期望数量断言**；交付前必须做**变异测试**（改坏 → 报红 → 恢复 → 转绿）。

---

## 4. 快速启动

### 4.0 ⚠️ 保命提示（先看这里）

1. **跑后端全量前必须先起 Docker**（MySQL + Redis）。
   容器没起时，pytest 会在会话级守卫处**直接中止**（不是几百条用例各报一遍连不上库）：
   ```powershell
   docker ps                       # 确认 aitest-mysql / aitest-redis 在跑
   docker start aitest-mysql       # 没跑就起
   docker start aitest-redis
   ```
   连不上库时先看 `scripts/dev_check.py` 的输出：容器没起 → 起容器；库不存在 → 建库 + `alembic upgrade head`；密码不对 → 核对 DSN。

2. **跑真实大模型前，记得在「系统设置」里按需开启【关闭思维链】**。
   推理模型（MiniMax-M3、DeepSeek-R1 / Reasoner、Qwen3）的 `<think>` 思维链会烧光整个超时预算：
   3885 字符的 prompt 跑满 **60 秒 504**，输出 27359 字符里 99% 是思维链，JSON 答案一个字都没写出来。
   开启【关闭思维链】后：**60 秒超时 → 6 秒成功**，提升约 9 倍。
   - 位置：**「系统设置」→ 大模型配置 → 表单里的「思维链 (Thinking)」开关**（**正向语义**：打开 = 开启思维链（较慢），关闭 = 关闭思维链（极速））。
   - 该开关**全局自动生效**——需求推导 / 增量分析 / 测试点分析 / 用例生成 / 章节引用图分析全部复用同一个 `get_provider()` 工厂。
   - **参数按模型族动态分派**：`minimax` → `thinking`；`qwen3` / `deepseek-r1` / `deepseek-reasoner` → `enable_thinking`；`gpt-oss` → `reasoning_effort`；**都不匹配则不注入任何参数**（避免跨模型参数不兼容直接报 400）。
   - 同一处还能配 `max_tokens` 输出上界（**三态**：不传 = 不限制、传数字 = 设上界、传 `null` = 清空上界）。

3. **别用 `-n auto` 跑全量**（会 Deadlock），**别在命令行重复加 `-q`**（会吞掉统计行）。见 §3。

### 4.1 后端

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# 首次准备配置（复制后填 DB_DSN / LLM_SECRET_KEY）
Copy-Item .env.example .env

# 启动（开发模式）
uvicorn app.main:app --reload --port 8000
```

一键启动（后端 8000 + 前端 5173，自动开浏览器）：

```powershell
.\start_dev.bat
```

健康检查：

```powershell
curl http://localhost:8000/health
# {"status":"ok"}
```

接口文档：<http://localhost:8000/docs>

### 4.2 前端

```powershell
cd web
npm install
npm run dev            # http://localhost:5173，/api 自动代理到 127.0.0.1:8000
```

生产构建与代码检查：

```powershell
npm run build
npm run lint
```

### 4.3 数据库迁移（Alembic）

DSN 从 `.env` 读取（`alembic.ini` 里不写连接串）。当前 head = **0045**。

```powershell
# 应用到最新
alembic upgrade head

# 查看当前版本 / 历史
alembic current
alembic history

# 回退一版 / 回退到指定版本
alembic downgrade -1
alembic downgrade 0024
```

迁移往返与结构复核（改过迁移后必跑，见 §3 防雷机制）：

```powershell
.\.venv\Scripts\python.exe scripts\check_migration_roundtrip.py
.\.venv\Scripts\python.exe scripts\check_migration.py --column incremental_conclusions.status
```

> **迁移改写铁律**（`specs/验证约定.md` §3.6）：
> ① `alter_column` 必须重复指定 `existing_type` / `server_default` / `comment`（MySQL `MODIFY COLUMN` 是全量替换语义，会把列注释清成空串）；
> ② 删唯一键前先 `SHOW CREATE TABLE` 确认它是怎么建的；
> ③ **探针禁止连业务库**，必须 `as_sql=True`；
> ④ `downgrade` 删数据必须在文件头警告并实测。

### 4.4 环境要求

- Python 3.11+、Node.js 20+
- MySQL 8.0（开发库 `aitest_copilot_v2` / e2e 库 `aitest_copilot_e2e` / 干净库 `aitest_copilot_clean`）
- Redis 7
- Docker Desktop（MySQL / Redis 容器）

---

## 5. 开发约定

- **时间一律 UTC**：数据库连接建立后强制 `SET time_zone = '+00:00'`。
- **规格先行**：任何新能力先在 `specs/<期号>-<名字>/` 落 spec / plan / tasks，再写代码。
- **一任务一提交**：提交信息写清「做了什么 / 为什么」；相关改动按逻辑范围拆多个提交。
- **红线不可越**：跨期改动只允许极窄例外（如 `app/llm/mock.py` 新增 Mock 前缀分支），需在 `specs/` 中显式声明。
- **细颗粒度交付**：单个任务改动文件数 ≤ 5；纯后端接口 / 纯前端组件 / 表结构**严禁混在同一个 Task**。
- **`specs/` 随代码提交**；`doc/`、`.trae/`、`账号.md`、`var/` **不入版本控制**。
- **验收必须留证**：断言写完要做**变异测试**（改坏 → 必须报红），否则容易写出恒为真的假用例。
- 开工前先读 [PROGRESS.md](file:///d:/aitest_copilot/PROGRESS.md) 与 [specs/验证约定.md](file:///d:/aitest_copilot/specs/验证约定.md)。
