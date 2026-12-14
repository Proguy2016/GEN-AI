"""Pydantic data models shared by the API routes, storage, runner and model client.

Phase 1 models (inspection, analysis, telemetry) come first; Phase 2 workflow models
(suites, versions, test runs, maintenance) follow further down.
"""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class CandidateLocator(BaseModel):
    """A Playwright locator candidate verified live against the inspected DOM."""

    strategy: str
    expression: str
    match_count: int = Field(ge=0)
    is_unique: bool


class BoundingBox(BaseModel):
    """Document-relative bounding box (in CSS pixels) matching the captured screenshot."""

    x: float
    y: float
    width: float
    height: float


class ObservedElement(BaseModel):
    """A single interactive DOM element extracted deterministically by Playwright."""

    element_id: str
    tag: str
    role: str = ""
    input_type: str = ""
    visible_text: str = ""
    accessible_label: str = ""
    placeholder: str = ""
    element_name: str = ""
    html_id: str = ""
    data_testid: str = ""
    href: str = ""
    required: bool = False
    disabled: bool = False
    visible: bool = True
    bbox: BoundingBox | None = None
    recommended_locator: CandidateLocator | None = None
    candidate_locators: list[CandidateLocator] = Field(default_factory=list)


class InspectionRequest(BaseModel):
    """User request to inspect a webpage inside the isolated browser runner."""

    url: str = Field(..., min_length=1, description="Target http:// or https:// URL")
    scope_selector: str = Field(
        default="",
        description="Optional CSS selector to narrow inspection scope (e.g. 'form', '#login')",
    )
    visible_only: bool = Field(
        default=True,
        description="If true, include only visible interactive elements",
    )


class InspectionSummary(BaseModel):
    """Lightweight metadata for listing saved inspections."""

    inspection_id: str
    source_url: str
    final_url: str
    page_title: str
    scope_selector: str
    visible_only: bool
    element_count: int
    browser_duration_ms: int
    created_at: str


class InspectionRecord(BaseModel):
    """Full structured inspection snapshot linked to its source page."""

    inspection_id: str
    source_url: str
    final_url: str
    page_title: str
    scope_selector: str = ""
    visible_only: bool = True
    created_at: str
    browser_duration_ms: int
    screenshot_width: int = 0
    screenshot_height: int = 0
    screenshot_relpath: str = ""
    total_matched_elements: int = 0
    elements: list[ObservedElement] = Field(default_factory=list)


class AnalyzeRequest(BaseModel):
    """Human-in-the-loop request to analyze selected observed elements with Gemini."""

    inspection_id: str = Field(..., min_length=1)
    selected_element_ids: list[str] = Field(
        ..., min_length=1, description="Observed element IDs chosen by the tester"
    )
    testing_goal: str = Field(
        ..., min_length=1, description="Tester's stated testing goal or focus"
    )
    notes: str = Field(
        default="",
        description="Optional extra requirements or expected behavior clarified by the tester",
    )
    force_fresh: bool = Field(
        default=False,
        description="If true, bypass cached identical analysis and call Gemini fresh",
    )


class GroundedObservation(BaseModel):
    """One factual observation explicitly linked to an observed element_id."""

    element_id: str
    detail: str
    locator_hint: str = ""


class SuggestedAction(BaseModel):
    """One suggested next inspection or test step grounded in observed elements."""

    title: str
    rationale: str
    element_ids: list[str] = Field(default_factory=list)


class GroundedAnalysis(BaseModel):
    """Structured JSON returned by Gemini separating facts from assumptions."""

    summary: str
    observations: list[GroundedObservation] = Field(default_factory=list)
    assumptions_and_unknowns: list[str] = Field(default_factory=list)
    clarifying_questions: list[str] = Field(default_factory=list)
    suggested_next_actions: list[SuggestedAction] = Field(default_factory=list)


class LLMCallTelemetry(BaseModel):
    """Feasibility & visibility telemetry recorded per Gemini call."""

    call_id: str
    purpose: str = "analysis"  # analysis | test_design | test_revision
    inspection_id: str
    source_url: str
    created_at: str
    configured_model: str
    model_version: str
    prompt_tokens: int
    output_tokens: int
    total_tokens: int
    token_source: Literal["provider", "estimated"]
    model_response_ms: int
    browser_duration_ms: int
    is_reused: bool
    unverified_element_ids: list[str] = Field(default_factory=list)


class LatencyAverages(BaseModel):
    """Session-wide and per-page average model response times (fresh calls only)."""

    session_fresh_calls: int
    session_total_calls: int
    session_avg_model_ms: float | None = None
    page_fresh_calls: int
    page_total_calls: int
    page_avg_model_ms: float | None = None


class AnalyzeResponse(BaseModel):
    """Combined API response returned to the web UI after Gemini analysis."""

    analysis: GroundedAnalysis
    telemetry: LLMCallTelemetry
    averages: LatencyAverages


# ---------------------------------------------------------------------------
# Phase 2: test suites, versioned artifacts, test runs and maintenance
# ---------------------------------------------------------------------------


class Suite(BaseModel):
    """A group of test cases for one inspected page, plus the tester's requirements."""

    suite_id: str
    name: str
    source_url: str
    baseline_inspection_id: str  # inspection the current plan is grounded in
    testing_goal: str
    requirements_text: str
    created_at: str


class ArtifactVersion(BaseModel):
    """One stored version of a test plan ("plan") or of the generated code ("code").

    content is JSON text: a TestPlan for plans, {"files": {path: source}} for code.
    Versions are never edited in place; every change (model draft, tester edit, repair,
    restore) appends a new version, so the history stays auditable.
    """

    version_id: str
    suite_id: str
    kind: Literal["plan", "code"]
    number: int
    content: str
    source: str  # model | revision | tester-edit | generated | repair | restore
    note: str = ""
    inspection_id: str
    based_on: int | None = None  # for code: the plan version it was generated from
    approved_at: str | None = None
    created_at: str


class TestResult(BaseModel):
    __test__ = False  # not a pytest test class

    test_name: str
    case_id: str
    outcome: Literal["passed", "failed", "error", "skipped"]
    duration_ms: int
    failure_message: str = ""
    failure_details: str = ""
    screenshot: str = ""  # file name inside the run folder


class TestRunRecord(BaseModel):
    __test__ = False

    run_id: str
    suite_id: str
    code_version: int
    plan_version: int
    selected_cases: list[str]
    # incomplete: nothing failed, but at least one selected test was skipped or none passed
    status: Literal["passed", "failed", "error", "incomplete"]
    test_duration_ms: int  # browser/test execution time, kept apart from model time
    created_at: str
    results: list[TestResult] = Field(default_factory=list)
    runner_output: str = ""


class AttributeChange(BaseModel):
    field: str
    old: str
    new: str


class MatchCandidate(BaseModel):
    element_id: str
    score: float
    summary: str
    changes: list[AttributeChange] = Field(default_factory=list)
    locator: CandidateLocator | None = None


class ElementChange(BaseModel):
    """What happened to one element that the approved plan depends on."""

    old_element_id: str
    old_summary: str
    old_locator: str
    status: Literal["unchanged", "changed", "ambiguous", "removed"]
    explanation: str
    proposed_element_id: str = ""
    candidates: list[MatchCandidate] = Field(default_factory=list)
    affected_cases: list[str] = Field(default_factory=list)


class MaintenanceReport(BaseModel):
    report_id: str
    suite_id: str
    old_inspection_id: str
    new_inspection_id: str
    plan_version: int
    created_at: str
    changes: list[ElementChange] = Field(default_factory=list)
    new_elements: list[str] = Field(default_factory=list)  # observed now, not used by the plan
    applied_at: str | None = None
