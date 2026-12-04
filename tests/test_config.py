"""配置加载测试（T02 / 06-T84）。

核心断言：缺 DB_DSN 时必须构造失败，不能带空配置启动。

06 期起 `LLM_SECRET_KEY` 也必填（同一口径）——缺它同样构造失败。
"""

import pytest
from pydantic import ValidationError

from app.common.config import Settings, get_settings

DSN = "mysql+pymysql://u:p@127.0.0.1:3306/db"
SECRET = "test-llm-secret-key"


def test_missing_db_dsn_raises(monkeypatch, tmp_path):
    """缺 DB_DSN 时抛 ValidationError，而不是用空串跑起来。"""
    monkeypatch.delenv("DB_DSN", raising=False)
    monkeypatch.chdir(tmp_path)  # 确保读不到项目根目录的 .env

    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)

    assert "db_dsn" in str(exc.value)


def test_empty_db_dsn_raises():
    """空串等同缺失。"""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, db_dsn="")


def test_defaults():
    s = Settings(_env_file=None, db_dsn=DSN, llm_secret_key=SECRET)

    assert s.redis_url == "redis://127.0.0.1:6379/0"
    assert s.bcrypt_cost == 12
    assert s.llm_secret_key == SECRET


def test_reads_from_env_file(tmp_path, monkeypatch):
    # pydantic-settings 的取值优先级是「环境变量 > `_env_file`」，
    # 而本用例的用意是「从指定文件读」——若环境里恰好有 `DB_DSN`
    # （全量回归时我们会设 `DB_DSN` 指到干净库），它会盖掉文件里的值，
    # 让本用例必红。这是**用例自身的环境依赖缺陷**，不是业务代码的问题。
    #
    # 修法：先把环境变量清掉，让断言只考察「从文件读」这一件事。
    # 断言本身一字未改，强度不变。
    for key in ("DB_DSN", "REDIS_URL", "BCRYPT_COST", "LLM_SECRET_KEY"):
        monkeypatch.delenv(key, raising=False)

    env = tmp_path / ".env"
    env.write_text(
        f"DB_DSN={DSN}\n"
        "REDIS_URL=redis://127.0.0.1:6379/3\n"
        "BCRYPT_COST=10\n"
        f"LLM_SECRET_KEY={SECRET}\n",
        encoding="utf-8",
    )

    s = Settings(_env_file=env)

    assert s.db_dsn == DSN
    assert s.redis_url == "redis://127.0.0.1:6379/3"
    assert s.bcrypt_cost == 10
    assert s.llm_secret_key == SECRET


def test_missing_llm_secret_key_raises():
    """06 期 AC-118：缺 LLM_SECRET_KEY 必须构造失败（与 db_dsn 同口径）。"""
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None, db_dsn=DSN)

    assert "llm_secret_key" in str(exc.value)


def test_empty_llm_secret_key_raises():
    """空串等同缺失——不允许用空主密钥加密 API Key。"""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, db_dsn=DSN, llm_secret_key="")


@pytest.mark.parametrize("cost", [3, 17])
def test_bcrypt_cost_out_of_range(cost):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None, db_dsn=DSN, llm_secret_key=SECRET, bcrypt_cost=cost
        )


def test_get_settings_is_cached(monkeypatch):
    monkeypatch.setenv("DB_DSN", DSN)
    monkeypatch.setenv("LLM_SECRET_KEY", SECRET)
    get_settings.cache_clear()

    assert get_settings() is get_settings()

    get_settings.cache_clear()
