# AI 辅助测试平台 - 当前开发进展看板

> **给 AI 的强制指令**：每次新任务开始前，必须先阅读本文件，并严格遵循当前冲刺任务，严禁越界写代码。

## 1. 项目路径映射

- **代码路径**：`D:\aitest_copilot`
- **需求/Spec 路径**：仓库内 `specs/`（与代码同一代码库）
  - 模块目录：`01-auth` / `02-projects` / `03-documents` / `04-baseline` / `05-incremental-analysis`
  - **验证约定**：`specs/验证约定.md`（执行时的**铁律**：DoD / 全量命令 / 迁移改写 / 校验脚本 / 丢弃类逻辑 / Playwright 约定）
  - **前台核对记录**：`specs/前台核对记录.md`（各期**历史**前台核对点与截图存档）

## 2. 项目整体进度

- [x] 01-auth (登录)
- [x] 02-projects (项目与申请)
- [x] 03-documents (文档解析) —— **已完成（含 T84-PDF：PDF 解析支持）**
- [x] 04-baseline (基线管理、快照、标签) —— **已完成（含 T67 收尾）**
- [x] 05-increment-analysis (增量分析) —— **第一期（T68~T70）+ 第二期（T71~T78）+ 第三期 T79~T83 全部完成**；**15 期终局重构已收官**（T229~T243，新链路上线；**T244 旧轨退役已收官（2026-12-13，T244.1 ~ T244.5 + T245 / T246）**——顶层 Tab 9 → 8，删 10 个旧轨前端文件；**顶层 Tab 名回归「增量分析」**）
- [x] 06-real-llm (真实大模型接入与提示词模板管理) —— **T84-PDF ~ T87 全部完成，L2 真实联调已跑通**
- [x] 07-test-points (测试点分析) —— **T99 ~ T104 全部完成**（建表 + 迁移 `0022`；上下文组装 + 引擎；权限搬迁 + 服务层 + 11 个接口；引用保护 + 待复核标记；前端「测试点」Tab；收尾与文档回填）
- [x] 08-test-case-analysis (测试用例分析) —— **T105 ~ T110 全部完成**（建表 + 迁移 `0023`；上下文组装 + 引擎；服务层 + 13 个接口；评审 / 手工 CRUD / 步骤覆盖 / 待复核派生 / Excel 导出；前端「测试用例」Tab；收尾与文档回填）
- [x] 09-automation (自动化执行与测试报告) —— **已完成**（T110.5 工作台待办计数、T111 数据层与枚举修正、T112 扫描器与入库服务、T113 执行器、T114 执行编排与报告、T115 前端「自动化执行」Tab、T116 收尾与文档回填）
- [x] 10-process-baseline (流程基线) —— **已完成**（T117 数据层建表 `0025`、T118 场景 CRUD + 步骤覆盖 + 关联功能基线、T119 反推引擎 + 候选采纳、T120 审核与提交即冻结的版本快照、T121 权限与审计收口、T122 前端二级子菜单 + 场景管理、T123 收尾与文档回填）
- [x] 11-nav-tabs-ux-convergence (导航栏 UX 收敛) —— **已归档**（T124 前端顶层 10 → 8 个 Tab + 「成员」二级子菜单、T125 e2e 入口路径改写、T126 成员 Tab 定位精确化、T127 文档口径同步、T128 收尾与红线复核）
- [x] 12-chapter-link-ai (章节引用图 AI 分析) —— **已归档**（T129 数据层 + 迁移 `0026`、T130 提示词模板 + 留痕枚举 + 迁移 `0027`、T131 AI 分析引擎 + 分块映射、T132 服务层 + `POST /links/analyze`、T133 删除边接口、T134 前端 API 客户端、T135 前端抽屉重构、T136 e2e + 文档回填）
- [x] 12.5-chapter-link-review (章节引用图人工评审闭环) —— **已完成**（T137 数据层 `status`/`rationale` + 迁移 `0028`、T138 图传播只读生效边、T139 AI 落待评审 + 采纳服务层、T140 采纳接口 + 审计、T141 前端 API + 状态标签、T142 抽屉三区 + 锁屏 + 详情弹窗、T143 e2e、T144 收尾与文档回填）
- [x] 12.6-baseline-tree-ux (功能基线展示重构) —— **已完成**（T145 详情面板、T146 树节点 entity + 描述摘要、T147 左树右表 + 选中联动 + 文档名映射、T148 05 期第一遍清单带描述、T149 第二遍 prompt 带描述与所属上下文、T150 e2e + 文档回填）
- [x] 12.7-structured-description (功能基线描述结构化) —— **已完成**（T151 表结构四张表各加三列 + 迁移 `0029`/`0030`、T152 写接口 / 读接口 / 快照 / `version_no` + 审计、T153 文档推导产出三字段、T154 05 期第一遍清单分项渲染 + 预算第三档、T155 第二遍 prompt 带三字段、T156 前端表单录入三字段、T157 详情面板与树节点展示三字段、T158 正式用例落库 + 文档回填）
- [x] 12.8-baseline-ui-polish (详情面板体验优化 + 左树瘦身 + 三层编辑) —— **已收官**（T159 ~ T168 + T162.5 + T163 全部完成：T159 功能点来源字段透出、T160 三字段分点渲染、T161 来源黑气泡、T162 前台 3 条、T162.5 面板滚动复位热修、T164 左树视觉瘦身 + 防误触、T165 既有 e2e 适配、T166 树瘦身新增 6 条、T167 交互元素动态 testid、T168 三层【编辑】、**T163 全量回归 + 收官总结**）。收官总结见 `specs/12.8-baseline-ui-polish/收官总结.md`
- [x] 12.9-llm-task-progress (长耗时 AI 任务的进度反馈) —— **已收官**（T169 ~ T175 全部完成：T169 推导引擎补 `on_chapter` 回调 + 进度增量统计、T170 进度存储模块 `app/common/progress.py` + 服务层接线、T171 进度读接口 `GET .../derive/progress`、T172 前端进度日志组件、T173 推导弹窗接入 2 秒轮询、T174 e2e 前台核对 3 条、**T175 全量回归 + 红线复核 + 收官总结**）。收官总结见 `specs/12.9-llm-task-progress/收官总结.md`
- [x] 12.10-incremental-match-fix (增量分析「瞎认亲戚」与目标裸 ID + 真实环境抗压) —— **已收官**（T176 ~ T181.5 + T182 全部完成：T176 审核生效集合过度排除修复、T177 Prompt 6 条硬约束 + 清单规模摘要、T178 落库前三条防呆 + 截图场景 golden、T179 后端联表出目标名（读时注入）、T180 前端只显示业务名、T181 e2e 锁定 + **真实模型验证**、**T181.5 单章容错 + 引用图超时/限流优雅降级 + 迁移 `0031`**、**T182 全量回归 + 16 条红线复核 + 收官总结**）。收官总结见 `specs/12.10-incremental-match-fix/收官总结.md`
- [x] 12.11-thinking-disable (推理模型思维链撑爆超时，引用图分析 504) —— **已归档**（2026-12-02 收官并归档。T183 ~ T187 全部完成：T183 provider 支持关闭思维链 + `max_tokens`（按模型族分派参数）、T184 `llm_providers` 加两列 + 迁移 `0032`（双库升降级）、T185 配置接口与工厂透传、T186 前端配置面板开关 + 输出上界、**T187 4 模块链路核对 + 真实模型「关 vs 开」对比（504/60.92s → 200/6.59s）+ 全量回归 + 收官总结**）。收官总结见 `specs/12.11-thinking-disable/收官总结.md`
- [x] 13-chapter-graph-consumption (章节关联图谱的多跳下游消费) —— **已归档**（2026-12-05 收官并归档。T188 ~ T203 全部完成：T188 草稿表 + 迁移 `0033`、T189 草稿 CRUD、T190 草稿采纳、T191 第一遍 `new` 改道草稿、T192 第二遍 `new_points` 改道草稿、T193 结论归档列 + 迁移 `0034`、T194 种子四通道、T195 三跳扩散、T196 实体映射、T197 波及 6 端点 + 草稿 4 端点、T198 评审回写、T199 结清、T200 前端 API + 枚举映射、T201 草稿面板 + 章节树选择器、T202 波及面板 + 抽屉改 Tabs、**T203 结清入口 + e2e 6 条 + 全量回归 + 收官总结**）。收官总结见 `specs/13-chapter-graph-consumption/收官总结.md`
- [x] 13.5-impact-analysis-ux (变更波及分析的 UI 与体验优化) —— **已收官**（2026-12-06，T204 ~ T211 全部完成：T204 后端只读联表补 `rationale` + `baseline_content`（零迁移）、T205 章节聚合索引纯函数 + 41 条 node 直跑校验、T206 带标签的章节树、T207 标签墙可点选筛选 + 树/表双向联动 + 409 Tooltip、T208 链路紧凑表格 + 传导路径列 + 双向高亮、T209 判定理由 Popover 三段 + 溯源可读化、T210 新增实体认知消除 + 草稿计数条、**T211 Tab 顺序 / 序号徽标 / 引导条 / 产出二次确认 + 全量回归 + 收官**）。三件套见 `specs/13.5-impact-analysis-ux/`；本期**零迁移**（head 保持 `0034`）、零新增端点、零新增依赖。原遗留占位 T212 ~ T217 **已作废并重排**，处置见 §3.1）
- [x] 14-chapter-graph-simplification (章节引用图与增量扩散统一重构) —— **已收官**（2026-12-10，T212 ~ T228 全部完成）。目标：**章节引用图只存事实、不承载扩散策略；扩散规则全部收进增量分析模块的配置化图遍历器**。范围：引用图三态（待评审 / 已生效 / 已作废）+ 仅改关系类型的编辑 + 软作废 + 审计追溯；图快照两表并与基线 / 分析记录绑定；统一 `graph_walk` 替换两套重复实现；**S1 升级分块（正文 + 严格 1 跳引用章节摘要）**；波及链路收敛为结论清单的只读溯源详情。**任务号 T212 ~ T228，AC-338 ~ AC-367，迁移 `0035` / `0036`**。三件套：`specs/14-chapter-graph-simplification/`；整体方案：`.trae/documents/14-chapter-graph-simplification.md`；**收官总结见 `specs/14-chapter-graph-simplification/收官总结.md`**
- [x] 15-incremental-analysis-refactor (增量分析终局重构) —— **已收官**（2026-12-12，T229 ~ T243 全部完成；**T244 旧轨退役独立提交、独立 Review，2026-12-13 已启动**）。目标：把「分析 → 确认 → 固化到基线」做成**一条闭环**（旧轨要跑第二遍裁决 + 点应用产出），用**行级 Diff** 兜住判定可信度，用**四道闸**焊死图扩散（跳数硬限 2 / 置信 <0.5 丢弃 / 单根 >50 截断 / 徽标只标跳数），Diff **超 2000 字降级为段落比对**。**架构裁决 C2**：新链路**仍用 `incremental_analyses`**（不新建表——另建表会让 `apply.write_labels` / `adopt_draft` 撞外键 1452），旧页面按 `template_name` 过滤；**零新建写路径**（复用 `write_labels` / `adopt_draft`，既有 `errors.py` 零改动）。**任务号 T229 ~ T244，AC-368 ~ AC-398，迁移 `0037`**。三件套：`specs/15-incremental-analysis-refactor/`；整体方案：`.trae/documents/15-incremental-analysis-refactor.md`；**收官总结见 `specs/15-incremental-analysis-refactor/收官总结.md`**
- [x] 16-baseline-first-ux-and-derivation (基线优先的体验纠错与推导归并) —— **已收官**（2026-12-24，**T272 ~ T282 全部完成**；**AC-459 ~ AC-482 共 24 条**；迁移 `0042`（只改模板正文，零新列零新表）四库齐平；**收官总结见 `specs/16-baseline-first-ux-and-derivation/收官总结.md`**）。方案稿定稿 2026-12-22（REV-1 ~ REV-11）。来源：15.6 期收官后用户试用真实文档（Matrix系统需求变更说明书V1.1.docx）提出的 **4 组 13 条问题**。**本期做 6 件事**（修复顺序 **S6' → S5 → S1 → S4 → S2 → S3**）：**S6'** 实体抽取质量（实体名从整段正文收敛为短名 ≤ 20 字，正文归入描述字段）· **S5** 匹配模板契约补 `matched_target_id` / `matched_target_type`（**Tab ① 全空的直接原因**）· **S1** 文档推导归并（模块层 + 功能层合并键改归一化，解「登录」被拆成 3 个模块）· **S4** 丢弃面板可读性 + 分页 + **候选剔除与实体丢弃分离（D15）** · **S2** 新增实体「所属模块」呈现（干净名 + 「AI 推导」独立标记 + 行内预填）· **S3** 工作区布局（项目内隐藏左侧导航栏 + 顶部【返回我的项目】）。**修复顺序按依赖链**：源头（S6' / S5）→ 基线（S1）→ 呈现（S4 / S2）→ 布局（S3）。方案稿：`.trae/documents/16-baseline-first-ux-and-derivation.md`（**已拍板**，REV-1 ~ REV-10）。**17 期候选清单已回填**（见 §「下期规划 / 技术债」→ 「17 期 · 候选清单」，**17-1 ~ 17-7**）
- [x] 17-baseline-semantics-and-match-review (基线语义回正与匹配可审) —— **已收官**（2026-12-26，**T283 ~ T294 全部完成**；执行期拆分见 tasks §6.1；**AC-483 ~ AC-505 共 23 条**；迁移 `0043`（12 次 `add_column`：4 表 × 2 + 改判留痕 4）+ `0044`（两套模板 V3→V4，零 DDL）四库齐平 head=`0044`；**收官总结见 `specs/17-baseline-semantics-and-match-review/收官总结.md`**）。来源：16 期收官后用户在项目 4（32532）实测提出的 **4 组 13 条**问题。**本期做 10 件事**：17-8 / 17-9 / 17-10（全界面可读性）+ 17-11（字段分工两列 `function_desc`/`api_info` + 规则 12/13）+ 17-12（接口不独立成功能 + 同域归并兜底）+ 17-13（规则 10 落地 + 跨章上下文）+ 17-14（详情面板三层统一 + 基线版本）+ 17-15（模块名推导闭环：触发放宽 + 契约钉子 + 原文校验）+ 17-16（通用人工改判 + 护栏可读化）+ 17-17（丢弃面板文案与列宽）；**17-6 移出 → 18 期**。**收官验证（T294 · 2026-12-26）**：后端全量 **3088 条 / 3087 passed / 1 failed**（干净库串行 14m36s；唯一失败 = 登记存量红 `test_ac_185_timeout_kills_the_child_process`；与 16 期 2972 比 **+116**）；e2e 全量 **187 条 / 184 passed / 3 failed**（10m26s；3 红全在存量清单：`ac_31` / `ac_33_34` / `ac_194_link_case_and_run_report_ui`，**清单外新红 0**）；`npm run build` ✓、`npm run lint` **33 warnings / 0 errors**（整期零新增）；契约 **21 端点 / 37 对**；新库 + 往返 0044↔0043↔0042 **PASS**；**真实模型重跑（项目 4 · MiniMax-M3）**：推导 1.4 无跳转功能 ✅ / 1.5 `/login` 并入账号密码登录 ✅ / 3.1 新增草稿 `parent_module_name` **7/7 非 NULL** ✅ / 3.2 无近义改写 ✅；真实链路缺口（推导规则 12 `function_desc` 未填、接口章仍抽「文件」模块致 1.6 上传/上传文件并存）已如实登记 → 收官总结 §5 / §8。
- [x] 18-project5-issues-closure (项目 5 问题收官) —— **已收官**（2026-12-30，**T295 ~ T305 + T303a/T303c/T303b 全部完成**；**AC-506 ~ AC-519 共 14 条**；迁移 `0045`（零 DDL，推导模板 V4→V5）四库齐平 head=`0045`；**收官总结见 `specs/18-project5-issues-closure/收官总结.md`**）。来源：17 期收官后项目 5（id `32533`）实测 10 条问题（1.1 / 1.2 / 1.3 / 2.1 ~ 2.4 / 3.1 ~ 3.3）。**本期闭环**：1.2 推导 V5 两键（T297 `6fb56ad`）· 1.1 坏 JSON 单章重试/跳过 + 中文部分失败（T299a `17dbf46` / T299b `8d3e65b`）· 1.3 跳转下沉（T300 `d092a1a`）· 3.1 模块归属模型主判 + 原文兜底（T301 `d72f7c6`）· 3.3 批次下拉刷新/切 B1 恢复（T295 `f78464d`）· 3.2 采纳可见/回执（T302 `d0f3d18`）· 2.4 进度条行粒度 12/12、10/10（T304 `bfa3169`）· 2.3 字段级回写 + 契约 + 二次确认（T303a `8d91fe9` / T303c `c4bb2fd` / T303b `dd69b84`）· 2.2 候选清单中文化（T296 `8937bc1`）· 2.1 来源/提示列拆分（T298 `c7450d6`）；T305 修 e2e mock 变量名（`1836c62`，D-10）+ 全量回归 + 真实模型 + 文档回填。**收官验证（T305 · 2026-12-30）**：后端全量 **3134 passed / 0 failed**（clean 串行 12m08s）；e2e 全量 **199 tests / 197 passed / 2 failed（均存量清单）/ 清单外新红 0**；build ✓ / lint **33 warnings / 0 errors**；契约 **21 端点 / 38 对**；`0045` 新库往返 PASS；**真实模型（项目 5 · MiniMax-M3）**：推导 `458`（V5、`function_desc` function 24/24 + FP 30/30 + module 11/11、无独立跳转、`failed_chapters=0`）、增量 `13395`（24 结果、草稿 6/6 未硬挂、call_count 25）、2.3 回写探针（409→confirm 写出 4 字段 + `version_no+1` + 双审计 + 新 revision 18653，rollback 恢复）、2.4 12/12、10/10。**边界**：非 Matrix 文档泛化不纳入第一阶段通过条件（P2-2），不得宣称「换文档能用」。
- [x] 15.6-evidence-and-remedy (增量分析·精准比对「证据与纠错闭环」) —— **已收官**（2026-12-21，T259 ~ T271 全部完成）。目标：把「**模型判错了，用户既看不到证据、也不能撤销**」这条 15.5 hotfix 留下的病根**补上三个前提**——**证据落库**（候选清单每轮一份存档表 + `context_text` 写入范围放宽到所有类别 + 结果行加 `hop_confidence` / `hit_line_index`）、**③段重做**（需求侧原文 + 命中行高亮 + 候选清单折叠可展开、命中的那条高亮）、**④段逐跳置信度**（阈值后端下发）、**撤销端点**（标签置 `cleared` + 结果行归档 + **`category` 逐字不变** + **同事务**）、**「已评审」前端展示**（顶部提示条 + 行级【已固化】Tag）、**AI 推导所属模块**（`module_name` 顺带返回 + `module_name_source` 三态 + 采纳强制确认）、**人工调整**（D15：采纳弹窗内可改三个字段）、**语义补全 Prompt 进模板表**（G-2：改表即生效）、**CSV 跨页 e2e 补强**（14-L3，纯测试）。**任务号 T259 ~ T271，AC-433 ~ AC-458，迁移 `0041`**（一条吃三组 + 唯一键修复）。三件套：`specs/15.6-evidence-and-remedy/`；**收官总结见 `specs/15.6-evidence-and-remedy/收官总结.md`**
- [x] 15.5-incremental-match-polish (增量分析「精准比对」体验补全) —— **已收官**（2026-12-16，T247 ~ T258 全部完成）。目标：把「精准比对」从**能跑**补到**看得懂**——**批次聚合**（跨批次累加视图 + 【来源批次】【来源版本】两列 + 视图切换 + 只读策略）、**失败不清空**（轮询上限 3 分钟 → **60 分钟** + 失败/超时不覆盖上一轮结果 + 手动【刷新结果】）、**新增实体语义补全**（AI 给新接口补一句人话 + `context_text` JSON 信封 + Tab ② **三段详情抽屉** + 草稿描述回显）。配套**清洗六规则**（图注 / 代码块 / 分隔行 / 表头 / 列表引导语）——清洗**只跳实体、不删行**（R14），被清洗行仍进原文上下文；**保守回退**（某章清洗后为空则回退未清洗结果）。**任务号 T247 ~ T258，AC-399 ~ AC-432，迁移 `0039` / `0040`（最终 head `0040`）**。三件套：`specs/15.5-incremental-match-polish/`；**收官总结见 `specs/15.5-incremental-match-polish/收官总结.md`**（含 **15.5 hotfix**：L2 约束词护栏从「强制改判」降级为「仅提示」，**AC-378 原文已被推翻**，现行口径见 15 期 spec §3.2.2）

## 3. 当前冲刺任务（⚠️ 务必先做这个）

**当前状态**：**18 期已收官**（2026-12-30，T295 ~ T305 + T303a/T303c/T303b 全部完成；AC-506 ~ AC-519 通过）→ **下一周期为 19 期**：原「18 期第二阶段」候选 8 条（`19-E1 ~ 19-E8`，含 P0 回写缺陷 `19-E6`）与原 `P2-1 ~ P2-3` 一并转 **19 期**承接，见「下期规划 / 技术债」→「19 期 · 候选清单（原 18 期第二阶段）」与 18 期收官总结 §8；**19 期方案稿已定稿（15 个决策点 D1~D15，含 D15=A；AC-520~543 / T306~T324 + T325a/T325b；见 `.trae/documents/19-baseline-writeback-and-derive-merge.md`）**；19 期三件套待开工前生成（只登记、未改代码）。
18 期收官总结见 `specs/18-project5-issues-closure/收官总结.md`；
17 期收官总结见 `specs/17-baseline-semantics-and-match-review/收官总结.md`；方案稿见 `.trae/documents/18-project5-issues-closure.md`（**已拍板**）。

**18 期执行进度（2026-12-30 · 已收官）**：三件套 `specs/18-project5-issues-closure/`——
**T295 ✅**（18-B1 / 3.3 批次下拉刷新，AC-506）：`refreshBatches` 在 `startAnalysis` 创建后 / `finishRun` 成功后重拉并选中当前 analysis；切批次重载 tree/rows/已评审/章节勾选/选中行并丢弃过期响应；轮询在途保护 + 单次完成；e2e `tests/e2e/test_match_batches_refresh_ui.py` **3 passed**（切 B1 主表 12 行 + Tab② 15 草稿、B1→B2→B1、刷新后可切回、防竞态 progress×1 / match-batches×2）；`npm run build` ✓ / `npm run lint` 33 warnings 0 errors。
**T296 ✅**（18-D1 / 2.2 候选清单裸 ID 中文化，AC-507）：`MatchTraceDrawer` 候选清单 Tag 改为「功能/功能点 · 名称」，未知类型组件本地兜底「其他 · 未知实体」（不改全局 `matchedTargetLabel`）；e2e `test_readability_audit_ui.py` 展开折叠区断言（readability 2 + context_drawer 4 = **6 passed**）。
**T297 ✅**（18-A1 / 1.2 迁移 `0045`，AC-508/AC-509）：推导模板 V4→V5（仅输出 JSON 示例补 `function_desc`/`api_info` 两键，V4 规则 1~13 逐字保留，零 DDL，降级逐字还原 V4）；`pytest tests/migrations` **79 passed**；基线派生/结构 **36 passed**；build ✓ / lint 33 warnings 0 errors；变异 3/3 捕获。
**T298 ✅**（18-D2 / 2.1 来源列拆分，AC-510）：`MatchEntityTable` 来源列固定「模型判定」/改判「已人工改判」+ 独立【提示】列（`match-entity-hint-{id}`：建议人工确认/置信度偏低/已人工改判）；删「（不改判）」；`matchMeta.MATCH_GUARD_NOTE_LABEL` 改中文说明；1024 视口布局 + Tooltip 扫描 e2e **7 passed**（override 4 + readability 2 + revoke 布局 1）；build ✓ / lint 33 warnings 0 errors。
**T299a ✅**（18-A2 / 1.1 后端，AC-511/AC-512）：`derive.py` 仅对 `parse_modules` 的 `LLMOutputInvalid` 单章重试 1 次；仍失败记 `skipped_chapters` `{chapter_id, reason:'llm_output_invalid'}` 并继续；provider 异常不重试；`DeriveStats` 增 `failed_chapters`/`partial_failure`；全无产出才整次失败；`pytest tests/baselines` **318 passed**；变异 2/2 捕获。
**T299b ✅**（18-A2 / 1.1 前端，AC-512）：`aiProgress.ts` 补 `llm_output_invalid: '模型输出非法'`（进度/结果抽屉共用中文映射，R19）；`BaselineDeriveStats` 补可选 `failed_chapters`/`partial_failure`；build ✓ / lint 33 warnings 0 errors；运行时断言与 `derive_progress_ui` **3 passed**。
**T301 ✅**（18-C1 / 3.1 模型主判断 + 代码兜底，AC-514）：`match_semantic.py` Prompt 保留清单段、标题/措辞去「优先复用」；`validate_module_name` 仅 `name in document_text` 原文子串校验，不再因已有模块名放行，无 `DOMAIN_ALIAS`/白名单；更新 3 个 `test_ac_494*` + 新增分享类不挂「文件传输列表」负例；`test_match_semantic_template` 数据适配。`pytest tests/incremental` **1459 passed**；定向语义+契约 **91 passed**；变异 3/3 捕获。
**T300 ✅**（18-A3 / 1.3 模型主判断 + 代码兜底，AC-513）：`derive.py` 后处理 `sink_jump_expectations`——模块级 `expected_results` 按 `；`/`;`/换行拆句，跳转句（含「跳转」或进入/打开…界面/页面）换行追加到同模块全部候选功能并逐行去重，非跳转句留模块级、模块级不清空（仅剩跳转句原样保留），无关模块逐字不变，不引用基线 id、不增模型调用；新增 `test_derive_jump_expectations.py` **9 passed**，`pytest tests/baselines` **327 passed**；变异 3/3 捕获。
**T302 ✅**（18-B2 / 3.2 采纳后可见性/回执，AC-515）：`MatchNewDraftPanel` 加顶部回执 Alert（已采纳 N 条 / 失败 M 条）+「全部/待处理/已采纳」筛选（复用 `new-drafts?status=pending|adopted` 合并，后端零改）+ 已采纳行保留（置灰 Tag、操作/勾选禁用）；新增 AC-515 e2e 1 passed + 既有草稿回归 13 passed；build ✓ / lint 33 warnings 0 errors。
**T304 ✅**（18-B4 / 2.4 进度条行粒度，AC-517）：`MatchAnalysisPanel` 用 `reviewedTargetKey` 按行计数命中 active 标签的行数（共享目标 affected 行全计入），分母改用 `snapshotTotal`（`match-results` 分页信封 total，非 `rows.length`）；新增 AC-517 e2e 2 passed（12 行/7 目标 12/12、10 行/2 目标 10/10、共享目标撤销同时回落 10/11、累加视图不显示）；既有回归 5 passed（T295 断言按 D2=B 改 12/12）；变异捕获（回退标签去重 7/12 红）；无契约变更。
**T303a ✅**（18-B3 / 2.3 后端，AC-516）：`apply.py`/`impact.py`/`incremental/service.py` 落 B1=C 聚合抽取（≤1 次/apply、0 变更 0 次、失败/非法整批不写）、四字段白名单、归一化比较去重/409（`MATCH_WRITEBACK_CONFIRM_REQUIRED`/`MATCH_WRITEBACK_CONFLICT`）、confirm 后 `function_desc` 覆盖+其余三字段换行追加逐行去重、`force_new` 新 submitted revision（`structure_json` 留空、approve 冻结）、同事务；`baselines/service.py` 新增非 commit helper（自动写 `baseline.function.update`/`feature_point.update`）+ `incremental.match.writeback` 双审计；成员可写/访客 403；`category` 不动、function `version_no += 1`、不自动批准；新增 `tests/incremental/test_match_apply_writeback.py` **11 passed**，既有定向回归 **69 passed**，全量 `tests/incremental` **1470 passed**，baselines 定向 **21 passed**；变异 6/6 捕获；未改 router/schema/契约/旧 apply 链路（归 T303c）。下一步：T303c。
**T303c ✅**（18-B3 / 2.3 契约+e2e，AC-516）：`schemas.py` `ImpactReviewIn` 增 `confirm`/`confirm_fields`、`ImpactReviewOut` 追加 4 个顶层扁平 `writeback_*` 字段（旧 review 路径条件 serializer 省略保持精确 body 兼容）；`match_router.py` 透传 provider/confirm/confirm_fields 并显式回传 6 键；`check_frontend_contract.py` **PAIRS 37→38**（端点仍 21）+ 请求体锚点核对；`web/src/api/index.ts` `ImpactReviewResult` 同步 4 字段 + `applyMatchResults` options；新增 `tests/e2e/test_match_apply_writeback_e2e.py` **2 passed**（首次 409 整批不写→confirm 重提成功；抽取失败整批不写），既有 e2e 回归 **5 passed**；契约脚本全 OK，后端定向 **76 passed**，build ✓（3236 modules）/ lint **33 warnings 0 errors**；变异 3/3 捕获（删 `writeback_conflicts`/删 `confirm`/改回旧 apply 路径均红）；旧 `/analyses/{id}/apply` 与 `ApplyResultOut` 零改动。
**T303b ✅**（18-B3 / 2.3 前端，AC-516）：`MatchAnalysisPanel.tsx` 成功提示「已应用 N 条变更并回写字段 X（模型调用 M 次）」+ 消费 4 个扁平 `writeback_*`；409 `MATCH_WRITEBACK_CONFLICT`/`MATCH_WRITEBACK_CONFIRM_REQUIRED` 弹二次确认 Modal（字段/已有值/待写值/原因），确认后带 `confirm=true`+`confirm_fields` 重提；`client.ts` `CODE_TEXT` 补两码中文 + `errorDetail`；新增 `tests/e2e/test_match_writeback_ui.py` **3 passed**（约束冲突确认+基线详情、function_desc 覆盖确认、两码中文兜底），既有 apply 相关 e2e 回归 **4 passed**；build ✓（3236 modules）/ lint **33 warnings 0 errors**；契约脚本全 OK；截图核对 7 张。
**T305 ✅**（收官，AC-518/AC-519）：开工基线发现清单外新红（T303c/T303b e2e mock 变量 `owner.requests` 撞 `test_ac_84` 守卫正则）→ 按规则停下报告 → 方案 A 仅改变量名为 `calls`（`1836c62`，2 测试文件，D-10）；修复后后端全量 **3134 passed / 0 failed**（clean 串行 728.76s）、e2e 全量 **199 tests / 197 passed / 2 failed（存量 `ac_31` / `ac_33_34`）/ 清单外新红 0**、build ✓ / lint 33 warnings 0 errors、契约 21 端点 / 38 对、`0045` 新库往返 PASS；真实模型（项目 5 · MiniMax-M3）：推导 458 V5（function_desc 24/24 + 30/30 + 11/11、无独立跳转、failed_chapters=0）、增量 13395（24 结果、草稿 6/6 未硬挂、call_count 25）、2.3 回写探针（409→confirm 写出 4 字段 + version_no+1 + 双审计 + 新 revision 18653，rollback 恢复）、2.4 12/12、10/10；三件套/PROGRESS/验证约定/收官总结回填完成。**18 期收官。**

**17 期一句话**：把项目 4 实测的 4 组 13 条问题按「基线结构语义 / 模块名推导闭环 / 呈现可读性」三路收口——
**17-11** 字段分工两列 `function_desc` / `api_info` + 推导规则 12 / 13 · **17-12** 接口不独立成功能 + 同域归并兜底（有限枚举 + 先迁后合 + 步骤 5 保险）·
**17-13** 规则 10 落地 + 跨章上下文（相邻章标题 + 已产出模块名）· **17-14** 详情面板三层统一 + 基线版本（无 revision 显示「待分配」）·
**17-15** 模块名推导闭环（全量进补全清单 / 契约键两处完全相等 / 原文校验 + 优先复用基线模块名）·
**17-16** 通用人工改判（新增端点 + 4 列留痕 + 审计 + 撤销改判）+ 护栏 Tag 可读化 · **17-17** 丢弃面板解释句 + 目标名列显式宽不重叠；
**17-8 / 17-9 / 17-10** 护栏/丢弃码 Tooltip 中文 + 全界面可读性自查。

**17 期收官验证（T294 实跑，2026-12-26）**：后端全量 **tests=3088 / passed=3087 / failures=1 / errors=0 / skipped=0**
（干净库 `aitest_copilot_clean`，**串行**，14m36s；**唯一失败 = 登记存量红** `test_ac_185_timeout_kills_the_child_process`；与 16 期 2972 比 **+116**）·
**e2e 全量 187 条 / 184 passed / 3 failed**（10m26s；3 红全在存量清单：`ac_31` / `ac_33_34` / `ac_194_link_case_and_run_report_ui`，**清单外新红 0**）·
`npm run build` ✓、`npm run lint` **33 warnings / 0 errors**（整期零新增）·
`check_frontend_contract.py` 通过（**21 端点 / 37 对**，17 期 +1 端点 +5 对）·
迁移 head **`0044`**（四库齐平；新库验证 + `0044↔0043↔0042` 往返 **PASS**）·
**真实模型重跑（项目 4 · MiniMax-M3）**：推导 `derive 455`（1.4 无跳转功能 ✅ / 1.5 `/login` 并入账号密码登录 ✅ / 部分接口章仍抽模块与中文接口功能）· 增量 `analysis 13392`（新增草稿 `parent_module_name` **7/7 非 NULL**、无近义改写「文件共享」✅、`llm_run_logs` call_count 28 = 改前同量级）——详见收官总结 §5 / §8。

**17 期存量 / flaky 红清单（统一登记）**：见 `specs/17-baseline-semantics-and-match-review/收官总结.md` §7 —— 继承 16 期 7 条（存量 3 + 非本期 4），本期未新增；**判定口径**：清单内红不计本期新引入；清单外新红必须查因（本期 **0 条**）。

**上一期（已收官）：16 期 · 基线优先的体验纠错与推导归并 —— T272 ~ T282 全部完成**，
收官总结见 `specs/16-baseline-first-ux-and-derivation/收官总结.md`。

**17 期前置小补丁（2026-12-24 · T282.1）**：**我的项目列表分页**——`ProjectListPage.tsx` 打开前端分页（默认 20 条/页，可切 20/50/100，显示总数），**不改后端契约**、不改 `AvailableProjectsPage`；单独提交，不混入 16 期收官提交 `70bba76`。详见 §「下期规划 / 技术债」→「17 期前置小补丁」。

**上一期（已收官）：15.6 期 · 增量分析「证据与纠错闭环」—— T259 ~ T271 全部完成**，
三件套见 `specs/15.6-evidence-and-remedy/`，**收官总结见
`specs/15.6-evidence-and-remedy/收官总结.md`**。
**上一期（已收官）：15.5 期 · 增量分析「精准比对」体验补全 —— T247 ~ T258 全部完成**，
三件套见 `specs/15.5-incremental-match-polish/`，**收官总结见
`specs/15.5-incremental-match-polish/收官总结.md`**。
**上一期（已收官）：15 期 · 增量分析终局重构 —— T229 ~ T244 全部完成**，
三件套见 `specs/15-incremental-analysis-refactor/`，**收官总结见
`specs/15-incremental-analysis-refactor/收官总结.md`**，
整体方案见 `.trae/documents/15-incremental-analysis-refactor.md`。

**15.6 期一句话**：把「模型判错了，用户既看不到证据、也不能撤销」这条病根**补上三个前提**——
**证据落库**（候选清单每轮一份存档表 + 原文 + 命中行 + 逐跳置信度）、
**③段重做**（需求侧原文 + 命中行高亮 + 候选清单折叠可展开、命中的那条高亮）、
**④段逐跳置信度**（阈值后端下发）、**撤销端点**（标签置 `cleared` + 结果行归档 +
**`category` 逐字不变** + **同事务**）、**「已评审」前端展示**（顶部提示条 + 行级【已固化】Tag）、
**AI 推导所属模块**（`module_name_source` 三态 + 采纳强制确认）、**D15 人工调整**（采纳弹窗内可改三个字段）、
**G-2 语义补全 Prompt 进模板表**（改表即生效）、**CSV 跨页 e2e 补强**（14-L3，纯测试）。

**15.6 期收官验证（T271 实跑，2026-12-21）**：后端全量 **2886 tests / 1 failure / 0 errors / 0 skipped**
（干净库 `aitest_copilot_clean`，**串行**，14m27s；**唯一 1 条红是登记在册的存量红**
`test_ac_185_timeout_kills_the_child_process`——**stash 复核过**：干净树上单跑**仍红** → **非本期引入**；
本期对 `app/automation/` 与 `tests/automation/` **零改动**）、增量模块单独 **1390 passed / 0 failed**、
e2e 全量 **163 passed / 2 failed**（12m36s，**2 条正是登记在册的存量红**
`ac_31_lifecycle` / `ac_33_34_archived`，**已单独复跑确认**，**不新增**）、
`npm run build` **零 TS 报错**、`npm run lint` **33 warnings / 0 errors**（**整期零新增**）、
`check_frontend_contract.py` 通过（**20 端点 / 32 字段组**——15 期是 15 / 23，15.5 期是 19 / 31）、
迁移 head **`0041`**（**五库齐平**）、**真实文档重跑（真实 MiniMax-M3）通过**
（项目 32521 · 分析 **13385** · 13 个实体 → **12 条结果行** · **12/12 条全有原文与命中行号** ·
**候选清单恰好 1 轮 / 51 条**（每条 9 个字段）· **重跑同一分析后仍是 1 行**（不是追加）·
详情端点 3 个有值字段齐：`candidate_snapshot` / `hit_line_index` / `context_lines`）。

**15.6 期的两条「真实链路上不成立」**（**存量事实，不是本期引入** → 登记到「下期规划 / 技术债」）：

| # | 事项 | 实测结论 |
|---|---|---|
| 1 | **④段逐跳置信度**在真实链路上**恒空** | `expand_scope` 的扩散路径**排除根章自己**，而结果行的 `root_chapter_id` **恒是分析根** → `path_for(root)` 恒 `None` → 全表 **653 行** `graph_path` 皆 `NULL`（**15 期 T236.2 的存量设计事实**）→ ④段由 **e2e + 后端单测**（AC-442 / AC-443）覆盖 |
| 2 | **撤销闭环**在真实链路上**验不到** | 匹配模板 System Prompt（`0037` 播种 · v2）的输出契约**没有 `matched_target_id`** → 真实模型判 `modify` 时**给不出目标 id** → 落库前越界校验（AC-375）整条丢弃（`MATCH_TARGET_OUT_OF_CANDIDATES`）→ **「变更 / 受影响」类行落不了库**（**15 期偏差 #12 已登记**）→ 撤销闭环由 **e2e**（`test_match_revoke_ui.py`）覆盖 |

### 3.0 15.6 期 · 增量分析·精准比对「证据与纠错闭环」（T259 ~ T271，AC-433 ~ AC-458）

> 三件套：`specs/15.6-evidence-and-remedy/{spec.md,plan.md,tasks.md}`；
> **收官总结见 `specs/15.6-evidence-and-remedy/收官总结.md`**。
> 方案推演稿：`.trae/documents/15.6-evidence-and-remedy.md`。

**要解决的三个结构性问题**（一条病根的三个面）：

| 问题 | 现状 | 15.6 期做法 |
|---|---|---|
| **看不到证据** | 候选清单是 `match_context` 的**临时结构，从未落库**；`graph_path` **只存章节 id 不存标题**，全表无逐跳置信度列（15-L1 / 15-L2） | **证据落库**：候选清单**每轮一份**存新表 `incremental_match_candidates` + 结果行加 `hop_confidence` / `hit_line_index`；**③段重做**（原文 + 命中行高亮 + 候选清单折叠可展开）+ **④段逐跳置信度**（阈值后端下发） |
| **不能撤销** | 撤销「受影响」要正确实现**需要后端新端点**——必须走 `incremental_labels` 映射才能避免**游离标签**；直接用 `clear_label` 会绕过（14-L1） | **撤销端点** `POST .../match-results/{id}/revoke`：标签置 `cleared` + 结果行归档 + **`category` 逐字不变** + **同事务**（AC-457）；前端【撤销】二次确认弹窗 |
| **不知道哪几行要确认** | 「已评审」事实的**后端载体已落地**（审计 + 标签状态 + 映射行），但**前端零接线**（14-L4） | **「已评审」前端展示**：主表顶部提示条「本轮已评审 N 条 / 共 M 条」+ 行级【已固化】Tag |

**另外三项**（本期一并做掉的遗留）：

| 项 | 期望 | 15.6 期做法 |
|---|---|---|
| **F-1** | AI 能从实体名 / 上下文推导出新增实体所属的模块名 → 预填下拉 → 标「AI 推导」→ 采纳时**确认锁定** | 语义补全**同一次调用顺带返回** `module_name`（**不增加调用次数**）+ `module_name_source` **三态**（`null` / `ai_suggested` / `confirmed`）+ **D15 人工调整**（采纳弹窗内可改 `name` / `description` / `parent_module_name`） |
| **G-2** | 语义补全 Prompt **进模板表**（改文案不用发版） | 迁移 `0041` 播种模板「增量分析·语义补全·防呆」+ 读侧 `load_semantic_template`（**缺失 / 停用 → 回落模块常量 + warning，不抛**） |
| **14-L3** | 导出 CSV 的「**不受分页影响**」维度**真正覆盖**（旧用例只造 2 条 → **分页根本没触发**） | 新建 e2e 造 **11 条** → 后端分页真触发（`page=1` 10 条 / `page=2` 1 条 / `total=11`）+ 导出 **11 行**（**纯测试，零产品代码改动**） |

**任务拆分（T259 ~ T271，单任务（含子任务）文件数 ≤ 5）**：

| 批次 | 任务 | 内容 |
|---|---|---|
| P0-1 | T265.1 ~ T266 | 迁移 `0041`（三组 + 唯一键修复）/ 撤销端点 / 前端【撤销】 |
| P0-2 | T267 | 「已评审」前端展示 |
| P0-3 | T268 ~ T270 | F-1（`module_name` + 三态 + D15 三个子提交）/ G-2（Prompt 进模板表）/ CSV 跨页 e2e |
| P1-1 | T259 ~ T264 · T271 | 迁移用例补全 / 候选清单落库 / 引擎逐跳 / 结果行落库 / 详情端点 + 契约 / 抽屉③段 / 抽屉④段 / 收尾 |

**迁移**：`0041`（一条吃三组：**新表 `incremental_match_candidates`** + **`incremental_match_results` 加 `hop_confidence` / `hit_line_index` 并 `MODIFY context_text` 注释** + **`baseline_new_drafts` 加 `module_name_source`** + **播种语义补全模板**）+ **唯一键修复**（`uk_imatchresults_unique` 加 `id` 列）。
**最终 head = `0041`**（五库齐平）。

**15.6 期遗留项（本期不做）**：见文末「下期规划 / 技术债」的 **16 期登记**。

### 3.0 15.5 期 · 增量分析「精准比对」体验补全（T247 ~ T258，AC-399 ~ AC-432）

> 三件套：`specs/15.5-incremental-match-polish/{spec.md,plan.md,tasks.md}`。

**要解决的三个结构性问题**：

| 问题 | 现状 | 15.5 期做法 |
|---|---|---|
| 看得累 | 每轮匹配的结果**互相看不见**——只能一版一版翻 | **批次聚合**：跨批次累加视图 + 【来源批次】【来源版本】两列 + 视图切换 |
| 跑了白跑 | 轮询 3 分钟就判失败、失败后还把上一轮结果**清空** | **轮询 60 分钟**（上限可注入）+ 失败/超时**绝不重载结果** + 手动【刷新结果】 |
| 看不懂 | 新增实体只有「接口路径 + 空描述」，用户不知道它是干嘛的 | **AI 语义补全**（每批 1 次调用）+ `context_text` JSON 信封 + Tab ② **三段详情抽屉** |

**任务拆分（T247 ~ T258，单任务文件数 ≤ 5）**：

| 批次 | 任务 | 内容 |
|---|---|---|
| P0-1 | T247 ~ T248 | 前端轮询 60 分钟 + 失败不清空 + 【刷新结果】 / 后端状态机 + 批次列表端点 |
| P0-2 | T249 ~ T252 | 聚合查询 + 累加视图 + 两列 + 只读策略 / 已分析角标 + 前端角标 |
| P0-3 | T253 ~ T256 | 迁移 `0039`（`source_match_result_id`）/ 清洗六规则 + 原文上下文 / 迁移 `0040`（Prompt 升版）/ 留痕上移 + 语义补全 |
| P1-1 | T257 ~ T258 | Tab ② 三段详情抽屉 + 描述回显 / 收尾（契约 + 全量 + 真实文档重跑 + PROGRESS） |

**迁移**：`0039`（`baseline_new_drafts.source_match_result_id`）、
`0040`（匹配模板 `version_no` 1 → 2，Prompt 加【实体抽取口径】段）。
**最终 head = `0040`**。

**15.5 期遗留项（本期不做）**：见文末「下期规划 / 技术债」的 **16 期 3 项**。

### 3.0 15 期 · 增量分析终局重构（T229 ~ T244，AC-368 ~ AC-398）

> 整体方案（V2.0，含终局 UI 线框图与九项拍板）：
> `.trae/documents/15-incremental-analysis-refactor.md`
> **九项裁决已由用户于 2026-12-11 拍板定稿**（spec §3.0），执行期不得再征询。

**收官验证（T243 实跑，2026-12-12）**：后端全量 **2609 passed / 122 deselected**（干净库
`aitest_copilot_clean`，**串行**，11m56s；`junitxml` 读出 `errors=0`；**唯一 1 条失败是 09 期自动化执行的
`test_ac_185_timeout_kills_the_child_process`**——**已做基线对照**：checkout 到本期起点 `532ba54` 后
**连续 3 次同样失败** → **存量红，不属 15 期**；本期对 `app/automation/` 与 `tests/automation/` 零改动）、
增量模块 **1140 passed / 0 failures**、e2e 新链路 **12 passed**（`-k match`）、
e2e 全量 **120 passed / 2 failed**（7m12s）——失败的**正是那 2 条已知存量红**（`ac_33_34_archived` /
`ac_31_lifecycle`，**不新增**；引入提交 `f970720` 早于本期起点，且本期对 `ProjectListPage.tsx` 零改动）、
`npm run build` **零 TS 报错**、`npm run lint` **36 warnings / 0 errors**（**整期零新增**）、
`check_frontend_contract.py` 通过（**15 端点 / 23 组字段**）、迁移 head **`0037`**、
`check_migration.py --table incremental_match_results` **零漂移**。

**要解决的四个结构性问题**：

| 问题 | 现状 | 15 期做法 |
|---|---|---|
| 链路太长 | 分析完还要跑第二遍裁决 + 点应用产出，概念多 | **一次分析**出三类结果，**勾选即固化**；旧轨退役在 T244 |
| 判定不可信 | 只有模型一句话，没有「基线原文 vs 文档新文」的可比对证据 | **行级 Diff**（hunks）+ 超 2000 字**降级为段落比对**；护栏留痕可见 |
| 结果散落 | **4 张语义重叠的表**（实体 / 变更清单 / 局部结论 / 丢弃明细） | **1 张主表**（changed / affected）+ Tab ②（new）+ Tab ③（丢弃明细） |
| 扩散会炸 | 上游是反向遍历，1 跳就能引入几十个章节 | **四道闸**：跳数硬限 2 / 置信 <0.5 丢弃 / 单根 >50 截断 / 徽标只标跳数 |

**关键裁决**：

| # | 决策 | 结论 |
|---|---|---|
| 架构 | **C2：新链路仍用 `incremental_analyses`** | 不新建表——另建表会让 `apply.write_labels` / `adopt_draft` 撞外键 1452；**「零新建写路径」与「表隔离」不可兼得**，本期选前者 |
| 双轨 | 新链路独立上线，旧轨**暂留** | 旧轨退役是 **T244 独立提交、独立 Review** |
| 固化 | 【应用变更 (N)】/【采纳并写入基线 (N)】 | **两个按钮绝对不合并**（一个改已有实体状态、一个建全新实体） |
| 词汇 | **全局废弃「评审回写」** | 机制统称「**固化到基线**」；409 提示必须写明「**本批未写入任何标签**」 |
| 异步 | `scope-run` **立即返回 `task_id`** | 后台线程跑匹配，前端轮询进度（复用 12.9 期 `progress.py`，零新增基础设施） |

**任务拆分（T229 ~ T244，单任务文件数 ≤ 5）**：

| 批次 | 任务 | 内容 |
|---|---|---|
| P0-1 | T229 ~ T231 | 三件套定稿 / 迁移 `0037` / `text_diff` 行级 hunks + 2000 字降级 |
| P0-2 | T232 ~ T234 | `graph_walk` 反向遍历 + 四道闸 + `match_config` / Prompt 装配 + Mock 分支 / `matcher` + L2 护栏 |
| P0-3 | T235 ~ T238 | `anchor` + 建记录端点 / 异步 `scope-run` + 进度端点 / 固化通道①【应用变更】/ 固化通道②采纳 |
| P1-1 | T239 ~ T241 | 新页面骨架 + 左树 + 主表 / 详情抽屉四段 + 进度轮询 / 三大 Tab + 旧页兼容补丁 |
| P1-2 | T242 ~ T244 | e2e 全跑 + 409 原子性 / 契约脚本同步 + 收官 / **旧轨退役（独立 Review）** |

**迁移**：`0037`（建 `incremental_match_results` 17 列 + `incremental_analyses.root_chapter_ids`
+ 扩 `llm_run_logs.task_type` CHECK 加 `'incremental_match'` + 播种匹配模板「增量分析·匹配助手·防呆」）。
**最终 head = `0037`**。

**15 期遗留项（本期不做）**：

| # | 项 | 原因 |
|---|---|---|
| L1 | AC-397 的**候选清单 + 命中段落原文** | `GET /match-results/{id}` 不返回它们（候选清单是 `match_context` 的临时结构，从未落库）。T240 的产出是纯前端 5 文件，**不能为此加后端字段**——需另开 Task |
| L2 | AC-397 ④段的**逐跳置信度** | `graph_path` **只存章节 id 不存标题**，全表无逐跳置信度列。**不为凑 AC 编造数值**（把实体置信度冒充路径置信度会误导用户）——需 T217 快照边一并落库 |
| ~~L3~~ | ~~T244 的**旧轨退役**~~ | **✅ 已全部收口（2026-12-13）**——T244.1 ~ T244.5 全部完成（顶层 Tab 9 → 8 / 删 10 个旧轨前端文件 / Tab ② 补「丢弃」入口 / e2e 迁移 / 全量验证），另追加 **T245**（运行留痕 + 交互做真）与 **T246**（新增实体按模块名采纳）；**已从遗留表划掉**，明细见 `specs/15-incremental-analysis-refactor/收官总结.md` §6.2 |
| L4 | 2 条既有 e2e 失败 | `test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`——**属项目列表页归属期**，15 期不修，避免混入无关改动 |

**15 期踩过的坑（详见收官总结 §5）**：

1. **共用一个 state 装两种 id 空间**——左树「分析根勾选」（章节 id）与主表「待固化行勾选」（结果行 id）共用 `checkedIds`，
   导致【应用变更】**恒为 0 条**、固化闭环走不通。**T239~T241 只验展示、从未点过【应用变更】**。
2. **清理清单漏了孤儿行**——`FOREIGN_KEY_CHECKS=0` 下 **CASCADE 不生效**，59 行孤儿永远清不掉（与 13 期草稿表、14 期图快照边同坑，本期第三次）。
3. **antd Select 的回填会关掉刚打开的下拉**——先等「已选中的值可见」再点开。
4. **rc-tree 的勾选处理挂在标题容器上**——点只读角标会切掉复选框（必须 `stopPropagation`）。
5. **rc-tree 无法给复选框单独挂 testid**——treeData 节点挂 `match-tree-item-{id}` 透传到节点根，勾选态读 `aria-checked`。

### 3.0.1 14 期 · 章节引用图与增量扩散统一重构（T212 ~ T228，AC-338 ~ AC-367）

### 3.0 14 期 · 章节引用图与增量扩散统一重构（T212 ~ T228，AC-338 ~ AC-367）

> 整体方案（含现状盘点、决策记录、任务拆分、风险清单）：
> `.trae/documents/14-chapter-graph-simplification.md`
> **D1 ~ D7 已全部拍板**（全部采纳推荐项）。

**收官验证（T228 实跑，2026-12-10）**：后端全量 **2322 passed / 111 deselected / exit 0**
（干净库 `aitest_copilot_clean`，**串行**，10m03s；`junitxml` 读出 `failures=0 errors=0 skipped=0`；
较 13.5 期基线 1952 **+370**）、
e2e 全量 **109 passed / 2 failed**（2 条是**已知遗留**：项目列表归档相关
`test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`，**不属 14 期**——
`ProjectListPage.tsx` 本期 **0 行 diff**，引入该筛选的提交 `57b5e38` **早于** 14 期起点）、
`npm run build` **零 TS 报错**、`npm run lint` **36 warnings / 0 errors**（**整期零新增**）、
`check_frontend_contract.py` 通过（**10 端点 / 15 组字段**）、迁移 head **`0036`**。

**T228 顺带清掉的死代码**（**已物理删除，不是登记遗留**）：手动选种子通道（D3）删除后残留的
`ImpactChapterTree` 的 `checkable` / `checkedKeys` / `onCheck` / `locked` props、
`filterAutoSeedIds` 纯函数、`IMPACT_SEED_*_META.manual`、`ImpactSeedSource` 的 `'manual'`、
后端两处 docstring、node 校验脚本的 2 条死用例（43 → **41** 条）。
**死代码比缺功能更危险**——它让人以为「手动选种子还在」，实则点了没反应。

**要解决的四个结构性问题**：

| 问题 | 现状 | 14 期做法 |
|---|---|---|
| 规则硬编码 | 边类型 / 跳数 / 状态过滤写死在 `second_pass.py` 与 `impact.py` 两处三地 | 全部下沉到 `system_settings` 配置，代码零硬编码 |
| 实现重复 | 05 期第二遍（1 跳单层循环）与 13 期波及（3 跳 BFS）是两套写法 | 只留 `app/incremental/graph_walk.py` 一个纯函数实现 |
| 职责越界 | 引用图代码里出现 `_PROPAGATION_LINK_TYPES`，图模块在回答「哪条边能传导」 | 图模块只留 CRUD + 审核 + 编辑 + 快照，**零扩散语义** |
| 历史不稳定 | 边可物理删、可改类型，基线只绑文档版本 | 图快照 COW，基线 / 分析各绑一个 `graph_snapshot_id` |

**七项交付内容**：

1. **引用图三态 + 编辑**：`pending` / `approved` / **`voided`**；物理删除改**软作废**（行不删）；
   列表加**仅允许改关系类型**的编辑（源 / 目标 / 置信度不可改，错了就作废重加）；
   编辑与作废全写审计，详情页可看修改记录。
2. **图快照与绑定**：新增 `chapter_graph_snapshots` + `chapter_graph_snapshot_edges`；
   基线确认时建快照并回填 `baseline_snapshots.graph_snapshot_id`；
   分析记录绑 `baseline_graph_snapshot_id` / `target_graph_snapshot_id`；分析**只读快照、不读活表**。
3. **统一扩散引擎**：`graph_walk` + `DiffusionConfig`（边类型 / 最大跳数 / 环路策略 / 最低置信度 / 状态白名单），
   第二遍与波及分析都改成调它，**先做行为等价再做配置化**。
4. **S1 升级分块（重点）**：分析章节 S 时，输入 = **S 完整正文 + R 集合首尾摘录**；
   `R = S 直接依赖 / 引用的章节`，**严格 1 跳，深度硬编码不开放配置**；
   摘录默认首 500 + 尾 500 字（首尾整段优先）；上下文预算 `< 正文`，超预算**先砍上下文**；
   **上下文串味**由结构化校验拦截（`context_leak`），不靠模型自省；
   配置 `incremental.context.enabled` **默认关闭**，先按项目灰度开启再全量。
5. **章节 diff 拦截**：未变章节**默认不送 AI**（`force_full=true` 可强制全量）；
   内容指纹 = `sha256(标题路径 + 归一化正文)`；未变章节**不沿用**上轮 `changed` / `affected`。
6. **输出形态收敛**：对外只有一份「结论清单」；**波及链路只在实体行溯源详情里只读展示**，
   删除独立「变更波及分析」工作台与手动选种子入口；清单支持导出当前筛选结果（前端 CSV）。
7. **AI / 结构化边界**：AI 只做三件事（识别引用边、判定章节内实体结论、写理由）；
   diff / R 集合 / 上下文摘录 / 串味校验 / 图遍历 / 置信度连乘 / 断环 / 标签聚合**全部结构化**。

**拍板结论（D1 ~ D7）**：

| # | 决策 | 结论 |
|---|---|---|
| D1 | 唯一键处置 | 删两个唯一键改普通索引 + 服务层判重 409 |
| D2 | `voided` 是否可恢复 | 本期不恢复，作废即终态 |
| D3 | 波及工作台 | **彻底删除**手动种子与独立 Tab |
| D4 | 图快照粒度 | 同版本同 hash **复用**，快照表不加唯一键 |
| D5 | 未变章节 | **默认跳过 AI**，提供 `force_full` 强制全量 |
| D6 | 图驱动局部校验 | **默认关闭**，开启也只产候选进冲突队列 |
| D7 | 受影响实体 | **自动打 `affected`**，人工可撤销，撤销写审计 |

**任务拆分（T212 ~ T228，单任务文件数 ≤ 5）**：

| 批次 | 任务 | 内容 |
|---|---|---|
| P0-1 | T212 ~ T215 | 迁移 `0035` 三态与软作废 / 删除改软作废 + 活跃集判重 / `PATCH` 仅改类型 + `history` + 审计 / 前端编辑入口 |
| P0-2 | T216 ~ T217 | 迁移 `0036` 快照两表 + 绑定列 / 快照创建复用服务（hash 确定性）+ 存量回填脚本 |
| P0-3 | T218 ~ T219 | `graph_walk` + `DiffusionConfig` / 第二遍改接（行为等价，固定 1 跳） |
| P1-1 | T220 | 波及扫描改接 + 删除独立实现与手动种子 |
| P1-2 | T221 | 分析记录绑定两个快照 + 缺失 / 空图降级 + `content_hash` 提示 |
| P1-3 | T222 | 章节 diff（指纹 + 路径匹配）+ 未变章节跳过 AI + `force_full` |
| P1-4 | T223 ~ T224 | **1 跳上下文**：R 集合 + 首尾摘录 + prompt 追加 / 串味校验 + 预算优先级 |
| P1-5 | T225 | 超长章节切分 + 块级合并去重 + 截断 / 降级统计 |
| P1-6 | T226 | 前端单 Tab 结论清单 + 溯源详情 + 清单导出 |
| P2-1 | T227 ~ T228 | e2e 改造 + 契约脚本同步 / 收官（残留清理、L6 载体、文档回填） |

**迁移**：`0035`（引用图三态 + `updated_*` / `voided_*` + 唯一键改普通索引）、
`0036`（图快照两表 + 基线 / 分析绑定列）。**最终 head = `0036`**（本期零新增迁移）。

**14 期遗留项（本期不做，等用户点头再开）**：

| # | 项 | 原因 |
|---|---|---|
| L1 | 「确认为受影响 / **撤销受影响**」行操作 | 「撤销受影响」要正确实现**需要后端新端点**：必须走 `incremental_labels` 映射才能避免**游离标签**（评审回写特意避开的那个坑，见 `impact_router.py` 的注释）；直接用 `POST /baselines/labels/{id}/clear` 会绕过映射。**风险大，不顺手做** |
| L2 | **基线图快照的老化 / 失效机制** | 本期只做了「分析启动时绑快照 + 空图重建 + 图变更标记」（`graph_snapshot_rebuilt` / `graph_changed_since_baseline` / `graph_snapshot_missing`），**没有**做「基线版本改了以后旧快照何时过期 / 谁来清理」。快照表会随基线版本增加而累积，**清理策略未定**——谁该被删、删到哪一层（只删快照头？连带明细？）都还没拍板 |
| L3 | **导出 CSV 的「不受分页影响」维度未真正覆盖** | AC-363 要求「导出当前筛选全量，不受分页影响」。本期 e2e 只造了 **2 条实体**（`pageSize=10`），**分页根本没触发**——断言只证明了「导出的是筛选后结果」，**没证明「跨页仍是全量」**。严格覆盖需造 **11 条实体**（超过一页），本期不造（用户拍板登记为遗留项） |
| L4 | 「已评审」事实的**前端展示** | L6 的**后端载体**已落地（见下方 L6 说明）；但**二次确认弹窗 / 引导条**仍是「恒显、只提醒、不阻断」——要展示「已评审数 / 已评审态」需要新增读接口（`GET .../applied-labels` 已有数据，但前端未接） |
| L5 | 2 条既有 e2e 失败 | `test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`——**属项目列表页归属期**，14 期不修，避免混入无关改动 |

**L6「已评审」载体的落地口径（AC-365 要求「可由审计 + 标签状态回答」）**：

> **不需要新表**。「是否已评审」= 「本轮 `incremental_labels` 映射行里，
> 对应 `baseline_labels` 的 `status` 还是不是 `active`」——
> 评审回写会同时写 `baseline_labels` 行（`status='active'`）与 `incremental_labels` 映射行；
> 撤销走 `clear_label` → 只把标签行置为 `cleared`，**映射行不删**。
> 所以三个事实都有载体：**审计**（`incremental.impact.review` / `incremental.impact.settle`）
> + **标签状态**（`baseline_labels.status`）+ **映射历史**（`incremental_labels`）。
> 载体齐了，**前端展示**仍未做（见上表 L4）。

**下一期改动这块时必读的四条红线**：

1. `context.hops` **固定 1 跳**，不开放配置；R 计算只读邻接表一层，单测锁定「A→B→C 时 R(A) 不含 C」。
2. **R 为空时 prompt 与改造前逐字节一致**，前缀段落顺序逐字不变（既有冻结断言零改动）。
3. **正文优先于上下文**：超预算先砍上下文；`context_dropped` / `context_leak` 统计前端可见。
4. **`content_hash` 确定性**：按语义键排序 + `sort_keys=True` + NULL 统一 `null` + 固定字段范围；同一份图必须算出同一个 hash。

---

## 3.1 已完成：13.5 期 · 变更波及分析的 UI 与体验优化（**T204 ~ T211 全部完成**）

> **状态**：2026-12-06 收官。三件套：`specs/13.5-impact-analysis-ux/{spec.md,plan.md,tasks.md}`；
> 整体方案与拍板记录：`.trae/documents/13.5-impact-analysis-ux.md`。
> **任务号区间 T204 ~ T211**，**AC-324 ~ AC-337**，**迁移号无**（head 保持 `0034`）。

**收官验证（T211 实跑，2026-12-06）**：后端全量 **1952 passed / 105 deselected / exit 0**
（干净库 `aitest_copilot_clean`，**串行**，9m34s；较 13 期基线 1939 +13）、
`npm run build` 通过、`npm run lint` **36 warnings / 0 errors**（整期零新增）、
`check_frontend_contract.py` 通过（`EXPECTED_PAIRS` 13 / `EXPECTED_ENDPOINTS` 8）、
迁移 head **`0034`**（本期零迁移）。增量相关 e2e 全绿；`test_ac_313` 新增
「Tab ① 徽标 / 标签墙点选 / 树未被滚出视口 / 409 Tooltip / 引导条真实数字」断言，
并把引导条数字写死做了**变异测试**（成功抓红）。
**全量 e2e 有 2 条既有失败**（项目列表「进行中 / 已归档」分段筛选引入于本期之前的
`57b5e38`，旧用例未同步），与本期无关，已登记 `tasks.md` §6 偏差 26。

**补丁 T211.1（2026-12-06，收官后修复）**：① 章节树标题回归——节点标题误取聚合索引
（索引只收录种子与路径终点），导致未命中章节显示 `章节 #id`，已改为优先用章节树自带标题；
② 树上方标题改为「章节与派生标签」并补「勾选 = 手动补充种子」说明；
③ 自动种子（AI / 草稿）的复选框禁用 + tooltip，勾父级的级联也由纯函数 `filterAutoSeedIds` 兜住
（历史种子仍可勾选）。构建 / lint 36 / 校验脚本 43 条 / e2e 全绿。
> **14 期 T228 已物理删除**：手动选种子通道整体删除（D3），上述 ②③ 的复选框 / tooltip /
> `filterAutoSeedIds` 全部成为死代码并**已从代码里物理移除**——章节树改为**只读**
> （点节点只是定位该章实体）。删除后 `npm run build` 零 TS 报错 / `npm run lint`
> **36 warnings / 0 errors** / node 校验脚本 **41 条全过**（原 43，删掉 2 条死用例）。

**本期做什么**：把 13 期的「变更波及分析」从「能跑通」升级为「业务用户看得懂」——
① 章节树节点直接打标签 + 标签墙升级为可点选聚合筛选 + 双向联动；
② 链路区与实体表双向对照；③ 溯源路径显示可读章节名；
④ 实体表新增「判定理由」列（后端**只读联表**补 `rationale` + `baseline_content`，**零迁移**）；
⑤ 消除「新增实体去哪了」的认知误解；⑥ 两个 Tab 的流程叙事（**方案 A，零后端流程改动**）。

**本期边界**：后端只改 `GET /impact` 的**响应**（加 2 个只读字段），**零新增端点 / 零写库 / 零迁移 / 零新增前端依赖**；
既有 testid 一个不删；既有端点零改动。

> **⚠️ 下一期开工前必读**：13.5 期**刻意不做**「基线原文 vs 文档变更原文」的完整 diff 与「波及评审批次表 + 流程状态机」，
> 原因是**数据结构缺前置**（缺「基线实体 ↔ 章节正文」映射、缺跨版本章节 diff 产物；缺「本轮已确认」这个事实的载体），
> **不是成本问题**。这两条已在 14 期方案中复核处置：**完整 diff 继续挂账（P3）**，
> **批次表因波及工作台被删除（D3）而废弃**。详见下方处置表与 `spec.md` §3.5 / §11。

### 13 / 13.5 期遗留项处置（2026-12-06 复核，**原占位 T212 ~ T217 已作废**）

> **为什么要复核**：14 期方案把「波及工作台」整体删除、把章节 diff 收进增量分析主流程，
> 原遗留表里有 **2 条失去存在前提（废弃）**、**3 条被 14 期方案直接吸收**、
> **2 条与本期无关继续挂账**、**1 条不再单独立项**。
> **原 T212 ~ T217 占位一律作废**，号段自 **T212** 起重新分配给 14 期（见 §3.0），
> 避免「同一号段两套含义」。新旧号映射见下表。

| 原号 | 原议题 | 处置 | 新归属 / 理由 |
|---|---|---|---|
| T212 | 完整 diff（基线原文 vs 文档变更内容） | **继续挂账（P3）** | 14 期只做到「判定理由里带 `baseline_content` + `rationale`」，**完整逐条 diff 不在本期**；仍缺「基线实体 ↔ 章节正文」可靠映射，成本高收益待验证 |
| T213 | 波及评审批次表 + 流程状态机（方案 B） | **废弃** | ① 14 期 **D3 删除波及工作台**，「已确认波及范围」不再需要持久化状态机；② **D7 自动打标签 + 撤销写审计**，审计记录本身就是「处理过」的事实载体，不再需要批次表 |
| T214 | 波及面板防抖 / 显式扫描按钮 | **废弃** | 14 期**删除手动选种子与即时重扫入口**，扫描改为分析流程内置步骤，问题不存在 |
| T215 | 草稿「合并到已有实体」第四条路径 | **继续挂账（P2）** | 属草稿合并能力，与「扩散统一」无交集；不阻塞 14 期 |
| T216 | 章节级 diff 产物 | **吸收进 14 期 T222** | 14 期章节 diff（指纹 + 标题路径匹配 + 新增/删除/修改/未变）**就是**该产物，且用于「未变章节跳过 AI」 |
| T217 | 按章节筛选候选（66 条目标触发截断） | **吸收进 14 期 T225** | 14 期分块预算模型 + 「单章只超一点优先压缩基线清单比例」正是解法；T225 一并处理截断与降级统计 |
| （无号） | 「已评审」事实无后端载体 | **已落地（14 期 T228 收官核对）** | 14 期用「分析记录 + 图快照 + 标签审计」承载；**T228 已核对载体成立**：`incremental_labels` 映射行 + `baseline_labels.status`（active/cleared）+ `audit_logs`（`incremental.impact.review` / `incremental.impact.settle`）三处都能回答「是否已评审」。**前端展示**（二次确认弹窗 / 引导条显示已评审数）仍未做 → 见 §3.0 遗留项 L4 |
| （无号） | 双 Tab 叙事不清（13.5 方案 A 只是缓解） | **吸收进 14 期 T226** | 单 Tab 结论清单 + 只读溯源详情是根治方案 |

**继续挂账、不占 14 期任务号的工程性建议**：

- e2e 已到 111 条、单轮约 6.5 分钟，可考虑按模块拆分并行（**与 14 期无关**，本期新增控制在 +8 条以内）；
- 2 条既有 e2e 失败（`test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`，
  源于项目列表「进行中 / 已归档」分段筛选，早于 13.5）——**属项目列表页归属期，14 期不修**，避免混入无关改动；
- 13.5 期链路明细改用 Popover 后的悬浮元素核对，已在 T211 转成 e2e 断言，**无需再做**。

> **结论：13 / 13.5 遗留没有一条需要「重新开一期」**——废弃 2 条（失去前提）、吸收 3 条（进 14 期）、
> 挂账 2 条（完整 diff / 草稿合并）、工程性建议继续记录。

### 上一期：12.11 推理模型思维链撑爆超时（引用图分析 504）—— T183 ~ T187 全部完成

**收官验证（T187 实跑，2026-12-02）**：后端全量 **1768 passed**（收集 1769 / 1 deselected / exit 0，
干净库 `aitest_copilot_clean`，**串行**；较 12.10 基线 +49）、e2e 全量 **99 passed**（exit 0，380.85s）、
`npm run build` 通过、`npm run lint` **36 warnings / 0 errors**（**整期零新增**）、
迁移 head **`0032`**（32 个文件，**新增 1 个**），开发库 / 干净库双库升降级往返通过。
**10 条红线逐条自证全过**（详见 `specs/12.11-thinking-disable/收官总结.md` §7）。

**真实模型「关 vs 开」对比（MiniMax-M3，事故现场 项目 152464 / 文档 70865 / 版本 74910）**：

| 开关               | HTTP    | 耗时       | 留痕 latency          | 产出                              |
| ------------------ | ------- | ---------- | --------------------- | --------------------------------- |
| 关（原配置）       | **504** | **60.92s** | 60859ms `LLM_TIMEOUT` | —                                 |
| **开（本期修复）** | **200** | **6.59s**  | 6530ms `succeeded`    | **17 条引用关系**（带 rationale） |

**4 模块链路核对**（用户点名要求）：需求推导 / 流程反推 / 增量分析 / 测试点分析 /
用例生成 / 章节引用图 —— 6 个入口**全部** `Depends(get_provider)`；
`app/` 下只有 2 处构造 `OpenAICompatProvider`（工厂 + 连通性测试），
**没有任何引擎自己造 provider** → **开关全局生效**。新增 7 条结构防呆测试钉住这条约束。

收官文档：`specs/12.11-thinking-disable/收官总结.md`。

> **下一期建议**：① 按章节筛选候选（12.10 遗留，真实数据 66 条目标已触发截断）
> ——**已由 14 期 T225 吸收**；② 后端全量 pytest 切到专用测试库（**本期再次踩到**：`-n auto` 并发压同一库会 Deadlock）
> ——**仍挂账**；③ 引用图分析改逐章 / 分块调用（本期只治了「思维链太长」，没治「整篇一次权衡」）
> ——**已由 14 期 T223 / T225 覆盖**（1 跳上下文 + 超长章节切分）。
> 详见收官总结 §10。

---

### 更早：12.10 增量分析修复（已收官 2026-12-02）

**本期是用户 2026-12-02 提出、2026-12-02 收官的一整期**（根因 BUG 修复 + 真实环境抗压）：

| Task   | 内容                                                                      | 验证                                       |
| ------ | ------------------------------------------------------------------------- | ------------------------------------------ |
| T176   | 修「审核生效集合」过度排除（黑名单口径）                                  | 5 passed；实库 `baseline_index` 1 → **66** |
| T177   | Prompt 6 条硬约束 + 清单规模摘要（挂段标题，不破既有逐字节断言）          | 14 passed                                  |
| T178   | 落库前三条防呆 + 截图场景 golden（落库 0 / 丢弃 6）                       | 28 passed                                  |
| T179   | 后端联表出 `target_name`（读时注入，**不落库**）                          | 6 passed                                   |
| T180   | 前端只显示业务名（ID 进 tooltip）                                         | build / lint 36                            |
| T181   | e2e 锁定 + **真实模型验证**（MiniMax-M3）                                 | 真实模型 `conclusion_count=0`；e2e 99      |
| T181.5 | **单章容错（`status='partial'`）+ 引用图超时/限流优雅降级 + 迁移 `0031`** | 14 passed；后端 1719 / e2e 99              |
| T182   | 全量回归 + 16 条红线复核 + 文档回填                                       | 1719 + 99                                  |

**三条核心裁决**（用户 2026-12-02 拍板，详见 `tasks.md` §0.1）：
① 候选清单口径 = **A**（修 `approved_entities()`：被驳回的出局、**没审过的保留**）；
② 前端 ID 展示 = **A**（名称为主，**ID 只放 `title` tooltip**）；
③ 无依据匹配 = **直接丢弃**（不落库，只进 `stats.discarded` 留痕）。

**本期根因（最重要产出）**：
「2.1 断点续传 / 4.1 短信验证码登录 被强行匹配到 功能 #10096」**不是模型凭空瞎编**——
实锤是**喂给模型的候选清单只剩 1 条**（项目有 28 个 active 功能），
加上 Prompt 没有「无关必须返回空」的出口、本地落库前零依据校验，**三层叠加**。
本期三层全修（清单口径 → Prompt 硬约束 → 本地防呆），并加 `stats.baseline_target_count` 让清单规模**可观测**。

**本期红线**：

- **目标名不落库**——读时联表注入，历史记录自动获得名字；
- **防呆只做三条高置信度规则**——不做关键词零交集（会误杀合法结论）；
- **既有 HTTP 错误码零删除**——只新增 `LLM_TIMEOUT` / `LLM_RATE_LIMITED`；
- **第二遍 / 产出 / 冲突链路零改动**；
- **MockProvider 七套默认响应不变**；
- **任务拆细**（T176 ~ T182，每任务改动文件 ≤ 5，实际最多 5）。

**12.9 期任务明细（历史记录，保留备查）**

| Task | 内容                                                                  | 验证            |
| ---- | --------------------------------------------------------------------- | --------------- |
| T169 | 推导引擎补 `on_chapter` 回调（末尾可选参数，默认 `None`）             | 1628 passed     |
| T170 | 进度存储 `app/common/progress.py`（进程内存 + 锁 + 上界 500 + TTL）   | 1641 passed     |
| T171 | 进度读接口 `GET .../derive/progress`（声明在 `{derive_id}` **之前**） | 1653 passed     |
| T172 | 前端 `aiProgress.ts` + `AiProgressLog.tsx` + 抽屉文案去重             | build / lint 36 |
| T173 | 推导弹窗接入 2 秒轮询（404 降级但不中断 POST）                        | e2e 35 + 8      |
| T174 | e2e 前台核对 3 条                                                     | 3 passed        |
| T175 | 全量回归 + 22 条红线复核 + 文档回填                                   | 1653 + 98       |

**12.9 期三个核心裁决**（用户 2026-12-01 拍板，详见 `specs/12.9-llm-task-progress/tasks.md` §0）：
① 进度存储 = **进程内存 + 保持整批回滚**（不动「失败整批回滚」语义，零迁移）；
② 覆盖范围 = **只做 04 期文档推导**（10 / 05 / 12 期后续单开）；
③ 展示粒度 = **B「新增 x 模块 y 功能」**（文案用「新增」不用「抽出」）。

**12.9 期红线**：

- **不改表结构、不加迁移**——进度是过程性观测，落库必然要绑独立事务，得不偿失；
- **不动「推导失败整批回滚」语义**——`session.commit()` 位置零变化；
- **不动 05 期 / 10 期 / `app/models/` / `app/common/errors.py`**；
- **禁止 `scrollIntoView` / 任何 `window` 滚动**——只写日志容器自己的 `scrollTop`；
- **进度绝不接收 `Session`**——「与业务事务解耦」的结构性保证；
- **任务拆细**（T169 ~ T175，每任务改动文件 ≤ 5，实际最多 3）。

**12.9 期任务明细（历史记录，保留备查）**

**T169 实跑**：后端全量 **1628 passed**（1620 + 8，exit 0，511.51s，`-n auto`）、
`tests/baselines` **144 passed**、迁移 head 仍 **`0030`**、
后端改动面 **1 文件 / +107 −1**（那 1 行删除是 `for chapter in flat:` 改为带序号的循环）。

**T170 实跑**：后端全量 **1641 passed**（1628 + 13，exit 0，582.20s，`-n auto`）、
`tests/baselines` **157 passed**（144 + 13）、迁移 head 仍 **`0030`**（30 个迁移文件，零迁移）、
改动面 **2 新建 + 1 改**：`app/common/progress.py`（新建）、`tests/baselines/test_progress.py`（新建 13 条）、
`app/baselines/service.py` **+88 −0**（**零删除**）。
**`session.commit()` 位置零变化**（`git diff … | Select-String "commit"` 只命中 docstring 说明文字）。

**T171 实跑**：后端全量 **1653 passed**（1641 + 12，exit 0，551.14s，`-n auto`）、
`tests/baselines` **169 passed**（157 + 12）、迁移 head 仍 **`0030`**（零迁移）、
改动面 **2 改 + 1 新建**：`router.py` **+23 −0**、`schemas.py` **+39 −0**、`service.py` **+40 −0**、
`tests/baselines/test_progress_api.py`（新建 12 条）。
新增路由 `GET /api/projects/{pid}/baselines/derive/progress?task_id=...`——
**声明在 `{derive_id}` 之前**（实测路由表确认，否则 `progress` 会被 `int` 路径参数吃掉 → 422）。
`DeriveRunRequest` 显式加 `progress_task_id`（该模型**没有** `extra="allow"`，
多传会被 Pydantic **静默丢弃**）。**零新增错误码**（复用 `NOT_PROJECT_MEMBER` / `BASELINE_DERIVE_NOT_FOUND`）。
**尚未提交**（等用户确认后 commit）。

**T172 实跑**（纯前端，未动后端）：`npm run build` **通过**（3226 modules，2.72s）、
`npm run lint` **36 warnings / 0 errors**（**零新增**；已用 `git stash` 实测比对：
去掉 `BaselineDeriveDrawer.tsx` 的改动后仍是 36）、
迁移 head 仍 **`0030`**（未动后端）。
改动面 **2 新建 + 1 改**：`web/src/pages/aiProgress.ts`（纯逻辑：行格式化 + 跳过原因映射 +
终态判定）、`web/src/pages/AiProgressLog.tsx`（纯展示：滚动窗口 + 自动滚底 + 用户上滚暂停）、
`web/src/pages/BaselineDeriveDrawer.tsx` **+9 −4**（删本地 `REASON_LABEL` 字面量，
改 `import { SKIP_REASON_LABEL } from './aiProgress'`——**从「两份字面量靠约定一致」
变成「只有一份，不可能漂」**）。
**红线**：非注释行**零** `scrollIntoView` / `window.scrollTo` / `document.scrollingElement`
（12.8 期 T162.5 的坑）；`scrollTop` **只有一处写入**，只对滚动容器自己写。

**T173 实跑**（纯前端，未动后端）：`npm run build` **通过**（built in 2.55s）、
`npm run lint` **36 warnings / 0 errors**（**零新增**）、
e2e `-k "baseline"` **35 passed**（60 deselected）、`-k "derive or process_baseline or t123"` **8 passed**（87 deselected）、
迁移 head 仍 **`0030`**（未动后端）。
改动面 **2 改**：`web/src/api/index.ts` **+59 −1**（`fetchDeriveProgress` + `progress_task_id` + 3 个类型）、
`web/src/pages/BaselineDeriveModal.tsx` **+130 −6**（轮询接入 + **删除**静态提示语「正在调用模型分析文档，可能需要 1–2 分钟…」）。
**红线**：定时器 id 存 `useRef`、`clearInterval` 在 `useEffect` cleanup 且**幂等**（StrictMode 双跑）；
404 → 降级文案「进度不可用，正在等待结果…」+ 停轮询，**绝不中断 POST**（推导还在后端跑）；
`maskClosable={!loading}` / `closable={!loading}` **原样保留**（用户仍关不掉弹窗，现状不变）。

**T174 实跑**（纯 e2e，未动前后端代码）：`-k "derive_progress"` **3 passed**（96 deselected，18.76s）、
截图落 `.screenshots/T174/` **3 张**（文件名含 AC 编号）、迁移 head 仍 **`0030`**。
新建 `tests/e2e/test_derive_progress_ui.py`。**三个实测踩出来的坑**：
① Playwright route 的 `*` **不跨 `/`** —— `**/baselines/derive*` 匹配不到 `/baselines/derive/progress`，
进度 GET 会真打到后端 → 404 → 显示「进度不可用」，必须**两个 pattern 分开注册**；
② **必须同时挂起推导 POST** —— MockProvider 零延迟，POST 瞬间返回 → `loading` 变 false → 进度窗口整个卸载，中间态抓不到；
③ antd Modal 打开时给 `body` 加 `overflow: hidden` **并把页面滚动位置归零**，且这页只比视口高 216px、滚轮推不动
→ 塞 2000px 占位元素造出可滚高度，并把「页面没变」验证成「仍被 antd 锁在 0」。
**变异测试**：改坏行数断言与 `scrollTop` 断言后**两条都变红** → 证明不是恒为真的假用例。

**三个裁决已由用户 2026-12-01 拍板**（详见 `specs/12.9-llm-task-progress/tasks.md` §0）：
① 进度存储 = **进程内存 + 保持整批回滚**（不动「失败整批回滚」语义，零迁移）；
② 覆盖范围 = **只做 04 期文档推导**（10 / 05 / 12 期后续单开）；
③ 展示粒度 = **B「新增 x 模块 y 功能」**（文案用「新增」不用「抽出」）。

**规格**：`specs/12.9-llm-task-progress/`（`spec.md` AC-272 ~ AC-278 / `plan.md` / `tasks.md`）。

> **12.8 期已收官**（T163 完成），收官文档 `specs/12.8-baseline-ui-polish/收官总结.md`。
> 下文 12.8 期记录为**历史归档**，保留备查。

**本期是用户 2026-12-01 连续三次体验反馈驱动的补丁，不是新增期**：

| 批次                  | 用户诉求                                                     | 落地                                                                                                                                                                        |
| --------------------- | ------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 第一轮（T159 ~ T162） | 三字段是一整块文本、看不出来源                               | 三字段**分点渲染**（浅橙圆形序号）+ 三层【来源】**黑气泡**（手工 / 文档推导 / 增量分析三形态）                                                                              |
| 第二轮（T162.5 热修） | 树滚到底点节点，右侧面板滚动条停在原位                       | 面板改为**自身滚动容器**（sticky + maxHeight + overflow），切节点只写 `panel.scrollTop = 0`，**页面纹丝不动**                                                               |
| 第三轮（T164 ~ T168） | 手滑点【归档】直接生效；树上铺满按钮与长摘要；功能点没法编辑 | **防误触**（归档/删除走 `modal.confirm`）、**视觉瘦身**（三级图标、树上零长文本、功能点去来源 Tag）、**操作收纳**（9 类按钮收进悬浮 `⋯`）、**三层【编辑】**（5 字段全可改） |

| 数据     | 内容                                                                                                                                                                                         |
| -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 后端接口 | **只动 3 文件 4 处**：`FeaturePointOut` +2 只读字段、`list_feature_points` dict +2 键、路由 2 处透传。**零迁移、零表结构、零业务逻辑、零新路由、零新错误码**                                 |
| 表结构   | **零改动**，迁移 head 保持 **`0030`**                                                                                                                                                        |
| 前端     | 详情面板（分点 + 气泡）、左树（瘦身 + 收纳 + 编辑）、弹窗（功能点支持 `editing`）                                                                                                            |
| 测试     | 后端 **1620 条**（1586 → 12.7 期 1616 → 本期 T159 加 4）；e2e **95 条**（83 + 本期 12）                                                                                                      |
| 提交链   | `3f1cd6d`(T159) → `9847ae8`(T160) → `2db7cdd`(T161) → `9a096cc`(T162) → `c603f79`+`d7c41de`(T162.5 两版) → `e71df4f`(T164) → `0c1008e`(T165) → `94dfe58`(T167) → `35d0df3`(T168) → T163 收尾 |

> **12.8 期红线**：
>
> - **不改表结构、不加迁移**——三字段与追溯列早就存在，本期纯展示层；
> - **不动 `_trace_kwargs` / 采纳链路 / 推导链路**——只让「已写入的数据」能被读出来；
> - **不动 05 期判定逻辑、10 期流程基线、`app/models/`、`app/common/errors.py`**；
> - **禁止 `scrollIntoView` / 任何 `window` 滚动**（第一版就是这么翻车的，用户当场打回）；
> - **e2e 禁止依赖 antd 内部类名、禁止爬 DOM**——要 testid 就去前端加（`.trae/rules.md` §4）；
> - **任务拆细**（T159 ~ T168 + T162.5，每任务改动文件 ≤ 5）。

> 以下两段（12.7 / 12.6）为**历史归档记录**，已完成，保留备查。

**本期是 12.6 期登记的 Backlog 落地**：把「一整段纯文本」的 `description`
拆成三个结构化字段（**界面元素 / 约束条件 / 预期结果」），
让**前端展示更清晰**、**05 期大模型能逐项比对**。

| 变化              | 内容                                                                                                                                                                                                     |
| ----------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **表结构**        | `baseline_modules` / `baseline_functions` / `baseline_feature_points` / `baseline_derive_candidates` **各加三列**（`ui_elements` / `constraints` / `expected_results`，`String(500)` 可空）；迁移 `0029` |
| **`description`** | **保留不废弃**，语义降级为「补充说明」；三字段为空时 05 期 prompt **自动退回用 `description`**——存量数据零降级                                                                                           |
| **文档推导**      | 推导模板输出契约升级（迁移 `0030`，`version_no` 1 → 2），模型**直接产出**三字段——新基线一创建就是结构化的                                                                                                |
| **05 期第一遍**   | 清单一行内分项渲染 `- 功能#id 名字 —— 界面元素：…；约束条件：…；预期结果：…`；预算加**第三档 0.2**                                                                                                       |
| **05 期第二遍**   | 锚点行后新增 `## 目标界面元素：` / `## 目标约束条件：` / `## 目标预期结果：` 三行；锚点行一字不改                                                                                                        |
| **前端**          | 三个弹窗各加三个输入框（`description` 下移、label 改「补充说明」）；详情面板三层各加三行（**值为空整行不显示**）；树节点摘要回退用「界面元素 + 约束条件」                                                |

| 数据     | 内容                                                                    |
| -------- | ----------------------------------------------------------------------- |
| 后端接口 | **6 个写接口 + 4 个读接口**加三字段；**零新增接口、零新增错误码**       |
| 表结构   | **有表结构改动**：四张表各加三列，迁移 head `0028` → `0030`             |
| 判定逻辑 | **零改动**（`baseline_index` 的 key 集合不变 → AC-79 越界丢弃口径原样） |
| 测试     | 后端 **1616 passed**（1586 + 30）；e2e **83 passed**（79 + 4）          |

> **12.7 期红线**：
>
> - **`description` 列零改动**——它是存量数据的唯一载体，只降级语义不删列；
> - **不做大模型自动解析存量数据**——模型编造的三字段「看起来像迁移过了」，比不迁移更危险；
> - **不动 05 期判定逻辑与错误码**——只改「喂给模型什么」；
> - **零新增接口、零新增错误码**；
> - **任务拆细**（T151 ~ T158，每任务改动文件 ≤ 5）。

**本期是用户 2026-11-30 实测反馈驱动的补丁**：功能基线只能看到标题、
看不到用户填的 `description`，「后续变更为支持邮箱根本无从对比」，
且大模型增量分析因为缺描述上下文给出错误结论。

| 诉求                     | 做法                                                                                                                      |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------- |
| **description 完整上屏** | 左树 + 右侧常驻详情面板（`BaselineDetailPanel.tsx`），描述不截断、为空显示「未填写描述」                                  |
| 点节点看详情             | 树节点挂 `entity`，`onSelect` 取 O(1)；受控 `selectedKeys` 驱动高亮                                                       |
| 保留全部操作按钮         | 树的按钮与 `stopPropagation` **一个字节没动**（diff 删除行仅 2 行）                                                       |
| **大模型拿不到描述**     | `baseline_index` 补 `description` 列 → 第一遍清单 `- 功能#id 名字 —— 描述`；第二遍补 `目标描述` / `所属功能` / `所属模块` |

| 数据     | 内容                                                           |
| -------- | -------------------------------------------------------------- |
| 后端接口 | **零改动**（三个列表接口本来就返回 `description`）             |
| 表结构   | **零改动**，零迁移，head 仍 `0028`                             |
| 判定逻辑 | **零改动**（key 集合不变 → AC-79 越界丢弃口径原样）            |
| 测试     | 后端 **1586 passed**（1574 + 12）；e2e **79 passed**（77 + 2） |

> **12.6 期红线**：
>
> - **不改表结构、不改后端接口**——数据早就够，只是前端没渲染；
> - **不改树的任何按钮与 testid**——8+2 条基线 e2e 是底线；
> - **不动 05 期判定逻辑与错误码**——只改「喂给模型什么」；
> - **内部 id 不上屏**（`source_document_id` 转文档名，其余追溯 id 不展示）；
> - **任务拆细**（T145 ~ T150，每任务改动文件 ≤ 5）。

### 12.7 功能基线描述结构化 —— T151 ~ T158 已完成并归档

**收官总结**：`specs/12.7-structured-description/收官总结.md`
（交付清单 / 关键设计 / AC 矩阵 / 验证结果 / 红线复核 / 踩坑 / Backlog）。

**本期是 12.6 期登记的 Backlog 落地**：把「一整段纯文本」的描述拆成
三个结构化字段（**界面元素 / 约束条件 / 预期结果**）。

| 变化           | 内容                                                                 |
| -------------- | -------------------------------------------------------------------- |
| 表结构         | 四张表各加三列；迁移 0029；模板升级 0030                             |
| **旧描述字段** | **保留不废弃**，降级为「补充说明」；三字段为空时 prompt 自动退回用它 |
| 文档推导       | 模板输出契约加三字段（版本号 1 → 2），候选表暂存 + adopt 写入        |
| 05 期          | 第一遍清单**分项渲染** + 预算第三档 0.2；第二遍新增三行锚点          |
| 前端           | 三个弹窗各加三个输入框；详情面板三层各加三行；树节点摘要回退         |

### 12 章节引用图 AI 分析 —— T129 ~ T136 已完成并归档

**收官总结**：`specs/12-chapter-link-ai/收官总结.md`
（交付清单 / 关键设计 / AC 矩阵 / 验证结果 / 红线复核 / 踩坑 / Backlog）。

**本期是用户 2026-11-25 实测反馈驱动的补丁，不是新增期**——
把 05 期的「章节引用图」从「纯手工 + 正则重抽」升级为
「**AI 一键分析** + 人工可改可删可补」：

| 变化 | 内容                                                                                              |
| ---- | ------------------------------------------------------------------------------------------------- |
| 后端 | 新增 `POST .../links/analyze`（真实大模型）与 `DELETE .../links/{id}`                             |
| 数据 | **复用 `document_chapter_links`**（不新建表）；`source` 扩 `'ai'`，三种来源各自独立重算、互不覆盖 |
| 引擎 | 分块映射法：全篇 ≤ 30000 字整篇一次调用；超过则两阶段（并发分块摘要 → 全局目录比对）              |
| 前端 | 抽屉右上角【✨ AI 一键分析引用】+ 顶部浅色提示语 + 表单引导文案 + 表格删除按钮                     |
| 迁移 | 两库 head `0027`（`0026` 数据层 + `0027` 模板与留痕枚举）                                         |
| e2e  | **64 → 70 条**（新增 6 条引用图 AI 用例）                                                         |

**下一步**：无指定任务。12 期的后续欠账见 §6 Backlog
（引用图可视化图 / AI 产出实体边 / 置信度阈值筛选 / 批量审核 AI 边）。

> **12 期红线（用户 2026-11-25 拍板）**：
>
> - **不新建表**，复用 `document_chapter_links`，用 `source` 区分来源；
> - **分块映射法**调模型（≤30000 字整篇 / 超过两阶段），不无脑拼超长 Prompt；
> - **一并补齐删除能力**（提示语承诺「可删除」，必须能删）；
> - **任务拆细**（T129 ~ T136，每任务改动文件 ≤ 5）。

### 11 导航栏 UX 收敛 —— T124 ~ T128 全部完成，已收官

**PRD 2.4.2「基线管理」下的两个子菜单现在都做完了**：

| 子菜单                | 内容                                                                       |
| --------------------- | -------------------------------------------------------------------------- |
| **功能基线**（04 期） | 模块 → 功能 → 功能点三级树 + 标签 + 快照 + 保留策略                        |
| **流程基线**（10 期） | 场景 + 前置条件 + 操作步骤 + 预期结果 + 关联功能基线 + 文档反推 + 审核快照 |

> **收官总结**：`specs/10-process-baseline/收官总结.md`（交付清单 / 数据模型 / 关键设计 /
> 接口一览 / AC 矩阵 / 验证结果 / 红线复核 / 踩坑 / Backlog）。

> **10 期红线（用户 2026-11-21 裁决「跳过流程基线」→ 2026-11-22 起补做）**：
>
> - **独立建表**，不复用功能基线的表（04 的 CHECK 写死了层级名，
>   `baseline_revisions` 的唯一键会让两套基线**抢同一个版本号**）；
> - **标签不做**（显式欠账，AC-210）；
> - **快照保留策略 / 被引用即保护不做**（显式欠账，AC-211）；
> - **关联单向 + 关联表 + 不建 FK + 名称快照**（04 的删功能是物理删除，
>   建 FK 会把 04 的既有行为变成 500）；
> - **提交时冻结**（审核人看到的与最终冻结的逐字节相同）；
> - **基线管理内二级 Tabs**（`defaultActiveKey="function"`，现有用户路径不变）。

### T110.5 已完成（工作台待办计数，09 期前置任务）

> 兑现 PRD 2.3.1 的工作台待办（07 / 08 两期欠账，本期落地测试主链路上的三环）。
>
> - **后端**：`app/projects/service.py::get_todos` + `GET /api/projects/{id}/todos`
>   （三个 `COUNT`，各自带 `project_id`）。
> - **前端**：新增 `web/src/pages/ProjectTodoCard.tsx`，挂在**项目详情页的概览 Tab**；
>   `ProjectDetailPage.tsx` 的 `Tabs` 改为**受控**（`activeKey` + `onChange`），
>   待办数字可跳转到「基线管理 / 测试点 / 测试用例」三个 Tab。
> - **权限**：用 `ensure_readable` 而不是本文件其它路由的
>   `require_project_member_or_system_admin`——后者对**不存在的项目**也返 403，
>   区分不出 404。成员与访客均可读（待办是团队共享队列）。
> - **验证**：后端全量 **1117 passed**（1107 + 10）；e2e **51 passed**（48 + 3）；
>   `npm run build` 通过；截图 `.screenshots/T110.5/`（3 张）。
> - **仍欠**：PRD 2.3.1 的另两项待办——「待审批的项目加入申请」（02）、
>   「待确认的文档版本」（03）——登记到后续期。

### T111 + T112 已完成（数据层与枚举修正 / 扫描器与入库服务）

> **T111（数据层）**：`app/models/automation.py` 三张表 + 迁移 `0024`
> （`automation_assets` / `automation_runs` / `automation_run_items`）
>
> + 8 个错误类 + 2 个配置项（`automation_root` / `automation_exec_timeout_seconds`）。
> - **枚举修正**：`priority_changed` → `baseline_adjusted`（PRD：基线已调整）、
>   `duplicate_label` → `backtrace_override`（PRD：回溯覆盖）。
>   这两个旧值**在 PRD 里根本不存在**，而 PRD 要求的两类**无法表达**——
>   是能力缺失，不是命名风格问题。存量用两条 UPDATE 就地改写，
>   `downgrade` **反向改回去**（否则降级后代码只认旧枚举名，历史数据会被判非法）。
>   `CASCADE_CLEAR_REASON='target_deleted'` 与 `apply.CLEAR_REASON='misjudged'` **不动**。
> - **枚举归一**：原先 `service.py` 与 `schemas.py` 各写一份 `CLEAR_REASONS`，迟早漂移。
>   收敛到 `app/baselines/constants.py`——**不能**让 `schemas.py` 反向 import `service.py`
>   （`service.py` 已 import `schemas.py`，反向依赖会形成**循环导入**），
>   所以常量放在无依赖的独立文件里。
> - **验证**：两库 `0024 → 0023 → 0024` 往返干净，head 均 `0024`；
>   **降级后 `clear_reason` 逐字节还原为旧值**（造存量数据实跑确认，
>   不是只看 alembic 版本号）；后端全量 **1117 passed**（零回归）。
>
> **T112（扫描器 + 入库服务）**：`app/automation/`（`scanner.py` / `service.py` /
> `schemas.py` / `router.py`）+ `app/main.py` 注册路由；5 个接口、3 条路径。
>
> - **扫描器是纯函数**（不碰数据库、不碰配置）→ 路径安全与规则匹配可脱离运行时验证。
> - **路径安全是红线**：`resolve()` + `is_relative_to(root)` 双检，
>   **绝对路径单独判**（Windows 上 `root / abs` 会退化成 root 内的相对拼接，
>   `is_relative_to` 挡不住）。判定基准是 resolve 后的实际路径——
>   `sub/../sub2` 解析后仍在 root 内即放行，`../../etc` 越界即拒。
> - **扫描只出清单不写表**（PRD 2.4.6「由人工确认后入库」），
>   入库是另一个动作；**入库时服务端重扫重算**置信度与用例数，不采信前端传值。
> - **遍历用 `os.walk` 原地剪枝**（`rglob` 不支持按目录剪枝，否则 `node_modules`
>   里的文件也会被计数、进而撞上文件数上限）；单文件只读前 64KB；上限 2000 个文件。
> - **验证**：`tests\automation` **85 passed**（T111 的 47 + T112 新增 38）；
>   后端全量 **1202 passed**（1117 + 85），exit 0，只增不减；`npm run build` 通过；
>   红线实测上游目录（`test_points` / `incremental` / `test_cases` / `llm` / `baselines`）零改动。
> - **两处实现决定**（与 spec 的措辞略有出入，已在此登记）：
>   ① `directory` 传空串 = 扫整个 root（spec 未规定空串；2000 文件上限仍兜底）；
>   ② 响应里的 `root` 只给**相对展示名**，绝不返回绝对路径（泄露服务器目录结构）。

> **08 期红线（用户裁决）**：
>
> - **不做 Skill 模式**（PRD 2.5）；**不做 2.4.6 自动化执行、2.4.7 测试报告**；
> - **Excel 只做导出，不做导入**（PRD 2.4.5 提了「批量导入导出」，
>   用户裁决只做导出；导入进 Backlog）；
> - **工作台待评审计数与 07 一起延后**（用户裁决）；
> - **待复核读时派生、不落库**（用户裁决）——库里没有这一列，
>   靠 `source_point_fingerprint` 内容指纹派生；
> - **不改 04 / 05 / 07 的判定逻辑与错误码**——`app/llm/` 只允许给 Mock 加一个前缀分支
>   （实测 `git diff --stat`：`app/llm/mock.py` +29/-4，其余上游目录零改动）；
> - **任何测试不允许产生真实 socket**。
>
> **任务顺序**：`T105 → T106 → T107 → T108 → T109 → T110`。
> 规格与方案见 `specs/08-test-case-analysis/`。

> **历史：07 测试点分析 —— T99 ~ T104 已全部完成并收官**
> （建表 + 迁移 `0022`；上下文组装 + 纯引擎；权限搬迁 + 服务层 + 11 个接口 + 审计 + 留痕；
> 引用保护 + 待复核标记；前端「测试点」Tab；全量回归与文档回填）。

> **历史：06 真实大模型接入 —— T84-PDF + T84 + T85 + T86 + T87 已完成，
> L2 真实联调已跑通**（真实 MiniMax-M3：12 章 → 15 条结论落库）。
>
> **06 期红线（用户 2026-11-17 裁决）**：
>
> - 不做 Skill 双轨制 / Token 计费 / 不碰自动化执行；
> - API Key 绝不明文落库，不出现在响应 / 审计 / 日志 / 异常 / 运行日志；
> - **不改 05 的判定逻辑与业务语义**——但**允许且必须**把 05 两处
>   `json.loads` 换成容错解析入口 `parse_llm_json`（真实模型必然返回
>   Markdown 围栏的 JSON，不容错则整次分析直接 502）；
>   L2 联调后又补一条：**允许且必须**把基线目标清单放进 Prompt
>   （真实模型不知道 `target_id`，不给清单只能瞎猜，结论全被 AC-79 丢弃）——
>   两次都只改「喂给模型什么」，**判定逻辑一行没动**；
> - 不做模板新建 / 删除（只做列表 + 编辑）；
> - 不引入无超时的网络调用；**任何测试不允许产生真实 socket**。
>
> **任务顺序**：`T84-PDF → T84 → T85 → T86 → T87`。
> T84-PDF 是 06 的**前置排头兵**（T87 验收要用真实 `.pdf` 走端到端）。
>
> **真实联调分两层**：
>
> - **L1 自动化**（进 CI，零 socket）：真实 `.pdf`/`.docx` + `httpx.MockTransport`
>   返回**带 Markdown 围栏的 JSON**，一条用例同时覆盖 PDF 与容错；
> - **L2 人工**（不计入 pytest）：真实 DeepSeek（API Key 走系统设置页存
>   `llm_providers` 表，**不写 `.env`**）+ 真实文档。

### T84-PDF 已完成（03 模块支持 PDF）

> 范围：`pdfplumber` 纯文本提取 + 字号/加粗/编号规则切章节 + 表格还原成
> `a | b` + 扫描件整文降级；**不改 `app/documents/service.py` 与
> `app/common/errors.py`**（章节落库口径不变，`UNSUPPORTED_DOC_TYPE`
> 回归「未知扩展名」语义）。

### T84 已完成（配置落库 + 密钥加密 + 动态 Provider + JSON 容错）

> 范围：两张新表（迁移 `0017`）+ Fernet 加密 + `OpenAICompatProvider` +
> 查库降级工厂 + `parse_llm_json` 容错解析入口。
> **05 的判定逻辑零改动**——`app/incremental/` 下只换了 2 处解析入口
> （`engine.py` / `second_pass.py`），字段校验 / 标签分类 / 丢弃规则 /
> 错误码全部原样。

### T85 + T86 已完成（配置管理接口 + 模板管理接口 + 运行留痕）

> 范围：`app/llm_admin/` 三个路由（配置管理 / 模板管理 / 只读模板列表）
>
> + 05 两段接入 `llm_run_logs` 运行留痕。
>   **05 仍是纯增量改动**——`app/incremental/service.py` 只多了写日志的调用，
>   判定逻辑与业务语义一个字节没动（`git diff` 实测 +90 / -0）。

### L2 真实联调已跑通（2026-11-18，真实 MiniMax-M3）

> 真实模型 + 真实文档 + 真实基线 → **12 章 → 15 条结论全部落库**，
> `discarded_count=0`（没有一条被当成越界丢弃）。耗时 60.8s。

首轮 502，暴露两处**只有真实模型才能暴露**的问题：

1. **推理模型的 `<think>` 思考块**——思考过程里出现 JSON 片段，
   `parse_llm_json` 的括号兜底从思考块内部起算 → 截出垃圾。
   修法：`app/llm/json_utils.py` 加 `strip_think_block()`，在围栏剥离**之前**执行。
2. **Prompt 里从来没给过基线清单**——模型明说「baseline unavailable」，
   只能瞎猜 `target_id`（还照抄了模板示例里的 `1`），全被 AC-79 当越界丢弃。
   修法：Prompt 多拼一段 `## 可对照的基线目标`（迁移 `0019` 同时修掉
   模板里写死的 `"target_id": 1` 示例）。

**判定逻辑零改动**：字段校验、标签分类、丢弃规则、错误码全部原样，
只改了「喂给模型什么」。详见 `specs/06-real-llm/tasks.md` 的
「L2 真实联调发现」。

> 教训：**Mock 通过 ≠ 真实模型能跑**。Mock 时代测试直接硬编码了
> 正确的 `target_id`，把「模型拿不到基线」这个洞完全遮住了。

### T87 之后的两项内部环境适配（2026-11-18）

> 用户裁决：这是**内部测试环境**，单人管理员是常态。两处调整让 L2 联调能跑通。

1. **注册去掉图形验证码**（AC-11 在本环境不生效）。
   `app/common/captcha.py` 只保留**密码重置验证码**（AC-12）；
   `CaptchaRequired` / `CaptchaInvalid` 错误类一并删除。
   对外发布前要补回的完整清单见 `specs/01-auth/tasks.md` 的 **TOD-01**。
2. **基线审核允许自审**（迁移 `0018` 播种 `allow_baseline_self_approval=True`）。
   原来的「提交者不能审自己的提交」在只有一个管理员账号时是**死锁**。
   开关打开时 `approve_review` / `reject_review` 都放行，
   审计 `after_data.self_approved` 留痕；对外发布前改回 False。
   详见 `specs/04-baseline/tasks.md` 的「04 补记」。
3. **测试隔离真实大模型配置**：`tests/conftest.py` 新增 autouse 夹具，
   用例期间摘掉 `llm_providers` 的默认配置行。
   之前开发库里配了真 MiniMax 后，测试会**真的发网络请求**——
   既违反「任何测试不允许产生真实 socket」，又不确定。
4. **修 9 处「全表查审计」的脆弱断言**：审计查询改成按
   `actor_id` / `project_id` / `target_id` 过滤。
   开发库有了真实数据（手工建的项目、改角色留下的审计）后，
   全表比对必然失败——`git stash` 验证过这些失败在改动前就存在。

### 04 补做完成（用户 2026-11-18 提出，T88–T98 已落地）

- **TOD-03 分点审核**：整包审核 → 逐项勾选通过 / 局部驳回。

  > **已完成（T93–T98）**：`specs/04-baseline/spec-phase4-review.md`。
  > 新增 2 张表（`baseline_review_rounds` / `baseline_review_items`），
  > `structure_json` 不动、结构表不加 `node_status`；
  > 快照只冻结 approved 节点，驳回节点留草稿；
  > 05 清单**排除**被驳回节点（`baseline_index()` 按 approved 集合过滤，
  > **只改读取口径，不动判定逻辑**）；
  > 前端不改 `ProjectBaselineTree.tsx`，改为在快照页新增「分点审核」抽屉。
  > 任务 **T93–T98**（迁移 `0021_review_items`）。
- **TOD-04 从文档推导基线**：spec §2 明确本期不做，06 期 LLM 已通，
  技术上可行但从未实现。跨 03 + 04，建议单独立项。

  > **已完成（T88–T92）**：`specs/04-baseline/spec-phase4-derive.md`。
  > 结构表不动（追溯字段已预留），新增 `baseline_derives` +
  > `baseline_derive_candidates`（候选草稿）；同名冲突绝不覆盖；
  > 同步执行，坏 JSON 整次失败。
  > 任务 **T88–T92**（迁移 `0020_baseline_derive`）。
- **落地顺序已裁决（2026-11-18）**：**先做从文档推导**（T88–T92，迁移 0020），
  再做分点审核（T93–T98，迁移 0021，`down_revision = "0020"`）。
  AC 编号：推导占 AC-122~AC-131，审核占 AC-132~AC-140。
- **验证（2026-11-18）**：后端全量 pytest exit 0；`tests/baselines` **115 passed**；
  e2e 全量 **39 passed**；`npm run build` 通过；开发库与 e2e 库迁移 head 均为
  **`0021`**；零真实网络请求。细节见 `specs/04-baseline/tasks.md`
  「T88–T98 验证记录」。

### T87 已完成（前端系统设置页 + 05 动态模板 + L1 端到端）

> 范围：`AdminSettingsPage`（大模型配置 / 提示词模板两个 Tab）、`/admin/settings`
> 路由与侧边栏菜单、05 模板下拉改为动态拉取、`dev_check.py` 增加 `LLM_SECRET_KEY` 检查。
> **L1 自动化**：真实 `.pdf` / `.docx` 走「上传 → 解析 → 章节落库 → 发起分析 → 结论落库」，
> 模型侧 `httpx.MockTransport` 返回**带 Markdown 围栏的 JSON**，一条用例同时覆盖 AC-119 与 AC-120。
> **L2 真实联调仍待人工执行**：真实 DeepSeek Key 走系统设置页存 `llm_providers`，不写 `.env`。

- 配置响应只出掩码 `sk-****1234`；连通性失败是 **200 + `ok:false`**，前端按业务结果展示，
  不是 502。
- 模板只有正文变化才 `version_no += 1`；只改描述 / 状态不升版本。
- 05 模板下拉**必须滤掉第二遍模板**（同 task_type，靠名字前缀区分），否则第一遍会拿到
  不兼容的 Prompt 格式。
- e2e 造数：大模型配置按 `e2e-llm-` 前缀直删（连带留痕），模板正文在 `finally` 还原。

### 第二期范围（已完成，不可扩大）

- 只做**第二遍 · 全局裁决**：章节引用图 + 2b-1 功能点索引 / 2b-2 按点分治 / 2b-3 一跳图传播。
- **零真实网络请求**：仍只有 `MockProvider`（第二遍默认响应 `unchanged`）。
- 表结构只加三张：`document_chapter_links`（0014）、`incremental_decisions` / `incremental_conflicts`（0015）。

### 第二期红线（已遵守）

1. **不写 `baseline_labels`**——人工裁决只改冲突行，产出段是第三期的事。
2. **不做模板管理 UI / 模板 CRUD**——第二遍模板由迁移播种、只读。
3. **不自动裁决冲突**——冲突只能人工确认 / 驳回。
4. **不引入真实模型供应商**、不做密钥加密与运行日志表。
5. 不许顺手修无关模块——引用抽取代码放 05 包内，没改 03 的解析器。

### 第一期核心 AC（已覆盖，见下方历史任务）

**AC-① 章节局部结论能否正确落库**

- Given 项目有基线快照（含功能 F）+ 生效文档版本（含章节 C）+ Mock 返回固定 JSON（结论指向 F，`label_type='changed'`）
- When 发起分析
- Then `incremental_analyses` 新增一行 `status='succeeded'`
- Then `incremental_conclusions` 新增一行：`chapter_id=C`、`target_type='function'`、`target_id=F`、`label_type='changed'`
- Then 目标不在基线内的结论**被丢弃**并记错误码（不能静默写入脏数据）

**AC-② Prompt 是否从数据库读取并传给 Mock**

- Given `prompt_templates` 表里 `task_type='incremental'` 的模板，其 `system_prompt` / `user_prompt` 是**可识别的固定字符串**
- When 发起分析
- Then **Mock 收到的 `system` 等于该模板的 `system_prompt`**
- Then **Mock 收到的 `user` 以该模板的 `user_prompt` 开头**，且包含章节标题与章节正文
- Then 模板被删除 / `status='disabled'` → 发起分析返回对应错误码，**不产生分析记录**

## 遗留问题（未排期）

> **已识别、已记录，但尚未开题**——**不指定期号**，等用户决定什么时候做。
>
> 与 §6「待办（不属当前冲刺，等用户点头再做）」的区别：§6 装的是**已成条目的
> 待办**（有明确期号归属或已成专项），本区装的是**还没进任何期号的需求**。
> 与「下期规划 / 技术债」的区别：本区**不定期号**。

### AI 推导新增实体的「所属模块」+ 确认锁定

- **现状**：Tab ②（新增实体）的「所属模块」下拉框**支持选择已有模块，也支持手动输入新模块**，
  但**没有 AI 推导**——用户得逐个手动选或手动输入。
- **范围**：**只针对 Tab ②（新增实体）**——主表「实体匹配结果」里的实体是「已有模块下的已有功能」
  （判 `modify` / `depend`），**没有「所属模块」字段**，不在本需求范围。
- **期望**：AI 能从实体名称 / 上下文推导出该新增实体所属的模块名
  （**基线已有模块名或全新模块名**）→ 预填下拉 → 标「AI 推导」→ 用户可改 →
  【采纳并写入基线】时**确认锁定**。
- **设计**：
  - `[MATCH_SEMANTIC]` **顺带返回 `module_name`**（同一次调用，**不额外增加调用次数**）——
    语义补全本来就是每批 1 次调用，多返回一个字段不花钱；
  - 预填下拉 + 「AI 推导」标签（**灰字**，与描述列的「AI 推导」标签同款）；
  - 【采纳并写入基线】时**确认锁定**（`ai_suggested` → `confirmed`）；
  - `PATCH` **拒绝改已确认的模块名**（锁定是**用户意图**，不是可回退的默认值）。
- **需要**：迁移 **`0041`**（`baseline_new_drafts.module_name_source`）+ Prompt 改 +
  `adopt_draft` 确认逻辑 + 前端（预填 / 标签 / 锁定）。
- **登记**：2026-12-16（15.5 期收尾时）。

## 4. 环境与验证现状

| 项              | 值                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 后端全量 pytest | **2972 条**（12.11 期 1768 + 13 期 171 + 14 期 383 + 15 期 **288** + 15.5 期 **173** + 15.6 期 **103** + **16 期 86**）；**16 期收官实跑 tests=2972 / passed=2971 / 1 failure / 0 errors / 0 skipped**（干净库 `aitest_copilot_clean`，**串行**，15m10s；**唯一 1 条失败是登记在册的存量红** `test_ac_185_timeout_kills_the_child_process`——**stash 复核过**：干净树上单跑**仍红** → **非本期引入**；本期对 `app/automation/` 与 `tests/automation/` **零改动**）。增量模块单独 **1425 passed / 0 failed**（`tests/incremental`）。**⚠ 必须串行**：`-n auto` 会 Deadlock（多 worker 压同一库） |
| e2e             | **175 条**（`tests/e2e/` 下 test 函数总数，2026-12-24）；**16 期新增 10 条**（3 个新文件：`test_match_discard_split_ui` 5 + `test_match_module_present_ui` 3 + `test_workspace_layout_ui` 2），一条命令 `.\.venv\Scripts\python.exe scripts\run_e2e.py`（8001/5174 + `aitest_copilot_e2e`）。**16 期收官实跑 171 passed / 4 failed**（815.39s / 13m35s）——**4 条失败全在存量 / flaky 清单内**（`test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui` 2 条登记存量红 + `test_ac_194_link_case_and_run_report_ui` 环境存量 + `test_ac_194_automation_full_flow` 并发 flaky），见 `specs/16-baseline-first-ux-and-derivation/收官总结.md` §7。**⚠ 清场**：`cleanup_e2e_data` 已加 `incremental_match_results` 与 `incremental_match_candidates`（两条都含**孤儿行**删除分支——`FOREIGN_KEY_CHECKS=0` 下 CASCADE 不生效） |
| 前端构建 / Lint | `npm run build`（`web/`）；`npm run lint` **0 errors / 33 warnings**（T244 删掉 10 个旧轨组件后由 36 → 33，**减 3 条**——删掉的组件自带 3 条既有 `react(set-state-in-effect)`；**15 期、15.5 期、15.6 期与 16 期均零新增**）                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| 前后端契约    | `.\.venv\Scripts\python.exe scripts\check_frontend_contract.py` → **20 端点 / 32 组字段**全部一致（15 期是 15 / 23，15.5 期是 19 / 31）。脚本的 `backend_fields` / `frontend_fields` 已支持**继承 / extends**（否则 `MatchEntityDetail` 那对永远报红）。**15.5 期新增的 3 个端点挂在 `/incremental/` 下、不在 `/incremental/analyses/` 下**（项目级而非某一次分析的）——旧的端点族判据要求路径含 `analyses/{X}/`，**前后端都会漏收** → 集合比对「一致」但一个都没查（假绿）；已加独立的 `_MATCH_PROJECT_PATH` 判据                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| 开跑前自检      | `.\.venv\Scripts\python.exe scripts\dev_check.py`（跑 e2e 时加 `--expect-db e2e`）                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| 账号            | `admin` / `Admin12345`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| 迁移 head       | **`0042`**（**16 期 T274 建 `0042`**：匹配模板正文升 V3（契约补 `matched_target_id` / `matched_target_type` + 抽取口径段）+ 推导模板追加命名口径段；零新列零新表；降级还原到 V2；**四库齐平**；06 期 T84 建 `0017`；`0018` 免审核开关；`0019` 第一遍模板修正；04 补期 `0020` 推导 / `0021` 分点审核；07 期 T99 建 `0022` 测试点；08 期 T105 建 `0023` 测试用例；09 期 T111 建 `0024` 自动化三表 + 清除原因枚举修正；10 期 T117 建 `0025` 流程基线四表 + 模板 CHECK 扩枚举；12 期 T129 建 `0026` 引用图 `source` 扩 `'ai'`、T130 建 `0027` 模板与留痕 `task_type` 扩枚举 + 播种「章节引用图·AI 引用分析」模板；12.5 期 T137 建 `0028` 引用图加 `status` 与 `rationale` 两列 + `ck_chlinks_status`；12.7 期 T151 建 `0029` 基线四表各加三列（`ui_elements` / `constraints` / `expected_results`）、`0030` 推导模板输出契约升级 + `version_no` +1；12.10 期 T181.5 建 `0031` 增量分析 `status` 扩 `'partial'`（单章容错）；12.11 期 T184 建 `0032` `llm_providers` 加 `disable_thinking`（TINYINT NOT NULL DEFAULT 0）与 `max_tokens`（INT UNSIGNED NULL）两列；13 期 T188 建 `0033` `baseline_new_drafts` 草稿表（23 列 / 4 CHECK / 4 索引）、T193 建 `0034` `incremental_conclusions.status`（active/archived）+ 唯一键扩为五列；14 期 T212 建 `0035` 引用图三态 `status` + 五个 `updated_*` / `voided_*` 列 + 删两个唯一键改普通索引、T216 建 `0036` 图快照两表 + 三个绑定列；15 期 T230 建 `0037` 匹配结果表 `incremental_match_results`（17 列 / 4 CHECK / 2 FK，唯一键 `(analysis_id, entity_type, entity_name, status)`）+ `incremental_analyses.root_chapter_ids`（JSON）+ 扩 `llm_run_logs.task_type` CHECK 加 `'incremental_match'` + 播种匹配模板「增量分析·匹配助手·防呆」（upsert，可重复执行）；**15.5 期 T253 建 `0038` 匹配结果表加 `context_text`（JSON 信封，MEDIUMTEXT）、T253 建 `0039` `baseline_new_drafts.source_match_result_id`、T255 建 `0040` 匹配模板 `version_no` 1 → 2（Prompt 加【实体抽取口径】段）；15.6 期 T265.1 建 `0041`（一条吃三组：新表 `incremental_match_candidates` + `incremental_match_results` 加 `hop_confidence` / `hit_line_index` 并 `MODIFY context_text` 注释 + `baseline_new_drafts` 加 `module_name_source` + 播种语义补全模板 `增量分析·语义补全·防呆`）+ `uk_imatchresults_unique` 加 `id` 列**） |
| 项目详情 Tab    | **8 个**（概览 / 文档 / 基线管理 / **增量分析** / 测试点 / 测试用例 / 自动化执行 / 成员）——**15 期 T244 旧轨退役后**：旧轨的「增量分析」Tab 已下线，**新链路沿用同名「增量分析」**成为唯一入口（顶层 Tab 名从「精准比对」**回归原名**，见 tasks.md §6 偏差 #57；页面内标题保留「增量分析 · 精准比对」）；**「基线管理」内含二级子菜单**（「功能基线」/「流程基线」），**「成员」内含二级子菜单**（「成员列表」/「加入申请」）；「版本快照」并入「文档」Tab 内的卡片                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| 流程基线数据    | 四张表 `process_baselines` / `process_baseline_steps` / `process_baseline_links` / `process_baseline_revisions`；**开发库当前均为 0 行**（本期只做能力落地，没往开发库塞业务数据；数据由用户自己建）                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| 截图目录        | 仓库根 `.screenshots/`（`E2E_SCREENSHOT_DIR` 可覆盖）                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| 运行时依赖      | `pdfplumber>=0.11`（T84-PDF 新增）；`cryptography>=43`（T84 新增）、`httpx>=0.28`（T84 从 dev 移入）；**`openpyxl>=3.1`（08 期新增，仅用于 Excel 导出）**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| 环境变量        | **新增必填 `LLM_SECRET_KEY`**（已写入本地 `.env`，随机生成，不入库；`.env.example` 有说明）                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| 新增脚本        | `scripts/check_migration_roundtrip.py`（09 期：两库迁移往返 + 枚举逐字节还原断言）、`scripts/check_process_baseline_roundtrip.py`（10 期：两库 `0025 ↔ 0024` 往返 + 四张表与模板 CHECK 还原断言）、`scripts/check_migrations.py`（14 期 T212 基建：迁移文件 **AST 静态检查**，查方言类型误用 / `alter_column` 缺 `existing_type` / 缺中文注释 / CHECK 不配对）、`scripts/backfill_graph_snapshots.py`（14 期 T217：存量基线图快照**幂等回填**，支持 `--dry-run` 预演）、`scripts/check_migration.py`（14 期：按列 / 索引 / 表精确匹配结构，查迁移漂移）、`scripts/check_frontend_contract.py`（**15.5 期 T258 扩到 19 端点 / 31 组字段**；已支持继承 / extends）                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |

### ⚠️ 已知的坑（别重复踩）

1. **`pytest -n 4` 下 `tests/projects/` 有既有 flaky**（与新改动无关）：
   `test_available_returns_all_unjoined_projects`、`test_ac_36_add_member`
   会偶发失败——根因是断言只按 `action` 过滤 AuditLog、未按项目隔离，并行 worker 撞车。
   **对照验证过**：回到改动前提交连跑 3 次同样失败；串行跑全绿、单跑这 2 条全绿。
   → **判定回归时用串行跑**，或先确认失败是否属于这 2 条。
2. **MySQL DDL 隐式提交**会破坏 pytest 夹具的外层事务。
   测试里造表必须用**独立引擎**（如内存 SQLite + `StaticPool` + `check_same_thread=False`），
   不能在夹具事务内 `CREATE TABLE`。
3. **子进程 pytest 会捡到平台自己的 `pyproject.toml`**（09 期 T113 实测踩到）：
   `AUTOMATION_ROOT` 默认在仓库内，pytest 从工作目录**向上**找配置文件，
   于是继承平台的 `addopts = "-q -m 'not e2e'"`——
   `-m 'not e2e'` 会**静默 deselect** 资产里标了 `e2e` 的用例，
   `-q` 叠成 `-qq` 会让**统计行整个消失**（`-qq` 只输出进度点）。
   执行器已做配置隔离（见 §5.13），但**自己写子进程 pytest 调用时也要注意**。
4. **Windows 上不能用 `os.kill(pid, 0)` 查进程是否存活**——它会真的去终止进程。
   正确做法：`ctypes` 调 `OpenProcess` + `GetExitCodeProcess`，
   返回码 `259`（`STILL_ACTIVE`）才算活着。
5. **全量 pytest 不能用 `-o addopts=`**（09 期 T114 踩到）：
   平台 `addopts` 里含 `-m 'not e2e'`，覆盖掉它会把 51 条 e2e 一起收进来
   → 它们要连 8001 端口 → 51 个 error。
   **要看用例数用 `-m "not e2e"`**，别动 `addopts`。
6. **antd 两层 `Tabs` 都用 `role="tab"`**（10 期 T122 实测踩到，11 期 T124 复核）：
   「基线管理」内引入了二级子菜单之后，进了这个 Tab
   `page.get_by_role("tab")` 会数到 **10**（顶层 8 + 内层 2）。
   **「顶层仍是 8 个 Tab」这条断言要限定顶层 tablist**：
   `page.get_by_role("tablist").first.get_by_role("tab")`。
   **11 期实测纠正**：只有**当前激活**的顶层 Tab 的内层子 Tab 会被计入——
   已离开的顶层 Tab 面板是 `display:none`（`removeOnLeave` 默认 false，
   DOM 保留但不可见），而 Playwright 默认 `include_hidden=False` 不计入隐藏元素。
   所以裸计数是 **8 + 2 = 10**，**不是 12**。
7. **antd v6 的 Select 值不在 `.ant-select-selection-item` 里**（10 期 T122 踩到）：
   v6 换成了 `.ant-select-content-has-value`（单选）/ `.ant-select-content`（多选）。
   断言「下拉已有值」要用新的类名，否则数到 0 条。
8. **antd Drawer 关闭后内容不销毁**（10 期 T122 踩到）：
   `destroyOnHidden` 没开时 DOM 里还在，只是隐藏——
   断言「抽屉关掉了」要用 `to_be_hidden()`，**不是** `to_have_count(0)`。
9. **Playwright 的 `get_by_role(name=)` 默认是「子串匹配」**（11 期 T124 实测踩到）：
   `exact=False` → 属性选择器带 `i` 标志（`playwright/_impl/isomorphic/string_utils.py`）。
   「成员」Tab 与它内层的「成员列表」子 Tab **名字互相包含** →
   裸 `get_by_role("tab", name="成员")` 在**「成员」Tab 正激活时**会命中 2 个 →
   **strict mode violation**。
   写顶层 Tab 的定位**统一加 `exact=True`**；内层子 Tab **用 `data-testid` 定位**
   （如 `project-members-subtab-applications`），别用 `role="tab"` 名字。
   补充：内层子 Tab 是**懒渲染**的（antd `Tabs` 的 `forceRender` 默认 undefined，
   未激活的面板不进 DOM），所以「第一次点开某顶层 Tab」时裸写法是安全的——
   但**依赖这个「恰好安全」很脆**，用例顺序一变就会撞。
10. **antd v6 的抽屉没有 `.ant-drawer-content`**（12 期 T136 实测踩到）：
    v6 换成了 `.ant-drawer-section`（面板，含 header + body）与
    `.ant-drawer-body`（内容区）；`.ant-drawer-extra` 是标题栏**右侧块**——
    「右上角按钮」就挂在这里（可用来断言位置）。
    用 v5 的 `.ant-drawer-content` 定位会**一直等到超时**。
11. **抽屉的遮罩会盖住 Modal 的关闭按钮**（12 期 T136 实测踩到，12.5 期后已从根上修）：
    版本历史弹窗（Modal）打开后再开抽屉，抽屉遮罩的 z-index 更高 →
    点 `.ant-modal-close` 被拦下超时；反过来抽屉本身是**压在 Modal 下面**的，
    用户看到的是「弹窗还浮在引用图上，得先手动关掉」。
    **修法**（2026-11-28）：点「引用图」时直接 `setVersionDoc(null)` 收起版本历史弹窗，
    不再靠「不要关弹窗、只截 `.ant-drawer-section`」绕过去。
12. **并发下 `MockProvider.queue` 的消费顺序不确定**（12 期 T131 实测踩到）：
    阶段一是 `ThreadPoolExecutor` 并发调模型，队列消费顺序随机 →
    断言「哪块拿到哪个响应」会随机挂。
    **按 Prompt 内容分派**（阶段一含「## 本批章节」、阶段二含「## 全局章节目录」）
    而不是靠队列顺序。
13. **异步加载的 Select 在数据到达前点开会「闪一下就关」**（2026-11-28 修 `test_ac_214` flaky 时定位）：
    弹窗/抽屉一打开就异步请求 options，此时 `options` 是 `[]`。在这个窗口里点开下拉，
    数据到达后 `options` 由空变有值，**antd Select 重渲染会把下拉关掉**——
    用户看到「点一下闪一下就没了，得再点一次」；e2e 上则是**等 30s 超时**
    （可见的 `.ant-select-dropdown` 再也不出现，`.ant-select-item-option` 明明在 DOM 里）。
    **修法**：加载期间给 Select 加 `loading` + `disabled`，把「可点但数据未就绪」的窗口关掉；
    e2e 侧再补条件等待（`not_to_have_class(re.compile("ant-select-disabled"))`）双保险。
    **同类风险已一并修**（2026-11-28）：`ProcessBaselineDrawer` 的「关联功能」多选下拉
    同一根因（打开抽屉才异步拉目标列表），已给 `ProcessLinkSelect` 加 `loading` / `disabled`
    并在抽屉里维护 `loadingTargets`，重新打开时先清空再拉取（避免短暂显示上次的目标）。
    `test_ac_213` 也从「靠时序侥幸」改成显式等待——它此前只是被填表耗时掩盖，
    补全量 e2e 时才暴露：文档下拉的等待当初只加在了 `test_t123_closing_ui.py`。
14. **别让两种 id 空间共用一个 state**（15 期 T242 实测踩到）：
    左树的「分析根勾选」（**章节 id**）与主表的「待固化行勾选」（**结果行 id**）共用 `checkedIds`，
    导致【应用变更】**恒为 0 条**（过滤永远匹配不上）、且勾主表会冲掉左树勾选。
    **T239~T241 只验展示、从未点过【应用变更】**——「能看见」与「能用」是两件事，**闭环类功能必须点到底**。
15. **`FOREIGN_KEY_CHECKS=0` 下 CASCADE 不生效**（15 期 T242 实测踩到，**第三次同坑**）：
    e2e 库里躺着 **59 行孤儿匹配结果行**（分析记录早被删）。清理清单只按「项目」删，
    **孤儿永远清不掉**——清场核对的「计数为 0」永远达不到。
    故删除语句要加 `OR analysis_id NOT IN (SELECT id FROM incremental_analyses)` 分支。
    （13 期草稿表、14 期图快照边是前两次。）
16. **antd Select 的回填会关掉刚打开的下拉**（15 期 T242 实测踩到，与坑 13 同源但场景不同）：
    模板下拉**异步加载**后回填 `form.setFieldValue` → Select 重渲染 → **刚打开的下拉被关掉**。
    修法：**先等「已选中的值可见」（= 回填完成），再点开下拉**。
    注意 antd v6 的值**不在** `.ant-select-selection-item` 里（见坑 7），要用 `to_contain_text` 判。
17. **rc-tree 的勾选处理挂在标题容器上**（15 期 T239 实测踩到）：
    点标题里的**任何元素**（含只读的类别角标）都会冒泡到容器把复选框切掉（实测 6 → 4）。
    修法：角标上 `stopPropagation`（**只挡角标，不挡标题**——点标题 = 单选是另一个手势）。
    **且 rc-tree 无法给复选框单独挂 testid**——勾选态只在节点根的 `aria-checked` 上，
    要定位就得在 treeData 节点挂 `data-testid`（rc-tree 会透传到节点根）。
18. **「全选」是切换语义，不是置位语义**（15 期 T242 实测踩到）：
    antd 树里点【全选】在「已全选」时是**全不选**。测「全选」要从**确定态**出发
    （先【清空】再【全选】），否则测出来的是「全不选」。
    **更要紧的是**：前置状态为 0 时，「勾选数不变」会变成 **0 → 0 的假断言**——
    断言前必须确认起点**非零**。
19. **删组件会带出一串「级联孤儿」**（15 期 T244 实测踩到）：
    删掉旧轨 5 个主组件后，`IncrementalSecondPass` / `IncrementalApply` /
    `NewDraftPanel` / `ChapterPicker` 这 4 个文件**全部变成零 import 的死代码**
    （它们只被删掉的组件引用）。**只删「产出清单里列的文件」会留下 4 个孤儿**。
    退役类任务必须**先算依赖闭包**再定产出清单。
20. **退役前必须逐条核对「功能无丢失」**（15 期 T244 实测踩到）：
    旧草稿面板有「编辑 / 采纳 / **丢弃**」三个动作，新链路 Tab ② 只有「编辑 / 采纳」——
    直接删掉旧面板就是**丢弃能力丢失**（误判的新增实体无法标为已跳过，
    草稿永远挂在待处理队列里）。**「入口在不在」不等于「能力在不在」**：
    退役类任务要按**动作**逐条对照，不能按「页面 / 面板」对照。
21. **孤儿 API 函数不会自己报错**（15 期 T244 实测踩到）：
    删组件后 `web/src/api/index.ts` 里有一批**零消费方**的函数
    （`createIncrementalAnalysis` / `runIncrementalSecondPass` / `runIncrementalApply` /
    `fetchIncrementalImpact` / `reviewImpactEntities` / `skipNewDraft` 等）——
    TypeScript **不会**报「未使用」（它们是 `export`），
    `npm run build` 与 `npm run lint` **全绿**。**死代码清理必须自己 grep**。
22. **双轨制过渡期的新 Tab 名，起错了就该改回来**（15 期 T244 实测踩到）：
    15 期 T239.3 实现新链路时，把顶层 Tab 起名「精准比对」（起因是 spec 反复用
    「基线精准比对」这个术语）——**规格里从来没定过这个 Tab 名**。
    双轨制（旧「增量分析」+ 新「精准比对」并存）本来只是**过渡期的技术手段**
    （让旧 e2e 不破、能回滚），过渡期结束、新链路成为**唯一入口**后，
    入口名**必须回归「增量分析」**——用户找的入口名字不该因为一次重构就变了。
    **教训**：**过渡期产物（临时 Tab 名 / 临时端点 / 临时参数）要在过渡期结束
    时逐个清点**——本例是「双轨制的两个 Tab 各自叫什么」没人清点过，
    直到旧轨退役时才发现入口名对不上。**改名时连带要改判据**：
    T244 写的「旧『增量分析』Tab **不存在**」断言在改名后**语义反了**
    （「增量分析」此时正是唯一入口），必须一并翻转成「存在且只有 1 个」。
23. **跑 e2e 前千万别在 shell 里导出 `DB_DSN=..._e2e`**（15 期 T244 实测踩到，**真删过库**）：
    `tests/conftest.py::_purge_residual_test_data` 是**会话级 autouse 夹具**，
    它会把库名带 `_test / _e2e / _clean` 标记的库**除种子表外全部业务表 DELETE 干净**
    （含 `users`），因为 `pytest` 子进程**继承 shell 环境变量**。
    正确跑法：**只设** `DB_DSN` 给 uvicorn 时用 `run_e2e.py` 自己算的 DSN——
    即**不要在 shell 里 export `DB_DSN`**（`run_e2e.py` 内部会把开发 DSN 的库名
    换成 `_e2e` 只传给后端进程，pytest 进程的 `DB_DSN` 仍指向开发库 → 清理被守卫挡住）。
    若已经导出，e2e 库的 admin 会被清空，表现为**所有 e2e 用例 401
    `INVALID_CREDENTIALS`**；恢复方式：往 e2e 库 `users` 表补一行
    `admin / hash(Admin12345) / global_role=system_admin / status=active`。
    **判定特征**：`dev_check.py` 报「登录 admin 失败（HTTP 401），无法判定连的是哪个库」。
    **已加固（2026-12-13）**：`tests/conftest.py` 新增 `_is_e2e_session`，
    前台会话（`-m e2e` 或带 `--base-url`）**整体跳过**会话级清理，
    即使误 export 了 `DB_DSN` 指向 e2e 库也不会再删 `users`。

## 5. 04 收尾完成情况（2026-11-17）

- [x] 把 `D:\aitest_copilot` 下的 17 个未推送提交 push 到远端（`db0b09b..683cfed`）
- [x] 补齐 04 的"快照引用保护扩展"——引用检查拆成**来源解析器**架构
  （`app/baselines/references.py`），标签引用与增量分析引用各一个解析器；
  增量分析解析器探测表是否存在，05 落地后**自动生效，04 无需再改**
- [x] 跑通测试 `pytest -k ac_04_cleanup`（11 passed）

**验证结果**：`pytest -k ac_04_cleanup` 11 passed；全量 484 passed；e2e 29 passed；构建通过。

**提交**：`1539646` / `0f06583` / `4ab12fe` / `9d3a885`，已推送到 `origin/main`。

## 5.1 05 收尾完成情况（2026-11-17）

### 第一期（T68~T70）· 第一遍 · 章节局部比对

- [x] 三张表 + 迁移 `0013_incremental`；`app/llm/` 抽象与 `MockProvider`
- [x] `engine.py` 第一遍 + `service.py` + `router.py` + 错误码 + 审计
- [x] 项目详情页第 7 个 Tab「增量分析」+ API 分节 + 错误码映射

**验证结果**：后端全量 516 passed；e2e 31 passed（新增 2 条）；构建通过。

### 第二期（T71~T78）· 第二遍 · 全局裁决

- [x] T71 章节引用图：迁移 `0014` + `links.py` 规则抽取 + `links_router.py` 三接口
- [x] T72 第二遍表结构：迁移 `0015`（`incremental_decisions` / `incremental_conflicts`
  + `analyses` 第二遍列）+ 第二遍模板种子
- [x] T73 2b-1 功能点索引 + 2b-2 按点分治（含证据一致性判定与 Mock 第二遍默认响应）
- [x] T74 2b-3 一跳图传播（`possible_impact` 只进人工队列）
- [x] T75 第二遍服务与四个接口（触发 / 裁决列表 / 冲突列表）
- [x] T76 人工裁决接口（确认 / 驳回，**不写 `baseline_labels`**）
- [x] T77 前端：第二遍区块 + 引用图抽屉 + 3 条 e2e
- [x] T78 收尾：全量 pytest 串行 + e2e 全量 + `dev_check` + build + 文档回填

**验证结果**：后端全量 **589 passed**（T70 后 516 + 新增 73）；e2e **34 passed**
（新增 3 条）；`npm run build` 通过；两个库迁移 head 均在 `0015`；
截图 `.screenshots/T77/`（5 张）。

**提交**：`2dd6161` / `41a4cf4`（T71）、`c51d2e6`（T72）、`478f429`（T73）、
`c51d7d1`（T74）、`d015b7f`（T75）、`8b1cc3f`（T76）、`a7d93a5`（T77）。

### 第三期（T79~T83）· 产出段

- [x] T79 产出段模型与迁移：`0016`（`incremental_labels` 映射表 + `analyses` 的 `apply_*` 列，
  唯一键 `(analysis_id, baseline_label_id)`，标签类型只收 `changed` / `affected`）
- [x] T80 产出引擎：`app/incremental/apply.py`（收集规则 / 复用或新建 submitted 快照 /
  写标签 + 映射 / 重跑逻辑清除），标签行只置 `cleared`、绝不物理删除
- [x] T81 产出服务与接口：`run_apply`（固定校验顺序 + 逻辑清除 + 落标签 + 审计）、
  `list_applied_labels`（历史行可查 + `revoked` 派生）、两个路由与 3 个错误码；审计覆盖补 1 条
- [x] T82 前端：`IncrementalApply.tsx`（状态 / 触发 / 产出标签表 / 撤销提示）挂进分析详情抽屉，
  `api/index.ts` 补两接口与类型、`client.ts` 补 3 个错误码中文
- [x] T83 收尾：后端全量 **626 passed**、e2e **36 passed**、构建通过、自检通过；
  `验证约定.md` §5.6 与本文件计数回填，第三期收尾完成

**T79 验证结果**：定向 15 passed；后端全量 **604 passed**（串行）；
`alembic downgrade 0015 → upgrade head` 往返通过；两个库迁移 head 均在 `0016`。

**T80 验证结果**：`tests/incremental/test_apply_engine.py` 11 passed；
后端全量 **615 passed**（串行）。未改 `app/baselines/` 任何代码，未物理删除标签行。

**T81 验证结果**：`tests/incremental/test_apply_flow.py` 10 passed，
审计覆盖清单新增 `incremental.apply.run` 1 条；后端全量 **626 passed**（串行）。

**T82 验证结果**：`npm run build` 通过；e2e 全量 **36 passed**
（新增 `test_incremental_apply_ui.py` 2 条）；截图 `.screenshots/T82/`（3 张）。

**T83 验证结果**：后端全量 **626 passed**（串行，exit 0）；e2e 全量 **36 passed**；
`npm run build` 通过；`run_e2e.py` 内联的 `dev_check --expect-db e2e` 通过；
两个库迁移 head 均在 `0016`；AC-104 复核通过（全链路只有 `MockProvider`，零真实网络请求）。

## 5.2 06 期 · T84-PDF 完成情况（2026-11-17）

**做了什么**：03 模块支持 PDF 上传（`pdfplumber` 运行时依赖）。

- [x] `app/documents/pdf.py`（新增）：逐页取**字符** → 按 top ±2pt 聚行 →
  横向间隙切列（表格还原成 `a | b`）→ 字号分档 + 编号正则判标题。
- [x] `app/documents/parser.py`：`SUPPORTED_SUFFIXES` 加 `.pdf`，
  新增 `_parse_pdf`（复用 `_TreeBuilder`，章节树与 md/docx 同构）。
- [x] `pyproject.toml`：`pdfplumber>=0.11` 进运行时依赖。
- [x] 前端：`accept` 加 `.pdf`、提示文案加 `.pdf`、`UNSUPPORTED_DOC_TYPE` 文案改。
- [x] 3 处既有测试期望值改：`test_parser.py`（PDF 不再是不支持类型，
  改用 `.xlsx`）、`test_upload.py`（PDF 上传成功 + 损坏 PDF 报错）、
  `test_documents_ui.py`（PDF 从「被拒」改成「上传成功」）。
- [x] 新增 `tests/documents/test_pdf_parser.py`（8 条）+ 上传侧 2 条。
- [x] `.env` 补 `LLM_SECRET_KEY`（随机生成），`.env.example` 补说明；
  `.gitignore` 补注释并确认 `测试用的需求文档_不提交git/` 命中。

**验证结果**：后端全量 **636 passed**（串行，exit 0）；e2e 全量 **37 passed**；
`npm run build` 通过；迁移 head 仍在 `0016`（本期不动迁移）。

**实现要点**：

- **为什么用 `pdfplumber` 而不是 `pypdf`**：实测样本 PDF（8 页、2508 字、文本型），
  `pdfplumber` 能拿到**字号**（`extract_words(extra_attrs=['size'])`）并还原表格；
  `pypdf` 拿不到字号，PDF 就只能走「整文输入 + LLM 拆解」，复杂度与成本都上一个台阶。
- **用字符而不是 `extract_words`**：`extract_words` 按空格切词，会**丢掉 PDF 里真实的
  空格字符**——`APP Application` 会粘成 `APPApplication`，中英混排的需求文档里
  这明显降低可读性。改用 `page.chars` 逐字符重建。
- **标题判据是两条硬条件**：
  ① 字号 > 正文字号（+0.6pt 缓冲）**且**命中编号正则；
  ② 或 **加粗** **且**命中多级编号（有些文档的小节标题字号与正文相同，
  只靠加粗区分，样本 PDF 的 `6.1WEB攻击防御手段` 就是这种）。
  两条都要求命中编号正则——否则正文里的 `1. 防止SQL注入` 列表项会被误判成标题。
- **编号正则刻意不匹配单级编号**（`1` / `2`）：`1. ` 是列表项的写法，
  点后不是数字；`\d+(\.\d+)+` 只匹配 `1.1` / `2.4.2` 这类多级编号。
  结尾用 `(?!\d)` 而不是 `\b`——`6.1WEB` 的数字与字母之间没有词边界。
- **正文字号取非加粗行的众数**：标题行可能比正文行还多（目录页、短文档），
  那时全量众数会被标题字号占据，导致「没有标题档」。
- **表格不单独识别**：PDF 里表格的绝对坐标与正文行不在同一条「行」序列里，
  单独跑 `find_tables()` 会与正文流**重复**（表格内容出现在章节里两次）。
  改为在行内按横向间隙切列（正文实测间隙 ≤ 6pt，表格列间隙 ≥ 20pt，取 10pt）。
- **扫描件降级**：提取不到任何文字 → 整文单章「全文」，**不报错**
  （与「txt 无标题整文单章」同一口径）。OCR 明确留到后续期。

## 5.3 06 期 · T84 完成情况（2026-11-18）

**做了什么**：真实大模型接入的**模型侧底座**（不含接口、不含前端）。

- [x] `app/models/llm.py`（新增）：`LLMProviderConfig`（`llm_providers`）+
  `LLMRunLog`（`llm_run_logs`），字段 / 索引 / CheckConstraint 对齐 spec §4。
- [x] `migrations/versions/0017_llm_providers.py`（新增）：`down_revision="0016"`，
  两表按序建、downgrade 反序直接删表、**无种子数据**。
- [x] `app/llm/crypto.py`（新增）：`encrypt` / `decrypt` / `mask`，
  Fernet 密钥由 `sha256(llm_secret_key)` 派生。
- [x] `app/llm/openai_compat.py`（新增）：`OpenAICompatProvider`
  （`transport` 可注入 → 测试零真实 socket）。
- [x] `app/llm/json_utils.py`（新增）：`parse_llm_json` 容错解析。
- [x] `app/llm/provider.py`：工厂改造成查库降级（无配置 → Mock 单例）。
- [x] `app/incremental/engine.py` + `second_pass.py`：**两处** `json.loads`
  换成 `parse_llm_json`，判定逻辑零改动。
- [x] `app/common/config.py`：`Settings.llm_secret_key` **必填**；
  `.env` / `.env.example` 同步。
- [x] `app/common/errors.py`：新增 7 个错误码类。
- [x] `pyproject.toml`：`cryptography>=43` 进运行时；`httpx>=0.28` 从 dev 移入运行时。
- [x] `tests/llm/`（新增 5 个文件）+ `tests/incremental/test_llm_json_fallback.py`：
  新增 **96 条**用例，全部用 `httpx.MockTransport`，**零真实 socket**。

**验证结果**：后端全量 **732 passed**（串行，exit 0）；e2e 全量 **37 passed**；
`npm run build` 通过；`dev_check.py` 通过；两个库迁移 head 均在 `0017`；
`alembic downgrade 0016 → upgrade head` 往返通过；`llm_providers` 表为空时
（= 断网降级 Mock 场景）全量仍全绿。

**实现要点**：

- **为什么「先降级、后接真」不是妥协而是安全阀**：没有配置、用户没配就发分析，
  平台仍然能跑（和今天一模一样），不会因为新功能把 05 打挂。
  `get_provider` 每次都查库（单表 + 唯一索引，查询成本可忽略），
  换来「管理员改完配置立即生效」，不用处理缓存一致性。
- **解密失败不降级，抛 `LLMConfigInvalid`（500）**：配置坏了必须让人知道，
  否则线上会用 Mock 跑出一堆空结论却没人发现。
- **唯一默认用「生成列 + 唯一索引」在库层兜底**：
  `default_key` 是 `STORED` 生成列 `IF(is_default=1, 1, NULL)`，
  唯一索引 `uk_llmprov_default` 挂在它上面。
  MySQL 唯一索引允许多个 NULL，所以非默认行不占位。
- **⚠️ 切换默认必须「先清后置」**：生成列是**即时计算**的——
  把新行 `is_default` 置 1 的那一刻它的 `default_key` 立刻落成 1，
  而老默认行还没清、`default_key` 还是 1 → 唯一索引当场报错。
  **反过来做（先置后清）必炸**，T85 的服务层要按这个顺序写。
- **Fernet 密钥由 `sha256(llm_secret_key)` 派生**：
  `base64.urlsafe_b64encode(sha256(secret).digest())`，
  任意长度的字符串都能当主密钥，用户不必手工生成 32 字节。
  换掉主密钥 = 库里已存的密文全部解不开。
- **`decrypt` 的错误消息是固定的**：Fernet 的原始异常里可能带密文片段，
  直接透出去等于把密文写进了日志。
- **`parse_llm_json` 只做三件事，不做「智能修复」**：
  剥围栏 → 取 `{` 到 `}` 区间兜底 → 失败就报错。
  **补引号 / 截断补全 / JSON5 容错一律不做**——那些会掩盖模型输出的真实问题，
  让「模型返回了坏 JSON」变成「平台悄悄改对了」，排查时更难定位。
  围栏与前置说明是**格式噪声**，去掉它是还原原文；补引号是**猜测**。
- **异常收敛成 6 类**：超时 / 连接失败 / 其他 HTTPError / 401-403 / 其他非 2xx /
  响应结构不符，全部 → `LLMCallFailed`（502 `LLM_CALL_FAILED`），
  消息给可读原因但**永远不带 API Key**。
- **不传 `temperature` / `max_tokens`**：不同供应商默认值差异大，
  传固定值反而制造行为不一致。
- **`test_ac_84_no_real_network_code` 改写而非删除**（用户 2026-11-18 裁决）：
  06 期引入了真实供应商，「代码里不出现 httpx 字样」的前提已不成立。
  改成两条可执行断言——① `OpenAICompatProvider` 必须支持 `transport` 注入；
  ② `app/` 下除它之外零真实网络客户端。另加一条
  `test_ac_84_tests_never_use_real_socket`：测试目录里不许出现
  `requests` / `urlopen` / `aiohttp` / `socket.socket`。
  **守卫意图（断网可跑）保住了，用例一条没删。**

## 5.4 06 期 · T85 + T86 完成情况（2026-11-18）

**做了什么**：配置管理接口 + 模板管理接口 + 05 运行留痕。

- [x] `app/llm_admin/`（新增包）：`__init__.py` / `schemas.py` /
  `provider_service.py` / `template_service.py` / `router.py`。
- [x] 三个路由（`app/main.py` 注册）：
  `/api/admin/llm-providers`（`require_system_admin`）、
  `/api/admin/prompt-templates`（`require_system_admin`）、
  `/api/prompt-templates`（只读，`current_user`）。
- [x] `app/llm/run_log.py`（新增）：运行留痕的统一写入口。
- [x] `app/incremental/service.py`：第一遍与第二遍各接一处留痕
  （**纯增量 +90 / -0，判定逻辑零改动**）。
- [x] `app/llm/openai_compat.py`：加 `provider_name` / `provider_id`
  快照——留痕要记「用的哪条配置」，不是「用的哪个类型」。
- [x] `tests/common/test_audit_coverage.py` 的 `SCENARIOS` 补 3 条：
  `llm.provider.create` / `llm.provider.update` / `prompt_template.update`。
- [x] 新增 `tests/llm/test_provider_api.py`（31 条）/
  `test_template_api.py`（27 条）/ `test_readonly_templates.py`（8 条）/
  `test_run_logs.py`（11 条），共 **77 条**。

**验证结果**：后端全量 **812 passed**（基线 732 + 80）；
e2e 全量 **37 passed**（零回归）；`npm run build` 通过。

**实现要点**：

- **响应里只有掩码**：只有 `api_key_masked`（`sk-****1234`），
  **没有 `api_key`、没有 `api_key_ciphertext`**。
  掩码靠「解密 → `mask()`」还原前缀，所以主密钥换掉时退化成
  `****{last4}`——宁可少给几个字符，也不让整个列表挂掉。
- **默认互斥严格「先清后置」**（T84 排的雷）：
  `_clear_other_defaults()` 逐行改 `is_default`（**不用批量 UPDATE**——
  批量更新绕过 ORM 脏检查，内存里的对象会留着旧值，
  后面 flush 可能把刚清掉的老默认行又立起来），
  flush 之后再把目标行置 1。
- **连通性测试失败返回 200 + `ok=false`**，不抛 502——
  它不是业务异常，是「这个配置连不通」的正常反馈，
  前端要在表单里内联展示。成功与失败**都**写一条
  `llm_run_logs(task_type='provider_test')`。
- **失败消息只取 `LLMCallFailed.message`**：其它异常只取**类型名**，
  不取 `str(exc)`——原始异常里可能带 URL、请求头等敏感片段。
- **模板版本自增只看正文**：`system_prompt` / `user_prompt` 变了才
  `version_no += 1`；只改 `description` / `status` **不**升版本
  （升了「模板版本」就失去「内容变了」的标记意义）。
  `task_type` **不在入参里**——改了等于换了个模板的身份，历史分析对不上。
- **运行留痕的调用次数是「本次任务」的**：`provider.calls` 是累计的，
  所以**跑前记基线、跑完相减**。直接取 `len(calls)` 会把历史调用算进来。
- **留痕表里根本没有 Prompt / token 列**——不是靠代码自觉，是表结构保证。
- **连通性测试的 transport 走依赖注入**（`provider_transport`）：
  生产是 `None`（真实网络），测试注入 `httpx.MockTransport`，
  **零真实 socket**。
- **校验一律在服务层做**：pydantic 校验失败会变成 422，
  而 spec 要求 400 `LLM_PROVIDER_INVALID` / `PROMPT_TEMPLATE_INVALID`
  （与 01–05 的既有口径一致）。

## 5.5 07 期 · T99 完成情况（2026-11-19）

**做完了什么**：测试点分析的**两张新表 + 迁移 `0022` + 播种模板 + 留痕枚举扩充 + 9 个错误码**。
**零业务逻辑**——本期只落结构，不碰任何判定。

- [x] `app/models/test_point.py`（新增）：`TestPointAnalysis`（`test_point_analyses`）+
  `TestPoint`（`test_points`），字段 / 索引 / 4 个 CHECK 对齐 spec §4；
  注册到 `app/models/__init__.py`。
- [x] `migrations/versions/0022_test_points.py`：`down_revision="0021"`，
  两表按外键顺序建、`downgrade` 反序直接删表。
- [x] `llm_run_logs.task_type` 的 CHECK 扩 `'test_point'`。
- [x] 播种 `task_type='test_point'` 模板（`[TEST_POINT_SYSTEM]` / `[TEST_POINT_USER]`）。
- [x] `app/common/errors.py`：9 个错误类 + `__all__`。
- [x] `tests/test_points/test_models.py`：12 条。

**验证结果**：后端全量 **876 passed**（串行，exit 0）；e2e 全量 **40 passed**（零回归）；
`npm run build` 通过；`dev_check.py` 通过；两个库迁移 head 均在 **`0022`**；
`0022 → 0021 → 0022` 往返干净（两库都跑）。

**实现要点**：

- **测试点不建唯一键**：同名测试点是合法的（不同功能的同名测试点，
  比如两个功能都要验「连续失败 5 次锁定」）。只靠 `idx_tpoints_target` 检索。
- **生成记录与测试点分两张表**：生成任务是一次性的、可能失败；测试点是产出物，
  有独立的评审生命周期，还可能被下游（08 期）引用。
  结构与 05 的 `analyses` / `conclusions` 一致。
- **`target_name` / `chapter_title` 落库快照**：目标或章节后来改名、被删，
  历史测试点仍然对得上原文。
- **MySQL 的 CHECK 违约抛 3819（`OperationalError`），不是 1062（`IntegrityError`）**——
  唯一索引才是 1062。断言要分开写。
- **`Test*` 开头的 ORM 类会被 pytest 当成测试类收集**（`PytestCollectionWarning`），
  模型类上写 `__test__ = False` 关掉。
- **模板示例里的 `target_id` 必须写 `"target_id": 123,`**（带逗号、冒号后有空格）。
  这正是 06 期 L2 踩过的坑：模板示例写死 `"target_id": 1`，真实模型照抄，
  真实的 10096 / 10097 全被当越界丢弃。
- **`llm_run_logs` 的 CHECK 验证做了三层**（不只看「迁移跑通了」）：
  ① `information_schema` 里能看到新约束文本含 `'test_point'`；
  ② 实插 `task_type='test_point'` → 成功；
  ③ 实插 `task_type='bogus_task'` → 被拒（3819）——
  证明是「扩了枚举」而不是「放开了口子」。

## 5.6 07 期 · T100 完成情况（2026-11-19）

**做完了什么**：Prompt 组装（`context.py`）+ 纯引擎（`engine.py`）+ Mock 前缀分支。
**引擎不写库**——丢弃判定因此可以纯函数级测试，不必起 HTTP、不必起数据库。

- [x] `app/test_points/context.py`：分段组装 + 三段渲染 + 标签 / 结论取数 +
  「全部撤销」判定。
- [x] `app/test_points/engine.py`：`run_generate()`（纯函数 + `on_chapter` 回调）+
  逐条校验与归一；**JSON 解析走 `parse_llm_json`**，不裸 `json.loads`。
- [x] `app/llm/mock.py`：加 `[TEST_POINT_SYSTEM]` 分支，**既有三个分支零影响**。
- [x] `tests/test_points/`：43 条（context 15 + engine 24 + mock 前缀 4）。

**验证结果**：后端全量 **919 passed**（串行，exit 0）；e2e 全量 **40 passed**（零回归）。

**实现要点**：

- **Prompt 严格分段**：模板正文 → 基线目标清单 → 标签依据 → 增量结论 → 章节正文。
  空段落整段省略（不留空标题），相对顺序永不改变。
  **截断只砍章节正文**，前缀保持不变。
- **三处排序全部确定性**（防 Prompt 漂移）：
  清单 `(target_type, target_id)` / 标签依据 `(target_type, target_id, label_type)` /
  增量结论 `(chapter_id, target_type, target_id)`。
  排序键是**元组按字典序**——`"feature_point" < "function"`，
  功能点排在功能前面（与 05 的 `render_baseline_brief` 一致）。
- **逐条校验口径**：`name` 缺失 / `target_type` 非法 → **整条丢弃**；
  `target_id` 不在清单 → **整条丢弃**（`TEST_POINT_TARGET_OUT_OF_BASELINE`）；
  `priority` 非法 → **归一到 medium**（不丢，优先级是展示属性）；
  `precondition` / `verification` 缺失 → **存空串**（不丢）；
  `target_id` 是数字字符串 → **归一成整数**（格式噪声，不是猜测性修复）。
- **测试必须显式给 Mock 队列**：Mock 默认响应的 `target_id=123` 不在真实清单里，
  全被当越界丢弃。`helpers.point_response(target_id=...)` 接收真实 id，
  生成命中清单的响应。**这是 06 期「Mock 通过 ≠ 真实模型能跑」的同一个坑**，
  必须在测试层堵死。
- **`AppError` 基类加 `__test__ = False`**：否则 `TestPointInvalid` 这类
  `Test*` 开头的**错误类**也会被 pytest 当成测试类收集
  （`PytestCollectionWarning`）。基类上一处，全期免疫。

## 5.7 07 期 · T101 完成情况（2026-11-19）

**做完了什么**：权限函数搬迁（05 → `app/common/permissions.py`）+ 服务层 +
11 个接口 + 审计 + 运行留痕。

- [x] `app/common/permissions.py`（新增）：5 个权限函数，**函数体不改**。
- [x] 05 的 `service.py`：保留**同名同签名**的别名，5 个失效 import 已清理。
- [x] `app/test_points/service.py` + `schemas.py` + `router.py`：11 个接口
  （6 条路径），`app/main.py` 注册。
- [x] 运行留痕 `record_run(task_type='test_point')`，`calls` **跑前记基线、跑完相减**。
- [x] 审计：`test_point.analysis.create` / `.delete` / `test_point.review` /
  `test_point.point.*`；`test_audit_coverage.py` 的 `SCENARIOS` 补 1 条。
- [x] `tests/test_points/`：39 条（flow 15 + 权限 7 + 留痕 4 + 手工评审 12 + 审计覆盖 1）。

**验证结果**：后端全量 **958 passed**（串行，exit 0）；e2e 全量 **40 passed**（零回归）；
`npm run build` 通过；05 / 06 定向回归全绿。

**实现要点**：

- **05 的别名必须继续生效**：`_ensure_project` / `_ensure_writable_project` /
  `_ensure_admin` / `_ensure_member` / `ensure_readable` 全部保留原名原签名。
  **唯一的行为变化是错误文案**——搬迁前 05 硬编码「不可发起增量分析」，
  现在由 `action` 参数传入，05 传「发起增量分析」，文案**逐字节一致**
  （e2e 有断言盯着那句文案）。
- **校验顺序有专门的用例盯着**：项目不存在 + 非成员 → 404；
  归档项目 + member → **409**（归档优先于角色）；
  member + 停用模板 → **403**（角色优先于模板）。
- **写接口与读接口的越权错误码不一样**：读接口非成员 → `NOT_PROJECT_MEMBER`，
  写接口非成员 → `NOT_PROJECT_ADMIN`。**这是刻意的**——区分「非成员」与
  「角色不符」会泄露项目是否存在（05 的 `ensure_admin` 注释里明写了这条）。
- **留痕的 calls 必须是「本次任务」的**：`provider.calls` 是累计的，
  跑前记基线、跑完相减。用例连跑两次生成，断言两条留痕的 `call_count`
  都是 **1**（而不是 1 和 2）。
- **踩坑：pydantic 会把多余字段悄悄丢掉**。`PointUpdate` 只声明 4 个字段，
  默认 `extra='ignore'` 会把 `{"status": "approved"}` 在校验阶段就丢掉，
  接口返回 200——用户以为改了，其实什么都没改。
  **修法**：`ConfigDict(extra="allow")` 让多余字段活到服务层判 400。
  （不用 `forbid`：那会变成 422，而 spec 要求 400 `TEST_POINT_INVALID`。）

## 5.8 07 期 · T102 完成情况（2026-11-19）

**做完了什么**：04 侧的引用保护 + 标签清除 → 测试点待复核标记。
**对 04 的改动只有两处**，且**两处都做了表探测保护**。

- [x] `app/baselines/references.py`：加 `_test_point_references` 解析器
  （`_table_exists` 探测）+ 注册进 `_BUILTIN_RESOLVERS`。
- [x] `app/baselines/service.py`：`clear_label()` 多一处调用
  `_mark_dependent_test_points_needs_review()`（**清除逻辑 / 错误码 / 审计一行没动**）。
- [x] `tests/test_points/test_needs_review.py`：8 条。

**验证结果**：后端全量 **966 passed**（串行，exit 0）；e2e 全量 **40 passed**（零回归）；
**04 全部 115 条零回归**（引用检查 + 清除标签定向 13 条也全绿）。

**实现要点**：

- **表探测保护**（04 的红线）：新解析器与待复核标记**都先 `_table_exists`**。
  表不存在 → 返回空列表 / 直接跳过，**不报错、不误判**。
  `_table_exists` 用 inspector 探测（不查 information_schema），MySQL / SQLite 都成立。
- **待复核只碰三列**：用 ORM 的 `update()` 语句，
  **不加载实体**——从物理上杜绝「误改别的字段」。
  名称 / 目标 / 优先级 / 前置条件 / 验证要点 / 章节 / 来源 / 评审状态
  **一个字都不动**。
- **也不改评审状态**：已评审通过（`status='approved'`）的测试点**仍保持 approved**
  ——清除标签不自动降级下游的评审结论（PRD 2.4.4）。
- **引用保护的接线方式与 05 完全同构**：直接进 `_BUILTIN_RESOLVERS`，
  **不 import-time 改全局注册表**——04 不 import 05 / 07 的任何模块，
  各自的表自己探测。
- **踩坑：引擎在同一章节内会对同一目标去重**。第一版测试想造「两条引用同一标签
  的测试点」，在同一章塞了两条 → 只落 1 条（T100 定下的 `seen` 去重口径）。
  改用**两个章节**，每章各产出一条指向同一目标。

## 5.9 07 期 · T103 完成情况（2026-11-19）

**做完了什么**：项目详情页新增第 8 个 Tab「测试点」——生成记录表 + 测试点表 +
发起生成弹窗 + 详情/评审抽屉 + 手工增删改。

- [x] `ProjectTestPointsTab.tsx`：生成记录（状态 / 统计 / 删除）、测试点列表
  （状态 / 目标类型筛选、优先级、待复核标记）、发起生成、手工增删改。
- [x] `TestPointDrawer.tsx`：详情 + 来源追溯（章节 / 标签 / 增量结论）+ 通过 / 驳回。
- [x] `testPointMeta.tsx`：优先级 / 状态 / 目标类型 / 来源 / 丢弃标识文案。
- [x] `api/index.ts` 07 分节（6 个类型 + 11 个函数）；`api/client.ts` 8 个错误码中文。
- [x] `tests/e2e/test_test_points_ui.py` 2 条（`@pytest.mark.task("T103")`）。

**验证结果**：`npm run build` 通过；e2e 全量 **42 passed**（新增 2 + 原 40 零回归）；
截图 `.screenshots/T103/`。

**实现要点**：

- **冲突二次确认**：打开弹窗时快照 `approved` 测试点，提交前用所选 `chapter_ids`
  求交集，有冲突才 `modal.confirm('将覆盖已有评审结果')`；服务端不静默覆盖。
- **e2e 种子造数**：Mock 的占位 `target_id=123` 必然越界（0 条产出），
  `seed_test_points()` 按真实表结构补写测试点，评审 / 增删改仍走真实接口。
- **`InputNumber` 的 `data-testid` 落在外层**，e2e 改用「目标 ID」表单项下的 `input`。

## 5.10 07 期 · T104 收尾（2026-11-19）

- [x] 迁移往返（开发库 + e2e 库）：`0022 → 0021 → 0022` 干净，两库 head 均 `0022`。
- [x] `dev_check.py` 全 `[ OK ]`；两库 04 基线表齐、模板各 1 条 active。
- [x] 后端全量 **966 passed, 42 deselected**（串行，exit 0）。
- [x] 04 / 05 / 06 定向回归：**115 / 154 / 174 passed**，均零回归。
- [x] e2e 全量 **42 passed**（内联 `dev_check --expect-db e2e`）。
- [x] `npm run build` 通过。
- [x] 文档回填：`PROGRESS.md`、`specs/验证约定.md`、`specs/07-test-points/tasks.md`。

**收尾时暴露并修掉的问题**：e2e 库第一次降级失败——`llm_run_logs` 里还有
T103 留下的 `task_type='test_point'` 留痕，旧 CHECK 不含该值。
根因是 `cleanup_e2e_data()` 没清 `llm_run_logs`；已补 `WHERE project_id IN (...)` 的清理。
（详见 `specs/07-test-points/tasks.md` T104 实现要点。）

**断网口径**：开发库保留 1 条 L2 真实配置，`tests/conftest.py` 的 autouse 夹具
在每条用例里摘掉它，966 passed 本身就是「无真实 Provider」的结果；e2e 库本就 0 条。

## 5.11 08 期 · T105~T110 收尾（2026-11-21）

**做完了什么**：PRD 2.4.5 的用例分析全链路——
评审通过的测试点 → 大模型 → 可追溯、可评审、可导出的测试用例。

- [x] T105：`app/models/test_case.py` 三张表 + 迁移 `0023` + 9 个错误类 +
  Mock 前缀分支 + `openpyxl` 依赖；`tests/test_cases` 29 条。
- [x] T106：`context.py`（三段式 Prompt）+ `engine.py`（纯函数丢弃 / 归一）34 条。
- [x] T107：`service.py` + `router.py` 13 个接口 + 审计 + 运行留痕 24 条。
- [x] T108：评审 / 手工 CRUD / 步骤覆盖 / 待复核派生 / Excel 导出 54 条。
- [x] T109：前端第 9 个 Tab「测试用例」+ 步骤编辑器（上移 / 下移）+ 导出；
  e2e 4 条（`@pytest.mark.task("T109")`）。
- [x] T110：两库迁移往返 + 全量回归 + 文档回填；
  新增 `tests/e2e/test_tabs_ui.py` 2 条核对**9 个 Tab 逐个点开**（AC-180）。

**验证结果**：后端全量 **1107 passed**（串行，exit 0）；
04 / 05 / 06 / 07 定向 **544 passed** 零回归；08 定向 **141 passed**；
e2e 全量 **48 passed**；`npm run build` 通过；
两库 head 均 **`0023`**、`0023 → 0022 → 0023` 往返干净；
截图 `.screenshots/T109/`（8 张）+ `.screenshots/T110/`（2 张）；
红线实测 `app/llm/mock.py` +29/-4，其余上游目录零改动。

**本期最关键的一个设计决定**：**不用 `updated_at` 判定「源测试点变了」**。
`test_points.updated_at` 在迁移 `0022` 里只有 `server_default`，
MySQL 方言不会把 SQLAlchemy 的 `server_onupdate` 渲染成 `ON UPDATE`，
应用代码也从不赋值——拿它比对**永远不触发待复核**。
改用 `source_point_fingerprint`（10 个字段的 SHA-256 内容指纹），
指纹字段清单只在 `app/test_cases/fingerprint.py` 一处，生成 / 读取 / ack 三处共用。
`test_cases.updated_at` 同理由服务层显式赋值。

**第二个决定**：`test_point_id` / `test_point_analysis_id` **都不建外键**。
07 的删测试点、删批次都是物理删除，建外键会把 07 的既有行为变成 500。
用逻辑引用 + 落库快照（`test_point_name` / `target_*` / `chapter_*`），
07 的两个删除接口实测仍返回 204。

**第三个决定**：输出契约里**没有测试点 id**，绑定哪个点由服务端按「当前测试点」决定。
06 期「模型照抄示例 id」的坑从结构上消失——模板示例里一个 id 都没有。

## 5.12 09 期 · T110.5 ~ T112（2026-11-21）

**做完了什么**：09 期前半程——数据层、枚举修正、扫描入库。

- [x] T110.5：`GET /api/projects/{id}/todos` 三项待办计数 + 概览 Tab「我的待办」卡片。
- [x] T111：`app/models/automation.py` 三张表 + 迁移 `0024` + 8 个错误类 +
  2 个配置项；**清除原因枚举修正**（`priority_changed` → `baseline_adjusted`、
  `duplicate_label` → `backtrace_override`）；枚举收敛到
  `app/baselines/constants.py`（避免 `schemas` ↔ `service` 循环导入）。
- [x] T112：`app/automation/`（`scanner.py` 纯函数 / `service.py` / `schemas.py` /
  `router.py`）+ 5 个接口（`POST /scan`、`GET /assets`、`POST /assets`、
  `GET /assets/{id}`、`PATCH /assets/{id}`）；`tests\automation` 共 **85 条**。

**验证结果**：后端全量 **1202 passed**（串行，exit 0，只增不减）；
`tests\automation` **85 passed**；`npm run build` 通过；
两库 head 均 **`0024`**、`0024 → 0023 → 0024` 往返干净，
降级后 `clear_reason` 逐字节还原为旧值；e2e 仍 **51 passed**（本期无前端改动）；
红线实测上游目录零改动。

**本期最关键的一个设计决定**：**扫描器做成纯函数**。
`scan_dir` / `resolve_scan_dir` 的签名里根本没有 `session`——
只要拿不到 Session，它就**不可能**写表，「扫描不写表」这条 PRD 要求
就从「靠自觉」变成「结构上做不到」。

**第二个决定**：**绝对路径必须单独判**。
`Path.resolve()` + `is_relative_to(root)` 双检挡住了 `../../etc`，
但挡不住 `C:\Windows`——Windows 上 `root / "C:\\Windows"` 会退化成
`root/C:\Windows`（仍在 root 内），`is_relative_to` 照样放行。
少判这一条，`POST /scan` 就是任意文件读取漏洞。

**第三个决定**：**入库时服务端重扫重算**置信度与识别到的用例数，
不采信前端传的值。前端传的值只是扫描时的快照（文件可能已改），
更重要的是不能让前端决定置信度——否则「随便写个 0.99」就能进库。

## 5.13 09 期 · T113 执行器（2026-11-21）

**做完了什么**：09 期的**纯执行层**——`app/automation/runner.py` +
`tests/automation/test_runner.py`（新增 25 条）。

- [x] `run_pytest(exe, root, rel_path, timeout, cwd)`：
  `timeout=` 强制超时 / `capture_output=True`（内部即 `communic()`）/
  `shell=False`（参数列表传，不经 shell）；`TimeoutExpired` 被按住不冒泡。
- [x] `parse_pytest_summary(output)`：按**形状**挑 pytest 的统计行，
  解析 `passed` / `failed` / `skipped` / `error`；挑不到 → `{'total': None}`（不抛错）。
- [x] `aggregate_result(counts)`：有失败 → failed；全跳过 → skipped；否则 passed。
- [x] `exe` / `root` / `timeout` / `cwd` **全部可注入**；越界与绝对路径直接拒。

**验证结果**：后端全量 **1227 passed**（1202 + 25，串行，exit 0，只增不减）；
`tests\automation` **110 passed**（85 + 25）；上游定向回归 **685 passed**，0 failed；
`npm run build` 通过；零真实 socket（`tests\automation` 无 `requests` /
`urlopen` / `aiohttp` / `socket.socket`）。

**本期踩到的真坑（实测发现，不是看文档看出来的）**：
**平台自己的 pytest 配置会漏进被执行的资产**。
`AUTOMATION_ROOT` 默认在仓库内（`var/automation`），pytest 从工作目录**向上**找配置文件，
捡到**平台自己的** `pyproject.toml`（`addopts = "-q -m 'not e2e'"`），后果两条都很隐蔽：
① `-m 'not e2e'` → 资产里标了 `e2e` 的用例被**静默 deselect**（少跑用例却装作跑完了）；
② `-q` 与我们自己的 `-q` 叠成 `-qq` → **pytest 的统计行整个消失**，
计数解析恒为 `{'total': None}`。第一版按 spec 写 `-q` 就是这么翻车的——
用探针脚本逐个 flag 组合试才定位到根因。

**修法**：配置隔离按「资产有没有自己的 pytest 配置」分流——
有自己的 → `-c <它>`（**它自己的 `addopts` 照常生效**）；
没有 → `-o addopts=`。
不统一用 `-o addopts=` 是因为它会连资产自己的 `addopts` 一起清空
（这条是被自己的断言抓住的）；不统一用 `-c` 是因为资产没有配置时无从指起。

**死锁用例做了变异测试**：把实现改成「管道 + `wait()` + `read()`」后，
被**两条独立断言**抓住（90 秒内没返回 / 源码出现 `stdout.read(`）；
改回正确实现后**零 diff**。——这印证了 plan §10 的判断：
它是唯一能抓住「有人把 `capture_output=True` 改成管道」的测试。

**「超时即 kill」的两条独立证据**：① 样例写出 PID，执行结束后查该 PID
→ 进程已不存在（Windows 走 `OpenProcess` + `GetExitCodeProcess`，
**不能用 `os.kill(pid, 0)`**——那在 Windows 上会真的去终止进程）；
② 样例睡醒后才写 `finished.marker`，文件始终不存在 → 没跑到自然结束。

## 5.14 09 期 · T114 执行编排与报告（2026-11-22）

**做完了什么**：把执行器接进服务层与接口层——**执行 → 记录 → 报告**闭环。

- [x] `app/automation/service.py` 追加：
  `execute_run`（校验 → 建 run → **逐资产执行 + 逐资产 commit** → 汇总 → 审计）、
  `list_runs`、`get_run_report`。
- [x] `app/automation/router.py` 追加：`POST /runs`、`GET /runs`、`GET /runs/{id}`。
- [x] `app/automation/schemas.py` 追加：`RunCreate` / `RunOut` / `RunReportOut` /
  `RunItemOut` / `TraceabilityOut`。
- [x] 审计 `automation.run.execute`（含 `run_id` / `asset_ids` / `stats` / `status`）；
  `tests/common/test_audit_coverage.py` 的 `SCENARIOS` 补 1 条。
- [x] `tests/automation/test_run_flow.py`（20 条）+ `test_permissions.py`（11 条）。

**验证结果**：后端全量 **1259 passed**（1227 + 32，串行，exit 0，只增不减）；
`tests\automation` **141 passed**（110 + 31）；上游定向回归 **685 passed**，0 failed；
**08 的 `tests\test_cases` 141 passed**——删用例接口仍返回 **204**，没被外键卡住；
`npm run build` 通过；零真实 socket。

**本期最关键的一个设计决定**：**状态语义靠 `error` 区分，不靠退出码**。
`status='succeeded'` = pytest 进程**正常跑完**（**哪怕退出码是 1**——
那只是「有测试失败」，是业务结果，不是系统错误）；
`status='failed'` = 跑不起来（超时 / 启动失败），此时 `error` 非空。
实测：1 通过 + 1 失败 → `exit_code=1` / `status='succeeded'` / `error=None`；
超时 → `status='failed'` / `error` 含「超时」。

**第二个决定**：**追溯链的 N+1 有专门的回归断言**。
`get_run_report` 用一次 `IN` 批量取关联用例，循环里只查内存。
断言不靠「代码里看着像一次 IN」，而是用 SQLAlchemy 事件钩子**数 SELECT 条数**——
3 条明细时查用例表**必须恰好 1 次**（N+1 的话会是 3 次）。

**第三个决定**：**明细快照 `case_title`**。08 的删用例是**物理删除**，
所以执行时把用例名快照进 `automation_run_items.case_title`——
用例删后报告仍可读（`source_case_deleted=true`），
且 **08 的删用例接口仍返回 204**（`linked_case_id` 不建外键）。

**踩坑：同名私有函数覆盖了 T112 的 `_cases_by_id`**。
T112 的 `_cases_by_id(session, assets)` 收**资产列表**，
T114 我先写了个同名的 `_cases_by_id(session, case_ids)` 收**用例 id 集合**——
Python 里后定义的那个**静默覆盖**前面的，T112 的资产列表接口当场炸成
`ArgumentError: Object <AutomationAsset> is not legal as a SQL literal value`。
修法：T114 改用 `_cases_by_ids`（复数），两个函数各司其职。
**同名私有函数是最容易踩的隐形雷**——它不报错，只是把别人的行为换掉。

**踩坑：全量 pytest 不能用 `-o addopts=`**。平台的 `addopts` 里含
`-m 'not e2e'`，覆盖掉它就会把 51 条 e2e 一起收进来 → 它们要连 8001 端口
→ 51 个 error。**要看用例数用 `-m "not e2e"`**。

## 5.15 09 期 · T115 前端「自动化执行」Tab（2026-11-22）

**做完了什么**：09 期的前端——项目详情第 **10** 个 Tab「自动化执行」，
把「扫描入库 → 资产列表 → 关联用例 → 触发执行 → 单次报告」这条闭环**端到端打通**。

- [x] `ProjectAutomationTab.tsx`（主文件，只留状态与事件编排）
  + `automationColumns.tsx`（两张表的列定义，纯渲染）
  + `AutomationScanModal.tsx` + `AutomationLinkModal.tsx`
  + `AutomationReportDrawer.tsx`
  + `automationMeta.tsx`（展示常量单独成文件，与 `testCaseMeta.tsx` 同构）。
- [x] `api/index.ts` 追加 `automation` 命名空间（8 个方法 + 类型）；
  `api/client.ts` 追加 8 个错误码中文。
- [x] `ProjectDetailPage.tsx` 加第 **10** 个 Tab「自动化执行」（插在「测试用例」之后）。
- [x] `tests/e2e/test_automation_ui.py` 5 条（全绿）；
  `test_tabs_ui.py` 补第 10 个 Tab；`support.py` 加样例文件写 / 删辅助。

**验证结果**：后端全量 **1259 passed**（串行，exit 0，零回归）；
e2e 全量 **56 passed**（51 + 5）；`npm run build` 通过；
截图 `.screenshots/T115/`（9 张，文件名含 AC-194）；`tests\automation` **141 passed** 未动。

**本期最关键的一个设计决定**：**状态文案分两套，绝不混用**。
执行记录里的状态说的是**执行进程**（`执行完成` / `执行失败`），
明细里的结果说的是**用例**（`通过` / `失败` / `跳过`）。
`status='succeeded'` 且 `exit_code=1` 是**正常情况**——pytest 进程跑完了，
只是有测试没过，那是**业务结果**不是系统错误。
前台用例的样例文件刻意写成「1 通过 + 1 失败」，正是为了把这条口径钉死。
（文案取「执行完成」而不是「成功」，就是为了跟用例的「通过」区分开。）

**第二个决定**：**写入口只有项目管理员才渲染**。
扫描 / 入库 / 改关联 / 触发执行四个按钮，成员与访客**一个都看不到**
（不是「渲染了点了报 403」——前端就不给入口），
只显示一句「只有项目管理员可以扫描、入库与执行，你可以查看资产与报告」。

**第三个决定**：**Playwright 资产的执行按钮置灰 + tooltip**
「Playwright 执行能力待后续期」。实现上有个细节：**disabled 的按钮不派发鼠标事件**，
Tooltip 必须挂在外层 `<span>` 上才会弹。

**踩坑：`e2e 后端的 cwd 是仓库根，所以 `AUTOMATION_ROOT` 指向的就是仓库里的
`var/automation`**。不往那儿写样例 pytest 文件，扫描永远返回空清单——
这是本期 e2e 造数最容易踩的一条。
样例由 `support.write_automation_samples` 写、`remove_automation_samples` 删；
`var/automation/` 已进 `.gitignore`（用户放自己测试脚本的地方，不该进版本库）。

**踩坑（暴露了一个既有竞态）：`helpers.pick_select_option` 在 Select 处于
`disabled` 时点击是**静默无效的**。
「模板」下拉的选项是异步加载的，机器一慢就会在加载完成前被点到——
dropdown 永远不开，后面等选项就超时。
T115 加了会**真起 pytest 子进程**的 e2e 用例后机器变慢，
这个**已存在**的竞态被顶了出来（`test_ac_157_generate_review_and_manual_crud_ui` 失败）。
**用 `git stash` 对照验证过**：改动前全量 e2e 51 passed，改动后 55 passed + 1 failed。
修法：点之前先 `expect(select).not_to_have_class(re.compile(r"ant-select-disabled"))`。
**这类「机器慢就暴露」的竞态，值得单独立一条——它平时不冒，改动一碰就冒。**

**验证约定的编号要留意**：`specs/验证约定.md` 的 **§5.11 已被 T110.5 占用**
（09 期工作台待办计数），所以 09 期的**自动化执行**前台核对点顺延为 **§5.12**。

## 5.16 09 期 · T116 收尾（2026-11-22）

**做完了什么**：09 期的收尾——全量回归 + 两库迁移往返 + 红线复核 + 文档回填 +
`specs/09-automation/收官总结.md`。**09 期正式收官。**

**验证结果**（全部实跑，非引用）：

| 项                               | 结果                                                                                                          |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| 后端全量 pytest（串行）          | **1259 passed**, 56 deselected, exit 0（454.96s）                                                             |
| e2e 全量                         | **58 passed**（192.48s；56 + 收官核对 2）                                                                     |
| 04 / 05 / 06 / 07 / 08 定向回归  | **685 passed**（177.96s），0 failed                                                                           |
| 09 定向（automation + projects） | **301 passed**（152.12s）                                                                                     |
| 迁移往返（两库）                 | `0024 → 0023 → 0024` 干净，head 均 `0024`，枚举**逐字节还原**                                                 |
| 红线 diff（`0dd7549..HEAD`）     | 上游目录（test_points / incremental / test_cases / llm / documents）**零改动**；`app/baselines/` 只有枚举修正 |
| 执行器三线                       | `timeout=` / `capture_output=True` / **无** `stdout.read()`                                                   |
| 零真实 socket                    | `tests\automation` 无 `requests` / `urlopen` / `aiohttp` / `socket.socket`                                    |

**新增 `scripts/check_migration_roundtrip.py`**（收尾脚本，可复用）：
两库各跑一遍往返，**造存量数据**（用旧枚举名写两行标签）再逐字节比对——
**只看 alembic 版本号不算验证**，「迁移跑通了」不等于「数据还原了」。

**踩坑：e2e 库跑完前台用例会被清空**，一个项目都不剩。
`baseline_labels.revision_id` 有外键 → 没有基线版本就造不出标签 →
脚本得自己补最小前置数据（一个项目 + 一个基线版本），收尾再一并删掉。
（开发库有真实数据，不受这个影响。）

**踩坑（第一次写这个脚本时连踩两次）**：
① `baseline_labels` 的必填列比想的多（`project_id` 不能省）；
② `baseline_revisions.status` 的 CHECK 只认 `submitted` / `approved` / `rejected`——
写 `draft` 被 MySQL 3819 拒了。**造数也得照着真实的 CHECK 写。**

**收官总结**：`specs/09-automation/收官总结.md`
（交付清单 / 数据模型 / 关键设计 / 接口一览 / AC 矩阵 / 验证结果 / 红线复核 / 踩坑 / Backlog）。

**T116 的前台核对**（`tests/e2e/test_t116_closing_ui.py` 2 条，截图 `.screenshots/T116/` 15 张）：
① **10 个 Tab 逐个点开无报错**（每个都断言内容区真的渲染出来了）；
② **「自动化执行」完整走一遍**：扫描 → 入库 → 关联 → 执行 → 报告，
断言追溯链里的章节标题（`4.2 登录失败次数限制`）真的显示出来了。

**主链路至此完整贯通**：
`文档 → 基线 → 增量分析 → 测试点 → 测试用例 → 自动化资产 → 执行报告`

## 5.17 10 期 · T117 ~ T123 流程基线（2026-11-22 ~ 2026-11-24）

**做完了什么**：10 期把 PRD 2.4.2「基线管理」下的**第二个子菜单**做完了——
流程基线（场景 / 前置条件 / 操作步骤 / 预期结果 / 关联功能基线 / 文档反推 / 审核快照）。
**10 期正式收官。**

**验证结果**（全部实跑，非引用）：

| 项                           | 结果                                                                                                                                                                                                                                                                                          |
| ---------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 后端全量 pytest（串行）      | **1444 passed**, 64 deselected, exit 0（447.96s）                                                                                                                                                                                                                                             |
| 04 ~ 09 定向回归             | **916 passed**（baselines / incremental / llm / test_points / test_cases / automation = 826 + common = 90），0 failed                                                                                                                                                                         |
| 10 定向（process_baselines） | **176 passed**（T117 的 41 → T121 的 176；T122 / T123 零改动）                                                                                                                                                                                                                                |
| e2e 全量                     | **64 passed**（62 + 收官核对 2），223.65s                                                                                                                                                                                                                                                     |
| 前端构建                     | 通过                                                                                                                                                                                                                                                                                          |
| 迁移往返（两库）             | `0025 → 0024 → 0025` 干净，head 均 `0025`，**降级后 `task_type` 只剩旧四值**                                                                                                                                                                                                                  |
| 红线 diff（`379b353..HEAD`） | `app/baselines/` `app/test_points/` `app/incremental/service.py` `app/test_cases/` `app/automation/` `app/models/project.py` `app/documents/` `app/projects/` `app/llm_admin/` 与既有 3 个 e2e 文件 **零改动**；`app/llm/mock.py` 只有新增分支；`app/models/incremental.py` 只有 2 行枚举扩值 |
| 零真实 socket                | `tests\process_baselines` / `tests\e2e` 无 `requests` / `urlopen` / `aiohttp` / `socket.socket`                                                                                                                                                                                               |

**本期最重要的三个设计裁决**（不是实现细节，是会影响后续期的口径）：

1. **独立建表，不复用功能基线的表**——04 的 `baseline_labels.target_type` CHECK 写死两个
   层级名、`baseline_review_items.entity_type` CHECK 写死三个、
   `baseline_revisions` 的唯一键让两套基线**抢同一个版本号**。共用表会污染既有 CHECK、
   打断 04–09 的回归断言。
2. **反推引擎是纯函数**——`run_derive()` 的签名里**根本没有 `session`**，
   「反推只出草案不写表」从「靠自觉」变成「**结构上做不到**」。
3. **提交即冻结 + 审核期锁定**——审核人看到的与最终冻结的**逐字节相同**
   （`structure_json` 直接由 `draft_snapshot` 转正）。

**新增 `scripts/check_process_baseline_roundtrip.py`**（收尾脚本，可复用）：
两库各跑一遍 `0025 → 0024 → 0025`，**造存量数据**（一个场景 + 一步）再比对——
**只看 alembic 版本号不算验证**，「迁移跑通了」不等于「数据还原了」。
断言降级后四张表已删、`task_type` **只剩旧的四个值**；升级后四张表已建、
`process_baseline` 模板**已重新播种**且旧四值模板仍在。

**T123 的前台核对**（`tests/e2e/test_t123_closing_ui.py` 2 条，截图 `.screenshots/T123/` 20 张）：
① **10 个顶层 Tab 逐个点开无报错**（每个都断言内容区真的渲染出来了）；
② **「基线管理」内两个子 Tab 逐个点开**（默认停在「功能基线」）；
③ **流程基线完整走一遍**：新建 → 编辑步骤 → 关联 → 反推 → 提交审核 → 通过 → 看快照。

**收官总结**：`specs/10-process-baseline/收官总结.md`
（交付清单 / 数据模型 / 关键设计 / 接口一览 / AC 矩阵 / 验证结果 / 红线复核 / 踩坑 / Backlog）。

**「基线管理」这个子菜单至此整体做完**：
功能基线（三级树 + 标签 + 快照 + 保留策略，04 期）

+ 流程基线（场景 + 步骤 + 关联 + 反推 + 审核快照，10 期）。

## 5.18 11 期 · T124 ~ T128 导航栏 UX 收敛（2026-11-24 ~ 2026-11-25）

**做完了什么**：项目详情页的**顶层 Tab 从 10 个收敛到 8 个**。
这是**用户 2026-11-24 体验反馈驱动的 UX 收敛**——
「顶层 Tab 太多了，需要进行一次彻底的 UX 收敛」。

**PRD 的能力清单一个没变**，只改**导航结构**：

| 变化         | 内容                                                                                        |
| ------------ | ------------------------------------------------------------------------------------------- |
| 顶层 Tab     | **10 个 → 8 个**：概览 → 文档 → 基线管理 → 增量分析 → 测试点 → 测试用例 → 自动化执行 → 成员 |
| 「版本快照」 | 顶层移除 → **并入「文档」Tab 内的卡片**（`baseline-table` 锚点保留）                        |
| 「申请」     | 顶层移除 → **合并进「成员」Tab 的二级子菜单「加入申请」**                                   |
| 「成员」     | 新增**二级子菜单**（成员列表 / 加入申请），**默认停在「成员列表」**——现有用户路径不变       |
| 后端         | **`app/` 零改动**；两库 head 仍 `0025`（本期不写迁移）                                      |
| e2e          | **64 条不变**——只改断言的路径与期望值，**未增删用例**                                       |

**本期最重要的三个设计裁决**（不是「实现细节」，是会影响后续期的口径）：

1. **只删入口，不删能力**——用户红线：「只移除前端入口，不删代码」。
   `ProjectBaselinesTab.tsx` / `listBaselines` API / `baselineKey` 刷新链路
   **全部保留**，组件只是**换了个挂载点**。
   换个位置重新露出一个入口等于没收敛。
2. **状态留在宿主，子组件受控**——`canManage` 依赖 `myRole`，
   而 `myRole` 来自 `members`；把 `members` 放进子组件会让宿主拿不到角色，
   **形成循环依赖**。父组件持有 state、子组件只管渲染与交互 →
   **数据源单一，不重复请求成员列表**。
3. **断言写法必须跟着结构变**——antd 两层 `Tabs` 都用 `role="tab"`，
   而 Playwright 的 `name=` 默认是**子串匹配**：
   顶层「成员」与内层「成员列表」**名字互相包含** →
   顶层断言必须 `exact=True` 或限定 `tablist`。

**验证结果**（全部实跑，非引用）：

| 项                                      | 结果                                                                                                                                                                                                                            |
| --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 后端全量 pytest（串行）                 | **1444 passed**, 64 deselected, exit 0, 498.34s（**零回归**）                                                                                                                                                                   |
| e2e 全量                                | **64 passed**, exit 0, 219.74s（**条数与 T123 持平**）                                                                                                                                                                          |
| 前端构建                                | 通过（`tsc -b && vite build`，1613 modules）                                                                                                                                                                                    |
| 前端 lint                               | **0 errors**（36 warnings 全是既有的 `react(set-state-in-effect)`）                                                                                                                                                             |
| 红线 diff（基准 `b9c01fe` = T123 收官） | `app/` / `ProjectBaselinesTab.tsx` / `ProjectDocumentsTab.tsx` / `ProjectTodoCard.tsx` / `web/package.json` / `api/index.ts` / `api/client.ts` / `alembic/` **全为空**；`tests/e2e/` 的 `def test_` 行**新增 0 条 / 删除 0 条** |
| 零真实 socket                           | `tests\e2e` 无 `requests` / `urlopen` / `aiohttp` / `socket.socket`                                                                                                                                                             |
| 细颗粒度交付                            | 每个任务改动文件数 ≤ 5：实测 **5 / 4 / 3 / 4 / 2**（本期共 18 个文件）                                                                                                                                                          |

**「版本快照」的刷新链路一个字节都没动**：
`baselineKey` state + `reloadOverview` 里的 `setBaselineKey(key => key + 1)`
都在原位，`ProjectBaselinesTab` 的 props 也没变——只是从顶层 Tab
换成了「文档」Tab 里的卡片。
`ProjectBaselinesTab` 在「文档」Tab 内**始终挂载**（antd 切 Tab 不卸载组件），
所以**不需要来回切 Tab**就能看到刷新——**比旧的「版本快照」独立 Tab 更好**。
e2e `test_ac_54` 的「**不刷新页面**，基线表应已重载」断言**原样成立**。

**T127 的文档口径同步**（4 个文件）：
`README.md` / `PROGRESS.md` / `specs/验证约定.md`（新增 §5.14 前台核对点）/
`ProjectBaselineManagementTab.tsx`（**只改注释**，逻辑零改动）。
「10 个 Tab」在「当前状态」类文档里**零残留**——
只剩 09 / 10 期的**历史期次归档记录**（那是当时的历史事实，不该改）。

**收官总结**：`specs/11-nav-tabs-ux-convergence/收官总结.md`
（交付清单 / 关键设计 / e2e 改动汇总 / AC 矩阵 / 验证结果 / 红线复核 / 踩坑 / Backlog）。

## 5.19 12 期 · T129 ~ T136 章节引用图 AI 分析（2026-11-25 ~ 2026-11-26）

**用户实测反馈驱动的补丁**：「文档 → 版本 → 引用图」体验极差——
① 纯手工填「源章节 / 类型 / 目标章节」，无业务说明；
② 原计划 AI 自动分析 + 人工审核，但**没有任何 AI 入口**，只有「按规则重抽」。

**用户 2026-11-25 拍板的三条红线**：
① **不新建表**，复用 `document_chapter_links`，用 `source` 区分来源；
② **分块映射法**调模型（≤30000 字整篇 / 超过两阶段），不无脑拼超长 Prompt；
③ **一并补齐删除能力**（提示语承诺「可删除」，必须能删）。

**三条关键设计**：

1. **三种来源各自独立重算、互不覆盖**——`ai` / `manual` / `rule` 各自
   「按 `source=X` 先删后插」。AI 分析不碰人工边与规则边；
   AI 边命中人工边同一条时**跳过**（否则撞 `uk_chlinks_to_chapter` 唯一键）。
2. **引擎是纯函数**——`link_analyze.analyze()` 签名里**没有 `session`**，
   「引擎不碰数据库」是结构上的保证（对齐 10 期 `derive.py`）。
3. **越界即丢**——Prompt 必给**带 id 的章节清单**，服务层按 `chapter_ids` 校验，
   模型编造的 id 一律丢弃（06 期 L2 联调翻车的教训）。

**分块映射法**（大文档不 token 溢出、跨章引用不漏）：

```
总正文字符 ≤ 30000  → 整篇一次调用
总正文字符 > 30000  → 阶段一：每 20 章一块，4 线程并发取「摘要 + 实体」
                      阶段二：全局目录清单（id + 标题 + 摘要 + 实体）做比对
```

**两个迁移**（一个迁移只做一件事）：`0026` 数据层（`source` 扩 `'ai'`）、
`0027` 模板与留痕层（`task_type` 扩 `'chapter_link_analyze'` + 播种模板）。

**验证结果**：后端全量 **1533 passed**（1444 基线 + 新增 89，**零回归**）；
e2e 全量 **70 passed**（64 基线 + 6 新增）；`npm run build` 通过；
两库迁移往返干净；浏览器实跑核对 8 项全通过。

**提交与推送**：9 个提交（`9ba2518` specs 三件套 → `efed437` T136 收尾），
已推送远端 `origin/main`（`ab28586..efed437`）。

**踩坑**（详见 §4「已知的坑」10 ~ 12 条）：
antd v6 抽屉没有 `.ant-drawer-content` / 抽屉遮罩盖住 Modal 关闭按钮 /
并发下 `MockProvider.queue` 消费顺序不确定。

## 5.21 12.7 期 · T151 ~ T158 功能基线描述结构化（2026-11-30）

**规格**：`specs/12.7-structured-description/`（`spec.md` AC-248 ~ AC-257 / `plan.md` / `tasks.md`）。
**定位**：12.6 期登记的 Backlog 落地，不是新增期。

**核心裁决一：直接加三列，不建扩展表**

四张表（结构三张 + 候选一张）各加 `ui_elements` / `constraints` / `expected_results`。
理由：① 全项目取这三张表的地方**全是 `select(全实体)`**，三列自动带出——
扩展表则 9 处查询点全要改；② 04 期删功能是**物理删除**，扩展表要存多态目标
（不建 FK，否则删功能变 500），必然留孤儿行；③ 迁移就是 12 次 `op.add_column`，
**零数据迁移**。

**核心裁决二：`description` 保留不废弃，语义降级为「补充说明」**

① 存量数据是它的唯一载体，删了不可逆；② 三字段之外它仍有独立价值；
③ 与项目「不物理删除」的一贯口径冲突。
**关键效果**：三字段为空的存量对象，05 期 prompt **自动退回用 `description`**——
12.6 期刚做出来的比对能力**一行都不丢**。

**核心裁决三：不做大模型自动解析存量数据**

模型拆出来的三字段**看起来像迁移过了**，用户会以为系统已理解他的描述，
实际可能是语义漂移（「仅支持手机号」拆成「支持手机号」）——**比不迁移更危险**。
替代路径（弹窗内人工触发的「从描述生成结构化字段」按钮）登记 Backlog。

**核心裁决四：文档推导是结构化的真正来源**

多数基线不是手工敲的，而是从需求文档推导出来的。推导模板的输出契约升级
（迁移 `0030`，`version_no` 1 → 2）让模型**直接产出**三字段——
新基线一创建就是结构化的。

**05 期 prompt 的两种形态**：

```
第一遍（一行内分项）：- 功能#10096 用户扫码登录 —— 界面元素：xxx；约束条件：yyy；预期结果：zzz
第二遍（锚点后三行）：## 功能点：提交订单
                     ## 目标界面元素：xxx
                     ## 目标约束条件：yyy
                     ## 目标预期结果：zzz
```

回退口径保证向后兼容：无三字段时第一遍输出与 12.6 **逐字节相同**，
第二遍那三行**不出现**。预算加**第三档 0.2**（实测 200 条：无描述 417 字 /
有描述 223 字 / 有结构化 195 字）。

**父级上下文不带三字段**：父级的作用是**定位上下文**（这个点属于哪个功能域），
不是**判断依据**。三层都带四段会让 prompt 长度翻三倍，`max_chars` 一超就截掉
关联章节摘要——**那才是判断证据**。

**验证结果**：后端全量 **1616 passed**（1586 + 30，**零回归**）；
e2e 全量 **83 passed**（79 + 4）；`npm run build` 通过（lint 0 errors / 36 warnings）；
两库 head `0030` 往返干净（`0030 → 0028 → 0030`）；
截图 6 张落 `.screenshots/T156/` 与 `.screenshots/T157/`。

**计划外的三处调整**（详见 `tasks.md` §6）：
① 迁移 0029 补了中文 `comment`（首跑核对发现 `COLUMN_COMMENT` 是空的）；
② 三处迁移 head 断言提前到 T151 改（让 T151 自身可独立运行）；
③ **10 期写的一条 Mock 冻结断言红了**（`test_ac_202_mock_existing_branches_are_byte_identical`
逐字节冻结了 5 个分支的输出，含 `DERIVE`）——**已按红线先停下向用户说明并获同意**，
只刷新 DERIVE 的期望值，其余四分支仍逐字节冻结。

**踩坑**：

- 迁移用 `WHERE system_prompt = :old` 精确匹配更新模板，**对不上会静默不更新**
  （迁移照样"成功"，但版本号没升、零报错）——必须断言 `version_no` 变成 2；
- e2e 临时核对文件**必须命名 `test_*.py`**（pytest 默认只收集它），
  `-k` 匹配的是**测试函数名**不是文件名；
- 「保存」按钮要限定在 `.ant-modal:visible` 内（多个弹窗都渲染了「保存」，
  且 Modal 的 footer **不在 `.ant-modal-content` 内**）；
- 按 `name` 查基线实体会**跨模块命中同名行**（唯一索引是 `(module_id, name)`）——
  核对脚本要用 `adopted_entity_id` 精确定位。

## 5.20 12.5 期 · T137 ~ T144 章节引用图人工评审闭环（2026-11-26 ~ 2026-11-27）

**规格**：`specs/12.5-chapter-link-review/`（`spec.md` AC-229 ~ AC-239 / `plan.md` / `tasks.md`）。
**定位**：用户 2026-11-26 实测反馈驱动的**补丁**，不是新增期。

**核心裁决：待评审用 `status` 列，不复用 `source`**

`source`（谁产生的：rule / manual / ai）与「待评审」（人认可了没）**正交**。
硬塞进 `source` 会炸三处：① 12 期的幂等口径「删 `(version_id, source='ai')` 再插」
会变成只删待评审那批 → **用户刚采纳的边在重新分析后凭空消失**；
② 采纳后 `source` 不能改，改了丢掉「这条边是 AI 认出来的」信息；
③ 下游传播要写 `source IN (...)` 白名单，漏一个来源就静默少传播一条边。
而唯一键 `uk_chlinks_to_chapter` 既不含 `source` 也不含 `status`，用 `source` 一点迁移成本都省不下来。

**数据层**：`document_chapter_links` 加两列——`status`（`pending`/`approved`，默认 `approved`）
与 `rationale`（`String(1000)`）。迁移 `0028` upgrade 四步（加可空列带 server_default
→ 加 rationale → 加 CHECK → 收紧非空），downgrade 三步（**先删 pending 行**再拆结构）。

**「生效」有确切定义**：能参与 05 期第二遍的**图传播**。
`second_pass.build_point_index` 的链接查询加**一个** `status='approved'` 条件——
不加的话「待评审」就只是前端分区标签，语义上等于没做（AC-231 专门验证）。

**服务层三个关键决定**：

- 重新分析**只删** `status='pending'` 的旧行，已采纳的原样保留（AC-232）；
- 新分析出的边命中**任何已存在的同一条边**就跳过（唯一键不含 source/status）；
- 采纳**幂等**（重复采纳 200，且**状态没变就不写审计**）；批量**整批原子**（缺一个 id 就整批 404）。

**验证结果**：后端全量 **1574 passed**（1533 基线 + 41 新增，**零回归**）；
e2e 全量 **77 passed**（70 基线 + 7 新增）；`npm run build` 通过（lint 0 errors）；
两库 head `0028` 往返干净（存量 19 行全回填 `approved`，无 NULL）；
截图 7 张落 `.screenshots/T143/`。

**计划外的三处调整**（详见 `tasks.md` §6）：
① `alter_column` 在 MySQL 上必须显式给 `existing_type`（否则报错且 DDL 非事务留下半成品状态）；
② 05 期 `test_ac_86_chapter_link_ui` 也在用 `chapter-link-table`（表格拆分后同样失效，实跑才发现）；
③ AC-238 要求「访客看不到详情按钮」，T142 实现漏了，T143 补了 `canWrite` 限制。

**踩坑**：

- MySQL 的 `op.alter_column` 不写 `existing_type` 会失败，且**前几步已经落库**（DDL 非事务）；
- 一个文档只能有一个 `active` 版本（`uk_versions_active`），测「跨版本」要用 `pending` 版本；
- antd v6 `ConfigProvider componentDisabled` 会禁掉内部所有组件，
  **触发锁屏的那个按钮必须放在 Provider 外面**，否则自己点不动；
- e2e 抓「分析中」态要把请求**挂起**（`page.route(..., lambda route: None)`），
  Mock 几毫秒就返回，直接点抓不到中间态。

## 5.22 12.8 期 · T159 ~ T168 + T162.5 + T163 详情面板体验优化 + 左树瘦身 + 三层编辑（2026-12-01 收官）

**规格**：`specs/12.8-baseline-ui-polish/`（`spec.md` AC-258 ~ AC-271 / `plan.md` / `tasks.md` / `收官总结.md`）。
**定位**：用户 2026-12-01 连续三次实测反馈驱动的**补丁**，不是新增期。

**三批诉求与落地**

| 批次        | 诉求                                   | 落地                                                                                 |
| ----------- | -------------------------------------- | ------------------------------------------------------------------------------------ |
| T159 ~ T162 | 三字段挤成一整块、看不出数据来源       | 分点渲染（浅橙圆形序号）+ 三层【来源】黑气泡；功能点来源字段透出（后端 3 文件 4 处） |
| T162.5      | 树滚到底点节点，右侧面板滚动条停在原位 | 面板改为**自身滚动容器**，切节点只写 `panel.scrollTop = 0`                           |
| T164 ~ T168 | 误触归档、树上视觉噪音、功能点无法编辑 | 二次确认 + 视觉瘦身 + 操作收纳 + **三层【编辑】** + 交互元素全挂动态 testid          |

**核心裁决一：T162.5 第一版做反了，返工后定稿**

第一版用 `scrollIntoView` 把面板拉进视口 → **整页被拽回顶部、左树一起滚走**，
用户反而看不见刚点的是哪个节点，当场打回。用开发者工具把每个元素的
`overflow` / `scrollHeight` 打了一遍才发现：**这页没有任何内部滚动容器**，
`html` 是唯一滚动者——所以「给内部 div 设 `scrollTop = 0`」在原结构下**是空操作**。

定稿做法：**先让面板成为滚动容器**（`position: sticky` + `top: 8` + `alignSelf: flex-start`

+ `maxHeight: calc(100vh - 16px)` + `overflowY: auto`），三者缺一不可；
  复位只写 `panelRef.current.scrollTop = 0`，**绝不碰 `window`**。
  实测：滚到 `scrollY=720` 点节点 → 页面 `scrollY` 不变、面板 `scrollTop` 70 → 0。

**核心裁决二：`source_type` 与 `source_method` 是两回事，必须两级判定**

需求原文把 `incremental_new` 写成 `source_type` 的取值，但 **`source_type` 的 CHECK 约束
只有 `manual` / `document_derived`**；`incremental_new` 是 **`source_method`** 的值。
照字面写 `switch (source_type)` 就是一段**永远不执行的死代码**。
`buildSourceTooltip` 定稿为「先看 `source_method`、再看 `source_type`」，
并用 `source_method='incremental_new'` 造数验证（AC-262）。

**核心裁决三：面板同步用「渲染期派生」，不用 `useEffect` + `setState`**

`selected` 存的是点中那一刻的**对象快照**；编辑（PATCH）后 `modules` / `functions` / `points`
换成新对象，`selected` 仍指旧的 → **树已改名、右侧还显示旧名字**，用户以为没保存成功。

第一版用 `useEffect` 回写 `selected`，oxlint 的 `react(set-state-in-effect)` 立刻多报 1 条
（36 → 37）。改成渲染期 `useMemo` 派生 `selectedEntity`：零额外渲染、零告警，
且**天然覆盖所有改数据的路径**（编辑 / 归档后 reload / 迁移后 reload），
不必在每个成功回调里手动同步一次。

**核心裁决四：给 switcher 挂 testid 只有一条路**

用户把「前端 e2e testid 强制约定」写进 `.trae/rules.md` §4 后，树的展开箭头是最大的缺口——
它是 rc-tree **内部生成**的 `<span class="ant-tree-switcher">`，业务侧拿不到，
e2e 只能爬 DOM 路径。唯一入口是 antd 的 `switcherIcon` 回调：
rc-tree 把节点 props 交给它，从 **`eventKey`**（不是 `key`——React 的 `key` 不出现在 props 里）
反解真实主键，再把 `data-testid` 挂到图标上（`@ant-design/icons` 会把 `data-*` 透传到 DOM）。
用与 antd 默认**同一枚** `CaretDownFilled` + 同一套 class，实测视觉**零变化**。

**验证结果**：后端 **1620 条**、e2e **95 条**（83 + 12）；
`npm run build` 通过、`npm run lint` **0 errors / 36 warnings**（零新增）；
迁移 head 仍 **`0030`**（本期零迁移、零表结构）；后端改动面实测 **3 文件 / 4 处 / 约 10 行**。

**T163 收官（2026-12-01 实跑）**：后端全量 **1620 passed / 95 deselected / exit 0 / 475.26s**；
e2e 全量 **95 passed / exit 0 / 349.49s**（环境自检：dev 库 `aitest_copilot_v2` /
e2e 库 `aitest_copilot_e2e`，两库 head 均 `0030`）；`npm run build` 通过；
`npm run lint` **36 warnings / 0 errors**（整期零新增）。

**红线逐条自证**：`git diff --stat 02539f9..HEAD -- migrations/ app/models/ app/incremental/
app/process_baselines/ app/common/errors.py` **输出为空**；后端改动面
**3 文件 / +23 / −0**（`router.py +6`、`schemas.py +11`、`service.py +6`，**删除行 0**）；
零新增路由（`git diff ... | Select-String "^\+.*@router"` 为空）；迁移 **30 个** / head `0030`。
收官文档：`specs/12.8-baseline-ui-polish/收官总结.md`。

**三个踩坑（都值得复用到后续期）**：

1. **「取不到就静默 return」会把竞态藏成超时**：`expand_tree_node` 在树未渲染完时直接 return，
   展开从未发生 → 懒加载的功能点永不出现 → 调用方等 15 秒 `to_have_count(1)` 超时。
   表现是「**同样的用例每次失败的集合都不一样**」（单跑有时全绿、全量跑必现）。
   改成「先 `expect(node).to_have_count(1)` 再点」，并在 T167 删掉这个 helper。
2. **断言恒为真的假用例**：「切节点不跳页」原本用 `mouse.wheel` 滚到底，
   但该页 `scrollHeight` 只比视口多 **36px**、滚轮根本滚不动 → 断言永远成立。
   必须**先造出可滚高度**，并显式断言「页面确实滚下去了」（`scrollY > 0`）。
3. **空 locator 的 `to_be_visible()` 会误判通过**：按 testid 取到 0 个元素时也算「可见」，
   要用 `to_have_count(1)` 才是真的断言「它出现了」。这个坑在 12.8 期**连续踩到两次**。

**踩坑（业务语义）**：编辑功能后版本号会 +1——`service.update_function` 有一条 12.7 期定稿的
规则「内容变更（含三字段）→ `version_no += 1`」。写用例时误以为是 bug，查了服务层才确认
是既有语义；**编辑入口是第一次能从前台触发它**，已用断言钉死「第 2 版」。

**待办**：T163 收尾已完成（全量 pytest / 全量 e2e / 红线 diff 复核 / `收官总结.md`）。

## 5.23 12.11 期 · T183 ~ T187 推理模型思维链导致引用图分析 504（2026-12-02 收官）

**用户起点**：实测「章节引用图 AI 一键分析」报 504，后端日志
`POST .../links/analyze HTTP/1.1" 504 Gateway Timeout`，`llm_run_logs` 连续 8 次
`LLM_TIMEOUT` / `latency≈60s` / `call_count=1`。

**根因（不是模型慢、不是 prompt 大、不是网络）**：

| 观测                              | 数值                             | 推论               |
| --------------------------------- | -------------------------------- | ------------------ |
| 15k 字输入                        | **2.7 秒**                       | 输入再大也不慢     |
| 真实引用图 prompt（仅 3885 字符） | **54 秒**，输出 27359 字符       | **时间在输出上**   |
| 流式首 token                      | 2.1 秒                           | 没卡在连接 / 排队  |
| `max_tokens=2000` 的输出          | 9408 字符，**100% 是 `<think>`** | **思维链吃光预算** |
| 加 `thinking:{"type":"disabled"}` | **5.7 秒** + 15 条引用           | 决定性验证         |

**为什么引用图超时、增量分析不超时**：增量分析**逐章**调用（单次输出小），
引用图是**整篇一次**调用（29 章、5273 字，要权衡 29×29 种关系）。

**五个 Task**

| Task     | 内容                                                                                                                                                                                                                                                                        | 验证                           |
| -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------ |
| T183     | `OpenAICompatProvider` 加 `disable_thinking` / `max_tokens` 两个**可选**参数；`thinking_disabled_params()` **按模型族分派**（minimax/abab → `thinking`；qwen3/deepseek-r1 → `enable_thinking`；gpt-oss → `reasoning_effort`；**匹配不到什么都不注入**，因为发错参数会 400） | 49 → 201 passed                |
| T184     | `llm_providers` 加 `disable_thinking`（`TINYINT NOT NULL DEFAULT 0`）+ `max_tokens`（`INT UNSIGNED NULL`）+ 迁移 `0032`                                                                                                                                                     | 双库升降级往返；205 passed     |
| T185     | 配置接口与 `from_config` 透传；`max_tokens` **三态**（不传 / 传值 / 传 null 清空）                                                                                                                                                                                          | 220 passed                     |
| T186     | 前端面板加「关闭思维链」Switch + 「输出 token 上界」；**拆出 `llmProviderColumns.tsx`** 压住 400 行阈值（394 → 326）                                                                                                                                                        | build / lint 0 errors / e2e 99 |
| **T187** | **4 模块链路核对** + 真实模型「关 vs 开」对比 + 全量回归 + 文档                                                                                                                                                                                                             | 见下                           |

**用户点名要求的 4 模块链路核对**：需求推导 / 流程反推 / 增量分析 / 测试点 / 用例生成 /
章节引用图 —— **6 个入口全部 `Depends(get_provider)`**；`app/` 下只有 2 处构造
`OpenAICompatProvider`（工厂 + 连通性测试），**没有任何引擎自己造 provider**。
新增 `tests/llm/test_provider_single_entry.py`（7 条）把这条约束钉住：
① 源码扫描白名单；②~⑦ 6 个业务入口必须收 `provider` 参数。

**真实模型「关 vs 开」对比**（MiniMax-M3，项目 152464 / 文档 70865 / 版本 74910）：

| 开关   | HTTP    | 耗时       | 留痕                  | 产出                              |
| ------ | ------- | ---------- | --------------------- | --------------------------------- |
| 关     | **504** | **60.92s** | 60859ms `LLM_TIMEOUT` | —                                 |
| **开** | **200** | **6.59s**  | 6530ms `succeeded`    | **17 条引用关系**（带 rationale） |

提升 **9.2 倍**；验证后已把配置恢复为 0（用户原状）。

**三个关键决策**：① 思维链参数**按模型族分派**，匹配不到不注入（宁可慢也不能 400）；
② `max_tokens` **不自动套兜底值**（用户要求「不传就保持原样」，`DEFAULT_MAX_TOKENS` 只是导出常量）；
③ 默认值：**接口层新建默认关闭思维链**（`ProviderCreate.disable_thinking=True`，2026-12-02 二次裁决），
DB 列默认值仍为 `0`（存量语义红线），前端表单默认「思维链关闭」与接口层一致。

**踩坑**：`-n auto` 并行跑全量会 `Deadlock` / `SAVEPOINT does not exist`（多 worker 压同一库）
→ 全量改**串行**；`openai_compat.py` 同时承载 12.10 与 12.11 改动 → 先补 12.10 收官 commit
再按 hunk 切 T183；FastAPI `_IncludedRouter` 让路由内省失效 → 结构测试改「源码扫描 + 签名断言」。

收官文档：`specs/12.11-thinking-disable/收官总结.md`。

**收官后修订（2026-12-02，用户实测反馈驱动）**：① 接口层 `ProviderCreate.disable_thinking` 默认改 `True`
（消除「前端默认关思维链、直连 API 却落 0」的漂移，**DB 列默认值与迁移 `0032` 零改动**）；
② 前端表单开关改正向语义「思维链 (Thinking)」（开 = 思维链开），去掉双重否定；
③ 表格列「已关闭」Tag 由蓝改灰；④ 模型族映射表补 `deepseek-reasoner`（官方推理模型名）。

## 6. 待办（不属当前冲刺，等用户点头再做）

- [ ] **【14 期遗留项】**（2026-12-10 收官时登记，**尚未开题**）

  - **状态**：**14 期已收官**（2026-12-10，T212 ~ T228 全部完成）。三件套：
    `specs/14-chapter-graph-simplification/`；整体方案：`.trae/documents/14-chapter-graph-simplification.md`。
    **明细表见 §3.0「14 期遗留项」**（L1 ~ L5），此处只列要点：
    ① **撤销受影响**（L1）：要正确实现需要后端新端点走 `incremental_labels` 映射，
    直接用 `clear_label` 会绕过映射留**游离标签**——**风险大，不顺手做**；
    ② **基线快照老化机制**（L2，见 §「下期规划 / 技术债」）：快照表会随基线版本累积，
    **清理策略未定**（谁该删、删到哪一层都没拍板）；
    ③ **导出 CSV 的分页维度未覆盖**（L3）：AC-363 要求「不受分页影响」，
    但本期 e2e 只造 2 条实体（`pageSize=10`），**分页根本没触发**——严格覆盖需造 11 条；
    ④ **「已评审」的前端展示**（L4）：后端载体已落地（审计 + 标签状态 + 映射行），
    但二次确认弹窗 / 引导条**仍未展示已评审数**；
    ⑤ **2 条既有 e2e 失败**（L5）：属项目列表页归属期，不属 14 期。

- [x] **【推理模型思维链撑爆超时（引用图分析 504）】**（2026-12-02 用户提出，
  **已由 12.11 期 T183 ~ T187 全部落地**）
  

  - **状态**：**已收官**（2026-12-02）。规格与收官文档见 `specs/12.11-thinking-disable/`
    （`spec.md` AC-296 ~ AC-300 / `plan.md` / `tasks.md` / `收官总结.md`）。
    **裁决由用户拍板**：**新建默认关闭思维链**（接口层 `disable_thinking=True`，二次裁决）；
    DB 列默认值保持 `0` 不动（存量语义红线），存量配置行为逐字节不变。
  - **根因**：MiniMax-M3 是推理模型，`<think>` 思维链烧光 60 秒预算——
    3885 字符的 prompt 输出 27359 字符，其中 99% 是思维链，JSON 一个字没写。
    **不是模型慢**（15k 字输入 2.7 秒）、**不是 prompt 大**、**不是网络**。
  - **已落地**：provider 加两个可选参数 + 按模型族分派关思维链参数（T183）
    → `llm_providers` 加两列 + 迁移 `0032`（T184）→ 配置接口与工厂透传（T185）
    → 前端面板开关 + 输出上界（T186）→ **4 模块链路核对 + 真实模型「关 vs 开」对比
    （504/60.92s → 200/6.59s，产出 17 条引用关系）** + 全量回归（T187）。
  - **后续期**：① 按章节筛选候选（12.10 遗留）；② 后端全量 pytest 切专用测试库
    （本期再次踩到 `-n auto` Deadlock）；③ 引用图改逐章 / 分块调用（本期只治了思维链长度，
    没治「整篇一次权衡」）；④ 按任务类型分别配置思维链。详见收官总结 §10。

- [x] **【增量分析「瞎认亲戚」与目标裸 ID + 真实环境抗压】**（2026-12-02 用户提出，
  **已由 12.10 期 T176 ~ T181.5 + T182 全部落地**）
  

  - **状态**：**已收官**（2026-12-02）。规格与收官文档见 `specs/12.10-incremental-match-fix/`
    （`spec.md` AC-279 ~ AC-289 + AC-290 ~ AC-295 / `plan.md` / `tasks.md` / `收官总结.md`）。
    **三个裁决由用户拍板**：① 候选清单口径 = A（修 `approved_entities()`）；
    ② 前端 ID 展示 = A（名称 + tooltip 带 ID）；③ 无依据匹配 = 直接丢弃。
  - **根因（本期最重要产出）**：「2.1 断点续传 / 4.1 短信验证码登录 被强行匹配到 功能 #10096」
    **不是模型凭空瞎编**——实锤是**喂给模型的候选清单只剩 1 条**（项目有 28 个 active 功能），
    加上 Prompt 没有「无关必须返回空」的出口、本地落库前零依据校验，**三层叠加**。
    本期三层全修，并加 `stats.baseline_target_count` 让清单规模**可观测**。
  - **已落地**：`approval.py` 黑名单口径（清单 1 → 66 条）→ Prompt 6 条硬约束 + 清单规模摘要
    → 落库前三条防呆 + 截图场景 golden（落库 0 / 丢弃 6）→ 后端联表出 `target_name`（**不落库**）
    → 前端只显示业务名 → e2e 锁定（**真实 MiniMax-M3 验证通过**）
    → **T181.5** 单章容错（`status='partial'`）+ 引用图超时/限流优雅降级 + 迁移 `0031`。
  - **后续期**：① 按章节筛选候选（真实数据 66 条目标已触发截断，很迫切）；
    ② 后端全量 pytest 切到专用测试库（本期实测：手工点几下真实功能就会让 11 条全局行数断言变红）；
    ③ 第二遍 / 产出的单章容错（本期只修了第一遍）。
    详见收官总结 §11。

- [x] **【长耗时 AI 任务的进度反馈】**（2026-12-01 用户提出，**已由 12.9 期 T169 ~ T175 全部落地**）

  - **状态**：**已收官**（2026-12-02）。规格与收官文档见 `specs/12.9-llm-task-progress/`
    （`spec.md` AC-272 ~ AC-278 / `plan.md` / `tasks.md` / `收官总结.md`）。
    **三个裁决由用户拍板**：① 进度存储 = 进程内存 + 保持整批回滚；
    ② 覆盖范围 = 只做 04 期文档推导；③ 粒度 = B「新增 x 模块 y 功能」。

  - **已落地**：推导引擎补 `on_chapter` 回调 → 进度存进程内存（`app/common/progress.py`）
    → `GET .../baselines/derive/progress` 读接口 → 前端 `AiProgressLog` 组件
    → 推导弹窗 2 秒轮询替代静态提示语。

  - **后续期**：10 期流程基线反推（同构，照抄即可）、05 期增量分析（需解决
    「回调同时落在事务内与事务外」）、12 期章节引用 AI 分析（需先定义「进度单位」）。
    详见收官总结 §8。

  - <details><summary>原始调研记录（保留备查）</summary>

  - **痛点**：「从文档推导基线」「增量分析」「流程基线反推」都是**同步长耗时请求**，
    前端只能干等 1–2 分钟，静态提示语（`正在调用模型分析文档，可能需要 1–2 分钟…`）
    无法缓解焦虑，用户很可能误以为死机。
    该文案目前有 **3 处重复**：`BaselineDeriveModal.tsx:164`、
    `ProcessBaselineDeriveModal.tsx:314`、增量分析侧。

  - **期望**：改造为 SSE 流式输出，或异步任务 + 前端轮询；弹窗下方加「实时日志 /
    思考过程」滚动窗口（正在解析第几章、抽出了哪个模块）。

  - **调研结论（2026-12-01 实读代码）——真正的拦路虎不是流式传输，是事务边界**：

    | 事实                                                     | 位置                                                                  |
    | -------------------------------------------------------- | --------------------------------------------------------------------- |
    | `LLMProvider.chat()` 是**同步阻塞** `def`                | `app/llm/provider.py:43`                                              |
    | **推导已经是逐章串行调模型**，天然有进度点               | `app/baselines/derive.py:398` 的 `for chapter in flat:`               |
    | 但推导**没有** `on_chapter` 回调（另两个引擎都有）       | 对比 `app/incremental/engine.py:263`、`app/test_points/engine.py:295` |
    | 增量分析有 `on_chapter=_persist`，但只 `session.flush()` | `app/incremental/service.py:293-311`                                  |

    `flush()` 不是 `commit()`——整次分析从头到尾**一个事务**，`commit` 在最后。
    所以**即使加一个 `progress` 字段，轮询接口也读不到任何进度**（隔离级别下不可见）。
    前置条件是「改成逐章提交」，而这就动了「推导失败整批回滚」的既有语义——
    **属于需要用户拍板的业务决策，不能顺手改**。

  - **方案取舍**：**推荐轮询，不推荐 SSE**。SSE 在此技术栈代价明显更高：
    同步 Session **跨线程不安全**（每章落库要另开 Session）；
    **`EventSource` 不能带 `Authorization` 头**（项目用 Bearer token，
    只能走 query 参数把凭证写进日志，或 `fetch` + `ReadableStream` 手写解析）；
    内存队列广播在 `--workers > 1` 时失效；还要处理「用户关弹窗后后端是否继续跑」。
    而用户诉求只是「看得见正在解析第几章」，**2 秒延迟的轮询完全够**（日志本就一章几秒）。

  - **建议拆法**（P0 → P2 即可交付最小可用版本）：

    1. **P0 前置**：给 `derive.run_derive()` 补 `on_chapter` 回调，对齐
       `incremental` / `test_points` 的既有模式。**不改表、不改事务**，
       只把「第几章跑完了」抛出来。
       → **✅ 已于 T169 完成**：`on_chapter` 是**末尾可选参数**（默认 `None`），
       空章节 / 无结构化内容也回调（带 `skipped_reason`）；
       `new_*` 是「本章**新增**」（合并前后 size 差），`_MergedTree.add` **删除行 0**。
       **风险实测为零**：04 期引擎无 Mock 调用点，既有 22 条用例全走 HTTP 链路。
    2. **P1 最小可用**：`derive_id → 进度快照` 放**进程内存**（dict），
       加一个 `GET .../progress`。**零 DB 改动、零事务改动**，不碰「失败回滚」语义。
       代价：进程重启丢失、多 worker 失效——但当前是单进程 uvicorn，够用。
       → **✅ 存储与接线已于 T170 完成**（`app/common/progress.py`：不可变快照 + `Lock`
       + 条数上界 500 + 终态 TTL 1800s；`service.run_document_derive` 接 `progress_task_id`，
         成功 / 两类失败都写终态；`session.commit()` 位置零变化）。
         → **✅ `GET .../derive/progress` 接口已于 T171 完成**（成员可读、非成员 403、
         跨项目 404；**零新增错误码**；路由必须声明在 `{derive_id}` **之前**）。
    3. **P2 前端**：弹窗下方滚动日志窗口，消费 P1 的接口
       （`第 3/12 章 · 4.2 登录失败次数限制 → **新增** 1 模块 2 功能`），三处弹窗复用同一组件。
       → **✅ T172 / T173 已完成**（组件 `AiProgressLog.tsx` + 逻辑 `aiProgress.ts`；
       推导弹窗接入 2 秒轮询，404 降级为「进度不可用」但**不中断 POST**；
       静态提示语「正在调用模型分析文档，可能需要 1–2 分钟…」**已删除**；
       **弹窗锁死语义保留**——用户仍关不掉弹窗，现状不变）。
       文案用「**新增**」不用「抽出」。10 期 / 05 期 / 12 期接入待后续期。
    4. **P3 可选后置**：真要做逐章提交 + SSE / 异步队列——**此时才需要裁决
       「单章失败是否保留已完成章节」**。本期**不做**（裁决项 ① 选 A）。

  - **为什么不在 12.8 做**：12.8 已于 2026-12-01 收官（T163 完成），且本需求跨
    **04 推导 + 05 增量 + 10 流程基线三个模块**，与「详情面板 UI 优化」不是一类事，
    按项目惯例应单开一期（**12.9 期**）。

  - **裁决记录（2026-12-01 用户拍板）**：

    | 裁决项                | 结果                                                   |
    | --------------------- | ------------------------------------------------------ |
    | ① 进度存储 / 逐章提交 | **A**——进程内存 + 保持整批回滚，**零迁移零表结构**     |
    | ② 覆盖范围            | **A**——只做 04 期文档推导；10 / 05 / 12 期后续单开     |
    | ③ 展示粒度            | **B**——加「新增 x 模块 y 功能」，引擎改 3 行算 size 差 |

  </details>

- [x] **12.6 期 Backlog**（2026-11-30 用户提出）—— **12.7 期已做**：

  - ~~**【UX 增强】功能基线描述拆成三个结构化字段**~~ ——
    **已由 12.7 期 T151 ~ T158 全部落地**：
    四张表各加三列（`ui_elements` / `constraints` / `expected_results`）；
    `description` 保留并降级为「补充说明」；三字段为空时 05 期 prompt
    **自动退回用 `description`**（存量数据零降级）；
    文档推导直接产出三字段（模板升级，版本号 1 → 2）；
    05 期第一遍清单分项渲染 + 预算第三档 0.2，第二遍新增三行锚点；
    前端三个弹窗各加三个输入框、详情面板三层各加三行、树节点摘要回退。

- **12.8 期欠账**（2026-12-01 开工时登记，详见 `specs/12.8-baseline-ui-polish/spec.md` §11）：

  - **模块级来源文档**——需要给 `baseline_modules` 加 `source_document_id` / `source_method`
    两列（改表），本期红线；现在模块层的【来源】气泡只能显示「由文档推导生成」（无书名号）
  - **气泡里展示文档版本 / 章节定位**——需按 `source_version_id` / `source_chapter_id` 反查，
    会引入额外请求
  - **增量分析真实写入基线**——04 期至今 `incremental_new` **无写入方**；
    本期只保证「一旦有数据，UI 能正确显示」
  - **表单侧的分点编辑**——现在三字段仍是纯文本域；「一个条目一行」的编辑器是另一个话题
  - **树节点摘要也分点**——T164 起树上已完全不显示摘要，实际已被「树上零长文本」取代，
    此条可视为已消解
  - **审核抽屉展示三字段与来源**——12.7 已登记，需先给审核抽屉加详情面板
  - **把「来源四行」收敛进气泡**——做视觉收敛的前提是**同步改既有 e2e 断言**，需用户单独裁决
  - **`#id` 裸 id 断言方式改良**——`test_baseline_detail_ui.py` 的子串断言天然脆弱，
    建议某期统一改成 `f"#{id}"`
  - **树的节点排序 / 拖拽**——本期只做视觉与操作收纳，没动排序能力
  - **`ProjectBaselineTree.tsx` / `ProjectBaselineTreeDialogs.tsx` 仍超 400 行阈值**——
    本期只做加法不重构（12.7 已登记，仍未处理）

- **12.7 期欠账**（2026-11-30 收官时登记）：

  - **审核树展示三字段**——快照存了、接口返回了，但审核抽屉的前端**本期不渲染**
    （审核抽屉没有详情面板，12.6 的详情面板只在编辑页）。
    审核树的节点标题已经挤了 4 个元素（类型 Tag + 名字 + 决策 Tag + 驳回按钮），
    加三段文字会挤爆。
  - **「从描述生成结构化字段」按钮**——本期**不做**大模型自动解析存量数据
    （模型编造的三字段「看起来像迁移过了」，比不迁移更危险）。
    替代路径：在编辑弹窗内加一个人工触发的按钮，结果可确认、错了能改。
  - **描述全文检索**——关键词搜索仍只搜功能名，不搜描述也不搜三字段（12.6 已登记）。
  - **三字段的富文本 / 标签化编辑**——本期是三个纯文本框，界面元素用顿号串。
  - **07 / 10 期同类问题**——07 期 `render_target_brief`、10 期
    `_render_linkable_targets` 也只给名字，不给三字段。
  - **拆 `ProjectBaselineTree.tsx` / `ProjectBaselineTreeDialogs.tsx`**——
    两个文件都已超 400 行阈值（`验证约定` §4.3），本期只做加法不重构。

- [x] 06 期其余任务：T87（前端系统设置页 + 05 动态模板下拉 + L1/L2 联调收尾）—— 已完成

- **12 期欠账**（2026-11-26 收官时登记，详见 `specs/12-chapter-link-ai/spec.md` §12）：

  - **引用图真正可视化**（力导向图而非表格）——当前是表格，用户反馈里说的「引用图」
    其实一直没画成图
  - **AI 产出实体边**（`entity`）——需先解决「实体名的规范与校验」问题：
    实体名没有 id 可校验，越界无法判定，12 期只产出章节 → 章节边
  - **置信度阈值筛选**——后端 `list_links` 已支持 `link_type` / `source` 过滤，
    但前端**未暴露**；`confidence` 还没进过滤条件
  - [x] **批量审核 AI 边**（勾选采纳而非直接落库）—— **12.5 期已做**（待评审区 + 单条/批量采纳）
  - [x] **AI 分析结果的可解释性**—— **12.5 期已做**（`rationale` 落库 + 「详情」弹窗展示）

- **12.5 期欠账**（2026-11-27 收官时登记，详见 `specs/12.5-chapter-link-review/spec.md` §12）：

  - **引用图真正可视化**（力导向图而非表格）——沿用 12 期的欠账
  - **AI 产出实体边**（`entity`）——沿用 12 期的欠账（实体名无 id 可校验）
  - **置信度阈值筛选**——`list_links` 支持 `link_type` / `source`，`confidence` 还没进过滤
  - **「驳回」状态与评审人留痕**——本期用「删除」代替驳回；`approve` 审计里有操作者，
    但表上没有 `reviewed_by` / `reviewed_at` 列
  - **批量删除**——本期只做批量采纳

- **11 期欠账**（2026-11-25 收官时登记，详见 `specs/11-nav-tabs-ux-convergence/spec.md` §10）：

  - [x] **修 e2e 既有 flaky**（2026-11-28 已修）：`test_ac_214_process_baseline_full_flow`
    在「文档反推」点 Select 超时——**根因不是「慢」，也不是动画时序**：
    弹窗打开时异步请求文档列表，在数据到达前点开下拉，
    `options` 由 `[]` 变有值触发重渲染 → **下拉被关掉**，之后 30 秒都处于关闭态。
    修法：加载期间 Select 置 `loading` + `disabled`（前端），e2e 补条件等待。
    连跑 3 次 + 全量 e2e 77 passed 稳定。坑位见 §4 第 13 条。
  - **顶层 Tab 支持 URL 记忆**（`?tab=xxx`）——目前切 Tab 不写 URL，刷新会回到「概览」；
    Tab 收敛到 8 个之后这一点更明显
  - **「加入申请」子 Tab 支持审批操作**（当前只读展示，与原「申请」Tab 行为一致）——
    合并进「成员」之后管理员的审批动线短了，但仍然只能看不能批
  - **「成员」Tab 未读角标**（有 N 条待审批申请时提示）——用户目前**只能自己点进去**才知道
  - **「版本快照」表支持按文档筛选 / 导出**

- **09 期欠账**（2026-11-21 开工时登记，详见 `specs/09-automation/spec.md` §13）：

  - 执行器管理（注册节点 / 远程 Agent / Docker / 心跳 / 连通性检测）→ 后续期
  - 凭据管理（全局统一管控，PRD 1.4 原则三）→ 后续期
  - Playwright 执行、HttpRunner / Appium 扫描 → 后续期
  - 趋势视图、报告导出（PDF / HTML / Excel）、分享链接（PRD §5 的 P2）→ 后续期
  - 逐测试函数粒度的执行明细（junit-xml 解析）→ 后续期
  - 资产 ↔ 用例的 1:N 映射 → 后续期
  - 报告的完整追溯链（用例 → 基线版本 → 增量分析结论）——需给 `test_cases` 补基线版本引用列
  - 工作台待办的另外两项：待审批的项目加入申请（02）、待确认的文档版本（03）
  - ~~**流程基线**（PRD 2.4.2 另一个子菜单：场景 / 前置条件 / 操作步骤 / 预期结果）~~ ——
    **已由 10 期 T117 ~ T123 全部落地**（用户 2026-11-21 裁决「跳过」，
    2026-11-22 起补做；见 §5.17 与 `specs/10-process-baseline/收官总结.md`）

- **10 期欠账**（2026-11-24 收官时登记，详见 `specs/10-process-baseline/spec.md` §13）：

  - **增量分析支持流程基线打标**（PRD 2.4.2 流程基线的「标签」）——
    需扩 04 的 `baseline_labels` CHECK + 改 05 的引擎目标类型。**不做的话流程基线
    是「只能手工维护的孤岛」**——建议排第一
  - **流程基线快照保留策略 + 被引用即保护 + 清理候选 + 告警 + 删除留痕**——
    需新增项目列 `process_snapshot_max_count`；04 已有成熟实现可照抄
  - 流程基线的**分点审核**（逐场景批准 / 驳回）——需新的审核明细表
  - 流程基线快照被**测试点 / 用例 / 执行报告**引用后纳入「被引用即保护」
  - 流程基线的**变更历史**与**关联增量分析记录**展示（PRD 2.4.2「基线详情页」）
  - 流程基线的**标签筛选**（PRD 2.4.2「基线检索」的标签维度）
  - 流程基线的 **Excel 导入导出**
  - 场景 ↔ **测试点 / 测试用例**的关联（PRD 未要求，需改 08 的表结构）
  - 场景的**版本筛选**（列表按快照版本过滤）
  - Skill 模式（PRD 2.5）——延续 06 / 07 / 08 / 09，只做直连

- **08 期欠账**（2026-11-21 收官时登记）：

  - **Excel 导入**（PRD 2.4.5 提了「批量导入导出」）——本期只做导出，
    用户裁决「Excel 只做导出」；导入若要做，需先定「导入模板的列定义 + 冲突口径」。
  - ~~工作台「待评审的用例」审计数~~ —— **已由 09 期 T110.5 落地**
    （概览 Tab「我的待办」卡片，含待评审用例 / 待评审测试点 / 待审核基线三项）。
  - 用例版本历史 / 快照——本期定位为可增删改的活文档，PRD 未强制。
  - 用例编号流水（PRD 2.4.5 的编号规则）——本期用自增 id，未做业务编号。
  - Skill 模式（PRD 2.5）：06 / 07 / 08 均只做直连模式，未做 Skill 包 / manifest / 回退开关。

- **07 期欠账**（2026-11-19 收官时登记）：

  - **无基线直接对文档分析**（PRD 2.4.4 输入②）：本期只做「增量结论 + 生效标签」；
    该路径需要先解决「测试点挂到哪个功能」的追溯问题，建议与 08 期用例生成一起评估。
  - ~~工作台「待评审的测试点」计数~~ —— **已由 09 期 T110.5 落地**。
  - 测试点版本历史 / 快照：本期定位为可增删改的活文档，PRD 未强制。
  - Skill 模式（PRD 2.5）：06 / 07 均只做直连模式，未做 Skill 包 / manifest / 回退开关。
  - Token 计费 / 配额：未做。

- PDF 扫描件 OCR（本期只做「无文字层 → 整文单章」降级）

- PDF 表格结构化落库（本期还原成 `a | b` 文本行，与 docx 同构）

- 05 第五期：模板管理 UI 与阈值回填（依赖基准集）

- 修 `tests/projects/` 的 xdist flaky（断言未按项目隔离）

- [x] （2026-11-19）前端「来源类型」筛选下拉值 `'document'` → `'document_derived'`
  （原值让「文档解析」永远 0 条）。新增 e2e
  `test_ac_73_source_filter_document_derived`：走真实「上传 → 生效 → 推导 → 采纳」
  造出 `document_derived` 功能，再验筛选双向命中；`cleanup_e2e_data` 补清理
  `baseline_derives` / `baseline_derive_candidates`。
  验证：后端全量 **864**（串行，exit 0）、e2e **40 passed**、`npm run build` 通过。

- [x] 标签清除原因 6 类枚举与 PRD 2.4.2 不符（`priority_changed` / `duplicate_label`
  应为「基线已调整」/「回溯覆盖」）—— **由 09 期 T111 修复**（含存量数据迁移）

- 基准集与评估脚本（v2.2 §10；05 的召回策略与切分阈值全靠它回填）

---

## 下期规划 / 技术债

> **本节编号约定**：17 期清单用 **`17-1 ~ 17-7`**（**本清单编号**）；
> **18 期新登记项用 `18-A1 ~ 18-D2`（A ~ D 四组 + 组内序号）**，**原「18 期第二阶段」候选转 19 期，编号 `19-E1 ~ 19-E8`（E 组，原登记为 `18-E1 ~ 18-E8`）**；**20 期候选用 `20-A1 ~ 20-A4`**，既有 18 期项沿用原编号（`17-1 ~ 17-7` 等）；
> 下方两张 16 期登记表沿用它们**原有的编号（1~6 / 1~3）**与
> **15.5 / 15.6 期的登记项编号（N11 / N12）**——**几套编号含义不同，勿混排**。

### 18 期 · 候选清单（2026-12-26 · 17 期收官后项目 5 测试登记）

> **来源**：17 期收官后用户在**新建项目 5**（项目 id `32533`，库 `aitest_copilot_v2`）实测暴露 **10 条**问题。
> **2026-12-26 拍板**：**10 条全部进 18 期，不做 18 期前补丁**——理由：17 期刚收官，开补丁会打断收官链 + 额外回归；统一进 18 期一个周期闭环。
> **本清单同时把既有 18 期项并入 A ~ D 四组；只登记、不立修、不改代码。**
> **证据基准**：项目 5 库数据（`baseline_derives 456/457`、`incremental_analyses 13393/13394`、`baseline_new_drafts 2502~2519`、`baseline_labels` 7+2 条、`baseline_modules 22433~22445` / `baseline_functions 22774~22813` / `baseline_feature_points 6623~6658`）+ 代码行号 + `git blame` 结论。

#### A 组：推导模板 / 字段（与「真实模型缺口 1」合并）

| 编号 | 项 | 证据（库数据 / 文件行号 / git blame） | 优先级 | 期望 / 备注 |
|---|---|---|---|---|
| **18-A1** | **1.2 功能描述字段没填**（与既有「真实模型缺口 1」合并；**已登记**） | 项目 5 `derive 457` 的 72 条候选 `function_desc=0`、`api_info=8`（仅功能层）；基线三层实体 `function_desc` 全 NULL；推导模板 V4（`prompt_templates id=3 version_no=4`）输出 JSON 示例只有 `name/description/ui_elements/constraints/expected_results`、未列 `function_desc`/`api_info`（模型按示例输出）；`web/src/pages/BaselineDetailPanel.tsx:142-173` 新增两行但空值整行隐藏（L200-209）、「补充说明」因奇数补 span（L210-219）在第 1/2 行抖动。**17 期收官后项目 5 测试暴露**（17 收官 §8 + 18 期候选已登记） | **P0** | **`0045` 迁移**（不可改 `0044`，R22）在 V4 输出示例补两键 + 真实模型回归；`description` 主描述继续收口到 `function_desc`；**17 期收官后项目 5 测试暴露** |
| **18-A2** | **1.1 推导坏 JSON 容错**（单章重试，不留整次回滚） | 项目 5 `baseline_derives 456`：`failed / LLM_OUTPUT_INVALID / 42s / 0 候选`；同模板同模型 `457`：`succeeded / 58s / 72 候选`；`app/baselines/derive.py:960` 逐章 `parse_modules` 严格解析、`:897/2710-2742` 任一失败整次回滚无重试；`app/llm/json_utils.py:12-18` 明确不做智能修复；`llm_run_logs` 无 `baseline_derive` 留痕。**17 期收官后项目 5 测试暴露** | P1 | 单章失败重试（如 1 次）且**不留整次回滚**；补失败章节/脱敏原始输出留痕；**17 期收官后项目 5 测试暴露** |
| **18-A3** | **1.3 跳转预期层级错位**（模块级 `expected_results` 并入功能级） | 项目 5 章节 `53630`（2.4功能描述）被合并进候选 `1498` 模块「登录」`expected_results=可跳转至四维口袋文件传输和上传界面；可通过手机号验证找回登录密码` → 基线模块 `22434`；登录功能 `22774/22775` 的 `expected_results` 仍只有「登录成功，进入系统。」；`app/baselines/derive.py:1007-1009` 只做 `merge_same_domain_functions` + `mark_suspected_jumps`，无预期结果下沉；模板 V4 规则 10 已在 `prompt_templates id=3 v4`。**17 期收官后项目 5 测试暴露**（17 收官 §5.2 只验「跳转功能不再出现」） | P1 | 模块级跳转预期并入上游功能（登录功能）`expected_results`；**17 期收官后项目 5 测试暴露** |

#### B 组：增量分析链路收口（与「采纳可见性」合并）

| 编号 | 项 | 证据（库数据 / 文件行号 / git blame） | 优先级 | 期望 / 备注 |
|---|---|---|---|---|
| **18-B1** | **3.3 批次下拉刷新 bug**（`finishRun` 不刷新 `batches`，功能坏掉） | `web/src/pages/MatchAnalysisPanel.tsx:778-812` 只在页面挂载拉一次 `fetchMatchBatches`；`finishRun`（L633-666）只重载当前 `tree/rows` + 已分析角标、不刷新 `batches`；`Select disabled={batches.length === 0}`（L1344-1352）；项目 5 首次挂载时为 0 条 → 两轮跑完仍灰、主表只剩末轮 `13394`；库内 `13393`/`13394` 均 `succeeded`，`13393` 仍在（27 active 结果 / 7 标签 / 15 草稿）→ **状态刷新 bug，非单批次禁用、非数据丢失**；`git log`：批次加载来自 `dc33d6c`（15.5 T250），17 期 `51d0ea3`（T292b）只改下拉 options `useMemo`，未动批次加载。**17 期收官后项目 5 测试暴露** | **P1（排 18 期最前）** | `startAnalysis` / `finishRun` 后刷新批次列表，切批次可回看首轮；**17 期收官后项目 5 测试暴露** |
| **18-B2** | **3.2 采纳后可见性 / 结果回执**（**已登记**，并入「采纳可见性」组） | `web/src/pages/MatchNewDraftPanel.tsx:122-126` 固定 `status:'pending'`；`confirmAdopt`（L299-326）采纳成功后 `refresh()` 重拉 pending；项目 5 analysis `13393` 的 15 条草稿 `2502~2516` 全部 `adopted`（`adopted_entity_id 22799~22813`）→ 空表，但行仍在库；15 期 spec P1-2 明确复用 pending 端点；`git log` 该文件 17 期无改动 → 15 期既有设计，无「已采纳」视图/回执。**17 期收官后项目 5 测试暴露** | P1 | 全选采纳后保留可见性 / 结果回执（已采纳 Tab、状态回执或成功数提示），不再一采纳就清空表格；**17 期收官后项目 5 测试暴露** |
| **18-B3** | **2.3 固化语义 / 字段级回写**（**已登记**，并入「固化语义」组） | `app/incremental/impact.py:1125-1221` `review_entities` 只调 `resolve_revision` + `write_labels`，不写基线实体内容；`app/incremental/apply.py:142-174` `resolve_revision` 只建 `submitted` 占位 revision（项目 5 `baseline_revisions 18652` 计数全 0 / `structure_json=null`）；项目 5 `baseline_labels` 写 7 条 active（13393），基线 `baseline_functions 22774/22775...` 内容原样；行级「已固化」由 active 标签命中决定（`MatchAnalysisPanel.tsx:938-946` / `MatchEntityTable.tsx:254-262`）→ 不是回刷失败，是系统没有回刷内容链路。**17 期收官后项目 5 测试暴露** | P1 | 先拍板「固化是否回写基线内容、哪些字段、冲突/审核如何走」，再实现字段级回写；**17 期收官后项目 5 测试暴露** |
| **18-B4** | **2.4 进度条 X/Y 口径**（分子 active 标签去重 / 分母主表行数，先拍板） | `web/src/pages/MatchAnalysisPanel.tsx:927-930` 分子=`appliedLabels` 中 `status==='active'` 条数；L1593-1613 分母=`rows.length`；`app/incremental/service.py:3206-3216` 按 `(target_type,target_id)` 建 `by_target`，`apply.py:320-330` 同目标去重；项目 5 `13393` 主表 12 行 changed → 7 条标签（目标 22777/22775/6644/22774/22776/22779/22778）= **7/12**；`13394` 10 行 → 2 条（22790/22810）= **2/10**；15.6 spec AC-447 只钉了 N 与 `applied-labels` 一致、从未要求 X=Y。**17 期收官后项目 5 测试暴露** | P1 | 先拍板口径（分母改「去重后目标数」或分子改「已固化行数」），再改 UI + e2e；**17 期收官后项目 5 测试暴露** |
| 既有 | 17-1 / 17-7 `graph_path` 落点解耦与配套；17-2 Tab②跨批次聚合（「跨批次采纳归属哪一批」语义待拍板）；17-3 跨版本/跨文档聚合；17-4 测试点分析跨批次累加；17-6 护栏判定条件收窄；累加视图改判补字段（`MatchAggregateRowOut` 补 `overridden`/`guard_handled`，契约 37→38） | 既有 18 期项（17 期收官总结 §8 / 17 期候选清单），本次**并入 B 组**、原口径保留不改 | 既有 | 17-5 基线快照老化仍保留为独立既有项，不并入本次 10 条 |

#### C 组：模块归属 / 语义补全（与「模块名推导闭环」合并）

| 编号 | 项 | 证据（库数据 / 文件行号 / git blame） | 优先级 | 期望 / 备注 |
|---|---|---|---|---|
| **18-C1** | **3.1 模块名归属错**（分享类硬挂「文件传输列表」） | 17-15 T290a 在 `app/incremental/match_semantic.py:236-247` `build_semantic_prompt` 追加「基线已有模块名（优先复用）」+「优先复用清单中的名字」；项目 5 `13393` 的 15 条新增草稿 `parent_module_name` 全是基线已有模块（`文件传输列表`×13、`登录`×1、`运行环境`×1），匹配结果 `820~832` `target_module_name=null`、理由称「基线没有对应模块」但草稿被补成 `文件传输列表`（`module_name_source=confirmed`）；17 收官 §5.2 只验 `parent_module_name` 非空（7/7），未验归属正确；库内无字面「文档分享」实体（对应该批分享类实体）。**17 期收官后项目 5 测试暴露** | P1 | **按排查表纠正：只做语义归属修正**（无对应业务模块时留空或新建，不硬挂相近已有模块）；**「模块基线已有→对应实体应进实体匹配结果」口径不成立**（如 `/logout` 挂「登录」、强制 HTTPS 挂「运行环境」都属合法新增），不按字面实现；**17 期收官后项目 5 测试暴露** |
| 既有 | 真实模型缺口 2：接口章仍抽模块「文件」+ 中文名接口型功能（1.6 上传 vs 上传文件并存） | 17 期收官 §5.1 / §8 已登记；`is_interface_function` 只认 `/path` 形态、规则 13 对接口章仍被模型部分忽略；本次**并入 C 组**（与模块名推导闭环合并） | 既有 | 评估中文接口型功能兜底识别 / 加强规则 13；真实模型回归需新迁移升版（不可改 0044） |

#### D 组：呈现可读性（与「存量可读性整改」合并）

| 编号 | 项 | 证据（库数据 / 文件行号 / git blame） | 优先级 | 期望 / 备注 |
|---|---|---|---|---|
| **18-D1** | **2.2 裸 ID `#6623`**（R19 违规，`MatchTraceDrawer.tsx:319` 中文化，候选清单不删） | `web/src/pages/MatchTraceDrawer.tsx:319` 直接渲染 ``[${item.target_type} #${item.target_id}]``（英文枚举 + 裸 ID）；`git blame -L 300,340` 该行归属 `870274fc`（**15.6 T263，2026-12-19**），**17 期未改 → 不是 17 期回归**，但属 **R19 存量违规**；PROGRESS「17-10 全界面自查结果」#1 / 17 收官 §7 已登记（只登记不修）；T294 可读性 e2e 因候选清单默认折叠未展开。**17 期收官后项目 5 测试暴露**（复核暴露） | **P0** | Tag 中文化（如「功能点 · 账号登录」/「功能 · xxx」），去英文枚举与裸 ID；**候选清单保留不删**（15.6 证据存档：模型本轮看到的候选清单 + 命中高亮，用于复核判定依据）；**17 期收官后项目 5 测试暴露** |
| **18-D2** | **2.1 来源列语义混用 + 「不改判」旧文案**（拆「模型判定 + 独立提示列」） | `web/src/pages/MatchEntityTable.tsx:343-377` 「来源」列直接按 `guard_note` 渲染 `MATCH_GUARD_TAG`；`web/src/pages/matchMeta.ts:241-242` tooltip 文案含「（不改判）」，`git blame` 归属 `ae7ac984`（**15.5 hotfix，2026-12-16**，非 17 期新增）；`matchMeta.ts:284-293` Tag 文案「建议人工确认」由 `323b6851`（**17 期 T292a / 17-16 D8③**）改入；实际语义=模型判定 + 护栏提示。**17 期收官后项目 5 测试暴露** | P1 | 拆「来源=模型判定」+ 独立「提示」列（护栏提示 / 置信度偏低 / 已人工改判），去掉「（不改判）」旧措辞；**17 期收官后项目 5 测试暴露** |
| 既有 | 17-10 存量可读性整改 6 组（PROGRESS「17-10 全界面自查结果」） | 17 期收官 §7 / PROGRESS 17-10 清单：① 详情抽屉候选清单 `[function #id]`（即 18-D1）② `章节 #id` 兜底 ③ `matchMeta` 回退裸 ID ④ 详情页顶栏 `项目 #id` 直开兜底 ⑤ 各抽屉/下拉 `#id` ⑥ 枚举未识别值兜底；本次**并入 D 组** | 既有 | 2.2 = ① 的具体落地；其余 5 组保留；存量/flaky 红 7 条（17 收官 §7）继续挂账，不属本次 10 条 |

#### 与既有 18 期项合并说明

- **A 组**：合并既有「真实模型缺口 1（V4 推导 JSON 示例未列 `function_desc`/`api_info` 致真实模型未填）」= **18-A1（1.2）**，升版走 `0045` 迁移。
- **B 组**：合并「采纳可见性 / 固化语义」= **18-B2（3.2）/ 18-B3（2.3）**；既有 18 期项 `17-1` / `17-7`（`graph_path` 落点解耦与配套）、`17-2`（Tab② 跨批次聚合）、`17-3`（跨版本/跨文档聚合）、`17-4`（测试点分析跨批次累加）、`17-6`（护栏判定条件收窄）、**累加视图改判补字段**（`MatchAggregateRowOut` 补 `overridden`/`guard_handled`，契约 37→38）均归入 B 组；`17-5` 基线快照老化保留为独立既有项。
- **C 组**：合并既有「模块名推导闭环（17-15 T290a）」= **18-C1（3.1）**；既有「真实模型缺口 2（接口章仍抽模块「文件」+ 中文接口型功能，1.6 上传/上传文件并存）」并入 C 组。
- **D 组**：合并既有「17-10 存量可读性整改 6 组」；**18-D1（2.2）** 即存量清单 #1，**18-D2（2.1）** 并入 D 组。
- **优先级汇总（本次 10 条）**：P0 = 1.2（18-A1）、2.2（18-D1）；P1 = 1.1（18-A2）、1.3（18-A3）、3.3（18-B1，**排 18 期最前**）、3.2（18-B2）、2.3（18-B3）、2.4（18-B4）、3.1（18-C1）、2.1（18-D2）。

### 19 期 · 候选清单（2026-12-30 · 项目 6/7 测试登记；原「18 期第二阶段」）

> **来源**：18 期第一阶段收官后，用户在**项目 6（id `32534`）/ 项目 7（id `32535`）** 实测暴露 **8 条**问题（1.1 / 1.2 / 1.3 / 2.1 / 2.2 / 2.3 / 3.1 / 4.1），另将「两次调用大模型（第一次分章节分析、第二次对第一次结果全局归并）」作为 **P2-1 候选方案 B** 登记（与既有方案 A 一起在 19 期方案稿对比）。
> **期号变更（2026-12-30 拍板）**：原登记为「18 期第二阶段」，因 18 期已收官，**正式改由 19 期承接**；原 `P2-1 ~ P2-3` 保留原 ID 作溯源，一并转 19 期。**仅变更期号，登记内容与评估结论不变。**
> **编号**：`19-E1 ~ 19-E8`（E 组 = 19 期候选；原编号 `18-E1 ~ 18-E8`，仅期号变更）；**只登记、只评估、不立修、不改代码**。
> **证据基准**（库 `aitest_copilot_v2`）：项目 6 `baseline_derives 459`（文档 `24773` 基础需求文档）+ `incremental_analyses 13396`（文档 `24774` 需求变更说明书 V1.1），项目 7 `baseline_derives 460`（文档 `24775` 同一份基础需求文档）+ `baseline_modules 22446~22463` / `baseline_functions 22814~22879` / `baseline_new_drafts 2526~2541` / `audit_logs 66300、66305` + 代码行号。

| 编号 | 项（用户反馈要点） | 证据 / 评估（根因） | 优先级 | 建议 / 备注 |
|---|---|---|---|---|
| **19-E1** | **1.1 登录模块已有「扫码登录」，又单独推导出空模块「二维码登录」**（模块下无功能） | 项目 6 `459`：模块 `22446 登录` 下已有 `22814 扫码登录 / 22815 账号密码登录 / 22816 找回密码 / 22817 登录 / 22878 /logout`；模块 `22449 二维码登录` **0 功能**，`function_desc`/`api_info`（`/qrlogin`）挂在模块级。项目 7 `460` 同文档：无空模块，`22842 二维码登录` 是 `登录` 下的功能。代码：`derive.py::_MergedTree.add`（L460-547）只按归一化同名合并；`merge_same_domain_functions`（L704-808）只处理「接口路径型」功能；`DOMAIN_ALIAS["qrlogin"]="二维码登录"`（L581-590）只用于接口归并；**无空模块剪枝 / 模块级内容下沉 / 同域模块合并后处理** | **P1** | 模型逐章独立输出 + 代码无空模块兜底；与 19-E3 同源。方向：空模块不落库或合并同域模块（通用规则，不硬编码「二维码登录」）；模块级内容下沉需拍板。归19 期方案稿统一设计 |
| **19-E2** | **1.2 「文件」模块全是中文名接口功能，与「网盘」模块并存**（文件模块下是新建/移动/删除/上传/下载/搜索文件接口） | 项目 6 `459`：模块 `22447 网盘` 含 6 个业务功能（文件上传/文件下载/文件传输列表/文件分类/文件排序/搜索）；模块 `22448 文件` 含 6 个中文名接口功能（`22824 新建文件夹`~`22829 搜索文件`，均带 `api_info` 分点）+ 2 个误挂功能（`22877 传输层`、`22879 强制HTTPS…`）。代码：`is_interface_function`（`derive.py:606-631`）要求功能名 `/xxx` 形态（`_looks_like_api_path`），中文名接口功能不命中 → `merge_same_domain_functions`（17-12 兜底）不触发；V5 模板规则 13 模型侧未遵循。**与既有「真实模型缺口 2：接口章仍抽模块「文件」+ 中文接口型功能」同源**（本次为真实模型新证据） | **P1** | **并入既有「真实模型缺口 2」（C 组既有项）**，不重复建项；方向：模型主判（规则 13）+ 兜底评估（`is_interface_function` 是否扩中文名接口型，属 P2-3 缩窄/兜底问题）；误挂的 `传输层/强制HTTPS` 归模块归属（C 组） |
| **19-E3** | **1.3 同一文档在项目 6 / 项目 7 两次推导模块结构不一致**（项目 6 有「网盘」+ 空「二维码登录」；项目 7 无「网盘」，上传/下载/文件传输列表/文件分类/文件排序/搜索各自成模块） | `459`（项目 6，`document_id 24773`）vs `460`（项目 7，`document_id 24775`，同名《Matrix系统说明书_基础需求文档》）：同模板 `template_id=3` 同 `template_version=5`、同模型 MiniMax-M3；`459` = 6 模块 / 24 功能 / 14 功能点（登录/网盘/文件/二维码登录/WEB攻击防御/数据库系统安全）；`460` = 11 模块 / 26 功能 / 7 功能点（登录/上传/下载/文件传输列表/文件分类/文件排序/搜索/文件夹操作/文件操作/WEB攻击防御/数据库系统安全）。`derive.py:1012-1055` 逐章 N 次调用（processed 18）；`_render_chapter_context`（L263-293）只给**相邻章标题 + 已产出模块名（上限 20）**，不给已产出功能/功能点；`openai_compat.py:12-13` 明确**不传 temperature**、无 seed → 同输入输出不稳定；跨章归并仅靠 `normalize_name` 同名 + 有限 `DOMAIN_ALIAS` | **P1** | **归 P2-1 两方案对比**（方案 A 跨章上下文给完整功能列表 vs 方案 B 两次分析全局归并）+ 可复现处理；见下方「P2-1 候选方案对比」。不改代码 |
| **19-E4** | **2.1 回写后实体名后出现「已固化」Tag，语义不明** | `MatchEntityTable.tsx:258-267` 行级【已固化】Tag 命中口径 = `applied-labels` 中 `status==='active'` 的 `(target_type,target_id)`（15.6 T267 AC-448），原义「匹配结论已应用（标签生效）」；18 期 T303a/T303b 回写后同一 Tag 继续展示，用户理解为「内容已固化/已回写」，与 T302 采纳回执、T303b「已应用 N 条变更并回写字段」提示并存 → 语义混叠 | **P2** | 呈现可读性：改名（如「已应用」）/ 加 Tooltip 说明 / 拆分「已应用结论」与「字段已回写」状态；19 期方案稿拍板文案，不动数据口径 |
| **19-E5** | **2.2 回写后返回功能基线需刷新才显示；且区分不了新增/原有、区分不了来自哪个文档** | ① **刷新 stale**：`ProjectDetailPage.tsx:193-253` 顶层 Tabs 切换不卸载（L50 注释「Tabs 切走不卸载」），`baselineKey` 只传给 `ProjectBaselinesTab`（版本快照，L231）；`ProjectBaselineTree.tsx:198-201` 仅挂载 / `projectId` / `statusFilter` 变化时 `reload()` → 从增量分析切回基线管理看到旧值，浏览器刷新才更新。② **来源缺失**：`apply.py:180-231` 四字段以纯文本「换行追加」/`function_desc` 覆盖写回，`baseline_functions`/`baseline_feature_points` 无逐行来源列；新 revision `structure_json` 留空（T303a M1），仅 `audit_logs` JSON 留痕 → 界面分不清哪行来自推导文档 `24773`、哪行来自增量文档 `24774`，也分不清新增/原有 | **P1** | ① 属真实刷新缺陷：切回基线 Tab / 回写成功后应 invalidate + refetch（事件或版本计数）；② 逐行来源/新增标记需数据模型设计（加列/新表或结构化 provenance），19 期方案稿拍板；与 19-E6 同组 |
| **19-E6** | **2.3 回写覆盖基线有效信息（真实缺陷）**：账号密码登录原「接口信息」分点（`/login`、POST、username/pwd、cookie/username/dirlist）回写后变成「登录失败响应应包含…」 | **用户报告 + 库核查（审计 66300 `baseline.function.update` 22815）**：回写前 `api_info=null`、`function_desc="用户输入账号和密码完成登录。"`、`version_no=1`；回写后 `api_info="登录失败响应应包含账号或IP维度的剩余失败次数、剩余锁定或限流时长及对应状态。"`、`function_desc="处理账号密码登录失败，同步执行账号锁定与IP限流…"`、`constraints` 新增、`expected_results` 换行追加、`version_no=2`。**`/login` 分点接口信息实际在模块 `22446 登录` 且未被改写**（项目 5 在功能 `22777 账号登录`）；`22815` 回写前功能级 `api_info` 为空。**成立点**：`apply.py:215-231 plan_writeback_field` 对 `function_desc` 确认后整段替换（原描述丢失）；模型把**约束型句子**抽进 `api_info`（字段语义错配、无校验）；模块级/功能级接口信息分裂 + 界面无来源/新旧标记 → 用户感知「增量完全覆盖基线」 | **P0** | **回写真实缺陷（本期新交付链路）**：① 不得整段丢弃原有效信息（`function_desc` 也需保留原值 + 追加/改写 diff，或可对比可回滚）；② 回写前字段语义校验/限制（`api_info` 只收接口型内容）；③ 确认弹窗展示「覆盖前后 diff + 将丢失内容」；④ 模块级 `api_info` 下沉/继承规则拍板；⑤ 新 revision 可回溯（当前 `structure_json` 留空）。19 期方案稿优先处理 |
| **19-E7** | **3.1 新增实体采纳时选错模块，功能基线界面无法从实体侧发起迁移**（只能先从模块选目标模块，再选功能） | 项目 6：草稿 `2539 传输层`、`2541 强制HTTPS…`（`parent_module_name` 为 NULL）被采纳成功能 `22877`/`22879`，挂在 `22448 文件` 模块下（用户反馈「选错已有模块」相符）。前端：`ProjectBaselineTreeDialogs.tsx:560-629 MigrateModal` 入口在模块节点菜单「迁移功能」（`baselineTreeNodes.tsx:266-269`），表单顺序「目标模块 → 要迁移的功能」；功能节点菜单（`baselineTreeNodes.tsx:321-345`）只有 新增功能点/编辑/标签/删除，**无「迁移」**；功能点层级无迁移入口。后端：`router.py:168-180` / `service.py:1201 migrate_functions` 只支持「按模块批量迁移功能 id 到目标模块」，不支持功能点单独迁移 | **P1** | 功能节点（及按需功能点节点）增加「迁移」入口：选实体 → 选目标模块（/目标功能）；后端复用 `migrate_functions` 或扩点级迁移；审计沿用 `baseline.module.migrate`；不改数据模型优先 |
| **19-E8** | **4.1 「未命中与丢弃」表格是空的，但「本轮过滤候选」下拉有数据**（过滤掉的为何不算未命中/丢弃） | `incremental_analyses 13396` stats：`match_discarded_count=0` / `match_discarded=[]`；`match_filtered_count=175` / `match_filtered` 175 条；主表 27 实体 / 38 候选 / 16 new / 11 changed。代码：`matcher.py:497-529` 分桶（候选侧过滤码 → `match_filtered`；其余 → `match_discarded` 真失败）；前端 `MatchDiscardedPanel.tsx:219-236` 16 期 T279（D15）把两类分离、折叠过滤候选，17 期 T293 加解释句（L280-294），但 Tab 名仍叫「未命中与丢弃」、主表只渲染 `match_discarded`（L264、L313）→ 命名与内容不一致导致误解 | **P2** | 无数据丢失，属信息架构/命名口径：拍板改 Tab 名（如「丢弃与过滤」）/ 主表合并两类 +「类型」列 / 空态给出过滤候选摘要与展开入口；同步 e2e 与文案 |

**优先级汇总（本次 8 条 + P2-1 候选方案）**：**P0 = 19-E6（2.3 回写覆盖，真实缺陷）**；**P1 = 19-E1、19-E2（并入既有真实模型缺口 2）、19-E3（归 P2-1 对比）、19-E5、19-E7**；**P2 = 19-E4、19-E8**。

#### P2-1 候选方案对比（2026-12-30 追加登记；已拍板 A+B，见 19 期方案稿 §3.0.1）

> 背景（19-E3）：同一文档两次推导结构不一致，根因之一是**逐章 N 次调用 + 跨章上下文只给相邻章标题与已产出模块名**，且 provider 未固定 temperature/seed。

| 方案 | 做法 | 调用次数 | 优点 | 风险 / 待评估 | 合规 / 前置 |
|---|---|---|---|---|---|
| **方案 A（既有 P2-1）** | 每章 prompt 的跨章上下文从「相邻章标题 + 已产出模块名」升级为**完整功能列表（模块→功能→功能点）**；不新增调用 | **N 章 = N 次**（不变） | 无新增成本/时延；符合现行 R28；实现面小 | prompt 预算随结构增长，需评估截断策略（现 `max_chars` 先截上下文再截正文）；不解决模型非确定性（未固定 temperature/seed）；跨章结构分歧只能靠模型自觉 | **不改 R28**；单测：上下文含三层 + 真实模型复跑验证 |
| **方案 B（用户 2026-12-30 提出）** | **两次阶段分析**：阶段 1 仍逐章分析（N 次），阶段 2 把阶段 1 的结构化结果整体再交模型做**全局归并/去重/模块层级重整**（+1 次） | **N + 1 次**（阶段 2 固定 1 次） | 全局统一模块/功能归并，直接针对空模块、同域分裂、模块命名不一致；结构一致性更可控 | 需 **R28 豁免**（参照 R42 写法登记豁免与调用数审计）；阶段 2 输入 token 预算/截断（全量结构摘要）需评估；阶段 2 失败/非法时降级策略（保留阶段 1 结果标 partial 或重试）需拍板；仍受模型非确定性影响 | **增加 1 次调用需 R28 豁免 + 可复现处理**（temperature=0/固定 seed/记录模型参数与输入摘要，provider 不支持时在验收中显式记录）；方案稿对比 A/B 后拍板 |

> **排期归属**：8 条候选均转 **19 期**承接（`19-E1 ~ 19-E8`，不进入 18 期第一阶段 T295 ~ T305 通过条件）；原 `P2-1 ~ P2-3` 保留原 ID 作溯源、一并由 19 期承接；P2-1 已拍板 **A+B**（见 19 期方案稿 §3.0.1）。**不动 18 期第一阶段已验收代码**。

#### 19 期追加：D15 功能点变化/失效处置（2026-12-30 方案评审拍板 · 选 A 最小闭环）

> **来源**：19 期方案评审提出「增量回写导致基线功能点失效/变化怎么处理」→ **D15 拍板 = A（进 19 期，最小闭环，不自动失效）**。
> **落点**：19 期方案稿 §3.7（D15 口径）/ §7.8（AC-542 / AC-543）/ §12（T325a / T325b）；**后端零改、零迁移**（复用既有功能点 PATCH，前端补入口/弹窗/提示）；红线沿用 R19 / R20 / R29 / R30（不新增红线编号）。

| 编号 | 内容 | 落点 | 优先级 |
|---|---|---|---|
| **D15** | **功能点变化/失效处置 = A（不自动失效）**：① 内容变化沿用回写（保留+追加+provenance，点 id 不变）；② 功能点草稿采纳同名/明确映射防护（合并到已有点 / 仍新建 / 取消；合并→写旧点、不新建）；③ 功能点菜单「归档（标记失效）」→ PATCH `status='archived'`（保留行/provenance/审计/历史标签；默认隐藏或置灰；仅显式删除才物理删）；④ 归档/删除影响提示（被 N 个生效标签引用 / 下游测试点将不再引用） | **AC-542**（采纳同名防护）/ **AC-543**（归档入口 + 影响提示）；**T325a**（采纳防护）/ **T325b**（归档入口），各 ≤5 文件、插在 T324 收官前 | P1（同 19-E6/E5 链路闭环） |

> **不做（登记 20 期候选，见下）**：自动失效（变更文档说下线→自动 deprecated；不选因「未命中≠失效」）；旧行失效/取代关系 + 版本留痕；功能点合并的完整结构写路径（新点 + 旧归档指向新 + 下游重新关联）；功能点换父（需新端点 + 下游影响）。

### 20 期 · 候选清单（2026-12-30 · 19 期方案评审 D15 追加登记）

> **来源**：19 期方案 D15 拍板「选 A 进 19 期、只做最小闭环」，以下 4 项**明确不做进 19 期**，登记 20 期候选（**只登记、不实现、不改代码**）。
> **编号**：`20-A1 ~ 20-A4`；对应 19 期方案稿 §2.2 N9~N12 / §3.7 / §14.6 边界声明。

| 编号 | 项 | 为什么 19 期不做 / 前置 |
|---|---|---|
| **20-A1** | **自动失效**（变更文档说下线 → 自动 `deprecated`） | **未命中 ≠ 失效**：增量只从变更文档抽实体，无「基线有、新文档没提」的删除信号；变更文档常只覆盖增量章节，自动失效会误杀。前置：需权威删除信号 / 模型「明确下线」判定 + 人工确认策略 |
| **20-A2** | **旧行失效/取代关系 + 版本留痕** | 19 期只做「保留 + 追加 + provenance 高亮」，旧行由用户编辑处理；要做需定义行级状态（原行/新增行/被取代行）、版本号与展示（功能点当前无 `version_no`） |
| **20-A3** | **功能点合并的完整结构写路径**（新点 + 旧归档指向新 + 下游重新关联） | 19 期只做「采纳同名防护 → 合并到已有点 / 仍新建 / 取消」；完整合并需新结构关系（旧点→新点指向）、下游测试点/用例重新关联与审计 |
| **20-A4** | **功能点换父**（移到别的功能） | 19 期 E7 仅做「功能节点迁移到目标模块」（复用既有 migrate 端点）；功能点换父需新端点 + 下游影响机制 + 审计口径 |

### 16 期 · 方案已定稿 → 已收官（2026-12-22 定稿 / 2026-12-24 收官）

> **2026-12-24 更新**：16 期 **T272 ~ T282 全部完成并收官**，收官总结见 `specs/16-baseline-first-ux-and-derivation/收官总结.md`。
> 下表是**定稿时的方案存档**（S6' → S5 → S1 → S4 → S2 → S3 全部已落地）。

> **16 期方案稿**：`.trae/documents/16-baseline-first-ux-and-derivation.md`
> （**已拍板**，含三次修订：REV-1~REV-10）。
> **本期做 6 件事**，修复顺序 **S6' → S5 → S1 → S4 → S2 → S3**：

| S | 内容 | 对应问题 | 优先级 |
|---|---|---|---|
| **S6'** | 实体抽取质量（实体名从整段正文收敛为短名 ≤ 20 字） | 2.3 / 2.4 根因、2.1 上游、S2 前置 | **P0** |
| **S5** | 匹配模板契约补 `matched_target_id` / `matched_target_type` | **2.1 直接原因** | **P0** |
| **S1** | 文档推导归并（模块层 + 功能层合并键改归一化） | 4 | **P0** |
| **S4** | 丢弃面板可读性 + 分页 + 计数一致 + **两类丢弃分离（D15）** | 2.2 ~ 2.5 | P1 |
| **S2** | 新增实体「所属模块」呈现（干净名 + 「AI 推导」独立标记 + 行内预填） | 1.1 / 1.2 / 1.3 | P1 |
| **S3** | 工作区布局（项目内隐藏左侧导航栏 + 顶部【返回我的项目】） | 3 | P2 |

**16 期关键事实（真实数据实测，`aitest_copilot_v2` · analysis 13388）**：
用户分析 3.7 章那一轮**丢弃 135 条**，其中
**候选剔除 122 条（正常过滤）**、**实体丢弃 13 条（真失败，`target_id` 全为 `None`）**；
**13 条真失败的直接原因是库中生效的匹配模板（`version_no=2`）输出契约只有 5 个键**，
模型**压根没被要求交 id**。→ **契约补键（S5）是 Tab ① 全空的直接原因**，
**实体名短名化（S6'）是它的上游**（模型看到整段正文时也判不准该指哪个功能）。

### 17 期 · 候选清单（2026-12-22 · 16 期方案定稿时收口）

> **来源**：16 期方案稿附录 B「17 期候选清单」。
> **16 期已登记的 6 项中，1 项留在 16 期做（= S5），5 项移出**；
> 另加 16 期新移出的「护栏判定条件收窄」与 15.6 期技术债第 3 条。

| # | 项 | 期望 | 前置 / 备注 |
|---|---|---|---|
| **17-1** ⏸→18 | **`graph_path` 落点解耦** | 让结果行能记**扩散命中章**的传导链路（而不是恒为分析根）→ ④段逐跳置信度在真实链路上有数据 | **前置：16 期的 S5 + S6' 已上线、真实链路已有结果行**（`graph_path` 是结果行上的字段，没有结果行就无处记录）→ **应与 16 期同期或紧随其后**。详见「技术债」小节第 3 条 |
| **17-2** ⏸→18 | **Tab ②【新增实体】的跨批次聚合** | 新增实体也能跨批次累加看 | **先定「跨批次采纳归属哪一批」**（草稿有采纳 / 丢弃的生命周期） |
| **17-3** ⏸→18 | **跨版本 / 跨文档聚合** | 聚合范围从「一版文档 ⟷ 一版基线」放开到「多版文档 ⟷ 多版基线」 | 届时【来源版本】列可升级为【来源文档】；**前置：17-2 的语义先定** |
| **17-4** ⏸→18 | **测试点分析也支持跨批次累加视图** | 07 期测试点分析也像精准比对一样支持跨批次累加 + 来源批次 / 来源版本列 | 聚合查询在 `app/incremental/aggregate.py`（**不写死在 `match_router.py`**），16 期可搬迁复用 |
| **17-5** ⏸→18 | **基线快照老化机制** | `baseline_snapshots.is_active` + 定期清理 | **清理策略未定**（谁该被删、删到哪一层）——**架构决策，不该混进 UI 纠错期**。详见「技术债」小节第 1 条 |
| **17-6** ✅本期 | **护栏判定条件收窄** | 候选名含运维词 **且** 所属模块也是运维域才剔除；模块无法判定时默认不剔除（宁可漏过不可静默砍掉） | **16 期新移出**（原 S5'）。**实测证明护栏剔除从业务域角度是对的**（被剔的 10 个候选全在「WEB攻击防御手段」「数据库系统安全」模块下）→ 它是**「减少无谓剔除」的优化，不是修复误伤**；**等积累更多真实样本后再评估**。⚠️ 不建议「加白名单」（会无限膨胀）。**2026-12-24 拍板留在本期**，与 **17-16**（人工改判入口 / 护栏提示呈现）同批 |
| **17-7** ⏸→18 | **`graph_path` 配套**：扩散路径排除根章 vs 结果行 `root_chapter_id` 恒为分析根的解耦 | 让结果行记**扩散命中章**的链路（需要「实体归属章」与「传导链落点」解耦） | 15.6 期技术债第 3 条的另一半，**与 17-1 是同一问题的两面**，**同批做** |

> **17-1 / 17-7 有强前置**（依赖 16 期的 S5 + S6'）；**其余 5 项无前置**，可独立排期。
>
> **⚠️ 2026-12-24 更新（17 期范围拍板 · 用户）**：本期聚焦「**三组新增 + 可读性组**」，
> **17-1 ~ 17-5 + 17-7 推迟到 18 期**——聚合 / `graph_path` 解耦 / 快照老化
> **与本期用户新提的 13 条问题无关**，且 17-2 的「跨批次采纳归属哪一批」语义仍需先拍板。
> **17-6 留在本期**（与 2.1 的护栏呈现 / 改判入口同批拍板）。
> **17-8 ~ 17-10 + 新增 17-11 ~ 17-17 = 本期全部范围**（见下方三个新增分组）。
>
> **推迟项的状态标注**：下表中 17-1 ~ 17-5 / 17-7 六行**均标注 ⏸ 推迟 → 18 期**，
> 原内容**一字未删**（保留 16 期定稿时的原口径与前置条件，18 期直接接手）。

#### 分组：全界面可读性（内部码禁露）（2026-12-24 · R19 固化）

> **规则正文**：见 `specs/验证约定.md` §7（**R19**，全期、全界面生效），此处只登记整改项、不重复正文。

| # | 项 | 现状 / 问题点 | 整改期望 | 前置 / 备注 |
|---|---|---|---|---|
| **17-8** | **护栏 tooltip 原码整改（`constraint_keyword_hint`）** | `web/src/pages/MatchEntityTable.tsx` 来源列 3 处 `Tooltip title={row.guard_note}` 直接展示原码（`constraint_keyword_hint` / `forced_modify_by_constraint_keyword` / `MATCH_LOW_CONFIDENCE`）；`web/src/pages/MatchTraceDrawer.tsx` 护栏留痕段落也追加显示 `（${note.code}）` | Tooltip / 详情面板**只展示中文说明**（复用 `MATCH_GUARD_NOTE_LABEL` 中文），不再挂原码；原码仅留库（`guard_note` / 接口字段）；同步改 `tests/e2e/test_incremental_legacy_migrated_ui.py` 中引用原码的断言 | 需先 grep 全部 UI 引用点与 e2e 断言；`matchMeta.ts` 的未知码兜底也要按 R19 收口（不再显示裸码） |
| **17-9** | **16 期 AC-465 回溯（丢弃码 Tooltip 原码）** | 16 期 T279 按「中文 + 悬浮看原码」实现：`web/src/pages/MatchDiscardedPanel.tsx` 丢弃码 `<Tooltip title={value}>` 挂原码（`MATCH_TARGET_OUT_OF_CANDIDATES` 等），与 R19「Tooltip 只展示中文说明」冲突 | 丢弃码 Tag 仍显示中文，Tooltip 改为**中文说明**（不再挂原码）；同步回溯 `tests/e2e/` 中 AC-465 的「悬浮可见原码」断言；原码仍保留在接口 / 库中可查 | **不写进 16 期 tasks.md**（已收官），只在 17 期整改；AC-465 的口径变更需在 17 期 spec 中登记 |
| **17-10** | **全界面自查 TODO（内部码 / 裸 ID 禁露）** | 尚未做全界面排查：需逐一核对主文本、Tooltip、详情面板、抽屉、弹窗、表格单元格是否出现大写枚举 / 下划线机器码 / 裸 ID | 按 R19 逐界面排查并产出整改清单（至少覆盖 `matchMeta.ts`、`MatchEntityTable.tsx`、`MatchTraceDrawer.tsx`、`MatchDiscardedPanel.tsx` 及项目 / 基线 / 测试点 / 用例等页面）；每处整改配 e2e 断言「界面不出现大写枚举 / 下划线机器码」；裸 ID 一律补可读名称，查不到显示「—」 | **TODO**；排查结果回填本分组 |

#### 分组甲：基线结构语义纠错（推导口径 + 详情呈现）（2026-12-24 · 用户新提 1.1 ~ 1.6）

> **来源**：16 期收官后用户在**项目 4**（项目 id `32532`）实测提出的 1.1 ~ 1.6 共 6 条。
> **真实数据佐证**：项目 4 库内 `baseline_modules` 10 个 / `baseline_functions` 27 个 / `baseline_feature_points` 31 个；
> `baseline_derive_candidates`（derive id `454`）共 68 条候选；`incremental_analyses` id `13390`（27 实体 / 58 候选 / 12 changed / 2 affected / 13 new）。

| # | 项 | 现状 / 问题点（根因） | 整改期望 | 前置 / 备注 |
|---|---|---|---|---|
| **17-11** | **描述字段语义回正**（1.1 / 1.2） | `description` 在 12.7 期被降级为「补充说明」（`BaselineDetailPanel.tsx` 的 `appendDescription` 固定追加为最后一行），但**推导模板规则 7 仍在让模型把概述 / 操作 / 接口路径塞进 description**（`0042_match_template_v3.py` 的「7. description 填上面三项都装不下的补充信息」）→ **模板口径与 UI 语义相反**。实测：功能点「账号登录」补充说明 = `通过 /login 接口登录。`；功能「文件下载」补充说明 = `通过"下载"按钮或右键菜单下载文件。`（与「界面元素」重复） | ① 推导模板规则 7 收口：`description` **只放补充信息**（性能 / 兼容性 / 补充说明）；概述与主要操作归入「界面元素 / 约束条件 / 预期结果」；**接口路径归入「约束条件」**（与请求方式 / 请求数据 / 返回数据并列）；② 复核 `match_semantic` 的「不要输出接口路径」口径与新规则不冲突；③ 已推导的存量对象**不批量回填**（铁律：不改历史数据），只保证新推导不再犯 | 改的是**模板正文**（`prompt_templates` 表）→ 需新迁移；与 17-12 的接口归并口径**写在同一份迁移里**（一次升版） |
| **17-12** | **接口实体不独立成功能 + 同域归并**（1.5 / 1.6） | 三条叠加：① **推导引擎不区分章节类型**——「第四章 接口设计」是接口表，被当普通章节抽结构 → 每行接口 = 一个「功能」+ 一个「功能点」（接口名 → 功能点、接口用途 → 功能）；模板**无任何一条说"接口不独立成功能"**。② **接口章概述句被当模块名**——"提供文件的新建、移动、删除、上传、下载和搜索接口" → 模块「文件」，于是 `/file/upload` 落到「文件」下而业务侧「上传」在「上传」模块下 → **同域分裂**。③ **归并键过窄**——`normalize_name` 只循环剥类型后缀（词表无「文件」）→「上传」核心名=上传 ≠ 「上传文件」核心名=上传文件 → 不合并；「账号密码登录」核心名 ≠ 「登录」 → 不合并 | ① **模板口径**：接口章节明确「接口不独立成功能」，接口路径 / 请求方式 / 请求数据 / 返回数据归入对应业务功能的「约束条件」；接口章的概述句**不充当模块名**。② **后处理归并**：接口章抽出的功能按同域归并进同名业务功能（**用户已拍板走这条**）。③ **重拍 16 期 D2/D3 口径**——16 期拍板「不做任意前缀归并」（防「登录」误合「登录日志」），本期需要在「宁可漏合」与「同域必须合」之间定新判据（建议：**同模块内**按核心名 / 业务同义词合，跨模块不合） | **依赖用户拍板的重拍口径**；与 17-11 同迁移；存量接口型功能（项目 4 的 9 个）**不自动收敛**（存量处置另拍板） |
| **17-13** | **【结果区分】规则 10 落地**（1.4） | 16 期推导模板 V3 **已写**规则 10【结果区分】（"登录成功后跳转的能力不独立成功能，写进登录功能的 expected_results"），但模型**没遵守**：实测模块「登录」下多出功能「四维口袋文件传输和上传跳转」（source `2.4功能描述`），而模块「登录」自己的 `expected_results` **是空的**。根因：**推导引擎逐章独立调用模型**（每章只见本章正文）→ 2.4 功能描述原文只有两行编号列表、**看不到 2.3 登录章** → 无从判断"这是哪个操作完成后的跳转" | ① 给接口 / 跳转类章节补**跨章上下文**（或让模型看到相邻章标题 + 上游模块名）；② 后处理兜底：把"跳转类功能"（`expected_results` 是「跳转至…」且无其它业务描述）归并进上游功能的 `expected_results`；③ 复核规则 10 的措辞可执行性 | 与 17-11 / 17-12 同迁移 |
| **17-14** | **详情面板三层表格统一**（1.3） | 两层根因：① **数据层**——`version_no` **只定义在 `baseline_functions`**（`app/models/baseline.py`），`BaselineModule` / `BaselineFeaturePoint` **都没有这一列**（只有功能内容被编辑时 `version_no += 1`）；② **呈现层**——三层详情行集合**完全不同**（模块:功能数/排序；功能:版本/所属模块/来源章节；功能点:所属功能），树的「第 N 版」Tag 也只有功能行有 | **用户已拍板：统一显示「基线版本」（revision 版本）**——三层都显示同一语义的基线版本（项目内 `v1.n`，来自 `baseline_revisions.version_no`），**零迁移**；公共行固定为（来源类型 / 状态 / 创建时间 / 标签）+ 三结构化字段 + 补充说明；各层保留各自专属行（模块:功能数 / 功能:所属模块 / 功能点:所属功能）；**功能层的「版本（内容第 N 版）」行与树上的「第 N 版」Tag 一并下掉**（口径统一到基线版本，避免同一页面两套版本语义） | 读侧扩展（详情面板取当前生效 revision 的 `version_no`）；需复核 `ProjectBaselineTree` / `baselineTreeNodes` / `BaselineDetailPanel` 三处 testid 变更对既有 e2e 的影响（**R13 既有 testid 零改名** → 改名需登记偏差） |

#### 分组乙：增量分析模块名推导闭环（2026-12-24 · 用户新提 3.1 / 3.2）

> **来源**：同上，用户新提 3.1 / 3.2。
> **真实数据佐证**：项目 4 的 analysis `13390` 落了 **13 条新增草稿**，其中**只有 4 条**（`/file/share/create|access|revoke|list`）有 `parent_module_name='文件共享'` 且 `module_name_source='ai_suggested'`；**其余 9 条为 `NULL`**（`生成权限` / `令牌安全` / `校验与锁定` / `失效条件` / `权限边界` / 3 条整段正文未收敛）；**27 条结果行的 `target_module_name` 全为 `NULL`**。

| # | 项 | 现状 / 问题点（根因） | 整改期望 | 前置 / 备注 |
|---|---|---|---|---|
| **17-15** | **模块名推导三处补齐**（3.1 / 3.2） | ① **触发条件太窄**——语义补全 `should_complete` **只认「接口路径 / 表格行」** → 普通中文功能名（`生成权限` / `令牌安全` …）**从不进补全清单** → 没有 `module_name`。**16 期 N1 的理由「放宽 = 模型调用量翻倍」不成立**——补全是**整批 1 次调用**，放宽只是同一批多几条 item，**调用次数仍是 1**。② **两处契约漂移**——代码常量 `OUTPUT_REQUIREMENT` **要求** `target_module_name`，但**入库的匹配模板 V3 没有这个键**（`0042` 只补了 `matched_target_id/type`）→ 模型按模板正文办事 → `target_module_name` 全 NULL。③ **用词无约束**——语义补全 Prompt 对模块名只说"能判断出就给出" → 模型**自由近义改写**（分享 → **共享**），而文档原词是「**文件分享**」（3.1.4「增加"文件分享"节点」；全文无「文件共享」） | ① **放宽触发**：新增类实体**全量**进补全清单（**仍是批量 1 次调用**，不增加调用轮次）；② **修复契约漂移**：`target_module_name` 补进匹配模板正文（与代码常量同构，**两处钉子**）**或**从代码常量移除——二选一，**但不能像现在这样一个要求一个没写**；③ **用词约束**：模块名**优先复用基线已有模块名**；否则**必须用需求文档原词**（禁止近义改写）+ 后处理校验（近义词表 / 与文档词表比对） | ②③ 要动**匹配模板正文** → 需新迁移（与 17-11 的迁移**分开**：一个 task_type=baseline、一个 task_type=incremental）；推翻 16 期 N1 需在本期 spec §偏差 登记 |

#### 分组丙：增量分析呈现可读性 · 增量部分（2026-12-24 · 用户新提 2.1 / 4.1 / 4.2）

> **来源**：同上，用户新提 2.1 / 4.1 / 4.2（2.2 / 4.3 归入既有的 17-8 / 17-9）。

| # | 项 | 现状 / 问题点（根因） | 整改期望 | 前置 / 备注 |
|---|---|---|---|---|
| **17-16** | **人工改判入口（通用能力）**（2.1） | ① **没有改判入口**——Tab ① 操作列只有【详情】【撤销】（`MatchEntityTable.tsx`），【撤销】撤的是整条结论（`service.revoke_match_result`），**router 中无任何 override / 人工改判端点** → 用户「我又改判不了」；② **命名误导**——`constraint_keyword_hint` 是 15.5 期 hotfix 把护栏**从"强制改判"降级为"仅提示"**后的留痕码（`matcher.py` 的 `GUARD_CONSTRAINT_HINT`），它**不改判**，但 Tag 叫「护栏提示」暗示程序动过结论（用户原话："这个实际也是模型判断，只是多了一层护栏提示"）；③ **信号已淹没**——analysis `13390` 的 27 条结果行里 **12 条带此提示（44%）** → 近一半行都挂同一个 Tag，它不再是"例外信号" | **用户已拍板（扩展版）**：① **改判入口是通用能力，不绑定护栏**——**任意一行**都可人工改判到其它基线功能 / 功能点（后端**新增 override 端点** + 前端操作列入口；**落库留痕、可撤销**，改判后行状态更新）；② 标签文案从「护栏提示」改为**可读语义**（如「建议人工确认」），与低置信区分或合并；③ Tooltip **只显示中文说明**（不露 `constraint_keyword_hint`，原码留库——与 17-8 同口径）；④ **人工改判 / 确认后，护栏提示标记为已处理**（不再高亮或收起） | **新增端点**（本期唯一的端点新增，需登记契约变更：20 → 21 端点）；与 **17-6**（护栏判定条件收窄）同批拍板；与既有 `revoke_match_result` 的撤销语义要**区分**（改判 ≠ 撤销） |
| **17-17** | **丢弃面板文案与布局**（4.1 / 4.2） | ① **执行遗漏**——16 期 S4/D15 把「候选剔除（正常过滤）」与「实体丢弃（真失败）」拆开，spec 自己写了「数字变小要**配一句解释**」（spec.md §10 风险表），但实现**只写了数字没写解释**（`MatchDiscardedPanel.tsx` 的 Alert）→ 用户看到「本轮丢弃 0 条」+ 空表 + 下方折叠「本轮过滤候选 250 次」却有数据 → **困惑**；且 **250 = 27 实体 × 每实体被剔候选数**，**不是"250 个功能没匹配上"**，这个口径也没写进界面。② **列宽冲突**——「目标名」列**不设 width**（留给它吸收剩余）但单元格用 `inline-block + maxWidth:220` 的 ellipsis → **窄视口下实际列宽 < 220px，inline-block 仍按 220px 渲染 → 溢出压到「判定结果」列上** | ① 补齐解释句（两类丢弃的区别 + 「N 次 = 实体数 × 每实体被剔候选数」的口径 + 空态文案改为「本轮没有被丢弃的条目（本轮无判定失败）」）；② 「目标名」列给**显式 width** + 去掉 `inline-block` 的 `maxWidth` 冲突（改用列宽约束 ellipsis）；③ 复核「判定结果」列在窄视口下的表现 | 纯前端（1 文件 + 既有 e2e 断言复核） |

#### 17-10 全界面自查结果（T294 · 2026-12-26）

> **范围**：17 期改动的 15 个前端文件 + `web/src/pages` 全量静态扫描（裸 ID / 大写枚举 / 下划线机器码 / 原码上界面）
> + 运行时 e2e（`tests/e2e/test_readability_audit_ui.py`：主表 / 详情抽屉 / 改判弹窗 / 丢弃面板 / 基线详情面板，
> 正则扫 `[A-Z][A-Z0-9]*_[A-Z0-9_]+`、`#\d+`、`constraint_keyword_hint`）+ 截图 `.screenshots/T294/` 5 张逐张核对。

**17 期引入 / 17 期界面**：**整改项 0**（T292/T293 已收口护栏原码、丢弃码原码、Tooltip 中文、未知码中文兜底、
改判弹窗、基线详情「待分配」）；新增 e2e 断言 2 条（AC-500）。

**存量登记（不修 · 按 2026-12-26 用户拍板只登记）**：

| # | 位置 | 现象 | 归属 |
|---|---|---|---|
| 1 | `MatchTraceDrawer.tsx:319` | 详情抽屉③段候选清单展开后每行 Tag：`[function #123]` / `[feature_point #123]`（英文枚举 + 裸 ID） | 15.6 T262 存量 |
| 2 | `MatchTraceDrawer.tsx:411` | ④段跳点 `title="章节 #123"`（裸 ID 兜底） | 14/15 期存量 |
| 3 | `matchMeta.ts:113` / `matchMeta.ts:393` / `MatchNewDraftPanel.tsx:400` | 目标 / 章节名查不到时回退 `功能 #123` / `章节 #123`（e2e 已锁回退格式） | 15 期存量 |
| 4 | `ProjectDetailPage.tsx:189` | 直接 URL / 刷新详情页（无 route state）时顶栏显示 `项目 #id` | 16 期存量（直开兜底） |
| 5 | `TestCaseDrawer` / `TestPointDrawer` / `AutomationReportDrawer` / `ProcessBaselineDrawer` / `ProjectTestPointsTab` / `ProjectTestCasesTab` / `testCaseMeta.tsx` / `testPointMeta.tsx` / `baselineDeriveNodes.tsx` / `AutomationLinkModal` / `ChapterLinkDetailModal` 等 | 抽屉标题 / 来源标签 / 下拉项显示 `#id`（如 `测试点 #id`、`执行报告 #id`、`流程基线场景 #id`、`名称（#id）`） | 08/09/10/12/16 期存量 |
| 6 | `MatchEntityTable.tsx` / `MatchTraceDrawer.tsx` / `MatchAnalysisPanel.tsx` / `ProjectTestPointsTab.tsx` / `ProjectTestCasesTab.tsx` | 枚举映射 `?? 原值` 的**未识别值兜底**（正常数据不触发） | 15/08 期存量（防御性兜底） |

### 17 期前置小补丁（2026-12-24 · T282.1 · 我的项目列表分页）

> **来源**：16 期收官后核对 `.screenshots/T281/…-ac-469-list-with-sider.png` 时发现「我的项目」**没有分页**
> （`ProjectListPage.tsx` 写死 `pagination={false}`，后端 `GET /api/projects` 返回全量数组；属**既有设计缺口**，非 16 期引入）。
> **用户拍板（2026-12-24）**：只改 `ProjectListPage.tsx` 打开**前端分页**，**不改后端 `GET /api/projects` 契约**、**不改 `AvailableProjectsPage`**；
> 单独提交，不混入 16 期收官提交 `70bba76`。

| 项 | 内容 |
|---|---|
| 改了什么 | `web/src/pages/ProjectListPage.tsx`：Table 打开客户端分页 —— **默认 20 条/页**、`pageSizeOptions: [20, 50, 100]`、`showSizeChanger`、`showTotal`（「共 N 条」）；`page / pageSize` 受控；切换状态过滤 / 改每页条数时回第 1 页；列表变短时当前页夹回有效范围 |
| 没改什么 | 后端 `GET /api/projects`（仍返回全量数组）· 契约（20 端点 / 32 字段组不变）· `AvailableProjectsPage.tsx` · 其他列表页 · 既有 testid |
| 新增测试 | `tests/e2e/test_project_list_pagination_ui.py`（**1 条** · `@pytest.mark.task("T282.1")`）：造 21 个项目 → 断言分页器 + 「共 N 条」+ 第 1 页 20 行（最新在、最早不在）→ 第 2 页最早可见（行数 = min(20, N-20)）→ 切 50 条/页一页装下（N ≤ 50 时第 2 页消失） |
| 实跑 | `npm run build` ✓；`npm run lint` **33 warnings / 0 errors**（零新增）；定向 e2e **1 passed**（`run_e2e.py -k "test_my_projects_list_is_paginated"`）——**不跑全量后端**（用户口径） |
| 变异 | **3/3 全部被捕获**：M1 `pagination={false}` → 1 failed · M2 默认 `pageSize=50` → 1 failed · M3 去 `showTotal` → 1 failed（每个跑完还原文件，还原后定向 e2e 1 passed） |
| 截图 | `.screenshots/T282.1/` **3 张**（逐张看过）：`page1`（20 行 + 共 21 条 + 1/2 页 + 20 条/页）· `page2`（1 行最早创建 + 第 2 页高亮）· `page-size-50`（下拉 20/50/100 + 21 行 + 50 条/页） |
| 文件数 | 代码 **1**（`ProjectListPage.tsx`）+ 测试 **1**（新 e2e 文件）+ 文档 1（本回填）= **红线 2 ≤ 5** |
| 提交 | 单独提交（`feat(projects): T282.1 我的项目列表客户端分页`），**不混入** 16 期收官提交 `70bba76` |

### 16 期 · 15.6 期收尾登记（2026-12-21）

> 来源：`specs/15.6-evidence-and-remedy/tasks.md` §6.2 偏差 #20 + 真实文档重跑实测。
> ⚠️ **2026-12-22 更新**：本表的 6 项已按 16 期方案定稿重新分流——
> **第 1 项留在 16 期做（S5）**，**第 2 ~ 6 项移出到 17 期**（见上方「17 期候选清单」）。

| # | 项 | 期望 | 前置 / 备注 |
|---|---|---|---|
| 1 | **匹配模板补 `matched_target_id` 输出契约** | 真实模型判 `modify` / `depend` 时能指名目标 → 「变更 / 受影响」类结果行**在真实链路上落得了库** → 15.6 期的「撤销闭环」能被真实文档验到 | ✅ **16 期已做掉（T274 / T275 = S5）**：迁移 `0042` 把匹配模板正文升 V3（契约补两键 + 填法说明）；**真实模型重跑（analysis 13389）验证通过**：changed 13、目标 id 命中率 100%、越界丢弃 0。详见「技术债」小节第 2 条 |
| 2 | **`graph_path` 落点解耦** | 让结果行能记**扩散命中章**的传导链路（而不是恒为分析根）→ ④段逐跳置信度在真实链路上有数据 | ⏸ **移出 → 17-1**（+ 17-7）。现状：扩散路径排除根章 + 结果行的 `root_chapter_id` 恒是分析根 → 两者相乘 → `graph_path` 恒 `NULL`（全表 653 行实测）。详见「技术债」小节第 3 条 |
| 3 | **Tab ②【新增实体】的跨批次聚合**（N11 · 15.5 期登记） | 新增实体也能跨批次累加看 | ⏸ **移出 → 17-2**。**先定「跨批次采纳归属哪一批」** |
| 4 | **跨版本 / 跨文档聚合**（N12 · 15.5 期登记） | 聚合范围从「一版文档 ⟷ 一版基线」放开到「多版文档 ⟷ 多版基线」 | ⏸ **移出 → 17-3**。届时【来源版本】列可升级为【来源文档】 |
| 5 | **测试点分析也支持跨批次累加视图**（15.5 期登记） | 07 期测试点分析也像精准比对一样支持跨批次累加 | ⏸ **移出 → 17-4**。聚合查询在 `app/incremental/aggregate.py`（**不写死在 `match_router.py`**），16 期可搬迁复用 |
| 6 | **基线快照老化机制**（14 期遗留 L2） | `baseline_snapshots.is_active` + 定期清理 | ⏸ **移出 → 17-5**。**清理策略未定**（谁该被删、删到哪一层） |

### 16 期 · 增量聚合能力的三项扩展（2026-12-16 · 15.5 期收尾登记）

> 来源：`specs/15.5-incremental-match-polish/spec.md` §11「后续期（16 期）」。
> **15.5 期明确不做**，三项一起登记到 16 期。
> ⚠️ **2026-12-22 更新**：三项**全部移出 16 期** → 分别为 **17-4 / 17-2 / 17-3**。

| # | 项 | 期望 | 前置 / 备注 |
|---|---|---|---|
| 1 | **测试点分析也支持跨批次累加视图** | 测试点分析（07 期）也像精准比对一样支持「一版文档 ⟷ 一版基线」的跨批次累加 + **来源批次 / 来源版本**列 | ⏸ **移出 → 17-4**。08 期 `test_case_analysis` 与测试点仍按**单次分析记录**呈现；本期聚合查询放在 `app/incremental/aggregate.py`（**不写死在 `match_router.py`**），16 期可搬迁复用；**本期不预留抽象层**（避免过度设计），只保证查询函数可独立搬迁 |
| 2 | **Tab ②【新增实体】的跨批次聚合** | 新增实体也能跨批次累加看 | ⏸ **移出 → 17-2**。**15.5 期不做（N11）**：草稿有采纳 / 丢弃的生命周期，跨批次聚合会引出「**跨批次采纳归属哪一批**」的语义问题——先要定这条语义；本期用顶部 Alert（`match-aggregate-tip`）明确告知用户「新增实体按批次查看，不做跨批次聚合」 |
| 3 | **跨版本 / 跨文档聚合** | 聚合范围从「一版文档 ⟷ 一版基线」放开到「多版文档 ⟷ 多版基线」 | ⏸ **移出 → 17-3**。**15.5 期不做（N12）**：届时【来源版本】列可升级为【来源文档】；本期聚合范围**锁定在单版本**（`document_version_id` / `baseline_revision_id` 两个维度均可选，不传则不按该维度过滤） |

### 技术债

- **[架构债] 基线快照老化机制**：当前增量分析的基线快照缺乏显式的生效状态字段与老化机制，依赖 `version_no` 隐式推导「上一版」。建议在后续迭代中引入：
  ① `baseline_snapshots` 增加 `is_active` 状态字段，明确区分生效与历史；
  ② 新增定期老化 / 清理任务，按项目保留最近 N 个历史快照，避免表数据膨胀。

  > 来源：14 期 T222 实测发现——diff 基准若按「当前基线快照（`version_no` 最大）」定位，**会永远等于目标版本**（`activate_version` 在同一事务里给被激活的版本建快照，故目标版本必然有快照且 `version_no` 最大），导致全部章节被判定未变、AI 零调用（真实 e2e `test_real_docs_e2e.py` 抓出）。14 期最终改用「同一文档 `version_no` 更小的最大版本」规避，但「生效 / 历史」的语义仍只靠 `version_no` 隐式推导，属长期隐患。登记人：用户（架构师），2026-12-09；**不属 14 期交付范围**。
  >
  > **14 期 T228 收官时补充**：14 期新增的 `chapter_graph_snapshots` **同样没有老化 / 清理机制**——
  > 快照按「同版本同 hash 复用」建，但**版本越攒越多、快照就越多**。删除层级也没定
  > （删快照头要连带删明细，明细还有 FK 到 `document_versions` 的 RESTRICT）。
  > **本期只登记，不实现**——见 §3.0 遗留项 **L2**、§6 待办。
  >
  > **2026-12-22 更新**：已登记到 **17 期候选清单第 5 项（17-5）**。
- **[15.5 期登记 · 15.6 期已做掉] 语义补全 Prompt 未进模板表**：`app/incremental/match_semantic.py` 的
  `MATCH_SEMANTIC_SYSTEM_PROMPT` 原是**模块常量**（改文案要发版）。
  **15.6 期 T269 已做掉**：迁移 `0041` 播种模板「增量分析·语义补全·防呆」，
  读侧走 `load_semantic_template(session)`——**改表即生效，不发版**。
  **降级口径**：模板缺失 / 停用 → **回落模块常量 + warning，绝不抛异常**。
  **注意**：读侧在 `app/incremental/service.py`（调用方），**不在 `match_semantic.py`**——
  `complete_details` 是**纯函数**，不能给它加必填 `session` 参数。

- **[15.6 期登记 → 16 期做掉] 匹配模板 System Prompt 的输出契约里没有 `matched_target_id`**：
  匹配模板「增量分析·匹配助手·防呆」（`version_no=2`，迁移 `0037` 播种）的
  输出契约只列了 `match` / `has_history` / `impact_level` / `confidence` / `reasons`
  **五个键**，**没有 `matched_target_id` / `matched_target_type`**。
  **后果（真实文档重跑实测，2026-12-21）**：真实模型判 `modify` / `depend` 时
  **不给目标 id** → 落库前越界校验（AC-375）把整条**丢弃**
  （`MATCH_TARGET_OUT_OF_CANDIDATES`）→ **真实链路上「变更 / 受影响」类结果行落不了库**。
  **这是 15 期偏差 #12 登记过的存量事实**（「模板 System Prompt 未改动——真实模型漏给 id
  的条会被越界丢弃并留痕，属于可解释的失败而非静默错配」），
  **不是 15.6 期引入**，但它让 15.6 期的「撤销闭环」在真实链路上**验不到**。
  **候选修法**（未拍板，登记待议）：给匹配模板升 `version_no=3`，
  在输出契约里补 `matched_target_id` / `matched_target_type` 两个键
  → **改的是模板正文（`prompt_templates` 表），不是代码**（与 T269 的读侧同一条路）。
  **代价**：模板升版会让既有 `test_match_prompt_alignment` 的逐字锚点失效（需同步）。
  >
  > **2026-12-22 拍板**：**这个修法已被 16 期采纳并实施**（16 期 **S5**），
  > 「改模板正文 + 同步锚点用例」正是 16 期的做法。
  > **2026-12-22 二次实测补充（analysis 13388，丢弃 135 条）**：
  > 135 条里 **122 条是「候选剔除」（正常过滤）**、**仅 13 条是「实体丢弃」（真失败）**，
  > 且这 13 条的 `target_id` / `target_type` **全为 `None`**——
  > **模型压根没给 id**（不是给了但越界）→ **契约缺键是 Tab ① 全空的直接原因，已确证**。
  > 同时确认：**护栏剔除从业务域角度是对的**（被剔的 10 个候选全在「WEB攻击防御手段」
  > 「数据库系统安全」模块下，登录需求确实不同域）——**不是误伤**，问题只在
  > 「候选剔除痕迹与实体丢弃混在同一个列表里报」（16 期 S4 / D15 修）。

- **[15.6 期登记 → 17-1 / 17-7] 结果行的 `root_chapter_id` 恒是「分析根」→ `graph_path` 恒为 `NULL`**：
  `match_scope.expand_scope` 的扩散路径**排除根章自己**（下游 `if path.to_chapter_id in roots: continue`；
  上游的 `hit_ids` 同样排除 roots），而结果行的 `root_chapter_id` **恒是分析根**
  （实体只从分析根抽取）→ `scope.path_for(root)` **恒为 `None`** → 落库时
  `graph_path` / `hop_confidence` **恒为 `NULL`**。
  **实测（2026-12-21）**：全表 **653 行**结果行的 `graph_path` 皆 `NULL`；
  运行时探针确认「根章 `path_for` 全为 `None`」而**非根章**有值
  （`(53340, 53348)` · 逐跳 2 段 · 置信 `1.0 → 0.95`）。
  **后果**：详情抽屉④段「传导链路 + 逐跳置信度」在**真实链路上恒空**。
  **这是 15 期 T236.2 的存量设计事实**（不是 15.6 期引入），
  15.6 期的④段正确性由 **e2e**（`test_match_hop_confidence_ui.py` 4 条）
  + **后端单测**（AC-442 / AC-443）覆盖。
  **候选修法**（未拍板，登记待议）：要么让结果行记**扩散命中章**的链路
  （需要「实体归属章」与「传导链落点」解耦），要么在 `scope-tree` 的
  章节树上按 `scope.hops_for` 直接渲染④段（不落库）。
  >
  > **2026-12-22 更新**：已登记到 **17 期候选清单 17-1 + 17-7**（同一问题的两面）。
  > **前置**：**16 期的 S5 + S6' 已上线、真实链路已有结果行**——
  > `graph_path` 是**结果行上的字段**，没有结果行就无处记录。
