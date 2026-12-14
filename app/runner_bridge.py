"""Starts the isolated runner processes. The FastAPI app never drives a browser itself.

- run_isolated_inspection(): runner/inspect_worker.py inspects one page.
- run_isolated_tests():      runner/pytest_worker.py runs approved generated tests.

Both use subprocess.run with shell=False, an environment without secrets, a dedicated
working folder, and a hard timeout. Both start through runner/sandbox_launcher.py, which
puts the worker in a Windows OS sandbox before it runs (see app/os_sandbox.py):
low integrity level, so Windows lets it write only to its own run folder and read
neither .env nor the storage folder, and a Job object that caps memory and processes.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app import os_sandbox
from app.config import PROJECT_ROOT, Settings
from app.schemas import InspectionRecord, ObservedElement
from app.security import build_sanitized_runner_env, validate_target_url


WORKER_SCRIPT = PROJECT_ROOT / "runner" / "inspect_worker.py"
TEST_WORKER_SCRIPT = PROJECT_ROOT / "runner" / "pytest_worker.py"
SANDBOX_LAUNCHER = PROJECT_ROOT / "runner" / "sandbox_launcher.py"
ENV_FILE = PROJECT_ROOT / ".env"
RUNNER_CONFTEST = PROJECT_ROOT / "runner" / "test_support" / "conftest.py"
TEST_NAME_RE = re.compile(r"^test_[a-z0-9_]{1,120}$")
GENERATED_FILE_RE = re.compile(r"^(pages/(?!conftest)[a-z0-9_]+|tests/test_[a-z0-9_]+)\.py$")


class RunnerExecutionError(RuntimeError):
    """Raised when the isolated browser runner fails or times out."""


def _run_worker(worker: Path, payload: dict, run_dir: Path, timeout: int, settings: Settings,
                what: str) -> subprocess.CompletedProcess:
    """Start one worker in run_dir through the sandbox launcher; relabel the folder afterwards."""
    env = build_sanitized_runner_env()
    env["RUNNER_SANDBOX"] = "1" if settings.runner_sandbox else "0"
    sandboxed = settings.runner_sandbox
    if sandboxed:
        if not os_sandbox.available():
            raise RunnerExecutionError(
                "The OS sandbox needs Windows. Set RUNNER_SANDBOX=0 in .env to run without it.")
        try:
            os_sandbox.protect_secrets(settings.storage_dir, ENV_FILE)
            temp_dir = os_sandbox.open_run_dir(run_dir)
        except os_sandbox.SandboxSetupError as exc:
            raise RunnerExecutionError(f"OS sandbox setup failed: {exc}") from exc
        # Browsers and Python keep temp files; inside the sandbox only run_dir is writable.
        env["TEMP"] = env["TMP"] = str(temp_dir)

    try:
        completed = subprocess.run(
            [sys.executable, str(SANDBOX_LAUNCHER), str(worker)],
            input=json.dumps(payload),
            cwd=str(run_dir),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            shell=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise RunnerExecutionError(f"{what} timed out after {timeout}s.") from exc
    finally:
        if sandboxed:
            os_sandbox.close_run_dir(run_dir)

    status = read_sandbox_status(run_dir)
    if sandboxed and not (status.get("enabled") and status.get("ok")):
        raise RunnerExecutionError(status.get("error") or "The OS sandbox did not start; the worker did not run.")
    return completed


def read_sandbox_status(run_dir: Path) -> dict:
    """What the launcher reported about the sandbox for this run (empty if nothing)."""
    path = run_dir / "sandbox_status.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def run_isolated_inspection(
    url: str,
    scope_selector: str,
    visible_only: bool,
    settings: Settings,
) -> InspectionRecord:
    """Spawn runner/inspect_worker.py in a restricted child process and parse its JSON output."""
    validated_url = validate_target_url(url, settings.allowed_hosts)
    inspection_id = f"insp_{uuid.uuid4().hex[:12]}"
    run_dir: Path = settings.runs_dir / inspection_id
    run_dir.mkdir(parents=True, exist_ok=True)
    screenshot_path = run_dir / "screenshot.png"

    worker_payload = {
        "url": validated_url,
        "scope_selector": scope_selector.strip(),
        "visible_only": visible_only,
        "screenshot_path": str(screenshot_path),
        "allowed_hosts": list(settings.allowed_hosts),
        "slowmo_ms": settings.browser_slowmo_ms,
        "hold_ms": settings.browser_hold_ms,
    }

    completed = _run_worker(WORKER_SCRIPT, worker_payload, run_dir, settings.runner_timeout_sec,
                            settings, "Isolated browser runner")

    if completed.returncode != 0:
        err_detail = (completed.stderr or completed.stdout or "Unknown runner error").strip()
        raise RunnerExecutionError(f"Browser runner failed: {err_detail}")

    try:
        raw_result = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RunnerExecutionError(
            f"Browser runner returned invalid JSON: {completed.stdout[:300]}"
        ) from exc

    if not raw_result.get("ok"):
        raise RunnerExecutionError(raw_result.get("error", "Inspection failed."))

    elements = [
        ObservedElement.model_validate(item) for item in raw_result.get("elements", [])
    ]

    return InspectionRecord(
        inspection_id=inspection_id,
        source_url=validated_url,
        final_url=raw_result.get("final_url", validated_url),
        page_title=raw_result.get("page_title", ""),
        scope_selector=scope_selector.strip(),
        visible_only=visible_only,
        created_at=datetime.now(timezone.utc).isoformat(),
        browser_duration_ms=int(raw_result.get("browser_duration_ms", 0)),
        screenshot_width=int(raw_result.get("screenshot_width", 0)),
        screenshot_height=int(raw_result.get("screenshot_height", 0)),
        screenshot_relpath=f"storage/runs/{inspection_id}/screenshot.png",
        total_matched_elements=int(raw_result.get("total_matched_elements", len(elements))),
        elements=elements,
    )


def run_isolated_tests(
    run_id: str,
    files: dict[str, str],
    selected_tests: list[str],
    allowed_hosts: list[str],
    settings: Settings,
) -> dict:
    """Write the approved code into a fresh run folder and run pytest there.

    Returns the worker's result.json content: exit code, test duration, per-test results.
    """
    run_dir: Path = settings.test_runs_dir / run_id
    if run_dir.exists():
        raise RunnerExecutionError(f"Run folder {run_id} already exists.")
    run_dir.mkdir(parents=True)

    # 1. Generated files (paths re-checked here: the only writes are inside run_dir).
    for path, source in files.items():
        if not GENERATED_FILE_RE.match(path):
            raise RunnerExecutionError(f"Refusing to write unexpected file '{path}'.")
        target = run_dir / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf-8")
    (run_dir / "pages" / "__init__.py").touch()

    # 2. Runner-owned support files: conftest (target guard + screenshots), pytest.ini
    #    (makes this folder the pytest root) and the allowed hosts for the guard.
    shutil.copyfile(RUNNER_CONFTEST, run_dir / "conftest.py")
    (run_dir / "pytest.ini").write_text("[pytest]\ntestpaths = tests\n", encoding="utf-8")
    (run_dir / "runner_config.json").write_text(
        json.dumps({"allowed_hosts": allowed_hosts}), encoding="utf-8"
    )

    for name in selected_tests:
        if not TEST_NAME_RE.match(name):
            raise RunnerExecutionError(f"Invalid test name '{name}'.")
    worker_input = {
        "selected_tests": selected_tests,
        "headed": True,  # the brief asks for a visible browser
        "slowmo_ms": settings.test_slowmo_ms,
    }

    completed = _run_worker(TEST_WORKER_SCRIPT, worker_input, run_dir, settings.test_timeout_sec,
                            settings, "Test run")

    result_file = run_dir / "result.json"
    if not result_file.is_file():
        detail = (completed.stderr or completed.stdout or "no output").strip()[-1500:]
        raise RunnerExecutionError(f"Test runner failed before writing results: {detail}")
    result = json.loads(result_file.read_text(encoding="utf-8"))
    result["runner_output"] = (completed.stdout or "")[-6000:]
    result["sandbox"] = read_sandbox_status(run_dir)
    return result
