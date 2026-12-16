"""Model-backed ETA prediction service contract."""
from __future__ import annotations
import re
from typing import Any, Mapping
from .model_contract import StageRegressor
from .stage_training import STAGES

class ModelUnavailableError(RuntimeError):
    pass

class EtaPredictionService:
    """Local five-stage bundle adapter implementing the provider-neutral contract."""
    provider_name = "local_stage_bundle"

    def __init__(self, models: Mapping[str, StageRegressor], model_version: str, snapshot_sha256: str) -> None:
        if set(models) != set(STAGES):
            raise ValueError("all five trained stage models are required.")
        if not isinstance(model_version, str) or not model_version.strip() or len(model_version) > 128:
            raise ValueError("a valid model version is required.")
        if not isinstance(snapshot_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", snapshot_sha256):
            raise ValueError("verified snapshot SHA-256 lineage is required.")
        self.models = dict(models)
        self.model_version = model_version
        self.snapshot_sha256 = snapshot_sha256

    def predict(self, stage_features: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
        if set(stage_features) != set(STAGES):
            raise ValueError("stage_features must contain exactly O2A, FM, Prep, WT and LM.")
        stages = {stage: round(self.models[stage].predict(stage_features[stage]), 2) for stage in STAGES}
        total = stages["O2A"] + max(stages["FM"], stages["Prep"]) + stages["WT"] + stages["LM"]
        return {
            "provider": self.provider_name,
            "model_version": self.model_version,
            "snapshot_sha256": self.snapshot_sha256,
            "stage_predictions_minutes": stages,
            "eta_minutes": round(total, 2),
            "prediction_type": "model_point_estimate",
            "customer_promise_eligible": False,
            "reason": "probabilistic_calibration_and_operator_acceptance_required",
        }
