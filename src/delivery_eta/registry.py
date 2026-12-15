"""File-backed model registry with checksum lineage, promotion and rollback."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


class RegistryError(ValueError):
    pass


class FileModelRegistry:
    """Small single-host registry; use transactional storage for multi-replica deployments."""

    _PROMOTION_REQUIREMENTS = {
        "data_classification": "operator_approved",
        "promotion_eligible": True,
        "snapshot_verified": True,
        "calibration_verified": True,
        "operational_signoff": True,
    }

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"registry_version": "1.0", "models": {}, "production": None, "history": []}
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raise RegistryError("model registry metadata is unreadable.") from None
        if value.get("registry_version") != "1.0":
            raise RegistryError("unsupported model registry version.")
        if not isinstance(value.get("models"), dict) or not isinstance(value.get("history"), list):
            raise RegistryError("model registry structure is invalid.")
        return value

    def _save(self, value: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".registry-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(value, handle, sort_keys=True, separators=(",", ":"), allow_nan=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def register(
        self,
        version: str,
        artifact_path: str | Path,
        snapshot_sha256: str,
        metrics: dict[str, Any],
    ) -> dict[str, Any]:
        if not version or len(version) > 64:
            raise RegistryError("model version is invalid.")
        if (len(snapshot_sha256) != 64
                or any(character not in "0123456789abcdef" for character in snapshot_sha256)):
            raise RegistryError("snapshot lineage must be a lowercase SHA-256 digest.")
        if not isinstance(metrics, dict):
            raise RegistryError("model metrics and release evidence must be an object.")
        try:
            json.dumps(metrics, allow_nan=False)
        except (TypeError, ValueError):
            raise RegistryError("model metrics contain unsupported or non-finite values.") from None
        artifact = Path(artifact_path)
        if not artifact.is_file():
            raise RegistryError("model artifact is unavailable.")
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        with self._lock:
            state = self._load()
            existing = state["models"].get(version)
            immutable_fields = {
                "artifact_path": str(artifact.resolve()),
                "artifact_sha256": digest,
                "snapshot_sha256": snapshot_sha256,
                "metrics": metrics,
            }
            if existing:
                if any(existing.get(key) != value for key, value in immutable_fields.items()):
                    raise RegistryError("model version is immutable and already registered.")
                return existing
            record = {
                "version": version,
                **immutable_fields,
                "stage": "staging",
                "registered_at": datetime.now(timezone.utc).isoformat(),
            }
            state["models"][version] = record
            self._save(state)
            return record

    @classmethod
    def _assert_promotion_eligible(cls, metrics: Mapping[str, Any]) -> None:
        missing = [
            key for key, expected in cls._PROMOTION_REQUIREMENTS.items()
            if metrics.get(key) is not expected and metrics.get(key) != expected
        ]
        if type(metrics.get("approval_reference_count")) is not int or metrics["approval_reference_count"] < 4:
            missing.append("approval_reference_count>=4")
        if missing:
            raise RegistryError(
                "model release gate is not satisfied: " + ", ".join(sorted(missing))
            )

    def promote(self, version: str) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            record = state["models"].get(version)
            if not record:
                raise RegistryError("model version is not registered.")
            if record.get("stage") not in {"staging", "retired"}:
                raise RegistryError("only a staging or retired model can be promoted.")
            metrics = record.get("metrics")
            if not isinstance(metrics, Mapping):
                raise RegistryError("model release evidence is missing.")
            self._assert_promotion_eligible(metrics)
            artifact = Path(record["artifact_path"])
            if (not artifact.is_file()
                    or hashlib.sha256(artifact.read_bytes()).hexdigest() != record["artifact_sha256"]):
                raise RegistryError("model artifact checksum verification failed.")
            previous = state.get("production")
            if previous:
                state["models"][previous]["stage"] = "retired"
            record["stage"] = "production"
            state["production"] = version
            state["history"].append({
                "action": "promote",
                "version": version,
                "previous": previous,
                "at": datetime.now(timezone.utc).isoformat(),
            })
            self._save(state)
            return record

    def rollback(self) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            current = state.get("production")
            if not current or not state["history"]:
                raise RegistryError("no production model is available to roll back.")
            last = state["history"][-1]
            previous = last.get("previous")
            if not previous or previous == current:
                raise RegistryError("no previous production model is available for rollback.")
            target = state["models"].get(previous)
            if not target:
                raise RegistryError("rollback target is no longer registered.")
            metrics = target.get("metrics")
            if not isinstance(metrics, Mapping):
                raise RegistryError("rollback release evidence is missing.")
            self._assert_promotion_eligible(metrics)
            artifact = Path(target["artifact_path"])
            if (not artifact.is_file()
                    or hashlib.sha256(artifact.read_bytes()).hexdigest() != target["artifact_sha256"]):
                raise RegistryError("rollback artifact checksum verification failed.")
            state["models"][current]["stage"] = "retired"
            target["stage"] = "production"
            state["production"] = previous
            state["history"].append({
                "action": "rollback",
                "version": previous,
                "previous": current,
                "at": datetime.now(timezone.utc).isoformat(),
            })
            self._save(state)
            return target

    def current_production(self) -> dict[str, Any] | None:
        with self._lock:
            state = self._load()
            version = state.get("production")
            return state["models"].get(version) if version else None
