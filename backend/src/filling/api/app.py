"""HTTP routes for the filling-line scheduler.

`POST /api/schedule` runs CP-SAT in a worker thread (`to_thread.run_sync`) so
the event loop stays free for health checks and validation. A bounded semaphore
prevents CPU thrashing under concurrent uploads, and a small LRU cache keyed by
the canonical week SHA-256 serves repeated inputs immediately.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections import OrderedDict
from pathlib import Path

from anyio import to_thread
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from filling.api.middleware import RequestContextMiddleware
from filling.api.schemas import (
    AssignmentInput,
    HealthResponse,
    PlanResponse,
    ValidateBody,
    ValidateResponse,
)
from filling.domain.calendar import week_from_input
from filling.domain.errors import InfeasibleError
from filling.domain.model import Week, schedule_id, to_document
from filling.solver.pipeline import PlannedWeek, plan_week
from filling.validation.validate import validate

CACHE_MAX_ENTRIES = 32


class _ScheduleCache:
    """Bounded in-memory LRU cache keyed by canonical week SHA-256."""

    def __init__(self, max_entries: int = CACHE_MAX_ENTRIES) -> None:
        self._max = max(0, max_entries)
        self._store: OrderedDict[str, PlannedWeek] = OrderedDict()

    def get(self, week_fingerprint: str) -> PlannedWeek | None:
        """The cached plan for this week, or nothing. A hit becomes the newest entry."""
        cached_plan = self._store.get(week_fingerprint)
        if cached_plan is not None:
            self._store.move_to_end(week_fingerprint)
        return cached_plan

    def put(self, week_fingerprint: str, planned_week: PlannedWeek) -> None:
        """Store the plan and drop the oldest entry past the cap. A cap of zero stores nothing."""
        if self._max == 0:
            return
        self._store[week_fingerprint] = planned_week
        self._store.move_to_end(week_fingerprint)
        while len(self._store) > self._max:
            self._store.popitem(last=False)


def sample_file() -> Path:
    """Path of the bundled sample. `FILLING_SAMPLE` replaces it, which is how tests point at a fixture."""
    configured_path = os.environ.get("FILLING_SAMPLE")
    if configured_path:
        return Path(configured_path)
    return Path(__file__).resolve().parents[4] / "examples" / "filling_only_20_product_assignment_input.json"


def create_app(
    *,
    max_concurrent_solves: int | None = None,
    acquire_timeout: float = 0.5,
    cache_size: int = CACHE_MAX_ENTRIES,
) -> FastAPI:
    """Health, sample, schedule, and validate.

    Schedule slots are limited by a semaphore. The same canonical week is served from memory,
    and the description is not part of that key.
    """
    app = FastAPI(title="Filling schedule")
    solve_permits = max(1, max_concurrent_solves or int(os.environ.get("FILLING_MAX_CONCURRENT_SOLVES", "2")))
    semaphore = asyncio.Semaphore(solve_permits)
    cache = _ScheduleCache(cache_size)

    app.add_middleware(RequestContextMiddleware)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(_request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [{"loc": list(error["loc"]), "msg": error["msg"]} for error in exc.errors()]
        return JSONResponse({"error": "invalid input", "details": details}, status_code=422)

    @app.exception_handler(InfeasibleError)
    async def infeasible(_request: Request, exc: InfeasibleError) -> JSONResponse:
        return JSONResponse({"error": str(exc)}, status_code=422)

    @app.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/api/sample", response_model=AssignmentInput)
    def sample() -> AssignmentInput:
        sample_document = json.loads(sample_file().read_text())
        if not isinstance(sample_document, dict):
            raise ValueError("sample file is not an object")
        return AssignmentInput.model_validate(sample_document)

    @app.post("/api/schedule", response_model=PlanResponse)
    async def schedule(body: AssignmentInput, request: Request, response: Response) -> PlanResponse | JSONResponse:
        week = week_from_input(body)
        fingerprint = week.fingerprint
        cached_plan = cache.get(fingerprint)
        if cached_plan is not None:
            response.headers["X-Cache"] = "HIT"
            _record_log(request, cached_plan, cache_status="HIT")
            return _response(week, cached_plan)

        try:
            await asyncio.wait_for(semaphore.acquire(), timeout=acquire_timeout)
        except TimeoutError:
            return JSONResponse(
                {"error": "solver is busy, try again shortly"},
                status_code=503,
                headers={"Retry-After": "5"},
            )
        try:
            planned_week = await to_thread.run_sync(lambda: plan_week(week))
        finally:
            semaphore.release()

        cache.put(fingerprint, planned_week)
        response.headers["X-Cache"] = "MISS"
        _record_log(request, planned_week, cache_status="MISS")
        return _response(week, planned_week)

    @app.post("/api/validate", response_model=ValidateResponse)
    def check(body: ValidateBody) -> ValidateResponse:
        week = week_from_input(body.problem)
        errors, metrics = validate(week, body.schedule)
        return ValidateResponse.model_validate({"ok": not errors, "errors": errors, "metrics": metrics})

    return app


def _response(week: Week, planned_week: PlannedWeek) -> PlanResponse:
    """The `{schedule, report}` body.

    The schedule id is a prefix of the week fingerprint, so the same file keeps the same id.
    """
    document = to_document(week, planned_week.slots, schedule_id(week))
    return PlanResponse.model_validate({"schedule": document, "report": planned_week.report})


def _record_log(request: Request, planned_week: PlannedWeek, *, cache_status: str) -> None:
    """Attach solver fields to the access log. Missing middleware state leaves that line unchanged."""
    log_fields = getattr(request.state, "log_extra", None)
    if isinstance(log_fields, dict):
        log_fields.update(
            {
                "cache": cache_status,
                "solver_status": planned_week.report["solverStatus"],
                "changeover_minutes": planned_week.report["changeoverMinutes"],
                "capacity_mode": planned_week.report["capacityMode"],
            }
        )


app = create_app()
