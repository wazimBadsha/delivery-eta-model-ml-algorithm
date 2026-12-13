import unittest

from delivery_eta.baseline import ZoneHourMedianBaseline


class ZoneHourBaselineTests(unittest.TestCase):
    def setUp(self):
        self.train = [
            {"zone": "A", "hour": "12", "target": "20"},
            {"zone": "A", "hour": "12", "target": "30"},
            {"zone": "A", "hour": "13", "target": "40"},
            {"zone": "B", "hour": "12", "target": "50"},
        ]
        self.model = ZoneHourMedianBaseline(
            zone_column="zone", hour_column="hour", target_column="target"
        ).fit(self.train)

    def test_zone_hour_median(self):
        prediction, source = self.model.predict_one({"zone": "A", "hour": "12"})
        self.assertEqual(prediction, 25)
        self.assertEqual(source, "zone_hour")

    def test_zone_fallback(self):
        prediction, source = self.model.predict_one({"zone": "A", "hour": "18"})
        self.assertEqual(prediction, 30)
        self.assertEqual(source, "zone")

    def test_global_fallback(self):
        prediction, source = self.model.predict_one({"zone": "C", "hour": "18"})
        self.assertEqual(prediction, 35)
        self.assertEqual(source, "global")

    def test_non_positive_target_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "positive"):
            self.model.fit([{"zone": "A", "hour": "12", "target": "0"}])

    def test_non_finite_evaluation_target_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "finite and positive"):
            self.model.evaluate([{"zone": "A", "hour": "12", "target": "nan"}])


if __name__ == "__main__":
    unittest.main()
