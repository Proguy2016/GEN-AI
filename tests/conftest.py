"""Shared pytest fixtures (Lab 3: fixtures, monkeypatch and mocking).

- inspection_v1 / inspection_v2: stored inspections of the demo login page and its
  modified version, written by hand so unit tests need no browser.
- store:      a fresh SQLite Storage in a temporary folder for every test.
- FakeLLM:    a stand-in LLMClient that returns queued JSON replies (no network, no key).
- api:        a FastAPI TestClient whose storage, model and browser runners are replaced.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.llm import LLMClient, LLMConfig, LLMResponse
from app.schemas import BoundingBox, CandidateLocator, InspectionRecord, ObservedElement
from app.storage import Storage


def locator(expression: str, count: int = 1, strategy: str = "get_by_role") -> CandidateLocator:
    return CandidateLocator(strategy=strategy, expression=expression, match_count=count, is_unique=count == 1)


def element(eid, tag, role, label="", text="", html_id="", name="", input_type="", placeholder="",
            box=(100, 100), expression="", count=1) -> ObservedElement:
    loc = locator(expression, count) if expression else None
    return ObservedElement(
        element_id=eid, tag=tag, role=role, accessible_label=label, visible_text=text,
        html_id=html_id, element_name=name, input_type=input_type, placeholder=placeholder,
        bbox=BoundingBox(x=box[0], y=box[1], width=120, height=30),
        recommended_locator=loc, candidate_locators=[loc] if loc else [],
    )


def make_inspection(inspection_id: str, url: str, elements: list[ObservedElement]) -> InspectionRecord:
    return InspectionRecord(
        inspection_id=inspection_id, source_url=url, final_url=url,
        page_title="Practice Portal | Sign in", created_at="2026-12-01T10:00:00+00:00",
        browser_duration_ms=1500, screenshot_width=1280, screenshot_height=800,
        total_matched_elements=len(elements), elements=elements,
    )


@pytest.fixture
def inspection_v1() -> InspectionRecord:
    return make_inspection("insp_aaaaaaaaaaaa", "http://127.0.0.1:8001/v1/index.html", [
        element("el_001", "input", "textbox", label="Username", html_id="username", name="username",
                input_type="text", placeholder="Enter username", box=(450, 170),
                expression='page.get_by_role("textbox", name="Username", exact=True)'),
        element("el_002", "input", "textbox", label="Password", html_id="password", name="password",
                input_type="password", placeholder="Enter password", box=(450, 230),
                expression='page.get_by_role("textbox", name="Password", exact=True)'),
        element("el_003", "button", "button", text="Log in", html_id="login-btn", name="login", box=(450, 320),
                expression='page.get_by_role("button", name="Log in", exact=True)'),
        element("el_004", "button", "button", text="Reset", html_id="reset-btn", box=(540, 320),
                expression='page.get_by_role("button", name="Reset", exact=True)'),
    ])


@pytest.fixture
def inspection_v2() -> InspectionRecord:
    """Modified page: login button renamed, Reset duplicated top and bottom."""
    reset = 'page.get_by_role("button", name="Reset", exact=True)'
    return make_inspection("insp_bbbbbbbbbbbb", "http://127.0.0.1:8001/v2/index.html", [
        element("el_001", "button", "button", text="Reset", html_id="reset-top", box=(800, 120),
                expression=reset, count=2),
        element("el_002", "input", "textbox", label="Username", html_id="username", name="username",
                input_type="text", placeholder="Enter username", box=(450, 170),
                expression='page.get_by_role("textbox", name="Username", exact=True)'),
        element("el_003", "input", "textbox", label="Password", html_id="password", name="password",
                input_type="password", placeholder="Enter password", box=(450, 230),
                expression='page.get_by_role("textbox", name="Password", exact=True)'),
        element("el_004", "button", "button", text="Sign in", html_id="signin-btn", name="login", box=(450, 320),
                expression='page.get_by_role("button", name="Sign in", exact=True)'),
        element("el_005", "button", "button", text="Reset", html_id="reset-bottom", box=(800, 420),
                expression='page.locator("#reset-bottom")', count=1),
    ])


@pytest.fixture
def plan_dict() -> dict:
    """An approved-looking plan for the v1 page (what the model would return)."""
    return {
        "summary": "Login checks",
        "cases": [
            {"case_id": "TC1", "title": "Valid login shows welcome", "requirement_refs": ["R1"],
             "steps": [{"action": "fill", "element_id": "el_001", "value": "tester"},
                       {"action": "fill", "element_id": "el_002", "value": "secret123"},
                       {"action": "click", "element_id": "el_003", "value": ""}],
             "expectations": [{"kind": "page_text_contains", "value": "Welcome, User!", "basis": "requirement"}]},
            {"case_id": "TC2", "title": "Reset clears username", "requirement_refs": ["R2"],
             "steps": [{"action": "fill", "element_id": "el_001", "value": "abc"},
                       {"action": "click", "element_id": "el_004", "value": ""}],
             "expectations": [{"kind": "value_equals", "element_id": "el_001", "value": "", "basis": "requirement"}]},
        ],
        "assumptions": [],
        "clarifying_questions": [],
    }


@pytest.fixture
def store(tmp_path: Path):
    storage = Storage(tmp_path / "test.db")
    yield storage
    # Teardown: nothing to close (each call opens its own connection); tmp_path is removed by pytest.


class FakeLLM(LLMClient):
    """Mock model: returns the queued replies in order and remembers what it was sent."""

    def __init__(self, replies: list[dict]):
        super().__init__(LLMConfig(model_name="fake-model"))
        self.replies = list(replies)
        self.sent: list[list[dict]] = []

    def generate(self, messages):
        self.sent.append(messages)
        reply = self.replies.pop(0)
        return LLMResponse(
            text=json.dumps(reply), configured_model="fake-model", model_version="fake-model-001",
            prompt_tokens=100, output_tokens=50, total_tokens=150, token_source="provider",
            model_response_ms=321,
        )


@pytest.fixture
def api(monkeypatch, store, inspection_v1, inspection_v2, tmp_path):
    """TestClient with no real model, no real browser, and a temporary database.

    Use api.llm.replies.append(...) to queue model replies, and api.run_outcomes to choose
    what the fake test runner reports.
    """
    from fastapi.testclient import TestClient
    import app.main as main_mod

    store.save_inspection(inspection_v1)
    monkeypatch.setattr(main_mod, "storage", store)

    fake = FakeLLM([])
    monkeypatch.setattr(main_mod, "model_client", lambda _settings: fake)

    def fake_inspection(url, scope_selector, visible_only, settings):
        return inspection_v2.model_copy(update={"source_url": url, "final_url": url})

    monkeypatch.setattr(main_mod, "run_isolated_inspection", fake_inspection)

    run_calls: list[dict] = []
    outcomes: dict[str, str] = {}

    def fake_tests(run_id, files, selected_tests, allowed_hosts, settings):
        run_calls.append({"files": files, "selected": selected_tests, "hosts": allowed_hosts})
        names = selected_tests or [n for n in ("test_tc1_valid_login_shows_welcome", "test_tc2_reset_clears_username")]
        return {
            "exit_code": 0, "test_duration_ms": 2500, "runner_output": "fake",
            "results": [{"test_name": n, "outcome": outcomes.get(n, "passed"), "duration_ms": 1000,
                         "failure_message": "", "failure_details": "", "screenshot": ""} for n in names],
        }

    monkeypatch.setattr(main_mod, "run_isolated_tests", fake_tests)

    client = TestClient(main_mod.app)
    client.llm = fake
    client.run_calls = run_calls
    client.run_outcomes = outcomes
    return client
