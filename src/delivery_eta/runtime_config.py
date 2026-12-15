"""Fail-fast loading of runtime secrets from environment or mounted secret files."""
from __future__ import annotations

import os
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


@dataclass(frozen=True)
class RuntimeSettings:
    """Runtime configuration; repr deliberately excludes all secret material."""

    mongodb_uri: str | None = field(default=None, repr=False)
    database: str = "delivery_eta"
    ingestion_token: str | None = field(default=None, repr=False)
    model_bundle_path: str | None = None
    require_database: bool = False

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "RuntimeSettings":
        source = os.environ if environ is None else environ
        uri = _secret_value("MONGODB_URI", source)
        token = _secret_value("DELIVERY_ETA_INGESTION_TOKEN", source)
        database = (source.get("MONGODB_DATABASE") or "delivery_eta").strip()
        if not database or len(database) > 63 or any(c in database for c in ".$/\\"):
            raise RuntimeConfigurationError("MONGODB_DATABASE is invalid.")
        require_database = source.get("DELIVERY_ETA_REQUIRE_MONGODB", "false").lower() in {"1", "true", "yes"}
        if require_database and not uri:
            raise RuntimeConfigurationError("MONGODB_URI is required in this environment.")
        if uri and not uri.startswith(("mongodb://", "mongodb+srv://")):
            raise RuntimeConfigurationError("MONGODB_URI must be a MongoDB connection URI.")
        if token and len(token) < 32:
            raise RuntimeConfigurationError("DELIVERY_ETA_INGESTION_TOKEN must contain at least 32 characters.")
        if require_database and not token:
            raise RuntimeConfigurationError("DELIVERY_ETA_INGESTION_TOKEN is required in this environment.")
        bundle = (source.get("DELIVERY_ETA_MODEL_BUNDLE_PATH") or "").strip() or None
        return cls(uri, database, token, bundle, require_database)
