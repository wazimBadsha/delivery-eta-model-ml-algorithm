"""FastAPI showcase, operator event audit and authenticated event ingestion."""
from __future__ import annotations

import hmac
import json
import math
from contextlib import asynccontextmanager
from importlib.resources import files
from typing import Annotated, Literal, Mapping, Union

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    confloat,
    field_validator,
)

from .event_audit import EventAuditInputError, audit_operational_event_csv
from .mongodb_store import (
    EventMappingNotApprovedError,
    MongoConfigurationError,
    MongoSettings,
    MongoStoreError,
    SourceNotRegisteredError,
    create_mongo_event_store,
)
from .showcase import picked_up_preview, post_assignment_preview, pre_checkout_preview
from .runtime_config import RuntimeSettings
from .serving import EtaPredictionService
from .model_providers import ModelProviderError
from .stage_training import load_model_bundle_document

Minutes = confloat(ge=0, le=360, allow_inf_nan=False)
MAX_EVENT_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_INGESTION_BATCH_EVENTS = 500
MAX_STAGE_FEATURES = 512
MAX_ABSOLUTE_NUMERIC_FEATURE = 1_000_000_000
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
IdentifierText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)
]


class _RequestBase(BaseModel):
    """Shared request validation and strict unknown-field handling."""

    model_config = ConfigDict(extra="forbid")

    @field_validator(
        "order_to_assignment_minutes",
        "first_mile_minutes",
        "prep_time_minutes",
        "last_mile_minutes",
        "first_mile_remaining_minutes",
        "prep_remaining_minutes",
        "last_mile_remaining_minutes",
        mode="before",
        check_fields=False,
    )
    @classmethod
    def reject_boolean_durations(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("boolean values are not valid durations")
        return value


class PreCheckoutRequest(_RequestBase):
    surface: Literal["pre_checkout"]
    order_to_assignment_minutes: Minutes
    first_mile_minutes: Minutes
    prep_time_minutes: Minutes
    last_mile_minutes: Minutes


class PostAssignmentRequest(_RequestBase):
    surface: Literal["post_assignment"]
    first_mile_remaining_minutes: Minutes
    prep_remaining_minutes: Minutes
    last_mile_minutes: Minutes


class PickedUpRequest(_RequestBase):
    surface: Literal["picked_up"]
    last_mile_remaining_minutes: Minutes


EtaPreviewRequest = Annotated[
    Union[PreCheckoutRequest, PostAssignmentRequest, PickedUpRequest],
    Field(discriminator="surface"),
]


class EtaPreviewResponse(BaseModel):
    surface: str
    estimate_minutes: float
    formula: str
    parallel_path_minutes: float
    courier_wait_minutes: float
    stage_breakdown_minutes: dict[str, float]
    model_status: Literal["not_connected"] = "not_connected"
    estimate_type: Literal["illustrative_scenario"] = "illustrative_scenario"
    customer_promise_eligible: Literal[False] = False
    interpretation: str


class StagePredictionRequest(_RequestBase):
    stage_features: dict[str, dict[str, float | str]] = Field(min_length=5, max_length=5)

    @field_validator("stage_features", mode="before")
    @classmethod
    def validate_feature_payload(cls, value: object) -> object:
        if not isinstance(value, Mapping):
            return value
        for stage, features in value.items():
            if not isinstance(features, Mapping):
                raise ValueError(f"features for stage {stage} must be an object.")
            if len(features) > MAX_STAGE_FEATURES:
                raise ValueError(f"stage {stage} exceeds the {MAX_STAGE_FEATURES}-feature limit.")
            for name, feature_value in features.items():
                if not isinstance(name, str) or not name or len(name) > 64:
                    raise ValueError("feature names must be non-empty strings up to 64 characters.")
                if isinstance(feature_value, bool) or not isinstance(feature_value, (int, float, str)):
                    raise ValueError(f"feature {name} must be a scalar number or string.")
                if isinstance(feature_value, (int, float)):
                    try:
                        numeric_value = float(feature_value)
                    except (OverflowError, ValueError):
                        raise ValueError(f"feature {name} must be finite and bounded.") from None
                    if (
                        not math.isfinite(numeric_value)
                        or abs(numeric_value) > MAX_ABSOLUTE_NUMERIC_FEATURE
                    ):
                        raise ValueError(f"feature {name} must be finite and within the supported range.")
                if isinstance(feature_value, str) and len(feature_value) > 128:
                    raise ValueError(f"feature {name} exceeds the 128-character limit.")
        return value

    @field_validator("stage_features")
    @classmethod
    def require_all_stage_feature_sets(cls, value: dict[str, dict[str, float | str]]) -> dict[str, dict[str, float | str]]:
        required = {"O2A", "FM", "Prep", "WT", "LM"}
        if set(value) != required:
            raise ValueError("stage_features must contain exactly O2A, FM, Prep, WT and LM.")
        return value


class LifecycleEventRequest(_RequestBase):
    """Minimal event envelope; direct identifiers and unreviewed payloads are not accepted."""

    event_id: IdentifierText
    order_id: IdentifierText
    event_type: ShortText
    event_time: AwareDatetime
    ingested_at: AwareDatetime


class LifecycleEventBatchRequest(_RequestBase):
    source_system: ShortText
    schema_version: ShortText
    events: list[LifecycleEventRequest] = Field(
        min_length=1, max_length=MAX_INGESTION_BATCH_EVENTS
    )


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Initialize optional model/database adapters and release clients on shutdown."""
    application.state.mongo_client = None
    application.state.event_store = None
    application.state.database_status = "disabled"
    application.state.ingestion_token = None
    application.state.eta_predictor = None
    application.state.shadow_eta_predictor = None
    application.state.shadow_token = None
    application.state.openai_client = None

    runtime_settings = RuntimeSettings.from_env()
    application.state.runtime_settings = runtime_settings
    application.state.shadow_token = runtime_settings.shadow_token
    settings = MongoSettings.from_env({
        "MONGODB_URI": runtime_settings.mongodb_uri or "",
        "MONGODB_DATABASE": runtime_settings.database,
    })
    mongo_client = None
    openai_client = None

    try:
        if runtime_settings.model_bundle_path:
            bundle_metadata, models = load_model_bundle_document(runtime_settings.model_bundle_path)
            application.state.eta_predictor = EtaPredictionService(
                models,
                bundle_metadata["model_version"],
                bundle_metadata["snapshot_sha256"],
            )

        if runtime_settings.openai_shadow_enabled:
            from openai import OpenAI
            from .model_providers import OpenAIShadowEtaProvider
            openai_client = OpenAI(
                api_key=runtime_settings.openai_api_key,
                timeout=8.0,
                max_retries=0,
            )
            application.state.openai_client = openai_client
            application.state.shadow_eta_predictor = OpenAIShadowEtaProvider(
                openai_client,
                runtime_settings.openai_model or "",
                runtime_settings.openai_feature_allowlist,
            )

        if settings is not None:
            mongo_client, event_store = create_mongo_event_store(settings)
            application.state.mongo_client = mongo_client
            application.state.event_store = event_store
            application.state.database_status = "connected"
            application.state.ingestion_token = runtime_settings.ingestion_token

        yield
    finally:
        if mongo_client is not None:
            mongo_client.close()
        if openai_client is not None:
            openai_client.close()
        application.state.mongo_client = None
        application.state.event_store = None
        application.state.database_status = "disconnected" if mongo_client is not None else "disabled"
        application.state.ingestion_token = None
        application.state.eta_predictor = None
        application.state.shadow_eta_predictor = None
        application.state.shadow_token = None
        application.state.openai_client = None


app = FastAPI(
    title="Delivery ETA Showcase API",
    description=(
        "Stage-aware ETA API with a local trained-model adapter, optional OpenAI shadow candidate, "
        "read-only operational event audit and authenticated event ingestion. External shadow "
        "inference is opt-in and never eligible for customer promises."
    ),
    version="0.4.0",
    docs_url="/api/docs",
    redoc_url=None,
    lifespan=lifespan,
)
app.state.mongo_client = None
app.state.event_store = None
app.state.database_status = "disabled"
app.state.ingestion_token = None
app.state.eta_predictor = None
app.state.shadow_eta_predictor = None
app.state.shadow_token = None
app.state.openai_client = None


def _benchmark_summary() -> dict:
    content = (
        files("delivery_eta")
        .joinpath("data", "benchmark_summary.json")
        .read_text(encoding="utf-8")
    )
    return json.loads(content)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def showcase_home() -> HTMLResponse:
    html = (
        files("delivery_eta")
        .joinpath("static", "index.html")
        .read_text(encoding="utf-8")
    )
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


@app.get("/healthz")
def health() -> dict[str, str | bool]:
    return {
        "status": "ok",
        "service": "delivery-eta-showcase",
        "model_status": "loaded" if getattr(app.state, "eta_predictor", None) else "not_connected",
        "shadow_provider_status": "configured" if getattr(app.state, "shadow_eta_predictor", None) else "disabled",
        "live_data_connected": False,
        "database_status": getattr(app.state, "database_status", "disabled"),
        "event_ingestion_enabled": bool(
            getattr(app.state, "event_store", None)
            and getattr(app.state, "ingestion_token", None)
        ),
    }


@app.get("/readyz")
def readiness() -> dict[str, str | bool]:
    runtime = getattr(app.state, "runtime_settings", None)
    database_required = bool(runtime and runtime.require_database)
    database_ready = not database_required or getattr(app.state, "database_status", "disabled") == "connected"
    model_ready = getattr(app.state, "eta_predictor", None) is not None
    if not (database_ready and model_ready):
        raise HTTPException(
            status_code=503,
            detail={"status": "not_ready", "database_ready": database_ready, "model_ready": model_ready},
        )
    return {"status": "ready", "database_ready": database_ready, "model_ready": model_ready}


@app.post("/api/v1/eta/predict")
def predict_eta(payload: StagePredictionRequest, request: Request) -> dict:
    predictor = getattr(request.app.state, "eta_predictor", None)
    if predictor is None:
        raise HTTPException(status_code=503, detail="A verified five-stage model bundle is not loaded.")
    try:
        return predictor.predict(payload.stage_features)
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Stage feature values do not match the registered model contract.") from None


@app.post("/api/v1/eta/compare")
def compare_eta(
    payload: StagePredictionRequest,
    request: Request,
    shadow_token: Annotated[str | None, Header(alias="X-Delivery-ETA-Shadow-Token")] = None,
) -> dict:
    """Compare a local reference model with an opt-in external candidate in shadow mode."""
    local_predictor = getattr(request.app.state, "eta_predictor", None)
    shadow_predictor = getattr(request.app.state, "shadow_eta_predictor", None)
    expected_token = getattr(request.app.state, "shadow_token", None)
    if local_predictor is None:
        raise HTTPException(status_code=503, detail="A verified local five-stage model bundle is not loaded.")
    if shadow_predictor is None or not expected_token:
        raise HTTPException(status_code=503, detail="The optional OpenAI shadow provider is not configured.")
    if not shadow_token or not hmac.compare_digest(shadow_token.encode("utf-8"), expected_token.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Invalid shadow inference credentials.")
    try:
        local_result = local_predictor.predict(payload.stage_features)
        shadow_result = shadow_predictor.predict(payload.stage_features)
    except ModelProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail={
                "code": "external_shadow_provider_error",
                "message": "The external shadow provider did not return a valid prediction.",
                "provider": "openai",
                **exc.diagnostic_fields(),
            },
        ) from None
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Stage feature values do not match the registered model contract.") from None
    stage_delta = {
        stage: round(float(shadow_result["stage_predictions_minutes"][stage]) - float(local_result["stage_predictions_minutes"][stage]), 2)
        for stage in ("O2A", "FM", "Prep", "WT", "LM")
    }
    return {
        "comparison_mode": "shadow",
        "local_reference": local_result,
        "openai_shadow_candidate": shadow_result,
        "stage_delta_minutes": stage_delta,
        "shadow_delta_minutes": round(float(shadow_result["eta_minutes"]) - float(local_result["eta_minutes"]), 2),
        "outcome_validation": "not_available_without_observed_delivery_labels",
        "customer_promise_eligible": False,
    }




@app.get("/api/v1/benchmark")
def benchmark() -> dict:
    """Return the committed, retrospective public-dataset benchmark summary."""
    return _benchmark_summary()


@app.post("/api/v1/eta/preview", response_model=EtaPreviewResponse)
def preview_eta(payload: EtaPreviewRequest) -> dict:
    """Calculate an illustrative stage-aware ETA from explicitly supplied durations."""
    if isinstance(payload, PreCheckoutRequest):
        result = pre_checkout_preview(
            order_to_assignment_minutes=payload.order_to_assignment_minutes,
            first_mile_minutes=payload.first_mile_minutes,
            prep_time_minutes=payload.prep_time_minutes,
            last_mile_minutes=payload.last_mile_minutes,
        )
    elif isinstance(payload, PostAssignmentRequest):
        result = post_assignment_preview(
            first_mile_remaining_minutes=payload.first_mile_remaining_minutes,
            prep_remaining_minutes=payload.prep_remaining_minutes,
            last_mile_minutes=payload.last_mile_minutes,
        )
    else:
        result = picked_up_preview(
            last_mile_remaining_minutes=payload.last_mile_remaining_minutes
        )
    return {
        "surface": payload.surface,
        **result,
        "model_status": "not_connected",
        "estimate_type": "illustrative_scenario",
        "customer_promise_eligible": False,
    }


@app.post("/api/v1/events/ingest")
def ingest_event_batch(
    payload: LifecycleEventBatchRequest,
    request: Request,
    ingestion_token: Annotated[
        str | None, Header(alias="X-Delivery-ETA-Ingestion-Token")
    ] = None,
) -> dict:
    """Ingest an approved source-mapped batch; response contains aggregate counts only."""
    event_store = getattr(request.app.state, "event_store", None)
    expected_token = getattr(request.app.state, "ingestion_token", None)
    if event_store is None or not expected_token:
        raise HTTPException(
            status_code=503,
            detail="Event ingestion is not configured for this environment.",
        )
    if not ingestion_token or not hmac.compare_digest(
        ingestion_token.encode("utf-8"), expected_token.encode("utf-8")
    ):
        raise HTTPException(status_code=401, detail="Invalid ingestion credentials.")

    try:
        result = event_store.ingest_batch(
            source_system=payload.source_system,
            schema_version=payload.schema_version,
            events=[event.model_dump() for event in payload.events],
        )
    except SourceNotRegisteredError:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "source_not_registered",
                "message": "Register the source system and schema version before ingestion.",
            },
        ) from None
    except EventMappingNotApprovedError:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "event_mapping_not_approved",
                "message": "All source event types require approved canonical mappings.",
            },
        ) from None
    except MongoStoreError:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "persistence_unavailable",
                "message": "The event batch could not be persisted.",
            },
        ) from None

    if result["conflict_count"]:
        raise HTTPException(status_code=409, detail=result)
    return result


@app.post("/api/v1/events/audit")
async def audit_event_upload(request: Request) -> dict:
    """Audit a bounded raw CSV request stream and return aggregate-only diagnostics."""
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type not in {"text/csv", "application/csv"}:
        raise HTTPException(status_code=415, detail="Send the file body with Content-Type: text/csv.")

    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > MAX_EVENT_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"CSV exceeds the {MAX_EVENT_UPLOAD_BYTES // (1024 * 1024)} MB upload limit.",
            )

    if not content:
        raise HTTPException(status_code=400, detail="Uploaded CSV is empty.")
    try:
        return audit_operational_event_csv(bytes(content))
    except EventAuditInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
