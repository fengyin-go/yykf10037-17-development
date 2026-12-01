"""接口层回归测试：固定路径不能被通用 /api/{module} 动态路由吞掉。"""
from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.main import app
from app.store import store


class TestShelterHandlingRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def setUp(self) -> None:
        store.reset()

    def test_shifts_not_swallowed_by_module_route(self):
        response = self.client.get("/api/shelter-handling/shifts")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["items"][0]["班次"], "上一班")

    def test_view_returns_shift_agreement(self):
        response = self.client.get("/api/shelter-handling/shelters/1/view?shift_id=2")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["场所状态"], payload["上个班状态"])
        self.assertEqual(payload["纳入预警编号"], payload["上个班纳入预警编号"])
        self.assertTrue(payload["与上个班一致"])

    def test_basis_rejects_out_of_scope_warning(self):
        response = self.client.post(
            "/api/shelter-handling/shelters/1/basis", json={"warning_id": 2},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body["ok"])
        self.assertIn("影响范围不包含", body["message"])

    def test_admission_records_source(self):
        response = self.client.post(
            "/api/shelter-handling/shelters/1/admissions",
            json={"family": "陈家", "people": 2, "warning_id": 5},
        )
        body = response.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["admission"]["预警编号"], "WARN-FJ-20260816-02")
        self.assertEqual(body["admission"]["依据联编号"], "ZL-01-05-01")

    def test_close_check_blocks_while_warning_active(self):
        response = self.client.post(
            "/api/shelter-handling/close-check", json={"shelter_ids": [1]},
        )
        body = response.json()
        self.assertFalse(body["全部可关闭"])

    def test_generic_module_routes_still_work(self):
        self.assertEqual(self.client.get("/api/warning?size=1").status_code, 200)
        self.assertEqual(self.client.get("/api/shelter/1").status_code, 200)


if __name__ == "__main__":
    unittest.main()
