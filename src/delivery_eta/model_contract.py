"""Provider-neutral contracts for ETA inference adapters."""
from __future__ import annotations
from typing import Any, Mapping, Protocol

class StageRegressor(Protocol):
    """A fitted stage model that maps point-in-time features to minutes."""
    def predict(self, features: Mapping[str, Any]) -> float: ...

class EtaModelProvider(Protocol):
    """Common inference contract implemented by local and remote model adapters."""
    provider_name: str
    def predict(self, stage_features: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]: ...
