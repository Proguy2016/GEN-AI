"""FastAPI entry point for Interlock, the human-in-the-loop web testing assistant.

Routes follow the workflow, top to bottom:
  1. Inspect a page                 POST /api/inspections
  2. Ask the model about elements   POST /api/analyze                    (Phase 1)
  3. Design test cases              POST /api/suites, .../plan/...        Gate 1: approve plan
  4. Generate and review code       POST .../code/generate, PUT .../code  Gate 2: approve code
  5. Run approved tests             POST .../runs
  6. Rescan and repair              POST .../rescan, .../repairs/.../apply  Gate 3: approve repair
  7. Versions and telemetry         GET .../versions/..., /api/telemetry

Every approval gate is enforced here on the server, not only in the browser UI.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import assistant
from app.code_generator import attribute_names_in_code, generate_code, name_for_test
from app.code_validator import ValidationReport, validate_code
from app.config import PROJECT_ROOT, Settings, load_settings
from app.llm import GeminiClient, LLMClientError, LLMResponse
from app.maintenance import RepairError, apply_repairs, compare_inspections
from app.plans import TestPlan, audit_plan, case_id_slug, cases_using_elements, parse_requirements
from app.runner_bridge import RunnerExecutionError, run_isolated_inspection, run_isolated_tests
from app.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    ArtifactVersion,
    InspectionRecord,
    InspectionRequest,
    InspectionSummary,
    LLMCallTelemetry,
    MaintenanceReport,
    Suite,
    TestResult,
    TestRunRecord,
)
from app.security import SecurityValidationError, validate_inspection_id, verify_grounded_element_ids
from app.storage import Storage, new_id, utc_now
from app.versioning import code_files, diff_versions

STATIC_DIR = PROJECT_ROOT / "static"
SAFE_ID_RE = re.compile(r"^[a-z]+_[a-f0-9]{12}$")
SCREENSHOT_NAME_RE = re.compile(r"^[A-Za-z0-9_]+\.png$")

settings = load_settings()
storage = Storage(settings.db_path)
run_lock = threading.Lock()  # one visible test browser at a time

app = FastAPI(
    title="Interlock: human-in-the-loop web testing",
    description="Inspect a page, design tests with a model, review code, run, and maintain.",
    version="2.0.0",
)


class RevalidatedStaticFiles(StaticFiles):
    """Static files that the browser re-checks on every load (cheap: it sends the ETag and
    gets 304 when nothing changed), so an updated UI never runs stale JavaScript."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/static", RevalidatedStaticFiles(directory=str(STATIC_DIR)), name="static")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def check_id(value: str) -> str:
    """IDs end up in file paths and SQL parameters: allow only our own format."""
    if not SAFE_ID_RE.match(value):
        raise HTTPException(status_code=400, detail="Invalid identifier.")
    return value


def load_inspection(inspection_id: str) -> InspectionRecord:
    try:
        validate_inspection_id(inspection_id)
    except SecurityValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record = storage.get_inspection(inspection_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    return record


def load_suite(suite_id: str) -> Suite:
    suite = storage.get_suite(check_id(suite_id))
    if suite is None:
        raise HTTPException(status_code=404, detail="Suite not found.")
    return suite


def model_client(current: Settings) -> GeminiClient:
    return GeminiClient(current.llm_config(), api_key=current.gemini_api_key)


def target_hosts(current: Settings, inspection: InspectionRecord) -> list[str]:
    """Hosts the tests may visit: ALLOWED_HOSTS, or else just the inspected host."""
    if current.allowed_hosts:
        return list(current.allowed_hosts)
    host = (urlparse(inspection.final_url).hostname or "").lower()
    return [host]


def record_model_call(
    purpose: str, inspection: InspectionRecord, response: LLMResponse, request_summary: str, reply: dict
) -> LLMCallTelemetry:
    """Save tokens and timing of one fresh model call so the UI can show them."""
    telemetry = LLMCallTelemetry(
        call_id=new_id("call"),
        purpose=purpose,
        inspection_id=inspection.inspection_id,
        source_url=inspection.source_url,
        created_at=utc_now(),
        configured_model=response.configured_model,
        model_version=response.model_version,
        prompt_tokens=response.prompt_tokens,
        output_tokens=response.output_tokens,
        total_tokens=response.total_tokens,
        token_source=response.token_source,
        model_response_ms=response.model_response_ms,
        browser_duration_ms=inspection.browser_duration_ms,
        is_reused=False,
    )
    storage.save_llm_call(
        telemetry=telemetry,
        request_hash=new_id("req"),
        selected_element_ids=[],
        testing_goal=request_summary[:500],
        notes="",
        analysis=reply,
    )
    return telemetry


# ---------------------------------------------------------------------------
# 1-2. Phase 1: inspection, analysis, configuration
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/config")
def get_public_config() -> dict:
    return {
        "config": load_settings().public_config(),
        "averages": storage.get_latency_averages().model_dump(),
    }


@app.post("/api/inspections", response_model=InspectionRecord)
def create_inspection(req: InspectionRequest) -> InspectionRecord:
    try:
        record = run_isolated_inspection(
            url=req.url, scope_selector=req.scope_selector,
            visible_only=req.visible_only, settings=load_settings(),
        )
    except SecurityValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RunnerExecutionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    storage.save_inspection(record)
    return record


@app.get("/api/inspections", response_model=list[InspectionSummary])
def list_inspections() -> list[InspectionSummary]:
    return storage.list_inspections()


@app.get("/api/inspections/{inspection_id}", response_model=InspectionRecord)
def get_inspection(inspection_id: str) -> InspectionRecord:
    return load_inspection(inspection_id)


@app.get("/api/inspections/{inspection_id}/export")
def export_inspection_json(inspection_id: str) -> Response:
    record = load_inspection(inspection_id)
    return Response(
        content=json.dumps(record.model_dump(), indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{record.inspection_id}_inspection.json"'},
    )


@app.get("/api/runs/{inspection_id}/screenshot")
def get_inspection_screenshot(inspection_id: str) -> FileResponse:
    record = load_inspection(inspection_id)
    path: Path = settings.runs_dir / record.inspection_id / "screenshot.png"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Screenshot not found.")
    return FileResponse(path, media_type="image/png")


@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze_elements(req: AnalyzeRequest) -> AnalyzeResponse:
    current = load_settings()
    inspection = load_inspection(req.inspection_id)
    element_map = {el.element_id: el for el in inspection.elements}
    selected = [element_map[eid] for eid in req.selected_element_ids if eid in element_map]
    if not selected:
        raise HTTPException(status_code=400, detail="None of the selected elements exist in this inspection.")
    selected_ids = [el.element_id for el in selected]

    request_hash = storage.compute_request_hash(
        inspection_id=inspection.inspection_id, selected_element_ids=selected_ids,
        testing_goal=req.testing_goal, notes=req.notes, configured_model=current.llm_model,
    )

    # A reused result is labelled as reused and costs 0 ms of model time.
    cached = None if req.force_fresh else storage.find_cached_analysis(request_hash)
    if cached is not None:
        analysis, previous = cached
        telemetry = previous.model_copy(update={
            "call_id": new_id("call"), "created_at": utc_now(), "model_response_ms": 0,
            "browser_duration_ms": inspection.browser_duration_ms, "is_reused": True,
        })
    else:
        try:
            analysis, response = assistant.analyze_selection(
                model_client(current), inspection, selected, req.testing_goal, req.notes
            )
        except LLMClientError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        telemetry = LLMCallTelemetry(
            call_id=new_id("call"), purpose="analysis",
            inspection_id=inspection.inspection_id, source_url=inspection.source_url,
            created_at=utc_now(), configured_model=response.configured_model,
            model_version=response.model_version, prompt_tokens=response.prompt_tokens,
            output_tokens=response.output_tokens, total_tokens=response.total_tokens,
            token_source=response.token_source, model_response_ms=response.model_response_ms,
            browser_duration_ms=inspection.browser_duration_ms, is_reused=False,
            unverified_element_ids=verify_grounded_element_ids(analysis, set(selected_ids)),
        )

    storage.save_llm_call(
        telemetry=telemetry, request_hash=request_hash, selected_element_ids=selected_ids,
        testing_goal=req.testing_goal, notes=req.notes, analysis=analysis,
    )
    return AnalyzeResponse(
        analysis=analysis, telemetry=telemetry,
        averages=storage.get_latency_averages(inspection.source_url),
    )


@app.get("/api/telemetry")
def get_telemetry(source_url: str | None = None) -> dict:
    return {
        "setup": load_settings().public_config(),
        "averages": storage.get_latency_averages(source_url).model_dump(),
        "calls": storage.list_llm_calls(),
    }


@app.get("/api/telemetry/export")
def export_telemetry_json(source_url: str | None = None) -> Response:
    return Response(
        content=json.dumps(get_telemetry(source_url=source_url), indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="model_usage_timing_evidence.json"'},
    )


# ---------------------------------------------------------------------------
# 3. Collaborative test design (Gate 1: approve the plan)
# ---------------------------------------------------------------------------

class CreateSuiteRequest(BaseModel):
    inspection_id: str
    name: str = Field(..., min_length=1, max_length=120)
    testing_goal: str = Field(..., min_length=1, max_length=2000)
    requirements_text: str = Field(default="", max_length=8000)
    focus_element_ids: list[str] = Field(default_factory=list)
    tester_notes: str = Field(default="", max_length=4000)


class RevisePlanRequest(BaseModel):
    feedback: str = Field(default="", max_length=4000)
    answers: dict[str, str] = Field(default_factory=dict)
    run_id: str = ""


class EditPlanRequest(BaseModel):
    plan: TestPlan
    note: str = Field(default="", max_length=300)


class EditRequirementsRequest(BaseModel):
    requirements_text: str = Field(default="", max_length=8000)


class ApproveRequest(BaseModel):
    version: int
    acknowledge_open_questions: bool = False


def plan_of(version: ArtifactVersion) -> TestPlan:
    return TestPlan.model_validate_json(version.content)


def save_plan_version(suite: Suite, plan: TestPlan, source: str, inspection_id: str, note: str = "") -> ArtifactVersion:
    return storage.add_version(
        suite.suite_id, "plan", plan.model_dump_json(indent=2), source, inspection_id, note=note
    )


def suite_state(suite_id: str) -> dict:
    """Everything the UI needs to show one suite, with audit and validation results."""
    suite = load_suite(suite_id)
    requirements = parse_requirements(suite.requirements_text)
    state: dict = {"suite": suite.model_dump(), "requirements": requirements,
                   "plan": None, "code": None, "runs": [], "reports": []}

    plan_version = storage.get_version(suite.suite_id, "plan")
    if plan_version:
        inspection = load_inspection(plan_version.inspection_id)
        plan = plan_of(plan_version)
        state["plan"] = {
            "version": plan_version.model_dump(exclude={"content"}),
            "plan": plan.model_dump(),
            "issues": [i.model_dump() for i in audit_plan(plan, inspection, set(requirements))],
            "inspection": {"inspection_id": inspection.inspection_id, "page_title": inspection.page_title,
                           "final_url": inspection.final_url,
                           "elements": [el.model_dump() for el in inspection.elements]},
        }

    code_version = storage.get_version(suite.suite_id, "code")
    if code_version:
        inspection = load_inspection(code_version.inspection_id)
        code_plan = storage.get_version(suite.suite_id, "plan", code_version.based_on)
        state["code"] = {
            "version": code_version.model_dump(exclude={"content"}),
            "files": code_files(code_version),
            # The cases this code implements (may differ from the latest plan's cases).
            "cases": [{"case_id": c.case_id, "title": c.title}
                      for c in (plan_of(code_plan).cases if code_plan else [])],
            "validation": validate_code(
                code_files(code_version), inspection, set(target_hosts(load_settings(), inspection))
            ).model_dump(),
        }

    state["runs"] = [run.model_dump() for run in storage.list_runs(suite.suite_id)[:10]]
    state["reports"] = [r.model_dump() for r in storage.list_reports(suite.suite_id)[:3]]
    return state


@app.get("/api/suites", response_model=list[Suite])
def list_suites() -> list[Suite]:
    return storage.list_suites()


@app.post("/api/suites")
def create_suite(req: CreateSuiteRequest) -> dict:
    """Create a suite and ask the model for a first draft of test cases."""
    current = load_settings()
    inspection = load_inspection(req.inspection_id)
    requirements = parse_requirements(req.requirements_text)

    focus = [eid for eid in req.focus_element_ids if any(el.element_id == eid for el in inspection.elements)]
    notes = req.tester_notes
    if focus:
        notes += f"\nThe tester selected these elements as the focus: {', '.join(focus)}."

    try:
        plan, response = assistant.draft_test_plan(
            model_client(current), inspection, inspection.elements,
            req.testing_goal, requirements, notes,
        )
    except LLMClientError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    suite = storage.create_suite(req.name, inspection.source_url, inspection.inspection_id,
                                 req.testing_goal, req.requirements_text)
    record_model_call("test_design", inspection, response, req.testing_goal, plan.model_dump())
    save_plan_version(suite, plan, "model", inspection.inspection_id, note="First draft from the model")
    return suite_state(suite.suite_id)


@app.get("/api/suites/{suite_id}")
def get_suite_state(suite_id: str) -> dict:
    return suite_state(suite_id)


@app.put("/api/suites/{suite_id}/requirements")
def edit_requirements(suite_id: str, req: EditRequirementsRequest) -> dict:
    suite = load_suite(suite_id)
    storage.update_suite(suite.suite_id, requirements_text=req.requirements_text)
    return suite_state(suite.suite_id)


@app.post("/api/suites/{suite_id}/plan/revise")
def revise_plan(suite_id: str, req: RevisePlanRequest) -> dict:
    """Send tester feedback, answers to clarifying questions, and optional run evidence."""
    current = load_settings()
    suite = load_suite(suite_id)
    version = storage.get_version(suite.suite_id, "plan")
    if version is None:
        raise HTTPException(status_code=409, detail="There is no plan to revise yet.")
    if not req.feedback.strip() and not any(a.strip() for a in req.answers.values()):
        raise HTTPException(status_code=400, detail="Write feedback or answer at least one question.")

    run = None
    if req.run_id:
        run = storage.get_run(check_id(req.run_id))
        if run is None or run.suite_id != suite.suite_id:
            raise HTTPException(status_code=404, detail="Test run not found for this suite.")

    inspection = load_inspection(version.inspection_id)
    try:
        revised, response = assistant.revise_test_plan(
            model_client(current), inspection, inspection.elements, plan_of(version),
            parse_requirements(suite.requirements_text), req.feedback, req.answers, run,
        )
    except LLMClientError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    record_model_call("test_revision", inspection, response, req.feedback or "answers", revised.model_dump())
    save_plan_version(suite, revised, "revision", inspection.inspection_id,
                      note=f"Revised from v{version.number}: " + (req.feedback[:120] or "applied tester answers"))
    return suite_state(suite.suite_id)


@app.put("/api/suites/{suite_id}/plan")
def edit_plan(suite_id: str, req: EditPlanRequest) -> dict:
    """The tester edited cases by hand: store a new, unapproved version."""
    suite = load_suite(suite_id)
    version = storage.get_version(suite.suite_id, "plan")
    if version is None:
        raise HTTPException(status_code=409, detail="There is no plan to edit yet.")
    save_plan_version(suite, req.plan, "tester-edit", version.inspection_id,
                      note=req.note or f"Tester edit of v{version.number}")
    return suite_state(suite.suite_id)


@app.post("/api/suites/{suite_id}/plan/approve")
def approve_plan(suite_id: str, req: ApproveRequest) -> dict:
    """Gate 1. Only the latest version, only with no audit errors, and open questions
    must be answered or explicitly acknowledged by the tester."""
    suite = load_suite(suite_id)
    latest = storage.get_version(suite.suite_id, "plan")
    if latest is None or latest.number != req.version:
        raise HTTPException(status_code=409, detail="Only the latest plan version can be approved.")
    plan = plan_of(latest)
    inspection = load_inspection(latest.inspection_id)
    errors = [i for i in audit_plan(plan, inspection, set(parse_requirements(suite.requirements_text)))
              if i.severity == "error"]
    if errors:
        raise HTTPException(status_code=409, detail=f"Fix {len(errors)} plan error(s) before approving.")
    if plan.clarifying_questions and not req.acknowledge_open_questions:
        raise HTTPException(
            status_code=409,
            detail="The plan still has open clarifying questions. Answer them or confirm you accept them as they are.",
        )
    storage.approve_version(suite.suite_id, "plan", latest.number)
    return suite_state(suite.suite_id)


# ---------------------------------------------------------------------------
# 4. Code generation and review (Gate 2: approve code for execution)
# ---------------------------------------------------------------------------

class EditCodeRequest(BaseModel):
    files: dict[str, str]
    note: str = Field(default="", max_length=300)


def save_code_version(
    suite: Suite, plan_version: ArtifactVersion, source: str, note: str,
    keep_names: dict[str, str] | None = None,
) -> ArtifactVersion:
    inspection = load_inspection(plan_version.inspection_id)
    files = generate_code(plan_of(plan_version), inspection, suite.name, plan_version.number, keep_names)
    return storage.add_version(
        suite.suite_id, "code", json.dumps({"files": files}), source,
        inspection.inspection_id, note=note, based_on=plan_version.number,
    )


@app.post("/api/suites/{suite_id}/code/generate")
def generate_suite_code(suite_id: str) -> dict:
    suite = load_suite(suite_id)
    plan_version = storage.get_version(suite.suite_id, "plan")
    if plan_version is None or not plan_version.approved_at:
        raise HTTPException(status_code=409, detail="Approve the latest test plan first (Gate 1).")
    save_code_version(suite, plan_version, "generated", f"Generated from plan v{plan_version.number}")
    return suite_state(suite.suite_id)


@app.put("/api/suites/{suite_id}/code")
def edit_code(suite_id: str, req: EditCodeRequest) -> dict:
    """The tester edited the code during review: store a new, unapproved version."""
    suite = load_suite(suite_id)
    latest = storage.get_version(suite.suite_id, "code")
    if latest is None:
        raise HTTPException(status_code=409, detail="Generate code first.")
    storage.add_version(
        suite.suite_id, "code", json.dumps({"files": req.files}), "tester-edit",
        latest.inspection_id, note=req.note or f"Tester edit of v{latest.number}", based_on=latest.based_on,
    )
    return suite_state(suite.suite_id)


def validate_version(version: ArtifactVersion) -> ValidationReport:
    inspection = load_inspection(version.inspection_id)
    return validate_code(code_files(version), inspection, set(target_hosts(load_settings(), inspection)))


@app.post("/api/suites/{suite_id}/code/approve")
def approve_code(suite_id: str, req: ApproveRequest) -> dict:
    """Gate 2. The code must pass syntax, safety and locator checks."""
    suite = load_suite(suite_id)
    latest = storage.get_version(suite.suite_id, "code")
    if latest is None or latest.number != req.version:
        raise HTTPException(status_code=409, detail="Only the latest code version can be approved.")
    report = validate_version(latest)
    if not report.ok:
        raise HTTPException(status_code=409, detail="The code did not pass validation; fix it before approving.")
    storage.approve_version(suite.suite_id, "code", latest.number)
    return suite_state(suite.suite_id)


# ---------------------------------------------------------------------------
# 5. Execution of approved tests
# ---------------------------------------------------------------------------

class RunRequest(BaseModel):
    case_ids: list[str] = Field(default_factory=list)  # empty = all cases


def case_for_test(test_name: str, plan: TestPlan) -> str:
    """Map a test function back to its case: exact generated name first, then the id prefix
    (for tests a tester renamed). Exact first, so test_tc_1_... never maps to case 'TC'."""
    for case in plan.cases:
        if test_name == name_for_test(case):
            return case.case_id
    for case in plan.cases:
        if test_name.startswith(f"test_{case_id_slug(case.case_id)}_"):
            return case.case_id
    return ""


@app.post("/api/suites/{suite_id}/runs")
def run_tests(suite_id: str, req: RunRequest) -> dict:
    current = load_settings()
    suite = load_suite(suite_id)
    code_version = storage.get_version(suite.suite_id, "code")
    if code_version is None or not code_version.approved_at:
        raise HTTPException(status_code=409, detail="Approve the latest code version before running (Gate 2).")
    report = validate_version(code_version)  # re-checked right before execution
    if not report.ok:
        raise HTTPException(status_code=409, detail="The approved code no longer passes validation.")

    plan_version = storage.get_version(suite.suite_id, "plan", code_version.based_on)
    plan = plan_of(plan_version)
    known = {case.case_id for case in plan.cases}
    unknown = [cid for cid in req.case_ids if cid not in known]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown case ids: {', '.join(unknown)}")
    selected_tests = [name_for_test(c) for c in plan.cases if c.case_id in req.case_ids]

    inspection = load_inspection(code_version.inspection_id)
    run_id = new_id("run")
    if not run_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Another test run is still in progress.")
    try:
        raw = run_isolated_tests(run_id, code_files(code_version), selected_tests,
                                 target_hosts(current, inspection), current)
    except RunnerExecutionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        run_lock.release()

    results = [TestResult(**item, case_id=case_for_test(item["test_name"], plan)) for item in raw["results"]]
    if not results:
        status = "error"
    elif any(r.outcome in ("failed", "error") for r in results):
        status = "failed"
    elif all(r.outcome == "passed" for r in results):
        status = "passed"
    else:
        # Something was skipped: an approved case that did not run is not a pass.
        status = "incomplete"
    record = TestRunRecord(
        run_id=run_id, suite_id=suite.suite_id, code_version=code_version.number,
        plan_version=plan_version.number, selected_cases=req.case_ids or sorted(known),
        status=status, test_duration_ms=int(raw.get("test_duration_ms", 0)),
        created_at=utc_now(), results=results, runner_output=raw.get("runner_output", ""),
    )
    storage.save_run(record)
    return suite_state(suite.suite_id)


@app.get("/api/suites/{suite_id}/runs/{run_id}/screenshots/{name}")
def get_run_screenshot(suite_id: str, run_id: str, name: str) -> FileResponse:
    suite = load_suite(suite_id)
    run = storage.get_run(check_id(run_id))
    if run is None or run.suite_id != suite.suite_id or not SCREENSHOT_NAME_RE.match(name):
        raise HTTPException(status_code=404, detail="Screenshot not found.")
    path = settings.test_runs_dir / run.run_id / "screenshots" / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Screenshot not found.")
    return FileResponse(path, media_type="image/png")


# ---------------------------------------------------------------------------
# 6. Maintenance: rescan, compare, repair (Gate 3: approve the repair)
# ---------------------------------------------------------------------------

class RescanRequest(BaseModel):
    url: str = ""  # empty = rescan the same URL


class ApplyRepairRequest(BaseModel):
    decisions: dict[str, str] = Field(default_factory=dict)  # old element_id -> new element_id


@app.post("/api/suites/{suite_id}/rescan")
def rescan(suite_id: str, req: RescanRequest) -> dict:
    current = load_settings()
    suite = load_suite(suite_id)
    plan_version = storage.get_version(suite.suite_id, "plan")
    if plan_version is None or not plan_version.approved_at:
        raise HTTPException(status_code=409, detail="Rescans compare against an approved plan; approve one first.")
    old = load_inspection(plan_version.inspection_id)
    try:
        new = run_isolated_inspection(
            url=req.url.strip() or old.source_url, scope_selector=old.scope_selector,
            visible_only=old.visible_only, settings=current,
        )
    except SecurityValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RunnerExecutionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    storage.save_inspection(new)

    changes, new_elements = compare_inspections(plan_of(plan_version), old, new)
    report = MaintenanceReport(
        report_id=new_id("rep"), suite_id=suite.suite_id, old_inspection_id=old.inspection_id,
        new_inspection_id=new.inspection_id, plan_version=plan_version.number,
        created_at=utc_now(), changes=changes, new_elements=new_elements,
    )
    storage.save_report(report)
    return suite_state(suite.suite_id)


@app.post("/api/suites/{suite_id}/repairs/{report_id}/apply")
def apply_repair(suite_id: str, report_id: str, req: ApplyRepairRequest) -> dict:
    """Gate 3. Remaps element references to the new page, keeping steps and expected
    results identical. Produces a new plan version and new (unapproved) code."""
    suite = load_suite(suite_id)
    report = storage.get_report(check_id(report_id))
    if report is None or report.suite_id != suite.suite_id:
        raise HTTPException(status_code=404, detail="Maintenance report not found.")
    if report.applied_at:
        raise HTTPException(status_code=409, detail="This repair was already applied.")
    latest_plan = storage.get_version(suite.suite_id, "plan")
    if latest_plan is None or latest_plan.number != report.plan_version:
        raise HTTPException(status_code=409, detail="The plan changed since this rescan. Rescan again.")

    new = load_inspection(report.new_inspection_id)
    old_plan = plan_of(latest_plan)
    try:
        repaired = apply_repairs(old_plan, report.changes, req.decisions, new)
    except RepairError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Keep the page-object names of the current code, so the diff shows only locators.
    latest_code = storage.get_version(suite.suite_id, "code")
    old_names = attribute_names_in_code(code_files(latest_code)) if latest_code else {}
    new_id_for = {c.old_element_id: req.decisions.get(c.old_element_id) or c.proposed_element_id
                  for c in report.changes}
    keep_names = {new_id_for[old_id]: name for old_id, name in old_names.items() if old_id in new_id_for}

    touched = sorted(c.old_element_id for c in report.changes if c.status != "unchanged")
    plan_version = save_plan_version(
        suite, repaired, "repair", new.inspection_id,
        note=f"Approved locator repair from {report.report_id} ({', '.join(touched) or 'ids only'})",
    )
    # Intent is unchanged and the tester approved the repair, so this plan version is approved.
    plan_version = storage.approve_version(suite.suite_id, "plan", plan_version.number)
    save_code_version(suite, plan_version, "repair", f"Regenerated after repair {report.report_id}", keep_names)
    storage.update_suite(suite.suite_id, baseline_inspection_id=new.inspection_id)

    report.applied_at = utc_now()
    storage.save_report(report)
    state = suite_state(suite.suite_id)
    state["affected_cases"] = cases_using_elements(old_plan, set(touched))
    return state


# ---------------------------------------------------------------------------
# 7. Versions: list, diff, restore
# ---------------------------------------------------------------------------

def check_kind(kind: str) -> str:
    if kind not in ("plan", "code"):
        raise HTTPException(status_code=400, detail="kind must be 'plan' or 'code'.")
    return kind


@app.get("/api/suites/{suite_id}/versions/{kind}")
def list_versions(suite_id: str, kind: str) -> list[dict]:
    suite = load_suite(suite_id)
    return [v.model_dump(exclude={"content"}) for v in storage.list_versions(suite.suite_id, check_kind(kind))]


@app.get("/api/suites/{suite_id}/versions/{kind}/diff")
def diff(suite_id: str, kind: str, old: int, new: int) -> dict:
    suite = load_suite(suite_id)
    a = storage.get_version(suite.suite_id, check_kind(kind), old)
    b = storage.get_version(suite.suite_id, kind, new)
    if a is None or b is None:
        raise HTTPException(status_code=404, detail="Version not found.")
    return {"kind": kind, "old": old, "new": new, "diff": diff_versions(a, b)}


@app.post("/api/suites/{suite_id}/versions/{kind}/{number}/restore")
def restore_version(suite_id: str, kind: str, number: int) -> dict:
    """Restoring copies an old version into a NEW version (history is never rewritten).
    The copy is unapproved, so it has to pass its gate again."""
    suite = load_suite(suite_id)
    old = storage.get_version(suite.suite_id, check_kind(kind), number)
    if old is None:
        raise HTTPException(status_code=404, detail="Version not found.")
    storage.add_version(
        suite.suite_id, kind, old.content, "restore", old.inspection_id,
        note=f"Restored from v{number}", based_on=old.based_on,
    )
    if kind == "plan":
        storage.update_suite(suite.suite_id, baseline_inspection_id=old.inspection_id)
    return suite_state(suite.suite_id)
