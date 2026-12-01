"""测试避难场所办理：依据联、并存预警、收人/关场资格、班次核对。"""
from __future__ import annotations

import unittest

from app.services import shelter_handling as handling
from app.services import SERVICES
from app.store import store

WARNING_FUZHOU = 1      # 暴雨红色预警，福州市体育馆
WARNING_MINJIANG = 5    # 洪水橙色预警，同样覆盖福州市体育馆
SHELTER_FUZHOU = 1
SHELTER_SHENYANG = 2    # 厦门市工人文化宫（不受上述预警覆盖）


class ShelterHandlingTestCase(unittest.TestCase):
    def setUp(self) -> None:
        store.reset()
        self.shelter_service = SERVICES["shelter"]
        self.warning_service = SERVICES["warning"]


class TestPreparationBasis(ShelterHandlingTestCase):
    def test_register_basis_creates_slip_for_covered_warning(self):
        # 先结束乙的依据联，模拟值班员按预警来历重新登记准备依据。
        store.aux_find("preparation_slips", 2)["状态"] = "已结束"
        slip, message = self.shelter_service.register_basis(
            SHELTER_FUZHOU, warning_id=WARNING_MINJIANG, operator="值班员乙",
        )
        self.assertIsNotNone(slip)
        self.assertEqual(slip["预警编号"], "WARN-FJ-20260816-02")
        self.assertEqual(slip["接收资格"], "可接纳")
        self.assertEqual(slip["来源"], "值班登记")
        self.assertIn("依据联", message)

    def test_register_basis_by_warning_number(self):
        slip, _ = self.shelter_service.register_basis(
            SHELTER_FUZHOU, warning_no="WARN-FJ-20260815-01",
        )
        # 该预警的依据联已存在，登记应复用而不是新增。
        self.assertEqual(slip["依据联编号"], "ZL-01-01-01")
        slips = handling._slips_for(SHELTER_FUZHOU)
        self.assertEqual([s["依据联编号"] for s in slips].count("ZL-01-01-01"), 1)

    def test_warning_outside_scope_cannot_provide_qualification(self):
        # 预警2发布范围是四川凉山，不覆盖福州市体育馆。
        slip, message = self.shelter_service.register_basis(
            SHELTER_FUZHOU, warning_id=2,
        )
        self.assertIsNone(slip)
        self.assertIn("影响范围不包含", message)

    def test_duplicate_publish_only_records_once(self):
        shelter = store.find("shelter", SHELTER_SHENYANG)
        shelter["status"] = "已启用"
        # 先登记一条生效事实
        handling.record_fact(store.find("warning", 2), shelter, "已生效")
        before = len(handling.facts_view(warning_id=2, shelter_id=SHELTER_SHENYANG))

        # 同一个预警对同一场所重复发布：只记一次
        warning = store.find("warning", 2)
        _, created_first = handling.record_fact(warning, shelter, "已生效")
        _, created_second = handling.record_fact(warning, shelter, "已生效")
        after = len(handling.facts_view(warning_id=2, shelter_id=SHELTER_SHENYANG))

        self.assertEqual(before, after)
        self.assertFalse(created_first)
        self.assertFalse(created_second)


class TestWarningFacts(ShelterHandlingTestCase):
    def test_publish_emits_effective_fact_and_slip(self):
        # 预警2尚未发布，先在凉山州民族中学登记一家，再发布。
        self.warning_service.run_action(2, "确认接收")

        facts = handling.facts_view(warning_id=2, shelter_id=3)
        self.assertTrue(facts)
        self.assertEqual(facts[-1]["事实"], "已生效")
        self.assertEqual(store.find("shelter", 3)["status"], "待准备")
        slips = [s for s in handling._slips_for(3) if s.get("warning_id") == 2]
        self.assertEqual(len(slips), 1)
        self.assertEqual(slips[0]["状态"], "生效中")

    def test_release_emits_release_fact_and_ends_slip(self):
        self.warning_service.run_action(WARNING_MINJIANG, "解除预警")
        facts = handling.facts_view(warning_id=WARNING_MINJIANG, shelter_id=SHELTER_FUZHOU)
        self.assertEqual(facts[-1]["事实"], "解除")
        slip = store.aux_find("preparation_slips", 2)
        self.assertEqual(slip["状态"], "已结束")
        self.assertEqual(slip["预警编号"], "WARN-FJ-20260816-02")
        self.assertEqual(slip["接收资格"], "可接纳")


class TestCoexistingWarnings(ShelterHandlingTestCase):
    def test_releasing_one_warning_keeps_preparation(self):
        # 甲(1)先解除，乙(5)仍有效
        self.warning_service.run_action(WARNING_FUZHOU, "解除预警")
        check = handling.eligibility(SHELTER_FUZHOU)
        self.assertEqual(check["有效预警编号"], ["WARN-FJ-20260816-02"])
        self.assertTrue(check["可接纳"])
        self.assertFalse(check["可结束准备"])
        self.assertFalse(check["可关闭"])
        # 结束准备应被拒绝
        entry, message = self.shelter_service.run_action(SHELTER_FUZHOU, "结束准备")
        self.assertEqual(entry["status"], "已启用")
        self.assertIn("仍有有效预警覆盖", message)

    def test_close_blocked_while_another_warning_active(self):
        self.warning_service.run_action(WARNING_FUZHOU, "解除预警")
        entry, message = self.shelter_service.run_action(SHELTER_FUZHOU, "关闭撤离")
        self.assertEqual(entry["status"], "已启用")
        self.assertIn("关闭不能越过仍在接收", message)

    def test_close_allowed_after_all_warnings_and_families_clear(self):
        # 两家离开 + 两份预警都解除后才允许关场
        for admission in handling.list_admissions(SHELTER_FUZHOU):
            handling.update_admission_status(SHELTER_FUZHOU, admission["id"], "已离开")
        self.warning_service.run_action(WARNING_FUZHOU, "解除预警")
        self.warning_service.run_action(WARNING_MINJIANG, "解除预警")

        entry, message = self.shelter_service.run_action(SHELTER_FUZHOU, "关闭撤离")
        self.assertEqual(entry["status"], "已关闭")
        # 历史依据联仍保留预警编号和接收资格
        slips = handling._slips_for(SHELTER_FUZHOU)
        self.assertTrue(all(slip["状态"] == "已结束" for slip in slips))
        self.assertTrue(all(slip["预警编号"] for slip in slips))
        self.assertTrue(all(slip["接收资格"] == "可接纳" for slip in slips))

    def test_close_blocked_by_family_still_receiving(self):
        self.warning_service.run_action(WARNING_FUZHOU, "解除预警")
        self.warning_service.run_action(WARNING_MINJIANG, "解除预警")
        result = self.shelter_service.run_action(SHELTER_FUZHOU, "关闭撤离")
        self.assertIn("仍有家庭在接收", result[1])


class TestAdmission(ShelterHandlingTestCase):
    def test_admission_uses_slip_and_keeps_source(self):
        row, message = handling.register_admission(
            SHELTER_FUZHOU, family="陈家", people=2, warning_id=WARNING_MINJIANG,
        )
        self.assertIsNotNone(row)
        self.assertEqual(row["依据联编号"], "ZL-01-05-01")
        self.assertEqual(row["预警编号"], "WARN-FJ-20260816-02")

        # 该预警解除后回看原记录，仍能读到当时的实际来源
        self.warning_service.run_action(WARNING_MINJIANG, "解除预警")
        stored = store.aux_find("shelter_admissions", row["id"])
        self.assertEqual(stored["依据联编号"], "ZL-01-05-01")
        self.assertEqual(stored["预警编号"], "WARN-FJ-20260816-02")
        view = handling.handling_view(SHELTER_FUZHOU)
        family = next(f for f in view["已安排家庭"] if f["id"] == row["id"])
        self.assertEqual(family["预警编号"], "WARN-FJ-20260816-02")

    def test_admission_rejected_without_active_slip(self):
        row, message = handling.register_admission(
            SHELTER_FUZHOU, family="陈家", slip_no="ZL-01-05-01",
        )
        self.warning_service.run_action(WARNING_MINJIANG, "解除预警")
        row, message = handling.register_admission(
            SHELTER_FUZHOU, family="陈家", slip_no="ZL-01-05-01",
        )
        self.assertIsNone(row)
        self.assertIn("不存在、已结束", message)

    def test_admission_rejected_for_out_of_scope_warning(self):
        row, message = handling.register_admission(
            SHELTER_FUZHOU, family="陈家", warning_id=2,
        )
        self.assertIsNone(row)
        self.assertIn("影响范围不包含", message)

    def test_closed_shelter_cannot_admit(self):
        row, message = handling.register_admission(
            4, family="陈家",
        )
        self.assertIsNone(row)
        self.assertIn("已关闭", message)


class TestShiftHandlingView(ShelterHandlingTestCase):
    def test_current_and_previous_shift_agree(self):
        current = handling.handling_view(SHELTER_FUZHOU, shift_id=2)
        previous = handling.handling_view(SHELTER_FUZHOU, shift_id=1)

        self.assertEqual(current["数据来源"], "实时状态")
        self.assertEqual(previous["数据来源"], "交班快照")
        self.assertEqual(current["场所状态"], previous["场所状态"])
        self.assertEqual(current["纳入预警编号"], previous["纳入预警编号"])
        self.assertTrue(current["与上个班一致"])

    def test_refresh_after_new_shift_keeps_basis(self):
        # 结束本班，用快照固化，再开一个新班次。
        shifts = store.aux_rows("shifts")
        shifts[1]["状态"] = "已交班"
        shifts[1]["结束时间"] = "2026-08-16 20:00"
        shifts.append({
            "id": 3, "班次": "下一班", "状态": "值班中",
            "值班员": "值班员丙", "开始时间": "2026-08-16 20:00", "结束时间": None,
        })
        result = handling.capture_shift_snapshot(2)
        self.assertGreater(result["captured"], 0)

        view = handling.handling_view(SHELTER_FUZHOU)  # 默认当前班次 3
        self.assertEqual(view["班次"]["id"], 3)
        self.assertEqual(view["实时纳入预警编号"], ["WARN-FJ-20260815-01", "WARN-FJ-20260816-02"])
        self.assertEqual(view["上个班状态"], "已启用")
        self.assertEqual(
            view["上个班纳入预警编号"], ["WARN-FJ-20260815-01", "WARN-FJ-20260816-02"]
        )

        # 已安排家庭仍能按依据联核对
        slips = {slip["依据联编号"]: slip for slip in view["准备依据联"]}
        self.assertIn("郑家", [f["家庭"] for f in slips["ZL-01-01-01"]["安排家庭"]])

    def test_shift_view_reports_mismatch_when_warning_released(self):
        self.warning_service.run_action(WARNING_FUZHOU, "解除预警")
        view = handling.handling_view(SHELTER_FUZHOU, shift_id=2)
        self.assertFalse(view["与上个班一致"])
        self.assertIn("WARN-FJ-20260816-02", view["纳入预警编号"])
        self.assertNotIn("WARN-FJ-20260815-01", view["纳入预警编号"])

    def test_two_districts_submit_receive_and_release(self):
        """让两个片区各提交接收和解除，核对状态和纳入的预警编号一致。"""
        # 福州片区：预警1 已发布 → 解除；闽江片区：预警5 保持发布。
        self.assertEqual(store.find("warning", 1)["片区"], "福州片区")
        self.assertEqual(store.find("warning", 5)["片区"], "闽江片区")

        self.warning_service.run_action(WARNING_FUZHOU, "解除预警")
        previous = handling.handling_view(SHELTER_FUZHOU, shift_id=1)
        current = handling.handling_view(SHELTER_FUZHOU, shift_id=2)
        self.assertEqual(current["纳入预警编号"], ["WARN-FJ-20260816-02"])
        self.assertEqual(current["实时纳入预警编号"], ["WARN-FJ-20260816-02"])
        self.assertNotIn("WARN-FJ-20260815-01", current["纳入预警编号"])
        self.assertIn("WARN-FJ-20260815-01", previous["纳入预警编号"])

        # 尝试在乙仍有效时按甲的解除关场：应被拒绝。
        result = self.shelter_service.run_action(SHELTER_FUZHOU, "关闭撤离")
        self.assertEqual(result[0]["status"], "已启用")
        self.assertIn("WARN-FJ-20260816-02", result[1])

    def test_scope_excluded_warning_never_grants_qualification(self):
        # 福州市体育馆不在预警2（凉山）的发布范围内
        self.assertFalse(
            handling.warning_covers_shelter(store.find("warning", 2), store.find("shelter", 1))
        )
        check = handling.eligibility(SHELTER_FUZHOU)
        self.assertNotIn("WARN-SC-20260901-01", check["有效预警编号"])


if __name__ == "__main__":
    unittest.main()
