"""Checks generated (or tester-edited) test code before it may run. Gate 2 needs all to pass.

1. Syntax:   every file must parse with ast.parse().
2. Safety:   only test-related imports and calls; no eval/exec/open/subprocess, no
             browser features that run arbitrary script or reach other hosts.
3. Locators: every locator in the code must be one that the inspection actually observed,
             and it must match exactly one element on that page. Locators must be built
             straight from page or self.page, so no locator can hide behind another name.
4. Structure: every test checks something (expect(...) or assert), and no two tests
             share a name.
"""

from __future__ import annotations

import ast
import re
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from app.schemas import InspectionRecord

# Page objects in pages/, tests in tests/test_*.py. No conftest.py: that file belongs to the runner.
FILE_PATH_RE = re.compile(r"^(pages/(?!conftest)[a-z0-9_]+|tests/test_[a-z0-9_]+)\.py$")
ALLOWED_IMPORTS = {"re", "pytest", "playwright.sync_api"}
FORBIDDEN_NAMES = {
    "eval", "exec", "compile", "open", "__import__", "globals", "locals", "vars",
    "getattr", "setattr", "delattr", "input", "breakpoint", "exit", "quit", "help",
}
# Playwright features that could run page script, touch files, or reach other hosts.
FORBIDDEN_ATTRIBUTES = {
    "evaluate", "evaluate_handle", "evaluate_all", "add_init_script", "add_script_tag",
    "add_style_tag", "expose_function", "expose_binding", "route", "unroute",
    "route_from_har", "request", "set_input_files", "context", "browser", "screenshot",
    "pdf", "video", "tracing", "storage_state", "set_extra_http_headers", "dispatch_event",
    "set_content",
    # pytest features that could load other modules or replace the runner's own fixtures
    # (the fixture that keeps the browser on the test target, and the screenshot fixture).
    "importorskip", "main", "fixture", "usefixtures", "register_assert_rewrite",
}
LOCATOR_METHODS = {
    "locator", "get_by_role", "get_by_label", "get_by_placeholder", "get_by_text",
    "get_by_test_id", "get_by_alt_text", "get_by_title",
}
PAGE_LEVEL_LOCATORS = {"page.locator('body')"}  # BasePage.body(): page text checks


class LocatorCheck(BaseModel):
    file: str
    line: int
    expression: str
    status: Literal["verified", "not_unique", "not_observed", "page_level"]
    element_id: str = ""
    match_count: int = 0


class ValidationReport(BaseModel):
    ok: bool
    syntax_errors: list[str] = Field(default_factory=list)
    safety_errors: list[str] = Field(default_factory=list)
    locator_errors: list[str] = Field(default_factory=list)
    structure_errors: list[str] = Field(default_factory=list)
    locator_checks: list[LocatorCheck] = Field(default_factory=list)


def normalize_expression(expression: str) -> str:
    """Write a locator expression in one canonical form so strings compare reliably.
    e.g. page.get_by_role("button", name="Login") -> page.get_by_role('button', name='Login')"""
    try:
        return ast.unparse(ast.parse(expression.strip(), mode="eval").body)
    except SyntaxError:
        return expression.strip()


def build_locator_index(inspection: InspectionRecord) -> dict[str, tuple[str, int]]:
    """{normalized expression: (element_id, match_count)} for every observed candidate."""
    index: dict[str, tuple[str, int]] = {}
    for element in inspection.elements:
        for candidate in element.candidate_locators:
            index.setdefault(
                normalize_expression(candidate.expression), (element.element_id, candidate.match_count)
            )
    return index


def _host_allowed(url: str, allowed_hosts: set[str]) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in allowed_hosts


def _check_safety(path: str, tree: ast.AST, allowed_hosts: set[str]) -> list[str]:
    errors = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        where = f"{path}:{line}"
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in ALLOWED_IMPORTS:
                    errors.append(f"{where} import of '{alias.name}' is not allowed in tests.")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level or not (module in ALLOWED_IMPORTS or module == "pages" or module.startswith("pages.")):
                errors.append(f"{where} import from '{module or '.'}' is not allowed in tests.")
            for alias in node.names:
                if alias.name in FORBIDDEN_ATTRIBUTES or alias.name == "*":
                    errors.append(f"{where} importing '{alias.name}' is not allowed in tests.")
        elif isinstance(node, ast.FunctionDef) and node.name.startswith("pytest_"):
            errors.append(f"{where} pytest hook '{node.name}' is not allowed in generated tests.")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            errors.append(f"{where} use of '{node.id}' is not allowed.")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr != "__init__":  # super().__init__ is fine
                errors.append(f"{where} access to '{node.attr}' is not allowed.")
            elif node.attr in FORBIDDEN_ATTRIBUTES:
                errors.append(f"{where} '.{node.attr}' is not allowed in generated tests.")
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            errors.append(f"{where} global/nonlocal statements are not allowed.")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if re.match(r"^https?://", node.value, re.IGNORECASE) and not _host_allowed(node.value, allowed_hosts):
                errors.append(f"{where} URL '{node.value[:80]}' is outside the approved test target.")
    return errors


def _locator_calls(tree: ast.AST):
    """Yield (line, normalized expression) for page.<locator method>(...) calls.
    self.page.locator(...) is treated as page.locator(...).

    A locator method called on anything else (p = page; p.locator(...), or a locator
    chained from another locator) yields (line, None): it cannot be checked against the
    inspection, so validate_code rejects it."""
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr not in LOCATOR_METHODS:
            continue
        owner = node.func.value
        is_page = isinstance(owner, ast.Name) and owner.id == "page"
        is_self_page = (
            isinstance(owner, ast.Attribute) and owner.attr == "page"
            and isinstance(owner.value, ast.Name) and owner.value.id == "self"
        )
        if is_page or is_self_page:
            call = ast.Call(
                func=ast.Attribute(value=ast.Name(id="page"), attr=node.func.attr),
                args=node.args, keywords=node.keywords,
            )
            yield node.lineno, ast.unparse(call)
        else:
            yield node.lineno, None


def _is_assertion(node: ast.AST) -> bool:
    """True for expect(...).to_...(...), expect(...).not_to_...(...), and an assert
    statement that checks something (assert True, assert 1 check nothing)."""
    if isinstance(node, ast.Assert):
        return not isinstance(node.test, ast.Constant)
    return (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr.startswith(("to_", "not_to_"))
        and isinstance(node.func.value, ast.Call)
        and isinstance(node.func.value.func, ast.Name) and node.func.value.func.id == "expect"
    )


def _check_tests(path: str, tree: ast.Module, seen_names: dict[str, str]) -> list[str]:
    """Every test function must assert something, and test names must be unique."""
    errors = []
    for node in ast.walk(tree):  # walk, so test methods inside classes are checked too
        if not (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test")):
            continue
        where = f"{path}:{node.lineno}"
        if node.name in seen_names:
            errors.append(f"{where} test '{node.name}' has the same name as a test in "
                          f"{seen_names[node.name]}; one would silently replace the other.")
        else:
            seen_names[node.name] = where
        if not any(_is_assertion(inner) for inner in ast.walk(node)):
            errors.append(f"{where} test '{node.name}' has no expect(...) or assert check, "
                          "so it would pass without checking anything.")
    return errors


def validate_code(files: dict[str, str], inspection: InspectionRecord, allowed_hosts: set[str]) -> ValidationReport:
    report = ValidationReport(ok=False)
    index = build_locator_index(inspection)
    hosts = set(allowed_hosts) | {(urlparse(inspection.final_url).hostname or "").lower()}
    test_names: dict[str, str] = {}

    if not any(path.startswith("tests/test_") for path in files):
        report.syntax_errors.append("No test file (tests/test_*.py) was found.")

    for path, source in sorted(files.items()):
        if path != "pages/__init__.py" and not FILE_PATH_RE.match(path):
            report.safety_errors.append(f"File name '{path}' is not allowed.")
            continue
        try:
            tree = ast.parse(source, filename=path)
        except SyntaxError as exc:
            report.syntax_errors.append(f"{path}:{exc.lineno} {exc.msg}")
            continue

        report.safety_errors.extend(_check_safety(path, tree, hosts))
        if path.startswith("tests/"):
            report.structure_errors.extend(_check_tests(path, tree, test_names))

        for line, expression in _locator_calls(tree):
            if expression is None:
                report.locator_errors.append(
                    f"{path}:{line} builds a locator from something other than page or self.page; "
                    "only page.<locator>(...) can be checked against the inspection."
                )
                continue
            if expression in PAGE_LEVEL_LOCATORS:
                report.locator_checks.append(
                    LocatorCheck(file=path, line=line, expression=expression, status="page_level")
                )
                continue
            found = index.get(expression)
            if found is None:
                status, element_id, count = "not_observed", "", 0
                report.locator_errors.append(
                    f"{path}:{line} {expression} was not observed in inspection {inspection.inspection_id}."
                )
            else:
                element_id, count = found
                status = "verified" if count == 1 else "not_unique"
                if count != 1:
                    report.locator_errors.append(
                        f"{path}:{line} {expression} matches {count} elements; an action needs exactly one."
                    )
            report.locator_checks.append(
                LocatorCheck(file=path, line=line, expression=expression, status=status,
                             element_id=element_id, match_count=count)
            )

    report.ok = not (report.syntax_errors or report.safety_errors or report.locator_errors
                     or report.structure_errors)
    return report
