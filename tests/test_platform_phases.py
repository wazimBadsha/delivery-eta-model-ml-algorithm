"""Regression coverage for synthetic onboarding and Phase 1–5 contracts."""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from delivery_eta.dispatch import assign_couriers, optimize_two_order_batch
from delivery_eta.live_operations import EventLedger, HaversineRouter, compose_remaining_eta, dynamic_eta_update, reduce_order_state, validate_gps
from delivery_eta.monitoring import evaluate_service_health, population_stability_index, retraining_decision
from delivery_eta.onboarding import write_synthetic_onboarding
from delivery_eta.probabilistic import calibrate_residual_quantiles, customer_promise_window, evaluate_quantile
from delivery_eta.registry import FileModelRegistry, RegistryError
from delivery_eta.resilience import CircuitBreaker, CircuitOpenError, retry_with_backoff
from delivery_eta.runtime_config import RuntimeConfigurationError, RuntimeSettings
from delivery_eta.serving import EtaPredictionService
from delivery_eta.stage_training import STAGES, RidgeStageModel, build_stage_datasets, load_model_bundle, save_model_bundle, temporal_split, train_stage_models

BASE = datetime(2026, 10, 1, tzinfo=timezone.utc)


def training_fixture(count=36):
    orders, events = [], []
    offsets = {"order_created": 0, "restaurant_accepted": 2, "courier_assigned": 3,
               "courier_arrived_restaurant": 13, "food_ready": 15, "order_picked_up": 18, "delivered": 35}
    for i in range(count):
        created = BASE + timedelta(hours=3 * i)
        order_id = f"order-{i:04d}"
        orders.append({
            "order_id": order_id, "created_at": created.isoformat(),
            "features": {"zone": "north" if i % 2 else "south", "distance_km": 1.5 + (i % 9) * .3, "item_count": 1 + i % 4},
            "feature_available_at": {"zone": created.isoformat(), "distance_km": created.isoformat(), "item_count": created.isoformat()},
        })
        for kind, minutes in offsets.items():
            at = created + timedelta(minutes=minutes)
            events.append({"order_id": order_id, "event_type": kind, "event_time": at.isoformat()})
    return orders, events


class PhaseZeroTests(unittest.TestCase):
    def test_synthetic_snapshot_uses_real_manifest_audit_without_real_records(self):
        with tempfile.TemporaryDirectory() as folder:
            result = write_synthetic_onboarding(folder, 8)
            self.assertEqual(result["manifest_status"], "structurally_valid")
            self.assertEqual(result["snapshot_audit_status"], "verified")
            self.assertEqual(result["real_operator_records_ingested"], 0)
            self.assertEqual(result["synthetic_event_rows"], 56)
            self.assertEqual(hashlib.sha256(Path(result["files"]["snapshot"]).read_bytes()).hexdigest(), result["snapshot_sha256"])


class PhaseOneTests(unittest.TestCase):
    def test_point_in_time_feature_filter_and_temporal_split(self):
        orders, events = training_fixture()
        orders[0]["features"]["future_signal"] = 999
        orders[0]["feature_available_at"]["future_signal"] = (BASE + timedelta(minutes=10)).isoformat()
        datasets = build_stage_datasets(orders, events)
        self.assertEqual(datasets["O2A"][0]["target_minutes"], 2.0)
        self.assertEqual(datasets["FM"][0]["target_minutes"], 11.0)
        self.assertNotIn("future_signal", datasets["O2A"][0]["features"])
        self.assertIn("future_signal", datasets["LM"][0]["features"])
        split = temporal_split(datasets["O2A"], (BASE + timedelta(hours=45)).isoformat(), (BASE + timedelta(hours=75)).isoformat())
        self.assertTrue(split["train"] and split["validation"] and split["test"])
        self.assertLess(max(r["prediction_at"] for r in split["train"]), min(r["prediction_at"] for r in split["validation"]))


    def test_stage_prediction_and_label_availability_use_ingested_at(self):
        orders, events = training_fixture()
        for event in events:
            event_time = datetime.fromisoformat(event["event_time"])
            event["ingested_at"] = (event_time + timedelta(minutes=2)).isoformat()

        # The courier-arrival event is delayed until after pickup is already ingested.
        delayed_arrival = next(
            event for event in events
            if event["order_id"] == "order-0000"
            and event["event_type"] == "courier_arrived_restaurant"
        )
        delayed_arrival["ingested_at"] = (BASE + timedelta(minutes=45)).isoformat()

        datasets = build_stage_datasets(orders, events)
        self.assertEqual(
            datasets["O2A"][0]["prediction_at"],
            (BASE + timedelta(minutes=2)).isoformat(),
        )
        self.assertEqual(
            datasets["O2A"][0]["label_available_at"],
            (BASE + timedelta(minutes=4)).isoformat(),
        )
        self.assertEqual(
            datasets["WT"][0]["prediction_at"],
            (BASE + timedelta(minutes=45)).isoformat(),
        )
        self.assertEqual(
            datasets["WT"][0]["label_available_at"],
            (BASE + timedelta(minutes=20)).isoformat(),
        )

        split = temporal_split(
            datasets["WT"],
            (BASE + timedelta(hours=45)).isoformat(),
            (BASE + timedelta(hours=75)).isoformat(),
        )
        self.assertIn(
            "order-0000",
            {row["order_id"] for row in split["excluded_label_known_at_prediction"]},
        )

    def test_temporal_split_embargoes_labels_until_fit_cutoffs(self):
        examples = [
            {
                "order_id": "train-known",
                "prediction_at": (BASE + timedelta(hours=1)).isoformat(),
                "label_available_at": (BASE + timedelta(hours=2)).isoformat(),
            },
            {
                "order_id": "train-late-label",
                "prediction_at": (BASE + timedelta(hours=2)).isoformat(),
                "label_available_at": (BASE + timedelta(days=2)).isoformat(),
            },
            {
                "order_id": "validation-known",
                "prediction_at": (BASE + timedelta(days=2, hours=1)).isoformat(),
                "label_available_at": (BASE + timedelta(days=3)).isoformat(),
            },
            {
                "order_id": "validation-late-label",
                "prediction_at": (BASE + timedelta(days=2, hours=2)).isoformat(),
                "label_available_at": (BASE + timedelta(days=5)).isoformat(),
            },
            {
                "order_id": "test",
                "prediction_at": (BASE + timedelta(days=6)).isoformat(),
                "label_available_at": (BASE + timedelta(days=6, hours=1)).isoformat(),
            },
        ]
        split = temporal_split(
            examples,
            (BASE + timedelta(days=1)).isoformat(),
            (BASE + timedelta(days=4)).isoformat(),
        )
        self.assertEqual([row["order_id"] for row in split["train"]], ["train-known"])
        self.assertEqual([row["order_id"] for row in split["validation"]], ["validation-known"])
        self.assertEqual([row["order_id"] for row in split["test"]], ["test"])
        self.assertEqual(
            [row["order_id"] for row in split["excluded_train_label_unavailable_at_validation_start"]],
            ["train-late-label"],
        )
        self.assertEqual(
            [row["order_id"] for row in split["excluded_validation_label_unavailable_at_test_start"]],
            ["validation-late-label"],
        )

    def test_five_models_serialize_load_and_predict(self):
        orders, events = training_fixture()
        datasets = build_stage_datasets(orders, events)
        models = train_stage_models(datasets)
        self.assertEqual(set(models), set(STAGES))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bundle.json"
            save_model_bundle(models, str(path), "a" * 64, "synthetic-v1")
            loaded = load_model_bundle(str(path))
            service = EtaPredictionService(loaded, "synthetic-v1", "a" * 64)
            request = {stage: datasets[stage][0]["features"] for stage in STAGES}
            prediction = service.predict(request)
            self.assertGreaterEqual(prediction["eta_minutes"], 0)
            self.assertFalse(prediction["customer_promise_eligible"])
        with self.assertRaisesRegex(ValueError, "at least three"):
            RidgeStageModel.fit([{"features": {"x": 1}, "target_minutes": 1}])


class PhaseThreeTests(unittest.TestCase):
    def test_residual_calibration_coverage_and_promise_gate(self):
        actual = [float(i + 1) for i in range(40)]
        predicted = [float(i) for i in range(40)]
        calibrated = calibrate_residual_quantiles(actual, predicted)
        self.assertEqual(calibrated["sample_count"], 40)
        metric = evaluate_quantile(actual, predicted, .8)
        self.assertGreaterEqual(metric["pinball_loss"], 0)
        self.assertFalse(customer_promise_window({"0.5": 30, "0.9": 45}, calibration_support=20)["eligible"])
        self.assertTrue(customer_promise_window({"0.5": 30, "0.9": 45}, calibration_support=200)["eligible"])
        lower_quantile_only = customer_promise_window(
            {"0.5": 30, "0.8": 36}, target_on_time_rate=0.9, calibration_support=200
        )
        self.assertFalse(lower_quantile_only["eligible"])
        self.assertEqual(lower_quantile_only["reason"], "missing_quantile_at_or_above_target")
        ceiling_quantile = customer_promise_window(
            {"0.5": 30, "0.8": 36, "0.9": 42}, target_on_time_rate=0.85, calibration_support=200
        )
        self.assertTrue(ceiling_quantile["eligible"])
        self.assertEqual(ceiling_quantile["selected_quantile"], 0.9)


class PhaseTwoTests(unittest.TestCase):
    def test_idempotent_late_event_ordering_and_conflict(self):
        ledger = EventLedger()
        late = {"event_id": "e2", "order_id": "o1", "event_type": "courier_assigned",
                "event_time": (BASE + timedelta(minutes=3)).isoformat(), "ingested_at": (BASE + timedelta(minutes=8)).isoformat()}
        early = {"event_id": "e1", "order_id": "o1", "event_type": "order_created", "event_time": BASE.isoformat(), "ingested_at": BASE.isoformat()}
        ledger.ingest("oms", late); ledger.ingest("oms", early)
        self.assertEqual(ledger.ingest("oms", early)["status"], "duplicate")
        self.assertEqual([r["event_id"] for r in ledger.timeline("o1")], ["e1", "e2"])
        with self.assertRaisesRegex(ValueError, "changed content"):
            ledger.ingest("oms", dict(early, event_time=(BASE + timedelta(seconds=1)).isoformat()))

    def test_state_reduction_gps_routing_and_dynamic_eta(self):
        sequence = [{"event_id": str(i), "event_type": kind, "event_time": (BASE + timedelta(minutes=m)).isoformat()}
                    for i, (kind, m) in enumerate([("delivered",35),("order_created",0),("restaurant_accepted",2),("courier_assigned",3),
                                                   ("courier_arrived_restaurant",13),("food_ready",15),("order_picked_up",18)])]
        self.assertEqual(reduce_order_state(sequence)["state"], "delivered")
        with self.assertRaisesRegex(ValueError, "prerequisite"):
            reduce_order_state([sequence[0], sequence[1]])
        self.assertFalse(validate_gps(12.9,77.6,BASE.isoformat(),(BASE+timedelta(seconds=20)).isoformat())["stale"])
        self.assertTrue(validate_gps(12.9,77.6,BASE.isoformat(),(BASE+timedelta(minutes=5)).isoformat())["stale"])
        with self.assertRaises(ValueError):
            validate_gps(91,77,BASE.isoformat(),BASE.isoformat())
        router = HaversineRouter()
        self.assertGreater(router.route_minutes((12.9,77.6),(12.91,77.61)),0)
        self.assertEqual(compose_remaining_eta({"O2A":2,"FM":10,"Prep":15,"WT":3,"LM":20},"order_created"),40)
        self.assertEqual(compose_remaining_eta({"FM":10,"Prep":15,"WT":3,"LM":20},"courier_assigned"),38)
        self.assertEqual(compose_remaining_eta({"Prep":15,"WT":3,"LM":20},"courier_arrived_restaurant"),38)
        self.assertEqual(compose_remaining_eta({"FM":10,"WT":3,"LM":20},"food_ready"),33)
        self.assertEqual(dynamic_eta_update({"LM":12},"order_picked_up",BASE)["remaining_minutes"],12)
        gps = {"latitude":12.9,"longitude":77.6,"recorded_at":BASE.isoformat()}
        refreshed = dynamic_eta_update(
            {"LM":90}, "en_route", BASE, gps,
            customer_coordinates=(12.91,77.61), router=router,
        )
        self.assertTrue(refreshed["gps_used"])
        self.assertLess(refreshed["remaining_minutes"], 90)
        stale = dynamic_eta_update(
            {"LM":90}, "en_route", BASE, dict(gps, recorded_at=(BASE-timedelta(minutes=5)).isoformat()),
            customer_coordinates=(12.91,77.61), router=router,
        )
        self.assertFalse(stale["gps_used"])
        self.assertEqual(stale["remaining_minutes"], 90)


class PhaseFourTests(unittest.TestCase):
    def test_assignment_and_batch_feasibility_contract(self):
        router = HaversineRouter()
        orders = [
            {"order_id":"o1","priority":2,"restaurant_latitude":12.9,"restaurant_longitude":77.6,"prep_ready_at_minutes":5},
            {"order_id":"o2","priority":1,"restaurant_latitude":12.901,"restaurant_longitude":77.601,"prep_ready_at_minutes":6},
        ]
        couriers = [{"courier_id":"c1","latitude":12.9,"longitude":77.6,"capacity":2}]
        assigned = assign_couriers(orders,couriers,0,router)
        self.assertEqual(assigned["assignment_count"], 2)
        self.assertEqual(assigned["unassigned_order_ids"], [])
        first = dict(orders[0],customer_latitude=12.905,customer_longitude=77.605,sla_deadline_minutes=60,base_delivery_minutes=20)
        second = dict(orders[1],customer_latitude=12.906,customer_longitude=77.606,sla_deadline_minutes=60,base_delivery_minutes=20)
        batch = optimize_two_order_batch({"latitude":12.9,"longitude":77.6},first,second,router,
                                         max_extra_detour_minutes=60,max_freshness_minutes=60,sla_deadline_minutes=120)
        self.assertTrue(batch["feasible"])
        self.assertTrue(batch["sla_compliant"])
        self.assertLess(batch["batched_route_minutes"], batch["unbatched_route_minutes"])
        self.assertLessEqual(batch["max_extra_detour_minutes"], 60)
        self.assertLessEqual(batch["max_freshness_minutes"], 60)


class PhaseFiveTests(unittest.TestCase):
    def test_registry_version_immutability_promotion_and_rollback(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            a, b, synthetic = root / "a.json", root / "b.json", root / "synthetic.json"
            a.write_text('{"v":1}')
            b.write_text('{"v":2}')
            synthetic.write_text('{"synthetic":true}')
            registry = FileModelRegistry(root / "registry.json")
            release_gate = {
                "mae": 5.0,
                "data_classification": "operator_approved",
                "promotion_eligible": True,
                "snapshot_verified": True,
                "calibration_verified": True,
                "operational_signoff": True,
                "approval_reference_count": 4,
            }
            registry.register("synthetic", synthetic, "c" * 64, {
                "data_classification": "synthetic_contract_only",
                "promotion_eligible": False,
            })
            with self.assertRaisesRegex(RegistryError, "release gate"):
                registry.promote("synthetic")
            registry.register("v1", a, "a" * 64, release_gate)
            registry.register("v1", a, "a" * 64, release_gate)
            registry.promote("v1")
            registry.register("v2", b, "b" * 64, {**release_gate, "mae": 4.0})
            registry.promote("v2")
            self.assertEqual(registry.current_production()["version"], "v2")
            registry.rollback()
            self.assertEqual(registry.current_production()["version"], "v1")
            with self.assertRaises(RegistryError):
                registry.register("v1", b, "a" * 64, {**release_gate, "mae": 5.0})

    def test_drift_health_retraining_and_resilience(self):
        reference=[float(i) for i in range(100)]; current=[float(i+15) for i in range(100)]
        self.assertGreaterEqual(population_stability_index(reference,current),0)
        self.assertTrue(evaluate_service_health([100,150,200],0,3,[2,3])["healthy"])
        self.assertTrue(retraining_decision(reference,current,[10.0]*120)["trigger"])
        self.assertFalse(retraining_decision(reference,current,[1.0]*10)["trigger"])
        clock=[0.0]
        breaker=CircuitBreaker(failure_threshold=2,recovery_seconds=10,clock=lambda:clock[0])
        def fail(): raise OSError("offline")
        for _ in range(2):
            with self.assertRaises(OSError): breaker.call(fail)
        with self.assertRaises(CircuitOpenError): breaker.call(lambda:"ok")
        clock[0]=11.0
        self.assertEqual(breaker.call(lambda:"ok"),"ok")
        attempts=[0]; delays=[]
        def retry():
            attempts[0]+=1
            if attempts[0]<3: raise OSError("retry")
            return "done"
        self.assertEqual(retry_with_backoff(retry,attempts=3,sleep=delays.append,random_source=lambda:0),"done")
        self.assertEqual(len(delays),2)


class RuntimeConfigurationTests(unittest.TestCase):
    def test_fail_fast_secret_loading_and_redaction(self):
        settings=RuntimeSettings.from_env({"MONGODB_URI":"mongodb+srv://user:secret@example.mongodb.net",
                                           "DELIVERY_ETA_INGESTION_TOKEN":"x"*40})
        self.assertNotIn("secret",repr(settings))
        with self.assertRaises(RuntimeConfigurationError):
            RuntimeSettings.from_env({"DELIVERY_ETA_REQUIRE_MONGODB":"true"})
        with tempfile.TemporaryDirectory() as folder:
            secret=Path(folder)/"token"; secret.write_text("y"*40); secret.chmod(0o600)
            loaded=RuntimeSettings.from_env({"DELIVERY_ETA_INGESTION_TOKEN_FILE":str(secret)})
            self.assertIsNotNone(loaded.ingestion_token)


if __name__ == "__main__":
    unittest.main()
