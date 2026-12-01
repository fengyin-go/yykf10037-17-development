"""避难场所领域服务：字段、状态和动作来自业务配置。

除通用流转外，本模块承接准备依据联的办理：
- 确认准备：必须有覆盖本场所且有效预警支撑的生效依据联；
- 关闭撤离：不能越过仍在接收的场所，也不能在还有有效预警覆盖时凭单份解除关场。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.shelter_handling import (
    active_slips,
    active_warnings_for_shelter,
    eligibility,
    end_slips_for_warning,
    register_preparation,
)
from app.store import store


class ShelterService(BaseModuleService):
    MODULE = "shelter"
    ENTITY = "场所"
    OPERATION_TERM = "确认准备"
    LIST_FIELDS = ["场所名称", "场所类型", "容纳人数", "所在区域", "设施情况", "管理单位", "场所状态", "备注说明"]
    REQUIRED_FIELDS = ["场所名称", "场所类型", "容纳人数"]
    STATUS_ORDER = ["草稿", "待准备", "已启用", "已关闭"]
    ACTION_RULES = {
        "确认准备": "已启用",
        "扩容调整": "待准备",
        "结束准备": "草稿",
        "关闭撤离": "已关闭",
    }
    NEGATIVE_ACTIONS = []

    def run_action(
        self, entry_id: int, action: str, *, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "确认准备":
            check = eligibility(entry_id)
            if not check.get("可接纳"):
                reasons = "、".join(check.get("不满足原因", {}).get("接纳", []))
                return entry, f"{self.ENTITY}暂不能确认准备：{reasons}"

        if action == "关闭撤离":
            check = eligibility(entry_id)
            if not check.get("可关闭"):
                reasons = "、".join(check.get("不满足原因", {}).get("关闭", []))
                return entry, f"{self.ENTITY}暂不能关闭：{reasons}（关闭不能越过仍在接收的场所）"

        if action == "结束准备":
            check = eligibility(entry_id)
            if not check.get("可结束准备"):
                reasons = "、".join(check.get("不满足原因", {}).get("结束准备", []))
                return entry, f"{self.ENTITY}暂不能结束准备：{reasons}"

        # 唯一的状态写入口。
        entry["status"] = self.ACTION_RULES[action]
        entry["pending"] = entry["status"] != self.STATUS_ORDER[-1]
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS

        message = f"{self.ENTITY}已{action}"
        if action in ("关闭撤离", "结束准备"):
            ended = self._end_all_slips(entry_id)
            if ended:
                message += f"；结束{ended}张准备依据联，历史编号和接收资格保留"
        return entry, message

    def _end_all_slips(self, shelter_id: int) -> int:
        ended = 0
        for warning in active_warnings_for_shelter(shelter_id):
            ended += len(end_slips_for_warning(int(warning["id"]), note="场所关闭，依据联归档"))
        # 兜底：预警已解除但依据联仍标记生效的历史数据。
        for slip in list(store.aux_rows("preparation_slips")):
            if int(slip.get("shelter_id", 0)) != int(shelter_id):
                continue
            if slip.get("状态") != "生效中":
                continue
            slip["状态"] = "已结束"
            slip["结束时间"] = "关场归档"
            slip["结束说明"] = "场所关闭，依据联归档"
            ended += 1
        return ended

    # -- 准备依据登记（值班员按预警来历办理） ---------------------------------

    def register_basis(
        self,
        shelter_id: int,
        *,
        warning_id: int | None = None,
        warning_no: str | None = None,
        basis: str = "",
        operator: str = "",
        shift_id: int | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        return register_preparation(
            shelter_id,
            warning_id=warning_id,
            warning_no=warning_no,
            source="值班登记",
            basis=basis,
            operator=operator,
            shift_id=shift_id,
        )

    def list_basis(self, shelter_id: int) -> list[dict[str, Any]]:
        from app.services.shelter_handling import _slips_for, _slip_payload

        return [_slip_payload(slip) for slip in _slips_for(shelter_id)]
