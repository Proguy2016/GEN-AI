# Separate Part: The OS Sandbox

**Interlock team guide, written to be read from scratch.**

This part is **not** inside any member's workload. It was added after the split, to meet one line of the project brief:

> Run browser automation and generated tests separately from the core application, using a restricted runner process or container with controlled filesystem access.

Whoever presents it needs only this guide. It touches the other parts at two points, both described in section 3: Member 1's inspections and Member 3's test runs both start their worker **through** this sandbox.

How to read this guide:

- **Section 1** lists the ideas this part uses.
- **Section 2** explains each idea from zero.
- **Section 3** draws the border around this part.
- **Section 4** is the code, printed exactly as it is in the repository, with line numbers.
- **Section 5** walks through that code until every line has been explained, then lists questions to prepare.

<div class="eli5"><b>The one-sentence version.</b> The robot browser already works in its own room (a separate process). This part locks that room: Windows itself stops the robot from writing anywhere except its own desk, stops it from opening the drawer with the secrets, and switches off the lights (kills everything) the moment the robot leaves.</div>

## 1. Which ideas this part uses

| # | Idea | Where it comes from | Where it shows up |
|---|---|---|---|
| 1 | Running another program with `subprocess.run` | Lab 8 (`run_python_file` tool) | `runner_bridge.py` lines 43-82 |
| 2 | Least privilege: give a program only what it needs | Lab 3 ("How to deal with keys") | the whole part |
| 3 | Windows integrity levels and mandatory labels | Beyond the labs (Windows security) | `os_sandbox.py`, `sandbox_launcher.py` lines 75-101 |
| 4 | Windows Job objects | Beyond the labs (Windows security) | `sandbox_launcher.py` lines 104-143 |
| 5 | Calling Windows from Python with `ctypes` | Beyond the labs (Python standard library) | `os_sandbox.py`, `sandbox_launcher.py` |
| 6 | Fail closed | Security design | `sandbox_launcher.py` lines 157-178, `runner_bridge.py` lines 79-81 |
| 7 | Proving a protection with a control experiment | Lab 3 (unit tests, fixtures, monkeypatch) | `tests/test_os_sandbox.py` |

## 2. The ideas, explained

### 2.1 What was already there, and what was missing

Before this part, the runner was already a separate process: no shell, no API key in its environment, its own folder, and a time limit. Generated code was also checked before it ran (Member 3's validator blocks `open`, `os`, `subprocess` and similar).

What was missing: **nothing in the operating system** stopped the runner from touching files. If something slipped past the validator, the runner could have read `.env` or overwritten the database, because it ran as you, with all your rights. "Controlled filesystem access" asks for exactly that control.

### 2.2 Integrity levels

<div class="eli5"><b>Like I'm five.</b> In a hotel, every guest has the same room key style, but staff cards have a colour. A green (low) card opens only rooms painted green. Everything else in the hotel is painted orange (medium) by default, so a green card opens almost nothing.</div>

Every Windows process has an **integrity level**: low, medium (normal programs, including our app), high (administrator) or system. Every file and folder can carry a **mandatory label** with a level and a rule:

- **No write up (NW)**: a process below the label's level cannot write. Every object without a label counts as "medium, no write up". So a low process cannot write to almost anything on the machine, without us labelling a thing.
- **No read up (NR)** and **no execute up (NX)**: a process below the level cannot read or run it either. These must be set on purpose.

Windows checks the label **before** the normal permissions. Even though the runner runs as your user account, a low-integrity runner is stopped. Browsers have used this trick for years (Internet Explorer's "Protected Mode", Chrome's renderer sandbox).

We use three labels:

| Label | Put on | Effect on the low-integrity runner |
|---|---|---|
| Low, no write up, inherited | the current run folder | it may write here (screenshot, report, browser temp files) |
| Medium, no read/write/execute up | `.env` | cannot read the API key |
| Medium, no read/write/execute up, for every file inside | `storage/` | cannot read the database or any earlier run |

### 2.3 Job objects

<div class="eli5"><b>Like I'm five.</b> Putting all the robot's helpers in one tour group with a guide. The group has a size limit, a spending limit, and when the guide goes home, the whole group goes home too.</div>

A **Job object** groups processes. Every process started inside the job stays in it. We use it to:

- cap the group at **64 processes** and **4 GB of memory** together;
- block the **clipboard** (so a test cannot read what you copied), desktop switching and system-wide settings;
- **kill every process in the group** when the job closes. Our launcher holds the only handle to the job, so when the launcher ends, whether normally, by a crash or because the app's timeout killed it, Windows kills every browser left behind. Before this part, a timeout could leave a Chromium window running.

### 2.4 Restricting yourself first

The sandbox is applied by a small launcher program, `sandbox_launcher.py`. It starts, joins a job, lowers its **own** integrity level, and only then runs the real worker in the same process. Everything the worker starts later (pytest, the generated tests, Playwright's driver, Chromium) inherits both restrictions. A restriction can only be made tighter, never undone, so the worker cannot switch it off.

### 2.5 `ctypes`: calling Windows from Python

Windows offers these features as functions in system libraries (`advapi32.dll` for security, `kernel32.dll` for processes). Python's built-in `ctypes` module can call them directly:

- `ctypes.WinDLL("advapi32")` loads the library;
- `.argtypes` and `.restype` describe the inputs and the output of a function, so Python passes the right kinds of values;
- `ctypes.Structure` describes a block of memory with named fields, matching a structure Windows expects;
- `ctypes.byref(x)` passes "the address of x", so Windows can fill it in.

Most Windows functions return 0 (false) when they fail, and `ctypes.get_last_error()` gives the reason as a number (5 means "access denied").

### 2.6 Fail closed

If the sandbox cannot be set up, the worker does **not** run, and the app shows an error. The opposite ("fail open": carry on without the sandbox) would silently remove the protection exactly when something is wrong. The launcher also **reads the integrity level back** after setting it, instead of trusting that the call worked.

### 2.7 Proving it works: a control experiment

`tests/test_os_sandbox.py` runs a small probe program in the sandbox and records what Windows let it do. It then runs the **same** probe without the sandbox. Without the sandbox the probe can read the secret and write outside its folder; with it, it cannot. That proves the blocks come from the sandbox, not from the way the test was set up.

## 3. The scope of this part

**This part owns:**

- `app/os_sandbox.py`: labelling folders and files (runs inside the app).
- `runner/sandbox_launcher.py`: entering the sandbox (runs as the child process).
- `app/runner_bridge.py` lines 43-91: `_run_worker` and `read_sandbox_status`, the one place both runners are started.
- The `runner_sandbox` setting in `app/config.py` (lines 30, 53-58 and 83) and `RUNNER_SANDBOX` in `.env.example`.
- `tests/test_os_sandbox.py`.

**Where it meets the other parts:**

- **Member 1** (`run_isolated_inspection`) and **Member 3** (`run_isolated_tests`) each prepare a run folder and a job note, then call `_run_worker`. Their code does not change with the sandbox on or off.
- Member 3's validator still checks generated code first. The sandbox is a second, independent layer underneath.

**Honest limits** (say these if asked):

- **Windows only.** On another system, set `RUNNER_SANDBOX=0` (and the UI says the sandbox is off).
- **Writes are blocked everywhere; reads only where we put labels.** The runner cannot read `.env` or `storage/`, but other files your account can read are still readable. A container or a Windows AppContainer would hide those too; Docker is not installed on the target machine.
- **The network is not restricted** by the sandbox; the browser's host guard and the validator handle that.

## 4. The code for this part

### 4.1 Folder labels: `app/os_sandbox.py`

@@code app/os_sandbox.py@@

### 4.2 Entering the sandbox: `runner/sandbox_launcher.py`

@@code runner/sandbox_launcher.py@@

### 4.3 Starting a worker: `app/runner_bridge.py` (shared helper)

@@code app/runner_bridge.py 43-91@@

### 4.4 The setting: `app/config.py` (sandbox lines)

@@code app/config.py 30-30@@

@@code app/config.py 53-58@@

@@code app/config.py 83-83@@

### 4.5 The proof: `tests/test_os_sandbox.py`

@@code tests/test_os_sandbox.py@@

## 5. Explanation of the code

"L12" means line 12 of the file being discussed; "L12-18" means lines 12 to 18. Imports of `__future__`, closing brackets and one-line docstrings directly under a `def` are not listed separately.

### 5.1 `app/os_sandbox.py`

<div class="eli5">The painter. Before a run, it paints the secret drawers "do not open" and the run's desk green. After the run, it paints the desk "do not open" too.</div>

| Lines | What they do |
|---|---|
| L1-15 | Docstring: the rules Windows enforces once the runner is low (writes only to low-labelled places; `.env` and `storage/` unreadable; finished runs locked). |
| L19 | `ctypes`, to call Windows (2.5). |
| L20 | `os`, to know the operating system and find the Windows folder. |
| L21 | `subprocess`, to run Windows' `icacls` tool (L133). |
| L22 | `threading`, for a lock: the web server can handle two requests at once. |
| L23 | `Path`, for file paths. |
| L25-30 | Comment: how to read the label text, and why folders under `storage/` stay visible (pytest looks for its config file in parent folders, and would crash if it could not even see them). |
| L31 | `PROTECTED_TREE`: written in SDDL, Windows' text format for security rules. `ML` = mandatory label, `OIIO` = "pass this down to every file, but not to this folder itself", `NRNWNX` = no read, write or execute up, `ME` = medium. |
| L32 | `PROTECTED_FILE`: the same rule for a single file (`.env`). |
| L33 | `LOW_WRITABLE_DIR`: `OICI` = pass down to files and subfolders, `NW` = no write up, `LW` = low. A low process may write here. |
| L35-38 | Windows numbers we need: "this is a file", "I am changing the label", the SDDL format version, and error 5 = access denied. |
| L40 | The lock. |
| L41 | Remembers which paths were already protected, so it is done once per app run, not before every inspection. |
| L44-45 | `SandboxSetupError`: our error for "a label could not be applied". |
| L48-50 | `available()`: labels exist only on Windows (`os.name == "nt"`). |
| L53-56 | `set_label(path, sddl)`: replace the label of one file or folder. Stop at once on another system. |
| L57-69 | Load the two Windows libraries and describe the three functions we call and `LocalFree` (2.5). |
| L71-74 | Turn the SDDL text into a binary *security descriptor*, the form Windows uses. If the text is wrong, raise our error. |
| L75-79 | Take the label part (the *SACL*) out of that descriptor. `try` makes sure L92 frees the memory whatever happens. |
| L80-81 | Apply the label to the file or folder. Returns 0 on success, or an error number. |
| L82-88 | If access is denied: changing a label needs the "take ownership" right. On a second drive (here `D:`), users often have only "Modify", which lacks it. The user owns the file, so it may give itself full control (L129-136), then try again. |
| L89-90 | Any other failure: raise our error with the Windows error number. |
| L91-92 | Free the memory Windows gave us at L72. |
| L95-97 | `_system32(exe)`: the full path of a Windows tool, such as `C:\Windows\System32\icacls.exe`. Using the full path means a different program with the same name earlier on `PATH` (Git for Windows ships its own `whoami`, for example) is never run by mistake. |
| L100-111 | `current_user_sid()`: find the *SID* (the permanent ID number of your Windows account). Load the libraries and describe the functions. |
| L113-115 | Open this process's *token*: the Windows object that says who the process is and what it may do. |
| L116-118 | Ask the token for its user (`1` = TokenUser). |
| L119-122 | The answer starts with the address of the SID; turn the SID into text such as `S-1-5-21-...`. |
| L123-126 | Return the text and free the memory Windows used for it. |
| L129-136 | `_grant_current_user_full_control(path)`: run `icacls <path> /grant *<SID>:F`. For a folder, `(OI)(CI)` makes the permission apply to everything inside. If `icacls` fails, raise our error. |
| L139-140 | `protect_secrets(storage_dir, env_file)`: lock the secrets. |
| L141 | Make sure `storage/` exists. |
| L142-144 | What to label: the storage folder (every file inside), and `.env` if it exists. |
| L145-150 | Inside the lock, label each path not yet labelled in this app run, and remember it. |
| L153-158 | `open_run_dir(run_dir)`: label the run folder low (writable), create a `tmp` folder inside for browser temp files, and return its path. |
| L161-164 | `close_run_dir(run_dir)`: after the run, give the folder the protected label, so no later run can read or change it. |

### 5.2 `runner/sandbox_launcher.py`

<div class="eli5">The doorman. The robot has to walk through this door to get to work. The doorman takes away the robot's master key, gives it a green card, signs it into a tour group, checks the card really is green, and only then lets it in.</div>

| Lines | What they do |
|---|---|
| L1-21 | Docstring: how it is started, the two restrictions, fail closed, the status file, the off switch, and that it imports nothing from `app/` (like the workers). |
| L25-30 | Imports. `runpy` runs another Python file inside this process (L177). |
| L32 | The SID of the low integrity level. |
| L33 | Its number, `0x1000` (4096), used to check the level read back. |
| L34-35 | Job limits: 4 GB (`4 * 1024**3` bytes) and 64 processes. |
| L37-45 | Windows numbers: token rights, the "integrity level" information class, the label flag, the two job information classes, and the job and UI limit flags. Each `|` (bitwise OR) at L127 and L133 combines several flags into one number. |
| L48-49 | `SandboxError`: our error for "the sandbox could not be set up". |
| L52-72 | `_api()`: load `advapi32` and `kernel32`, describe the inputs and outputs of every Windows function used below, and return the libraries. |
| L75-77 | `lower_integrity()`: set this process to low and return the level read back. |
| L79-80 | A structure Windows expects: a SID and its attributes. |
| L82-85 | Open this process's token with the rights to read it and change its defaults. |
| L86-88 | Build the low integrity SID from its text form. |
| L89-92 | Write the new level into the token. The size is the structure plus the SID. Failure raises our error. |
| L94-98 | Read the level back into a 256-byte buffer: never trust that the call worked. |
| L99-101 | Find the SID in the answer; its last part is the level number. Return it. |
| L104-106 | `join_job()`: create a job with limits and put this process in it. |
| L108-121 | Three structures Windows expects for the job's limits: the basic limits, the input/output counters, and the extended limits that contain both plus the memory limit. The fields must be in Windows' exact order. |
| L123-125 | Create the job. The handle cannot be inherited, so no child process can hold the job open. |
| L126-132 | Fill in the limits: kill on close, process limit, memory limit, and "do not show crash dialogs" (a crashed browser ends quietly instead of waiting for a click). Apply them. |
| L133-136 | Apply the UI limits: no clipboard reading or writing, no system settings or display changes, no global atoms, no switching desktops, no logging off. |
| L137-138 | Put this process in the job. Everything it starts from now on is in it too. |
| L139-141 | Keep the job handle in a global, so it stays open until this process ends. When it closes, Windows kills the whole group. |
| L142-143 | Return a summary for the status file. |
| L146-149 | `enter_sandbox()`: refuse on non-Windows systems. |
| L150 | Join the job first. |
| L151-153 | Lower the integrity level; if the level read back is not low, raise our error. |
| L154 | Return the status: enabled, OK, low, and the job summary. |
| L157-160 | `main()`: expects exactly one argument, the worker file. Otherwise print a JSON error and stop. |
| L161 | The worker's full path. |
| L162 | The status file goes in the current folder, which is the run folder. |
| L164-165 | If `RUNNER_SANDBOX=0`, record "sandbox off" and run without it. |
| L166-173 | Otherwise enter the sandbox. On **any** error, write a failed status, print a JSON error (both workers report errors this way), and stop with code 3. The worker never runs: fail closed. |
| L174 | Write the status. |
| L176-177 | Make the worker believe it was started directly (`sys.argv`), then run its file as the main program. The worker ends by raising `SystemExit` with its own exit code. |
| L178 | Reached only if the worker did not exit itself. |
| L181-182 | Run `main()` when started as a program. |

### 5.3 `app/runner_bridge.py`, lines 43-91

<div class="eli5">The front desk. Both Member 1 and Member 3 hand it a robot, a job note and a room. It paints the room, sends the robot in through the doorman, waits with a stopwatch, locks the room afterwards, and checks the doorman's note before accepting the result.</div>

| Lines | What they do |
|---|---|
| L43-45 | `_run_worker(worker, payload, run_dir, timeout, settings, what)`: start one worker. `what` is a name for error messages ("Test run"). |
| L46 | Start from the secret-free environment (Member 1's `build_sanitized_runner_env`). |
| L47 | Tell the launcher whether to use the sandbox. |
| L48 | Remember the choice. |
| L49-52 | Sandbox on but not Windows: refuse with a clear message (fail closed). |
| L53-57 | Lock the secrets (once per app run) and open this run's folder. A labelling failure becomes `RunnerExecutionError`, which `main.py` reports as a 502. |
| L58-59 | Point `TEMP` and `TMP` at the run's `tmp` folder: Python and Chromium write temp files there, and nowhere else is writable. |
| L61-72 | Start the launcher with the worker as its argument. The rest is the Lab 8 pattern Member 1 and Member 3 already know: the exact Python (`sys.executable`), the job note on stdin, the run folder as working folder, captured UTF-8 output, no shell, a time limit. |
| L73-74 | Timeout: raise our error. Killing the launcher closes the job, so Windows also kills its browsers. |
| L75-77 | `finally` runs whatever happened: lock the run folder again. |
| L79-81 | Read the launcher's status. With the sandbox on, anything other than "enabled and OK" means the result is rejected, even if the worker printed something. |
| L82 | Return the finished process (its output and exit code) to the caller. |
| L85-91 | `read_sandbox_status(run_dir)`: read `sandbox_status.json`; if it is missing or broken, return an empty dictionary. Member 3's `run_isolated_tests` also stores it with the run's results. |

### 5.4 `app/config.py`, sandbox lines

| Lines | What they do |
|---|---|
| L30 | `runner_sandbox: bool`: the setting, true or false. |
| L53-58 | `isolation_mode` in `public_config()` (shown in the UI and in exported evidence) describes the sandbox, or says it is switched off. The `+ (... if ... else ...)` adds one of two texts. |
| L83 | Read `RUNNER_SANDBOX` from `.env`; anything except `0` means on, so the sandbox is on by default. |

### 5.5 `tests/test_os_sandbox.py`

| Lines | What they do |
|---|---|
| L1-6 | Docstring: the tests start the launcher with a probe and check what Windows allowed. |
| L9-21 | Imports, including the sandbox module, the bridge and the settings. |
| L23 | Skip the whole file on systems other than Windows. |
| L25 | The launcher's path. |
| L27-43 | `PROBE`: a small worker that tries seven things (write its own folder, write its temp folder, write outside, read the fake `.env`, read an earlier run's file, write into an earlier run's folder, read a normal file), records "allowed" or "blocked" for each, and prints the results as JSON. |
| L46-49 | `layout` fixture: builds a small copy of the real arrangement in pytest's temporary folder. |
| L50-61 | A `storage` folder with an old and a new run, a fake `.env` (not a real key), a normal file, and the probe script in a separate folder. |
| L62-64 | Label everything exactly as the app does. |
| L65-66 | Hand the paths to the tests. |
| L69-72 | `launch(...)`: start the launcher with a worker, as the bridge does, with the sandbox on or off. |
| L75-80 | Test 1: run the probe in the sandbox, and check the run succeeded. |
| L81-90 | The expected results: its own folder and temp folder are allowed; outside, the secret, the old run's file and the old run's folder are blocked; a normal file is readable (the documented limit). |
| L91 | Double-check that the file outside really was not created. |
| L92-93 | The status file says OK, low, kill on close. |
| L96-103 | Test 2, the control experiment: the same probe without the sandbox can write outside and read the secret. |
| L106-113 | Test 3: a worker starts a process that would sleep for 60 seconds and prints its process ID, then ends. |
| L114-118 | One second later, `tasklist` must not find that process: the job killed it. |
| L121-129 | Test 4: replace the launcher with a fake one that runs nothing and writes no status, then call `_run_worker`. |
| L130-131 | The bridge must refuse ("sandbox" in the message): fail closed. |
| L132-133 | And the run folder must be locked again afterwards. |

### 5.6 Questions you should be able to answer

1. **What does "controlled filesystem access" mean here?** Windows itself decides what the runner may touch: it may write only to its own run folder, and it cannot read `.env` or anything in `storage/`, whatever code runs inside it.
2. **Why low integrity and not just the validator?** The validator checks code we can read before it runs. The sandbox also covers what we cannot foresee (a bug, a missed function, a malicious page attacking the browser). Two independent layers.
3. **Why can the runner not just raise its level back?** A process can lower its own integrity level but never raise it, and child processes inherit the level.
4. **Why are folders in `storage/` not labelled "no read"?** pytest checks parent folders for config files. If it could not even look at them, it would crash. The files inside are what matter, and those are unreadable.
5. **What happens on a timeout?** The app kills the launcher; that closes the job's only handle; Windows kills every process in the job, including Chromium.
6. **How do you know it works?** `tests/test_os_sandbox.py`: the probe is blocked inside the sandbox and succeeds without it, a leftover process is killed, and the bridge rejects a run where the sandbox did not start.
7. **What does it not protect?** Other readable files of your account, and the network (handled by the host guard and the validator). A container or AppContainer would go further.
8. **What if the sandbox cannot start?** The worker never runs, `sandbox_status.json` says why, and the app shows the error.
9. **Why did the app change permissions on `storage/` and `.env`?** Changing a label needs the "take ownership" right, which plain "Modify" lacks on the `D:` drive. You own those files, so the app gives your account full control of exactly those two, then labels them.
10. **How is it switched off?** `RUNNER_SANDBOX=0` in `.env`; the isolation text in the UI and the exported evidence then says it is off.
