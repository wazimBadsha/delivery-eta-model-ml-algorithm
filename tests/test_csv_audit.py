import csv
import tempfile
import unittest
from pathlib import Path

from delivery_eta.csv_audit import CsvAuditError, profile_csv


class CsvAuditTests(unittest.TestCase):
    def test_profile_reports_quality_without_values(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "orders.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(
                    handle, fieldnames=["created_at", "delivery_min", "zone"]
                )
                writer.writeheader()
                writer.writerow({"created_at": "2026-01-01T10:00:00+00:00", "delivery_min": "25", "zone": "A"})
                writer.writerow({"created_at": "2026-01-02T10:00:00+00:00", "delivery_min": "", "zone": "A"})
                writer.writerow({"created_at": "2026-01-02T10:00:00+00:00", "delivery_min": "", "zone": "A"})
            report = profile_csv(
                path, timestamp_column="created_at", target_column="delivery_min"
            )
            self.assertEqual(report["row_count"], 3)
            self.assertEqual(report["duplicate_rows"], 1)
            self.assertEqual(report["missing_values"]["delivery_min"], 2)
            self.assertEqual(report["timestamp_quality"]["timezone_naive"], 0)
            self.assertNotIn("A", str(report))

    def test_missing_timestamp_column_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "orders.csv"
            path.write_text("id,target\n1,20\n", encoding="utf-8")
            with self.assertRaises(CsvAuditError):
                profile_csv(path, timestamp_column="created_at")

    def test_malformed_row_width_is_reported(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "orders.csv"
            path.write_text("id,target\n1,20,unexpected\n2\n", encoding="utf-8")
            report = profile_csv(path)
            self.assertEqual(report["row_shape_errors"], 2)


if __name__ == "__main__":
    unittest.main()
