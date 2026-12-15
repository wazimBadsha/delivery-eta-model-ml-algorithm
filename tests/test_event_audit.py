"""Tests for the privacy-conscious operational event audit."""
import unittest
from pathlib import Path

from delivery_eta.event_audit import EventAuditInputError, audit_operational_event_csv

HEADER = (
    "order_id,event_id,event_type,event_time,ingested_at,source_system,schema_version\n"
)
ROWS = (
    "ord_001,e1,order_created,2026-12-01T10:00:00+05:30,2026-12-01T10:00:02+05:30,oms,v1\n"
    "ord_001,e2,restaurant_accepted,2026-12-01T10:01:00+05:30,2026-12-01T10:01:02+05:30,oms,v1\n"
    "ord_001,e3,courier_assigned,2026-12-01T10:03:00+05:30,2026-12-01T10:03:02+05:30,dispatch,v1\n"
    "ord_001,e4,courier_arrived_restaurant,2026-12-01T10:08:00+05:30,2026-12-01T10:08:02+05:30,dispatch,v1\n"
    "ord_001,e5,food_ready,2026-12-01T10:10:00+05:30,2026-12-01T10:10:02+05:30,oms,v1\n"
    "ord_001,e6,order_picked_up,2026-12-01T10:12:00+05:30,2026-12-01T10:12:02+05:30,dispatch,v1\n"
    "ord_001,e7,delivered,2026-12-01T10:24:00+05:30,2026-12-01T10:24:02+05:30,dispatch,v1\n"
)


class EventAuditTests(unittest.TestCase):
    def test_reports_stage_support_and_aggregate_durations(self) -> None:
        report = audit_operational_event_csv((HEADER + ROWS).encode())
        self.assertEqual(report["quality_status"], "pass")
        self.assertEqual(report["input"]["rows_seen"], 7)
        self.assertEqual(report["input"]["valid_rows"], 7)
        self.assertEqual(report["input"]["distinct_orders"], 1)
        self.assertEqual(report["order_lifecycle"]["complete_stage_timelines"], 1)
        self.assertEqual(report["stage_metrics"]["order_to_assignment"]["p50_minutes"], 3)
        self.assertEqual(report["stage_metrics"]["first_mile"]["p50_minutes"], 5)
        self.assertEqual(report["stage_metrics"]["prep_elapsed_from_order"]["p50_minutes"], 10)
        self.assertEqual(report["stage_metrics"]["courier_wait"]["p50_minutes"], 2)
        self.assertEqual(report["stage_metrics"]["last_mile"]["p50_minutes"], 12)
        self.assertFalse(report["privacy"]["raw_rows_persisted"])
        self.assertFalse(report["privacy"]["identifiers_returned"])
        self.assertNotIn("ord_001", str(report))

    def test_synthetic_walkthrough_fixture_has_complete_stage_support(self) -> None:
        fixture = (
            Path(__file__).resolve().parents[1]
            / "examples"
            / "synthetic_operational_events.csv"
        )
        report = audit_operational_event_csv(fixture.read_bytes())
        self.assertEqual(report["quality_status"], "pass")
        self.assertEqual(report["input"]["valid_rows"], 210)
        self.assertEqual(report["input"]["distinct_orders"], 30)
        self.assertEqual(report["order_lifecycle"]["complete_stage_timelines"], 30)
        self.assertEqual(report["integrity"]["duplicate_event_ids"], 0)
        self.assertFalse(report["privacy"]["identifiers_returned"])

    def test_rejects_missing_required_columns(self) -> None:
        with self.assertRaises(EventAuditInputError):
            audit_operational_event_csv(b"order_id,event_id\n")

    def test_rejects_unsupported_columns_to_minimise_data_exposure(self) -> None:
        header = (
            "order_id,event_id,event_type,event_time,ingested_at,source_system,"
            "schema_version,customer_phone\n"
        )
        with self.assertRaisesRegex(EventAuditInputError, "unsupported columns"):
            audit_operational_event_csv(header.encode())

    def test_duplicate_event_id_is_excluded(self) -> None:
        duplicate_row = ROWS.splitlines()[0] + "\n"
        report = audit_operational_event_csv((HEADER + ROWS + duplicate_row).encode())
        self.assertEqual(report["integrity"]["duplicate_event_ids"], 1)
        self.assertEqual(report["input"]["invalid_rows"], 1)
        self.assertEqual(report["input"]["valid_rows"], 7)

    def test_duplicate_after_invalid_first_occurrence_is_detected(self) -> None:
        malformed_first = (
            "ord_001,e1,order_created,not-a-timestamp,"
            "2026-12-01T10:00:02+05:30,oms,v1\n"
        )
        duplicate_valid = (
            "ord_002,e1,order_created,2026-12-01T10:00:00+05:30,"
            "2026-12-01T10:00:02+05:30,oms,v1\n"
        )
        report = audit_operational_event_csv(
            (HEADER + malformed_first + duplicate_valid).encode()
        )
        self.assertEqual(report["integrity"]["duplicate_event_ids"], 1)
        self.assertEqual(report["integrity"]["duplicate_event_id_cross_order"], 1)
        self.assertEqual(report["input"]["invalid_rows"], 2)
        self.assertNotIn("e1", str(report))
        self.assertNotIn("ord_001", str(report))

    def test_delivered_order_with_missing_prerequisite_is_warning(self) -> None:
        partial = (
            "ord_002,e1,order_created,2026-12-01T10:00:00+05:30,2026-12-01T10:00:02+05:30,oms,v1\n"
            "ord_002,e2,delivered,2026-12-01T10:24:00+05:30,2026-12-01T10:24:02+05:30,dispatch,v1\n"
        )
        report = audit_operational_event_csv((HEADER + partial).encode())
        self.assertEqual(report["quality_status"], "warnings")
        self.assertEqual(report["order_lifecycle"]["delivered_orders"], 1)
        self.assertEqual(report["integrity"]["delivered_orders_missing_required_events"], 1)
        self.assertNotIn("ord_002", str(report))

    def test_delivered_and_cancelled_terminal_states_are_warning(self) -> None:
        contradictory = ROWS + (
            "ord_001,e8,cancelled,2026-12-01T10:25:00+05:30,"
            "2026-12-01T10:25:02+05:30,oms,v1\n"
        )
        report = audit_operational_event_csv((HEADER + contradictory).encode())
        self.assertEqual(report["quality_status"], "warnings")
        self.assertEqual(report["order_lifecycle"]["delivered_and_cancelled_orders"], 1)
        self.assertGreaterEqual(report["integrity"]["chronology_violations"], 1)

    def test_timezone_naive_timestamp_is_rejected_for_that_row(self) -> None:
        bad = ROWS.replace("2026-12-01T10:00:00+05:30", "2026-12-01T10:00:00")
        report = audit_operational_event_csv((HEADER + bad).encode())
        self.assertEqual(report["input"]["invalid_rows"], 1)
        self.assertEqual(report["quality_status"], "warnings")

    def test_negative_stage_duration_is_reported_as_chronology_violation(self) -> None:
        bad = ROWS.replace(
            "2026-12-01T10:08:00+05:30", "2026-12-01T10:15:00+05:30"
        )
        report = audit_operational_event_csv((HEADER + bad).encode())
        self.assertGreaterEqual(report["integrity"]["chronology_violations"], 1)
        self.assertEqual(report["quality_status"], "warnings")

    def test_rejects_non_utf8_input(self) -> None:
        with self.assertRaises(EventAuditInputError):
            audit_operational_event_csv(b"\xff\xfe\x00")

    def test_flags_event_ingested_before_event_timestamp(self) -> None:
        bad = ROWS.replace(
            "2026-12-01T10:00:02+05:30", "2026-12-01T09:59:00+05:30"
        )
        report = audit_operational_event_csv((HEADER + bad).encode())
        self.assertEqual(report["integrity"]["future_or_clock_skewed_events"], 1)
        self.assertEqual(report["quality_status"], "warnings")


if __name__ == "__main__":
    unittest.main()
