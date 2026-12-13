"""Unit tests for transparent ETA scenario composition."""
import math
import unittest

from delivery_eta.showcase import picked_up_preview, post_assignment_preview, pre_checkout_preview


class PreCheckoutPreviewTests(unittest.TestCase):
    def test_parallel_prep_and_dispatch_are_not_double_counted(self) -> None:
        result = pre_checkout_preview(
            order_to_assignment_minutes=4, first_mile_minutes=8,
            prep_time_minutes=18, last_mile_minutes=12,
        )
        self.assertEqual(result["estimate_minutes"], 30)
        self.assertEqual(result["dispatch_to_restaurant_minutes"], 12)
        self.assertEqual(result["courier_wait_minutes"], 6)
        self.assertEqual(
            result["estimate_minutes"],
            result["dispatch_to_restaurant_minutes"]
            + result["courier_wait_minutes"]
            + result["stage_breakdown_minutes"]["last_mile"],
        )

    def test_no_courier_wait_when_dispatch_path_is_longer(self) -> None:
        result = pre_checkout_preview(
            order_to_assignment_minutes=5, first_mile_minutes=12,
            prep_time_minutes=10, last_mile_minutes=7,
        )
        self.assertEqual(result["estimate_minutes"], 24)
        self.assertEqual(result["courier_wait_minutes"], 0)


class PostAssignmentPreviewTests(unittest.TestCase):
    def test_order_to_assignment_is_not_counted_after_assignment(self) -> None:
        result = post_assignment_preview(
            first_mile_remaining_minutes=5, prep_remaining_minutes=12,
            last_mile_minutes=10,
        )
        self.assertEqual(result["estimate_minutes"], 22)
        self.assertEqual(result["courier_wait_minutes"], 7)
        self.assertEqual(result["formula"], "max(FM remaining, Prep remaining) + LM")

    def test_picked_up_only_counts_remaining_last_mile(self) -> None:
        result = picked_up_preview(last_mile_remaining_minutes=9.5)
        self.assertEqual(result["estimate_minutes"], 9.5)
        self.assertEqual(result["formula"], "LM remaining")


class ValidationTests(unittest.TestCase):
    def test_rejects_negative_duration(self) -> None:
        with self.assertRaisesRegex(ValueError, "non-negative"):
            picked_up_preview(last_mile_remaining_minutes=-1)

    def test_rejects_non_finite_duration(self) -> None:
        with self.assertRaisesRegex(ValueError, "finite"):
            picked_up_preview(last_mile_remaining_minutes=math.nan)

    def test_rejects_boolean_duration(self) -> None:
        with self.assertRaisesRegex(TypeError, "number"):
            picked_up_preview(last_mile_remaining_minutes=True)

    def test_rejects_string_duration(self) -> None:
        with self.assertRaisesRegex(TypeError, "number"):
            picked_up_preview(last_mile_remaining_minutes="10")

    def test_rejects_unreasonable_stage_duration(self) -> None:
        with self.assertRaisesRegex(ValueError, "at most"):
            picked_up_preview(last_mile_remaining_minutes=361)


if __name__ == "__main__":
    unittest.main()
