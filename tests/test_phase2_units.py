"""Unit tests for Phase 2 building blocks: plan audit, code generation and validation,
locator maintenance, and version diffs. Pure Python: no browser, no model."""

from __future__ import annotations

import pytest

from app.code_generator import attribute_names_in_code, generate_code, name_for_test
from app.code_validator import validate_code
from app.maintenance import RepairError, apply_repairs, compare_inspections, intent_signature
from app.plans import TestPlan, audit_plan, cases_using_elements, parse_requirements
from app.schemas import ArtifactVersion
from app.versioning import diff_versions

pytestmark = pytest.mark.unit

HOSTS = {"127.0.0.1"}


# ---------------------------------------------------------------- requirements & audit

@pytest.mark.parametrize(
    "text, expected",
    [
        ("Login works\nReset clears", {"R1": "Login works", "R2": "Reset clears"}),
        ("R7: Login works", {"R7": "Login works"}),
        ("BR-101: Login works\n\n", {"BR-101": "Login works"}),
        ("", {}),
    ],
)
def test_parse_requirements(text, expected):
    assert parse_requirements(text) == expected


def test_audit_accepts_a_grounded_plan(plan_dict, inspection_v1):
    plan = TestPlan.model_validate(plan_dict)
    assert audit_plan(plan, inspection_v1, {"R1", "R2"}) == []


def test_audit_flags_ungrounded_and_weak_cases(plan_dict, inspection_v1):
    plan = TestPlan.model_validate(plan_dict)
    plan.cases[0].steps[0].element_id = "el_999"            # not observed
    plan.cases[0].requirement_refs = ["R9"]                 # never provided
    plan.cases[1].steps[1].action = "fill"                  # fill on a <button>
    plan.cases[1].expectations = []                         # no assertion at all
    messages = [i.message for i in audit_plan(plan, inspection_v1, {"R1", "R2"}) if i.severity == "error"]

    assert any("el_999" in m and "not observed" in m for m in messages)
    assert any("R9" in m for m in messages)
    assert any("cannot be done on a <button>" in m for m in messages)
    assert any("no expected results" in m for m in messages)


def test_audit_warns_about_assumed_expectations(plan_dict, inspection_v1):
    plan_dict["cases"][0]["expectations"][0]["basis"] = "assumption"
    issues = audit_plan(TestPlan.model_validate(plan_dict), inspection_v1, {"R1", "R2"})
    assert [i.severity for i in issues] == ["warning"]


def test_audit_rejects_actions_on_non_unique_locators(plan_dict, inspection_v2):
    plan_dict["cases"][1]["steps"] = [{"action": "click", "element_id": "el_001", "value": ""}]
    plan_dict["cases"][1]["expectations"][0]["element_id"] = "el_002"
    issues = audit_plan(TestPlan.model_validate(plan_dict), inspection_v2, {"R1", "R2"})
    assert any("matches 2 elements" in i.message for i in issues)


# ---------------------------------------------------------------- code generation & validation

@pytest.fixture
def generated(plan_dict, inspection_v1):
    plan = TestPlan.model_validate(plan_dict)
    return generate_code(plan, inspection_v1, "Login suite", plan_version=1)


def test_generated_code_uses_page_object_model(generated):
    assert set(generated) == {"pages/__init__.py", "pages/base_page.py",
                              "pages/practice_portal_sign_in_page.py", "tests/test_login_suite.py"}
    page_object = generated["pages/practice_portal_sign_in_page.py"]
    tests = generated["tests/test_login_suite.py"]
    assert "class PracticePortalSignInPage(BasePage)" in page_object
    # Locators live in the page object, not in the tests.
    assert 'page.get_by_role("button", name="Log in", exact=True)' in page_object
    assert "get_by_role" not in tests
    assert "def test_tc1_valid_login_shows_welcome(page" in tests


def test_generated_code_passes_validation(generated, inspection_v1):
    report = validate_code(generated, inspection_v1, HOSTS)
    assert report.ok, report
    assert {c.status for c in report.locator_checks} <= {"verified", "page_level"}


@pytest.mark.parametrize(
    "injected, error_kind",
    [
        ("import os\n", "safety_errors"),
        ("page.evaluate('document.cookie')\n", "safety_errors"),
        ("URL = 'https://evil.example/'\n", "safety_errors"),
        ("page.get_by_role('button', name='Delete', exact=True)\n", "locator_errors"),
        ("def broken(:\n", "syntax_errors"),
        ("os = pytest.importorskip('os')\n", "safety_errors"),
        ("from pytest import fixture\n", "safety_errors"),
        ("@pytest.fixture(autouse=True)\ndef restrict_to_test_target():\n    yield\n", "safety_errors"),
        ("def pytest_collection_modifyitems(items):\n    pass\n", "safety_errors"),
        ("page.set_content('<script>fetch(1)</script>')\n", "safety_errors"),
    ],
)
def test_validator_rejects_unsafe_or_unobserved_code(generated, inspection_v1, injected, error_kind):
    files = dict(generated)
    files["tests/test_login_suite.py"] += "\n" + injected
    report = validate_code(files, inspection_v1, HOSTS)
    assert not report.ok
    assert getattr(report, error_kind)


@pytest.mark.parametrize("path", ["tests/conftest.py", "pages/conftest.py", "tests/helpers.py", "../evil.py"])
def test_validator_rejects_files_outside_pages_and_tests(generated, inspection_v1, path):
    files = {**generated, path: "x = 1\n"}
    assert not validate_code(files, inspection_v1, HOSTS).ok


def test_validator_rejects_non_unique_locator(generated, inspection_v2):
    files = dict(generated)
    files["tests/test_login_suite.py"] += '\npage.get_by_role("button", name="Reset", exact=True)\n'
    report = validate_code(files, inspection_v2, HOSTS)
    assert any(c.status == "not_unique" for c in report.locator_checks)


@pytest.mark.parametrize(
    "injected",
    [
        # A locator behind another name cannot be checked against the inspection.
        "def test_alias(page):\n    p = page\n    p.locator('#not-there').click()\n    expect(page).to_have_title('x')\n",
        # Neither can a locator chained from another locator.
        "def test_chain(page):\n    page.locator('body').locator('#not-there').click()\n    expect(page).to_have_title('x')\n",
    ],
)
def test_validator_rejects_locators_it_cannot_check(generated, inspection_v1, injected):
    files = dict(generated)
    files["tests/test_login_suite.py"] += "\n\n" + injected
    report = validate_code(files, inspection_v1, HOSTS)
    assert not report.ok
    assert any("other than page" in e for e in report.locator_errors)


@pytest.mark.parametrize(
    "injected, message",
    [
        ("def test_empty(page):\n    pass\n", "no expect"),
        ("def test_expect_without_check(page):\n    expect(page)\n", "no expect"),
        ("class TestHidden:\n    def test_inside_class(self, page):\n        pass\n", "no expect"),
        ("def test_assert_true(page):\n    assert True\n", "no expect"),
    ],
)
def test_validator_requires_an_assertion_in_every_test(generated, inspection_v1, injected, message):
    files = dict(generated)
    files["tests/test_login_suite.py"] += "\n\n" + injected
    report = validate_code(files, inspection_v1, HOSTS)
    assert not report.ok
    assert any(message in e for e in report.structure_errors)


def test_validator_rejects_duplicate_test_names(generated, inspection_v1):
    files = dict(generated)
    files["tests/test_login_suite.py"] += (
        "\n\ndef test_tc1_valid_login_shows_welcome(page):\n    expect(page).to_have_title('x')\n"
    )
    report = validate_code(files, inspection_v1, HOSTS)
    assert not report.ok
    assert any("same name" in e for e in report.structure_errors)


@pytest.mark.parametrize("second_id", ["TC_1", "TC 1", "tc-1"])
def test_audit_rejects_case_ids_that_give_the_same_test_name(plan_dict, inspection_v1, second_id):
    plan_dict["cases"][0]["case_id"] = "TC-1"
    plan_dict["cases"][1]["case_id"] = second_id
    plan_dict["cases"][1]["title"] = plan_dict["cases"][0]["title"]
    plan = TestPlan.model_validate(plan_dict)
    issues = audit_plan(plan, inspection_v1, {"R1", "R2"})
    assert any(i.severity == "error" and "same name" in i.message for i in issues)


def test_name_for_test_matches_generated_function(plan_dict, generated):
    plan = TestPlan.model_validate(plan_dict)
    for case in plan.cases:
        assert f"def {name_for_test(case)}(" in generated["tests/test_login_suite.py"]


# ---------------------------------------------------------------- maintenance

def test_compare_detects_unchanged_changed_and_ambiguous(plan_dict, inspection_v1, inspection_v2):
    plan = TestPlan.model_validate(plan_dict)
    changes, _new = compare_inspections(plan, inspection_v1, inspection_v2)
    by_id = {c.old_element_id: c for c in changes}

    assert by_id["el_001"].status == "unchanged" and by_id["el_001"].proposed_element_id == "el_002"
    assert by_id["el_003"].status == "changed" and by_id["el_003"].proposed_element_id == "el_004"
    assert by_id["el_004"].status == "ambiguous" and by_id["el_004"].proposed_element_id == ""
    assert by_id["el_004"].affected_cases == ["TC2"]
    # Evidence: the attribute that changed is reported old -> new.
    changed_fields = {ch.field for ch in by_id["el_003"].candidates[0].changes}
    assert "visible_text" in changed_fields


def test_repair_needs_a_decision_for_ambiguous_elements(plan_dict, inspection_v1, inspection_v2):
    plan = TestPlan.model_validate(plan_dict)
    changes, _ = compare_inspections(plan, inspection_v1, inspection_v2)
    with pytest.raises(RepairError, match="el_004"):
        apply_repairs(plan, changes, {}, inspection_v2)
    with pytest.raises(RepairError, match="not observed"):
        apply_repairs(plan, changes, {"el_004": "el_777"}, inspection_v2)


def test_repair_remaps_ids_and_preserves_intent(plan_dict, inspection_v1, inspection_v2):
    plan = TestPlan.model_validate(plan_dict)
    changes, _ = compare_inspections(plan, inspection_v1, inspection_v2)
    repaired = apply_repairs(plan, changes, {"el_004": "el_005"}, inspection_v2)

    assert intent_signature(repaired) == intent_signature(plan)
    assert [s.element_id for s in repaired.cases[0].steps] == ["el_002", "el_003", "el_004"]
    assert audit_plan(repaired, inspection_v2, {"R1", "R2"}) == []
    assert cases_using_elements(plan, {"el_003"}) == ["TC1"]


def test_regenerated_code_keeps_page_object_names(plan_dict, inspection_v1, inspection_v2, generated):
    plan = TestPlan.model_validate(plan_dict)
    changes, _ = compare_inspections(plan, inspection_v1, inspection_v2)
    repaired = apply_repairs(plan, changes, {"el_004": "el_005"}, inspection_v2)
    old_names = attribute_names_in_code(generated)
    mapping = {"el_001": "el_002", "el_002": "el_003", "el_003": "el_004", "el_004": "el_005"}
    keep = {mapping[k]: v for k, v in old_names.items()}

    new_files = generate_code(repaired, inspection_v2, "Login suite", 2, keep_names=keep)
    assert set(attribute_names_in_code(new_files).values()) == set(old_names.values())
    assert validate_code(new_files, inspection_v2, HOSTS).ok


# ---------------------------------------------------------------- versioning

def _version(number: int, content: str) -> ArtifactVersion:
    return ArtifactVersion(version_id=f"v{number}", suite_id="s", kind="plan", number=number,
                           content=content, source="model", inspection_id="i", created_at="now")


def test_diff_versions_shows_only_changed_lines():
    diff = diff_versions(_version(1, '{"a": 1, "b": 2}'), _version(2, '{"a": 1, "b": 3}'))
    assert '-  "b": 2' in diff and '+  "b": 3' in diff
    assert '-  "a": 1' not in diff
