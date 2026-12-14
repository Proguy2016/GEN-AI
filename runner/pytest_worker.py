"""Custom pytest runner for approved tests (same idea as Lab 6's custom_runner.py).

Started by app/runner_bridge.py in a separate process:
- working directory = this run's folder (generated pages/, tests/, runner conftest.py)
- environment       = stripped of secrets (no GEMINI_API_KEY)
- input             = JSON on stdin: which tests to run, headed or not, slow-mo
- output            = result.json in the run folder (pytest's own log goes to stdout)

It does not import anything from app/.
"""

from __future__ import annotations

import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest


def build_pytest_args(config: dict) -> list[str]:
    args = [
        "tests",
        "--browser", "chromium",
        "--junitxml", "report.xml",
        "-p", "no:cacheprovider",
        "-v",
    ]
    if config.get("headed", True):
        args.append("--headed")
    if int(config.get("slowmo_ms", 0)) > 0:
        args += ["--slowmo", str(int(config["slowmo_ms"]))]
    selected = config.get("selected_tests") or []
    if selected:
        # Names were checked by the bridge to be plain identifiers.
        args += ["-k", " or ".join(selected)]
    return args


def read_junit_report(path: Path, run_dir: Path) -> list[dict]:
    """Turn pytest's JUnit XML into a simple list of results."""
    results = []
    if not path.is_file():
        return results
    for case in ET.parse(path).getroot().iter("testcase"):
        outcome, message, details = "passed", "", ""
        for tag in ("failure", "error", "skipped"):
            node = case.find(tag)
            if node is not None:
                outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[tag]
                message = node.get("message", "")
                details = (node.text or "")[-4000:]
                break
        name = case.get("name", "")  # e.g. "test_tc1_login[chromium]"
        safe_name = re.sub(r"[^A-Za-z0-9_]+", "_", name)  # same rule as the runner conftest
        screenshot = run_dir / "screenshots" / f"{safe_name}.png"
        results.append({
            "test_name": name.split("[")[0],
            "outcome": outcome,
            "duration_ms": int(float(case.get("time", "0")) * 1000),
            "failure_message": message[:1000],
            "failure_details": details,
            "screenshot": screenshot.name if screenshot.is_file() else "",
        })
    return results


def main() -> int:
    config = json.loads(sys.stdin.read() or "{}")
    run_dir = Path.cwd()

    started = time.perf_counter()
    exit_code = pytest.main(build_pytest_args(config))
    duration_ms = int((time.perf_counter() - started) * 1000)

    result = {
        "ok": True,
        "exit_code": int(exit_code),
        "test_duration_ms": duration_ms,
        "results": read_junit_report(run_dir / "report.xml", run_dir),
    }
    (run_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
