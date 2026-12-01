"""HTTP routes for the filling-line scheduler.

`POST /api/schedule` runs CP-SAT in a worker thread (`to_thread.run_sync`) so
the event loop stays free for health checks and validation. A bounded semaphore
prevents CPU thrashing under concurrent uploads, and a small LRU cache keyed by
the canonical week SHA-256 serves repeated inputs immediately.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections import OrderedDict
from pathlib import Path

from anyio import to_thread
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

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

# Same file uploaded again should not pay for another solve. 32 plans fit a session in one process.
CACHE_MAX_ENTRIES = 32

logger = logging.getLogger("filling.api")


def _format_validation_detail(error: dict[str, object]) -> dict[str, object]:
    raw_loc = error["loc"]
    loc = list(raw_loc) if isinstance(raw_loc, (list, tuple)) else [raw_loc]
    if loc and loc[0] == "body":
        loc = loc[1:]
    if error.get("type") == "json_invalid":
        return {"loc": [], "msg": "the file is not valid JSON"}
    msg = str(error["msg"])
    if msg.startswith("Value error, "):
        msg = msg.removeprefix("Value error, ")
    return {"loc": loc, "msg": msg}


def _configure_solve_log() -> None:
    """One plain line per solve. Uvicorn is started with --no-access-log, so this line is the request log."""
    if logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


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
    _configure_solve_log()
    solve_permits = _concurrent_solve_limit(max_concurrent_solves)
    semaphore = asyncio.Semaphore(solve_permits)
    cache = _ScheduleCache(cache_size)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(_request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [_format_validation_detail(error) for error in exc.errors()]
        return JSONResponse(
            {
                "error": "The file does not match the input format.",
                "code": "invalid_input",
                "details": details,
            },
            status_code=422,
        )

    @app.exception_handler(InfeasibleError)
    async def infeasible(_request: Request, exc: InfeasibleError) -> JSONResponse:
        body: dict[str, object] = {"error": str(exc), "code": exc.code}
        if exc.details:
            body["details"] = exc.details
        return JSONResponse(body, status_code=422)

    @app.exception_handler(Exception)
    async def internal_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error during schedule")
        return JSONResponse(
            {"error": "Internal error. No schedule was returned.", "code": "internal"},
            status_code=500,
        )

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
        started = time.perf_counter()
        week = week_from_input(body)
        fingerprint = week.fingerprint
        cached_plan = cache.get(fingerprint)
        if cached_plan is not None:
            response.headers["X-Cache"] = "HIT"
            _log_solve(request, 200, started, str(cached_plan.report["solverStatus"]))
            return _response(week, cached_plan)

        try:
            await asyncio.wait_for(semaphore.acquire(), timeout=acquire_timeout)
        except TimeoutError:
            _log_solve(request, 503, started, "busy")
            return JSONResponse(
                {
                    "error": "The scheduler is busy. Try again in a few seconds.",
                    "code": "busy",
                },
                status_code=503,
                headers={"Retry-After": "5"},
            )
        try:
            planned_week = await to_thread.run_sync(lambda: plan_week(week))
        except InfeasibleError:
            _log_solve(request, 422, started, "infeasible")
            raise
        finally:
            semaphore.release()

        cache.put(fingerprint, planned_week)
        response.headers["X-Cache"] = "MISS"
        _log_solve(request, 200, started, str(planned_week.report["solverStatus"]))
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


def _concurrent_solve_limit(override: int | None) -> int:
    """How many solves may run at once. `MAX_CONCURRENT_SOLVES` overrides the default of 2."""
    if override is not None:
        return max(1, override)
    # Two cores can each take a solve. Past that the handler returns 503.
    return max(1, int(os.environ.get("MAX_CONCURRENT_SOLVES", "2")))


def _log_solve(request: Request, status: int, started: float, solver_status: str) -> None:
    """method, path, status, duration, solver status. One line, not a JSON event."""
    duration_ms = (time.perf_counter() - started) * 1000
    logger.info("%s %s %s %.1fms %s", request.method, request.url.path, status, duration_ms, solver_status)


app = create_app()
