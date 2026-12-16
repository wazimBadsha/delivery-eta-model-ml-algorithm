"""Runtime settings validation for local and optional external model providers."""
import unittest
from delivery_eta.runtime_config import RuntimeConfigurationError, RuntimeSettings

class RuntimeSettingsOpenAITests(unittest.TestCase):
    def test_openai_shadow_is_disabled_by_default(self):
        settings = RuntimeSettings.from_env({})
        self.assertFalse(settings.openai_shadow_enabled)
        self.assertIsNone(settings.openai_api_key)
        self.assertEqual(settings.openai_feature_allowlist, ())

    def test_shadow_mode_requires_key_token_model_approval_and_allowlist(self):
        base = {
            "OPENAI_API_KEY": "sk-test-not-a-real-key",
            "DELIVERY_ETA_SHADOW_TOKEN": "s" * 32,
            "DELIVERY_ETA_OPENAI_MODEL": "configured-model",
            "DELIVERY_ETA_OPENAI_SHADOW_ENABLED": "true",
            "DELIVERY_ETA_OPENAI_DATA_APPROVED": "true",
            "DELIVERY_ETA_OPENAI_FEATURE_ALLOWLIST": "order_hour,distance_km,zone",
        }
        settings = RuntimeSettings.from_env(base)
        self.assertTrue(settings.openai_shadow_enabled)
        self.assertEqual(settings.openai_feature_allowlist, ("order_hour", "distance_km", "zone"))
        self.assertNotIn("sk-test-not-a-real-key", repr(settings))
        self.assertNotIn("s" * 32, repr(settings))

    def test_shadow_mode_fails_closed_without_external_data_approval(self):
        values = {
            "OPENAI_API_KEY": "sk-test-not-a-real-key",
            "DELIVERY_ETA_SHADOW_TOKEN": "s" * 32,
            "DELIVERY_ETA_OPENAI_MODEL": "configured-model",
            "DELIVERY_ETA_OPENAI_SHADOW_ENABLED": "true",
            "DELIVERY_ETA_OPENAI_FEATURE_ALLOWLIST": "order_hour,distance_km,zone",
        }
        with self.assertRaisesRegex(RuntimeConfigurationError, "DATA_APPROVED=true"):
            RuntimeSettings.from_env(values)

    def test_shadow_mode_rejects_sensitive_feature_allowlist_entries(self):
        values = {
            "OPENAI_API_KEY": "sk-test-not-a-real-key",
            "DELIVERY_ETA_SHADOW_TOKEN": "s" * 32,
            "DELIVERY_ETA_OPENAI_MODEL": "configured-model",
            "DELIVERY_ETA_OPENAI_SHADOW_ENABLED": "true",
            "DELIVERY_ETA_OPENAI_DATA_APPROVED": "true",
            "DELIVERY_ETA_OPENAI_FEATURE_ALLOWLIST": "order_hour,customer_id",
        }
        with self.assertRaisesRegex(RuntimeConfigurationError, "sensitive feature"):
            RuntimeSettings.from_env(values)

    def test_external_provider_requires_shadow_token(self):
        values = {
            "OPENAI_API_KEY": "sk-test-not-a-real-key",
            "DELIVERY_ETA_OPENAI_MODEL": "configured-model",
            "DELIVERY_ETA_OPENAI_SHADOW_ENABLED": "true",
            "DELIVERY_ETA_OPENAI_DATA_APPROVED": "true",
            "DELIVERY_ETA_OPENAI_FEATURE_ALLOWLIST": "order_hour,distance_km,zone",
        }
        with self.assertRaisesRegex(RuntimeConfigurationError, "SHADOW_TOKEN"):
            RuntimeSettings.from_env(values)

    def test_flags_must_be_explicit_boolean_values(self):
        with self.assertRaisesRegex(RuntimeConfigurationError, "must be a boolean"):
            RuntimeSettings.from_env({"DELIVERY_ETA_OPENAI_SHADOW_ENABLED": "sometimes"})

if __name__ == "__main__":
    unittest.main()
