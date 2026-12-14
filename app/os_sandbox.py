"""Operating-system side of the runner sandbox (Windows): file and folder integrity labels.

The runner processes run at LOW integrity (see runner/sandbox_launcher.py). Windows then
enforces these rules itself, whatever code runs inside the runner:

- A low-integrity process can write only to objects labelled low. Everything else on the
  machine is medium by default, so it is write-protected without us touching it.
- We label the current run folder low, so the runner can write its screenshot, report and
  browser temp files there and nowhere else.
- We label the secrets "no read, no write, no execute up" at medium: the project .env (the
  API key) and every file in the storage folder (the database and earlier runs). The runner
  cannot even read them. The app itself runs at medium, so it is not affected.
- When a run ends, its folder is relabelled like the rest of storage, so a later run cannot
  change an earlier run's evidence.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import threading
from pathlib import Path

# SDDL mandatory labels.  ME = medium, LW = low; NR/NW/NX = no read/write/execute up;
# OICI = inherited by files and subfolders created inside.
# PROTECTED_TREE applies to every FILE below the folder (OI + IO: "inherit only, files only").
# The folders themselves keep Windows' default label (medium, no write up), so the sandbox
# can still see that they exist (pytest looks for config files in parent folders) but
# cannot create anything in them or read any file inside.
PROTECTED_TREE = "S:(ML;OIIO;NRNWNX;;;ME)"
PROTECTED_FILE = "S:(ML;;NRNWNX;;;ME)"
LOW_WRITABLE_DIR = "S:(ML;OICI;NW;;;LW)"

_SE_FILE_OBJECT = 1
_LABEL_SECURITY_INFORMATION = 0x10
_SDDL_REVISION_1 = 1
_ERROR_ACCESS_DENIED = 5

_lock = threading.Lock()
_protected_once: set[str] = set()


class SandboxSetupError(RuntimeError):
    """Raised when a folder or file label cannot be applied."""


def available() -> bool:
    """Integrity labels exist on Windows only."""
    return os.name == "nt"


def set_label(path: Path, sddl: str) -> None:
    """Replace the integrity label of one file or folder (children inherit OICI labels)."""
    if not available():
        raise SandboxSetupError("Integrity labels need Windows.")
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    advapi.GetSecurityDescriptorSacl.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL), ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.BOOL)]
    advapi.SetNamedSecurityInfoW.argtypes = [
        wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]

    descriptor = ctypes.c_void_p()
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl, _SDDL_REVISION_1, ctypes.byref(descriptor), None):
        raise SandboxSetupError(f"Bad label {sddl!r} (error {ctypes.get_last_error()}).")
    try:
        present, defaulted, sacl = wintypes.BOOL(), wintypes.BOOL(), ctypes.c_void_p()
        if not advapi.GetSecurityDescriptorSacl(
                descriptor, ctypes.byref(present), ctypes.byref(sacl), ctypes.byref(defaulted)):
            raise SandboxSetupError(f"Could not read label {sddl!r}.")
        err = advapi.SetNamedSecurityInfoW(
            str(path), _SE_FILE_OBJECT, _LABEL_SECURITY_INFORMATION, None, None, None, sacl)
        if err == _ERROR_ACCESS_DENIED:
            # Changing a label needs the "take ownership" right, which a plain "Modify"
            # permission (common on secondary drives) lacks. The current user owns the
            # file, so it may give itself full control of it, then try again.
            _grant_current_user_full_control(path)
            err = advapi.SetNamedSecurityInfoW(
                str(path), _SE_FILE_OBJECT, _LABEL_SECURITY_INFORMATION, None, None, None, sacl)
        if err:
            raise SandboxSetupError(f"Could not label '{path}' (Windows error {err}).")
    finally:
        kernel.LocalFree(descriptor)


def _system32(exe: str) -> str:
    """Full path of a Windows tool, so a same-named program earlier on PATH is never used."""
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / exe)


def current_user_sid() -> str:
    """The SID of the account this process runs as, read from its own token."""
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]

    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
        raise SandboxSetupError("Could not open this process's token.")
    buf, needed = ctypes.create_string_buffer(512), wintypes.DWORD()
    if not advapi.GetTokenInformation(token, 1, buf, 512, ctypes.byref(needed)):  # TokenUser
        raise SandboxSetupError("Could not read the current user from the token.")
    sid_ptr = ctypes.c_void_p.from_buffer(buf).value
    text = wintypes.LPWSTR()
    if not advapi.ConvertSidToStringSidW(sid_ptr, ctypes.byref(text)):
        raise SandboxSetupError("Could not convert the user SID to text.")
    try:
        return text.value
    finally:
        kernel.LocalFree(text)


def _grant_current_user_full_control(path: Path) -> None:
    """Add an allow-full-control entry for the current user (by SID) to one file or folder."""
    sid = current_user_sid()
    grant = f"*{sid}:(OI)(CI)F" if path.is_dir() else f"*{sid}:F"
    done = subprocess.run([_system32("icacls.exe"), str(path), "/grant", grant], capture_output=True, text=True,
                          shell=False, timeout=60)
    if done.returncode != 0:
        raise SandboxSetupError(f"Could not grant permission on '{path}': {done.stdout or done.stderr}")


def protect_secrets(storage_dir: Path, env_file: Path) -> None:
    """Make the storage folder and .env unreadable to low-integrity processes (once per app run)."""
    storage_dir.mkdir(parents=True, exist_ok=True)
    targets = [(storage_dir, PROTECTED_TREE)]
    if env_file.is_file():
        targets.append((env_file, PROTECTED_FILE))
    with _lock:
        for path, sddl in targets:
            key = str(path.resolve())
            if key not in _protected_once:
                set_label(path, sddl)
                _protected_once.add(key)


def open_run_dir(run_dir: Path) -> Path:
    """Make one run folder (and a temp folder inside it) writable by the low-integrity runner."""
    set_label(run_dir, LOW_WRITABLE_DIR)
    temp_dir = run_dir / "tmp"
    temp_dir.mkdir(exist_ok=True)
    return temp_dir


def close_run_dir(run_dir: Path) -> None:
    """After the run: no later runner may read or change this run's files."""
    if run_dir.exists():
        set_label(run_dir, PROTECTED_TREE)
