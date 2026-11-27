"""Evaluation HTTP app for the v1 corpus. It is never mounted on the product app.

Routes live under ``/api/v1/eval``. A caller creates a run bound to one case, then calls the
stage route for that case. Inputs come only from the registered case; the request body accepts
no model answer, file path or URL. Results use the envelope from the 025 stage contract:
``schema_version``, ``run_id``, ``stage``, ``outcome``, ``reason_code`` and ``result``
(:class:`pipeline.contracts.StageResult`); this app adds the oracle comparison fields.

``result`` carries the measured effects and the names of the observed output fields, never the
output values: 025 keeps restored values and source text out of reports and logs.

Status codes follow :data:`pipeline.contracts.ERROR_STATUS`: 401 without the app token (checked
before the body is read), 404 for an unknown case or run, 409 when a run is called at another
stage route or a second time, 422 for a malformed body, 501 for stages compared by pytest or whose
contract is still open.
"""

import asyncio
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from evals import stages
from evals.corpus_io import compare, load_cases
from evals.report_summary import ReportCorpusMismatch, read_summary
from pipeline.contracts import (
    ERROR_STATUS,
    ErrorBody,
    ErrorCode,
    ErrorResponse,
    ReportedOutcome,
    RunCreated,
    Skipped,
    StageRequest,
    StageResult,
)

PREFIX = "/api/v1/eval"


class EvalError(Exception):
    """A contract error answered with the :data:`ERROR_STATUS` of ``kind``.

    The body carries ``kind`` as its code, or the deferred stage's own ``reason_code``.
    """

    def __init__(self, kind: ErrorCode, message: str, reason_code: str | None = None) -> None:
        super().__init__(message)
        self.status, self.code, self.message = ERROR_STATUS[kind], reason_code or kind, message


class EvalStageResult(StageResult):
    """The stage envelope plus this app's comparison against the case oracle."""

    matches_oracle: bool | None
    mismatch: str | None
    elapsed_ms: float


@dataclass
class _Run:
    case_id: str
    consumed: bool = False


def _error(exc: EvalError, **details: Any) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else None
    body = ErrorResponse(error=ErrorBody(code=exc.code, message=exc.message, details=details))
    return JSONResponse(body.model_dump(mode="json"), status_code=exc.status, headers=headers)


def create_eval_app(token: str, workdir: Path) -> FastAPI:
    """Build an app bound to one bearer token and one scratch directory for artifacts."""
    if len(token) < 16:
        raise ValueError("use a random token of at least 16 characters")
    cases = load_cases()
    runs: dict[str, _Run] = {}
    # Fixtures temporarily change process settings and use the same artifact directory.
    runner_lock = asyncio.Lock()
    expected = f"Bearer {token}".encode()

    app = FastAPI(title="pooka evaluation", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def authenticate(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Runs before routing and body parsing, so an anonymous malformed request is a 401.
        if request.url.path.startswith(PREFIX):
            supplied = request.headers.get("authorization", "").encode()
            if not secrets.compare_digest(supplied, expected):
                return _error(EvalError("UNAUTHORIZED", "A valid evaluation token is required."))
        return await call_next(request)

    router = APIRouter(prefix=PREFIX)

    @router.get("/cases")
    async def list_cases() -> dict[str, Any]:
        items = []
        for case_id, case in cases.items():
            kind, detail = stages.disposition(case)
            items.append(
                {
                    "case_id": case_id,
                    "stage": case["stage"],
                    "route": stages.ROUTES[case["stage"]],
                    "tdd_ids": case["tdd_ids"],
                    "disposition": kind,
                    "detail": detail,
                    "effects": sorted(case["effects"]),
                }
            )
        return {"schema_version": 1, "items": items, "total": len(items)}

    @router.get("/report/latest")
    async def latest_report() -> dict[str, Any]:
        try:
            return read_summary(workdir, cases)
        except FileNotFoundError as exc:
            raise EvalError("NOT_FOUND", "No evaluation report exists.", "REPORT_MISSING") from exc
        except ReportCorpusMismatch as exc:
            raise EvalError(
                "VALIDATION_ERROR",
                "The latest report belongs to another corpus.",
                "REPORT_CORPUS_MISMATCH",
            ) from exc
        except (OSError, ValueError, OverflowError, RecursionError) as exc:
            raise EvalError(
                "VALIDATION_ERROR", "The latest report is not usable.", "REPORT_INVALID"
            ) from exc

    @router.post("/cases/{case_id}/runs", status_code=201, response_model=RunCreated)
    async def create_run(case_id: str) -> Any:
        case = cases.get(case_id)
        if case is None:
            raise EvalError("NOT_FOUND", "Unknown case.")
        run_id = uuid.uuid4().hex
        runs[run_id] = _Run(case_id)
        return RunCreated(
            run_id=run_id, case_id=case_id, stage=case["stage"], route=stages.ROUTES[case["stage"]]
        )

    async def call_stage(run_id: str, route: str) -> EvalStageResult:
        run = runs.get(run_id)
        if run is None:
            raise EvalError("NOT_FOUND", "Unknown run.")
        case = cases[run.case_id]
        stage = case["stage"]
        if stages.ROUTES[stage] != route:
            raise EvalError("STAGE_MISMATCH", "This run belongs to another stage route.")
        if run.consumed:
            raise EvalError("RUN_CONSUMED", "Create a new run to repeat this case.")
        kind, detail = stages.disposition(case)
        if kind == "pytest":
            raise EvalError("PYTEST_RUNNER", f"Compared by {detail}.")
        if kind == "deferred":
            raise EvalError("DEFERRED", "This stage contract is not decided.", detail)
        run.consumed = True
        async with runner_lock:
            started = time.perf_counter()
            try:
                observation = await stages.run(case)
            except Skipped as skipped:
                return _envelope(run_id, stage, "SKIPPED", skipped.reason, None, None, started)
            observed = {
                "case_id": run.case_id,
                "output": stages.json_safe(observation.output),
                "effects": stages.json_safe(observation.effects),
            }
            stages.materialize(observation, workdir)
            mismatch = compare(case, observed, workdir)
            result = {"effects": observed["effects"], "output_fields": sorted(observed["output"])}
            return _envelope(
                run_id,
                stage,
                observation.outcome,
                observation.reason_code,
                result,
                mismatch,
                started,
            )

    def endpoint_for(route: str) -> Callable[..., Awaitable[EvalStageResult]]:
        # A factory keeps the route out of the endpoint signature, so it is not a query parameter.
        async def endpoint(run_id: str, body: StageRequest | None = None) -> EvalStageResult:
            return await call_stage(run_id, route)

        return endpoint

    for route in sorted(set(stages.ROUTES.values()) | set(stages.UNCASED_ROUTES)):
        router.add_api_route(
            "/runs/{run_id}" + route,
            endpoint_for(route),
            methods=["POST"],
            response_model=EvalStageResult,
            name="eval" + route.replace("/", "_"),
        )
    app.include_router(router)

    @app.exception_handler(EvalError)
    async def eval_error(_: Request, exc: EvalError) -> JSONResponse:
        return _error(exc)

    @app.exception_handler(RequestValidationError)
    async def invalid_body(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Only the request part and the error kind. Submitted keys and values are not echoed.
        errors = sorted({(str(e["loc"][0]), e["type"]) for e in exc.errors() if e.get("loc")})
        return _error(
            EvalError("VALIDATION_ERROR", "Invalid request."),
            errors=[{"in": where, "type": kind} for where, kind in errors],
        )

    return app


def _envelope(
    run_id: str,
    stage: str,
    outcome: ReportedOutcome,
    reason_code: str | None,
    result: dict[str, Any] | None,
    mismatch: str | None,
    started: float,
) -> EvalStageResult:
    # Built through the contract model, so a runner's malformed result fails here, not downstream.
    return EvalStageResult(
        run_id=run_id,
        stage=stage,
        outcome=outcome,
        reason_code=reason_code,
        result=result,
        matches_oracle=None if result is None else mismatch is None,
        mismatch=mismatch,
        elapsed_ms=round(1000 * (time.perf_counter() - started), 2),
    )
