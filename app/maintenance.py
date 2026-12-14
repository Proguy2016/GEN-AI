"""Assisted maintenance: compare the stored inspection with a rescan of the changed page.

For every element the approved plan uses we decide one of four outcomes:

- unchanged  the old locator still finds exactly one element, and it is the same element.
- changed    the old locator broke, but exactly one new element is a clear match.
             We propose a repair and show the attribute evidence.
- ambiguous  several new elements are plausible matches. We do not guess: the tester picks.
- removed    nothing on the new page looks like the old element. The tester must decide.

Matching is deterministic (no model call) so the evidence is exact and repeatable.
"""

from __future__ import annotations

from app.code_validator import normalize_expression
from app.plans import TestPlan, cases_using_elements, referenced_element_ids
from app.schemas import (
    AttributeChange,
    ElementChange,
    InspectionRecord,
    MatchCandidate,
    ObservedElement,
)

# Attribute weights: stable identifiers count more than visible text.
COMPARED_FIELDS = [
    ("data_testid", 3.0),
    ("html_id", 3.0),
    ("element_name", 2.5),
    ("accessible_label", 2.0),
    ("placeholder", 2.0),
    ("visible_text", 2.0),
    ("input_type", 1.0),
    ("href", 1.0),
]
POSITION_WEIGHT = 1.0
POSITION_TOLERANCE_PX = 60
MIN_SCORE = 0.30   # below this a new element is not considered a candidate at all
CLEAR_LEAD = 0.15  # the best candidate must beat the runner-up by this much


KIND_WORDS = {"input": "field", "textarea": "field", "select": "dropdown", "a": "link", "button": "button"}


def describe(el: ObservedElement) -> str:
    """Short plain summary for the tester, e.g. '"Log in" button'."""
    text = el.accessible_label or el.placeholder or el.visible_text or el.element_name or el.html_id
    kind = "checkbox" if el.input_type in ("checkbox", "radio") else KIND_WORDS.get(el.tag, el.tag)
    return f'"{text[:40]}" {kind}' if text else kind


def _same(a: str, b: str) -> bool:
    return a.strip().lower() == b.strip().lower()


def similarity(old: ObservedElement, new: ObservedElement) -> tuple[float, list[AttributeChange]]:
    """Score 0..1 for how likely `new` is the same element as `old`, plus what changed."""
    if old.tag != new.tag and old.role != new.role:
        return 0.0, []

    matched = total = 0.0
    changes: list[AttributeChange] = []
    for field, weight in COMPARED_FIELDS:
        old_value, new_value = getattr(old, field), getattr(new, field)
        if not old_value and not new_value:
            continue  # attribute absent on both: tells us nothing
        total += weight
        if _same(old_value, new_value):
            matched += weight
        else:
            changes.append(AttributeChange(field=field, old=old_value, new=new_value))

    if old.bbox and new.bbox:
        total += POSITION_WEIGHT
        dx = abs((old.bbox.x + old.bbox.width / 2) - (new.bbox.x + new.bbox.width / 2))
        dy = abs((old.bbox.y + old.bbox.height / 2) - (new.bbox.y + new.bbox.height / 2))
        if dx <= POSITION_TOLERANCE_PX and dy <= POSITION_TOLERANCE_PX:
            matched += POSITION_WEIGHT
        else:
            changes.append(AttributeChange(
                field="position",
                old=f"({old.bbox.x:.0f}, {old.bbox.y:.0f})",
                new=f"({new.bbox.x:.0f}, {new.bbox.y:.0f})",
            ))
    return (matched / total if total else 0.0), changes


def _find_by_old_locator(expression: str, new: InspectionRecord) -> tuple[str, int] | None:
    """Where does the old locator land on the new page? (element_id, match_count)"""
    wanted = normalize_expression(expression)
    for el in new.elements:
        for candidate in el.candidate_locators:
            if normalize_expression(candidate.expression) == wanted:
                return el.element_id, candidate.match_count
    return None


def compare_inspections(
    plan: TestPlan, old: InspectionRecord, new: InspectionRecord
) -> tuple[list[ElementChange], list[str]]:
    """Build one ElementChange per element the plan uses, plus the list of new elements."""
    old_map = {el.element_id: el for el in old.elements}
    changes: list[ElementChange] = []
    claimed: set[str] = set()

    for old_id in sorted(referenced_element_ids(plan)):
        old_el = old_map.get(old_id)
        if old_el is None:
            continue
        old_locator = old_el.recommended_locator.expression if old_el.recommended_locator else ""
        affected = cases_using_elements(plan, {old_id})

        scored = []
        for new_el in new.elements:
            score, diffs = similarity(old_el, new_el)
            if score >= MIN_SCORE:
                scored.append(MatchCandidate(
                    element_id=new_el.element_id, score=round(score, 2), summary=describe(new_el),
                    changes=diffs, locator=new_el.recommended_locator,
                ))
        scored.sort(key=lambda c: c.score, reverse=True)
        candidates = scored[:3]

        base = dict(old_element_id=old_id, old_summary=describe(old_el), old_locator=old_locator,
                    candidates=candidates, affected_cases=affected)

        # 1. Old locator still unique and still on (one of) the best-matching elements?
        landed = _find_by_old_locator(old_locator, new) if old_locator else None
        top_ids = {c.element_id for c in candidates if candidates and c.score >= candidates[0].score - CLEAR_LEAD}
        if landed and landed[1] == 1 and landed[0] in top_ids:
            changes.append(ElementChange(
                **base, status="unchanged", proposed_element_id=landed[0],
                explanation="Found in the same place on the new page.",
            ))
            claimed.add(landed[0])
            continue

        broke = (
            "The test can no longer find it."
            if not landed else
            f"The test's locator now finds {landed[1]} elements instead of one."
            if landed[1] != 1 else
            "The test's locator now finds a different element."
        )

        # 2. Nothing similar on the new page.
        if not candidates:
            changes.append(ElementChange(
                **base, status="removed",
                explanation=f"{broke} Nothing on the new page looks like it. Decide how to update the test.",
            ))
            continue

        best = candidates[0]
        runner_up = candidates[1].score if len(candidates) > 1 else 0.0
        clear_winner = best.score - runner_up >= CLEAR_LEAD
        unique_locator = best.locator is not None and best.locator.is_unique

        # 3. One clear, uniquely locatable match: propose a repair.
        if clear_winner and unique_locator:
            changes.append(ElementChange(
                **base, status="changed", proposed_element_id=best.element_id,
                explanation=(
                    f"{broke} It most likely became the {best.summary} ({round(best.score * 100)}% match"
                    + (f", the next best is {round(runner_up * 100)}%)." if runner_up else ").")
                ),
            ))
            claimed.add(best.element_id)
            continue

        # 4. Several plausible matches (or no unique locator): ask the tester.
        reason = (
            f"{len([c for c in candidates if best.score - c.score < CLEAR_LEAD])} elements look equally likely"
            if not clear_winner else f"the {best.summary} cannot be found uniquely"
        )
        changes.append(ElementChange(
            **base, status="ambiguous",
            explanation=f"{broke} {reason[0].upper()}{reason[1:]}, so the assistant will not guess. Pick the right one below.",
        ))

    used_now = claimed | {c.proposed_element_id for c in changes if c.proposed_element_id}
    new_elements = [el.element_id for el in new.elements if el.element_id not in used_now]
    return changes, new_elements


class RepairError(ValueError):
    """Raised when a repair cannot be applied (missing decision, unknown element)."""


def apply_repairs(
    plan: TestPlan,
    changes: list[ElementChange],
    decisions: dict[str, str],
    new: InspectionRecord,
) -> TestPlan:
    """Return a new plan whose element_ids point at the new inspection.

    Only element references change. Steps, values and expected results stay exactly the
    same, which is how the test's intent is preserved.
    """
    new_ids = {el.element_id for el in new.elements}
    mapping: dict[str, str] = {}
    for change in changes:
        chosen = decisions.get(change.old_element_id) or change.proposed_element_id
        if not chosen:
            raise RepairError(
                f"{change.old_element_id} is {change.status}: choose the matching element first."
            )
        if chosen not in new_ids:
            raise RepairError(f"{chosen} was not observed in the new inspection.")
        mapping[change.old_element_id] = chosen

    repaired = plan.model_copy(deep=True)
    for case in repaired.cases:
        for step in case.steps:
            step.element_id = mapping.get(step.element_id, step.element_id)
        for exp in case.expectations:
            if exp.element_id:
                exp.element_id = mapping.get(exp.element_id, exp.element_id)

    if intent_signature(repaired) != intent_signature(plan):
        raise RepairError("Repair would change test intent; refusing to apply.")
    return repaired


def intent_signature(plan: TestPlan) -> list:
    """The plan without element ids: actions, values and expected results in order."""
    return [
        (
            case.case_id,
            [(s.action, s.value) for s in case.steps],
            [(e.kind, e.value, e.basis) for e in case.expectations],
        )
        for case in plan.cases
    ]
