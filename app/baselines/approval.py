"""「生效集合」：被分点审核驳回的实体（T94 / AC-135 / AC-137 / AC-279）。

**这是 05 与分点审核之间唯一的耦合点**，因此单独成模块、只依赖模型，
不 import 服务层（避免 `service → derive → incremental.context → 本模块` 的循环）。

规则（12.10 期修正，用户 2026-12-02 拍板「方案 A」）：

1. 项目内**从未出现过任何审核轮次** → 返回 `None`，表示"不过滤"；
2. 否则，「驳回黑名单」= 该项目**所有轮次**里 `decision='rejected'` 的条目；
   黑名单里的实体出局；
3. 父被驳回 → 子自动出局（模块不在 → 其下功能出局，依此类推）；
4. **从未进入任何轮次的实体保留**——它们只是"还没审"，不是"被驳回"。

第 1 条是兼容性关键：手工建基线、从不提交审核的项目不能被清空。

第 4 条是 12.10 期修的 BUG：改造前实现是「只收最近一轮 `decision='approved'` 的条目」，
等于把「没审过」当成「被驳回」。后果是清单被砍到只剩最近一轮覆盖过的少数节点
（真实事故：项目 37281 有 28 个 active 功能，模型只看到 1 条，于是把 6 个无关章节
全部硬套到同一个目标上，见 `specs/12.10-incremental-match-fix/`）。

**返回的仍是"允许集"而不是"驳回集"**：三个调用点都是 `if key not in allowed: 跳过`，
保持这个契约不变，调用点零改动。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineModule,
)
from app.models.baseline_review import BaselineReviewItem, BaselineReviewRound

EntityKey = tuple[str, int]


def latest_approved_round(
    session: Session, project_id: int
) -> BaselineReviewRound | None:
    return session.scalar(
        select(BaselineReviewRound)
        .where(
            BaselineReviewRound.project_id == project_id,
            BaselineReviewRound.status == "approved",
        )
        .order_by(BaselineReviewRound.id.desc())
    )


def _rejected_entities(session: Session, project_id: int) -> set[EntityKey]:
    """项目所有轮次里被明确驳回的实体（跨轮次累积，不看轮次状态）。"""
    return {
        (entity_type, entity_id)
        for entity_type, entity_id in session.execute(
            select(BaselineReviewItem.entity_type, BaselineReviewItem.entity_id).where(
                BaselineReviewItem.project_id == project_id,
                BaselineReviewItem.decision == "rejected",
            )
        ).all()
    }


def approved_entities(
    session: Session, project_id: int
) -> set[EntityKey] | None:
    """返回允许集；`None` 表示"项目还没用过审核，不要过滤"。"""
    has_round = session.scalar(
        select(BaselineReviewRound.id)
        .where(BaselineReviewRound.project_id == project_id)
        .limit(1)
    )
    if has_round is None:
        return None

    rejected = _rejected_entities(session, project_id)
    rejected_modules = {entity_id for kind, entity_id in rejected if kind == "module"}
    rejected_functions = {
        entity_id for kind, entity_id in rejected if kind == "function"
    }
    rejected_points = {
        entity_id for kind, entity_id in rejected if kind == "feature_point"
    }

    modules = list(
        session.scalars(
            select(BaselineModule.id).where(
                BaselineModule.project_id == project_id,
                BaselineModule.status == "active",
            )
        )
    )
    kept_modules = {module_id for module_id in modules if module_id not in rejected_modules}

    functions = session.execute(
        select(BaselineFunction.id).where(
            BaselineFunction.project_id == project_id,
            BaselineFunction.status == "active",
            BaselineFunction.module_id.in_(kept_modules),
        )
    ).all()
    kept_functions = {
        function_id
        for (function_id,) in functions
        if function_id not in rejected_functions
    }

    points = session.execute(
        select(BaselineFeaturePoint.id).where(
            BaselineFeaturePoint.project_id == project_id,
            BaselineFeaturePoint.status == "active",
            BaselineFeaturePoint.function_id.in_(kept_functions),
        )
    ).all()
    kept_points = {
        point_id for (point_id,) in points if point_id not in rejected_points
    }

    result: set[EntityKey] = set()
    result.update(("module", entity_id) for entity_id in kept_modules)
    result.update(("function", entity_id) for entity_id in kept_functions)
    result.update(("feature_point", entity_id) for entity_id in kept_points)
    return result


__all__ = ["EntityKey", "approved_entities", "latest_approved_round"]
