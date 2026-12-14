"""The OS sandbox really restricts the runner (Windows only, no browser needed).

Each test starts runner/sandbox_launcher.py with a small probe "worker" and checks what
Windows allowed it to do. These run with the normal (fast) test suite.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

from app import os_sandbox
from app import runner_bridge
from app.config import load_settings

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the OS sandbox is Windows-only")

LAUNCHER = Path(__file__).resolve().parent.parent / "runner" / "sandbox_launcher.py"

PROBE = r'''
import json, os, sys
cfg = json.loads(sys.stdin.read())
res = {}
def probe(name, fn):
    try:
        fn(); res[name] = "allowed"
    except OSError:
        res[name] = "blocked"
probe("write_run_dir", lambda: open("own.txt", "w").write("x"))
probe("write_temp", lambda: open(os.path.join(os.environ["TEMP"], "t.txt"), "w").write("x"))
probe("write_outside", lambda: open(cfg["outside"], "w").write("x"))
probe("read_secret_file", lambda: open(cfg["secret"]).read())
probe("read_old_run_file", lambda: open(cfg["old_run_file"]).read())
probe("write_old_run_dir", lambda: open(os.path.join(cfg["old_run_dir"], "x.txt"), "w").write("x"))
probe("read_normal_file", lambda: open(cfg["normal"]).read())
print(json.dumps(res))
'''


@pytest.fixture
def layout(tmp_path: Path):
    """storage/ (protected) with an old run and a new run inside, a fake .env, a normal file."""
    storage = tmp_path / "storage"
    old_run, new_run = storage / "runs" / "old", storage / "runs" / "new"
    old_run.mkdir(parents=True)
    new_run.mkdir(parents=True)
    (old_run / "result.json").write_text("{}")
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=not-a-real-key")
    normal = tmp_path / "normal.txt"
    normal.write_text("hello")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "probe.py").write_text(PROBE)
    os_sandbox.protect_secrets(storage, env_file)
    os_sandbox.close_run_dir(old_run)
    temp_dir = os_sandbox.open_run_dir(new_run)
    return {"tmp": tmp_path, "run": new_run, "temp": temp_dir, "env": env_file, "old": old_run,
            "normal": normal, "worker": scripts / "probe.py"}


def launch(worker: Path, run_dir: Path, payload: dict, temp_dir: Path, sandbox: str = "1"):
    env = dict(os.environ, RUNNER_SANDBOX=sandbox, TEMP=str(temp_dir), TMP=str(temp_dir))
    return subprocess.run([sys.executable, str(LAUNCHER), str(worker)], input=json.dumps(payload),
                          cwd=str(run_dir), env=env, capture_output=True, text=True, timeout=60)


def test_windows_enforces_the_file_rules(layout):
    payload = {"outside": str(layout["tmp"] / "escaped.txt"), "secret": str(layout["env"]),
               "old_run_file": str(layout["old"] / "result.json"), "old_run_dir": str(layout["old"]),
               "normal": str(layout["normal"])}
    done = launch(layout["worker"], layout["run"], payload, layout["temp"])
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result == {
        "write_run_dir": "allowed",
        "write_temp": "allowed",
        "write_outside": "blocked",
        "read_secret_file": "blocked",
        "read_old_run_file": "blocked",
        "write_old_run_dir": "blocked",
        "read_normal_file": "allowed",  # low integrity limits writes; reads are limited by labels
    }
    assert not (layout["tmp"] / "escaped.txt").exists()
    status = json.loads((layout["run"] / "sandbox_status.json").read_text())
    assert status["ok"] and status["integrity_level"] == "low" and status["job"]["kill_on_close"]


def test_without_the_sandbox_the_same_probe_escapes(layout):
    """Control experiment: the blocks above come from the sandbox, not from the test setup."""
    payload = {"outside": str(layout["tmp"] / "escaped.txt"), "secret": str(layout["env"]),
               "old_run_file": str(layout["old"] / "result.json"), "old_run_dir": str(layout["old"]),
               "normal": str(layout["normal"])}
    done = launch(layout["worker"], layout["run"], payload, layout["temp"], sandbox="0")
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["write_outside"] == "allowed" and result["read_secret_file"] == "allowed"


def test_job_kills_leftover_processes_when_the_worker_ends(layout):
    """A process the worker starts (like a browser) cannot outlive the run."""
    worker = layout["worker"].with_name("spawner.py")
    worker.write_text(
        "import subprocess, sys\n"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "print(p.pid)\n"
    )
    done = launch(worker, layout["run"], {}, layout["temp"])
    pid = int(done.stdout.strip().splitlines()[-1])
    time.sleep(1)
    tasklist = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)
    assert str(pid) not in tasklist.stdout


def test_bridge_refuses_results_when_the_sandbox_did_not_start(layout, monkeypatch):
    """Fail closed: no sandbox_status.json with ok=true means the run is rejected."""
    fake_launcher = layout["tmp"] / "scripts" / "no_sandbox.py"
    fake_launcher.write_text("print('ran without a sandbox')\n")
    monkeypatch.setattr(runner_bridge, "SANDBOX_LAUNCHER", fake_launcher)
    monkeypatch.setattr(runner_bridge, "ENV_FILE", layout["env"])
    settings = replace(load_settings(), storage_dir=layout["tmp"] / "storage", runner_sandbox=True)
    run_dir = layout["tmp"] / "storage" / "runs" / "fresh"
    run_dir.mkdir()
    with pytest.raises(runner_bridge.RunnerExecutionError, match="sandbox"):
        runner_bridge._run_worker(layout["worker"], {}, run_dir, 30, settings, "Probe")
    # and the folder is locked again afterwards
    assert "NR" in subprocess.run(["icacls", str(run_dir)], capture_output=True, text=True).stdout
