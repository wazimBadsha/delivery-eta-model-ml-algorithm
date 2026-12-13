"""HTTP contract tests for the business showcase API."""
import unittest
from fastapi.testclient import TestClient
from delivery_eta.api import app


class ShowcaseApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_home_page_is_served(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("An ETA you can explain", response.text)
        self.assertIn("NOT A CUSTOMER PROMISE", response.text)

    def test_health_does_not_claim_model_or_live_data(self) -> None:
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["model_status"], "not_connected")
        self.assertFalse(response.json()["live_data_connected"])

    def test_benchmark_matches_committed_evidence(self) -> None:
        response = self.client.get("/api/v1/benchmark")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["dataset"]["source_rows"], 38964)
        self.assertEqual(data["dataset"]["test_rows"], 7568)
        self.assertAlmostEqual(
            data["point_estimate"]["lightgbm"]["mae_improvement_percent"], 7.15, places=2
        )

    def test_pre_checkout_preview_uses_parallel_stage_formula(self) -> None:
        response = self.client.post(
            "/api/v1/eta/preview",
            json={
                "surface": "pre_checkout", "order_to_assignment_minutes": 4,
                "first_mile_minutes": 8, "prep_time_minutes": 18, "last_mile_minutes": 12,
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["estimate_minutes"], 30)
        self.assertFalse(payload["customer_promise_eligible"])
        self.assertEqual(payload["model_status"], "not_connected")

    def test_post_assignment_does_not_count_completed_o2a(self) -> None:
        response = self.client.post(
            "/api/v1/eta/preview",
            json={
                "surface": "post_assignment", "first_mile_remaining_minutes": 5,
                "prep_remaining_minutes": 12, "last_mile_minutes": 10,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["estimate_minutes"], 22)

    def test_picked_up_surface_uses_only_remaining_last_mile(self) -> None:
        response = self.client.post(
            "/api/v1/eta/preview",
            json={"surface": "picked_up", "last_mile_remaining_minutes": 8.5},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["estimate_minutes"], 8.5)

    def test_rejects_negative_duration(self) -> None:
        response = self.client.post(
            "/api/v1/eta/preview",
            json={"surface": "picked_up", "last_mile_remaining_minutes": -2},
        )
        self.assertEqual(response.status_code, 422)

    def test_rejects_boolean_duration(self) -> None:
        response = self.client.post(
            "/api/v1/eta/preview",
            json={"surface": "picked_up", "last_mile_remaining_minutes": True},
        )
        self.assertEqual(response.status_code, 422)

    def test_rejects_unknown_fields(self) -> None:
        response = self.client.post(
            "/api/v1/eta/preview",
            json={
                "surface": "picked_up", "last_mile_remaining_minutes": 8,
                "courier_id": "must-not-be-accepted",
            },
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
