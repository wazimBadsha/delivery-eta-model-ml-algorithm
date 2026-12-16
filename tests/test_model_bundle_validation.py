"""Strict runtime validation for serialized five-stage model artifacts."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from delivery_eta.serving import EtaPredictionService
from delivery_eta.stage_training import (
    MAX_MODEL_BUNDLE_BYTES,
    RidgeStageModel,
    STAGES,
    load_model_bundle,
    load_model_bundle_document,
)


def model_fixture() -> RidgeStageModel:
    examples = [
        {"features": {"distance_km": 1.0, "zone": "north"}, "target_minutes": 10.0},
        {"features": {"distance_km": 2.0, "zone": "south"}, "target_minutes": 12.0},
        {"features": {"distance_km": 3.0, "zone": "north"}, "target_minutes": 14.0},
    ]
    return RidgeStageModel.fit(examples)


def bundle_fixture() -> dict:
    serialized = model_fixture().to_dict()
    return {
        "bundle_version": "1.0",
        "model_version": "test-stage-v1",
        "snapshot_sha256": "a" * 64,
        "models": {stage: serialized for stage in STAGES},
    }


class ModelBundleValidationTests(unittest.TestCase):
    def write_bundle(self, path: Path, bundle: dict, *, allow_nan: bool = False) -> None:
        path.write_text(
            json.dumps(bundle, separators=(",", ":"), allow_nan=allow_nan),
            encoding="utf-8",
        )

    def test_valid_bundle_returns_validated_metadata_and_all_models(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "model-bundle.json"
            self.write_bundle(path, bundle_fixture())

            metadata, models = load_model_bundle_document(str(path))

            self.assertEqual(metadata["model_version"], "test-stage-v1")
            self.assertEqual(metadata["snapshot_sha256"], "a" * 64)
            self.assertEqual(set(models), set(STAGES))
            self.assertEqual(set(load_model_bundle(str(path))), set(STAGES))

    def test_duplicate_json_keys_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "duplicate.json"
            path.write_text('{"bundle_version":"1.0","bundle_version":"1.0"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate keys"):
                load_model_bundle_document(str(path))

    def test_non_finite_json_constants_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "non-finite.json"
            bundle = bundle_fixture()
            bundle["models"]["O2A"]["coefficients"][0] = float("nan")
            self.write_bundle(path, bundle, allow_nan=True)
            with self.assertRaisesRegex(ValueError, "non-finite constants"):
                load_model_bundle_document(str(path))

    def test_invalid_snapshot_digest_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad-lineage.json"
            bundle = bundle_fixture()
            bundle["snapshot_sha256"] = "z" * 64
            self.write_bundle(path, bundle)
            with self.assertRaisesRegex(ValueError, "snapshot lineage"):
                load_model_bundle_document(str(path))

    def test_inconsistent_numeric_and_categorical_feature_partition_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad-schema.json"
            bundle = bundle_fixture()
            bundle["models"]["O2A"]["categories"].pop("zone")
            self.write_bundle(path, bundle)
            with self.assertRaisesRegex(ValueError, "feature types"):
                load_model_bundle_document(str(path))

    def test_coefficient_vector_must_match_serialized_feature_schema(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad-coefficients.json"
            bundle = bundle_fixture()
            bundle["models"]["O2A"]["coefficients"].pop()
            self.write_bundle(path, bundle)
            with self.assertRaisesRegex(ValueError, "coefficient count"):
                load_model_bundle_document(str(path))

    def test_numeric_scales_must_be_finite_and_positive(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad-scale.json"
            bundle = bundle_fixture()
            bundle["models"]["O2A"]["scales"]["distance_km"] = 0
            self.write_bundle(path, bundle)
            with self.assertRaisesRegex(ValueError, "scales must be positive"):
                load_model_bundle_document(str(path))

    def test_bundle_read_is_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "oversized.json"
            path.write_bytes(b" " * 33)
            with patch("delivery_eta.stage_training.MAX_MODEL_BUNDLE_BYTES", 32):
                with self.assertRaisesRegex(ValueError, "64 MiB limit"):
                    load_model_bundle_document(str(path))

    def test_serving_service_rejects_invalid_lineage_and_model_version(self) -> None:
        models = {stage: model_fixture() for stage in STAGES}
        with self.assertRaisesRegex(ValueError, "snapshot SHA-256"):
            EtaPredictionService(models, "test-stage-v1", "z" * 64)
        with self.assertRaisesRegex(ValueError, "model version"):
            EtaPredictionService(models, " ", "a" * 64)


if __name__ == "__main__":
    unittest.main()
