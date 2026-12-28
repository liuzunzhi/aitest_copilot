"""AC-485（T286）：推导链路贯通 `function_desc` / `api_info` 两个新字段。

验证四件事：
1. 模型输出含两字段 → `parse_modules` / `_normalize_node` 按 `_clip` 规则读入
   （strip → 空串转 None → 截断 500）；
2. 跨章节合并时两字段「只补空缺」（与 `description` 同口径）；
3. 候选落库 + 采纳写入结构表，两字段逐字一致；
4. 增量候选清单（`context.baseline_index` / `render_baseline_brief`）渲染两字段，
   且原有三字段照常完整渲染、不被预算挤掉。
"""

import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.baselines import derive as derive_engine
from app.incremental.context import (
    BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED,
    BaselineTarget,
    baseline_index,
    render_baseline_brief,
)
from app.llm.mock import MockProvider
from app.llm.provider import get_provider
from app.main import app as fastapi_app
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineModule,
)
from app.models.baseline_derive import BaselineDeriveCandidate
from app.models.incremental import PromptTemplate
from tests.incremental.helpers import make_document_version

BASE = "/api/projects/{project_id}/baselines"

FD = "业务概述：账号登录；操作方式：输入账号密码点击登录；价值说明：进入系统"
AI = "接口路径：/login\n请求方式：POST\n请求数据：username、pwd\n返回数据：cookie、username、dirlist"

UI = "用户名输入框、密码输入框、登录按钮"
CS = "仅支持手机号"
ER = "点击登录能成功"


@pytest.fixture
def provider() -> MockProvider:
    mock = MockProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: mock
    return mock


def _derive_template(db: Session) -> PromptTemplate:
    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None, "迁移 0020 应播种一条 document_parse 模板"
    return template


def _modules_json(*modules: dict) -> str:
    return json.dumps({"modules": list(modules)}, ensure_ascii=False)


def _module_node(name: str, *functions: dict, **extra) -> dict:
    return {"name": name, "description": f"{name}描述", "functions": list(functions), **extra}


def _function_node(name: str, *points: dict, **extra) -> dict:
    return {
        "name": name,
        "description": f"{name}描述",
        "feature_points": list(points),
        **extra,
    }


def _point_node(name: str, **extra) -> dict:
    return {"name": name, "description": f"{name}描述", **extra}


def _engine_chapters(*pairs: tuple[str, str]) -> list[dict]:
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


def _run_engine(chapters, *, provider, template):
    return derive_engine.run_derive(
        provider=provider,
        template=template,
        document_name="需求说明书",
        version_no=1,
        chapters=chapters,
        existing_brief="",
    )


def _create_derive(client, db, project, admin, headers, provider, payload_text: str) -> int:
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    template = _derive_template(db)
    provider.queue = [payload_text]
    response = client.post(
        BASE.format(project_id=project.id) + "/derive",
        json={
            "document_id": document.id,
            "document_version_id": version.id,
            "template_id": template.id,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


# ------------------------------------------------------------------ 纯函数：parse_modules / _clip


def test_parse_modules_reads_function_desc_and_api_info():
    """模型输出含两字段 → 三层候选都读出来；`api_info` 不落到 `description`。"""
    modules = derive_engine.parse_modules(
        _modules_json(
            _module_node(
                "账号模块",
                _function_node(
                    "账号密码登录",
                    _point_node("扫码入口", function_desc="扫码登录入口", api_info="/qrlogin/status"),
                    function_desc=FD,
                    api_info=AI,
                    description=None,  # 模型没给 description
                ),
                function_desc="模块级功能描述",
                api_info="模块级接口信息",
            )
        )
    )
    assert len(modules) == 1
    module = modules[0]
    assert module["function_desc"] == "模块级功能描述"
    assert module["api_info"] == "模块级接口信息"

    function = module["functions"][0]
    assert function["function_desc"] == FD
    assert function["api_info"] == AI
    # AC-485：接口信息不落补充说明（模型没给 description，不许自己塞）
    assert function["description"] is None
    assert "/login" not in (function["description"] or "")

    point = function["feature_points"][0]
    assert point["function_desc"] == "扫码登录入口"
    assert point["api_info"] == "/qrlogin/status"


def test_normalize_clip_rules_match_description():
    """`_clip` 口径与 `description` 一致：strip → 空串转 None → 截断到 500（不报错）。"""
    long_text = "x" * 600
    modules = derive_engine.parse_modules(
        _modules_json(
            _module_node(
                "账号模块",
                _function_node(
                    "账号密码登录",
                    function_desc="  前后有空白  ",
                    api_info="   ",
                ),
            )
        )
    )
    function = modules[0]["functions"][0]
    assert function["function_desc"] == "前后有空白"
    assert function["api_info"] is None
    # 空串 / 纯空白 → None（与 ui_elements 等三字段同口径）

    modules = derive_engine.parse_modules(
        _modules_json(
            _module_node(
                "账号模块",
                _function_node("超长功能", function_desc=long_text, api_info=long_text),
            )
        )
    )
    function = modules[0]["functions"][0]
    assert function["function_desc"] == "x" * 500
    assert len(function["function_desc"]) == 500
    assert len(function["api_info"]) == 500


def test_merge_fills_missing_new_fields_and_keeps_first(db: Session, provider):
    """跨章节合并：`function_desc` / `api_info` 只补空缺，第一次出现的优先。"""
    template = _derive_template(db)
    chapters = _engine_chapters(("3.1 登录", "账号密码登录"), ("3.2 登录补充", "账号密码登录"))
    provider.queue = [
        _modules_json(
            _module_node(
                "登录",
                _function_node(
                    "账号密码登录",
                    function_desc="第一次出现的功能描述",
                    api_info="第一次出现的接口信息",
                ),
            )
        ),
        _modules_json(
            _module_node(
                "登录",
                _function_node(
                    "账号密码登录",
                    function_desc="第二次出现的功能描述",
                ),
            )
        ),
        _modules_json(
            _module_node(
                "登录",
                _function_node(
                    "账号密码登录",
                    api_info="第一次出现的接口信息",  # 同名功能里已有 → 不覆盖
                ),
            )
        ),
    ]

    result = _run_engine(chapters, provider=provider, template=template)

    assert result.module_count == 1
    function = result.modules[0].children[0]
    assert function.function_desc == "第一次出现的功能描述"
    assert function.api_info == "第一次出现的接口信息"


def test_merge_fills_missing_api_info_when_first_only_has_function_desc(db: Session, provider):
    """第一章只给 `function_desc`、第二章只给 `api_info` → 合并后两个字段都有。"""
    template = _derive_template(db)
    chapters = _engine_chapters(("3.1 登录", "账号密码登录"), ("3.2 登录补充", "账号密码登录"))
    provider.queue = [
        _modules_json(
            _module_node(
                "登录",
                _function_node("账号密码登录", function_desc="第一章的功能描述"),
            )
        ),
        _modules_json(
            _module_node(
                "登录",
                _function_node("账号密码登录", api_info="第二章的接口信息"),
            )
        ),
    ]

    result = _run_engine(chapters, provider=provider, template=template)

    function = result.modules[0].children[0]
    assert function.function_desc == "第一章的功能描述"
    assert function.api_info == "第二章的接口信息"


# ------------------------------------------------------------------ 落库 + 采纳


def test_candidates_persist_new_fields(client, db, project, admin, headers, provider):
    """API 推导 → `baseline_derive_candidates` 三层都写入两字段。"""
    derive_id = _create_derive(
        client,
        db,
        project,
        admin,
        headers,
        provider,
        _modules_json(
            _module_node(
                "账号模块",
                _function_node(
                    "账号密码登录",
                    _point_node("扫码入口", function_desc="扫码登录入口", api_info="/qrlogin/status"),
                    function_desc=FD,
                    api_info=AI,
                ),
                function_desc="模块级功能描述",
                api_info="模块级接口信息",
            )
        ),
    )

    rows = list(
        db.scalars(
            select(BaselineDeriveCandidate)
            .where(BaselineDeriveCandidate.derive_id == derive_id)
            .order_by(BaselineDeriveCandidate.id)
        ).all()
    )
    by_type = {row.entity_type: row for row in rows}
    assert by_type["module"].function_desc == "模块级功能描述"
    assert by_type["module"].api_info == "模块级接口信息"
    assert by_type["function"].function_desc == FD
    assert by_type["function"].api_info == AI
    assert by_type["feature_point"].function_desc == "扫码登录入口"
    assert by_type["feature_point"].api_info == "/qrlogin/status"


def test_adopt_writes_new_fields_to_structure_tables(
    client, db, project, admin, headers, provider
):
    """采纳候选 → 结构表三层两字段与候选**逐字一致**。"""
    derive_id = _create_derive(
        client,
        db,
        project,
        admin,
        headers,
        provider,
        _modules_json(
            _module_node(
                "账号模块",
                _function_node(
                    "账号密码登录",
                    _point_node("扫码入口", function_desc="扫码登录入口", api_info="/qrlogin/status"),
                    function_desc=FD,
                    api_info=AI,
                ),
                function_desc="模块级功能描述",
                api_info="模块级接口信息",
            )
        ),
    )
    rows = list(
        db.scalars(
            select(BaselineDeriveCandidate)
            .where(BaselineDeriveCandidate.derive_id == derive_id)
            .order_by(BaselineDeriveCandidate.id)
        ).all()
    )
    top = [row for row in rows if row.parent_id is None]
    response = client.post(
        BASE.format(project_id=project.id) + f"/derive/{derive_id}/adopt",
        json={
            "candidates": [
                {"candidate_id": row.id, "action": "create"} for row in top
            ]
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text

    db.expire_all()
    by_type = {row.entity_type: row for row in rows}
    module = db.get(BaselineModule, by_type["module"].adopted_entity_id)
    function = db.get(BaselineFunction, by_type["function"].adopted_entity_id)
    point = db.get(BaselineFeaturePoint, by_type["feature_point"].adopted_entity_id)
    assert module.function_desc == "模块级功能描述"
    assert module.api_info == "模块级接口信息"
    assert function.function_desc == FD
    assert function.api_info == AI
    assert point.function_desc == "扫码登录入口"
    assert point.api_info == "/qrlogin/status"


def test_ac_509_adopted_two_fields_returned_by_baseline_list_endpoints(
    client, db, project, admin, headers, provider
):
    """AC-509：模型按 V5 输出两键 → 采纳后基线三层接口返回两字段；补充说明不丢。

    「详情接口」= 基线管理的三层读接口（模块 / 功能 / 功能点列表，详情面板数据源）；
    「功能描述有值可见 / 空值隐藏、补充说明顺序稳定」由 `BaselineDetailPanel`
    `commonItems`（结构化字段有值才渲染、全部排在「补充说明」之前）保证。
    """
    derive_id = _create_derive(
        client,
        db,
        project,
        admin,
        headers,
        provider,
        _modules_json(
            _module_node(
                "账号模块",
                _function_node(
                    "账号密码登录",
                    _point_node(
                        "扫码入口", function_desc="扫码登录入口", api_info="/qrlogin/status"
                    ),
                    function_desc=FD,
                    api_info=AI,
                ),
                function_desc="模块级功能描述",
                api_info="模块级接口信息",
            )
        ),
    )
    rows = list(
        db.scalars(
            select(BaselineDeriveCandidate)
            .where(BaselineDeriveCandidate.derive_id == derive_id)
            .order_by(BaselineDeriveCandidate.id)
        ).all()
    )
    top = [row for row in rows if row.parent_id is None]
    response = client.post(
        BASE.format(project_id=project.id) + f"/derive/{derive_id}/adopt",
        json={"candidates": [{"candidate_id": row.id, "action": "create"} for row in top]},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    db.expire_all()
    by_type = {row.entity_type: row for row in rows}

    module_items = client.get(
        BASE.format(project_id=project.id) + "/modules", headers=headers
    ).json()["items"]
    module = next(
        item for item in module_items if item["id"] == by_type["module"].adopted_entity_id
    )
    assert module["function_desc"] == "模块级功能描述"
    assert module["api_info"] == "模块级接口信息"
    assert module["description"] == "账号模块描述"

    function_items = client.get(
        BASE.format(project_id=project.id) + "/functions", headers=headers
    ).json()["items"]
    function = next(
        item
        for item in function_items
        if item["id"] == by_type["function"].adopted_entity_id
    )
    assert function["function_desc"] == FD
    assert function["api_info"] == AI
    assert function["description"] == "账号密码登录描述"

    point_items = client.get(
        BASE.format(project_id=project.id)
        + f"/functions/{function['id']}/feature-points",
        headers=headers,
    ).json()
    point = next(
        item
        for item in point_items
        if item["id"] == by_type["feature_point"].adopted_entity_id
    )
    assert point["function_desc"] == "扫码登录入口"
    assert point["api_info"] == "/qrlogin/status"
    assert point["description"] == "扫码入口描述"


# ------------------------------------------------------------------ 增量候选清单（context.py）


def test_baseline_index_carries_new_fields(db: Session, project, admin):
    """`baseline_index` 的 `BaselineTarget` 带两字段；key 集合不变。"""
    module = BaselineModule(
        project_id=project.id, name="账号模块", created_by=admin.id
    )
    db.add(module)
    db.flush()
    function = BaselineFunction(
        project_id=project.id,
        module_id=module.id,
        name="账号密码登录",
        created_by=admin.id,
        function_desc=FD,
        api_info=AI,
    )
    db.add(function)
    db.flush()
    point = BaselineFeaturePoint(
        project_id=project.id,
        function_id=function.id,
        name="扫码入口",
        created_by=admin.id,
        function_desc="扫码登录入口",
        api_info="/qrlogin/status",
    )
    db.add(point)
    db.flush()

    index = baseline_index(db, project_id=project.id)
    target = index[("function", function.id)]
    assert target.function_desc == FD
    assert target.api_info == AI
    point_target = index[("feature_point", point.id)]
    assert point_target.function_desc == "扫码登录入口"
    assert point_target.api_info == "/qrlogin/status"
    assert set(index) == {
        ("function", function.id),
        ("feature_point", point.id),
    }


def test_render_brief_contains_new_fields_with_old_structured_intact():
    """清单行含「功能描述：…」「接口信息：…」；原有三字段仍完整渲染。"""
    brief = render_baseline_brief(
        {
            ("function", 1): BaselineTarget(
                name="账号密码登录",
                function_desc="账号登录",
                ui_elements=UI,
                constraints=CS,
                api_info="接口路径：/login",
                expected_results=ER,
            )
        }
    )
    assert "功能描述：账号登录" in brief
    assert f"界面元素：{UI}" in brief
    assert f"约束条件：{CS}" in brief
    assert "接口信息：接口路径：/login" in brief
    assert f"预期结果：{ER}" in brief
    # 字段分工顺序：功能描述 → 界面元素 → 约束条件 → 接口信息 → 预期结果
    labels = ["功能描述：", "界面元素：", "约束条件：", "接口信息：", "预期结果："]
    positions = [brief.index(label) for label in labels]
    assert positions == sorted(positions)


def test_render_brief_budget_keeps_old_structured_fields():
    """有结构化字段时仍按 _WITH_STRUCTURED 比例降档，且挤掉的是**整行**，
    不是把单行里的三字段/两字段截断——一行里的所有结构化字段完整保留。
    """
    targets = {
        ("function", i): BaselineTarget(
            name=f"登录{i}",
            function_desc="账号登录",
            ui_elements=UI,
            constraints=CS,
            api_info="接口路径：/login",
            expected_results=ER,
        )
        for i in range(200)
    }
    brief = render_baseline_brief(targets, max_chars=1000)

    assert len(brief) <= int(1000 * BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED) + 40
    # 至少第一条完整保留：三旧字段 + 两新字段都在同一行，没有被打断
    first_line = brief.splitlines()[0]
    for fragment in (
        "功能描述：账号登录",
        f"界面元素：{UI}",
        f"约束条件：{CS}",
        "接口信息：接口路径：/login",
        f"预期结果：{ER}",
    ):
        assert fragment in first_line
