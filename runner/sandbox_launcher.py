"""Runs a runner worker inside an operating-system sandbox (Windows).

Started by app/runner_bridge.py as:   python sandbox_launcher.py <worker.py>

Before the worker's first line runs, this process restricts ITSELF, and everything it
starts later (pytest, the generated tests, Playwright's driver, every Chromium process)
inherits the restrictions:

1. Low integrity level. Windows then refuses any write outside folders labelled low (only
   the current run folder) and any read of objects marked "no read up" (the project .env
   and the storage folder). See app/os_sandbox.py for the labels.
2. A Job object. It caps memory and the number of processes, blocks the clipboard and
   system-wide settings, and kills every process in the job when this process ends, so a
   timeout or crash never leaves a browser running.

The worker runs only if both steps succeed and the integrity level reads back as low
(fail closed). The result is written to sandbox_status.json in the run folder.
With RUNNER_SANDBOX=0 in the environment the worker runs without these restrictions.

Like the workers, this file imports nothing from app/.
"""

from __future__ import annotations

import ctypes
import json
import os
import runpy
import sys
from pathlib import Path

LOW_INTEGRITY_SID = "S-1-16-4096"
LOW_INTEGRITY_RID = 0x1000
JOB_MEMORY_LIMIT_BYTES = 4 * 1024 ** 3
JOB_PROCESS_LIMIT = 64

# Windows constants
_TOKEN_QUERY, _TOKEN_ADJUST_DEFAULT = 0x0008, 0x0080
_TOKEN_INTEGRITY_LEVEL = 25
_SE_GROUP_INTEGRITY = 0x20
_JOB_EXTENDED_LIMITS, _JOB_UI_RESTRICTIONS = 9, 4
_LIMIT_ACTIVE_PROCESS, _LIMIT_JOB_MEMORY = 0x0008, 0x0200
_LIMIT_DIE_ON_UNHANDLED_EXCEPTION, _LIMIT_KILL_ON_JOB_CLOSE = 0x0400, 0x2000
_UI_READCLIPBOARD, _UI_WRITECLIPBOARD, _UI_SYSTEMPARAMETERS = 0x02, 0x04, 0x08
_UI_DISPLAYSETTINGS, _UI_GLOBALATOMS, _UI_DESKTOP, _UI_EXITWINDOWS = 0x10, 0x20, 0x40, 0x80


class SandboxError(RuntimeError):
    pass


def _api():
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    advapi.GetLengthSid.argtypes = [ctypes.c_void_p]
    advapi.SetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    advapi.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    advapi.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    advapi.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
    advapi.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    return advapi, kernel, wintypes


def lower_integrity() -> int:
    """Set this process's integrity level to low and return the level read back."""
    advapi, kernel, wintypes = _api()

    class SidAndAttributes(ctypes.Structure):
        _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), _TOKEN_QUERY | _TOKEN_ADJUST_DEFAULT,
                                   ctypes.byref(token)):
        raise SandboxError(f"OpenProcessToken failed ({ctypes.get_last_error()}).")
    sid = ctypes.c_void_p()
    if not advapi.ConvertStringSidToSidW(LOW_INTEGRITY_SID, ctypes.byref(sid)):
        raise SandboxError("Could not build the low integrity SID.")
    label = SidAndAttributes(sid, _SE_GROUP_INTEGRITY)
    if not advapi.SetTokenInformation(token, _TOKEN_INTEGRITY_LEVEL, ctypes.byref(label),
                                      ctypes.sizeof(label) + advapi.GetLengthSid(sid)):
        raise SandboxError(f"Could not lower the integrity level ({ctypes.get_last_error()}).")

    # Read it back: never trust that the call worked.
    needed = wintypes.DWORD()
    buf = ctypes.create_string_buffer(256)
    if not advapi.GetTokenInformation(token, _TOKEN_INTEGRITY_LEVEL, buf, 256, ctypes.byref(needed)):
        raise SandboxError("Could not read the integrity level back.")
    current_sid = SidAndAttributes.from_buffer(buf).Sid
    count = advapi.GetSidSubAuthorityCount(current_sid)[0]
    return int(advapi.GetSidSubAuthority(current_sid, count - 1)[0])


def join_job() -> dict:
    """Put this process (and its future children) in a Job object with limits."""
    advapi, kernel, wintypes = _api()

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in ("r", "w", "o", "rb", "wb", "ob")]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("Io", IoCounters), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    job = kernel.CreateJobObjectW(None, None)  # handle is not inheritable: children cannot hold it
    if not job:
        raise SandboxError(f"CreateJobObject failed ({ctypes.get_last_error()}).")
    limits = Extended()
    limits.Basic.LimitFlags = (_LIMIT_KILL_ON_JOB_CLOSE | _LIMIT_ACTIVE_PROCESS | _LIMIT_JOB_MEMORY
                               | _LIMIT_DIE_ON_UNHANDLED_EXCEPTION)
    limits.Basic.ActiveProcessLimit = JOB_PROCESS_LIMIT
    limits.JobMemoryLimit = JOB_MEMORY_LIMIT_BYTES
    if not kernel.SetInformationJobObject(job, _JOB_EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)):
        raise SandboxError(f"Could not set job limits ({ctypes.get_last_error()}).")
    ui = wintypes.DWORD(_UI_READCLIPBOARD | _UI_WRITECLIPBOARD | _UI_SYSTEMPARAMETERS | _UI_DISPLAYSETTINGS
                        | _UI_GLOBALATOMS | _UI_DESKTOP | _UI_EXITWINDOWS)
    if not kernel.SetInformationJobObject(job, _JOB_UI_RESTRICTIONS, ctypes.byref(ui), ctypes.sizeof(ui)):
        raise SandboxError(f"Could not set job UI restrictions ({ctypes.get_last_error()}).")
    if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
        raise SandboxError(f"Could not join the job ({ctypes.get_last_error()}).")
    # Keep the handle open for the life of this process; when it closes, the job's
    # processes are killed (KILL_ON_JOB_CLOSE).
    globals()["_JOB_HANDLE"] = job
    return {"memory_limit_mb": JOB_MEMORY_LIMIT_BYTES // 2 ** 20, "process_limit": JOB_PROCESS_LIMIT,
            "kill_on_close": True, "clipboard_blocked": True}


def enter_sandbox() -> dict:
    """Apply both restrictions; raise SandboxError if anything did not take effect."""
    if os.name != "nt":
        raise SandboxError("The OS sandbox needs Windows (set RUNNER_SANDBOX=0 to run without it).")
    job = join_job()
    level = lower_integrity()
    if level != LOW_INTEGRITY_RID:
        raise SandboxError(f"Integrity level is 0x{level:x}, expected low (0x1000).")
    return {"enabled": True, "ok": True, "integrity_level": "low", "job": job}


def main() -> int:
    if len(sys.argv) != 2:
        print(json.dumps({"ok": False, "error": "usage: sandbox_launcher.py <worker.py>"}))
        return 2
    worker = Path(sys.argv[1]).resolve()
    status_file = Path.cwd() / "sandbox_status.json"

    if os.environ.get("RUNNER_SANDBOX", "1") == "0":
        status = {"enabled": False, "ok": True}
    else:
        try:
            status = enter_sandbox()
        except Exception as exc:  # fail closed: the worker never runs
            message = f"OS sandbox could not be applied: {exc}"
            status_file.write_text(json.dumps({"enabled": True, "ok": False, "error": message}), encoding="utf-8")
            print(json.dumps({"ok": False, "error": message}))
            return 3
    status_file.write_text(json.dumps(status), encoding="utf-8")

    sys.argv = [str(worker)]
    runpy.run_path(str(worker), run_name="__main__")  # the worker ends with SystemExit
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
