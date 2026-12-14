"""Runner-owned pytest setup, copied into every test-run folder.

This file is written by the assistant, never by the model or the tester, and the code
validator does not let generated tests replace it. It does two jobs:

1. Keeps the browser on the approved test target: a page navigation to any other host
   is blocked (the brief: "limit execution to the approved testing target").
2. Saves a screenshot at the end of every test, passed or failed, like the Lab 6
   after_scenario hook, so the tester can see what the browser showed.
"""

import json
import re
from pathlib import Path
from urllib.parse import urlparse

import pytest

RUN_DIR = Path(__file__).parent
CONFIG = json.loads((RUN_DIR / "runner_config.json").read_text(encoding="utf-8"))
ALLOWED_HOSTS = {host.lower() for host in CONFIG["allowed_hosts"]}
SCREENSHOT_DIR = RUN_DIR / "screenshots"


@pytest.fixture
def browser_context_args(browser_context_args):
    """Same window size as the inspection, so screenshots are comparable."""
    return {**browser_context_args, "viewport": {"width": 1280, "height": 800}}


@pytest.fixture(autouse=True)
def restrict_to_test_target(context):
    """Guard the whole browser context, so pop-up windows are checked too."""

    def guard(route):
        request = route.request
        url = urlparse(request.url)
        if url.scheme not in ("http", "https", "data", "blob"):
            route.abort("blockedbyclient")
            return
        is_page_navigation = request.is_navigation_request() and request.frame.parent_frame is None
        if is_page_navigation and (url.hostname or "").lower() not in ALLOWED_HOSTS:
            route.abort("blockedbyclient")
            return
        route.continue_()

    context.route("**/*", guard)
    yield


@pytest.fixture(autouse=True)
def screenshot_after_test(request, page):
    yield  # the test runs here
    SCREENSHOT_DIR.mkdir(exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9_]+", "_", request.node.name)
    try:
        page.screenshot(path=str(SCREENSHOT_DIR / f"{safe_name}.png"), full_page=True)
    except Exception as exc:  # a crashed page must not hide the real test result
        print(f"Screenshot failed for {safe_name}: {exc}")
