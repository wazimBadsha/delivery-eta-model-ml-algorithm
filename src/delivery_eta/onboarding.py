"""Generate deterministic synthetic onboarding data and audit it through the real Phase 0 gate.

This fixture is contract evidence only. It is never an operator export or a training approval.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .intake_manifest import validate_operator_intake_manifest
from .snapshot_audit import audit_operator_snapshot

EVENTS = (
    ("ORDER_CREATED", "order_created"),
    ("RESTAURANT_ACCEPTED", "restaurant_accepted"),
    ("COURIER_ASSIGNED", "courier_assigned"),
    ("COURIER_ARRIVED", "courier_arrived_restaurant"),
    ("FOOD_READY", "food_ready"),
    ("ORDER_PICKED_UP", "order_picked_up"),
    ("DELIVERED", "delivered"),
)


def write_synthetic_onboarding(output_dir: str | Path, order_count: int = 8) -> dict[str, Any]:
    if type(order_count) is not int or not 2 <= order_count <= 500:
        raise ValueError("order_count must be an integer between 2 and 500.")
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    snapshot_path = root / "synthetic_operator_contract.csv"
    manifest_path = root / "synthetic_operator_contract.manifest.json"
    start = datetime(2026, 10, 1, tzinfo=timezone.utc)
    rows: list[dict[str, str]] = []
    for order_index in range(order_count):
        created = start + timedelta(hours=order_index * 3)
        order_id = f"synthetic-order-{order_index:04d}"
        offsets = (0, 2, 3, 13, 15, 18, 35)
        for event_index, ((source_type, _), offset) in enumerate(zip(EVENTS, offsets)):
            event_time = created + timedelta(minutes=offset)
            rows.append({
                "order_id": order_id,
                "event_id": f"synthetic-event-{order_index:04d}-{event_index:02d}",
                "event_type": source_type,
                "event_time": event_time.isoformat(),
                "ingested_at": (event_time + timedelta(seconds=2)).isoformat(),
                "source_system": "synthetic_contract",
                "schema_version": "v1",
            })
    fieldnames = ["order_id", "event_id", "event_type", "event_time", "ingested_at", "source_system", "schema_version"]
    with snapshot_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    raw = snapshot_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    window_start = start.isoformat()
    window_end = (start + timedelta(hours=(order_count - 1) * 3, minutes=35)).isoformat()
    mappings = []
    for source_type, canonical_type in EVENTS:
        mappings.append({
            "source_system": "synthetic_contract",
            "source_event_type": source_type,
            "canonical_event_type": canonical_type,
            "semantic_definition": f"Synthetic test mapping for {canonical_type}.",
            "approved_by_role": "Synthetic fixture only",
            "approved_at": (start + timedelta(days=1)).isoformat(),
            "approval_reference": "NOT_A_REAL_APPROVAL_SYNTHETIC_ONLY",
        })
    manifest = {
        "manifest_version": "1.0",
        "export": {
            "operator_reference": "SYNTHETIC_ONLY",
            "export_reference": "SYNTHETIC_ONLY",
            "snapshot_reference": "SYNTHETIC_ONLY",
            "snapshot_sha256": digest,
            "row_count": len(rows),
            "window_start": window_start,
            "window_end": window_end,
            "exported_at": (start + timedelta(days=2)).isoformat(),
            "source_timezone": "UTC",
            "data_classification": "pseudonymized",
            "contains_direct_identifiers": False,
            "pseudonymisation_method_reference": "SYNTHETIC_ONLY_NOT_A_PRIVACY_APPROVAL",
        },
        "source_systems": [{
            "source_system": "synthetic_contract",
            "schema_version": "v1",
            "event_id_field": "event_id",
            "event_type_field": "event_type",
            "event_time_field": "event_time",
            "ingested_at_field": "ingested_at",
            "idempotency_policy_reference": "SYNTHETIC_ONLY",
            "late_arrival_policy_reference": "SYNTHETIC_ONLY",
        }],
        "event_mappings": mappings,
        "approvals": {
            "data_owner_reference": "SYNTHETIC_ONLY_NOT_APPROVED",
            "privacy_review_reference": "SYNTHETIC_ONLY_NOT_APPROVED",
            "semantic_signoff_reference": "SYNTHETIC_ONLY_NOT_APPROVED",
            "point_in_time_review_reference": "SYNTHETIC_ONLY_NOT_APPROVED",
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest_result = validate_operator_intake_manifest(manifest)
    audit = audit_operator_snapshot(snapshot_path, manifest) if manifest_result["manifest_status"] == "structurally_valid" else None
    return {
        "classification": "synthetic_contract_only",
        "real_operator_records_ingested": 0,
        "synthetic_orders": order_count,
        "synthetic_event_rows": len(rows),
        "manifest_status": manifest_result["manifest_status"],
        "snapshot_audit_status": audit["overall_status"] if audit else "not_run",
        "training_readiness": "not_established_by_synthetic_fixture",
        "snapshot_sha256": digest,
        "files": {"manifest": str(manifest_path), "snapshot": str(snapshot_path)},
        "audit": audit,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate deterministic synthetic operator-onboarding contract data.")
    parser.add_argument("--output-dir", default="artifacts/synthetic-onboarding")
    parser.add_argument("--orders", type=int, default=8)
    args = parser.parse_args(argv)
    report = write_synthetic_onboarding(args.output_dir, args.orders)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["manifest_status"] == "structurally_valid" and report["snapshot_audit_status"] == "verified" else 2


if __name__ == "__main__":
    raise SystemExit(main())
