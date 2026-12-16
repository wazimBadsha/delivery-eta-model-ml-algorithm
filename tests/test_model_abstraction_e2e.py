"""In-process API flow proving provider comparison stays isolated from local inference."""
import unittest
from fastapi.testclient import TestClient
from delivery_eta.api import app
from delivery_eta.stage_training import STAGES

class FixedEtaProvider:
    def __init__(self, provider, value):
        self.provider_name, self.value = provider, value
    def predict(self, stage_features):
        stages = {stage: float(self.value) for stage in STAGES}
        return {
            "provider": self.provider_name,
            "stage_predictions_minutes": stages,
            "eta_minutes": self.value * 4,
            "customer_promise_eligible": False,
            "calibrated": self.provider_name != "openai_shadow",
        }

class ModelAbstractionApiTests(unittest.TestCase):
    def setUp(self):
        self.previous_local = app.state.eta_predictor
        self.previous_shadow = getattr(app.state, "shadow_eta_predictor", None)
        self.previous_token = getattr(app.state, "shadow_token", None)
        app.state.eta_predictor = FixedEtaProvider("local_stage_bundle", 12)
        app.state.shadow_eta_predictor = FixedEtaProvider("openai_shadow", 15)
        app.state.shadow_token = "s" * 32
        self.client = TestClient(app)

    def tearDown(self):
        app.state.eta_predictor = self.previous_local
        app.state.shadow_eta_predictor = self.previous_shadow
        app.state.shadow_token = self.previous_token

    @staticmethod
    def payload():
        return {"stage_features": {
            stage: {"order_hour": 18, "distance_km": 4.2, "zone": "urban"}
            for stage in STAGES
        }}

    def test_compare_endpoint_requires_shadow_token(self):
        response = self.client.post("/api/v1/eta/compare", json=self.payload())
        self.assertEqual(response.status_code, 401)

    def test_compare_endpoint_runs_both_adapters_without_promoting_shadow_output(self):
        response = self.client.post(
            "/api/v1/eta/compare", json=self.payload(),
            headers={"X-Delivery-ETA-Shadow-Token": "s" * 32},
        )
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["local_reference"]["eta_minutes"], 48)
        self.assertEqual(result["openai_shadow_candidate"]["eta_minutes"], 60)
        self.assertEqual(result["shadow_delta_minutes"], 12)
        self.assertFalse(result["customer_promise_eligible"])
        self.assertEqual(result["outcome_validation"], "not_available_without_observed_delivery_labels")

    def test_standard_predict_route_remains_local_provider_only(self):
        response = self.client.post("/api/v1/eta/predict", json=self.payload())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["provider"], "local_stage_bundle")
        self.assertEqual(response.json()["eta_minutes"], 48)

    def test_compare_route_fails_with_generic_upstream_error(self):
        class BrokenProvider:
            provider_name = "openai_shadow"
            def predict(self, features):
                from delivery_eta.model_providers import ModelProviderError
                raise ModelProviderError(
                    "must not leak details",
                    provider_status_code=429,
                    provider_error_code="insufficient_quota",
                    provider_error_type="rate_limit_error",
                    provider_request_id="req_test_123",
                )
        app.state.shadow_eta_predictor = BrokenProvider()
        response = self.client.post(
            "/api/v1/eta/compare", json=self.payload(),
            headers={"X-Delivery-ETA-Shadow-Token": "s" * 32},
        )
        self.assertEqual(response.status_code, 502)
        body = response.json()["detail"]
        self.assertEqual(body["code"], "external_shadow_provider_error")
        self.assertEqual(body["provider"], "openai")
        self.assertEqual(body["provider_status_code"], 429)
        self.assertEqual(body["provider_error_code"], "insufficient_quota")
        self.assertEqual(body["provider_error_type"], "rate_limit_error")
        self.assertEqual(body["provider_request_id"], "req_test_123")
        self.assertNotIn("must not leak", response.text)
    def test_compare_rejects_excessive_feature_cardinality(self):
        payload = self.payload()
        payload["stage_features"]["O2A"] = {
            f"feature_{index}": index for index in range(513)
        }
        response = self.client.post(
            "/api/v1/eta/compare",
            json=payload,
            headers={"X-Delivery-ETA-Shadow-Token": "s" * 32},
        )
        self.assertEqual(response.status_code, 422)

    def test_compare_rejects_extreme_numeric_features_without_overflowing(self):
        payload = self.payload()
        payload["stage_features"]["O2A"]["distance_km"] = 10 ** 400
        response = self.client.post(
            "/api/v1/eta/compare",
            json=payload,
            headers={"X-Delivery-ETA-Shadow-Token": "s" * 32},
        )
        self.assertEqual(response.status_code, 422)

    def test_compare_rejects_numeric_features_outside_supported_range(self):
        payload = self.payload()
        payload["stage_features"]["O2A"]["distance_km"] = 1_000_000_001
        response = self.client.post(
            "/api/v1/eta/compare",
            json=payload,
            headers={"X-Delivery-ETA-Shadow-Token": "s" * 32},
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
