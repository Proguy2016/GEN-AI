# Team split

Interlock's backend is split between four members. The frontend (`static/`) is not part of this split.
Each member has a full guide (PDF and Markdown) in this folder, explaining the lab concepts, the scope and every line of their code.

## Who owns what

| Member | Part | Files they own | Guide |
|---|---|---|---|
| 1 | **Page inspection** | `runner/inspect_worker.py`, `app/security.py`, `app/config.py`, `app/runner_bridge.py` (inspection half), `app/schemas.py` 1-97, inspection routes in `app/main.py` | [member1_page_inspection.pdf](member1_page_inspection.pdf) |
| 2 | **AI test design** | `app/llm/` (config, base, Gemini client), `prompts/*.txt`, `app/assistant.py`, `app/plans.py`, `app/schemas.py` 99-143, analysis and plan routes (Gate 1) in `app/main.py` | [member2_ai_test_design.pdf](member2_ai_test_design.pdf) |
| 3 | **Code and execution** | `app/code_generator.py`, `app/code_validator.py`, `app/runner_bridge.py` (pytest half), `runner/pytest_worker.py`, `runner/test_support/conftest.py`, `app/schemas.py` 222-246, code and run routes (Gate 2) in `app/main.py` | [member3_code_and_execution.pdf](member3_code_and_execution.pdf) |
| 4 | **Maintenance and tracking** | `app/maintenance.py`, `app/versioning.py`, `app/storage.py`, `app/schemas.py` 145-221 and 249-285, rescan, repair (Gate 3), versions and telemetry routes in `app/main.py` | [member4_maintenance_and_tracking.pdf](member4_maintenance_and_tracking.pdf) |
| - | **Separate part: OS sandbox** (not in any member's workload) | `app/os_sandbox.py`, `runner/sandbox_launcher.py`, `app/runner_bridge.py` 43-91 (`_run_worker`, `read_sandbox_status`), the `runner_sandbox` setting in `app/config.py`, `tests/test_os_sandbox.py` | [sandbox_os_isolation.pdf](sandbox_os_isolation.pdf) |

## How they connect

```
Member 1: inspect the page  ->  Member 2: design the test plan (Gate 1: tester approves)
   ->  Member 3: generate code, validate it (Gate 2: tester approves), run it
   ->  Member 4: store everything; when the page changes, rescan, compare and repair (Gate 3: tester approves)
```

## The separate part: OS sandbox

Added after the split to meet the brief's "restricted runner process or container with controlled filesystem access". Both Member 1's inspections and Member 3's test runs start their worker through it, but neither has to explain it: it has its own guide. Whoever has room (Member 2 has the lightest load) or the team together can present it. About 370 lines including its tests; the Windows calls through `ctypes` are unfamiliar, but the guide explains every line from zero.

## Difficulty, hardest first

| Rank | Member | Size (main files) | Why |
|---|---|---|---|
| 1 | **Member 1: Page inspection** | about 925 lines | Drives a real browser and runs JavaScript inside the page; builds locators and proves each matches exactly one element; lines screenshot boxes up with pages that keep changing layout; owns the security checks (allowed hosts, no secrets in the browser process). Every other part depends on this being right. |
| 2 | **Member 3: Code and execution** | about 635 lines | Writes Python code as text (valid names, escaping), checks it before running (syntax, banned calls, every locator), runs pytest in a separate process and reads the XML report and screenshots back. Inputs and outputs are predictable, so it is easier to test than Member 1's part. |
| 3 | **Member 4: Maintenance and tracking** | about 850 lines | The matching algorithm (weighted scores, clear lead, ambiguity, intent check) is the only tricky part. Storage is the biggest file but repetitive SQL, and `difflib` does the diffing. Needs care more than hard ideas. |
| 4 | **Member 2: AI test design** | about 665 lines | The model does the hard thinking. The code builds prompts, calls the API with retries, reads the JSON reply and checks the plan against the inspection and requirements. Closest to the labs (Lab 3, Lab 6 RAG, Lab 8). The awkward parts are flaky replies and free-tier limits. |

Suggested assignment: Member 1 to the strongest programmer (ideally comfortable with JavaScript and browsers); Member 3 to whoever knows pytest and Playwright best; Member 2 to whoever also writes or presents the report. To even out the load, `app/security.py` can move from Member 1 to Member 2.

## Scope rule for everyone

One suite tests **one page**: the URL the tester inspected. A test may follow a link to another page on the same site and check its URL or title, but it cannot use elements of that other page, because only the inspected page's elements are known and verified. Hosts not listed in `ALLOWED_HOSTS` (in `.env`) are blocked.

## Rebuilding the PDFs

```
python3.13 docs/team/build_guides.py
```
