"""避难场所办理：准备依据联、预警事实、收人与关场资格。

业务规则（与预警发布联动）：

1. 预警发布（确认接收）会持续产出「已生效」事实；解除预警产出「解除」事实，
   事实只追加、不覆盖历史。
2. 每一次生效都会为受影响场所生成一张准备依据联；值班员也可以按预警来历
   手工登记准备依据，同样生成依据联。影响范围不包含该场所的预警不得生成
   准备资格。
3. 同一预警对同一场所的重复确认只记一次，依据联也只保留一张生效记录。
4. 只要仍有一份覆盖本场所的有效预警，撤回（解除）另一份不会让整体准备失效；
   只有全部有效预警都解除后，才允许结束准备。
5. 关闭场所必须同时满足：没有覆盖本场所的有效预警、没有仍在接收的家庭。
   仅凭其中一份预警的解除去关场会被拒绝。
6. 依据联保留登记时的预警编号与接收资格；家庭接纳记录保留实际使用的依据联
   和预警编号，预警解除后回看原记录仍能读到当时的来源。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.store import store

FACT_EFFECTIVE = "已生效"
FACT_RELEASED = "解除"
FACT_TABLE = "warning_facts"
SLIP_TABLE = "preparation_slips"
ADMISSION_TABLE = "shelter_admissions"
SHIFT_TABLE = "shifts"
SNAPSHOT_TABLE = "shelter_shift_snapshots"

OPEN_ADMISSION_STATUSES = ("进门登记", "已接纳")
CLOSED_SHELTER_STATUS = "已关闭"
ENABLED_SHELTER_STATUSES = ("已启用", "待准备")


# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------

def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _next_aux_id(table: str) -> int:
    return max((int(row.get("id", 0)) for row in store.aux_rows(table)), default=0) + 1


def _sort_key(value: Any) -> str:
    return str(value or "")


def _current_shift() -> dict[str, Any] | None:
    shifts = store.aux_rows(SHIFT_TABLE)
    for shift in shifts:
        if shift.get("状态") == "值班中":
            return shift
    return shifts[-1] if shifts else None


def _shift_by_id(shift_id: int) -> dict[str, Any] | None:
    return store.aux_find(SHIFT_TABLE, shift_id)


def _warning_no(warning: dict[str, Any]) -> str:
    return str(warning.get("预警编号") or f"#{warning.get('id')}")


# ---------------------------------------------------------------------------
# 影响范围：预警是否覆盖某个场所
# ---------------------------------------------------------------------------

def _coverage_targets(warning: dict[str, Any]) -> set[int]:
    raw = warning.get("覆盖场所")
    if raw in (None, ""):
        return set()
    if isinstance(raw, (list, tuple, set)):
        parts = [str(item) for item in raw]
    else:
        parts = re.split(r"[,，、;；\s]+", str(raw))
    return {int(part) for part in parts if str(part).strip().isdigit()}


def warning_covers_shelter(warning: dict[str, Any], shelter: dict[str, Any]) -> bool:
    """判断预警影响范围是否覆盖该避难场所。

    优先使用预警上的显式「覆盖场所」；否则用发布范围与场所所在区域做
    行政区划前缀匹配（如「福州市鼓楼区」归属「福建省福州市全域」）。
    """
    targets = _coverage_targets(warning)
    if targets:
        return int(shelter.get("id", 0)) in targets

    scope = str(warning.get("发布范围") or "").strip()
    area = str(shelter.get("所在区域") or "").strip()
    if not scope or not area:
        return False
    if area in scope or scope in area:
        return True

    match = re.match(r"(.+?[市州盟县区])", area)
    city_token = match.group(1) if match else area[:4]
    return bool(city_token) and city_token in scope


# ---------------------------------------------------------------------------
# 预警事实：已生效 / 解除
# ---------------------------------------------------------------------------

def _facts_for(warning_id: int, shelter_id: int) -> list[dict[str, Any]]:
    return [
        fact for fact in store.aux_rows(FACT_TABLE)
        if int(fact.get("warning_id", 0)) == int(warning_id)
        and int(fact.get("shelter_id", 0)) == int(shelter_id)
    ]


def latest_fact(warning_id: int, shelter_id: int) -> dict[str, Any] | None:
    facts = _facts_for(warning_id, shelter_id)
    return facts[-1] if facts else None


def record_fact(
    warning: dict[str, Any],
    shelter: dict[str, Any],
    fact: str,
    *,
    shift_id: int | None = None,
    note: str = "",
) -> tuple[dict[str, Any], bool]:
    """追加一条预警事实。

    同一预警对同一场所的同一事实只记一次：当前事实已经是目标事实时直接
    返回已有记录，避免重复提交把台账撑大。
    """
    existing = latest_fact(int(warning["id"]), int(shelter["id"]))
    if existing is not None and existing.get("事实") == fact:
        return existing, False

    shift = _shift_by_id(shift_id) if shift_id else _current_shift()
    row = {
        "id": _next_aux_id(FACT_TABLE),
        "warning_id": int(warning["id"]),
        "预警编号": warning.get("预警编号"),
        "片区": warning.get("片区", ""),
        "shelter_id": int(shelter["id"]),
        "场所名称": shelter.get("场所名称"),
        "事实": fact,
        "发生时间": _now(),
        "shift_id": shift.get("id") if shift else None,
        "班次": shift.get("班次") if shift else "",
        "说明": note,
        "dedup_key": f"{warning['id']}:{shelter['id']}:{fact}",
    }
    store.aux_rows(FACT_TABLE).append(row)
    return row, True


def is_warning_active(warning: dict[str, Any], shelter_id: int) -> bool:
    """预警对该场所是否有效。

    预警状态必须是已发布；同时该场所最近一条事实不能是解除。没有事实的
    历史数据按预警状态判断，保证老数据升级后仍可用。
    """
    if warning.get("status") != "已发布":
        return False
    latest = latest_fact(int(warning["id"]), shelter_id)
    return latest is None or latest.get("事实") != FACT_RELEASED


def active_warnings_for_shelter(shelter_id: int) -> list[dict[str, Any]]:
    shelter = store.find("shelter", shelter_id)
    if shelter is None:
        return []
    result = []
    for warning in store.rows("warning"):
        if warning_covers_shelter(warning, shelter) and is_warning_active(warning, int(shelter_id)):
            result.append(warning)
    return result


# ---------------------------------------------------------------------------
# 准备依据联
# ---------------------------------------------------------------------------

def _slips_for(shelter_id: int) -> list[dict[str, Any]]:
    return [
        slip for slip in store.aux_rows(SLIP_TABLE)
        if int(slip.get("shelter_id", 0)) == int(shelter_id)
    ]


def _slip_warning(slip: dict[str, Any]) -> dict[str, Any] | None:
    warning_id = slip.get("warning_id")
    return store.find("warning", int(warning_id)) if warning_id else None


def _slip_is_active(slip: dict[str, Any]) -> bool:
    if slip.get("状态") != "生效中":
        return False
    warning = _slip_warning(slip)
    if warning is None:
        return False
    return is_warning_active(warning, int(slip.get("shelter_id", 0)))


def active_slips(shelter_id: int) -> list[dict[str, Any]]:
    return [slip for slip in _slips_for(shelter_id) if _slip_is_active(slip)]


def _new_slip_no(shelter_id: int, warning_id: int) -> str:
    count = sum(
        1 for slip in _slips_for(shelter_id)
        if int(slip.get("warning_id", 0)) == int(warning_id)
    )
    return f"ZL-{shelter_id:02d}-{warning_id:02d}-{count + 1:02d}"


def register_preparation(
    shelter_id: int,
    *,
    warning_id: int | None = None,
    warning_no: str | None = None,
    source: str = "值班登记",
    basis: str = "",
    operator: str = "",
    shift_id: int | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """登记准备依据并生成准备依据联。

    依据必须落在某份覆盖本场所且仍然有效的预警上；范围不符或已解除的预警
    不能提供准备资格。
    """
    shelter = store.find("shelter", shelter_id)
    if shelter is None:
        return None, f"场所 {shelter_id} 不存在或已归档"

    warning: dict[str, Any] | None = None
    if warning_id is not None:
        warning = store.find("warning", int(warning_id))
    elif warning_no:
        warning = next(
            (row for row in store.rows("warning") if row.get("预警编号") == warning_no),
            None,
        )
    if warning is None:
        return None, "未找到准备依据对应的预警，请先登记预警发布"

    if not warning_covers_shelter(warning, shelter):
        return None, (
            f"预警{_warning_no(warning)}的影响范围不包含{shelter.get('场所名称', '')}，"
            "不能提供准备资格"
        )
    if not is_warning_active(warning, shelter_id):
        return None, f"预警{_warning_no(warning)}尚未生效或已解除，不能登记准备依据"

    for slip in _slips_for(shelter_id):
        if (
            int(slip.get("warning_id", 0)) == int(warning["id"])
            and slip.get("状态") == "生效中"
        ):
            return slip, f"预警{_warning_no(warning)}对本场所的准备依据已登记，未重复生成"

    shift = _shift_by_id(shift_id) if shift_id else _current_shift()
    slip = {
        "id": _next_aux_id(SLIP_TABLE),
        "依据联编号": _new_slip_no(shelter_id, int(warning["id"])),
        "shelter_id": int(shelter["id"]),
        "场所名称": shelter.get("场所名称"),
        "warning_id": int(warning["id"]),
        "预警编号": warning.get("预警编号"),
        "预警类型": warning.get("预警类型"),
        "片区": warning.get("片区", ""),
        "来源": source,
        "依据说明": basis or f"依据预警{_warning_no(warning)}（{warning.get('预警类型', '')}）准备避难场所",
        "接收资格": "可接纳",
        "状态": "生效中",
        "登记人": operator or (shift.get("值班员") if shift else ""),
        "shift_id": shift.get("id") if shift else None,
        "班次": shift.get("班次") if shift else "",
        "登记时间": _now(),
        "结束时间": None,
    }
    store.aux_rows(SLIP_TABLE).append(slip)
    return slip, f"已生成准备依据联{slip['依据联编号']}"


def end_slips_for_warning(warning_id: int, *, note: str = "") -> list[dict[str, Any]]:
    """预警解除后结束该预警的名下依据联，但保留原编号与接收资格。"""
    ended = []
    for slip in store.aux_rows(SLIP_TABLE):
        if int(slip.get("warning_id", 0)) != int(warning_id):
            continue
        if slip.get("状态") != "生效中":
            continue
        slip["状态"] = "已结束"
        slip["结束时间"] = _now()
        slip["结束说明"] = note or "预警解除，依据联归档"
        ended.append(slip)
    return ended


# ---------------------------------------------------------------------------
# 家庭接纳（收人）
# ---------------------------------------------------------------------------

def _admissions_for(shelter_id: int) -> list[dict[str, Any]]:
    return [
        row for row in store.aux_rows(ADMISSION_TABLE)
        if int(row.get("shelter_id", 0)) == int(shelter_id)
    ]


def open_admissions(shelter_id: int) -> list[dict[str, Any]]:
    return [
        row for row in _admissions_for(shelter_id)
        if row.get("状态") in OPEN_ADMISSION_STATUSES
    ]


def list_admissions(shelter_id: int) -> list[dict[str, Any]]:
    return sorted(_admissions_for(shelter_id), key=lambda row: int(row.get("id", 0)))


def register_admission(
    shelter_id: int,
    *,
    family: str,
    people: int = 1,
    slip_no: str | None = None,
    warning_id: int | None = None,
    operator: str = "",
) -> tuple[dict[str, Any] | None, str]:
    """按准备依据联办理进门登记，记录实际来源。"""
    shelter = store.find("shelter", shelter_id)
    if shelter is None:
        return None, f"场所 {shelter_id} 不存在或已归档"
    if not str(family or "").strip():
        return None, "缺少必填字段：家庭"
    if int(people) <= 0:
        return None, "接纳人数必须大于 0"
    if shelter.get("status") == CLOSED_SHELTER_STATUS:
        return None, "场所已关闭，不能继续接纳"

    slips = active_slips(shelter_id)
    if not slips:
        return None, "本场所没有生效中的准备依据联，不能接纳"

    slip: dict[str, Any] | None = None
    if slip_no:
        slip = next((row for row in slips if row.get("依据联编号") == slip_no), None)
        if slip is None:
            return None, f"准备依据联{slip_no}不存在、已结束或对应预警已解除"
    if warning_id is not None:
        expected = store.find("warning", int(warning_id))
        if expected is None:
            return None, f"预警 {warning_id} 不存在"
        if not warning_covers_shelter(expected, shelter):
            return None, f"预警{_warning_no(expected)}的影响范围不包含本场所，不能据此接纳"
        if slip is None:
            slip = next(
                (row for row in slips if int(row.get("warning_id", 0)) == int(warning_id)),
                None,
            )
        if slip is None:
            return None, f"预警{_warning_no(expected)}没有生效中的准备依据联，不能据此接纳"
    if slip is None:
        # 未指定依据时使用最新一张生效依据联。
        slip = max(slips, key=lambda row: int(row.get("id", 0)))

    row = {
        "id": _next_aux_id(ADMISSION_TABLE),
        "shelter_id": int(shelter["id"]),
        "场所名称": shelter.get("场所名称"),
        "家庭": str(family).strip(),
        "人数": int(people),
        "进门时间": _now(),
        "依据联编号": slip.get("依据联编号"),
        "warning_id": slip.get("warning_id"),
        "预警编号": slip.get("预警编号"),
        "预警类型": slip.get("预警类型"),
        "来源": f"依据联{slip.get('依据联编号')}（预警{slip.get('预警编号')}）",
        "状态": "进门登记",
        "登记人": operator,
    }
    store.aux_rows(ADMISSION_TABLE).append(row)
    return row, f"{row['家庭']}已按依据联{slip.get('依据联编号')}办理进门登记"


def update_admission_status(
    shelter_id: int, admission_id: int, status: str
) -> tuple[dict[str, Any] | None, str]:
    if status not in ("进门登记", "已接纳", "已离开"):
        return None, f"不支持的接纳状态：{status}"
    row = store.aux_find(ADMISSION_TABLE, admission_id)
    if row is None or int(row.get("shelter_id", 0)) != int(shelter_id):
        return None, f"接纳记录 {admission_id} 不存在"
    row["状态"] = status
    if status == "已离开":
        row["离开时间"] = _now()
    return row, f"{row.get('家庭')}的接纳状态已更新为{status}"


# ---------------------------------------------------------------------------
# 资格核对：收人 / 结束准备 / 关场
# ---------------------------------------------------------------------------

def eligibility(shelter_id: int) -> dict[str, Any]:
    shelter = store.find("shelter", shelter_id)
    if shelter is None:
        return {"error": f"场所 {shelter_id} 不存在或已归档"}

    warnings = active_warnings_for_shelter(shelter_id)
    warning_nos = sorted(_sort_key(row.get("预警编号")) for row in warnings)
    slips = active_slips(shelter_id)
    slip_nos = sorted(_sort_key(row.get("依据联编号")) for row in slips)
    open_rows = open_admissions(shelter_id)
    open_families = sorted(_sort_key(row.get("家庭")) for row in open_rows)

    status = shelter.get("status")
    reasons_admit: list[str] = []
    if status not in ENABLED_SHELTER_STATUSES:
        reasons_admit.append(f"场所当前状态为{status}，尚未进入准备或启用")
    if not warnings:
        reasons_admit.append("没有覆盖本场所的有效预警")
    if not slips:
        reasons_admit.append("没有生效中的准备依据联")

    reasons_close: list[str] = []
    if warnings:
        reasons_close.append(f"仍有有效预警覆盖本场所：{'、'.join(warning_nos)}")
    if open_rows:
        reasons_close.append(f"仍有家庭在接收：{'、'.join(open_families)}")

    reasons_end: list[str] = []
    if warnings:
        reasons_end.append(f"仍有有效预警覆盖本场所：{'、'.join(warning_nos)}")
    if open_rows:
        reasons_end.append(f"仍有家庭在接收：{'、'.join(open_families)}")

    return {
        "场所编号": int(shelter_id),
        "场所名称": shelter.get("场所名称"),
        "场所状态": status,
        "有效预警编号": warning_nos,
        "生效依据联": slip_nos,
        "未结束接纳": open_families,
        "可接纳": not reasons_admit,
        "可结束准备": not reasons_end,
        "可关闭": not reasons_close,
        "不满足原因": {
            "接纳": reasons_admit,
            "结束准备": reasons_end,
            "关闭": reasons_close,
        },
    }


# ---------------------------------------------------------------------------
# 班次快照与场所办理页
# ---------------------------------------------------------------------------

def _snapshot_for(shift_id: int, shelter_id: int) -> dict[str, Any] | None:
    for row in store.aux_rows(SNAPSHOT_TABLE):
        if int(row.get("shift_id", 0)) == int(shift_id) and int(row.get("shelter_id", 0)) == int(shelter_id):
            return row
    return None


def _live_numbers(shelter_id: int) -> list[str]:
    return sorted(_sort_key(row.get("预警编号")) for row in active_warnings_for_shelter(shelter_id))


def capture_shift_snapshot(shift_id: int) -> dict[str, Any]:
    """交班时把每个场所的状态和纳入预警编号固化成快照。"""
    shift = _shift_by_id(shift_id)
    if shift is None:
        return {"error": f"班次 {shift_id} 不存在", "captured": 0}

    captured = 0
    for shelter in store.rows("shelter"):
        shelter_id = int(shelter["id"])
        numbers = _live_numbers(shelter_id)
        snapshot = _snapshot_for(shift_id, shelter_id)
        if snapshot is None:
            snapshot = {
                "id": _next_aux_id(SNAPSHOT_TABLE),
                "shift_id": shift_id,
                "班次": shift.get("班次"),
                "shelter_id": shelter_id,
            }
            store.aux_rows(SNAPSHOT_TABLE).append(snapshot)
        snapshot.update({
            "场所状态": shelter.get("status"),
            "纳入预警编号": numbers,
            "准备依据联": sorted(
                _sort_key(slip.get("依据联编号")) for slip in active_slips(shelter_id)
            ),
            "已安排家庭": sorted(
                _sort_key(row.get("家庭")) for row in open_admissions(shelter_id)
            ),
            "captured_at": _now(),
        })
        captured += 1
    return {"captured": captured, "班次": shift.get("班次"), "shift_id": shift_id}


def _shelter_payload(shelter: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": shelter.get("id"),
        "场所名称": shelter.get("场所名称"),
        "场所类型": shelter.get("场所类型"),
        "所在区域": shelter.get("所在区域"),
        "容纳人数": shelter.get("容纳人数"),
        "管理单位": shelter.get("管理单位"),
        "场所状态": shelter.get("status"),
    }


def _slip_payload(slip: dict[str, Any]) -> dict[str, Any]:
    warning = _slip_warning(slip)
    return {
        **slip,
        "预警状态": warning.get("status") if warning else "已归档",
        "当前有效": _slip_is_active(slip),
    }


def handling_view(shelter_id: int, shift_id: int | None = None) -> dict[str, Any]:
    """返回某个班次下该场所的办理页数据。

    - 已交班班次展示交班快照；
    - 本班展示实时状态，并给出与上个班快照是否一致；
    - 无论展示哪个班次，都附带实时资格核对结果。
    """
    shelter = store.find("shelter", shelter_id)
    if shelter is None:
        return {"error": f"场所 {shelter_id} 不存在或已归档"}

    shift = _shift_by_id(shift_id) if shift_id is not None else _current_shift()
    if shift is None:
        return {"error": "没有可用班次"}

    shift_status = shift.get("状态")
    live_status = shelter.get("status")
    live_numbers = _live_numbers(shelter_id)
    own_snapshot = _snapshot_for(int(shift["id"]), shelter_id)

    if shift_status == "已交班" and own_snapshot is not None:
        display_status = own_snapshot.get("场所状态")
        display_numbers = list(own_snapshot.get("纳入预警编号") or [])
        source = "交班快照"
    else:
        display_status = live_status
        display_numbers = live_numbers
        source = "实时状态"

    # 与上一个已交班班次比较，核对换班刷新后是否一致。
    previous = None
    for candidate in store.aux_rows(SHIFT_TABLE):
        if candidate.get("状态") != "已交班":
            continue
        if int(candidate.get("id", 0)) >= int(shift["id"]):
            continue
        if previous is None or int(candidate.get("id", 0)) > int(previous.get("id", 0)):
            previous = candidate
    consistency: bool | None = None
    previous_numbers: list[str] | None = None
    previous_status: str | None = None
    previous_warnings: list[dict[str, Any]] | None = None
    previous_families: list[str] | None = None
    if previous is not None:
        previous_snapshot = _snapshot_for(int(previous["id"]), shelter_id)
        if previous_snapshot is not None:
            previous_status = previous_snapshot.get("场所状态")
            previous_numbers = list(previous_snapshot.get("纳入预警编号") or [])
            previous_warnings = [
                {"预警编号": number} for number in previous_numbers
            ]
            previous_families = list(previous_snapshot.get("已安排家庭") or [])
            consistency = (
                previous_status == display_status
                and previous_numbers == display_numbers
            )

    # 换班对账：上个班的预警编号 + 本班期间预警发布的已生效/解除事实，
    # 得到本班应纳入的预警编号，用来解释“刷新后编号为什么变了”。
    start = shift.get("开始时间")
    facts = [
        fact for fact in store.aux_rows(FACT_TABLE)
        if int(fact.get("shelter_id", 0)) == int(shelter_id)
    ]
    baseline = set(previous_numbers or [])
    for fact in facts:
        if start is None or _sort_key(fact.get("发生时间")) < _sort_key(start):
            continue
        number = fact.get("预警编号")
        if fact.get("事实") == FACT_RELEASED:
            baseline.discard(number)
        elif fact.get("事实") == FACT_EFFECTIVE:
            baseline.add(number)
    reconciled = sorted(_sort_key(number) for number in baseline)

    # 依据联历史：每张依据联带上实际安排过的家庭，换班或解除后仍可核对来源。
    slips = []
    for slip in _slips_for(shelter_id):
        payload = _slip_payload(slip)
        payload["安排家庭"] = [
            {
                "家庭": row.get("家庭"),
                "人数": row.get("人数"),
                "状态": row.get("状态"),
                "进门时间": row.get("进门时间"),
                "依据联编号": row.get("依据联编号"),
                "预警编号": row.get("预警编号"),
            }
            for row in list_admissions(shelter_id)
            if row.get("依据联编号") == slip.get("依据联编号")
        ]
        slips.append(payload)

    return {
        "班次": shift,
        "场所": _shelter_payload(shelter),
        "数据来源": source,
        "场所状态": display_status,
        "纳入预警编号": display_numbers,
        "实时状态": live_status,
        "实时纳入预警编号": live_numbers,
        "上个班状态": previous_status,
        "上个班纳入预警编号": previous_numbers,
        "上个班纳入预警": previous_warnings,
        "上个班已安排家庭": previous_families,
        "对账纳入预警编号": reconciled,
        "与上个班一致": consistency,
        "交班快照": own_snapshot,
        "准备依据联": slips,
        "已安排家庭": list_admissions(shelter_id),
        "资格": eligibility(shelter_id),
    }


def facts_view(
    warning_id: int | None = None, shelter_id: int | None = None
) -> list[dict[str, Any]]:
    rows = list(store.aux_rows(FACT_TABLE))
    if warning_id is not None:
        rows = [row for row in rows if int(row.get("warning_id", 0)) == int(warning_id)]
    if shelter_id is not None:
        rows = [row for row in rows if int(row.get("shelter_id", 0)) == int(shelter_id)]
    return rows
