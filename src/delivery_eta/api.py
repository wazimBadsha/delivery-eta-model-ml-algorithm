"""Read-only showcase API for stage-aware ETA scenarios and event audits."""
from __future__ import annotations

import json
from importlib.resources import files
from typing import Annotated, Literal, Union

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, confloat, field_validator

from .event_audit import EventAuditInputError, audit_operational_event_csv
from .showcase import picked_up_preview, post_assignment_preview, pre_checkout_preview

Minutes = confloat(ge=0, le=360, allow_inf_nan=False)
MAX_EVENT_UPLOAD_BYTES = 5 * 1024 * 1024


class _RequestBase(BaseModel):
    """Shared request validation and strict unknown-field handling."""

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

    class Config:
        extra = "forbid"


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


app = FastAPI(
    title="Delivery ETA Showcase API",
    description=(
        "A transparent stage-composition demo and read-only operational event audit. "
        "The API does not load a trained model or connect to live order, courier, restaurant, "
        "GPS, dispatch, or routing systems."
    ),
    version="0.3.0",
    docs_url="/api/docs",
    redoc_url=None,
)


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
        "model_status": "not_connected",
        "live_data_connected": False,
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
