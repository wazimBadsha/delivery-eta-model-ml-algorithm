"""Fail-fast loading of runtime secrets from environment or mounted secret files."""
from __future__ import annotations
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

class RuntimeConfigurationError(ValueError):
    """Raised when required runtime configuration is incomplete or unsafe."""

def _secret_value(name: str, source: Mapping[str, str]) -> str | None:
    direct = (source.get(name) or "").strip()
    file_name = (source.get(f"{name}_FILE") or "").strip()
    if direct and file_name:
        raise RuntimeConfigurationError(f"Configure only one of {name} or {name}_FILE.")
    if file_name:
        path = Path(file_name)
        try:
            metadata = path.stat()
            if not stat.S_ISREG(metadata.st_mode):
                raise RuntimeConfigurationError(f"{name}_FILE must reference a regular file.")
            if metadata.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
                raise RuntimeConfigurationError(f"{name}_FILE permissions must be 0600 or stricter.")
            value = path.read_text(encoding="utf-8").strip()
        except OSError:
            raise RuntimeConfigurationError(f"{name}_FILE could not be read.") from None
        if not value:
            raise RuntimeConfigurationError(f"{name}_FILE is empty.")
        return value
    return direct or None

def _flag(name: str, source: Mapping[str, str]) -> bool:
    value = (source.get(name) or "false").strip().lower()
    if value in {"1", "true", "yes"}:
        return True
    if value in {"", "0", "false", "no"}:
        return False
    raise RuntimeConfigurationError(f"{name} must be a boolean value.")

@dataclass(frozen=True)
class RuntimeSettings:
    """Runtime configuration; repr deliberately excludes all secret material."""
    mongodb_uri: str | None = field(default=None, repr=False)
    database: str = "delivery_eta"
    ingestion_token: str | None = field(default=None, repr=False)
    model_bundle_path: str | None = None
    require_database: bool = False
    openai_api_key: str | None = field(default=None, repr=False)
    shadow_token: str | None = field(default=None, repr=False)
    openai_model: str | None = None
    openai_shadow_enabled: bool = False
    openai_data_approved: bool = False
    openai_feature_allowlist: tuple[str, ...] = ()

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "RuntimeSettings":
        source = os.environ if environ is None else environ
        uri = _secret_value("MONGODB_URI", source)
        ingestion_token = _secret_value("DELIVERY_ETA_INGESTION_TOKEN", source)
        database = (source.get("MONGODB_DATABASE") or "delivery_eta").strip()
        if not database or len(database) > 63 or any(c in database for c in ".$/\\"):
            raise RuntimeConfigurationError("MONGODB_DATABASE is invalid.")
        require_database = _flag("DELIVERY_ETA_REQUIRE_MONGODB", source)
        if require_database and not uri:
            raise RuntimeConfigurationError("MONGODB_URI is required in this environment.")
        if uri and not uri.startswith(("mongodb://", "mongodb+srv://")):
            raise RuntimeConfigurationError("MONGODB_URI must be a MongoDB connection URI.")
        if ingestion_token and len(ingestion_token) < 32:
            raise RuntimeConfigurationError("DELIVERY_ETA_INGESTION_TOKEN must contain at least 32 characters.")
        if require_database and not ingestion_token:
            raise RuntimeConfigurationError("DELIVERY_ETA_INGESTION_TOKEN is required in this environment.")
        model_bundle = (source.get("DELIVERY_ETA_MODEL_BUNDLE_PATH") or "").strip() or None
        openai_key = _secret_value("OPENAI_API_KEY", source)
        shadow_token = _secret_value("DELIVERY_ETA_SHADOW_TOKEN", source)
        openai_model = (source.get("DELIVERY_ETA_OPENAI_MODEL") or "").strip() or None
        shadow_enabled = _flag("DELIVERY_ETA_OPENAI_SHADOW_ENABLED", source)
        data_approved = _flag("DELIVERY_ETA_OPENAI_DATA_APPROVED", source)
        allowlist = tuple(dict.fromkeys(item.strip() for item in (source.get("DELIVERY_ETA_OPENAI_FEATURE_ALLOWLIST") or "").split(",") if item.strip()))
        if shadow_enabled:
            if not openai_key:
                raise RuntimeConfigurationError("OPENAI_API_KEY or OPENAI_API_KEY_FILE is required for OpenAI shadow mode.")
            if not shadow_token or len(shadow_token) < 32:
                raise RuntimeConfigurationError("DELIVERY_ETA_SHADOW_TOKEN or DELIVERY_ETA_SHADOW_TOKEN_FILE with at least 32 characters is required.")
            if not openai_model or len(openai_model) > 128 or any(c.isspace() for c in openai_model):
                raise RuntimeConfigurationError("DELIVERY_ETA_OPENAI_MODEL must contain a valid model identifier.")
            if not data_approved:
                raise RuntimeConfigurationError("DELIVERY_ETA_OPENAI_DATA_APPROVED=true is required before external inference.")
            if not allowlist:
                raise RuntimeConfigurationError("DELIVERY_ETA_OPENAI_FEATURE_ALLOWLIST must approve external features.")
            for feature in allowlist:
                if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", feature)
                    or any(term in feature.lower() for term in ("address", "latitude", "longitude", "phone", "email", "customer", "courier", "gps", "location", "token", "secret", "name", "coord"))
                    or feature.lower().endswith("_id")):
                    raise RuntimeConfigurationError("The OpenAI feature allowlist contains an invalid or sensitive feature name.")
        return cls(
            mongodb_uri=uri, database=database, ingestion_token=ingestion_token,
            model_bundle_path=model_bundle, require_database=require_database,
            openai_api_key=openai_key, shadow_token=shadow_token, openai_model=openai_model,
            openai_shadow_enabled=shadow_enabled, openai_data_approved=data_approved,
            openai_feature_allowlist=allowlist,
        )
