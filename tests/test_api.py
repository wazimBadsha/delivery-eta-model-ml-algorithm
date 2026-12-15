"""HTTP contract tests for the business showcase API."""
import unittest

from fastapi.testclient import TestClient

from delivery_eta.api import app

EVENT_CSV = (
    "order_id,event_id,event_type,event_time,ingested_at,source_system,schema_version\n"
    "ord_private_001,e1,order_created,2026-12-01T10:00:00+05:30,2026-12-01T10:00:02+05:30,oms,v1\n"
    "ord_private_001,e2,restaurant_accepted,2026-12-01T10:01:00+05:30,2026-12-01T10:01:02+05:30,oms,v1\n"
    "ord_private_001,e3,courier_assigned,2026-12-01T10:03:00+05:30,2026-12-01T10:03:02+05:30,dispatch,v1\n"
    "ord_private_001,e4,courier_arrived_restaurant,2026-12-01T10:08:00+05:30,2026-12-01T10:08:02+05:30,dispatch,v1\n"
    "ord_private_001,e5,food_ready,2026-12-01T10:10:00+05:30,2026-12-01T10:10:02+05:30,oms,v1\n"
    "ord_private_001,e6,order_picked_up,2026-12-01T10:12:00+05:30,2026-12-01T10:12:02+05:30,dispatch,v1\n"
    "ord_private_001,e7,delivered,2026-12-01T10:24:00+05:30,2026-12-01T10:24:02+05:30,dispatch,v1\n"
)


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

    def test_event_audit_returns_aggregate_only(self) -> None:
        response = self.client.post(
            "/api/v1/events/audit",
            content=EVENT_CSV.encode(), headers={"Content-Type": "text/csv"},
        )
        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertEqual(report["input"]["distinct_orders"], 1)
        self.assertEqual(report["order_lifecycle"]["complete_stage_timelines"], 1)
        self.assertFalse(report["privacy"]["raw_rows_persisted"])
        self.assertNotIn("ord_private_001", response.text)

    def test_event_audit_rejects_non_csv_file_names(self) -> None:
        response = self.client.post(
            "/api/v1/events/audit",
            content=EVENT_CSV.encode(), headers={"Content-Type": "application/json"},
        )
        self.assertEqual(response.status_code, 415)

    def test_event_audit_rejects_missing_contract_columns(self) -> None:
        response = self.client.post(
            "/api/v1/events/audit",
            content=b"order_id,event_id\n", headers={"Content-Type": "text/csv"},
        )
        self.assertEqual(response.status_code, 422)

    def test_event_audit_enforces_upload_size_limit(self) -> None:
        response = self.client.post(
            "/api/v1/events/audit",
            content=b"x" * (5 * 1024 * 1024 + 1),
            headers={"Content-Type": "text/csv"},
        )
        self.assertEqual(response.status_code, 413)


if __name__ == "__main__":
    unittest.main()


class FakeEventStore:
    def __init__(self, result=None):
        self.result = result or {
            "ingestion_run_id": "run-001",
            "status": "completed",
            "received_count": 1,
            "inserted_count": 1,
            "duplicate_count": 0,
            "conflict_count": 0,
        }
        self.calls = []

    def ingest_batch(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


class MongoIngestionApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        app.state.event_store = None
        app.state.ingestion_token = None
        app.state.database_status = "disabled"

    def tearDown(self) -> None:
        app.state.event_store = None
        app.state.ingestion_token = None
        app.state.database_status = "disabled"

    @staticmethod
    def valid_payload() -> dict:
        return {
            "source_system": "oms",
            "schema_version": "v3",
            "events": [
                {
                    "event_id": "source-event-001",
                    "order_id": "pseudonymous-order-001",
                    "event_type": "ORDER_CREATED",
                    "event_time": "2026-12-01T10:00:00+05:30",
                    "ingested_at": "2026-12-01T10:00:02+05:30",
                }
            ],
        }

    def test_ingestion_is_disabled_without_database_and_token(self) -> None:
        response = self.client.post(
            "/api/v1/events/ingest", json=self.valid_payload()
        )
        self.assertEqual(response.status_code, 503)

    def test_ingestion_requires_machine_token(self) -> None:
        app.state.event_store = FakeEventStore()
        app.state.ingestion_token = "t" * 32
        response = self.client.post(
            "/api/v1/events/ingest", json=self.valid_payload()
        )
        self.assertEqual(response.status_code, 401)

    def test_ingestion_returns_aggregate_counts_only(self) -> None:
        store = FakeEventStore()
        app.state.event_store = store
        app.state.ingestion_token = "t" * 32
        response = self.client.post(
            "/api/v1/events/ingest",
            json=self.valid_payload(),
            headers={"X-Delivery-ETA-Ingestion-Token": "t" * 32},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["inserted_count"], 1)
        self.assertNotIn("source-event-001", response.text)
        self.assertNotIn("pseudonymous-order-001", response.text)
        self.assertEqual(len(store.calls), 1)

    def test_ingestion_rejects_naive_timestamps_and_unknown_fields(self) -> None:
        app.state.event_store = FakeEventStore()
        app.state.ingestion_token = "t" * 32
        payload = self.valid_payload()
        payload["events"][0]["event_time"] = "2026-12-01T10:00:00"
        payload["events"][0]["customer_phone"] = "not-accepted"
        response = self.client.post(
            "/api/v1/events/ingest",
            json=payload,
            headers={"X-Delivery-ETA-Ingestion-Token": "t" * 32},
        )
        self.assertEqual(response.status_code, 422)

    def test_identity_conflict_returns_409_with_aggregate_summary(self) -> None:
        conflict = {
            "ingestion_run_id": "run-002",
            "status": "completed_with_conflicts",
            "received_count": 1,
            "inserted_count": 0,
            "duplicate_count": 0,
            "conflict_count": 1,
        }
        app.state.event_store = FakeEventStore(result=conflict)
        app.state.ingestion_token = "t" * 32
        response = self.client.post(
            "/api/v1/events/ingest",
            json=self.valid_payload(),
            headers={"X-Delivery-ETA-Ingestion-Token": "t" * 32},
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"]["conflict_count"], 1)


