#!/usr/bin/env python3
"""Run a live OpenAI shadow request through the FastAPI comparison route.

This connectivity/contract smoke test uses synthetic features and a synthetic local
reference model. It does not measure real-world ETA accuracy or qualify a release.
"""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

from fastapi.testclient import TestClient

from delivery_eta.api import app
from delivery_eta.runtime_config import RuntimeSettings
from delivery_eta.serving import EtaPredictionService
from delivery_eta.stage_training import RidgeStageModel, STAGES


class _SyntheticRidgeFixture:
    @staticmethod
    def models():
        models = {}
        for index, stage in enumerate(STAGES):
            base = 5.0 + index * 3.0
            examples = [
                {
                    "features": {
                        "order_hour": 8 + row * 3,
                        "distance_km": 1.0 + row,
                        "zone": "urban" if row < 2 else "suburban",
                    },
                    "target_minutes": base + row * 2.0,
                }
                for row in range(3)
            ]
            models[stage] = RidgeStageModel.fit(examples)
        return models


def main() -> int:
    os.environ.setdefault("DELIVERY_ETA_SHADOW_TOKEN", secrets.token_urlsafe(32))
    settings = RuntimeSettings.from_env()
    if not settings.openai_shadow_enabled or not settings.openai_data_approved:
        raise RuntimeError("Enable OpenAI shadow mode and explicitly approve the synthetic feature payload.")
    required = {"order_hour", "distance_km", "zone"}
    if not required.issubset(settings.openai_feature_allowlist):
        raise RuntimeError("The live E2E smoke requires order_hour, distance_km and zone in the feature allowlist.")

    report = {
        "test": "live_openai_shadow_through_fastapi",
        "test_data": "synthetic_features_only",
        "real_operator_data_used": False,
        "customer_promise_eligible": False,
        "status": "failed",
    }
    try:
        with TestClient(app) as client:
            if getattr(app.state, "shadow_eta_predictor", None) is None:
                raise RuntimeError("OpenAI shadow adapter was not initialized by the API lifespan.")
            app.state.eta_predictor = EtaPredictionService(
                _SyntheticRidgeFixture.models(),
                "synthetic-e2e-reference",
                "0" * 64,
            )
            payload = {
                "stage_features": {
                    stage: {"order_hour": 18, "distance_km": 4.2, "zone": "urban"}
                    for stage in STAGES
                }
            }
            response = client.post(
                "/api/v1/eta/compare",
                json=payload,
                headers={"X-Delivery-ETA-Shadow-Token": settings.shadow_token},
            )
            if response.is_error:
                detail = {}
                try:
                    error_body = response.json()
                    candidate_detail = error_body.get("detail", {}) if isinstance(error_body, dict) else {}
                    if isinstance(candidate_detail, dict):
                        allowed_fields = {
                            "code",
                            "provider",
                            "provider_status_code",
                            "provider_error_code",
                            "provider_error_type",
                            "provider_request_id",
                            "provider_response_status",
                            "provider_response_reason",
                            "provider_response_id",
                        }
                        detail = {
                            key: value
                            for key, value in candidate_detail.items()
                            if key in allowed_fields and value is not None
                        }
                except ValueError:
                    detail = {}
                report["http_status_code"] = response.status_code
                if detail:
                    report["provider_error"] = detail
                raise RuntimeError(
                    "FastAPI shadow comparison failed: "
                    + json.dumps(
                        {"http_status_code": response.status_code, "provider_error": detail},
                        sort_keys=True,
                    )
                )
            body = response.json()
            if body.get("comparison_mode") != "shadow" or body.get("customer_promise_eligible") is not False:
                raise RuntimeError("The live shadow API response violated the comparison contract.")
            candidate = body["openai_shadow_candidate"]
            if candidate.get("provider") != "openai_shadow" or candidate.get("calibrated") is not False:
                raise RuntimeError("The live OpenAI response did not remain an uncalibrated shadow candidate.")
            report.update({
                "status": "passed",
                "model": candidate.get("model_name"),
                "response_id": candidate.get("response_id"),
                "local_reference_eta_minutes": body["local_reference"]["eta_minutes"],
                "openai_shadow_eta_minutes": candidate["eta_minutes"],
                "shadow_delta_minutes": body["shadow_delta_minutes"],
                "stage_predictions_minutes": candidate["stage_predictions_minutes"],
                "outcome_validation": body["outcome_validation"],
            })
    except Exception as exc:
        report.setdefault("error_type", type(exc).__name__)
        output = Path("reports/openai_shadow_e2e.json")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        raise
    output = Path("reports/openai_shadow_e2e.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
