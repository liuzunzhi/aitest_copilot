"""测试公共夹具。"""

import os
import sys
from collections.abc import Iterator

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.common.config import get_settings
from app.common.db import get_db, get_engine, reset_engine
from app.common.settings import cache_clear
from app.main import app as fastapi_app
from app.models.llm import LLMProviderConfig


def _diagnose_db_unreachable(exc: Exception) -> str:
    """把连接失败翻译成「下一步该做什么」。

    容器没起、库不存在、密码不对，症状都是「连不上」，但修法完全不同——
    直接把原始异常抛给使用者，等于让 TA 自己猜。

    **MySQL 的错误码要分清**（这是本函数最容易写错的地方）：
    - `1044 / 42000` "Access denied for user 'x' to database 'y'" → **库不存在**
      （或该账号对这个库没有权限）；
    - `1045 / 28000` "Access denied for user 'x' (using password: YES)" → **密码不对**。
    两者都是 "Access denied"，靠有没有 `to database` / `using password` 区分。
    """
    text = str(exc)
    if "Unknown database" in text or "to database" in text:
        return (
            "MySQL 服务在跑，但**目标库不存在**（或当前账号对该库没有权限）。\n"
            "  修法：① 确认 DSN 里的库名拼写；"
            "② 建库后 `alembic upgrade head`。\n"
            f"  原始错误：{text}"
        )
    if "Access denied" in text:
        return (
            "MySQL 服务在跑，但**账号或密码不对**。\n"
            f"  修法：核对 DSN 里的用户名 / 密码（原始错误：{text}）"
        )
    return (
        "**MySQL 连不上**——最常见的原因是 Docker Desktop 没启动、容器没起来。\n"
        "  修法：① 启动 Docker Desktop；② `docker ps` 确认 aitest-mysql 在跑；\n"
        "        ③ 起不来就 `docker start aitest-mysql`；\n"
        "        ④ 仍不通则核对 DB_DSN 里的 host / port / 库名。\n"
        f"  原始错误：{text}"
    )


def _switch_to_test_database() -> str | None:
    """把单测连接切到独立测试库（`TEST_DB_DSN`），保护开发库数据。

    `.env` 的 `DB_DSN` 通常指向开发库，而会话级清理会 DELETE 全部业务表
    （2026-12-10 曾把开发库的 admin 与项目数据清空）。所以单测优先用
    `TEST_DB_DSN`。当前库名已带测试标记时尊重显式设置、不再切换——
    e2e 由 `scripts/run_e2e.py` 注入指向 `*_e2e` 的 `DB_DSN` 即属此类。
    """
    settings = get_settings()
    current_db = (sa.engine.make_url(settings.db_dsn).database or "").lower()
    if any(marker in current_db for marker in _SAFE_PURGE_DB_MARKERS):
        return None
    if not settings.test_db_dsn:
        return None

    os.environ["DB_DSN"] = settings.test_db_dsn
    get_settings.cache_clear()
    reset_engine()
    return settings.test_db_dsn


@pytest.fixture(scope="session", autouse=True)
def _require_database() -> None:
    """session 级守卫：**数据库连不上就立刻中断整个会话**。

    为什么要这个守卫：MySQL 容器没启动时，几百条用例会**各报一遍**
    `Can't connect to MySQL server on '127.0.0.1'`——看着像几百个代码问题，
    实际只有一个环境问题。加了这个守卫之后，「环境坏」和「代码坏」
    在第一秒就分得清清楚楚。

    **用 `pytest.exit` 而不是抛异常**：抛异常会让 pytest 把每条用例都报成
    setup error（又回到「几百条红」）；`pytest.exit` 直接结束会话，
    只留一条说明。

    需要在**不连数据库**的环境跑用例时（例如只跑 `tests/test_config.py`），
    设 `SKIP_DB_PRECHECK=1` 跳过本守卫。
    """
    if os.getenv("SKIP_DB_PRECHECK") == "1":
        return

    _switch_to_test_database()
    try:
        connection = get_engine().connect()
    except Exception as exc:  # noqa: BLE001 - 这里要翻译成可操作的指引
        pytest.exit(
            "\n[环境] 数据库不可用，已中断本次测试会话。\n"
            f"{_diagnose_db_unreachable(exc)}\n",
            returncode=1,
        )
    else:
        connection.close()


# 这些表存的是**迁移种子与运行期配置**，清空会让 `get_setting` 抛 KeyError。
_PRESERVED_TABLES = frozenset(
    {"alembic_version", "system_settings", "prompt_templates", "llm_providers"}
)

# 只有库名带这些标记的库才允许被会话级清理自动清空，其余必须显式授权。
_SAFE_PURGE_DB_MARKERS = ("_test", "_e2e", "_clean")
_PURGE_OVERRIDE_ENV = "ALLOW_DB_PURGE"


def _purge_guard(engine: sa.Engine) -> tuple[bool, str]:
    """判断当前库是否允许被自动清空。

    清理会 DELETE 掉 users / projects 等全部业务表。`.env` 的 `DB_DSN`
    默认指向开发库时，跑一次 `pytest` 就足以删光 admin 账号与项目数据
    （2026-12-10 真实发生过）。所以默认只认库名带测试标记的库；
    开发库必须显式设置 `ALLOW_DB_PURGE=1` 才清。
    """
    if os.getenv(_PURGE_OVERRIDE_ENV) == "1":
        return True, f"{_PURGE_OVERRIDE_ENV}=1 显式授权"
    db_name = (engine.url.database or "").lower()
    if any(marker in db_name for marker in _SAFE_PURGE_DB_MARKERS):
        return True, f"库名 {db_name} 带测试标记"
    return False, db_name


def _purge_residual_rows() -> None:
    """删除业务表里的残留行，保留种子/配置表。"""
    engine = get_engine()
    table_names = [
        name
        for name in sa.inspect(engine).get_table_names()
        if name not in _PRESERVED_TABLES
    ]
    if not table_names:
        return

    with engine.begin() as connection:
        # 关掉外键检查，免去逐表推导删除顺序。
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for name in table_names:
            connection.execute(text(f"DELETE FROM `{name}`"))
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 1"))


def _is_e2e_session(pytestconfig: pytest.Config) -> bool:
    """本次会话是不是**前台 e2e**。

    e2e 库（`aitest_copilot_e2e`）是**长期库**：里面有手工维护的 `admin` 账号
    与人工造的数据，清库是后端单测的职责，不该由前台会话触发。

    **为什么必须显式判断**（15 期 T244 真实事故）：`scripts/run_e2e.py` 只把
    `DB_DSN=..._e2e` 注入 uvicorn 子进程；但只要有人在 shell 里 `export DB_DSN`
    指向 e2e 库，pytest 子进程就会继承它 → 库名带 `_e2e` 标记 →
    `_switch_to_test_database` 尊重显式设置不再切换 → 会话级清理把 **e2e 库的
    `users` 整表删光**（表现为所有 e2e 用例 401 `INVALID_CREDENTIALS`）。

    判据用两个「只有前台会话才有的」特征（任一命中即视为 e2e）：
    `-m e2e` 的 markexpr，或 pytest-playwright 的 `--base-url`。
    """
    if (pytestconfig.getoption("markexpr", "") or "").strip() == "e2e":
        return True
    return bool(pytestconfig.getoption("base_url", None))


@pytest.fixture(scope="session", autouse=True)
def _purge_residual_test_data(
    _require_database, pytestconfig: pytest.Config
) -> Iterator[None]:
    """会话前后各清一次业务表，切断「真 commit 的用例」留下的跨轮脏数据。

    `db` 夹具靠外层事务回滚隔离，但少数用例（并发、跨会话）必须走
    `session_scope()` 建独立物理连接做**真 commit**——这类写入不受夹具
    事务约束，清理不净就会累积到下一轮，表现为「断言 count == 0 却拿到
    残留」的假红。

    所以在这里补一道兜底：开跑前清一次（上一轮的遗留），收尾再清一次
    （本轮留下的）。种子/配置表在 `_PRESERVED_TABLES` 白名单里，不动。

    注意：本夹具假设测试库不承载人工数据——这与现有用例「断言空库」
    的前提一致。`SKIP_DB_PRECHECK=1`（不连库的场景）时整体跳过；
    **前台 e2e 会话也整体跳过**（e2e 库有手工维护的 admin，见 `_is_e2e_session`）。
    """
    if os.getenv("SKIP_DB_PRECHECK") == "1":
        yield
        return

    # 前台 e2e 会话一律不清库（见 `_is_e2e_session`：e2e 库有手工维护的 admin）。
    # 前台数据由 `tests/e2e/conftest.py::cleanup_e2e_data` 按 `e2e-` 前缀清理。
    if _is_e2e_session(pytestconfig):
        print("\n[测试隔离] 本次是前台 e2e 会话，跳过会话级业务表清理。")
        yield
        return

    engine = get_engine()
    allowed, reason = _purge_guard(engine)
    if not allowed:
        print(
            f"\n[测试隔离] 跳过会话级业务表清理：库 `{reason}` 不带测试标记，"
            f"自动清理会删光开发库的账号与项目数据。\n"
            f"  确需在开发库上跑全量用例时，显式设置 {_PURGE_OVERRIDE_ENV}=1；"
            f"更推荐把 DB_DSN 指向独立测试库（库名带 _test / _e2e / _clean）。\n",
            file=sys.stderr,
        )
        yield
        return

    _purge_residual_rows()
    cache_clear()

    leftover = get_engine().connect()
    try:
        settings_count = leftover.execute(
            text("SELECT COUNT(*) FROM system_settings")
        ).scalar()
    finally:
        leftover.close()
    if not settings_count:
        pytest.exit(
            "\n[环境] 测试库的 system_settings 为空（迁移种子缺失）。\n"
            "  修法：先执行 `alembic upgrade head` 再跑测试。\n",
            returncode=1,
        )

    yield

    _purge_residual_rows()
    cache_clear()


@pytest.fixture
def db() -> Iterator[Session]:
    """绑定在外层事务上的会话。

    用例内的写入通过 savepoint 提交，用例结束后外层事务整体回滚，
    不会污染开发库中已提交的数据。
    """
    connection = get_engine().connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture(autouse=True)
def _isolate_llm_providers(db: Session):
    """用例期间**屏蔽** `llm_providers` 里的真实配置。

    **断网红线**：任何一条测试都不允许产生真实 socket。

    开发库里可能配着真的 MiniMax / DeepSeek 配置（管理员在系统设置页
    存进去的）。`get_provider` 查库拿到它就会真的发 HTTP 请求——
    既慢又不确定，还可能把测试数据发到外部服务。

    所以每个用例开始前把默认配置行临时摘掉：需要测真实 Provider 的用例
    自己用 `make_provider` 夹具造一条（密文 + 假 Key），不依赖开发库。
    用例结束后外层事务回滚，配置自动还原。
    """
    rows = db.scalars(
        select(LLMProviderConfig).where(LLMProviderConfig.is_default == 1)
    ).all()
    if not rows:
        yield
        return

    for row in rows:
        db.delete(row)
    db.flush()
    yield


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    """走真实 HTTP 栈的客户端，数据库依赖指向用例会话。"""
    fastapi_app.dependency_overrides[get_db] = lambda: db
    try:
        with TestClient(fastapi_app) as test_client:
            yield test_client
    finally:
        fastapi_app.dependency_overrides.clear()
