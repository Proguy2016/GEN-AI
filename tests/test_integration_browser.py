"""End-to-end check with the REAL isolated runners against the local demo site.

Slower (it opens Chromium several times), so it is skipped by default.
Run it on purpose with:   python -m pytest -m browser
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
import uuid
from dataclasses import replace
from pathlib import Path

import pytest

from app.code_generator import generate_code
from app.code_validator import validate_code
from app.config import load_settings
from app.maintenance import apply_repairs, compare_inspections
from app.plans import TestPlan, audit_plan, parse_requirements
from app.runner_bridge import run_isolated_inspection, run_isolated_tests

pytestmark = pytest.mark.browser

DEMO_SITE = Path(__file__).resolve().parent.parent / "demo_site"
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"


@pytest.fixture(scope="module")
def demo_server():
    """Serve demo_site/ for the tests in this file, then stop it (setup / yield / teardown)."""
    server = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(PORT), "--bind", "127.0.0.1", "--directory", str(DEMO_SITE)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(50):
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", PORT)) == 0:
                break
        time.sleep(0.1)
    yield BASE
    server.terminate()
    server.wait(timeout=10)


@pytest.fixture(scope="module")
def settings():
    # Headless-speed settings for the automated check; the app itself runs headed and slowed.
    return replace(load_settings(), allowed_hosts=("127.0.0.1",), browser_hold_ms=0, test_slowmo_ms=0)


def build_plan(inspection) -> TestPlan:
    ids = {el.html_id: el.element_id for el in inspection.elements}
    return TestPlan.model_validate({
        "summary": "Demo login checks",
        "cases": [
            {"case_id": "TC1", "title": "Valid login shows welcome", "requirement_refs": ["R1"],
             "steps": [{"action": "fill", "element_id": ids["username"], "value": "tester"},
                       {"action": "fill", "element_id": ids["password"], "value": "secret123"},
                       {"action": "click", "element_id": ids["login-btn"]}],
             "expectations": [{"kind": "page_text_contains", "value": "Welcome, User!", "basis": "requirement"}]},
            {"case_id": "TC2", "title": "Empty fields alert", "requirement_refs": ["R2"],
             "steps": [{"action": "click", "element_id": ids["login-btn"]}],
             "expectations": [{"kind": "dialog_contains", "value": "Please fill in both fields",
                               "basis": "requirement"}]},
            {"case_id": "TC3", "title": "Reset clears username", "requirement_refs": ["R3"],
             "steps": [{"action": "fill", "element_id": ids["username"], "value": "abc"},
                       {"action": "click", "element_id": ids["reset-btn"]}],
             "expectations": [{"kind": "value_equals", "element_id": ids["username"], "value": "",
                               "basis": "requirement"}]},
        ],
    })


def test_generate_run_rescan_repair_rerun(demo_server, settings):
    v1 = run_isolated_inspection(f"{demo_server}/v1/index.html", "", True, settings)
    plan = build_plan(v1)
    requirements = parse_requirements("Valid login greets\nEmpty fields alert\nReset clears")
    assert audit_plan(plan, v1, set(requirements)) == []

    files = generate_code(plan, v1, "Demo login", 1)
    assert validate_code(files, v1, {"127.0.0.1"}).ok
    first = run_isolated_tests(f"run_{uuid.uuid4().hex[:12]}", files, [], ["127.0.0.1"], settings)
    assert [r["outcome"] for r in first["results"]] == ["passed"] * 3
    assert all(r["screenshot"] for r in first["results"])

    # The page changes: login button renamed, Reset button duplicated.
    v2 = run_isolated_inspection(f"{demo_server}/v2/index.html", "", True, settings)
    changes, _ = compare_inspections(plan, v1, v2)
    status = {c.old_element_id: c.status for c in changes}
    login_id = next(el.element_id for el in v1.elements if el.html_id == "login-btn")
    reset_id = next(el.element_id for el in v1.elements if el.html_id == "reset-btn")
    assert status[login_id] == "changed"
    assert status[reset_id] == "ambiguous"

    # The tester picks the bottom Reset button; everything else is the proposed repair.
    bottom = next(el.element_id for el in v2.elements if el.html_id == "reset-bottom")
    repaired = apply_repairs(plan, changes, {reset_id: bottom}, v2)
    new_files = generate_code(repaired, v2, "Demo login", 2)
    assert validate_code(new_files, v2, {"127.0.0.1"}).ok

    rerun = run_isolated_tests(f"run_{uuid.uuid4().hex[:12]}", new_files,
                               ["test_tc1_valid_login_shows_welcome"], ["127.0.0.1"], settings)
    assert [(r["test_name"], r["outcome"]) for r in rerun["results"]] == [
        ("test_tc1_valid_login_shows_welcome", "passed")]
