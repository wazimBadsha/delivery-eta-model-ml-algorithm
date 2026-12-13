import unittest

from delivery_eta.eta import EtaComponents, compose_eta


class EtaCompositionTests(unittest.TestCase):
    def test_preparation_and_dispatch_happen_in_parallel(self):
        stages = EtaComponents(order_to_assignment=2, first_mile=6, prep_time=14, last_mile=10)
        self.assertEqual(stages.wait_time, 6)
        self.assertEqual(stages.total_eta, 24)
        self.assertEqual(stages.total_eta_from_legs, 24)

    def test_dispatch_path_can_be_the_longer_branch(self):
        stages = EtaComponents(order_to_assignment=4, first_mile=12, prep_time=10, last_mile=8)
        self.assertEqual(stages.wait_time, 0)
        self.assertEqual(stages.total_eta, 24)

    def test_negative_or_non_finite_duration_is_rejected(self):
        with self.assertRaises(ValueError):
            EtaComponents(1, 2, -1, 3)
        with self.assertRaises(ValueError):
            EtaComponents(1, 2, float("nan"), 3)

    def test_boolean_is_not_a_duration(self):
        with self.assertRaises(TypeError):
            EtaComponents(True, 2, 3, 4)

    def test_convenience_function(self):
        self.assertEqual(compose_eta(2, 6, 14, 10), 24)


if __name__ == "__main__":
    unittest.main()
