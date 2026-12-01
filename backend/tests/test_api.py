import asyncio
import copy
import json
import logging
import threading
import time
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from filling.api import app as api_module
from filling.api.app import create_app
from tests.support import EXAMPLE

client = TestClient(create_app())


def _sample() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(EXAMPLE.read_text())
    return data


def test_openapi_publishes_the_schedule_response() -> None:
    schema = client.get("/openapi.json").json()
    schemas = schema["components"]["schemas"]
    assert "PlanResponse" in schemas
    assert "ValidateResponse" in schemas
    schedule = schema["paths"]["/api/schedule"]["post"]
    assert schedule["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/PlanResponse")
    report = schemas["ScheduleReport"]["properties"]
    assert "changeoverMinutes" in report
    assert "changeover_minutes" not in report
    metrics = schemas["ValidateMetrics"]["properties"]
    assert "lineHours" in metrics
    assert "maxLineHours" in metrics
    assert "changeoverCount" in metrics
    assert "productsSplitAcrossMultipleLines" in metrics
    assert "line_hours" not in metrics
    assert "max_line_hours" not in metrics
    assert "changeovers" not in metrics
    assert "splits" not in metrics


def test_health() -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_max_concurrent_solves_reads_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MAX_CONCURRENT_SOLVES", raising=False)
    assert api_module._concurrent_solve_limit(None) == 2
    monkeypatch.setenv("MAX_CONCURRENT_SOLVES", "5")
    assert api_module._concurrent_solve_limit(None) == 5
    assert api_module._concurrent_solve_limit(1) == 1


def test_schedule_logs_one_plain_line(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="filling.api"):
        response = client.post("/api/schedule", json=_sample())
    assert response.status_code == 200
    lines = [record.message for record in caplog.records if record.name == "filling.api"]
    assert len(lines) == 1
    method, path, status, duration_ms, solver_status = lines[0].split()
    assert method == "POST"
    assert path == "/api/schedule"
    assert status == "200"
    assert duration_ms.endswith("ms")
    assert float(duration_ms.removesuffix("ms")) >= 0
    assert solver_status == response.json()["report"]["solverStatus"]


def test_sample_schedule_matches_the_assignment_keys() -> None:
    payload = _sample()
    response = client.post("/api/schedule", json=payload)
    assert response.status_code == 200
    body = response.json()
    schedule = body["schedule"]
    assert set(schedule) == {"scheduleId", "timeZone", "lines", "summary"}
    slot = next(item for line in schedule["lines"] for item in line["slots"] if item["type"] == "production")
    assert set(slot) == {"type", "start", "end", "product", "quantityUnits"}
    assert body["report"]["changeoverMinutes"] == 210
    assert body["report"]["solverStatus"] == "OPTIMAL"


def test_unknown_product_is_422() -> None:
    payload = _sample()
    payload["demand"].append({"product": "U", "quantityUnits": 10000})
    for row in payload["changeoverMatrixMinutes"].values():
        row["U"] = 30
    payload["changeoverMatrixMinutes"]["U"] = {
        product: 0 if product == "U" else 30 for product in list(payload["changeoverMatrixMinutes"]) + ["U"]
    }
    response = client.post("/api/schedule", json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "over_capacity"
    assert body["error"] == "Demand does not fit the lines that can make it."
    assert any(item["msg"] == "no line can make this product" for item in body["details"])


def test_bad_precision_names_the_field() -> None:
    payload = _sample()
    payload["planningHorizon"]["precisionMinutes"] = 5
    response = client.post("/api/schedule", json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "invalid_input"
    assert body["error"] == "The file does not match the input format."


def test_unknown_timezone_is_422() -> None:
    payload = _sample()
    payload["planningHorizon"]["timeZone"] = "Mars/Phobos"
    response = client.post("/api/schedule", json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "invalid_input"
    assert body["error"] == "The file does not match the input format."


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("start", "not-a-date"),
        ("start", "2026-08-17T07:00:00"),
        ("end", "2026-08-17T07:00:00+07:00"),
    ],
)
def test_invalid_horizon_timestamps_are_422(field: str, value: str) -> None:
    payload = _sample()
    payload["planningHorizon"][field] = value
    response = client.post("/api/schedule", json=payload)
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_input"


def test_invalid_calendar_clock_and_weekday_are_422() -> None:
    bad_clock = _sample()
    bad_clock["calendar"]["shifts"][0]["startTime"] = "25:99"
    assert client.post("/api/schedule", json=bad_clock).status_code == 422

    bad_day = _sample()
    bad_day["calendar"]["workingDays"] = ["MON"]
    assert client.post("/api/schedule", json=bad_day).status_code == 422


def test_negative_and_nonzero_diagonal_matrix_are_422() -> None:
    neg = _sample()
    neg["changeoverMatrixMinutes"]["A"]["B"] = -5
    assert client.post("/api/schedule", json=neg).status_code == 422

    diag = _sample()
    diag["changeoverMatrixMinutes"]["A"]["A"] = 15
    assert client.post("/api/schedule", json=diag).status_code == 422


def test_duplicate_lines_and_eligible_products_are_422() -> None:
    dup_line = _sample()
    dup_line["lines"].append(copy.deepcopy(dup_line["lines"][0]))
    assert client.post("/api/schedule", json=dup_line).status_code == 422

    dup_elig = _sample()
    dup_elig["lines"][0]["eligibleProducts"].append(copy.deepcopy(dup_elig["lines"][0]["eligibleProducts"][0]))
    assert client.post("/api/schedule", json=dup_elig).status_code == 422


def test_validate_flags_a_dropped_changeover() -> None:
    payload = _sample()
    schedule = client.post("/api/schedule", json=payload).json()["schedule"]
    for line in schedule["lines"]:
        line["slots"] = [slot for slot in line["slots"] if slot["type"] != "changeover"]
    response = client.post("/api/validate", json={"problem": payload, "schedule": schedule})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    metrics = body["metrics"]
    assert "lineHours" in metrics
    assert "changeoverCount" in metrics
    assert "productsSplitAcrossMultipleLines" in metrics
    assert "changeovers" not in metrics
    assert "splits" not in metrics
    assert all(hours == round(hours, 2) for hours in metrics["lineHours"].values())


def test_validate_handles_malformed_schedule_without_500() -> None:
    payload = _sample()
    malformed = {
        "scheduleId": "s-bad",
        "timeZone": payload["planningHorizon"]["timeZone"],
        "lines": [
            {
                "line": "L1",
                "slots": [
                    {
                        "type": "production",
                        "start": "not-a-timestamp",
                        "end": "2026-08-17T08:00:00+07:00",
                        "product": "A",
                        "quantityUnits": 100,
                    },
                    {
                        "type": "production",
                        "start": "2026-08-17T07:00:00+07:00",
                        "end": "2026-08-17T08:00:00+07:00",
                        "product": "A",
                        "quantityUnits": True,
                    },
                    {
                        "type": "changeover",
                        "start": "2026-08-17T08:00:00+07:00",
                        "end": "2026-08-17T08:30:00+07:00",
                        "fromProduct": "UNKNOWN",
                        "toProduct": "ALSO_UNKNOWN",
                        "durationMinutes": 30,
                    },
                ],
            }
        ],
        "summary": {},
    }
    response = client.post("/api/validate", json={"problem": payload, "schedule": malformed})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert any("invalid ISO-8601" in err for err in body["errors"])
    assert any("quantityUnits must be an integer" in err for err in body["errors"])
    assert any("unknown product pair" in err for err in body["errors"])


def test_busy_solver_returns_503_with_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    started = threading.Event()
    release = threading.Event()
    original_plan = api_module.plan_week

    def slow_plan(week: Any, **kwargs: Any) -> Any:
        started.set()
        release.wait(timeout=5.0)
        return original_plan(week, **kwargs)

    monkeypatch.setattr(api_module, "plan_week", slow_plan)
    app = create_app(max_concurrent_solves=1, acquire_timeout=0.05, cache_size=0)
    payload = _sample()

    async def exercise() -> tuple[httpx.Response, httpx.Response, httpx.Response]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
            first_task = asyncio.create_task(async_client.post("/api/schedule", json=payload))
            deadline = time.monotonic() + 2.0
            while not started.is_set() and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
            health_resp = await async_client.get("/api/health")
            busy_resp = await async_client.post("/api/schedule", json=payload)
            release.set()
            first_resp = await first_task
            return first_resp, busy_resp, health_resp

    first_resp, busy_resp, health_resp = asyncio.run(exercise())
    assert health_resp.status_code == 200
    assert busy_resp.status_code == 503
    assert busy_resp.headers["retry-after"] == "5"
    assert first_resp.status_code == 200


_INTERNAL_TERMS = ("CP-SAT", "INFEASIBLE", "stage", "heuristic", "conservative", "optimistic")


def test_monday_only_calendar_returns_plain_no_plan() -> None:
    payload = _sample()
    payload["calendar"]["workingDays"] = ["MONDAY"]
    response = client.post("/api/schedule", json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "no_plan"
    blob = response.text
    assert not any(term in blob for term in _INTERNAL_TERMS)


def test_invalid_json_body_drops_the_offset() -> None:
    response = client.post(
        "/api/schedule",
        content=b"{bad",
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "invalid_input"
    assert body["details"] == [{"loc": [], "msg": "the file is not valid JSON"}]


def test_validation_errors_strip_body_prefix_and_value_error_label() -> None:
    payload = _sample()
    payload["planningHorizon"]["timeZone"] = "Mars/Phobos"
    response = client.post("/api/schedule", json=payload)
    details = response.json()["details"]
    assert all("body" not in item["loc"] for item in details)
    assert all("Value error" not in item["msg"] for item in details)


def test_validator_failure_returns_internal_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_validate(_week: Any, _schedule: Any) -> tuple[list[str], dict[str, Any]]:
        return (["forced failure"], {})

    monkeypatch.setattr("filling.solver.pipeline.validate_schedule", broken_validate)
    safe_client = TestClient(create_app(), raise_server_exceptions=False)
    response = safe_client.post("/api/schedule", json=_sample())
    assert response.status_code == 500
    body = response.json()
    assert body == {
        "error": "Internal error. No schedule was returned.",
        "code": "internal",
    }


def test_schedule_cache_hits_on_canonical_problem_and_misses_on_change(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0
    original_plan = api_module.plan_week

    def counting_plan(week: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        return original_plan(week, **kwargs)

    monkeypatch.setattr(api_module, "plan_week", counting_plan)
    cached_client = TestClient(create_app(cache_size=4))

    first = _sample()
    r1 = cached_client.post("/api/schedule", json=first)
    assert r1.status_code == 200
    assert r1.headers["x-cache"] == "MISS"
    assert calls == 1

    # Changing only description keeps the same canonical week digest.
    cosmetic = copy.deepcopy(first)
    cosmetic["description"] = "renamed copy"
    r2 = cached_client.post("/api/schedule", json=cosmetic)
    assert r2.status_code == 200
    assert r2.headers["x-cache"] == "HIT"
    assert calls == 1

    # Changing demand produces a different digest and triggers a fresh solve.
    modified = copy.deepcopy(first)
    modified["demand"][0]["quantityUnits"] += 10
    r3 = cached_client.post("/api/schedule", json=modified)
    assert r3.status_code == 200
    assert r3.headers["x-cache"] == "MISS"
    assert calls == 2
