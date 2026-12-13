import unittest

from delivery_eta.temporal import assert_features_available_at_prediction, chronological_split


class TemporalValidationTests(unittest.TestCase):
    def test_chronological_split_uses_cutoff(self):
        rows = [
            {"created_at": "2026-01-01T09:00:00+00:00", "target": "20"},
            {"created_at": "2026-01-02T09:00:00+00:00", "target": "22"},
            {"created_at": "2026-01-03T09:00:00+00:00", "target": "25"},
        ]
        split = chronological_split(
            rows, timestamp_column="created_at", test_start="2026-01-03T00:00:00+00:00"
        )
        self.assertEqual(len(split.train), 2)
        self.assertEqual(len(split.test), 1)

    def test_naive_timestamp_is_rejected(self):
        rows = [
            {"created_at": "2026-01-01T09:00:00", "target": "20"},
            {"created_at": "2026-01-02T09:00:00+00:00", "target": "22"},
        ]
        with self.assertRaisesRegex(ValueError, "timezone-naive"):
            chronological_split(
                rows, timestamp_column="created_at", test_start="2026-01-02T00:00:00+00:00"
            )

    def test_future_feature_is_detected(self):
        with self.assertRaisesRegex(ValueError, "Point-in-time leakage"):
            assert_features_available_at_prediction(
                prediction_at="2026-01-01T10:00:00+00:00",
                feature_available_at={"courier_gps_speed": "2026-01-01T10:00:01+00:00"},
            )

    def test_feature_available_before_prediction_is_allowed(self):
        assert_features_available_at_prediction(
            prediction_at="2026-01-01T10:00:00+00:00",
            feature_available_at={"zone_supply": "2026-01-01T09:59:00+00:00"},
        )


if __name__ == "__main__":
    unittest.main()
