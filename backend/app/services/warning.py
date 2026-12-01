"""预警发布领域服务：字段、状态和动作来自业务配置，含跨模块联动。

数据流：预警已发布 → 影响避难场所启用状态；预警解除 → 结束该预警的依据联。
预警发布持续产出「已生效 / 解除」事实，避难场所使用准备依据联复核收人和关场资格。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.orchestrator import on_warning_published
from app.services.shelter_handling import (
    end_slips_for_warning,
    record_fact,
    warning_covers_shelter,
)


class WarningService(BaseModuleService):
    MODULE = "warning"
    ENTITY = "预警"
    OPERATION_TERM = "确认接收"
    LIST_FIELDS = ["预警编号", "预警类型", "发布范围", "片区", "发布时间", "接收确认", "解除条件", "预警状态", "备注说明"]
    REQUIRED_FIELDS = ["预警编号", "预警类型", "发布范围"]
    STATUS_ORDER = ["草稿", "待确认", "已发布", "已解除"]
    ACTION_RULES = {"确认接收": "已发布", "扩大范围": "待确认", "解除预警": "已解除"}
    NEGATIVE_ACTIONS = []

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is None:
            return entry, missing
        # 可选的显式覆盖场所：登记时写明影响范围包含哪些避难场所。
        raw = values.get("覆盖场所")
        if raw not in (None, ""):
            entry["覆盖场所"] = raw
        return entry, missing

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry, message = super().run_action(entry_id, action)
        if entry is None:
            return entry, message

        # 跨模块联动：预警发布后影响避难场所状态，并产出「已生效」事实。
        # 同一预警对同一场所的重复确认只记一次，由 record_fact 去重。
        if action == "确认接收" and entry.get("status") == "已发布":
            entry["预警状态"] = "已发布"
            result = on_warning_published(entry_id)
            affected = result.get("affected_shelters", 0)
            effective = self._emit_facts(entry, "已生效", note="预警发布生效")
            if affected > 0:
                message += f"；该预警已影响{affected}个避难场所（推进为待准备状态）"
            if effective:
                message += f"；已登记{effective}个避难场所的生效事实与准备依据联"
            if not effective and affected == 0:
                message += "；该预警的生效事实此前已登记，未重复记录"

        # 预警解除：为覆盖场所追加解除事实，结束该预警名下的依据联。
        if action == "解除预警" and entry.get("status") == "已解除":
            entry["预警状态"] = "已解除"
            released = self._emit_facts(entry, "解除", note="预警解除")
            ended = end_slips_for_warning(entry_id)
            if released:
                message += f"；已通知{released}个避难场所该预警解除"
            if ended:
                message += f"，结束{len(ended)}张依据联（历史编号和接收资格保留）"
        return entry, message

    def _emit_facts(self, warning: dict[str, Any], fact: str, *, note: str) -> int:
        """向影响范围内的避难场所追加事实；重复确认只记一次。"""
        count = 0
        for shelter in self._covered_shelters(warning):
            _, created = record_fact(warning, shelter, fact, note=note)
            if created:
                count += 1
        return count

    @staticmethod
    def _covered_shelters(warning: dict[str, Any]) -> list[dict[str, Any]]:
        from app.store import store

        return [
            shelter for shelter in store.rows("shelter")
            if warning_covers_shelter(warning, shelter)
        ]
