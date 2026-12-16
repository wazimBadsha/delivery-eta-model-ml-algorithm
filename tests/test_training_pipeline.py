"""End-to-end five-stage training and evaluation coverage."""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from delivery_eta.training_pipeline import train_stage_bundle

BASE = datetime(2026, 10, 1, tzinfo=timezone.utc)


def fixture(count=36):
    orders, events = [], []
    offsets = {"order_created": 0, "restaurant_accepted": 2, "courier_assigned": 3,
               "courier_arrived_restaurant": 13, "food_ready": 15, "order_picked_up": 18, "delivered": 35}
    for i in range(count):
        created = BASE + timedelta(hours=3 * i)
        order_id = f"order-{i}"
        orders.append({"order_id": order_id, "created_at": created.isoformat(),
                       "features": {"zone": "north" if i % 2 else "south", "distance_km": 1 + i % 5},
                       "feature_available_at": {"zone": created.isoformat(), "distance_km": created.isoformat()}})
        for kind, offset in offsets.items():
            events.append({"order_id": order_id, "event_type": kind,
                           "event_time": (created + timedelta(minutes=offset)).isoformat()})
    return orders, events


class TrainingPipelineTests(unittest.TestCase):
    def test_five_stage_train_validation_test_and_bundle_lineage(self):
        orders, events = fixture()
        with tempfile.TemporaryDirectory() as folder:
            artifact = Path(folder) / "models.json"
            report = train_stage_bundle(
                orders, events, "a" * 64, "contract-v1",
                (BASE + timedelta(hours=45)).isoformat(),
                (BASE + timedelta(hours=75)).isoformat(),
                artifact,
            )
            self.assertTrue(artifact.is_file())
            self.assertEqual(report["artifact_model_count"], 5)
            self.assertFalse(report["promotion_eligible"])
            self.assertEqual(report["data_classification"], "synthetic_contract_only")
            self.assertEqual(report["lifecycle_coverage"]["input_orders"], 36)
            self.assertEqual(report["lifecycle_coverage"]["cancelled_orders_excluded"], 0)
            self.assertEqual(report["lifecycle_coverage"]["non_terminal_orders_at_snapshot"], 0)
            self.assertEqual(set(report["stage_metrics"]), {"O2A", "FM", "Prep", "WT", "LM"})
            for stage in report["stage_metrics"].values():
                self.assertGreater(stage["split_support"]["test"], 0)
                self.assertIn("rmse_minutes", stage["metrics"]["test"])

    def test_training_report_surfaces_cancelled_and_non_terminal_coverage(self):
        orders, events = fixture(36)
        orders.append({
            "order_id": "cancelled-order", "created_at": (BASE + timedelta(days=20)).isoformat(),
            "features": {"zone": "west"},
            "feature_available_at": {"zone": (BASE + timedelta(days=20)).isoformat()},
        })
        events.append({
            "order_id": "cancelled-order", "event_type": "order_created",
            "event_time": (BASE + timedelta(days=20)).isoformat(),
        })
        events.append({
            "order_id": "cancelled-order", "event_type": "cancelled",
            "event_time": (BASE + timedelta(days=20, minutes=5)).isoformat(),
        })
        orders.append({
            "order_id": "censored-order", "created_at": (BASE + timedelta(days=21)).isoformat(),
            "features": {"zone": "east"},
            "feature_available_at": {"zone": (BASE + timedelta(days=21)).isoformat()},
        })
        with tempfile.TemporaryDirectory() as folder:
            report = train_stage_bundle(
                orders, events, "a" * 64, "coverage-v1",
                (BASE + timedelta(hours=45)).isoformat(),
                (BASE + timedelta(hours=75)).isoformat(),
                Path(folder) / "coverage.json",
            )
            self.assertEqual(report["lifecycle_coverage"]["cancelled_orders_excluded"], 1)
            self.assertEqual(report["lifecycle_coverage"]["non_terminal_orders_at_snapshot"], 1)
            self.assertIn("cancellation and censoring bias", report["lifecycle_coverage"]["selection_bias_warning"])

    def test_operator_data_requires_acknowledgement_and_approval_references(self):
        orders, events = fixture()
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "explicit acknowledgement"):
                train_stage_bundle(
                    orders, events, "b" * 64, "operator-v1",
                    (BASE + timedelta(hours=45)).isoformat(),
                    (BASE + timedelta(hours=75)).isoformat(),
                    Path(folder) / "model.json",
                    data_classification="operator_approved",
                    approval_references=["data", "privacy", "semantic", "pit"],
                    approvals_acknowledged=False,
                )

    def test_operator_data_requires_distinct_array_approval_references(self):
        orders, events = fixture()
        with tempfile.TemporaryDirectory() as folder:
            common = {
                "data_classification": "operator_approved",
                "approvals_acknowledged": True,
            }
            with self.assertRaisesRegex(ValueError, "distinct"):
                train_stage_bundle(
                    orders, events, "b" * 64, "operator-v1",
                    (BASE + timedelta(hours=45)).isoformat(),
                    (BASE + timedelta(hours=75)).isoformat(),
                    Path(folder) / "duplicate.json",
                    approval_references=["data-owner", "privacy", "semantics", " data-owner "],
                    **common,
                )
            with self.assertRaisesRegex(ValueError, "array"):
                train_stage_bundle(
                    orders, events, "b" * 64, "operator-v1",
                    (BASE + timedelta(hours=45)).isoformat(),
                    (BASE + timedelta(hours=75)).isoformat(),
                    Path(folder) / "scalar.json",
                    approval_references="data-owner,privacy,semantics,pit",
                    **common,
                )

    def test_four_distinct_references_still_require_independent_review(self):
        orders, events = fixture()
        events = [
            {
                **event,
                "ingested_at": (
                    datetime.fromisoformat(event["event_time"]) + timedelta(minutes=1)
                ).isoformat(),
            }
            for event in events
        ]
        with tempfile.TemporaryDirectory() as folder:
            report = train_stage_bundle(
                orders, events, "b" * 64, "operator-v1",
                (BASE + timedelta(hours=45)).isoformat(),
                (BASE + timedelta(hours=75)).isoformat(),
                Path(folder) / "operator-model.json",
                data_classification="operator_approved",
                approval_references=["data-owner", "privacy", "semantics", "point-in-time"],
                approvals_acknowledged=True,
            )
            self.assertEqual(report["approval_reference_count"], 4)
            self.assertEqual(report["training_readiness"], "requires_independent_data_and_model_review")
            self.assertFalse(report["promotion_eligible"])

    def test_operator_training_requires_ingestion_times_and_order_created_events(self):
        orders, events = fixture()
        with tempfile.TemporaryDirectory() as folder:
            options = {
                "data_classification": "operator_approved",
                "approval_references": ["data-owner", "privacy", "semantics", "point-in-time"],
                "approvals_acknowledged": True,
            }
            with self.assertRaisesRegex(ValueError, "ingested_at on every lifecycle event"):
                train_stage_bundle(
                    orders, events, "b" * 64, "operator-v1",
                    (BASE + timedelta(hours=45)).isoformat(),
                    (BASE + timedelta(hours=75)).isoformat(),
                    Path(folder) / "missing-ingestion.json",
                    **options,
                )

            ingested_events = [
                {
                    **event,
                    "ingested_at": (
                        datetime.fromisoformat(event["event_time"]) + timedelta(minutes=1)
                    ).isoformat(),
                }
                for event in events
            ]
            missing_created = [
                event for event in ingested_events
                if not (
                    event["order_id"] == "order-0"
                    and event["event_type"] == "order_created"
                )
            ]
            with self.assertRaisesRegex(ValueError, "order_created event for every order"):
                train_stage_bundle(
                    orders, missing_created, "b" * 64, "operator-v1",
                    (BASE + timedelta(hours=45)).isoformat(),
                    (BASE + timedelta(hours=75)).isoformat(),
                    Path(folder) / "missing-created.json",
                    **options,
                )


if __name__ == "__main__":
    unittest.main()
