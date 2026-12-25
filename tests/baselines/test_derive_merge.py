"""AC-486 / AC-487（T287 · 17-12）：同域归并判据 + D7 跨模块先迁后合。

验证：
- 同域映射表是**有限枚举 8 条**，不泛化；
- 正例：`/login` 并入「账号密码登录」（业务功能名不变、api_info 并入、功能点挂过来、接口型功能节点移除）；
- 负例：`/login/log` / `/loginlog` **不**并入「登录日志」；
- 判据 ①（同模块字面相同）与判据 ③（同模块内功能点业务词双向包含）各有对例；
- D7：不同模块时先迁接口型功能（连同其功能点）到业务功能模块，再归并；
  只走「接口型 → 业务型」单向；`moved_from_module_id` 在候选树留痕（原模块名）；
- 步骤 5 保险：归并会让功能点总数变化 → **整对回滚，不归并**。
"""

import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.baselines import derive as derive_engine
from app.llm.mock import MockProvider
from app.llm.provider import get_provider
from app.main import app as fastapi_app
from app.models.incremental import PromptTemplate


def _function(
    name: str,
    *,
    api_info: str | None = None,
    function_desc: str | None = None,
    points: tuple[str, ...] = (),
) -> derive_engine.CandidateNode:
    return derive_engine.CandidateNode(
        entity_type="function",
        name=name,
        api_info=api_info,
        function_desc=function_desc,
        children=[
            derive_engine.CandidateNode(entity_type="feature_point", name=point)
            for point in points
        ],
    )


def _module(name: str, *functions: derive_engine.CandidateNode):
    return derive_engine.CandidateNode(
        entity_type="module", name=name, children=list(functions)
    )


def _point_names(function: derive_engine.CandidateNode) -> list[str]:
    return [point.name for point in function.children]


# ------------------------------------------------------------------ 映射表有限枚举


def test_domain_alias_table_is_limited_enum():
    """同域映射表固定 8 条，且不含 `login/log` / `loginlog`（不泛化）。"""
    assert derive_engine.DOMAIN_ALIAS == {
        "login": "登录",
        "qrlogin": "二维码登录",
        "file/upload": "上传",
        "file/download": "下载",
        "file/newDir": "新建文件夹",
        "file/movefile": "移动文件",
        "file/delfile": "删除文件",
        "file/search": "搜索文件",
    }
    assert "login/log" not in derive_engine.DOMAIN_ALIAS
    assert "loginlog" not in derive_engine.DOMAIN_ALIAS


# ------------------------------------------------------------------ AC-486 正例 / 负例


def test_ac_486_login_merges_into_business_function():
    """正例：`/login` 并入「账号密码登录」——api_info 并入、功能点挂过来、接口节点移除、幂等。"""
    business = _function(
        "账号密码登录",
        api_info="接口路径：/login/old\n请求方式：GET",
        function_desc="账号登录",
        points=("密码校验",),
    )
    interface = _function(
        "/login",
        api_info="接口路径：/login\n请求方式：POST\n请求数据：username、pwd\n返回数据：cookie",
        points=("登录校验",),
    )
    module = _module("登录", business, interface)

    merged = derive_engine.merge_same_domain_functions([module])

    assert len(merged) == 1
    assert [fn.name for fn in merged[0].children] == ["账号密码登录"]
    only = merged[0].children[0]
    assert only is business  # 业务功能节点存活，名字不变
    assert only.api_info == (
        "接口路径：/login/old\n请求方式：GET\n"
        "接口路径：/login\n请求方式：POST\n请求数据：username、pwd\n返回数据：cookie"
    )
    # 功能点挂到业务功能下（原功能点在 + 接口功能点）
    assert _point_names(only) == ["密码校验", "登录校验"]
    assert only.function_desc == "账号登录"

    # 幂等：再跑一次不变
    again = derive_engine.merge_same_domain_functions(merged)
    assert [fn.name for fn in again[0].children] == ["账号密码登录"]
    assert _point_names(again[0].children[0]) == ["密码校验", "登录校验"]


def test_ac_486_login_log_is_not_merged():
    """负例：`/login/log` 与 `/loginlog` **不**并入「登录日志」（映射表不泛化）。"""
    business = _function("登录日志", function_desc="查看登录日志")
    interface_slash = _function(
        "/login/log",
        api_info="接口路径：/login/log\n请求方式：GET",
        points=("查询",),
    )
    interface_word = _function(
        "/loginlog",
        api_info="接口路径：/loginlog\n请求方式：GET",
        points=("列表",),
    )
    module = _module("登录", business, interface_slash, interface_word)

    merged = derive_engine.merge_same_domain_functions([module])

    assert sorted(fn.name for fn in merged[0].children) == [
        "/login/log",
        "/loginlog",
        "登录日志",
    ]
    assert business.api_info is None
    assert _point_names(business) == []
    assert business.moved_from_module_id is None


# ------------------------------------------------------------------ AC-487 功能点不换挂


def test_ac_487_point_count_and_parent_relation_preserved():
    """归并前后功能点总数一致，每个功能点的父功能关系一致（仅允许接口功能被并入业务功能）。"""
    business = _function("账号密码登录", points=("密码校验",))
    interface = _function(
        "/login",
        api_info="接口路径：/login",
        points=("登录校验", "错误次数限制"),
    )
    module = _module("登录", business, interface)

    before_points = [
        point
        for fn in module.children
        for point in fn.children
    ]
    assert len(before_points) == 3

    merged = derive_engine.merge_same_domain_functions([module])

    only = merged[0].children[0]
    after_points = list(only.children)
    assert len(after_points) == 3
    # 同一批功能点对象（没有丢、没有新造）
    assert {id(p) for p in after_points} == {id(p) for p in before_points}
    assert _point_names(only) == ["密码校验", "登录校验", "错误次数限制"]


# ------------------------------------------------------------------ 判据 ① / 判据 ③ 对例


def test_criterion_1_literal_same_name_in_same_module():
    """判据 ①：同模块内接口路径首段与业务功能核心名字面相同 → 合并。"""
    business = _function("login", points=())
    interface = _function(
        "/login",
        api_info="接口路径：/login",
        points=("校验",),
    )
    module = _module("api", business, interface)

    merged = derive_engine.merge_same_domain_functions([module])

    assert [fn.name for fn in merged[0].children] == ["login"]
    assert _point_names(business) == ["校验"]
    assert business.api_info == "接口路径：/login"


def test_criterion_3_same_module_feature_point_contains_business_word():
    """判据 ③：同模块内，功能点业务词与业务功能核心名双向包含 → 合并。"""
    business = _function("上传文件", points=())
    interface = _function(
        "/file/newfile",
        api_info="接口路径：/file/newfile",
        points=("上传",),
    )
    module = _module("文件", business, interface)

    merged = derive_engine.merge_same_domain_functions([module])

    assert [fn.name for fn in merged[0].children] == ["上传文件"]
    assert _point_names(business) == ["上传"]
    assert business.api_info == "接口路径：/file/newfile"


# ------------------------------------------------------------------ D7 跨模块先迁后合


def test_d7_cross_module_migrates_interface_fn_then_merges():
    """D7：接口型功能在「文件」、业务功能在「上传」→ 先整体迁到「上传」→ 再归并。"""
    source_module = _module(
        "文件",
        _function(
            "/file/upload",
            api_info="接口路径：/file/upload\n请求方式：POST",
            points=("上传文件",),
        ),
    )
    target_module = _module("上传", _function("上传", points=()))
    business = target_module.children[0]

    modules = derive_engine.merge_same_domain_functions([source_module, target_module])

    # 接口型功能已从原模块迁走（原模块不再挂着它）
    assert source_module.children == []
    # 归并结果在业务功能所在模块里，且只剩一条「上传」
    assert [fn.name for fn in target_module.children] == ["上传"]
    assert business is target_module.children[0]
    assert _point_names(business) == ["上传文件"]
    assert business.api_info == "接口路径：/file/upload\n请求方式：POST"
    # D7 留痕：原模块名（仅候选树内存留痕；DB 落库不在 T287）
    assert business.moved_from_module_id == "文件"


def test_d7_one_way_business_function_never_moves():
    """只走「接口型 → 业务型」单向：业务功能永不迁到接口型功能所在模块。"""
    interface_module = _module(
        "文件",
        _function(
            "/file/download",
            api_info="接口路径：/file/download",
            points=("下载文件",),
        ),
    )
    business_module = _module("下载", _function("下载", points=()))

    derive_engine.merge_same_domain_functions([interface_module, business_module])

    # 业务功能仍在自己的模块；接口型所在模块已空
    assert [fn.name for fn in business_module.children] == ["下载"]
    assert interface_module.children == []


# ------------------------------------------------------------------ 步骤 5 保险：整对回滚


def test_step5_rolls_back_whole_pair_when_point_count_would_change():
    """归并会让功能点总数变化（同名点被去重）→ **整对回滚，不归并**。"""
    business = _function(
        "账号密码登录",
        function_desc="账号登录",
        points=("登录校验", "密码校验"),
    )
    interface = _function(
        "/login",
        api_info="接口路径：/login",
        points=("登录校验",),  # 与业务功能的功能点同名 → 归并会丢一条
    )
    module = _module("登录", business, interface)

    merged = derive_engine.merge_same_domain_functions([module])

    # 回滚：两条功能都还在、字段原样
    assert [fn.name for fn in merged[0].children] == ["账号密码登录", "/login"]
    assert business.api_info is None
    assert _point_names(business) == ["登录校验", "密码校验"]
    assert _point_names(interface) == ["登录校验"]
    assert business.moved_from_module_id is None


# ------------------------------------------------------------------ 与 run_derive 串联


@pytest.fixture
def provider() -> MockProvider:
    mock = MockProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: mock
    return mock


def test_run_derive_applies_same_domain_merge(db: Session, provider: MockProvider):
    """`run_derive` 收尾会自动跑同域归并（模型没归对时的兜底）。"""
    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None
    payload = json.dumps(
        {
            "modules": [
                {
                    "name": "登录",
                    "description": "登录模块",
                    "functions": [
                        {
                            "name": "账号密码登录",
                            "description": "账号登录",
                            "feature_points": [],
                        },
                        {
                            "name": "/login",
                            "description": "",
                            "api_info": "接口路径：/login\n请求方式：POST",
                            "feature_points": [{"name": "登录校验"}],
                        },
                    ],
                }
            ]
        },
        ensure_ascii=False,
    )
    provider.queue = [payload]

    result = derive_engine.run_derive(
        provider=provider,
        template=template,
        document_name="需求说明书",
        version_no=1,
        chapters=[
            {
                "id": 1,
                "title": "登录",
                "level": 1,
                "content": "账号密码登录",
                "char_count": 6,
            }
        ],
        existing_brief="",
    )

    assert result.module_count == 1
    assert [fn.name for fn in result.modules[0].children] == ["账号密码登录"]
    merged_function = result.modules[0].children[0]
    assert merged_function.api_info == "接口路径：/login\n请求方式：POST"
    assert _point_names(merged_function) == ["登录校验"]
