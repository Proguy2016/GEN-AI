"""The Phase 2 demo flow through the REST API, with the three human approval gates.

The model (FakeLLM), the inspection runner and the test runner are all replaced by
fixtures in conftest.py, so this runs in well under a second and costs no quota.
"""

from __future__ import annotations

import copy

import pytest

pytestmark = pytest.mark.api


def create_suite(api, plan_dict, question: str = "") -> dict:
    draft = copy.deepcopy(plan_dict)
    if question:
        draft["clarifying_questions"] = [question]
    api.llm.replies.append(draft)
    response = api.post("/api/suites", json={
        "inspection_id": "insp_aaaaaaaaaaaa", "name": "Login suite",
        "testing_goal": "Check login and reset",
        "requirements_text": "R1: Valid login shows a welcome message\nR2: Reset clears the form",
    })
    assert response.status_code == 200, response.text
    return response.json()


def approve_plan(api, state: dict, **extra) -> dict:
    sid = state["suite"]["suite_id"]
    number = state["plan"]["version"]["number"]
    return api.post(f"/api/suites/{sid}/plan/approve", json={"version": number, **extra})


def approved_code(api, plan_dict) -> tuple[str, dict]:
    state = create_suite(api, plan_dict)
    sid = state["suite"]["suite_id"]
    assert approve_plan(api, state).status_code == 200
    state = api.post(f"/api/suites/{sid}/code/generate").json()
    number = state["code"]["version"]["number"]
    state = api.post(f"/api/suites/{sid}/code/approve", json={"version": number}).json()
    return sid, state


def test_draft_is_grounded_and_sent_as_untrusted_data(api, plan_dict):
    state = create_suite(api, plan_dict)
    assert state["plan"]["version"]["number"] == 1
    assert state["plan"]["issues"] == []
    prompt = api.llm.sent[0][-1]["content"]
    assert "<observed_page_data>" in prompt and "<requirements>" in prompt
    telemetry = api.get("/api/telemetry").json()
    assert telemetry["calls"][0]["telemetry"]["purpose"] == "test_design"


def test_gate1_open_questions_must_be_answered_or_acknowledged(api, plan_dict):
    state = create_suite(api, plan_dict, question="Which alert text appears for empty fields?")
    assert approve_plan(api, state).status_code == 409
    assert approve_plan(api, state, acknowledge_open_questions=True).status_code == 200


def test_gate1_answering_questions_creates_a_revised_version(api, plan_dict):
    state = create_suite(api, plan_dict, question="Which alert text appears?")
    sid = state["suite"]["suite_id"]
    api.llm.replies.append(plan_dict)  # revised plan without open questions
    state = api.post(f"/api/suites/{sid}/plan/revise",
                     json={"answers": {"Which alert text appears?": "Please fill in both fields"}}).json()
    assert state["plan"]["version"]["number"] == 2
    assert state["plan"]["version"]["source"] == "revision"
    assert "Please fill in both fields" in api.llm.sent[-1][-1]["content"]
    assert approve_plan(api, state).status_code == 200


def test_gate1_rejects_a_plan_with_errors(api, plan_dict):
    bad = copy.deepcopy(plan_dict)
    bad["cases"][0]["steps"][0]["element_id"] = "el_999"
    state = create_suite(api, bad)
    assert approve_plan(api, state).status_code == 409


def test_code_needs_approved_plan_and_run_needs_approved_code(api, plan_dict):
    state = create_suite(api, plan_dict)
    sid = state["suite"]["suite_id"]
    assert api.post(f"/api/suites/{sid}/code/generate").status_code == 409
    approve_plan(api, state)
    api.post(f"/api/suites/{sid}/code/generate")
    assert api.post(f"/api/suites/{sid}/runs", json={}).status_code == 409
    assert api.run_calls == []  # nothing was executed


def test_gate2_rejects_edited_code_that_fails_validation(api, plan_dict):
    sid, state = approved_code(api, plan_dict)
    files = dict(state["code"]["files"])
    test_path = next(p for p in files if p.startswith("tests/"))
    files[test_path] += "\nimport subprocess\n"
    state = api.put(f"/api/suites/{sid}/code", json={"files": files}).json()
    assert state["code"]["validation"]["ok"] is False
    number = state["code"]["version"]["number"]
    assert api.post(f"/api/suites/{sid}/code/approve", json={"version": number}).status_code == 409


def test_run_records_results_per_case(api, plan_dict):
    sid, _ = approved_code(api, plan_dict)
    api.run_outcomes["test_tc2_reset_clears_username"] = "failed"
    state = api.post(f"/api/suites/{sid}/runs", json={}).json()
    run = state["runs"][0]
    assert run["status"] == "failed"
    assert {r["case_id"]: r["outcome"] for r in run["results"]} == {"TC1": "passed", "TC2": "failed"}
    assert api.run_calls[0]["hosts"] and "127.0.0.1" in api.run_calls[0]["hosts"]


def test_run_with_a_skipped_test_is_incomplete_not_passed(api, plan_dict):
    sid, _ = approved_code(api, plan_dict)
    api.run_outcomes["test_tc2_reset_clears_username"] = "skipped"
    run = api.post(f"/api/suites/{sid}/runs", json={}).json()["runs"][0]
    assert run["status"] == "incomplete"

    api.run_outcomes["test_tc1_valid_login_shows_welcome"] = "skipped"
    run = api.post(f"/api/suites/{sid}/runs", json={}).json()["runs"][0]
    assert run["status"] == "incomplete"  # every test skipped: still not a pass


def test_rescan_repair_and_rerun_affected_cases(api, plan_dict):
    sid, _ = approved_code(api, plan_dict)
    state = api.post(f"/api/suites/{sid}/rescan", json={"url": ""}).json()
    report = state["reports"][0]
    statuses = {c["old_element_id"]: c["status"] for c in report["changes"]}
    assert statuses == {"el_001": "unchanged", "el_002": "unchanged", "el_003": "changed", "el_004": "ambiguous"}

    # Gate 3: the ambiguous Reset button needs the tester's choice.
    url = f"/api/suites/{sid}/repairs/{report['report_id']}/apply"
    assert api.post(url, json={"decisions": {}}).status_code == 400
    state = api.post(url, json={"decisions": {"el_004": "el_005"}}).json()
    assert state["affected_cases"] == ["TC1", "TC2"]
    assert state["plan"]["version"]["source"] == "repair"
    assert state["code"]["validation"]["ok"] is True
    assert api.post(url, json={"decisions": {"el_004": "el_005"}}).status_code == 409  # only once

    # Repaired code is a new version: it must be approved before it runs.
    number = state["code"]["version"]["number"]
    api.post(f"/api/suites/{sid}/code/approve", json={"version": number})
    state = api.post(f"/api/suites/{sid}/runs", json={"case_ids": ["TC1"]}).json()
    assert api.run_calls[-1]["selected"] == ["test_tc1_valid_login_shows_welcome"]
    assert state["runs"][0]["status"] == "passed"


def test_versions_diff_and_restore(api, plan_dict):
    state = create_suite(api, plan_dict)
    sid = state["suite"]["suite_id"]
    edited = copy.deepcopy(plan_dict)
    edited["cases"][0]["title"] = "Valid login greets the user"
    api.put(f"/api/suites/{sid}/plan", json={"plan": edited})

    diff = api.get(f"/api/suites/{sid}/versions/plan/diff", params={"old": 1, "new": 2}).json()["diff"]
    assert "-" in diff and "Valid login greets the user" in diff

    state = api.post(f"/api/suites/{sid}/versions/plan/1/restore").json()
    assert state["plan"]["version"]["number"] == 3
    assert state["plan"]["version"]["source"] == "restore"
    assert state["plan"]["version"]["approved_at"] is None  # restored copies go through Gate 1 again
    assert state["plan"]["plan"]["cases"][0]["title"] == "Valid login shows welcome"


@pytest.mark.parametrize("bad_id", ["../secret", "suite_XYZ", "suite_123"])
def test_suite_ids_are_validated(api, bad_id):
    assert api.get(f"/api/suites/{bad_id}").status_code in (400, 404)
