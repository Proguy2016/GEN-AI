"""Test plan models and the grounding audit that runs on every plan version.

A test plan is structured data, not code: each step and each expected result names an
observed element_id. That keeps the model's output checkable against the inspection.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas import InspectionRecord, ObservedElement

# What a step can do, and which element tags each action makes sense for.
ActionKind = Literal["fill", "click", "check", "uncheck", "select_option", "press_enter"]
ACTION_TAGS: dict[str, set[str]] = {
    "fill": {"input", "textarea"},
    "click": {"button", "a", "input", "select", "textarea", "label", "div", "span", "li"},
    "check": {"input"},
    "uncheck": {"input"},
    "select_option": {"select"},
    "press_enter": {"input", "textarea"},
}
ACTIONS_NEEDING_VALUE = {"fill", "select_option"}

# What we can assert. Page-level checks (url, title, dialog, page text) need no element.
ExpectationKind = Literal[
    "visible", "hidden", "enabled", "disabled",
    "text_contains", "value_equals",
    "page_text_contains", "url_contains", "title_contains", "dialog_contains",
]
ELEMENT_EXPECTATIONS = {"visible", "hidden", "enabled", "disabled", "text_contains", "value_equals"}
# value_equals may expect "" (an empty field), so it is not in this set.
EXPECTATIONS_NEEDING_VALUE = {
    "text_contains", "page_text_contains",
    "url_contains", "title_contains", "dialog_contains",
}

# Where the expected value comes from. "assumption" must be confirmed by the tester.
Basis = Literal["requirement", "observed", "tester", "assumption"]


class TestStep(BaseModel):
    __test__ = False  # tell pytest this is not a test class

    action: ActionKind
    element_id: str
    value: str = ""


class Expectation(BaseModel):
    kind: ExpectationKind
    element_id: str = ""
    value: str = ""
    basis: Basis = "assumption"


class TestCase(BaseModel):
    __test__ = False

    case_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    objective: str = ""
    requirement_refs: list[str] = Field(default_factory=list)
    steps: list[TestStep] = Field(default_factory=list)
    expectations: list[Expectation] = Field(default_factory=list)


class TestPlan(BaseModel):
    __test__ = False

    summary: str = ""
    cases: list[TestCase] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    clarifying_questions: list[str] = Field(default_factory=list)


class PlanIssue(BaseModel):
    """One problem found by the audit. Errors block approval; warnings need a look."""

    severity: Literal["error", "warning"]
    case_id: str = ""
    message: str


def parse_requirements(text: str) -> dict[str, str]:
    """Turn the tester's requirement text into {"R1": "...", "R2": "..."}.

    A line may already start with its own ID ("R7: ..." or "BR-101 ..."); otherwise
    lines are numbered in order. Blank lines are skipped.
    """
    requirements: dict[str, str] = {}
    counter = 0
    for raw_line in text.splitlines():
        line = raw_line.strip().lstrip("-*• ").strip()
        if not line:
            continue
        match = re.match(r"^([A-Za-z]{1,4}-?\d{1,4})\s*[:.)-]\s*(.+)$", line)
        if match:
            requirements[match.group(1).upper()] = match.group(2).strip()
        else:
            counter += 1
            while f"R{counter}" in requirements:
                counter += 1
            requirements[f"R{counter}"] = line
    return requirements


def case_id_slug(case_id: str) -> str:
    """The case-id part of a generated test name: 'TC-1' -> 'tc_1', 'TC1' -> 'tc1'.

    code_generator.name_for_test builds test names from it, so two case ids with the same
    slug (TC-1 and TC_1) would give two tests the same name; audit_plan rejects that.
    """
    return "_".join(re.findall(r"[a-z0-9]+", case_id.lower())[:2])


def audit_plan(
    plan: TestPlan, inspection: InspectionRecord, requirement_ids: set[str]
) -> list[PlanIssue]:
    """Check that every case is grounded in observed elements and stated requirements."""
    elements: dict[str, ObservedElement] = {el.element_id: el for el in inspection.elements}
    issues: list[PlanIssue] = []

    def error(case_id: str, message: str) -> None:
        issues.append(PlanIssue(severity="error", case_id=case_id, message=message))

    def warning(case_id: str, message: str) -> None:
        issues.append(PlanIssue(severity="warning", case_id=case_id, message=message))

    if not plan.cases:
        error("", "The plan has no test cases.")

    seen_ids: set[str] = set()
    seen_slugs: dict[str, str] = {}  # slug -> first case id that produced it
    for case in plan.cases:
        cid = case.case_id
        slug = case_id_slug(cid)
        if cid in seen_ids:
            error(cid, f"Duplicate case_id '{cid}'.")
        elif not slug:
            error(cid, f"Case id '{cid}' needs at least one letter or digit.")
        elif slug in seen_slugs:
            error(cid, f"Case ids '{seen_slugs[slug]}' and '{cid}' would give their tests the same "
                       "name, so one test would replace the other. Give them distinct ids.")
        seen_ids.add(cid)
        seen_slugs.setdefault(slug, cid)

        for ref in case.requirement_refs:
            if ref not in requirement_ids:
                error(cid, f"Cites requirement '{ref}', which the tester never provided.")
        if not case.steps:
            warning(cid, "Has no steps; it only checks the page as it loads.")
        if not case.expectations:
            error(cid, "Has no expected results. Every test needs at least one meaningful assertion.")

        for number, step in enumerate(case.steps, start=1):
            element = elements.get(step.element_id)
            where = f"Step {number} ({step.action})"
            if element is None:
                error(cid, f"{where} uses '{step.element_id}', which was not observed on the page.")
                continue
            if element.tag not in ACTION_TAGS[step.action]:
                error(cid, f"{where} cannot be done on a <{element.tag}> ({step.element_id}).")
            if step.action in ACTIONS_NEEDING_VALUE and not step.value:
                error(cid, f"{where} needs a value.")
            # A single action must target exactly one element (brief: validate uniqueness).
            locator = element.recommended_locator
            if locator is None:
                error(cid, f"{where}: {step.element_id} has no working locator.")
            elif not locator.is_unique:
                error(
                    cid,
                    f"{where}: the locator for {step.element_id} matches "
                    f"{locator.match_count} elements, so the action is ambiguous.",
                )

        for number, exp in enumerate(case.expectations, start=1):
            where = f"Expected result {number} ({exp.kind})"
            if exp.kind in ELEMENT_EXPECTATIONS:
                element = elements.get(exp.element_id)
                if element is None:
                    error(cid, f"{where} uses '{exp.element_id}', which was not observed on the page.")
                elif element.recommended_locator is None or not element.recommended_locator.is_unique:
                    error(cid, f"{where}: {exp.element_id} has no unique locator.")
            if exp.kind in EXPECTATIONS_NEEDING_VALUE and not exp.value.strip():
                error(cid, f"{where} needs an expected value.")
            if exp.basis == "assumption":
                warning(
                    cid,
                    f"{where} is an assumption ('{exp.value or exp.kind}'). "
                    "Confirm it or correct it before approving.",
                )
    return issues


def referenced_element_ids(plan: TestPlan) -> set[str]:
    """Every element_id the plan depends on (used by codegen and maintenance)."""
    ids: set[str] = set()
    for case in plan.cases:
        ids.update(step.element_id for step in case.steps)
        ids.update(exp.element_id for exp in case.expectations if exp.element_id)
    return ids


def cases_using_elements(plan: TestPlan, element_ids: set[str]) -> list[str]:
    """case_ids that touch any of the given elements (the 'affected' tests after a repair)."""
    affected = []
    for case in plan.cases:
        used = {s.element_id for s in case.steps} | {e.element_id for e in case.expectations}
        if used & element_ids:
            affected.append(case.case_id)
    return affected
