"""19 期 T319 · 代码兜底：空模块剪枝（内容先下沉）+ 同名/明确映射窄兜底（AC-535 / S1 / B2）。

覆盖：
1. **完全空模块不落库**：无功能且模块级字段全空 → 剪掉；服务层落库无该模块行；
2. **有模块级内容的空模块**：
   - 下沉成功（同名判据 ① / DOMAIN_ALIAS 明确映射判据 ②）：字段换行追加去重，空模块被剪掉；
   - 找不到承接目标：保留模块 + `rationale` 标「【空模块待处理】」，不静默丢内容；
   - 仅名字近似但不同名（如「登录」vs「登录日志」）不误下沉（不新造相似度枚举）；
3. **同名 / 明确映射窄兜底**：复用既有 `merge_same_domain_functions` 判据的正例 / 负例；
   **不扩 `is_interface_function`**——中文名接口功能（如「上传文件」+ api_info + 功能点）
   不被代码归并；
4. **位置**：空模块剪枝在阶段 2 全局归并之后、既有后处理之前；
5. **R44 / R20 定位**：纯候选树、零模型调用 / 零 DB 删除，映射表仍为有限 8 条。
"""

from __future__ import annotations

import inspect
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.baselines import derive as derive_engine
from app.llm.mock import MockProvider
from app.llm.provider import get_provider
from app.main import app as fastapi_app
from app.models.baseline_derive import BaselineDeriveCandidate
from app.models.incremental import PromptTemplate
from tests.incremental.helpers import make_document_version


def _template() -> SimpleNamespace:
    return SimpleNamespace(system_prompt="[DERIVE_SYSTEM] 推导", user_prompt="[USER_PROMPT]")


def _chapters(*pairs: tuple[str, str]) -> list[dict]:
    return [
        {
            "id": index,
            "title": title,
            "level": 1,
            "content": content,
            "char_count": len(content),
        }
        for index, (title, content) in enumerate(pairs, start=1)
    ]


def _modules_json(*modules: dict) -> str:
    return json.dumps({"modules": list(modules)}, ensure_ascii=False)


def _run(provider: MockProvider, chapters: list[dict]):
    return derive_engine.run_derive(
        provider=provider,
        template=_template(),
        document_name="需求说明书",
        version_no=1,
        chapters=chapters,
        existing_brief="（无）",
    )


def _module(name: str, *functions: derive_engine.CandidateNode, **fields):
    return derive_engine.CandidateNode(
        entity_type="module", name=name, children=list(functions), **fields
    )


def _function(
    name: str,
    *points: derive_engine.CandidateNode,
    **fields,
) -> derive_engine.CandidateNode:
    return derive_engine.CandidateNode(
        entity_type="function", name=name, children=list(points), **fields
    )


def _point(name: str) -> derive_engine.CandidateNode:
    return derive_engine.CandidateNode(entity_type="feature_point", name=name)


@pytest.fixture
def provider() -> MockProvider:
    """测试专用 Mock；`client` 夹具收尾时清空所有依赖覆盖。"""
    mock = MockProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: mock
    return mock


# ------------------------------------------------- 完全空模块：不落库（引擎 + 服务层）


def test_ac_535_fully_empty_module_is_pruned():
    """完全空模块（无功能 + 模块级字段全空 / 仅空白）→ 剪掉；有功能的模块逐字不变。"""
    empty_none = _module("空壳")
    empty_blank = _module(
        "空白壳",
        description="   ",
        function_desc="\n",
        api_info=" ",
        constraints="\t",
        expected_results="  ",
        ui_elements=" ",
    )
    business = _module(
        "业务域",
        _function("有效功能", function_desc="已有功能描述"),
        description="业务域说明",
    )

    result = derive_engine.prune_empty_modules([empty_none, empty_blank, business])

    assert [module.name for module in result] == ["业务域"]
    assert result[0] is business
    assert result[0].description == "业务域说明"
    assert [fn.name for fn in result[0].children] == ["有效功能"]
    assert result[0].children[0].function_desc == "已有功能描述"


def test_ac_535_fully_empty_module_is_not_persisted(
    db, client, project, admin, headers, provider
):
    """服务层落库：完全空模块不产生候选行（不落库）。"""
    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None, "迁移 0020 应播种一条 document_parse 模板"
    document, version, _ = make_document_version(
        db,
        project,
        admin,
        chapters=[("1.1 业务", "业务正文")],
        document_name="T319 空模块文档",
    )
    provider.queue = [
        _modules_json(
            {"name": "空壳", "description": "", "functions": []},
            {
                "name": "业务域",
                "description": "业务域说明",
                "functions": [{"name": "有效功能", "description": "有效功能说明"}],
            },
        )
    ]

    response = client.post(
        f"/api/projects/{project.id}/baselines/derive",
        json={
            "document_id": document.id,
            "document_version_id": version.id,
            "template_id": template.id,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["stats"]["module_count"] == 1

    rows = db.scalars(
        select(BaselineDeriveCandidate).where(
            BaselineDeriveCandidate.derive_id == body["id"]
        )
    ).all()
    module_names = [row.name for row in rows if row.entity_type == "module"]
    assert module_names == ["业务域"]
    assert all(row.name != "空壳" for row in rows), "完全空模块不应落库"


# ------------------------------------------------- 有内容空模块：先下沉、不静默丢内容


def test_ac_535_empty_module_content_sinks_to_same_name_function_and_prunes():
    """同名判据 ①：模块级字段逐字段换行追加到同名功能（逐行去重），空模块被剪掉。"""
    target = _function(
        "空壳",
        description="已有说明\n共享行",
        function_desc="已有功能描述",
    )
    holder = _module("业务域", target)
    empty = _module(
        "空壳",
        description="共享行\n模块级说明",
        function_desc="模块级功能描述",
        api_info="接口路径：/x\n请求方式：POST",
        constraints="模块级约束",
        expected_results="模块级预期",
        ui_elements="模块级界面元素",
    )

    result = derive_engine.prune_empty_modules([empty, holder])

    assert [module.name for module in result] == ["业务域"]
    assert result[0] is holder
    assert result[0].children == [target]
    assert target.description == "已有说明\n共享行\n模块级说明"
    assert target.function_desc == "已有功能描述\n模块级功能描述"
    assert target.api_info == "接口路径：/x\n请求方式：POST"
    assert target.constraints == "模块级约束"
    assert target.expected_results == "模块级预期"
    assert target.ui_elements == "模块级界面元素"


def test_ac_535_empty_module_content_sinks_via_domain_alias_mapping():
    """明确映射判据 ②：路径模块名查既有 DOMAIN_ALIAS，下沉到映射业务功能并剪掉。"""
    upload = _function("文件上传", api_info="已有接口信息")
    login = _function("账号密码登录")
    modules = [
        _module(
            "/file/upload",
            api_info="接口路径：/file/upload\n请求方式：POST",
        ),
        _module("文件", upload),
        _module("/login", function_desc="登录模块级功能描述"),
        _module("账号", login),
    ]

    result = derive_engine.prune_empty_modules(modules)

    assert [module.name for module in result] == ["文件", "账号"]
    assert upload.api_info == "已有接口信息\n接口路径：/file/upload\n请求方式：POST"
    assert login.function_desc == "登录模块级功能描述"


def test_ac_535_empty_module_without_target_is_kept_and_marked_pending():
    """找不到承接目标 → 保留模块 + 标「【空模块待处理】」，内容不丢、不误合近似名。"""
    orphan = _module(
        "支付",
        description="支付说明",
        function_desc="支付模块级功能描述",
        api_info="支付模块级接口信息",
    )
    similar = _module("登录", function_desc="登录模块级说明")
    other = _module("日志域", _function("登录日志", function_desc="日志功能描述"))

    result = derive_engine.prune_empty_modules([orphan, similar, other])

    assert [module.name for module in result] == ["支付", "登录", "日志域"]
    assert orphan.function_desc == "支付模块级功能描述"
    assert orphan.api_info == "支付模块级接口信息"
    assert orphan.description == "支付说明"
    assert orphan.rationale == "【空模块待处理】"
    # 近似名「登录」vs「登录日志」不误下沉（不新造相似度枚举）
    assert similar.description is None
    assert similar.function_desc == "登录模块级说明"
    assert similar.rationale == "【空模块待处理】"
    log_fn = other.children[0]
    assert log_fn.function_desc == "日志功能描述"
    assert log_fn.description is None
    # 幂等：重复剪枝不重复加前缀
    again = derive_engine.prune_empty_modules(result)
    assert orphan.rationale == "【空模块待处理】"
    assert similar.rationale == "【空模块待处理】"
    assert len(again) == 3


# ------------------------------------------------- 同名 / 明确映射窄兜底 + 不扩中文接口功能


def test_ac_535_same_name_and_explicit_mapping_merge_positive_and_negative():
    """复用既有 `merge_same_domain_functions` 判据：同名 / 明确映射正例 + 非泛化负例。"""
    business = _function("登录", function_desc="账号登录")
    interface = _function(
        "/login",
        _point("登录校验"),
        api_info="接口路径：/login\n请求方式：POST",
    )
    merged = derive_engine.merge_same_domain_functions(
        [_module("登录", business, interface)]
    )
    assert [fn.name for fn in merged[0].children] == ["登录"]
    assert "接口路径：/login" in (business.api_info or "")
    assert [point.name for point in business.children] == ["登录校验"]

    log_business = _function("登录日志", function_desc="查看登录日志")
    unmatched = _function(
        "/login/log",
        _point("查询"),
        api_info="接口路径：/login/log\n请求方式：GET",
    )
    not_merged = derive_engine.merge_same_domain_functions(
        [_module("登录", log_business, unmatched)]
    )
    assert [fn.name for fn in not_merged[0].children] == ["登录日志", "/login/log"]
    assert log_business.api_info is None


def test_ac_535_chinese_named_interface_function_is_not_merged_by_code():
    """不扩 `is_interface_function`：中文名接口功能（非 `/path`）代码不准归并（B2 / P2-3）。"""
    upper = _function("上传")
    chinese_interface = _function(
        "上传文件",
        _point("上传成功"),
        api_info="接口路径：/file/upload\n请求方式：POST",
    )
    assert derive_engine.is_interface_function(chinese_interface) is False

    direct = derive_engine.merge_same_domain_functions(
        [_module("上传", upper, chinese_interface)]
    )
    assert [fn.name for fn in direct[0].children] == ["上传", "上传文件"]
    assert upper.api_info is None
    assert chinese_interface.api_info == "接口路径：/file/upload\n请求方式：POST"

    # 走完整 run_derive：阶段 2（MockProvider 默认非法 → 降级保留阶段 1）后代码兜底同样不归并
    provider = MockProvider()
    provider.queue = [
        _modules_json(
            {
                "name": "上传",
                "description": "上传模块说明",
                "functions": [
                    {"name": "上传", "description": "上传功能描述"},
                    {
                        "name": "上传文件",
                        "description": "中文接口功能描述",
                        "api_info": "接口路径：/file/upload\n请求方式：POST",
                        "feature_points": [{"name": "上传成功"}],
                    },
                ],
            }
        )
    ]
    result = _run(provider, _chapters(("1.1 上传", "上传正文")))
    upload_module = next(module for module in result.modules if module.name == "上传")
    assert [fn.name for fn in upload_module.children] == ["上传", "上传文件"]
    assert upload_module.children[0].api_info is None
    assert upload_module.children[1].api_info == (
        "接口路径：/file/upload\n请求方式：POST"
    )


# ------------------------------------------------- 位置：阶段 2 之后、既有后处理之前


def test_ac_535_prune_runs_after_stage2_global_merge():
    """阶段 2 归并后才剪空模块：阶段 2 产出的空模块被剪、内容下沉到阶段 2 改名后的同名功能。"""
    provider = MockProvider()
    provider.queue = [
        # 阶段 1：空模块「登录」（带模块级内容）+ 业务模块「认证」下的「账号校验」
        _modules_json(
            {"name": "登录", "description": "", "function_desc": "模块级登录说明", "functions": []},
            {
                "name": "认证",
                "description": "认证模块",
                "functions": [
                    {
                        "name": "账号校验",
                        "description": "账号校验描述",
                        "feature_points": [{"name": "校验规则"}],
                    }
                ],
            },
        ),
        # 阶段 2：功能改名为「登录」，并保留空模块「登录」（从阶段 1 同名继承内容）
        _modules_json(
            {"name": "登录", "description": "", "functions": []},
            {
                "name": "认证",
                "description": "认证模块",
                "functions": [
                    {
                        "name": "登录",
                        "description": "",
                        "feature_points": [{"name": "校验规则"}],
                    }
                ],
            },
        ),
    ]

    result = _run(provider, _chapters(("1.1 认证", "账号校验正文")))

    assert len(provider.calls) == 2, "1 章 + 1 次阶段 2"
    assert provider.calls[1].system == derive_engine.MERGE_SYSTEM_PROMPT
    assert result.merge_skipped is False
    # 空模块「登录」在阶段 2 之后被剪掉，模块级内容下沉到同名功能「登录」
    assert [module.name for module in result.modules] == ["认证"]
    only_module = result.modules[0]
    assert [fn.name for fn in only_module.children] == ["登录"]
    only_function = only_module.children[0]
    assert only_function.function_desc == "模块级登录说明"
    assert [point.name for point in only_function.children] == ["校验规则"]


# ------------------------------------------------- R44 / R20 定位


def test_ac_535_positioning_is_code_fallback_only_and_no_physical_delete():
    """R44 / R20：纯候选树兜底（零模型调用 / 零 DB 删除），映射表仍有限 8 条、不扩中文接口功能。"""
    doc = inspect.getdoc(derive_engine.prune_empty_modules) or ""
    assert "空模块剪枝" in doc
    assert "不静默丢内容" in doc
    source = inspect.getsource(derive_engine.prune_empty_modules)
    assert "provider" not in source
    assert "session" not in source
    assert ".delete" not in source
    assert len(derive_engine.DOMAIN_ALIAS) == 8
    module_source = inspect.getsource(derive_engine)
    assert "不扩 `is_interface_function`" in module_source, "R44 / B2 定位注释应保留"
    assert "不引入相似度枚举" in module_source, "R44 / B2 定位注释应保留"
